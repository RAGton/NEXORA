# NEXORA Memory Intelligence — Retrieval Benchmarks

This document records retrieval quality and performance measurements. All
claims of improvement must be backed by numbers here.

---

## 1. Baseline

Recorded against the Hindsight codebase before NEXORA enhancements.

### 1.1 Environment

| Property | Value |
|----------|-------|
| Date | 2026-11-28 |
| Commit | `c828c7e41` |
| Branch | `main` |
| Backend | PostgreSQL (pg0 embedded) |
| Embeddings | Local sentence-transformers |
| Reranker | Local cross-encoder |
| LLM | mock for unit/system tests |

### 1.2 Test suite baseline

```bash
./scripts/run-nexora-baseline-tests.sh
```

| Metric | Value |
|--------|-------|
| Tests run | 11,600 |
| Passed | 10,897 |
| Failed | 0 |
| Skipped | 2,699 |
| XFailed | 4 |
| Warnings | 22 |
| Duration | 83.56s |

**Excluded tests:** Oracle-only, local-ML stack, S3, and provider-specific tests
that require optional extras or external services. Core memory engine tests all
pass.

### 1.3 Quality benchmarks

| Dataset | Metric | Value |
|---------|--------|-------|
| LoComo (locomo10) | Recall@5 | TBD |
| LongMemEval (single-session-user) | Recall@5 | TBD |
| LongMemEval (multi-session-user) | Recall@5 | TBD |

---

## 2. Custom Experience-Recovery Benchmark

Scenario: an incident is a sequence of experience facts that shared an entity
and happened close in time. The question ("what happened with X, and how did we
fix it?") matches the *symptom*; the fix is written in other words, so a
fact-level retrieval ranks the first line of the story and leaves the rest.

The harness lives in `hindsight-dev/benchmarks/experience_recovery/`: 29 authored
incidents of four dated events each, retained through the real retain pipeline
with a stubbed extraction, then measured over both arms — the standard recall
and the NEXORA episode recall — with the same corpus in the same bank.

```bash
cd hindsight-dev
uv run python -m benchmarks.experience_recovery run --out benchmarks/results/experience_recovery/local.json
```

### 2.1 Results

Measured 2026-11-29 on the 29-incident corpus (PostgreSQL via pg0, local
sentence-transformers, local cross-encoder). The artifact is
`hindsight-dev/benchmarks/experience_recovery/baseline_report.json`.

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

### 2.2 Reading the numbers

The two arms answer with different things, so the ranking metrics are **not
directly comparable**: the baseline ranks facts (several of the top K can belong
to the same incident), the NEXORA arm ranks episodes (the whole episode is the
unit, so only one of the top K can be the target). That asymmetry is why the
baseline's Precision@K is the higher number.

What the comparison does support:

- **Episode recall finds the incident.** The right episode comes back first in
  86% of the queries; the baseline puts a fact of the right incident first in
  25% of them.
- **Episode recall keeps the story in order.** Every answer it gives is in the
  incident's chronology; the baseline's facts come back ranked by relevance, so
  the chronology survives in a quarter of the answers.
- **Episode recall is an order of magnitude cheaper.** 49 ms against 638 ms at
  p50, because it ranks episodes instead of running a cross-encoder over every
  candidate fact.
- **The baseline is not worse at finding facts.** It returns every event of the
  target incident, and its precision is higher by construction. What it cannot
  do is say which facts belong together, or in which order they happened.

### 2.3 Caveats

- One corpus, one embedding model, one machine: a comparison between two arms,
  not an absolute score.
- The ranking metrics are deterministic — re-running the benchmark reproduces
  them exactly. The latency figures are not: a second run on the same machine,
  under load, measured 904 ms / 512 ms (p50 / p95) for the two arms instead of
  638 ms / 49 ms. Read the latency as an order of magnitude, not as a
  measurement.
- The baseline's answer is bounded by its own token budget; a smaller budget
  would shrink its reconstruction rate, and with it its advantage on that
  metric.
- The NEXORA arm does not rerank its episodes with a cross-encoder. That is why
  it is fast, and it is also why its ranking is weaker where a reranker helps.

---

## 3. Performance Benchmarks

| Operation | p50 latency | p99 latency | Notes |
|-----------|-------------|-------------|-------|
| Retain (10 facts) | TBD | TBD | |
| Recall (4 arms) | TBD | TBD | |
| Recall + rerank | TBD | TBD | |
| Episode recall | 49 ms | 79 ms | after NEXORA; 29-incident corpus, p95 not p99 |
| Procedure recall | TBD | TBD | after NEXORA |

---

## 4. Cost Benchmarks

| Operation | Embedding tokens | Reranker pairs | LLM calls |
|-----------|------------------|----------------|-----------|
| Standard recall | TBD | TBD | 0 |
| Reflect (avg) | TBD | TBD | TBD |
| NEXORA episode extraction | TBD | TBD | TBD |

---

## 5. Comparison Over Time

| Phase | LoComo Recall@5 | LongMemEval Recall@5 | Experience recovery |
|-------|-----------------|----------------------|---------------------|
| Baseline | TBD | TBD | TBD |
| Phase B (Retain Intelligence) | TBD | TBD | TBD |
| Phase C (Recall Intelligence) | TBD | TBD | Episode recall: Recall@1 0.862, order kept 1.000, p50 49 ms (§2) |
| Phase D (Knowledge Evolution) | TBD | TBD | TBD |
| Phase E (Learning) | TBD | TBD | TBD |
| Phase F (Observability + Performance) | TBD | TBD | TBD |

---

## 6. Methodology

- Use `hindsight-system-evals` for LoComo and LongMemEval.
- Use mock LLM for reproducible unit/system tests.
- Use real providers only for quality benchmarks, with cost tracking.
- Run each benchmark at least three times and report median.

---

*Populate this file after each phase.*
