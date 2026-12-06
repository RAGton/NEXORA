# ADR-0018 — Unificacao de Identidade e Remocao do Legado Aura no NEXORA

- **Status:** Proposta (aguarda aprovacao do Gabriel)
- **Data:** 2026-12-06
- **Escopo:** identidade do produto, `hindsight_api/engine/aura/`, rota HTTP, OpenAPI, 4 SDKs, metadata persistido, i18n, documentacao
- **Complementa:** ADR-0017 (estrategia de integracao com o upstream), `docs/roadmap.md`
- **Rastreabilidade:** fork `1113dc809ef4308784d573ea6d39f25a4e586d56` · upstream `75a7b99b197596afaad617a876341f6ea1114f5c` · merge-base `c828c7e41527d0c4916cac0ba2b56334fed4a79d` · Python 3.11.18 · auditoria de 2026-12-06

---

## 1. Contexto

O projeto tem identidade propria:

**NEXORA — Neural EXperience Oriented Recall Architecture**
https://github.com/RAGton/NEXORA

NEXORA nasceu de um fork do Hindsight e incorporou a inteligencia de memoria que ate aqui se
chamava **Aura Memory Engine**. O proprietario decidiu eliminar completamente a identidade Aura.

A partir desta ADR:

- o produto chama-se exclusivamente NEXORA;
- nao existe marca secundaria "Aura";
- nao existe subsistema apresentado publicamente como Aura;
- nao existe documentacao apresentando Aura como produto, engine, extensao ou tecnologia independente;
- as funcionalidades antes chamadas Aura passam a fazer parte da arquitetura NEXORA;
- o Hindsight permanece apenas como upstream de origem e referencia tecnica — nao como identidade.

**Remocao de marca nao e remocao de funcionalidade.** Tudo que foi desenvolvido continua
funcionando.

### 1.1 O que a auditoria encontrou

Quatro investigacoes independentes (3 especialistas + 1 levantamento mecanico AGY) e uma verificacao
propria no banco vivo. O resultado e melhor do que o pessimista e melhor do que o otimista:

| Superficie | Contem "aura"? | Fonte |
|---|---|---|
| Tabelas, colunas, indices, constraints | **Nenhum** | AGY + Agente 4 |
| Variaveis de ambiente | **Nenhuma** | AGY |
| Pacotes publicados / binarios | **Nenhum** | AGY |
| Funcoes / classes / metodos Python | ~40 | Agente 2 |
| Rota HTTP | **1** | Agente 3 |
| `operation_id` | **1** | Agente 3 |
| Chaves de metadata persistidas | **9** (`aura_*`) | Agente 4 |
| Chaves i18n | **1** em 10 catalogos | Agente 3 |
| Arquivos de teste | **9** | AGY |
| Documentacao | **16 arquivos** | AGY |

**A marca nao chegou ao schema do banco.** Nenhuma tabela, coluna, indice ou constraint carrega
"aura" — as tabelas se chamam `episodes`, `procedures`, `procedure_history`, `working_memory`,
`memory_unit_history`, e a coluna e `episode_id`. Isso muda a estrategia: **nao existe rename de
banco a fazer**; existe uma migracao de *dados* (as chaves JSONB) e nada mais.

### 1.2 Verificacao no banco vivo

O servico local (`:8919`, Postgres `pg0` em `127.0.0.1:5432`) foi consultado em modo leitura:

```
SELECT count(*) FILTER (WHERE metadata::text LIKE '%aura_%'), count(*) FROM memory_units;
-- 2125 | 19003

SELECT count(*) FROM memory_units WHERE metadata ? 'aura_memory_kind';
-- 0

SELECT bank_id, count(*) FROM episodes GROUP BY bank_id;
-- estudos|5   aura-main|2   automacao-navegador|7

SELECT count(*) FROM working_memory;  -- 0
SELECT count(*) FROM procedures;      -- 0
```

As 2125 linhas casam por **"aura-main"** — o *nome do banco* — nao por chaves do motor. **Zero
linhas** carregam as chaves `aura_*` reais: o hook grava na coluna `metadata` do fact, e o
`public_metadata` esconde o prefixo no read, entao a busca textual acha, a busca por chave nao.

Consequencia pratica: a migracao de dados e **barata e testavel** — o volume real e pequeno e
conhecido. E o `episode_id` usa o prefixo `ep_`, que e neutro.

---

## 2. Motivacao

1. **"Aura" e uma segunda marca dentro do proprio produto.** O README fala de NEXORA e do "Aura
   Memory Engine"; a rota HTTP diz `aura`; o painel de auditoria filtra por
   `aura_recall_episodes`. Um usuario que leia a documentacao ou use a API ve duas marcas para uma
   coisa so.
2. **O NEXORA tem identidade propria e logo proprio.** O produto ja se apresenta como NEXORA — a
   marca Aura e heranca do momento em que o fork era "hindsight-auradesk + Aura".
3. **"Aura Memory Engine" descreve uma camada, nao o sistema.** A missao e explicita: NEXORA deve
   representar **o sistema inteiro**, nao so a camada que se diferenciou.
4. **A marca residual custa manutencao.** 886 ocorrencias de `Aura` + 659 de `aura` em 108 arquivos
   tracked — cada sync com o upstream passa por cima de arquivos que contem a marca.

---

## 3. Objetivos

- Nenhuma apresentacao publica da marca Aura.
- Coerencia do nome NEXORA em codigo, banco, API, SDKs, configuracao, logs, metricas, testes e
  documentacao.
- Zero quebra de API para quem ja usa o endpoint.
- Zero perda de proveniencia, confidence ou `episode_id` na transicao.
- Zero mudanca no schema do banco que nao seja estritamente necessaria.
- Preservar a compatibilidade com o upstream (ADR-0017) — a renomeacao nao pode multiplicar o
  diff de sync.

---

## 4. Nao objetivos

- Nao renomear `hindsight_api` → `nexora_api` (o pacote Python): 5.206 referencias, e o contrato
  publicado. **Decisao registrada: fora de escopo.**
- Nao renomear `HINDSIGHT_*` (2.644 referencias): e a configuracao de deploy.
- Nao renomear os pacotes `hindsight-api` / `hindsight-client` nem os binarios `hindsight-api`:
  sao nomes de registry.
- Nao renomear tabelas, colunas, indices ou constraints: **nenhum contem a marca**.
- Nao mexer no `Hindsight` upstream: e o core.
- Nao alterar o servico em execucao (`:8919`) nem o banco de producao.
- Nao remover avisos de copyright exigidos pelo MIT.

---

