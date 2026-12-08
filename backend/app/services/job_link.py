"""Turn a job posting URL into a draft job: company, role, location, work mode, CTC and skills.

Where the details come from, best first:
1. Greenhouse and Lever job pages: their public job APIs (exact data).
2. Any page with schema.org JobPosting data (JSON-LD). Most job boards and
   career sites include it so Google can list their jobs: LinkedIn, Naukri,
   Indeed, Workday, Ashby, SmartRecruiters, ...
3. The page title and Open Graph tags ("Backend Engineer at Acme").

Skills are picked out of the description with a vocabulary of common tech
skills plus the user's own skills. Nothing is saved: the result pre-fills the
"Add opportunity" form for the user to check.
"""

import html
import json
import re
from dataclasses import dataclass, field
from datetime import timedelta
from html.parser import HTMLParser
from typing import Any
from urllib.parse import urlsplit

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import BadRequestError
from app.core.fetch import FetchError, fetch_page
from app.models import User, WorkMode
from app.schemas.job import DESCRIPTION_MAX_CHARS
from app.services import rate_limit
from app.services.mail.base import html_to_text

MAX_SKILLS = 12

# Common skills, as they should be displayed. Matched case-insensitively as whole words.
SKILL_VOCABULARY = [
    "Python", "Java", "JavaScript", "TypeScript", "Go", "Rust", "C++", "C#", "Kotlin", "Swift", "Ruby",
    "PHP", "Scala", "Elixir", "Dart", "SQL", "Bash",
    "React", "Next.js", "Vue", "Angular", "Svelte", "Redux", "HTML", "CSS", "Tailwind CSS", "Sass",
    "Node.js", "Express.js", "NestJS", "Django", "Flask", "FastAPI", "Spring Boot", ".NET",
    "Rails", "Laravel", "GraphQL", "gRPC", "Microservices", "WebSockets",
    "PostgreSQL", "MySQL", "MongoDB", "Redis", "Elasticsearch", "DynamoDB", "Cassandra", "SQLite",
    "Snowflake", "BigQuery", "Kafka", "RabbitMQ", "Celery", "Airflow", "Spark", "Hadoop", "dbt",
    "AWS", "GCP", "Azure", "Docker", "Kubernetes", "Terraform", "Ansible", "Linux", "Nginx",
    "CI/CD", "Jenkins", "GitHub Actions", "Git", "Firebase", "Supabase",
    "Machine Learning", "Deep Learning", "NLP", "LLM", "Computer Vision", "TensorFlow", "PyTorch",
    "scikit-learn", "Pandas", "NumPy", "Data Analysis", "Power BI", "Tableau",
    "Android", "iOS", "Flutter", "React Native", "Jetpack Compose", "SwiftUI",
    "Selenium", "Cypress", "Playwright", "Jest", "Pytest", "JUnit",
    "Figma", "System Design", "Data Structures", "Algorithms", "Agile", "Scrum", "Jira",
]  # fmt: skip
# Spellings that mean the same skill.
SKILL_SYNONYMS = {
    "golang": "Go",
    "nodejs": "Node.js",
    "node js": "Node.js",
    "expressjs": "Express.js",
    "ms excel": "Excel",
    "microsoft excel": "Excel",
    "advanced excel": "Excel",
    "nextjs": "Next.js",
    "reactjs": "React",
    "react.js": "React",
    "vuejs": "Vue",
    "vue.js": "Vue",
    "postgres": "PostgreSQL",
    "k8s": "Kubernetes",
    "amazon web services": "AWS",
    "google cloud": "GCP",
    "tailwind": "Tailwind CSS",
    "restful": "REST",
    "rest api": "REST",
    "rest apis": "REST",
    "ml": "Machine Learning",
    "large language models": "LLM",
    "springboot": "Spring Boot",
    "dotnet": ".NET",
    "sklearn": "scikit-learn",
}
# Skills that are also everyday English words ("rest", "spring", "express", "excel" are left
# out of the vocabulary for that reason; their unambiguous spellings are synonyms above).
# "Go" counts only inside a list of skills: "Python, Go and Rust", "Go/Golang".
_AMBIGUOUS = {"go"}

