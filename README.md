<div align="center">

![NEXORA](./NEXORA.jpg)

<h3>NEXORA — Neural EXperience Oriented Recall Architecture</h3>

<p>
  <b>Agent memory that learns, not just remembers.</b>
</p>

---

**Documentation** · **Memory Intelligence** · **Quick Start** · **Core Concepts** · **License**

---

## What is NEXORA?

NEXORA is an agent memory system built to create smarter agents that learn over time. Most
agent memory systems focus on recalling conversation history. NEXORA is focused on making agents
that **learn**, not just remember.

It is built on the shoulders of **Hindsight** — the open-source agent memory system by
[Vectorize AI](https://vectorize.io) — and extends it with a **memory intelligence layer** that
classifies what enters the system, groups related experience into episodes, and tracks where every
fact came from.

**NEXORA is a fork.** The upstream Hindsight is MIT-licensed and remains the core of this
project. See [License](#license) for the copyright of both.

### What NEXORA adds

| | Upstream Hindsight | NEXORA |
|---|---|---|
| **Intake** | Facts extracted and stored | Facts **classified** (preference, decision, technical, experience, transient, state change, disposable) and **scored for persistence** |
| **Provenance** | None | Every fact carries **how it was learned** and **how confident** the system is — declared, extracted, observed, inferred |
| **Grouping** | Flat facts + derived observations | Related experiences grouped into **episodes** — a sequence, not a pile of facts |
| **Retrieval** | 4 arms (semantic, BM25, graph, temporal) | The same 4 arms, plus **episode recall** — returns whole experience sequences, not isolated facts |
| **Endpoint** | `memories/recall` | `memories/recall` and `aura/recall/episodes` (renaming to `nexora/recall/episodes` — see ADR-0018) |

On the experience-recovery benchmark, episode recall reaches **Recall@1 0.862** against the
standard recall's 0.250, keeps chronology at **1.000** against 0.241, and does it in **49 ms**
p50 against 638 ms.

---

## Quick Start

### 1. Start a server

#### Docker (recommended)

```bash
export OPENAI_API_KEY=sk-xxx

docker run -it --pull always --name nexora --restart unless-stopped -p 8888:8888 -p 9999:9999 \
  -e HINDSIGHT_API_LLM_API_KEY=$OPENAI_API_KEY \
  -v nexora-data:/home/hindsight/.pg0 \
  ghcr.io/vectorize-io/hindsight:latest
```

> API: http://localhost:8888
> UI: http://localhost:9999

NEXORA works with **25+ LLM providers** via `HINDSIGHT_API_LLM_PROVIDER` — hosted (`openai`,
`anthropic`, `gemini`, `groq`, `bedrock`, `vertexai`, `minimax`, `deepseek`, `atlas`, `meta`, …),
fully local (`ollama`, `lmstudio`, `llamacpp`), any OpenAI-compatible endpoint, and gateways
(`litellm`, `litellmrouter`) that reach the rest. Existing subscriptions work too:
`openai-codex` (ChatGPT Plus/Pro), `claude-code` (Claude Pro/Max), `cursor` (Cursor) and
`github-copilot` (GitHub Copilot) need no API key.

#### From source (this fork)

```bash
git clone https://github.com/RAGton/NEXORA.git
cd NEXORA
cp .env.example .env          # set your LLM provider and key
./scripts/dev/setup.sh        # toolchains, deps, core builds
./scripts/dev/start.sh        # API on :8888, control plane on :9999
```

#### Bare metal (pip)

```bash
pip install hindsight-api
export HINDSIGHT_API_LLM_API_KEY=sk-xxx

hindsight-api
```

#### Kubernetes (Helm)

```bash
helm install nexora oci://ghcr.io/vectorize-io/charts/hindsight \
  --set api.llm.provider=openai \
  --set api.llm.apiKey=sk-xxx \
  --set postgresql.enabled=true
```

#### Oracle AI Database

Oracle 23ai is supported with full feature parity. See the
[storage documentation](https://hindsight.vectorize.io/developer/storage).

### 2. Connect a client

```bash
pip install hindsight-client -U                            # Python
npm install @vectorize-io/hindsight-client                 # Node.js / TypeScript
go get github.com/RAGton/NEXORA/hindsight-clients/go      # Go
```

#### Python

```python
from hindsight_client import Hindsight

client = Hindsight(base_url="http://localhost:8888")

# Retain: Store information
client.retain(bank_id="my-bank", content="Alice works at Google as a software engineer")

# Recall: Search memories
client.recall(bank_id="my-bank", query="What does Alice do?")

# Reflect: Generate disposition-aware response
client.reflect(bank_id="my-bank", query="Tell me about Alice")
```

#### Node.js / TypeScript

```javascript
const { HindsightClient } = require('@vectorize-io/hindsight-client');

const main = async () => {
  const client = new HindsightClient({ baseUrl: 'http://localhost:8888' });

  await client.retain('my-bank', 'Alice loves hiking in Yosemite');

  const results = await client.recall('my-bank', 'What does Alice like?');
  console.log(results);
};

main();
```

### 3. Recall a whole episode

The episode endpoint returns the **sequence**, with each event carrying its own provenance and
confidence:

```bash
curl -X POST http://localhost:8888/v1/default/banks/my-bank/aura/recall/episodes \
  -H 'Content-Type: application/json' \
  -d '{"query": "what happened with the Proxmox backup?", "limit": 5}'
```

```python
episodes = client.arecall_episodes(bank_id="my-bank", query="what happened with the Proxmox backup?")

for episode in episodes.episodes:
    for event in episode.events:
        print(event.memory_kind, event.provenance["kind"], event.confidence, event.text)
```

---

## Core Concepts

### Memory Types

Most agent memory implementations rely on basic vector search or sometimes use a knowledge
graph. NEXORA uses biomimetic data structures to organize agent memories in a way that is more
like how human memory works:

- **World facts:** facts about the world ("The stove gets hot")
- **Experiences:** the agent's own experiences ("I touched the stove and it really hurt")
- **Observations:** consolidated, evidence-backed beliefs formed from many memories
- **Mental models:** learned understanding of the agent's world, synthesized from observations
  and facts
- **Episodes** *(NEXORA)*: a sequence of related experience facts — one incident, told whole

Memories live in **banks**. When memories are added, they are pushed into either the world facts
or the experiences pathway, then represented as a combination of entities, relationships, and time
series with sparse/dense vector representations to aid in later recall.

### The Three Operations

#### Retain

The `retain` operation pushes new memories into NEXORA. It tells the system to _retain_ the
information you pass in as an input.

```python
client.retain(
    bank_id="my-bank",
    content="Alice got promoted to senior engineer",
    context="career update",
    timestamp="2025-06-15T10:00:00Z",
)
```

Behind the scenes, retain uses an LLM to extract key facts, temporal data, entities, and
relationships, then normalizes them into canonical entities, time series, and search indexes.

**In NEXORA**, retain additionally classifies each fact — what kind of memory it is, where it
came from, how confident the system is, and whether it deserves to be persisted at all. A
disposable line never reaches the bank; a decision keeps its reasoning.

#### Recall

The recall operation retrieves memories. These memories can come from any of the memory types
(world, experiences, etc.)

```python
client.recall(bank_id="my-bank", query="What does Alice do?")
client.recall(bank_id="my-bank", query="What happened in June?")   # temporal
```

Recall performs 4 retrieval strategies in parallel:
- Semantic: Vector similarity
- Keyword: BM25 exact matching
- Graph: Entity/temporal/causal links
- Temporal: Time range filtering

The individual results are merged, ordered by relevance using reciprocal rank fusion and a
cross-encoder reranking model, then trimmed as needed to fit within the token limit.

**In NEXORA**, the episode recall mode returns whole sequences — the incident, in order, with
each event's provenance — rather than the isolated facts that happen to match.

#### Reflect

The reflect operation performs a more thorough analysis of existing memories. This allows the
agent to form new connections between memories and build a more thorough understanding of its
world — or to answer a question that needs deep thinking rather than lookup.

```python
client.reflect(bank_id="my-bank", query="What should I know about Alice?")
```

### Observations

Retained facts don't stay a flat pile. In the background, NEXORA consolidates related facts
into **observations** — deduplicated beliefs the bank has built up over time. Each observation
keeps its supporting evidence with exact quotes and a proof count, and is *refined* rather than
overwritten when new evidence arrives, so new information strengthens, weakens or extends an
existing belief instead of silently replacing it.

### Mental Models & Pages

A **mental model** is a standing answer to a question about a bank ("What are this user's
preferences?"). You define the question once; NEXORA writes the answer, stores it, and rewrites
it in the background as the bank learns more. Reading one is a database read — no retrieval, no
LLM call — so an agent can boot with a page of settled knowledge instead of rediscovering it
every session.

**Pages** are mental models with the mechanics hidden: living documents a bank writes about
itself, organized in folders like a wiki, searchable, and projectable onto disk as ordinary
markdown.

### Memory Banks

A **bank** is an isolated memory store — one "brain" for one user, agent, or project. Isolation
is strict: no cross-bank leakage. Banks carry background context and **disposition traits**
(skepticism, literalism, empathy) that shape how reflect reasons over their memories.

Two more things worth knowing:

- **Multilingual by default.** Input language is detected and preserved end to end — facts stay
  in their original language and entities keep their native script (张伟 stays 张伟, not "Zhang
  Wei").
- **Memory Defense.** An opt-in, per-bank policy that scans every retain for secrets and PII
  against 45 patterns and either redacts the match (`[REDACTED:github_token]`) or blocks the item
  before it reaches storage.

---

## Use Cases

NEXORA is built to support conversational AI agents as well as agents that are intended to
perform tasks autonomously. The ideal use case is an agent that requires a blend of these
features: handling open-ended tasks, changing behavior based on user feedback, and learning to
perform complex tasks at a level that approximates a human worker.

### Per-User Memories and Chat History

One of the simpler use cases is to personalize AI chatbots and other conversational agents by
storing and recalling memories associated with individual users. Custom metadata enriches each
memory and provides a convenient way to isolate memories that need to be restricted to a given
user — any raw memories and mental models that get created can be filtered when retrieving
relevant memories.

---

## Running in Production

| | |
|---|---|
| **Storage** | PostgreSQL + pgvector, or Oracle AI Database 23ai with full feature parity |
| **Configuration** | Hierarchical: global env vars → per-tenant → per-bank |
| **Monitoring** | Prometheus metrics and dashboards for LLM calls, tokens and latency |
| **Operations** | Admin CLI for migrations, bank repair and stuck operations |
| **Events** | Webhooks for retain, consolidation and refresh lifecycle events |
| **Extensibility** | Tenant, auth and storage extension points |

---

## Project Layout

| Path | What it is |
|---|---|
| `hindsight-api-slim/` | The core FastAPI server and memory engine — the code that matters most |
| `hindsight-api-slim/hindsight_api/engine/aura/` | **The NEXORA memory intelligence layer** — classifier, provenance, promotion, episodes, working memory, episode recall |
| `hindsight-api-slim/hindsight_api/engine/memories/` | The memories store contract and the Postgres implementation |
| `hindsight-control-plane/` | Admin UI |
| `hindsight-cli/` | CLI tool (Rust) |
| `hindsight-clients/` | Generated SDK clients (Python, TypeScript, Rust, Go) |
| `hindsight-docs/` | Docusaurus documentation site |
| `hindsight-system-tests/` | Blackbox end-to-end suite driven through the published client |
| `hindsight-system-evals/` | End-to-end quality evals with independent LLM judges |
| `hindsight-dev/` | Dev tools and benchmarks |
| `docs/` | Fork-local design docs: architecture, research, roadmap, ADRs |

---

## Development

```bash
./scripts/dev/setup.sh              # toolchains, deps, core builds
./scripts/dev/start.sh              # API + control plane

cd hindsight-api-slim && uv run pytest tests/          # unit + integration
cd hindsight-system-tests && uv run pytest tests/ -v   # blackbox
./scripts/hooks/lint.sh                                # lint
```

---

## License

MIT — see [LICENSE](./LICENSE).

Copyright (c) 2025 Vectorize AI, Inc. (upstream Hindsight) and
Copyright (c) 2026 Gabriel Aguiar Rocha and the NEXORA contributors (the memory intelligence layer
and all NEXORA-specific work).

---

## Credits

- **Hindsight** by [Vectorize AI](https://vectorize.io) — the upstream this project is built on.
- **Memory intelligence** by [Gabriel Aguiar Rocha](https://github.com/RAGton) — the memory
  intelligence layer: intake classification, provenance, episodes, episode recall.

<div align="center">

![NEXORA](./NEXORA.jpg)

**NEXORA** — *the Hindsight core, with an NEXORA.*

</div>