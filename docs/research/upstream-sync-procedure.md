# Procedimento de Sincronizacao com o Upstream

Procedimento repetivel para incorporar atualizacoes do Hindsight oficial
(`hindsightai/hindsight`) no fork `RAGton/NEXORA` sem perder o NEXORA Memory Engine.

Derivado da auditoria de 2026-12-06 (ADR-0017). Cada passo lista o comando exato e o que
verificar. Nenhum passo e opcional: se um falhar, para.

---

## 0. Pre-requisitos

```bash
cd /home/ragton/Projetos/hindsight-nexoradesk
git fetch upstream --prune
git fetch origin --prune
```

Remotes esperados:

| Remote | URL | Papel |
|---|---|---|
| `origin` | `https://github.com/RAGton/NEXORA` | nosso fork |
| `upstream` | `https://github.com/hindsightai/hindsight.git` | oficial |

**Nao** defina `upstream` com push: o upstream e somente leitura.

---

## 1. Identificar a versao upstream

```bash
git rev-parse upstream/main
git rev-list --left-right --count main...upstream/main
git log --oneline upstream/main -1
```

Saida esperada: `<sha> <n> <m>` — `n` = commits que temos e o upstream nao, `m` = o inverso.

Registrar o sha no relatorio do sync (secao 10).

---

## 2. Identificar os commits relevantes

O churn do upstream esta concentrado. Classificar antes de integrar:

```bash
# Area de alto risco — conflita com o que o fork patchou
git log --oneline main..upstream/main -- \
  hindsight-api-slim/hindsight_api/engine/memories/ \
  hindsight-api-slim/hindsight_api/engine/retain/ \
  hindsight-api-slim/hindsight_api/engine/memory_engine.py \
  hindsight-api-slim/hindsight_api/api/http.py

# Area de baixo risco — o fork nao toca
git log --oneline main..upstream/main -- \
  hindsight-api-slim/hindsight_api/engine/metadata_utils.py \
  hindsight-api-slim/hindsight_api/engine/db/ \
  hindsight-api-slim/hindsight_api/engine/schema.py \
  hindsight-api-slim/hindsight_api/engine/search/
```

**Leitura obrigatoria** dos commits de alto risco. Para cada, responder:

1. Toca um contrato da matriz (`docs/research/upstream-audit-2026-12.md`, secao 2)?
2. Muda assinatura de metodo, formato de metadata, ou SQL posicional?
3. Mexe em tabela que o NEXORA usa (`memory_units`, `episodes`)?

---

## 3. Analise de contratos: classificar compatibilidade

Para cada commit de alto risco, classificar:

| Classe | Criterio | Acao |
|---|---|---|
| **Compativel** | Nao toca contrato da matriz | Merge direto |
| **Compativel com adaptacao** | Toca contrato, mas a mudanca e local | Merge + adaptation local |
| **Incompativel** | Muda a semantica de um contrato que o NEXORA consome | Merge + decisao registrada na ADR |

Contratos a vigiar (matriz completa no relatorio de auditoria):

- Serializacao de metadata no INSERT — `memories/pg/writes.py:91`
- Assinatura de `MemoriesExtension` — `memories/base.py:1197`
- Ordem do enrich antes do insert — `retain/orchestrator.py:919-928`
- Ordem posicional dos arms no RRF — `search/fusion.py:76`
- `backend_type` — `engine/db/base.py:47`
- 16 params posicionais do insert — `engine/db/ops.py:403`
- `fq_table` / `STORE_TABLES` — `engine/schema.py:16-61`
- `compute_recency_decay` — `engine/search/reranking.py:63`

---

## 4. Analise de conflitos com as extensoes NEXORA

**Dry-run, sem tocar a worktree:**

```bash
git merge-tree --write-tree --name-only main upstream/main
```

Exit code 0 = sem conflito; 1 = ha conflito. A saida lista os arquivos automaticamente
merged e o(s) com conflito real.

Conflito esperado historicamente: `uv.lock` (regenerar, nunca resolver a mao).

Para cada arquivo do resultado, comparar o que o upstream mudou contra o que o fork mudou:

```bash
git diff <merge-base> main -- <arquivo>
git diff <merge-base> upstream/main -- <arquivo>
```

**Atencao especifica:**

- `memories/base.py` — os 4 metodos NEXORA do contrato do store (1626, 1642, 2129, 2141)
  ficam lado a lado com as 3 alteracoes upstream no mesmo arquivo
- `memories/pg/retain.py` — `public_metadata` na comparacao do relabel vs upstream escrevendo
  `SET metadata = $4`
