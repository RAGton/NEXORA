"""A whole experience comes back, not just the fact that matched.

Standard recall answers a question with the memories that look like the answer.
That is the right answer to "what do we know about X" and the wrong answer to
"what happened, and how did we fix it" — an incident is a *sequence*, and the
fact that matches the question is usually only its first line.

So the Aura Memory Engine groups experience facts into episodes during retain,
and this story checks that a question about an incident comes back as the
incident: every event, in the order it happened, each one pointing back at the
memory it was read from.

The story drives a real server over HTTP through the published client, so it
holds across any refactor that keeps the API's promises.
"""

from __future__ import annotations

from datetime import datetime

import pytest

from hindsight_system_tests.payloads import consolidation, extracted, fact

pytestmark = pytest.mark.asyncio

CONTENT = (
    "The Proxmox backup job failed with a checksum error. "
    "We inspected the Proxmox logs and found the backup disk was full. "
    "We restarted the Proxmox backup service and the job succeeded."
)

QUERY = "The Proxmox backup job failed with a checksum error."

# The incident, in the order it happened.
EVENTS = [
    ("The Proxmox backup job failed with a checksum error.", "2026-11-01T10:00:00Z"),
    ("We inspected the Proxmox logs and found the backup disk was full.", "2026-11-01T10:15:00Z"),
    ("We restarted the Proxmox backup service and the job succeeded.", "2026-11-01T10:30:00Z"),
]


def _as_utc(value: str) -> datetime:
    """An ISO timestamp as an aware UTC datetime, whatever it spells the zone as."""
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _script_incident(llm) -> None:
    """Tell the stub to extract the incident as three dated experience facts."""
    llm.on_step("extract_facts", contains="Proxmox").returns(
        extracted(
            *[
                fact(
                    text,
                    fact_kind="event",
                    fact_type="assistant",
                    entities=["Proxmox"],
                    occurred_start=when,
                    occurred_end=when,
                )
                for text, when in EVENTS
            ]
        )
    )
    # Retain also triggers consolidation in the worker. This story is not about
    # observations, so the model is told to draw none — but it is told explicitly,
    # because a call nobody scripted is a gap in the test, not a detail.
    llm.on_step("consolidate").returns(consolidation())


async def test_an_incident_comes_back_as_a_whole_episode(client, llm, bank_id, settled):
    _script_incident(llm)

    await client.aretain(bank_id=bank_id, content=CONTENT)
    await settled(bank_id)

    response = await client.arecall_episodes(bank_id=bank_id, query=QUERY)

    # --- the episode -------------------------------------------------------
    assert len(response.episodes) == 1, "the incident should be one episode"
    episode = response.episodes[0]

    assert episode.bank_id == bank_id
    assert episode.event_count == len(EVENTS)

    # --- the sequence ------------------------------------------------------
    # Every event of the incident, oldest first. A standard recall would answer
    # with the one fact that matches the question; the episode answers with the
    # story.
    assert [event.text for event in episode.events] == [text for text, _ in EVENTS]
    # The events are in the order they happened. The exact instants carry the
    # server's own precision, so the order is what is asserted, not the values.
    instants = [_as_utc(event.occurred_start) for event in episode.events]
    assert instants == sorted(instants)
    assert [instant.replace(second=0, microsecond=0) for instant in instants] == [
        _as_utc(when).replace(second=0, microsecond=0) for _, when in EVENTS
    ]

    # --- the reference back to the memory ----------------------------------
    # Each event is a stored fact with the id it can be read back under.
    memories = await client.alist_memories(bank_id=bank_id, type="experience")
    known_ids = {unit.id for unit in memories.items}
    assert known_ids, "the incident's facts should be memories of the bank"
    for event in episode.events:
        assert event.memory_id in known_ids
        assert event.type == "experience"

    # --- the subject -------------------------------------------------------
    assert episode.entities == ["Proxmox"]


async def test_the_classic_recall_still_answers_with_facts(client, llm, bank_id, settled):
    """The new mode is additive: the old one keeps answering the old way."""
    _script_incident(llm)

    await client.aretain(bank_id=bank_id, content=CONTENT)
    await settled(bank_id)

    episodes = await client.arecall_episodes(bank_id=bank_id, query=QUERY)
    facts = await client.arecall(bank_id=bank_id, query=QUERY, types=["experience"])

    assert episodes.episodes
    assert facts.results
    # The classic recall answers with facts — each one a memory of the bank, with
    # no episode attached to it. The episode mode is additive, not a replacement.
    for result in facts.results:
        assert result.id
        assert result.text
        assert not hasattr(result, "episode_id")
    assert {result.text for result in facts.results} >= {text for text, _ in EVENTS}


async def test_an_episode_is_scoped_to_its_bank(client, llm, bank_id, settled):
    """One bank's incident never answers for another bank."""
    _script_incident(llm)

    await client.aretain(bank_id=bank_id, content=CONTENT)
    await settled(bank_id)

    other_bank = f"{bank_id}-other"
    await client.aretain(bank_id=other_bank, content=CONTENT)
    await settled(other_bank)

    here = await client.arecall_episodes(bank_id=bank_id, query=QUERY)
    there = await client.arecall_episodes(bank_id=other_bank, query=QUERY)

    here_ids = {episode.episode_id for episode in here.episodes}
    there_ids = {episode.episode_id for episode in there.episodes}
    assert here_ids
    assert there_ids
    assert not (here_ids & there_ids)


async def test_a_retained_fact_carries_what_aura_worked_out_about_it(client, llm, bank_id, settled):
    """The intake decision is on the memory, and the episode reads it back.

    A memory row's metadata is written from the fact as the row is created, so
    what the Aura engine worked out about a fact has to be on the fact by then.
    A fact that was never enriched would come back with no provenance at all.
    """
    _script_incident(llm)

    await client.aretain(bank_id=bank_id, content=CONTENT, metadata={"source": "crm"})
    await settled(bank_id)

    episode = (await client.arecall_episodes(bank_id=bank_id, query=QUERY)).episodes[0]

    # The episode reads the stored row, so what it reports is what was persisted.
    for event in episode.events:
        assert event.provenance["kind"] == "observed"
        assert 0.0 <= event.confidence <= 1.0
        assert event.memory_kind


async def test_the_aura_keys_stay_out_of_the_callers_metadata(client, llm, bank_id, settled):
    """What the engine worked out about a fact is the engine's own business.

    The Aura keys ride in the same column as the stamp the caller sent — a
    memory row has no other column for them — but they are not the caller's
    metadata. A reader that reported the column as it stands would tell the
    caller its memory carries metadata it never sent.
    """
    _script_incident(llm)

    await client.aretain(bank_id=bank_id, content=CONTENT, metadata={"source": "crm"})
    await settled(bank_id)

    memories = await client.alist_memories(bank_id=bank_id, type="experience")
    assert memories.items, "the incident's facts should be memories of the bank"

    for unit in memories.items:
        # Only what the caller sent.
        assert unit.metadata == {"source": "crm"}