# Job boards: their name in the page title is the site, not the employer.
JOB_BOARDS = {
    "linkedin", "indeed", "naukri", "glassdoor", "monster", "foundit", "instahyre", "wellfound",
    "angel", "cutshort", "hirist", "iimjobs", "internshala", "greenhouse", "lever", "workday",
    "myworkdayjobs", "ashbyhq", "smartrecruiters", "workable", "bamboohr", "jobvite", "icims",
    "recruitee", "teamtailor", "breezy", "zohorecruit", "keka", "darwinbox", "freshteam", "google",
}  # fmt: skip


class LinkLookupError(Exception):
    pass


@dataclass
class JobDraft:
    source_url: str
    company: str = ""
    role: str = ""
    location: str = ""
    work_mode: WorkMode | None = None
    min_ctc: int | None = None
    max_ctc: int | None = None
    skills: list[str] = field(default_factory=list)
    source: str = ""  # where the details came from
    description: str = ""  # the posting's plain text, tidied by lookup()

    def found(self) -> list[str]:
        names = ["company", "role", "location", "work_mode", "min_ctc", "skills"]
        return [name for name in names if getattr(self, name) not in ("", None, [])]


# --- Page parsing --------------------------------------------------------------------------------


class _PageParser(HTMLParser):
    """Collects JSON-LD blocks, <meta> tags, the <title> and the visible text."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.json_ld: list[str] = []
        self.meta: dict[str, str] = {}
        self.title = ""
        self.text: list[str] = []
        self._in: str | None = None
        self._skip_depth = 0
        self._buffer: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attributes = {key.lower(): value or "" for key, value in attrs}
        if tag == "script" and attributes.get("type", "").lower() == "application/ld+json":
            self._in, self._buffer = "ld", []
        elif tag in ("script", "style", "noscript", "svg"):
            self._skip_depth += 1
        elif tag == "title" and not self.title:
            self._in, self._buffer = "title", []
        elif tag == "meta":
            key = (attributes.get("property") or attributes.get("name") or "").lower()
            if key and "content" in attributes and key not in self.meta:
                self.meta[key] = attributes["content"].strip()

    def handle_endtag(self, tag: str) -> None:
        if self._in == "ld" and tag == "script":
            self.json_ld.append("".join(self._buffer))
            self._in = None
        elif self._in == "title" and tag == "title":
            self.title = " ".join("".join(self._buffer).split())
            self._in = None
        elif tag in ("script", "style", "noscript", "svg") and self._skip_depth:
            self._skip_depth -= 1

    def handle_data(self, data: str) -> None:
        if self._in:
            self._buffer.append(data)
        elif not self._skip_depth and data.strip():
            self.text.append(data.strip())


def _job_postings(blocks: list[str]) -> list[dict]:
    found: list[dict] = []

    def walk(node: Any) -> None:
        if isinstance(node, list):
            for item in node:
                walk(item)
        elif isinstance(node, dict):
            kind = node.get("@type")
            kinds = kind if isinstance(kind, list) else [kind]
            if "JobPosting" in kinds:
                found.append(node)
            for key in ("@graph", "mainEntity", "itemListElement", "item"):
                if key in node:
                    walk(node[key])

    for block in blocks:
        try:
            walk(json.loads(block.strip().rstrip(";")))
        except (json.JSONDecodeError, RecursionError):
            continue
    return found


def _name(value: Any) -> str:
    if isinstance(value, dict):
        return str(value.get("name") or "")
    if isinstance(value, list):
        return _name(value[0]) if value else ""
    return str(value or "")


def _clean(text: str, limit: int) -> str:
    return " ".join(html.unescape(text).split())[:limit]


def _location(posting: dict) -> str:
    locations = posting.get("jobLocation")
    locations = locations if isinstance(locations, list) else [locations] if locations else []
    places = []
    for location in locations[:3]:
        address = location.get("address") if isinstance(location, dict) else None
        if isinstance(address, dict):
            parts = [_name(address.get(key)) for key in ("addressLocality", "addressRegion")]
            parts = [part for part in parts if part] or [_name(address.get("addressCountry"))]
            place = ", ".join(dict.fromkeys(part for part in parts if part))
        else:
            place = _name(address) or _name(location)
        if place and place not in places:
            places.append(place)
    return " / ".join(places)


def _salary(posting: dict) -> tuple[int | None, int | None]:
    """baseSalary in INR per year (or month) as lakhs per annum; other currencies are left out."""
    salary = posting.get("baseSalary")
    if not isinstance(salary, dict) or str(salary.get("currency", "")).upper() != "INR":
        return None, None
    value = salary.get("value")
    value = value if isinstance(value, dict) else {"value": value}
    unit = str(value.get("unitText") or salary.get("unitText") or "YEAR").upper()
    factor = {"YEAR": 1, "MONTH": 12}.get(unit)
    if factor is None:
        return None, None

    def lakhs(amount: Any) -> int | None:
        try:
            number = float(amount)
        except (TypeError, ValueError):
            return None
        result = round(number * factor / 100_000)
        return result if 0 < result <= 500 else None

    low = lakhs(value.get("minValue", value.get("value")))
    high = lakhs(value.get("maxValue"))
    return low, high if high != low else None


_LPA = re.compile(
    r"(?:₹|inr|rs\.?)?\s*(\d{1,3}(?:\.\d+)?)\s*(?:-|–|to)\s*(\d{1,3}(?:\.\d+)?)\s*(?:lpa|lakhs?|l\b)", re.I
)


def _salary_from_text(text: str) -> tuple[int | None, int | None]:
    match = _LPA.search(text)
    if not match:
        return None, None
    low, high = round(float(match.group(1))), round(float(match.group(2)))
    return (low, high) if 0 < low <= high <= 500 else (None, None)


def _work_mode(*texts: str) -> WorkMode | None:
    text = " ".join(texts).lower()
    if "hybrid" in text:
        return WorkMode.hybrid
    if re.search(r"\b(remote|work from home|wfh|anywhere)\b", text):
        return WorkMode.remote
    if re.search(r"\b(on-?site|in-office|work from office|wfo)\b", text):
        return WorkMode.onsite
    return None


def _in_a_list(text: str, start: int, end: int) -> bool:
    before, after = text[max(0, start - 3) : start], text[end : end + 3]
    return bool(re.search(r"[,/(|•]\s*$", before) or re.match(r"\s*[,/;)|]", after))


def find_skills(text: str, extra: list[str], limit: int | None = MAX_SKILLS) -> list[str]:
    """Skills mentioned in text, most mentioned first (at most `limit`; None for all)."""
    counts: dict[str, tuple[int, int]] = {}  # skill -> (count, first position)
    candidates = {skill.lower(): skill for skill in SKILL_VOCABULARY}
    candidates.update(SKILL_SYNONYMS)
    for skill in extra:  # the user's own skills, unless we already know a proper spelling
        if skill.strip():
            candidates.setdefault(skill.strip().lower(), skill.strip())
    lowered = text.lower()
    for spelling, skill in candidates.items():
        pattern = r"(?<![\w.+#])" + re.escape(spelling) + r"(?![\w+#]|\.\w)"
        matches = list(re.finditer(pattern, lowered))
        if spelling in _AMBIGUOUS:
            matches = [m for m in matches if _in_a_list(lowered, m.start(), m.end())]
        if matches:
            count, first = counts.get(skill, (0, len(lowered)))
            counts[skill] = (count + len(matches), min(first, matches[0].start()))
    ranked = sorted(counts.items(), key=lambda item: (-item[1][0], item[1][1]))
    return [skill for skill, _ in ranked[:limit]]


def _from_posting(draft: JobDraft, posting: dict) -> None:
    draft.source = "schema.org JobPosting"
    draft.role = draft.role or _clean(_name(posting.get("title")), 160)
    draft.company = draft.company or _clean(_name(posting.get("hiringOrganization")), 120)
    draft.location = draft.location or _clean(_location(posting), 120)
    location_type = str(posting.get("jobLocationType", "")).upper()
    if "TELECOMMUTE" in location_type:
        draft.work_mode = WorkMode.remote
    draft.min_ctc, draft.max_ctc = _salary(posting)
    description = html_to_text(html.unescape(str(posting.get("description", ""))))
    skills = posting.get("skills")
    skills_text = ", ".join(skills) if isinstance(skills, list) else str(skills or "")
    draft.description = f"{description}\n\nSkills: {skills_text}" if skills_text.strip() else description


_TITLE_PATTERNS = [
    # LinkedIn: "Acme hiring Backend Engineer in Bengaluru, Karnataka, India | LinkedIn"
    re.compile(r"^(?P<company>.+?) hiring (?P<role>.+?) in (?P<location>.+?)(?: \| LinkedIn)?$", re.I),
    # Greenhouse: "Job Application for Backend Engineer at Acme"
    re.compile(r"^Job Application for (?P<role>.+?) at (?P<company>.+)$", re.I),
    # Common: "Backend Engineer at Acme", "Backend Engineer @ Acme"
    re.compile(r"^(?P<role>.+?) (?:at|@) (?P<company>[^|–—-]+?)(?:\s*[|–—-].*)?$", re.I),
]


def _site_word(host: str) -> str:
    """'careers.acme.com' -> 'acme'."""
    labels = [label for label in host.lower().split(".") if label not in {"www", "careers", "jobs", "apply"}]
    return labels[-2] if len(labels) >= 2 else (labels[0] if labels else "")


def _from_titles(draft: JobDraft, titles: list[str], site_name: str, host: str) -> None:
    """Fill role/company from the page's titles (og:title, twitter:title, <title>)."""
    titles = [title for title in dict.fromkeys(_clean(t, 300) for t in titles) if title]
    for title in titles:  # a title that names both role and company wins
        for pattern in _TITLE_PATTERNS:
            if match := pattern.match(title):
                groups = match.groupdict()
                draft.role = draft.role or groups["role"].strip()[:160]
                draft.company = draft.company or groups["company"].strip()[:120]
                draft.location = draft.location or (groups.get("location") or "").strip()[:120]
                draft.source = draft.source or "page title"
                return
    if not titles:
        return
    # "Backend Engineer | Acme Careers": drop the part that names the site.
    parts = [part.strip() for part in re.split(r"\s+[|–—-]\s+", titles[0]) if part.strip()]
    site_words = {_site_word(host), *(_key(word) for word in site_name.split())} - {""}
    role_parts = [part for part in parts if not site_words & {_key(word) for word in part.split()}]
    if role_parts:
        draft.role = draft.role or role_parts[0][:160]
        draft.source = draft.source or "page title"
    if not draft.company and site_name and _key(site_name) not in JOB_BOARDS:
        draft.company = re.sub(r"\s+(careers?|jobs)$", "", site_name, flags=re.I)[:120]