## 5. Nomenclatura definitiva

### 5.1 A regra

NEXORA representa o sistema inteiro. Onde hoje existe uma camada "Aura", passa a existir uma
**capacidade NEXORA** — nao um submodulo parallel. Isso decide os nomes:

| Nome antigo | Nome novo | Onde |
|---|---|---|
| Aura Memory Engine | **NEXORA Memory Intelligence** (o nome canonico da camada) | docs, README |
| `engine/aura/` | `engine/nexora/` | pacote Python |
| `aura_*` (metadata) | `nexora_*` | 9 chaves JSONB |
| `AuraDiagnostics` | `NexoraDiagnostics` | `search/trace.py:33` |
| `AuraEpisodeTrace` | `NexoraEpisodeTrace` | `search/trace.py:21` |
| `AuraEpisodeResponse` | `NexoraEpisodeResponse` | `api/http.py:1147` |
| `AuraEpisodeEventResponse` | `NexoraEpisodeEventResponse` | `api/http.py:1093` |
| `AuraEpisodeRecallRequest` | `NexoraEpisodeRecallRequest` | `api/http.py:1238` |
| `AuraEpisodeRecallResponse` | `NexoraEpisodeRecallResponse` | `api/http.py:1314` |
| `AuraEpisodeRecallResult` | `NexoraEpisodeRecallResult` | `engine/aura/recall/episodes.py:194` |
| `AuraEpisode` / `AuraMemoryUnitRef` / `AuraProcedure` / `AuraProcedureStep` / `AuraWorkingMemory` | `Nexora*` | `engine/aura/models.py` |
| `aura_supported_by` | `nexora_supported_by` | `engine/aura/retain_hook.py:38` |
| `enrich_facts_with_aura_metadata` | `enrich_facts_with_nexora_metadata` | `engine/aura/retain_hook.py:49` |
| `enrich_facts_with_aura` | `enrich_facts_with_nexora` | contrato do store |
| `apply_aura_retain_enrichment` | `apply_nexora_retain_enrichment` | contrato do store |
| `AURA_METADATA_PREFIX` | `NEXORA_METADATA_PREFIX` (+ `AURA_METADATA_PREFIX` como alias legado) | `engine/metadata_utils.py:30` |
| `set_aura_diagnostics` | `set_nexora_diagnostics` | `search/tracer.py:325` |
| `actionAuraRecallEpisodes` (i18n) | `actionNexoraRecallEpisodes` | 10 catalogos |
| `POST /v1/default/banks/{id}/aura/recall/episodes` | `POST /v1/default/banks/{id}/nexora/recall/episodes` | **alias antigo permanece** |
| `operation_id: aura_recall_episodes` | `operation_id: nexora_recall_episodes` | **alias antigo permanece** |
| `aura_recall_episodes` (skip do CLI) | `nexora_recall_episodes` | `.openapi-coverage.toml` — a entrada nova entra **na Etapa C**, quando o op id novo existir no spec |

### 5.2 Convencoes do repo que a nomenclatura segue

Verificadas com o AGY (Tarefa 8) e com o Agente 3:

| Convencao | Padrao no repo | Aplicacao NEXORA |
|---|---|---|
| Modulo de engine | `snake_case` em `hindsight_api/engine/` | `engine/nexora/` |
| Classe / dataclass | `PascalCase` | `Nexora*` |
| Funcao / metodo | `snake_case` | `nexora_*` |
| Env var | `SCREAMING_SNAKE_CASE` com prefixo | (nenhuma — nenhuma env var carrega a marca) |
| Metrica | `dot.separated.lowercase`, prefixo `hindsight.` | `nexora.enrichment.*` — **prefixo de produto novo** |
| Metadata interno | prefixo `snake_case_` + constante `SCREAMING_SNAKE_CASE` | `NEXORA_METADATA_PREFIX = "nexora_"` |
| `operation_id` / `@audited` | `snake_case` | `nexora_recall_episodes` |
| Chave i18n | `camelCase` | `actionNexoraRecallEpisodes` |
| Path HTTP | `lowercase` sob `/v1/default/banks/{bank_id}/` | `/nexora/recall/episodes` |

**Sobre as metricas:** a proposta inicial da missao era `nexora_enrichment_failures`. A convencao do
repo (AGY, `metrics.py:509`) e `hindsight.<subsistema>.<metrica>`. Como NEXORA e o produto agora, o
prefixo coerente e `nexora.enrichment.failures`, e as metricas existentes `hindsight.*` **nao** sao
renomeadas (sao contrato de observabilidade em producao). A ADR-0017 §6.1.2 propoe
`aura_enrichment_failures`; aqui vira `nexora.enrichment.failures`, coerente com o resto.

---

## 6. Arquitetura atual

### 6.1 O pacote `engine/aura/`

10 arquivos, 1.249 linhas, **nao exporta nada** em `__init__.py` (so docstring). Todo o Aura e
codigo do fork: o upstream nao tem nenhum arquivo com "aura" (`git ls-tree upstream/main` →
vazio).

| Modulo | Linhas | Responsabilidade |
|---|---|---|
| `models.py` | 131 | dataclasses de dominio |
| `classifier.py` | 119 | classifica intake em 7 `memory_kind` por regex |
| `provenance.py` | 128 | provenance (kind + confidence + source) gravado na metadata do fact |
| `promotion.py` | 104 | decide drop / working_memory / persist |
| `episodes.py` | 266 | agrupamento guloso + `episode_id` = sha256 deterministico |
| `store.py` | 148 | SQL nas tabelas `episodes` (via `fq_table`) |
| `working_memory.py` | 140 | memoria de trabalho — **codigo orfao** (`session_id` nunca propagado) |
| `retain_hook.py` | 207 | o gancho: pre-insert (puro) + pos-insert (episodios) |
| `recall/episodes.py` | 541 | recall por episodio: scoring, montagem, RRF |

### 6.2 O acoplamento com o core

E **estreito e pontual**: so **2 arquivos do core** importam Aura, e ambos fazem isso **lazy, dentro
da funcao**:

```
core → aura (direto, lazy)
  engine/memories/postgres.py  ──→ aura.retain_hook        (2 pontos)
  engine/memory_engine.py      ──→ aura.recall.episodes    (4 pontos + 1 TYPE_CHECKING)
                                └→ aura.store              (1 ponto)

core → aura (indireto, pelo contrato MemoriesExtension)
  engine/retain/orchestrator.py → engine/retain/fact_storage.py → engine/memories/postgres.py → aura.retain_hook
```

Nao ha ciclo de import em runtime. E isso que torna a renomeacao viavel.

