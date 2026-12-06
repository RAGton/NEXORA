# Auditoria de Arquitetura — Sincronizacao Upstream x NEXORA Memory Engine

**Data:** 2026-12-06 · **Fork:** `69142c696700db8f1ca436f1ff2a63d79de69150` (`main`) ·
**Upstream:** `75a7b99b197596afaad617a876341f6ea1114f5c` · **Merge-base:**
`c828c7e41527d0c4916cac0ba2b56334fed4a79d` · **Divergencia:** 7 a frente / 109 atras

Derivado de 4 agentes de investigacao (upstream, NEXORA, qualidade, revisao independente) + 1
levantamento mecanico AGY (Gemini 4 Neon Low). Modo read-only: nenhum merge, rebase ou commit
foi executado durante a auditoria.

---

## 1. Estado do Git

| Item | Valor |
|---|---|
| Branch | `main` |
| HEAD | `69142c696700db8f1ca436f1ff2a63d79de69150` |
| `origin` | `https://github.com/RAGton/NEXORA` (era `ragton/hindsight-nexoradesk`) |
| `upstream` | `https://github.com/hindsightai/hindsight.git` |
| `origin/main` | `ca2ba748f05753d07c5f299fda143a6efb6690ff` |
| `upstream/main` | `75a7b99b197596afaad617a876341f6ea1114f5c` |
| Commits locais nao publicados | 5 (NEXORA intake metadata + contrato de metadata publico + 2 testes) |
| Working tree | limpo, exceto `AGENTS.md.bak.1795922784` (untracked, **preservado**) |
| Stashes | nenhum |
| Conflitos | nenhum |

---

## 2. Matriz de contratos

| Componente | Responsabilidade | Contrato atual | Dependencias | Testes | Compatibilidade |
|---|---|---|---|---|---|
| **Retain classico** | Extrai fatos, insere units, liga entidades | `MemoriesExtension.insert_facts` (`base.py:1600`) | `fact_extraction`, `orchestrator`, `pg/writes.py:91` | suite api-slim | **Implementado e testado** |
| **Recall classico** | 4 arms + RRF + rerank | `recall_unified` (`base.py:2019`) | `search/retrieval.py:129`, `fusion.py:49` | suite api-slim | **Implementado e testado** |
| **NEXORA Retain Hook (intake)** | Classifica, enriquece provenance, decide persistencia | `enrich_facts_with_nexora` (`base.py:1642`, default no-op) | **ORDEM**: antes do insert | 21 testes | **Implementado e testado** |
| **NEXORA Retain Hook (episodios)** | Agrupa fatos em episodios, liga `episode_id` | `apply_nexora_retain_enrichment` (`base.py:1626`, default no-op) | **ORDEM**: depois do insert (precisa dos unit_ids) | 11 + 37 testes | **Implementado e testado** |
| **Provenance** | kind + confidence + source + attachments | metadata `nexora_provenance_*` (`provenance.py:88-95`) | `ProcessedFact.metadata` | 7 testes | **Implementado e testado** |
| **Episodes** | Tabela + coluna + agrupamento | `episodes`, `memory_units.episode_id` | `fq_table`, `pg/episodes.py` | 11 + 37 + 5 blackbox | **Implementado e testado** |
| **Episode Recall** | Endpoint + scoring | `api/http.py:6162`, `memory_engine.py:11765` | RRF, `entity_map_for_units`, `compute_recency_decay` | 37 + 10 + 5 | **Implementado e testado** |
| **Working Memory** | Persistencia de item transitorio | `working_memory` table | `session_id` (nunca propagado) | 10 testes | **Parcialmente implementado** — codigo existe, wiring nao |
| **Procedures** | Memoria procedural | `procedures`, `procedure_history` | nenhum | nenhum | **Nao implementado** (Fase E, so schema) |
| **Contrato de metadata publico** | Esconde chaves do engine do caller | `public_metadata` (`metadata_utils.py:49`) | 5 call sites | 21 testes | **Implementado e testado** |
| **PostgreSQL store** | Dono das tabelas | `PostgresMemories` (`postgres.py`) | `MemoriesExtension` | suite api-slim | **Implementado e testado** |
| **Multi-tenancy** | Schema por tenant | `schema_context.py:13`, `engine/schema.py:46` | `fq_table` | `test_schema_isolation.py` | **Implementado e testado** (core) — **sem teste no NEXORA** |
| **API HTTP** | Rotas + modelos | `api/http.py` | OpenAPI gerado | suite + blackbox | **Implementado e testado** |
| **Migrations** | Grafo Alembic | 124 arquivos, 1 head no fork | `run_for_dialect` | `test_alembic_dag.py`, `test_migration_shape.py` | **Implementado e testado** — **2 heads ao integrar** |
| **Backup/Restore** | Dump/restore de 26 tabelas | `admin/cli.py:63-96` | `TenantExtension.extra_bank_tables` | `test_admin_backup_restore.py` | **Implementado e testado** (core) — **NEXORA ausente** |

