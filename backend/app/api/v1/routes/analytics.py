from fastapi import APIRouter

from app.api.deps import CurrentUser, DbSession
from app.schemas import Analytics
from app.services import jobs as job_service

router = APIRouter(prefix="/analytics", tags=["analytics"])


@router.get("", response_model=Analytics, summary="Pipeline funnel and match metrics")
def get_analytics(db: DbSession, user: CurrentUser) -> Analytics:
    return job_service.build_analytics(db, user.id, user.skills)
