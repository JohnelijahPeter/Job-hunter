"""Public HTML, JSON-LD, RSS, and ATS collectors with SSRF protection, robots.txt checks, and rate limiting."""

from __future__ import annotations

import ipaddress
import json
import re
import socket
import ssl
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import urllib.robotparser
import xml.etree.ElementTree as ET
from typing import Any, Callable

from jobhunter.extractor import strip_html_to_text, validate_public_http_url

USER_AGENT = "JobHunterDesktop/1.0 (+local-personal-search; respects-robots)"
_DOMAIN_TIMESTAMPS: dict[str, float] = {}
_DOMAIN_LOCK = threading.Lock()
_ROBOTS_CACHE: dict[str, tuple[float, urllib.robotparser.RobotFileParser | None]] = {}


def is_public_destination(url: str) -> tuple[bool, str]:
    """Validate URL is public HTTP(S) and does not resolve to loopback/private/link-local addresses."""
    clean = validate_public_http_url(url)
    if not clean:
        return False, "Only public http:// or https:// URLs are permitted."
    parsed = urllib.parse.urlparse(clean)
    host = (parsed.hostname or "").strip().lower()
    if not host or host in ("localhost", "localhost.localdomain"):
        return False, "Loopback destinations are blocked."
    try:
        infos = socket.getaddrinfo(host, parsed.port or (443 if parsed.scheme == "https" else 80), proto=socket.IPPROTO_TCP)
    except socket.gaierror:
        # Host unreachable / offline — let HTTP layer handle cleanly as network error
        return True, ""
    for info in infos:
        ip_str = info[4][0]
        try:
            ip_obj = ipaddress.ip_address(ip_str)
            if ip_obj.is_private or ip_obj.is_loopback or ip_obj.is_link_local or ip_obj.is_reserved or ip_obj.is_multicast:
                return False, f"Non-public IP address blocked ({ip_str})."
        except ValueError:
            return False, "Invalid destination IP."
    return True, ""


class _SafeRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req: urllib.request.Request, fp: Any, code: int, msg: str, headers: Any, newurl: str) -> urllib.request.Request | None:
        resolved = urllib.parse.urljoin(req.full_url, newurl)
        ok, reason = is_public_destination(resolved)
        if not ok:
            raise urllib.error.URLError(f"Blocked unsafe redirect: {reason}")
        return super().redirect_request(req, fp, code, msg, headers, resolved)


def _build_https_opener(use_certifi: bool = False) -> urllib.request.OpenerDirector:
    ctx = ssl.create_default_context()
    if use_certifi:
        try:
            import certifi  # type: ignore

            ctx = ssl.create_default_context(cafile=certifi.where())
        except Exception:
            pass
    return urllib.request.build_opener(_SafeRedirectHandler(), urllib.request.HTTPSHandler(context=ctx))


_OPENER = _build_https_opener(use_certifi=False)
_CERTIFI_OPENER = _build_https_opener(use_certifi=True)


def _wait_domain_rate_limit(domain: str, min_interval_sec: float = 0.8) -> None:
    with _DOMAIN_LOCK:
        last = _DOMAIN_TIMESTAMPS.get(domain, 0.0)
        now = time.monotonic()
        wait = min_interval_sec - (now - last)
        if wait > 0:
            time.sleep(min(wait, 2.0))
        _DOMAIN_TIMESTAMPS[domain] = time.monotonic()


def check_robots_allowed(url: str, timeout: float = 5.0) -> tuple[bool, str]:
    parsed = urllib.parse.urlparse(url)
    origin = f"{parsed.scheme}://{parsed.netloc}"
    now = time.monotonic()
    cached = _ROBOTS_CACHE.get(origin)
    if cached and (now - cached[0]) < 3600:
        rp = cached[1]
        if rp is None:
            return True, "robots_unavailable"
        allowed = rp.can_fetch(USER_AGENT, url)
        return allowed, "allowed" if allowed else "disallowed_by_robots"

    robots_url = f"{origin}/robots.txt"
    rp = urllib.robotparser.RobotFileParser()
    try:
        req = urllib.request.Request(robots_url, headers={"User-Agent": USER_AGENT})
        with _OPENER.open(req, timeout=timeout) as resp:
            raw = resp.read(256_000).decode("utf-8", errors="replace")
        rp.parse(raw.splitlines())
        _ROBOTS_CACHE[origin] = (now, rp)
        allowed = rp.can_fetch(USER_AGENT, url)
        return allowed, "allowed" if allowed else "disallowed_by_robots"
    except Exception:
        _ROBOTS_CACHE[origin] = (now, None)
        return True, "robots_unavailable"


