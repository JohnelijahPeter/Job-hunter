"""Bounded background worker pool and staggered 30-minute refresh scheduler."""

from __future__ import annotations

import json
import queue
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
    """Manages bounded non-overlapping background crawls, cancellation, live batch commits, and SSE streaming."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._ingest_lock = threading.Lock()
        self._sub_lock = threading.Lock()
        self._subscribers: set[queue.Queue[dict[str, Any]]] = set()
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
            "recent_discoveries": [],
        }

    def subscribe(self) -> queue.Queue[dict[str, Any]]:
        q: queue.Queue[dict[str, Any]] = queue.Queue(maxsize=128)
        with self._sub_lock:
            self._subscribers.add(q)
        return q

    def unsubscribe(self, q: queue.Queue[dict[str, Any]]) -> None:
        with self._sub_lock:
            self._subscribers.discard(q)

    def _broadcast(self, event_type: str, payload: dict[str, Any]) -> None:
        with self._sub_lock:
            subs = list(self._subscribers)
        if not subs:
            return
        msg = {"event": event_type, "data": payload}
        for q in subs:
            try:
                q.put_nowait(msg)
            except queue.Full:
                # Drop oldest event so fast streams never back up slow clients
                try:
                    q.get_nowait()
                    q.put_nowait(msg)
                except Exception:
                    pass

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._loop, name="JobHunterScheduler", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        self._cancel_event.set()
        self._broadcast("shutdown", {"active": False})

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
            snap = dict(self._current_progress)
        self._broadcast("status", {"scheduler": snap})

    def get_status(self) -> dict[str, Any]:
        paused = self.is_paused()
        with self._lock:
            snap = dict(self._current_progress)
            snap["recent_discoveries"] = list(self._current_progress.get("recent_discoveries") or [])
            snap["paused"] = paused
            return snap

    def cancel_current_run(self) -> bool:
        with self._lock:
            if not self._current_progress["active"]:
                return False
            self._cancel_event.set()
            snap = dict(self._current_progress)
        self._broadcast("status", {"scheduler": snap})
        return True

    def notify_external_batch(
        self,
        source_name: str | None = None,
        added: int = 0,
        changed: int = 0,
        added_ids: list[str] | None = None,
        changed_ids: list[str] | None = None,
        preview_items: list[dict[str, Any]] | None = None,
    ) -> None:
        """Broadcast live updates when jobs are ingested or reclassified outside the scheduled loop."""
        with self._lock:
            self._last_batch_version += 1
            discoveries = list(self._current_progress.get("recent_discoveries") or [])
            if preview_items:
                for it in preview_items[:4]:
                    discoveries.insert(0, {
                        "title": str(it.get("title") or "Job Opening"),
                        "employer": str(it.get("employer") or "Not published"),
                        "source": source_name or "",
                    })
                discoveries = discoveries[:6]
            self._current_progress.update({
                "batch_version": self._last_batch_version,
                "recent_discoveries": discoveries,
            })
            snap = dict(self._current_progress)
            snap["recent_discoveries"] = list(discoveries)
        self._broadcast("batch", {
            "batch_version": snap["batch_version"],
            "added": added,
            "changed": changed,
            "new_vacancy_ids": list(added_ids or []) + list(changed_ids or []),
            "source": source_name,
            "scheduler": snap,
        })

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
                "recent_discoveries": [],
            })
            snap = dict(self._current_progress)

        self._broadcast("status", {"scheduler": snap})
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
            snap = dict(self._current_progress)
        self._broadcast("status", {"scheduler": snap})

        counters = {"added": 0, "changed": 0, "errors": 0, "completed": 0}
        source_streamed_counts: dict[str, int] = {s["id"]: 0 for s in sources}

        def _commit_and_broadcast(src: dict[str, Any], batch_items: list[dict[str, Any]], sub_label: str | None = None) -> None:
            if self._cancel_event.is_set() or self._stop_event.is_set() or not batch_items:
                return
            with self._ingest_lock:
                if self._cancel_event.is_set() or self._stop_event.is_set():
                    return
                with db_transaction() as conn:
                    counts = ingest_raw_items(conn, batch_items)
                    counters["added"] += counts["added"]
                    counters["changed"] += counts["changed"]
                    source_streamed_counts[src["id"]] = source_streamed_counts.get(src["id"], 0) + len(batch_items)
                    conn.execute(
                        """
                        UPDATE sources SET
                            added_count = added_count + ?, changed_count = changed_count + ?,
                            duplicate_count = duplicate_count + ?
                        WHERE id = ?
                        """,
                        (counts["added"], counts["changed"], counts["duplicate"], src["id"]),
                    )
                    conn.execute(
                        "UPDATE crawl_runs SET new_vacancies = ?, updated_vacancies = ? WHERE id = ?",
                        (counters["added"], counters["changed"], run_id),
                    )

                with self._lock:
                    self._last_batch_version += 1
                    discoveries = list(self._current_progress.get("recent_discoveries") or [])
                    if counts["added"] > 0 or counts["changed"] > 0:
                        for idx, it in enumerate(batch_items[:4]):
                            vid = counts["added_ids"][idx] if idx < len(counts["added_ids"]) else None
                            discoveries.insert(0, {
                                "id": vid,
                                "title": str(it.get("title") or "Job Opening"),
                                "employer": str(it.get("employer") or "Not published"),
                                "source": sub_label or src["name"],
                            })
                        discoveries = discoveries[:6]
                    self._current_progress.update({
                        "current_source": sub_label or src["name"],
                        "added": counters["added"],
                        "changed": counters["changed"],
                        "batch_version": self._last_batch_version,
                        "recent_discoveries": discoveries,
                    })
                    snap_inner = dict(self._current_progress)
                    snap_inner["recent_discoveries"] = list(discoveries)

                if counts["added"] > 0 or counts["changed"] > 0 or len(batch_items) > 0:
                    self._broadcast("batch", {
                        "batch_version": snap_inner["batch_version"],
                        "added": counts["added"],
                        "changed": counts["changed"],
                        "new_vacancy_ids": list(counts["added_ids"]) + list(counts["changed_ids"]),
                        "source": sub_label or src["name"],
                        "scheduler": snap_inner,
                    })

        # Bounded pool of 4 I/O workers keeps RAM low while overlapping network latency
        with ThreadPoolExecutor(max_workers=4, thread_name_prefix="jh-collect") as pool:
            future_map = {}
            for src in sources:
                if self._cancel_event.is_set() or self._stop_event.is_set():
                    break

                def _make_cb(bound_src: dict[str, Any]):
                    return lambda batch, label: _commit_and_broadcast(bound_src, batch, label)

                future = pool.submit(
                    collect_from_source,
                    src,
                    role_keywords,
                    12.0,
                    _make_cb(src),
                    self._cancel_event,
                )
                future_map[future] = src
                time.sleep(0.05)

            for fut in as_completed(future_map):
                src = future_map[fut]
                if self._cancel_event.is_set():
                    break

                res = {"status": "error", "http_status": 0, "items": [], "error": "Cancelled", "streamed": False}
                try:
                    res = fut.result()
                except Exception as exc:
                    res = {"status": "error", "http_status": 0, "items": [], "error": str(exc), "streamed": False}

                # Fallback ingest if a collector returned unstreamed items
                all_items = res.get("items") or []
                already_emitted = source_streamed_counts.get(src["id"], 0)
                if res["status"] in ("ok", "zero") and not res.get("streamed") and len(all_items) > already_emitted:
                    _commit_and_broadcast(src, all_items[already_emitted:], src["name"])

                now = utc_now_iso()
                next_check = (datetime.now(timezone.utc) + timedelta(minutes=max(interval_mins, int(src.get("cadence_minutes") or 30)))).strftime("%Y-%m-%dT%H:%M:%SZ")

                with self._ingest_lock:
                    with db_transaction() as conn:
                        if res["status"] in ("ok", "zero"):
                            conn.execute(
                                """
                                UPDATE sources SET
                                    last_attempt_at = ?, last_success_at = ?, next_check_at = ?,
                                    last_error = NULL, robots_status = ?, parser_warning = ?
                                WHERE id = ?
                                """,
                                (now, now, next_check, res.get("robots_status", "allowed"), res.get("parser_warning"), src["id"]),
                            )
                            conn.execute(
                                """
                                INSERT INTO crawl_queries (run_id, source_id, query_text, status, http_status, result_count, started_at, finished_at)
                                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                                """,
                                (run_id, src["id"], f"{len(roles)} roles", res["status"], res.get("http_status"), len(all_items), started_at, now),
                            )
                        else:
                            counters["errors"] += 1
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

                        counters["completed"] += 1
                        conn.execute(
                            "UPDATE crawl_runs SET completed_queries = ?, new_vacancies = ?, updated_vacancies = ? WHERE id = ?",
                            (counters["completed"], counters["added"], counters["changed"], run_id),
                        )

                with self._lock:
                    self._last_batch_version += 1
                    self._current_progress.update({
                        "current_source": src["name"],
                        "completed_sources": counters["completed"],
                        "added": counters["added"],
                        "changed": counters["changed"],
                        "errors": counters["errors"],
                        "batch_version": self._last_batch_version,
                    })
                    snap_done = dict(self._current_progress)
                    snap_done["recent_discoveries"] = list(self._current_progress.get("recent_discoveries") or [])
                self._broadcast("status", {"scheduler": snap_done})

        cancelled = 1 if self._cancel_event.is_set() else 0
        completed = counters["completed"]
        total_errors = counters["errors"]
        total_added = counters["added"]
        total_changed = counters["changed"]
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
            snap_final = dict(self._current_progress)
            snap_final["recent_discoveries"] = list(self._current_progress.get("recent_discoveries") or [])
            self._running_run_id = None
        self._broadcast("completed", {"status": final_status, "scheduler": snap_final})


SCHEDULER = RefreshScheduler()
