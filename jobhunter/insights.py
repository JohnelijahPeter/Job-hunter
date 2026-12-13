"""Deterministic local market insights, role comparisons, skill-gap simulation, and historical snapshots."""

from __future__ import annotations

import json
import sqlite3
import statistics
import uuid
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any

from jobhunter.db import utc_now_iso
from jobhunter.scorer import score_vacancy_against_profile


def _percentile_median(vals: list[float]) -> float | None:
    if not vals:
        return None
    return round(float(statistics.median(vals)), 2)


def compute_insights(
    conn: sqlite3.Connection,
    include_demo: bool = False,
    role_ids: list[str] | None = None,
    india_eligible_only: bool = True,
    window_days: int = 30,
) -> dict[str, Any]:
    """
    Compute all 5 comprehensive insight views from committed SQLite records.
    Demo fixtures are excluded from live counts by default.
    """
    now_dt = datetime.now(timezone.utc)
    now_iso = now_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    cut_24h = (now_dt - timedelta(hours=24)).strftime("%Y-%m-%dT%H:%M:%SZ")
    cut_7d = (now_dt - timedelta(days=7)).strftime("%Y-%m-%dT%H:%M:%SZ")
    cut_30d = (now_dt - timedelta(days=30)).strftime("%Y-%m-%dT%H:%M:%SZ")
    cut_prev_start = (now_dt - timedelta(days=window_days * 2)).strftime("%Y-%m-%dT%H:%M:%SZ")
    cut_curr_start = (now_dt - timedelta(days=window_days)).strftime("%Y-%m-%dT%H:%M:%SZ")

    where_parts = ["1=1"]
    params: list[Any] = []
    if not include_demo:
        where_parts.append("v.is_demo = 0")
    if india_eligible_only:
        where_parts.append("v.india_eligibility != 'restricted_remote'")

    base_sql = f"""
        SELECT v.*, d.word_count, d.is_partial
        FROM vacancies v
        JOIN description_revisions d ON d.hash = v.current_revision_hash
        WHERE {' AND '.join(where_parts)}
    """
    all_vacancies = [dict(r) for r in conn.execute(base_sql, params).fetchall()]

    # Map vacancy_id -> matched roles
    vr_rows = conn.execute("SELECT vacancy_id, role_id, explanation_excerpt, confidence FROM vacancy_roles").fetchall()
    vac_roles_map: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in vr_rows:
        vac_roles_map[r["vacancy_id"]].append(dict(r))

    if role_ids:
        role_set = set(role_ids)
        all_vacancies = [
            v for v in all_vacancies
            if any(rm["role_id"] in role_set for rm in vac_roles_map.get(v["id"], []))
        ]

    # Load all roles (enabled + paused for historical visibility)
    role_rows = [dict(r) for r in conn.execute("SELECT * FROM roles WHERE state != 'archived' ORDER BY sort_order ASC, name ASC").fetchall()]
    role_map = {r["id"]: r for r in role_rows}

    # Deduplicated overall counts
    active_vacancies = [v for v in all_vacancies if v["status"] == "open"]
    closed_vacancies = [v for v in all_vacancies if v["status"] in ("expired", "confirmed_closed")]

    confirmed_openings_total = sum(v["openings_count"] for v in active_vacancies if v["openings_count"] is not None)
    unknown_openings_postings = sum(1 for v in active_vacancies if v["openings_count"] is None)

    new_24h = sum(1 for v in active_vacancies if v["first_seen_at"] >= cut_24h)
    new_7d = sum(1 for v in active_vacancies if v["first_seen_at"] >= cut_7d)
    new_30d = sum(1 for v in active_vacancies if v["first_seen_at"] >= cut_30d)
    full_desc_count = sum(1 for v in active_vacancies if not v["is_partial"])
    missing_salary_count = sum(1 for v in active_vacancies if not v["salary_text"])

    # 1. Demand by role
    demand_by_role: list[dict[str, Any]] = []
    for role in role_rows:
        rid = role["id"]
        matched_vacs = [v for v in all_vacancies if any(rm["role_id"] == rid for rm in vac_roles_map.get(v["id"], []))]
        active_r = [v for v in matched_vacs if v["status"] == "open"]
        closed_r = [v for v in matched_vacs if v["status"] in ("expired", "confirmed_closed")]
        openings_r = sum(v["openings_count"] for v in active_r if v["openings_count"] is not None)
        unk_r = sum(1 for v in active_r if v["openings_count"] is None)
        remote_elig_r = sum(1 for v in active_r if v["india_eligibility"] in ("india_remote", "worldwide_remote"))
        curr_win = sum(1 for v in matched_vacs if v["first_seen_at"] >= cut_curr_start)
        prev_win = sum(1 for v in matched_vacs if cut_prev_start <= v["first_seen_at"] < cut_curr_start)
        overlap_count = sum(1 for v in active_r if len(vac_roles_map.get(v["id"], [])) > 1)
        demand_by_role.append({
            "role_id": rid,
            "role_name": role["name"],
            "category": role["category"],
            "state": role["state"],
            "active_postings": len(active_r),
            "confirmed_openings": openings_r,
            "unknown_openings_postings": unk_r,
            "new_24h": sum(1 for v in active_r if v["first_seen_at"] >= cut_24h),
            "new_7d": sum(1 for v in active_r if v["first_seen_at"] >= cut_7d),
            "closures": len(closed_r),
            "india_remote_share_pct": round((remote_elig_r / len(active_r)) * 100, 1) if active_r else 0.0,
            "overlapping_postings": overlap_count,
            "current_window_count": curr_win,
            "previous_window_count": prev_win,
            "trend_status": "Insufficient history" if prev_win == 0 and curr_win > 0 else ("baseline" if prev_win == 0 else f"{curr_win - prev_win:+d}"),
        })

    # 2. Skills & responsibilities (count each skill once per vacancy)
    vac_ids = [v["id"] for v in active_vacancies]
    term_rows: list[dict[str, Any]] = []
    if vac_ids:
        placeholders = ",".join("?" for _ in vac_ids)
        term_rows = [
            dict(r)
            for r in conn.execute(
                f"SELECT vacancy_id, canonical_term, term_kind, requirement_level, source_sentence FROM vacancy_terms WHERE vacancy_id IN ({placeholders})",
                vac_ids,
            ).fetchall()
        ]

    skill_vac_sets: dict[tuple[str, str, str], set[str]] = defaultdict(set)
    skill_examples: dict[str, list[str]] = defaultdict(list)
    role_skill_matrix: dict[str, Counter[str]] = defaultdict(Counter)

    for tr in term_rows:
        vid = tr["vacancy_id"]
        canon = tr["canonical_term"]
        kind = tr["term_kind"]
        lvl = tr["requirement_level"]
        skill_vac_sets[(canon, kind, lvl)].add(vid)
        if len(skill_examples[canon]) < 2 and tr["source_sentence"] not in skill_examples[canon]:
            skill_examples[canon].append(tr["source_sentence"])

    # Per-role skill frequency (deduplicated per vacancy)
    vac_unique_terms: dict[str, set[str]] = defaultdict(set)
    for tr in term_rows:
        if tr["term_kind"] != "duty":
            vac_unique_terms[tr["vacancy_id"]].add(tr["canonical_term"])
    for vid, terms_set in vac_unique_terms.items():
        for rm in vac_roles_map.get(vid, []):
            for t in terms_set:
                role_skill_matrix[rm["role_id"]][t] += 1

    # Aggregate top terms cleanly
    total_active = len(active_vacancies) or 1
    term_summary: dict[str, dict[str, Any]] = {}
    for (canon, kind, lvl), vids in skill_vac_sets.items():
        entry = term_summary.setdefault(canon, {
            "term": canon,
            "kind": kind,
            "required_count": 0,
            "preferred_count": 0,
            "mentioned_count": 0,
            "vacancy_ids": set(),
            "examples": skill_examples.get(canon, []),
        })
        entry["vacancy_ids"].update(vids)
        if lvl == "required":
            entry["required_count"] = len(vids)
        elif lvl == "preferred":
            entry["preferred_count"] = len(vids)
        else:
            entry["mentioned_count"] = len(vids)

    top_skills = sorted(
        [
            {
                "term": e["term"],
                "kind": e["kind"],
                "total_vacancies": len(e["vacancy_ids"]),
                "pct_active": round((len(e["vacancy_ids"]) / total_active) * 100, 1),
                "required_count": e["required_count"],
                "preferred_count": e["preferred_count"],
                "examples": e["examples"],
            }
            for e in term_summary.values()
            if e["kind"] != "duty"
        ],
        key=lambda x: (x["total_vacancies"], x["required_count"]),
        reverse=True,
    )[:30]

    top_duties = sorted(
        [
            {
                "term": e["term"],
                "total_vacancies": len(e["vacancy_ids"]),
                "pct_active": round((len(e["vacancy_ids"]) / total_active) * 100, 1),
            }
            for e in term_summary.values()
            if e["kind"] == "duty"
        ],
        key=lambda x: x["total_vacancies"],
        reverse=True,
    )[:15]

    certifications_freq = [s for s in top_skills if s["kind"] == "certification"]

    # 3. Location & compensation
    employer_stats: dict[str, dict[str, Any]] = {}
    city_stats: dict[str, dict[str, Any]] = {}
    eligibility_counts: Counter[str] = Counter()
    salary_buckets: dict[tuple[str, str], list[float]] = defaultdict(list)
    exp_mins: list[float] = []

    for v in active_vacancies:
        emp = v["employer"] or "Not published"
        es = employer_stats.setdefault(emp, {"employer": emp, "postings": 0, "confirmed_openings": 0, "unknown_openings": 0})
        es["postings"] += 1
        if v["openings_count"] is not None:
            es["confirmed_openings"] += v["openings_count"]
        else:
            es["unknown_openings"] += 1

        city_label = v["city"] or ("Remote (Worldwide)" if v["india_eligibility"] == "worldwide_remote" else ("Remote (India)" if v["india_eligibility"] == "india_remote" else v["location_display"]))
        cs = city_stats.setdefault(city_label, {"location": city_label, "postings": 0, "confirmed_openings": 0, "unknown_openings": 0})
        cs["postings"] += 1
        if v["openings_count"] is not None:
            cs["confirmed_openings"] += v["openings_count"]
        else:
            cs["unknown_openings"] += 1

        eligibility_counts[v["india_eligibility"]] += 1
        if v["inr_annual_min"] is not None:
            mid = ((v["inr_annual_min"] + (v["inr_annual_max"] or v["inr_annual_min"])) / 2.0)
            salary_buckets[("INR", "annual")].append(mid)
        elif v["salary_min"] is not None and v["salary_currency"] and v["salary_period"]:
            mid = ((v["salary_min"] + (v["salary_max"] or v["salary_min"])) / 2.0)
            salary_buckets[(v["salary_currency"], v["salary_period"])].append(mid)

        if v["experience_min"] is not None:
            exp_mins.append(float(v["experience_min"]))

    salary_medians = [
        {
            "currency": cur,
            "period": per,
            "sample_size": len(vals),
            "median": _percentile_median(vals),
            "min": round(min(vals), 2),
            "max": round(max(vals), 2),
        }
        for (cur, per), vals in salary_buckets.items()
    ]

    # 4. Personal opportunities + skill-gap simulation
    prof_row = conn.execute("SELECT * FROM candidate_profile WHERE id = 1").fetchone()
    profile_dict: dict[str, Any] = {}
    if prof_row:
        profile_dict = {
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

    terms_by_vac: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for tr in term_rows:
        terms_by_vac[tr["vacancy_id"]].append(tr)

    strong_matches = 0
    nearing_deadline = 0
    gap_counter: Counter[str] = Counter()
    for v in active_vacancies:
        v_roles = [{"role_id": rm["role_id"], "role_name": role_map.get(rm["role_id"], {}).get("name", rm["role_id"]), "confidence": rm["confidence"]} for rm in vac_roles_map.get(v["id"], [])]
        sc = score_vacancy_against_profile(v, terms_by_vac.get(v["id"], []), v_roles, profile_dict)
        if sc["bucket"] == "apply_now":
            strong_matches += 1
        for g in sc["critical_gaps"]:
            gap_counter[g.split(" (")[0]] += 1
        if v["deadline_at"] and v["deadline_at"] <= (now_dt + timedelta(days=7)).strftime("%Y-%m-%dT%H:%M:%SZ"):
            nearing_deadline += 1

    # Application funnel stats
    shortlist_count = conn.execute("SELECT COUNT(*) FROM shortlist_entries WHERE dismissed = 0").fetchone()[0]
    applied_count = conn.execute("SELECT COUNT(DISTINCT vacancy_id) FROM application_events WHERE stage IN ('applied', 'interviewing', 'offer')").fetchone()[0]
    interview_count = conn.execute("SELECT COUNT(DISTINCT vacancy_id) FROM application_events WHERE stage IN ('interviewing', 'offer')").fetchone()[0]

    # Skill simulation: top gap skills that close the most gaps
    skill_simulations = [
        {"skill": sk, "gaps_closed": cnt}
        for sk, cnt in gap_counter.most_common(8)
    ]

    # 5. Collection quality
    sources_rows = [dict(r) for r in conn.execute("SELECT * FROM sources WHERE is_fixture = 0 ORDER BY name").fetchall()]
    active_sources = [s for s in sources_rows if s["enabled"]]
    failed_sources = [s for s in active_sources if s["last_error"]]
    successful_sources = [s for s in active_sources if s["last_success_at"] and not s["last_error"]]
    dupes_removed = sum(int(s["duplicate_count"] or 0) for s in sources_rows)
    partial_count = sum(1 for v in active_vacancies if v["is_partial"])

    summary_lines = [
        f"{len(active_vacancies)} active postings ({confirmed_openings_total} confirmed openings, {unknown_openings_postings} undisclosed) across {len(successful_sources)}/{len(active_sources)} active sources.",
        f"{new_24h} newly discovered in the last 24h and {new_7d} in the last 7d; {len(closed_vacancies)} closed postings preserved for history.",
    ]
    if missing_salary_count:
        summary_lines.append(f"Salary is unpublished on {missing_salary_count}/{len(active_vacancies)} active postings.")
    if failed_sources:
        summary_lines.append(f"Coverage warning: {len(failed_sources)} active source(s) reported errors on last attempt.")

    return {
        "generated_at": now_iso,
        "denominators": {
            "active_postings": len(active_vacancies),
            "confirmed_openings": confirmed_openings_total,
            "unknown_openings_postings": unknown_openings_postings,
            "new_24h": new_24h,
            "new_7d": new_7d,
            "new_30d": new_30d,
            "closed_postings": len(closed_vacancies),
            "full_description_count": full_desc_count,
            "full_description_pct": round((full_desc_count / len(active_vacancies)) * 100, 1) if active_vacancies else 0.0,
            "missing_salary_count": missing_salary_count,
            "active_sources_count": len(active_sources),
            "successful_sources_count": len(successful_sources),
        },
        "demand_by_role": demand_by_role,
        "skills_and_responsibilities": {
            "top_skills": top_skills,
            "top_duties": top_duties,
            "certifications": certifications_freq,
            "role_skill_matrix": {
                role_map[rid]["name"]: dict(cnt.most_common(8))
                for rid, cnt in role_skill_matrix.items()
                if rid in role_map
            },
        },
        "location_and_compensation": {
            "top_employers": sorted(employer_stats.values(), key=lambda x: (x["postings"], x["confirmed_openings"]), reverse=True)[:15],
            "top_locations": sorted(city_stats.values(), key=lambda x: (x["postings"], x["confirmed_openings"]), reverse=True)[:15],
            "eligibility_breakdown": dict(eligibility_counts),
            "salary_medians": salary_medians,
            "experience_median_years": _percentile_median(exp_mins),
            "experience_sample_size": len(exp_mins),
        },
        "personal_opportunities": {
            "profile_confirmed": bool(profile_dict.get("confirmed", 0)),
            "strong_matches": strong_matches,
            "nearing_deadline": nearing_deadline,
            "shortlist_count": shortlist_count,
            "applied_count": applied_count,
            "interview_count": interview_count,
            "shortlist_to_apply_pct": round((applied_count / shortlist_count) * 100, 1) if shortlist_count else 0.0,
            "apply_to_interview_pct": round((interview_count / applied_count) * 100, 1) if applied_count else 0.0,
            "skill_simulations": skill_simulations,
        },
        "collection_quality": {
            "sources": sources_rows,
            "duplicates_removed": dupes_removed,
            "partial_descriptions": partial_count,
            "incomplete_coverage": len(failed_sources) > 0,
            "summary": " ".join(summary_lines),
        },
    }


def capture_insight_snapshot(
    conn: sqlite3.Connection,
    trigger_type: str = "manual",
    title: str = "Market Snapshot",
    filter_scope: dict[str, Any] | None = None,
) -> dict[str, Any]:
    scope = filter_scope or {"india_eligible_only": True, "include_demo": False}
    metrics = compute_insights(
        conn,
        include_demo=bool(scope.get("include_demo", False)),
        role_ids=scope.get("role_ids"),
        india_eligible_only=bool(scope.get("india_eligible_only", True)),
    )
    snap_id = f"snap-{uuid.uuid4().hex[:10]}"
    now = utc_now_iso()
    conn.execute(
        """
        INSERT INTO insight_snapshots (id, title, trigger_type, filter_scope_json, metrics_json, summary_text, source_coverage_json, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            snap_id,
            title,
            trigger_type,
            json.dumps(scope),
            json.dumps(metrics),
            metrics["collection_quality"]["summary"],
            json.dumps(metrics["denominators"]),
            now,
        ),
    )
    return {"id": snap_id, "title": title, "created_at": now, "metrics": metrics}
