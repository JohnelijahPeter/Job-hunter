"""Built-in Windows & local connectivity, storage, bundle, and startup log diagnostics."""

from __future__ import annotations

import json
import os
import platform
import socket
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any

from jobhunter.collectors import USER_AGENT, _CERTIFI_OPENER, _OPENER, is_public_destination
from jobhunter.config import get_base_resource_dir, get_db_path, get_logs_dir, get_web_dir, is_windows
from jobhunter.db import get_connection, utc_now_iso


def _read_startup_log_tail(max_lines: int = 35) -> list[str]:
    log_path = get_logs_dir() / "startup.log"
    if not log_path.is_file():
        return []
    try:
        lines = log_path.read_text(encoding="utf-8", errors="replace").splitlines()
        return lines[-max_lines:]
    except Exception:
        return []


def collect_system_diagnostics(host_mode: str = "browser", webview_detail: str = "") -> dict[str, Any]:
    web_dir = get_web_dir()
    assets_dir = web_dir / "assets"
    js_count = len(list(assets_dir.glob("*.js"))) if assets_dir.is_dir() else 0
    css_count = len(list(assets_dir.glob("*.css"))) if assets_dir.is_dir() else 0

    certifi_ok = False
    try:
        import certifi  # type: ignore  # noqa: F401
        certifi_ok = True
    except Exception:
        certifi_ok = False

    proxies = urllib.request.getproxies()
    db_path = get_db_path()
    db_writable = False
    vacancies_count = 0
    sources_enabled = 0
    recent_runs: list[dict[str, Any]] = []

    conn = get_connection()
    try:
        check = conn.execute("PRAGMA quick_check;").fetchone()
        db_writable = bool(check and check[0] == "ok")
        vacancies_count = conn.execute("SELECT COUNT(*) FROM vacancies WHERE is_demo = 0").fetchone()[0]
        sources_enabled = conn.execute("SELECT COUNT(*) FROM sources WHERE enabled = 1 AND is_fixture = 0").fetchone()[0]
        recent_runs = [
            dict(r)
            for r in conn.execute(
                "SELECT id, trigger_type, status, started_at, finished_at, completed_queries, total_queries, new_vacancies, updated_vacancies FROM crawl_runs ORDER BY started_at DESC LIMIT 6"
            ).fetchall()
        ]
    except Exception:
        db_writable = False
    finally:
        conn.close()

    return {
        "checked_at": utc_now_iso(),
        "runtime": {
            "platform": platform.platform(),
            "is_windows": is_windows(),
            "python_version": platform.python_version(),
            "host_mode": host_mode,
            "webview_detail": webview_detail or ("Edge WebView2 ready" if host_mode == "webview2" else "Browser mode"),
            "app_dir": str(get_base_resource_dir().resolve()),
            "certifi_available": certifi_ok,
            "proxy_detected": bool(proxies),
            "proxy_schemes": sorted(proxies.keys()),
        },
        "web_bundle": {
            "path": str(web_dir.resolve()),
            "index_html": (web_dir / "index.html").is_file(),
            "js_assets": js_count,
            "css_assets": css_count,
            "healthy": (web_dir / "index.html").is_file() and js_count > 0,
        },
        "database": {
            "path": str(db_path),
            "exists": db_path.exists(),
            "writable": db_writable,
            "vacancies_count": vacancies_count,
            "sources_enabled": sources_enabled,
        },
        "recent_runs": recent_runs,
        "startup_log_tail": _read_startup_log_tail(35),
    }


def _probe_single_source(src: dict[str, Any], timeout: float = 7.0) -> dict[str, Any]:
    url = str(src.get("base_url") or "")
    cfg = {}
    try:
        cfg = json.loads(src.get("config_json") or "{}")
    except Exception:
        cfg = {}

    adapter = src.get("adapter_type", "")
    boards = cfg.get("boards") if isinstance(cfg, dict) else None
    if adapter == "greenhouse_multi" and isinstance(boards, list) and boards:
        url = f"{url.rstrip('/')}/{boards[0]}/jobs"
    elif adapter == "lever_multi" and isinstance(boards, list) and boards:
        url = f"{url.rstrip('/')}/{boards[0]}?mode=json"
    elif adapter == "ashby_multi" and isinstance(boards, list) and boards:
        url = f"{url.rstrip('/')}/{boards[0]}"

    t0 = time.monotonic()
    ok_pub, reason = is_public_destination(url)
    if not ok_pub:
        return {
            "id": src["id"],
            "name": src["name"],
            "probe_url": url,
            "dns_ok": False,
            "http_status": 0,
            "latency_ms": int((time.monotonic() - t0) * 1000),
            "ok": False,
            "error": reason,
        }

    parsed = urllib.parse.urlparse(url)
    host = parsed.hostname or ""
    dns_ok = False
    try:
        socket.getaddrinfo(host, parsed.port or (443 if parsed.scheme == "https" else 80), proto=socket.IPPROTO_TCP)
        dns_ok = True
    except Exception as exc:
        return {
            "id": src["id"],
            "name": src["name"],
            "probe_url": url,
            "dns_ok": False,
            "http_status": 0,
            "latency_ms": int((time.monotonic() - t0) * 1000),
            "ok": False,
            "error": f"DNS lookup failed for {host}: {exc}",
        }

    for idx, opener in enumerate((_OPENER, _CERTIFI_OPENER)):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json, text/html, */*"})
            with opener.open(req, timeout=timeout) as resp:
                resp.read(16_384)
                return {
                    "id": src["id"],
                    "name": src["name"],
                    "probe_url": url,
                    "dns_ok": True,
                    "http_status": int(getattr(resp, "status", 200)),
                    "latency_ms": int((time.monotonic() - t0) * 1000),
                    "ok": True,
                    "error": None if idx == 0 else "Verified via bundled CA store fallback",
                }
        except Exception as exc:
            if idx == 0 and "certificate verify failed" in str(exc).lower():
                continue
            return {
                "id": src["id"],
                "name": src["name"],
                "probe_url": url,
                "dns_ok": dns_ok,
                "http_status": int(getattr(exc, "code", 0) or 0),
                "latency_ms": int((time.monotonic() - t0) * 1000),
                "ok": False,
                "error": str(exc),
            }

    return {
        "id": src["id"],
        "name": src["name"],
        "probe_url": url,
        "dns_ok": dns_ok,
        "http_status": 0,
        "latency_ms": int((time.monotonic() - t0) * 1000),
        "ok": False,
        "error": "Probe did not complete",
    }


def probe_source_connectivity(timeout: float = 7.0) -> list[dict[str, Any]]:
    conn = get_connection()
    try:
        sources = [dict(r) for r in conn.execute("SELECT * FROM sources WHERE enabled = 1 AND is_fixture = 0 ORDER BY name").fetchall()]
    finally:
        conn.close()

    results: list[dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=4, thread_name_prefix="jh-diag") as pool:
        futs = [pool.submit(_probe_single_source, s, timeout) for s in sources]
        for fut in as_completed(futs):
            results.append(fut.result())
    results.sort(key=lambda r: r["name"])
    return results
