"""Bounded background worker pool and staggered 30-minute refresh scheduler."""

from __future__ import annotations

import json
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from typing import Any

from jobhunter.collectors import collect_from_source
from jobhunter.db import db_transaction, get_connection, utc_now_iso
from jobhunter.ingest import ingest_raw_items
from jobhunter.insights import capture_insight_snapshot


class RefreshScheduler:
    """Manages bounded non-overlapping background crawls, cancellation, and live batch progress."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._cancel_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._running_run_id: str | None = None
        self._last_batch_version: int = 1
        self._current_progress: dict[str, Any] = {
            "active": False,
            "run_id": None,
            "current_source": None,
            "completed_sources": 0,
            "total_sources": 0,
            "added": 0,
            "changed": 0,
            "errors": 0,
            "stale": False,
            "paused": False,
            "batch_version": 1,
        }

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._loop, name="JobHunterScheduler", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        self._cancel_event.set()

    def is_paused(self) -> bool:
        conn = get_connection()
        try:
            row = conn.execute("SELECT value_json FROM app_settings WHERE key = 'refresh_paused'").fetchone()
            return bool(json.loads(row["value_json"])) if row else False
        finally:
            conn.close()

    def set_paused(self, paused: bool) -> None:
        with db_transaction() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO app_settings (key, value_json, updated_at) VALUES ('refresh_paused', ?, ?)",
                (json.dumps(bool(paused)), utc_now_iso()),
            )
        with self._lock:
            self._current_progress["paused"] = bool(paused)

    def get_status(self) -> dict[str, Any]:
        paused = self.is_paused()
        with self._lock:
            snap = dict(self._current_progress)
            snap["paused"] = paused
            return snap

    def cancel_current_run(self) -> bool:
        with self._lock:
            if not self._current_progress["active"]:
                return False
            self._cancel_event.set()
            return True

    def trigger_refresh(self, trigger_type: str = "manual", role_ids: list[str] | None = None) -> str | None:
        with self._lock:
            if self._current_progress["active"]:
                return self._running_run_id
            run_id = f"run-{uuid.uuid4().hex[:10]}"
            self._running_run_id = run_id
            self._cancel_event.clear()
            self._current_progress.update({
                "active": True,
                "run_id": run_id,
                "current_source": "Preparing sources...",
                "completed_sources": 0,
                "total_sources": 0,
                "added": 0,
                "changed": 0,
                "errors": 0,
            })

        t = threading.Thread(target=self._execute_run, args=(run_id, trigger_type, role_ids), daemon=True)
        t.start()
        return run_id

    def _loop(self) -> None:
        # Short initial delay so HTTP server binds immediately, then auto-start initial collection
        time.sleep(1.0)
        if not self._stop_event.is_set() and not self.is_paused():
            self.trigger_refresh(trigger_type="startup")

        while not self._stop_event.wait(30.0):
            if self.is_paused():
                continue
            try:
                conn = get_connection()
                try:
                    row = conn.execute("SELECT value_json FROM app_settings WHERE key = 'refresh_interval_minutes'").fetchone()
                    interval_mins = int(json.loads(row["value_json"])) if row else 30
                    due = conn.execute(
                        """
                        SELECT COUNT(*) FROM sources
                        WHERE enabled = 1 AND is_fixture = 0
                          AND (next_check_at IS NULL OR next_check_at <= ?)
                        """,
                        (utc_now_iso(),),
                    ).fetchone()[0]
                finally:
                    conn.close()
                if due > 0 and interval_mins > 0:
                    self.trigger_refresh(trigger_type="scheduled")
            except Exception:
                continue

    def _execute_run(self, run_id: str, trigger_type: str, role_ids: list[str] | None) -> None:
        started_at = utc_now_iso()
        conn = get_connection()
        try:
            sources = [
                dict(r)
                for r in conn.execute("SELECT * FROM sources WHERE enabled = 1 AND is_fixture = 0 ORDER BY id").fetchall()
            ]
            if role_ids:
                placeholders = ",".join("?" for _ in role_ids)
                roles = [dict(r) for r in conn.execute(f"SELECT * FROM roles WHERE id IN ({placeholders}) AND state != 'archived'", role_ids).fetchall()]
            else:
                roles = [dict(r) for r in conn.execute("SELECT * FROM roles WHERE state = 'enabled'").fetchall()]
            interval_row = conn.execute("SELECT value_json FROM app_settings WHERE key = 'refresh_interval_minutes'").fetchone()
            interval_mins = int(json.loads(interval_row["value_json"])) if interval_row else 30
        finally:
            conn.close()

        role_keywords: list[str] = []
        for r in roles:
            role_keywords.append(r["name"])
            role_keywords.extend(json.loads(r.get("aliases_json") or "[]"))
            role_keywords.extend(json.loads(r.get("required_cues_json") or "[]")[:3])

        with db_transaction() as conn:
            conn.execute(
                """
                INSERT INTO crawl_runs (id, trigger_type, status, started_at, total_queries, completed_queries)
                VALUES (?, ?, 'running', ?, ?, 0)
                """,
                (run_id, trigger_type, started_at, len(sources)),
            )

        with self._lock:
            self._current_progress["total_sources"] = len(sources)

        total_added = 0
        total_changed = 0
        total_errors = 0
        completed = 0

        # Bounded pool of 2 workers keeps CPU & RAM low on 8 GB PCs
        with ThreadPoolExecutor(max_workers=2, thread_name_prefix="jh-collect") as pool:
            future_map = {}
            for src in sources:
                if self._cancel_event.is_set() or self._stop_event.is_set():
                    break
                future = pool.submit(collect_from_source, src, role_keywords)
                future_map[future] = src
                time.sleep(0.15)  # Stagger requests gently

            for fut in as_completed(future_map):
                src = future_map[fut]
                if self._cancel_event.is_set():
                    break
                with self._lock:
                    self._current_progress["current_source"] = src["name"]

                res = {"status": "error", "http_status": 0, "items": [], "error": "Cancelled"}
                try:
                    res = fut.result()
                except Exception as exc:
                    res = {"status": "error", "http_status": 0, "items": [], "error": str(exc)}

                now = utc_now_iso()
                next_check = (datetime.now(timezone.utc) + timedelta(minutes=max(interval_mins, int(src.get("cadence_minutes") or 30)))).strftime("%Y-%m-%dT%H:%M:%SZ")

                with db_transaction() as conn:
                    if res["status"] in ("ok", "zero"):
                        counts = ingest_raw_items(conn, res.get("items") or [])
                        total_added += counts["added"]
                        total_changed += counts["changed"]
                        conn.execute(
                            """
                            UPDATE sources SET
                                last_attempt_at = ?, last_success_at = ?, next_check_at = ?,
                                last_error = NULL, robots_status = ?, parser_warning = ?,
                                added_count = added_count + ?, changed_count = changed_count + ?,
                                duplicate_count = duplicate_count + ?
                            WHERE id = ?
                            """,
                            (
                                now, now, next_check,
                                res.get("robots_status", "allowed"), res.get("parser_warning"),
                                counts["added"], counts["changed"], counts["duplicate"],
                                src["id"],
                            ),
                        )
                        conn.execute(
                            """
                            INSERT INTO crawl_queries (run_id, source_id, query_text, status, http_status, result_count, started_at, finished_at)
                            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                            """,
                            (run_id, src["id"], f"{len(roles)} roles", res["status"], res.get("http_status"), len(res.get("items") or []), started_at, now),
                        )
                    else:
                        total_errors += 1
                        err_msg = res.get("error") or res.get("parser_warning") or res["status"]
                        conn.execute(
                            """
                            UPDATE sources SET
                                last_attempt_at = ?, next_check_at = ?, last_error = ?,
                                robots_status = ?, parser_warning = ?, error_count = error_count + 1
                            WHERE id = ?
                            """,
                            (now, next_check, err_msg[:300], res.get("robots_status", "error"), res.get("parser_warning"), src["id"]),
                        )
                        conn.execute(
                            """
                            INSERT INTO crawl_queries (run_id, source_id, query_text, status, http_status, result_count, error_message, started_at, finished_at)
                            VALUES (?, ?, ?, ?, ?, 0, ?, ?, ?)
                            """,
                            (run_id, src["id"], f"{len(roles)} roles", res["status"], res.get("http_status"), err_msg[:300], started_at, now),
                        )

                    completed += 1
                    conn.execute(
                        "UPDATE crawl_runs SET completed_queries = ?, new_vacancies = ?, updated_vacancies = ? WHERE id = ?",
                        (completed, total_added, total_changed, run_id),
                    )

                with self._lock:
                    self._last_batch_version += 1
                    self._current_progress.update({
                        "completed_sources": completed,
                        "added": total_added,
                        "changed": total_changed,
                        "errors": total_errors,
                        "batch_version": self._last_batch_version,
                    })

        cancelled = 1 if self._cancel_event.is_set() else 0
        final_status = "cancelled" if cancelled else ("partial" if total_errors > 0 and completed > total_errors else ("failed" if total_errors > 0 and total_errors == len(sources) else "completed"))
        finished_at = utc_now_iso()

        with db_transaction() as conn:
            conn.execute(
                """
                UPDATE crawl_runs SET status = ?, finished_at = ?, cancelled = ?,
                    completed_queries = ?, new_vacancies = ?, updated_vacancies = ?
                WHERE id = ?
                """,
                (final_status, finished_at, cancelled, completed, total_added, total_changed, run_id),
            )
            capture_insight_snapshot(conn, trigger_type=trigger_type, title=f"Refresh ({final_status})")

        with self._lock:
            self._last_batch_version += 1
            self._current_progress.update({
                "active": False,
                "current_source": None,
                "stale": final_status == "failed",
                "batch_version": self._last_batch_version,
            })
            self._running_run_id = None


SCHEDULER = RefreshScheduler()
