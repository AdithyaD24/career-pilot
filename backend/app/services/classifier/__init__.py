"""Decide what an email or message means for the job pipeline.

classify() uses the open-source model (Ollama) when OLLAMA_URL is set, with the
keyword rules as a second opinion and as the fallback when the model is
unavailable. Without OLLAMA_URL it uses the rules alone.
"""

import logging

from app.core.config import get_settings
from app.services.classifier.matching import extract_company, extract_role, match_job
from app.services.classifier.ollama import ClassifierUnavailable, classify_with_ollama
from app.services.classifier.rules import classify_with_rules
from app.services.classifier.types import Classification, KnownJob, MessageInput

logger = logging.getLogger(__name__)

__all__ = ["Classification", "KnownJob", "MessageInput", "classify"]

# Small models tend to report high confidence even when guessing, so the model's
# number is combined with the rules' independent opinion:
AGREE_BONUS = 0.05  # both say the same status: trust it a bit more
DISAGREE_CAP = 0.5  # they disagree: never auto-apply, ask the user
MODEL_ONLY_CAP = 0.85  # rules found nothing (indirect wording): the model alone can still auto-apply


def _combine(ai: Classification, rules: Classification) -> Classification:
    if not ai.is_job_related:
        # A strong rule match outweighs the model saying "not job related".
        return rules if rules.is_job_related and rules.confidence >= 0.9 else ai
    if rules.is_job_related and rules.status == ai.status:
        ai.confidence = min(1.0, max(ai.confidence, rules.confidence) + AGREE_BONUS)
    elif rules.is_job_related:
        ai.confidence = min(ai.confidence, DISAGREE_CAP)
        ai.reason = f"{ai.reason} (keyword rules suggested {rules.status.value if rules.status else '?'})"
    else:
        ai.confidence = min(ai.confidence, MODEL_ONLY_CAP)
    ai.company = ai.company or rules.company
    ai.role = ai.role or rules.role
    return ai


def classify(message: MessageInput, jobs: list[KnownJob]) -> Classification:
    rules = classify_with_rules(message)
    result = rules
    if get_settings().ollama_url:
        try:
            result = _combine(classify_with_ollama(message, jobs), rules)
        except ClassifierUnavailable:
            result = rules  # keep working without the model
            result.reason = f"{rules.reason} (AI model unavailable, used keyword rules)"

    if result.is_job_related:
        result.company = result.company or extract_company(message)
        result.role = result.role or extract_role(message)
        if result.job_id is None:
            job = match_job(result.company, result.role, message, jobs)
            result.job_id = job.id if job else None
    return result