def fetch_url(url: str, timeout: float = 12.0, retries: int = 1, respect_robots: bool = True) -> tuple[int, str, str]:
    """
    Fetch a public HTTP(S) URL safely with redirect validation, TLS cert fallback, rate limiting, and bounded backoff.
    Returns (http_status, final_url, body_text).
    """
    ok, reason = is_public_destination(url)
    if not ok:
        raise ValueError(reason)

    if respect_robots:
        allowed, rstatus = check_robots_allowed(url)
        if not allowed:
            raise PermissionError(f"Blocked by robots.txt ({rstatus})")

    domain = urllib.parse.urlparse(url).netloc.lower()
    last_exc: Exception | None = None
    active_opener = _OPENER
    for attempt in range(retries + 1):
        _wait_domain_rate_limit(domain)
        try:
            req = urllib.request.Request(
                url,
                headers={
                    "User-Agent": USER_AGENT,
                    "Accept": "application/json, text/html, application/rss+xml, application/xml;q=0.9, */*;q=0.8",
                },
            )
            with active_opener.open(req, timeout=timeout) as resp:
                status = getattr(resp, "status", 200)
                final_url = resp.geturl()
                # Re-validate final URL after redirects
                ok_final, reason_final = is_public_destination(final_url)
                if not ok_final:
                    raise ValueError(reason_final)
                raw = resp.read(12_000_000)
                charset = resp.headers.get_content_charset() or "utf-8"
                return int(status), final_url, raw.decode(charset, errors="replace")
        except urllib.error.HTTPError as exc:
            if exc.code in (403, 429):
                raise PermissionError(f"Access barrier HTTP {exc.code}") from exc
            if exc.code == 404:
                raise FileNotFoundError("HTTP 404 Not Found") from exc
            last_exc = exc
        except (ssl.SSLError, urllib.error.URLError) as exc:
            if "certificate verify failed" in str(exc).lower() and active_opener is _OPENER:
                active_opener = _CERTIFI_OPENER
            last_exc = exc
        except Exception as exc:
            last_exc = exc
        if attempt < retries:
            time.sleep(0.7 * (attempt + 1))

    raise RuntimeError(str(last_exc or "Fetch failed"))


def _matches_any_role_keyword(text: str, keywords: list[str]) -> bool:
    if not keywords:
        return True
    low = (text or "").lower()
    return any(k.lower() in low for k in keywords)


def _emit_chunked(
    items: list[dict[str, Any]],
    label: str | None,
    on_batch: Callable[[list[dict[str, Any]], str | None], None] | None,
    cancel_event: threading.Event | None = None,
    chunk_size: int = 20,
) -> None:
    if not on_batch or not items:
        return
    for idx in range(0, len(items), chunk_size):
        if cancel_event and cancel_event.is_set():
            break
        batch = items[idx : idx + chunk_size]
        if batch:
            on_batch(batch, label)


def _is_india_or_remote_loc(loc: str) -> bool:
    low = (loc or "").lower()
    if re.search(r"\bindia\b|\bremote\b", low):
        return True
    return any(
        re.search(rf"\b{c}\b", low)
        for c in ("bengaluru", "bangalore", "chennai", "hyderabad", "pune", "mumbai", "gurugram", "gurgaon", "noida", "delhi", "kolkata", "kochi")
    )


