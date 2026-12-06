# NEXORA Memory Intelligence — Memory Model

This document defines the six memory dimensions of the NEXORA memory intelligence layer and
maps each one onto the existing Hindsight schema. The goal is to reuse current
tables and columns as much as possible, adding only nullable, additive fields.

---

## 1. Design Principles

1. **Reuse before add** — prefer `memory_units.metadata` JSONB and existing
columns before new tables.
2. **Additive migrations only** — never drop or repurpose columns.
3. **Explicit over implicit** — every dimension has a clear retrieval contract.
4. **Provenance everywhere** — every derived memory points to its sources.
5. **History preserved** — updates create new versions; old versions remain
visible.

---

## 2. Six Memory Dimensions

### 2.1 Episodic Memory

**Definition:** Recorded experiences: what happened, when, who/what was involved,
what was tried, what worked, what failed.

**Existing support:**

- `memory_units.fact_type = 'experience'`
- `ExtractedFact` already carries `what | when | where | who | why`.
- `memory_links` can relate units via `temporal`, `causes`, `caused_by`.

**NEXORA additions:**

- `episodes` table: `episode_id`, `bank_id`, `title`, `summary`, `started_at`,
  `ended_at`, `goal`, `outcome`, `status` (`open` | `closed`), `metadata`.
- `memory_units.episode_id` — FK links every fact/experience to an episode.
- Episode grouping during retain:
  - Only `experience` facts (or facts classified as `experience`) are grouped.
  - Facts join an existing open episode when they share at least one normalized
    entity **and** fall within the temporal window (default 1 hour).
  - A shared `session_goal` boosts thematic merging.
  - Single-fact episodes are created as `closed` unless a goal is present.
  - `episode_id` is a deterministic hash of `bank_id + goal + sorted fact texts`
    so reprocessing the same batch is idempotent.
- Bank isolation: every episode row is scoped to `bank_id`.

**Retrieval contract:**

- `recall_episodes(query, bank_id)` returns full episodes with all linked units
  ordered by time.
- Used by AuraDesk when the user asks "How did we solve X last time?"

---

### 2.2 Semantic Memory

**Definition:** Persistent knowledge: facts, entities, relations, preferences,
constraints.

**Existing support:**

- `memory_units.fact_type = 'world'`
- `memory_units.fact_type = 'observation'` (consolidated semantic memory)
- `entities`, `unit_entities`, `entity_cooccurrences`, `memory_links`
- Consolidation already synthesizes observations from multiple facts.

**NEXORA additions:**

- `memory_units.metadata.provenance_confidence` — confidence in the source, not
  just the fact.
- `memory_units.metadata.valid_from` / `valid_until` (ISO timestamps) for
  time-bound knowledge.
- `observation_versions` table for explicit history (if not already covered by
  `observation_sources` + `mental_model_history`).
- Contraction handling: when consolidation detects contradiction, it writes a new
  observation with lower confidence and keeps the prior version.

**Retrieval contract:**

- Standard recall returns current semantic facts.
- `recall_at_point_in_time(query, bank_id, as_of)` returns the knowledge that was
  valid at a given timestamp.

---

### 2.3 Procedural Memory

**Definition:** Validated operational knowledge: sequences of actions that
achieved an outcome under specific conditions.

**Existing support:**

- Experience facts can capture actions.
- Causal links (`causes`, `enables`) capture action→outcome relations.

**NEXORA additions:**

- `procedures` table:
  - `procedure_id`, `bank_id`, `episode_id` (source episode)
  - `objective`, `preconditions`, `steps` (JSON), `tools` (JSON array)
  - `dependencies` (entity/procedure refs)
  - `expected_result`, `observed_result`
  - `evidence_memory_ids` (provenance)
  - `applicable_contexts` (JSON: project, domain, tags)
  - `success_count`, `failure_count`, `status`
    (`suggested` | `executed` | `validated` | `obsolete` | `known_failed`)
- Procedure extraction runs as a consolidation sub-task over closed episodes.

**Retrieval contract:**

- `recall_procedures(query, bank_id)` returns procedures ranked by applicability
  and observed success rate.
