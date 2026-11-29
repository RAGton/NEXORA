"""Working-memory promotion rules for Aura Memory Engine.

Decides whether a retained item should be dropped, kept in working memory, or
promoted to persistent memory. The rules are conservative: temporary information
is not promoted unless it is repeated, highly confident, or explicitly important.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal

from .classifier import IntakeClassification
from .provenance import Provenance

if TYPE_CHECKING:
    from ..retain.types import ProcessedFact

PersistenceDecision = Literal["drop", "working_memory", "persist"]


@dataclass
class PromotionResult:
    decision: PersistenceDecision
    reason: str


# Confidence threshold for promoting a working-memory item to persistent memory.
_PROMOTE_CONFIDENCE_THRESHOLD = 0.85

# Number of times a transient item must be seen before promotion.
_PROMOTE_REPEAT_COUNT = 2


def decide_persistence(
    classification: IntakeClassification,
    provenance: Provenance,
    *,
    repeat_count: int = 1,
    has_session_goal: bool = False,
    explicit_importance: float | None = None,
) -> PromotionResult:
    """Decide where a classified item should live.

    Args:
        classification: Intake classification from the classifier.
        provenance: Provenance record (source + confidence).
        repeat_count: How many times this item has been seen.
        has_session_goal: Whether the current session has an explicit goal.
        explicit_importance: Optional caller-provided importance score (0-1).

    Returns:
        PromotionResult with decision and reason.
    """
    kind = classification.memory_kind

    if kind == "disposable":
        return PromotionResult("drop", "disposable content")

    if kind == "transient" or kind == "state_change":
        if repeat_count >= _PROMOTE_REPEAT_COUNT:
            return PromotionResult("persist", f"repeated {repeat_count} times")
        if provenance.confidence >= _PROMOTE_CONFIDENCE_THRESHOLD:
            return PromotionResult("persist", "high confidence transient/state")
        if explicit_importance is not None and explicit_importance >= 0.9:
            return PromotionResult("persist", "explicitly important")
        if has_session_goal and provenance.confidence >= 0.75:
            return PromotionResult("persist", "relevant to active goal")
        return PromotionResult("working_memory", "temporary context")

    if kind in ("technical", "preference", "experience", "decision"):
        return PromotionResult("persist", f"{kind} knowledge")

    # Fallback: keep as working memory if uncertain.
    return PromotionResult("working_memory", "uncertain; needs reappearance")


def should_include_in_episodes(decision: PersistenceDecision) -> bool:
    """Episode grouping only considers persistent experience facts."""
    return decision == "persist"


def decide_fact_persistence(
    fact: "ProcessedFact",
    classification: IntakeClassification,
    provenance: Provenance,
    *,
    repeat_count: int = 1,
    has_session_goal: bool = False,
) -> PromotionResult:
    """Convenience wrapper using importance hints from fact metadata."""
    importance = None
    if "aura_importance" in fact.metadata:
        try:
            importance = float(fact.metadata["aura_importance"])
        except ValueError:
            importance = None
    return decide_persistence(
        classification,
        provenance,
        repeat_count=repeat_count,
        has_session_goal=has_session_goal,
        explicit_importance=importance,
    )
