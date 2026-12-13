"""Loopback-only HTTP server (127.0.0.1) with CSRF/Origin protection and complete Job Hunter REST API."""

from __future__ import annotations

import base64
import json
import mimetypes
import os
import queue
import secrets
import sqlite3
import threading
import urllib.parse
import uuid
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from jobhunter.classifier import check_role_collision, reclassify_all_vacancies
from jobhunter.collectors import collect_from_source, is_public_destination
from jobhunter.config import DEFAULT_HOST, DEFAULT_PORT, ROLE_CATEGORIES, get_base_resource_dir, get_logs_dir, get_web_dir
from jobhunter.db import (
    create_backup,
    db_transaction,
    get_backups_dir,
    get_connection,
    get_db_path,
    init_db,
    rebuild_fts_index,
    restore_backup_bytes,
    utc_now_iso,
)
from jobhunter.diagnostics import collect_system_diagnostics, probe_source_connectivity
from jobhunter.exporter import export_rows_csv, export_rows_xlsx
from jobhunter.extractor import validate_public_http_url
from jobhunter.ingest import ingest_raw_items
from jobhunter.insights import capture_insight_snapshot, compute_insights
from jobhunter.prompts import build_keyword_analysis_and_prompt
from jobhunter.resume_io import (
    build_tailored_draft,
    export_resume_docx_bytes,
    export_resume_pdf_bytes,
    extract_text_from_docx_bytes,
    extract_text_from_pdf_bytes,
    parse_resume_text,
)
from jobhunter.scheduler import SCHEDULER
from jobhunter.scorer import score_vacancy_against_profile
from jobhunter.search import format_age_ist, format_ist_display, search_vacancies
from jobhunter.windows_integration import open_logs_folder, set_windows_startup, show_desktop_window

CSRF_TOKEN = os.environ.get("JOBHUNTER_CSRF_TOKEN") or secrets.token_urlsafe(32)
HOST_MODE = "browser"
WEBVIEW_DETAIL = "Local web server"


def set_runtime_host_info(host_mode: str, webview_detail: str = "") -> None:
    global HOST_MODE, WEBVIEW_DETAIL
    HOST_MODE = host_mode
    WEBVIEW_DETAIL = webview_detail

_WEB_MIME_TYPES: dict[str, str] = {
    ".html": "text/html; charset=utf-8",
    ".htm": "text/html; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".mjs": "application/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".ico": "image/x-icon",
    ".woff": "font/woff",
    ".woff2": "font/woff2",
    ".txt": "text/plain; charset=utf-8",
}


def _load_settings(conn: sqlite3.Connection) -> dict[str, Any]:
    rows = conn.execute("SELECT key, value_json FROM app_settings").fetchall()
    out: dict[str, Any] = {}
    for r in rows:
        try:
            out[r["key"]] = json.loads(r["value_json"])
        except Exception:
            out[r["key"]] = r["value_json"]
    return out


def _load_profile(conn: sqlite3.Connection) -> dict[str, Any]:
    row = conn.execute("SELECT * FROM candidate_profile WHERE id = 1").fetchone()
    if not row:
        return {"confirmed": False}
    return {
        "confirmed": bool(row["confirmed"]),
        "full_name": row["full_name"],
        "headline": row["headline"],
        "email": row["email"],
        "phone": row["phone"],
        "location": row["location"],
        "work_preferences": json.loads(row["work_preferences_json"] or "{}"),
        "professional_experience": json.loads(row["professional_experience_json"] or "[]"),
        "lab_projects": json.loads(row["lab_projects_json"] or "[]"),
        "skills_verified": json.loads(row["skills_verified_json"] or "[]"),
        "skills_suggested": json.loads(row["skills_suggested_json"] or "[]"),
        "skills_in_progress": json.loads(row["skills_in_progress_json"] or "[]"),
        "certifications": json.loads(row["certifications_json"] or "[]"),
        "role_priorities": json.loads(row["role_priorities_json"] or "{}"),
        "scoring_weights": json.loads(row["scoring_weights_json"] or "{}"),
        "scoring_thresholds": json.loads(row["scoring_thresholds_json"] or "{}"),
        "updated_at": row["updated_at"],
    }


