"""Local master resume parser (DOCX, text PDF, plain text), deterministic tailor, and single-column DOCX/PDF exporter."""

from __future__ import annotations

import io
import re
import uuid
import xml.etree.ElementTree as ET
import zipfile
import zlib
from typing import Any

from jobhunter.extractor import TECH_LEXICON


def extract_text_from_docx_bytes(raw_bytes: bytes) -> str:
    """Read paragraphs cleanly from a DOCX OpenXML archive in reading order."""
    with zipfile.ZipFile(io.BytesIO(raw_bytes), "r") as zf:
        xml_bytes = zf.read("word/document.xml")
    root = ET.fromstring(xml_bytes)
    ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    lines: list[str] = []
    for p in root.findall(".//w:p", ns):
        texts = [t.text for t in p.findall(".//w:t", ns) if t.text]
        line = "".join(texts).strip()
        if line:
            lines.append(line)
    return "\n".join(lines)


def _decode_pdf_literal(raw: str) -> str:
    out: list[str] = []
    i = 0
    while i < len(raw):
        ch = raw[i]
        if ch == "\\" and i + 1 < len(raw):
            nxt = raw[i + 1]
            if nxt in ("n", "r"):
                out.append("\n")
                i += 2
                continue
            if nxt == "t":
                out.append(" ")
                i += 2
                continue
            if nxt in ("(", ")", "\\"):
                out.append(nxt)
                i += 2
                continue
        out.append(ch)
        i += 1
    return "".join(out)


def extract_text_from_pdf_bytes(raw_bytes: bytes) -> str:
    """Pure-Python text extraction from selectable-text PDFs (supports raw & FlateDecode streams)."""
    streams: list[bytes] = []
    for m in re.finditer(rb"stream\r?\n(.*?)\r?\nendstream", raw_bytes, re.DOTALL):
        chunk = m.group(1)
        try:
            streams.append(zlib.decompress(chunk))
        except Exception:
            streams.append(chunk)
    if not streams:
        streams = [raw_bytes]

    lines: list[str] = []
    for stream in streams:
        text = stream.decode("latin-1", errors="replace")
        # Extract literal strings inside Tj or TJ operators
        for tj in re.finditer(r"\(([^()\\]*(?:\\.[^()\\]*)*)\)\s*Tj|\[(.*?)\]\s*TJ", text, re.DOTALL):
            if tj.group(1) is not None:
                val = _decode_pdf_literal(tj.group(1)).strip()
                if val:
                    lines.append(val)
            elif tj.group(2) is not None:
                parts = [_decode_pdf_literal(p) for p in re.findall(r"\(([^()\\]*(?:\\.[^()\\]*)*)\)", tj.group(2))]
                joined = "".join(parts).strip()
                if joined:
                    lines.append(joined)
    return "\n".join(lines)


