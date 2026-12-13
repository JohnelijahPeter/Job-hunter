"""Deterministic role classification, alias collision detection, and full-database reclassification."""

from __future__ import annotations

import json
import re
import sqlite3
from typing import Any


def _phrase_in_text(phrase: str, text_low: str) -> bool:
    p = phrase.strip().lower()
    if not p:
        return False
    return bool(re.search(rf"(?<![a-z0-9]){re.escape(p)}(?![a-z0-9])", text_low))


def _extract_snippet(phrase: str, original_text: str) -> str:
    m = re.search(rf".{{0,45}}(?<![A-Za-z0-9]){re.escape(phrase)}(?![A-Za-z0-9]).{{0,55}}", original_text, re.IGNORECASE | re.DOTALL)
    if m:
        return re.sub(r"\s+", " ", m.group(0)).strip()
    return original_text[:110].strip()


def check_role_collision(conn: sqlite3.Connection, title: str, aliases: list[str] | None = None, exclude_role_id: str | None = None) -> list[dict[str, Any]]:
    """Check duplicate titles or alias collisions against all non-archived roles."""
    candidates = [title.strip().lower()] + [a.strip().lower() for a in (aliases or []) if a.strip()]
    collisions: list[dict[str, Any]] = []
    rows = conn.execute("SELECT id, name, category, aliases_json, state FROM roles WHERE state != 'archived'").fetchall()
    for r in rows:
        if exclude_role_id and r["id"] == exclude_role_id:
            continue
        existing_name = r["name"].strip().lower()
        existing_aliases = [a.strip().lower() for a in json.loads(r["aliases_json"] or "[]")]
        for cand in candidates:
            if not cand:
                continue
            if cand == existing_name:
                collisions.append({"role_id": r["id"], "role_name": r["name"], "match_on": "title", "term": cand})
            elif cand in existing_aliases:
                collisions.append({"role_id": r["id"], "role_name": r["name"], "match_on": "alias", "term": cand})
    return collisions


