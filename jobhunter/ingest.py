"""Transactional vacancy ingestion, deduplication, revision tracking, and FTS5 updates."""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import uuid
from typing import Any

from jobhunter.classifier import classify_vacancy_roles, load_roles_for_classification
from jobhunter.db import utc_now_iso
from jobhunter.extractor import extract_vacancy_payload


def load_alias_dictionary(conn: sqlite3.Connection) -> dict[str, tuple[str, str]]:
    rows = conn.execute("SELECT term, canonical, term_type FROM alias_dictionary").fetchall()
    return {r["term"].lower(): (r["canonical"], r["term_type"]) for r in rows}


def _canonical_url_key(url: str) -> str:
    if not url:
        return ""
    cleaned = re.sub(r"[?#].*$", "", url.strip().lower()).rstrip("/")
    return cleaned


def _find_duplicate_vacancy(conn: sqlite3.Connection, payload: dict[str, Any]) -> sqlite3.Row | None:
    """
    Merge duplicates conservatively:
    1. Canonical source URL match in vacancy_sources
    2. Employer-scoped requisition_id match
    3. Conservative (normalized_title + employer + city_or_country) match when requisition_id is absent
    """
    canon_url = _canonical_url_key(payload.get("source_url") or "")
    if canon_url:
        row = conn.execute(
            """
            SELECT v.* FROM vacancies v
            JOIN vacancy_sources vs ON vs.vacancy_id = v.id
            WHERE vs.canonical_url = ?
            LIMIT 1
            """,
            (canon_url,),
        ).fetchone()
        if row:
            return row

    req_id = (payload.get("requisition_id") or "").strip()
    employer_low = (payload.get("employer") or "").strip().lower()
    if req_id and employer_low and employer_low != "not published":
        row = conn.execute(
            """
            SELECT * FROM vacancies
            WHERE LOWER(employer) = ? AND requisition_id = ?
            LIMIT 1
            """,
            (employer_low, req_id),
        ).fetchone()
        if row:
            return row

    if not req_id and employer_low and employer_low != "not published":
        norm_title = payload["normalized_title"]
        city_or_country = (payload.get("city") or payload.get("country") or payload.get("india_eligibility") or "").lower()
        row = conn.execute(
            """
            SELECT * FROM vacancies
            WHERE LOWER(employer) = ? AND normalized_title = ?
              AND LOWER(COALESCE(city, country, india_eligibility, '')) = ?
              AND (requisition_id IS NULL OR requisition_id = '')
            LIMIT 1
            """,
            (employer_low, norm_title, city_or_country),
        ).fetchone()
        if row:
            return row

    return None