def _serialize_roles(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = conn.execute("SELECT * FROM roles ORDER BY sort_order ASC, name ASC").fetchall()
    out = []
    for r in rows:
        out.append({
            "id": r["id"],
            "name": r["name"],
            "category": r["category"],
            "aliases": json.loads(r["aliases_json"] or "[]"),
            "required_cues": json.loads(r["required_cues_json"] or "[]"),
            "excluded_cues": json.loads(r["excluded_cues_json"] or "[]"),
            "require_ai_evidence": bool(r["require_ai_evidence"]),
            "state": r["state"],
            "is_starter": bool(r["is_starter"]),
            "sort_order": r["sort_order"],
        })
    return out


class JobHunterHandler(BaseHTTPRequestHandler):
    server_version = "JobHunter/1.0"

    def log_message(self, format: str, *args: Any) -> None:
        # Suppress noisy stdout access logs in production/desktop
        return

    def _send_json(self, status: int, payload: Any) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def _send_bytes(self, status: int, content_type: str, data: bytes, filename: str | None = None) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        if filename:
            safe_fn = "".join(c for c in filename if c.isalnum() or c in (".", "-", "_")) or "export"
            self.send_header("Content-Disposition", f'attachment; filename="{safe_fn}"')
        self.end_headers()
        self.wfile.write(data)

    def _read_json_body(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0") or 0)
        if length <= 0 or length > 25_000_000:
            return {}
        raw = self.rfile.read(length)
        return json.loads(raw.decode("utf-8"))

    def _verify_write_security(self) -> bool:
        """Protect write actions from cross-site requests (CSRF token + local Origin check)."""
        token = self.headers.get("X-JobHunter-CSRF", "")
        origin = (self.headers.get("Origin") or "").strip().lower()
        host = (self.headers.get("Host") or "").strip().lower()

        if origin:
            parsed_org = urllib.parse.urlparse(origin)
            org_host = (parsed_org.hostname or "").lower()
            allowed_hosts = {"127.0.0.1", "localhost", host.split(":")[0]}
            # Allow preview proxy host when forwarded
            if org_host not in allowed_hosts and not org_host.endswith(".run.app"):
                self._send_json(HTTPStatus.FORBIDDEN, {"error": "Cross-site origin rejected."})
                return False

        if token != CSRF_TOKEN:
            self._send_json(HTTPStatus.FORBIDDEN, {"error": "Missing or invalid local CSRF token."})
            return False
        return True

    def _serve_static(self, raw_path: str) -> None:
        web_dir = get_web_dir().resolve()
        if not web_dir.is_dir():
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "Bundled UI assets not found."})
            return

        rel = urllib.parse.unquote(raw_path.split("?", 1)[0]).lstrip("/")
        if not rel or rel.endswith("/"):
            rel = "index.html"
        candidate = (web_dir / rel).resolve()
        if not candidate.is_relative_to(web_dir):
            self._send_json(HTTPStatus.FORBIDDEN, {"error": "Path traversal rejected."})
            return
        if not candidate.is_file():
            ext = Path(rel).suffix.lower()
            if rel.startswith("assets/") or ext in _WEB_MIME_TYPES:
                self._send_json(HTTPStatus.NOT_FOUND, {"error": f"Static asset not found: {rel}"})
                return
            candidate = (web_dir / "index.html").resolve()
        if not candidate.is_file():
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "UI index.html missing."})
            return

        ctype = _WEB_MIME_TYPES.get(candidate.suffix.lower())
        if not ctype:
            ctype, _ = mimetypes.guess_type(str(candidate))
        data = candidate.read_bytes()
        self._send_bytes(HTTPStatus.OK, ctype or "application/octet-stream", data)

    def do_GET(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        qs = urllib.parse.parse_qs(parsed.query)

        if path == "/api/ping":
            self._send_json(
                HTTPStatus.OK,
                {
                    "ok": True,
                    "app": "JobHunter",
                    "csrf_token": CSRF_TOKEN,
                    "app_dir": str(get_base_resource_dir().resolve()),
                    "host_mode": HOST_MODE,
                    "webview_detail": WEBVIEW_DETAIL,
                },
            )
            return

        if path == "/api/diagnostics":
            self._send_json(HTTPStatus.OK, collect_system_diagnostics(HOST_MODE, WEBVIEW_DETAIL))
            return

        if path == "/api/stream":
            self._handle_sse()
            return

        if not path.startswith("/api/"):
            self._serve_static(path)
            return

        conn = get_connection()
        try:
            if path == "/api/bootstrap":
                settings = _load_settings(conn)
                roles = _serialize_roles(conn)
                views = [dict(r) for r in conn.execute("SELECT * FROM saved_views ORDER BY is_all_enabled DESC, name ASC").fetchall()]
                profile = _load_profile(conn)
                sources = [dict(r) for r in conn.execute("SELECT * FROM sources WHERE is_fixture = 0 ORDER BY name").fetchall()]
                self._send_json(HTTPStatus.OK, {
                    "csrf_token": CSRF_TOKEN,
                    "host_mode": HOST_MODE,
                    "webview_detail": WEBVIEW_DETAIL,
                    "settings": settings,
                    "roles": roles,
                    "role_categories": ROLE_CATEGORIES,
                    "saved_views": views,
                    "profile": profile,
                    "sources": sources,
                    "scheduler": SCHEDULER.get_status(),
                    "paths": {
                        "db": str(get_db_path()),
                        "logs": str(get_logs_dir()),
                        "backups": str(get_backups_dir()),
                    },
                })
                return

            if path == "/api/jobs":
                filters: dict[str, Any] = {}
                for k, v in qs.items():
                    if k in ("role_ids", "eligibility"):
                        filters[k] = [item for item in v if item]
                    elif k in ("active_only", "india_eligible_only", "browse_all_remote", "strict_filters", "exact_openings_only", "unknown_openings_only", "direct_apply_only", "contact_available", "unapplied_only", "include_demo"):
                        filters[k] = v[0].lower() in ("1", "true", "yes")
                    else:
                        filters[k] = v[0]
                if "active_only" not in filters:
                    filters["active_only"] = True
                if "india_eligible_only" not in filters and not filters.get("browse_all_remote") and not filters.get("eligibility"):
                    filters["india_eligible_only"] = True
                res = search_vacancies(conn, filters)
                res["scheduler"] = SCHEDULER.get_status()
                self._send_json(HTTPStatus.OK, res)
                return

            if path.startswith("/api/jobs/") and len(path.split("/")) == 4:
                vid = path.split("/")[3]
                vac = conn.execute(
                    """
                    SELECT v.*, d.raw_text, d.sections_json, d.word_count, d.is_partial, d.created_at AS revision_created_at
                    FROM vacancies v
                    JOIN description_revisions d ON d.hash = v.current_revision_hash
                    WHERE v.id = ?
                    """,
                    (vid,),
                ).fetchone()
                if not vac:
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": "Vacancy not found"})
                    return
                v_dict = dict(vac)
                v_dict["sections"] = json.loads(v_dict.pop("sections_json") or "{}")
                v_dict["permitted_countries"] = json.loads(v_dict.pop("permitted_countries_json") or "[]")
                v_dict["certifications"] = json.loads(v_dict.pop("certifications_json") or "[]")
                v_dict["posted_ist"] = format_ist_display(v_dict["posted_at"])
                v_dict["first_seen_ist"] = format_ist_display(v_dict["first_seen_at"])
                v_dict["last_verified_ist"] = format_ist_display(v_dict["last_verified_at"])
                v_dict["age_ist"] = format_age_ist(v_dict["posted_at"] or v_dict["first_seen_at"])

                roles = [dict(r) for r in conn.execute(
                    """
                    SELECT vr.*, r.name AS role_name, r.category
                    FROM vacancy_roles vr JOIN roles r ON r.id = vr.role_id
                    WHERE vr.vacancy_id = ?
                    ORDER BY vr.confidence DESC
                    """,
                    (vid,),
                ).fetchall()]
                terms = [dict(r) for r in conn.execute(
                    "SELECT * FROM vacancy_terms WHERE vacancy_id = ? AND revision_hash = ? ORDER BY id ASC",
                    (vid, v_dict["current_revision_hash"]),
                ).fetchall()]
                sources = [dict(r) for r in conn.execute(
                    """
                    SELECT vs.*, s.name AS source_name
                    FROM vacancy_sources vs LEFT JOIN sources s ON s.id = vs.source_id
                    WHERE vs.vacancy_id = ?
                    """,
                    (vid,),
                ).fetchall()]
                contacts = [dict(r) for r in conn.execute("SELECT * FROM vacancy_contacts WHERE vacancy_id = ?", (vid,)).fetchall()]
                revisions = [dict(r) for r in conn.execute(
                    "SELECT DISTINCT vo.revision_hash, vo.observed_at, s.name AS source_name FROM vacancy_observations vo LEFT JOIN sources s ON s.id = vo.source_id WHERE vo.vacancy_id = ? ORDER BY vo.observed_at DESC",
                    (vid,),
                ).fetchall()]
                prompts = [dict(r) for r in conn.execute("SELECT * FROM prompt_versions WHERE vacancy_id = ? ORDER BY copied_at DESC", (vid,)).fetchall()]
                app_events = [dict(r) for r in conn.execute("SELECT * FROM application_events WHERE vacancy_id = ? ORDER BY event_at DESC, id DESC", (vid,)).fetchall()]
                shortlist_row = conn.execute("SELECT * FROM shortlist_entries WHERE vacancy_id = ?", (vid,)).fetchone()
                tailored = [dict(r) for r in conn.execute("SELECT * FROM resume_tailored_versions WHERE vacancy_id = ? ORDER BY updated_at DESC", (vid,)).fetchall()]

                profile = _load_profile(conn)
                score_obj = score_vacancy_against_profile(v_dict, terms, roles, profile)

                self._send_json(HTTPStatus.OK, {
                    "vacancy": v_dict,
                    "matched_roles": roles,
                    "terms": terms,
                    "sources": sources,
                    "contacts": contacts,
                    "revisions": revisions,
                    "prompt_versions": prompts,
                    "application_events": app_events,
                    "shortlist": dict(shortlist_row) if shortlist_row else None,
                    "tailored_versions": tailored,
                    "score": score_obj,
                })
                return

            if path.startswith("/api/jobs/") and path.endswith("/tailor/export"):
                vid = path.split("/")[3]
                fmt = (qs.get("format", ["docx"])[0]).lower()
                row = conn.execute(
                    "SELECT * FROM resume_tailored_versions WHERE vacancy_id = ? ORDER BY updated_at DESC LIMIT 1",
                    (vid,),
                ).fetchone()
                if not row:
                    vac = conn.execute("SELECT * FROM vacancies WHERE id = ?", (vid,)).fetchone()
                    if not vac:
                        self._send_json(HTTPStatus.NOT_FOUND, {"error": "Vacancy not found"})
                        return
                    terms = [dict(r) for r in conn.execute("SELECT * FROM vacancy_terms WHERE vacancy_id = ?", (vid,)).fetchall()]
                    draft = build_tailored_draft(dict(vac), terms, _load_profile(conn))
                else:
                    draft = {
                        "title": row["title"],
                        "summary_text": row["summary_text"],
                        "sections": json.loads(row["sections_json"]),
                    }
                if fmt == "pdf":
                    pdf_bytes = export_resume_pdf_bytes(draft)
                    self._send_bytes(HTTPStatus.OK, "application/pdf", pdf_bytes, f"resume_{vid}.pdf")
                else:
                    docx_bytes = export_resume_docx_bytes(draft)
                    self._send_bytes(
                        HTTPStatus.OK,
                        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                        docx_bytes,
                        f"resume_{vid}.docx",
                    )
                return

            if path == "/api/roles":
                self._send_json(HTTPStatus.OK, {"roles": _serialize_roles(conn), "categories": ROLE_CATEGORIES})
                return

            if path == "/api/views":
                views = [dict(r) for r in conn.execute("SELECT * FROM saved_views ORDER BY is_all_enabled DESC, name ASC").fetchall()]
                self._send_json(HTTPStatus.OK, {"views": views})
                return

            if path == "/api/aliases":
                rows = [dict(r) for r in conn.execute("SELECT * FROM alias_dictionary ORDER BY canonical ASC, term ASC").fetchall()]
                self._send_json(HTTPStatus.OK, {"aliases": rows})
                return

            if path == "/api/sources":
                rows = [dict(r) for r in conn.execute("SELECT * FROM sources WHERE is_fixture = 0 ORDER BY name ASC").fetchall()]
                runs = [dict(r) for r in conn.execute("SELECT * FROM crawl_runs ORDER BY started_at DESC LIMIT 10").fetchall()]
                self._send_json(HTTPStatus.OK, {"sources": rows, "recent_runs": runs, "scheduler": SCHEDULER.get_status()})
                return

            if path == "/api/refresh/status":
                self._send_json(HTTPStatus.OK, SCHEDULER.get_status())
                return

            if path == "/api/insights":
                include_demo = qs.get("include_demo", ["false"])[0].lower() in ("1", "true")
                india_only = qs.get("india_eligible_only", ["true"])[0].lower() in ("1", "true")
                role_ids = [r for r in qs.get("role_ids", []) if r]
                window_days = int(qs.get("window_days", ["30"])[0])
                data = compute_insights(conn, include_demo=include_demo, role_ids=role_ids or None, india_eligible_only=india_only, window_days=window_days)
                self._send_json(HTTPStatus.OK, data)
                return

            if path == "/api/insights/snapshots":
                rows = [dict(r) for r in conn.execute("SELECT id, title, trigger_type, filter_scope_json, summary_text, source_coverage_json, metrics_json, created_at FROM insight_snapshots ORDER BY created_at DESC LIMIT 30").fetchall()]
                self._send_json(HTTPStatus.OK, {"snapshots": rows})
                return

            if path == "/api/profile":
                self._send_json(HTTPStatus.OK, {"profile": _load_profile(conn)})
                return

            if path == "/api/resume/documents":
                rows = [dict(r) for r in conn.execute("SELECT * FROM resume_documents ORDER BY created_at DESC").fetchall()]
                self._send_json(HTTPStatus.OK, {"documents": rows})
                return

            if path == "/api/shortlist":
                rows = [dict(r) for r in conn.execute(
                    """
                    SELECT se.*, v.title, v.employer, v.location_display, v.work_mode, v.india_eligibility,
                           v.eligibility_wording, v.salary_text, v.openings_count, v.openings_wording,
                           v.posted_at, v.first_seen_at, v.status AS employer_status, v.apply_url, v.original_listing_url
                    FROM shortlist_entries se
                    JOIN vacancies v ON v.id = se.vacancy_id
                    WHERE se.dismissed = 0
                    ORDER BY se.score DESC, se.updated_at DESC
                    """
                ).fetchall()]
                for r in rows:
                    r["posted_ist"] = format_ist_display(r["posted_at"])
                self._send_json(HTTPStatus.OK, {"items": rows})
                return

            if path == "/api/applications":
                entries = [dict(r) for r in conn.execute(
                    """
                    SELECT se.*, v.title, v.employer, v.location_display, v.india_eligibility, v.status AS employer_status,
                           v.apply_url, v.original_listing_url, v.deadline_at
                    FROM shortlist_entries se
                    JOIN vacancies v ON v.id = se.vacancy_id
                    WHERE se.dismissed = 0
                    ORDER BY se.updated_at DESC
                    """
                ).fetchall()]
                events = [dict(r) for r in conn.execute("SELECT * FROM application_events ORDER BY event_at DESC, id DESC LIMIT 100").fetchall()]
                self._send_json(HTTPStatus.OK, {"items": entries, "events": events})
                return

            if path == "/api/settings":
                self._send_json(HTTPStatus.OK, {
                    "settings": _load_settings(conn),
                    "paths": {"db": str(get_db_path()), "logs": str(get_logs_dir()), "backups": str(get_backups_dir())},
                })
                return

            if path == "/api/backup/download":
                bpath = create_backup(reason="download")
                data = bpath.read_bytes()
                self._send_bytes(HTTPStatus.OK, "application/octet-stream", data, bpath.name)
                return

            self._send_json(HTTPStatus.NOT_FOUND, {"error": "Endpoint not found"})
        finally:
            conn.close()

    def do_POST(self) -> None:
        if not self._verify_write_security():
            return
        self._handle_write("POST")

    def do_PUT(self) -> None:
        if not self._verify_write_security():
            return
        self._handle_write("PUT")

    def do_PATCH(self) -> None:
        if not self._verify_write_security():
            return
        self._handle_write("PATCH")

    def do_DELETE(self) -> None:
        if not self._verify_write_security():
            return
        self._handle_write("DELETE")

    def _handle_write(self, method: str) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        body = self._read_json_body() if method in ("POST", "PUT", "PATCH") else {}

        if path == "/api/refresh":
            role_ids = body.get("role_ids")
            run_id = SCHEDULER.trigger_refresh(trigger_type="manual", role_ids=role_ids)
            self._send_json(HTTPStatus.OK, {"run_id": run_id, "scheduler": SCHEDULER.get_status()})
            return

        if path == "/api/refresh/cancel":
            cancelled = SCHEDULER.cancel_current_run()
            self._send_json(HTTPStatus.OK, {"cancelled": cancelled, "scheduler": SCHEDULER.get_status()})
            return

        if path == "/api/refresh/pause":
            paused = bool(body.get("paused", not SCHEDULER.is_paused()))
            SCHEDULER.set_paused(paused)
            self._send_json(HTTPStatus.OK, {"paused": paused, "scheduler": SCHEDULER.get_status()})
            return

        if path == "/api/diagnostics/probe":
            probes = probe_source_connectivity(timeout=7.0)
            self._send_json(
                HTTPStatus.OK,
                {
                    "diagnostics": collect_system_diagnostics(HOST_MODE, WEBVIEW_DETAIL),
                    "probes": probes,
                },
            )
            return

        if path == "/api/system/focus":
            focused = show_desktop_window()
            self._send_json(HTTPStatus.OK, {"focused": focused, "host_mode": HOST_MODE})
            return

        if path == "/api/system/open-logs":
            ok, msg = open_logs_folder()
            self._send_json(HTTPStatus.OK, {"ok": ok, "path": msg})
            return

        if path == "/api/system/rebuild-index":
            with db_transaction() as conn:
                count = rebuild_fts_index(conn)
            self._send_json(HTTPStatus.OK, {"rebuilt_count": count})
            return

        if path == "/api/backup/restore":
            raw_b64 = body.get("data_base64") or ""
            if not raw_b64:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "No backup data provided."})
                return
            try:
                raw_bytes = base64.b64decode(raw_b64)
            except Exception:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Invalid base64 payload."})
                return
            ok, msg = restore_backup_bytes(raw_bytes)
            self._send_json(HTTPStatus.OK if ok else HTTPStatus.BAD_REQUEST, {"ok": ok, "message": msg})
            return

        if path == "/api/jobs/export":
            fmt = str(body.get("format") or "csv").lower()
            filters = body.get("filters") or {"active_only": True, "india_eligible_only": True}
            conn = get_connection()
            try:
                res = search_vacancies(conn, filters)
            finally:
                conn.close()
            headers = [
                "Vacancy ID", "Title", "Employer", "Location", "Work Mode", "India Eligibility",
                "Openings", "Openings Wording", "Salary", "Posted (IST)", "Match Score", "Bucket", "Apply / Listing URL",
            ]
            rows = [
                [
                    it["id"], it["title"], it["employer"], it["location_display"], it["work_mode"],
                    it["eligibility_wording"], it["openings_count"] if it["openings_count"] is not None else "Unknown",
                    it["openings_wording"], it["salary_text"], it["posted_ist"],
                    it["score"]["score"] if it["score"]["score"] is not None else "Profile needed",
                    it["score"]["bucket"], it["apply_url"] or it["original_listing_url"],
                ]
                for it in res["items"]
            ]
            if fmt == "xlsx":
                self._send_bytes(HTTPStatus.OK, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", export_rows_xlsx("Jobs", headers, rows), "jobhunter_jobs.xlsx")
            else:
                self._send_bytes(HTTPStatus.OK, "text/csv; charset=utf-8", export_rows_csv(headers, rows), "jobhunter_jobs.csv")
            return

        if path == "/api/shortlist/export":
            fmt = str(body.get("format") or "csv").lower()
            conn = get_connection()
            try:
                items = [dict(r) for r in conn.execute(
                    """
                    SELECT se.*, v.title, v.employer, v.location_display, v.india_eligibility, v.openings_count,
                           v.openings_wording, v.salary_text, v.status AS employer_status, v.apply_url, v.original_listing_url
                    FROM shortlist_entries se JOIN vacancies v ON v.id = se.vacancy_id
                    WHERE se.dismissed = 0 ORDER BY se.score DESC
                    """
                ).fetchall()]
            finally:
                conn.close()
            headers = ["Vacancy ID", "Title", "Employer", "Location", "Eligibility", "Openings", "Salary", "Score", "Bucket", "Stage", "Employer Status", "Notes", "URL"]
            rows = [
                [
                    it["vacancy_id"], it["title"], it["employer"], it["location_display"], it["india_eligibility"],
                    it["openings_count"] if it["openings_count"] is not None else it["openings_wording"],
                    it["salary_text"] or "Not published", it["score"], it["bucket"], it["stage"],
                    it["employer_status"], it["notes"], it["apply_url"] or it["original_listing_url"],
                ]
                for it in items
            ]
            if fmt == "xlsx":
                self._send_bytes(HTTPStatus.OK, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", export_rows_xlsx("Shortlist", headers, rows), "jobhunter_shortlist.xlsx")
            else:
                self._send_bytes(HTTPStatus.OK, "text/csv; charset=utf-8", export_rows_csv(headers, rows), "jobhunter_shortlist.csv")
            return

        if path == "/api/insights/export":
            fmt = str(body.get("format") or "csv").lower()
            role_ids = body.get("role_ids") or None
            india_only = bool(body.get("india_eligible_only", True))
            conn = get_connection()
            try:
                ins = compute_insights(conn, role_ids=role_ids, india_eligible_only=india_only)
            finally:
                conn.close()
            headers = ["Role", "Category", "State", "Active Postings", "Confirmed Openings", "Unknown Openings", "New 24h", "New 7d", "Closures", "India Remote %"]
            rows = [
                [
                    r["role_name"], r["category"], r["state"], r["active_postings"], r["confirmed_openings"],
                    r["unknown_openings_postings"], r["new_24h"], r["new_7d"], r["closures"], r["india_remote_share_pct"],
                ]
                for r in ins["demand_by_role"]
            ]
            if fmt == "xlsx":
                self._send_bytes(HTTPStatus.OK, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", export_rows_xlsx("Insights", headers, rows), "jobhunter_insights.xlsx")
            else:
                self._send_bytes(HTTPStatus.OK, "text/csv; charset=utf-8", export_rows_csv(headers, rows), "jobhunter_insights.csv")
            return

        with db_transaction() as conn:
            if path == "/api/roles/check-collision":
                title = str(body.get("name") or "")
                aliases = body.get("aliases") or []
                collisions = check_role_collision(conn, title, aliases)
                self._send_json(HTTPStatus.OK, {"collisions": collisions})
                return

            if path == "/api/roles":
                name = str(body.get("name") or "").strip()
                if not name:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Role title is required."})
                    return
                category = str(body.get("category") or "Cloud").strip()
                aliases = [str(a).strip() for a in (body.get("aliases") or []) if str(a).strip()]
                req_cues = [str(c).strip().lower() for c in (body.get("required_cues") or []) if str(c).strip()]
                excl_cues = [str(c).strip().lower() for c in (body.get("excluded_cues") or []) if str(c).strip()]
                resolution = str(body.get("collision_resolution") or "distinct")  # 'distinct' | 'merge_alias'
                merge_target_id = body.get("merge_target_role_id")

                if resolution == "merge_alias" and merge_target_id:
                    target = conn.execute("SELECT * FROM roles WHERE id = ?", (merge_target_id,)).fetchone()
                    if not target:
                        self._send_json(HTTPStatus.NOT_FOUND, {"error": "Merge target role not found."})
                        return
                    existing_aliases = json.loads(target["aliases_json"] or "[]")
                    merged = list(dict.fromkeys(existing_aliases + [name] + aliases))
                    now = utc_now_iso()
                    conn.execute("UPDATE roles SET aliases_json = ?, updated_at = ? WHERE id = ?", (json.dumps(merged), now, merge_target_id))
                    reclassified = reclassify_all_vacancies(conn)
                    SCHEDULER.notify_external_batch(source_name=f"Role merged: {name}")
                    self._send_json(HTTPStatus.OK, {"merged_into": merge_target_id, "reclassified": reclassified, "roles": _serialize_roles(conn)})
                    return

                # Ensure unique role name if distinct override chosen
                if conn.execute("SELECT 1 FROM roles WHERE LOWER(name) = ?", (name.lower(),)).fetchone():
                    self._send_json(HTTPStatus.CONFLICT, {"error": f"Role '{name}' already exists."})
                    return

                rid = f"role-{uuid.uuid4().hex[:8]}"
                now = utc_now_iso()
                max_order = conn.execute("SELECT COALESCE(MAX(sort_order), 17) FROM roles").fetchone()[0]
                require_ai = 1 if category == "AI" else 0
                conn.execute(
                    """
                    INSERT INTO roles (id, name, category, aliases_json, required_cues_json, excluded_cues_json, require_ai_evidence, state, is_starter, sort_order, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, 'enabled', 0, ?, ?, ?)
                    """,
                    (rid, name, category, json.dumps(aliases), json.dumps(req_cues), json.dumps(excl_cues), require_ai, int(max_order) + 1, now, now),
                )
                conn.execute(
                    "INSERT INTO role_revisions (role_id, snapshot_json, changed_at) VALUES (?, ?, ?)",
                    (rid, json.dumps({"id": rid, "name": name, "category": category, "aliases": aliases, "required_cues": req_cues}), now),
                )
                reclassified = reclassify_all_vacancies(conn)
                SCHEDULER.notify_external_batch(source_name=f"Role added: {name}")
                if body.get("save_and_search", True):
                    SCHEDULER.trigger_refresh(trigger_type="role_added")
                self._send_json(HTTPStatus.CREATED, {"role_id": rid, "reclassified": reclassified, "roles": _serialize_roles(conn)})
                return

            if path.startswith("/api/roles/") and method in ("PATCH", "PUT"):
                rid = path.split("/")[3]
                row = conn.execute("SELECT * FROM roles WHERE id = ?", (rid,)).fetchone()
                if not row:
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": "Role not found"})
                    return
                name = str(body.get("name", row["name"])).strip()
                category = str(body.get("category", row["category"])).strip()
                aliases = body.get("aliases", json.loads(row["aliases_json"] or "[]"))
                req_cues = body.get("required_cues", json.loads(row["required_cues_json"] or "[]"))
                excl_cues = body.get("excluded_cues", json.loads(row["excluded_cues_json"] or "[]"))
                state = str(body.get("state", row["state"]))
                if state not in ("enabled", "paused", "archived"):
                    state = row["state"]
                now = utc_now_iso()
                conn.execute(
                    """
                    UPDATE roles SET name = ?, category = ?, aliases_json = ?, required_cues_json = ?,
                        excluded_cues_json = ?, state = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (name, category, json.dumps(aliases), json.dumps(req_cues), json.dumps(excl_cues), state, now, rid),
                )
                conn.execute(
                    "INSERT INTO role_revisions (role_id, snapshot_json, changed_at) VALUES (?, ?, ?)",
                    (rid, json.dumps({"name": name, "state": state, "aliases": aliases}), now),
                )
                reclassified = reclassify_all_vacancies(conn)
                SCHEDULER.notify_external_batch(source_name=f"Role updated: {name}")
                self._send_json(HTTPStatus.OK, {"reclassified": reclassified, "roles": _serialize_roles(conn)})
                return

            if path == "/api/views":
                vid = body.get("id") or f"view-{uuid.uuid4().hex[:8]}"
                now = utc_now_iso()
                conn.execute(
                    """
                    INSERT OR REPLACE INTO saved_views (id, name, is_all_enabled, role_ids_json, filters_json, sort_by, sort_dir, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        vid,
                        str(body.get("name") or "Saved Search"),
                        1 if body.get("is_all_enabled") else 0,
                        json.dumps(body.get("role_ids") or []),
                        json.dumps(body.get("filters") or {}),
                        str(body.get("sort_by") or "posted_at"),
                        str(body.get("sort_dir") or "desc"),
                        now,
                        now,
                    ),
                )
                views = [dict(r) for r in conn.execute("SELECT * FROM saved_views ORDER BY is_all_enabled DESC, name ASC").fetchall()]
                self._send_json(HTTPStatus.OK, {"view_id": vid, "views": views})
                return

            if path.startswith("/api/views/") and method == "DELETE":
                vid = path.split("/")[3]
                if vid == "view-all-enabled":
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Cannot delete default All enabled roles view."})
                    return
                conn.execute("DELETE FROM saved_views WHERE id = ?", (vid,))
                self._send_json(HTTPStatus.OK, {"deleted": vid})
                return

            if path == "/api/aliases":
                term = str(body.get("term") or "").strip().lower()
                canonical = str(body.get("canonical") or "").strip()
                term_type = str(body.get("term_type") or "skill").strip()
                if not term or not canonical:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Both term and canonical name are required."})
                    return
                conn.execute(
                    "INSERT OR REPLACE INTO alias_dictionary (term, canonical, term_type, updated_at) VALUES (?, ?, ?, ?)",
                    (term, canonical, term_type, utc_now_iso()),
                )
                self._send_json(HTTPStatus.OK, {"saved": True})
                return

            if path.startswith("/api/aliases/") and method == "DELETE":
                term = urllib.parse.unquote(path.split("/")[3]).lower()
                conn.execute("DELETE FROM alias_dictionary WHERE term = ?", (term,))
                self._send_json(HTTPStatus.OK, {"deleted": term})
                return

            if path == "/api/sources":
                url = str(body.get("base_url") or "").strip()
                name = str(body.get("name") or "").strip()
                ok, reason = is_public_destination(url)
                if not ok:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": reason})
                    return
                sid = f"src-{uuid.uuid4().hex[:8]}"
                conn.execute(
                    """
                    INSERT INTO sources (id, name, adapter_type, base_url, enabled, is_fixture, cadence_minutes, config_json)
                    VALUES (?, ?, ?, ?, 1, 0, ?, ?)
                    """,
                    (sid, name or urllib.parse.urlparse(url).netloc, str(body.get("adapter_type") or "custom_html"), url, int(body.get("cadence_minutes") or 30), json.dumps(body.get("config") or {})),
                )
                self._send_json(HTTPStatus.CREATED, {"source_id": sid})
                return

            if path.startswith("/api/sources/") and path.endswith("/test"):
                sid = path.split("/")[3]
                src = conn.execute("SELECT * FROM sources WHERE id = ?", (sid,)).fetchone()
                if not src:
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": "Source not found"})
                    return
                res = collect_from_source(dict(src), timeout=10.0)
                preview_items = res.get("items", [])[:5]
                if body.get("ingest") and res["status"] in ("ok",):
                    raw_items = res.get("items") or []
                    counts = ingest_raw_items(conn, raw_items)
                    res["ingested"] = counts
                    SCHEDULER.notify_external_batch(
                        source_name=src["name"],
                        added=counts["added"],
                        changed=counts["changed"],
                        added_ids=counts.get("added_ids"),
                        changed_ids=counts.get("changed_ids"),
                        preview_items=raw_items[:4],
                    )
                self._send_json(HTTPStatus.OK, {"status": res["status"], "http_status": res.get("http_status"), "count": len(res.get("items") or []), "error": res.get("error"), "parser_warning": res.get("parser_warning"), "preview": [{"title": i.get("title"), "employer": i.get("employer"), "location": i.get("location")} for i in preview_items]})
                return

            if path.startswith("/api/sources/") and method in ("PATCH", "PUT"):
                sid = path.split("/")[3]
                src = conn.execute("SELECT * FROM sources WHERE id = ?", (sid,)).fetchone()
                if not src:
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": "Source not found"})
                    return
                enabled = 1 if body.get("enabled", bool(src["enabled"])) else 0
                cadence = int(body.get("cadence_minutes", src["cadence_minutes"]))
                name = str(body.get("name", src["name"]))
                conn.execute("UPDATE sources SET enabled = ?, cadence_minutes = ?, name = ? WHERE id = ?", (enabled, max(5, cadence), name, sid))
                self._send_json(HTTPStatus.OK, {"updated": sid})
                return

            if path.startswith("/api/sources/") and method == "DELETE":
                sid = path.split("/")[3]
                conn.execute("DELETE FROM sources WHERE id = ?", (sid,))
                self._send_json(HTTPStatus.OK, {"deleted": sid})
                return

            if path == "/api/insights/snapshots":
                snap = capture_insight_snapshot(conn, trigger_type="manual", title=str(body.get("title") or "Saved Market Report"), filter_scope=body.get("filter_scope"))
                self._send_json(HTTPStatus.CREATED, snap)
                return

            if path == "/api/profile" and method in ("PUT", "POST"):
                now = utc_now_iso()
                conn.execute(
                    """
                    UPDATE candidate_profile SET
                        confirmed = ?, full_name = ?, headline = ?, email = ?, phone = ?, location = ?,
                        work_preferences_json = ?, professional_experience_json = ?, lab_projects_json = ?,
                        skills_verified_json = ?, skills_suggested_json = ?, skills_in_progress_json = ?,
                        certifications_json = ?, role_priorities_json = ?, scoring_weights_json = ?,
                        scoring_thresholds_json = ?, updated_at = ?
                    WHERE id = 1
                    """,
                    (
                        1 if body.get("confirmed", True) else 0,
                        str(body.get("full_name") or ""),
                        str(body.get("headline") or ""),
                        str(body.get("email") or ""),
                        str(body.get("phone") or ""),
                        str(body.get("location") or "India"),
                        json.dumps(body.get("work_preferences") or {}),
                        json.dumps(body.get("professional_experience") or []),
                        json.dumps(body.get("lab_projects") or []),
                        json.dumps(body.get("skills_verified") or []),
                        json.dumps(body.get("skills_suggested") or []),
                        json.dumps(body.get("skills_in_progress") or []),
                        json.dumps(body.get("certifications") or []),
                        json.dumps(body.get("role_priorities") or {}),
                        json.dumps(body.get("scoring_weights") or {}),
                        json.dumps(body.get("scoring_thresholds") or {}),
                        now,
                    ),
                )
                self._send_json(HTTPStatus.OK, {"profile": _load_profile(conn)})
                return

            if path == "/api/resume/import":
                fmt = str(body.get("format") or "text").lower()
                filename = str(body.get("filename") or "pasted_resume.txt")
                raw_text = str(body.get("text") or "")
                if fmt == "docx" and body.get("data_base64"):
                    raw_text = extract_text_from_docx_bytes(base64.b64decode(body["data_base64"]))
                elif fmt == "pdf" and body.get("data_base64"):
                    raw_text = extract_text_from_pdf_bytes(base64.b64decode(body["data_base64"]))

                parsed_doc = parse_resume_text(raw_text)
                doc_id = f"res-{uuid.uuid4().hex[:8]}"
                now = utc_now_iso()
                conn.execute(
                    "INSERT INTO resume_documents (id, filename, format, original_text, parsed_json, is_master, created_at) VALUES (?, ?, ?, ?, ?, 1, ?)",
                    (doc_id, filename, fmt, raw_text, json.dumps(parsed_doc), now),
                )
                self._send_json(HTTPStatus.OK, {"document_id": doc_id, "original_text": raw_text, "parsed": parsed_doc})
                return

            if path.startswith("/api/jobs/") and path.endswith("/keywords"):
                vid = path.split("/")[3]
                if body.get("save_selections"):
                    vac = conn.execute("SELECT current_revision_hash FROM vacancies WHERE id = ?", (vid,)).fetchone()
                    if vac:
                        conn.execute(
                            "INSERT OR REPLACE INTO vacancy_keyword_selections (vacancy_id, revision_hash, selections_json, updated_at) VALUES (?, ?, ?, ?)",
                            (vid, vac["current_revision_hash"], json.dumps({"selected": body.get("selected") or {}, "evidence_status": body.get("evidence_status") or {}}), utc_now_iso()),
                        )
                analysis = build_keyword_analysis_and_prompt(
                    conn,
                    vid,
                    active_query=str(body.get("active_query") or ""),
                    required_kw=str(body.get("required_kw") or ""),
                    preferred_kw=str(body.get("preferred_kw") or ""),
                    include_approved_resume=bool(body.get("include_approved_resume", True)),
                    manual_overrides={"selected": body["selected"], "evidence_status": body.get("evidence_status") or {}} if "selected" in body else None,
                )
                self._send_json(HTTPStatus.OK, analysis)
                return

            if path.startswith("/api/jobs/") and path.endswith("/prompts"):
                vid = path.split("/")[3]
                vac = conn.execute("SELECT current_revision_hash FROM vacancies WHERE id = ?", (vid,)).fetchone()
                if not vac:
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": "Vacancy not found"})
                    return
                pid = f"prm-{uuid.uuid4().hex[:10]}"
                conn.execute(
                    """
                    INSERT INTO prompt_versions (id, vacancy_id, revision_hash, prompt_type, prompt_text, filter_context_json, coverage_numerator, coverage_denominator, copied_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        pid, vid, vac["current_revision_hash"], str(body.get("prompt_type") or "ats"),
                        str(body.get("prompt_text") or ""), json.dumps(body.get("filter_context") or {}),
                        int(body.get("coverage_numerator") or 0), int(body.get("coverage_denominator") or 0), utc_now_iso(),
                    ),
                )
                self._send_json(HTTPStatus.CREATED, {"prompt_id": pid})
                return

            if path.startswith("/api/jobs/") and path.endswith("/tailor"):
                vid = path.split("/")[3]
                vac = conn.execute("SELECT * FROM vacancies WHERE id = ?", (vid,)).fetchone()
                if not vac:
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": "Vacancy not found"})
                    return
                if body.get("draft"):
                    d = body["draft"]
                    tid = d.get("id") or f"tailor-{uuid.uuid4().hex[:8]}"
                    now = utc_now_iso()
                    conn.execute(
                        """
                        INSERT OR REPLACE INTO resume_tailored_versions (id, vacancy_id, revision_hash, title, summary_text, sections_json, changes_json, coverage_before, coverage_after, created_at, updated_at)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, COALESCE((SELECT created_at FROM resume_tailored_versions WHERE id = ?), ?), ?)
                        """,
                        (
                            tid, vid, vac["current_revision_hash"], d.get("title") or vac["title"],
                            d.get("summary_text") or "", json.dumps(d.get("sections") or {}),
                            json.dumps(d.get("changes") or []), d.get("coverage_before") or "0/0",
                            d.get("coverage_after") or "0/0", tid, now, now,
                        ),
                    )
                    self._send_json(HTTPStatus.OK, {"id": tid, "saved": True})
                    return
                terms = [dict(r) for r in conn.execute("SELECT * FROM vacancy_terms WHERE vacancy_id = ?", (vid,)).fetchall()]
                draft = build_tailored_draft(dict(vac), terms, _load_profile(conn))
                self._send_json(HTTPStatus.OK, draft)
                return

            if path == "/api/shortlist":
                vid = str(body.get("vacancy_id") or "")
                if not vid:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": "vacancy_id required"})
                    return
                now = utc_now_iso()
                conn.execute(
                    """
                    INSERT INTO shortlist_entries (vacancy_id, bucket, score, stage, notes, shortlisted_at, updated_at, dismissed)
                    VALUES (?, ?, ?, ?, ?, ?, ?, 0)
                    ON CONFLICT(vacancy_id) DO UPDATE SET
                        bucket = excluded.bucket, score = excluded.score, dismissed = 0,
                        notes = CASE WHEN excluded.notes != '' THEN excluded.notes ELSE shortlist_entries.notes END,
                        updated_at = excluded.updated_at
                    """,
                    (vid, str(body.get("bucket") or "review"), float(body.get("score") or 0.0), str(body.get("stage") or "shortlisted"), str(body.get("notes") or ""), now, now),
                )
                conn.execute(
                    "INSERT INTO application_events (vacancy_id, stage, notes, event_at) VALUES (?, ?, ?, ?)",
                    (vid, "shortlisted", str(body.get("notes") or "Added to shortlist"), now),
                )
                self._send_json(HTTPStatus.OK, {"shortlisted": vid})
                return

            if path == "/api/shortlist/suggested":
                action = str(body.get("action") or "save")  # 'save' | 'dismiss'
                items = body.get("items") or []
                now = utc_now_iso()
                for it in items:
                    vid = it.get("vacancy_id")
                    if not vid:
                        continue
                    if action == "dismiss":
                        conn.execute(
                            """
                            INSERT INTO shortlist_entries (vacancy_id, bucket, score, stage, notes, shortlisted_at, updated_at, dismissed)
                            VALUES (?, ?, ?, 'shortlisted', '', ?, ?, 1)
                            ON CONFLICT(vacancy_id) DO UPDATE SET dismissed = 1, updated_at = excluded.updated_at
                            """,
                            (vid, it.get("bucket", "review"), float(it.get("score") or 0.0), now, now),
                        )
                    else:
                        conn.execute(
                            """
                            INSERT OR IGNORE INTO shortlist_entries (vacancy_id, bucket, score, stage, notes, shortlisted_at, updated_at, dismissed)
                            VALUES (?, ?, ?, 'shortlisted', '', ?, ?, 0)
                            """,
                            (vid, it.get("bucket", "review"), float(it.get("score") or 0.0), now, now),
                        )
                self._send_json(HTTPStatus.OK, {"processed": len(items), "action": action})
                return

            if path.startswith("/api/shortlist/") and method in ("PATCH", "PUT"):
                vid = path.split("/")[3]
                now = utc_now_iso()
                row = conn.execute("SELECT * FROM shortlist_entries WHERE vacancy_id = ?", (vid,)).fetchone()
                if not row:
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": "Shortlist entry not found"})
                    return
                stage = str(body.get("stage", row["stage"]))
                notes = str(body.get("notes", row["notes"]))
                dismissed = 1 if body.get("dismissed", bool(row["dismissed"])) else 0
                conn.execute("UPDATE shortlist_entries SET stage = ?, notes = ?, dismissed = ?, updated_at = ? WHERE vacancy_id = ?", (stage, notes, dismissed, now, vid))
                if stage != row["stage"] or body.get("notes") is not None:
                    conn.execute("INSERT INTO application_events (vacancy_id, stage, notes, event_at) VALUES (?, ?, ?, ?)", (vid, stage, notes, now))
                self._send_json(HTTPStatus.OK, {"updated": vid})
                return

            if path.startswith("/api/applications/") and path.endswith("/event"):
                vid = path.split("/")[3]
                stage = str(body.get("stage") or "applied")
                notes = str(body.get("notes") or "")
                now = utc_now_iso()
                conn.execute(
                    """
                    INSERT INTO shortlist_entries (vacancy_id, bucket, score, stage, notes, shortlisted_at, updated_at, dismissed)
                    VALUES (?, 'apply_now', 0, ?, ?, ?, ?, 0)
                    ON CONFLICT(vacancy_id) DO UPDATE SET stage = excluded.stage, notes = excluded.notes, updated_at = excluded.updated_at, dismissed = 0
                    """,
                    (vid, stage, notes, now, now),
                )
                conn.execute("INSERT INTO application_events (vacancy_id, stage, notes, event_at) VALUES (?, ?, ?, ?)", (vid, stage, notes, now))
                self._send_json(HTTPStatus.OK, {"recorded": True})
                return

            if path == "/api/settings" and method in ("PUT", "POST"):
                now = utc_now_iso()
                allowed_settings = (
                    "theme",
                    "refresh_interval_minutes",
                    "refresh_paused",
                    "startup_at_signin",
                    "close_to_tray",
                    "preferred_hours_ist",
                    "notifications_enabled",
                    "quiet_hours_ist",
                    "notify_min_score",
                    "default_location_filter",
                    "default_sort_by",
                    "default_sort_dir",
                )
                for key in allowed_settings:
                    if key in body:
                        conn.execute("INSERT OR REPLACE INTO app_settings (key, value_json, updated_at) VALUES (?, ?, ?)", (key, json.dumps(body[key]), now))
                if "refresh_paused" in body:
                    SCHEDULER.set_paused(bool(body["refresh_paused"]))
                if "startup_at_signin" in body:
                    set_windows_startup(bool(body["startup_at_signin"]))
                self._send_json(HTTPStatus.OK, {"settings": _load_settings(conn)})
                return

            self._send_json(HTTPStatus.NOT_FOUND, {"error": "Endpoint not found"})


    def _handle_sse(self) -> None:
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache, no-transform")
        self.send_header("Connection", "keep-alive")
        self.send_header("X-Accel-Buffering", "no")
        self.end_headers()

        sub_q = SCHEDULER.subscribe()
        try:
            init_payload = json.dumps({"scheduler": SCHEDULER.get_status()}, ensure_ascii=False)
            self.wfile.write(f"event: status\ndata: {init_payload}\n\n".encode("utf-8"))
            self.wfile.flush()

            while not SCHEDULER._stop_event.is_set():
                try:
                    msg = sub_q.get(timeout=12.0)
                    ev = str(msg.get("event") or "status")
                    data = json.dumps(msg.get("data") or {}, ensure_ascii=False)
                    self.wfile.write(f"event: {ev}\ndata: {data}\n\n".encode("utf-8"))
                    self.wfile.flush()
                    if ev == "shutdown":
                        break
                except queue.Empty:
                    self.wfile.write(b": keepalive\n\n")
                    self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
            pass
        finally:
            SCHEDULER.unsubscribe(sub_q)


class _LoopbackHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def create_server(host: str = DEFAULT_HOST, port: int = DEFAULT_PORT) -> ThreadingHTTPServer:
    init_db()
    # Bind strictly to loopback 127.0.0.1
    return _LoopbackHTTPServer((host, port), JobHunterHandler)
