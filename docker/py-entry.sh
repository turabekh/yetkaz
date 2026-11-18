#!/bin/sh
if [ -f /app/pyproject.toml ]; then
  uv sync || { echo "uv sync failed; container stays up for debugging"; exec sleep infinity; }
  if [ -f /app/alembic.ini ]; then
    uv run alembic upgrade head || echo "migrations failed; fix and run make migrate"
  fi
  exec uv run uvicorn app.main:app --host 0.0.0.0 --port 8042 --reload
else
  echo "backend not scaffolded yet; idling"
  exec sleep infinity
fi
