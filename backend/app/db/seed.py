"""Demo account and data for local development.

Runs on startup when SEED_DEMO_DATA=true, or manually: `python -m app.db.seed`.
Log in as demo@careerpilot.dev / demo-password. Refuses to run in production,
since an account with a published password must never exist there.
"""

import logging

from sqlalchemy import select

from app.core.config import get_settings
from app.core.security import hash_password
from app.db.session import SessionLocal
from app.models import Job, JobStatus, User, WorkMode

logger = logging.getLogger(__name__)

DEMO_EMAIL = "demo@careerpilot.dev"
DEMO_PASSWORD = "demo-password"  # noqa: S105 (published on purpose: local demo only)

DEMO_JOBS = [
    {
        "company": "Northstar Labs",
        "role": "Full-Stack Engineer",
        "location": "Bengaluru",
        "work_mode": WorkMode.hybrid,
        "status": JobStatus.interview,
        "min_ctc": 8,
        "max_ctc": 11,
        "skills": ["React", "Next.js", "TypeScript", "Python", "FastAPI", "PostgreSQL"],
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
        "skills": ["Python", "Django", "REST API", "PostgreSQL", "Docker"],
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
        "skills": ["React", "Next.js", "TypeScript", "Tailwind CSS"],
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
        "skills": ["Python", "FastAPI", "React", "PostgreSQL", "AWS", "Docker"],
        "source_url": "https://example.com/jobs/signaldesk",
        "notes": "Offer discussion scheduled.",
    },
]


def seed_demo_data() -> None:
    if get_settings().is_production:
        logger.warning("SEED_DEMO_DATA is ignored in production")
        return
    with SessionLocal() as db:
        if db.scalar(select(User.id).where(User.email == DEMO_EMAIL)) is not None:
            return
        user = User(
            email=DEMO_EMAIL,
            full_name="Demo User",
            hashed_password=hash_password(DEMO_PASSWORD),
            email_verified=True,
            skills=list(get_settings().candidate_skills),
        )
        db.add(user)
        db.flush()  # assigns user.id without committing yet
        db.add_all(Job(**item, user_id=user.id) for item in DEMO_JOBS)
        db.commit()
        logger.info("Seeded demo user %s with %d jobs", DEMO_EMAIL, len(DEMO_JOBS))


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    seed_demo_data()
