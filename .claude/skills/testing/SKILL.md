---
name: testing
description: How to test Yetkaz and how to react when verify fails - test layers, factories, fakes, what make verify runs. Load when writing tests, when make verify is red, or when verifying a feature.
---

# Testing

## What `make verify` runs

1. `kit.py check` (backlog, agents, skills, hooks are well-formed)
2. comment scan
3. backend: `uv sync`, `ruff check`, `ruff format --check`, `lint-imports`, `pytest`
4. frontend: `eslint`, `vue-tsc` typecheck, `vitest`
5. anything in `scripts/verify.d/*.sh` (the e2e smoke after F-015)

It ends with a stamp. `kit.py done` needs a green stamp taken on the current code.

## Layers

| Layer | Where | Uses | Speed |
|---|---|---|---|
| Unit | `backend/tests/unit` | core services with fake ports and in-memory repos | milliseconds |
| Integration | `backend/tests/integration` | real Postgres, real repos, API through the test client | each test in a rolled-back transaction |
| Frontend unit | `frontend/tests` | Vitest on `src/core` and the few complex components | fast |
| Smoke | `e2e/` | Playwright in a container, one happy path per phase | slow; keep few |

Put a test at the lowest layer that can prove the point. Rules of the domain are unit tests. SQL, constraints and locking are integration tests.

## Conventions

- Test names state the behaviour: `test_cancelling_a_confirmed_order_releases_reservations`.
- Build data with `tests/factories.py` (`make_product(unit="kg")`, `make_order(lines=[...])`). Extend the factories instead of building objects inline.
- Fakes live next to their port (`FakeMessenger.outbox`, `FakeSpeechToText.next_text`, `FixedClock`). Assert on what the fake recorded.
- Table-driven tests for parsers, state machines and price maths: one list of cases, one loop.
- Each acceptance line of the feature has at least one test; mention the feature id in the test module name or a marker, not in a comment.
- Names for people in test data: Ali, Zara, Sam. No real store or person names.

## When verify is red

1. Read the first failure only. Fix it. Run that step alone before the whole verify.
2. Lint boundary failure → move the code to the right layer. Never add an ignore.
3. Comment scan failure → delete the comment or reduce it to one `AI-CONTEXT:` line.
4. Flaky test → find the shared state or the time dependency and remove it. No retries, no sleeps, no skips.
5. Same failure three times → the approach is wrong. Write what you tried in HANDOFF and change approach or park the feature.

## Running one thing

```
docker compose exec -T py uv run pytest -q tests/unit/inventory -k reserve
docker compose exec -T web npm run test -- src/core/domain/money.test.ts
```