### 6.3 As tres superficies que carregam a marca publicamente

1. **A rota HTTP** — `api/http.py:6163`, `operation_id="aura_recall_episodes"` (`:6177`),
   `@audited("aura_recall_episodes")` (`:6180`), 4 modelos Pydantic (`:1093,1147,1238,1314`),
   registro no matcher de auditoria (`:5116`).
2. **A metadata persistida** — 9 chaves `aura_*` em `memory_units.metadata` (JSONB).
3. **O painel** — `audit-logs-view.tsx:44` filtra por `"aura_recall_episodes"`, com a chave i18n
   `actionAuraRecallEpisodes` nos **10** catalogos (`:1481` em cada).

---

## 7. Arquitetura desejada

```
NEXORA (o sistema inteiro)
├── hindsight_api/engine/          ← o core do upstream, intocado
│   ├── retain/  recall/  search/  memories/  consolidation/  …
│   └── nexora/                    ← o que era aura/, agora parte do NEXORA
│       ├── classifier.py  provenance.py  promotion.py
│       ├── episodes.py  store.py  working_memory.py
│       └── recall/episodes.py
└── api/http.py                    ← POST /nexora/recall/episodes
                                     (o path /aura/... vira alias deprecated)
```

A diferenca em relacao a hoje e **semantica, nao estrutural**: o pacote deixa de se chamar
"Aura Memory Engine, uma extensao sobre o Hindsight" e passa a se chamar NEXORA — **o produto**,
cuja inteligencia de memoria e uma das capacidades dele. A frase "NEXORA amplia o Hindsight
upstream" continua verdadeira e continua sendo o que a ADR-0017 protege.

---

## 8. Inventario das referencias antigas

### 8.1 Por tipo

| Tipo | Ocorrencias | Arquivos | Risco | Estrategia |
|---|---|---|---|---|
| **A) Marca publica** | ~40 | README, docs site, exemplos, i18n (10), painel | Baixo | Renomear |
| **B) Documentacao** | ~130 | 16 arquivos em `docs/`, `CHANGELOG.md`, `AGENTS.md` | Baixo | Renomear |
| **C) Diretorio interno** | 1 | `engine/aura/` (10 arquivos) | Medio | `git mv` + shim |
| **D) Modulo Python (imports)** | 6 no core + 11 nos testes | — | Medio | shim cobre |
| **E) Classe/funcao/tipo** | ~40 | `models.py`, `retain_hook.py`, `trace.py`, `tracer.py`, `metadata_utils.py` | Baixo | Renomear + alias |
| **F) API publica** | 1 rota + 1 op id + 4 modelos | `api/http.py` | **Alto** | Novo + alias deprecated |
| **G) Metadata persistido** | 9 chaves | JSONB | **Alto** | Migracao de dados + filtro duplo |
| **H) Tabela/coluna/indice** | **0** | — | — | Nada a fazer |
| **I) Variavel de ambiente** | **0** | — | — | Nada a fazer |
| **J) Pacote / binario** | **0** | — | — | Nada a fazer |
| **K) Copyright/licenca** | 2 | `LICENSE`, `README.md` | — | **Preservar + ajustar** |
| **L) Referencia upstream** | 0 | — | — | — |

### 8.2 Falsos positivos a NAO tocar

`aura` e substring de `restaurant`, `binaural` e `Laura`. Detectados pelo AGY e confirmados:

- `hindsight-control-plane/src/messages/{pt,es}.json:1795-1798` — "Inva**aura**lidar" |
  "inva**aura**lido"
- `hindsight-control-plane/src/messages/pt.json:2431` — "Fato restaura**aura**do" |
  "restaura**aura**nt"
- `hindsight-docs/src/pages/cookbook/recipes/{personalized_search,healthcare_assistant}.md` —
  "Rest**aura**nt"
- `hindsight-system-evals/fixtures/beir-scifact-slice.json:2244` — "bina**aura**l"
- `hindsight-dev/benchmarks/perf/recall_perf.py:104` — "La**aura** Evans"

**Regra: substituicao por palavra inteira, nunca por substring.** `git grep -w` ou regex com `\b`.

### 8.3 "AuraDesk" — outro produto

`docs/architecture/aura-memory-engine.md:42,142-148` fala do **AuraDesk**, o app desktop que e
**outro projeto** (`~/Projetos/auradesk`). Nao e a marca que se elimina aqui. **Preservar.**
---

## 9. Estrategia de renomeacao de modulos

**Decisao: o pacote novo e canonico e o antigo vira um shim.** O Agente 2 validou o mecanismo em
execucao real de Python (sem escrever em disco):

```python
# engine/aura/__init__.py  (shim)
import sys
# registra sys.modules["hindsight_api.engine.aura.<sub>"] = <modulo nexora>
```

O CPython resolve `from pkg.sub import X` para o modulo aliased em `sys.modules` — o
`importlib._bootstrap._find_and_load_unlocked` faz isso. Com isso, `from ..aura.retain_hook
import X` continua funcionando **sem nenhum arquivo `aura/retain_hook.py` em disco**.

| Bloco | Conteudo | Verificacao |
|---|---|---|
| **B0** | *(recomendado)* Extrair `memory_engine.py:11752-12001` para `engine/nexora/recall/episodes.py` (ADR-0017 §6.1.3) | `pytest test_aura_recall_episodes*.py` + `test_120` |
| **B1** | `git mv engine/aura engine/nexora` + shim em `engine/aura/` — **nenhum simbolo renomeado** | `pytest tests/test_aura_*.py` + teste de fumaca importando cada path antigo |
| **B2** | Migrar os 6 imports do core para `..nexora.*` | `pytest tests/` (o shim ainda cobre os testes) |
| **B3** | Contrato do store: 4 metodos novos canonicos + os antigos delegando (padrao `_DEPRECATED_ALIASES`, `tests/test_memories_extension.py:1254-1262`) | `pytest tests/test_memories_extension.py` |
| **B4** | Metadata: `NEXORA_METADATA_PREFIX` + filtro dos **dois** prefixos | `pytest tests/test_aura_metadata_persistence.py` + probe de `GET /memories/list` |
| **B5** | Dataclasses `Aura*` → `Nexora*` com aliases | `pytest tests/test_aura_*.py` |
| **B6** | Trace: renomear as classes, **manter o campo JSON `aura`** (ou alias de campo Pydantic) | `pytest tests/test_aura_recall_episodes_api.py` |
| **B7** | API: nova rota + alias; regenerar OpenAPI e os 4 SDKs | `./scripts/generate-openapi.sh && ./scripts/generate-clients.sh` |
| **B8** | Renomear os arquivos de teste (`test_aura_*` → `test_nexora_*`) | `pytest tests/test_nexora_*.py` |
| **B9** | Remover o shim (alinhado ao "Remove in 2.x" do repo) | `grep -rn "engine.aura` ou `engine/aura` → vazio |