- AuraDesk can request a procedure for a given objective and preconditions.

**Critical rule:** a procedure only becomes `validated` when backed by observed
execution evidence, never from an LLM suggestion alone.

---

### 2.4 Working Memory

**Definition:** Temporary task context: current goal, pending decisions,
provisional state.

**Existing support:**

- None explicitly. Working memory is implicit in a single conversation turn.

**NEXORA additions:**

- `working_memory` table per `(bank_id, session_id)`:
  - `session_id`, `bank_id`, `goal`, `state` (JSON), `ttl`, `updated_at`
  - `memory_unit_ids` referenced by the current task
- Working memory units are **not** persisted to `memory_units` unless explicitly
  promoted by the agent or by a retain call with `persist=true`.

**Retrieval contract:**

- Recall can optionally include working-memory entries for continuity.
- TTL ensures stale sessions are cleaned automatically.

---

### 2.5 Relational Memory

**Definition:** Knowledge structured as entities and their relationships.

**Existing support:**

- `entities`, `unit_entities`, `entity_cooccurrences`, `memory_links`
- Graph retrieval arm walks links.

**NEXORA additions:**

- Richer `memory_links.link_type` values:
  - `part_of`, `depends_on`, `used_by`, `located_in`, `authored_by`, `solved_by`
- Typed entity kinds stored in `entities.metadata.kind`
  (`person`, `project`, `system`, `technology`, `tool`, `experience`).
- `entity_relations` table for direct entity↔entity edges (optional if
  `memory_links` with `entity_id` is sufficient).

**Retrieval contract:**

- `recall_relational(entity, bank_id, depth=2)` returns linked memories/entities
  with a configurable depth and relevance cutoff.

---

### 2.6 Temporal Memory

**Definition:** Understanding how information changes over time.

**Existing support:**

- `event_date`, `occurred_start`, `occurred_end`, `mentioned_at`
- Temporal retrieval arm.
- Consolidation aggregates temporal bounds.

**NEXORA additions:**

- Distinguish five timestamps for every memory unit:
  1. `occurred_at` — when the event happened (semantic).
  2. `recorded_at` — when Hindsight ingested it (`created_at`).
  3. `valid_from` — when the fact became true.
  4. `valid_until` — when it stopped being true (nullable).
  5. `superseded_at` — when a newer version replaced it (nullable).
- `memory_unit_history` table records field-level changes (additive).

**Retrieval contract:**

- `recall_temporal(query, bank_id, window, relation)` supports:
  - `before`, `after`, `during`, `around`
  - `what_changed(query, bank_id, since)`
- Historical versions are returned on demand, never overwritten.

---

## 3. Schema Additions (Additive Only)

### 3.1 New tables

```sql
-- Episode container for experience sequences
CREATE TABLE episodes (
    episode_id TEXT NOT NULL,
    bank_id TEXT NOT NULL REFERENCES banks(bank_id) ON DELETE CASCADE,
    title TEXT,
    summary TEXT,
    goal TEXT,
    outcome TEXT,
    started_at TIMESTAMPTZ,
    ended_at TIMESTAMPTZ,
    status TEXT DEFAULT 'open' CHECK (status IN ('open', 'closed')),
    metadata JSONB DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ DEFAULT now(),
    updated_at TIMESTAMPTZ DEFAULT now(),
    PRIMARY KEY (episode_id, bank_id)
);

-- Validated operational procedures
CREATE TABLE procedures (
    procedure_id TEXT NOT NULL,
    bank_id TEXT NOT NULL REFERENCES banks(bank_id) ON DELETE CASCADE,
    episode_id TEXT,
    objective TEXT NOT NULL,
    preconditions JSONB DEFAULT '[]'::jsonb,
    steps JSONB DEFAULT '[]'::jsonb,
    tools JSONB DEFAULT '[]'::jsonb,
    dependencies JSONB DEFAULT '[]'::jsonb,
    expected_result TEXT,
    observed_result TEXT,
    evidence_memory_ids JSONB DEFAULT '[]'::jsonb,
    applicable_contexts JSONB DEFAULT '{}'::jsonb,
    success_count INT DEFAULT 0,
    failure_count INT DEFAULT 0,
    status TEXT DEFAULT 'suggested' CHECK (status IN ('suggested', 'executed', 'validated', 'obsolete', 'known_failed')),
    metadata JSONB DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ DEFAULT now(),
    updated_at TIMESTAMPTZ DEFAULT now(),
    PRIMARY KEY (procedure_id, bank_id)
);

-- Session-scoped working memory
CREATE TABLE working_memory (
    session_id TEXT NOT NULL,
    bank_id TEXT NOT NULL REFERENCES banks(bank_id) ON DELETE CASCADE,
    goal TEXT,
    state JSONB DEFAULT '{}'::jsonb,
    memory_unit_ids JSONB DEFAULT '[]'::jsonb,
    ttl_seconds INT DEFAULT 3600,
    updated_at TIMESTAMPTZ DEFAULT now(),
    PRIMARY KEY (session_id, bank_id)
);

-- Fine-grained history for memory units
CREATE TABLE memory_unit_history (
    history_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    unit_id UUID NOT NULL REFERENCES memory_units(id) ON DELETE CASCADE,
    bank_id TEXT NOT NULL,
    changed_fields JSONB NOT NULL,
    changed_at TIMESTAMPTZ DEFAULT now(),
    changed_by TEXT -- operation_id or session_id
);
```

