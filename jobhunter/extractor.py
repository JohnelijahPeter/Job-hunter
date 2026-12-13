"""Deterministic HTML/JSON-LD extraction, normalization, India eligibility, salary, openings, and phrase tagging."""

from __future__ import annotations

import hashlib
import html
import json
import re
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from typing import Any
from urllib.parse import urlparse

IST_TZ = timezone(timedelta(hours=5, minutes=30))

# Curated technology/domain lexicon: (canonical_term, term_kind, aliases)
TECH_LEXICON: list[tuple[str, str, list[str]]] = [
    ("Cisco Meraki", "platform", ["cisco meraki", "meraki"]),
    ("Palo Alto Networks", "tool", ["palo alto", "palo alto networks", "pan-os", "panorama"]),
    ("Fortinet FortiGate", "tool", ["fortinet", "fortigate", "fortimanager"]),
    ("Cisco ASA", "tool", ["cisco asa", "firepower", "ftd"]),
    ("Cisco Catalyst", "platform", ["cisco catalyst", "catalyst 9000", "ios-xe"]),
    ("SD-WAN", "protocol", ["sd-wan", "sdwan", "viptela", "velocloud", "silver peak"]),
    ("BGP", "protocol", ["bgp", "border gateway protocol"]),
    ("OSPF", "protocol", ["ospf"]),
    ("VPN", "skill", ["vpn", "ipsec vpn", "ssl vpn", "site-to-site vpn", "remote access vpn"]),
    ("IPsec", "protocol", ["ipsec"]),
    ("Routing", "skill", ["routing", "layer 3 routing", "dynamic routing"]),
    ("Switching", "skill", ["switching", "layer 2", "vlan", "stp", "spanning tree"]),
    ("WAN", "skill", ["wan", "wide area network", "mpls", "leased line"]),
    ("Network Security", "skill", ["network security", "perimeter security"]),
    ("Firewall Governance", "skill", ["firewall governance", "firewall policy", "firewall rule", "firewall management", "rule review"]),
    ("Network Segmentation", "skill", ["network segmentation", "microsegmentation", "zero trust network"]),
    ("Zero Trust Architecture", "skill", ["zero trust", "ztna", "zero trust architecture"]),
    ("Jira Service Management", "tool", ["jira service management", "jsm", "jira service desk"]),
    ("IT Service Delivery", "skill", ["it service delivery", "service delivery", "itil", "incident management", "change management"]),
    ("Azure VNet", "platform", ["vnet", "azure vnet", "virtual network"]),
    ("Azure ExpressRoute", "platform", ["expressroute", "azure expressroute"]),
    ("Azure Virtual WAN", "platform", ["azure virtual wan", "vwan"]),
    ("Azure Firewall", "tool", ["azure firewall"]),
    ("Microsoft Azure", "platform", ["azure", "microsoft azure", "entra id", "azure ad"]),
    ("AWS", "platform", ["aws", "amazon web services", "transit gateway", "direct connect", "vpc"]),
    ("Google Cloud Platform", "platform", ["gcp", "google cloud", "google cloud platform"]),
    ("Terraform", "tool", ["terraform", "tf"]),
    ("Ansible", "tool", ["ansible", "ansible tower", "aap"]),
    ("Infrastructure as Code", "skill", ["iac", "infrastructure as code", "bicep", "cloudformation", "arm templates"]),
    ("CI/CD", "skill", ["ci/cd", "cicd", "continuous integration", "continuous delivery"]),
    ("GitHub Actions", "tool", ["github actions"]),
    ("GitLab CI", "tool", ["gitlab ci"]),
    ("Kubernetes", "platform", ["kubernetes", "k8s", "aks", "eks", "gke"]),
    ("Docker", "tool", ["docker", "containers", "containerization"]),
    ("Linux", "platform", ["linux", "ubuntu", "rhel", "centos"]),
    ("Python", "language", ["python"]),
    ("Go", "language", ["golang", "go programming"]),
    ("Bash", "language", ["bash", "shell scripting"]),
    ("PowerShell", "language", ["powershell"]),
    ("Netmiko", "framework", ["netmiko"]),
    ("NAPALM", "framework", ["napalm"]),
    ("Network Automation", "skill", ["network automation", "netdevops", "network programmability", "automate network configuration"]),
    ("Cloud Routing", "skill", ["cloud routing", "hybrid cloud networking", "private connectivity"]),
    ("Load Balancing", "skill", ["load balancing", "load balancer", "f5", "nginx", "haproxy", "alb", "application gateway"]),
    ("Cloud IAM", "skill", ["cloud iam", "iam", "identity and access management"]),
    ("Cloud Security Posture", "skill", ["cspm", "cloud security posture", "defender for cloud", "wiz", "prisma cloud"]),
    ("Generative AI", "skill", ["genai", "generative ai", "gen ai"]),
    ("Large Language Models", "skill", ["llm", "llms", "large language models", "openai", "azure openai", "anthropic", "claude", "gemini"]),
    ("Retrieval-Augmented Generation", "skill", ["rag", "retrieval-augmented generation", "retrieval augmented generation", "vector database"]),
    ("AI Agents", "skill", ["ai agents", "agentic workflows", "langgraph", "autogen", "crewai"]),
    ("LangChain", "framework", ["langchain"]),
    ("PyTorch", "framework", ["pytorch"]),
    ("MLOps", "skill", ["mlops", "model serving", "vllm", "triton", "ray", "mlflow", "sagemaker", "vertex ai"]),
    ("GPU Infrastructure", "skill", ["gpu", "cuda", "nvidia", "a100", "h100", "infiniband"]),
    ("Prometheus", "tool", ["prometheus"]),
    ("Grafana", "tool", ["grafana"]),
    ("Observability", "skill", ["observability", "monitoring", "splunk", "datadog", "siem"]),
    ("VPN Troubleshooting", "skill", ["vpn troubleshooting", "troubleshoot vpn", "tunnel troubleshooting"]),
    ("CCNA", "certification", ["ccna"]),
    ("CCNP", "certification", ["ccnp"]),
    ("AZ-104", "certification", ["az-104", "azure administrator"]),
    ("AZ-700", "certification", ["az-700", "azure network engineer associate"]),
    ("CKA", "certification", ["cka", "certified kubernetes administrator"]),
    ("CISSP", "certification", ["cissp"]),
]

