# NEXORA Memory Intelligence — Implementation Audit

> Phase A deliverable, updated during Phase B. Baseline architectural map of
> the Hindsight fork and NEXORA additions.

Repository: `https://github.com/RAGton/hindsight-auradesk`
Upstream reference: `https://github.com/vectorize-io/hindsight`
Branch audited: `main`
Head: `c828c7e41`
Date: 2026-11-28

---

## 1. Executive Summary

Hindsight is already a sophisticated memory engine, not a bare RAG wrapper. The
Python backend (`hindsight-api-slim/hindsight_api`) implements:

- Multi-strategy recall (semantic + BM25 + graph + temporal).
- Cross-encoder reranking with recency/temporal/proof boosts.
- LLM-based fact extraction with entities, temporal bounds, and causal links.
- Background consolidation that turns facts into observations.
- Reflect agent with tool-use retrieval over mental models, observations, and raw facts.
- PostgreSQL/pgvector schema with Alembic migrations.

The goal of the NEXORA memory intelligence layer is not to replace this foundation, but to
strengthen it along five dimensions:

1. **Episodic memory** — recover full experience sequences, not atomic facts.
2. **Semantic memory** — better fact provenance, confidence, contradiction handling.
3. **Procedural memory** — validated, reusable operational knowledge.
4. **Relational memory** — richer entity/relation traversal.
5. **Temporal memory** — explicit validity windows and history preservation.

This audit identifies what already exists, where the gaps are, and a safe,
incremental path forward.

---

## 2. Monorepo Layout

> Enriched with architectural map from codebase exploration.

| Package | Purpose | Notes |
|--------|---------|-------|
| `hindsight-api-slim/` | Core FastAPI Python server (the engine). | All memory-engine work happens here. |
| `hindsight-api/` | Published distribution with CLI entrypoints. | `hindsight-api`, `hindsight-worker`, `hindsight-local-mcp`, `hindsight-admin`. |
| `hindsight-embed/` | Local Python CLI/daemon manager. | Launches API or connects to remote. |
| `hindsight-clients/python/` | Auto-generated Python SDK + hand wrapper. | `hindsight_client_api/` + `hindsight_client/`. |
| `hindsight-control-plane/` | Next.js admin UI. | |
| `hindsight-cli/` | Rust CLI. | Progenitor-generated client. |
| `hindsight-system-tests/` | Blackbox end-to-end tests. | 128 test files. |
| `hindsight-system-evals/` | Quality benchmarks (LoComo, LongMemEval). | Required baseline for recall improvements. |
| `hindsight-integrations/*/` | ~40 framework integrations. | LiteLLM, CrewAI, LangGraph, Pydantic AI, Claude Code, etc. |
| `hindsight-extensions/*/` | Extension implementations. | Tenancy, memory defense, bank LLM routing. |

---

## 3. Memory Lifecycle (Detailed)

### Retain

```
HTTP/MCP retain
  → api/http.py POST /v1/default/banks/{bank_id}/memories/retain
  → MemoryEngine.retain_batch_async()  (engine/interface.py contract)
  → retain/orchestrator.py::retain_batch()
       ├── fold/merge batches (retain/fold.py)
       ├── Memory Defense regex redaction
       ├── chunking + document body accumulation
       └── fact_extraction.py::extract_facts_from_text()
              LLM → ExtractedFact (what|when|where|who|why|fact_type|entities|causal_relations)
  → retain/entity_processing.py + memories/pg/entity_resolver.py
  → retain/embedding_processing.py::generate_embeddings_batch()
  → retain/link_creation.py (temporal / semantic / causal links)
  → memories/postgres.py + memories/pg/writes.py::insert_facts()
  → engine/aura/retain_hook.py::apply_aura_retain_enrichment()
       ├── classify intake (memory_kind)
       ├── enrich provenance (kind, confidence, source, attachments)
       ├── decide persistence (drop / working_memory / persist)
       ├── save transient items to working_memory
       └── group persistent experience facts into episodes
  → memories/pg/writes.py::update_memory_unit_episode_ids()
  → async_operations enqueues consolidation
```

### Recall

