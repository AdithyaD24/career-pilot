"""Export jobs to CSV, and import them from a CSV file (ours, or a spreadsheet the user kept).

Import is forgiving about the file and strict about the data:
- Column names are matched loosely ("Company", "company name", "Employer" all work).
- Stages may be our labels ("In review") or common words ("Interviewing", "Wishlist").
- Dates may be 2026-12-08, 08/12/2026 (day first), 8 Dec 2026, ...
- CTC may be in lakhs ("12", "12 LPA", "12-18") or rupees ("12,00,000").
- Each row is then validated like a job created in the app; bad rows are reported
  with their line number and skipped, and the rest are imported.
- A row with the same company and role as an existing job is skipped as a duplicate.

A dry run checks the file and reports what would happen, without saving anything.

Cells starting with = + - @ are prefixed with ' on export, so a spreadsheet opening
the file never runs them as formulas (CSV injection).
"""

import csv
import io
import re
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time
from zoneinfo import ZoneInfo

from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import BadRequestError
from app.models import EventSource, Job, JobStatus, User, WorkMode
from app.schemas import JobCreate
from app.services.activity import change_status
from app.services.pipeline import STAGE_LABELS

MAX_FILE_BYTES = 5_000_000  # room for job descriptions (up to 10,000 characters each)
MAX_ROWS = 2000
MAX_REPORTED_ERRORS = 50

# (header written on export, field)
EXPORT_COLUMNS = [
    ("Company", "company"),
    ("Role", "role"),
    ("Stage", "status"),
    ("Location", "location"),
    ("Work mode", "work_mode"),
    ("Min CTC (LPA)", "min_ctc"),
    ("Max CTC (LPA)", "max_ctc"),
    ("Skills", "skills"),
    ("Job URL", "source_url"),
    ("Follow up on", "follow_up_on"),
    ("Notes", "notes"),
    ("Job description", "description"),
    ("Added on", "created_at"),
    ("Last updated", "updated_at"),
]

# Accepted header names, after lower-casing and dropping everything but letters and digits.
HEADER_ALIASES = {
    "company": {"company", "companyname", "organization", "organisation", "employer", "firm"},
    "role": {"role", "title", "jobtitle", "position", "designation", "jobrole", "job"},
    "status": {"stage", "status", "applicationstatus", "state"},
    "location": {"location", "city", "place"},
    "work_mode": {"workmode", "mode", "worktype", "remote", "workplace", "workplacetype"},
    "min_ctc": {"minctclpa", "minctc", "minsalary", "ctcmin", "salarymin", "minlpa"},
    "max_ctc": {"maxctclpa", "maxctc", "maxsalary", "ctcmax", "salarymax", "maxlpa"},
    "ctc": {"ctc", "ctclpa", "salary", "package", "compensation", "lpa", "expectedctc"},
    "skills": {"skills", "skill", "techstack", "tags", "technologies", "stack"},
    "source_url": {"joburl", "url", "link", "joblink", "sourceurl", "posting", "listing", "joblisting"},
    "follow_up_on": {"followupon", "followup", "followupdate", "nextfollowup", "remindon"},
    "notes": {"notes", "note", "comments", "comment", "remarks"},
    "description": {"jobdescription", "description", "jd", "details", "jobdetails"},
    "created_at": {
        "addedon",
        "dateadded",
        "created",
        "createdat",
        "createdon",
        "appliedon",
        "dateapplied",
        "applieddate",
        "applicationdate",
        "date",
    },
}
_FIELD_FOR_HEADER = {alias: name for name, aliases in HEADER_ALIASES.items() for alias in aliases}

