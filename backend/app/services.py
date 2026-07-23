from collections import Counter

from .models import Job, JobStatus


CANDIDATE_SKILLS = {
    "react",
    "next.js",
    "nextjs",
    "typescript",
    "javascript",
    "python",
    "fastapi",
    "django",
    "postgresql",
    "rest api",
    "docker",
    "git",
}


def parse_skills(raw: str) -> list[str]:
    return [skill.strip() for skill in raw.split(",") if skill.strip()]


def calculate_match(skills: list[str]) -> int:
    normalized = {skill.lower() for skill in skills}
    if not normalized:
        return 0
    matches = len(normalized & CANDIDATE_SKILLS)
    return min(98, round(45 + (matches / len(normalized)) * 53))


def serialize_job(job: Job) -> dict:
    skills = parse_skills(job.skills)
    return {
        "id": job.id,
        "company": job.company,
        "role": job.role,
        "location": job.location,
        "work_mode": job.work_mode,
        "status": job.status,
        "min_ctc": job.min_ctc,
        "max_ctc": job.max_ctc,
        "skills": skills,
        "source_url": job.source_url,
        "notes": job.notes,
        "follow_up_on": job.follow_up_on,
        "created_at": job.created_at,
        "match_score": calculate_match(skills),
    }


def build_analytics(jobs: list[Job]) -> dict:
    pipeline = Counter(job.status.value for job in jobs)
    scores = [calculate_match(parse_skills(job.skills)) for job in jobs]
    active_statuses = {JobStatus.saved, JobStatus.applied, JobStatus.interview}
    return {
        "total": len(jobs),
        "active": sum(job.status in active_statuses for job in jobs),
        "interviews": pipeline[JobStatus.interview.value],
        "offers": pipeline[JobStatus.offer.value],
        "average_match": round(sum(scores) / len(scores)) if scores else 0,
        "pipeline": {status.value: pipeline[status.value] for status in JobStatus},
    }

