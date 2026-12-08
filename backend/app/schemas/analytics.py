from datetime import date

from pydantic import BaseModel, Field

from app.models import JobStatus


class Analytics(BaseModel):
    total: int
    active: int
    interviews: int
    offers: int
    average_match: int
    response_rate: int = Field(description="% of submitted applications that got any response")
    pipeline: dict[JobStatus, int]


class WeekActivity(BaseModel):
    week_start: date = Field(description="Monday of the week, in the user's timezone")
    applied: int = Field(description="Applications sent (jobs that left 'Saved')")
    responses: int = Field(description="Jobs that heard back: review, test, interview, offer or rejection")
    interviews: int
    offers: int
    rejections: int


class Timeline(BaseModel):
    timezone: str
    weeks: list[WeekActivity]
