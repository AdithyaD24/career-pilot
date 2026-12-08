"""Pydantic schemas: the shape of data going in and out of the API.

Models (app/models) describe the database; schemas describe the HTTP contract.
Keeping them separate lets the API and the table evolve independently.
FastAPI uses these classes to validate requests, serialize responses and
generate the OpenAPI docs at /docs.
"""

from datetime import date, datetime
from typing import Annotated, Literal, Self

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, HttpUrl, TypeAdapter, model_validator

from app.models import JobStatus, WorkMode


def _clean_skills(skills: list[str]) -> list[str]:
    """Trim whitespace, drop blanks and remove case-insensitive duplicates."""
    seen: set[str] = set()
    cleaned: list[str] = []
    for skill in (s.strip() for s in skills):
        if skill and skill.lower() not in seen:
            seen.add(skill.lower())
            cleaned.append(skill)
    return cleaned


_http_url = TypeAdapter(HttpUrl)


def _check_url(value: str) -> str:
    """Allow an empty string, otherwise require a valid http(s) URL."""
    if value:
        try:
            _http_url.validate_python(value)
        except ValueError:
            raise ValueError("must be a valid http(s) URL") from None
    return value


SourceUrl = Annotated[str, Field(max_length=500), AfterValidator(_check_url)]
Skill = Annotated[str, Field(max_length=50)]
Skills = Annotated[list[Skill], Field(max_length=30), AfterValidator(_clean_skills)]
DESCRIPTION_MAX_CHARS = 10_000
Ctc = Annotated[int, Field(ge=0, le=500, description="Annual CTC in lakhs (LPA)")]


class JobBase(BaseModel):
    company: str = Field(min_length=2, max_length=120)
    role: str = Field(min_length=2, max_length=160)
    location: str = Field(default="", max_length=120)
    work_mode: WorkMode | None = None
    status: JobStatus = JobStatus.saved
    min_ctc: Ctc | None = None
    max_ctc: Ctc | None = None
    skills: Skills = []
    source_url: SourceUrl = ""
    notes: str = Field(default="", max_length=5000)
    follow_up_on: date | None = None
    description: str = Field(
        default="", max_length=DESCRIPTION_MAX_CHARS, description="The posting's text, used by Tailor resume"
    )


class JobCreate(JobBase):
    model_config = ConfigDict(str_strip_whitespace=True)

    @model_validator(mode="after")
    def check_ctc_range(self) -> Self:
        if self.min_ctc is not None and self.max_ctc is not None and self.max_ctc < self.min_ctc:
            raise ValueError("max_ctc must be greater than or equal to min_ctc")
        return self


class JobUpdate(BaseModel):
    """PATCH body: every field is optional; only the fields sent are changed."""

    model_config = ConfigDict(str_strip_whitespace=True)

    company: str | None = Field(default=None, min_length=2, max_length=120)
    role: str | None = Field(default=None, min_length=2, max_length=160)
    location: str | None = Field(default=None, max_length=120)
    work_mode: WorkMode | None = None
    status: JobStatus | None = None
    min_ctc: Ctc | None = None
    max_ctc: Ctc | None = None
    skills: Skills | None = None
    source_url: SourceUrl | None = None
    notes: str | None = Field(default=None, max_length=5000)
    follow_up_on: date | None = None
    description: str | None = Field(default=None, max_length=DESCRIPTION_MAX_CHARS)

    @model_validator(mode="after")
    def reject_null_for_required_fields(self) -> Self:
        # `None` means "not sent" for most fields; these optional ones may be cleared with null.
        clearable = {"follow_up_on", "work_mode", "min_ctc", "max_ctc"}
        nulled = [f for f in self.model_fields_set if f not in clearable and getattr(self, f) is None]
        if nulled:
            raise ValueError(f"fields cannot be null: {', '.join(sorted(nulled))}")
        return self


class JobRead(JobBase):
    # from_attributes lets Pydantic read values from an ORM object's attributes.
    model_config = ConfigDict(from_attributes=True)

    id: int
    match_score: int | None = Field(ge=0, le=100, description="Null when the job lists no skills")
    created_at: datetime
    updated_at: datetime


class JobPage(BaseModel):
    items: list[JobRead]
    total: int
    limit: int
    offset: int


class JobLinkLookup(BaseModel):
    url: Annotated[str, Field(min_length=10, max_length=500), AfterValidator(_check_url)]


class JobDraftRead(BaseModel):
    """Details read from a job posting, to pre-fill the form. Nothing is saved."""

    source_url: str
    company: str
    role: str
    location: str
    work_mode: WorkMode | None
    min_ctc: int | None
    max_ctc: int | None
    skills: list[str]
    description: str = Field(description="The posting's text (plain, at most 10,000 characters)")
    found: list[str] = Field(description="Which fields were found on the page")
    source: str = Field(
        description="Where they came from: Greenhouse, Lever, schema.org JobPosting, page title"
    )


class ImportRowError(BaseModel):
    row: int = Field(description="Line number in the file (the header is line 1)")
    message: str


class ImportPreview(BaseModel):
    company: str
    role: str
    status: JobStatus


class ImportResult(BaseModel):
    dry_run: bool
    total_rows: int
    ready: int = Field(description="Valid new jobs: imported, or to be imported on a dry run")
    created: int
    duplicates: int = Field(description="Rows skipped: same company and role as an existing job")
    invalid: int = Field(description="Rows skipped because of errors")
    errors: list[ImportRowError] = Field(description="The first 50 errors")
    unknown_columns: list[str] = Field(description="Columns that were not recognised and were ignored")
    preview: list[ImportPreview] = Field(description="The first few jobs to be imported")


class TailorResult(BaseModel):
    """How a resume lines up with one job, and what to change. Nothing is saved."""

    source: Literal["ai", "rules"] = Field(description="ai: written by the local model; rules: fixed tips")
    model: str | None = Field(description="The Ollama model used, when source is ai")
    matched_skills: list[str] = Field(description="Skills the job asks for that your resume or profile shows")
    missing_skills: list[str] = Field(description="Skills the job asks for that your resume doesn't mention")
    summary: str = Field(description="A suggested resume summary for this job (ai only; empty otherwise)")
    suggestions: list[str] = Field(description="Concrete changes to make")
    notes: list[str] = Field(description="Why results may be limited, e.g. no job description yet")
