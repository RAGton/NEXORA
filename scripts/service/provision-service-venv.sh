#!/usr/bin/env bash
# provision-service-venv.sh — builds the immutable virtualenv the fork service
# runs from.
#
# Usage: scripts/service/provision-service-venv.sh [--rebuild]
#
# Layout:
#   SERVICE_VENV/bin/hindsight-api  -> editable install of hindsight-api-slim
#                                      from the checkout: the API code IS the
#                                      checkout, not a PyPI snapshot.
#   SERVICE_VENV/bin/hindsight-embed -> NON-editable wheel built from the
#                                      checkout, so hindsight_embed.__file__
#                                      lives in site-packages and the
#                                      monorepo "dev mode" branch is not
#                                      taken. That branch would shell out to
#                                      `uv run` (and a PyPI-installed embed
#                                      falls back to `uvx hindsight-api@1.3.0`,
#                                      i.e. the official API).
#
# Dependencies come from the fork's uv.lock (uv sync --frozen), so the
# environment is reproducible; the embed wheel is then reinstalled with
# --no-deps so no resolution happens and the locked versions stay untouched.
# After this, the service never invokes uv: no sync, no uvx.

set -euo pipefail

FORK_ROOT="${FORK_ROOT:-/home/ragton/Projetos/hindsight-auradesk}"
SERVICE_VENV="${SERVICE_VENV:-/home/ragton/.local/share/hindsight-auradesk/service-venv}"
PYTHON_VERSION="${PYTHON_VERSION:-3.11}"

log() { printf '[provision] %s\n' "$*" >&2; }

cd "$FORK_ROOT"

if [ "${1:-}" = "--rebuild" ] && [ -d "$SERVICE_VENV" ]; then
  log "removendo ambiente anterior: $SERVICE_VENV"
  rm -rf "$SERVICE_VENV"
fi

if [ ! -x "$SERVICE_VENV/bin/python" ]; then
  log "criando venv em $SERVICE_VENV (python $PYTHON_VERSION)"
  uv venv --python "$PYTHON_VERSION" "$SERVICE_VENV"
fi

log "instalando dependências a partir do uv.lock (--frozen, --all-extras)"
UV_PROJECT_ENVIRONMENT="$SERVICE_VENV" \
  uv sync --frozen --all-extras \
    --package hindsight-api-slim \
    --package hindsight-embed

log "reinstalando o hindsight-embed como wheel não editável (--no-deps, sem resolução)"
uv pip install --python "$SERVICE_VENV/bin/python" --no-deps --reinstall-package hindsight-embed \
  "./hindsight-embed"

log "verificando o ambiente"
"$SERVICE_VENV/bin/python" - <<'PY'
import importlib.metadata as m
import hindsight_api
print("hindsight_api   :", hindsight_api.__file__)
for p in ("hindsight-api-slim", "hindsight-embed", "torch", "sentence-transformers",
          "transformers", "safetensors", "pg0-embedded", "sqlalchemy", "alembic"):
    try:
        print(f"{p:17s}:", m.version(p))
    except Exception:
        print(f"{p:17s}: AUSENTE")
PY

log "resolução do comando da API pelo hindsight-embed:"
"$SERVICE_VENV/bin/python" - <<'PY'
from hindsight_embed.daemon_embed_manager import DaemonEmbedManager
mgr = DaemonEmbedManager()
print("  dev mode   :", mgr._dev_api_command())
print("  api command:", " ".join(mgr._find_api_command("1.3.0")))
PY

log "pronto: $SERVICE_VENV"