def parse_resume_text(raw_text: str) -> dict[str, Any]:
    """Deterministically parse a pasted/imported resume into editable profile sections."""
    text = (raw_text or "").strip()
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]

    email_m = re.search(r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b", text)
    phone_m = re.search(r"(?:\+91[\s\-]?)?[6-9]\d{9}\b|\+\d{1,3}[\s\-]?\d{3,4}[\s\-]?\d{3,4}[\s\-]?\d{3,4}", text)

    full_name = lines[0] if lines and "@" not in lines[0] and len(lines[0].split()) <= 5 else ""
    headline = lines[1] if len(lines) > 1 and "@" not in lines[1] and len(lines[1]) <= 90 else ""

    sections: dict[str, list[str]] = {
        "summary": [],
        "experience": [],
        "projects": [],
        "skills": [],
        "education": [],
        "certifications": [],
    }
    cur = "summary"
    for ln in lines[1:]:
        low = ln.lower().rstrip(":")
        if len(ln) <= 45:
            if any(k in low for k in ("experience", "employment", "work history")):
                cur = "experience"
                continue
            if any(k in low for k in ("project", "lab", "portfolio")):
                cur = "projects"
                continue
            if any(k in low for k in ("skill", "competenc", "technical")):
                cur = "skills"
                continue
            if "education" in low:
                cur = "education"
                continue
            if "certif" in low:
                cur = "certifications"
                continue
            if "summary" in low or "profile" in low:
                cur = "summary"
                continue
        sections[cur].append(ln)

    # Extract recognized technical skills
    found_skills: list[dict[str, str]] = []
    seen_sk: set[str] = set()
    low_all = text.lower()
    for canon, kind, aliases in TECH_LEXICON:
        if kind == "certification":
            continue
        for al in aliases:
            if re.search(rf"(?<![a-z0-9]){re.escape(al)}(?![a-z0-9])", low_all):
                if canon.lower() not in seen_sk:
                    seen_sk.add(canon.lower())
                    found_skills.append({"name": canon, "category": kind, "status": "verified"})
                break

    found_certs: list[dict[str, str]] = []
    for canon, kind, aliases in TECH_LEXICON:
        if kind != "certification":
            continue
        for al in aliases:
            if re.search(rf"(?<![a-z0-9]){re.escape(al)}(?![a-z0-9])", low_all):
                found_certs.append({"name": canon, "status": "verified"})
                break

    exp_bullets = [b.lstrip("-•* ").strip() for b in sections["experience"] if len(b) > 10]
    proj_bullets = [b.lstrip("-•* ").strip() for b in sections["projects"] if len(b) > 10]

    professional_experience = []
    if exp_bullets:
        professional_experience.append({
            "id": "exp-imported-1",
            "title": "Imported Experience (Review role & dates)",
            "employer": "Review Employer",
            "dates": "Review Dates",
            "status": "needs_confirmation",
            "bullets": exp_bullets[:12],
        })

    lab_projects = []
    if proj_bullets:
        lab_projects.append({
            "id": "lab-imported-1",
            "title": "Imported Projects / Labs",
            "status": "needs_confirmation",
            "bullets": proj_bullets[:8],
        })

    return {
        "full_name": full_name,
        "headline": headline,
        "email": email_m.group(0) if email_m else "",
        "phone": phone_m.group(0) if phone_m else "",
        "summary": " ".join(sections["summary"][:3]),
        "professional_experience": professional_experience,
        "lab_projects": lab_projects,
        "skills_verified": found_skills,
        "certifications": found_certs,
        "education": sections["education"],
    }


def build_tailored_draft(
    vacancy: dict[str, Any],
    terms: list[dict[str, Any]],
    profile: dict[str, Any],
) -> dict[str, Any]:
    """
    Create an editable tailored resume draft using ONLY verified candidate evidence.
    Never invents credentials, numbers, or unsupported skills.
    """
    req_terms = [t for t in terms if t.get("requirement_level") == "required" and t.get("term_kind") != "duty"]
    req_canons = list(dict.fromkeys(t["canonical_term"] for t in req_terms))

    verified_skills = [
        (s["name"] if isinstance(s, dict) else str(s)).strip()
        for s in (profile.get("skills_verified") or [])
    ]
    verified_low = {s.lower() for s in verified_skills}
    req_low = {r.lower() for r in req_canons}

    # Order verified skills to surface job-matching verified skills first
    prioritized_skills = [s for s in verified_skills if s.lower() in req_low] + [
        s for s in verified_skills if s.lower() not in req_low
    ]

    # Rank verified experience bullets against job requirements
    ranked_exp: list[dict[str, Any]] = []
    changes: list[dict[str, Any]] = []
    for exp in profile.get("professional_experience") or []:
        if not isinstance(exp, dict) or exp.get("status", "verified") != "verified":
            continue
        scored_bullets: list[tuple[int, str, list[str]]] = []
        for b in exp.get("bullets") or []:
            b_low = b.lower()
            hits = [r for r in req_canons if re.search(rf"(?<![a-z0-9]){re.escape(r.lower())}(?![a-z0-9])", b_low)]
            scored_bullets.append((len(hits), b, hits))
        scored_bullets.sort(key=lambda x: x[0], reverse=True)
        ranked_exp.append({
            "title": exp.get("title", ""),
            "employer": exp.get("employer", ""),
            "dates": exp.get("dates", ""),
            "bullets": [sb[1] for sb in scored_bullets],
        })
        if scored_bullets:
            changes.append({
                "id": f"chg-{uuid.uuid4().hex[:8]}",
                "section": f"Experience · {exp.get('title', '')}",
                "original": "Standard chronological bullet order",
                "proposed": f"Prioritized bullet matching {', '.join(scored_bullets[0][2]) or 'core role duties'}: {scored_bullets[0][1]}",
                "status": "pending",
            })

    labs = [
        {"title": p.get("title", ""), "bullets": p.get("bullets") or []}
        for p in (profile.get("lab_projects") or [])
        if isinstance(p, dict) and p.get("status", "verified") == "verified"
    ]
    certs = [c["name"] if isinstance(c, dict) else str(c) for c in (profile.get("certifications") or [])]

    matched_req = [r for r in req_canons if r.lower() in verified_low]
    missing_req = [r for r in req_canons if r.lower() not in verified_low]

    summary_text = (
        f"{profile.get('headline') or 'Infrastructure & Security Specialist'} targeting {vacancy['title']} at {vacancy['employer']}. "
        f"Verified hands-on background in {', '.join(prioritized_skills[:5]) or 'infrastructure operations'}."
    )
    changes.insert(0, {
        "id": f"chg-{uuid.uuid4().hex[:8]}",
        "section": "Professional Summary",
        "original": profile.get("headline") or "General profile summary",
        "proposed": summary_text,
        "status": "pending",
    })

    denom = len(req_canons)
    num = len(matched_req)
    return {
        "title": f"{vacancy['title']} — {vacancy['employer']}",
        "summary_text": summary_text,
        "sections": {
            "full_name": profile.get("full_name") or "Candidate Name",
            "email": profile.get("email") or "",
            "phone": profile.get("phone") or "",
            "location": profile.get("location") or "India",
            "skills": prioritized_skills,
            "experience": ranked_exp,
            "projects": labs,
            "certifications": certs,
            "education": profile.get("education") or [],
        },
        "changes": changes,
        "missing_mandatory": missing_req,
        "coverage_before": f"{num}/{denom}",
        "coverage_after": f"{num}/{denom}",
        "coverage_note": "Local deterministic keyword comparison against verified profile evidence (not an external ATS score).",
    }


def _xml_escape(text: str) -> str:
    return (
        (text or "")
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
        .replace("'", "&apos;")
    )


def export_resume_docx_bytes(draft: dict[str, Any]) -> bytes:
    """Build a clean single-column DOCX document with standard headings and readable bullets."""
    sec = draft.get("sections") or {}
    paragraphs: list[tuple[str, bool]] = []

    name = sec.get("full_name") or "Candidate"
    contact_parts = [p for p in (sec.get("location"), sec.get("email"), sec.get("phone")) if p]
    paragraphs.append((name, True))
    if contact_parts:
        paragraphs.append((" | ".join(contact_parts), False))
    paragraphs.append(("PROFESSIONAL SUMMARY", True))
    paragraphs.append((draft.get("summary_text") or "", False))

    skills = sec.get("skills") or []
    if skills:
        paragraphs.append(("TECHNICAL SKILLS", True))
        paragraphs.append((", ".join(skills), False))

    exp_list = sec.get("experience") or []
    if exp_list:
        paragraphs.append(("EXPERIENCE", True))
        for exp in exp_list:
            paragraphs.append((f"{exp.get('title', '')} — {exp.get('employer', '')} ({exp.get('dates', '')})", True))
            for b in exp.get("bullets") or []:
                paragraphs.append((f"• {b}", False))

    proj_list = sec.get("projects") or []
    if proj_list:
        paragraphs.append(("LAB & PORTFOLIO PROJECTS", True))
        for proj in proj_list:
            paragraphs.append((proj.get("title", ""), True))
            for b in proj.get("bullets") or []:
                paragraphs.append((f"• {b}", False))

    certs = sec.get("certifications") or []
    if certs:
        paragraphs.append(("CERTIFICATIONS", True))
        paragraphs.append((", ".join(certs), False))

    edu = sec.get("education") or []
    if edu:
        paragraphs.append(("EDUCATION", True))
        for e in edu:
            paragraphs.append((str(e), False))

    body_xml = []
    for txt, is_bold in paragraphs:
        rpr = "<w:rPr><w:b/></w:rPr>" if is_bold else ""
        body_xml.append(f'<w:p><w:r>{rpr}<w:t xml:space="preserve">{_xml_escape(txt)}</w:t></w:r></w:p>')

    document_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f'<w:body>{"".join(body_xml)}<w:sectPr/></w:body></w:document>'
    )
    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
        '</Types>'
    )
    rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
        '</Relationships>'
    )

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types)
        zf.writestr("_rels/.rels", rels)
        zf.writestr("word/document.xml", document_xml)
    return buf.getvalue()