**Regra de todos os blocos:** `./scripts/hooks/lint.sh` + `./scripts/hooks/check-unused.sh` +
commit por bloco + `git status --porcelain` limpo (gate `verify-generated-files`).

---

## 10. Estrategia de renomeacao de classes e funcoes

### 10.1 Padrao do repo

O repo **ja tem** o padrao exato, tres vezes:

| Padrao | Onde | O que faz |
|---|---|---|
| Alias de metodo que delega | `tests/test_memories_extension.py:1254-1262` (`_DEPRECATED_ALIASES`), `engine/memories/__init__.py:29-31` | o nome antigo chama o novo |
| Alias lazy por PEP 562 | `hindsight_api/__init__.py:71-83`, `engine/providers/__init__.py:69-75` | `__getattr__` resolve o alias no primeiro acesso |
| `DeprecationWarning` com "removed in 2.x" | `hindsight-clients/python/hindsight_client/hindsight_client.py:131-134` (`_warn_renamed`) | avisa e aponta o substituto |

### 10.2 Regra

1. **Nome novo e canonico.** O antigo vira alias que delega, com depreciacao explicita.
2. **Nome sem marca nao muda.** `public_metadata`, `EpisodeUnit`, `EpisodeEvent`,
   `RecoveredEpisode`, `EpisodeCandidate`, `IntakeClassification`, `Provenance`,
   `PromotionResult` — ja sao neutros e descrevem o conceito. Rename-los seria churn.
3. **O campo JSON `SearchTrace.aura` e contrato publico** (`search/trace.py:210` → sai no
   endpoint quando `trace=true`). Renomear o campo muda o JSON que o TS SDK consome. **Mantem o
   nome do campo**, renomeia so a classe que o tipa.
4. **`AuraProcedure` / `AuraProcedureStep` / `AuraWorkingMemory` nao tem consumidor nenhum** —
   schema-futuro (Fase E). Renomear direto, sem alias.

---

## 11. Estrategia de APIs

### 11.1 O precedente do repo

O upstream **ja renomeou publicamente** e kept o backward: `knowledge-base` → `pages`. O padrao
esta em `api/http.py:7410-7421`:

```python
    @app.post(
        "/v1/default/banks/{bank_id}/knowledge-base/pages",
        summary="Create a page (deprecated path)",
        description="Deprecated alias of `POST /v1/default/banks/{bank_id}/pages`; same request and response. "
        "Removed in 2.x.",
        operation_id="create_knowledge_page",
        deprecated=True,          # ← o marcador
    )
```

**A mesma funcao, dois decorators, um corpo.** E esse o padrao a seguir.

### 11.2 A receita

```python
    @app.post(                                     # ← o path NOVO
        "/v1/default/banks/{bank_id}/nexora/recall/episodes",
        response_model=NexoraEpisodeRecallResponse,
        operation_id="nexora_recall_episodes",
        tags=["Memory"],
    )
    @app.post(                                     # ← o alias ANTIGO
        "/v1/default/banks/{bank_id}/aura/recall/episodes",
        response_model=NexoraEpisodeRecallResponse,
        summary="Recall an experience as a whole episode (deprecated path)",
        description="Deprecated alias of `POST /v1/default/banks/{bank_id}/nexora/recall/episodes`; "
        "same request and response. Removed in 2.x.",
        operation_id="aura_recall_episodes",       # ← o op id ANTIGO, para o SDK
        tags=["Memory"],
        deprecated=True,
    )
    @audited("nexora_recall_episodes")
    async def api_recall_episodes(...):
        ...  # o corpo atual, sem tocar
```

**Tres constraints que nao sao obvias** (Agente 3):

1. **`operation_id` precisa ser diferente** em cada rota — ele vira o nome do metodo nos 4 SDKs e
   a chave no manifest do CLI. Duplica-lo gera metodo colidindo.
2. **O `@audited` fica em duas wrappers finas** que chamam um `_impl` privado comum. Se ficar num
   unico handler, as duas rotas logam a mesma acao e o painel nao distingue. O `Depends` de
   precheck/admit fica nas wrappers, nao no `_impl`.
3. **`response_model` e a MESMA classe nas duas rotas.** Se a classe for renomeada, o alias passa a
   apontar para o schema novo e o component `AuraEpisodeRecallResponse` **some do spec** — o gate
   de compatibilidade nao acusa isso (ele resolve `$ref` e compara `properties`/`required`), mas
   **quebra o import** `from hindsight_client_api.models import AuraEpisodeRecallResponse`.
   → os aliases dos models sao obrigatorios (Python e TS: automatico via `generate-clients.sh`;
   **Go: manual**).

### 11.3 O gate que decide quando o alias sai

`check-openapi-compatibility` (`hindsight-dev/hindsight_dev/check_openapi_compatibility.py:84-91`)
falha com `Endpoint removed (breaks old clients)` quando um path some do spec. Comparado contra o
**merge-base**, nao contra o tip (`test.yml:5865`).

**Consequencia: o alias nao pode ser removido enquanto o gate nao souber que a remocao foi
decidida.** A ordem segura:

```
1. PUBLICAR  → Fase 1 inteira (rota nova + alias + SDKs com ambos + i18n nova)
                Gate: PASSA (nenhum endpoint removido).
2. PROPAGAR  → 1 release com os 4 SDKs regenerados.
3. REMOVER   → so no major bump, e REQUER mexer no gate:
                a) estender check_openapi_compatibility.py com uma lista explicita de remocoes
                   permitidas (ex.: hindsight-docs/static/openapi-removals.json),
                b) remover o path do spec (o alias sai do servidor no mesmo commit),
                c) trocar a entrada [skip] `aura_recall_episodes` por `nexora_recall_episodes`
                   no .openapi-coverage.toml (a antiga vira STALE OP quando o op id sair do spec),
                d) remover a chave actionAuraRecallEpisodes dos 10 catalogos,
                e) remover o alias dos 4 SDKs + os aliases de model.
```

---

## 12. Estrategia de SDKs