### 3.2 Additive columns / metadata keys

On `memory_units`:

- `metadata.episode_id`
- `metadata.provenance_confidence`
- `metadata.valid_from`
- `metadata.valid_until`
- `metadata.superseded_by` (unit_id)
- `metadata.memory_kind` — `preference`, `technical`, `experience`, `decision`, `transient`, `state_change`, `disposable`
- `metadata.procedure_id` (when the fact is part of a procedure)

On `entities`:

- `metadata.kind`

On `memory_links`:

- Extend `link_type` CHECK constraint with new relation types.

---

## 4. Dimension-to-Table Mapping

| Dimension | Primary Table | Secondary Tables | Existing Fact Type |
|-----------|---------------|------------------|--------------------|
| Episodic  | `episodes`    | `memory_units`   | `experience`       |
| Semantic  | `memory_units`| `entities`, `memory_links`, `observation_sources` | `world`, `observation`, `bank` |
| Procedural| `procedures`  | `episodes`, `memory_units` | `experience` (source) |
| Working   | `working_memory` | `memory_units` | none               |
| Relational| `entities`    | `memory_links`, `unit_entities`, `entity_cooccurrences` | all |
| Temporal  | `memory_units`| `memory_unit_history` | all |

---

## 5. Promotion Rules

Not every retained message becomes permanent knowledge.

```
retain_input
  → classify(memory_kind)
  → if disposable: drop
  → if transient/state_change: write to working_memory only
  → if preference/technical/experience/decision: write to memory_units
       → run entity resolution, link creation, embedding
       → if experience with sequence: assign/create episode
       → queue consolidation (semantic) or procedure extraction (if closed episode)
```

The classifier is a lightweight module (rule + optional LLM) invoked early in
`retain_batch`.

---

## 6. Retrieval Contracts Summary

| Endpoint / Function | Dimension | Input | Output |
|---------------------|-----------|-------|--------|
| `recall`            | All       | query, fact_types, filters | ranked facts |
| `recall_episodes`   | Episodic  | query, bank_id | full episodes |
| `recall_procedures` | Procedural| objective, preconditions | ranked procedures |
| `recall_relational` | Relational| entity, depth | linked graph |
| `recall_temporal`   | Temporal  | query + window + relation | time-bounded facts |
| `working_memory/get`| Working   | session_id | current task state |

---

## 7. Compatibility

- All new tables are nullable from the perspective of existing code.
- Existing `/recall`, `/retain`, `/reflect` endpoints keep current behavior.
- New NEXORA capabilities are exposed under `/banks/{id}/nexora/...` or via opt-in
  flags on existing endpoints.
- Migrations are additive and reverse-compatible.

---

*This model lets NEXORA build on Hindsight without breaking the engine that
already works.*
