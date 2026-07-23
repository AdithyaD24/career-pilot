import os
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, Query, Response, status
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import select
from sqlalchemy.orm import Session

from .database import Base, SessionLocal, engine, get_db
from .models import Job, JobStatus, WorkMode
from .schemas import Analytics, JobCreate, JobRead, JobUpdate
from .services import build_analytics, serialize_job


SEED_JOBS = [
    {
        "company": "Northstar Labs",
        "role": "Full-Stack Engineer",
        "location": "Bengaluru",
        "work_mode": WorkMode.hybrid,
        "status": JobStatus.interview,
        "min_ctc": 8,
        "max_ctc": 11,
        "skills": "React, Next.js, TypeScript, Python, FastAPI, PostgreSQL",
        "source_url": "https://example.com/jobs/northstar",
        "notes": "Technical round focuses on API design.",
    },
    {
        "company": "OrbitPay",
        "role": "Python Backend Developer",
        "location": "Remote, India",
        "work_mode": WorkMode.remote,
        "status": JobStatus.applied,
        "min_ctc": 7,
        "max_ctc": 10,
        "skills": "Python, Django, REST API, PostgreSQL, Docker",
        "source_url": "https://example.com/jobs/orbitpay",
        "notes": "Follow up with recruiter after five business days.",
    },
    {
        "company": "PixelForge",
        "role": "Frontend Engineer",
        "location": "Hyderabad",
        "work_mode": WorkMode.onsite,
        "status": JobStatus.saved,
        "min_ctc": 6,
        "max_ctc": 9,
        "skills": "React, Next.js, TypeScript, Tailwind CSS",
        "source_url": "https://example.com/jobs/pixelforge",
        "notes": "Add performance metrics to portfolio before applying.",
    },
    {
        "company": "SignalDesk",
        "role": "Software Engineer I",
        "location": "Pune",
        "work_mode": WorkMode.hybrid,
        "status": JobStatus.offer,
        "min_ctc": 8,
        "max_ctc": 12,
        "skills": "Python, FastAPI, React, PostgreSQL, AWS, Docker",
        "source_url": "https://example.com/jobs/signaldesk",
        "notes": "Offer discussion scheduled.",
    },
]


def seed_database() -> None:
    with SessionLocal() as db:
        if db.scalar(select(Job.id).limit(1)) is None:
            db.add_all([Job(**item) for item in SEED_JOBS])
            db.commit()


@asynccontextmanager
async def lifespan(_: FastAPI):
    Base.metadata.create_all(bind=engine)
    seed_database()
    yield


app = FastAPI(
    title="CareerPilot API",
    version="1.0.0",
    description="Job application pipeline and skill-matching API.",
    lifespan=lifespan,
)

origins = [origin.strip() for origin in os.getenv("CORS_ORIGINS", "http://localhost:3000").split(",")]
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "healthy"}


@app.get("/api/jobs", response_model=list[JobRead])
def list_jobs(
    status_filter: JobStatus | None = Query(None, alias="status"),
    search: str | None = None,
    db: Session = Depends(get_db),
):
    query = select(Job).order_by(Job.created_at.desc())
    if status_filter:
        query = query.where(Job.status == status_filter)
    jobs = list(db.scalars(query))
    if search:
        needle = search.lower()
        jobs = [job for job in jobs if needle in f"{job.company} {job.role} {job.skills}".lower()]
    return [serialize_job(job) for job in jobs]


@app.post("/api/jobs", response_model=JobRead, status_code=status.HTTP_201_CREATED)
def create_job(payload: JobCreate, db: Session = Depends(get_db)):
    if payload.max_ctc < payload.min_ctc:
        raise HTTPException(status_code=422, detail="max_ctc must be greater than or equal to min_ctc")
    values = payload.model_dump()
    values["skills"] = ",".join(values["skills"])
    job = Job(**values)
    db.add(job)
    db.commit()
    db.refresh(job)
    return serialize_job(job)


@app.patch("/api/jobs/{job_id}", response_model=JobRead)
def update_job(job_id: int, payload: JobUpdate, db: Session = Depends(get_db)):
    job = db.get(Job, job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(job, field, value)
    db.commit()
    db.refresh(job)
    return serialize_job(job)


@app.delete("/api/jobs/{job_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_job(job_id: int, db: Session = Depends(get_db)):
    job = db.get(Job, job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    db.delete(job)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@app.get("/api/analytics", response_model=Analytics)
def analytics(db: Session = Depends(get_db)):
    return build_analytics(list(db.scalars(select(Job))))

