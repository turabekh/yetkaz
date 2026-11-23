.PHONY: up down build restart logs ps verify migrate seed e2e stt-eval status kickoff autopilot sh-py sh-web psql

N ?= 3
ARGS ?=

up:
	@test -f .env || cp .env.example .env
	docker compose up -d --build
	docker compose ps

down:
	docker compose down

build:
	docker compose build

restart:
	docker compose restart py web

logs:
	docker compose logs --tail=150 $(S)

ps:
	docker compose ps

verify:
	@bash scripts/verify.sh

migrate:
	docker compose exec -T py uv run alembic upgrade head

seed:
	docker compose exec -T py uv run python -m app.seed

e2e:
	docker compose --profile e2e run --rm e2e

stt-eval:
	docker compose exec -T py uv run python -m eval.voice.run $(ARGS)

status:
	@python3 scripts/kit.py status

kickoff: up
	@python3 scripts/kit.py check
	@python3 scripts/kit.py status
	@echo "Now start 'claude' in this folder and paste KICKOFF.md"

autopilot:
	@bash scripts/autopilot.sh $(N)

sh-py:
	docker compose exec py bash

sh-web:
	docker compose exec web bash

psql:
	docker compose exec db psql -U yetkaz yetkaz
