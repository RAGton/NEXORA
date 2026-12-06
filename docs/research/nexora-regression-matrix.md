# Matriz de Regressao — Hindsight Core + NEXORA Memory Engine

Cenarios criticos que a integracao com o upstream pode quebrar, com o teste que existe hoje e o
que falta. Derivado da auditoria de 2026-12-06.

Estados: **OK** (existe e cobre) · **PARCIAL** (existe, mas nao cobre o cenario) ·
**AUSENTE** (nao existe).

---

## 1. Cenarios criticos

| # | Cenario | Teste existente | Estado | Lacuna |
|---|---|---|---|---|
| 1 | Criar memoria (retain) | `test_120_nexora_episode_recall.py:71` | OK | — |
| 2 | Persistir memoria com metadata do caller | `test_nexora_metadata_persistence.py:231` | OK | — |
| 3 | Recuperar memoria pelo Recall classico | `test_120_nexora_episode_recall.py:112` | OK | 1 cenario, 1 banco |
| 4 | Classificar intake (7 memory_kind) | `test_nexora_retain.py:48` | PARCIAL | Nao toca o hook nem o banco |
| 5 | Criar episodio | `test_nexora_episodes.py:49` | OK | — |
| 6 | Recuperar episodio (endpoint) | `test_nexora_recall_episodes_api.py:111` | OK | — |
| 7 | Recuperar episodio (blackbox) | `test_120_nexora_episode_recall.py:71` | OK | — |
| 8 | Preservar provenance | `test_nexora_provenance.py:38` | PARCIAL | Nao testa enrich_provenance dentro do hook real |
| 9 | Preservar confidence | `test_nexora_provenance.py:46` | PARCIAL | Round-trip por backup ausente |
| 10 | Provenance lida de volta pelo endpoint | `test_nexora_metadata_persistence.py:288` | OK | — |
| 11 | Chave nexora_* NAO vaza para o caller | `test_nexora_metadata_persistence.py:415,439` | PARCIAL | Cobre list + recall; nao cobre GET /memories/{id} nem PATCH (verificado por probe: hoje limpos) |
| 12 | Promover working memory | `test_nexora_working_memory.py:38` | PARCIAL | Testa save_working_memory direto; o caminho de producao nao existe (session_id nunca propagado) |
| 13 | Isolar dados entre banks | `test_nexora_recall_episodes.py:447,496` | OK | — |
| 14 | **Isolar dados entre tenants (schema)** | — | **AUSENTE** | Zero. Modelo a copiar: `tests/test_schema_isolation.py` |
| 15 | Aplicar migration (grafo com 1 head) | `test_alembic_dag.py:21` | OK | **Vai falhar** se o merge nao criar a revisao de merge |
| 16 | Forma da migration (pg/oracle) | `test_migration_shape.py:28` | OK | — |
| 17 | **Re-send preserva o metadata do engine** | — | **AUSENTE** | **Verificado empiricamente: hoje um re-send apaga TODAS as chaves nexora_* (3 de 3 unidades)** |
| 18 | **Backup/restore inclui o NEXORA** | `test_admin_backup_restore.py` | **AUSENTE** | BACKUP_TABLES (admin/cli.py:63-96) nao lista tabela NEXORA → restore deixa orfas |
| 19 | Invalidar memoria preserva episode_id | — | AUSENTE | O dado sobrevive (coluna dinamica) mas nao ha teste |
| 20 | Restaurar memoria preserva episode_id | — | AUSENTE | Idem |
| 21 | Store sem suporte NEXORA escreve as mesmas linhas | `test_nexora_metadata_persistence.py:361` | PARCIAL | Mock, nao backend real |
| 22 | Contrato do store continua satisfazivel | `test_memories_extension.py` (65 testes) | **PARCIAL** | **Nao menciona nexora nem episode** — os 4 metodos do contrato NEXORA nao tem cobertura |
| 23 | Funcionalidade tradicional com NEXORA ligado | `test_120` (5 testes) | PARCIAL | 1 story so |
| 24 | Falha do enrich nao deixa escrita pela metade | `test_nexora_metadata_persistence.py:338` | PARCIAL | Cobre o efeito colateral, nao a observabilidade |
| 25 | Procedures / memory_unit_history | — | AUSENTE | Schema sem uso (Fase E) |
| 26 | Upgrade atraves do merge | `upgrade_tests` | AUSENTE | So ("v0.3.0", "HEAD") |
| 27 | Evals de qualidade com NEXORA | — | AUSENTE | Nenhum dataset |

