"""Episode Recall for the Aura Memory Engine.

Answers a query with the *experience* it belongs to, not with the one fact that
happened to look similar. An episode is the sequence of facts that shared
entities and occurred close in time (see :mod:`hindsight_api.engine.aura.episodes`);
this module finds the episodes a query touches and hands back each one whole —
its events in chronological order, with the reference to the memory every event
came from.

**Reuse, not reinvention.** The candidates come from the same retrieval arms
standard recall uses — semantic, BM25, graph and temporal — through
:func:`~hindsight_api.engine.search.retrieval.retrieve_all_fact_types_parallel`.
The episodes those arms surface are then grouped and expanded. Nothing here
embeds anything: the query vector is the one the engine already produces.

**What a recovered episode is, and is not.** Every event is a stored fact with a
memory id, its own timestamps and its own provenance. The *ordering* is a
relationship the episode asserts, and the *summary* is whatever was stored with
the episode (mechanically accumulated from its facts during retain — not an
LLM-written narrative). A caller can therefore tell a stored fact from a
derived relationship, and this module never invents an event it did not read.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import TYPE_CHECKING, Any

from ...search.fusion import reciprocal_rank_fusion
from ...search.reranking import compute_recency_decay

if TYPE_CHECKING:
    from ..memories.base import EpisodeUnit
    from ..models import StoredEpisode


#: How many events an episode needs before its completeness stops counting.
COMPLETE_EPISODE_EVENTS = 5

#: Score weights. The arms carry the relevance; the rest refine it.
WEIGHT_ARM = 0.55
WEIGHT_ENTITY = 0.20
WEIGHT_TEMPORAL = 0.10
WEIGHT_COMPLETENESS = 0.15

#: Query words that carry no entity signal. Kept small on purpose: a stopword
#: list that grows silently changes the entity score of every episode.
_STOPWORDS = frozenset(
    {
        "a",
        "o",
        "as",
        "os",
        "um",
        "uma",
        "uns",
        "umas",
        "de",
        "do",
        "da",
        "dos",
        "das",
        "em",
        "no",
        "na",
        "nos",
        "nas",
        "e",
        "ou",
        "que",
        "qual",
        "quais",
        "foi",
        "for",
        "fomos",
        "com",
        "sobre",
        "para",
        "por",
        "the",
        "of",
        "and",
        "was",
        "were",
        "did",
        "we",
        "i",
        "it",
        "this",
        "that",
        "how",
        "what",
        "when",
        "where",
        "why",
    }
)

_WORD_RE = re.compile(r"[^\w\s]", re.UNICODE)


def tokenize(text: str) -> list[str]:
    """Lowercase, strip punctuation and split a text into word tokens."""
    return _WORD_RE.sub(" ", (text or "").lower()).split()


def content_tokens(text: str) -> set[str]:
    """The tokens of a text that could carry entity signal."""
    return {token for token in tokenize(text) if token not in _STOPWORDS and len(token) > 1}


def normalize_name(name: str) -> str:
    """A comparable form of an entity name."""
    return " ".join(tokenize(name))


@dataclass
class EpisodeEvent:
    """One event of a recovered episode.

    ``memory_id`` is the reference back to the memory this event was read from —
    the fact itself, not a copy of it. Everything else describes that fact.
    """

    memory_id: str
    text: str
    fact_type: str
    occurred_start: datetime | None = None
    occurred_end: datetime | None = None
    mentioned_at: datetime | None = None
    event_date: datetime | None = None
    document_id: str | None = None
    chunk_id: str | None = None
    entities: list[str] = field(default_factory=list)
    provenance: dict[str, Any] = field(default_factory=dict)
    confidence: float | None = None
    memory_kind: str | None = None

    def instant(self) -> datetime | None:
        """The best time this event happened, for ordering."""
        return self.occurred_start or self.occurred_end or self.event_date or self.mentioned_at


@dataclass
class RecoveredEpisode:
    """An episode, recovered as a sequence."""

    episode_id: str
    bank_id: str
    title: str | None = None
    summary: str | None = None
    goal: str | None = None
    outcome: str | None = None
    started_at: datetime | None = None
    ended_at: datetime | None = None
    status: str = "open"
    entities: list[str] = field(default_factory=list)
    events: list[EpisodeEvent] = field(default_factory=list)
    decisions: list[EpisodeEvent] = field(default_factory=list)
    outcomes: list[EpisodeEvent] = field(default_factory=list)
    provenance: dict[str, Any] = field(default_factory=dict)
    confidence: float | None = None
    retrieval_score: float = 0.0
    score_breakdown: dict[str, float] = field(default_factory=dict)
    matched_memory_ids: list[str] = field(default_factory=list)
    event_count: int = 0
    events_truncated: bool = False


@dataclass
class EpisodeCandidate:
    """An episode the retrieval arms surfaced, before it is expanded."""

    episode_id: str
    matched_unit_ids: list[str] = field(default_factory=list)
    arm_score: float = 0.0
    entity_score: float = 0.0
    temporal_score: float = 0.0
    completeness_score: float = 0.0

    def score(self) -> float:
        """The episode's retrieval score."""
        return (
            WEIGHT_ARM * self.arm_score
            + WEIGHT_ENTITY * self.entity_score
            + WEIGHT_TEMPORAL * self.temporal_score
            + WEIGHT_COMPLETENESS * self.completeness_score
        )


