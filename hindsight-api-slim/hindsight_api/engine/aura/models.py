"""Data models for the Aura Memory Engine.

These dataclasses are used by Aura subsystems and are independent of the
HTTP/API response models.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal


@dataclass
class AuraMemoryUnitRef:
    """Lightweight reference to a memory unit inside an episode or procedure."""

    unit_id: str
    text: str
    fact_type: str
    occurred_start: datetime | None = None
    occurred_end: datetime | None = None
    entities: list[str] = field(default_factory=list)


@dataclass
class AuraEpisode:
    """A group of related experience facts."""

    episode_id: str
    bank_id: str
    title: str | None = None
    summary: str | None = None
    goal: str | None = None
    outcome: str | None = None
    started_at: datetime | None = None
    ended_at: datetime | None = None
    status: Literal["open", "closed"] = "open"
    metadata: dict = field(default_factory=dict)
    memory_unit_ids: list[str] = field(default_factory=list)
    memory_unit_refs: list[AuraMemoryUnitRef] = field(default_factory=list)
    created_at: datetime | None = None
    updated_at: datetime | None = None


@dataclass
class StoredEpisode:
    """An episode row as it comes back from the database.

    The read counterpart of :class:`AuraEpisode`: same fields, but filled from
    storage rather than built during retain, and without the in-memory
    ``memory_unit_refs`` (the units are read separately, through the memories
    store, because ``memory_units`` is store-owned).
    """

    episode_id: str
    bank_id: str
    title: str | None = None
    summary: str | None = None
    goal: str | None = None
    outcome: str | None = None
    started_at: datetime | None = None
    ended_at: datetime | None = None
    status: str = "open"
    metadata: dict = field(default_factory=dict)
    created_at: datetime | None = None
    updated_at: datetime | None = None


@dataclass
class AuraProcedureStep:
    """One step inside a procedure."""

    order: int
    action: str
    tool: str | None = None
    expected_observation: str | None = None


@dataclass
class AuraProcedure:
    """Validated operational knowledge."""

    procedure_id: str
    bank_id: str
    objective: str
    episode_id: str | None = None
    preconditions: list[str] = field(default_factory=list)
    steps: list[AuraProcedureStep] = field(default_factory=list)
    tools: list[str] = field(default_factory=list)
    dependencies: list[str] = field(default_factory=list)
    expected_result: str | None = None
    observed_result: str | None = None
    evidence_memory_ids: list[str] = field(default_factory=list)
    applicable_contexts: dict = field(default_factory=dict)
    success_count: int = 0
    failure_count: int = 0
    status: Literal["suggested", "executed", "validated", "obsolete", "known_failed"] = "suggested"
    metadata: dict = field(default_factory=dict)
    created_at: datetime | None = None
    updated_at: datetime | None = None


@dataclass
class AuraWorkingMemory:
    """Temporary task context for a session."""

    session_id: str
    bank_id: str
    goal: str | None = None
    state: dict = field(default_factory=dict)
    memory_unit_ids: list[str] = field(default_factory=list)
    ttl_seconds: int = 3600
    updated_at: datetime | None = None


@dataclass
class IntakeClassification:
    """Result of classifying a retained item."""

    memory_kind: Literal[
        "preference",
        "technical",
        "experience",
        "decision",
        "transient",
        "state_change",
        "disposable",
    ]
    confidence: float = 1.0
    reason: str = ""