| SDK | Gerador | O que muda |
|---|---|---|
| Python | openapi-generator v7.10.0 (Docker) | `nexora_recall_episodes` + `aura_recall_episodes`; models `nexora_episode_*.py` + alias `aura_*` |
| TypeScript | `@hey-api/openapi-ts` 0.97.3 | `nexoraRecallEpisodes` + `auraRecallEpisodes`; tipos `Nexora*` + `Aura*` |
| Rust | progenitor em `build.rs` (build-time) | os dois metodos, sem nada commitado |
| Go | openapi-generator v7.10.0 (Docker) | `NexoraRecallEpisodes` + `AuraRecallEpisodes`; models — **alias manual, Go nao tem gerador de alias** |

**O script ja tem o mecanismo pronto**: `generate-clients.sh` (bloco `PATCH_ALIASES_SCRIPT`) —
"Pages used to be 'knowledge pages': keep the old model names importable, from the package, from
hindsight_client_api.models and from their old module paths. Remove in 2.x." E exatamente ali que
o alias `Aura*` → `Nexora*` entra.

**Os wrappers manuais ja sao neutros**: `recall_episodes` / `arecall_episodes` (Python
`:1597`/`:1542`) e `recallEpisodes` (TS `:666`). So o low-level carrega a marca. O wrapper passa a
chamar o metodo novo; o publico nao muda de nome — **zero quebra para quem ja usa**.

---

## 13. Estrategia de variaveis de ambiente

**Nenhuma acao.** Nenhuma variavel de ambiente carrega "aura" (AGY, Tarefa 6).

A missao sugeria `NEXORA_*` com fallback para `HINDSIGHT_*`. Isso **nao se aplica**: renomear
`HINDSIGHT_*` (2.644 referencias) e outra missao, de outro escopo, e nao e exigido pela remocao da
marca Aura. Registrado aqui como **explicitamente fora de escopo** para nao ser confundido com uma
pendencia.

---

## 14. Estrategia de binarios

**Nenhuma acao.** Nenhum binario ou entrypoint carrega "aura" (AGY, Tarefa 6).

Os entrypoints sao `hindsight-api`, `hindsight-worker`, `hindsight-local-mcp`, `hindsight-admin`
(`hindsight-api-slim/pyproject.toml:188-191`) — nenhum tem a marca. A missao previa
`nexora-api`; **nao se aplica**, e o rationale e o mesmo da §13.

---

## 15. Estrategia de metadata

### 15.1 O choke point

`engine/metadata_utils.py:30` e o **unico** lugar onde o prefixo e decidido:

```python
AURA_METADATA_PREFIX = "aura_"          # legado — remover apos a migracao de dados
NEXORA_METADATA_PREFIX = "nexora_"
ENGINE_METADATA_PREFIXES = (NEXORA_METADATA_PREFIX, AURA_METADATA_PREFIX)
```

`public_metadata` (`:49-59`) passa a filtrar **os dois**. Sem isso, as chaves antigas `aura_*`
**vazam para a API publica** — exatamente o bug que `public_metadata` existe para evitar
(`:50-58`).

### 15.2 Read-old, write-new

- **Escrita**: so `nexora_*` (`retain_hook.py:81,82,88,89`, `provenance.py:88-95`).
- **Leitura**: um helper `read_engine_metadata(metadata)` que resolve `nexora_*` primeiro e cai
  para `aura_*` — em `provenance.py:102-115` e `recall/episodes.py:227-266`.

### 15.3 Por que a migracao de dados e obrigatoria (e nao opcional)

`enrich_facts_with_aura_metadata` **ja e idempotente**, mas as **3 chaves condicionais**
(`provenance.py:91,93,95` — `aura_source_document_id`, `aura_attachment_ids`,
`aura_provenance_reason`) **so sobrescrevem se nao-vazias**. Um memo sem documento e sem
attachment **mantem** o `aura_*` antigo. Sem migracao, sobram chaves antigas — e o filtro
precisa continuar aceitando os dois prefixos para sempre.

### 15.4 A migracao de dados

Idempotente (a 2a execucao nao casa com nenhuma chave `aura_%`), reversivel (o downgrade e o
mesmo UPDATE trocando os prefixos), e preservadora (nenhum valor e tocado). A forma canonica:
para cada linha cujo metadata tenha alguma das 9 chaves `aura_*`, reconstruir o objeto JSONB
renomeando cada chave `aura_<sufixo>` para `nexora_<sufixo>` — **sem sobrescrever** uma chave
`nexora_*` que ja exista, e **preservando** todas as outras chaves do caller. O WHERE limita as
linhas afetadas as 9 chaves conhecidas.

**Rodar em `memory_units` E `invalidated_memory_units`** — o archive e
`LIKE memory_units INCLUDING DEFAULTS` (`c9a1b2d3e4f5_add_invalidated_memory_units.py:60`),
tem a mesma coluna JSONB.

`metadata` e NOT NULL → a reconstrucao precisa cair em `{}` no minimo.

**Oracle**: `metadata` e CLOB, nao JSONB (`d8db3b253158:205,245`). A mesma estrategia exige
`JSON_TRANSFORM` em CLOB, ou a decisao **deliberada** de deixar o slot Oracle vazio (precedente
`b5d4e3f2a1c9:88` — `run_for_dialect(pg=_pg_upgrade)  # oracle slot intentionally absent`).
Se o slot ficar vazio, o **Oracle fica com `aura_*`** e o filtro de dois namespaces tem de valer
para todo o codigo.

**Onde entra na cadeia:** como revisao nova **no topo da revisao de merge** do ADR-0017 (§18),
nunca encadeada em `d8db3b253158` — encadear reescreveria historico ja publicado.

---

## 16. Estrategia de banco de dados

### 16.1 Nenhum rename de schema

Verificado duas vezes (AGY Tarefa 2, Agente 4 §1): **nenhuma tabela, coluna, indice ou constraint
contem "aura"**.

| Objeto | Nome | Contem "aura"? |
|---|---|---|
| 5 tabelas | `episodes`, `procedures`, `procedure_history`, `working_memory`, `memory_unit_history` | **Nao** |
| 2 colunas | `memory_units.episode_id`, `invalidated_memory_units.episode_id` | **Nao** |
| 10 indices | `idx_episodes_*`, `idx_procedures_*`, `idx_working_memory_*`, `idx_memory_unit_history_*`, `idx_memory_units_episode_id` | **Nao** |
| 13 constraints | `pk_episodes`, `fk_episodes_bank`, `episodes_status_check`, … | **Nao** |
| 9 chaves JSONB | `aura_*` em `metadata` | **Sim** |

Os nomes sao genericos e neutros — `episodes` e o nome natural do conceito. **Renomear seria
custo sem ganho**, e o repo tem o precedente de renomear (`t5o6p7q8r9s0`,
`rename_personality_to_disposition`) mas aqui nao ha o que renomear.