---

## 3. Divergencia entre upstream e fork

### 3.1 Numero

| | fork | upstream |
|---|---|
| Commits a frente do merge-base | 7 | 109 |
| Arquivos alterados desde o merge-base | 96 | 1.610 |
| Linhas | — | +24.103 / −24.808 |

### 3.2 Onde o upstream mudou (churn)

| Area | Commits upstream | Risco de conflito |
|---|---|---|
| `engine/memories/base.py` | 3 | **Alto** — o fork patchou o mesmo arquivo |
| `engine/memories/postgres.py` | 2 | **Alto** |
| `engine/memories/pg/*` | varios | Medio |
| `engine/retain/orchestrator.py` | 1 (`d8d03e044`) | **Alto** — 211 linhas |
| `engine/retain/fact_storage.py` | 1 (`14d512b0f`) | **Alto** — o fork patchou o mesmo bloco |
| `engine/memory_engine.py` | 14 | **Alto** — 25.559 linhas |
| `api/http.py` | 8 | **Alto** — o fork adicionou 395 linhas |
| `engine/metadata_utils.py`, `engine/db/ops*`, `engine/schema.py`, `engine/interface.py`, `engine/search/retrieval.py`, `engine/search/reranking.py`, `engine/search/tracer.py`, `engine/response_models.py`, `memories/pg/retain.py`, `memories/pg/recall.py` | **0** | Baixo — janela segura |

### 3.3 Dry-run de merge

```
$ git merge-tree --write-tree --name-only main upstream/main
exit=1
uv.lock                                    <- UNICO conflito de conteudo
~30 arquivos mesclados automaticamente:
  engine/api/http.py, engine/memories/base.py, engine/memories/pg/writes.py,
  engine/memories/postgres.py, engine/memory_engine.py, engine/retain/fact_storage.py,
  engine/retain/orchestrator.py, pyproject.toml, 4 SDKs, 9 mensagens i18n,
  openapi.json x2
```

Verificado no merged tree: `public_metadata` **sobreviveu** ao auto-merge em
`memories/base.py` e `memories/pg/retain.py`; as chamadas do NEXORA no `orchestrator.py`
permaneceram nas linhas 925 e 999; a rota NEXORA e os modelos Pydantonic em `http.py`
permaneceram; os 4 SDKs mantiveram o endpoint NEXORA.

---

## 4. Achados (ordenados por gravidade)

### P0 — Re-send apaga o metadata do NEXORA **[VERIFICADO EMPIRICAMENTE]**

- **Evidencia**: probe temporario, 2026-12-06 — 3 de 3 unidades perderam todas as chaves
  `nexora_*` apos um re-send do mesmo `document_id`.
- **Causa**: `memories/pg/retain.py:355` faz `SET tags = $3, metadata = $4` com `metadata_json` =
  metadata **do caller apenas** (`pg/retain.py:322-323`). A comparacao foi corrigida
  (`public_metadata`, `pg/retain.py:344`); a escrita nao.
- **Correcao**: ADR-0017 §6.3 opcao B (reescrever o dict no Python).

### P0 — Duas heads no Alembic ao integrar

- **Evidencia**: `d8db3b253158` (NEXORA) e `b7e4c1a9d2f6` (upstream) temo o **mesmo**
  `down_revision = "kbtok1a2b3c4"`. A cadeia do upstream segue ate `d4f8b2e6a1c9`.
- **Efeito**: `alembic upgrade head` ambiguo; `tests/test_alembic_dag.py:21` falha.
- **Correcao**: revisao de merge com `down_revision` tupla (6 precedentes no repo).

### P0 — Tabelas NEXORA fora do backup/restore

- **Evidencia**: `BACKUP_TABLES` (`admin/cli.py:63-96`) lista 26 tabelas, nenhuma NEXORA.
- **Efeito**: no restore, `episodes`/`procedures` sobrevivem com os UUIDs antigos de
  `memory_units` (truncados e reinseridos com UUIDs novos) → integridade referencial orfa.
- **Correcao**: extensao do NEXORA via `TenantExtension.extra_bank_tables()` (o gancho ja existe).