- `memory_engine.py` — ~235 linhas do motor NEXORA dentro do arquivo mais volatil do repo
- `retain/orchestrator.py` — a ordem do enrich (antes/depois do insert) e a posicao que o
  upstream `d8d03e044` mexeu

---

## 5. Atualizacao controlada

**Nunca merge direto na `main`.**

```bash
git switch -c sync/upstream-<data>
git merge --no-commit upstream/main
```

Resolver:

1. `uv.lock` — `git checkout --theirs uv.lock && uv lock` (regenera a partir do pyproject
   resolvido)
2. `hindsight-api-slim/pyproject.toml` — a versao sobe para a do upstream; os floors de
   dependencia sao do upstream
3. Codigo — resolver a mao, respeitando as regras de `docs/adr/ADR-0017-*.md`

Se o grafo de migrations ficar com 2 heads, criar a **revisao de merge**:

```python
# hindsight-api-slim/hindsight_api/alembic/versions/<novo>_merge_nexora_and_upstream_heads.py
revision = "<novo>"
down_revision = ("d8db3b253158", "d4f8b2e6a1c9")
```

Precedentes no repo: `8c6fa6f7230b`, `c1d2e3f4a5b6`, `e1f2a3b4c5d6`, `e5b1c7d3a902`,
`h3i4j5k6l7m8`, `m3rg3h3ad5f6` (4 com `down_revision` tupla). A revisao precisa ter o
dispatcher `run_for_dialect` com slots `pg`/`oracle` (`tests/test_migration_shape.py`).

**Nao** alterar o `down_revision` da migration do NEXORA (`d8db3b253158`) — reescreve historico
publicado e empurra o proximo upstream para 2 heads de novo.

---

## 6. Regenerar os artefatos gerados

Qualquer mudanca em `api/http.py` regenera o spec e os SDKs:

```bash
./scripts/generate-openapi.sh
./scripts/generate-clients.sh
```

Afeta: `hindsight-docs/static/openapi.json`, `skills/hindsight-docs/references/openapi.json`,
e os 4 SDKs (Python, TypeScript, Rust, Go). **Nunca editar a mao.**

---

## 7. Testes de regressao

```bash
# Lint completo
./scripts/hooks/lint.sh
LINT_ALL=1 ./scripts/hooks/lint.sh

# Suíte NEXORA + contract tests
cd hindsight-api-slim && uv run pytest \
  tests/test_nexora_metadata_persistence.py \
  tests/test_nexora_retain.py tests/test_nexora_episodes.py \
  tests/test_nexora_provenance.py tests/test_nexora_working_memory.py \
  tests/test_nexora_recall_episodes.py tests/test_nexora_recall_episodes_api.py \
  tests/test_memories_extension.py tests/test_alembic_dag.py \
  tests/test_migration_shape.py tests/test_store_table_boundary.py -q

# Blackbox
cd ../hindsight-system-tests && uv run pytest tests/test_120_nexora_episode_recall.py -v
```

Matriz de cenarios criticos: `docs/research/nexora-regression-matrix.md`.

---

## 8. Validacao de migrations

```bash
cd hindsight-api-slim
uv run hindsight-admin run-db-migration
```

Para cada schema de tenant:

```bash
uv run hindsight-admin run-db-migration --schema tenant_<x>
```

Conferir: **1 head**, tabelas NEXORA criadas em cada schema, `memory_units.episode_id` presente nas
DUAS tabelas (`memory_units` e `invalidated_memory_units`).

---

## 9. Plano de rollback

O merge vive numa branch dedicada. Rollback = apagar a branch:

```bash
git branch -D sync/upstream-<data>
git switch main
```

Rollback de **dados** = o restore. Por isso a extensao de backup/restore do NEXORA
(ADR-0017 §6.5) deve entrar **antes** de qualquer merge que mude o schema.

---

## 10. Registrar a versao compativel

Ao fechar o sync, registrar:

- sha do upstream absorvido
- sha do merge do fork
- data
- lista de commits upstream classificados como incompativeis e como foram adaptados
- numero de testes rodados e resultado
- **tag anotada** (SemVer + conventional commits, padrao do projeto)

Onde registrar: este arquivo, secao "Historico de syncs" (abaixo).

---

## Historico de syncs

| Data | Upstream absorvido | Merge do fork | Adaptacoes | Testes |
|---|---|---|---|---|
| — | — | — | — | — |

*(primeiro sync ainda nao executado — o procedimento acima e a especificacao)*
