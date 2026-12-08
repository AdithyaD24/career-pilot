"""Job endpoints. Routes stay thin: parse input, call a service, return a schema.

Note these are plain `def`, not `async def`. SQLAlchemy's Session here is
synchronous, and FastAPI runs sync routes in a thread pool so they don't
block the event loop. Use `async def` only when everything awaited inside is async.

`user: CurrentUser` on each route means: a valid Bearer token is required
(otherwise 401), and the logged-in user is passed in.
"""

from typing import Annotated

from fastapi import APIRouter, Query, status

from app.api.deps import CurrentUser, DbSession
from app.models import JobStatus
from app.schemas import JobCreate, JobPage, JobRead, JobUpdate
from app.services import jobs as job_service

router = APIRouter(prefix="/jobs", tags=["jobs"])


@router.get("", response_model=JobPage, summary="List jobs with optional filters")
def list_jobs(
    db: DbSession,
    user: CurrentUser,
    # alias="status" keeps the public query param name while avoiding a clash
    # with the `status` module imported from FastAPI.
    status_filter: Annotated[JobStatus | None, Query(alias="status")] = None,
    search: Annotated[str | None, Query(max_length=100, description="Company, role or skill")] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> JobPage:
    items, total = job_service.list_jobs(
        db, user.id, status=status_filter, search=search, limit=limit, offset=offset
    )
    items_read = [job_service.to_read(job, user.skills) for job in items]
    return JobPage(items=items_read, total=total, limit=limit, offset=offset)


@router.post("", response_model=JobRead, status_code=status.HTTP_201_CREATED)
def create_job(payload: JobCreate, db: DbSession, user: CurrentUser) -> JobRead:
    # `payload` is already validated: FastAPI returned 422 automatically if it wasn't.
    return job_service.to_read(job_service.create_job(db, user.id, payload), user.skills)


@router.get("/{job_id}", response_model=JobRead, responses={404: {"description": "Job not found"}})
def get_job(job_id: int, db: DbSession, user: CurrentUser) -> JobRead:
    return job_service.to_read(job_service.get_job(db, user.id, job_id), user.skills)


@router.patch("/{job_id}", response_model=JobRead, responses={404: {"description": "Job not found"}})
def update_job(job_id: int, payload: JobUpdate, db: DbSession, user: CurrentUser) -> JobRead:
    return job_service.to_read(job_service.update_job(db, user.id, job_id, payload), user.skills)


@router.delete(
    "/{job_id}", status_code=status.HTTP_204_NO_CONTENT, responses={404: {"description": "Job not found"}}
)
def delete_job(job_id: int, db: DbSession, user: CurrentUser) -> None:
    job_service.delete_job(db, user.id, job_id)