STATUS_WORDS = {
    **{label.lower(): status for status, label in STAGE_LABELS.items()},
    **{status.value: status for status in JobStatus},
    "wishlist": JobStatus.saved,
    "bookmarked": JobStatus.saved,
    "to apply": JobStatus.saved,
    "not applied": JobStatus.saved,
    "interested": JobStatus.saved,
    "submitted": JobStatus.applied,
    "pending": JobStatus.applied,
    "waiting": JobStatus.applied,
    "no response": JobStatus.applied,
    "ghosted": JobStatus.applied,
    "screening": JobStatus.in_review,
    "shortlisted": JobStatus.in_review,
    "under review": JobStatus.in_review,
    "reviewing": JobStatus.in_review,
    "phone screen": JobStatus.in_review,
    "test": JobStatus.assessment,
    "online test": JobStatus.assessment,
    "coding test": JobStatus.assessment,
    "assignment": JobStatus.assessment,
    "take home": JobStatus.assessment,
    "take-home": JobStatus.assessment,
    "interviewing": JobStatus.interview,
    "interviews": JobStatus.interview,
    "technical round": JobStatus.interview,
    "hr round": JobStatus.interview,
    "final round": JobStatus.interview,
    "offered": JobStatus.offer,
    "offer received": JobStatus.offer,
    "joined": JobStatus.accepted,
    "hired": JobStatus.accepted,
    "offer accepted": JobStatus.accepted,
    "not selected": JobStatus.rejected,
    "declined by company": JobStatus.rejected,
    "closed": JobStatus.rejected,
    "withdrew": JobStatus.withdrawn,
    "declined": JobStatus.withdrawn,
    "offer declined": JobStatus.withdrawn,
}
WORK_MODE_WORDS = {
    "remote": WorkMode.remote,
    "wfh": WorkMode.remote,
    "work from home": WorkMode.remote,
    "hybrid": WorkMode.hybrid,
    "onsite": WorkMode.onsite,
    "on-site": WorkMode.onsite,
    "on site": WorkMode.onsite,
    "office": WorkMode.onsite,
    "in office": WorkMode.onsite,
    "wfo": WorkMode.onsite,
}
_MONTHS = {
    m: i
    for i, m in enumerate(
        ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1
    )
}
_FORMULA_START = ("=", "+", "-", "@", "\t", "\r")


# --- Export --------------------------------------------------------------------------------------


def _safe_cell(value: str) -> str:
    return f"'{value}" if value.startswith(_FORMULA_START) else value


def _cell(job: Job, name: str, tz: ZoneInfo) -> str:
    value = getattr(job, name)
    if value is None:
        return ""
    if name == "status":
        return STAGE_LABELS[value]
    if name == "work_mode":
        return {"remote": "Remote", "hybrid": "Hybrid", "onsite": "On-site"}[value]
    if name == "skills":
        return "; ".join(value)
    if isinstance(value, datetime):
        stamp = value if value.tzinfo else value.replace(tzinfo=UTC)
        return stamp.astimezone(tz).date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    return _safe_cell(str(value))


def export_csv(db: Session, user: User) -> str:
    tz = ZoneInfo(user.timezone or "UTC")
    jobs = db.scalars(select(Job).where(Job.user_id == user.id).order_by(Job.created_at, Job.id))
    out = io.StringIO()
    out.write("﻿")  # byte order mark: Excel then reads the file as UTF-8 (₹, accents, ...)
    writer = csv.writer(out)
    writer.writerow([header for header, _ in EXPORT_COLUMNS])
    for job in jobs:
        writer.writerow([_cell(job, name, tz) for _, name in EXPORT_COLUMNS])
    return out.getvalue()


def template_csv() -> str:
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow([header for header, _ in EXPORT_COLUMNS[:-1]])
    writer.writerow(
        [
            "Acme",
            "Backend Engineer",
            "Applied",
            "Bengaluru",
            "Hybrid",
            "18",
            "24",
            "Python; FastAPI; PostgreSQL",
            "https://example.com/jobs/123",
            "",
            "Referred by Priya",
            "",
            date.today().isoformat(),
        ]
    )
    return out.getvalue()


