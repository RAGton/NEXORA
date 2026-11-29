"""Focused tests for Aura episode grouping and idempotence."""

from __future__ import annotations

import uuid

import pytest

from hindsight_api.engine.aura.episodes import (
    DEFAULT_EPISODE_TIME_WINDOW_SECONDS,
    close_episode,
    group_facts_into_episodes,
)
from hindsight_api.engine.aura.models import AuraEpisode
from hindsight_api.engine.aura.retain_hook import apply_aura_retain_enrichment
from hindsight_api.engine.retain.types import (
    EntityRef,
    ProcessedFact,
    embedding_to_pgvector,
    pack_embedding,
)


def _fact(
    text: str,
    *,
    fact_type: str = "experience",
    entities: list[str] | None = None,
    occurred_start: str | None = None,
) -> ProcessedFact:
    """Build a minimal ProcessedFact for episode tests."""
    from datetime import datetime, timezone

    occurred = datetime.fromisoformat(occurred_start) if occurred_start else None
    return ProcessedFact(
        fact_text=text,
        fact_type=fact_type,
        embedding=pack_embedding([]),
        occurred_start=occurred,
        occurred_end=occurred,
        mentioned_at=None,
        context="",
        metadata={},
        entities=[EntityRef(name=e) for e in (entities or [])],
    )


class TestEpisodeIdempotence:
    def test_same_facts_produce_same_episode_id(self):
        facts = [
            _fact("Proxmox node is running.", entities=["Proxmox"], occurred_start="2026-11-01T10:00:00+00:00"),
            _fact("VM backup failed on Proxmox.", entities=["Proxmox"], occurred_start="2026-11-01T10:05:00+00:00"),
        ]
        first = group_facts_into_episodes(facts, "bank-1")
        second = group_facts_into_episodes(facts, "bank-1")
        assert len(first) == 1
        assert len(second) == 1
        assert first[0].episode_id == second[0].episode_id

    def test_reordered_facts_produce_same_episode_id(self):
        facts = [
            _fact("VM backup failed on Proxmox.", entities=["Proxmox"], occurred_start="2026-11-01T10:05:00+00:00"),
            _fact("Proxmox node is running.", entities=["Proxmox"], occurred_start="2026-11-01T10:00:00+00:00"),
        ]
        episodes = group_facts_into_episodes(facts, "bank-1")
        reordered = group_facts_into_episodes(list(reversed(facts)), "bank-1")
        assert episodes[0].episode_id == reordered[0].episode_id


class TestEpisodeBankIsolation:
    def test_same_facts_in_different_banks_get_different_episode_ids(self):
        facts = [
            _fact("Proxmox node is running.", entities=["Proxmox"], occurred_start="2026-11-01T10:00:00+00:00"),
            _fact("VM backup failed on Proxmox.", entities=["Proxmox"], occurred_start="2026-11-01T10:05:00+00:00"),
        ]
        bank_a = group_facts_into_episodes(facts, "bank-a")
        bank_b = group_facts_into_episodes(facts, "bank-b")
        assert bank_a[0].episode_id != bank_b[0].episode_id
        assert bank_a[0].bank_id == "bank-a"
        assert bank_b[0].bank_id == "bank-b"


class TestEpisodeProvenance:
    def test_episode_preserves_entities_and_temporal_bounds(self):
        facts = [
            _fact("Proxmox node is running.", entities=["Proxmox"], occurred_start="2026-11-01T10:00:00+00:00"),
            _fact(
                "VM backup failed on Proxmox.",
                entities=["Proxmox", "VM backup"],
                occurred_start="2026-11-01T10:05:00+00:00",
            ),
        ]
        episodes = group_facts_into_episodes(facts, "bank-1")
        ep = episodes[0]
        assert ep.started_at.isoformat() == "2026-11-01T10:00:00+00:00"
        assert ep.ended_at.isoformat() == "2026-11-01T10:05:00+00:00"
        entity_names = set()
        for ref in ep.memory_unit_refs:
            entity_names.update(ref.entities)
        assert entity_names == {"Proxmox", "VM backup"}

    def test_episode_refs_retain_original_text(self):
        facts = [
            _fact("Restarted pveproxy.", entities=["Proxmox"], occurred_start="2026-11-01T10:10:00+00:00"),
        ]
        episodes = group_facts_into_episodes(facts, "bank-1")
        assert episodes[0].memory_unit_refs[0].text == "Restarted pveproxy."


