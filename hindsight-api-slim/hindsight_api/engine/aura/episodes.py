"""Episode grouping for Aura Memory Engine.

Groups related experience facts into episodes during retain. An episode is a
sequence of memory units that share entities and occur close in time.
"""

from __future__ import annotations

import hashlib
import uuid
from datetime import datetime, timezone
from typing import TYPE_CHECKING

from .models import AuraEpisode, AuraMemoryUnitRef

if TYPE_CHECKING:
    from ..retain.types import ProcessedFact


# Two facts are considered part of the same episode when they share at least one
# entity and their temporal distance is within this window.
DEFAULT_EPISODE_ENTITY_OVERLAP = 1
DEFAULT_EPISODE_TIME_WINDOW_SECONDS = 3600  # 1 hour


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _canonical_episode_id(bank_id: str, refs: list[AuraMemoryUnitRef], session_goal: str | None) -> str:
    """Deterministic episode ID so reprocessing the same facts is idempotent."""
    parts = [bank_id]
    if session_goal:
        parts.append(session_goal)
    for ref in sorted(refs, key=lambda r: r.text):
        parts.append(ref.text)
        parts.append(ref.fact_type)
        parts.extend(sorted(ref.entities))
    digest = hashlib.sha256("\x00".join(parts).encode("utf-8")).hexdigest()
    return f"ep_{digest[:16]}"


def _fact_instant(fact: "ProcessedFact") -> datetime | None:
    """Best-effort instant for a fact, used for ordering and proximity."""
    if fact.occurred_start is not None:
        return fact.occurred_start
    if fact.mentioned_at is not None:
        return fact.mentioned_at
    return None


def _overlap(a: set[str], b: set[str]) -> int:
    return len(a & b)


def _normalized_entities(fact: "ProcessedFact") -> set[str]:
    """The comparable entity names of a fact."""
    return _normalized_ref_entities(fact)


def _normalized_ref_entities(ref: "AuraMemoryUnitRef | ProcessedFact") -> set[str]:
    """The comparable entity names of a fact or of a stored reference to one.

    A fact carries resolved entity references; a stored reference carries their
    names. Both are compared as lowercased names, which is what the overlap
    test is about.
    """
    names = []
    for e in getattr(ref, "entities", None) or []:
        name = getattr(e, "name", e)
        if isinstance(name, str):
            names.append(name.strip().lower())
    return {n for n in names if n}


def _similar_goal(goal_a: str | None, goal_b: str | None) -> bool:
    """Simple keyword overlap for goal similarity."""
    if not goal_a or not goal_b:
        return False
    tokens_a = set(goal_a.lower().split())
    tokens_b = set(goal_b.lower().split())
    common = tokens_a & tokens_b
    return len(common) >= min(2, len(tokens_a), len(tokens_b))


