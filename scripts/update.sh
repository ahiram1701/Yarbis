#!/usr/bin/env bash
# Actualiza Yarbis en sitio en Linux/macOS/Termux (equivalente a update.ps1).
#
#   scripts/update.sh                       # ultimo release estable
#   scripts/update.sh --channel beta        # incluye prereleases
#   scripts/update.sh --tag v0.2.0          # tag concreto (lo usa el servicio)
#   scripts/update.sh --channel branch      # punta de origin/main (comportamiento antiguo)
#   scripts/update.sh --skip-checks
#
# Detiene el servicio de usuario (systemd --user / launchd / runit) de la
# instancia indicada por YARBIS_INSTANCE (default), guarda cambios locales en un
# stash, avanza por fast-forward al tag, reinstala dependencias, corre los tests
# y reinicia el servicio. Si algo falla tras actualizar, revierte al commit anterior.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$REPO_ROOT"

CHANNEL="stable"
TAG=""
REMOTE="origin"
BRANCH="main"
SKIP_CHECKS=0

while [ $# -gt 0 ]; do
  case "$1" in
    --channel) CHANNEL="$2"; shift 2 ;;
    --tag) TAG="$2"; shift 2 ;;
    --remote) REMOTE="$2"; shift 2 ;;
    --branch) BRANCH="$2"; shift 2 ;;
    --skip-checks) SKIP_CHECKS=1; shift ;;
    -h|--help) sed -n '2,14p' "$0"; exit 0 ;;
    *) echo "Argumento desconocido: $1" >&2; exit 2 ;;
  esac
done

case "$CHANNEL" in stable|beta|branch) ;; *) echo "Canal invalido: $CHANNEL" >&2; exit 2 ;; esac
if [ -n "$TAG" ] && ! [[ "$TAG" =~ ^v[0-9]+\.[0-9]+\.[0-9]+(-[0-9A-Za-z.]+)?$ ]]; then
  echo "Tag invalido: $TAG" >&2
  exit 2
fi

if [ -x ".venv/bin/python" ]; then
  PY=".venv/bin/python"
elif command -v python3 >/dev/null 2>&1; then
  PY="python3"
else
  PY="python"
fi

step() { printf '\n==> %s\n' "$1"; }

OLD_COMMIT="$(git rev-parse HEAD)"
CODE_UPDATED=0
STASHED=0
SERVICE_WAS_RUNNING=0

service_call() {
  "$PY" -c "import native_service as s; print(s.$1())" 2>/dev/null || true
}

rollback() {
  local status=$?
  if [ "$status" -ne 0 ]; then
    echo
    echo "Actualizacion fallida (exit=$status)." >&2
    if [ "$CODE_UPDATED" -eq 1 ]; then
      echo "Revirtiendo a $OLD_COMMIT..." >&2
      git reset --hard "$OLD_COMMIT" || true
      "$PY" -m pip install -q -r requirements.txt || true
    fi
    if [ "$STASHED" -eq 1 ]; then
      git stash pop --index || echo "No pude reaplicar el stash; revisa 'git stash list'." >&2
    fi
    if [ "$SERVICE_WAS_RUNNING" -eq 1 ]; then
      service_call start_service >/dev/null
    fi
  fi
}
trap rollback EXIT

TARGET=""
if [ "$CHANNEL" != "branch" ]; then
  step "Buscando release nuevo (canal $CHANNEL)"
  if [ -n "$TAG" ]; then
    TARGET="$TAG"
  else
    TARGET="$("$PY" updater.py latest-tag --channel "$CHANNEL")"
  fi
  if [ -z "$TARGET" ]; then
    echo "Yarbis ya esta en la ultima version del canal $CHANNEL."
    exit 0
  fi
  echo "Release objetivo: $TARGET"
fi

if [ "$(service_call is_service_running)" = "True" ]; then
  SERVICE_WAS_RUNNING=1
  step "Deteniendo servicio"
  service_call stop_service
fi

step "Guardando cambios locales"
if [ -n "$(git status --porcelain --untracked-files=no)" ]; then
  git stash push -m "yarbis-update $(date +%Y%m%d-%H%M%S)"
  STASHED=1
fi

if [ -n "$TARGET" ]; then
  step "Trayendo release $TARGET"
  git fetch --force "$REMOTE" "refs/tags/$TARGET:refs/tags/$TARGET"
  git merge --ff-only "$TARGET^{commit}"
else
  step "Trayendo $REMOTE/$BRANCH"
  git fetch "$REMOTE" "$BRANCH"
  git merge --ff-only FETCH_HEAD
fi
[ "$(git rev-parse HEAD)" != "$OLD_COMMIT" ] && CODE_UPDATED=1

step "Actualizando dependencias"
if [ ! -x ".venv/bin/python" ]; then
  "$PY" -m venv .venv
  PY=".venv/bin/python"
fi
"$PY" -m pip install -q -r requirements.txt

if [ "$SKIP_CHECKS" -eq 0 ]; then
  step "Ejecutando tests"
  "$PY" -m unittest discover -s tests
fi

if [ "$STASHED" -eq 1 ]; then
  step "Reaplicando cambios locales"
  STASHED=0
  git stash pop --index
fi

if [ "$SERVICE_WAS_RUNNING" -eq 1 ]; then
  step "Reiniciando servicio"
  service_call start_service
fi

step "Resumen"
echo "Commit anterior: $OLD_COMMIT"
echo "Commit actual:   $(git rev-parse HEAD)"
[ -n "$TARGET" ] && echo "Release:         $TARGET (canal $CHANNEL)"
echo "Actualizacion completa."
