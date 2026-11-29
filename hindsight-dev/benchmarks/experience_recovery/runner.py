"""Run the corpus through both retrieval arms and record what came back.

Two arms, one bank:

* **baseline** — standard recall, the mode Hindsight has always answered with:
  the facts that look like the question.
* **aura** — episode recall: the incidents the question belongs to, each one
  whole.

The bank is built by the real retain pipeline with a stubbed extraction, so the
corpus is exactly what :mod:`benchmarks.experience_recovery.corpus` says it is
and the two arms are measured against identical memory. Everything after the
extraction — the grouping into episodes, the retrieval arms, the ranking — is
the product.

Nothing here needs an LLM: the extraction is stubbed because the benchmark is
about *retrieval*, and a corpus that changed with the weather would measure the
model instead.
"""

from __future__ import annotations

import statistics
import time
import uuid
from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel, Field

from .corpus import INCIDENTS, Incident, incident_of_texts
from .metrics import (
    ArmSummary,
    ndcg_at_k,
    order_preserved,
    precision_at_k,
    recall_at_k,
    reciprocal_rank,
    reconstruction_rate,
)


@dataclass
class _CaseOutcome:
    """What one arm answered for one incident."""

    ranked: list[str] = field(default_factory=list)
    """The identifiers of the ranked items: an episode's entity, or a fact's text."""

    returned_events: tuple[str, ...] = ()
    """The events of the target incident that came back, in the order they came."""

    latency_ms: float = 0.0


class CaseResult(BaseModel):
    """One incident, measured on both arms."""

    incident: str
    query: str
    baseline_ranked: list[str] = Field(default_factory=list)
    baseline_events: list[str] = Field(default_factory=list)
    baseline_ms: float = 0.0
    aura_ranked: list[str] = Field(default_factory=list)
    aura_events: list[str] = Field(default_factory=list)
    aura_ms: float = 0.0


class BenchmarkArtifact(BaseModel):
    """Everything one run measured."""

    build: str = "local"
    bank_id: str = ""
    corpus_size: int = 0
    events_per_incident: int = 0
    baseline: dict[str, Any] = Field(default_factory=dict)
    aura: dict[str, Any] = Field(default_factory=dict)
    cases: list[CaseResult] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)


def _extraction_callback():
    """A stubbed extraction that returns the corpus, verbatim.

    One fact per event, dated, sharing the incident's entity — which is what the
    Aura grouping needs to put an incident together.
    """
    pending: list[Incident] = []

    def callback(messages: list[dict], scope: str) -> Any:
        if scope != "retain_extract_facts" or not pending:
            return {"facts": []}
        incident = pending.pop(0)
        return {
            "facts": [
                {
                    "what": text,
                    "when": "N/A",
                    "where": "N/A",
                    "who": "N/A",
                    "why": "N/A",
                    "fact_kind": "event",
                    "occurred_start": when,
                    "occurred_end": when,
                    "fact_type": "assistant",
                    "entities": [incident.entity],
                }
                for text, when in incident.events
            ]
        }

    return callback, pending


async def _build_bank(engine: Any, bank_id: str, request_context: Any) -> None:
    """Retain every incident into one bank, one document each."""
    callback, pending = _extraction_callback()
    engine._retain_llm_config.set_response_callback(callback)
    engine._llm_config.set_response_callback(callback)

    for incident in INCIDENTS:
        pending.append(incident)
        await engine.retain_async(
            bank_id=bank_id,
            content=" ".join(text for text, _ in incident.events),
            document_id=f"incident-{incident.key}",
            request_context=request_context,
        )


async def _run_baseline(engine: Any, bank_id: str, incident: Incident, request_context: Any) -> _CaseOutcome:
    """Standard recall: the facts that look like the question."""
    started = time.perf_counter()
    result = await engine.recall_async(
        bank_id=bank_id,
        query=incident.query,
        fact_type=["experience"],
        max_tokens=4096,
        request_context=request_context,
    )
    elapsed_ms = (time.perf_counter() - started) * 1000.0

    ranked = [fact.text for fact in result.results]
    target_texts = set(incident.texts)
    returned = tuple(text for text in ranked if text in target_texts)
    return _CaseOutcome(ranked=ranked, returned_events=returned, latency_ms=elapsed_ms)


async def _run_aura(engine: Any, bank_id: str, incident: Incident, request_context: Any) -> _CaseOutcome:
    """Episode recall: the incidents the question belongs to."""
    started = time.perf_counter()
    result = await engine.recall_episodes_async(
        bank_id=bank_id,
        query=incident.query,
        limit=5,
        request_context=request_context,
    )
    elapsed_ms = (time.perf_counter() - started) * 1000.0

    # An episode is identified by the incident its events belong to — not by its
    # subject, which two incidents can share.
    ranked: list[str] = []
    returned: tuple[str, ...] = ()
    for episode in result.episodes:
        texts = tuple(event.text for event in episode.events)
        owner = incident_of_texts(texts)
        ranked.append(owner.key if owner is not None else f"unknown:{episode.episode_id}")
        if owner is not None and owner.key == incident.key and not returned:
            returned = texts
    return _CaseOutcome(ranked=ranked, returned_events=returned, latency_ms=elapsed_ms)


