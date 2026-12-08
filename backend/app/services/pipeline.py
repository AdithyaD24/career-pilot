"""Pipeline rules: which status changes may happen automatically. Pure functions, easy to test."""

from app.models import JobStatus

# Forward order of the main stages. rejected/withdrawn can follow any open stage.
STAGE_ORDER = [
    JobStatus.saved,
    JobStatus.applied,
    JobStatus.in_review,
    JobStatus.assessment,
    JobStatus.interview,
    JobStatus.offer,
    JobStatus.accepted,
]
STAGE_RANK = {status: rank for rank, status in enumerate(STAGE_ORDER)}

CLOSED_STATUSES = frozenset({JobStatus.accepted, JobStatus.rejected, JobStatus.withdrawn})
OUTCOME_STATUSES = frozenset({JobStatus.rejected, JobStatus.withdrawn})
# Still waiting on the employer or in progress.
ACTIVE_STATUSES = frozenset(
    {JobStatus.applied, JobStatus.in_review, JobStatus.assessment, JobStatus.interview, JobStatus.offer}
)


def is_automatic_move_allowed(current: JobStatus, new: JobStatus) -> bool:
    """May a message move a job from `current` to `new` without asking the user?

    Messages arrive late and out of order, so automatic changes only move FORWARD:
    an old "thanks for applying" email must not drag an interview back to "applied".
    Closed jobs (accepted/rejected/withdrawn) are never reopened automatically.
    """
    if current == new or current in CLOSED_STATUSES:
        return False
    if new in OUTCOME_STATUSES:
        return True
    if new == JobStatus.accepted:
        return current == JobStatus.offer
    return STAGE_RANK[new] > STAGE_RANK[current]


# How each stage is written for people (CSV export, emails). Mirrors frontend/lib/pipeline.ts.
STAGE_LABELS = {
    JobStatus.saved: "Saved",
    JobStatus.applied: "Applied",
    JobStatus.in_review: "In review",
    JobStatus.assessment: "Assessment",
    JobStatus.interview: "Interview",
    JobStatus.offer: "Offer",
    JobStatus.accepted: "Accepted",
    JobStatus.rejected: "Rejected",
    JobStatus.withdrawn: "Withdrawn",
}
