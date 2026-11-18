#!/bin/sh
until [ -f /app/pyproject.toml ] && [ -x /venv/bin/python ]; do
  echo "worker: waiting for the backend and its environment"
  sleep 5
done
until uv run --no-sync python -c "import app.worker_main" 2>/dev/null; do
  echo "worker: waiting for dependencies to finish installing"
  sleep 5
done
exec uv run --no-sync python -m app.worker_main
