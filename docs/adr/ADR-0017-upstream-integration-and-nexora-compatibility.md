# ADR-0017 — Estratégia de Integração e Compatibilidade entre Hindsight Upstream e o NEXORA Memory Engine

- **Status:** Proposta (aguarda aprovação do Gabriel)
- **Data:** 2026-12-06
- **Escopo:** `hindsight-api-slim/hindsight_api/` (core + `engine/nexora/`), migrations, backup/restore, contratos de API
- **Complementa:** `docs/roadmap.md` (Fases B–F do NEXORA), `docs/architecture/nexora-memory-engine.md`
- **Rastreabilidade:** fork `69142c696700db8f1ca436f1ff2a63d79de69150` · upstream `75a7b99b197596afaad617a876341f6ea1114f5c` · merge-base `c828c7e41527d0c4916cac0ba2b56334fed4a79d` · Python 3.11.18 · `hindsight-api-slim` 1.3.0 (upstream 1.3.1) · auditoria de 2026-12-06

---

## 1. Contexto

`RAGton/hindsight-nexoradesk` é um fork de `hindsightai/hindsight` (o repositório oficial, anteriormente
sob a org `vectorize-io`). O fork carrega o **NEXORA Memory Engine**: uma extensão que adiciona
classificação de intake, agrupamento de experiência em episódios, proveniência e um modo de recall
por episódio (`POST /v1/default/banks/{id}/nexora/recall/episodes`).

O upstream recebe atualizações com frequência. No momento desta auditoria o fork está **7 commits à
frente e 109 atrás** do upstream, e o upstream já alterou 1.610 arquivos desde o merge-base
(+24.103 / −24.808 linhas), com o churn concentrado exatamente nas regiões que o fork patchou.

O fork hoje absorve updates por **tentativa e erro**: um merge manual, se resolver, e a auditoria
descobre depois o que quebrou. Não há procedimento documentado, não há matriz de contratos, e não há
teste que garanta que a extensão NEXORA não regrediu o Hindsight original.

## 2. Problema arquitetural

O NEXORA **não é um sistema paralelo** — é uma extensão fina sobre o core. O levantamento mecânico
confirmou: não há duplicação estrutural entre `engine/nexora/` e o core. O NEXORA **consome** o
classificador, o RRF, o decay de recência e o mapa de entidades que já existem. Ele acrescenta
quatro coisas que o core não tem: `memory_kind`, agrupamento em episódios, proveniência com
confiança, e o modo de recall por episódio.

O problema, então, não é duplicação. É **acoplamento sem contrato formal**: o NEXORA entra no core
por mutação de `ProcessedFact.metadata` antes do INSERT, espalhada por quatro arquivos
(`retain/orchestrator.py:919-927`, `retain/fact_storage.py:126-149`, `memories/base.py:1642-1658`,
`memories/postgres.py:126-145`), sem interface de extensão formal — e envolvida em `try/except`
que engole a falha (`orchestrator.py:924-927` e `:1004-1007`).

Duas consequências verificadas empiricamente nesta auditoria:

1. **O NEXORA pode estar 100% desligado sem ninguém notar.** Se `nexora_supported_by` retornar `False`
   (porque o upstream renomeou `"postgresql"`), ou se o enrich rodar depois do INSERT, o retain
   responde 200 e a memória simplesmente não tem mais nada que o NEXORA deduziu.
2. **Um re-send do mesmo documento apaga o que o NEXORA deduziu.** Verificado com probe temporário:
   após o segundo retain do mesmo `document_id`, **3 de 3 unidades perderam todas as chaves
   `nexora_*`** da coluna `metadata`. Causa: `memories/pg/retain.py:355` executa
   `SET tags = $3, metadata = $4` onde `metadata_json` é o metadata **do caller apenas**. A
   *comparação* foi corrigida (`public_metadata(...)`, `pg/retain.py:344`), mas a *escrita* não foi.

## 3. Objetivos

- Continuar recebendo melhorias do Hindsight upstream sem reescrever o fork.
- Preservar o NEXORA Memory Engine intacto ao longo de cada sync.
- Detectar quebra de compatibilidade **antes** do merge, não depois.
- Preservar dados, APIs e migrations existentes.
- Manter o Hindsight como núcleo e o NEXORA como extensão sobre ele.

## 4. Não objetivos

