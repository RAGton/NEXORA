# Experience recovery

Does a question about an incident come back as the incident?

Standard recall answers a question with the memories that look like the
question. That is the right answer to "what do we know about X" and the wrong
answer to "what happened with X, and how did we fix it": an incident is a
*sequence*, and the fact that matches the question is usually only its first
line — the symptom. The resolution is the fact a keyword-and-embedding search
never ranks, because the question describes the symptom and the fix is written
in a different vocabulary.

This benchmark measures both arms over the same corpus, so the difference is
attributable to the retrieval mode rather than to the weather.

## What it measures

**Ranking** — Recall@K, Precision@K, MRR, NDCG@K — asks whether the target
incident was found and how high it came back.

**Reconstruction** — `reconstruction_rate` (the share of the incident's events
that came back) and `ordered_rate` (whether they came back in the incident's
order) — asks what a user actually wants: the story, in sequence. Finding an
incident's first fact is not the same as recovering the incident.

**Cost** — latency p50/p95 per query, and how many events the answer carried.

## The units differ, and the numbers are not directly comparable

The two arms answer with different things, so each is scored against its own
unit:

- the **baseline** ranks *facts*; an item is relevant when it belongs to the
  target incident, so several of the top K can be relevant at once;
- the **NEXORA arm** ranks *episodes*; the whole episode is the unit, so only one
  of the top K can be the target.

That asymmetry is why the baseline's Precision@K is the higher number: it can
put four facts of the same incident in the top five. Episode recall trades that
precision for the whole incident in one answer. The reconstruction metrics are
the ones that compare like with like, and the report says so in its notes.

## The corpus

29 authored incidents of four events each (`corpus.py`), each event dated and
sharing the incident's subject, which is what the NEXORA grouping needs to put an
incident together. Two properties are deliberate:

- **the incidents share vocabulary** ("we restarted the service", "the disk was
  full", "we rolled it back"), so a retrieval that matches on surface words
  alone cannot win;
- **the resolution does not repeat the subject**, which is how a real fix is
  written and what makes the difference between the two arms visible.

The corpus is retained through the real retain pipeline with a stubbed
extraction, so the bank holds exactly what `corpus.py` says it holds. The
extraction is stubbed because the benchmark is about *retrieval*: a corpus that
changed with the model would measure the model instead.

## Running it

```bash
cd hindsight-dev
uv run python -m benchmarks.experience_recovery run --out benchmarks/results/experience_recovery/local.json

# re-render a saved artifact, no queries
uv run python -m benchmarks.experience_recovery report benchmarks/experience_recovery/baseline_report.json
```

It needs no server, no LLM key and no network: the engine runs in-process on an
embedded Postgres, with local embeddings and a mock LLM whose extraction is the
corpus.

## The recorded baseline

`baseline_report.json`, measured on 2026-11-29 over the 29-incident corpus
(PostgreSQL via pg0, local sentence-transformers, local cross-encoder):

| Metric | Baseline (standard recall) | NEXORA (episode recall) |
|--------|---------------------------|------------------------|
| Recall@1 | 0.250 | **0.862** |
| Recall@3 | 0.569 | **0.966** |
| Recall@5 | 0.681 | **0.966** |
| Precision@3 | **0.759** | 0.322 |
| Precision@5 | **0.545** | 0.193 |
| MRR | **1.000** | 0.902 |
| NDCG@5 | 0.754 | **0.918** |
| Reconstruction rate | **1.000** | 0.853 |
| Order kept | 0.241 | **1.000** |
| Events returned | **4.00** | 3.41 |
| Latency p50 | 638 ms | **49 ms** |
| Latency p95 | 765 ms | **79 ms** |

What the numbers say:

- **Episode recall finds the incident.** The right episode comes back first in
  86% of the queries; the baseline puts a fact of the right incident first in
  25% of them.
- **Episode recall keeps the story in order.** Every answer it gives is in the
  incident's chronology (1.000); the baseline's facts come back ranked by
  relevance, so the chronology survives in a quarter of the answers (0.241).
- **Episode recall is an order of magnitude cheaper.** 49 ms against 638 ms,
  because it ranks episodes instead of running a cross-encoder over every
  candidate fact.
- **The baseline is not worse at finding facts.** It returns every event of the
  target incident (reconstruction 1.000 against 0.853) and its precision is
  higher by construction. What it cannot do is say which facts belong together
  or in which order they happened — which is the question the episode was asked
  for.

## Caveats

- One corpus, one embedding model, one machine. The numbers are a comparison
  between two arms, not an absolute score.
- The baseline's answer is bounded by its own token budget; a caller who asks
  for a small budget would see a smaller reconstruction rate, and the baseline's
  advantage on `reconstruction_rate` would shrink with it.
- The NEXORA arm does not rerank its episodes with a cross-encoder. That is why
  it is fast, and it is also why its ranking is weaker than the baseline's on
  the metrics where a reranker helps.
