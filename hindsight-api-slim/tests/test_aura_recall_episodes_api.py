"""End-to-end tests for Aura Episode Recall: retain, then recall the episode.

These drive the real pipeline — the Aura retain hook groups the retained facts
into an episode and links the memory units to it, and the endpoint reads that
episode back as a sequence. Only the fact extraction is stubbed, because that is
the one step that needs an LLM; everything after it is the product.

The stubbed facts share an entity and sit close in time, which is what makes
them one episode.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

import pytest

from hindsight_api.engine.response_models import TokenUsage
from hindsight_api.engine.retain import fact_extraction
from hindsight_api.engine.retain.types import ChunkMetadata, ExtractedFact, ExtractionResult

# The facts the stubbed extraction returns. Ordered in time, and sharing the
# "Proxmox" entity, so the Aura grouping puts them in one episode.
FACT_TEXTS = [
    "The Proxmox backup job failed with a checksum error.",
    "We inspected the Proxmox logs and found the backup disk was full.",
    "We restarted the Proxmox backup service and the job succeeded.",
]

# The query used by the tests: it repeats the first fact, so the semantic arm
# matches it exactly and the test does not depend on a model's judgement.
QUERY = "The Proxmox backup job failed with a checksum error."


async def _stub_extraction(contents, *_args, **_kwargs):
    """A fixed extraction: three experience facts that share an entity.

    A content that starts with ``WORLD`` yields a single world fact instead —
    a world fact is not part of an episode, which is how the tests build a bank
    that holds memories but no episode.
    """
    base = datetime(2026, 11, 1, 10, 0, tzinfo=timezone.utc)
    content = contents[0].content
    if content.startswith("WORLD"):
        facts = [
            ExtractedFact(
                fact_text="PostgreSQL 16 is the database version.",
                fact_type="world",
                chunk_index=0,
            )
        ]
    else:
        facts = [
            ExtractedFact(
                fact_text=text,
                fact_type="experience",
                entities=["Proxmox"],
                occurred_start=base.replace(minute=index * 15),
                occurred_end=base.replace(minute=index * 15),
                chunk_index=0,
            )
            for index, text in enumerate(FACT_TEXTS)
        ]
    chunks = [ChunkMetadata(chunk_text=content, fact_count=len(facts), content_index=0, chunk_index=0)]
    return ExtractionResult(facts, chunks, TokenUsage())


@pytest.fixture
def aura_bank(memory, request_context, monkeypatch):
    """A bank holding one episode of three experience facts."""
    monkeypatch.setattr(fact_extraction, "extract_facts_from_contents", _stub_extraction)

    bank_id = f"test-aura-episodes-{uuid.uuid4().hex[:8]}"
    yield bank_id

    import asyncio

    asyncio.get_event_loop().run_until_complete(memory.delete_bank(bank_id, request_context=request_context))


async def _retain(memory, bank_id, request_context, document_id: str = "proxmox-incident") -> None:
    """Retain the incident into a bank, so the Aura hook groups it into an episode."""
    await memory.retain_async(
        bank_id=bank_id,
        content="The Proxmox backup job failed with a checksum error. "
        "We inspected the Proxmox logs and found the backup disk was full. "
        "We restarted the Proxmox backup service and the job succeeded.",
        document_id=document_id,
        request_context=request_context,
    )


async def _unit_episode_ids(memory, bank_id, request_context) -> dict[str, str]:
    """The episode each of a bank's memories belongs to, read through the store."""
    from hindsight_api.engine.memories import get_memories
    from hindsight_api.engine.schema import fq_table

    units = await memory.list_memory_units(bank_id, request_context=request_context)
    unit_ids = [unit["id"] for unit in units["items"]]
    backend = await memory._get_backend()
    from hindsight_api.engine.db_utils import acquire_with_retry

    async with acquire_with_retry(backend) as conn:
        return await get_memories().get_episode_ids_for_units(
            conn=conn, fq_table=fq_table, bank_id=bank_id, unit_ids=unit_ids
        )


@pytest.mark.asyncio
async def test_retained_experience_facts_become_one_episode(memory, aura_bank, request_context):
    """The retain hook links the facts of one episode to that episode."""
    await _retain(memory, aura_bank, request_context)

    units = await memory.list_memory_units(aura_bank, request_context=request_context)
    experience_ids = [unit["id"] for unit in units["items"] if unit.get("fact_type") == "experience"]
    assert len(experience_ids) == len(FACT_TEXTS)

    mapping = await _unit_episode_ids(memory, aura_bank, request_context)
    linked = {unit_id: mapping.get(unit_id) for unit_id in experience_ids}
    assert all(episode_id is not None for episode_id in linked.values())
    # One episode: the facts that shared an entity and occurred close in time.
    assert len(set(linked.values())) == 1


@pytest.mark.asyncio
async def test_endpoint_returns_the_episode_with_its_events(memory, aura_bank, request_context, api_client):
    """The endpoint answers with the episode, not with the single matching fact."""
    await _retain(memory, aura_bank, request_context)

    response = await api_client.post(
        f"/v1/default/banks/{aura_bank}/aura/recall/episodes",
        json={"query": QUERY},
    )
    assert response.status_code == 200, response.text
    body = response.json()

    assert body["bank_id"] == aura_bank
    assert body["total_events"] == len(FACT_TEXTS)
    assert len(body["episodes"]) == 1

    episode = body["episodes"][0]
    assert episode["event_count"] == len(FACT_TEXTS)
    assert [event["text"] for event in episode["events"]] == FACT_TEXTS
    assert episode["entities"] == ["Proxmox"]
    assert episode["retrieval_score"] > 0

    # Every event points back at a real memory of this bank.
    units = await memory.list_memory_units(aura_bank, request_context=request_context)
    known_ids = {unit["id"] for unit in units["items"]}
    for event in episode["events"]:
        assert event["memory_id"] in known_ids


