#!/usr/bin/env bash
# Shared preflight + provenance helpers for the hindsight-auradesk service wrappers.
#
# The service runs the fork's API from a dedicated, immutable virtualenv
# (SERVICE_VENV). It never resolves the API from PyPI: the `hindsight-embed`
# package is installed there as a NON-editable wheel built from the checkout, so
# its `__file__` lives in site-packages, the monorepo "dev mode" branch does
# not trigger, and `hindsight_embed.daemon_embed_manager._find_api_command()`
# resolves to <SERVICE_VENV>/bin/hindsight-api — the editable install of
# hindsight-api-slim, i.e. the checkout itself.
#
# Environment overrides (all optional):
#   FORK_ROOT         default /home/ragton/Projetos/hindsight-auradesk
#   SERVICE_VENV      default /home/ragton/.local/share/hindsight-auradesk/service-venv
#   HINDSIGHT_SERVICE_PROFILE  default local
#   HINDSIGHT_SERVICE_PORT     default 8919 (asserted against the profile)

set -euo pipefail

FORK_ROOT="${FORK_ROOT:-/home/ragton/Projetos/hindsight-auradesk}"
SERVICE_VENV="${SERVICE_VENV:-/home/ragton/.local/share/hindsight-auradesk/service-venv}"
SERVICE_PROFILE="${HINDSIGHT_SERVICE_PROFILE:-local}"
EXPECTED_PORT="${HINDSIGHT_SERVICE_PORT:-8919}"
HINDSIGHT_HOME="${HINDSIGHT_HOME:-$HOME/.hindsight}"

log() { printf '[hindsight] %s\n' "$*" >&2; }
fail() { printf '[hindsight] ERRO: %s\n' "$*" >&2; exit 1; }

# The NVIDIA driver lives outside the Nix store on NixOS; the CUDA torch wheels
# need libcuda.so.1 at runtime. nix-ld covers the non-Nix native wheels.
export LD_LIBRARY_PATH="/run/opengl-driver/lib:${LD_LIBRARY_PATH:-}"

state_file() {
  printf '%s/profiles/%s.service-state.json' "$HINDSIGHT_HOME" "$SERVICE_PROFILE"
}

