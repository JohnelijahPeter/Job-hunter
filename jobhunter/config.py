"""Application paths, starter role catalog, alias dictionary, and defaults."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any

APP_NAME = "JobHunter"
DB_VERSION = 1
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8765


def is_windows() -> bool:
    return sys.platform == "win32" or os.name == "nt"


def get_base_resource_dir() -> Path:
    """Resolve root folder containing bundled assets whether frozen (PyInstaller) or from source."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(getattr(sys, "_MEIPASS"))
    return Path(__file__).resolve().parent.parent


def get_web_dir() -> Path:
    """Return directory containing built static HTML/CSS/JS UI assets."""
    base = get_base_resource_dir()
    for candidate in (base / "web", base / "dist", Path(__file__).resolve().parent / "web"):
        if candidate.is_dir() and (candidate / "index.html").is_file():
            return candidate
    return base / "dist"


def get_data_dir() -> Path:
    """Return durable user data folder outside the extracted app folder."""
    override = os.environ.get("JOBHUNTER_DATA_DIR", "").strip()
    if override:
        p = Path(override).expanduser().resolve()
    elif is_windows():
        local_app_data = os.environ.get("LOCALAPPDATA", "").strip()
        if local_app_data:
            p = Path(local_app_data) / APP_NAME
        else:
            p = Path.home() / "AppData" / "Local" / APP_NAME
    else:
        xdg_data = os.environ.get("XDG_DATA_HOME", "").strip()
        if xdg_data:
            p = Path(xdg_data) / APP_NAME
        else:
            p = Path.home() / ".local" / "share" / APP_NAME
    p.mkdir(parents=True, exist_ok=True)
    return p


def get_logs_dir() -> Path:
    p = get_data_dir() / "logs"
    p.mkdir(parents=True, exist_ok=True)
    return p


def get_backups_dir() -> Path:
    p = get_data_dir() / "backups"
    p.mkdir(parents=True, exist_ok=True)
    return p


def get_cache_dir() -> Path:
    p = get_data_dir() / "cache"
    p.mkdir(parents=True, exist_ok=True)
    return p


def get_db_path() -> Path:
    return get_data_dir() / "jobhunter.db"


def get_lock_path() -> Path:
    return get_data_dir() / "jobhunter.lock.json"


ROLE_CATEGORIES = [
    "Network and Security",
    "Cloud",
    "Network Automation",
    "AI",
]