# Applicant tracking systems that put the employer in the URL: host -> where.
_ATS_PATH_HOSTS = {
    "boards.greenhouse.io",
    "job-boards.greenhouse.io",
    "jobs.lever.co",
    "jobs.eu.lever.co",
    "jobs.ashbyhq.com",
    "apply.workable.com",
    "jobs.smartrecruiters.com",
}


def _company_from_url(url: str) -> str:
    """The employer named in an ATS URL: jobs.lever.co/acme/..., acme.wd5.myworkdayjobs.com/..."""
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    if host in _ATS_PATH_HOSTS:
        slug = parts.path.strip("/").split("/")[0]
    elif host.endswith((".myworkdayjobs.com", ".recruitee.com", ".bamboohr.com", ".breezy.hr")):
        slug = host.split(".")[0]
    else:
        word = _site_word(host)
        return "" if not word or word in JOB_BOARDS else word.replace("-", " ").title()
    return re.sub(r"[-_]+", " ", slug).title()[:120] if slug else ""


def _key(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.lower())


def parse_page(url: str, page_html: str, user_skills: list[str]) -> JobDraft:
    parser = _PageParser()
    parser.feed(page_html)
    parser.close()
    draft = JobDraft(source_url=url)
    postings = _job_postings(parser.json_ld)
    if postings:
        _from_posting(draft, postings[0])
    meta = parser.meta
    host = urlsplit(url).hostname or ""
    titles = [meta.get("og:title", ""), meta.get("twitter:title", ""), parser.title]
    _from_titles(draft, titles, meta.get("og:site_name", ""), host)
    draft.company = draft.company or _company_from_url(url)
    page_text = "\n".join(parser.text)[:100_000]
    # Without JobPosting data the page text is mostly menus and footers: keep only the summary.
    draft.description = draft.description or meta.get("og:description", "")
    text = draft.description + "\n" + page_text
    if draft.min_ctc is None:
        draft.min_ctc, draft.max_ctc = _salary_from_text(text)
    draft.work_mode = draft.work_mode or _work_mode(draft.role, draft.location)
    draft.skills = find_skills(text, user_skills)
    return draft


