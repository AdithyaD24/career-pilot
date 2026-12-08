"""Job endpoints. Routes stay thin: parse input, call a service, return a schema.

Note these are plain `def`, not `async def`. SQLAlchemy's Session here is
synchronous, and FastAPI runs sync routes in a thread pool so they don't
block the event loop. Use `async def` only when everything awaited inside is async.

`user: CurrentUser` on each route means: a valid Bearer token is required
(otherwise 401), and the logged-in user is passed in.
"""

from datetime import timedelta
from typing import Annotated

from fastapi import APIRouter, File, Query, Response, UploadFile, status

from app.api.deps import CurrentUser, DbSession
from app.db.base import utcnow
from app.models import JobStatus
from app.schemas import (
    ImportPreview,
    ImportResult,
    ImportRowError,
    JobCreate,
    JobDraftRead,
    JobLinkLookup,
    JobPage,
    JobRead,
    JobUpdate,
    TailorResult,
)
from app.services import csv_io, job_link, rate_limit, tailor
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


def _csv_response(content: str, filename: str) -> Response:
    return Response(
        content=content,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get(
    "/export",
    summary="Download every job as a CSV file",
    response_class=Response,
    responses={200: {"content": {"text/csv": {}}}},
)
def export_jobs(db: DbSession, user: CurrentUser) -> Response:
    return _csv_response(csv_io.export_csv(db, user), f"careerpilot-jobs-{utcnow().date().isoformat()}.csv")


@router.get(
    "/import/template",
    summary="A CSV file with the columns import understands",
    response_class=Response,
    responses={200: {"content": {"text/csv": {}}}},
)
def import_template(user: CurrentUser) -> Response:
    return _csv_response(csv_io.template_csv(), "careerpilot-import-template.csv")


@router.post("/import", response_model=ImportResult, summary="Add jobs from a CSV file")
def import_jobs(
    db: DbSession,
    user: CurrentUser,
    file: Annotated[UploadFile, File(description="CSV, up to 5 MB and 2000 rows")],
    dry_run: Annotated[bool, Query(description="Only check the file and report; save nothing")] = False,
) -> ImportResult:
    """Valid rows are imported; rows with errors or duplicates are reported and skipped."""
    if not dry_run:
        rate_limit.hit(
            db,
            f"import:{user.id}",
            rate_limit.Limit(20, timedelta(hours=1)),
            "Too many imports in the last hour. Please try again later.",
        )
    report = csv_io.read_csv(db, user.id, file.file.read(csv_io.MAX_FILE_BYTES + 1))
    if not dry_run:
        csv_io.import_jobs(db, user, report)
    return ImportResult(
        dry_run=dry_run,
        total_rows=report.total_rows,
        ready=len(report.ready),
        created=report.created,
        duplicates=report.duplicates,
        invalid=report.invalid,
        errors=[ImportRowError(row=e.row, message=e.message) for e in report.errors],
        unknown_columns=report.unknown_columns,
        preview=[ImportPreview(company=j.company, role=j.role, status=j.status) for j, _ in report.ready[:5]],
    )


@router.post("/from-link", response_model=JobDraftRead, summary="Read a job posting to pre-fill the form")
def job_from_link(payload: JobLinkLookup, db: DbSession, user: CurrentUser) -> JobDraftRead:
    draft = job_link.lookup(db, user, payload.url)
    return JobDraftRead(
        source_url=draft.source_url,
        company=draft.company,
        role=draft.role,
        location=draft.location,
        work_mode=draft.work_mode,
        min_ctc=draft.min_ctc,
        max_ctc=draft.max_ctc,
        skills=draft.skills,
        description=draft.description,
        found=draft.found(),
        source=draft.source,
    )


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


@router.post(
    "/{job_id}/tailor",
    response_model=TailorResult,
    responses={404: {"description": "Job not found"}},
    summary="Compare your resume with this job and suggest changes",
)
def tailor_resume(job_id: int, db: DbSession, user: CurrentUser) -> TailorResult:
    """Uses the local AI model when OLLAMA_URL is set (this can take up to a minute); fixed tips otherwise."""
    return tailor.tailor(db, user, job_service.get_job(db, user.id, job_id))


@router.delete(
    "/{job_id}", status_code=status.HTTP_204_NO_CONTENT, responses={404: {"description": "Job not found"}}
)
def delete_job(job_id: int, db: DbSession, user: CurrentUser) -> None:
    job_service.delete_job(db, user.id, job_id)
