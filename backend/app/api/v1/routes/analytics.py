from typing import Annotated

from fastapi import APIRouter, Query

from app.api.deps import CurrentUser, DbSession
from app.schemas import Analytics, Timeline
from app.services import jobs as job_service
from app.services import timeline

router = APIRouter(prefix="/analytics", tags=["analytics"])


@router.get("", response_model=Analytics, summary="Pipeline funnel and match metrics")
def get_analytics(db: DbSession, user: CurrentUser) -> Analytics:
    return job_service.build_analytics(db, user.id, user.skills)


@router.get("/timeline", response_model=Timeline, summary="Applications and answers per week, for charts")
def get_timeline(
    db: DbSession, user: CurrentUser, weeks: Annotated[int, Query(ge=4, le=52)] = 12
) -> Timeline:
    return timeline.weekly_activity(db, user, weeks)