DUTY_ACTION_VERBS = (
    "design", "architect", "manage", "configure", "automate", "implement",
    "deploy", "maintain", "monitor", "troubleshoot", "secure", "govern",
    "build", "operate", "optimize", "integrate", "migrate", "lead", "collaborate",
)

NEGATION_PATTERNS = re.compile(
    r"\b(?:not required|no experience (?:needed|required)|excluding|without|never|non-|nice not to)\b",
    re.IGNORECASE,
)

BOILERPLATE_PATTERNS = re.compile(
    r"\b(?:equal opportunity employer|eeo|disability|veteran status|accommodation|all qualified applicants|privacy policy|cookie policy)\b",
    re.IGNORECASE,
)

INDIA_CITIES = [
    "chennai", "bengaluru", "bangalore", "hyderabad", "pune", "mumbai",
    "gurugram", "gurgaon", "noida", "delhi", "new delhi", "kolkata",
    "ahmedabad", "kochi", "coimbatore", "thiruvananthapuram", "jaipur", "indore",
]


class _SafeTextHTMLParser(HTMLParser):
    """Strip HTML tags safely while preserving structural newlines and extracting JSON-LD."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.chunks: list[str] = []
        self.json_ld_blocks: list[str] = []
        self._skip_depth = 0
        self._in_json_ld = False
        self._ld_buf: list[str] = []
        self.links: list[tuple[str, str]] = []
        self._current_href: str | None = None
        self._current_link_text: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        attr_map = {k.lower(): (v or "") for k, v in attrs}
        if t == "script":
            stype = attr_map.get("type", "").lower()
            if "ld+json" in stype:
                self._in_json_ld = True
                self._ld_buf = []
            else:
                self._skip_depth += 1
            return
        if t in ("style", "noscript", "svg"):
            self._skip_depth += 1
            return
        if self._skip_depth > 0:
            return
        if t in ("p", "div", "br", "li", "h1", "h2", "h3", "h4", "h5", "tr", "section", "article"):
            self.chunks.append("\n")
        if t == "li":
            self.chunks.append("- ")
        if t == "a":
            href = attr_map.get("href", "").strip()
            if href:
                self._current_href = href
                self._current_link_text = []

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t == "script":
            if self._in_json_ld:
                self.json_ld_blocks.append("".join(self._ld_buf).strip())
                self._in_json_ld = False
                self._ld_buf = []
            elif self._skip_depth > 0:
                self._skip_depth -= 1
            return
        if t in ("style", "noscript", "svg") and self._skip_depth > 0:
            self._skip_depth -= 1
            return
        if t == "a" and self._current_href is not None:
            self.links.append((self._current_href, "".join(self._current_link_text).strip()))
            self._current_href = None
            self._current_link_text = []
        if t in ("p", "div", "li", "h1", "h2", "h3", "h4", "tr"):
            self.chunks.append("\n")

    def handle_data(self, data: str) -> None:
        if self._in_json_ld:
            self._ld_buf.append(data)
            return
        if self._skip_depth > 0:
            return
        self.chunks.append(data)
        if self._current_href is not None:
            self._current_link_text.append(data)


def validate_public_http_url(url: str) -> str | None:
    """Allow strictly http/https URLs; block javascript:, data:, file:, etc."""
    if not url:
        return None
    raw = url.strip()
    try:
        parsed = urlparse(raw)
    except Exception:
        return None
    if parsed.scheme.lower() not in ("http", "https") or not parsed.netloc:
        return None
    return raw


def strip_html_to_text(raw_html: str) -> tuple[str, list[dict[str, Any]], list[tuple[str, str]]]:
    """Return clean plain text, parsed JSON-LD JobPosting dicts, and extracted links."""
    if not raw_html:
        return "", [], []
    parser = _SafeTextHTMLParser()
    parser.feed(html.unescape(raw_html))
    parser.close()
    text = "".join(parser.chunks)
    lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in text.splitlines()]
    clean_lines: list[str] = []
    blank_run = 0
    for ln in lines:
        if not ln:
            blank_run += 1
            if blank_run <= 1:
                clean_lines.append("")
        else:
            blank_run = 0
            clean_lines.append(ln)
    clean_text = "\n".join(clean_lines).strip()

    job_postings: list[dict[str, Any]] = []
    for block in parser.json_ld_blocks:
        if not block:
            continue
        try:
            data = json.loads(block)
        except Exception:
            continue
        candidates = data if isinstance(data, list) else [data]
        for item in list(candidates):
            if isinstance(item, dict) and "@graph" in item and isinstance(item["@graph"], list):
                candidates.extend(item["@graph"])
        for item in candidates:
            if isinstance(item, dict):
                typ = item.get("@type", "")
                types = [typ] if isinstance(typ, str) else (typ if isinstance(typ, list) else [])
                if any(str(t).lower() == "jobposting" for t in types):
                    job_postings.append(item)

    return clean_text, job_postings, parser.links


def compute_text_hash(text: str) -> str:
    norm = re.sub(r"\s+", " ", (text or "").strip().lower())
    return hashlib.sha256(norm.encode("utf-8")).hexdigest()


def detect_sections(text: str) -> dict[str, list[str]]:
    """Split job text into summary, responsibilities, required, preferred, compensation, and company_about."""
    sections: dict[str, list[str]] = {
        "summary": [],
        "responsibilities": [],
        "required": [],
        "preferred": [],
        "compensation": [],
        "company_about": [],
        "general": [],
    }
    current = "summary"
    for raw_line in (text or "").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        low = line.lower().rstrip(":-")
        if len(line) <= 75:
            if any(k in low for k in ("responsibilities", "what you will do", "what you'll do", "key duties", "role overview", "your impact", "deliverables")):
                current = "responsibilities"
                continue
            if any(k in low for k in ("required", "requirements", "must have", "minimum qualifications", "basic qualifications", "what we're looking for", "who you are", "skills & experience", "qualifications")):
                current = "required"
                continue
            if any(k in low for k in ("preferred", "nice to have", "bonus", "good to have", "desired qualifications", "plus")):
                current = "preferred"
                continue
            if any(k in low for k in ("compensation", "salary", "benefits", "perks", "what we offer")):
                current = "compensation"
                continue
            if any(k in low for k in ("about us", "about the company", "who we are", "our company")):
                current = "company_about"
                continue

        if BOILERPLATE_PATTERNS.search(line):
            continue
        sections[current].append(line)
    return sections


def parse_india_eligibility(
    location_text: str,
    full_text: str,
    work_mode_hint: str = "",
) -> tuple[str, str, str, str | None, str | None, str | None, list[str]]:
    """
    Classify location & India eligibility:
    returns (india_eligibility, eligibility_wording, work_mode, city, state, country, permitted_countries).
    Buckets: india_onsite, india_hybrid, india_remote, worldwide_remote, restricted_remote, unclear.
    """
    loc = (location_text or "").strip()
    loc_low = loc.lower()
    body_low = (full_text or "").lower()
    combined = f"{loc_low}\n{body_low[:2500]}"

    city: str | None = None
    for c in INDIA_CITIES:
        if re.search(rf"\b{re.escape(c)}\b", loc_low) or re.search(rf"\b{re.escape(c)}\b", body_low[:1200]):
            city = "Bengaluru" if c in ("bengaluru", "bangalore") else ("Gurugram" if c in ("gurugram", "gurgaon") else c.title())
            break

    has_ist = bool(re.search(r"\b(?:IST|India Standard Time)\b", f"{loc}\n{(full_text or '')[:2500]}"))
    has_india = bool(re.search(r"\bindia\b|tamil nadu|karnataka|maharashtra|telangana|haryana", combined)) or has_ist or city is not None

    # Work mode detection
    wm = (work_mode_hint or "").lower().strip()
    if wm not in ("onsite", "hybrid", "remote"):
        if re.search(r"\bhybrid\b", combined):
            wm = "hybrid"
        elif re.search(r"\bremote\b|\bwork from home\b|\bwfh\b|\bwork from anywhere\b|\bdistributed\b", combined):
            wm = "remote"
        elif re.search(r"\bon-?site\b|\bin-office\b", combined) or city is not None:
            wm = "onsite"
        else:
            wm = "unknown"

    # Explicit restricted remote (US-only, EU-only, UK-only, etc.)
    restricted_match = re.search(
        r"\b(us[- ]only|usa only|united states only|remote\s*[-–(]\s*(?:us|usa|u\.s\.|north america|canada|uk|eu|europe|emea|latam)\b|must be (?:located|based|authorized to work) in (?:the )?(?:us|united states|usa|uk|canada|europe|eu))\b",
        combined,
    )
    us_only_loc = bool(re.search(r"\b(?:us|usa|united states)\b", loc_low)) and not has_india and "worldwide" not in loc_low and "global" not in loc_low and "anywhere" not in loc_low

    worldwide_match = re.search(
        r"\b(worldwide|work from anywhere|global remote|anywhere in the world|remote\s*[-–(]\s*(?:global|worldwide|anywhere))\b",
        combined,
    )
    india_remote_match = re.search(
        r"\b(remote\s*[-–(,]\s*india|india\s*[-–(,]\s*remote|remote in india|anywhere in india|india\s*/\s*remote)\b",
        combined,
    )

    permitted: list[str] = []
    if has_india:
        permitted.append("India")
    if worldwide_match:
        permitted.append("Worldwide")

    if restricted_match or (wm == "remote" and us_only_loc):
        wording = restricted_match.group(0) if restricted_match else f"Location restricted: {loc or 'Non-India region'}"
        return "restricted_remote", wording, "remote", city, None, None, permitted

    if has_india:
        country = "India"
        if wm == "remote" or india_remote_match:
            wording = india_remote_match.group(0) if india_remote_match else (loc or "Remote - India")
            return "india_remote", wording, "remote", city, None, country, permitted
        if wm == "hybrid":
            return "india_hybrid", loc or f"Hybrid - {city or 'India'}", "hybrid", city, None, country, permitted
        return "india_onsite", loc or f"Onsite - {city or 'India'}", wm if wm != "unknown" else "onsite", city, None, country, permitted

    if worldwide_match:
        return "worldwide_remote", worldwide_match.group(0), "remote", None, None, None, permitted

    if wm == "remote":
        return "unclear", loc or "Remote (geography not specified)", "remote", None, None, None, permitted

    return "unclear", loc or "Location not published", wm, None, None, None, permitted


def parse_salary(text: str) -> dict[str, Any]:
    """Parse original salary text and compute unambiguous INR annual figures when possible."""
    raw = (text or "").strip()
    if not raw:
        return {
            "salary_text": None,
            "salary_min": None,
            "salary_max": None,
            "salary_currency": None,
            "salary_period": None,
            "inr_annual_min": None,
            "inr_annual_max": None,
        }

    def _safe_float(val: str | None) -> float | None:
        if not val:
            return None
        cleaned = val.replace(",", "").strip()
        if not cleaned or not any(ch.isdigit() for ch in cleaned):
            return None
        try:
            return float(cleaned)
        except ValueError:
            return None

    # Check LPA / Lakhs INR pattern (e.g. 18 - 25 LPA, ₹18-24 Lakhs)
    lpa = re.search(
        r"(?:₹|\brs\.?|\binr)?\s*(\d+(?:\.\d+)?)\s*(?:[-–to]+\s*(\d+(?:\.\d+)?))?\s*(?:lpa|lakhs?\s*(?:per\s*annum|pa|/yr)?)\b",
        raw,
        re.IGNORECASE,
    )
    if lpa:
        f1 = _safe_float(lpa.group(1))
        if f1 is not None:
            f2 = _safe_float(lpa.group(2))
            smin = f1 * 100_000
            smax = (f2 if f2 is not None else f1) * 100_000
            return {
                "salary_text": lpa.group(0).strip(),
                "salary_min": smin,
                "salary_max": smax,
                "salary_currency": "INR",
                "salary_period": "annual",
                "inr_annual_min": smin,
                "inr_annual_max": smax,
            }

    # Check explicit INR / ₹ amounts
    inr = re.search(
        r"(?:₹|\brs\.?|\binr)\s*(\d[\d,]*(?:\.\d+)?)\s*(?:[-–to]+\s*(?:₹|\brs\.?|\binr)?\s*(\d[\d,]*(?:\.\d+)?))?\s*(?:per\s*(month|annum|year)|/\s*(mo|month|yr|year))?",
        raw,
        re.IGNORECASE,
    )
    if inr:
        v1 = _safe_float(inr.group(1))
        if v1 is not None:
            v2_raw = _safe_float(inr.group(2))
            v2 = v2_raw if v2_raw is not None else v1
            unit = (inr.group(3) or inr.group(4) or "year").lower()
            period = "monthly" if unit.startswith("mo") else "annual"
            mult = 12.0 if period == "monthly" else 1.0
            return {
                "salary_text": inr.group(0).strip(),
                "salary_min": v1,
                "salary_max": v2,
                "salary_currency": "INR",
                "salary_period": period,
                "inr_annual_min": v1 * mult,
                "inr_annual_max": v2 * mult,
            }

    # Check USD / EUR / GBP amounts (no guessed FX conversion to INR)
    fx = re.search(
        r"(\bUSD|\$|\bEUR|€|\bGBP|£)\s*(\d[\d,]*(?:\.\d+)?)(k)?\s*(?:[-–to]+\s*(?:\bUSD|\$|\bEUR|€|\bGBP|£)?\s*(\d[\d,]*(?:\.\d+)?)(k)?)?\s*(?:per\s*(hour|month|year|annum)|/\s*(hr|hour|mo|month|yr|year))?",
        raw,
        re.IGNORECASE,
    )
    if fx:
        sym = fx.group(1).upper()
        cur = "USD" if sym in ("$", "USD") else ("EUR" if sym in ("€", "EUR") else "GBP")
        base1 = _safe_float(fx.group(2))
        if base1 is not None:
            v1 = base1 * (1000.0 if fx.group(3) else 1.0)
            base2 = _safe_float(fx.group(4))
            if base2 is not None:
                v2 = base2 * (1000.0 if fx.group(5) or (fx.group(3) and base2 < 1000) else 1.0)
            else:
                v2 = v1
            unit = (fx.group(6) or fx.group(7) or "").lower()
            if unit.startswith(("hr", "hour")):
                period = "hourly"
            elif unit.startswith("mo"):
                period = "monthly"
            elif unit.startswith(("yr", "year", "annum")) or v1 >= 15000:
                period = "annual"
            else:
                period = "annual"
            return {
                "salary_text": fx.group(0).strip(),
                "salary_min": v1,
                "salary_max": v2,
                "salary_currency": cur,
                "salary_period": period,
                "inr_annual_min": None,
                "inr_annual_max": None,
            }

    return {
        "salary_text": None,
        "salary_min": None,
        "salary_max": None,
        "salary_currency": None,
        "salary_period": None,
        "inr_annual_min": None,
        "inr_annual_max": None,
    }


def parse_openings(text: str) -> dict[str, Any]:
    """
    Parse employer-stated headcount. Never infer headcount from applicant counts or search hits.
    Returns openings_count (int|None), openings_wording, openings_status ('exact'|'range'|'multiple'|'unknown').
    """
    body = text or ""
    # Range check first: e.g. "2-4 openings", "3 to 5 positions"
    rng = re.search(
        r"\b(\d{1,3})\s*(?:-|–|to)\s*(\d{1,3})\s+(?:openings?|positions?|vacancies|roles?|seats?)\b",
        body,
        re.IGNORECASE,
    )
    if rng:
        return {
            "openings_count": None,
            "openings_wording": rng.group(0).strip(),
            "openings_status": "range",
        }

    # Exact count patterns (ignoring "applicants" / "candidates")
    exact_patterns = [
        re.compile(r"\b(?:number\s+of\s+(?:openings?|positions?|vacancies)|openings?|vacancies|headcount)\s*[:\-]?\s*(\d{1,3})\b", re.IGNORECASE),
        re.compile(r"\b(?:hiring|seeking|for)\s+(\d{1,3})\s+(?:openings?|positions?|vacancies|engineers?|architects?|specialists?|roles?)\b", re.IGNORECASE),
        re.compile(r"\b(\d{1,3})\s+(?:openings?|positions?|vacancies)\b", re.IGNORECASE),
    ]
    word_nums = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10}
    for pat in exact_patterns:
        m = pat.search(body)
        if m:
            count = int(m.group(1))
            if 1 <= count <= 500:
                return {
                    "openings_count": count,
                    "openings_wording": m.group(0).strip(),
                    "openings_status": "exact",
                }

    word_m = re.search(
        r"\b(two|three|four|five|six|seven|eight|nine|ten)\s+(?:openings?|positions?|vacancies)\b",
        body,
        re.IGNORECASE,
    )
    if word_m:
        count = word_nums[word_m.group(1).lower()]
        return {
            "openings_count": count,
            "openings_wording": word_m.group(0).strip(),
            "openings_status": "exact",
        }

    mult = re.search(r"\b(?:multiple|several)\s+(?:openings?|positions?|vacancies|roles?)\b", body, re.IGNORECASE)
    if mult:
        return {
            "openings_count": None,
            "openings_wording": "Multiple",
            "openings_status": "multiple",
        }

    return {
        "openings_count": None,
        "openings_wording": "Not disclosed",
        "openings_status": "unknown",
    }


def parse_experience_years(sections: dict[str, list[str]], full_text: str) -> tuple[float | None, float | None, str | None]:
    """Extract candidate experience requirement while ignoring employer history sentences."""
    # Search required/summary/general sections before company_about
    candidate_lines = (
        sections.get("required", [])
        + sections.get("summary", [])
        + sections.get("responsibilities", [])
        + sections.get("general", [])
    )
    for line in candidate_lines:
        for sentence in re.split(r"(?<=[.!?])\s+", line):
            low = sentence.lower()
            if any(marker in low for marker in ("founded", "in business", "our company has", "serving customers for", "years of history")):
                continue
            m = re.search(
                r"\b(\d{1,2})\s*(?:[-–to]+\s*(\d{1,2}))?\s*\+?\s*(?:years?|yrs)\s+(?:of\s+)?(?:relevant\s+|hands-on\s+|professional\s+)?(?:experience|work|background)?",
                sentence,
                re.IGNORECASE,
            )
            if m:
                emin = float(m.group(1))
                emax = float(m.group(2)) if m.group(2) else None
                if emin <= 25:
                    return emin, emax, m.group(0).strip()
    return None, None, None


def extract_terms_and_duties(
    sections: dict[str, list[str]],
    alias_dict: dict[str, tuple[str, str]] | None = None,
) -> list[dict[str, str]]:
    """
    Extract exact employer phrases for tools, skills, platforms, protocols, certifications, and duties.
    Returns list of {term, canonical_term, term_kind, requirement_level, source_sentence}.
    """
    extracted: list[dict[str, str]] = []
    seen_keys: set[tuple[str, str, str]] = set()

    def scan_lines(lines: list[str], default_level: str) -> None:
        for sentence in lines:
            if not sentence or BOILERPLATE_PATTERNS.search(sentence):
                continue
            if NEGATION_PATTERNS.search(sentence):
                continue
            sent_low = sentence.lower()
            level = default_level
            if re.search(r"\b(?:preferred|nice to have|bonus|plus|desired)\b", sent_low):
                level = "preferred"
            elif re.search(r"\b(?:must have|required|mandatory|minimum|essential)\b", sent_low):
                level = "required"

            # Match lexicon terms with word boundaries
            for canonical, kind, aliases in TECH_LEXICON:
                for alias in aliases:
                    pat = re.compile(rf"(?<![A-Za-z0-9]){re.escape(alias)}(?![A-Za-z0-9])", re.IGNORECASE)
                    m = pat.search(sentence)
                    if m:
                        employer_term = m.group(0)
                        canon = canonical
                        if alias_dict and employer_term.lower() in alias_dict:
                            canon = alias_dict[employer_term.lower()][0]
                        key = (canon.lower(), kind, level)
                        if key not in seen_keys:
                            seen_keys.add(key)
                            extracted.append(
                                {
                                    "term": employer_term,
                                    "canonical_term": canon,
                                    "term_kind": kind,
                                    "requirement_level": level,
                                    "source_sentence": sentence[:320],
                                }
                            )
                        break

            # Extract duty phrases in responsibilities section
            if default_level == "required" or any(sent_low.lstrip("- •").startswith(v + " ") for v in DUTY_ACTION_VERBS):
                cleaned_duty = sentence.lstrip("- •").strip()
                if 15 <= len(cleaned_duty) <= 180 and any(cleaned_duty.lower().startswith(v + " ") for v in DUTY_ACTION_VERBS):
                    duty_short = cleaned_duty.split(".")[0][:120].strip()
                    key = (duty_short.lower(), "duty", "required")
                    if key not in seen_keys:
                        seen_keys.add(key)
                        extracted.append(
                            {
                                "term": duty_short,
                                "canonical_term": duty_short,
                                "term_kind": "duty",
                                "requirement_level": "required",
                                "source_sentence": sentence[:320],
                            }
                        )

    scan_lines(sections.get("required", []), "required")
    scan_lines(sections.get("responsibilities", []), "required")
    scan_lines(sections.get("preferred", []), "preferred")
    scan_lines(sections.get("summary", []) + sections.get("general", []), "mentioned")
    return extracted


def extract_contacts(text: str, links: list[tuple[str, str]], source_url: str) -> list[dict[str, str | None]]:
    """Extract only explicitly published recruitment contacts; skip generic/noreply addresses."""
    contacts: list[dict[str, str | None]] = []
    skip_prefixes = ("noreply", "no-reply", "donotreply", "privacy", "legal", "abuse", "support", "info", "press")
    emails = re.findall(r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b", text or "")
    seen_emails: set[str] = set()
    for em in emails:
        low = em.lower()
        local_part = low.split("@")[0]
        if any(local_part.startswith(p) for p in skip_prefixes):
            continue
        if low in seen_emails:
            continue
        seen_emails.add(low)
        contacts.append(
            {
                "name": None,
                "designation": "Published Recruitment Contact",
                "email": em,
                "phone": None,
                "contact_url": None,
                "source_url": source_url,
            }
        )
    for href, label in links:
        if href.lower().startswith("mailto:"):
            em = href[7:].split("?")[0].strip()
            if em and em.lower() not in seen_emails and not any(em.lower().startswith(p) for p in skip_prefixes):
                seen_emails.add(em.lower())
                contacts.append(
                    {
                        "name": label or None,
                        "designation": "Published Recruitment Contact",
                        "email": em,
                        "phone": None,
                        "contact_url": None,
                        "source_url": source_url,
                    }
                )
    return contacts


def infer_seniority(title: str, exp_min: float | None) -> str:
    low = (title or "").lower()
    if any(k in low for k in ("intern", "trainee", "apprentice")):
        return "Internship"
    if any(k in low for k in ("principal", "staff", "distinguished", "architect")):
        return "Principal / Architect"
    if any(k in low for k in ("lead", "manager", "head of")):
        return "Lead"
    if any(k in low for k in ("senior", "sr.", "sr ", "iii")):
        return "Senior"
    if any(k in low for k in ("junior", "jr.", "associate", "entry")):
        return "Junior"
    if exp_min is not None:
        if exp_min >= 7:
            return "Senior"
        if exp_min >= 3:
            return "Mid-Level"
        return "Junior"
    return "Mid-Level"


def parse_iso_date(raw: str | None) -> tuple[str | None, str]:
    """Parse date strings into UTC ISO-8601 and return (iso_or_none, date_quality)."""
    if not raw:
        return None, "unknown"
    val = str(raw).strip()
    if not val:
        return None, "unknown"
    # Unix epoch seconds/ms
    if re.fullmatch(r"\d{10,13}", val):
        ts = int(val)
        if ts > 10_000_000_000:
            ts = ts // 1000
        dt = datetime.fromtimestamp(ts, tz=timezone.utc)
        return dt.strftime("%Y-%m-%dT%H:%M:%SZ"), "exact"

    for fmt in ("%Y-%m-%dT%H:%M:%SZ", "%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%d", "%a, %d %b %Y %H:%M:%S %z", "%a, %d %b %Y %H:%M:%S %Z"):
        try:
            dt = datetime.strptime(val[:31], fmt)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "exact"
        except ValueError:
            continue
    try:
        dt = datetime.fromisoformat(val.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "exact"
    except ValueError:
        return None, "unknown"


def extract_vacancy_payload(raw_item: dict[str, Any], alias_dict: dict[str, tuple[str, str]] | None = None) -> dict[str, Any]:
    """
    Normalize a raw collected item (HTML, JSON-LD, or ATS payload) into complete structured fields.
    """
    raw_html = raw_item.get("raw_html") or ""
    raw_text_input = raw_item.get("description_text") or ""
    parsed_text, json_lds, links = strip_html_to_text(raw_html)
    full_text = (raw_text_input or parsed_text or "").strip()

    ld = json_lds[0] if json_lds else {}
    title = str(raw_item.get("title") or ld.get("title") or "Untitled Role").strip()
    employer = str(
        raw_item.get("employer")
        or (ld.get("hiringOrganization", {}) or {}).get("name")
        or "Not published"
    ).strip()
    company_site = validate_public_http_url(
        str(raw_item.get("company_site") or (ld.get("hiringOrganization", {}) or {}).get("sameAs") or "")
    )
    source_url = validate_public_http_url(str(raw_item.get("source_url") or "")) or ""
    apply_url = validate_public_http_url(str(raw_item.get("apply_url") or ld.get("url") or ""))
    req_id = str(
        raw_item.get("requisition_id")
        or (ld.get("identifier", {}) or {}).get("value")
        or ""
    ).strip() or None

    location_raw = str(raw_item.get("location") or "").strip()
    if not location_raw and isinstance(ld.get("jobLocation"), dict):
        addr = ld["jobLocation"].get("address", {}) or {}
        parts = [addr.get("addressLocality"), addr.get("addressRegion"), addr.get("addressCountry")]
        location_raw = ", ".join(str(p) for p in parts if p)

    sections = detect_sections(full_text)
    india_elig, elig_wording, work_mode, city, state, country, permitted = parse_india_eligibility(
        location_raw, full_text, work_mode_hint=str(raw_item.get("work_mode") or "")
    )
    salary_source_text = str(raw_item.get("salary_text") or " ".join(sections.get("compensation", [])) or full_text)
    salary_info = parse_salary(salary_source_text)
    openings_info = parse_openings(f"{title}\n{raw_item.get('openings_text') or ''}\n{full_text}")
    exp_min, exp_max, exp_text = parse_experience_years(sections, full_text)
    terms = extract_terms_and_duties(sections, alias_dict=alias_dict)
    contacts = extract_contacts(full_text, links, source_url)

    posted_iso, date_quality = parse_iso_date(raw_item.get("posted_at") or ld.get("datePosted"))
    if raw_item.get("date_quality") in ("exact", "estimated", "repost", "unknown"):
        date_quality = str(raw_item["date_quality"])
    deadline_iso, _ = parse_iso_date(raw_item.get("deadline_at") or ld.get("validThrough"))

    certs = sorted({t["canonical_term"] for t in terms if t["term_kind"] == "certification"})
    emp_type = str(raw_item.get("employment_type") or ld.get("employmentType") or "").strip()
    if not emp_type:
        if re.search(r"\bcontract(?:or)?\b", full_text, re.IGNORECASE):
            emp_type = "Contract"
        elif re.search(r"\bintern(?:ship)?\b", f"{title} {full_text[:400]}", re.IGNORECASE):
            emp_type = "Internship"
        elif re.search(r"\bfull[- ]time\b", full_text, re.IGNORECASE):
            emp_type = "Full-time"
        else:
            emp_type = "Not published"

    seniority = str(raw_item.get("seniority") or infer_seniority(title, exp_min))
    summary = " ".join(sections.get("summary", [])[:2]) or (full_text[:320] + ("..." if len(full_text) > 320 else ""))
    rev_hash = compute_text_hash(full_text)
    word_count = len(full_text.split())
    is_partial = 1 if (word_count < 35 or raw_item.get("is_partial")) else 0

    return {
        "source_id": raw_item.get("source_id", "custom"),
        "source_url": source_url,
        "apply_url": apply_url,
        "direct_apply_available": 1 if (apply_url and apply_url != source_url) or raw_item.get("direct_apply_available") else 0,
        "requisition_id": req_id,
        "employer": employer,
        "company_site": company_site,
        "industry": str(raw_item.get("industry") or "Not published"),
        "department": str(raw_item.get("department") or "Not published"),
        "title": title,
        "normalized_title": re.sub(r"\s+", " ", title.lower()).strip(),
        "seniority": seniority,
        "employment_type": emp_type,
        "location_display": location_raw or ("India" if india_elig.startswith("india_") else "Remote"),
        "city": city,
        "state": state,
        "country": country,
        "work_mode": work_mode,
        "india_eligibility": india_elig,
        "eligibility_wording": elig_wording,
        "permitted_countries": permitted,
        "timezone_overlap": raw_item.get("timezone_overlap"),
        "shift_info": raw_item.get("shift_info"),
        "travel_info": raw_item.get("travel_info"),
        "relocation_info": raw_item.get("relocation_info"),
        "work_auth": raw_item.get("work_auth"),
        **salary_info,
        "benefits_text": " ".join(sections.get("compensation", [])[:3]) or None,
        **openings_info,
        "openings_source": source_url,
        "role_summary": summary,
        "experience_min": exp_min,
        "experience_max": exp_max,
        "experience_text": exp_text,
        "education_text": raw_item.get("education_text"),
        "certifications": certs,
        "application_instructions": raw_item.get("application_instructions"),
        "deadline_at": deadline_iso,
        "posted_at": posted_iso,
        "date_quality": date_quality,
        "status": raw_item.get("status") or "open",
        "is_demo": 1 if raw_item.get("is_demo") else 0,
        "revision_hash": rev_hash,
        "raw_text": full_text,
        "normalized_text": full_text.lower(),
        "sections": sections,
        "word_count": word_count,
        "is_partial": is_partial,
        "terms": terms,
        "contacts": contacts,
    }
