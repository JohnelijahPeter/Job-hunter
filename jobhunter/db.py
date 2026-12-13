"""SQLite + FTS5 storage layer, versioned migrations, seeding, and backup/restore."""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
import threading
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from jobhunter.config import (
    DB_VERSION,
    DEFAULT_ALIAS_DICTIONARY,
    DEFAULT_CANDIDATE_PROFILE,
    DEFAULT_SETTINGS,
    DEFAULT_STARTER_SOURCES,
    STARTER_ROLES,
    get_backups_dir,
    get_db_path,
)

_DB_LOCK = threading.RLock()


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def get_connection(db_path: Path | None = None) -> sqlite3.Connection:
    path = db_path or get_db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=30.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA foreign_keys=ON;")
    conn.execute("PRAGMA busy_timeout=5000;")
    return conn


@contextmanager
def db_transaction(db_path: Path | None = None) -> Iterator[sqlite3.Connection]:
    with _DB_LOCK:
        conn = get_connection(db_path)
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()


def _migration_v1(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS schema_migrations (
            version INTEGER PRIMARY KEY,
            applied_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS app_settings (
            key TEXT PRIMARY KEY,
            value_json TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS roles (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL UNIQUE,
            category TEXT NOT NULL,
            aliases_json TEXT NOT NULL DEFAULT '[]',
            required_cues_json TEXT NOT NULL DEFAULT '[]',
            excluded_cues_json TEXT NOT NULL DEFAULT '[]',
            require_ai_evidence INTEGER NOT NULL DEFAULT 0,
            state TEXT NOT NULL DEFAULT 'enabled',
            is_starter INTEGER NOT NULL DEFAULT 0,
            sort_order INTEGER NOT NULL DEFAULT 100,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS role_revisions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            role_id TEXT NOT NULL,
            snapshot_json TEXT NOT NULL,
            changed_at TEXT NOT NULL,
            FOREIGN KEY (role_id) REFERENCES roles(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS alias_dictionary (
            term TEXT PRIMARY KEY,
            canonical TEXT NOT NULL,
            term_type TEXT NOT NULL DEFAULT 'skill',
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS saved_views (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            is_all_enabled INTEGER NOT NULL DEFAULT 0,
            role_ids_json TEXT NOT NULL DEFAULT '[]',
            filters_json TEXT NOT NULL DEFAULT '{}',
            sort_by TEXT NOT NULL DEFAULT 'posted_at',
            sort_dir TEXT NOT NULL DEFAULT 'desc',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS sources (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            adapter_type TEXT NOT NULL,
            base_url TEXT NOT NULL,
            enabled INTEGER NOT NULL DEFAULT 1,
            is_fixture INTEGER NOT NULL DEFAULT 0,
            cadence_minutes INTEGER NOT NULL DEFAULT 30,
            robots_status TEXT NOT NULL DEFAULT 'unchecked',
            last_attempt_at TEXT,
            last_success_at TEXT,
            next_check_at TEXT,
            last_error TEXT,
            added_count INTEGER NOT NULL DEFAULT 0,
            changed_count INTEGER NOT NULL DEFAULT 0,
            closed_count INTEGER NOT NULL DEFAULT 0,
            duplicate_count INTEGER NOT NULL DEFAULT 0,
            error_count INTEGER NOT NULL DEFAULT 0,
            parser_warning TEXT,
            config_json TEXT NOT NULL DEFAULT '{}'
        );

        CREATE TABLE IF NOT EXISTS crawl_runs (
            id TEXT PRIMARY KEY,
            trigger_type TEXT NOT NULL,
            status TEXT NOT NULL,
            started_at TEXT NOT NULL,
            finished_at TEXT,
            cancelled INTEGER NOT NULL DEFAULT 0,
            total_queries INTEGER NOT NULL DEFAULT 0,
            completed_queries INTEGER NOT NULL DEFAULT 0,
            new_vacancies INTEGER NOT NULL DEFAULT 0,
            updated_vacancies INTEGER NOT NULL DEFAULT 0,
            summary_json TEXT NOT NULL DEFAULT '{}'
        );

        CREATE TABLE IF NOT EXISTS crawl_queries (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            run_id TEXT NOT NULL,
            source_id TEXT NOT NULL,
            role_id TEXT,
            query_text TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL,
            http_status INTEGER,
            result_count INTEGER NOT NULL DEFAULT 0,
            error_message TEXT,
            started_at TEXT NOT NULL,
            finished_at TEXT,
            FOREIGN KEY (run_id) REFERENCES crawl_runs(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS description_revisions (
            hash TEXT PRIMARY KEY,
            raw_text TEXT NOT NULL,
            normalized_text TEXT NOT NULL,
            sections_json TEXT NOT NULL DEFAULT '{}',
            word_count INTEGER NOT NULL DEFAULT 0,
            is_partial INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS vacancies (
            id TEXT PRIMARY KEY,
            canonical_key TEXT NOT NULL UNIQUE,
            requisition_id TEXT,
            employer TEXT NOT NULL,
            company_site TEXT,
            industry TEXT,
            department TEXT,
            title TEXT NOT NULL,
            normalized_title TEXT NOT NULL,
            seniority TEXT,
            employment_type TEXT,
            location_display TEXT NOT NULL,
            city TEXT,
            state TEXT,
            country TEXT,
            work_mode TEXT NOT NULL DEFAULT 'unknown',
            india_eligibility TEXT NOT NULL DEFAULT 'unclear',
            eligibility_wording TEXT,
            permitted_countries_json TEXT NOT NULL DEFAULT '[]',
            timezone_overlap TEXT,
            shift_info TEXT,
            travel_info TEXT,
            relocation_info TEXT,
            work_auth TEXT,
            salary_text TEXT,
            salary_min REAL,
            salary_max REAL,
            salary_currency TEXT,
            salary_period TEXT,
            inr_annual_min REAL,
            inr_annual_max REAL,
            benefits_text TEXT,
            openings_count INTEGER,
            openings_wording TEXT,
            openings_status TEXT NOT NULL DEFAULT 'unknown',
            openings_conflict INTEGER NOT NULL DEFAULT 0,
            openings_source TEXT,
            openings_verified_at TEXT,
            role_summary TEXT,
            experience_min REAL,
            experience_max REAL,
            experience_text TEXT,
            education_text TEXT,
            certifications_json TEXT NOT NULL DEFAULT '[]',
            apply_url TEXT,
            direct_apply_available INTEGER NOT NULL DEFAULT 0,
            original_listing_url TEXT NOT NULL,
            application_instructions TEXT,
            deadline_at TEXT,
            posted_at TEXT,
            date_quality TEXT NOT NULL DEFAULT 'unknown',
            first_seen_at TEXT NOT NULL,
            last_seen_at TEXT NOT NULL,
            last_verified_at TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'open',
            current_revision_hash TEXT NOT NULL,
            is_demo INTEGER NOT NULL DEFAULT 0,
            raw_snippet TEXT,
            FOREIGN KEY (current_revision_hash) REFERENCES description_revisions(hash)
        );

        CREATE TABLE IF NOT EXISTS vacancy_observations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            vacancy_id TEXT NOT NULL,
            source_id TEXT NOT NULL,
            source_url TEXT NOT NULL,
            revision_hash TEXT NOT NULL,
            observed_at TEXT NOT NULL,
            is_duplicate INTEGER NOT NULL DEFAULT 0,
            status_observed TEXT NOT NULL,
            openings_observed INTEGER,
            openings_wording TEXT,
            FOREIGN KEY (vacancy_id) REFERENCES vacancies(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS vacancy_sources (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            vacancy_id TEXT NOT NULL,
            source_id TEXT NOT NULL,
            source_url TEXT NOT NULL,
            apply_url TEXT,
            canonical_url TEXT,
            requisition_id TEXT,
            first_seen_at TEXT NOT NULL,
            last_seen_at TEXT NOT NULL,
            UNIQUE(vacancy_id, source_url),
            FOREIGN KEY (vacancy_id) REFERENCES vacancies(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS vacancy_roles (
            vacancy_id TEXT NOT NULL,
            role_id TEXT NOT NULL,
            match_type TEXT NOT NULL,
            explanation_excerpt TEXT NOT NULL,
            confidence REAL NOT NULL DEFAULT 1.0,
            PRIMARY KEY (vacancy_id, role_id),
            FOREIGN KEY (vacancy_id) REFERENCES vacancies(id) ON DELETE CASCADE,
            FOREIGN KEY (role_id) REFERENCES roles(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS vacancy_terms (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            vacancy_id TEXT NOT NULL,
            revision_hash TEXT NOT NULL,
            term TEXT NOT NULL,
            canonical_term TEXT NOT NULL,
            term_kind TEXT NOT NULL,
            requirement_level TEXT NOT NULL,
            source_sentence TEXT NOT NULL,
            FOREIGN KEY (vacancy_id) REFERENCES vacancies(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS vacancy_contacts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            vacancy_id TEXT NOT NULL,
            name TEXT,
            designation TEXT,
            email TEXT,
            phone TEXT,
            contact_url TEXT,
            source_url TEXT NOT NULL,
            FOREIGN KEY (vacancy_id) REFERENCES vacancies(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS vacancy_status_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            vacancy_id TEXT NOT NULL,
            old_status TEXT,
            new_status TEXT NOT NULL,
            reason TEXT,
            changed_at TEXT NOT NULL,
            FOREIGN KEY (vacancy_id) REFERENCES vacancies(id) ON DELETE CASCADE
        );

        CREATE VIRTUAL TABLE IF NOT EXISTS vacancies_fts USING fts5(
            vacancy_id UNINDEXED,
            title,
            employer,
            responsibilities,
            tools,
            skills,
            description_text
        );

        CREATE TABLE IF NOT EXISTS candidate_profile (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            confirmed INTEGER NOT NULL DEFAULT 0,
            full_name TEXT NOT NULL DEFAULT '',
            headline TEXT NOT NULL DEFAULT '',
            email TEXT NOT NULL DEFAULT '',
            phone TEXT NOT NULL DEFAULT '',
            location TEXT NOT NULL DEFAULT 'India',
            work_preferences_json TEXT NOT NULL DEFAULT '{}',
            professional_experience_json TEXT NOT NULL DEFAULT '[]',
            lab_projects_json TEXT NOT NULL DEFAULT '[]',
            skills_verified_json TEXT NOT NULL DEFAULT '[]',
            skills_suggested_json TEXT NOT NULL DEFAULT '[]',
            skills_in_progress_json TEXT NOT NULL DEFAULT '[]',
            certifications_json TEXT NOT NULL DEFAULT '[]',
            role_priorities_json TEXT NOT NULL DEFAULT '{}',
            scoring_weights_json TEXT NOT NULL DEFAULT '{}',
            scoring_thresholds_json TEXT NOT NULL DEFAULT '{}',
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS resume_documents (
            id TEXT PRIMARY KEY,
            filename TEXT NOT NULL,
            format TEXT NOT NULL,
            original_text TEXT NOT NULL,
            parsed_json TEXT NOT NULL DEFAULT '{}',
            is_master INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS vacancy_keyword_selections (
            vacancy_id TEXT NOT NULL,
            revision_hash TEXT NOT NULL,
            selections_json TEXT NOT NULL DEFAULT '{}',
            updated_at TEXT NOT NULL,
            PRIMARY KEY (vacancy_id, revision_hash),
            FOREIGN KEY (vacancy_id) REFERENCES vacancies(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS prompt_versions (
            id TEXT PRIMARY KEY,
            vacancy_id TEXT NOT NULL,
            revision_hash TEXT NOT NULL,
            prompt_type TEXT NOT NULL DEFAULT 'ats',
            prompt_text TEXT NOT NULL,
            filter_context_json TEXT NOT NULL DEFAULT '{}',
            coverage_numerator INTEGER NOT NULL DEFAULT 0,
            coverage_denominator INTEGER NOT NULL DEFAULT 0,
            copied_at TEXT NOT NULL,
            FOREIGN KEY (vacancy_id) REFERENCES vacancies(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS shortlist_entries (
            vacancy_id TEXT PRIMARY KEY,
            bucket TEXT NOT NULL DEFAULT 'review',
            score REAL NOT NULL DEFAULT 0.0,
            stage TEXT NOT NULL DEFAULT 'shortlisted',
            notes TEXT NOT NULL DEFAULT '',
            shortlisted_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            dismissed INTEGER NOT NULL DEFAULT 0,
            FOREIGN KEY (vacancy_id) REFERENCES vacancies(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS application_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            vacancy_id TEXT NOT NULL,
            stage TEXT NOT NULL,
            notes TEXT NOT NULL DEFAULT '',
            event_at TEXT NOT NULL,
            FOREIGN KEY (vacancy_id) REFERENCES vacancies(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS resume_tailored_versions (
            id TEXT PRIMARY KEY,
            vacancy_id TEXT NOT NULL,
            revision_hash TEXT NOT NULL,
            title TEXT NOT NULL,
            summary_text TEXT NOT NULL,
            sections_json TEXT NOT NULL DEFAULT '{}',
            changes_json TEXT NOT NULL DEFAULT '[]',
            coverage_before TEXT NOT NULL DEFAULT '0/0',
            coverage_after TEXT NOT NULL DEFAULT '0/0',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            FOREIGN KEY (vacancy_id) REFERENCES vacancies(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS insight_snapshots (
            id TEXT PRIMARY KEY,
            title TEXT NOT NULL,
            trigger_type TEXT NOT NULL,
            filter_scope_json TEXT NOT NULL DEFAULT '{}',
            metrics_json TEXT NOT NULL DEFAULT '{}',
            summary_text TEXT NOT NULL DEFAULT '',
            source_coverage_json TEXT NOT NULL DEFAULT '{}',
            created_at TEXT NOT NULL
        );

        CREATE INDEX IF NOT EXISTS idx_vacancies_status ON vacancies(status);
        CREATE INDEX IF NOT EXISTS idx_vacancies_posted ON vacancies(posted_at DESC, first_seen_at DESC);
        CREATE INDEX IF NOT EXISTS idx_vacancies_eligibility ON vacancies(india_eligibility);
        CREATE INDEX IF NOT EXISTS idx_vacancies_demo ON vacancies(is_demo);
        CREATE INDEX IF NOT EXISTS idx_vacancy_roles_role ON vacancy_roles(role_id);
        CREATE INDEX IF NOT EXISTS idx_vacancy_terms_vac ON vacancy_terms(vacancy_id);
        CREATE INDEX IF NOT EXISTS idx_vacancy_terms_canon ON vacancy_terms(canonical_term);
        CREATE INDEX IF NOT EXISTS idx_vacancy_sources_url ON vacancy_sources(source_url);
        CREATE INDEX IF NOT EXISTS idx_crawl_queries_run ON crawl_queries(run_id);
        """
    )


MIGRATIONS = {
    1: _migration_v1,
}


def create_backup(db_path: Path | None = None, reason: str = "manual") -> Path:
    path = db_path or get_db_path()
    backups_dir = get_backups_dir()
    backups_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    safe_reason = "".join(c for c in reason if c.isalnum() or c in ("-", "_")) or "backup"
    dest = backups_dir / f"jobhunter_{safe_reason}_{stamp}.db"
    if path.exists():
        # Use sqlite3 online backup API for transactional consistency
        with _DB_LOCK:
            src_conn = sqlite3.connect(str(path))
            dst_conn = sqlite3.connect(str(dest))
            try:
                src_conn.backup(dst_conn)
            finally:
                dst_conn.close()
                src_conn.close()
    return dest


def seed_initial_data(conn: sqlite3.Connection) -> None:
    now = utc_now_iso()

    # Seed settings once
    for key, val in DEFAULT_SETTINGS.items():
        conn.execute(
            "INSERT OR IGNORE INTO app_settings (key, value_json, updated_at) VALUES (?, ?, ?)",
            (key, json.dumps(val), now),
        )

    # Seed starter roles only if roles table is empty (so deliberate user edits/deletions/archives persist across restarts)
    role_count = conn.execute("SELECT COUNT(*) FROM roles").fetchone()[0]
    if role_count == 0:
        for role in STARTER_ROLES:
            conn.execute(
                """
                INSERT INTO roles (
                    id, name, category, aliases_json, required_cues_json, excluded_cues_json,
                    require_ai_evidence, state, is_starter, sort_order, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    role["id"],
                    role["name"],
                    role["category"],
                    json.dumps(role["aliases"]),
                    json.dumps(role["required_cues"]),
                    json.dumps(role["excluded_cues"]),
                    1 if role["require_ai_evidence"] else 0,
                    role["state"],
                    role["is_starter"],
                    role["sort_order"],
                    now,
                    now,
                ),
            )
            conn.execute(
                "INSERT INTO role_revisions (role_id, snapshot_json, changed_at) VALUES (?, ?, ?)",
                (role["id"], json.dumps(role), now),
            )

    # Seed default "All enabled" saved view once
    view_count = conn.execute("SELECT COUNT(*) FROM saved_views").fetchone()[0]
    if view_count == 0:
        conn.execute(
            """
            INSERT INTO saved_views (id, name, is_all_enabled, role_ids_json, filters_json, sort_by, sort_dir, created_at, updated_at)
            VALUES (?, ?, 1, '[]', ?, 'posted_at', 'desc', ?, ?)
            """,
            (
                "view-all-enabled",
                "All enabled roles",
                json.dumps({"india_eligible_only": True, "active_only": True}),
                now,
                now,
            ),
        )

    # Seed alias dictionary
    for term, (canonical, term_type) in DEFAULT_ALIAS_DICTIONARY.items():
        conn.execute(
            "INSERT OR IGNORE INTO alias_dictionary (term, canonical, term_type, updated_at) VALUES (?, ?, ?, ?)",
            (term.lower(), canonical, term_type, now),
        )

    # Seed starter sources
    for src in DEFAULT_STARTER_SOURCES:
        conn.execute(
            """
            INSERT OR IGNORE INTO sources (
                id, name, adapter_type, base_url, enabled, is_fixture, cadence_minutes, config_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                src["id"],
                src["name"],
                src["adapter_type"],
                src["base_url"],
                src["enabled"],
                src["is_fixture"],
                src["cadence_minutes"],
                json.dumps(src.get("config", {})),
            ),
        )

    # Seed unconfirmed starter candidate profile
    prof_count = conn.execute("SELECT COUNT(*) FROM candidate_profile").fetchone()[0]
    if prof_count == 0:
        p = DEFAULT_CANDIDATE_PROFILE
        conn.execute(
            """
            INSERT INTO candidate_profile (
                id, confirmed, full_name, headline, email, phone, location,
                work_preferences_json, professional_experience_json, lab_projects_json,
                skills_verified_json, skills_suggested_json, skills_in_progress_json,
                certifications_json, role_priorities_json, scoring_weights_json,
                scoring_thresholds_json, updated_at
            ) VALUES (1, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                p["confirmed"],
                p["full_name"],
                p["headline"],
                p["email"],
                p["phone"],
                p["location"],
                json.dumps(p["work_preferences"]),
                json.dumps(p["professional_experience"]),
                json.dumps(p["lab_projects"]),
                json.dumps(p["skills_verified"]),
                json.dumps(p["skills_suggested"]),
                json.dumps(p["skills_in_progress"]),
                json.dumps(p["certifications"]),
                json.dumps(p["role_priorities"]),
                json.dumps(p["scoring_weights"]),
                json.dumps(p["scoring_thresholds"]),
                now,
            ),
        )


def init_db(db_path: Path | None = None) -> None:
    path = db_path or get_db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    with _DB_LOCK:
        existed = path.exists() and path.stat().st_size > 0
        conn = get_connection(path)
        try:
            has_migrations = conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name='schema_migrations'"
            ).fetchone()
            current_version = 0
            if has_migrations:
                row = conn.execute("SELECT MAX(version) FROM schema_migrations").fetchone()
                current_version = int(row[0] or 0) if row else 0

            if existed and current_version > 0 and current_version < DB_VERSION:
                conn.close()
                create_backup(path, reason=f"pre_v{DB_VERSION}_upgrade")
                conn = get_connection(path)

            for version in sorted(MIGRATIONS.keys()):
                if version > current_version:
                    MIGRATIONS[version](conn)
                    conn.execute(
                        "INSERT OR REPLACE INTO schema_migrations (version, applied_at) VALUES (?, ?)",
                        (version, utc_now_iso()),
                    )

            seed_initial_data(conn)
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()


def rebuild_fts_index(conn: sqlite3.Connection) -> int:
    """Deterministically rebuild SQLite FTS5 index from stored vacancies, revisions, and terms."""
    conn.execute("DELETE FROM vacancies_fts")
    rows = conn.execute(
        """
        SELECT v.id, v.title, v.employer, d.raw_text, d.sections_json
        FROM vacancies v
        JOIN description_revisions d ON d.hash = v.current_revision_hash
        """
    ).fetchall()
    count = 0
    for r in rows:
        vid = r["id"]
        sections = json.loads(r["sections_json"] or "{}")
        resp_text = " ".join(sections.get("responsibilities", []))
        terms = conn.execute(
            "SELECT canonical_term, term_kind FROM vacancy_terms WHERE vacancy_id = ?",
            (vid,),
        ).fetchall()
        tools = " ".join(t["canonical_term"] for t in terms if t["term_kind"] in ("tool", "platform", "framework", "language", "protocol"))
        skills = " ".join(t["canonical_term"] for t in terms if t["term_kind"] in ("skill", "certification", "soft_skill"))
        conn.execute(
            """
            INSERT INTO vacancies_fts (vacancy_id, title, employer, responsibilities, tools, skills, description_text)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (vid, r["title"], r["employer"], resp_text, tools, skills, r["raw_text"]),
        )
        count += 1
    return count


def validate_sqlite_file(file_path: Path) -> tuple[bool, str]:
    """Validate that an uploaded/selected file is a genuine JobHunter SQLite backup."""
    try:
        conn = sqlite3.connect(str(file_path))
        try:
            check = conn.execute("PRAGMA quick_check;").fetchone()
            if not check or check[0] != "ok":
                return False, "SQLite integrity check failed."
            tables = {
                row[0]
                for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
            }
            required = {"vacancies", "roles", "sources", "candidate_profile", "schema_migrations"}
            missing = required - tables
            if missing:
                return False, f"Invalid backup schema; missing tables: {', '.join(sorted(missing))}"
            return True, "Valid JobHunter database backup."
        finally:
            conn.close()
    except sqlite3.Error as exc:
        return False, f"SQLite validation error: {exc}"


def restore_backup_bytes(raw_bytes: bytes, db_path: Path | None = None) -> tuple[bool, str]:
    """Validate uploaded SQLite bytes in a confined staging path, backup current DB, and restore."""
    target = db_path or get_db_path()
    backups_dir = get_backups_dir()
    backups_dir.mkdir(parents=True, exist_ok=True)
    staging = backups_dir / f"restore_staging_{uuid.uuid4().hex}.db"
    try:
        staging.write_bytes(raw_bytes)
        ok, msg = validate_sqlite_file(staging)
        if not ok:
            return False, msg
        if target.exists():
            create_backup(target, reason="pre_restore")
        with _DB_LOCK:
            src_conn = sqlite3.connect(str(staging))
            dst_conn = sqlite3.connect(str(target))
            try:
                src_conn.backup(dst_conn)
            finally:
                dst_conn.close()
                src_conn.close()
        init_db(target)
        with db_transaction(target) as conn:
            rebuild_fts_index(conn)
        return True, "Database restored and search index rebuilt successfully."
    finally:
        if staging.exists():
            staging.unlink(missing_ok=True)
