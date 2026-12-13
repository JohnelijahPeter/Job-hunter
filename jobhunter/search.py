"""SQLite FTS5 field-aware search engine, multi-faceted filtering, IST formatting, and deduplicated group totals."""

from __future__ import annotations

import json
import re
import sqlite3
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any

from jobhunter.extractor import IST_TZ
from jobhunter.scorer import score_vacancy_against_profile


def format_ist_display(iso_str: str | None) -> str:
    if not iso_str:
        return "Undated"
    try:
        dt = datetime.fromisoformat(iso_str.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        ist_dt = dt.astimezone(IST_TZ)
        return ist_dt.strftime("%d %b %Y, %I:%M %p IST")
    except Exception:
        return iso_str


def format_age_ist(iso_str: str | None) -> str:
    if not iso_str:
        return "Undated"
    try:
        dt = datetime.fromisoformat(iso_str.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        diff = datetime.now(timezone.utc) - dt
        secs = max(0, int(diff.total_seconds()))
        if secs < 3600:
            return f"{max(1, secs // 60)}m ago"
        if secs < 86400:
            return f"{secs // 3600}h ago"
        return f"{secs // 86400}d ago"
    except Exception:
        return "Unknown"


def _parse_search_query(raw_query: str) -> tuple[list[tuple[str | None, str, bool]], str]:
    """
    Parse field-specific query syntax:
      title:"cloud engineer" tools:terraform OR ansible skills:"vpn troubleshooting" -internship
    Returns (positive_clauses: [(field, term, is_or)], excluded_terms)
    """
    q = (raw_query or "").strip()
    if not q:
        return [], ""

    clauses: list[tuple[str | None, str, bool]] = []
    excludes: list[str] = []
    # Tokenize keeping field:"quoted phrase" intact
    pattern = re.compile(r'(-?(?:title|responsibilities|tools|skills|employer|description):)?(?:"([^"]+)"|(\S+))', re.IGNORECASE)
    next_is_or = False
    for m in pattern.finditer(q):
        field_prefix = m.group(1) or ""
        term = (m.group(2) or m.group(3) or "").strip()
        if not term:
            continue
        upper = term.upper()
        if upper in ("ALL", "AND"):
            next_is_or = False
            continue
        if upper in ("ANY", "OR"):
            next_is_or = True
            continue
        is_neg = field_prefix.startswith("-") or term.startswith("-")
        clean_field = field_prefix.lstrip("-").rstrip(":").lower() or None
        clean_term = term.lstrip("-").strip()
        if not clean_term:
            continue
        if is_neg:
            excludes.append(clean_term.lower())
        else:
            clauses.append((clean_field, clean_term, next_is_or))
            next_is_or = False
    return clauses, " ".join(excludes)


def search_vacancies(conn: sqlite3.Connection, filters: dict[str, Any]) -> dict[str, Any]:
    """
    Execute complete filtered, sorted search over SQLite vacancies and score against candidate profile.
    """
    include_demo = bool(filters.get("include_demo", False))
    active_only = filters.get("active_only", True)
    role_ids: list[str] = list(filters.get("role_ids") or [])
    location_q = (filters.get("location") or "").strip()
    eligibility_filters: list[str] = list(filters.get("eligibility") or [])
    india_eligible_only = filters.get("india_eligible_only", True)
    browse_all_remote = bool(filters.get("browse_all_remote", False))
    strict_filters = bool(filters.get("strict_filters", False))
    work_mode_filter = (filters.get("work_mode") or "").strip().lower()
    seniority_filter = (filters.get("seniority") or "").strip().lower()
    employment_type_filter = (filters.get("employment_type") or "").strip().lower()
    date_preset = (filters.get("date_preset") or "").strip().lower()
    date_from = (filters.get("date_from") or "").strip()
    date_to = (filters.get("date_to") or "").strip()
    exp_max_req = filters.get("experience_max")
    exp_min_req = filters.get("experience_min")
    salary_min_inr = filters.get("salary_min_inr")
    openings_min = filters.get("openings_min")
    openings_max = filters.get("openings_max")
    exact_openings_only = bool(filters.get("exact_openings_only", False))
    unknown_openings_only = bool(filters.get("unknown_openings_only", False))
    direct_apply_only = bool(filters.get("direct_apply_only", False))
    contact_available = bool(filters.get("contact_available", False))
    unapplied_only = bool(filters.get("unapplied_only", False))
    app_status_filter = (filters.get("application_status") or "").strip().lower()
    source_id_filter = (filters.get("source_id") or "").strip()
    deadline_days = filters.get("deadline_within_days")
    match_min = filters.get("match_min")
    required_kw = (filters.get("required_keyword") or "").strip()
    preferred_kw = (filters.get("preferred_keyword") or "").strip()
    query_text = (filters.get("q") or "").strip()
    sort_by = (filters.get("sort_by") or "posted_at").strip().lower()
    sort_dir = "asc" if str(filters.get("sort_dir") or "desc").lower() == "asc" else "desc"

    where = ["1=1"]
    params: list[Any] = []

    if not include_demo:
        where.append("v.is_demo = 0")
    if active_only:
        where.append("v.status = 'open'")

    if eligibility_filters:
        ph = ",".join("?" for _ in eligibility_filters)
        where.append(f"v.india_eligibility IN ({ph})")
        params.extend(eligibility_filters)
    elif browse_all_remote:
        where.append("v.work_mode = 'remote'")
    elif india_eligible_only:
        where.append("v.india_eligibility IN ('india_onsite', 'india_hybrid', 'india_remote', 'worldwide_remote')")

    if location_q and location_q.lower() not in ("india", "all", "anywhere"):
        loc_low = location_q.lower()
        if loc_low == "remote india":
            where.append("v.india_eligibility IN ('india_remote', 'worldwide_remote')")
        else:
            where.append("(LOWER(v.location_display) LIKE ? OR LOWER(COALESCE(v.city,'')) LIKE ? OR LOWER(COALESCE(v.eligibility_wording,'')) LIKE ?)")
            like_val = f"%{loc_low}%"
            params.extend([like_val, like_val, like_val])

    if work_mode_filter and work_mode_filter != "all":
        if strict_filters:
            where.append("LOWER(v.work_mode) = ?")
            params.append(work_mode_filter)
        else:
            where.append("(LOWER(v.work_mode) = ? OR v.work_mode = 'unknown')")
            params.append(work_mode_filter)

    if seniority_filter and seniority_filter != "all":
        if strict_filters:
            where.append("LOWER(COALESCE(v.seniority,'')) = ?")
            params.append(seniority_filter)
        else:
            where.append("(LOWER(COALESCE(v.seniority,'')) = ? OR v.seniority IS NULL OR v.seniority = 'Not published')")
            params.append(seniority_filter)

    if employment_type_filter and employment_type_filter != "all":
        if strict_filters:
            where.append("LOWER(COALESCE(v.employment_type,'')) LIKE ?")
            params.append(f"%{employment_type_filter}%")
        else:
            where.append("(LOWER(COALESCE(v.employment_type,'')) LIKE ? OR v.employment_type IS NULL OR v.employment_type = 'Not published')")
            params.append(f"%{employment_type_filter}%")

    now_dt = datetime.now(timezone.utc)
    preset_map = {"24h": 1, "3d": 3, "7d": 7, "14d": 14, "30d": 30}
    if date_preset in preset_map:
        cutoff = (now_dt - timedelta(days=preset_map[date_preset])).strftime("%Y-%m-%dT%H:%M:%SZ")
        where.append("COALESCE(v.posted_at, v.first_seen_at) >= ?")
        params.append(cutoff)
    if date_from:
        where.append("COALESCE(v.posted_at, v.first_seen_at) >= ?")
        params.append(date_from)
    if date_to:
        where.append("COALESCE(v.posted_at, v.first_seen_at) <= ?")
        params.append(date_to + "T23:59:59Z" if len(date_to) == 10 else date_to)

    if exp_min_req is not None and str(exp_min_req) != "":
        if strict_filters:
            where.append("v.experience_min IS NOT NULL AND v.experience_min >= ?")
            params.append(float(exp_min_req))
        else:
            where.append("(v.experience_min IS NULL OR v.experience_min >= ?)")
            params.append(float(exp_min_req))

    if exp_max_req is not None and str(exp_max_req) != "":
        if strict_filters:
            where.append("v.experience_min IS NOT NULL AND v.experience_min <= ?")
            params.append(float(exp_max_req))
        else:
            where.append("(v.experience_min IS NULL OR v.experience_min <= ?)")
            params.append(float(exp_max_req))

    if salary_min_inr is not None and str(salary_min_inr) != "":
        if strict_filters:
            where.append("v.inr_annual_max IS NOT NULL AND v.inr_annual_max >= ?")
            params.append(float(salary_min_inr))
        else:
            where.append("(v.inr_annual_max IS NULL OR v.inr_annual_max >= ?)")
            params.append(float(salary_min_inr))

    if openings_min is not None and str(openings_min) != "":
        where.append("v.openings_count IS NOT NULL AND v.openings_count >= ?")
        params.append(int(openings_min))
    if openings_max is not None and str(openings_max) != "":
        where.append("v.openings_count IS NOT NULL AND v.openings_count <= ?")
        params.append(int(openings_max))
    if exact_openings_only:
        where.append("v.openings_count IS NOT NULL")
    if unknown_openings_only:
        where.append("v.openings_count IS NULL")

    if direct_apply_only:
        where.append("v.direct_apply_available = 1")
    if contact_available:
        where.append("EXISTS (SELECT 1 FROM vacancy_contacts vc WHERE vc.vacancy_id = v.id)")
    if unapplied_only:
        where.append("NOT EXISTS (SELECT 1 FROM application_events ae WHERE ae.vacancy_id = v.id AND ae.stage IN ('applied', 'interviewing', 'offer'))")
    if app_status_filter and app_status_filter != "all":
        where.append("EXISTS (SELECT 1 FROM shortlist_entries se WHERE se.vacancy_id = v.id AND se.stage = ?)")
        params.append(app_status_filter)
    if source_id_filter:
        where.append("EXISTS (SELECT 1 FROM vacancy_sources vs WHERE vs.vacancy_id = v.id AND vs.source_id = ?)")
        params.append(source_id_filter)
    if deadline_days is not None and str(deadline_days) != "":
        dcut = (now_dt + timedelta(days=int(deadline_days))).strftime("%Y-%m-%dT%H:%M:%SZ")
        where.append("v.deadline_at IS NOT NULL AND v.deadline_at <= ?")
        params.append(dcut)

    sql = f"""
        SELECT v.*, d.raw_text, d.sections_json, d.word_count, d.is_partial,
               se.stage AS shortlist_stage, se.bucket AS shortlist_bucket, se.notes AS shortlist_notes, se.dismissed AS shortlist_dismissed
        FROM vacancies v
        JOIN description_revisions d ON d.hash = v.current_revision_hash
        LEFT JOIN shortlist_entries se ON se.vacancy_id = v.id
        WHERE {' AND '.join(where)}
    """
    rows = [dict(r) for r in conn.execute(sql, params).fetchall()]

    # Preload relationships in batch
    roles_all = {r["id"]: dict(r) for r in conn.execute("SELECT * FROM roles").fetchall()}
    vr_rows = conn.execute("SELECT * FROM vacancy_roles").fetchall()
    vr_map: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in vr_rows:
        rd = dict(r)
        rd["role_name"] = roles_all.get(r["role_id"], {}).get("name", r["role_id"])
        rd["category"] = roles_all.get(r["role_id"], {}).get("category", "")
        vr_map[r["vacancy_id"]].append(rd)

    terms_rows = conn.execute("SELECT vacancy_id, term, canonical_term, term_kind, requirement_level, source_sentence FROM vacancy_terms").fetchall()
    terms_map: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for tr in terms_rows:
        terms_map[tr["vacancy_id"]].append(dict(tr))

    sources_rows = conn.execute(
        """
        SELECT vs.vacancy_id, vs.source_id, vs.source_url, vs.apply_url, s.name AS source_name
        FROM vacancy_sources vs
        LEFT JOIN sources s ON s.id = vs.source_id
        """
    ).fetchall()
    sources_map: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for sr in sources_rows:
        sources_map[sr["vacancy_id"]].append(dict(sr))

    contacts_rows = conn.execute("SELECT * FROM vacancy_contacts").fetchall()
    contacts_map: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for cr in contacts_rows:
        contacts_map[cr["vacancy_id"]].append(dict(cr))

    # Load candidate profile once
    prof_row = conn.execute("SELECT * FROM candidate_profile WHERE id = 1").fetchone()
    profile: dict[str, Any] = {}
    if prof_row:
        profile = {
            "confirmed": prof_row["confirmed"],
            "skills_verified": json.loads(prof_row["skills_verified_json"] or "[]"),
            "skills_suggested": json.loads(prof_row["skills_suggested_json"] or "[]"),
            "skills_in_progress": json.loads(prof_row["skills_in_progress_json"] or "[]"),
            "certifications": json.loads(prof_row["certifications_json"] or "[]"),
            "professional_experience": json.loads(prof_row["professional_experience_json"] or "[]"),
            "lab_projects": json.loads(prof_row["lab_projects_json"] or "[]"),
            "work_preferences": json.loads(prof_row["work_preferences_json"] or "{}"),
            "role_priorities": json.loads(prof_row["role_priorities_json"] or "{}"),
            "scoring_weights": json.loads(prof_row["scoring_weights_json"] or "{}"),
            "scoring_thresholds": json.loads(prof_row["scoring_thresholds_json"] or "{}"),
        }

    # Parse query clauses + required/preferred keywords
    clauses, excludes_str = _parse_search_query(query_text)
    excluded_words = excludes_str.split() if excludes_str else []
    req_kw_list = [k.strip().lower() for k in re.split(r"[,;]+", required_kw) if k.strip()]
    pref_kw_list = [k.strip().lower() for k in re.split(r"[,;]+", preferred_kw) if k.strip()]

    role_filter_set = set(role_ids)
    filtered_results: list[dict[str, Any]] = []

    for r in rows:
        vid = r["id"]
        v_roles = vr_map.get(vid, [])
        if role_filter_set:
            if not any(rm["role_id"] in role_filter_set for rm in v_roles):
                continue

        v_terms = terms_map.get(vid, [])
        sections = json.loads(r["sections_json"] or "{}")
        resp_blob = " ".join(sections.get("responsibilities", [])).lower()
        tools_blob = " ".join(t["canonical_term"] + " " + t["term"] for t in v_terms if t["term_kind"] in ("tool", "platform", "framework", "language", "protocol")).lower()
        skills_blob = " ".join(t["canonical_term"] + " " + t["term"] for t in v_terms if t["term_kind"] in ("skill", "certification", "soft_skill")).lower()
        full_blob = f"{r['title']} {r['employer']} {r['raw_text']}".lower()

        # Exclusions
        if any(ex in full_blob for ex in excluded_words):
            continue

        # Field-specific ALL / ANY query evaluation
        if clauses:
            # Group consecutive OR chains
            groups: list[list[tuple[str | None, str]]] = []
            for field, term, is_or in clauses:
                if is_or and groups:
                    groups[-1].append((field, term))
                else:
                    groups.append([(field, term)])

            def _matches_clause(field: str | None, term: str) -> bool:
                tl = term.lower()
                if field == "title":
                    return tl in r["title"].lower()
                if field == "employer":
                    return tl in r["employer"].lower()
                if field == "responsibilities":
                    return tl in resp_blob or tl in full_blob
                if field == "tools":
                    return tl in tools_blob or tl in full_blob
                if field == "skills":
                    return tl in skills_blob or tl in full_blob
                if field == "description":
                    return tl in r["raw_text"].lower()
                return tl in full_blob or tl in tools_blob or tl in skills_blob

            if not all(any(_matches_clause(f, t) for f, t in grp) for grp in groups):
                continue

        if req_kw_list:
            req_blob = " ".join(t["canonical_term"].lower() + " " + t["term"].lower() for t in v_terms if t["requirement_level"] == "required") + " " + full_blob
            if not all(rk in req_blob for rk in req_kw_list):
                continue

        if pref_kw_list:
            pref_blob = " ".join(t["canonical_term"].lower() + " " + t["term"].lower() for t in v_terms if t["requirement_level"] == "preferred") + " " + full_blob
            if not any(pk in pref_blob for pk in pref_kw_list):
                continue

        score_obj = score_vacancy_against_profile(r, v_terms, v_roles, profile)
        if match_min is not None and str(match_min) != "":
            if score_obj["score"] is None or score_obj["score"] < float(match_min):
                continue

        # Required keyword coverage ratio against this posting's required terms
        req_terms_only = [t for t in v_terms if t["requirement_level"] == "required" and t["term_kind"] != "duty"]
        req_cov = (len(score_obj["matched_required"]) / len(req_terms_only)) if req_terms_only else None

        filtered_results.append({
            "id": vid,
            "title": r["title"],
            "employer": r["employer"],
            "company_site": r["company_site"] or "Not published",
            "industry": r["industry"] or "Not published",
            "department": r["department"] or "Not published",
            "requisition_id": r["requisition_id"] or "Not published",
            "seniority": r["seniority"] or "Not published",
            "employment_type": r["employment_type"] or "Not published",
            "location_display": r["location_display"],
            "city": r["city"],
            "country": r["country"],
            "work_mode": r["work_mode"],
            "india_eligibility": r["india_eligibility"],
            "eligibility_wording": r["eligibility_wording"] or "Not published",
            "salary_text": r["salary_text"] or "Not published",
            "salary_min": r["salary_min"],
            "salary_max": r["salary_max"],
            "salary_currency": r["salary_currency"],
            "salary_period": r["salary_period"],
            "inr_annual_min": r["inr_annual_min"],
            "inr_annual_max": r["inr_annual_max"],
            "openings_count": r["openings_count"],
            "openings_wording": r["openings_wording"] or "Not disclosed",
            "openings_status": r["openings_status"],
            "openings_conflict": bool(r["openings_conflict"]),
            "experience_min": r["experience_min"],
            "experience_text": r["experience_text"] or "Not published",
            "apply_url": r["apply_url"],
            "direct_apply_available": bool(r["direct_apply_available"]),
            "original_listing_url": r["original_listing_url"],
            "deadline_at": r["deadline_at"],
            "posted_at": r["posted_at"],
            "posted_ist": format_ist_display(r["posted_at"]),
            "age_ist": format_age_ist(r["posted_at"] or r["first_seen_at"]),
            "date_quality": r["date_quality"],
            "first_seen_at": r["first_seen_at"],
            "first_seen_ist": format_ist_display(r["first_seen_at"]),
            "last_seen_at": r["last_seen_at"],
            "status": r["status"],
            "is_partial": bool(r["is_partial"]),
            "role_summary": r["role_summary"],
            "matched_roles": v_roles,
            "sources": sources_map.get(vid, []),
            "contacts_count": len(contacts_map.get(vid, [])),
            "contacts": contacts_map.get(vid, []),
            "score": score_obj,
            "required_coverage": req_cov,
            "shortlist_stage": r["shortlist_stage"] if not r["shortlist_dismissed"] else None,
            "shortlist_bucket": r["shortlist_bucket"],
            "shortlist_notes": r["shortlist_notes"] or "",
        })

    # Sorting with unknown values placed LAST in either ascending or descending direction
    reverse = sort_dir == "desc"

    def _sort_key(item: dict[str, Any]) -> tuple[int, Any, Any, str]:
        if sort_by == "posted_at":
            val = item["posted_at"]
            is_unknown = 1 if not val else 0
            # Secondary tie-break: first_seen_at, then stable id
            return (is_unknown, "" if not val else val, item["first_seen_at"], item["id"])
        if sort_by == "first_seen":
            return (0, item["first_seen_at"], item["id"], "")
        if sort_by == "openings":
            val = item["openings_count"]
            return (1 if val is None else 0, val or 0, item["first_seen_at"], item["id"])
        if sort_by == "match_score":
            val = item["score"]["score"]
            return (1 if val is None else 0, val or 0.0, item["first_seen_at"], item["id"])
        if sort_by == "required_coverage":
            val = item["required_coverage"]
            return (1 if val is None else 0, val or 0.0, item["first_seen_at"], item["id"])
        if sort_by == "salary":
            val = item["inr_annual_max"] or item["inr_annual_min"]
            return (1 if val is None else 0, val or 0.0, item["first_seen_at"], item["id"])
        if sort_by == "experience":
            val = item["experience_min"]
            return (1 if val is None else 0, val or 0.0, item["first_seen_at"], item["id"])
        if sort_by == "deadline":
            val = item["deadline_at"]
            return (1 if not val else 0, "" if not val else val, item["first_seen_at"], item["id"])
        if sort_by == "company":
            val = item["employer"]
            unk = 1 if not val or val == "Not published" else 0
            return (unk, (val or "").lower(), item["first_seen_at"], item["id"])
        val = item["posted_at"]
        return (1 if not val else 0, "" if not val else val, item["first_seen_at"], item["id"])

    known_items = [it for it in filtered_results if _sort_key(it)[0] == 0]
    unknown_items = [it for it in filtered_results if _sort_key(it)[0] == 1]
    known_items.sort(key=_sort_key, reverse=reverse)
    # Unknowns always stay last, tie-broken deterministically by first_seen desc & id
    unknown_items.sort(key=lambda it: (it["first_seen_at"], it["id"]), reverse=True)
    sorted_results = known_items + unknown_items

    # Deduplicated group totals for filtered results
    confirmed_openings_sum = sum(it["openings_count"] for it in sorted_results if it["openings_count"] is not None)
    unknown_openings_count = sum(1 for it in sorted_results if it["openings_count"] is None)

    by_role: dict[str, dict[str, Any]] = {}
    by_company: dict[str, dict[str, Any]] = {}
    by_location: dict[str, dict[str, Any]] = {}
    for it in sorted_results:
        op = it["openings_count"]
        for rm in it["matched_roles"]:
            g = by_role.setdefault(rm["role_name"], {"name": rm["role_name"], "postings": 0, "confirmed_openings": 0, "unknown_openings": 0})
            g["postings"] += 1
            if op is not None:
                g["confirmed_openings"] += op
            else:
                g["unknown_openings"] += 1
        cg = by_company.setdefault(it["employer"], {"name": it["employer"], "postings": 0, "confirmed_openings": 0, "unknown_openings": 0})
        cg["postings"] += 1
        if op is not None:
            cg["confirmed_openings"] += op
        else:
            cg["unknown_openings"] += 1
        loc_key = it["city"] or it["eligibility_wording"] or it["location_display"]
        lg = by_location.setdefault(loc_key, {"name": loc_key, "postings": 0, "confirmed_openings": 0, "unknown_openings": 0})
        lg["postings"] += 1
        if op is not None:
            lg["confirmed_openings"] += op
        else:
            lg["unknown_openings"] += 1

    return {
        "total_postings": len(sorted_results),
        "confirmed_openings": confirmed_openings_sum,
        "unknown_openings_postings": unknown_openings_count,
        "groups": {
            "by_role": sorted(by_role.values(), key=lambda x: (x["postings"], x["confirmed_openings"]), reverse=True),
            "by_company": sorted(by_company.values(), key=lambda x: (x["postings"], x["confirmed_openings"]), reverse=True)[:15],
            "by_location": sorted(by_location.values(), key=lambda x: (x["postings"], x["confirmed_openings"]), reverse=True)[:15],
        },
        "items": sorted_results,
    }
