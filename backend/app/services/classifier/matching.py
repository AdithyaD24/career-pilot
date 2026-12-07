"""Pull the company and role out of a message, and match it to one of the user's jobs."""

import re
from email.utils import parseaddr

from app.services.classifier.types import KnownJob, MessageInput

# Domains of email providers and applicant-tracking systems: the sender's domain says
# nothing about the employer there.
GENERIC_DOMAINS = {
    "gmail", "googlemail", "yahoo", "outlook", "hotmail", "icloud", "proton", "protonmail",
    "greenhouse", "greenhouse-mail", "lever", "hire", "myworkday", "workday", "workdaymail",
    "smartrecruiters", "ashbyhq", "icims", "taleo", "successfactors", "jobvite", "bamboohr",
    "linkedin", "indeed", "naukri", "foundit", "wellfound", "angellist", "instahyre", "hirist",
    "cutshort", "glassdoor", "breezy", "recruitee", "workable", "zohorecruit", "freshteam",
    "keka", "darwinbox", "mail", "email", "notifications", "noreply",
}  # fmt: skip
SENDER_NOISE = re.compile(
    r"\b(careers?|jobs?|recruit(ing|ment|er|ers)?|talent( acquisition)?|hiring( team)?|hr|people|team|"
    r"no[- ]?reply|notifications?|via \w+)\b",
    re.IGNORECASE,
)
COMPANY_SUFFIXES = re.compile(
    r"\b(inc|llc|ltd|limited|pvt|private|corp|corporation|co|gmbh|plc|technologies|technology|"
    r"tech|labs?|software|solutions|systems|group|india)\b\.?",
    re.IGNORECASE,
)
SUBJECT_COMPANY = [
    re.compile(p, re.IGNORECASE)
    for p in (
        r"(?:application|applying|applied)\s+(?:to|at|with)\s+(?P<c>[A-Z][\w&.\- ]{1,60}?)(?:\s*[-|:!,(]|\s+for\b|$)",
        r"(?:interview|offer|update|opportunity)\s+(?:with|at|from)\s+(?P<c>[A-Z][\w&.\- ]{1,60}?)(?:\s*[-|:!,(]|\s+for\b|$)",
        r"^(?P<c>[A-Z][\w&.\- ]{1,40}?)\s*[|:-]\s",
    )
]
ROLE_PATTERNS = [
    re.compile(p, re.IGNORECASE)
    for p in (
        r"(?:for|as)\s+(?:the|our|a|an)\s+(?P<r>[\w/&+#.\- ]{3,80}?)\s+(?:position|role|opening|opportunity)\b",
        r"(?:position|role)\s+of\s+(?P<r>[\w/&+#.\- ]{3,80}?)(?:\s+at\b|[.,]|$)",
        r"application\s+for\s+(?P<r>[\w/&+#.\- ]{3,80}?)(?:\s+at\b|\s*[-|(,.]|$)",
    )
]


def _clean(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip(" .,-|:")


def normalize_company(name: str) -> str:
    """'Acme Technologies Pvt. Ltd.' -> 'acme'. Used only for comparing names."""
    name = COMPANY_SUFFIXES.sub(" ", name.lower())
    return re.sub(r"[^a-z0-9]+", " ", name).strip()


def extract_company(message: MessageInput) -> str:
    for pattern in SUBJECT_COMPANY:
        match = pattern.search(message.subject)
        if match:
            return _clean(match.group("c"))[:120]

    display_name, address = parseaddr(message.sender)
    from_name = _clean(SENDER_NOISE.sub(" ", display_name)) if display_name else ""
    if len(from_name) >= 2 and "@" not in from_name:
        return from_name[:120]

    domain = address.rpartition("@")[2].lower()
    parts = [
        p for p in domain.split(".") if p not in {"com", "co", "in", "io", "ai", "org", "net", "dev", "app"}
    ]
    if parts and parts[-1] not in GENERIC_DOMAINS and not any(p in GENERIC_DOMAINS for p in parts):
        return parts[-1].capitalize()
    return ""


def extract_role(message: MessageInput) -> str:
    for text in (message.subject, message.body[:2000]):
        for pattern in ROLE_PATTERNS:
            match = pattern.search(text)
            if match:
                return _clean(match.group("r"))[:160]
    return ""


def match_job(company: str, role: str, message: MessageInput, jobs: list[KnownJob]) -> KnownJob | None:
    """Find the job this message is about: same company, then the best role match.

    Returns None when no company matches, or when several jobs at that company
    match equally well (better to ask the user than to update the wrong one).
    """
    target = normalize_company(company)
    haystack = normalize_company(f"{message.subject} {message.sender} {message.body[:3000]}")
    candidates = []
    for job in jobs:
        name = normalize_company(job.company)
        if not name:
            continue
        if (target and (name == target or name in target.split() or target in name)) or re.search(
            rf"\b{re.escape(name)}\b", haystack
        ):
            candidates.append(job)

    if len(candidates) <= 1:
        return candidates[0] if candidates else None

    role_words = set(re.findall(r"[a-z]+", (role or message.subject).lower())) - {
        "the",
        "a",
        "an",
        "for",
        "of",
    }
    scored = sorted(
        ((len(role_words & set(re.findall(r"[a-z]+", job.role.lower()))), job) for job in candidates),
        key=lambda pair: pair[0],
        reverse=True,
    )
    best_score, best = scored[0]
    return best if best_score > 0 and best_score > scored[1][0] else None
