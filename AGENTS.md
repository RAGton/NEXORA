# AGENTS.md

Hindsight is an agent memory system: long-term memory for AI agents, organized as world facts,
experience facts, and mental models. Memories live in Postgres (pgvector) and are retrieved by
four parallel strategies — semantic, BM25, graph, temporal — plus cross-encoder reranking.

> Full documentation and coding conventions: [CLAUDE.md](./CLAUDE.md). Read it before touching
> Alembic migrations, config flags, or the engine.

## Setup commands

- Install Python deps: `uv sync` (root; add `--frozen --extra embedded-db` for system tests)
- Install Node deps: `npm install` (npm workspaces)
- Start API + control plane: `./scripts/dev/start.sh`
- Start API only: `./scripts/dev/start-api.sh` (loads `.env` automatically)
- Start control plane: `./scripts/dev/start-control-plane.sh`
- Start docs site: `./scripts/dev/start-docs.sh`

## Project layout

- `hindsight-api-slim/` — core FastAPI server + memory engine (Python/uv); the code that matters most
- `hindsight-api/` — published distribution (entrypoints `hindsight-api`, `hindsight-worker`, `hindsight-local-mcp`, `hindsight-admin`)
- `hindsight-control-plane/` — admin UI (Next.js, Vitest)
- `hindsight-cli/` — CLI tool (Rust/cargo)
- `hindsight-clients/` — generated SDK clients (Python, TypeScript, Rust, Go)
- `hindsight-docs/` — Docusaurus documentation site
- `hindsight-integrations/` — framework integrations (CrewAI, LangGraph, Pydantic AI, coding-agents, …)
- `hindsight-extensions/` — server extension slots (tenancy/auth, HTTP endpoints, MCP tools, validators)
- `hindsight-system-tests/` — blackbox E2E suite driven through the published Python client
- `hindsight-system-evals/` — end-to-end quality evals with independent LLM judges
- `hindsight-integration-tests/` — E2E suites that need a running server
- `hindsight-all/`, `hindsight-all-slim/`, `hindsight-all-npm/` — standalone distribution bundles
- `hindsight-embed/` — embedded CLI and local daemon manager
- `hindsight-dev/` — dev tools and benchmarks
- `scripts/` — repo utilities (dev servers, lint hooks, benchmarks, codegen)
- `docs/` — fork-local design docs for the NEXORA work

## Execution rules

- Inspect the minimum relevant context: `git status --short` first, then targeted `rg` searches
- Never read the whole repo, never recurse without a concrete reason, never reread an unchanged file
- Combine independent read-only inspections; filter logs to a summary instead of printing them all
- Inspect existing abstractions before creating new ones; reuse implementations and interfaces
- Small focused changes; no unrelated refactors, no new dependencies without justification
- Preserve existing APIs and compatibility; never run destructive database operations
- Run focused tests first; the full regression suite only at integration milestones
- Before a complex change, give a short implementation plan; break large work into verifiable stages
- At each milestone report only: what changed, files modified, tests run, results, blockers

## NEXORA engine constraints

- Preserve Python, PostgreSQL and pgvector, and Hindsight compatibility
- Migrations are additive only
- Preserve bank isolation — no cross-bank data leakage
- Preserve provenance and confidence; never treat extracted or inferred information as verified truth
- Keep new recall capabilities additive; do not change existing recall contracts without explicit authorization
- Preserve deterministic behavior where required

### NEXORA work in progress

`hindsight-nexoradesk` evolves Hindsight with the NEXORA engine. Phase B (retain intelligence) and
Phase C.1 (episode recall) are published on `main`.

- `hindsight-api-slim/hindsight_api/engine/nexora/` — `classifier.py`, `episodes.py`, `models.py`, `promotion.py`, `provenance.py`, `retain_hook.py`, `store.py`, `working_memory.py`, and `recall/episodes.py` (Phase C.1 episode recall)
- Migration `d8db3b253158` adds `episodes`, `procedures`, `procedure_history`, `working_memory`, `memory_unit_history`, and `memory_units.episode_id`
- Phase C.1 endpoint: `POST /v1/default/banks/{bank_id}/nexora/recall/episodes` — additive; the standard `memories/recall` is untouched
- Design docs in `docs/architecture/` and `docs/research/`; roadmap in `docs/roadmap.md`
- Baseline runner: `scripts/run-nexora-baseline-tests.sh`; tests in `hindsight-api-slim/tests/test_nexora_*.py`
  (os arquivos em disco ainda se chamam `test_aura_*` ate a Etapa B da ADR-0018)
- Only the Postgres store links `memory_units.episode_id` — keep it behind the memories store interface

## Code style

- Python 3.11; `ruff` (120 cols, double quotes, isort) — `ruff.toml`, `hindsight-api-slim/pyproject.toml`
- Type safety is expected: no raw dicts for structured data, no multi-item tuple returns
- Type check with `ty` (pinned `ty==0.0.84`): `cd hindsight-api-slim && uv run ty check hindsight_api/`
- TypeScript: strict mode (`tsconfig.json`), ESLint (`eslint.config.mjs`), Prettier (2-space, 100 cols)
- Rust: `cargo fmt`, `cargo clippy`
- Never hand-edit generated files — the OpenAPI spec, SDK clients, and the coding-agents
  skills/docs are generated; run `scripts/generate-openapi.sh` and `scripts/generate-clients.sh`
- Run `./scripts/hooks/lint.sh` (or `LINT_ALL=1 ./scripts/hooks/lint.sh`) before committing

## Testing instructions

- Python unit tests: `cd hindsight-api-slim && uv run pytest tests/` (pytest-xdist)
- Control plane: `cd hindsight-control-plane && npm test` (Vitest); `npm run lint`
- Rust CLI: `cd hindsight-cli && cargo test`
- Blackbox system tests: `cd hindsight-system-tests && uv run pytest tests/ -v`
  (requires `uv sync --frozen --extra embedded-db` in `hindsight-api-slim`)
- Evals: `cd hindsight-system-evals && uv run run-amb --dataset locomo --split locomo10`
- Every user-facing capability needs a blackbox story in `hindsight-system-tests/` — it drives a
  real `hindsight-api` process through the published client (no engine access, no SQL)
- Tests of LLM behaviour (fact_type, speaker attribution) use a real LLM + LLM-as-judge
  (`pytest.mark.hs_llm_core`), never string matching
- Before pushing: run the `code-review` skill (`.claude/skills/code-review/SKILL.md`)

## PR & commit conventions

- Branch from `main`; never push to `main` directly
- Conventional commits: `feat:` / `fix:` / `docs:` / `refactor:`
- After API changes: `./scripts/generate-openapi.sh` then `./scripts/generate-clients.sh`
- Never add "Unreleased" changelog entries by hand — the release script writes them
- Open the PR with `gh pr create` once CI is green

## Security

- Never commit secrets — `.env` is gitignored; `.env.example` is the template
- After editing `.env.example`, copy it to `hindsight-embed/hindsight_embed/env.example`
  (a sync test enforces this)
- Report vulnerabilities privately per [SECURITY.md](./SECURITY.md) — never a public issue
