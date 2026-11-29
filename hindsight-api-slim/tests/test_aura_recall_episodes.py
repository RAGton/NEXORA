"""Tests for Aura Episode Recall (Phase C — Recall Intelligence).

Three layers, each testing what it can test deterministically:

* the pure assembly and scoring of :mod:`hindsight_api.engine.aura.recall.episodes`
  — no database, no embeddings, no LLM;
* the store reads against a real Postgres (``pg0``) — the SQL, the ordering and
  the bank isolation;
* the HTTP surface — the endpoint contract, and that standard recall is untouched.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import pytest

from hindsight_api.engine.aura.models import StoredEpisode
from hindsight_api.engine.aura.recall.episodes import (
    AuraEpisodeRecallResult,
    EpisodeCandidate,
    EpisodeEvent,
    assemble_episode,
    build_candidates,
    build_event,
    completeness_score,
    entity_score,
    fuse_arm_candidates,
    order_events,
    temporal_score,
)
from hindsight_api.engine.memories.base import EpisodeUnit

NOW = datetime(2026, 11, 2, 12, 0, tzinfo=timezone.utc)


def _at(hour: int, minute: int = 0, day: int = 2) -> datetime:
    return datetime(2026, 11, day, hour, minute, tzinfo=timezone.utc)


def _unit(
    unit_id: str,
    text: str,
    *,
    episode_id: str = "ep_1",
    fact_type: str = "experience",
    occurred_start: datetime | None = None,
    metadata: dict | None = None,
) -> EpisodeUnit:
    """A stored memory unit that belongs to an episode."""
    return EpisodeUnit(
        episode_id=episode_id,
        unit_id=unit_id,
        text=text,
        fact_type=fact_type,
        occurred_start=occurred_start,
        occurred_end=occurred_start,
        metadata=metadata if metadata is not None else {},
    )


def _episode(
    episode_id: str = "ep_1",
    *,
    bank_id: str = "bank-1",
    started_at: datetime | None = None,
    ended_at: datetime | None = None,
    goal: str | None = "Fix the backup job",
    summary: str | None = "The backup failed and was fixed",
) -> StoredEpisode:
    """An episode row as it comes back from the database."""
    return StoredEpisode(
        episode_id=episode_id,
        bank_id=bank_id,
        title="Proxmox backup failure",
        summary=summary,
        goal=goal,
        outcome="Backup restored",
        started_at=started_at,
        ended_at=ended_at,
        status="closed",
    )


def _entity_map(unit_ids: list[str], name: str = "Proxmox") -> dict[str, list[dict[str, str]]]:
    """The entity map the store would return for these units."""
    return {unit_id: [{"entity_id": f"ent-{unit_id}", "canonical_name": name}] for unit_id in unit_ids}


class TestChronologicalOrdering:
    """Scenario 4 — the events come back in the order they happened."""

    def test_events_are_ordered_by_time(self):
        events = [
            EpisodeEvent(memory_id="c", text="third", fact_type="experience", occurred_start=_at(12)),
            EpisodeEvent(memory_id="a", text="first", fact_type="experience", occurred_start=_at(10)),
            EpisodeEvent(memory_id="b", text="second", fact_type="experience", occurred_start=_at(11)),
        ]
        assert [event.memory_id for event in order_events(events)] == ["a", "b", "c"]

    def test_undated_events_come_last(self):
        events = [
            EpisodeEvent(memory_id="none", text="undated", fact_type="experience"),
            EpisodeEvent(memory_id="dated", text="dated", fact_type="experience", occurred_start=_at(10)),
        ]
        assert [event.memory_id for event in order_events(events)] == ["dated", "none"]

    def test_occurred_end_is_used_when_there_is_no_start(self):
        events = [
            EpisodeEvent(memory_id="b", text="second", fact_type="experience", occurred_end=_at(11)),
            EpisodeEvent(memory_id="a", text="first", fact_type="experience", occurred_end=_at(10)),
        ]
        assert [event.memory_id for event in order_events(events)] == ["a", "b"]

    def test_ordering_is_stable_for_identical_timestamps(self):
        events = [
            EpisodeEvent(memory_id="b", text="b", fact_type="experience", occurred_start=_at(10)),
            EpisodeEvent(memory_id="a", text="a", fact_type="experience", occurred_start=_at(10)),
        ]
        assert [event.memory_id for event in order_events(events)] == ["a", "b"]


class TestAssembly:
    """Scenarios 3, 5, 6, 7, 8, 13 — what the recovered episode contains."""

    def test_all_events_of_the_episode_are_recovered(self):
        units = [
            _unit("u1", "The backup job failed.", occurred_start=_at(10)),
            _unit("u2", "We checked the logs.", occurred_start=_at(10, 15)),
            _unit("u3", "We restarted the service.", occurred_start=_at(10, 45)),
        ]
        candidate = EpisodeCandidate(episode_id="ep_1", matched_unit_ids=["u2"], arm_score=1.0)
        episode = assemble_episode(
            _episode(started_at=_at(10), ended_at=_at(11)),
            units,
            {},
            candidate,
            max_events=50,
        )
        assert [event.memory_id for event in episode.events] == ["u1", "u2", "u3"]
        assert episode.event_count == 3

    def test_events_carry_a_reference_to_the_memory_they_came_from(self):
        units = [_unit("u1", "The backup job failed.", occurred_start=_at(10))]
        candidate = EpisodeCandidate(episode_id="ep_1", matched_unit_ids=["u1"], arm_score=1.0)
        episode = assemble_episode(_episode(), units, {}, candidate, max_events=50)
        assert episode.events[0].memory_id == "u1"
        assert episode.events[0].text == "The backup job failed."

    def test_incomplete_episode_keeps_its_single_event(self):
        units = [_unit("u1", "The backup job failed.", occurred_start=_at(10))]
        candidate = EpisodeCandidate(episode_id="ep_1", matched_unit_ids=["u1"], arm_score=1.0)
        episode = assemble_episode(_episode(), units, {}, candidate, max_events=50)
        assert episode.event_count == 1
        assert episode.events_truncated is False

    def test_episode_without_entities_is_recovered(self):
        units = [_unit("u1", "Something happened.", occurred_start=_at(10))]
        candidate = EpisodeCandidate(episode_id="ep_1", matched_unit_ids=["u1"], arm_score=1.0)
        episode = assemble_episode(_episode(), units, {}, candidate, max_events=50)
        assert episode.entities == []
        assert episode.event_count == 1

    def test_low_confidence_events_are_kept_and_reported(self):
        units = [
            _unit(
                "u1",
                "Probably the disk filled up.",
                occurred_start=_at(10),
                metadata={"aura_provenance_kind": "inferred", "aura_provenance_confidence": "0.45"},
            )
        ]
        candidate = EpisodeCandidate(episode_id="ep_1", matched_unit_ids=["u1"], arm_score=1.0)
        episode = assemble_episode(_episode(), units, {}, candidate, max_events=50)
        assert episode.event_count == 1
        assert episode.events[0].confidence == 0.45
        assert episode.events[0].provenance["kind"] == "inferred"
        assert episode.confidence == 0.45

    def test_duplicate_units_produce_one_event(self):
        units = [
            _unit("u1", "The backup job failed.", occurred_start=_at(10)),
            _unit("u1", "The backup job failed.", occurred_start=_at(10)),
        ]
        candidate = EpisodeCandidate(episode_id="ep_1", matched_unit_ids=["u1"], arm_score=1.0)
        episode = assemble_episode(_episode(), units, {}, candidate, max_events=50)
        assert len(episode.events) == 1
        assert episode.event_count == 1

    def test_decisions_and_outcomes_are_subsets_of_the_events(self):
        units = [
            _unit(
                "u1",
                "We decided to move the backups to S3.",
                occurred_start=_at(10),
                metadata={"aura_memory_kind": "decision"},
            ),
            _unit(
                "u2",
                "The backup job is running again.",
                occurred_start=_at(10, 30),
                metadata={"aura_memory_kind": "state_change"},
            ),
            _unit("u3", "We looked at the logs.", occurred_start=_at(10, 15)),
        ]
        candidate = EpisodeCandidate(episode_id="ep_1", matched_unit_ids=["u1"], arm_score=1.0)
        episode = assemble_episode(_episode(), units, {}, candidate, max_events=50)
        assert [event.memory_id for event in episode.decisions] == ["u1"]
        assert [event.memory_id for event in episode.outcomes] == ["u2"]
        assert len(episode.events) == 3

    def test_events_carry_their_entities(self):
        units = [_unit("u1", "The backup job failed.", occurred_start=_at(10))]
        candidate = EpisodeCandidate(episode_id="ep_1", matched_unit_ids=["u1"], arm_score=1.0)
        episode = assemble_episode(
            _episode(),
            units,
            _entity_map(["u1"], "Proxmox"),
            candidate,
            max_events=50,
        )
        assert episode.entities == ["Proxmox"]
        assert episode.events[0].entities == ["Proxmox"]


class TestLimits:
    """Scenarios 10 and 11 — how much comes back."""

    def test_max_events_truncates_the_episode(self):
        units = [_unit(f"u{i}", f"event {i}", occurred_start=_at(10, i)) for i in range(6)]
        candidate = EpisodeCandidate(episode_id="ep_1", matched_unit_ids=["u1"], arm_score=1.0)
        episode = assemble_episode(_episode(), units, {}, candidate, max_events=2)
        assert episode.event_count == 2
        assert episode.events_truncated is True
        assert [event.memory_id for event in episode.events] == ["u0", "u1"]

    def test_no_truncation_flag_when_everything_fit(self):
        units = [_unit("u1", "event", occurred_start=_at(10))]
        candidate = EpisodeCandidate(episode_id="ep_1", matched_unit_ids=["u1"], arm_score=1.0)
        episode = assemble_episode(_episode(), units, {}, candidate, max_events=50)
        assert episode.events_truncated is False


class TestCandidateScoring:
    """Scenarios 1, 2, 12 — how the episodes are found and ranked."""

    def _candidates(self, arm_scores: dict[str, float], unit_to_episode: dict[str, str]):
        episodes = {"ep_1": _episode(started_at=_at(10), ended_at=_at(11))}
        units_by_episode = {"ep_1": [_unit("u1", "The backup failed.", occurred_start=_at(10))]}
        return build_candidates(
            unit_to_episode=unit_to_episode,
            arm_scores=arm_scores,
            episodes=episodes,
            units_by_episode=units_by_episode,
            entity_map=_entity_map(["u1"]),
            query="Proxmox backup failure",
            now=NOW,
        )

    def test_semantic_arm_surfaces_an_episode(self):
        candidates = self._candidates({"u1": 0.5}, {"u1": "ep_1"})
        assert [candidate.episode_id for candidate in candidates] == ["ep_1"]
        assert candidates[0].arm_score == 1.0

    def test_keyword_arm_surfaces_an_episode(self):
        candidates = self._candidates({"u1": 0.01}, {"u1": "ep_1"})
        assert [candidate.episode_id for candidate in candidates] == ["ep_1"]

    def test_a_unit_without_an_episode_is_not_a_candidate(self):
        candidates = self._candidates({"u1": 0.5}, {"u1": "ep_other"})
        assert candidates == []

    def test_an_episode_row_that_is_gone_is_not_a_candidate(self):
        candidates = build_candidates(
            unit_to_episode={"u1": "ep_missing"},
            arm_scores={"u1": 0.5},
            episodes={},
            units_by_episode={},
            entity_map={},
            query="backup",
            now=NOW,
        )
        assert candidates == []

    def test_no_match_yields_no_candidates(self):
        candidates = self._candidates({}, {})
        assert candidates == []

    def test_the_episode_matching_more_facts_ranks_higher(self):
        episodes = {
            "ep_1": _episode("ep_1", started_at=_at(10), ended_at=_at(11)),
            "ep_2": _episode("ep_2", started_at=_at(10), ended_at=_at(11)),
        }
        units_by_episode = {
            "ep_1": [_unit("u1", "one", occurred_start=_at(10)), _unit("u2", "two", occurred_start=_at(10, 5))],
            "ep_2": [_unit("u3", "three", occurred_start=_at(10))],
        }
        candidates = build_candidates(
            unit_to_episode={"u1": "ep_1", "u2": "ep_1", "u3": "ep_2"},
            arm_scores={"u1": 0.5, "u2": 0.4, "u3": 0.5},
            episodes=episodes,
            units_by_episode=units_by_episode,
            entity_map={},
            query="backup",
            now=NOW,
        )
        assert candidates[0].episode_id == "ep_1"
        assert candidates[0].arm_score > candidates[1].arm_score


class TestFusion:
    """The arms are fused with the same RRF standard recall uses."""

    def test_a_unit_in_two_arms_scores_higher_than_one_in_a_single_arm(self):
        from hindsight_api.engine.search.types import RetrievalResult

        shared = RetrievalResult(id="u1", text="backup failed", fact_type="experience")
        only = RetrievalResult(id="u2", text="cluster upgraded", fact_type="experience")
        scores = fuse_arm_candidates([[shared], [shared, only]])
        assert scores["u1"] > scores["u2"]

    def test_no_arms_means_no_scores(self):
        assert fuse_arm_candidates([[], []]) == {}


class TestEntityAndTemporalScores:
    def test_entity_score_counts_the_entities_the_query_names(self):
        assert entity_score("Proxmox backup failure", ["Proxmox"]) == 1.0
        assert entity_score("Proxmox backup failure", ["Proxmox", "Kubernetes"]) == 0.5

    def test_entity_score_is_zero_without_entities(self):
        assert entity_score("Proxmox backup failure", []) == 0.0

    def test_entity_score_ignores_query_stopwords(self):
        assert entity_score("what was the problem with the server", ["server"]) == 1.0

    def test_temporal_score_is_full_inside_the_window(self):
        episode = _episode(started_at=_at(10), ended_at=_at(11))
        assert temporal_score(episode, now=NOW, temporal_constraint=(_at(9), _at(12))) == 1.0

    def test_temporal_score_decays_outside_the_window(self):
        episode = _episode(started_at=_at(10, day=1), ended_at=_at(11, day=1))
        score = temporal_score(episode, now=NOW, temporal_constraint=(_at(10, day=2), _at(12, day=2)))
        assert 0.0 <= score < 1.0

    def test_temporal_score_falls_back_to_recency(self):
        recent = _episode(started_at=NOW - timedelta(hours=1), ended_at=NOW - timedelta(hours=1))
        old = _episode(started_at=NOW - timedelta(days=400), ended_at=NOW - timedelta(days=400))
        assert temporal_score(recent, now=NOW) > temporal_score(old, now=NOW)

    def test_completeness_grows_with_the_number_of_events(self):
        assert completeness_score(0) == 0.0
        assert completeness_score(2) < completeness_score(5)
        assert completeness_score(50) == 1.0


class TestEventMetadata:
    def test_provenance_is_read_from_the_fact_metadata(self):
        unit = _unit(
            "u1",
            "The backup failed.",
            occurred_start=_at(10),
            metadata={
                "aura_provenance_kind": "observed",
                "aura_provenance_confidence": "0.8",
                "aura_source_document_id": "doc-1",
            },
        )
        event = build_event(unit)
        assert event.provenance["kind"] == "observed"
        assert event.provenance["confidence"] == 0.8
        assert event.provenance["source_document_id"] == "doc-1"

    def test_a_fact_without_provenance_reports_none(self):
        event = build_event(_unit("u1", "text", occurred_start=_at(10)))
        assert event.provenance == {}
        assert event.confidence is None


class TestEpisodeRecallResult:
    def test_an_empty_result_is_empty(self):
        result = AuraEpisodeRecallResult(bank_id="bank-1", query="q")
        assert result.episodes == []
        assert result.candidate_count == 0
        assert result.total_events == 0


# ---------------------------------------------------------------------------
# Store reads (Postgres via pg0)
# ---------------------------------------------------------------------------


class TestEpisodeStoreReads:
    """The SQL behind episode recall, against a real database."""

    async def _seed(self, conn, bank_id: str, episode_id: str, unit_ids: list[str], texts: list[str]):
        await conn.execute("INSERT INTO banks (bank_id) VALUES ($1)", bank_id)
        await conn.execute(
            """
            INSERT INTO episodes (episode_id, bank_id, title, summary, goal, outcome,
                                  started_at, ended_at, status, metadata)
            VALUES ($1, $2, 'Proxmox backup failure', 'summary', 'Fix the backup', 'Restored',
                    $3, $4, 'closed', '{}')
            """,
            episode_id,
            bank_id,
            _at(10),
            _at(11),
        )
        from hindsight_api.engine.retain.types import embedding_to_pgvector, pack_embedding

        for unit_id, text in zip(unit_ids, texts, strict=True):
            await conn.execute(
                """
                INSERT INTO memory_units (id, bank_id, text, fact_type, embedding, metadata, episode_id)
                VALUES ($1, $2, $3, 'experience', $4, $5, $6)
                """,
                unit_id,
                bank_id,
                text,
                embedding_to_pgvector(pack_embedding([0.0] * 384)),
                '{"aura_provenance_kind": "observed", "aura_provenance_confidence": "0.8"}',
                episode_id,
            )

    async def test_reads_the_episode_row(self, pg0_db_url):
        import asyncpg

        from hindsight_api.engine.aura.store import fetch_episodes

        conn = await asyncpg.connect(pg0_db_url)
        bank_id = f"bank-aura-{uuid.uuid4().hex[:8]}"
        episode_id = "ep_store_read"
        try:
            await self._seed(conn, bank_id, episode_id, [str(uuid.uuid4())], ["The backup failed."])
            db_conn = _db_conn(conn)
            episodes = await fetch_episodes(db_conn, bank_id, [episode_id])
            assert len(episodes) == 1
            assert episodes[0].title == "Proxmox backup failure"
            assert episodes[0].goal == "Fix the backup"
            assert episodes[0].status == "closed"
        finally:
            await _cleanup(conn, bank_id)
            await conn.close()

    async def test_does_not_read_another_banks_episode(self, pg0_db_url):
        import asyncpg

        from hindsight_api.engine.aura.store import fetch_episodes

        conn = await asyncpg.connect(pg0_db_url)
        bank_a = f"bank-aura-{uuid.uuid4().hex[:8]}"
        bank_b = f"bank-aura-{uuid.uuid4().hex[:8]}"
        episode_id = "ep_bank_scoped"
        try:
            await self._seed(conn, bank_a, episode_id, [str(uuid.uuid4())], ["The backup failed."])
            db_conn = _db_conn(conn)
            assert await fetch_episodes(db_conn, bank_b, [episode_id]) == []
            assert len(await fetch_episodes(db_conn, bank_a, [episode_id])) == 1
        finally:
            await _cleanup(conn, bank_a)
            await _cleanup(conn, bank_b)
            await conn.close()

    async def test_reads_every_event_of_an_episode_in_time_order(self, pg0_db_url):
        import asyncpg

        from hindsight_api.engine.memories.pg import episodes as pg_episodes
        from hindsight_api.engine.schema import fq_store_table

        conn = await asyncpg.connect(pg0_db_url)
        bank_id = f"bank-aura-{uuid.uuid4().hex[:8]}"
        episode_id = "ep_events"
        unit_ids = [str(uuid.uuid4()) for _ in range(3)]
        try:
            await self._seed(conn, bank_id, episode_id, unit_ids, ["first", "second", "third"])
            # Give the units distinct instants so the ordering is observable.
            for index, unit_id in enumerate(unit_ids):
                await conn.execute(
                    "UPDATE memory_units SET occurred_start = $2 WHERE id = $1",
                    unit_id,
                    _at(10, index * 10),
                )
            units = await pg_episodes.get_episode_units(
                conn=_db_conn(conn),
                fq_table=fq_store_table,
                bank_id=bank_id,
                episode_ids=[episode_id],
            )
            assert [unit.text for unit in units] == ["first", "second", "third"]
        finally:
            await _cleanup(conn, bank_id)
            await conn.close()

    async def test_does_not_read_another_banks_units(self, pg0_db_url):
        import asyncpg

        from hindsight_api.engine.memories.pg import episodes as pg_episodes
        from hindsight_api.engine.schema import fq_store_table

        conn = await asyncpg.connect(pg0_db_url)
        bank_a = f"bank-aura-{uuid.uuid4().hex[:8]}"
        bank_b = f"bank-aura-{uuid.uuid4().hex[:8]}"
        episode_id = "ep_units_scoped"
        try:
            await self._seed(conn, bank_a, episode_id, [str(uuid.uuid4())], ["only here"])
            units = await pg_episodes.get_episode_units(
                conn=_db_conn(conn),
                fq_table=fq_store_table,
                bank_id=bank_b,
                episode_ids=[episode_id],
            )
            assert units == []
        finally:
            await _cleanup(conn, bank_a)
            await _cleanup(conn, bank_b)
            await conn.close()

    async def test_maps_only_the_units_that_belong_to_an_episode(self, pg0_db_url):
        import asyncpg

        from hindsight_api.engine.memories.pg import episodes as pg_episodes
        from hindsight_api.engine.schema import fq_store_table

        conn = await asyncpg.connect(pg0_db_url)
        bank_id = f"bank-aura-{uuid.uuid4().hex[:8]}"
        episode_id = "ep_mapping"
        linked = str(uuid.uuid4())
        unlinked = str(uuid.uuid4())
        try:
            await self._seed(conn, bank_id, episode_id, [linked], ["linked"])
            from hindsight_api.engine.retain.types import embedding_to_pgvector, pack_embedding

            await conn.execute(
                """
                INSERT INTO memory_units (id, bank_id, text, fact_type, embedding, metadata)
                VALUES ($1, $2, 'unlinked', 'experience', $3, '{}')
                """,
                unlinked,
                bank_id,
                embedding_to_pgvector(pack_embedding([0.0] * 384)),
            )
            mapping = await pg_episodes.get_episode_ids_for_units(
                conn=_db_conn(conn),
                fq_table=fq_store_table,
                bank_id=bank_id,
                unit_ids=[linked, unlinked],
            )
            assert mapping == {linked: episode_id}
        finally:
            await _cleanup(conn, bank_id)
            await conn.close()


def _db_conn(conn):
    """Wrap a raw asyncpg connection in the store's connection type."""
    from hindsight_api.engine.db.postgresql import PostgresConnection

    return PostgresConnection(conn)


async def _cleanup(conn, bank_id: str) -> None:
    """Remove everything a test wrote for one bank."""
    await conn.execute("DELETE FROM memory_units WHERE bank_id = $1", bank_id)
    await conn.execute("DELETE FROM episodes WHERE bank_id = $1", bank_id)
    await conn.execute("DELETE FROM banks WHERE bank_id = $1", bank_id)
