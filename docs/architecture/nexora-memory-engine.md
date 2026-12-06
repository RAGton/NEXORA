# NEXORA Memory Intelligence

The NEXORA Memory Intelligence is the evolution of Hindsight into an intelligent,
multi-dimensional memory infrastructure for autonomous AI agents.

---

## 1. Mission

Transform Hindsight from a high-quality agent memory system into a true memory
engine that can:

- **Remember** experiences and facts.
- **Understand** entities, relations, and temporal change.
- **Relate** events, people, projects, and systems.
- **Retrieve** complete experiences and relevant context.
- **Consolidate** knowledge without destroying history.
- **Learn** reusable procedures from success and failure.

NEXORA preserves Hindsight's existing architecture, APIs, and compatibility while
adding these capabilities incrementally.

---

## 2. Guiding Principles

1. **Preserve what works** — keep Python, PostgreSQL, pgvector, FastAPI, Alembic.
2. **Additive evolution** — new tables and columns are nullable; migrations are
   non-destructive.
3. **Evidence-based** — never promote an LLM suggestion to validated knowledge
   without observed evidence.
4. **Explainable** — every retrieval decision must be diagnosable.
5. **Measured** — every improvement must be demonstrated by benchmarks.
6. **Bank-isolated** — memory never leaks across banks unless explicitly copied.

---

## 3. System Overview

```
┌─────────────────────────────────────────────────────────────┐
│                         AuraDesk / MCP                       │
└───────────────────────┬─────────────────────────────────────┘
                        │ HTTP / MCP
┌───────────────────────▼─────────────────────────────────────┐
│                    Hindsight API (FastAPI)                   │
│  ┌─────────────┐ ┌─────────────┐ ┌───────────────────────┐  │
│  │   /retain   │ │   /recall   │ │   /reflect            │  │
│  └──────┬──────┘ └──────┬──────┘ └───────────┬───────────┘  │
│         │               │                    │              │
│  ┌──────▼───────────────▼────────────────────▼───────────┐  │
│  │              NEXORA Engine Extensions                    │  │
│  │  • Episode grouping      • Procedure extraction        │  │
│  │  • Intake classification • Context assembly            │  │
│  │  • Temporal history      • Relational traversal        │  │
│  └──────────────────────┬─────────────────────────────────┘  │
│                         │                                     │
│  ┌──────────────────────▼─────────────────────────────────┐  │
│  │               Core Hindsight Engine                     │  │
│  │  Retain → Recall → Reflect → Consolidation → Pages     │  │
│  └──────────────────────┬─────────────────────────────────┘  │
│                         │                                     │
└─────────────────────────┼─────────────────────────────────────┘
                          │
┌─────────────────────────▼─────────────────────────────────────┐
│              PostgreSQL + pgvector + extensions                │
│  memory_units · episodes · procedures · entities · links      │
│  mental_models · observation_sources · memory_unit_history    │
└───────────────────────────────────────────────────────────────┘
```

---

## 4. Memory Dimensions

See `memory-model.md` for the full specification.

| Dimension | What it stores | Key tables |
|-----------|----------------|------------|
| Episodic | Experience sequences | `episodes`, `memory_units` |
| Semantic | Persistent facts and observations | `memory_units`, `entities`, `memory_links` |
| Procedural | Validated operational knowledge | `procedures`, `procedure_history` |
| Working | Temporary task context | `working_memory` |
| Relational | Entity and event graphs | `entities`, `memory_links`, `unit_entities` |
| Temporal | Validity and change history | `memory_units`, `memory_unit_history` |

---

## 5. Engine Components

### 5.1 Retain Engine

- Classifies incoming content before persistence.
- Groups experience facts into episodes.
- Extracts entities, relations, temporal bounds, and provenance.
- Writes to core tables and queues downstream jobs.

### 5.2 Recall Engine

- Preserves the four-arm hybrid recall (semantic, BM25, graph, temporal).
- Adds episode, relational, temporal, and procedural retrieval modes.
- Includes context assembly for agent-ready output.

### 5.3 Reflect Engine

- Agentic reasoning over mental models, observations, and raw facts.
- New tools for episodes, procedures, and contradiction detection.
- Annotates conclusions by evidence kind.

### 5.4 Consolidation Engine

- Synthesizes observations from facts.
- Detects duplication and contradiction.
- Preserves history and provenance.
- Triggers procedure extraction for closed episodes.

### 5.5 Learning Engine

- Extracts procedures from closed episodes.
- Validates procedures with observed evidence only.
- Tracks success/failure rates and applicability contexts.
- Surfaces validated procedures in recall and reflect.

---

## 6. API Surface

**Endpoints that exist today** (paths move to `nexora/` in ADR-0018 Etapa C, with the
old path kept as a deprecated alias):

| Endpoint | Purpose |
|----------|---------|
| `POST /v1/default/banks/{id}/memories` | Retain, with NEXORA classification + episode grouping. |
| `POST /v1/default/banks/{id}/aura/recall/episodes` | Retrieve complete experience episodes. |

**Planned** (fases C/D/E do roadmap — ainda nao existem):

| Endpoint | Purpose | Phase |
|----------|---------|-------|
| `POST /banks/{id}/aura/recall/procedures` | Retrieve validated procedures. | E |
| `POST /banks/{id}/aura/recall/relational` | Traverse entity/relation graph. | C |
| `POST /banks/{id}/aura/recall/temporal` | Query by temporal relation and history. | C |
| `POST /banks/{id}/aura/working-memory` | Read/update temporary task context. | B |
| `POST /banks/{id}/aura/procedures/report` | Report procedure execution outcome. | E |

---

## 7. Integration with AuraDesk

NEXORA Memory Intelligence is the permanent memory layer for AuraDesk. Contracts:

- AuraDesk calls `/retain`, `/recall`, `/reflect` as before.
- AuraDesk can opt into NEXORA modes via new endpoints or flags.
- AuraDesk's Agent Runtime owns execution; the engine only supplies knowledge.
- No LLM provider lock-in: existing provider abstraction is preserved.

---

## 8. Success Criteria

1. Receives information from multiple sessions.
2. Extracts facts and experiences.
3. Preserves provenance.
4. Identifies entities and relations.
5. Understands temporal change.
6. Recovers complete episodes.
7. Detects contradictions.
8. Consolidates without destroying history.
9. Builds evidence-backed procedures.
10. Delivers relevant context to AuraDesk.
11. Explains why each memory was retrieved.
12. Demonstrates benchmark improvement over baseline.

---

## 9. Document Map

- `memory-model.md` — six memory dimensions and schema mapping.
- `retrieval-engine.md` — hybrid recall and NEXORA retrieval modes.
- `learning-engine.md` — procedural memory and evidence-based learning.
- `../research/implementation-audit.md` — baseline architectural audit.
- `../research/retrieval-benchmarks.md` — benchmark results and comparisons.
- `../roadmap.md` — phased delivery plan.

---

*NEXORA Memory Intelligence: remember, understand, relate, retrieve, consolidate, learn.*