def group_facts_into_episodes(
    facts: list["ProcessedFact"],
    bank_id: str,
    *,
    entity_overlap: int = DEFAULT_EPISODE_ENTITY_OVERLAP,
    time_window_seconds: float = DEFAULT_EPISODE_TIME_WINDOW_SECONDS,
    session_goal: str | None = None,
) -> list[AuraEpisode]:
    """Group a list of ProcessedFacts into AuraEpisode candidates.

    Algorithm:
    1. Keep only facts that look like experiences or have entities.
    2. Sort by temporal instant.
    3. Greedy merge: a fact joins an existing episode if it shares enough
       entities with any fact in that episode and is within the time window.
    4. Optionally boost merging when the fact text overlaps the session goal.

    Args:
        facts: Facts extracted from one retain batch.
        bank_id: Target bank.
        entity_overlap: Minimum shared entity count to join an episode.
        time_window_seconds: Max seconds between a fact and episode bounds.
        session_goal: Optional goal used to seed episode title/theme.

    Returns:
        List of AuraEpisode objects (not yet persisted).
    """
    if not facts:
        return []

    candidates: list[tuple[ProcessedFact, datetime | None]] = []
    for fact in facts:
        instant = _fact_instant(fact)
        if fact.entities or (fact.fact_type == "experience"):
            candidates.append((fact, instant or _now()))

    # Sort by instant, fallback to original order for ties
    candidates.sort(key=lambda x: (x[1], facts.index(x[0])))

    episodes: list[AuraEpisode] = []

    for fact, instant in candidates:
        fact_entities = _normalized_entities(fact)
        best_episode: AuraEpisode | None = None
        best_score = 0.0

        for ep in episodes:
            if ep.status != "open":
                continue
            ep_entities = set()
            for ref in ep.memory_unit_refs:
                ep_entities.update(_normalized_ref_entities(ref))
            overlap = _overlap(fact_entities, ep_entities)

            # Temporal proximity
            ep_start = ep.started_at or instant
            ep_end = ep.ended_at or instant
            if instant is not None and ep_start is not None and ep_end is not None:
                within_window = (
                    abs((instant - ep_end).total_seconds()) <= time_window_seconds
                    or abs((instant - ep_start).total_seconds()) <= time_window_seconds
                )
            else:
                within_window = True

            score = 0.0
            if overlap >= entity_overlap:
                score += overlap
            if within_window:
                score += 0.5
            if session_goal and _similar_goal(session_goal, ep.goal):
                score += 1.0
            text = fact.fact_text if hasattr(fact, "fact_text") else str(fact)
            if text and ep.summary and any(word in text.lower() for word in ep.summary.lower().split()):
                score += 0.3

            # Require both entity overlap and temporal proximity (or a shared
            # session goal) before joining an existing episode.
            if score > best_score and score >= 1.5:
                best_score = score
                best_episode = ep

        if best_episode is not None:
            _add_fact_to_episode(best_episode, fact, instant)
        else:
            episodes.append(_episode_from_fact(fact, bank_id, instant, session_goal))

    # Close episodes that have only one fact and no strong theme unless they
    # carry a session goal.
    for ep in episodes:
        if len(ep.memory_unit_refs) <= 1 and not session_goal:
            ep.status = "closed"

    # Make episode IDs deterministic per bank + facts so reprocessing does not
    # create duplicate episodes.
    for ep in episodes:
        ep.episode_id = _canonical_episode_id(ep.bank_id, ep.memory_unit_refs, ep.goal)

    return episodes


def _episode_from_fact(
    fact: "ProcessedFact",
    bank_id: str,
    instant: datetime | None,
    session_goal: str | None,
) -> AuraEpisode:
    episode_id = f"ep_{uuid.uuid4().hex[:16]}"
    title = _episode_title(fact, session_goal)
    text = fact.fact_text if hasattr(fact, "fact_text") else str(fact)
    return AuraEpisode(
        episode_id=episode_id,
        bank_id=bank_id,
        title=title,
        summary=text[:200],
        goal=session_goal,
        started_at=instant,
        ended_at=instant,
        status="open",
        memory_unit_refs=[_ref_from_fact(fact)],
    )


def _add_fact_to_episode(
    episode: AuraEpisode,
    fact: "ProcessedFact",
    instant: datetime | None,
) -> None:
    episode.memory_unit_refs.append(_ref_from_fact(fact))
    if instant is not None:
        if episode.started_at is None or instant < episode.started_at:
            episode.started_at = instant
        if episode.ended_at is None or instant > episode.ended_at:
            episode.ended_at = instant
    text = fact.fact_text if hasattr(fact, "fact_text") else str(fact)
    episode.summary = _update_summary(episode.summary, text)


def _ref_from_fact(fact: "ProcessedFact") -> AuraMemoryUnitRef:
    entity_names = []
    for e in fact.entities or []:
        name = getattr(e, "name", e)
        if isinstance(name, str):
            entity_names.append(name)
    return AuraMemoryUnitRef(
        unit_id="",  # filled after persistence
        text=fact.fact_text if hasattr(fact, "fact_text") else str(fact),
        fact_type=fact.fact_type or "experience",
        occurred_start=fact.occurred_start,
        occurred_end=fact.occurred_end,
        entities=entity_names,
    )


def _episode_title(fact: "ProcessedFact", session_goal: str | None) -> str | None:
    if session_goal:
        return session_goal[:120]
    # Use the first entity pair or a truncated fact text
    entities = []
    for e in fact.entities or []:
        name = getattr(e, "name", e)
        if isinstance(name, str) and name.strip():
            entities.append(name.strip())
    if entities:
        return f"Episode: {', '.join(entities[:2])}"
    text = fact.fact_text if hasattr(fact, "fact_text") else str(fact)
    return text[:80] + "..." if len(text) > 80 else text


def _update_summary(existing: str | None, new_text: str) -> str:
    if not existing:
        return new_text[:200]
    combined = f"{existing} {new_text}"
    return combined[:300]


def close_episode(episode: AuraEpisode, outcome: str | None = None) -> None:
    """Mark an episode as closed and optionally record its outcome."""
    episode.status = "closed"
    if outcome:
        episode.outcome = outcome