@dataclass
class AuraEpisodeRecallResult:
    """The answer to an Episode Recall request."""

    bank_id: str
    query: str
    episodes: list[RecoveredEpisode] = field(default_factory=list)
    candidate_count: int = 0
    total_events: int = 0
    trace: dict[str, Any] | None = None


def event_sort_key(event: EpisodeEvent) -> tuple[int, float, str]:
    """Chronological order, with undated events last and stable within a tie."""
    instant = event.instant()
    if instant is None:
        return (1, 0.0, event.memory_id)
    return (0, instant.timestamp(), event.memory_id)


def order_events(events: list[EpisodeEvent]) -> list[EpisodeEvent]:
    """Order events chronologically.

    Undated events keep their relative order but come last: an event with no
    timestamp has no place in the sequence, and putting it somewhere invented
    would be a claim the data does not support.
    """
    return sorted(events, key=event_sort_key)


def event_provenance(unit: "EpisodeUnit") -> dict[str, Any]:
    """The provenance recorded for a memory unit, as Aura wrote it during retain."""
    metadata = unit.metadata or {}
    provenance: dict[str, Any] = {}
    kind = metadata.get("aura_provenance_kind")
    if kind:
        provenance["kind"] = kind
    confidence = metadata.get("aura_provenance_confidence")
    if confidence is not None:
        try:
            provenance["confidence"] = float(confidence)
        except (TypeError, ValueError):
            pass
    source_document_id = metadata.get("aura_source_document_id")
    if source_document_id:
        provenance["source_document_id"] = source_document_id
    attachment_ids = metadata.get("aura_attachment_ids")
    if attachment_ids:
        provenance["attachment_ids"] = [a for a in str(attachment_ids).split(",") if a]
    reason = metadata.get("aura_provenance_reason")
    if reason:
        provenance["reason"] = reason
    return provenance


def build_event(unit: "EpisodeUnit", entity_names: list[str] | None = None) -> EpisodeEvent:
    """Build one episode event from a stored memory unit."""
    metadata = unit.metadata or {}
    provenance = event_provenance(unit)
    confidence = provenance.get("confidence")
    return EpisodeEvent(
        memory_id=unit.unit_id,
        text=unit.text,
        fact_type=unit.fact_type,
        occurred_start=unit.occurred_start,
        occurred_end=unit.occurred_end,
        mentioned_at=unit.mentioned_at,
        event_date=unit.event_date,
        document_id=unit.document_id,
        chunk_id=unit.chunk_id,
        entities=list(entity_names or []),
        provenance=provenance,
        confidence=confidence,
        memory_kind=metadata.get("aura_memory_kind"),
    )


def episode_entities(units: list["EpisodeUnit"], entity_map: dict[str, list[dict[str, str]]]) -> list[str]:
    """The canonical entity names of an episode's units, de-duplicated, in order."""
    names: list[str] = []
    seen: set[str] = set()
    for unit in units:
        for entity in entity_map.get(unit.unit_id) or []:
            name = (entity.get("canonical_name") or "").strip()
            key = normalize_name(name)
            if not key or key in seen:
                continue
            seen.add(key)
            names.append(name)
    return names


