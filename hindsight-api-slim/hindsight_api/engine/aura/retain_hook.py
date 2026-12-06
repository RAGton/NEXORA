"""Aura integration hook for the retain pipeline.

Classifies intake, enriches provenance, decides persistence (drop / working
memory / persist), groups persistent experience facts into episodes, persists
the episodes, and returns the mapping from unit ID to episode ID so the store
can update memory_units.episode_id.

That work splits in two halves, because the facts have to be written in the
middle of it. The intake half — classification, provenance, persistence
decision — lands in the fact's metadata, and a memory row's metadata column is
serialized from the fact as the INSERT runs: an intake decision taken after
the insert lands nowhere. So that half is :func:`enrich_facts_with_aura_metadata`,
pure, and runs BEFORE the facts are written. The episode half needs the unit
ids the INSERT returned, so it runs after it, and it is what this module's
entry point does.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from .classifier import classify_intake
from .episodes import group_facts_into_episodes
from .promotion import decide_fact_persistence
from .provenance import enrich_provenance
from .store import insert_episodes
from .working_memory import save_working_memory

if TYPE_CHECKING:
    from ...config import HindsightConfig
    from ..db.base import DatabaseConnection
    from ..retain.types import ProcessedFact

logger = logging.getLogger(__name__)


def aura_supported_by(conn: "DatabaseConnection") -> bool:
    """Whether this connection's backend carries the Aura Memory Engine.

    Aura's episode store is Postgres for now: the hook writes the ``episodes``
    rows and links ``memory_units.episode_id`` through them. A backend that
    cannot carry that gets no Aura metadata at all, so its memories stay
    exactly what the classic retain wrote.
    """
    return conn.backend_type == "postgresql"


def enrich_facts_with_aura_metadata(
    facts: list["ProcessedFact"],
    *,
    config: "HindsightConfig | None" = None,
    session_goal: str | None = None,
) -> None:
    """Stamp the Aura intake metadata onto each fact, in the fact's own metadata.

    Pure and idempotent: it reads the fact, decides what it is, and writes the
    decision into the fact's metadata bag. Nothing here touches the database —
    the caller decides when the facts are written, and the metadata has to be
    on them BEFORE that, because the row's metadata column is serialized from
    the fact as the INSERT runs.

    The keys are namespaced (``aura_*``) and overlay whatever the fact already
    carried: a user key is never removed, and a re-run of this function
    rewrites the same values.

    Args:
        facts: The facts to enrich. Mutated in place.
        config: Server config (for thresholds/feature flags).
        session_goal: Optional goal, which promotes a transient item that is
            relevant to the work in progress.
    """
    for fact in facts:
        # Each fact gets its own bag. The metadata a fact carries is the
        # CONTENT's dict, shared by every fact extracted from that content, so
        # stamping it in place would give every one of them the last fact's
        # values — and would spill them into the document's own metadata.
        fact.metadata = dict(fact.metadata or {})

        classification = classify_intake(fact.fact_text, fact.fact_type)
        fact.metadata["aura_memory_kind"] = classification.memory_kind
        fact.metadata["aura_classification_reason"] = classification.reason

        provenance = enrich_provenance(fact)

        promotion = decide_fact_persistence(
            fact,
            classification,
            provenance,
            has_session_goal=bool(session_goal),
        )
        fact.metadata["aura_persistence_decision"] = promotion.decision
        fact.metadata["aura_persistence_reason"] = promotion.reason


async def apply_aura_retain_enrichment(
    conn: "DatabaseConnection",
    bank_id: str,
    processed_facts: list["ProcessedFact"],
    unit_ids: list[str],
    config: "HindsightConfig | None" = None,
    *,
    enable_episode_grouping: bool = True,
    session_goal: str | None = None,
    session_id: str | None = None,
) -> dict[str, str | None]:
    """Group the retained facts into episodes and link them to their units.

    Args:
        conn: Active database connection/transaction.
        bank_id: Target bank.
        processed_facts: Facts that were just inserted.
        unit_ids: Unit IDs returned by insert_facts_batch, aligned 1:1 with facts.
        config: Server config (for thresholds/feature flags).
        enable_episode_grouping: When False, skip episode creation.
        session_goal: Optional goal used to seed episode titles and promotion.
        session_id: Optional session identifier for working memory grouping.

    Returns:
        Mapping from unit ID to episode ID for the store to write to
        memory_units.episode_id. Working-memory items map to None.
    """
    if not aura_supported_by(conn):
        logger.debug("Aura enrichment skipped: backend is %s", conn.backend_type)
        return {}

    if not processed_facts or not unit_ids:
        return {}

    # The facts were enriched before the insert, so their metadata already
    # carries the Aura keys. Enriching again is idempotent — the decisions are
    # pure functions of the fact — and it keeps this entry point correct for a
    # caller that reaches it without that first step.
    enrich_facts_with_aura_metadata(processed_facts, config=config, session_goal=session_goal)

    fact_to_unit = {id(fact): unit_id for fact, unit_id in zip(processed_facts, unit_ids)}
    unit_id_to_episode_id: dict[str, str | None] = {}
    working_memory_unit_ids: list[str] = []

    for fact in processed_facts:
        unit_id = fact_to_unit.get(id(fact))
        if unit_id is None:
            continue

        decision = fact.metadata.get("aura_persistence_decision")

        if decision == "drop":
            unit_id_to_episode_id[unit_id] = None
            continue

        if decision == "working_memory":
            unit_id_to_episode_id[unit_id] = None
            working_memory_unit_ids.append(unit_id)
            continue

        # Persistent facts may get an episode_id below.
        unit_id_to_episode_id[unit_id] = None

    if working_memory_unit_ids and session_id:
        await save_working_memory(
            conn,
            bank_id,
            session_id,
            working_memory_unit_ids,
            goal=session_goal,
        )

    if not enable_episode_grouping:
        return unit_id_to_episode_id

    # Only persistent experience-like facts become episodes.
    persistent_facts = [
        fact
        for fact in processed_facts
        if fact.metadata.get("aura_persistence_decision") == "persist"
        and (fact.fact_type == "experience" or fact.metadata.get("aura_memory_kind") == "experience")
    ]
    if not persistent_facts:
        return unit_id_to_episode_id

    episodes = group_facts_into_episodes(
        persistent_facts,
        bank_id,
        session_goal=session_goal,
    )
    if not episodes:
        return unit_id_to_episode_id

    # Map episode refs to real unit IDs and build unit_id -> episode_id.
    persistent_fact_to_unit = {id(fact): fact_to_unit[id(fact)] for fact in persistent_facts}

    for ep in episodes:
        ep.memory_unit_ids = []
        for ref in ep.memory_unit_refs:
            for fact in persistent_facts:
                text = fact.fact_text if hasattr(fact, "fact_text") else str(fact)
                if text == ref.text and fact.fact_type == ref.fact_type:
                    unit_id = persistent_fact_to_unit.get(id(fact))
                    if unit_id:
                        ref.unit_id = unit_id
                        ep.memory_unit_ids.append(unit_id)
                        unit_id_to_episode_id[unit_id] = ep.episode_id
                    break

    await insert_episodes(conn, bank_id, episodes)

    return unit_id_to_episode_id
