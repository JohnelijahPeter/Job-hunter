"""Transparent 0-100 candidate match scorer with unknown-vs-mismatch separation and bucket routing."""

from __future__ import annotations

import json
import re
from typing import Any


def _collect_profile_evidence(profile: dict[str, Any]) -> tuple[set[str], set[str], set[str], float | None]:
    """Return (verified_terms_lower, lab_terms_lower, in_progress_terms_lower, approx_years)."""
    verified: set[str] = set()
    lab: set[str] = set()
    in_progress: set[str] = set()

    for item in profile.get("skills_verified", []):
        name = item["name"] if isinstance(item, dict) else str(item)
        if name.strip():
            verified.add(name.strip().lower())

    for cert in profile.get("certifications", []):
        cname = cert["name"] if isinstance(cert, dict) else str(cert)
        if cname.strip():
            verified.add(cname.strip().lower())

    # Also mine confirmed professional experience bullets
    for exp in profile.get("professional_experience", []):
        if isinstance(exp, dict) and exp.get("status", "verified") == "verified":
            text = f"{exp.get('title', '')} {' '.join(exp.get('bullets', []))}".lower()
            for kw in ("cisco meraki", "meraki", "wan", "vpn", "network security", "firewall governance", "jira service management", "it service delivery", "routing", "switching", "sd-wan", "azure", "aws", "python", "ansible", "terraform", "kubernetes", "linux"):
                if re.search(rf"(?<![a-z0-9]){re.escape(kw)}(?![a-z0-9])", text):
                    verified.add(kw)

    for proj in profile.get("lab_projects", []):
        if isinstance(proj, dict) and proj.get("status", "verified") == "verified":
            text = f"{proj.get('title', '')} {' '.join(proj.get('bullets', []))}".lower()
            for kw in ("ansible", "python", "terraform", "kubernetes", "docker", "azure", "aws", "rag", "llm", "firewall", "vpn"):
                if re.search(rf"(?<![a-z0-9]){re.escape(kw)}(?![a-z0-9])", text):
                    lab.add(kw)

    for item in profile.get("skills_in_progress", []):
        name = item["name"] if isinstance(item, dict) else str(item)
        if name.strip():
            in_progress.add(name.strip().lower())

    years = profile.get("years_experience")
    try:
        years_val = float(years) if years is not None else None
    except (TypeError, ValueError):
        years_val = None

    return verified, lab, in_progress, years_val