@pytest.mark.asyncio
async def test_events_are_returned_in_chronological_order(memory, aura_bank, request_context, api_client):
    await _retain(memory, aura_bank, request_context)

    response = await api_client.post(
        f"/v1/default/banks/{aura_bank}/aura/recall/episodes",
        json={"query": QUERY},
    )
    events = response.json()["episodes"][0]["events"]
    timestamps = [event["occurred_start"] for event in events]
    assert timestamps == sorted(timestamps)


@pytest.mark.asyncio
async def test_standard_recall_is_untouched(memory, aura_bank, request_context, api_client):
    """The classic recall still answers exactly as before."""
    await _retain(memory, aura_bank, request_context)

    episode_response = await api_client.post(
        f"/v1/default/banks/{aura_bank}/aura/recall/episodes",
        json={"query": QUERY},
    )
    assert episode_response.status_code == 200

    recall_response = await api_client.post(
        f"/v1/default/banks/{aura_bank}/memories/recall",
        json={"query": QUERY, "types": ["experience"]},
    )
    assert recall_response.status_code == 200, recall_response.text
    results = recall_response.json()["results"]
    assert results
    # The classic recall answers with facts, not with episodes.
    assert all("episode_id" not in result for result in results)
    assert {result["text"] for result in results} & set(FACT_TEXTS)


@pytest.mark.asyncio
async def test_episode_recall_is_bank_scoped(memory, aura_bank, request_context, api_client):
    """One bank's episode never shows up in another bank's answer."""
    await _retain(memory, aura_bank, request_context)

    first = await api_client.post(
        f"/v1/default/banks/{aura_bank}/aura/recall/episodes",
        json={"query": QUERY},
    )
    first_episode_id = first.json()["episodes"][0]["episode_id"]

    other_bank = f"test-aura-episodes-{uuid.uuid4().hex[:8]}"
    try:
        # The same incident, retained into another bank: that bank gets its own episode.
        await _retain(memory, other_bank, request_context, document_id="proxmox-incident-2")

        response = await api_client.post(
            f"/v1/default/banks/{other_bank}/aura/recall/episodes",
            json={"query": QUERY},
        )
        assert response.status_code == 200, response.text
        episode_ids = [episode["episode_id"] for episode in response.json()["episodes"]]
        assert first_episode_id not in episode_ids
        # The episode id is derived from the bank, so the two banks' episodes differ.
        assert episode_ids and episode_ids[0] != first_episode_id
    finally:
        await memory.delete_bank(other_bank, request_context=request_context)


@pytest.mark.asyncio
async def test_limit_caps_the_number_of_episodes(memory, aura_bank, request_context, api_client):
    await _retain(memory, aura_bank, request_context)

    response = await api_client.post(
        f"/v1/default/banks/{aura_bank}/aura/recall/episodes",
        json={"query": QUERY, "limit": 1},
    )
    body = response.json()
    assert len(body["episodes"]) <= 1


@pytest.mark.asyncio
async def test_max_events_caps_the_events_of_an_episode(memory, aura_bank, request_context, api_client):
    await _retain(memory, aura_bank, request_context)

    response = await api_client.post(
        f"/v1/default/banks/{aura_bank}/aura/recall/episodes",
        json={"query": QUERY, "max_events_per_episode": 2},
    )
    episode = response.json()["episodes"][0]
    assert episode["event_count"] == 2
    assert episode["events_truncated"] is True


@pytest.mark.asyncio
async def test_a_bank_without_episodes_returns_no_episodes(memory, request_context, api_client):
    """Memories that are not part of an episode produce no episode to return."""
    bank_id = f"test-aura-episodes-{uuid.uuid4().hex[:8]}"
    try:
        await memory.retain_async(
            bank_id=bank_id,
            content="WORLD PostgreSQL 16 is the database version.",
            document_id="world-fact",
            request_context=request_context,
        )

        response = await api_client.post(
            f"/v1/default/banks/{bank_id}/aura/recall/episodes",
            json={"query": QUERY},
        )
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["episodes"] == []
        assert body["total_events"] == 0
    finally:
        await memory.delete_bank(bank_id, request_context=request_context)


@pytest.mark.asyncio
async def test_an_empty_query_is_rejected(memory, aura_bank, api_client):
    response = await api_client.post(
        f"/v1/default/banks/{aura_bank}/aura/recall/episodes",
        json={"query": "   "},
    )
    assert response.status_code == 422


@pytest.mark.asyncio
async def test_the_trace_reports_the_candidates_and_the_selection(memory, aura_bank, request_context, api_client):
    await _retain(memory, aura_bank, request_context)

    response = await api_client.post(
        f"/v1/default/banks/{aura_bank}/aura/recall/episodes",
        json={"query": QUERY, "trace": True},
    )
    trace = response.json()["trace"]
    assert trace is not None
    assert trace["aura"]["mode"] == "episodes"
    assert trace["aura"]["candidate_episodes"] >= 1
    assert trace["aura"]["selected_episodes"] >= 1
    assert trace["aura"]["retrieved_events"] >= 1
    assert trace["aura"]["arms"]
    assert trace["summary"]["total_duration_seconds"] >= 0
