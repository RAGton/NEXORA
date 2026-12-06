# NEXORA Memory Intelligence — Recall Intelligence (Phase C)

This document proposes the Phase C architecture. It is based on the existing
recall pipeline:

- `engine/search/retrieval.py` — orchestrates semantic/BM25/graph/temporal arms.
- `engine/memories/postgres.py::recall_unified()` — Postgres store entry point.
- `engine/search/fusion.py` — RRF/interleave fusion.
- `engine/search/reranking.py` — cross-encoder reranking + recency/temporal/proof boosts.
- `api/http.py` — `POST /v1/default/banks/{bank_id}/memories/recall`.

> **Status:** Episode Recall is implemented (§3). Relational (§4) and Temporal
> (§5) are still proposals. What follows is the design, with the implemented
> parts marked.

## 1. Design Principles

1. **Reuse the existing recall arms.** NEXORA recall modes are wrappers that call
the same semantic/BM25/graph/temporal machinery with different candidate
filters and assembly logic.
2. **No changes to `POST /v1/default/banks/{bank_id}/memories/recall`.**
NEXORA endpoints live under `/v1/default/banks/{bank_id}/aura/recall/...` today;
they move to `nexora/recall/...` in ADR-0018 Etapa C, with the old path kept as a
deprecated alias.
3. **Bank isolation by construction.** Every query includes `bank_id` and the
Postgres store already scopes tables by schema/bank.
4. **Episode-aware context assembly.** Episode recall returns the full episode
sequence, not just the matching fact.
5. **Observability.** Each NEXORA recall mode writes to the existing `SearchTrace`
so latency and evidence are visible.

## 2. Proposed Endpoints

**Exists today** (moves to `nexora/` in ADR-0018 Etapa C, with the old path kept as a
deprecated alias):

| Endpoint | Purpose |
|----------|---------|
| `POST /v1/default/banks/{bank_id}/aura/recall/episodes` | Retrieve full episodes matching a query. |

**Planned** (Fase C do roadmap — ainda nao existem):

| Endpoint | Purpose |
|----------|---------|
| `POST /v1/default/banks/{bank_id}/aura/recall/relational` | Spread activation from an entity across links. |
| `POST /v1/default/banks/{bank_id}/aura/recall/temporal` | Retrieve facts/events inside an explicit or inferred time window. |

Request/response shapes will mirror `RecallRequest`/`RecallResponse` with
mode-specific options:

- `episodes`: optional `episode_id`, `include_closed`, `min_episode_size`.
- `relational`: `entity`, `depth` (1-3), `link_types`.
- `temporal`: `temporal_window` or `temporal_relation` (`before`, `after`, `during`).

## 3. Episode Recall — implemented

### 3.1 What it does

1. Run the standard semantic + BM25 arms restricted to `fact_type='experience'`,
   through the same `retrieve_all_fact_types_parallel` the standard recall uses.
   Nothing embeds anything new: the query vector is the one the engine already
   produced.
2. Fuse the arms with the same RRF the standard recall fuses with, and read
   `memory_units.episode_id` for the candidates that survived.
3. Read the episode rows and **every** unit of those episodes — the whole
   sequence, not the subset the query matched.
4. Score each episode and rank them:
   `0.55·arm + 0.20·entity + 0.10·temporal + 0.15·completeness`
   - **arm** — the episode's matched units' RRF scores, summed and scaled
     against the best episode;
   - **entity** — the share of the episode's entities the query names;
   - **temporal** — closeness of the episode's span to the query's window, or
     its recency when the query names no window (the same decay recall uses);
   - **completeness** — how many events the episode has, capped at five.
5. Assemble the answer: the events in chronological order, each with the id of
   the memory it was read from, plus the subsets classified as decisions and as
   state changes.

### 3.2 Where the pieces live

| Piece | Path |
|-------|------|
| Assembly and scoring | `engine/aura/recall/episodes.py` |
| Engine entry point | `MemoryEngine.recall_episodes_async()` |
| Episode rows (the `episodes` table) | `engine/aura/store.py` |
| Episode's units (`memory_units.episode_id`) | `engine/memories/pg/episodes.py` |
| HTTP endpoint and models | `api/http.py` |
| Diagnostics | the existing `SearchTrace`, with an added `nexora` section |