### P1 — O NEXORA pode estar 100% desligado, em silencio

- **Evidencia**: `orchestrator.py:924-927` e `:1004-1007` engolem a falha do hook em
  `try/except`. Se `nexora_supported_by` (`retain_hook.py:45`) virar `False` —
  `conn.backend_type == "postgresql"` e o upstream renomear o valor — o retain responde 200 e
  nao ha mais nada que o NEXORA deduziu.
- **Correcao**: metrica + warning; e o `session_goal`/`session_id` hoje nunca chega ao hook.

### P1 — `working_memory` usa nome de tabela cru

- **Evidencia**: `nexora/working_memory.py:57,89,114,134` — `INSERT INTO working_memory`,
  `UPDATE working_memory`, etc., sem `fq_table`. Todo o resto do NEXORA usa `fq_table`.
- **Efeito**: em multi-tenant por schema, escreveria no schema errado. **Latente** porque
  `session_id` nunca e propagado (`memories/postgres.py:159-164`).

### P1 — Zero teste de isolamento por tenant no NEXORA

- **Evidencia**: `grep -rn 'tenant' tests/test_nexora_*.py` → vazio. Existe isolamento por *bank*
  (`test_nexora_recall_episodes.py:447,496`), que nao e a mesma coisa.

### P1 — `test_memories_extension.py` nao cobre o contrato NEXORA

- **Evidencia**: 65 testes, `grep 'nexora\|episode'` → **0 hits**. Os 4 metodos que o NEXORA
  adicionou a ABC (`base.py:1626,1642,2129,2141`) nao tem cobertura de contrato.

### P2 — O motor de recall do NEXORA esta dentro do arquivo mais volatil do repo

- **Evidencia**: `memory_engine.py:11765-11999` — ~235 linhas. O upstream mexeu nesse arquivo
  14 vezes desde o merge-base.

### P2 — Filtro de metadata e deny-list disfarçada

- **Evidencia**: `public_metadata` filtra pelo prefixo `nexora_` (`metadata_utils.py:30,59`). O
  upstream tem outras chaves internas (`src:` em `memories/base.py:328`, `META_*`).
- **Mitigacao hoje**: verificado por probe — `GET /memories/list`, `GET /memories/{id}` e
  `PATCH /memories/{id}` devolvem `{'source': 'crm'}`, sem `nexora_*`.

### P2 — `session_id` nunca propagado → `working_memory` nunca escrita

- **Evidencia**: `retain_hook.py:105` tem o kwarg; `memories/postgres.py:159-164` nao o repassa;
  `fact_storage.py` nao tem o parametro. `retain_hook.py:159` nunca entra.
- **Estado**: codigo verde, tabela nunca populada — o pior dos dois.

### P3 — Tabelas de Fase E sem uso

- `procedures`, `procedure_history`, `memory_unit_history` — so schema
  (`d8db3b253158:62,98,132`). `memory_unit_history` tem FK `ON DELETE CASCADE` sobre
  `memory_units(id)` e `invalidate_memory` faz `DELETE FROM memory_units` (`writes.py:496`) —
  mina armada para a Fase E.

### P3 — Risco nao verificado: `_oracle_upgrade` do NEXORA

- `d8db3b253158:181` usa `_pg_schema_prefix()`, enquanto o upstream usa tabela nua no Oracle
  (`d4f8b2e6a1c9:52`). Precisa de verificacao num ambiente Oracle 23ai.

---

## 5. Divergencias entre os relatorios

| Ponto | Relatorio upstream | Relatorio NEXORA | Relatorio qualidade | Verificado |
|---|---|---|---|---|
| Gravidade do relabel | R4 (alta) | — | — | **Alta — confirmada por probe** |
| `session_id` | — | Kritica (working memory orfao) | — | **Confirmada** |
| `working_memory` cru | — | — | P1 (tenant) | **Confirmada** |
| 2 heads | R8 | — | P0 | **Confirmada por parsing do DAG** |
| RRF/semantica do merge | R6 (commit `96745927a`) | — | — | **Commit existe; o NEXORA nao foi revalidado contra ele** |
| NEXORA como extensao fina, nao sistema paralelo | — | — | AGY: sem duplicacao estrutural | **Confirmada** — 3 duplicacoes triviais (`tokenize_query`, `utcnow`, normalizar nome) |
| Metodos NEXORA no contrato do store | 4 | 4 + 1 dataclass | 4 | **5 (4 metodos + dataclass `EpisodeUnit` em `base.py:394`)** |

---

## 6. Duplicacoes

