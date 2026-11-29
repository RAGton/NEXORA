"""Tests for Aura working memory and promotion rules."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta, timezone

import pytest

from hindsight_api.engine.aura.classifier import classify_intake
from hindsight_api.engine.aura.promotion import decide_persistence, should_include_in_episodes
from hindsight_api.engine.aura.provenance import Provenance, enrich_provenance
from hindsight_api.engine.aura.working_memory import (
    expire_working_memory,
    get_working_memory,
    promote_working_memory,
    save_working_memory,
)
from hindsight_api.engine.db.postgresql import PostgresConnection
from hindsight_api.engine.retain.types import ProcessedFact, pack_embedding


def _fact(text: str, *, fact_type: str = "experience") -> ProcessedFact:
    return ProcessedFact(
        fact_text=text,
        fact_type=fact_type,
        embedding=pack_embedding([]),
        occurred_start=None,
        occurred_end=None,
        mentioned_at=None,
        context="",
        metadata={},
    )


class TestPromotionRules:
    def test_disposable_is_dropped(self):
        classification = classify_intake("   ")
        provenance = Provenance(kind="extracted", confidence=0.7)
        result = decide_persistence(classification, provenance)
        assert result.decision == "drop"

    def test_technical_knowledge_persists(self):
        classification = classify_intake("API timeout is 30s.", fact_type="world")
        fact = _fact("API timeout is 30s.", fact_type="world")
        provenance = enrich_provenance(fact)
        result = decide_persistence(classification, provenance)
        assert result.decision == "persist"

    def test_transient_starts_in_working_memory(self):
        classification = classify_intake("Current temp state changed to on")
        fact = _fact("Current temp state changed to on")
        provenance = enrich_provenance(fact)
        result = decide_persistence(classification, provenance)
        assert result.decision == "working_memory"

    def test_repeated_transient_gets_promoted(self):
        classification = classify_intake("Current temp state changed to on")
        fact = _fact("Current temp state changed to on")
        provenance = enrich_provenance(fact)
        result = decide_persistence(classification, provenance, repeat_count=2)
        assert result.decision == "persist"
        assert should_include_in_episodes(result.decision)

    def test_high_confidence_transient_gets_promoted(self):
        classification = classify_intake("Current temp state changed to on")
        provenance = Provenance(kind="observed", confidence=0.95)
        result = decide_persistence(classification, provenance)
        assert result.decision == "persist"

    def test_working_memory_not_in_episodes(self):
        assert not should_include_in_episodes("working_memory")


class TestWorkingMemoryPersistence:
    @pytest.mark.asyncio
    async def test_save_and_get_working_memory(self, pg0_db_url):
        import asyncpg

        conn = await asyncpg.connect(pg0_db_url)
        try:
            bank_id = f"bank-wm-{uuid.uuid4().hex[:8]}"
            session_id = "session-1"
            await conn.execute("INSERT INTO banks (bank_id) VALUES ($1)", bank_id)

            db_conn = PostgresConnection(conn)
            await save_working_memory(
                db_conn,
                bank_id,
                session_id,
                ["unit-a", "unit-b"],
                goal="Fix backup",
            )

            row = await get_working_memory(db_conn, bank_id, session_id)
            assert row is not None
            assert row["goal"] == "Fix backup"
            assert set(json.loads(row["memory_unit_ids"])) == {"unit-a", "unit-b"}
            assert json.loads(row["state"])["promoted"] is False
        finally:
            await conn.execute("DELETE FROM working_memory WHERE bank_id = $1", bank_id)
            await conn.execute("DELETE FROM banks WHERE bank_id = $1", bank_id)
            await conn.close()

    @pytest.mark.asyncio
    async def test_promote_working_memory_keeps_row(self, pg0_db_url):
        import asyncpg

        conn = await asyncpg.connect(pg0_db_url)
        try:
            bank_id = f"bank-wm-{uuid.uuid4().hex[:8]}"
            session_id = "session-2"
            await conn.execute("INSERT INTO banks (bank_id) VALUES ($1)", bank_id)

            db_conn = PostgresConnection(conn)
            await save_working_memory(db_conn, bank_id, session_id, ["unit-x"])
            promoted = await promote_working_memory(db_conn, bank_id, session_id)
            assert promoted is True

            row = await get_working_memory(db_conn, bank_id, session_id)
            assert json.loads(row["state"])["promoted"] is True
            assert "unit-x" in json.loads(row["memory_unit_ids"])
        finally:
            await conn.execute("DELETE FROM working_memory WHERE bank_id = $1", bank_id)
            await conn.execute("DELETE FROM banks WHERE bank_id = $1", bank_id)
            await conn.close()

    @pytest.mark.asyncio
    async def test_expire_does_not_delete_promoted(self, pg0_db_url):
        import asyncpg

        conn = await asyncpg.connect(pg0_db_url)
        try:
            bank_id = f"bank-wm-{uuid.uuid4().hex[:8]}"
            session_id = "session-3"
            await conn.execute("INSERT INTO banks (bank_id) VALUES ($1)", bank_id)

            db_conn = PostgresConnection(conn)
            await save_working_memory(db_conn, bank_id, session_id, ["unit-y"])
            await promote_working_memory(db_conn, bank_id, session_id)

            expired = await expire_working_memory(
                db_conn,
                bank_id,
                before=datetime.now(timezone.utc) + timedelta(seconds=1),
            )
            assert expired == 0

            row = await get_working_memory(db_conn, bank_id, session_id)
            assert row is not None
        finally:
            await conn.execute("DELETE FROM working_memory WHERE bank_id = $1", bank_id)
            await conn.execute("DELETE FROM banks WHERE bank_id = $1", bank_id)
            await conn.close()

    @pytest.mark.asyncio
    async def test_expire_deletes_stale_unpromoted(self, pg0_db_url):
        import asyncpg

        conn = await asyncpg.connect(pg0_db_url)
        try:
            bank_id = f"bank-wm-{uuid.uuid4().hex[:8]}"
            session_id = "session-4"
            await conn.execute("INSERT INTO banks (bank_id) VALUES ($1)", bank_id)

            db_conn = PostgresConnection(conn)
            await save_working_memory(db_conn, bank_id, session_id, ["unit-z"])

            expired = await expire_working_memory(
                db_conn,
                bank_id,
                before=datetime.now(timezone.utc) + timedelta(seconds=1),
            )
            assert expired == 1

            row = await get_working_memory(db_conn, bank_id, session_id)
            assert row is None
        finally:
            await conn.execute("DELETE FROM working_memory WHERE bank_id = $1", bank_id)
            await conn.execute("DELETE FROM banks WHERE bank_id = $1", bank_id)
            await conn.close()
