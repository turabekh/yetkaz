#!/usr/bin/env bash
set -eu
cd "$(dirname "$0")/../.."
POSTGRES_PASSWORD=0123456789abcdef \
SECRET_KEY=0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef \
OWNER_PASSWORD=sample-owner-password \
SITE_ADDRESS=shop.example.com \
docker compose --env-file /dev/null -f docker-compose.prod.yml config -q
