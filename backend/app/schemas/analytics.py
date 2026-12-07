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