# --- Import --------------------------------------------------------------------------------------


@dataclass
class RowError:
    row: int
    message: str


@dataclass
class ImportReport:
    total_rows: int = 0
    ready: list[tuple[JobCreate, date | None]] = field(default_factory=list)
    duplicates: int = 0
    invalid: int = 0
    errors: list[RowError] = field(default_factory=list)
    unknown_columns: list[str] = field(default_factory=list)
    created: int = 0


def _key(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.lower())


def _text(raw: str) -> str:
    value = raw.strip()
    # Undo our own export's formula guard: '=SUM stays =SUM as plain text.
    return value[1:] if value.startswith("'") and value[1:].startswith(_FORMULA_START) else value


def parse_date(value: str) -> date:
    text = value.strip().lower().replace(",", " ")
    if not text:
        raise ValueError("empty date")
    if match := re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})(?:[t ].*)?", text):
        year, month, day = (int(g) for g in match.groups())
        return date(year, month, day)
    if match := re.fullmatch(r"(\d{1,2})[/.-](\d{1,2})[/.-](\d{2,4})", text):
        first, second, year = (int(g) for g in match.groups())
        year += 2000 if year < 100 else 0
        # Day first (India, UK, ...), unless that can't be: 12/25/2026 is clearly month first.
        day, month = (second, first) if second > 12 >= first else (first, second)
        return date(year, month, day)
    words = text.split()
    if len(words) == 3:
        if words[0].isdigit() and words[1][:3] in _MONTHS:  # 8 Dec 2026
            return date(int(words[2]), _MONTHS[words[1][:3]], int(words[0]))
        if words[0][:3] in _MONTHS and words[1].isdigit():  # Dec 8 2026
            return date(int(words[2]), _MONTHS[words[0][:3]], int(words[1]))
    raise ValueError(f"unrecognised date {value!r} (use YYYY-MM-DD)")


def _lakhs(number: float) -> int:
    # Bigger than any plausible CTC in lakhs: it's in rupees (12,00,000 -> 12).
    return round(number / 100_000) if number > 1000 else round(number)


def parse_ctc(value: str) -> tuple[int | None, int | None]:
    text = value.lower().replace(",", "").replace("₹", "").replace("inr", "").replace("rs.", "")
    numbers = [float(n) for n in re.findall(r"\d+(?:\.\d+)?", text)]
    if not numbers:
        return None, None
    if "k" in text and "lakh" not in text and max(numbers) < 1000:
        raise ValueError(f"unclear CTC {value!r} (use lakhs per year, e.g. 12 or 12-18)")
    low, high = _lakhs(numbers[0]), _lakhs(numbers[1]) if len(numbers) > 1 else None
    return low, high


def _parse_status(value: str) -> JobStatus:
    text = " ".join(value.lower().replace("_", " ").split())
    if not text:
        return JobStatus.saved
    status = STATUS_WORDS.get(text) or STATUS_WORDS.get(text.replace(" ", "_"))
    if status is None:
        raise ValueError(f"unknown stage {value!r}")
    return status


def _parse_work_mode(value: str) -> WorkMode | None:
    text = " ".join(value.lower().split())
    if not text or text in {"-", "n/a", "na", "not specified", "unknown"}:
        return None
    if text in WORK_MODE_WORDS:
        return WORK_MODE_WORDS[text]
    if text in {"yes", "true", "y"}:  # a "Remote?" column
        return WorkMode.remote
    if text in {"no", "false", "n"}:
        return None
    raise ValueError(f"unknown work mode {value!r}")


