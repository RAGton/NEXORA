# NEXORA Memory Intelligence — Learning Engine

This document describes how NEXORA turns experience into reusable operational
knowledge (procedural memory) while preserving evidence, confidence, and history.

---

## 1. Goal

Enable the memory engine to:

1. Identify successful and failed operational sequences.
2. Extract procedures from those sequences.
3. Track procedure validity states and success rates.
4. Recommend proven procedures for new objectives.
5. Learn from failures without treating LLM suggestions as evidence.

---

## 2. Concepts

### 2.1 Procedure lifecycle

```
suggested
   │
   ▼ (agent executes and reports outcome)
executed
   │
   ├──► validated        (outcome matches expected, evidence attached)
   │
   └──► known_failed     (outcome contradicts expected, cause attached)
           │
           └──► obsolete (superseded by new knowledge)
```

States:

| State | Meaning |
|-------|---------|
| `suggested` | Proposed by an LLM or inferred, not yet executed. |
| `executed` | Executed once, outcome pending verification. |
| `validated` | Executed and outcome verified against evidence. |
| `known_failed` | Executed and failed; cause documented. |
| `obsolete` | No longer applicable or superseded. |

### 2.2 Evidence rules

- **Valid evidence:** tool results, command exit codes, observed system state,
  user confirmations, linked observability signals.
- **Invalid evidence:** LLM text claiming success without corroboration.
- Every state transition requires evidence IDs stored in
  `procedures.evidence_memory_ids`.

---

## 3. Procedure Model

Stored in `procedures` table (see `memory-model.md`):

```json
{
  "procedure_id": "proc_123",
  "bank_id": "bank_abc",
  "episode_id": "ep_456",
  "objective": "Restart pveproxy on Proxmox and verify VM snapshot chain",
  "preconditions": [
    "SSH access to Proxmox node",
    "Root or sudo privileges"
  ],
  "steps": [
    {"order": 1, "action": "systemctl restart pveproxy", "tool": "ssh"},
    {"order": 2, "action": "qm listsnapshot <vmid>", "tool": "ssh"},
    {"order": 3, "action": "Verify no broken chain", "tool": "observation"}
  ],
  "tools": ["ssh", "systemctl", "qm"],
  "dependencies": ["proxmox", "vm-backup"],
  "expected_result": "pveproxy running, snapshot chain intact",
  "observed_result": "pveproxy running, snapshot chain intact",
  "evidence_memory_ids": ["mu_aaa", "mu_bbb"],
  "applicable_contexts": {
    "domains": ["proxmox", "linux-admin"],
    "projects": ["nexora-infra"],
    "tags": ["backup-recovery"]
  },
  "success_count": 3,
  "failure_count": 0,
  "status": "validated",
  "created_at": "2026-10-01T12:00:00Z",
  "updated_at": "2026-11-15T09:30:00Z"
}
```

---

## 4. Extraction Pipeline

### 4.1 Trigger

Procedure extraction runs after an episode is **closed**:

- Episode closed by explicit API call, or
- Episode closed automatically when a new retain batch shares no entities/topic
  with the open episode for a configurable TTL.

### 4.2 Steps

```
closed episode
  → fetch all experience facts in the episode
  → classify each fact:
       - goal / objective
       - decision
       - action / tool call
       - observation / outcome
       - problem / failure
  → build ordered step sequence
  → identify preconditions (entities, permissions, state)
  → identify expected vs observed result
  → attach evidence memory IDs
  → compute initial success/failure from episode outcome
  → create procedure row with status = executed or known_failed
  → if outcome verified: status = validated
```

Implementation: `engine/aura/procedure_extraction.py`.

### 4.3 Validation

A procedure moves from `executed` to `validated` only when:

1. The agent runtime submits an outcome report with evidence.
2. The evidence memory units exist and are linked to the episode.
3. A lightweight checker (rule or decision model) confirms the outcome matches
   the expected result.

If the outcome is negative, the procedure moves to `known_failed` and the cause
is stored.

---

## 5. Learning from Failure

Failures are valuable when the cause is known.

Rules:

- A failed execution with documented cause can become a `known_failed`
  procedure.
- `known_failed` procedures are still retrievable so the agent can avoid the
  same mistake.
- A `known_failed` procedure can be promoted to `validated` if a later execution
  succeeds and the root cause was environmental rather than procedural.

---

## 6. Updating Procedures

When a `validated` procedure is executed again:

1. Record new evidence.
2. Update `success_count` / `failure_count`.
3. If success rate drops below a threshold, downgrade confidence but keep the
   procedure.
4. If a newer procedure supersedes it, mark old one `obsolete` and link to the
   new one.

All updates append to `procedure_history` (additive table) so prior versions are
recoverable.

---

## 7. Retrieval

`recall_procedures(objective, preconditions, bank_id)` ranks by:

1. Semantic similarity between objective and `procedures.objective`.
2. Precondition overlap (Jaccard or embedding similarity).
3. Observed success rate (`success_count / (success_count + failure_count)`).
4. Recency of last validation.
5. Context match (project/domain/tags).

Return value includes confidence and evidence links so the agent runtime can
judge whether to apply it.

---

## 8. Integration with Reflect

Reflect gains a new tool:

- `search_procedures(objective)` — returns validated procedures with evidence.
- `report_procedure_outcome(procedure_id, outcome, evidence_ids)` — transitions
  procedure state.

Reflect can use procedures to answer "How do we...?" questions and to recommend
actions, but it never reports execution success without evidence.

---

## 9. Safety Guardrails

1. **No LLM-as-evidence.** An LLM claim cannot validate a procedure.
2. **Explicit state transitions.** Every transition is recorded with actor and
   evidence.
3. **History preserved.** Old procedure versions remain accessible.
4. **Human override.** An operator can mark a procedure `obsolete` or force a
   state.
5. **Bank isolation.** Procedures never leak across banks unless explicitly
   copied.

---

## 10. Implementation Plan

| Step | Deliverable |
|------|-------------|
| 1    | Add `procedures` and `procedure_history` tables |
| 2    | Episode closure detection |
| 3    | Procedure extraction from closed episodes |
| 4    | Outcome reporting API |
| 5    | Procedure validation checker |
| 6    | `recall_procedures` retrieval |
| 7    | Reflect tools for procedures |
| 8    | Tests for success, failure, and invalid evidence rejection |

---

*Procedural memory turns raw experience into actionable, evidence-backed
knowledge — the core learning capability of NEXORA.
