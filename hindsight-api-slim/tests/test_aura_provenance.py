"""Tests for Aura provenance enrichment."""

from __future__ import annotations

import pytest

from hindsight_api.engine.aura.provenance import (
    CONFIDENCE_DEFAULTS,
    Provenance,
    enrich_provenance,
    read_provenance,
)
from hindsight_api.engine.retain.types import ProcessedFact, pack_embedding


def _fact(
    text: str,
    *,
    fact_type: str = "experience",
    document_id: str | None = None,
    attachment_ids: list[str] | None = None,
) -> ProcessedFact:
    return ProcessedFact(
        fact_text=text,
        fact_type=fact_type,
        embedding=pack_embedding([]),
        occurred_start=None,
        occurred_end=None,
        mentioned_at=None,
        context="",
        metadata={},
        document_id=document_id,
        attachment_ids=attachment_ids or [],
    )


class TestEnrichProvenance:
    def test_experience_fact_marked_observed(self):
        fact = _fact("Server restarted.", fact_type="experience")
        provenance = enrich_provenance(fact)
        assert provenance.kind == "observed"
        assert provenance.confidence == CONFIDENCE_DEFAULTS["observed"]
        assert fact.metadata["aura_provenance_kind"] == "observed"
        assert float(fact.metadata["aura_provenance_confidence"]) == provenance.confidence

    def test_world_fact_without_document_marked_declared(self):
        fact = _fact("API timeout is 30s.", fact_type="world")
        provenance = enrich_provenance(fact)
        assert provenance.kind == "declared"
        assert fact.metadata["aura_provenance_kind"] == "declared"

    def test_world_fact_with_document_marked_extracted(self):
        fact = _fact("API timeout is 30s.", fact_type="world", document_id="doc-1")
        provenance = enrich_provenance(fact)
        assert provenance.kind == "extracted"
        assert fact.metadata["aura_source_document_id"] == "doc-1"

    def test_explicit_confidence_overrides_default(self):
        fact = _fact("API timeout is 30s.", fact_type="world")
        provenance = enrich_provenance(fact, confidence=0.99, reason="golden test")
        assert provenance.confidence == 0.99
        assert fact.metadata["aura_provenance_confidence"] == "0.99"
        assert fact.metadata["aura_provenance_reason"] == "golden test"

    def test_attachment_ids_preserved(self):
        fact = _fact("Log shows error.", fact_type="experience", attachment_ids=["att-1", "att-2"])
        enrich_provenance(fact)
        assert fact.metadata["aura_attachment_ids"] == "att-1,att-2"

    def test_read_provenance_round_trip(self):
        fact = _fact("API timeout is 30s.", fact_type="world", document_id="doc-1", attachment_ids=["att-1"])
        original = enrich_provenance(fact, confidence=0.85, reason="manual")
        reconstructed = read_provenance(fact)
        assert reconstructed.kind == original.kind
        assert reconstructed.confidence == original.confidence
        assert reconstructed.source_document_id == original.source_document_id
        assert reconstructed.attachment_ids == original.attachment_ids
        assert reconstructed.reason == original.reason

    def test_confidence_clamped(self):
        fact = _fact("X.")
        provenance = enrich_provenance(fact, confidence=1.5)
        assert provenance.confidence == 1.0
        provenance = enrich_provenance(fact, confidence=-0.5)
        assert provenance.confidence == 0.0
