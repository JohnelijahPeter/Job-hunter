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
            "trigger_type": None,
            "started_at": None,
            "finished_at": None,
            "current_source": None,
            "completed_sources": 0,
            "total_sources": 0,
            "added": 0,
            "changed": 0,
            "errors": 0,
            "stale": False,
            "paused": False,
            "batch_version": 1,
            "active_roles": [],
            "search_keywords": [],
            "source_progress": [],
            "activity_log": [],
            "recent_discoveries": [],
        }

    def _snapshot_locked(self, paused: bool | None = None) -> dict[str, Any]:
        snap = dict(self._current_progress)
        snap["active_roles"] = list(self._current_progress.get("active_roles") or [])
        snap["search_keywords"] = list(self._current_progress.get("search_keywords") or [])
        snap["source_progress"] = [dict(s) for s in (self._current_progress.get("source_progress") or [])]
        snap["activity_log"] = [dict(a) for a in (self._current_progress.get("activity_log") or [])]
        snap["recent_discoveries"] = [dict(d) for d in (self._current_progress.get("recent_discoveries") or [])]
        if paused is not None:
            snap["paused"] = paused
        return snap

    def _append_log_locked(self, source: str, message: str, kind: str = "info") -> None:
        log = list(self._current_progress.get("activity_log") or [])
        log.insert(0, {
            "ts": utc_now_iso(),
            "source": source,
            "message": message,
            "kind": kind,
        })
        self._current_progress["activity_log"] = log[:60]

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
            snap = self._snapshot_locked()
        self._broadcast("status", {"scheduler": snap})

    def get_status(self) -> dict[str, Any]:
        paused = self.is_paused()
        with self._lock:
            return self._snapshot_locked(paused=paused)

    def cancel_current_run(self) -> bool:
        with self._lock:
            if not self._current_progress["active"]:
                return False
            self._cancel_event.set()
            self._append_log_locked("Scheduler", "Cancellation requested by user", "warn")
            snap = self._snapshot_locked()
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
                discoveries = discoveries[:8]
            self._current_progress.update({
                "batch_version": self._last_batch_version,
                "recent_discoveries": discoveries,
            })
            if source_name:
                self._append_log_locked(
                    source_name,
                    f"+{added} new, ~{changed} updated" if (added or changed) else "Updated job matches",
                    "batch" if added else "info",
                )
            snap = self._snapshot_locked()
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
            now = utc_now_iso()
            self._running_run_id = run_id
            self._cancel_event.clear()
            self._current_progress.update({
                "active": True,
                "run_id": run_id,
                "trigger_type": trigger_type,
                "started_at": now,
                "finished_at": None,
                "current_source": "Preparing sources & roles...",
                "completed_sources": 0,
                "total_sources": 0,
                "added": 0,
                "changed": 0,
                "errors": 0,
                "source_progress": [],
                "activity_log": [{
                    "ts": now,
                    "source": "Scheduler",
                    "message": f"Started automatic job search ({trigger_type})",
                    "kind": "start",
                }],
                "recent_discoveries": [],
            })
            snap = self._snapshot_locked()

        self._broadcast("status", {"scheduler": snap})
        t = threading.Thread(target=self._execute_run, args=(run_id, trigger_type, role_ids), daemon=True)
        t.start()
        return run_id

    def _loop(self) -> None:
        # Begin searching immediately on application startup without delaying the HTTP server bind
        time.sleep(0.15)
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

        role_names = [r["name"] for r in roles]
        role_keywords: list[str] = []
        seen_kw: set[str] = set()
        for r in roles:
            for kw in [r["name"], *json.loads(r.get("aliases_json") or "[]"), *json.loads(r.get("required_cues_json") or "[]")[:3]]:
                clean_kw = str(kw).strip()
                if clean_kw and clean_kw.lower() not in seen_kw:
                    seen_kw.add(clean_kw.lower())
                    role_keywords.append(clean_kw)

        with db_transaction() as conn:
            conn.execute(
                """
                INSERT INTO crawl_runs (id, trigger_type, status, started_at, total_queries, completed_queries)
                VALUES (?, ?, 'running', ?, ?, 0)
                """,
                (run_id, trigger_type, started_at, len(sources)),
            )

        initial_sources_state = []
        for s in sources:
            cfg = {}
            try:
                cfg = json.loads(s.get("config_json") or "{}")
            except Exception:
                cfg = {}
            boards = cfg.get("boards") if isinstance(cfg, dict) else None
            initial_sources_state.append({
                "id": s["id"],
                "name": s["name"],
                "adapter_type": s["adapter_type"],
                "base_url": s["base_url"],
                "status": "queued",
                "current_detail": "Queued",
                "step_done": 0,
                "step_total": len(boards) if isinstance(boards, list) and boards else 1,
                "added": 0,
                "changed": 0,
                "duplicate": 0,
                "found": 0,
                "error": None,
                "started_at": None,
                "finished_at": None,
            })

        with self._lock:
            self._current_progress["total_sources"] = len(sources)
            self._current_progress["active_roles"] = role_names
            self._current_progress["search_keywords"] = role_keywords[:36]
            self._current_progress["source_progress"] = initial_sources_state
            self._append_log_locked(
                "Scheduler",
                f"Searching {len(sources)} enabled sources for {len(role_names)} roles",
                "start",
            )
            snap = self._snapshot_locked()
        self._broadcast("status", {"scheduler": snap})

        counters = {"added": 0, "changed": 0, "errors": 0, "completed": 0}
        source_streamed_counts: dict[str, int] = {s["id"]: 0 for s in sources}

        def _update_source_entry(src_id: str, **patch: Any) -> dict[str, Any]:
            with self._lock:
                sp_list = self._current_progress.get("source_progress") or []
                for entry in sp_list:
                    if entry["id"] == src_id:
                        entry.update(patch)
                        break
                return self._snapshot_locked()

        def _on_source_progress(src: dict[str, Any], detail: str, done: int, total: int) -> None:
            if self._cancel_event.is_set() or self._stop_event.is_set():
                return
            with self._lock:
                sp_list = self._current_progress.get("source_progress") or []
                for entry in sp_list:
                    if entry["id"] == src["id"]:
                        if entry["status"] == "queued":
                            entry["status"] = "searching"
                            entry["started_at"] = utc_now_iso()
                        entry["current_detail"] = detail
                        entry["step_done"] = done
                        entry["step_total"] = max(1, total)
                        break
                self._current_progress["current_source"] = f"{src['name']} · {detail}"
                snap_prog = self._snapshot_locked()
            self._broadcast("status", {"scheduler": snap_prog})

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
                    item_ids = counts.get("item_ids") or (counts.get("added_ids", []) + counts.get("changed_ids", []))
                    if counts["added"] > 0 or counts["changed"] > 0:
                        for idx, it in enumerate(batch_items[:4]):
                            vid = item_ids[idx] if idx < len(item_ids) else None
                            discoveries.insert(0, {
                                "id": vid,
                                "title": str(it.get("title") or "Job Opening"),
                                "employer": str(it.get("employer") or "Not published"),
                                "source": sub_label or src["name"],
                            })
                        discoveries = discoveries[:8]

                    sp_list = self._current_progress.get("source_progress") or []
                    for entry in sp_list:
                        if entry["id"] == src["id"]:
                            if entry["status"] == "queued":
                                entry["status"] = "searching"
                                entry["started_at"] = utc_now_iso()
                            entry["added"] += counts["added"]
                            entry["changed"] += counts["changed"]
                            entry["duplicate"] += counts["duplicate"]
                            entry["found"] += len(batch_items)
                            break

                    self._current_progress.update({
                        "current_source": sub_label or src["name"],
                        "added": counters["added"],
                        "changed": counters["changed"],
                        "batch_version": self._last_batch_version,
                        "recent_discoveries": discoveries,
                    })
                    if counts["added"] > 0 or counts["changed"] > 0:
                        self._append_log_locked(
                            sub_label or src["name"],
                            f"Found {len(batch_items)} jobs (+{counts['added']} new, ~{counts['changed']} updated)",
                            "batch",
                        )
                    snap_inner = self._snapshot_locked()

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

                _update_source_entry(src["id"], status="searching", started_at=utc_now_iso(), current_detail="Starting search...")

                def _make_batch_cb(bound_src: dict[str, Any]):
                    return lambda batch, label: _commit_and_broadcast(bound_src, batch, label)

                def _make_prog_cb(bound_src: dict[str, Any]):
                    return lambda detail, done, total: _on_source_progress(bound_src, detail, done, total)

                future = pool.submit(
                    collect_from_source,
                    src,
                    role_keywords,
                    12.0,
                    _make_batch_cb(src),
                    self._cancel_event,
                    _make_prog_cb(src),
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
                    sp_list = self._current_progress.get("source_progress") or []
                    for entry in sp_list:
                        if entry["id"] == src["id"]:
                            entry["status"] = res["status"]
                            entry["step_done"] = entry["step_total"]
                            entry["finished_at"] = now
                            if res["status"] in ("ok", "zero"):
                                entry["current_detail"] = f"Finished ({len(all_items)} matching items)"
                                entry["error"] = res.get("parser_warning")
                            else:
                                entry["error"] = res.get("error") or res.get("parser_warning") or res["status"]
                                entry["current_detail"] = entry["error"]
                            break
                    self._append_log_locked(
                        src["name"],
                        f"Finished ({len(all_items)} items)" if res["status"] in ("ok", "zero") else f"Failed: {res.get('error') or res['status']}",
                        "done" if res["status"] in ("ok", "zero") else "error",
                    )
                    self._current_progress.update({
                        "current_source": src["name"],
                        "completed_sources": counters["completed"],
                        "added": counters["added"],
                        "changed": counters["changed"],
                        "errors": counters["errors"],
                        "batch_version": self._last_batch_version,
                    })
                    snap_done = self._snapshot_locked()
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
            if cancelled:
                for entry in (self._current_progress.get("source_progress") or []):
                    if entry["status"] in ("queued", "searching"):
                        entry["status"] = "cancelled"
                        entry["current_detail"] = "Cancelled"
            self._append_log_locked(
                "Scheduler",
                f"Search {final_status}: +{total_added} new, ~{total_changed} updated, {total_errors} errors",
                "done" if final_status == "completed" else "warn",
            )
            self._current_progress.update({
                "active": False,
                "finished_at": finished_at,
                "current_source": None,
                "stale": final_status == "failed",
                "batch_version": self._last_batch_version,
            })
            snap_final = self._snapshot_locked()
            self._running_run_id = None
        self._broadcast("completed", {"status": final_status, "scheduler": snap_final})


SCHEDULER = RefreshScheduler()