```
HTTP/MCP recall/reflect
  → search/retrieval.py::retrieve_all_fact_types_parallel()
       ├── temporal_extraction.py (date window)
       └── memories/postgres.py::recall_unified()
              ├── semantic vector search (pgvector HNSW/DiskANN/vchord)
              ├── BM25 full-text search
              ├── temporal search (date-filtered vector)
              └── graph arm via link_expansion.py::LinkExpansionRetriever
  → search/fusion.py::reciprocal_rank_fusion() or interleave_fusion()
  → search/reranking.py::CrossEncoderReranker.rerank()
  → apply recency / temporal proximity / proof_count boosts
  → response_models.py::RecallResult
```

### Reflect

```
reflect/agent.py::run_reflect_agent()
  → agent loop (max 10 iterations)
  → tools: search_mental_models, read_mental_models, search_observations, recall, expand, done
  → hierarchical retrieval: mental models → observations → raw facts
  → final synthesis prompt
  → optional structured output extraction
```

### Consolidation

```
consolidation/consolidator.py::run_consolidation_job()
  → reads unconsolidated world/experience facts
  → triage_facts groups candidates
  → LLM decides create/update/delete/merge observations
  → writes observation rows (fact_type='observation')
  → tracks provenance via source_memory_ids / observation_sources / history
  → triggers mental model refresh
```

---

## 4. Component Deep Map

| Package | Purpose |
|--------|---------|
| `hindsight-api-slim/` | Core FastAPI Python server (the engine). |
| `hindsight-api/` | Published distribution with CLI entrypoints. |
| `hindsight-control-plane/` | Next.js admin UI. |
| `hindsight-cli/` | Rust CLI (progenitor-generated client). |
| `hindsight-clients/` | Generated SDKs. |
| `hindsight-system-tests/` | Blackbox end-to-end tests. |
| `hindsight-system-evals/` | Quality benchmarks (LoComo, LongMemEval, etc.). |
| `hindsight-extensions/` | Server extension slots. |
| `hindsight-embed/` | Local daemon manager. |

All memory-engine work happens inside `hindsight-api-slim/hindsight_api`.

---

## 5. Core Python Architecture (Compact)

### 3.1 Module map

```
hindsight_api/
├── api/
│   ├── http.py              # FastAPI routes: banks, retain, recall, reflect,
│   │                        # consolidation, entities, pages, mental models
│   └── mcp.py               # Model Context Protocol server
├── engine/
│   ├── memory_engine.py     # Main orchestrator: bank ops, recall, reflect, pages
│   ├── llm_wrapper.py       # Multi-provider LLM abstraction
│   ├── llm_interface.py     # Provider-agnostic call interface
│   ├── embeddings.py        # Embedding providers (local + remote)
│   ├── cross_encoder.py     # Reranker providers (local + remote)
│   ├── query_analyzer.py    # Query intent / temporal analysis
│   ├── decision_model.py    # Decision/routing models
│   ├── bank_stats_cache.py  # Cached bank metadata
│   ├── document_history.py  # Append/observation change tracking
│   ├── retain/
│   │   ├── orchestrator.py  # Retain pipeline coordinator
│   │   ├── fact_extraction.py # LLM fact extraction (Fact, ExtractedFact)
│   │   ├── entity_labels.py # Custom entity label schemas
│   │   ├── attachment_store.py
│   │   └── types.py         # ProcessedFact, CausalRelation
│   ├── search/
│   │   ├── retrieval.py     # 4-way parallel retrieval orchestrator
│   │   ├── fusion.py        # RRF and interleave fusion
│   │   ├── reranking.py     # Cross-encoder + combined score
│   │   ├── tracer.py        # Search trace collector
│   │   ├── graph_retrieval.py
│   │   ├── temporal_extraction.py
│   │   └── types.py         # RetrievalResult, MergedCandidate, ScoredResult
│   ├── memories/
│   │   ├── base.py          # MemoriesExtension interface (store abstraction)
│   │   ├── postgres.py      # Default Postgres store
│   │   └── pg/              # SQL implementations
│   │       ├── recall.py
│   │       ├── link_expansion.py
│   │       ├── links.py
│   │       ├── entity_resolver.py
│   │       ├── reads.py, writes.py, documents.py, graph.py, ...
│   ├── consolidation/
│   │   ├── consolidator.py  # Observation creation/update/dedup
│   │   ├── triage.py        # Fact grouping for consolidation
│   │   └── prompts.py
│   ├── reflect/
│   │   ├── agent.py         # Reflect agent loop
│   │   ├── tools.py         # Tools: search_mental_models, search_observations, recall
│   │   ├── tools_schema.py
│   │   ├── prompts.py
│   │   └── models.py
│   ├── knowledge/           # Knowledge banks / pages (mental models as docs)
│   │   ├── service.py
│   │   ├── store.py
│   │   └── routes.py
│   ├── db/                  # Database backend abstraction (PostgreSQL + Oracle)
│   │   ├── postgresql.py, ops_postgresql.py
│   │   ├── oracle.py, ops_oracle.py
│   │   └── ops.py
│   └── providers/           # LLM provider implementations
│       ├── openai_compatible_llm.py
│       ├── anthropic_llm.py
│       ├── gemini_llm.py
│       ├── litellm_llm.py
│       └── ...
├── alembic/versions/        # ~100 migrations, PG + Oracle dual paths
├── extensions/              # Auth, tenancy, operation validators, memory defense
└── config.py                # HindsightConfig (central configuration)
```

