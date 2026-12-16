import pytest


@pytest.fixture(autouse=True)
def fallback_shop_resolved_without_a_database(monkeypatch: pytest.MonkeyPatch) -> None:
    async def resolved(unit_of_work: object) -> str:
        return "s1"

    monkeypatch.setattr("app.infra.bot.fallback_store_id", resolved)
