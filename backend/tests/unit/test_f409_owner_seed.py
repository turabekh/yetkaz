import logging
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import pytest

from app.seed import seed_owner_safely
from app.settings import PLACEHOLDER_OWNER_PASSWORD, AppSettings

ENV_EXAMPLE = Path(os.environ.get("REPO_DIR", "/repo")) / ".env.example"


class RecordingAuth:
    def __init__(self) -> None:
        self.seeded: list[tuple[str, str]] = []

    async def ensure_store_and_owner(self, username: str, password: str) -> None:
        self.seeded.append((username, password))


def harness() -> tuple[RecordingAuth, object, object]:
    auth = RecordingAuth()

    @asynccontextmanager
    async def unit_of_work() -> AsyncIterator[object]:
        yield object()

    return auth, unit_of_work, lambda session: auth


def test_placeholder_matches_the_value_shipped_in_the_example_file() -> None:
    lines = ENV_EXAMPLE.read_text(encoding="utf-8").splitlines()
    assert f"OWNER_PASSWORD={PLACEHOLDER_OWNER_PASSWORD}" in lines


async def test_prod_refuses_to_seed_the_owner_with_the_example_password(
    caplog: pytest.LogCaptureFixture,
) -> None:
    auth, unit_of_work, auth_service = harness()
    settings = AppSettings(app_env="prod", owner_password=PLACEHOLDER_OWNER_PASSWORD)
    with caplog.at_level(logging.ERROR):
        seeded = await seed_owner_safely(unit_of_work, auth_service, settings)
    assert seeded is False
    assert auth.seeded == []
    assert "OWNER_PASSWORD is the example value" in caplog.text
    assert PLACEHOLDER_OWNER_PASSWORD not in caplog.text


async def test_prod_seeds_the_owner_with_a_real_password() -> None:
    auth, unit_of_work, auth_service = harness()
    settings = AppSettings(app_env="prod", owner_password="a-real-owner-password")
    assert await seed_owner_safely(unit_of_work, auth_service, settings) is True
    assert auth.seeded == [("owner", "a-real-owner-password")]


async def test_dev_still_accepts_the_example_password() -> None:
    auth, unit_of_work, auth_service = harness()
    settings = AppSettings(app_env="dev", owner_password=PLACEHOLDER_OWNER_PASSWORD)
    assert await seed_owner_safely(unit_of_work, auth_service, settings) is True
    assert auth.seeded == [("owner", PLACEHOLDER_OWNER_PASSWORD)]