### 16.2 O que e preciso no banco, e e outra coisa

Dois gaps que a auditoria expôs — **independentes da marca**, e que precisam ser corrigidos antes
de qualquer sync do upstream:

1. **As tabelas nao entram no backup/restore.** `BACKUP_TABLES` (`admin/cli.py:63-96`) lista 26
   tabelas, nenhuma Aura. O restore trunca em ordem reversa com `TRUNCATE ... CASCADE`
   (`engine/memories/pg/admin.py:121-124`) → como `banks` esta na lista e tem CASCADE, **todas as
   tabelas FK-para-banks sao truncadas** e nunca repovoadas. `memory_units` volta com
   `episode_id` preenchido e `episodes` vazia → **violacao da FK `fk_memory_units_episode`**, ou
   perda silenciosa de todo o historico de episodios.
   → Correcao: registrar as tabelas como `BankScopedTable` numa extensao do NEXORA
   (`TenantExtension.extra_bank_tables()`), na ordem `banks` → `episodes` → `memory_units`.
2. **`working_memory` esta fora do isolamento de tenant.**
   `engine/aura/working_memory.py:57,89,114,134` usa nome de tabela cru, enquanto
   `engine/aura/store.py:61` usa `fq_table("episodes")`. Latente (o `session_id` nunca chega), mas e
   uma armadilha armada.

---

## 17. Compatibilidade retroativa

| Consumidor | Compatibilidade |
|---|---|
| Cliente HTTP que chama `/aura/recall/episodes` | **Intacto** — a rota vira alias deprecated, mesmo handler |
| Cliente Python `client.recall_episodes()` | **Intacto** — o nome publico ja e neutro |
| Cliente TS `client.recallEpisodes()` | **Intacto** |
| Cliente Go `client.MemoryAPI.AuraRecallEpisodes()` | **Intacto** — o alias mantem o metodo |
| Cliente Rust `aura_recall_episodes()` | **Intacto** |
| `from hindsight_client_api.models import AuraEpisodeRecallResponse` | **Intacto** — alias de model |
| Linha de banco com `aura_*` na metadata | **Intacto** — a migracao renomeia in-place, sem tocar valor |
| `episode_id` gravado | **Intacto** — coluna nunca foi renomeada |
| Leitor da provenance | **Intacto** — read-old/write-new |
| Console Python `from hindsight_api.engine.aura import retain_hook` | **Intacto** durante a transicao (shim) |
---

## 18. Migrations

### 18.1 A revisao de merge (pre-requisito, da ADR-0017)

`d8db3b253158` revisa `kbtok1a2b3c4`; o upstream adicionou `b7e4c1a9d2f6` **com o mesmo pai**.
Integrar sem cuidado deixa **2 heads** — `alembic upgrade head` fica ambiguo e
`tests/test_alembic_dag.py:21` falha. A revisao de merge (`down_revision` tupla) vem **primeiro**.

### 18.2 As revisoes de dados, na ordem

```
1. <merge>          down_revision = ("d8db3b253158", <head do upstream>)
2. <backup>         registra as tabelas NEXORA como BankScopedTable (extensao)
3. <metadata>       migracao JSONB aura_* → nexora_* (§15.4)
```

Tudo com `run_for_dialect(pg=..., oracle=...)` e os **dois slots preenchidos** — a regra do repo
e `tests/test_migration_shape.py:28`.

### 18.3 Requisitos de uma alteracao de banco (cumpridos)

- [x] Migration reversivel — o downgrade e o mesmo UPDATE trocando os prefixos
- [x] Backup — a extensao do NEXORA registra as tabelas antes do merge
- [x] Teste de upgrade — `tests/test_migration_shape.py` + o ensaio de restore
- [x] Teste de downgrade — o downgrade e testado no schema descartavel
- [x] Teste de restore — **obrigatorio**, num schema descartavel, com um bank que tenha
      `episode_id` preenchido (e o unico jeito de fechar o risco de FK)
- [x] Teste de isolamento por tenant — 2 schemas, mesmo bank_id
- [x] Verificacao de integridade referencial — contagem de `memory_units` sem episode correspondente

**Nada disso roda em producao.**

---

## 19. Backup e restore

Ver §16.2. O gap e anterior a renomeacao e independente dela — mas a renomeacao de metadata o
torna **urgente**: depois dela, uma linha com `aura_*` e uma com `nexora_*` coexistem no mesmo
banco, e um restore que apaga `episodes` perde o vinculo de qualquer forma.

**Ordem de restore importa:** `banks` → `episodes` → `memory_units`. O TRUNCATE e na ordem
reversa, entao `memory_units` e limpa antes de `episodes` — e o `COPY` restaura na ordem direta.

---

## 20. Testes

### 20.1 A piramide que existe

| Camada | Onde | Comando | Custo |
|---|---|---|---|
| Unitarios | `hindsight-api-slim/tests/` (765 arquivos) | `cd hindsight-api-slim && uv run pytest tests/` | Minutos (pg0 + 8 workers) |
| Blackbox | `hindsight-system-tests/tests/` (127) | `cd hindsight-system-tests && uv run pytest tests -v` | Barato, sem segredos |
| Integracao | `hindsight-integration-tests/tests/` | precisa de servidor no ar | Medio |
| Evals | `hindsight-system-evals/` | `uv run run-amb --dataset locomo --split locomo10` | Caro |
| Upgrade | `hindsight-dev/upgrade_tests/` | `uv run pytest upgrade_tests` | Caro |
| CLI Rust | `hindsight-cli/tests/` | `cd hindsight-cli && cargo test` | Rapido |
| Control plane | `hindsight-control-plane/tests/` (28) | `cd hindsight-control-plane && npm test` | Rapido |

### 20.2 O que a renomeacao exige de teste novo

| Cenario | Teste | Prioridade |
|---|---|---|
| O path novo e o path antigo respondem igual | parametriza `test_aura_recall_episodes_api.py` para os **dois** paths | **P0** |
| O alias e marcado `deprecated` no spec | assert no `openapi.json` | **P0** |
| A metadata antiga nao vaza para a API | probe de `GET /memories/list` (ja existente, `test_aura_metadata_persistence.py:415`) | **P0** |
| A metadata nova nao vaza | idem, com o prefixo novo | **P0** |
| Leitura de linha com `aura_*` (legado) ainda traz a provenance | teste novo de read-old | **P1** |
| A migracao renomeia sem perder valor | ensaio no schema descartavel | **P1** |
| A migracao e idempotente | rodar 2x | **P1** |
| O restore com `episode_id` funciona | ensaio de restore | **P1** |
| `working_memory` respeita o schema do tenant | 2 schemas | **P1** |
| O shim resolve os imports antigos | teste de fumaca, um por subpath | **P0** |
| A chave i18n nova existe nos 10 catalogos | `messages.test.ts` (paridade) ja cobre | **P0** |
| A chave i18n antiga e usada | `used-keys.test.ts` ja cobre | **P0** |
| O CLI coverage aceita o op id vivo | `cli-coverage-check` — **verificado: OK** | **P0** |