- Não reescrever o sistema em Rust ou outra linguagem.
- Não substituir a arquitetura do Hindsight.
- Não criar uma camada de integração nova por elegância — só onde um contrato demonstrado a exigir.
- Não fazer refatoração ampla nem migração destrutiva.
- Não reimplementar o que o core já faz (classificação, RRF, proveniência genérica).
- Não criar um segundo sistema de memória.

## 5. Arquitetura atual (verificada no código)

### 5.1 Hindsight Core — o que precisa continuar compatível

| Contrato | Onde | Por que é crítico |
|---|---|---|
| `MemoriesExtension` (ABC do store) | `engine/memories/base.py:1197` | Store novo quebra se o upstream adicionar `@abstractmethod` |
| `insert_facts` (abstract) | `engine/memories/base.py:1600` | Devolve os `unit_ids` na ordem; o hook de episódios depende disso |
| `recall_unified` (abstract) | `engine/memories/base.py:2019` | A única interface de recall; os 4 arms saem daqui |
| `insert_facts_batch` (16 params posicionais) | `engine/db/ops.py:403`, `db/ops_postgresql.py:227` | Inserir coluna no meio realoca o bind — falha silenciosa (ambos jsonb) |
| Serialização de metadata no INSERT | `engine/memories/pg/writes.py:91` | `json.dumps(fact.metadata)` — **o contrato mais frágil** |
| Tabela-nome do store | `engine/schema.py:16-61` + `tests/test_store_table_boundary.py:80` | `fq_table` lança `StoreTableAccessError` para as tabelas do store |
| `drop_null_values` / `as_string_metadata` | `engine/metadata_utils.py:22,29` | Contrato de escrita/leitura do metadata (#3209) |
| RRF | `engine/search/fusion.py:49` | Ordem dos arms é **posicional**: semantic, bm25, graph, temporal |
| `compute_recency_decay` | `engine/search/reranking.py:63` | Compartilhado com o recall clássico |

O upstream **não mudou** `metadata_utils.py`, `db/ops*`, `schema.py`, `interface.py`,
`search/retrieval.py`, `search/reranking.py`, `search/tracer.py`, `response_models.py`,
`memories/pg/retain.py` e `memories/pg/recall.py` desde o merge-base. O churn está em
`memories/base.py`, `memories/postgres.py`, `memories/pg/*`, `retain/orchestrator.py`,
`retain/fact_storage.py`, `memory_engine.py` e `api/http.py` — exatamente onde o fork patchou.

### 5.2 NEXORA Memory Engine — o que já está pronto

| Componente | Estado | Evidência |
|---|---|---|
| Classificação de intake (7 `memory_kind`) | Implementado e testado | `engine/nexora/classifier.py:63` |
| Proveniência (kind + confidence + source) | Implementado e testado | `engine/nexora/provenance.py:57-96` |
| Decisão de persistência (drop/working/persist) | Implementado e testado | `engine/nexora/promotion.py:29` |
| Agrupamento em episódios | Implementado e testado | `engine/nexora/episodes.py:87` |
| Tabela `episodes` + `memory_units.episode_id` | Implementado e testado | `engine/nexora/store.py:43`; `memories/pg/writes.py:181` |
| Recall por episódio (endpoint) | Implementado e testado | `api/http.py:6162`; `engine/memory_engine.py:11765` |
| `public_metadata` (contrato de metadata público) | Implementado e testado | `engine/metadata_utils.py:49` |
| Tabela `working_memory` | **Código órfão** — `session_id` nunca é propagado | `engine/nexora/working_memory.py:26`; `memories/postgres.py:159-164` |
| Tabelas `procedures`, `procedure_history`, `memory_unit_history` | **Schema-futuro** (Fase E) — nenhum código as usa | `alembic/versions/d8db3b253158_...py:62,98,132` |

### 5.3 Integration Boundary

O NEXORA toca o core em **13 pontos**, sendo os mais expostos:

1. `retain/orchestrator.py:925` — enrich **antes** do insert (ordem obrigatória).
2. `retain/orchestrator.py:999` — enrich de episódios **depois** do insert (precisa dos `unit_ids`).
3. `memories/pg/writes.py:91` — a coluna `metadata` é serializada do fact.
4. `memories/base.py:1626,1642,2129,2141` — 4 métodos no contrato do store, todos com default no-op.
5. `memories/pg/retain.py:344` e `memories/base.py:4014` — `public_metadata` na comparação do relabel.
6. `metadata_utils.py:49` + `response_models.py:552` + `memory_engine.py:484` — filtro de metadata.
7. `memory_engine.py:11765-11999` — ~235 linhas do motor de recall de episódios dentro do core.
8. `nexora/recall/episodes.py:374` — `reciprocal_rank_fusion` e `candidate.rrf_score` por atributo.
9. `nexora/recall/episodes.py:271` — `canonical_name` do mapa de entidades.
10. `memories/pg/graph.py:480` — `entity_map_for_units` (formato do dicionário).

---

## 6. Decisão

### 6.1 Decisão 1 — O NEXORA permanece uma extensão sobre o core, com contratos explícitos

O NEXORA **não** vira um plugin, **não** vira um sistema paralelo e **não** ganha uma camada de
integração nova. Ele continua consumindo o core — classificação, RRF, decay, mapa de entidades — e
continua adicionando só o que o core não tem.

O que muda é que **todo acoplamento passa a ser um contrato nomeado e testado**, não uma mutação
silenciosa. Especificamente:

- **6.1.1 O enrich pré-insert vira um contrato do store, não uma mutação externa.**
  `MemoriesExtension.enrich_facts_with_nexora` **já existe** (`base.py:1642`) com default no-op —
  essa parte está certa. O que falta é um ponto de extensão simétrico no *write path*: um
  `build_fact_metadata(fact) -> dict` no contrato do store, para que o upstream possa mudar a
  serialização (`writes.py:91`) sem que a decisão do NEXORA caia no vazio.

- **6.1.2 A falha do enrich deixa de ser silenciosa.**
  Hoje `except Exception: logger.exception(...)` e o retain segue (200 para o caller). Isso é
  unacceptable para um componente cuja ausência muda o significado do dado. O comportamento
  desejado: **log em nível warning + contador de metric** (`nexora_enrichment_failures`), e uma
  verificação de sanidade que prove, num teste, que o enrich **ocorreu antes** do insert.

- **6.1.3 O motor de recall de episódios sai do `memory_engine.py`.**
  As ~235 linhas de `memory_engine.py:11765-11999` movem-se para `engine/nexora/recall/episodes.py`
  (que já é o local natural), deixando no core um delegador de uma linha. Isso reduz a superfície de
  acoplamento de ~235 linhas para ~5 e tira do arquivo mais volátil do repo (25.559 linhas, 14
  commits upstream desde o merge-base) o maior bloco de código NEXORA.

### 6.2 Decisão 2 — O namespace de metadata do NEXORA é registrado, não prefixado por convenção

Hoje `public_metadata()` filtra pelo prefixo `"nexora_"` (`metadata_utils.py:30,59`). Isso é
**deny-list disfarçada de allow-list**: qualquer chave de bookkeeping nova — do NEXORA, de outra
extensão, ou do próprio upstream — **vaza para a API pública**. O upstream já tem chaves internas
com outros prefixos (`src:` em `memories/base.py:328`, e as constantes `META_*`).

Decisão: manter `nexora_` como prefixo (não colide com nada no upstream hoje), mas registrar o
namespace numa lista explícita e **centralizar a aplicação do filtro num único ponto** — hoje ele
é aplicado em 5 lugares (`response_models.py:552`, `memory_engine.py:484,14564,14610`,
`memories/base.py:4014`, `memories/pg/retain.py:344`), o que é um convite a esquecer um.

Verificado empiricamente nesta auditoria: **os caminhos públicos estão limpos hoje**. O probe
confirmou que `GET /memories/list`, `GET /memories/{id}` e `PATCH /memories/{id}` devolvem
`{'source': 'crm'}` — sem `nexora_*`. O risco aqui é de **regressão futura**, não de bug atual.

### 6.3 Decisão 3 — O metadata gravado é preservado no relabel (correção de bug, não arquitetura)

O relabel sobrescreve a coluna `metadata` inteira com o metadata do caller, apagando as chaves do
engine (`pg/retain.py:355`, `:376`; e `memories/base.py:4004` via `META_METADATA_JSON`).

Três opções avaliadas:

| Opção | O que faz | Risco |
|---|---|---|
| **A. Merge no SQL** (`metadata = metadata \|\| $4::jsonb`) | Preserva as chaves internas, mas **apaga** as do caller que saíram do documento | Muda a semântica "set in full" que o upstream impõe (`pg/retain.py:327`) |
| **B. Reescrever o dict no Python** (preserva `nexora_*`, substitui o resto) | Correto semanticamente; ~15 linhas; roda só quando a unit é tocada | Acopla o relabel à lista de namespaces do engine |
| **C. Coluna própria para o metadata do engine** | Mais limpo conceitualmente | Migration + mudança de contrato de leitura; **mudança de schema — fora do escopo desta ADR** |

**Decisão: B**, nesta ADR, como correção pequena e justificada. A opção C fica registrada como
recomendação para uma ADR futura, porque é a que resolve a classe inteira do problema — mas muda
schema e contrato de leitura, e a missão proíbe isso sem autorização.

### 6.4 Decisão 4 — O grafo de migrations absorve o upstream por revisão de merge

O fork e o upstream compartilham o mesmo pai (`kbtok1a2b3c4`): a migration do NEXORA
(`d8db3b253158`) e a do upstream (`b7e4c1a9d2f6` → `c0a5f7e2d913` → `d4f8b2e6a1c9`) saem dele.
Integrar sem cuidado deixa **2 heads** — `alembic upgrade head` fica ambíguo e
`tests/test_alembic_dag.py:21` falha.

Decisão: **uma revisão de merge nova**, com `down_revision = ("d8db3b253158", "d4f8b2e6a1c9")`,
**sem alterar o `down_revision` do NEXORA**. O padrão já tem 6 precedentes no repo
(`8c6fa6f7230b`, `c1d2e3f4a5b6`, `e1f2a3b4c5d6`, `e5b1c7d3a902`, `h3i4j5k6l7m8`,
`m3rg3h3ad5f6`), 4 deles com `down_revision` tupla.

A alternativa (mudar o `down_revision` do NEXORA para `d4f8b2e6a1c9`) foi **rejeitada**: reescreve
histórico já publicado e empurra o próximo upstream para 2 heads de novo. A revisão de merge absorve
o conflito uma vez só.

### 6.5 Decisão 5 — O NEXORA entra no backup/restore pela extensão que já existe

`BACKUP_TABLES` (`admin/cli.py:63-96`) lista 26 tabelas — **nenhuma NEXORA**. Num restore, as
tabelas NEXORA **não são truncadas nem restauradas**: sobrevivem com os UUIDs antigos de
`memory_units`, que o restore truncou e reinseriu com UUIDs novos. O resultado é integridade
referencial órfã silenciosa — pior do que "ficariam de fora".

O gancho já existe: `_effective_backup_tables()` (`admin/cli.py:306`) consulta
`TenantExtension.extra_bank_tables()` e inclui tabelas com `include_in_backup=True`
(`extensions/bank_tables.py:41,53`); `BankScopedTable` também tem `delete_with_bank`
(`bank_tables.py:56`) para o sweep no `delete_bank`.

Decisão: registrar as tabelas NEXORA (`episodes`, `procedures`, `procedure_history`,
`working_memory`, `memory_unit_history`) como `BankScopedTable` numa extensão do NEXORA. Ordem
importa: `procedures` referencia `episodes`, e `memory_unit_history` referencia `memory_units`.

### 6.6 Decisão 6 — O `working_memory` é qualificado por schema, e o `session_id` é decidido

`engine/nexora/working_memory.py:57,89,114,134` usa **nome de tabela cru** (`INSERT INTO
working_memory`), enquanto o resto do NEXORA usa `fq_table(...)`. O isolamento por tenant é um
contextvar (`schema_context.py:13`) com prefixo em `fq_table` (`engine/schema.py:46`) — **não há
`SET search_path` em runtime**. Ou seja: em multi-tenant, o `working_memory` escreveria no schema
errado.

Hoje isso é latente, porque `session_id` nunca é propagado
(`memories/postgres.py:159-164` não o repassa) → o caminho nunca dispara → a tabela nunca é
escrita. Mas é uma armadilha armada.

Decisão: **qualificar o `working_memory` com `fq_table` agora** (correção de 4 linhas, risco zero,
elimina a armadilha). E o `session_id`: ou a rota é completada (o retain propaga `session_id` até o
hook) ou o recurso é declarado Fase E junto com `procedures`. **O estado atual — código verde,
tabela nunca escrita — é o pior dos dois**: parece implementado e não é.

### 6.7 Decisão 7 — O contrato do store é coberto por teste

`tests/test_memories_extension.py` (65 testes) é o teste que se intitula "a interface está
completa" — e **não menciona `nexora` nem `episode`**. Os 4 métodos que o NEXORA adicionou à ABC
(`base.py:1626,1642,2129,2141`) não têm cobertura de contrato.

Decisão: estender esse teste com 4 casos — um store não-Postgres deve continuar **instanciável** e
**no-op**. É o teste que garante a premissa central desta ADR: *a extensão NEXORA não quebra o
Hindsight original*.

---

## 7. Política de reutilização das funcionalidades do Hindsight

| Categoria do NEXORA | Reutilizar do core | Status |
|---|---|---|
| Classificação de intake | `fact_type` do core + heurística própria de `memory_kind` | Correto — `memory_kind` não é `fact_type` |
| Fusão de scores | `reciprocal_rank_fusion` (`search/fusion.py:49`) | Correto — já consome |
| Recência / temporal | `compute_recency_decay` (`search/reranking.py:63`) | Correto — já consome |
| Mapa de entidades | `entity_map_for_units` (`memories/pg/graph.py:480`) | Correto — já consome |
| Embeddings / BM25 / graph / temporal arms | `retrieve_all_fact_types_parallel` (`search/retrieval.py:129`) | Correto — os 4 arms são os do recall clássico |
| RRF + reranking | `search/fusion.py`, `search/reranking.py` | Correto |
| Sanitização de texto | `sanitize_text` do core | Correto |
| **Agrupamento em episódios** | — | **Exclusivo do NEXORA** (não existe no core) |
| **Proveniência com confidence** | — | **Exclusivo do NEXORA** |
| **Recall por episódio** | — | **Exclusivo do NEXORA** |

O AGY levantou 3 duplicações triviais (`tokenize_query`, `utcnow`, normalização de nome de
entidade). **Nenhuma justifica refatoração** — são uma linha cada e a extração criaria um módulo
compartilhado sem consumidor.

---

## 8. Política de extensões NEXORA

1. **Namespace registrado.** `nexora_` é o namespace do engine. Toda chave de bookkeeping do NEXORA
   entra por `public_metadata()` num ponto único.
2. **Store decide, engine padroniza.** `nexora_supported_by(conn)` é o portão; o default do contrato
   é no-op. Um store que não suporta NEXORA escreve exatamente as mesmas linhas de antes.
3. **Falha visível.** Falha de enrich é log em warning + métrica, nunca silenciosa.
4. **Determinismo.** `episode_id` é SHA-256 de `bank_id + session_goal + fatos ordenados`
   (`episodes.py:30-43`) — reprocessar não duplica, e bancos não colidem.
5. **Isolamento.** Tabelas NEXORA são por schema de tenant, qualificadas com `fq_table`. Nenhum
   caminho de escrita usa nome cru.
6. **Nada de Fase E no código de runtime.** `procedures`, `procedure_history` e
   `memory_unit_history` existem como schema para a Fase E. A Fase E do roadmap segue desmarcada
   (`docs/roadmap.md:105`).

---

## 9. Compatibilidade de API

- O endpoint NEXORA é **aditivo**: `POST /v1/default/banks/{id}/nexora/recall/episodes`. Nenhuma rota
  existente muda de forma. O gate `check-openapi-compatibility`
  (`.github/workflows/test.yml:5811`) compara com o merge-base e falha em endpoint removido ou campo
  obrigatório novo — adição é compatível.
- O recall clássico permanece intocado: é verificado por `test_120_nexora_episode_recall.py:112`.
- O `public_metadata` garante que o caller só vê o metadata que ele enviou — verificado por probe
  em 3 endpoints (`GET /memories/list`, `GET /memories/{id}`, `PATCH /memories/{id}`).
- **Regeneração obrigatória:** `scripts/generate-openapi.sh` + `scripts/generate-clients.sh` depois
  de qualquer merge que toque `api/http.py`. O gate `verify-generated-files`
  (`test.yml:5723`) falha se `git status --porcelain` não estiver limpo. São 2 specs
  (`hindsight-docs/static/openapi.json`, `skills/hindsight-docs/references/openapi.json`) e 8 SDKs.

---

## 10. Compatibilidade de armazenamento

- A coluna `metadata` do `memory_units` guarda o metadata **do caller** — no upstream, sem bag
  (`pg/writes.py:91` → `ops_postgresql.py:271`). O bag (`META_*`, `src:`) é contrato **paralelo**,
  só para stores sem a coluna (`base.py:106-175`, `:683-720`).
- O NEXORA **rompe esse contrato** ao enfiar `nexora_*` no mesmo dict. É uma violação consciente e
  documentada — e é a razão de `public_metadata` existir. Registrado como risco的结构ural: se o
  upstream passar a prefixar chaves internas próprias no metadata do caller, o filtro por prefixo
  não cobre.
- `memory_units.episode_id` é coluna nova numa tabela do store — **owned pelo upstream**. O upstream
  já demonstrou o padrão correto: `d4f8b2e6a1c9` adiciona `consolidation_outage_failures` **às duas
  tabelas** (`memory_units` e `invalidated_memory_units`). O NEXORA fez o mesmo com `episode_id`. Não
  há drift entre archive e live.
- `episode_id` **sobrevive** ao arquivamento/restauração: `_archive_columns` (`writes.py:412`) lê a
  lista de colunas do catálogo, então a coluna nova entra sozinha. Mas `_ARCHIVE_SELECT`
  (`writes.py:418`) é fixa e não inclui `episode_id`, e `StoredMemory` (`base.py:344-390`) não tem
  o campo — **o dado sobrevive, a leitura não expõe**.

---

## 11. Compatibilidade de migrations

- Migrations do NEXORA são **aditivas** (tabelas novas + coluna nullable + FK deferrada
  `NOT VALID`). Nenhuma destrutiva.
- A migration do NEXORA tem dispatcher `run_for_dialect` e os 4 slots (`pg`/`oracle`, up/down) — passa
  em `tests/test_migration_shape.py:28`.
- **Decisão 6.4:** revisão de merge com `down_revision` tupla, sem mexer no NEXORA.
- `invalidated_memory_units` espelha `memory_units` — a migration do NEXORA adiciona `episode_id` às
  duas. Mantido em lockstep.
- ⚠️ `memory_unit_history` tem FK `ON DELETE CASCADE` sobre `memory_units(id)`
  (`d8db3b253158:147-149`), e `invalidate_memory` faz `DELETE FROM memory_units`
  (`writes.py:496`). Hoje é inofensivo porque nada escreve nessa tabela — mas é uma mina armada
  para quando a Fase E for implementada.
- ⚠️ A metade `_oracle_upgrade` do NEXORA usa `_pg_schema_prefix()` (`:181`), enquanto o upstream usa
  tabela nua no Oracle (`d4f8b2e6a1c9:52`). **Precisa de verificação num ambiente Oracle 23ai.**

---

## 12. Isolamento por tenant

- Mecanismo: contextvar `_current_schema` (`schema_context.py:13`) + prefixo em `fq_table`
  (`engine/schema.py:46,57`). Sem `SET search_path` em runtime.
- O NEXORA usa `fq_table` em `nexora/store.py:61,119` e em `memories/pg/episodes.py` — **correto**.
- **Exceção: `working_memory.py:57,89,114,134`** — nome de tabela cru. Decisão 6.6 corrige.
- Migração do NEXORA usa `_pg_schema_prefix()`, e o grafo inteiro roda por schema
  (`migrations.py:1576`) — as tabelas NEXORA são criadas em cada schema de tenant.
- **Zero teste de isolamento por tenant no NEXORA.** Existe isolamento por *bank*
  (`test_nexora_recall_episodes.py:447,496`; `test_120:133`), que não é a mesma coisa. O modelo a
  copiar é `tests/test_schema_isolation.py`.

---

## 13. Estratégia de sincronização com upstream

O procedimento completo está em **`docs/research/upstream-sync-procedure.md`**. Resumo:

1. `git fetch upstream --prune`; medir `git rev-list --left-right --count main...upstream/main`.
2. Classificar os commits upstream por área; os que tocam `memories/base.py`,
   `memories/postgres.py`, `memories/pg/*`, `retain/*`, `memory_engine.py`, `api/http.py` são
   **conflito esperado**.
3. Rodar `git merge-tree --write-tree main upstream/main` — **dry-run, não toca a worktree** — e
   ler a lista de conflitos antes de qualquer merge.
4. Resolver o `uv.lock` regenerando (`uv lock`), nunca à mão.
5. Verificar a matriz de contratos (§16) e a matriz de regressão (§15) **antes** de commitar.
6. Rodar `./scripts/hooks/lint.sh` e `LINT_ALL=1 ./scripts/hooks/lint.sh`.
7. Regenerar openapi + clientes; `verify-generated-files` e `check-openapi-compatibility`.
8. Commit por assunto, push, tag.

---

## 14. Estratégia de testes

Pirâmide existente e o que falta — detalhado em **`docs/research/nexora-regression-matrix.md`**.

| Camada | Onde | Comando | Custo |
|---|---|---|---|
| Unitários | `hindsight-api-slim/tests/` (765 arquivos) | `cd hindsight-api-slim && uv run pytest tests/` | Minutos (pg0 + 8 workers) |
| Blackbox | `hindsight-system-tests/tests/` (127 arquivos) | `cd hindsight-system-tests && uv run pytest tests -v` | Barato, sem segredos — roda em PR de fork |
| Integração | `hindsight-integration-tests/tests/` | Precisa de servidor no ar | Médio |
| Evals | `hindsight-system-evals/` | `uv run run-amb --dataset locomo --split locomo10` | Caro (LLM real) |
| Upgrade | `hindsight-dev/upgrade_tests/` | `uv run pytest upgrade_tests` | Caro |
| CLI Rust | `hindsight-cli/tests/` | `cd hindsight-cli && cargo test` | Rápido |
| Control plane | `hindsight-control-plane/tests/` (28 arquivos) | `cd hindsight-control-plane && npm test` | Rápido |

---

## 15. Observabilidade

- O enrich NEXORA **precisa** de contador de falha. Hoje o `try/except` engole e o NEXORA pode estar
  desligado sem sinal. Métrica mínima: `nexora_enrichment_failures` (counter) e
  `nexora_enrichment_skipped_total` (por motivo do `nexora_supported_by`).
- O `NexoraDiagnostics` já existe no tracer (`search/trace.py:33`, `search/tracer.py:325`) e só é
  preenchido quando `trace=True` — é o canal natural para o diagnóstico do recall por episódio.
- O `updated_at` é o sinal de "isto foi editado" (`pg/retain.py:327-330`); a correção do relabel
  (§6.3) é o que impede esse sinal de se mover num documento que ninguém mudou.

---

## 16. Versionamento

- O fork versiona junto com o upstream (`hindsight-api-slim/pyproject.toml:7` — hoje 1.3.0, upstream
  1.3.1). Após o merge, o fork sobe para a versão do upstream.
- Cada sync absorvido recebe **um commit por assunto** e uma **tag anotada** (padrão SemVer +
  conventional commits do projeto).
- O registro de "qual versão do upstream é compatível" fica em
  `docs/research/upstream-sync-procedure.md` (§10 do procedimento), não num manifesto novo.

---

## 17. Rollback

O merge é feito em **branch dedicada**, nunca direto na `main`. Rollback = apagar a branch.
Rollback de **dados** = o restore é a única ferramenta (e ela hoje não cobre o NEXORA — Decisão 6.5
corrige). Por isso a ordem do merge importa: **a extensão de backup/restore entra antes** de
qualquer merge que mude o schema, para que exista sempre um caminho de volta.

---

## 18. Alternativas consideradas

| Alternativa | Por que rejeitada |
|---|---|
| **NEXORA como plugin/extension do upstream** | Seria a solução ideal, mas exige submit ao upstream — não está no escopo, e o fork precisa existir agora |
| **Camada de integração nova (adapter entre core e NEXORA)** | Nenhuma interface existente é insuficiente para justificar uma camada a mais. O `MemoriesExtension` já é o contrato certo; falta **testar**, não **abstrair** |
| **Fork rebase contínuo sobre upstream** | Reescrever os 7 commits do fork a cada sync multiplica o conflito. Merge é mais barato e auditável |
| **Reescrever o NEXORA em cima de um schema novo do NEXORA** | Mudaria schema, contrato de leitura e API. Explicitamente fora do escopo |
| **Coluna própria para o metadata do engine (opção C do §6.3)** | É a solução correta para a classe do problema, mas muda schema e contrato de leitura. Registrada para uma ADR futura com autorização |
| **Deixar o `working_memory` como está (latente)** | Código que parece implementado e nunca roda é pior que código ausente |

---

## 19. Consequências

**Positivas**
- O sync com upstream passa a ter um procedimento repetível, com conflito medido antes do merge.
- A quebra de compatibilidade é detectada por teste, não por incidente.
- O NEXORA deixa de ser um acoplamento difuso e passa a ter contratos nomeados.
- O backup/restore passa a cobrir as tabelas NEXORA.
- O re-send deixa de apagar o que o NEXORA deduziu.

**Negativas**
- Custo de manutenção de um merge revision e de uma extensão de backup a cada sync.
- A extração do motor de recall para `engine/nexora/` toca `memory_engine.py` — um arquivo que o
  upstream muda com frequência. É uma mudança grande num arquivo sensível, feita **uma vez**, para
  evitar conflitos recorrentes.
- O filtro de metadata centralizado exige revisar os 5 call sites atuais.

**Neutras**
- O endpoint NEXORA e as rotas existentes permanecem como estão.
- As tabelas de Fase E continuam existindo sem uso (decisão consciente, §8.6).

---

## 20. Riscos

| Risco | Prob. | Impacto | Mitigação |
|---|---|---|---|
| Upstream adiciona `@abstractmethod` na `MemoriesExtension` | Média | Alto | Decisão 6.1 + §7 do teste de contrato; sem default, o fork quebra na importação |
| Upstream muda a serialização do metadata no INSERT | Baixa | **Crítico** | Decisão 6.1.1 (ponto de extensão no write path) |
| Upstream move `episodes` para `STORE_TABLES` | Baixa | Alto | `fq_table` passaria a lançar `StoreTableAccessError`; decidir antes |
| Upstream muda a semântica do RRF (já mudou em `96745927a`) | Média | Médio | O `rrf_score` não muda, mas o `RetrievalResult` mesclado sim — rodar o benchmark de experience-recovery |
| Upstream reordena os arms do RRF | Baixa | Alto | `source_names` é posicional (`fusion.py:76`) — o score do NEXORA zera em silêncio |
| Upstream renomeia `backend_type`/`"postgresql"` | Baixa | Alto | `nexora_supported_by` vira `False` e o NEXORA desliga em silêncio — por isso a métrica |
| `uv.lock` conflita | **Certa** | Baixo | Regenerar com `uv lock` |
| `openapi`/SDKs divergem | **Certa** | Médio | Regenerar; os gates de CI cobrem |
| Restore deixa as tabelas NEXORA órfãs | **Certa** | Alto | Decisão 6.5 |
| Re-send apaga o metadata do NEXORA | **Certa** | Alto | Decisão 6.3 (opção B) |
| Oracle: `_oracle_upgrade` do NEXORA usa prefixo de schema | Média | Médio | Verificar em ambiente Oracle 23ai |

---

## 21. Critérios de aceitação

- [ ] `git merge-tree --write-tree main upstream/main` reporta **zero** conflitos de conteúdo
      (hoje: 1 — `uv.lock`).
- [ ] O grafo de migrations tem **1 head** (`tests/test_alembic_dag.py:21` passa).
- [ ] `tests/test_memories_extension.py` cobre os 4 métodos NEXORA do contrato do store.
- [ ] O re-send do mesmo documento **preserva** as chaves `nexora_*` (teste que falha hoje).
- [ ] As tabelas NEXORA entram no backup/restore (teste backup → restore).
- [ ] Existe teste de isolamento por tenant para o NEXORA.
- [ ] `working_memory.py` usa `fq_table` em todas as queries.
- [ ] A falha de enrich do NEXORA é observável (métrica + warning).
- [ ] `GET /memories/list`, `GET /memories/{id}` e `PATCH /memories/{id}` não expõem `nexora_*`.
- [ ] `./scripts/hooks/lint.sh` e `LINT_ALL=1 ./scripts/hooks/lint.sh` passam.
- [ ] `verify-generated-files` e `check-openapi-compatibility` passam.
- [ ] A suíte NEXORA (108 testes) e o blackbox `test_120` (5 testes) passam.
- [ ] Nenhuma rota existente muda de forma; o recall clássico responde igual.

---

## 22. Rastreabilidade

| Item | Valor |
|---|---|
| Commit do fork auditado | `69142c696700db8f1ca436f1ff2a63d79de69150` |
| Branch | `main` |
| Upstream | `75a7b99b197596afaad617a876341f6ea1114f5c` (`upstream/main`) |
| Merge-base | `c828c7e41527d0c4916cac0ba2b56334fed4a79d` |
| Divergência | 7 à frente / 109 atrás |
| Head do upstream | `d4f8b2e6a1c9` (migration) |
| Head do fork | `d8db3b253158` (migration) — **2 heads ao integrar** |
| Python | 3.11.18 |
| `hindsight-api-slim` | 1.3.0 (fork) / 1.3.1 (upstream) |
| Testes executados | `test_nexora_metadata_persistence.py` (21), suíte NEXORA (108), `test_120` (5), probes temporários (2, removidos) |
| Lint | `./scripts/hooks/lint.sh` → *All lints passed* |
| Data | 2026-12-06 |

---

*Documento gerado por auditoria multiagente: 4 agentes de investigação (upstream, NEXORA, qualidade,
revisão independente) + 1 levantamento mecânico AGY (Gemini 4 Neon Low). Evidências primárias
em `docs/research/upstream-audit-2026-12.md`.*
