#!/usr/bin/env bash
set -u
cd "$(dirname "$0")/.."

STEP_TIMEOUT="${STEP_TIMEOUT:-900}"
fail=0

step() {
  name="$1"
  shift
  echo "== $name"
  if python3 scripts/kit.py timed "$STEP_TIMEOUT" -- "$@"; then
    echo "ok: $name"
  else
    echo "FAIL: $name"
    fail=1
  fi
}

step "kit check" python3 scripts/kit.py check
step "comment scan" python3 scripts/comment_scan.py

if [ -f backend/pyproject.toml ]; then
  PY="docker compose exec -T py"
  step "backend deps" $PY uv sync --quiet
  step "ruff check" $PY uv run ruff check .
  step "ruff format" $PY uv run ruff format --check .
  step "import layers" $PY uv run lint-imports
  step "pytest" $PY uv run pytest -q
else
  echo "skip: backend not scaffolded"
fi

if [ -f frontend/package.json ]; then
  WEB="docker compose exec -T web"
  step "eslint" $WEB npm run lint
  step "typecheck" $WEB npm run typecheck
  step "vitest" $WEB npm run test
else
  echo "skip: frontend not scaffolded"
fi

if [ -d scripts/verify.d ]; then
  for extra in scripts/verify.d/*.sh; do
    [ -f "$extra" ] || continue
    step "$(basename "$extra" .sh)" bash "$extra"
  done
fi

if [ "$fail" -eq 0 ]; then
  python3 scripts/kit.py stamp ok || { echo "VERIFY RED: could not write the stamp"; exit 1; }
  echo "VERIFY GREEN"
else
  python3 scripts/kit.py stamp fail
  echo "VERIFY RED"
  exit 1
fi
