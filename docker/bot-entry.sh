#!/bin/sh
until [ -f /app/pyproject.toml ] && [ -x /venv/bin/python ]; do
  echo "bot: waiting for the backend and its environment"
  sleep 5
done
tries=0
until uv run --no-sync python -c "import app.bot_main" 2>/dev/null; do
  tries=$((tries + 1))
  if [ "$tries" -ge 6 ]; then
    echo "bot: import still failing after $tries tries:"
    uv run --no-sync python -c "import app.bot_main" 2>&1 | tail -n 5
    tries=0
  fi
  echo "bot: waiting for dependencies to finish installing"
  sleep 5
done
exec uv run --no-sync python -m app.bot_main
