# NEXORA Memory Intelligence — Retrieval Engine

This document describes the evolved recall architecture for NEXORA. It preserves
Hindsight's existing four-arm recall and adds NEXORA-specific retrieval modes for
episodes, procedures, relations, and temporal history.

---

## 1. Goals

1. Keep Hindsight's hybrid recall as the default path.
2. Add **episodic reconstruction** for experience sequences.
3. Add **relational traversal** with depth and relevance control.
4. Add **temporal history** retrieval (what was true at time T).
5. Add **procedural retrieval** for validated operational knowledge.
6. Build a **context assembly** stage that groups, deduplicates, and budgets
   tokens for downstream agents.
7. Improve observability of why each memory was retrieved.

---

## 2. Baseline Recall Architecture

Hindsight already implements four parallel arms:

| Arm | Source | Score Field |
|-----|--------|-------------|
| Semantic | `memory_units.embedding` vs query embedding | `similarity` |
| BM25 / full-text | `memory_units.search_vector` or base columns | `bm25_score` |
| Graph | `memory_links` + `unit_entities` seeded by dense results | `activation` |
| Temporal | Date-filtered vector search | `temporal_score`, `temporal_proximity` |

These arms are fused with **Reciprocal Rank Fusion (RRF)** or
**interleave fusion**, then reranked by a cross-encoder. Final scoring combines:

- Cross-encoder relevance (primary)
- Recency boost
- Temporal proximity boost
- Proof-count boost (for observations)

Code references:

- `engine/search/retrieval.py::retrieve_all_fact_types_parallel()`
- `engine/search/fusion.py`
- `engine/search/reranking.py::apply_combined_scoring()`
- `engine/memories/pg/recall.py`
- `engine/memories/pg/link_expansion.py::LinkExpansionRetriever`

---

## 3. NEXORA Retrieval Modes

### 3.1 Standard recall (`POST /banks/{id}/recall`)

Behavior is unchanged by default. NEXORA adds optional fields:

```json
{
  "query": "How did we fix the Proxmox backup failure?",
  "include_episodes": true,
  "include_procedures": true,
  "max_tokens": 4096,
  "explain": true
}
```

When `explain: true`, the response includes a `retrieval_diagnostics` object:

```json
{
  "strategy": ["semantic", "bm25", "graph", "temporal"],
  "temporal_window": null,
  "candidates_per_arm": {"semantic": 20, "bm25": 20, "graph": 15, "temporal": 0},
  "fusion": "rrf",
  "reranker": "cross-encoder-local",
  "selected": ["id1", "id2"],
  "scores": {"id1": {"combined": 0.91, "ce": 0.88, "recency": 0.95}},
  "latency_ms": 145
}
```

### 3.2 Episodic recall (`POST /banks/{id}/aura/recall/episodes`)

Returns full episodes rather than atomic facts.

Algorithm:

1. Run standard recall over `fact_type='experience'` to seed episode IDs.
2. For each episode in the seed set, fetch all linked `memory_units`.
3. Order units by `occurred_start`, then by causal links.
4. Include related semantic facts (entities, configurations) that share
   episode entities.
5. Return episode objects with summary, goal, outcome, and unit timeline.

This enables the Proxmox example:

> User mentions Proxmox → later stores storage config → later reports VM backup
> failure → asks "How did we solve that backup problem?"
>
> Engine links the three experiences via shared entities (`Proxmox`,
> `VM backup`, `storage config`) and temporal proximity, then returns the
> complete episode.

### 3.3 Relational recall (`POST /banks/{id}/aura/recall/relational`)

*Planned — Fase C do roadmap; a rota ainda nao existe.*

Input: an entity name or unit ID.

Algorithm:

1. Resolve the entity (or entities in the unit).
2. Walk `memory_links` and `unit_entities` up to `depth` (default 2, max 5).
3. Score each hop by edge weight and accumulated relevance.
4. Return a graph of nodes (entities + memories) and edges.

Controls:

- `depth`: max traversal depth.
- `min_weight`: edge weight cutoff.
- `max_nodes`: hard node budget.
- `relation_filter`: subset of link types.

### 3.4 Temporal recall (`POST /banks/{id}/aura/recall/temporal`)

*Planned — Fase C do roadmap; a rota ainda nao existe.*

Input: query + temporal relation.

Relations:

- `before`, `after`, `during`, `around` (± window)
- `changed_since`

Algorithm:

