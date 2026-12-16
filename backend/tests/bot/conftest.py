import pytest


@pytest.fixture(autouse=True)
def fallback_shop_resolved_without_a_database(monkeypatch: pytest.MonkeyPatch) -> None:
    async def resolved(unit_of_work: object) -> str:
        return "s1"

    monkeypatch.setattr("app.infra.bot.fallback_store_id", resolved)


@pytest.fixture(autouse=True)
def fleet_without_a_database(monkeypatch: pytest.MonkeyPatch) -> None:
    def no_shops(unit_of_work: object, clock: object, fallback: str) -> object:
        async def targets() -> list:
            return []

        return targets

    async def unrecorded(*args: object) -> None:
        return None

    monkeypatch.setattr("app.infra.bot.shop_targets", no_shops)
    monkeypatch.setattr("app.infra.bot.record_fallback_status", unrecorded)