def _upsert_fts_entry(conn: sqlite3.Connection, vacancy_id: str, title: str, employer: str, sections: dict[str, list[str]], terms: list[dict[str, str]], raw_text: str) -> None:
    conn.execute("DELETE FROM vacancies_fts WHERE vacancy_id = ?", (vacancy_id,))
    resp = " ".join(sections.get("responsibilities", []))
    tools = " ".join(t["canonical_term"] for t in terms if t["term_kind"] in ("tool", "platform", "framework", "language", "protocol"))
    skills = " ".join(t["canonical_term"] for t in terms if t["term_kind"] in ("skill", "certification", "soft_skill"))
    conn.execute(
        """
        INSERT INTO vacancies_fts (vacancy_id, title, employer, responsibilities, tools, skills, description_text)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (vacancy_id, title, employer, resp, tools, skills, raw_text),
    )


def ingest_raw_items(conn: sqlite3.Connection, raw_items: list[dict[str, Any]]) -> dict[str, int]:
    """
    Process raw collected records into deduplicated SQLite vacancies, revisions, terms, contacts, and role tags.
    Returns counters: {added, changed, duplicate, skipped}.
    """
    now = utc_now_iso()
    alias_dict = load_alias_dictionary(conn)
    roles = load_roles_for_classification(conn, include_paused=False)

    added = 0
    changed = 0
    duplicate = 0
    added_ids: list[str] = []
    changed_ids: list[str] = []
    item_ids: list[str] = []

    for raw in raw_items:
        payload = extract_vacancy_payload(raw, alias_dict=alias_dict)
        rev_hash = payload["revision_hash"]

        # Store immutable description revision once
        conn.execute(
            """
            INSERT OR IGNORE INTO description_revisions (
                hash, raw_text, normalized_text, sections_json, word_count, is_partial, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                rev_hash,
                payload["raw_text"],
                payload["normalized_text"],
                json.dumps(payload["sections"]),
                payload["word_count"],
                payload["is_partial"],
                now,
            ),
        )

        existing = _find_duplicate_vacancy(conn, payload)
        canon_url = _canonical_url_key(payload.get("source_url") or "")
        role_matches = classify_vacancy_roles(payload["title"], payload["raw_text"], roles)

        if existing is None:
            vid = f"vac-{uuid.uuid4().hex[:12]}"
            canonical_key = hashlib.sha256(
                f"{payload['employer'].lower()}|{payload['normalized_title']}|{payload.get('requisition_id') or canon_url or vid}".encode("utf-8")
            ).hexdigest()[:24]

            conn.execute(
                """
                INSERT INTO vacancies (
                    id, canonical_key, requisition_id, employer, company_site, industry, department,
                    title, normalized_title, seniority, employment_type, location_display, city, state, country,
                    work_mode, india_eligibility, eligibility_wording, permitted_countries_json,
                    timezone_overlap, shift_info, travel_info, relocation_info, work_auth,
                    salary_text, salary_min, salary_max, salary_currency, salary_period,
                    inr_annual_min, inr_annual_max, benefits_text,
                    openings_count, openings_wording, openings_status, openings_conflict, openings_source, openings_verified_at,
                    role_summary, experience_min, experience_max, experience_text, education_text, certifications_json,
                    apply_url, direct_apply_available, original_listing_url, application_instructions,
                    deadline_at, posted_at, date_quality, first_seen_at, last_seen_at, last_verified_at,
                    status, current_revision_hash, is_demo, raw_snippet
                ) VALUES (
                    ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
                    ?, ?, ?, 0, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?
                )
                """,
                (
                    vid, canonical_key, payload["requisition_id"], payload["employer"], payload["company_site"],
                    payload["industry"], payload["department"], payload["title"], payload["normalized_title"],
                    payload["seniority"], payload["employment_type"], payload["location_display"],
                    payload["city"], payload["state"], payload["country"], payload["work_mode"],
                    payload["india_eligibility"], payload["eligibility_wording"], json.dumps(payload["permitted_countries"]),
                    payload["timezone_overlap"], payload["shift_info"], payload["travel_info"],
                    payload["relocation_info"], payload["work_auth"],
                    payload["salary_text"], payload["salary_min"], payload["salary_max"],
                    payload["salary_currency"], payload["salary_period"], payload["inr_annual_min"],
                    payload["inr_annual_max"], payload["benefits_text"],
                    payload["openings_count"], payload["openings_wording"], payload["openings_status"],
                    payload["openings_source"], now, payload["role_summary"],
                    payload["experience_min"], payload["experience_max"], payload["experience_text"],
                    payload["education_text"], json.dumps(payload["certifications"]),
                    payload["apply_url"], payload["direct_apply_available"],
                    payload["source_url"] or payload["apply_url"] or "Not published",
                    payload["application_instructions"], payload["deadline_at"],
                    payload["posted_at"], payload["date_quality"], now, now, now,
                    payload["status"], rev_hash, payload["is_demo"], payload["role_summary"],
                ),
            )
            conn.execute(
                "INSERT INTO vacancy_status_history (vacancy_id, old_status, new_status, reason, changed_at) VALUES (?, NULL, ?, 'first_discovered', ?)",
                (vid, payload["status"], now),
            )
            added += 1
            added_ids.append(vid)
        else:
            vid = existing["id"]
            duplicate += 1
            desc_changed = existing["current_revision_hash"] != rev_hash

            # Check headcount conflict across sources
            conflict = existing["openings_conflict"]
            new_openings_count = existing["openings_count"]
            new_openings_wording = existing["openings_wording"]
            new_openings_status = existing["openings_status"]
            if payload["openings_count"] is not None:
                if existing["openings_count"] is not None and existing["openings_count"] != payload["openings_count"]:
                    conflict = 1
                elif existing["openings_count"] is None:
                    new_openings_count = payload["openings_count"]
                    new_openings_wording = payload["openings_wording"]
                    new_openings_status = payload["openings_status"]

            # Preserve original posted_at across refreshes
            posted_at = existing["posted_at"] or payload["posted_at"]
            date_quality = existing["date_quality"] if existing["posted_at"] else payload["date_quality"]
            apply_url = existing["apply_url"] or payload["apply_url"]
            direct_apply = 1 if (existing["direct_apply_available"] or payload["direct_apply_available"]) else 0

            if desc_changed:
                changed += 1
                changed_ids.append(vid)

            conn.execute(
                """
                UPDATE vacancies SET
                    last_seen_at = ?, last_verified_at = ?, current_revision_hash = ?,
                    location_display = ?, city = ?, state = ?, country = ?, work_mode = ?,
                    india_eligibility = ?, eligibility_wording = ?, permitted_countries_json = ?,
                    openings_count = ?, openings_wording = ?, openings_status = ?, openings_conflict = ?,
                    posted_at = ?, date_quality = ?, apply_url = ?, direct_apply_available = ?,
                    salary_text = COALESCE(salary_text, ?), salary_min = COALESCE(salary_min, ?),
                    salary_max = COALESCE(salary_max, ?), salary_currency = COALESCE(salary_currency, ?),
                    salary_period = COALESCE(salary_period, ?), inr_annual_min = COALESCE(inr_annual_min, ?),
                    inr_annual_max = COALESCE(inr_annual_max, ?)
                WHERE id = ?
                """,
                (
                    now, now, rev_hash if desc_changed else existing["current_revision_hash"],
                    payload["location_display"], payload["city"], payload["state"], payload["country"], payload["work_mode"],
                    payload["india_eligibility"], payload["eligibility_wording"], json.dumps(payload["permitted_countries"]),
                    new_openings_count, new_openings_wording, new_openings_status, conflict,
                    posted_at, date_quality, apply_url, direct_apply,
                    payload["salary_text"], payload["salary_min"], payload["salary_max"],
                    payload["salary_currency"], payload["salary_period"],
                    payload["inr_annual_min"], payload["inr_annual_max"], vid,
                ),
            )

        item_ids.append(vid)

        # Record source link & observation
        src_url = payload["source_url"] or payload["apply_url"] or f"urn:source:{payload['source_id']}:{vid}"
        conn.execute(
            """
            INSERT INTO vacancy_sources (vacancy_id, source_id, source_url, apply_url, canonical_url, requisition_id, first_seen_at, last_seen_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(vacancy_id, source_url) DO UPDATE SET last_seen_at = excluded.last_seen_at, apply_url = COALESCE(vacancy_sources.apply_url, excluded.apply_url)
            """,
            (vid, payload["source_id"], src_url, payload["apply_url"], canon_url or src_url, payload["requisition_id"], now, now),
        )
        conn.execute(
            """
            INSERT INTO vacancy_observations (vacancy_id, source_id, source_url, revision_hash, observed_at, is_duplicate, status_observed, openings_observed, openings_wording)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (vid, payload["source_id"], src_url, rev_hash, now, 1 if existing else 0, payload["status"], payload["openings_count"], payload["openings_wording"]),
        )

        # Keep every matched role across overlapping listings
        for rm in role_matches:
            conn.execute(
                """
                INSERT INTO vacancy_roles (vacancy_id, role_id, match_type, explanation_excerpt, confidence)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(vacancy_id, role_id) DO UPDATE SET
                    confidence = MAX(vacancy_roles.confidence, excluded.confidence),
                    explanation_excerpt = excluded.explanation_excerpt
                """,
                (vid, rm["role_id"], rm["match_type"], rm["explanation_excerpt"], rm["confidence"]),
            )

        # Refresh extracted terms for current revision
        if existing is None or existing["current_revision_hash"] != rev_hash:
            conn.execute("DELETE FROM vacancy_terms WHERE vacancy_id = ?", (vid,))
            for term in payload["terms"]:
                conn.execute(
                    """
                    INSERT INTO vacancy_terms (vacancy_id, revision_hash, term, canonical_term, term_kind, requirement_level, source_sentence)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (vid, rev_hash, term["term"], term["canonical_term"], term["term_kind"], term["requirement_level"], term["source_sentence"]),
                )
            _upsert_fts_entry(conn, vid, payload["title"], payload["employer"], payload["sections"], payload["terms"], payload["raw_text"])

        # Add any explicitly published contacts
        for contact in payload["contacts"]:
            exists_c = conn.execute(
                "SELECT 1 FROM vacancy_contacts WHERE vacancy_id = ? AND COALESCE(email,'') = ? AND COALESCE(contact_url,'') = ?",
                (vid, contact.get("email") or "", contact.get("contact_url") or ""),
            ).fetchone()
            if not exists_c:
                conn.execute(
                    "INSERT INTO vacancy_contacts (vacancy_id, name, designation, email, phone, contact_url, source_url) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (vid, contact.get("name"), contact.get("designation"), contact.get("email"), contact.get("phone"), contact.get("contact_url"), contact["source_url"]),
                )

    return {
        "added": added,
        "changed": changed,
        "duplicate": duplicate,
        "added_ids": added_ids,
        "changed_ids": changed_ids,
        "item_ids": item_ids,
    }