| Simbolo | Onde no core | Onde no NEXORA | Veredicto |
|---|---|---|---|
| `tokenize_query` | `search/retrieval.py:28` | `nexora/recall/episodes.py:104` | Trivial — 1 linha, **nao extrair** |
| `utcnow` | `retain/orchestrator.py:183` | `nexora/episodes.py:26`, `store.py:22`, `working_memory.py:18` | Trivial — **nao extrair** |
| Normalizacao de nome de entidade | `retain/entity_processing.py:57` | `nexora/episodes.py:61`, `nexora/recall/episodes.py:114` | Trivial — **nao extrair** |
| `_as_json` | `memories/pg/episodes.py:30` | `nexora/store.py:30` | Trivial |
| Classificacao / agrupamento temporal / proveniencia / memoria de trabalho / RRF | — | — | **Nenhuma duplicacao estrutural** |

---

## 7. Contratos do upstream que precisam continuar compativeis

| Contrato | Onde | Como quebrar o fork |
|---|---|
| Serializacao de metadata no INSERT | `memories/pg/writes.py:91` | As chaves `nexora_*` nunca chegam ao banco → sem provenance, sem grouping |
| Ordem do enrich antes do insert | `retain/orchestrator.py:919-928` | As decisoes de intake caem no nada |
| Assinatura de `MemoriesExtension` | `memories/base.py:1197` | `@abstractmethod` novo → `PostgresMemories` quebra na importacao |
| `recall_unified` + nomes dos arms | `memories/base.py:2019`, `search/fusion.py:76` | `source_names` e posicional → score do NEXORA zera em silencio |
| 16 params posicionais do insert | `engine/db/ops.py:403` | Coluna nova no meio realoca o bind — falha silenciosa (ambos jsonb) |
| `fq_table` / `STORE_TABLES` | `engine/schema.py:16-61` | `episodes` numa `STORE_TABLES` nova → `StoreTableAccessError` |
| `backend_type` | `engine/db/base.py:47` | Valor renomeado → `nexora_supported_by` vira `False` → NEXORA desliga |
| `compute_recency_decay` | `search/reranking.py:63` | Assinatura muda → o score temporal do episodio quebra |
| `canonical_name` | `memories/pg/graph.py:480` | Renomeado → `entity_score` zera em silencio |
| `drop_null_values` / `as_string_metadata` | `engine/metadata_utils.py:22,29` | `public_metadata` perde a base |

---

## 8. Testes executados

| Suite | Resultado |
|---|---|
| `tests/test_nexora_metadata_persistence.py` (novo) | **21 passed** |
| Suite NEXORA completa (7 arquivos) | **108 passed** |
| `hindsight-system-tests/tests/test_120_nexora_episode_recall.py` | **5 passed** |
| Probe re-send (temporario, removido) | **3 de 3 unidades perderam `nexora_*`** |
| Probe de endpoints publicos (temporario, removido) | list/get/patch → `{'source': 'crm'}` (limpos) |
| `./scripts/hooks/lint.sh` | **All lints passed** |

**Nao executado:** a suite completa do api-slim, `hindsight-integration-tests`,
`hindsight-system-evals`, `hindsight-cli`, control-plane, e o ambiente Oracle 23ai.

---

## 9. O que a ADR nao deve afirmar

1. **Nao afirmar que o merge e automatico.** `merge-tree` mostra 1 conflito de conteudo, mas os
   ~30 arquivos mesclados automaticamente precisam de **validacao semantica** — o merge automatico
   preserva a forma, nao o sentido.
2. **Nao afirmar que o upstream e estavel onde nao e.** `memories/base.py`, `postgres.py`,
   `orchestrator.py`, `fact_storage.py`, `memory_engine.py` e `api/http.py` mudaram recentemente.
3. **Nao afirmar que o NEXORA roda em Oracle.** O gate `nexora_supported_by` so permite Postgres
   (`retain_hook.py:45`), e `_oracle_upgrade` do NEXORA nunca foi exercitado.
4. **Nao afirmar que o working memory funciona.** Nao funciona: o `session_id` nunca chega.
5. **Nao afirmar que o backup cobre o NEXORA.** Nao cobre.
6. **Nao afirmar que as tabelas de Fase E sao uma feature.** Sao schema para a Fase E.

---

*Rastreabilidade: fork `69142c696`, upstream `75a7b99b1`, merge-base `c828c7e41`, Python 3.11.18,
`hindsight-api-slim` 1.3.0. Auditoria de 2026-12-06. Nenhum merge, rebase ou commit executado.*