---

## 2. Escenario 17 em detalhe (o bug verificado)

Probe temporario executado em 2026-12-06 (removido depois):

```
=== APOS 1o RETAIN ===
  {'nexora_memory_kind': 'experience', 'nexora_provenance_kind': 'observed', ...}
  {'nexora_memory_kind': 'decision',   'nexora_provenance_kind': 'observed', ...}
  {'nexora_memory_kind': 'experience', 'nexora_provenance_kind': 'observed', ...}
re-send status: 200

=== APOS RE-SEND (mesmo documento) ===
  {'source': 'crm'}
  {'source': 'crm'}
  {'source': 'crm'}

PERDERAM nexora_*: 3 de 3
```

Causa: `memories/pg/retain.py:355` executa `SET tags = $3, metadata = $4` onde `metadata_json` e
o metadata **do caller apenas** (`pg/retain.py:322-323`). A *comparacao* foi corrigida
(`public_metadata`, `pg/retain.py:344`), mas a *escrita* nao.

Correcao proposta na ADR-0017 §6.3 (opcao B): reescrever o dict no Python, preservando as chaves
do engine e substituindo as do caller.

---

## 3. Piramide de testes — onde cada cenario deve viver

```
                    /\
                   /  \           blackbox: hindsight-system-tests
                  /    \          (cenarios 1, 3, 6, 7, 11, 23)
                 /      \         roda sem segredos, sem modelo real
                /--------\        -> roda em PR de fork
               /          \
              /            \     integracao: hindsight-integration-tests
             /              \    (cenarios 14, 18, 19, 20 — com servidor no ar)
            /----------------\
           /                  \   upgrade: hindsight-dev/upgrade_tests
          /                    \  (cenario 26)
         /______________________\
        /                        \  unitarios: hindsight-api-slim/tests/
       /                          \ (cenarios 4, 5, 8, 9, 12, 15, 16, 17, 22)
      /____________________________\
```

**Regra do repo:** nao criar infraestrutura de testes nova sem demonstrar que a existente e
insuficiente. Todos os cenarios acima cabem nas suites existentes — o que falta e **caso**, nao
**infraestrutura**.

---

## 4. Prioridade

| P | Cenario | Por que |
|---|---|---|
| **P0** | 17 (re-send) | Bug ativo, verificado, apaga dado do engine |
| **P0** | 15 (1 head) | Bloqueia o merge |
| **P0** | 18 (backup) | Restaura dado orfao silenciosamente |
| **P1** | 14 (tenant) | Cenario mais importante que nao existe |
| **P1** | 22 (contrato do store) | Garante a premissa central da ADR |
| **P2** | 11 (cobertura do filtro) | Hoje limpo; proteger contra regressao |
| **P2** | 19, 20 (invalidate/restore) | episode_id sobrevive mas nao e testado |
| **P3** | 12 (working memory) | Depende da decisao sobre session_id |
| **P3** | 25, 26, 27 | Fase E / infraestrutura futura |

---

## 5. Comandos

```bash
# Unitarios + contract (o gate do merge)
cd hindsight-api-slim && uv run pytest \
  tests/test_nexora_metadata_persistence.py tests/test_nexora_retain.py \
  tests/test_nexora_episodes.py tests/test_nexora_provenance.py \
  tests/test_nexora_working_memory.py tests/test_nexora_recall_episodes.py \
  tests/test_nexora_recall_episodes_api.py tests/test_memories_extension.py \
  tests/test_alembic_dag.py tests/test_migration_shape.py \
  tests/test_store_table_boundary.py -q

# Blackbox
cd hindsight-system-tests && uv run pytest tests/test_120_nexora_episode_recall.py -v

# Lint
./scripts/hooks/lint.sh && LINT_ALL=1 ./scripts/hooks/lint.sh
```

---

*Rastreabilidade: auditoria de 2026-12-06, fork `69142c696`, upstream `75a7b99b1`, merge-base
`c828c7e41`. Testes executados: 21 (metadata persistence) + 108 (suite NEXORA) + 5 (blackbox) +
2 probes temporarios (removidos).*