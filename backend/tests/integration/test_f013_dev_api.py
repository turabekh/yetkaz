import pytest

from app.core.accounts.entities import Role
from app.infra.kit.files import RepoKitFiles
from tests.f013_kit_tree import write_tree
from tests.integration import test_f007_auth_api as f007
from tests.integration.test_f007_auth_api import add_user, login

clock = f007.clock
client = f007.client
store_id = f007.store_id


@pytest.fixture
def application(f007_application, tmp_path):
    f007_application.state.dev_service.files = RepoKitFiles(str(write_tree(tmp_path)))
    return f007_application


f007_application = pytest.fixture(f007.application.__wrapped__, name="f007_application")


async def test_without_cookie_every_dev_endpoint_is_401(client, store_id):
    for path in ("available", "summary", "health"):
        response = await client.get(f"/api/admin/dev/{path}")
        assert (response.status_code, response.json()["code"]) == (401, "auth.not_signed_in")


async def test_non_admin_role_is_403(client, store_id, db_session):
    await add_user(db_session, store_id, "sam", [Role.PICKER])
    await login(client, "sam")
    response = await client.get("/api/admin/dev/summary")
    assert response.status_code == 403


async def test_outside_dev_with_flag_off_the_page_is_404_dev_unavailable(client, store_id):
    await login(client)
    assert (await client.get("/api/admin/dev/available")).json() == {"available": False}
    for path in ("summary", "health"):
        response = await client.get(f"/api/admin/dev/{path}")
        assert (response.status_code, response.json()["code"]) == (404, "dev.unavailable")


async def test_flag_admin_dev_page_makes_it_available_outside_dev(client, store_id):
    await login(client)
    await client.put("/api/admin/flags/admin.dev_page", json={"enabled": True})
    assert (await client.get("/api/admin/dev/available")).json() == {"available": True}
    assert (await client.get("/api/admin/dev/summary")).status_code == 200


async def test_turning_the_flag_off_again_makes_the_next_request_404(client, store_id):
    await login(client)
    await client.put("/api/admin/flags/admin.dev_page", json={"enabled": True})
    assert (await client.get("/api/admin/dev/summary")).status_code == 200
    await client.put("/api/admin/flags/admin.dev_page", json={"enabled": False})
    assert (await client.get("/api/admin/dev/available")).json() == {"available": False}
    response = await client.get("/api/admin/dev/summary")
    assert (response.status_code, response.json()["code"]) == (404, "dev.unavailable")


async def test_app_env_dev_makes_it_available_without_the_flag(application, client, store_id):
    application.state.app_env = "dev"
    await login(client)
    assert (await client.get("/api/admin/dev/available")).json() == {"available": True}
    assert (await client.get("/api/admin/dev/health")).status_code == 200


async def test_summary_returns_every_kit_section(application, client, store_id):
    application.state.app_env = "dev"
    await login(client)
    body = (await client.get("/api/admin/dev/summary")).json()
    assert [p["name"] for p in body["phases"]] == ["Foundation", "Catalog"]
    assert body["current"]["acceptance"][0] == {"text": "First line", "done": True}
    assert body["blocked"][0]["questions"][0]["id"] == "Q-2"
    assert body["history"][0]["duration_secs"] == 1800
    assert [r["outcome"] for r in body["runs"]] == ["running", "lost", "cut_off", "stopped"]
    assert body["runs"][0]["started_at"].startswith("2026-01-01T08:59:00")
    assert body["verify"] == {"ok": True, "at": "2026-01-01T08:50:00Z", "age_secs": 600}
    assert body["learnings"][0]["title"] == "backend"
    assert body["config"]["subagent_hard_seconds"] == 900
    assert body["agents"][0]["name"] == "backend-builder"
    assert body["skills"][0]["name"] == "testing"
    assert body["problems"] == []


async def test_missing_repo_dir_returns_200_with_problems(application, client, store_id, tmp_path):
    application.state.app_env = "dev"
    application.state.dev_service.files = RepoKitFiles(str(tmp_path / "absent"))
    await login(client)
    response = await client.get("/api/admin/dev/summary")
    assert response.status_code == 200
    assert response.json()["phases"] == []
    assert "docs/features.json: missing" in response.json()["problems"]


async def test_health_reports_database_worker_adapters_and_secret_names(
    application, client, store_id
):
    application.state.app_env = "dev"
    await login(client)
    body = (await client.get("/api/admin/dev/health")).json()
    assert body["database"]["ok"] is True
    assert body["database"]["latency_ms"] >= 0
    assert (body["worker_status"], body["worker_last_seen"], body["queue_depth"]) == (
        "absent",
        None,
        0,
    )
    adapters = {a["port"]: a["adapter"] for a in body["adapters"]}
    assert adapters["password_hasher"] == "Argon2Hasher"
    assert adapters["kit_files"] == "RepoKitFiles"
    secret = next(s for s in body["secrets"] if s["env_var"] == "SECRET_KEY")
    assert set(secret) == {"key", "label", "env_var", "is_set", "state"}
    assert f007.SECRET not in str(body)