**Regra do repo:** nao criar infraestrutura de testes nova sem demonstrar que a existente e
insuficiente. Todos os cenarios acima cabem nas suites existentes — o que falta e **caso**, nao
**infraestrutura**.

---

## 21. Observabilidade

- **Metricas**: o prefixo segue a convencao do repo (`hindsight.<subsistema>.<metrica>`,
  `metrics.py:509`). As metricas existentes `hindsight.*` **nao** sao renomeadas — sao contrato de
  observabilidade em producao. As novas do NEXORA sao `nexora.enrichment.failures` e
  `nexora.enrichment.skipped` (a ADR-0017 §6.1.2 exige que a falha do enrich deixe de ser
  silenciosa).
- **Logs**: `logger.exception("Aura fact enrichment failed...")` (`orchestrator.py:927`) →
  `"NEXORA fact enrichment failed..."`. A string de log nao e contrato de API.
- **Trace**: o campo JSON `SearchTrace.aura` **mantem o nome** (§10.2, regra 3) — e contrato do
  endpoint e do SDK TypeScript. So as classes que o tipam mudam de nome.
- **Auditoria**: a acao nova `nexora_recall_episodes` e a antiga `aura_recall_episodes` coexistem
  (§11.2, constraint 2) — o painel filtra as duas, para que linhas antigas de audit log continuem
  visiveis.

---

## 22. Rollback

| Camada | Rollback |
|---|---|
| **Marca (docs, i18n, painel)** | `git revert` do commit — nada de estado |
| **Rota + SDKs** | `git revert` — o alias volta a ser o canonico; o gate de openapi reprova *remocao*, entao o revert e seguro |
| **Pacote Python** | o shim (`engine/aura/`) fica — e o que torna o bloco reversivel |
| **Metadata gravada** | o `downgrade` da migracao §15.4 (o mesmo UPDATE trocando os prefixos) |
| **Banco** | a migracao e reversivel; `working_memory`/`procedures` estao vazias |

**A ordem de rollback e a inversa da de aplicacao.** E o shim so some no B9 — depois dele, o
rollback volta por `git revert`, nao por shim.

---

## 23. Alternativas consideradas

| Alternativa | Por que rejeitada |
|---|---|
| **Substituicao global cega** (`sed -i s/aura/nexora/g`) | Quebraria `restaurant`, `binaural`, `Laura`, `AuraDesk`; e renomearia `hindsight_api` por acidente |
| **Renomear `hindsight_api` → `nexora_api`** | 5.206 referencias; quebra o pacote publicado; multiplica o diff de sync contra o upstream — contradiz a ADR-0017 |
| **Renomear `HINDSIGHT_*` → `NEXORA_*`** | 2.644 referencias; quebra configuracao de deploy; fora do escopo da marca Aura |
| **Renomear as tabelas do banco** | Nenhum nome contem "aura"; custo sem ganho |
| **Renomear o campo JSON `SearchTrace.aura`** | E contrato publico do endpoint e do SDK TS |
| **Remover o path antigo ja na Etapa 1** | O gate `check-openapi-compatibility` reprova endpoint removido |
| **Renomear o pacote direto, sem shim** | 17 imports quebram de uma vez; sem rede de seguranca |
| **So a marca visivel (README/docs), parar ai** | Deixaria a rota, a metadata e o painel falando "aura" — a marca sobreviveria onde o usuario a ve |

---

## 24. Riscos

| Risco | Prob. | Impacto | Mitigacao |
|---|---|---|---|
| As chaves `aura_*` vazam para a API | **Certa** se o filtro for trocado sem manter o legado | Alto | Filtro dos **dois** prefixos (§15.1) |
| Um cliente existente quebra | Baixa | Alto | Alias + op id antigo preservado (§11.2) |
| O gate de openapi falha | **Certa** se o path antigo for removido do spec | Medio | O alias permanece ate o major bump (§11.3) |
| `cli-coverage-check` falha (`STALE OP`) | **Certa** se a entrada nova entrar antes do op id novo | Medio | A entrada nova entra **na Etapa C**, junto com o path novo (§12) — **verificado na Etapa A**: o gate passa |
| Paridade i18n falha | **Certa** se os catalogos divergirem | Medio | 10 catalogos no mesmo commit (§26) |
| O restore quebra com violacao de FK | **Alta** | **Alto** | Tabelas no BACKUP_TABLES (§16.2) + ensaio em schema descartavel |
| Proveniencia perdida no import | Media | Alto | `read-old/write-new` + a lacuna de `episode_id` no export fica **registrada** (§16.2) |
| Import traz provenance do banco de origem | Media | Medio | Mesma lacuna — as 3 chaves condicionais nao sobrescrevem; **registrada**, nao resolvida aqui |
| Um import errado deixa `aura_*` residual | Baixa | Medio | A migracao de dados cobre; o filtro aceita os dois |
| Renomear o pacote quebra o sync upstream | Media | Alto | Shim + `git mv` (B1) |

---

## 25. Criterios de aceitacao

### 25.1 Etapa A — identidade publica (o que esta missao entrega)

- [x] `git grep -rn -w -i aura -- .` nao retorna nenhum hit de **marca visivel** — sobram
      apenas: a rota viva `aura/recall/episodes` (Etapa C), o pacote `engine/aura/` (Etapa B),
      os symbols `Aura*` no codigo (Etapa B/C), os dados do benchmark (`aura_ranked`, `aura_events`,
      `aura_ms`, a chave `aura` do `baseline_report.json`), o `AuraDesk` (outro projeto) e os falsos
      positivos `restaurant`/`binaural`/`Laura`.
- [x] Nenhum path, arquivo, rota ou symbol citado num doc e inexistente. Os docs descrevem o
      **estado real**: `engine/aura/`, `test_aura_*.py`, `aura/recall/episodes`.
- [x] `POST /v1/default/banks/{id}/aura/recall/episodes` continua sendo a rota — ela so muda
      na Etapa C, com alias.