1. Extract or accept the temporal window.
2. Filter `memory_units` by `valid_from`/`valid_until` or
   `occurred_start`/`occurred_end`.
3. Run semantic/BM25 search inside the window.
4. For `changed_since`, compare current observations with their history in
   `memory_unit_history`.

### 3.5 Procedural recall (`POST /banks/{id}/aura/recall/procedures`)

Input: objective + optional preconditions.

Algorithm:

1. Embed the objective.
2. Search `procedures` by objective embedding and preconditions overlap.
3. Rank by:
   - semantic similarity to objective
   - precondition match
   - observed success rate
   - recency of last validation
4. Return procedures with evidence links.

---

## 4. Context Assembly

A new stage sits between retrieval and the agent runtime.

Responsibilities:

1. **Deduplicate** — merge near-duplicate units (reuse consolidation norms).
2. **Group** — cluster units by episode, entity, or topic.
3. **Prioritize** — order by combined score, relevance to objective, recency.
4. **Separate evidence kinds** — observed fact, declared info, inference,
   hypothesis, validated procedure.
5. **Surface uncertainty** — flag low-confidence or contradictory items.
6. **Budget tokens** — truncate to `max_tokens` while keeping the most
   informative groups intact.

Output schema:

```json
{
  "query": "...",
  "as_of": "2026-11-28T12:00:00Z",
  "groups": [
    {
      "kind": "episode",
      "title": "Proxmox backup failure",
      "relevance": 0.94,
      "units": [...],
      "related_entities": ["Proxmox", "VM backup", "storage config"]
    },
    {
      "kind": "procedure",
      "title": "Restart pveproxy and verify VM snapshot chain",
      "status": "validated",
      "success_rate": 0.9,
      "evidence": [...]
    }
  ],
  "contradictions": [...],
  "diagnostics": {...}
}
```

Implementation: `engine/aura/context_assembly.py`.

---

## 5. Ranking and Reranking

### 5.1 Keep existing combined scoring

`apply_combined_scoring()` remains the default. NEXORA extends it with:

- **Episode coherence boost** — units from the same episode as a top hit get a
  small multiplicative boost when `include_episodes` is true.
- **Procedure validation boost** — `validated` procedures score higher than
  `suggested` ones.
- **Objective match** — when the query analyzer extracts an explicit objective,
  use it as a second cross-encoder query.

### 5.2 Decision-model reranker

Hindsight already has `search/decision_reranker.py`. NEXORA can use it for:

- Episode boundary detection.
- Procedure-vs-fact relevance classification.
- Contradiction/uncertainty flagging.

---

## 6. Observability

Every NEXORA retrieval produces a diagnostic record. Sensitive content is never
logged.

Logged fields:

- Query text (hashed if PII-sensitive).
- Arms used and candidate counts.
- Fusion method and reranker.
- Per-result ID and scores.
- Latency breakdown per phase.
- Errors.

Storage:

- For production: structured log only.
- For debugging: optionally persist full trace in `search_traces` table (opt-in,
  TTL).

Code reuse:

- Extend `engine/search/tracer.py::SearchTracer`.
- Add `engine/aura/diagnostics.py` for NEXORA-specific fields.

---

## 7. Implementation Plan

| Step | Deliverable | Files |
|------|-------------|-------|
| 1    | Additive schema migration for episodes, procedures, working_memory, history | `alembic/versions/` |
| 2    | Episode grouping in retain | `engine/aura/episodes.py`, `retain/orchestrator.py` |
| 3    | Episode recall endpoint | `api/http.py`, `engine/aura/recall_episodes.py` |
| 4    | Relational recall endpoint | `engine/aura/recall_relational.py` |
| 5    | Temporal recall endpoint | `engine/aura/recall_temporal.py` |
| 6    | Procedure extraction + recall | `engine/aura/procedures.py` |
| 7    | Context assembly | `engine/aura/context_assembly.py` |
| 8    | Diagnostics + observability | `engine/aura/diagnostics.py`, extend `search/tracer.py` |
| 9    | Tests + benchmarks | `tests/test_aura_*.py`, `hindsight-system-evals` |

---

## 8. Compatibility

- Existing `/recall` is unchanged unless new flags are provided.
- New endpoints live under `/banks/{id}/nexora/...`.
- All new tables/columns are nullable/additive.
- Old and new retrieval paths share the same embedding, reranking, and scoring
  infrastructure.

---

*The retrieval engine becomes a family of retrieval modes, all built on the
proven four-arm foundation.*