def entity_score(query: str, entities: list[str]) -> float:
    """How much of the episode's subject the query names.

    The share of the episode's entities that appear in the query. An episode with
    no entities scores 0 — there is no signal, which is not the same as a
    negative signal.
    """
    if not entities:
        return 0.0
    query_tokens = content_tokens(query)
    if not query_tokens:
        return 0.0
    matched = 0
    for entity in entities:
        entity_tokens = content_tokens(entity)
        if not entity_tokens:
            continue
        if entity_tokens & query_tokens:
            matched += 1
    if matched == 0:
        return 0.0
    return min(1.0, matched / len(entities))


def temporal_score(
    episode: "StoredEpisode",
    *,
    now: datetime,
    temporal_constraint: tuple[datetime, datetime] | None = None,
    recency_function: str = "linear",
    recency_linear_window_days: float = 365.0,
    recency_halflife_days: float = 90.0,
) -> float:
    """How close the episode's time is to the time the query is asking about.

    With a resolved window, an episode inside it scores 1 and one outside decays
    with its distance from it. Without one, the episode's age plays the same
    role through the same recency decay recall uses.
    """
    episode_start = episode.started_at
    episode_end = episode.ended_at or episode.started_at

    if temporal_constraint is not None:
        window_start, window_end = temporal_constraint
        if episode_start is None and episode_end is None:
            return 0.0
        if episode_end is not None and episode_end < window_start:
            distance_days = (window_start - episode_end).total_seconds() / 86400.0
        elif episode_start is not None and episode_start > window_end:
            distance_days = (episode_start - window_end).total_seconds() / 86400.0
        else:
            return 1.0
        return compute_recency_decay(
            distance_days,
            function=recency_function,
            linear_window_days=recency_linear_window_days,
            halflife_days=recency_halflife_days,
        )

    if episode_end is None:
        return 0.0
    days_ago = max(0.0, (now - episode_end).total_seconds() / 86400.0)
    return compute_recency_decay(
        days_ago,
        function=recency_function,
        linear_window_days=recency_linear_window_days,
        halflife_days=recency_halflife_days,
    )


def completeness_score(event_count: int) -> float:
    """How complete the episode's sequence is."""
    if event_count <= 0:
        return 0.0
    return min(1.0, event_count / COMPLETE_EPISODE_EVENTS)


def fuse_arm_candidates(
    arm_results: list[list[Any]],
) -> dict[str, float]:
    """RRF over the retrieval arms, returning unit id -> RRF score.

    The same fusion standard recall uses, so an episode's arm score means the
    same thing a fact's rank means there: a unit that several arms agree on
    outranks one a single arm liked.
    """
    lists = [arm for arm in arm_results if arm]
    if not lists:
        return {}
    merged = reciprocal_rank_fusion(lists)
    return {candidate.id: candidate.rrf_score for candidate in merged}


def normalize_arm_scores(raw: dict[str, float]) -> dict[str, float]:
    """Scale arm scores into [0, 1] against the best one seen."""
    if not raw:
        return {}
    best = max(raw.values())
    if best <= 0:
        return {key: 0.0 for key in raw}
    return {key: value / best for key, value in raw.items()}


def build_candidates(
    *,
    unit_to_episode: dict[str, str],
    arm_scores: dict[str, float],
    episodes: dict[str, "StoredEpisode"],
    units_by_episode: dict[str, list["EpisodeUnit"]],
    entity_map: dict[str, list[dict[str, str]]],
    query: str,
    now: datetime,
    temporal_constraint: tuple[datetime, datetime] | None = None,
    recency_function: str = "linear",
    recency_linear_window_days: float = 365.0,
    recency_halflife_days: float = 90.0,
) -> list[EpisodeCandidate]:
    """Group the retrieval hits into episode candidates and score them.

    The arm score of an episode is the sum of its matched units' RRF scores,
    scaled against the best episode: an episode that several facts point at is
    more likely the answer than one a single fact points at.
    """
    raw_episode_scores: dict[str, float] = {}
    matched_units: dict[str, list[str]] = {}

    for unit_id, episode_id in unit_to_episode.items():
        arm_score = arm_scores.get(unit_id)
        if arm_score is None:
            continue
        raw_episode_scores[episode_id] = raw_episode_scores.get(episode_id, 0.0) + arm_score
        matched_units.setdefault(episode_id, []).append(unit_id)

    scaled = normalize_arm_scores(raw_episode_scores)

    candidates: list[EpisodeCandidate] = []
    for episode_id, unit_ids in matched_units.items():
        episode = episodes.get(episode_id)
        if episode is None:
            # An episode id with no episode row: the link outlived its episode.
            # Nothing to reconstruct, so it is not a candidate.
            continue
        units = units_by_episode.get(episode_id, [])
        entities = episode_entities(units, entity_map)
        candidates.append(
            EpisodeCandidate(
                episode_id=episode_id,
                matched_unit_ids=unit_ids,
                arm_score=scaled.get(episode_id, 0.0),
                entity_score=entity_score(query, entities),
                temporal_score=temporal_score(
                    episode,
                    now=now,
                    temporal_constraint=temporal_constraint,
                    recency_function=recency_function,
                    recency_linear_window_days=recency_linear_window_days,
                    recency_halflife_days=recency_halflife_days,
                ),
                completeness_score=completeness_score(len(units)),
            )
        )

    candidates.sort(key=lambda candidate: candidate.score(), reverse=True)
    return candidates


