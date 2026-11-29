"""The metrics: did the right incident come back, and did it come back whole?

Two families, because the two arms answer different questions.

**Ranking** — Recall@K, Precision@K, MRR, NDCG@K — ask whether the target
incident was found, and how high it came back. The unit is the incident: an
episode for the Aura arm, the facts of an incident for the standard one.

**Reconstruction** — how much of the incident came back, and in what order —
asks the question a user actually has. Finding the incident's first fact is not
the same as recovering the incident: the resolution is usually the fact a
standard recall never returns, because the question matches the symptom rather
than the fix.
"""

from __future__ import annotations

import math
from dataclasses import dataclass


def recall_at_k(ranked: list[str], relevant: set[str], k: int) -> float:
    """The share of the relevant items that made it into the top ``k``.

    With one relevant item (the target incident) this is 1.0 when it is in the
    top ``k`` and 0.0 otherwise; with several it is the share recovered.
    """
    if not relevant:
        return 0.0
    top = set(ranked[:k])
    return len(relevant & top) / len(relevant)


def precision_at_k(ranked: list[str], relevant: set[str], k: int) -> float:
    """The share of the top ``k`` that is relevant."""
    if k <= 0:
        return 0.0
    top = ranked[:k]
    if not top:
        return 0.0
    return len([item for item in top if item in relevant]) / len(top)


def reciprocal_rank(ranked: list[str], relevant: set[str]) -> float:
    """1 / the rank of the first relevant item, or 0.0 when there is none."""
    for rank, item in enumerate(ranked, start=1):
        if item in relevant:
            return 1.0 / rank
    return 0.0


def ndcg_at_k(ranked: list[str], relevant: set[str], k: int) -> float:
    """Normalized discounted cumulative gain over binary relevance."""
    if k <= 0:
        return 0.0
    gain = 0.0
    for rank, item in enumerate(ranked[:k], start=1):
        if item in relevant:
            gain += 1.0 / math.log2(rank + 1)
    ideal = sum(1.0 / math.log2(rank + 1) for rank in range(1, min(len(relevant), k) + 1))
    if ideal == 0.0:
        return 0.0
    return gain / ideal


def reconstruction_rate(expected: tuple[str, ...], returned: tuple[str, ...]) -> float:
    """The share of the incident's events that came back.

    The measure that separates "found the incident" from "recovered the
    incident": an answer that carries only the first event of four scores 0.25
    here, no matter how confidently it was ranked first.
    """
    if not expected:
        return 0.0
    returned_set = set(returned)
    return len([text for text in expected if text in returned_set]) / len(expected)


def order_preserved(expected: tuple[str, ...], returned: tuple[str, ...]) -> bool:
    """Whether the returned events keep the incident's order.

    Only the events that came back are compared: an answer missing an event has
    not got the order wrong, it has got less.
    """
    expected_order = [text for text in expected if text in set(returned)]
    actual_order = [text for text in returned if text in set(expected)]
    return expected_order == actual_order


@dataclass
class ArmSummary:
    """One arm's results over the whole corpus."""

    name: str
    cases: int = 0
    recall_at_1: float = 0.0
    recall_at_3: float = 0.0
    recall_at_5: float = 0.0
    precision_at_3: float = 0.0
    precision_at_5: float = 0.0
    mrr: float = 0.0
    ndcg_at_5: float = 0.0
    reconstruction_rate: float = 0.0
    ordered_rate: float = 0.0
    events_returned: float = 0.0
    latency_ms_p50: float = 0.0
    latency_ms_p95: float = 0.0

    def as_row(self) -> dict[str, float | int | str]:
        """The summary as a flat row, for the report and the artifact."""
        return {
            "arm": self.name,
            "cases": self.cases,
            "recall@1": round(self.recall_at_1, 4),
            "recall@3": round(self.recall_at_3, 4),
            "recall@5": round(self.recall_at_5, 4),
            "precision@3": round(self.precision_at_3, 4),
            "precision@5": round(self.precision_at_5, 4),
            "mrr": round(self.mrr, 4),
            "ndcg@5": round(self.ndcg_at_5, 4),
            "reconstruction_rate": round(self.reconstruction_rate, 4),
            "ordered_rate": round(self.ordered_rate, 4),
            "events_returned": round(self.events_returned, 2),
            "latency_ms_p50": round(self.latency_ms_p50, 2),
            "latency_ms_p95": round(self.latency_ms_p95, 2),
        }