# Exact 16 starter roles enabled on first launch + 1 optional disabled preset ("Security Engineer")
STARTER_ROLES: list[dict[str, Any]] = [
    {
        "id": "role-network-engineer",
        "name": "Network Engineer",
        "category": "Network and Security",
        "aliases": ["Network Infrastructure Engineer", "Network Operations Engineer", "WAN Engineer"],
        "required_cues": ["routing", "switching", "wan", "sd-wan", "bgp", "ospf", "vlan", "lan"],
        "excluded_cues": [],
        "require_ai_evidence": False,
        "state": "enabled",
        "is_starter": 1,
        "sort_order": 1,
    },
    {
        "id": "role-network-security-engineer",
        "name": "Network Security Engineer",
        "category": "Network and Security",
        "aliases": ["Firewall Engineer", "Network Firewall Engineer"],
        "required_cues": ["firewall policy", "firewall", "vpn", "network segmentation", "ips", "ids", "ipsec", "palo alto", "fortinet", "meraki"],
        "excluded_cues": [],
        "require_ai_evidence": False,
        "state": "enabled",
        "is_starter": 1,
        "sort_order": 2,
    },
    {
        "id": "role-cloud-network-engineer",
        "name": "Cloud Network Engineer",
        "category": "Network and Security",
        "aliases": ["Cloud Networking Engineer", "AWS Network Engineer", "Hybrid Cloud Network Engineer"],
        "required_cues": ["cloud routing", "private connectivity", "load balancing", "transit gateway", "direct connect", "vpc", "vnet"],
        "excluded_cues": [],
        "require_ai_evidence": False,
        "state": "enabled",
        "is_starter": 1,
        "sort_order": 3,
    },
    {
        "id": "role-azure-network-engineer",
        "name": "Azure Network Engineer",
        "category": "Network and Security",
        "aliases": ["Azure Networking Engineer", "Azure Network Specialist"],
        "required_cues": ["vnet", "expressroute", "azure virtual wan", "azure firewall", "azure networking", "nsg", "application gateway"],
        "excluded_cues": [],
        "require_ai_evidence": False,
        "state": "enabled",
        "is_starter": 1,
        "sort_order": 4,
    },
    {
        "id": "role-cloud-engineer",
        "name": "Cloud Engineer",
        "category": "Cloud",
        "aliases": ["Cloud Operations Engineer", "AWS Cloud Engineer", "GCP Cloud Engineer"],
        "required_cues": ["cloud provisioning", "migration", "cloud operations", "aws", "gcp", "azure", "terraform", "kubernetes"],
        "excluded_cues": [],
        "require_ai_evidence": False,
        "state": "enabled",
        "is_starter": 1,
        "sort_order": 5,
    },
    {
        "id": "role-azure-cloud-engineer",
        "name": "Azure Cloud Engineer",
        "category": "Cloud",
        "aliases": ["Azure Engineer", "Azure Cloud Operations Engineer"],
        "required_cues": ["azure compute", "azure", "identity", "entra", "monitoring", "infrastructure deployments", "arm", "bicep"],
        "excluded_cues": [],
        "require_ai_evidence": False,
        "state": "enabled",
        "is_starter": 1,
        "sort_order": 6,
    },
    {
        "id": "role-cloud-infrastructure-engineer",
        "name": "Cloud Infrastructure Engineer",
        "category": "Cloud",
        "aliases": ["Cloud Platform Engineer", "Infrastructure Engineer (Cloud)"],
        "required_cues": ["cloud infrastructure", "iac", "terraform", "compute", "platform operations", "linux", "kubernetes"],
        "excluded_cues": [],
        "require_ai_evidence": False,
        "state": "enabled",
        "is_starter": 1,
        "sort_order": 7,
    },
    {
        "id": "role-cloud-security-engineer",
        "name": "Cloud Security Engineer",
        "category": "Network and Security",
        "aliases": ["Cloud Infrastructure Security Engineer", "Azure Security Engineer", "AWS Security Engineer"],
        "required_cues": ["cloud iam", "cloud security posture", "cspm", "workload security", "iam", "zero trust", "defender for cloud"],
        "excluded_cues": [],
        "require_ai_evidence": False,
        "state": "enabled",
        "is_starter": 1,
        "sort_order": 8,
    },
    {
        "id": "role-network-automation-engineer",
        "name": "Network Automation Engineer",
        "category": "Network Automation",
        "aliases": ["Network Automation Developer", "Network Programmability Engineer"],
        "required_cues": ["network automation", "automation for network devices", "python", "ansible", "netmiko", "napalm", "yang", "netconf", "restconf"],
        "excluded_cues": [],
        "require_ai_evidence": False,
        "state": "enabled",
        "is_starter": 1,
        "sort_order": 9,
    },
    {
        "id": "role-network-devops-engineer",
        "name": "Network DevOps Engineer (NetDevOps)",
        "category": "Network Automation",
        "aliases": ["NetDevOps Engineer", "Network DevOps Engineer", "NetOps Automation Engineer"],
        "required_cues": ["network configuration pipelines", "ci/cd", "iac", "validation", "netdevops", "ansible", "terraform", "git"],
        "excluded_cues": [],
        "require_ai_evidence": False,
        "state": "enabled",
        "is_starter": 1,
        "sort_order": 10,
    },
    {
        "id": "role-ai-cloud-engineer",
        "name": "AI Cloud Engineer",
        "category": "AI",
        "aliases": ["Cloud AI Engineer", "Azure AI Infrastructure Engineer"],
        "required_cues": ["cloud deployment", "ai workloads", "azure openai", "azure ai", "bedrock", "vertex ai", "sagemaker"],
        "excluded_cues": [],
        "require_ai_evidence": True,
        "state": "enabled",
        "is_starter": 1,
        "sort_order": 11,
    },
    {
        "id": "role-ai-infrastructure-engineer",
        "name": "AI Infrastructure Engineer",
        "category": "AI",
        "aliases": ["ML Infrastructure Engineer", "ML Platform Engineer", "GPU Infrastructure Engineer"],
        "required_cues": ["model serving", "gpu platforms", "mlops infrastructure", "gpu", "cuda", "vllm", "triton", "ray", "mlflow"],
        "excluded_cues": [],
        "require_ai_evidence": True,
        "state": "enabled",
        "is_starter": 1,
        "sort_order": 12,
    },
    {
        "id": "role-ai-engineer",
        "name": "AI Engineer",
        "category": "AI",
        "aliases": ["Generative AI Engineer", "GenAI Engineer", "LLM Engineer"],
        "required_cues": ["ai application development", "rag", "agents", "evaluations", "llm", "generative ai", "prompt engineering"],
        "excluded_cues": [],
        "require_ai_evidence": True,
        "state": "enabled",
        "is_starter": 1,
        "sort_order": 13,
    },
    {
        "id": "role-applied-ai-engineer",
        "name": "Applied AI Engineer",
        "category": "AI",
        "aliases": ["Applied GenAI Engineer", "AI Product Engineer"],
        "required_cues": ["ai features", "real products", "workflows", "applied ai", "llm", "rag", "production ai"],
        "excluded_cues": [],
        "require_ai_evidence": True,
        "state": "enabled",
        "is_starter": 1,
        "sort_order": 14,
    },
    {
        "id": "role-ai-solution-architect",
        "name": "AI Solution Architect",
        "category": "AI",
        "aliases": ["AI Solutions Architect", "GenAI Solutions Architect", "AI/ML Solutions Architect"],
        "required_cues": ["architecture", "integration", "design tradeoffs", "customer requirements", "ai", "llm", "genai"],
        "excluded_cues": [],
        "require_ai_evidence": True,
        "state": "enabled",
        "is_starter": 1,
        "sort_order": 15,
    },
    {
        "id": "role-ai-fde",
        "name": "AI Forward Deployed Engineer (FDE)",
        "category": "AI",
        "aliases": ["Forward Deployed AI Engineer", "Forward Deployed Engineer", "Forward Deployment Engineer"],
        "required_cues": ["implementing ai systems", "integrating llm workflows", "deploying ai solutions", "ai", "llm", "genai", "machine learning"],
        "excluded_cues": [],
        "require_ai_evidence": True,
        "state": "enabled",
        "is_starter": 1,
        "sort_order": 16,
    },
    {
        "id": "role-security-engineer-optional",
        "name": "Security Engineer",
        "category": "Network and Security",
        "aliases": ["Information Security Engineer", "Cybersecurity Engineer", "InfoSec Engineer"],
        "required_cues": ["security", "vulnerability", "incident response", "siem", "compliance", "iam"],
        "excluded_cues": [],
        "require_ai_evidence": False,
        "state": "paused",
        "is_starter": 1,
        "sort_order": 17,
    },
]