def _row_to_job(values: dict[str, str]) -> tuple[JobCreate, date | None]:
    """One CSV row (field -> text) into a validated job. Raises ValueError with a readable message."""
    data: dict = {}
    for name in ("company", "role", "location", "source_url", "notes", "description"):
        if values.get(name):
            data[name] = values[name]
    data["status"] = _parse_status(values.get("status", ""))
    data["work_mode"] = _parse_work_mode(values.get("work_mode", ""))
    if values.get("skills"):
        data["skills"] = [s.strip() for s in re.split(r"[;,|]", values["skills"]) if s.strip()]
    low, high = parse_ctc(values.get("ctc", ""))
    if values.get("min_ctc"):
        low = parse_ctc(values["min_ctc"])[0]
    if values.get("max_ctc"):
        high = parse_ctc(values["max_ctc"])[0]
    data["min_ctc"], data["max_ctc"] = low, high
    if values.get("follow_up_on"):
        data["follow_up_on"] = parse_date(values["follow_up_on"])
    added = parse_date(values["created_at"]) if values.get("created_at") else None
    try:
        return JobCreate(**data), added
    except ValidationError as exc:
        problems = []
        for error in exc.errors():
            where = ".".join(str(part) for part in error["loc"])
            problems.append(f"{where}: {error['msg']}" if where else error["msg"])
        raise ValueError("; ".join(problems)) from None


def _decode(content: bytes) -> str:
    for encoding in ("utf-8-sig", "cp1252"):  # Excel on Windows still saves "CSV" as cp1252
        try:
            return content.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise BadRequestError("The file isn't readable text. Save it as CSV (UTF-8) and try again.")


def read_csv(db: Session, user_id: int, content: bytes) -> ImportReport:
    """Parse and validate the file. Saves nothing."""
    if len(content) > MAX_FILE_BYTES:
        raise BadRequestError("The file is larger than 5 MB. Split it into smaller files.")
    text = _decode(content)
    try:
        dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel
    reader = csv.reader(io.StringIO(text), dialect)
    header = next(reader, None)
    if not header:
        raise BadRequestError("The file is empty.")
    fields = [_FIELD_FOR_HEADER.get(_key(column)) for column in header]
    if "company" not in fields or "role" not in fields:
        raise BadRequestError("The first row must name the columns, including Company and Role.")

    report = ImportReport(
        unknown_columns=[
            column for column, name in zip(header, fields, strict=True) if name is None and column.strip()
        ]
    )
    existing = {
        (company.lower(), role.lower())
        for company, role in db.execute(
            select(func.lower(Job.company), func.lower(Job.role)).where(Job.user_id == user_id)
        )
    }
    for row_number, row in enumerate(reader, start=2):
        if not any(cell.strip() for cell in row):
            continue  # blank line
        report.total_rows += 1
        if report.total_rows > MAX_ROWS:
            raise BadRequestError(f"The file has more than {MAX_ROWS} rows. Split it into smaller files.")
        values = {
            name: _text(cell)
            for name, cell in zip(fields, row, strict=False)
            if name is not None and _text(cell)
        }
        try:
            job, added = _row_to_job(values)
        except ValueError as exc:
            report.invalid += 1
            if len(report.errors) < MAX_REPORTED_ERRORS:
                report.errors.append(RowError(row_number, str(exc)))
            continue
        key = (job.company.lower(), job.role.lower())
        if key in existing:
            report.duplicates += 1
            continue
        existing.add(key)
        report.ready.append((job, added))
    return report


def import_jobs(db: Session, user: User, report: ImportReport) -> ImportReport:
    """Save the valid rows of a checked file, in one transaction."""
    tz = ZoneInfo(user.timezone or "UTC")
    for payload, added in report.ready:
        values = payload.model_dump()
        status = values.pop("status")
        job = Job(**values, user_id=user.id)
        db.add(job)
        event = change_status(db, job, status, EventSource.imported)
        if added is not None:
            # Keep the real date, so history and charts show when it actually happened.
            stamp = datetime.combine(added, time(12), tzinfo=tz).astimezone(UTC)
            job.created_at = stamp
            if event is not None:
                event.created_at = stamp
    db.commit()
    report.created = len(report.ready)
    return report