def score_vacancy_against_profile(
    vacancy: dict[str, Any],
    terms: list[dict[str, Any]],
    matched_roles: list[dict[str, Any]],
    profile: dict[str, Any],
) -> dict[str, Any]:
    """
    Compute transparent 0-100 score normalized over assessable categories.
    Respects unconfirmed profile status ('Profile needed').
    """
    confirmed = bool(profile.get("confirmed", 0))
    if not confirmed:
        return {
            "profile_needed": True,
            "score": None,
            "bucket": "profile_needed",
            "confidence": "none",
            "evidence_coverage_pct": 0,
            "best_role_id": matched_roles[0]["role_id"] if matched_roles else None,
            "best_role_name": matched_roles[0]["role_name"] if matched_roles else None,
            "breakdown": {},
            "matched_required": [],
            "matched_preferred": [],
            "lab_credits": [],
            "critical_gaps": [],
            "missing_listing_data": [],
        }

    weights = profile.get("scoring_weights") or {
        "required_skills": 0.40,
        "role_fit": 0.20,
        "experience": 0.15,
        "location_work_mode": 0.15,
        "preferred_skills": 0.10,
    }
    thresholds = profile.get("scoring_thresholds") or {"apply_now_min": 72, "review_min": 48}
    priorities = profile.get("role_priorities") or {}
    prefs = profile.get("work_preferences") or {}

    verified, lab, in_progress, prof_years = _collect_profile_evidence(profile)

    req_terms = [t for t in terms if t.get("requirement_level") == "required" and t.get("term_kind") != "duty"]
    pref_terms = [t for t in terms if t.get("requirement_level") == "preferred" and t.get("term_kind") != "duty"]

    assessable_weight = 0.0
    weighted_sum = 0.0
    breakdown: dict[str, Any] = {}
    matched_required: list[str] = []
    matched_preferred: list[str] = []
    lab_credits: list[str] = []
    critical_gaps: list[str] = []
    missing_listing_data: list[str] = []

    # 1. Required skills (40%)
    if req_terms:
        req_score_total = 0.0
        for t in req_terms:
            canon = t["canonical_term"]
            low = canon.lower()
            if low in verified:
                req_score_total += 1.0
                matched_required.append(canon)
            elif low in lab:
                req_score_total += 0.55
                lab_credits.append(f"{canon} (lab/portfolio)")
            elif low in in_progress:
                req_score_total += 0.15
                critical_gaps.append(f"{canon} (in progress)")
            else:
                critical_gaps.append(canon)
        cat_score = (req_score_total / len(req_terms)) * 100.0
        w = float(weights.get("required_skills", 0.40))
        assessable_weight += w
        weighted_sum += cat_score * w
        breakdown["required_skills"] = {
            "score": round(cat_score, 1),
            "weight": w,
            "detail": f"{len(matched_required)}/{len(req_terms)} verified, {len(lab_credits)} lab",
        }
    else:
        missing_listing_data.append("Required technical skills not explicitly listed")
        breakdown["required_skills"] = {"score": None, "weight": float(weights.get("required_skills", 0.40)), "detail": "Not published"}

    # 2. Role fit (20%)
    best_role = matched_roles[0] if matched_roles else None
    is_stretch_role = False
    if best_role:
        # Pick highest priority matching role if multiple match
        prio_rank = {"high": 3, "medium": 2, "stretch": 1}
        best_role = max(
            matched_roles,
            key=lambda r: (prio_rank.get(priorities.get(r["role_id"], "medium"), 2), r.get("confidence", 0.5)),
        )
        prio = priorities.get(best_role["role_id"], "medium")
        if prio == "stretch":
            is_stretch_role = True
        base_role_score = min(100.0, float(best_role.get("confidence", 0.7)) * 100.0)
        if prio == "high":
            base_role_score = min(100.0, base_role_score + 8.0)
        w = float(weights.get("role_fit", 0.20))
        assessable_weight += w
        weighted_sum += base_role_score * w
        breakdown["role_fit"] = {
            "score": round(base_role_score, 1),
            "weight": w,
            "detail": f"{best_role['role_name']} ({prio} priority)",
        }
    else:
        w = float(weights.get("role_fit", 0.20))
        assessable_weight += w
        breakdown["role_fit"] = {"score": 30.0, "weight": w, "detail": "No direct target role tag"}
        weighted_sum += 30.0 * w

    # 3. Experience & seniority (15%)
    exp_min = vacancy.get("experience_min")
    if exp_min is not None:
        w = float(weights.get("experience", 0.15))
        assessable_weight += w
        if prof_years is None:
            cat_score = 65.0
            detail = f"Requires {exp_min:g}+ yrs (confirm your total years in profile)"
            missing_listing_data.append("Candidate total years of experience unconfirmed")
        elif prof_years >= float(exp_min):
            cat_score = 100.0
            detail = f"Meets {exp_min:g}+ yrs requirement"
        elif prof_years + 1.5 >= float(exp_min):
            cat_score = 70.0
            detail = f"Close to {exp_min:g}+ yrs requirement"
        else:
            cat_score = 30.0
            detail = f"Gap: requires {exp_min:g}+ yrs"
            critical_gaps.append(f"{exp_min:g}+ years experience")
        weighted_sum += cat_score * w
        breakdown["experience"] = {"score": round(cat_score, 1), "weight": w, "detail": detail}
    else:
        missing_listing_data.append("Years of experience not published")
        breakdown["experience"] = {"score": None, "weight": float(weights.get("experience", 0.15)), "detail": "Not published"}

    # 4. Location & work mode (15%)
    elig = vacancy.get("india_eligibility", "unclear")
    wm = vacancy.get("work_mode", "unknown")
    pref_modes = [m.lower() for m in prefs.get("preferred_work_modes", ["remote", "hybrid", "onsite"])]
    w_loc = float(weights.get("location_work_mode", 0.15))
    unresolved_location = False
    if elig == "restricted_remote":
        assessable_weight += w_loc
        loc_score = 0.0
        critical_gaps.append(f"Location restricted ({vacancy.get('eligibility_wording') or 'Non-India'})")
        breakdown["location_work_mode"] = {"score": 0.0, "weight": w_loc, "detail": "Restricted region"}
    elif elig == "unclear":
        unresolved_location = True
        missing_listing_data.append("Remote/location eligibility for India is unclear")
        breakdown["location_work_mode"] = {"score": None, "weight": w_loc, "detail": "Eligibility unclear"}
    else:
        assessable_weight += w_loc
        loc_score = 100.0 if (wm == "unknown" or wm in pref_modes) else 65.0
        weighted_sum += loc_score * w_loc
        breakdown["location_work_mode"] = {"score": loc_score, "weight": w_loc, "detail": vacancy.get("eligibility_wording") or elig}

    # 5. Preferred skills (10%)
    if pref_terms:
        pref_hits = 0.0
        for t in pref_terms:
            canon = t["canonical_term"]
            low = canon.lower()
            if low in verified:
                pref_hits += 1.0
                matched_preferred.append(canon)
            elif low in lab:
                pref_hits += 0.6
                lab_credits.append(f"{canon} (lab)")
        cat_score = (pref_hits / len(pref_terms)) * 100.0
        w = float(weights.get("preferred_skills", 0.10))
        assessable_weight += w
        weighted_sum += cat_score * w
        breakdown["preferred_skills"] = {
            "score": round(cat_score, 1),
            "weight": w,
            "detail": f"{len(matched_preferred)}/{len(pref_terms)} preferred matched",
        }
    else:
        breakdown["preferred_skills"] = {"score": None, "weight": float(weights.get("preferred_skills", 0.10)), "detail": "None specified"}

    final_score = round(weighted_sum / assessable_weight, 1) if assessable_weight > 0 else 0.0
    total_possible_w = sum(float(v) for v in weights.values()) or 1.0
    evidence_cov = int(round((assessable_weight / total_possible_w) * 100))

    if evidence_cov >= 80:
        confidence = "high"
    elif evidence_cov >= 50:
        confidence = "medium"
    else:
        confidence = "low"

    apply_min = float(thresholds.get("apply_now_min", 72))
    review_min = float(thresholds.get("review_min", 48))

    # Bucket routing: unresolved mandatory or incomplete data routes high scores to Review; stretch roles/gaps to Stretch
    if elig == "restricted_remote":
        bucket = "stretch"
    elif is_stretch_role and len(critical_gaps) > 0:
        bucket = "stretch"
    elif final_score >= apply_min and (unresolved_location or len(missing_listing_data) >= 2 or vacancy.get("is_partial")):
        bucket = "review"
    elif final_score >= apply_min and len(critical_gaps) == 0:
        bucket = "apply_now"
    elif final_score >= review_min:
        bucket = "review"
    else:
        bucket = "stretch"

    return {
        "profile_needed": False,
        "score": final_score,
        "bucket": bucket,
        "confidence": confidence,
        "evidence_coverage_pct": evidence_cov,
        "best_role_id": best_role["role_id"] if best_role else None,
        "best_role_name": best_role["role_name"] if best_role else None,
        "breakdown": breakdown,
        "matched_required": matched_required,
        "matched_preferred": matched_preferred,
        "lab_credits": lab_credits,
        "critical_gaps": critical_gaps,
        "missing_listing_data": missing_listing_data,
    }