DEFAULT_ALIAS_DICTIONARY: dict[str, tuple[str, str]] = {
    "k8s": ("Kubernetes", "platform"),
    "kubernetes": ("Kubernetes", "platform"),
    "tf": ("Terraform", "tool"),
    "terraform": ("Terraform", "tool"),
    "iac": ("Infrastructure as Code", "skill"),
    "infrastructure as code": ("Infrastructure as Code", "skill"),
    "ci/cd": ("CI/CD", "skill"),
    "cicd": ("CI/CD", "skill"),
    "sd-wan": ("SD-WAN", "protocol"),
    "sdwan": ("SD-WAN", "protocol"),
    "bgp": ("BGP", "protocol"),
    "ospf": ("OSPF", "protocol"),
    "ipsec": ("IPsec", "protocol"),
    "vpn": ("VPN", "skill"),
    "vnet": ("Azure VNet", "platform"),
    "expressroute": ("Azure ExpressRoute", "platform"),
    "azure virtual wan": ("Azure Virtual WAN", "platform"),
    "azure firewall": ("Azure Firewall", "tool"),
    "cisco meraki": ("Cisco Meraki", "platform"),
    "meraki": ("Cisco Meraki", "platform"),
    "palo alto": ("Palo Alto Networks", "tool"),
    "fortinet": ("Fortinet FortiGate", "tool"),
    "fortigate": ("Fortinet FortiGate", "tool"),
    "jira service management": ("Jira Service Management", "tool"),
    "jsm": ("Jira Service Management", "tool"),
    "ansible": ("Ansible", "tool"),
    "python": ("Python", "language"),
    "golang": ("Go", "language"),
    "go": ("Go", "language"),
    "bash": ("Bash", "language"),
    "powershell": ("PowerShell", "language"),
    "aws": ("AWS", "platform"),
    "amazon web services": ("AWS", "platform"),
    "azure": ("Microsoft Azure", "platform"),
    "microsoft azure": ("Microsoft Azure", "platform"),
    "gcp": ("Google Cloud Platform", "platform"),
    "google cloud": ("Google Cloud Platform", "platform"),
    "genai": ("Generative AI", "skill"),
    "generative ai": ("Generative AI", "skill"),
    "llm": ("Large Language Models", "skill"),
    "llms": ("Large Language Models", "skill"),
    "rag": ("Retrieval-Augmented Generation", "skill"),
    "mlops": ("MLOps", "skill"),
    "docker": ("Docker", "tool"),
    "linux": ("Linux", "platform"),
    "netmiko": ("Netmiko", "framework"),
    "napalm": ("NAPALM", "framework"),
    "pytorch": ("PyTorch", "framework"),
    "langchain": ("LangChain", "framework"),
    "iam": ("Identity and Access Management", "skill"),
    "zero trust": ("Zero Trust Architecture", "skill"),
    "itil": ("ITIL", "skill"),
    "it service delivery": ("IT Service Delivery", "skill"),
    "firewall governance": ("Firewall Governance", "skill"),
    "network security": ("Network Security", "skill"),
    "wan": ("WAN", "skill"),
    "load balancing": ("Load Balancing", "skill"),
    "observability": ("Observability", "skill"),
    "prometheus": ("Prometheus", "tool"),
    "grafana": ("Grafana", "tool"),
    "github actions": ("GitHub Actions", "tool"),
    "gitlab ci": ("GitLab CI", "tool"),
}