def _summarize(
    name: str,
    outcomes: list[_CaseOutcome],
    incidents: list[Incident],
    *,
    unit_is_episode: bool,
) -> ArmSummary:
    """Fold one arm's per-case outcomes into a summary.

    ``unit_is_episode`` says what the arm's ranked list holds: an incident
    (the Aura arm ranks episodes, identified by their subject) or the
    incident's individual facts (the baseline ranks facts).
    """
    summary = ArmSummary(name=name, cases=len(outcomes))
    if not outcomes:
        return summary

    recall_1: list[float] = []
    recall_3: list[float] = []
    recall_5: list[float] = []
    precision_3: list[float] = []
    precision_5: list[float] = []
    mrr: list[float] = []
    ndcg: list[float] = []
    reconstruction: list[float] = []
    ordered: list[float] = []
    events: list[float] = []
    latencies: list[float] = []

    for incident, outcome in zip(incidents, outcomes, strict=True):
        relevant = {incident.key} if unit_is_episode else set(incident.texts)

        recall_1.append(recall_at_k(outcome.ranked, relevant, 1))
        recall_3.append(recall_at_k(outcome.ranked, relevant, 3))
        recall_5.append(recall_at_k(outcome.ranked, relevant, 5))
        precision_3.append(precision_at_k(outcome.ranked, relevant, 3))
        precision_5.append(precision_at_k(outcome.ranked, relevant, 5))
        mrr.append(reciprocal_rank(outcome.ranked, relevant))
        ndcg.append(ndcg_at_k(outcome.ranked, relevant, 5))
        reconstruction.append(reconstruction_rate(incident.texts, outcome.returned_events))
        ordered.append(1.0 if order_preserved(incident.texts, outcome.returned_events) else 0.0)
        events.append(float(len(outcome.returned_events)))
        latencies.append(outcome.latency_ms)

    summary.recall_at_1 = statistics.fmean(recall_1)
    summary.recall_at_3 = statistics.fmean(recall_3)
    summary.recall_at_5 = statistics.fmean(recall_5)
    summary.precision_at_3 = statistics.fmean(precision_3)
    summary.precision_at_5 = statistics.fmean(precision_5)
    summary.mrr = statistics.fmean(mrr)
    summary.ndcg_at_5 = statistics.fmean(ndcg)
    summary.reconstruction_rate = statistics.fmean(reconstruction)
    summary.ordered_rate = statistics.fmean(ordered)
    summary.events_returned = statistics.fmean(events)
    summary.latency_ms_p50 = statistics.median(latencies)
    sorted_latencies = sorted(latencies)
    index = max(0, min(len(sorted_latencies) - 1, int(round(0.95 * (len(sorted_latencies) - 1)))))
    summary.latency_ms_p95 = sorted_latencies[index]
    return summary


async def run_benchmark(*, build: str = "local", keep_bank: bool = False) -> BenchmarkArtifact:
    """Build the corpus bank and measure both arms over it."""
    from hindsight_api import MemoryEngine
    from hindsight_api.models import RequestContext

    engine = MemoryEngine(
        db_url="pg0",
        memory_llm_provider="mock",
        memory_llm_api_key="",
        memory_llm_model="mock",
        skip_llm_verification=True,
    )
    await engine.initialize()

    bank_id = f"exp-rec-{uuid.uuid4().hex[:8]}"
    request_context = RequestContext(internal=True)
    artifact = BenchmarkArtifact(build=build, bank_id=bank_id, corpus_size=len(INCIDENTS))
    artifact.events_per_incident = len(INCIDENTS[0].events)

    try:
        await _build_bank(engine, bank_id, request_context)

        baseline_outcomes: list[_CaseOutcome] = []
        aura_outcomes: list[_CaseOutcome] = []
        for incident in INCIDENTS:
            baseline = await _run_baseline(engine, bank_id, incident, request_context)
            aura = await _run_aura(engine, bank_id, incident, request_context)
            baseline_outcomes.append(baseline)
            aura_outcomes.append(aura)
            artifact.cases.append(
                CaseResult(
                    incident=incident.key,
                    query=incident.query,
                    baseline_ranked=baseline.ranked,
                    baseline_events=list(baseline.returned_events),
                    baseline_ms=baseline.latency_ms,
                    aura_ranked=aura.ranked,
                    aura_events=list(aura.returned_events),
                    aura_ms=aura.latency_ms,
                )
            )

        baseline_summary = _summarize(
            "baseline (standard recall)", baseline_outcomes, list(INCIDENTS), unit_is_episode=False
        )
        aura_summary = _summarize("aura (episode recall)", aura_outcomes, list(INCIDENTS), unit_is_episode=True)
        artifact.baseline = baseline_summary.as_row()
        artifact.aura = aura_summary.as_row()
        artifact.notes = [
            "The baseline answers with facts; the Aura arm answers with episodes. "
            "The ranking metrics therefore count different units: the incident's "
            "facts for the baseline, the incident itself for the Aura arm.",
            "The baseline's answer is what standard recall returns with its default "
            "reranking; the Aura arm ranks episodes by arm fusion plus entity, "
            "temporal and completeness signals, and does not rerank them.",
            "reconstruction_rate is the share of the incident's events that came back "
            "— the measure that separates finding an incident from recovering it.",
        ]
    finally:
        if not keep_bank:
            try:
                await engine.delete_bank(bank_id, request_context=request_context)
            except Exception:
                pass
        await engine.close()

    return artifact