# Fail loudly when the environment is incomplete: a half-installed venv must
# never be allowed to start a daemon that would then die with a stack trace.
preflight_environment() {
  [ -d "$FORK_ROOT" ] || fail "origem do Hindsight não encontrada: $FORK_ROOT"

  local venv_py="$SERVICE_VENV/bin/python"
  [ -x "$venv_py" ] || fail "ambiente de serviço ausente: $venv_py ( rode scripts/service/provision-service-venv.sh )"
  [ -x "$SERVICE_VENV/bin/hindsight-embed" ] || fail "executável hindsight-embed ausente no ambiente de serviço"
  [ -x "$SERVICE_VENV/bin/hindsight-api" ] || fail "executável hindsight-api ausente no ambiente de serviço"

  local check
  check="$("$venv_py" - <<'PY'
import json, sys
out = {}
try:
    import hindsight_api
    out["hindsight_api"] = hindsight_api.__file__
except Exception as exc:
    out["hindsight_api_error"] = str(exc)
for mod in ("sentence_transformers", "transformers", "safetensors", "torch", "pg0", "sqlalchemy", "alembic"):
    try:
        out[mod] = __import__(mod).__version__ if hasattr(__import__(mod), "__version__") else "ok"
    except Exception as exc:
        out[mod] = f"ERRO: {exc}"
print(json.dumps(out))
PY
)" || fail "não foi possível inspecionar o ambiente de serviço"

  local api_path
  api_path="$(printf '%s' "$check" | "$venv_py" -c 'import json,sys; print(json.load(sys.stdin).get("hindsight_api",""))')"
  case "$api_path" in
    "$FORK_ROOT"/*) : ;;
    "") fail "hindsight_api não é importável no ambiente de serviço" ;;
    *) fail "hindsight_api resolve para fora do checkout ($api_path); a API oficial do PyPI seria executada" ;;
  esac

  local bad
  bad="$(printf '%s' "$check" | "$venv_py" -c '
import json, sys
data = json.load(sys.stdin)
print("; ".join(f"{k}={v}" for k, v in data.items() if isinstance(v, str) and v.startswith("ERRO")))
')"
  [ -z "$bad" ] || fail "dependências ausentes ou quebradas no ambiente de serviço: $bad"

  # The embed must resolve the API to this venv — never `uvx hindsight-api@...`.
  local resolved
  resolved="$(cd "$FORK_ROOT" && "$SERVICE_VENV/bin/python" - <<'PY'
from hindsight_embed.daemon_embed_manager import DaemonEmbedManager
mgr = DaemonEmbedManager()
cmd = mgr._find_api_command("1.3.0")
print("\t".join(cmd))
PY
)" || fail "não foi possível resolver o comando da API pelo hindsight-embed"

  case "$resolved" in
    *uvx*) fail "resolução caiu no fallback do PyPI (uvx): $resolved" ;;
    "$SERVICE_VENV"/*) : ;;
    *) fail "resolução da API fora do ambiente de serviço: $resolved" ;;
  esac

  log "API resolvida: $resolved"
  log "hindsight_api: $api_path"
}

# The profile env file is the source of truth for port/keys/model and is shared
# with the official installation. It must not be modified by the wrappers.
preflight_profile() {
  local profile_env="$HINDSIGHT_HOME/profiles/$SERVICE_PROFILE.env"
  [ -f "$profile_env" ] || fail "perfil '$SERVICE_PROFILE' sem env: $profile_env"

  local port
  port="$(grep -E '^HINDSIGHT_API_PORT=' "$profile_env" | tail -1 | cut -d= -f2- | tr -d '"' | tr -d "'")"
  port="${port:-$EXPECTED_PORT}"
  [ "$port" = "$EXPECTED_PORT" ] || fail "porta do perfil ($port) difere da porta exigida ($EXPECTED_PORT)"

  log "perfil: $SERVICE_PROFILE | porta: $port | env: $profile_env"
}

# Record which checkout, which commit and which environment the service runs.
record_state() {
  local phase="$1" resolved="${2:-}"
  local commit dirty when
  if git -C "$FORK_ROOT" rev-parse --is-inside-work-tree >/dev/null 2>&1; then
    commit="$(git -C "$FORK_ROOT" rev-parse --short HEAD)"
    dirty="$(git -C "$FORK_ROOT" status --porcelain | wc -l | tr -d ' ')"
  else
    commit="${HINDSIGHT_FORK_REVISION:-desconhecido}"
    dirty=0
  fi
  when="$(date -Is)"

  "$SERVICE_VENV/bin/python" - "$FORK_ROOT" "$SERVICE_VENV" "$resolved" "$commit" "$dirty" "$when" "$phase" "$SERVICE_PROFILE" <<'PY' > "$(state_file).tmp"
import json, subprocess, sys
source_root, venv, resolved, commit, dirty, when, phase, profile = sys.argv[1:9]
def ver(mod):
    try:
        import importlib.metadata as m
        return m.version(mod)
    except Exception:
        return None
print(json.dumps({
    "phase": phase,
    "profile": profile,
    "timestamp": when,
    "source_root": source_root,
    "commit": commit,
    "dirty_files": int(dirty),
    "service_venv": venv,
    "api_command": resolved,
    "versions": {p: ver(p) for p in ("hindsight-api-slim", "hindsight-embed", "torch", "sentence-transformers",
                                     "transformers", "safetensors", "pg0-embedded", "sqlalchemy", "alembic")},
}, indent=2))
PY
  mv "$(state_file).tmp" "$(state_file)"
  log "estado registrado em $(state_file)"
}