DEFAULT_STARTER_SOURCES: list[dict[str, Any]] = [
    {
        "id": "src-remoteok",
        "name": "RemoteOK Public Feed",
        "adapter_type": "remoteok",
        "base_url": "https://remoteok.com/api",
        "enabled": 1,
        "is_fixture": 0,
        "cadence_minutes": 30,
        "config": {"description": "Public RemoteOK JSON/HTML listing feed filtered for Worldwide / APAC / India remote roles"},
    },
    {
        "id": "src-remotive",
        "name": "Remotive Public Jobs",
        "adapter_type": "remotive",
        "base_url": "https://remotive.com/api/remote-jobs",
        "enabled": 1,
        "is_fixture": 0,
        "cadence_minutes": 30,
        "config": {"description": "Public Remotive remote jobs directory filtered for Worldwide / India eligibility"},
    },
    {
        "id": "src-arbeitnow",
        "name": "Arbeitnow Public Board",
        "adapter_type": "arbeitnow",
        "base_url": "https://www.arbeitnow.com/api/job-board-api",
        "enabled": 1,
        "is_fixture": 0,
        "cadence_minutes": 30,
        "config": {"description": "Public Arbeitnow job board feed"},
    },
    {
        "id": "src-weworkremotely",
        "name": "WeWorkRemotely RSS/HTML",
        "adapter_type": "weworkremotely",
        "base_url": "https://weworkremotely.com/categories/remote-devops-sysadmin-jobs.rss",
        "enabled": 1,
        "is_fixture": 0,
        "cadence_minutes": 30,
        "config": {"description": "Public WeWorkRemotely DevOps & Systems RSS feed"},
    },
    {
        "id": "src-greenhouse-india",
        "name": "India ATS Boards (Greenhouse)",
        "adapter_type": "greenhouse_multi",
        "base_url": "https://boards-api.greenhouse.io/v1/boards",
        "enabled": 1,
        "is_fixture": 0,
        "cadence_minutes": 30,
        "config": {
            "boards": ["cloudflare", "databricks", "rubrik", "zscaler"],
            "description": "Public Greenhouse employer job boards with India & remote engineering openings",
        },
    },
    {
        "id": "src-lever-india",
        "name": "India ATS Boards (Lever)",
        "adapter_type": "lever_multi",
        "base_url": "https://api.lever.co/v0/postings",
        "enabled": 1,
        "is_fixture": 0,
        "cadence_minutes": 30,
        "config": {
            "boards": ["meesho", "cred", "hevo", "fampay"],
            "description": "Public Lever employer job postings filtered for India & remote roles",
        },
    },
    {
        "id": "src-ashby-india",
        "name": "India & Remote ATS (Ashby)",
        "adapter_type": "ashby_multi",
        "base_url": "https://api.ashbyhq.com/posting-api/job-board",
        "enabled": 1,
        "is_fixture": 0,
        "cadence_minutes": 30,
        "config": {
            "boards": ["sarvam", "replit", "cohere", "perplexity"],
            "description": "Public Ashby employer job boards for AI, Cloud, and India/Remote roles",
        },
    },
]

