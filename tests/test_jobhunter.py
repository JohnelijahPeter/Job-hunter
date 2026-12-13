"""Comprehensive automated acceptance test suite for Job Hunter."""

from __future__ import annotations

import json
import os
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

# Isolate test database before importing jobhunter modules
_TMP_DIR = tempfile.TemporaryDirectory()
os.environ["JOBHUNTER_DATA_DIR"] = _TMP_DIR.name

from jobhunter.classifier import check_role_collision, reclassify_all_vacancies  # noqa: E402
from jobhunter.collectors import is_public_destination  # noqa: E402
from jobhunter.db import (  # noqa: E402
    create_backup,
    db_transaction,
    get_connection,
    get_db_path,
    init_db,
    restore_backup_bytes,
)
from jobhunter.exporter import export_rows_csv, export_rows_xlsx  # noqa: E402
from jobhunter.ingest import ingest_raw_items  # noqa: E402
from jobhunter.insights import capture_insight_snapshot, compute_insights  # noqa: E402
from jobhunter.prompts import build_keyword_analysis_and_prompt  # noqa: E402
from jobhunter.resume_io import (  # noqa: E402
    build_tailored_draft,
    export_resume_docx_bytes,
    export_resume_pdf_bytes,
    extract_text_from_docx_bytes,
    extract_text_from_pdf_bytes,
)
from jobhunter.search import search_vacancies  # noqa: E402
from jobhunter.server import CSRF_TOKEN, create_server  # noqa: E402