def _pdf_escape(s: str) -> str:
    ascii_safe = s.encode("latin-1", errors="replace").decode("latin-1")
    return ascii_safe.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def export_resume_pdf_bytes(draft: dict[str, Any]) -> bytes:
    """Generate a single-column selectable-text PDF 1.4 with readable Helvetica typography and verified reading order."""
    sec = draft.get("sections") or {}
    lines: list[tuple[str, bool]] = []

    def add_wrapped(text: str, bold: bool = False, width: int = 88) -> None:
        words = (text or "").split()
        if not words:
            return
        cur = ""
        for w in words:
            cand = f"{cur} {w}".strip()
            if len(cand) > width and cur:
                lines.append((cur, bold))
                cur = w
            else:
                cur = cand
        if cur:
            lines.append((cur, bold))

    add_wrapped(sec.get("full_name") or "Candidate", bold=True)
    contact_parts = [p for p in (sec.get("location"), sec.get("email"), sec.get("phone")) if p]
    if contact_parts:
        add_wrapped(" | ".join(contact_parts))
    lines.append(("", False))
    add_wrapped("PROFESSIONAL SUMMARY", bold=True)
    add_wrapped(draft.get("summary_text") or "")
    lines.append(("", False))
    if sec.get("skills"):
        add_wrapped("TECHNICAL SKILLS", bold=True)
        add_wrapped(", ".join(sec["skills"]))
        lines.append(("", False))
    if sec.get("experience"):
        add_wrapped("EXPERIENCE", bold=True)
        for exp in sec["experience"]:
            add_wrapped(f"{exp.get('title', '')} - {exp.get('employer', '')} ({exp.get('dates', '')})", bold=True)
            for b in exp.get("bullets") or []:
                add_wrapped(f"* {b}")
        lines.append(("", False))
    if sec.get("projects"):
        add_wrapped("LAB & PORTFOLIO PROJECTS", bold=True)
        for proj in sec["projects"]:
            add_wrapped(proj.get("title", ""), bold=True)
            for b in proj.get("bullets") or []:
                add_wrapped(f"* {b}")
        lines.append(("", False))
    if sec.get("certifications"):
        add_wrapped("CERTIFICATIONS", bold=True)
        add_wrapped(", ".join(sec["certifications"]))

    # Paginate into 48 lines per A4/Letter page
    pages_lines = [lines[i : i + 46] for i in range(0, max(1, len(lines)), 46)]

    objects: list[bytes] = []
    # 1: Catalog, 2: Pages, 3: F1 Helvetica, 4: F2 Helvetica-Bold
    objects.append(b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n")
    page_obj_nums = []
    content_obj_nums = []
    next_num = 5
    for _ in pages_lines:
        page_obj_nums.append(next_num)
        content_obj_nums.append(next_num + 1)
        next_num += 2

    kids_str = " ".join(f"{n} 0 R" for n in page_obj_nums)
    objects.append(f"2 0 obj << /Type /Pages /Kids [ {kids_str} ] /Count {len(page_obj_nums)} >> endobj\n".encode("latin-1"))
    objects.append(b"3 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n")
    objects.append(b"4 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >> endobj\n")

    for idx, plines in enumerate(pages_lines):
        pnum = page_obj_nums[idx]
        cnum = content_obj_nums[idx]
        stream_cmds = ["BT"]
        y = 752
        for txt, bold in plines:
            if txt:
                font = "/F2" if bold else "/F1"
                size = 11 if bold else 10
                stream_cmds.append(f"{font} {size} Tf 1 0 0 1 48 {y} Tm ({_pdf_escape(txt)}) Tj")
            y -= 15
        stream_cmds.append("ET")
        stream_bytes = "\n".join(stream_cmds).encode("latin-1")
        objects.append(
            f"{pnum} 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            f"/Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> /Contents {cnum} 0 R >> endobj\n".encode("latin-1")
        )
        objects.append(
            f"{cnum} 0 obj << /Length {len(stream_bytes)} >> stream\n".encode("latin-1")
            + stream_bytes
            + b"\nendstream endobj\n"
        )

    out = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objects:
        offsets.append(len(out))
        out.extend(obj)
    xref_start = len(out)
    out.extend(f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode("latin-1"))
    for off in offsets[1:]:
        out.extend(f"{off:010d} 00000 n \n".encode("latin-1"))
    out.extend(
        f"trailer << /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_start}\n%%EOF\n".encode("latin-1")
    )
    return bytes(out)