def classify_vacancy_roles(
    title: str,
    full_text: str,
    roles: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """
    Match a vacancy against all active role profiles.
    - Aliases serve as search/title seeds; ambiguous titles require supporting cues.
    - AI roles require explicit AI delivery/engineering evidence rather than passing AI buzzwords.
    - Keeps every matched role on overlapping listings with an explanation excerpt.
    """
    title_str = (title or "").strip()
    title_low = title_str.lower()
    body_str = (full_text or "").strip()
    body_low = body_str.lower()
    combined_low = f"{title_low}\n{body_low}"

    ai_evidence_cues = [
        "llm", "large language model", "rag", "retrieval-augmented", "generative ai",
        "genai", "agentic", "ai agents", "prompt engineering", "fine-tuning",
        "model serving", "mlops", "gpu cluster", "vllm", "triton", "pytorch",
        "langchain", "azure openai", "bedrock", "vertex ai", "sagemaker",
        "implementing ai systems", "integrating llm workflows", "deploying ai solutions",
        "ai workloads", "ai application", "ai solution",
    ]
    has_strong_ai_evidence = sum(1 for c in ai_evidence_cues if _phrase_in_text(c, combined_low)) >= 1
    ai_in_title = bool(re.search(r"\b(?:ai|genai|generative ai|llm|ml|machine learning)\b", title_low))

    matches: list[dict[str, Any]] = []
    for role in roles:
        if role.get("state") == "archived":
            continue
        rname = role["name"]
        aliases = role.get("aliases", [])
        req_cues = role.get("required_cues", [])
        excl_cues = role.get("excluded_cues", [])
        require_ai = bool(role.get("require_ai_evidence", False))

        # Check exclusions
        if any(_phrase_in_text(ex, combined_low) for ex in excl_cues):
            continue

        # Direct title or alias match
        title_hit: str | None = None
        if _phrase_in_text(rname, title_low):
            title_hit = rname
        else:
            for al in aliases:
                if _phrase_in_text(al, title_low):
                    title_hit = al
                    break

        cue_hits = [cue for cue in req_cues if _phrase_in_text(cue, combined_low)]

        # Special AI guard: avoid false positives when generic cloud role mentions "AI" casually once
        if require_ai:
            if not ai_in_title and not has_strong_ai_evidence:
                continue
            if not ai_in_title and len(cue_hits) < 2 and not any(_phrase_in_text(c, body_low) for c in ["implementing ai systems", "integrating llm workflows", "deploying ai solutions", "rag", "llm", "model serving"]):
                continue
            # Even if "Azure" is in title, "AI Cloud Engineer" needs AI evidence
            if title_hit is None and not (ai_in_title and has_strong_ai_evidence) and len(cue_hits) < 2:
                continue

        matched = False
        match_type = "cue"
        excerpt = ""
        confidence = 0.0

        if title_hit:
            # Ambiguous title like "Forward Deployed Engineer" requires AI evidence for AI FDE
            if "forward deployed engineer" in title_hit.lower() and require_ai and not (ai_in_title or has_strong_ai_evidence):
                continue
            matched = True
            match_type = "title_and_cues" if cue_hits else "title"
            confidence = min(1.0, 0.72 + 0.08 * len(cue_hits))
            if cue_hits:
                excerpt = f"Title matches '{title_hit}'; cues: {_extract_snippet(cue_hits[0], body_str or title_str)}"
            else:
                excerpt = f"Title matches '{title_hit}'"
        elif len(cue_hits) >= 2:
            matched = True
            match_type = "description_cues"
            confidence = min(0.92, 0.45 + 0.12 * len(cue_hits))
            excerpt = f"Matched cues ({', '.join(cue_hits[:3])}): {_extract_snippet(cue_hits[0], body_str)}"

        if matched:
            matches.append(
                {
                    "role_id": role["id"],
                    "role_name": rname,
                    "match_type": match_type,
                    "explanation_excerpt": excerpt[:220],
                    "confidence": round(confidence, 3),
                }
            )

    matches.sort(key=lambda m: m["confidence"], reverse=True)
    return matches


def load_roles_for_classification(conn: sqlite3.Connection, include_paused: bool = False) -> list[dict[str, Any]]:
    states = ("enabled", "paused") if include_paused else ("enabled",)
    placeholders = ",".join("?" for _ in states)
    rows = conn.execute(
        f"SELECT * FROM roles WHERE state IN ({placeholders}) ORDER BY sort_order ASC, name ASC",
        states,
    ).fetchall()
    out: list[dict[str, Any]] = []
    for r in rows:
        out.append(
            {
                "id": r["id"],
                "name": r["name"],
                "category": r["category"],
                "aliases": json.loads(r["aliases_json"] or "[]"),
                "required_cues": json.loads(r["required_cues_json"] or "[]"),
                "excluded_cues": json.loads(r["excluded_cues_json"] or "[]"),
                "require_ai_evidence": bool(r["require_ai_evidence"]),
                "state": r["state"],
            }
        )
    return out


def reclassify_all_vacancies(conn: sqlite3.Connection) -> int:
    """Re-run deterministic role classification across all stored vacancy descriptions."""
    roles = load_roles_for_classification(conn, include_paused=False)
    rows = conn.execute(
        """
        SELECT v.id, v.title, d.raw_text
        FROM vacancies v
        JOIN description_revisions d ON d.hash = v.current_revision_hash
        """
    ).fetchall()
    updated = 0
    for r in rows:
        vid = r["id"]
        conn.execute("DELETE FROM vacancy_roles WHERE vacancy_id = ?", (vid,))
        matches = classify_vacancy_roles(r["title"], r["raw_text"], roles)
        for m in matches:
            conn.execute(
                """
                INSERT INTO vacancy_roles (vacancy_id, role_id, match_type, explanation_excerpt, confidence)
                VALUES (?, ?, ?, ?, ?)
                """,
                (vid, m["role_id"], m["match_type"], m["explanation_excerpt"], m["confidence"]),
            )
        updated += 1
    return updated