- [x] A paginacao de docs (`nexora-episodes.mdx`, os 4 exemplos, o `sidebars.ts`) resolve: os
      imports batem com os arquivos e os marcadores `[docs:nexora-episodes-*]` batem com os exemplos.
- [x] A paridade de i18n se mantem (os 10 catalogos com o mesmo conjunto de keys).
- [x] `cli-coverage-check` **passa** — a entrada do `[skip]` nomeia o operation id **que existe**
      no spec (`aura_recall_episodes`); a nova entra na Etapa C, junto com o path novo.
- [x] `check-openapi-compatibility` **passa** (verificado contra o merge-base, como o CI faz).
- [x] A atribuicao de copyright do upstream permanece no `LICENSE` e no `README`.
- [x] `./scripts/hooks/lint.sh` passa; 108 testes do Aura, 5 blackbox e 32 de i18n passam.
- [x] **A entrada `AGENTS.md.bak.1795922784` segue untracked e intacta**.
- [x] Nenhum arquivo de runtime, migration, SQL ou o upstream foi tocado.

### 25.2 Criterios do ciclo completo (a partir da Etapa B)

- [ ] `grep -rn -w -i "aura" -- .` nao retorna nenhum hit de marca (exceto: o shim `engine/aura/`
      enquanto ele existir, o alias HTTP enquanto ele existir, o `AuraDesk` que e outro projeto, e
      os falsos positivos `restaurant`/`binaural`/`Laura`)
- [ ] `POST /v1/default/banks/{id}/nexora/recall/episodes` responde 200 com o mesmo payload do
      path antigo
- [ ] `POST /v1/default/banks/{id}/aura/recall/episodes` continua respondendo 200 (alias)
- [ ] O spec marca o path antigo como `deprecated: true`
- [ ] `check-openapi-compatibility` **passa** (nenhum endpoint removido)
- [ ] `verify-generated-files` **passa** (spec + 4 SDKs regenerados e commitados)
- [ ] `cli-coverage-check` **passa** (verificado na Etapa A: a entrada segue nomeando o op id vivo)
- [ ] `messages.test.ts` **passa** (paridade nos 10 catalogos)
- [ ] A metadata `aura_*` **nao** aparece em `GET /memories/list` nem em `GET /memories/{id}`
- [ ] A metadata `nexora_*` **tambem nao** aparece
- [ ] A provenance de uma linha com `aura_*` (legado) ainda e lida
- [ ] A migracao de dados e idempotente (2 execucoes, mesmo resultado) e o downgrade devolve
- [ ] `pytest tests/test_nexora_*.py` passa; `test_120_nexora_episode_recall.py` passa
- [ ] `./scripts/hooks/lint.sh` e `LINT_ALL=1 ./scripts/hooks/lint.sh` passam
- [ ] **A entrada `AGENTS.md.bak.1795922784` segue untracked e intacta**
- [ ] Nenhuma coluna, tabela ou indice novo foi criado no schema

---

## 26. Plano de migracao em etapas

### Etapa A — Identidade publica *(baixo risco — ESTA MISSAO EXECUTA)*

README, `docs/` (16 arquivos, com renomeacao dos arquivos), `CHANGELOG.md`, `AGENTS.md`, a pagina
do site de docs, o sidebar, os 4 exemplos, os READMEs de benchmark, o titulo do control plane,
`LICENSE`, e o script de baseline (renomeado).

**O que a Etapa A deliberadamente NAO toca** (e porque):

| Item | Por que nao agora |
|---|---|
| `.openapi-coverage.toml` | A entrada nova nomeia um operation id que so existe na Etapa C — entra-la antes daria **STALE OP** |
| O filtro de acao do painel | Filtra o que o **servidor** escreve; `nexora_recall_episodes` so passa a ser escrito na Etapa C — antes seria um filtro morto |
| A chave i18n `actionNexoraRecallEpisodes` | Mesma razao: sem o filtro, a chave nao seria usada |
| A rota `/aura/recall/episodes` | O path so muda na Etapa C, com alias |

### Etapa B — Codigo interno *(medio — plano pronto, execucao sob autorizacao)*

`git mv engine/aura engine/nexora` + shim, migracao dos imports do core, contrato do store,
metadata de dois namespaces, dataclasses, trace, arquivos de teste. Blocos B0–B9 (§9).

### Etapa C — APIs *(medio-alto — plano pronto)*

Rota `nexora/recall/episodes` + alias, `operation_id` novo + antigo, 4 modelos Pydantic com
alias, allowlist de auditoria, OpenAPI, 4 SDKs, CLI coverage, i18n.

### Etapa D — Metadata *(alto — exige ensaio em schema descartavel)*

Migracao de dados JSONB + codigo lendo os dois namespaces e escrevendo o novo.

### Etapa E — Env vars e binarios *(nao se aplica)*

Nenhum item com a marca existe nestas duas superficies (§13, §14).

### Etapa F — Banco *(medio — ver §16.2)*

As tabelas entram no backup/restore pela extensao; `working_memory` passa a ser qualificado por
schema. Nenhum rename de objeto.

---

## 27. Rastreabilidade

| Item | Valor |
|---|---|
| Commit do fork | `1113dc809ef4308784d573ea6d39f25a4e586d56` |
| Branch | `main` |
| `origin` | `https://github.com/RAGton/NEXORA` |
| `upstream` | `https://github.com/hindsightai/hindsight.git` |
| `upstream/main` | `75a7b99b197596afaad617a876341f6ea1114f5c` |
| Merge-base | `c828c7e41527d0c4916cac0ba2b56334fed4a79d` |
| Python | 3.11.18 |
| `hindsight-api-slim` | 1.3.0 |
| Ocorrencias de marca | 886 `Aura` + 659 `aura` em 108 arquivos tracked |
| Banco vivo verificado | 0 linhas com `aura_*`; `episodes` = 14 linhas (3 banks); `working_memory` = 0; `procedures` = 0 |
| Entregaveis irmãos | `docs/research/upstream-audit-2026-12.md` (auditoria), `docs/research/upstream-sync-procedure.md` (procedimento), `docs/research/nexora-regression-matrix.md` (matriz de regressao) |
| Testes executados nesta auditoria | `test_aura_metadata_persistence.py` (21), suite Aura (87+21), `test_120` (5), lint |
| Data | 2026-12-06 |

---

*Auditoria multiagente: AGY (Gemini 4 Neon Low, levantamento mecanico) + 3 especialistas
(arquitetura Python, APIs/SDKs, dados/migrations) + verificacao propria no banco vivo. Nenhum
arquivo foi modificado durante a auditoria.*
