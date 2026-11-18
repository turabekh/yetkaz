#!/usr/bin/env bash
set -eu
cd "$(dirname "$0")/../.."
running="$(docker compose ps --status running --services)"
for service in web py; do
  if ! printf '%s\n' "$running" | grep -qx "$service"; then
    echo "skip: e2e (web/py not running)"
    exit 0
  fi
done
docker compose --profile e2e run --rm e2e