def collect_from_source(
    source: dict[str, Any],
    role_keywords: list[str] | None = None,
    timeout: float = 12.0,
    on_batch: Callable[[list[dict[str, Any]], str | None], None] | None = None,
    cancel_event: threading.Event | None = None,
    on_progress: Callable[[str, int, int], None] | None = None,
) -> dict[str, Any]:
    """
    Execute a public collection for a configured source.
    Streams parsed items via `on_batch(batch_items, sub_label)` and stage updates via `on_progress(detail, done, total)`.
    Returns {status: 'ok'|'zero'|'blocked'|'error'|'parser_warning', http_status, items: [...], error, parser_warning, robots_status, streamed: bool}.
    """
    adapter = source.get("adapter_type", "custom_html")
    base_url = source.get("base_url", "")
    config = source.get("config") or source.get("config_json") or {}
    if isinstance(config, str):
        try:
            config = json.loads(config)
        except Exception:
            config = {}

    items: list[dict[str, Any]] = []
    warnings: list[str] = []
    streamed = False
    kw_seeds = [
        "network", "firewall", "azure", "cloud", "kubernetes", "terraform", "ansible",
        "netdevops", "ai", "genai", "llm", "mlops", "security", "infrastructure", "platform",
    ]
    if role_keywords:
        kw_seeds = list(set(kw_seeds + [k.lower() for k in role_keywords if k]))

    host_label = urllib.parse.urlparse(base_url).netloc or base_url

    def _prog(detail: str, done: int = 0, total: int = 1) -> None:
        if on_progress:
            try:
                on_progress(detail, done, total)
            except Exception:
                pass

    try:
        if adapter == "remoteok":
            _prog(f"Fetching {host_label} feed...", 0, 1)
            status, _, body = fetch_url(base_url, timeout=timeout, respect_robots=False)
            data = json.loads(body)
            if not isinstance(data, list):
                return {"status": "parser_warning", "http_status": status, "items": [], "parser_warning": "Unexpected RemoteOK payload shape", "robots_status": "allowed", "streamed": False}
            _prog(f"Filtering matching roles from {host_label}...", 1, 1)
            for row in data:
                if cancel_event and cancel_event.is_set():
                    break
                if not isinstance(row, dict) or not row.get("position"):
                    continue
                title = str(row.get("position", ""))
                desc_html = str(row.get("description", ""))
                tags = " ".join(str(t) for t in (row.get("tags") or []))
                if not _matches_any_role_keyword(f"{title} {tags}", kw_seeds):
                    continue
                loc = str(row.get("location") or "Worldwide Remote")
                items.append({
                    "source_id": source["id"],
                    "source_url": str(row.get("url") or f"https://remoteok.com/remote-jobs/{row.get('id')}"),
                    "apply_url": str(row.get("apply_url") or row.get("url") or ""),
                    "direct_apply_available": bool(row.get("apply_url")),
                    "requisition_id": str(row.get("id") or ""),
                    "title": title,
                    "employer": str(row.get("company") or "Not published"),
                    "location": loc,
                    "work_mode": "remote",
                    "salary_text": f"${row.get('salary_min')}-${row.get('salary_max')}" if row.get("salary_min") else "",
                    "posted_at": str(row.get("date") or ""),
                    "raw_html": desc_html,
                })
            if on_batch and items:
                _emit_chunked(items, source.get("name"), on_batch, cancel_event=cancel_event)
                streamed = True
            return {"status": "ok" if items else "zero", "http_status": status, "items": items, "robots_status": "allowed", "streamed": streamed}

        if adapter == "remotive":
            _prog(f"Fetching {host_label} API...", 0, 1)
            status, _, body = fetch_url(base_url, timeout=timeout, respect_robots=False)
            data = json.loads(body)
            jobs = data.get("jobs") if isinstance(data, dict) else None
            if not isinstance(jobs, list):
                return {"status": "parser_warning", "http_status": status, "items": [], "parser_warning": "Unexpected Remotive payload", "robots_status": "allowed", "streamed": False}
            _prog(f"Filtering {min(len(jobs), 180)} Remotive jobs...", 1, 1)
            for row in jobs[:180]:
                if cancel_event and cancel_event.is_set():
                    break
                title = str(row.get("title") or "")
                cat = str(row.get("category") or "")
                tags = " ".join(str(t) for t in (row.get("tags") or []))
                if not _matches_any_role_keyword(f"{title} {cat} {tags}", kw_seeds):
                    continue
                items.append({
                    "source_id": source["id"],
                    "source_url": str(row.get("url") or ""),
                    "apply_url": str(row.get("url") or ""),
                    "direct_apply_available": True,
                    "requisition_id": str(row.get("id") or ""),
                    "title": title,
                    "employer": str(row.get("company_name") or "Not published"),
                    "location": str(row.get("candidate_required_location") or "Worldwide Remote"),
                    "work_mode": "remote",
                    "employment_type": str(row.get("job_type") or ""),
                    "salary_text": str(row.get("salary") or ""),
                    "posted_at": str(row.get("publication_date") or ""),
                    "raw_html": str(row.get("description") or ""),
                })
            if on_batch and items:
                _emit_chunked(items, source.get("name"), on_batch, cancel_event=cancel_event)
                streamed = True
            return {"status": "ok" if items else "zero", "http_status": status, "items": items, "robots_status": "allowed", "streamed": streamed}

        if adapter == "arbeitnow":
            _prog(f"Fetching {host_label} API...", 0, 1)
            status, _, body = fetch_url(base_url, timeout=timeout, respect_robots=False)
            data = json.loads(body)
            jobs = data.get("data") if isinstance(data, dict) else None
            if not isinstance(jobs, list):
                return {"status": "parser_warning", "http_status": status, "items": [], "parser_warning": "Unexpected Arbeitnow payload", "robots_status": "allowed", "streamed": False}
            _prog(f"Filtering {min(len(jobs), 120)} Arbeitnow jobs...", 1, 1)
            for row in jobs[:120]:
                if cancel_event and cancel_event.is_set():
                    break
                title = str(row.get("title") or "")
                tags = " ".join(str(t) for t in (row.get("tags") or []))
                if not _matches_any_role_keyword(f"{title} {tags}", kw_seeds):
                    continue
                is_rem = bool(row.get("remote"))
                loc = str(row.get("location") or ("Remote" if is_rem else "Not published"))
                items.append({
                    "source_id": source["id"],
                    "source_url": str(row.get("url") or ""),
                    "apply_url": str(row.get("url") or ""),
                    "requisition_id": str(row.get("slug") or ""),
                    "title": title,
                    "employer": str(row.get("company_name") or "Not published"),
                    "location": loc,
                    "work_mode": "remote" if is_rem else "unknown",
                    "posted_at": str(row.get("created_at") or ""),
                    "raw_html": str(row.get("description") or ""),
                })
            if on_batch and items:
                _emit_chunked(items, source.get("name"), on_batch, cancel_event=cancel_event)
                streamed = True
            return {"status": "ok" if items else "zero", "http_status": status, "items": items, "robots_status": "allowed", "streamed": streamed}

        if adapter == "weworkremotely":
            _prog(f"Fetching {host_label} RSS...", 0, 1)
            status, _, body = fetch_url(base_url, timeout=timeout, respect_robots=True)
            root = ET.fromstring(body)
            _prog(f"Parsing RSS items from {host_label}...", 1, 1)
            for item in root.findall("./channel/item")[:100]:
                if cancel_event and cancel_event.is_set():
                    break
                title_full = (item.findtext("title") or "").strip()
                link = (item.findtext("link") or "").strip()
                desc = (item.findtext("description") or "").strip()
                pub = (item.findtext("pubDate") or "").strip()
                region = (item.findtext("region") or "Worldwide Remote").strip()
                employer = "Not published"
                title = title_full
                if ":" in title_full:
                    emp_part, title_part = title_full.split(":", 1)
                    employer = emp_part.strip()
                    title = title_part.strip()
                if not _matches_any_role_keyword(f"{title} {desc[:300]}", kw_seeds):
                    continue
                items.append({
                    "source_id": source["id"],
                    "source_url": link,
                    "apply_url": link,
                    "title": title,
                    "employer": employer,
                    "location": region or "Worldwide Remote",
                    "work_mode": "remote",
                    "posted_at": pub,
                    "raw_html": desc,
                })
            if on_batch and items:
                _emit_chunked(items, source.get("name"), on_batch, cancel_event=cancel_event)
                streamed = True
            return {"status": "ok" if items else "zero", "http_status": status, "items": items, "robots_status": "allowed", "streamed": streamed}

        if adapter == "greenhouse_multi":
            boards = config.get("boards") or []
            any_ok = False
            last_status = 200
            streamed = bool(on_batch)
            total_boards = max(1, len(boards))
            for idx, slug in enumerate(boards, start=1):
                if cancel_event and cancel_event.is_set():
                    break
                board_name = slug.replace("-", " ").title()
                _prog(f"Querying {board_name} ({idx}/{len(boards)})", idx - 1, total_boards)
                url = f"{base_url.rstrip('/')}/{slug}/jobs?content=true"
                try:
                    st, _, body = fetch_url(url, timeout=timeout, respect_robots=False)
                    last_status = st
                    any_ok = True
                    data = json.loads(body)
                    board_items: list[dict[str, Any]] = []
                    for job in data.get("jobs", []):
                        title = str(job.get("title") or "")
                        loc = str((job.get("location") or {}).get("name") or "")
                        if not _is_india_or_remote_loc(loc):
                            continue
                        if not _matches_any_role_keyword(title, kw_seeds):
                            continue
                        board_items.append({
                            "source_id": source["id"],
                            "source_url": str(job.get("absolute_url") or ""),
                            "apply_url": str(job.get("absolute_url") or ""),
                            "direct_apply_available": True,
                            "requisition_id": str(job.get("id") or ""),
                            "title": title,
                            "employer": board_name,
                            "location": loc,
                            "posted_at": str(job.get("updated_at") or ""),
                            "raw_html": str(job.get("content") or ""),
                        })
                    _prog(f"Checked {board_name}: {len(board_items)} matches", idx, total_boards)
                    if board_items:
                        items.extend(board_items)
                        if on_batch:
                            on_batch(board_items, f"{source.get('name')} · {board_name}")
                except Exception as exc:
                    warnings.append(f"{slug}: {exc}")
                    _prog(f"{board_name} error", idx, total_boards)
            if not any_ok and warnings:
                return {"status": "error", "http_status": 0, "items": [], "error": "; ".join(warnings[:3]), "robots_status": "allowed", "streamed": streamed}
            return {"status": "ok" if items else "zero", "http_status": last_status, "items": items, "parser_warning": "; ".join(warnings) if warnings else None, "robots_status": "allowed", "streamed": streamed}

        if adapter == "lever_multi":
            boards = config.get("boards") or []
            any_ok = False
            last_status = 200
            streamed = bool(on_batch)
            total_boards = max(1, len(boards))
            for idx, slug in enumerate(boards, start=1):
                if cancel_event and cancel_event.is_set():
                    break
                board_name = slug.replace("-", " ").title()
                _prog(f"Querying {board_name} ({idx}/{len(boards)})", idx - 1, total_boards)
                url = f"{base_url.rstrip('/')}/{slug}?mode=json"
                try:
                    st, _, body = fetch_url(url, timeout=timeout, respect_robots=False)
                    last_status = st
                    any_ok = True
                    postings = json.loads(body)
                    if not isinstance(postings, list):
                        _prog(f"Checked {board_name}: 0 matches", idx, total_boards)
                        continue
                    board_items: list[dict[str, Any]] = []
                    for job in postings:
                        title = str(job.get("text") or "")
                        cats = job.get("categories") or {}
                        loc = str(cats.get("location") or "")
                        if not _is_india_or_remote_loc(loc):
                            continue
                        if not _matches_any_role_keyword(title, kw_seeds):
                            continue
                        board_items.append({
                            "source_id": source["id"],
                            "source_url": str(job.get("hostedUrl") or ""),
                            "apply_url": str(job.get("applyUrl") or job.get("hostedUrl") or ""),
                            "direct_apply_available": bool(job.get("applyUrl")),
                            "requisition_id": str(job.get("id") or ""),
                            "title": title,
                            "employer": board_name,
                            "location": loc,
                            "work_mode": str(job.get("workplaceType") or ""),
                            "department": str(cats.get("department") or "Not published"),
                            "employment_type": str(cats.get("commitment") or ""),
                            "posted_at": str(job.get("createdAt") or ""),
                            "raw_html": str(job.get("description") or "") + "\n" + "\n".join(str(l.get("content") or "") for l in (job.get("lists") or [])),
                        })
                    _prog(f"Checked {board_name}: {len(board_items)} matches", idx, total_boards)
                    if board_items:
                        items.extend(board_items)
                        if on_batch:
                            on_batch(board_items, f"{source.get('name')} · {board_name}")
                except Exception as exc:
                    warnings.append(f"{slug}: {exc}")
                    _prog(f"{board_name} error", idx, total_boards)
            if not any_ok and warnings:
                return {"status": "error", "http_status": 0, "items": [], "error": "; ".join(warnings[:3]), "robots_status": "allowed", "streamed": streamed}
            return {"status": "ok" if items else "zero", "http_status": last_status, "items": items, "parser_warning": "; ".join(warnings) if warnings else None, "robots_status": "allowed", "streamed": streamed}

        if adapter == "ashby_multi":
            boards = config.get("boards") or []
            any_ok = False
            last_status = 200
            streamed = bool(on_batch)
            total_boards = max(1, len(boards))
            for idx, slug in enumerate(boards, start=1):
                if cancel_event and cancel_event.is_set():
                    break
                board_name = slug.replace("-", " ").title()
                _prog(f"Querying {board_name} ({idx}/{len(boards)})", idx - 1, total_boards)
                url = f"{base_url.rstrip('/')}/{slug}"
                try:
                    st, _, body = fetch_url(url, timeout=timeout, respect_robots=False)
                    last_status = st
                    any_ok = True
                    data = json.loads(body)
                    board_items: list[dict[str, Any]] = []
                    for job in data.get("jobs", []):
                        title = str(job.get("title") or "")
                        loc = str(job.get("location") or "")
                        if not _is_india_or_remote_loc(loc):
                            continue
                        if not _matches_any_role_keyword(title, kw_seeds):
                            continue
                        board_items.append({
                            "source_id": source["id"],
                            "source_url": str(job.get("jobUrl") or ""),
                            "apply_url": str(job.get("applyUrl") or job.get("jobUrl") or ""),
                            "direct_apply_available": True,
                            "requisition_id": str(job.get("id") or ""),
                            "title": title,
                            "employer": board_name,
                            "location": loc,
                            "work_mode": "remote" if job.get("isRemote") else "",
                            "department": str(job.get("department") or "Not published"),
                            "employment_type": str(job.get("employmentType") or ""),
                            "posted_at": str(job.get("publishedAt") or ""),
                            "raw_html": str(job.get("descriptionHtml") or job.get("descriptionPlain") or ""),
                        })
                    _prog(f"Checked {board_name}: {len(board_items)} matches", idx, total_boards)
                    if board_items:
                        items.extend(board_items)
                        if on_batch:
                            on_batch(board_items, f"{source.get('name')} · {board_name}")
                except Exception as exc:
                    warnings.append(f"{slug}: {exc}")
                    _prog(f"{board_name} error", idx, total_boards)
            if not any_ok and warnings:
                return {"status": "error", "http_status": 0, "items": [], "error": "; ".join(warnings[:3]), "robots_status": "allowed", "streamed": streamed}
            return {"status": "ok" if items else "zero", "http_status": last_status, "items": items, "parser_warning": "; ".join(warnings) if warnings else None, "robots_status": "allowed", "streamed": streamed}

        # Generic custom public HTML career page + JSON-LD + relative link discovery
        _prog(f"Fetching career page {host_label}...", 0, 1)
        status, final_url, body = fetch_url(base_url, timeout=timeout, respect_robots=True)
        text, json_lds, links = strip_html_to_text(body)
        if json_lds:
            for ld in json_lds:
                items.append({
                    "source_id": source["id"],
                    "source_url": str(ld.get("url") or final_url),
                    "apply_url": str(ld.get("url") or final_url),
                    "direct_apply_available": True,
                    "title": str(ld.get("title") or "Untitled Role"),
                    "employer": str((ld.get("hiringOrganization") or {}).get("name") or source.get("name") or "Not published"),
                    "posted_at": str(ld.get("datePosted") or ""),
                    "raw_html": str(ld.get("description") or body),
                })
            if on_batch and items:
                _emit_chunked(items, source.get("name"), on_batch, cancel_event=cancel_event)
                streamed = True
            return {"status": "ok", "http_status": status, "items": items, "robots_status": "allowed", "streamed": streamed}

        # Discover job detail links from listing page (limit to 8 per page)
        detail_urls: list[str] = []
        seen_urls: set[str] = set()
        for href, label in links:
            abs_url = urllib.parse.urljoin(final_url, href)
            if abs_url in seen_urls or not validate_public_http_url(abs_url):
                continue
            low_comb = f"{abs_url} {label}".lower()
            if any(p in low_comb for p in ("/job", "/jobs/", "/careers/", "/opening", "/position", "gh_jid=")):
                seen_urls.add(abs_url)
                detail_urls.append(abs_url)
        if not detail_urls and not text:
            return {"status": "parser_warning", "http_status": status, "items": [], "parser_warning": "No JobPosting JSON-LD or recognizable job links found.", "robots_status": "allowed", "streamed": False}

        streamed = bool(on_batch)
        target_details = detail_urls[:8]
        for idx, durl in enumerate(target_details, start=1):
            if cancel_event and cancel_event.is_set():
                break
            _prog(f"Checking job page {idx}/{len(target_details)} on {host_label}", idx - 1, max(1, len(target_details)))
            try:
                dst, dfinal, dbody = fetch_url(durl, timeout=timeout, respect_robots=True)
                dtext, d_lds, _ = strip_html_to_text(dbody)
                parsed_item: dict[str, Any] | None = None
                if d_lds:
                    ld = d_lds[0]
                    parsed_item = {
                        "source_id": source["id"],
                        "source_url": dfinal,
                        "apply_url": str(ld.get("url") or dfinal),
                        "title": str(ld.get("title") or "Job Opening"),
                        "employer": str((ld.get("hiringOrganization") or {}).get("name") or source.get("name")),
                        "posted_at": str(ld.get("datePosted") or ""),
                        "raw_html": str(ld.get("description") or dbody),
                    }
                elif len(dtext.split()) >= 25:
                    first_line = next((ln for ln in dtext.splitlines() if 4 <= len(ln) <= 95), "Job Opening")
                    parsed_item = {
                        "source_id": source["id"],
                        "source_url": dfinal,
                        "apply_url": dfinal,
                        "title": first_line,
                        "employer": source.get("name") or "Not published",
                        "raw_html": dbody,
                    }
                if parsed_item:
                    items.append(parsed_item)
                    if on_batch:
                        on_batch([parsed_item], source.get("name"))
                _prog(f"Checked job page {idx}/{len(target_details)}", idx, max(1, len(target_details)))
            except Exception:
                continue

        return {
            "status": "ok" if items else "zero",
            "http_status": status,
            "items": items,
            "robots_status": "allowed",
            "streamed": streamed,
        }
    except PermissionError as exc:
        return {"status": "blocked", "http_status": 403, "items": [], "error": str(exc), "robots_status": "blocked", "streamed": streamed}
    except Exception as exc:
        return {"status": "error", "http_status": 0, "items": [], "error": str(exc), "robots_status": "error", "streamed": streamed}
