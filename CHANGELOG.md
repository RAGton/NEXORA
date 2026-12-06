# Changelog

All notable changes to the NEXORA Memory Engine evolution will be documented here.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

- Phase A audit and architecture documentation:
  - `docs/research/implementation-audit.md`
  - `docs/architecture/nexora-memory-engine.md`
  - `docs/architecture/memory-model.md`
  - `docs/architecture/retrieval-engine.md`
  - `docs/architecture/learning-engine.md`
  - `docs/research/retrieval-benchmarks.md`
  - `docs/roadmap.md`
- Baseline test runner: `scripts/run-nexora-baseline-tests.sh`.
  (Os arquivos de teste em disco ainda se chamam `test_aura_*` ate a Etapa B da ADR-0018.)
- Recorded baseline test results in `docs/research/retrieval-benchmarks.md`.
- Phase B (Retain Intelligence):
  - Additive Alembic migration `d8db3b253158` creating `episodes`, `procedures`,
    `procedure_history`, `working_memory`, `memory_unit_history` and adding
    `episode_id` to `memory_units` and `invalidated_memory_units`.
  - NEXORA engine package under `hindsight_api/engine/nexora/`:
    - `models.py` — NEXORA-specific dataclasses.
    - `classifier.py` — heuristic intake classifier.
    - `episodes.py` — experience-fact episode grouping with deterministic,
      idempotent episode IDs.
    - `store.py` — persistence for NEXORA tables.
    - `retain_hook.py` — classification + episode grouping + working-memory hook.
    - `provenance.py` — provenance kind/confidence/source/attachment enrichment.
    - `promotion.py` — persistence decision rules (drop / working_memory / persist).
    - `working_memory.py` — working memory persistence, promotion and expiration.
  - Integration with the retain orchestrator via the memories store interface;
    only the Postgres store links `memory_units.episode_id`.
  - Tests:
    - `tests/test_nexora_retain.py`
    - `tests/test_nexora_episodes.py`
    - `tests/test_nexora_provenance.py`
    - `tests/test_nexora_working_memory.py`
- Phase C (Recall Intelligence) — Episode Recall:
  - `POST /v1/default/banks/{bank_id}/nexora/recall/episodes` — retrieves the
    episodes a query belongs to, each one whole: its events in chronological
    order, each carrying the id of the memory it was read from, its timestamps
    and its provenance. The standard recall endpoint is unchanged.
  - `engine/nexora/recall/episodes.py` — the assembly and the scoring. The
    candidates come from the same semantic/BM25/graph/temporal arms the
    standard recall uses, fused with the same RRF; an episode is scored by
    `0.55·arm + 0.20·entity + 0.10·temporal + 0.15·completeness`.
  - `MemoryEngine.recall_episodes_async()` — the engine entry point.
  - `engine/memories/pg/episodes.py` — reads the episode link on
    `memory_units`, with `get_episode_ids_for_units()` and
    `get_episode_units()` added to the `MemoriesExtension` interface (both with
    safe defaults, so a store that does not group memories into episodes needs
    no change).
  - `engine/nexora/store.py` — reads the `episodes` table, and writes it through
    the schema-qualified table name so a tenant's rows land in the tenant's
    schema.
  - `engine/search/trace.py`, `engine/search/tracer.py` — the existing
    `SearchTrace` gained an optional `nexora` section, so the NEXORA diagnostics
    travel with the phases and the arm results instead of in a second tracing
    system.
  - Tests:
    - `tests/test_nexora_recall_episodes.py` — the assembly, the scoring and the
      store reads against a real Postgres.
    - `tests/test_nexora_recall_episodes_api.py` — the endpoint, end to end over
      the real retain pipeline.
    - `hindsight-system-tests/tests/test_120_nexora_episode_recall.py` — the
      blackbox story: a real server, the published client, nothing internal.
  - Benchmark: `hindsight-dev/benchmarks/experience_recovery/` measures the
    episode recall against the standard recall over a 29-incident corpus. The
    recorded baseline is in
    `hindsight-dev/benchmarks/experience_recovery/baseline_report.json` and in
    `docs/research/retrieval-benchmarks.md`: the right episode comes back first
    in 86% of the queries (against 25% for a fact of the right incident), every
    answer keeps the chronology (against 24%), and the p50 latency is 49 ms
    against 638 ms in the recorded run (latency varies between runs; the
    ranking metrics do not).
  - Docs: `hindsight-docs/docs/developer/api/nexora-episodes.mdx` (the endpoint),
    `docs/architecture/recall-intelligence.md` and `docs/roadmap.md` (Phase C,
    episode recall only).

### Changed

- `down_revision` of migration `d8db3b253158` set to `kbtok1a2b3c4` so the
  Alembic DAG remains single-headed.
- `hindsight_api/engine/memories/pg/writes.py` now owns the
  `UPDATE memory_units SET episode_id = ...` statement.
- `hindsight_api/engine/memories/base.py` and
  `hindsight_api/engine/memories/postgres.py` expose
  `apply_nexora_retain_enrichment()`.
- `hindsight_api/engine/nexora/store.py` writes the `episodes` table through the
  schema-qualified table name. The unqualified name put a tenant's episodes in
  whichever schema the connection happened to resolve to.
- The published Python client gained `recall_episodes()` / `arecall_episodes()`
  for the new endpoint, and the OpenAPI spec and the generated clients were
  regenerated.

---

## Historical Hindsight releases

See upstream repository `https://github.com/vectorize-io/hindsight` for releases
prior to the NEXORA Memory Engine fork.