### 3.3 Decisions worth knowing

- **`memory_units` is store-owned.** The episode link lives on `memory_units`,
  so reading it goes through the memories store (`get_episode_ids_for_units`,
  `get_episode_units`), not through raw SQL in the NEXORA package. The `episodes`
  table is NEXORA's own, so it is read there.
- **Both store methods have safe defaults.** A store that does not group
  memories into episodes answers with an empty mapping and an empty list, so
  adding the capability did not change the contract for out-of-tree stores.
- **The response distinguishes what is stored from what is derived.** Every
  event is a stored fact with a `memory_id`; the chronology is a relationship
  the episode asserts; the `summary` is whatever was stored with the episode
  (mechanically accumulated from its facts, not an LLM narrative). Events with
  no timestamp come last, because their place in the sequence is unknown.
- **The standard recall is untouched.** The new mode shares the retrieval
  machinery, not the code path.
- **The diagnostics ride the existing trace, typed.** `SearchTrace` gained an
  optional `aura` section (`AuraDiagnostics`), rather than NEXORA bringing a
  second tracing system or the section being a loose dict. A standard recall
  carries `None` there, exactly as before.

### 3.4 Measured against the standard recall

See [`docs/research/retrieval-benchmarks.md`](../research/retrieval-benchmarks.md)
for the full numbers, and `hindsight-dev/benchmarks/experience_recovery/` for
the harness. Over a 29-incident corpus: the right episode comes back first in
86% of the queries (against 25% for a fact of the right incident), every answer
keeps the chronology (against 24%), and the p50 latency is 49 ms against 638 ms.

## 4. Relational Recall

1. Resolve the seed entity via `entities` / `unit_entities`.
2. Walk `memory_links` and `entity_cooccurrences` up to `depth` hops.
3. Collect memory units touched by the walk.
4. Optionally filter by `link_type`.
5. Return facts with a `path` field showing how they were reached.

Implementation location: `engine/aura/recall/relational.py`.

## 5. Temporal Recall

1. Use `engine/search/temporal_extraction.py` to resolve the window.
2. Run the existing temporal arm (`recall_unified` with `temporal_window`).
3. Augment results with episode boundaries when available.
4. Support `recall_at_point_in_time` by filtering on `valid_from` / `valid_until`
metadata once Phase D fields land.

Implementation location: `engine/aura/recall/temporal.py`.

## 6. Context Assembly

A shared `engine/aura/context_assembly.py` module will:

- Deduplicate across recall modes.
- Respect token budgets.
- Order facts by temporal sequence inside an episode.
- Attach provenance metadata (`aura_provenance_kind`, `aura_provenance_confidence`).

## 7. HTTP Wiring

The episode endpoint is registered inline in `api/http.py`, alongside the other
bank-scoped routes, with its own models (`AuraEpisodeRecallRequest`,
`AuraEpisodeRecallResponse`, `AuraEpisodeResponse`, `AuraEpisodeEventResponse`).
The relational and temporal modes will follow the same pattern.

The endpoint reuses the recall admission lane and the recall precheck, and it
is registered in `_TRACED_OPERATION_ROUTES` so its traces are named after the
operation it performs.

## 8. Tests

- `tests/test_aura_recall_episodes.py` — the assembly and the scoring, plus the
  store reads against a real Postgres.
- `tests/test_aura_recall_episodes_api.py` — the endpoint, end to end over the
  real retain pipeline.
- `hindsight-system-tests/tests/test_120_aura_episode_recall.py` — the blackbox
  story: a real server, the published client, nothing internal.

Each must verify bank isolation, empty-result behavior, and that original recall
remains untouched.

## 9. Acceptance Criteria

- [ ] Three endpoints registered and responding.
- [ ] Episode recall returns full sequences, not isolated facts.
- [ ] Relational recall paths are bounded and deterministic.
- [ ] Temporal recall reuses existing temporal arm.
- [ ] Baseline suite still passes with 0 failures.
- [ ] Quality benchmark (experience-recovery scenario) shows improvement over baseline.