DEFAULT_CANDIDATE_PROFILE: dict[str, Any] = {
    "confirmed": 0,
    "full_name": "",
    "headline": "Network Security & Cloud Infrastructure Specialist",
    "email": "",
    "phone": "",
    "location": "Chennai, India",
    "work_preferences": {
        "preferred_locations": ["India", "Chennai", "Remote India", "Worldwide Remote"],
        "preferred_work_modes": ["remote", "hybrid", "onsite"],
        "min_salary_inr": 0,
        "notice_period_days": 30,
    },
    "professional_experience": [
        {
            "id": "exp-starter-1",
            "title": "Network & IT Service Delivery Engineer (Suggested)",
            "employer": "Confirm your employer name",
            "dates": "Confirm dates",
            "status": "needs_confirmation",
            "bullets": [
                "Managed Cisco Meraki SD-WAN, site-to-site WAN/VPN tunnels, and branch firewall governance across distributed sites.",
                "Administered Jira Service Management workflows, incident triage, and SLA-backed IT service delivery.",
            ],
        }
    ],
    "lab_projects": [
        {
            "id": "lab-starter-1",
            "title": "Home & Cloud Network Automation Lab (Suggested)",
            "status": "needs_confirmation",
            "bullets": [
                "Built reproducible firewall policy and VPN validation labs using Ansible and Python.",
            ],
        }
    ],
    "skills_verified": [],
    "skills_suggested": [
        {"name": "Cisco Meraki", "category": "platform", "source": "starter", "status": "needs_confirmation"},
        {"name": "WAN", "category": "skill", "source": "starter", "status": "needs_confirmation"},
        {"name": "VPN", "category": "skill", "source": "starter", "status": "needs_confirmation"},
        {"name": "Network Security", "category": "skill", "source": "starter", "status": "needs_confirmation"},
        {"name": "Firewall Governance", "category": "skill", "source": "starter", "status": "needs_confirmation"},
        {"name": "Jira Service Management", "category": "tool", "source": "starter", "status": "needs_confirmation"},
        {"name": "IT Service Delivery", "category": "skill", "source": "starter", "status": "needs_confirmation"},
    ],
    "skills_in_progress": [
        {"name": "Terraform", "category": "tool"},
        {"name": "Microsoft Azure", "category": "platform"},
    ],
    "certifications": [],
    "role_priorities": {
        "role-network-security-engineer": "high",
        "role-network-engineer": "high",
        "role-cloud-network-engineer": "high",
        "role-azure-network-engineer": "medium",
        "role-cloud-security-engineer": "medium",
        "role-ai-solution-architect": "stretch",
        "role-ai-fde": "stretch",
    },
    "scoring_weights": {
        "required_skills": 0.40,
        "role_fit": 0.20,
        "experience": 0.15,
        "location_work_mode": 0.15,
        "preferred_skills": 0.10,
    },
    "scoring_thresholds": {
        "apply_now_min": 72,
        "review_min": 48,
    },
}

DEFAULT_SETTINGS: dict[str, Any] = {
    "theme": "dark",
    "refresh_interval_minutes": 30,
    "refresh_paused": False,
    "startup_at_signin": False,
    "close_to_tray": True,
    "preferred_hours_ist": "09:30-18:30",
    "notifications_enabled": False,
    "quiet_hours_ist": "22:00-08:00",
    "notify_min_score": 75,
    "default_location_filter": "India",
    "default_sort_by": "posted_at",
    "default_sort_dir": "desc",
}
