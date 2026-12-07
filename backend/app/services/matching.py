"""Pure business logic: no database, no HTTP. The easiest code to unit test."""

from collections.abc import Iterable


def calculate_match(skills: Iterable[str], candidate_skills: Iterable[str]) -> int:
    """Score 0-98: a 45-point base plus up to 53 points for the share of required skills you have."""
    required = {skill.lower() for skill in skills}
    if not required:
        return 0
    matched = len(required & {skill.lower() for skill in candidate_skills})
    return min(98, round(45 + (matched / len(required)) * 53))