### 3.2 Key classes

| Class | File | Responsibility |
|-------|------|----------------|
| `MemoryEngine` | `engine/memory_engine.py` | Top-level orchestrator for retain/recall/reflect/consolidation/pages. |
| `MemoriesExtension` | `engine/memories/base.py` | Storage abstraction for all memory-owned tables. |
| `PostgresMemories` | `engine/memories/postgres.py` | Default SQL-backed store. |
| `KnowledgeService` | `knowledge/service.py` | Mental models / pages lifecycle. |
| `Consolidator` logic | `engine/consolidation/consolidator.py` | Background observation synthesis. |
| `SearchTracer` | `engine/search/tracer.py` | Recall observability. |
| `CrossEncoderReranker` | `engine/search/reranking.py` | Neural reranking + combined scoring. |
| `EntityResolver` | `engine/memories/pg/entity_resolver.py` | Entity extraction and canonicalization. |
| `LLMProvider` / `AnyLLMProvider` | `engine/llm_wrapper.py` | Provider abstraction. |

---

## 4. Database Schema (PostgreSQL)

Managed by Alembic. Initial schema in
`hindsight_api/alembic/versions/5a366d414dce_initial_schema.py`.

### 4.1 Core tables

| Table | Purpose |
|-------|---------|
| `banks` | Memory-bank namespace (was `personality`, now `disposition`). |
| `documents` | Raw uploaded/appended content, chunked into `chunks`. |
| `chunks` | Document slices sent to the extractor. |
| `memory_units` | Canonical memory rows: facts, experiences, observations. |
| `entities` | Canonical entity registry per bank. |
| `unit_entities` | Many-to-many: memory_unit ↔ entity. |
| `entity_cooccurrences` | Undirected entity co-occurrence counts. |
| `memory_links` | Typed edges between memory_units (`temporal`, `semantic`, `entity`, `causes`, `caused_by`, `enables`, `prevents`). |
| `mental_models` | Pinned reflections / synthetic documents. |
| `observation_sources` / history tables | Provenance and versioning for observations. |
| `attachments` | Uploaded files linked to documents. |
| `async_operations` | Background job state (retain/consolidation/refresh). |
| `llm_requests` | LLM call tracing. |
| `audit_log` | Audit events. |
| `file_storage` | Blob storage for uploads. |

### 4.2 `memory_units` columns relevant to NEXORA

- `id`, `bank_id`, `document_id`
- `text`, `context`, `embedding` (`Vector(384)`)
- `event_date`, `occurred_start`, `occurred_end`, `mentioned_at`
- `fact_type` — `world`, `experience`, `observation`, `bank` directive
- `confidence_score`
- `access_count`
- `metadata` JSONB — `source_memory_ids`, `attachment_ids`, `observation_scopes`, `consolidated`, history
- `search_vector` — full-text index source
- `tags`

### 4.3 Indexes of note

- `idx_memory_units_embedding` — pgvector HNSW/DiskANN/Vchord (per config).
- `idx_memory_units_text_search` — native GIN tsvector, or BM25 via pg_search/vchord/pg_textsearch.
- Per-bank per-fact-type date indexes.
- `idx_memory_links_unique` — `(from_unit_id, to_unit_id, link_type, COALESCE(entity_id,...))`.