# --- Greenhouse and Lever -----------------------------------------------------------------------

_GREENHOUSE = re.compile(r"^/(?:embed/job_app\?for=)?(?P<board>[\w-]+)/jobs/(?P<job>\d+)")
_LEVER = re.compile(r"^/(?P<company>[\w.-]+)/(?P<job>[0-9a-f-]{36})")


def _greenhouse(url: str, user_skills: list[str]) -> JobDraft | None:
    parts = urlsplit(url)
    if parts.hostname not in ("boards.greenhouse.io", "job-boards.greenhouse.io"):
        return None
    match = _GREENHOUSE.match(parts.path)
    if not match:
        return None
    api = f"https://boards-api.greenhouse.io/v1/boards/{match['board']}/jobs/{match['job']}"
    data = json.loads(fetch_page(api, accept="application/json").text)
    description = html_to_text(html.unescape(str(data.get("content", ""))))
    draft = JobDraft(
        source_url=url,
        company=_clean(str(data.get("company_name") or match["board"].replace("-", " ").title()), 120),
        role=_clean(str(data.get("title", "")), 160),
        location=_clean(_name(data.get("location")), 120),
        source="Greenhouse",
    )
    draft.work_mode = _work_mode(draft.role, draft.location)
    draft.min_ctc, draft.max_ctc = _salary_from_text(description)
    draft.skills = find_skills(description, user_skills)
    draft.description = description
    return draft


