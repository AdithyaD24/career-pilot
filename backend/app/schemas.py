from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field

from .models import JobStatus, WorkMode


class JobBase(BaseModel):
    company: str = Field(min_length=2, max_length=120)
    role: str = Field(min_length=2, max_length=160)
    location: str = Field(min_length=2, max_length=120)
    work_mode: WorkMode
    status: JobStatus = JobStatus.saved
    min_ctc: int = Field(ge=0, le=100)
    max_ctc: int = Field(ge=0, le=100)
    skills: list[str] = Field(min_length=1)
    source_url: str = ""
    notes: str = ""
    follow_up_on: date | None = None


class JobCreate(JobBase):
    pass


class JobUpdate(BaseModel):
    status: JobStatus | None = None
    notes: str | None = None
    follow_up_on: date | None = None


class JobRead(JobBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    match_score: int
    created_at: datetime


class Analytics(BaseModel):
    total: int
    active: int
    interviews: int
    offers: int
    average_match: int
    pipeline: dict[str, int]

