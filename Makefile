.PHONY: up down build restart logs ps verify migrate seed e2e stt-eval status kickoff autopilot sh-py sh-web psql tunnel tunnel-down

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

tunnel:
	docker compose --profile tunnel up -d tunnel
	@for i in 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15; do url=$$(docker compose logs tunnel 2>/dev/null | grep -o 'https://[a-z0-9-]*\.trycloudflare\.com' | tail -1); if [ -n "$$url" ]; then echo "Public URL: $$url"; exit 0; fi; sleep 2; done; echo "No URL yet; run: docker compose logs tunnel"

tunnel-down:
	docker compose --profile tunnel stop tunnel