def assemble_episode(
    episode: "StoredEpisode",
    units: list["EpisodeUnit"],
    entity_map: dict[str, list[dict[str, str]]],
    candidate: EpisodeCandidate,
    *,
    max_events: int,
) -> RecoveredEpisode:
    """Turn an episode and its units into the recovered sequence.

    The events are the episode's facts in chronological order. ``decisions`` and
    ``outcomes`` are the subsets of those events the Aura classifier marked as a
    decision and as a state change — the same events, surfaced by role, so a
    caller can ask "what did we decide" without re-reading the sequence.
    """
    entities = episode_entities(units, entity_map)
    events = [build_event(unit, _unit_entity_names(unit, entity_map)) for unit in units]
    ordered = order_events(events)

    # The same unit can reach the episode from more than one path (it matched two
    # arms, or the expansion read it twice). One fact is one event: a memory id
    # is unique, so it identifies the event.
    deduped: list[EpisodeEvent] = []
    seen_ids: set[str] = set()
    for event in ordered:
        if event.memory_id in seen_ids:
            continue
        seen_ids.add(event.memory_id)
        deduped.append(event)
    ordered = deduped

    truncated = len(ordered) > max_events
    kept = ordered[:max_events] if max_events > 0 else []

    decisions = [event for event in kept if event.memory_kind == "decision"]
    outcomes = [event for event in kept if event.memory_kind == "state_change"]

    confidences = [event.confidence for event in kept if event.confidence is not None]
    episode_confidence = sum(confidences) / len(confidences) if confidences else None

    kinds = sorted({str(event.provenance["kind"]) for event in kept if event.provenance.get("kind")})
    source_documents = sorted(
        {str(event.provenance["source_document_id"]) for event in kept if event.provenance.get("source_document_id")}
    )

    return RecoveredEpisode(
        episode_id=episode.episode_id,
        bank_id=episode.bank_id,
        title=episode.title,
        summary=episode.summary,
        goal=episode.goal,
        outcome=episode.outcome,
        started_at=episode.started_at,
        ended_at=episode.ended_at,
        status=episode.status,
        entities=entities,
        events=kept,
        decisions=decisions,
        outcomes=outcomes,
        provenance={
            "kinds": kinds,
            "source_document_ids": source_documents,
            "confidence": episode_confidence,
        },
        confidence=episode_confidence,
        retrieval_score=candidate.score(),
        score_breakdown={
            "arm": candidate.arm_score,
            "entity": candidate.entity_score,
            "temporal": candidate.temporal_score,
            "completeness": candidate.completeness_score,
        },
        matched_memory_ids=list(candidate.matched_unit_ids),
        event_count=len(kept),
        events_truncated=truncated,
    )


def _entity_names(entities: list[dict[str, str]]) -> list[str]:
    """The canonical names of a unit's entities."""
    names: list[str] = []
    for entity in entities:
        name = (entity.get("canonical_name") or "").strip()
        if name:
            names.append(name)
    return names


def _unit_entity_names(unit: "EpisodeUnit", entity_map: dict[str, list[dict[str, str]]]) -> list[str]:
    """The canonical names of one unit's entities, if it has any."""
    return _entity_names(entity_map.get(unit.unit_id) or [])
