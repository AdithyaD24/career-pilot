"""Keyword/phrase rules: a free, private, always-available classifier.

Works well for the standard wording recruiters and applicant-tracking systems use.
The AI classifier (ollama.py) handles indirect or unusual wording better; this
module is also its fallback and its second opinion.
"""

import re

from app.models import JobStatus
from app.services.classifier.matching import extract_company, extract_role
from app.services.classifier.types import Classification, MessageInput

STRONG, WEAK = 0.9, 0.55

# Checked in this order; the first status with a match wins. Order matters: a rejection
# often also says "thank you for applying", and an offer email may mention the interview.
PATTERNS: list[tuple[JobStatus, float, str]] = [
    (JobStatus.withdrawn, STRONG, r"(withdrawn|withdrew) your (application|candidacy)"),
    (JobStatus.withdrawn, STRONG, r"(confirm(ing)?|processed) (your|the) withdrawal"),
    (JobStatus.withdrawn, STRONG, r"you (have )?(chosen|decided) to withdraw"),
    (JobStatus.rejected, STRONG, r"\bunfortunately\b"),
    (JobStatus.rejected, STRONG, r"regret to (inform|let you know)"),
    (
        JobStatus.rejected,
        STRONG,
        r"(not|won't|will not|decided not to) (be )?(moving|move|proceeding|proceed) forward",
    ),
    (JobStatus.rejected, STRONG, r"(move|moving|proceed|proceeding|go|going) forward with other candidates"),
    (JobStatus.rejected, STRONG, r"(pursue|pursuing) other candidates"),
    (JobStatus.rejected, STRONG, r"(have not|haven't|were not|was not) (been )?selected"),
    (JobStatus.rejected, STRONG, r"position has (been|now been) filled"),
    (JobStatus.rejected, STRONG, r"no longer (under consideration|being considered)"),
    (JobStatus.rejected, STRONG, r"(unable|not able) to offer you"),
    (JobStatus.rejected, STRONG, r"not (a|the) (right|best) (fit|match)"),
    (JobStatus.accepted, STRONG, r"thank(s| you) for accepting"),
    (JobStatus.accepted, STRONG, r"(welcome (to the team|aboard))"),
    (JobStatus.accepted, STRONG, r"(your )?(offer )?acceptance (has been )?(received|confirmed)"),
    (JobStatus.accepted, WEAK, r"\bonboarding\b"),
    (JobStatus.offer, STRONG, r"(pleased|happy|delighted|excited) to (extend|offer|make you)"),
    (JobStatus.offer, STRONG, r"extend (you )?an offer"),
    (JobStatus.offer, STRONG, r"\boffer (letter|of employment)\b"),
    (JobStatus.offer, STRONG, r"\bjob offer\b"),
    (JobStatus.offer, WEAK, r"compensation (package|details)"),
    (JobStatus.interview, STRONG, r"invit(e|ing|ation) (you )?(to|for) (an? )?(\w+ )?interview"),
    (
        JobStatus.interview,
        STRONG,
        r"(schedule|book|arrange|set up) (an? |your )?(\w+ )?(interview|call|meeting|chat)",
    ),
    (JobStatus.interview, STRONG, r"interview (is )?(scheduled|confirmed|invitation)"),
    (
        JobStatus.interview,
        STRONG,
        r"(technical|hr|final|onsite|on-site|panel|first|second|next) (round|interview)",
    ),
    (JobStatus.interview, STRONG, r"(your |share your )availability"),
    (JobStatus.interview, WEAK, r"\binterview\b"),
    (JobStatus.interview, WEAK, r"calendly\.com|meet\.google\.com|zoom\.us"),
    (JobStatus.assessment, STRONG, r"(coding|online|technical) (challenge|test|assessment)"),
    (JobStatus.assessment, STRONG, r"take[- ]home (assignment|task|exercise|test)"),
    (JobStatus.assessment, STRONG, r"hackerrank|codility|codesignal|hackerearth|testgorilla|mettl"),
    (JobStatus.assessment, WEAK, r"\bassessment\b|\bassignment\b"),
    (JobStatus.in_review, STRONG, r"(you('ve| have) been |been )shortlisted"),
    (JobStatus.in_review, STRONG, r"(moved|moving|advanced) (you )?(to|on to) the next (stage|step|round)"),
    (JobStatus.in_review, STRONG, r"(is|are) (currently )?(under review|being reviewed|reviewing your)"),
    (JobStatus.in_review, WEAK, r"(recruiter|hiring team|someone) will (reach out|be in touch|contact you)"),
    (JobStatus.applied, STRONG, r"thank(s| you) for (applying|your application|submitting your application)"),
    (JobStatus.applied, STRONG, r"(we('ve| have) |has been |was )(successfully )?received your application"),
    (JobStatus.applied, STRONG, r"application (has been |was )?(successfully )?(received|submitted)"),
    (JobStatus.applied, STRONG, r"(your application was sent|you applied (to|for))"),
    (JobStatus.applied, WEAK, r"thank(s| you) for your interest in"),
]
_COMPILED = [(status, conf, re.compile(pattern, re.IGNORECASE)) for status, conf, pattern in PATTERNS]


def classify_with_rules(message: MessageInput) -> Classification:
    text = f"{message.subject}\n{message.body}"
    for status, confidence, pattern in _COMPILED:
        match = pattern.search(text)
        if match:
            return Classification(
                is_job_related=True,
                status=status,
                company=extract_company(message),
                role=extract_role(message),
                confidence=confidence,
                reason=f'matched "{match.group(0).strip()}"',
                classifier="rules",
            )
    return Classification(is_job_related=False, reason="no job-application wording found", classifier="rules")