---

## 5. Memory Lifecycle

### 5.1 Ingestion (Retain)

```
HTTP POST /banks/{id}/retain
  → api_retain (hindsight_api/api/http.py:9902)
  → MemoryEngine.retain_batch
  → chunk / append guard / Memory Defense screening
  → fact_extraction.extract_facts_from_text
       LLM returns ExtractedFact[] with what/when/where/who/why,
       fact_type (world | assistant), entities[], causal_relations[]
  → ProcessedFact (retain/types.py)
  → entity_resolver.resolve_entities
  → writes.insert_facts (memory_units + unit_entities + memory_links)
  → async_operations row enqueued for consolidation
```

**What already supports NEXORA goals:**

- Fact typing (`world` vs `experience`/assistant).
- Temporal extraction (`occurred_start`, `occurred_end`, `mentioned_at`).
- Entity extraction and canonicalization.
- Causal relation extraction within a chunk.
- Source memory provenance on observations.
- Idempotent retain via `operation_id` and content hashing.
- Async crash recovery via `async_operations` checkpoints.

**Gaps for NEXORA:**

- No explicit `episode` grouping across related facts.
- No classification into preference / technical / decision / disposable.
- No provenance confidence separate from fact confidence.
- No explicit "proposed vs executed" procedure distinction.
- Working memory is not modelled separately.

### 5.2 Retrieval (Recall)

```
HTTP POST /banks/{id}/recall
  → api_recall
  → query_analyzer / temporal_extraction
  → retrieve_all_fact_types_parallel
       semantic arm  → vector similarity
       bm25 arm      → full-text/BM25
       graph arm     → seed from dense results, walk memory_links + entities
       temporal arm  → date-window filter + semantic threshold
  → reciprocal_rank_fusion or interleave_fusion
  → CrossEncoderReranker.rerank
  → apply_combined_scoring (CE + recency + temporal proximity + proof_count)
  → assemble context, optional include_chunks / source_memory_ids
  → SearchTracer (optional)
```

**What already supports NEXORA goals:**

- Hybrid retrieval (4 arms).
- Entity/graph expansion.
- Temporal filtering.
- Recency and evidence-strength scoring.
- Detailed tracing via `SearchTracer`.

**Gaps for NEXORA:**

- No explicit episodic reconstruction (recover the whole Proxmox→backup→failure sequence).
- No relational depth budget exposed to callers.
- No context assembly that groups experiences and eliminates redundancy.
- Ranking weights are global, not per-objective.

### 5.3 Reflection (Reflect)

```
HTTP POST /banks/{id}/reflect
  → Reflect agent loop (engine/reflect/agent.py)
  → tools: search_mental_models, read_mental_models, search_observations, recall
  → iterates up to 10 rounds
  → produces answer (optionally structured via response_schema)
```

**What already supports NEXORA goals:**

- Agentic evidence gathering.
- Hierarchical retrieval (mental models → observations → raw facts).
- Structured output extraction.

**Gaps for NEXORA:**

- Does not explicitly classify conclusions as fact/inference/hypothesis/procedure.
- No contradiction/contradiction-resolution workflow.
- No explicit pattern/error-recurrence detection.
- No procedural recommendation with evidence links.

### 5.4 Consolidation

```
background worker → run_consolidation_job
  → triage_facts groups candidate facts
  → LLM decides CREATE / UPDATE / FOLD / KEEP per group
  → semantic dedup (_DedupDecision) merges near-duplicate observations
  → writes observation memory_units (fact_type='observation')
  → tracks provenance via source_memory_ids and history
```

**What already supports NEXORA goals:**

- Bottom-up knowledge synthesis.
- Proof counts and source memory lists.
- Observation history / versioning.
- Semantic deduplication.
- Temporal bounds aggregation.

**Gaps for NEXORA:**

- No explicit contradiction detection and confidence re-evaluation.
- No procedure extraction from successful/failed experience sequences.
- No validity-window tracking (`valid_from`, `valid_until`).
- History is kept but not exposed as a first-class temporal query.

---

## 6. Existing Test Baseline

### 6.1 Unit / integration tests

```bash
cd hindsight-api-slim
uv run pytest tests/
```

Key test areas already present:

