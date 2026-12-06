# NEXORA Memory Engine — Roadmap

Phased delivery plan. Each phase ends with tests, documentation update, and
benchmark recording.

---

## Phase A — Audit and Baseline ✅ COMPLETE

**Goal:** understand the codebase and establish a measurable baseline.

- [x] Map architecture (retain, recall, reflect, consolidation, schema).
- [x] Identify existing test and benchmark infrastructure.
- [x] Run baseline tests and record results.
- [x] Create baseline test runner `scripts/run-nexora-baseline-tests.sh`.
- [x] Document findings in `docs/research/implementation-audit.md`.
- [x] Create architecture docs:
  - `docs/architecture/nexora-memory-engine.md`
  - `docs/architecture/memory-model.md`
  - `docs/architecture/retrieval-engine.md`
  - `docs/architecture/learning-engine.md`


- [ ] Record LoComo / LongMemEval baseline scores (requires real providers + datasets).

**Deliverables:** audit docs + baseline numbers.

---

## Phase B — Retain Intelligence ✅ COMPLETE

**Goal:** improve intake quality and episode grouping.

- [x] Additive schema migration: `episodes` table + `memory_units.episode_id`.
- [x] Intake classifier (`memory_kind`): preference, technical, experience,
      decision, transient, state_change, disposable.
- [x] Episode grouping during retain (shared entities + temporal proximity).
- [x] Provenance enrichment: `nexora_provenance_kind`,
      `nexora_provenance_confidence`, `nexora_source_document_id`,
      `nexora_attachment_ids`.
- [x] Working memory table + promotion rules (persist / working_memory / drop).
- [x] Tests: `tests/test_nexora_retain.py`, `tests/test_nexora_episodes.py`,
      `tests/test_nexora_provenance.py`, `tests/test_nexora_working_memory.py`.

**Deliverables:** smarter retain + episode recovery tests.

---

## Phase C — Recall Intelligence

**Goal:** retrieve experiences, relations, and history, not just similar facts.

Architecture proposal: [`docs/architecture/recall-intelligence.md`](./recall-intelligence.md)

- [x] `POST /v1/default/banks/{id}/nexora/recall/episodes` — **implemented.**
      The endpoint, the engine (`engine/nexora/recall/episodes.py`), the store
      reads and the tests are in; the standard recall is untouched.
- [ ] `POST /v1/default/banks/{id}/nexora/recall/relational`
- [ ] `POST /v1/default/banks/{id}/nexora/recall/temporal`
- [ ] Context assembly module (`engine/nexora/context_assembly.py`).
- [x] Extend `SearchTracer` for NEXORA diagnostics (an optional `nexora` section
      on the existing `SearchTrace`).
- [x] Tests: episode reconstruction (`tests/test_nexora_recall_episodes.py`,
      `tests/test_nexora_recall_episodes_api.py`, and the blackbox story
      `hindsight-system-tests/tests/test_120_nexora_episode_recall.py`).
- [x] Benchmarks: the experience-recovery benchmark
      (`hindsight-dev/benchmarks/experience_recovery/`) measures the episode
      recall against the standard recall; the recorded baseline is in
      [`docs/research/retrieval-benchmarks.md`](../research/retrieval-benchmarks.md).

**Acceptance criteria:**
1. Three endpoints registered and responding. — *partially: the episode endpoint
   is; relational and temporal are not.*
2. Episode recall returns full sequences, not isolated facts. ✅
3. Relational recall paths are bounded and deterministic. — *not started.*
4. Temporal recall reuses the existing temporal arm. — *not started.*
5. Baseline suite passes with 0 failures. ✅
6. Experience-recovery benchmark improves over baseline. ✅
   (Recall@1 0.250 → 0.862; chronology kept 0.241 → 1.000; latency p50
   638 ms → 49 ms.)

**Deliverables:** new recall modes + benchmark improvement evidence.

---

## Phase D — Knowledge Evolution

**Goal:** handle time, contradiction, and history safely.

- [ ] Additive schema: `valid_from`, `valid_until`, `superseded_by`,
      `memory_unit_history`.
- [ ] Contradiction detection in consolidation.
- [ ] `recall_at_point_in_time` support.
- [ ] History exposure in recall responses.
- [ ] Tests: contradiction, validity windows, history preservation.

**Deliverables:** temporal knowledge safety.

---

## Phase E — Learning (Procedural Memory)

**Goal:** build evidence-backed reusable procedures.

- [ ] Additive schema: `procedures`, `procedure_history`.
- [ ] Episode closure detection.
- [ ] Procedure extraction from closed episodes.
- [ ] Outcome reporting API.
- [ ] Validation checker (evidence required).
- [ ] `POST /banks/{id}/nexora/recall/procedures`
- [ ] Reflect tools for procedures.
- [ ] Tests: success, failure, invalid-evidence rejection.

**Deliverables:** procedural memory subsystem.

---

## Phase F — Observability and Performance

**Goal:** diagnose retrieval and optimize real bottlenecks.

- [ ] Lightweight recall diagnostics always on.
- [ ] Structured trace storage (opt-in, TTL).
- [ ] Benchmark suite: Recall@K, Precision@K, MRR, NDCG, latency, tokens.
- [ ] Profile SQL queries and indexes.
- [ ] Optimize only measured bottlenecks.
- [ ] Update `docs/research/retrieval-benchmarks.md`.

**Deliverables:** observability + performance numbers.

---

## Acceptance Gates

- No phase is complete until:
  1. Tests pass.
  2. Migrations are additive and backward-compatible.
  3. Existing API contracts are preserved.
  4. Benchmarks are recorded.
  5. Documentation is updated.

---

*Last updated: 2026-11-29*