def _lever(url: str, user_skills: list[str]) -> JobDraft | None:
    parts = urlsplit(url)
    if parts.hostname not in ("jobs.lever.co", "jobs.eu.lever.co"):
        return None
    match = _LEVER.match(parts.path)
    if not match:
        return None
    region = "api.eu.lever.co" if parts.hostname == "jobs.eu.lever.co" else "api.lever.co"
    api = f"https://{region}/v0/postings/{match['company']}/{match['job']}"
    data = json.loads(fetch_page(api, accept="application/json").text)
    categories = data.get("categories") or {}
    lists = " ".join(
        f"{item.get('text', '')} {html_to_text(item.get('content', ''))}" for item in data.get("lists") or []
    )
    description = f"{data.get('descriptionPlain', '')}\n{lists}\n{data.get('additionalPlain', '')}"
    draft = JobDraft(
        source_url=url,
        company=match["company"].replace("-", " ").title()[:120],
        role=_clean(str(data.get("text", "")), 160),
        location=_clean(str(categories.get("location", "")), 120),
        source="Lever",
    )
    workplace = str(data.get("workplaceType", "")).lower()
    draft.work_mode = {"remote": WorkMode.remote, "hybrid": WorkMode.hybrid, "onsite": WorkMode.onsite}.get(
        workplace
    ) or _work_mode(draft.role, draft.location)
    salary = data.get("salaryRange") or {}
    if str(salary.get("currency", "")).upper() == "INR" and salary.get("interval") in (
        "per-year-salary",
        None,
    ):
        draft.min_ctc = round(float(salary.get("min", 0)) / 100_000) or None
        draft.max_ctc = round(float(salary.get("max", 0)) / 100_000) or None
    if draft.min_ctc is None:
        draft.min_ctc, draft.max_ctc = _salary_from_text(description)
    draft.skills = find_skills(description, user_skills)
    draft.description = description
    return draft


def _tidy(draft: JobDraft) -> JobDraft:
    """Readable description: no stray spaces or blank-line runs, capped to what a job can store."""
    text = re.sub(r"[ \t\r\f\v]+", " ", draft.description)
    text = re.sub(r" ?\n ?", "\n", text)
    draft.description = re.sub(r"\n{3,}", "\n\n", text).strip()[:DESCRIPTION_MAX_CHARS]
    return draft


def lookup(db: Session, user: User, url: str) -> JobDraft:
    """Fetch the posting and extract what we can. Raises BadRequestError with a readable message."""
    limit = get_settings().link_lookups_per_hour
    rate_limit.hit(
        db,
        f"job-link:{user.id}",
        rate_limit.Limit(limit, timedelta(hours=1)),
        f"You can look up {limit} links per hour. Please fill in the details by hand for now.",
    )
    try:
        for special in (_greenhouse, _lever):
            try:
                draft = special(url, user.skills)
            except (FetchError, json.JSONDecodeError, TypeError, ValueError, AttributeError):
                draft = None  # fall back to reading the page itself
            if draft and draft.role:
                return _tidy(draft)
        page = fetch_page(url)
        draft = parse_page(page.url, page.text, user.skills)
        draft.source_url = url  # keep the link the user gave, not where it redirected
        return _tidy(draft)
    except FetchError as exc:
        raise BadRequestError(f"{exc}. You can still fill in the details by hand.") from None