class JobHunterAcceptanceTests(unittest.TestCase):
    def setUp(self) -> None:
        dbp = get_db_path()
        if dbp.exists():
            dbp.unlink()
        init_db(dbp)

    def test_01_fresh_install_defaults_and_16_roles(self) -> None:
        conn = get_connection()
        try:
            theme = json.loads(conn.execute("SELECT value_json FROM app_settings WHERE key='theme'").fetchone()["value_json"])
            self.assertEqual(theme, "dark")
            enabled_roles = conn.execute("SELECT * FROM roles WHERE state='enabled'").fetchall()
            paused_roles = conn.execute("SELECT * FROM roles WHERE state='paused'").fetchall()
            self.assertEqual(len(enabled_roles), 16)
            self.assertEqual(len(paused_roles), 1)
            self.assertEqual(paused_roles[0]["name"], "Security Engineer")
            prof = conn.execute("SELECT * FROM candidate_profile WHERE id=1").fetchone()
            self.assertEqual(prof["confirmed"], 0)
        finally:
            conn.close()

    def test_02_add_platform_engineer_collision_pause_and_snapshot_history(self) -> None:
        with db_transaction() as conn:
            # Check collision against "Cloud Infrastructure Engineer" alias ("Cloud Platform Engineer")
            collisions = check_role_collision(conn, "Cloud Platform Engineer")
            self.assertEqual(len(collisions), 1)
            self.assertEqual(collisions[0]["role_name"], "Cloud Infrastructure Engineer")

            # Add Platform Engineer as distinct 17th enabled role
            conn.execute(
                """
                INSERT INTO roles (id, name, category, aliases_json, required_cues_json, excluded_cues_json, require_ai_evidence, state, is_starter, sort_order, created_at, updated_at)
                VALUES ('role-platform-eng', 'Platform Engineer', 'Cloud', '["Internal Platform Engineer"]', '["kubernetes", "terraform"]', '[]', 0, 'enabled', 0, 18, '2026-12-01T00:00:00Z', '2026-12-01T00:00:00Z')
                """
            )
            ingest_raw_items(conn, [
                {
                    "source_id": "test-src",
                    "source_url": "https://example.com/jobs/plat-1",
                    "title": "Platform Engineer",
                    "employer": "Acme Cloud India",
                    "location": "Bengaluru, India",
                    "posted_at": "2026-12-10T10:00:00Z",
                    "description_text": "Responsibilities:\n- Build Kubernetes and Terraform developer platforms in India.\nRequirements:\n- 4+ years experience with Kubernetes, Terraform, and CI/CD.",
                }
            ])
            reclassify_all_vacancies(conn)
            enabled_cnt = conn.execute("SELECT COUNT(*) FROM roles WHERE state='enabled'").fetchone()[0]
            self.assertEqual(enabled_cnt, 17)

            snap = capture_insight_snapshot(conn, trigger_type="test", title="With 17 Roles")
            self.assertEqual(len(snap["metrics"]["demand_by_role"]), 18)  # 17 enabled + 1 paused optional preset

            # Pause Platform Engineer -> 16 enabled roles, while historical snapshot keeps its original metrics
            conn.execute("UPDATE roles SET state='paused' WHERE id='role-platform-eng'")
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM roles WHERE state='enabled'").fetchone()[0], 16)
            saved_snap = conn.execute("SELECT metrics_json FROM insight_snapshots WHERE id=?", (snap["id"],)).fetchone()
            self.assertEqual(len(json.loads(saved_snap["metrics_json"])["demand_by_role"]), 18)

    def test_03_sorting_deduplication_openings_and_india_eligibility(self) -> None:
        with db_transaction() as conn:
            ingest_raw_items(conn, [
                # Posting 1 syndicated across two sources, 5 openings
                {
                    "source_id": "src-a",
                    "source_url": "https://board-a.example.com/jobs/101",
                    "apply_url": "https://careers.zoho.example.com/apply/101",
                    "requisition_id": "REQ-500",
                    "title": "Azure Network Engineer",
                    "employer": "Zoho Cloud",
                    "location": "Chennai, India",
                    "posted_at": "2026-12-08T08:00:00Z",
                    "description_text": "Hiring 5 openings for Azure Network Engineer in Chennai. Requirements: VNet, ExpressRoute, Azure Firewall, VPN troubleshooting, 3+ years experience. Founded 20 years ago.",
                },
                {
                    "source_id": "src-b",
                    "source_url": "https://board-b.example.com/jobs/101-dup",
                    "requisition_id": "REQ-500",
                    "title": "Azure Network Engineer",
                    "employer": "Zoho Cloud",
                    "location": "Chennai, India",
                    "posted_at": "2026-12-09T08:00:00Z",
                    "description_text": "Hiring 5 openings for Azure Network Engineer in Chennai. Requirements: VNet, ExpressRoute, Azure Firewall, VPN troubleshooting.",
                },
                # Posting 2: newly discovered older job, undisclosed headcount
                {
                    "source_id": "src-a",
                    "source_url": "https://board-a.example.com/jobs/102",
                    "title": "Cloud Network Engineer",
                    "employer": "FreshTech",
                    "location": "Remote - Worldwide",
                    "posted_at": "2026-11-25T08:00:00Z",
                    "description_text": "Worldwide remote Cloud Network Engineer. Requirements: Terraform, Ansible, VPN troubleshooting, BGP.",
                },
                # Posting 3: undated job
                {
                    "source_id": "src-a",
                    "source_url": "https://board-a.example.com/jobs/103",
                    "title": "Network Security Engineer",
                    "employer": "SecNet India",
                    "location": "Hyderabad, India (Hybrid)",
                    "description_text": "Firewall policy, Cisco Meraki, VPN, network segmentation.",
                },
                # Posting 4: US-only remote (must be excluded from default India-eligible results)
                {
                    "source_id": "src-a",
                    "source_url": "https://board-a.example.com/jobs/104",
                    "title": "Network Engineer",
                    "employer": "USCorp",
                    "location": "Remote - US Only",
                    "posted_at": "2026-12-11T08:00:00Z",
                    "description_text": "Must be located in United States. Routing, switching, SD-WAN.",
                },
            ])

        conn = get_connection()
        try:
            res = search_vacancies(conn, {"active_only": True, "india_eligible_only": True, "sort_by": "posted_at", "sort_dir": "desc"})
            # 3 India-eligible unique postings (US-only excluded, syndicated REQ-500 deduplicated)
            self.assertEqual(res["total_postings"], 3)
            self.assertEqual(res["confirmed_openings"], 5)
            self.assertEqual(res["unknown_openings_postings"], 2)
            # Default newest-first sorting with undated last
            self.assertEqual(res["items"][0]["employer"], "Zoho Cloud")
            self.assertEqual(res["items"][1]["employer"], "FreshTech")
            self.assertEqual(res["items"][2]["employer"], "SecNet India")
            self.assertIsNone(res["items"][2]["posted_at"])
            # Experience ignored "Founded 20 years ago" and parsed 3+ years
            self.assertEqual(res["items"][0]["experience_min"], 3.0)
            # Dual role match kept on overlapping Azure Network Engineer posting
            matched_names = {r["role_name"] for r in res["items"][0]["matched_roles"]}
            self.assertIn("Azure Network Engineer", matched_names)
            # Ascending sort still keeps undated last
            res_asc = search_vacancies(conn, {"active_only": True, "india_eligible_only": True, "sort_by": "posted_at", "sort_dir": "asc"})
            self.assertEqual(res_asc["items"][0]["employer"], "FreshTech")
            self.assertEqual(res_asc["items"][2]["employer"], "SecNet India")

            # Field-specific query test from prompt
            qres = search_vacancies(conn, {
                "active_only": True,
                "india_eligible_only": True,
                "q": 'tools:Terraform OR Ansible skills:"VPN troubleshooting" -internship',
            })
            self.assertEqual(qres["total_postings"], 1)
            self.assertEqual(qres["items"][0]["employer"], "FreshTech")

            # CSV & XLSX export test
            csv_bytes = export_rows_csv(["Title"], [[it["title"]] for it in res["items"]])
            self.assertIn(b"Azure Network Engineer", csv_bytes)
            xlsx_bytes = export_rows_xlsx("Jobs", ["Title"], [[it["title"]] for it in res["items"]])
            self.assertTrue(xlsx_bytes.startswith(b"PK"))
        finally:
            conn.close()

    def test_04_ats_prompts_isolation_and_resume_docx_pdf_roundtrip(self) -> None:
        with db_transaction() as conn:
            ingest_raw_items(conn, [
                {
                    "source_id": "src-a",
                    "source_url": "https://example.com/j1",
                    "title": "Network Security Engineer",
                    "employer": "AlphaNet",
                    "location": "Chennai, India",
                    "description_text": "Required:\n- Manage Cisco Meraki, VPN troubleshooting, and Firewall Governance.\nPreferred:\n- Terraform.",
                },
                {
                    "source_id": "src-a",
                    "source_url": "https://example.com/j2",
                    "title": "AI Engineer",
                    "employer": "BetaAI",
                    "location": "Remote - India",
                    "description_text": "Required:\n- Build RAG pipelines, LLM evaluations, and PyTorch model workflows.",
                },
            ])
            # Confirm starter profile with personal contact info
            conn.execute(
                """
                UPDATE candidate_profile SET confirmed=1, full_name='Vignesh R', email='private@example.com', phone='+91-9876543210',
                    skills_verified_json='[{"name":"Cisco Meraki","category":"platform"},{"name":"VPN","category":"skill"},{"name":"Firewall Governance","category":"skill"}]'
                WHERE id=1
                """
            )

        conn = get_connection()
        try:
            vacs = conn.execute("SELECT id, title FROM vacancies ORDER BY title").fetchall()
            ai_id = next(v["id"] for v in vacs if v["title"] == "AI Engineer")
            net_id = next(v["id"] for v in vacs if v["title"] == "Network Security Engineer")

            p1 = build_keyword_analysis_and_prompt(conn, net_id, active_query="Cisco Meraki")
            p2 = build_keyword_analysis_and_prompt(conn, ai_id, active_query="RAG")

            self.assertIn("AlphaNet", p1["prompt_text"])
            self.assertNotIn("BetaAI", p1["prompt_text"])
            self.assertIn("BetaAI", p2["prompt_text"])
            self.assertNotIn("AlphaNet", p2["prompt_text"])
            # Personal contact omitted from copied prompts by default
            self.assertNotIn("private@example.com", p1["prompt_text"])
            # Unsupported skills stay missing in AI job
            ai_missing = [t["employer_phrase"] for t in p2["terms"] if t["evidence_status"] == "missing"]
            self.assertTrue(len(ai_missing) >= 1)

            # Local resume tailor & single-column DOCX / selectable PDF export + reading order check
            vac_net = dict(conn.execute("SELECT * FROM vacancies WHERE id=?", (net_id,)).fetchone())
            terms_net = [dict(r) for r in conn.execute("SELECT * FROM vacancy_terms WHERE vacancy_id=?", (net_id,)).fetchall()]
            prof = {
                "full_name": "Vignesh R",
                "headline": "Network Security Specialist",
                "email": "private@example.com",
                "phone": "+91-9876543210",
                "location": "Chennai, India",
                "skills_verified": [{"name": "Cisco Meraki"}, {"name": "Firewall Governance"}],
                "professional_experience": [{"title": "Network Engineer", "employer": "Corp", "dates": "2022-2026", "status": "verified", "bullets": ["Managed Cisco Meraki SD-WAN and firewall governance"]}],
                "lab_projects": [],
                "certifications": [],
            }
            draft = build_tailored_draft(vac_net, terms_net, prof)
            docx_bytes = export_resume_docx_bytes(draft)
            docx_text = extract_text_from_docx_bytes(docx_bytes)
            self.assertIn("Vignesh R", docx_text)
            self.assertIn("Cisco Meraki", docx_text)

            pdf_bytes = export_resume_pdf_bytes(draft)
            pdf_text = extract_text_from_pdf_bytes(pdf_bytes)
            self.assertIn("Vignesh R", pdf_text)
            self.assertIn("PROFESSIONAL SUMMARY", pdf_text)
        finally:
            conn.close()

    def test_05_backup_restore_and_security_guards(self) -> None:
        # Backup & restore roundtrip
        with db_transaction() as conn:
            ingest_raw_items(conn, [{
                "source_id": "src-a",
                "source_url": "https://example.com/bak1",
                "title": "Cloud Engineer",
                "employer": "BakCorp",
                "location": "Pune, India",
                "description_text": "AWS cloud provisioning and Terraform operations.",
            }])
        bpath = create_backup(reason="unit")
        raw_bak = bpath.read_bytes()
        with db_transaction() as conn:
            conn.execute("DELETE FROM vacancies")
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM vacancies").fetchone()[0], 0)
        ok, _ = restore_backup_bytes(raw_bak)
        self.assertTrue(ok)
        conn = get_connection()
        try:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM vacancies").fetchone()[0], 1)
        finally:
            conn.close()

        # SSRF / non-public URL rejection
        self.assertFalse(is_public_destination("http://127.0.0.1:8080/admin")[0])
        self.assertFalse(is_public_destination("http://169.254.169.254/latest/meta-data")[0])
        self.assertFalse(is_public_destination("javascript:alert(1)")[0])

        # Loopback HTTP server + CSRF rejection test
        srv = create_server("127.0.0.1", 0)
        port = srv.server_address[1]
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        try:
            # Write without CSRF must be 403 Forbidden
            req_bad = urllib.request.Request(f"http://127.0.0.1:{port}/api/settings", data=b'{"theme":"light"}', method="PUT")
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                urllib.request.urlopen(req_bad, timeout=3)
            self.assertEqual(ctx.exception.code, 403)

            # Write with valid CSRF token succeeds
            req_ok = urllib.request.Request(
                f"http://127.0.0.1:{port}/api/settings",
                data=b'{"theme":"light"}',
                method="PUT",
                headers={"Content-Type": "application/json", "X-JobHunter-CSRF": CSRF_TOKEN},
            )
            with urllib.request.urlopen(req_ok, timeout=3) as resp:
                self.assertEqual(resp.status, 200)
        finally:
            srv.shutdown()
            srv.server_close()

    def test_06_streaming_collection_and_sse_live_updates(self) -> None:
        from jobhunter.collectors import _emit_chunked
        from jobhunter.scheduler import SCHEDULER

        received_batches: list[tuple[int, str | None]] = []
        sample_items = [{"title": f"Cloud Role {i}", "employer": "Acme"} for i in range(5)]
        _emit_chunked(
            sample_items,
            "Acme Feed",
            lambda batch, lbl: received_batches.append((len(batch), lbl)),
            chunk_size=2,
        )
        self.assertEqual(received_batches, [(2, "Acme Feed"), (2, "Acme Feed"), (1, "Acme Feed")])

        srv = create_server("127.0.0.1", 0)
        port = srv.server_address[1]
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        try:
            req = urllib.request.Request(f"http://127.0.0.1:{port}/api/stream", method="GET")
            with urllib.request.urlopen(req, timeout=4) as resp:
                self.assertEqual(resp.status, 200)
                self.assertIn("text/event-stream", resp.headers.get("Content-Type", ""))

                # Read initial status event
                lines: list[str] = []
                while True:
                    line = resp.readline().decode("utf-8")
                    lines.append(line)
                    if line == "\n":
                        break
                init_block = "".join(lines)
                self.assertIn("event: status", init_block)

                # Trigger live batch notification and assert immediate SSE batch delivery
                SCHEDULER.notify_external_batch(
                    source_name="Live Test Source",
                    added=1,
                    changed=0,
                    added_ids=["vac-live-123"],
                    preview_items=[{"title": "AI Platform Engineer", "employer": "LiveCorp"}],
                )
                batch_lines: list[str] = []
                while True:
                    line = resp.readline().decode("utf-8")
                    batch_lines.append(line)
                    if line == "\n" or not line:
                        break
                batch_block = "".join(batch_lines)
                self.assertIn("event: batch", batch_block)
                self.assertIn("vac-live-123", batch_block)
                self.assertIn("AI Platform Engineer", batch_block)
        finally:
            srv.shutdown()
            srv.server_close()

    def test_07_live_search_progression_telemetry(self) -> None:
        from unittest.mock import patch
        from jobhunter.scheduler import RefreshScheduler

        # Isolate only one enabled source in the test DB for deterministic counts
        with db_transaction() as conn:
            conn.execute("UPDATE sources SET enabled = 0")
            conn.execute(
                """
                INSERT INTO sources (id, name, adapter_type, base_url, enabled, cadence_minutes, config_json, is_fixture)
                VALUES ('src-live-prog', 'Greenhouse Live Boards', 'greenhouse_multi', 'https://boards-api.greenhouse.io', 1, 30,
                        '{"boards": ["cloudflare", "databricks"]}', 0)
                """
            )

        sched = RefreshScheduler()
        seen_events: list[tuple[str, dict]] = []
        sub_q = sched.subscribe()

        def fake_collect(source, role_keywords=None, timeout=12.0, on_batch=None, cancel_event=None, on_progress=None):
            if on_progress:
                on_progress("Board cloudflare (1/2)", 1, 2)
                on_progress("Board databricks (2/2)", 2, 2)
            item = {
                "source_id": source["id"],
                "source_url": "https://example.com/jobs/cloud-1",
                "title": "Cloud Network Engineer",
                "employer": "Cloudflare",
                "location": "Remote - India",
                "description_text": "Network automation and Terraform.",
            }
            if on_batch:
                on_batch([item], "Greenhouse · cloudflare")
            return {"status": "ok", "http_status": 200, "items": [item], "streamed": True}

        with patch("jobhunter.scheduler.collect_from_source", side_effect=fake_collect):
            run_id = sched.trigger_refresh(trigger_type="startup")
            self.assertIsNotNone(run_id)
            deadline = threading.Event()
            for _ in range(80):
                st = sched.get_status()
                if not st["active"] and st["finished_at"]:
                    break
                deadline.wait(0.05)

        while not sub_q.empty():
            msg = sub_q.get_nowait()
            seen_events.append((msg["event"], msg["data"]))

        final_status = sched.get_status()
        self.assertFalse(final_status["active"])
        self.assertEqual(final_status["trigger_type"], "startup")
        self.assertTrue(len(final_status["active_roles"]) >= 1)
        self.assertTrue(len(final_status["search_keywords"]) >= 1)
        self.assertEqual(final_status["completed_sources"], 1)
        self.assertEqual(final_status["added"], 1)
        self.assertEqual(len(final_status["source_progress"]), 1)
        sp = final_status["source_progress"][0]
        self.assertEqual(sp["name"], "Greenhouse Live Boards")
        self.assertEqual(sp["status"], "ok")
        self.assertEqual(sp["step_done"], 2)
        self.assertEqual(sp["step_total"], 2)
        self.assertTrue(any("Board cloudflare" in (ev[1].get("scheduler", {}).get("current_source") or "") for ev in seen_events))
        self.assertTrue(any("Started automatic job search" in entry["message"] for entry in final_status["activity_log"]))

        # Regression checks: German 'ist' != IST timezone, Indiana != India, and config_json support
        from jobhunter.collectors import _is_india_or_remote_loc
        from jobhunter.extractor import parse_india_eligibility

        elig_de, _, _, _, _, _, _ = parse_india_eligibility("Munich, Germany", "Das ist eine Position in Deutschland.", "")
        self.assertEqual(elig_de, "unclear")
        elig_ist, _, _, _, _, _, _ = parse_india_eligibility("Remote", "Work overlap with IST timezone required.", "")
        self.assertEqual(elig_ist, "india_remote")
        self.assertFalse(_is_india_or_remote_loc("Indianapolis, Indiana"))
        self.assertTrue(_is_india_or_remote_loc("Bengaluru, India"))

        # Verify standalone Python server serves JS/CSS with strict MIME types, diagnostics, and host metadata
        from jobhunter.config import get_web_dir

        srv = create_server("127.0.0.1", 0)
        port = srv.server_address[1]
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/ping", timeout=3) as resp:
                ping_data = json.loads(resp.read().decode("utf-8"))
                self.assertTrue(ping_data.get("ok"))
                self.assertTrue(bool(ping_data.get("app_dir")))
                self.assertIn("host_mode", ping_data)
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/diagnostics", timeout=3) as resp:
                diag_data = json.loads(resp.read().decode("utf-8"))
                self.assertTrue(diag_data["web_bundle"]["healthy"])
                self.assertTrue(diag_data["database"]["writable"])
                self.assertIn("python_version", diag_data["runtime"])
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/settings", timeout=3) as resp:
                settings_data = json.loads(resp.read().decode("utf-8"))["settings"]
                self.assertEqual(settings_data.get("preferred_hours_ist"), "09:30-18:30")
                self.assertEqual(settings_data.get("quiet_hours_ist"), "22:00-08:00")
                self.assertEqual(settings_data.get("notify_min_score"), 75)
                self.assertTrue(settings_data.get("close_to_tray"))
            assets_dir = get_web_dir() / "assets"
            js_files = list(assets_dir.glob("*.js")) if assets_dir.is_dir() else []
            self.assertTrue(len(js_files) >= 1, f"Expected built JS bundle in {assets_dir}")
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/assets/{js_files[0].name}", timeout=3) as resp:
                self.assertIn("javascript", resp.headers.get("Content-Type", "").lower())
            with self.assertRaises(urllib.error.HTTPError) as nf_ctx:
                urllib.request.urlopen(f"http://127.0.0.1:{port}/assets/nonexistent.js", timeout=3)
            self.assertEqual(nf_ctx.exception.code, 404)
        finally:
            srv.shutdown()
            srv.server_close()


if __name__ == "__main__":
    unittest.main()
