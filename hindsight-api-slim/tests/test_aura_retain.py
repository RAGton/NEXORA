"""Tests for Aura Memory Engine retain enrichment."""

from __future__ import annotations

import pytest

from hindsight_api.engine.aura.classifier import (
    classify_intake,
    should_persist,
    should_working_memory,
)
from hindsight_api.engine.aura.episodes import (
    DEFAULT_EPISODE_TIME_WINDOW_SECONDS,
    _fact_instant,
    group_facts_into_episodes,
)
from hindsight_api.engine.aura.models import AuraEpisode, AuraMemoryUnitRef
from hindsight_api.engine.retain.types import ProcessedFact


def _fact(
    text: str,
    *,
    fact_type: str = "experience",
    entities: list[str] | None = None,
    occurred_start: str | None = None,
) -> ProcessedFact:
    """Build a minimal ProcessedFact for episode tests."""
    from datetime import datetime, timezone

    from hindsight_api.engine.retain.types import EntityRef, pack_embedding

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


class TestIntakeClassifier:
    def test_classifies_empty_as_disposable(self):
        result = classify_intake("   ")
        assert result.memory_kind == "disposable"

    def test_classifies_world_technical(self):
        result = classify_intake("The API timeout is set to 30 seconds.", fact_type="world")
        assert result.memory_kind == "technical"

    def test_classifies_preference(self):
        result = classify_intake("I prefer dark mode.", fact_type="world")
        assert result.memory_kind == "preference"

    def test_classifies_experience(self):
        result = classify_intake("I restarted the server and it worked.", fact_type="experience")
        assert result.memory_kind == "experience"

    def test_classifies_decision(self):
        result = classify_intake("We decided to use PostgreSQL.", fact_type="experience")
        assert result.memory_kind == "decision"

    def test_should_persist(self):
        assert should_persist(classify_intake("Keep this.", fact_type="world"))
        assert not should_persist(classify_intake("temp scratch"))

    def test_should_working_memory(self):
        assert should_working_memory(classify_intake("Current temp state changed to on"))
        assert not should_working_memory(classify_intake("PostgreSQL version is 16."))


class TestEpisodeGrouping:
    def test_single_fact_becomes_closed_episode(self):
        facts = [_fact("Proxmox node is running.", entities=["Proxmox"])]
        episodes = group_facts_into_episodes(facts, "bank-1")
        assert len(episodes) == 1
        assert episodes[0].status == "closed"
        assert episodes[0].bank_id == "bank-1"

    def test_related_facts_group_into_one_episode(self):
        facts = [
            _fact("Proxmox node is running.", entities=["Proxmox"], occurred_start="2026-11-01T10:00:00+00:00"),
            _fact(
                "VM backup failed on Proxmox.",
                entities=["Proxmox", "VM backup"],
                occurred_start="2026-11-01T10:05:00+00:00",
            ),
            _fact("Restarted pveproxy service.", entities=["Proxmox"], occurred_start="2026-11-01T10:10:00+00:00"),
        ]
        episodes = group_facts_into_episodes(facts, "bank-1")
        assert len(episodes) == 1
        assert len(episodes[0].memory_unit_refs) == 3
        assert episodes[0].status == "open"

    def test_unrelated_facts_stay_separate(self):
        facts = [
            _fact("Proxmox node is running.", entities=["Proxmox"], occurred_start="2026-11-01T10:00:00+00:00"),
            _fact("Kubernetes cluster upgraded.", entities=["Kubernetes"], occurred_start="2026-11-01T10:05:00+00:00"),
        ]
        episodes = group_facts_into_episodes(facts, "bank-1")
        assert len(episodes) == 2

    def test_temporal_distance_splits_episodes(self):
        facts = [
            _fact("Proxmox node is running.", entities=["Proxmox"], occurred_start="2026-11-01T10:00:00+00:00"),
            _fact("VM backup failed on Proxmox.", entities=["Proxmox"], occurred_start="2026-11-02T12:00:00+00:00"),
        ]
        episodes = group_facts_into_episodes(facts, "bank-1")
        assert len(episodes) == 2

    def test_session_goal_boosts_grouping(self):
        facts = [
            _fact("Proxmox node is running.", entities=["Proxmox"], occurred_start="2026-11-01T10:00:00+00:00"),
            _fact(
                "VM backup failed on Proxmox.",
                entities=["Proxmox", "VM backup"],
                occurred_start="2026-11-01T10:05:00+00:00",
            ),
        ]
        episodes = group_facts_into_episodes(facts, "bank-1", session_goal="Fix Proxmox backup")
        assert len(episodes) == 1
        assert "Proxmox" in (episodes[0].title or "")