- `test_retain*.py` — ingestion, chunking, idempotency.
- `test_recall*.py` — retrieval, ranking, reranking, tags.
- `test_consolidation*.py` — observation lifecycle, dedup, triage.
- `test_reflect*.py` — reflect agent, tools, structured output.
- `test_entities*.py` — entity resolution, graph.
- `test_mental_model*.py` — pages / mental models.
- `test_temporal*.py` — temporal retrieval.
- `test_contradiction*.py` — contradiction handling.
- `test_deduplication*.py` — dedup behavior.
- `test_bank_isolation*.py` — multi-tenancy.

### 6.2 Blackbox system tests

```bash
cd hindsight-api-slim && uv sync --frozen --extra embedded-db
cd hindsight-system-tests && uv run pytest tests/ -v
```

These exercise the full server through the generated Python client with stub
LLM/embedder/reranker. Many tests map directly to NEXORA goals:

- `test_70_entities_and_graph.py`
- `test_72_entity_resolution.py`
- `test_73_decision_model_recall.py`
- `test_74_entity_links.py`
- `test_27_observations_in_recall.py`
- `test_20_consolidation.py` – `test_29_consolidation_strategies.py`
- `test_40_reflect.py` – `test_48_reflect_native_tool_calls.py`
- `test_23_contradiction.py`
- `test_17_time_window.py`, `test_18_timezones.py`

### 6.3 Quality benchmarks

```bash
cd hindsight-system-evals
uv run run-amb --dataset locomo --split locomo10
uv run run-amb --dataset longmemeval --split s -- --category single-session-user
```

These are the **required baseline** for claiming recall improvements.

---

## 7. Limitations and Opportunities

### 7.1 Retain

| Limitation | Opportunity |
|------------|-------------|
| Every non-blocked item becomes a memory unit. | Add intake classifier: persistent preference, technical fact, experience, decision, transient state, disposable. |
| No episode grouping. | Introduce `episode_id` / `session_id` linking related facts within a retain batch. |
| Confidence is optional and under-used. | Systematic confidence scoring + provenance confidence. |
| No explicit procedure capture. | Detect tool-call / outcome patterns and emit `proposed` → `executed` → `validated` procedure units. |
| Working memory not separated. | Add short-lived working-memory units with TTL / explicit promotion to semantic. |

### 7.2 Recall

| Limitation | Opportunity |
|------------|-------------|
| Graph arm seeds only from dense results. | Allow entity-first graph retrieval and configurable depth budget. |
| No episodic reconstruction. | Add `recall_episodes` that returns linked memory sequences. |
| No context assembly stage. | Build `ContextAssembly` that groups, deduplicates, and budgets tokens. |
| Ranking is mostly global config. | Per-query objective signal (project, current task) via query analyzer. |
| Passthrough reranker falls back to RRF rank. | Improve fallback with arm-score blending. |

### 7.3 Reflect

| Limitation | Opportunity |
|------------|-------------|
| Conclusions are plain text. | Annotate every claim with `kind`: observed_fact, declared_info, inference, hypothesis, validated_procedure. |
| No explicit contradiction handling. | Add contradiction-detection tool and confidence downgrade path. |
| No pattern/error mining. | Mine observation histories for recurring failures and success patterns. |

### 7.4 Consolidation

| Limitation | Opportunity |
|------------|-------------|
| Dedup merges text but does not preserve alternatives. | Keep merged variants in history with confidence. |
| No validity windows. | Add `valid_from` / `valid_until` to observations and procedures. |
| No procedure extraction. | Extract procedures from successful experience sequences. |

### 7.5 Procedural memory

Currently **absent**. A new subsystem should:

1. Accept `outcome` evidence (tool results, exit codes, observations).
2. Distinguish `suggested`, `executed`, `validated`, `obsolete`, `known_failed`.
3. Store objective, preconditions, steps, tools, dependencies, expected/observed results, contexts, success rate.
4. Surface in recall/reflect as a dedicated fact type.

### 7.6 Observability

`SearchTracer` exists but is opt-in and phases-only mode is coarse. NEXORA should:

- Always log lightweight recall diagnostics.
- Expose query strategy, candidate counts, per-arm scores, reranker, final selection, tokens, latency.
- Keep PII out of logs.

### 7.7 Additional gaps from exploration

