"""Provenance enrichment for Aura Memory Engine.

Tracks where a memory came from and how much we trust the source, without
confusing model confidence with ground-truth verification.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Literal

if TYPE_CHECKING:
    from ..retain.types import ProcessedFact

ProvenanceKind = Literal[
    "declared",
    "extracted",
    "observed",
    "inferred",
    "verified",
]

# Confidence bands. These are deliberately conservative: an LLM extraction is
# NOT a verified fact.
CONFIDENCE_DEFAULTS: dict[ProvenanceKind, float] = {
    "declared": 0.95,
    "extracted": 0.70,
    "observed": 0.80,
    "inferred": 0.45,
    "verified": 0.98,
}


@dataclass
class Provenance:
    """Provenance record for a single memory unit."""

    kind: ProvenanceKind
    confidence: float = 0.0
    source_document_id: str | None = None
    attachment_ids: list[str] = field(default_factory=list)
    reason: str = ""

    def __post_init__(self) -> None:
        if not self.confidence:
            self.confidence = CONFIDENCE_DEFAULTS.get(self.kind, 0.5)
        self.confidence = max(0.0, min(1.0, self.confidence))


def _kind_from_fact_type(fact_type: str, has_document: bool) -> ProvenanceKind:
    """Map fact type and source to a provenance kind."""
    if fact_type == "world":
        # World facts are stated by the user unless extracted from an attachment.
        return "extracted" if has_document else "declared"
    if fact_type == "experience":
        return "observed"
    return "extracted"


def enrich_provenance(
    fact: "ProcessedFact",
    *,
    confidence: float | None = None,
    reason: str = "",
) -> Provenance:
    """Attach Aura provenance metadata to a ProcessedFact in place.

    Args:
        fact: Fact being retained.
        confidence: Optional explicit confidence; when absent a conservative
            default is chosen from the provenance kind.
        reason: Human-readable provenance note.

    Returns:
        The Provenance record that was written into fact.metadata.
    """
    has_document = bool(fact.document_id)
    kind = _kind_from_fact_type(fact.fact_type, has_document)

    provenance = Provenance(
        kind=kind,
        confidence=confidence if confidence is not None else CONFIDENCE_DEFAULTS[kind],
        source_document_id=fact.document_id,
        attachment_ids=list(fact.attachment_ids or []),
        reason=reason or f"{kind} from retain",
    )

    fact.metadata["aura_provenance_kind"] = provenance.kind
    fact.metadata["aura_provenance_confidence"] = str(provenance.confidence)
    if provenance.source_document_id:
        fact.metadata["aura_source_document_id"] = provenance.source_document_id
    if provenance.attachment_ids:
        fact.metadata["aura_attachment_ids"] = ",".join(provenance.attachment_ids)
    if provenance.reason:
        fact.metadata["aura_provenance_reason"] = provenance.reason

    return provenance


def read_provenance(fact: "ProcessedFact") -> Provenance:
    """Reconstruct a Provenance object from fact metadata."""
    kind = _kind_or_default(fact.metadata.get("aura_provenance_kind"))
    confidence_str = fact.metadata.get("aura_provenance_confidence", "")
    try:
        confidence = float(confidence_str)
    except ValueError:
        confidence = CONFIDENCE_DEFAULTS.get(kind, 0.5)
    attachment_raw = fact.metadata.get("aura_attachment_ids", "")
    attachment_ids = [a.strip() for a in attachment_raw.split(",") if a.strip()]
    return Provenance(
        kind=kind,
        confidence=confidence,
        source_document_id=fact.metadata.get("aura_source_document_id"),
        attachment_ids=attachment_ids,
        reason=fact.metadata.get("aura_provenance_reason", ""),
    )


def _kind_or_default(value: object) -> ProvenanceKind:
    """A provenance kind, falling back to ``extracted`` for anything unknown.

    The metadata is written by the retain path, but a bank can be imported with
    metadata from elsewhere, and a kind this build does not know about must not
    become a fact of its own.
    """
    if isinstance(value, str) and value in CONFIDENCE_DEFAULTS:
        return value  # type: ignore[return-value]
    return "extracted"
