"""Intake classifier for Aura Memory Engine.

Decides whether a retained item should become persistent knowledge, working
memory, or be dropped. The default implementation uses fast heuristics; an
optional LLM pass can refine ambiguous items.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from .models import IntakeClassification

if TYPE_CHECKING:
    from ...config import HindsightConfig

# Heuristic signals. These are intentionally conservative: when in doubt, keep
# the item as an experience fact rather than dropping it.
_DISPOSABLE_PATTERNS = [
    r"^\s*$",
    r"^\[?(system|debug|ignore)\]?",
    r"^test\s*\d+",
]

_TRANSIENT_PATTERNS = [
    r"\b(temp|temporary|scratch|draft)\b",
    r"\b(todo|reminder|note to self)\b",
]

_STATE_CHANGE_PATTERNS = [
    r"\b(now|currently|just|status)\b.*\b(changed|updated|set to)\b",
    r"\b(state|status)\b.*\b(is|:\s*)\s*(on|off|enabled|disabled|open|closed|running|stopped)",
]

_PREFERENCE_PATTERNS = [
    r"\b(prefer|like|dislike|want|don't want|always|never)\b",
    r"\b(should|must|would like)\b",
]

_TECHNICAL_PATTERNS = [
    r"\b(config|configuration|setting|parameter|flag|env|variable)\b",
    r"\b(version|release|dependency|package|module|library)\b",
    r"\b(api|endpoint|route|url|token|key|secret|credential)\b",
]

_DECISION_PATTERNS = [
    r"\b(decided|decision|chose|choice|agreed|concluded)\b",
    r"\b(we will|let's|going to)\b",
]


def _matches(text: str, patterns: list[str]) -> bool:
    lowered = text.lower()
    return any(re.search(p, lowered) for p in patterns)


def classify_intake(
    text: str,
    fact_type: str | None = None,
    attachments: list[str] | None = None,
    config: "HindsightConfig | None" = None,
) -> IntakeClassification:
    """Classify a retained content item.

    Args:
        text: The raw content being retained.
        fact_type: Optional fact_type hint from the caller.
        attachments: Optional attachment names for context.
        config: Optional server config (reserved for future thresholds).

    Returns:
        IntakeClassification with memory_kind and confidence.
    """
    # Empty or obviously disposable
    if _matches(text, _DISPOSABLE_PATTERNS) or len(text.strip()) < 3:
        return IntakeClassification(memory_kind="disposable", reason="empty or disposable")

    # Caller-provided fact_type is strong signal
    if fact_type == "world":
        if _matches(text, _TECHNICAL_PATTERNS):
            return IntakeClassification(memory_kind="technical", reason="world fact with technical markers")
        if _matches(text, _PREFERENCE_PATTERNS):
            return IntakeClassification(memory_kind="preference", reason="world fact with preference markers")
        return IntakeClassification(memory_kind="technical", reason="world fact default")

    if fact_type == "experience":
        if _matches(text, _DECISION_PATTERNS):
            return IntakeClassification(memory_kind="decision", reason="experience with decision markers")
        return IntakeClassification(memory_kind="experience", reason="experience fact")

    # No fact_type: use heuristics
    if _matches(text, _STATE_CHANGE_PATTERNS):
        return IntakeClassification(memory_kind="state_change", reason="state-change markers")

    if _matches(text, _TRANSIENT_PATTERNS):
        return IntakeClassification(memory_kind="transient", reason="transient markers")

    if _matches(text, _PREFERENCE_PATTERNS):
        return IntakeClassification(memory_kind="preference", reason="preference markers")

    if _matches(text, _TECHNICAL_PATTERNS):
        return IntakeClassification(memory_kind="technical", reason="technical markers")

    if _matches(text, _DECISION_PATTERNS):
        return IntakeClassification(memory_kind="decision", reason="decision markers")

    # Default: experience fact
    return IntakeClassification(memory_kind="experience", reason="default to experience")


def should_persist(classification: IntakeClassification) -> bool:
    """True when the classified item deserves a row in memory_units."""
    return classification.memory_kind not in ("disposable", "transient")


def should_working_memory(classification: IntakeClassification) -> bool:
    """True when the item should go to working memory instead of permanent memory."""
    return classification.memory_kind in ("transient", "state_change")
