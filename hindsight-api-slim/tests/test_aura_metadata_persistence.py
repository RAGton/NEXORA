"""Tests for the persistence of the Aura intake metadata.

A memory row's metadata column is serialized from the fact as the INSERT runs,
so the Aura decisions have to be on the fact BEFORE it is written. These tests
pin that: the keys reach the row, the row keeps what it already carried, the
episode link still works, and a store that does not support Aura is unaffected.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

import pytest

from hindsight_api.engine.aura.retain_hook import (
    aura_supported_by,
    enrich_facts_with_aura_metadata,
)
from hindsight_api.engine.response_models import TokenUsage
from hindsight_api.engine.retain import fact_extraction
from hindsight_api.engine.retain.types import (
    ChunkMetadata,
    EntityRef,
    ExtractedFact,
    ExtractionResult,
    ProcessedFact,
    pack_embedding,
)

# The facts the stubbed extraction returns. Ordered in time and sharing the
# "Proxmox" entity, so the Aura grouping puts them in one episode. The first one
# carries a decision marker, so the classifier calls it a decision.
FACT_TEXTS = [
    "We decided to use PostgreSQL for the Proxmox backup job.",
    "The Proxmox backup disk was full.",
    "We restarted the Proxmox backup service and the job succeeded.",
]

#: The Aura keys a retained fact is expected to carry.
AURA_KEYS = (
    "aura_memory_kind",
    "aura_classification_reason",
    "aura_provenance_kind",
    "aura_provenance_confidence",
    "aura_persistence_decision",
    "aura_persistence_reason",
)


async def _stub_extraction(contents, *_args, **_kwargs):
    """A fixed extraction: three experience facts that share an entity."""
    base = datetime(2026, 11, 1, 10, 0, tzinfo=timezone.utc)
    content = contents[0].content
    facts = [
        ExtractedFact(
            fact_text=text,
            fact_type="experience",
            entities=["Proxmox"],
            occurred_start=base.replace(minute=index * 15),
            occurred_end=base.replace(minute=index * 15),
            chunk_index=0,
            metadata=contents[0].metadata,
        )
        for index, text in enumerate(FACT_TEXTS)
    ]
    chunks = [ChunkMetadata(chunk_text=content, fact_count=len(facts), content_index=0, chunk_index=0)]
    return ExtractionResult(facts, chunks, TokenUsage())


@pytest.fixture
def stub_extraction(monkeypatch):
    """Replace the LLM extraction with a fixed set of facts."""
    monkeypatch.setattr(fact_extraction, "extract_facts_from_contents", _stub_extraction)


@pytest.fixture
def aura_bank(request):
    """The bank the retention tests write into."""
    bank_id = f"test-aura-metadata-{uuid.uuid4().hex[:8]}"
    yield bank_id


def _fact(text: str, *, fact_type: str = "experience", metadata: dict | None = None) -> ProcessedFact:
    """A minimal fact, as the enrichment sees it."""
    return ProcessedFact(
        fact_text=text,
        fact_type=fact_type,
        embedding=pack_embedding([]),
        occurred_start=None,
        occurred_end=None,
        mentioned_at=None,
        context="",
        metadata=metadata if metadata is not None else {},
        entities=[EntityRef(name="Proxmox")],
    )


def _source_facts(units: dict) -> list[dict]:
    """The memories the retain wrote, without the observations consolidation derived.

    An observation is a fact of its own, created by the consolidator rather than
    by the retain, so it carries no intake metadata.
    """
    return [unit for unit in units["items"] if unit.get("fact_type") in ("experience", "world")]


async def _stored_facts(memory, bank_id: str) -> list[dict]:
    """The source facts as the store holds them — the row's own metadata bag.

    The engine's list is what a caller sees: the metadata the caller attached.
    The store's read is the row as it stands, which is where the Aura decisions
    live and the only place they can be observed from.
    """
    from hindsight_api.engine.db_utils import acquire_with_retry
    from hindsight_api.engine.memories import get_memories
    from hindsight_api.engine.schema import fq_table

    store = get_memories()
    async with acquire_with_retry(await memory._get_backend()) as conn:
        listing = await store.list_memory_units(
            conn=conn,
            ops=memory._backend.ops,
            fq_table=fq_table,
            bank_id=bank_id,
        )
    return _source_facts(listing)


class TestEnrichment:
    """The pure half: what the enrichment writes onto a fact."""

    def test_writes_every_aura_key(self):
        fact = _fact("We decided to use PostgreSQL.")

        enrich_facts_with_aura_metadata([fact])

        for key in AURA_KEYS:
            assert key in fact.metadata, f"{key} missing"

    def test_classification_reaches_the_fact(self):
        fact = _fact("We decided to use PostgreSQL.")

        enrich_facts_with_aura_metadata([fact])

        assert fact.metadata["aura_memory_kind"] == "decision"
        assert fact.metadata["aura_classification_reason"]

    def test_provenance_is_a_known_kind_with_a_valid_confidence(self):
        fact = _fact("The Proxmox backup disk was full.")

        enrich_facts_with_aura_metadata([fact])

        assert fact.metadata["aura_provenance_kind"] == "observed"
        confidence = float(fact.metadata["aura_provenance_confidence"])
        assert 0.0 <= confidence <= 1.0

    def test_preexisting_metadata_is_preserved(self):
        fact = _fact("The Proxmox backup disk was full.", metadata={"source": "crm"})

        enrich_facts_with_aura_metadata([fact])

        assert fact.metadata["source"] == "crm"
        assert fact.metadata["aura_memory_kind"]

    def test_each_fact_keeps_its_own_metadata(self):
        """Facts of one content share the content's metadata dict.

        Stamping it in place would give every fact of a content the last
        fact's values, so each fact gets a bag of its own.
        """
        shared = {"source": "crm"}
        first = _fact("We decided to use PostgreSQL.", metadata=shared)
        second = _fact("The Proxmox backup disk was full.", metadata=shared)

        enrich_facts_with_aura_metadata([first, second])

        assert first.metadata["aura_memory_kind"] == "decision"
        assert second.metadata["aura_memory_kind"] == "experience"
        # The content's own bag is left alone.
        assert shared == {"source": "crm"}

    def test_is_idempotent(self):
        fact = _fact("We decided to use PostgreSQL.")

        enrich_facts_with_aura_metadata([fact])
        first = dict(fact.metadata)
        enrich_facts_with_aura_metadata([fact])

        assert fact.metadata == first

    def test_disposable_content_is_not_promoted(self):
        fact = _fact("test 1 temp scratch draft todo reminder note to self")

        enrich_facts_with_aura_metadata([fact])

        assert fact.metadata["aura_memory_kind"] == "disposable"
        assert fact.metadata["aura_persistence_decision"] == "drop"

    def test_only_postgres_carries_aura(self):
        class _Conn:
            def __init__(self, backend_type: str):
                self.backend_type = backend_type

        assert aura_supported_by(_Conn("postgresql"))
        assert not aura_supported_by(_Conn("oracle"))


class TestPersistence:
    """The observable half: what the row carries after a retain."""

    @pytest.mark.asyncio
    async def test_the_aura_keys_reach_the_database(
        self, memory, aura_bank, request_context, api_client, stub_extraction
    ):
        response = await api_client.post(
            f"/v1/default/banks/{aura_bank}/memories",
            json={"items": [{"content": " ".join(FACT_TEXTS), "document_id": "proxmox-incident"}]},
        )
        assert response.status_code == 200, response.text

        facts = await _stored_facts(memory, aura_bank)
        assert facts

        for unit in facts:
            metadata = unit["metadata"]
            for key in AURA_KEYS:
                assert key in metadata, f"{key} missing from the stored row"

    @pytest.mark.asyncio
    async def test_the_stored_metadata_keeps_what_it_carried(
        self, memory, aura_bank, request_context, api_client, stub_extraction
    ):
        response = await api_client.post(
            f"/v1/default/banks/{aura_bank}/memories",
            json={
                "items": [
                    {
                        "content": " ".join(FACT_TEXTS),
                        "document_id": "proxmox-incident",
                        "metadata": {"source": "crm"},
                    }
                ]
            },
        )
        assert response.status_code == 200, response.text

        facts = await _stored_facts(memory, aura_bank)
        assert facts
        for unit in facts:
            assert unit["metadata"]["source"] == "crm"
            assert unit["metadata"]["aura_memory_kind"]

    @pytest.mark.asyncio
    async def test_each_stored_fact_carries_its_own_classification(
        self, memory, aura_bank, request_context, api_client, stub_extraction
    ):
        """The three facts of one content do not share one classification."""
        response = await api_client.post(
            f"/v1/default/banks/{aura_bank}/memories",
            json={"items": [{"content": " ".join(FACT_TEXTS), "document_id": "proxmox-incident"}]},
        )
        assert response.status_code == 200, response.text

        kinds = {unit["metadata"]["aura_memory_kind"] for unit in await _stored_facts(memory, aura_bank)}

        assert "decision" in kinds
        assert "experience" in kinds

    @pytest.mark.asyncio
    async def test_the_episode_link_still_lands(self, memory, aura_bank, request_context, api_client, stub_extraction):
        response = await api_client.post(
            f"/v1/default/banks/{aura_bank}/memories",
            json={"items": [{"content": " ".join(FACT_TEXTS), "document_id": "proxmox-incident"}]},
        )
        assert response.status_code == 200, response.text

        episode = await api_client.post(
            f"/v1/default/banks/{aura_bank}/aura/recall/episodes",
            json={"query": FACT_TEXTS[1]},
        )
        assert episode.status_code == 200, episode.text
        episodes = episode.json()["episodes"]
        assert len(episodes) == 1
        assert episodes[0]["event_count"] == len(FACT_TEXTS)

    @pytest.mark.asyncio
    async def test_the_endpoint_reads_the_provenance_back(
        self, memory, aura_bank, request_context, api_client, stub_extraction
    ):
        """The provenance and the confidence are readable, and so are the decisions."""
        response = await api_client.post(
            f"/v1/default/banks/{aura_bank}/memories",
            json={"items": [{"content": " ".join(FACT_TEXTS), "document_id": "proxmox-incident"}]},
        )
        assert response.status_code == 200, response.text

        episode = await api_client.post(
            f"/v1/default/banks/{aura_bank}/aura/recall/episodes",
            json={"query": FACT_TEXTS[1]},
        )
        assert episode.status_code == 200, episode.text
        body = episode.json()
        episode_body = body["episodes"][0]

        for event in episode_body["events"]:
            assert event["provenance"]["kind"] == "observed"
            assert 0.0 <= event["confidence"] <= 1.0
            assert event["memory_kind"]

        assert episode_body["provenance"]["kinds"] == ["observed"]
        assert episode_body["confidence"] is not None
        # The fact the classifier called a decision is surfaced as one.
        assert [event["text"] for event in episode_body["decisions"]] == [FACT_TEXTS[0]]

    @pytest.mark.asyncio
    async def test_a_bank_is_untouched_by_another_banks_retain(
        self, memory, aura_bank, request_context, api_client, stub_extraction
    ):
        other_bank = f"test-aura-metadata-{uuid.uuid4().hex[:8]}"
        response = await api_client.post(
            f"/v1/default/banks/{aura_bank}/memories",
            json={"items": [{"content": " ".join(FACT_TEXTS), "document_id": "proxmox-incident"}]},
        )
        assert response.status_code == 200, response.text
        before = {unit["id"]: unit["metadata"] for unit in await _stored_facts(memory, aura_bank)}

        response = await api_client.post(
            f"/v1/default/banks/{other_bank}/memories",
            json={"items": [{"content": " ".join(FACT_TEXTS), "document_id": "proxmox-incident-2"}]},
        )
        assert response.status_code == 200, response.text

        after = {unit["id"]: unit["metadata"] for unit in await _stored_facts(memory, aura_bank)}
        assert after == before

    @pytest.mark.asyncio
    async def test_a_failing_enrichment_leaves_nothing_half_written(
        self, memory, aura_bank, request_context, api_client, stub_extraction, monkeypatch
    ):
        """A failure in the enrichment costs the Aura keys, not the retain."""
        from hindsight_api.engine.aura import retain_hook

        def _boom(*_args, **_kwargs):
            raise RuntimeError("enrichment failed")

        monkeypatch.setattr(retain_hook, "enrich_facts_with_aura_metadata", _boom)

        response = await api_client.post(
            f"/v1/default/banks/{aura_bank}/memories",
            json={"items": [{"content": " ".join(FACT_TEXTS), "document_id": "proxmox-incident"}]},
        )
        assert response.status_code == 200, response.text

        facts = await _stored_facts(memory, aura_bank)
        assert facts
        for unit in facts:
            assert not [key for key in AURA_KEYS if key in unit["metadata"]]

    @pytest.mark.asyncio
    async def test_a_store_without_aura_support_writes_the_same_rows(
        self, memory, aura_bank, request_context, api_client, stub_extraction, monkeypatch
    ):
        """A store that does not implement the Aura hook keeps its rows as they were."""
        from hindsight_api.engine.memories import get_memories

        async def _noop(*_args, **_kwargs):
            return None

        # The store's methods are bound to the instance when it is built, so the
        # hook is replaced on the instance the retain will reach.
        monkeypatch.setattr(get_memories(), "enrich_facts_with_aura", _noop)

        response = await api_client.post(
            f"/v1/default/banks/{aura_bank}/memories",
            json={"items": [{"content": " ".join(FACT_TEXTS), "document_id": "proxmox-incident"}]},
        )
        assert response.status_code == 200, response.text

        facts = await _stored_facts(memory, aura_bank)
        assert facts
        for unit in facts:
            assert not [key for key in AURA_KEYS if key in unit["metadata"]]

    @pytest.mark.asyncio
    async def test_the_classic_recall_still_answers(
        self, memory, aura_bank, request_context, api_client, stub_extraction
    ):
        response = await api_client.post(
            f"/v1/default/banks/{aura_bank}/memories",
            json={"items": [{"content": " ".join(FACT_TEXTS), "document_id": "proxmox-incident"}]},
        )
        assert response.status_code == 200, response.text

        recall = await api_client.post(
            f"/v1/default/banks/{aura_bank}/memories/recall",
            json={"query": FACT_TEXTS[1], "types": ["experience"]},
        )
        assert recall.status_code == 200, recall.text
        results = recall.json()["results"]
        assert {result["text"] for result in results} & set(FACT_TEXTS)


class TestPublicSurfaces:
    """The Aura keys are the engine's own: a reader sees the caller's metadata.

    They are stored in the row's metadata column, next to the stamp the caller
    attached, because a memory row has no other column for them. That does not
    make them the memory's metadata: a caller asked what metadata a memory
    carries wants the stamp it sent, and a reader that reported the engine's
    bookkeeping would misreport what it stored.
    """

    @pytest.mark.asyncio
    async def test_the_listing_shows_only_the_callers_metadata(
        self, memory, aura_bank, request_context, api_client, stub_extraction
    ):
        response = await api_client.post(
            f"/v1/default/banks/{aura_bank}/memories",
            json={
                "items": [
                    {
                        "content": " ".join(FACT_TEXTS),
                        "document_id": "proxmox-incident",
                        "metadata": {"source": "crm"},
                    }
                ]
            },
        )
        assert response.status_code == 200, response.text

        listing = await memory.list_memory_units(aura_bank, request_context=request_context)
        facts = _source_facts(listing)
        assert facts
        for unit in facts:
            assert unit["metadata"] == {"source": "crm"}

    @pytest.mark.asyncio
    async def test_the_recall_shows_only_the_callers_metadata(
        self, memory, aura_bank, request_context, api_client, stub_extraction
    ):
        response = await api_client.post(
            f"/v1/default/banks/{aura_bank}/memories",
            json={
                "items": [
                    {
                        "content": " ".join(FACT_TEXTS),
                        "document_id": "proxmox-incident",
                        "metadata": {"source": "crm"},
                    }
                ]
            },
        )
        assert response.status_code == 200, response.text

        recall = await api_client.post(
            f"/v1/default/banks/{aura_bank}/memories/recall",
            json={"query": FACT_TEXTS[1], "types": ["experience"]},
        )
        assert recall.status_code == 200, recall.text
        results = recall.json()["results"]
        assert results
        for result in results:
            assert result["metadata"] == {"source": "crm"}

    @pytest.mark.asyncio
    async def test_a_document_with_no_metadata_shows_none(
        self, memory, aura_bank, request_context, api_client, stub_extraction
    ):
        response = await api_client.post(
            f"/v1/default/banks/{aura_bank}/memories",
            json={"items": [{"content": " ".join(FACT_TEXTS), "document_id": "proxmox-incident"}]},
        )
        assert response.status_code == 200, response.text

        listing = await memory.list_memory_units(aura_bank, request_context=request_context)
        facts = _source_facts(listing)
        assert facts
        for unit in facts:
            assert unit["metadata"] == {}


class TestStoreContract:
    """The store interface the enrichment is reached through."""

    @pytest.mark.asyncio
    async def test_the_default_hook_is_a_noop(self):
        from hindsight_api.engine.memories.base import MemoriesExtension

        result = await MemoriesExtension.enrich_facts_with_aura(object(), conn=None, facts=[])

        assert result is None