class TestIndependentEvents:
    def test_different_entities_and_times_stay_separate(self):
        facts = [
            _fact("Proxmox node is running.", entities=["Proxmox"], occurred_start="2026-11-01T10:00:00+00:00"),
            _fact("Kubernetes cluster upgraded.", entities=["Kubernetes"], occurred_start="2026-11-05T14:00:00+00:00"),
        ]
        episodes = group_facts_into_episodes(facts, "bank-1")
        assert len(episodes) == 2

    def test_shared_entities_far_apart_split(self):
        facts = [
            _fact("Proxmox node is running.", entities=["Proxmox"], occurred_start="2026-11-01T10:00:00+00:00"),
            _fact("Proxmox backup failed.", entities=["Proxmox"], occurred_start="2026-11-05T10:00:00+00:00"),
        ]
        episodes = group_facts_into_episodes(facts, "bank-1")
        assert len(episodes) == 2


class TestEpisodeLifecycle:
    def test_close_episode_records_outcome(self):
        ep = AuraEpisode(
            episode_id="ep_test",
            bank_id="bank-1",
            title="Test episode",
            memory_unit_refs=[],
        )
        close_episode(ep, outcome="Resolved by restart")
        assert ep.status == "closed"
        assert ep.outcome == "Resolved by restart"


class FakeDatabaseConnection:
    """Minimal in-memory stand-in for Aura hook tests."""

    backend_type = "postgresql"

    def __init__(self) -> None:
        self.executed: list[tuple[str, tuple]] = []

    async def execute(self, query: str, *args) -> str:
        self.executed.append((query, args))
        return "INSERT 0 1"


class TestAuraRetainHook:
    async def test_hook_returns_unit_to_episode_mapping(self):
        facts = [
            _fact("Proxmox node is running.", entities=["Proxmox"], occurred_start="2026-11-01T10:00:00+00:00"),
            _fact("VM backup failed on Proxmox.", entities=["Proxmox"], occurred_start="2026-11-01T10:05:00+00:00"),
        ]
        unit_ids = ["unit-1", "unit-2"]
        conn = FakeDatabaseConnection()
        mapping = await apply_aura_retain_enrichment(conn, "bank-1", facts, unit_ids)
        assert mapping == {"unit-1": mapping["unit-1"], "unit-2": mapping["unit-2"]}
        assert mapping["unit-1"] == mapping["unit-2"]
        assert len(conn.executed) == 1

    async def test_hook_skips_non_postgresql_backend(self):
        facts = [_fact("Proxmox node is running.", entities=["Proxmox"])]
        conn = FakeDatabaseConnection()
        conn.backend_type = "oracle"
        mapping = await apply_aura_retain_enrichment(conn, "bank-1", facts, ["unit-1"])
        assert mapping == {}
        assert conn.executed == []


class TestEpisodePersistence:
    @pytest.mark.asyncio
    async def test_update_memory_unit_episode_ids(self, pg0_db_url):
        """Postgres store writes episode_id to memory_units."""
        import asyncpg

        from hindsight_api.engine.db.postgresql import PostgresConnection
        from hindsight_api.engine.memories.pg.writes import update_memory_unit_episode_ids
        from hindsight_api.engine.schema import fq_store_table

        conn = await asyncpg.connect(pg0_db_url)
        try:
            bank_id = f"bank-aura-{uuid.uuid4().hex[:8]}"
            unit_id = str(uuid.uuid4())
            await conn.execute("INSERT INTO banks (bank_id) VALUES ($1)", bank_id)
            await conn.execute(
                "INSERT INTO episodes (episode_id, bank_id, status, metadata) VALUES ($1, $2, 'open', '{}')",
                "ep_persistence_test",
                bank_id,
            )
            await conn.execute(
                """
                INSERT INTO memory_units (
                    id, bank_id, text, fact_type, embedding, metadata
                ) VALUES ($1, $2, $3, $4, $5, $6)
                """,
                unit_id,
                bank_id,
                "Proxmox node is running.",
                "experience",
                embedding_to_pgvector(pack_embedding([0.0] * 384)),
                "{}",
            )

            db_conn = PostgresConnection(conn)
            await update_memory_unit_episode_ids(
                conn=db_conn,
                fq_table=fq_store_table,
                bank_id=bank_id,
                unit_id_to_episode_id={unit_id: "ep_persistence_test"},
            )

            row = await conn.fetchrow("SELECT episode_id FROM memory_units WHERE id = $1", unit_id)
            assert row["episode_id"] == "ep_persistence_test"
        finally:
            await conn.execute("DELETE FROM memory_units WHERE bank_id = $1", bank_id)
            await conn.execute("DELETE FROM episodes WHERE bank_id = $1", bank_id)
            await conn.execute("DELETE FROM banks WHERE bank_id = $1", bank_id)
            await conn.close()