- **No pluggable memories store in production** — `MemoriesExtension` abstraction exists but only `PostgresMemories` is exercised.
- **Graph retrieval is link-expansion only** — no learned graph model; quality depends on materialized links.
- **Reflect is expensive** — up to 10 agent turns, no reusable query plan.
- **Consolidation is LLM-bound** — per-batch LLM call limits throughput.
- **Caching is process-local** — no Redis for multi-worker deployments.
- **Oracle support is secondary** — most tests run on Postgres.

---

## 8. Safe Evolution Strategy

The schema already has the columns needed for the first NEXORA enhancements
(`metadata` JSONB, `fact_type`, temporal columns, `memory_links`, `entities`).
We can therefore add most intelligence **additively**:

1. **Schema additions only** (no destructive migrations):
   - `episodes` table or `memory_units.metadata.episode_id`.
   - `procedures` table or extend `memory_units` with procedure metadata.
   - `valid_from` / `valid_until` on observations (nullable, additive).
   - `memory_kind` classification (additive enum or metadata).

2. **New engine modules** alongside existing ones:
   - `engine/aura/episodes.py`
   - `engine/aura/procedures.py`
   - `engine/aura/context_assembly.py`
   - `engine/aura/observability.py`

3. **Reuse existing pipelines**:
   - Hook episode grouping into `retain/orchestrator.py`.
   - Hook procedure extraction into consolidation.
   - Add new recall modes without removing the 4-arm default.

4. **Preserve API contracts**:
   - New endpoints under `/banks/{id}/nexora/...`.
   - Existing `/retain`, `/recall`, `/reflect` keep current behavior unless
     caller opts into new flags.

---

## 9. Recommended Phase Order

| Phase | Goal | Success Criteria |
|-------|------|------------------|
| A | Audit + baseline | This document, tests passing, benchmark scores recorded. |
| B | Retain Intelligence | Intake classifier + episode grouping + provenance enrichment. |
| C | Recall Intelligence | Episodic recall + relational depth + context assembly. |
| D | Knowledge Evolution | Validity windows + contradiction handling + history exposure. |
| E | Procedural Learning | Procedure extraction, validation states, recovery in recall. |
| F | Observability + Performance | Lightweight diagnostics, benchmarks, targeted optimization. |

---

## 10. Immediate Next Steps

1. Run the existing test suites to establish a green baseline.
2. Record LoComo / LongMemEval scores as the comparison baseline.
3. Add the first additive migration: `episodes` table and `memory_units.episode_id`.
4. Implement episode grouping in retain.
5. Add `recall_episodes` endpoint and measure experience-recovery accuracy.

---

## 11. File Index for Deep Dives

| Concern | Start Here |
|--------|-----------|
| Retain API + models | `hindsight-api-slim/hindsight_api/api/http.py:9902` |
| Fact extraction | `hindsight-api-slim/hindsight_api/engine/retain/fact_extraction.py:177` |
| Retain orchestration | `hindsight-api-slim/hindsight_api/engine/retain/orchestrator.py` |
| Recall API | `hindsight-api-slim/hindsight_api/api/http.py:5608` |
| Parallel retrieval | `hindsight-api-slim/hindsight_api/engine/search/retrieval.py:129` |
| Fusion | `hindsight-api-slim/hindsight_api/engine/search/fusion.py` |
| Reranking + combined scoring | `hindsight-api-slim/hindsight_api/engine/search/reranking.py` |
| Search tracer | `hindsight-api-slim/hindsight_api/engine/search/tracer.py` |
| Consolidation | `hindsight-api-slim/hindsight_api/engine/consolidation/consolidator.py` |
| Reflect agent | `hindsight-api-slim/hindsight_api/engine/reflect/agent.py` |
| Memory store interface | `hindsight-api-slim/hindsight_api/engine/memories/base.py` |
| Postgres store | `hindsight-api-slim/hindsight_api/engine/memories/postgres.py` |
| Entity resolver | `hindsight-api-slim/hindsight_api/engine/memories/pg/entity_resolver.py` |
| Initial schema | `hindsight-api-slim/hindsight_api/alembic/versions/5a366d414dce_initial_schema.py` |
| Configuration | `hindsight-api-slim/hindsight_api/config.py` |

---

*End of Phase A audit. Ready to proceed to Phase B once baseline tests and
benchmarks are recorded.*
