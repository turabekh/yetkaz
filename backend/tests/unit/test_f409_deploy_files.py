import os
import re
from pathlib import Path
from typing import Any

import pytest
import yaml

from app.settings import AppSettings

REPO = Path(os.environ.get("REPO_DIR", "/repo"))
PROD_COMPOSE = REPO / "docker-compose.prod.yml"
DEV_COMPOSE = REPO / "docker-compose.yml"
CADDYFILE = REPO / "docker/Caddyfile"
BACKUP_SCRIPT = REPO / "docker/backup.sh"
DEPLOY_DOC = REPO / "docs/DEPLOY.md"
ENV_EXAMPLE = REPO / ".env.example"
VERIFY_SCRIPT = REPO / "scripts/verify.d/prod-compose.sh"
COMPOSE_VARIABLE = re.compile(r"\$\{([A-Z][A-Z0-9_]*)")
CADDY_VARIABLE = re.compile(r"\{\$([A-Z][A-Z0-9_]*)")
WEBHOOK_PATH = "/telegram/webhook"
APP_SERVICES = ("py", "worker", "bot")


def test_the_repository_with_the_deploy_files_is_mounted() -> None:
    assert PROD_COMPOSE.exists()


def prod() -> dict[str, Any]:
    return yaml.safe_load(PROD_COMPOSE.read_text(encoding="utf-8"))


def service(name: str) -> dict[str, Any]:
    return prod()["services"][name]


def environment(name: str) -> dict[str, str]:
    return {key: str(value) for key, value in service(name)["environment"].items()}


def documented_variables() -> set[str]:
    return set(re.findall(r"`([A-Z][A-Z0-9_]*)`", DEPLOY_DOC.read_text(encoding="utf-8")))


def proxy_address() -> str:
    return service("proxy")["networks"]["internal"]["ipv4_address"]


def test_prod_compose_is_a_separate_project_from_dev():
    assert prod()["name"] == "yetkaz-prod"
    assert yaml.safe_load(DEV_COMPOSE.read_text(encoding="utf-8"))["name"] == "yetkaz"


def test_only_the_tls_proxy_publishes_ports_and_they_are_80_and_443():
    services = prod()["services"]
    publishing = sorted(name for name, body in services.items() if body.get("ports"))
    assert publishing == ["proxy"]
    assert sorted(services["proxy"]["ports"]) == [
        "${HTTPS_PORT:-443}:443",
        "${HTTPS_PORT:-443}:443/udp",
        "${HTTP_PORT:-80}:80",
    ]


def test_proxy_keeps_certificates_in_a_named_volume():
    assert "caddy_data:/data" in service("proxy")["volumes"]
    assert {"pgdata", "files", "caddy_data", "caddy_config"} <= set(prod()["volumes"])


def test_database_password_comes_from_a_required_variable_and_db_has_a_healthcheck():
    db = service("db")
    assert db["environment"]["POSTGRES_PASSWORD"].startswith("${POSTGRES_PASSWORD:?")
    assert "healthcheck" in db
    assert "${POSTGRES_PASSWORD:?" in environment("py")["DATABASE_URL"]


@pytest.mark.parametrize("name", APP_SERVICES)
def test_app_services_run_in_prod_mode_from_the_baked_image(name):
    body = service(name)
    assert environment(name)["APP_ENV"] == "prod"
    assert body["build"]["dockerfile"] == "docker/py.prod.Dockerfile"
    assert "env_file" not in body
    assert not any(str(volume).startswith("./") for volume in body.get("volumes", []))


@pytest.mark.parametrize("name", ["SECRET_KEY", "OWNER_PASSWORD"])
def test_secret_key_and_owner_password_are_required(name):
    assert environment("py")[name].startswith("${" + name + ":?")


def test_every_service_restarts_unless_stopped():
    assert {
        name for name, body in prod()["services"].items() if body.get("restart") != "unless-stopped"
    } == set()


def test_api_runs_migrations_then_one_uvicorn_process_without_reload_or_forwarded_flags():
    command = " ".join(service("py")["command"])
    assert "alembic upgrade head && exec uvicorn app.main:app" in command
    for forbidden in ("--reload", "--workers", "--forwarded-allow-ips", "--proxy-headers"):
        assert forbidden not in command


def test_app_image_bakes_frozen_dependencies_and_runs_as_non_root():
    text = (REPO / "docker/py.prod.Dockerfile").read_text(encoding="utf-8")
    assert "uv sync --frozen --no-dev" in text
    assert "ffmpeg" in text
    assert re.search(r"^USER (?!root)\S+", text, re.MULTILINE)


def test_http_client_used_at_runtime_is_not_a_dev_only_dependency():
    import tomllib

    project = tomllib.loads((REPO / "backend/pyproject.toml").read_text(encoding="utf-8"))
    runtime = {
        re.split(r"[\[<>=~! ]", entry, maxsplit=1)[0]
        for entry in project["project"]["dependencies"]
    }
    assert "httpx" in runtime


def test_bot_runs_in_webhook_mode_over_https_on_the_site_address():
    env = environment("bot")
    assert env["TELEGRAM_WEBHOOK_URL"].startswith("https://${SITE_ADDRESS:?")
    assert env["TELEGRAM_WEBHOOK_URL"].endswith("}" + WEBHOOK_PATH)
    assert env["TELEGRAM_WEBHOOK_PORT"] == "8043"
    assert "TELEGRAM_WEBHOOK_URL" not in environment("py")


def test_api_trusts_exactly_the_fixed_proxy_address():
    address = proxy_address()
    subnet = prod()["networks"]["internal"]["ipam"]["config"][0]["subnet"]
    assert environment("py")["TRUSTED_PROXY_IPS"] == address
    assert address.rsplit(".", 1)[0] == subnet.rsplit(".", 1)[0]


def test_backup_service_dumps_database_and_files_with_retention():
    backup = service("backup")
    assert backup["environment"]["BACKUP_KEEP_DAYS"] == "${BACKUP_KEEP_DAYS:-14}"
    assert "./backups:/backups" in backup["volumes"]
    assert "files:/data:ro" in backup["volumes"]
    script = BACKUP_SCRIPT.read_text(encoding="utf-8")
    assert "pg_dump -Fc" in script
    assert "tar -czf" in script
    assert '-mtime "+$BACKUP_KEEP_DAYS" -delete' in script
    assert "exit 1" in script


def test_backup_script_never_prints_the_password():
    script = BACKUP_SCRIPT.read_text(encoding="utf-8")
    assert "PGPASSWORD" not in script
    assert "set -x" not in script
    assert "env" not in re.findall(r"^\s*(\w+)", script, re.MULTILINE)


def test_caddyfile_routes_api_and_manifest_to_py_and_only_webhook_paths_to_the_bot():
    text = CADDYFILE.read_text(encoding="utf-8")
    assert re.search(
        r"@api path /api /api/\*\s+handle @api \{[^}]*\{[^}]*\}\s*reverse_proxy py:8042", text
    )
    assert re.search(
        r"@telegram path "
        + re.escape(WEBHOOK_PATH)
        + " "
        + re.escape(WEBHOOK_PATH)
        + r"/\*\s+handle @telegram \{[^}]*\{[^}]*\}\s*reverse_proxy bot:8043",
        text,
    )
    assert re.search(
        r"handle /manifest\.json \{\s*rewrite \* /api/public/manifest\.webmanifest"
        r"\s+reverse_proxy py:8042",
        text,
    )
    assert text.count("bot:8043") == 1
    assert "healthz" not in text
    assert "trusted_proxies" not in text


def test_caddyfile_serves_the_site_address_with_spa_fallback_and_cache_rules():
    text = CADDYFILE.read_text(encoding="utf-8")
    assert text.count("\n{$SITE_ADDRESS} {\n") == 1
    assert 'email "{$ACME_EMAIL}"' in text
    assert 'header Strict-Transport-Security "max-age=31536000"' in text
    assert "max_size 1MB" in text
    assert "tls internal" not in text
    assert "encode zstd gzip" in text
    assert "try_files {path} /index.html" in text
    assert 'header @fresh Cache-Control "no-cache"' in text
    assert "immutable" in text
    assert "max_size 25MB" in text


def caddy_blocks() -> dict[str | None, str]:
    text = CADDYFILE.read_text(encoding="utf-8")
    return {
        match.group(1): match.group(2)
        for match in re.finditer(
            r"^(?:(\S[^\n]*?) )?\{\n(.*?)^\}\n", text, re.MULTILINE | re.DOTALL
        )
    }


def test_caddyfile_keeps_every_handler_in_one_snippet_imported_by_both_sites():
    blocks = caddy_blocks()
    assert list(blocks) == [None, "(app)", "{$SITE_ADDRESS}", "https://"]
    assert blocks["{$SITE_ADDRESS}"] == "\timport app\n"
    assert blocks["https://"] == "\ttls {\n\t\ton_demand\n\t}\n\timport app\n"
    text = CADDYFILE.read_text(encoding="utf-8")
    assert text.count("import app") == 2
    for once in ("reverse_proxy bot:8043", "file_server", "encode zstd gzip", "max_size 25MB"):
        assert text.count(once) == 1
        assert once in blocks["(app)"]
    assert text.count("reverse_proxy py:8042") == 2
    assert "#" not in text


def test_caddyfile_asks_the_api_before_issuing_a_certificate_on_demand():
    blocks = caddy_blocks()
    assert re.search(
        r"on_demand_tls \{\s+ask http://py:8042/api/internal/tls-check\s+\}", blocks[None]
    )
    assert "on_demand" not in blocks["{$SITE_ADDRESS}"]
    assert "on_demand" not in blocks["(app)"]
    assert "auto_https" not in CADDYFILE.read_text(encoding="utf-8")


def test_caddyfile_refuses_internal_api_paths_before_the_api_handler():
    snippet = caddy_blocks()["(app)"]
    assert re.search(
        r"@internal path /api/internal /api/internal/\*\s+handle @internal \{\s+respond 404\s+\}",
        snippet,
    )
    assert snippet.index("handle @internal") < snippet.index("handle @api")


def test_tls_check_route_is_the_one_the_proxy_asks_and_site_address_reaches_the_api():
    from app.api.internal import router

    assert [route.path for route in router.routes] == ["/api/internal/tls-check"]
    assert environment("py")["SITE_ADDRESS"].startswith("${SITE_ADDRESS:?")
    assert "site_address" in AppSettings.model_fields
    for name in (
        "PLATFORM_BASE_DOMAIN",
        "PLATFORM_HOST",
        "TENANT_FALLBACK_SLUG",
        "PLATFORM_ADMIN_USERNAME",
        "PLATFORM_ADMIN_PASSWORD",
    ):
        assert "${" + name + ":-" in environment("py")[name]


def test_deploy_doc_explains_several_shops_on_one_domain():
    text = DEPLOY_DOC.read_text(encoding="utf-8")
    section = text.split("## Several shops on one domain", 1)[1]
    for expected in (
        "| A | `@` | server IP |",
        "| A | `www` | server IP |",
        "| A | `*` | server IP |",
        "PLATFORM_BASE_DOMAIN=savatchi.com",
        "PLATFORM_HOST=admin.savatchi.com",
        "PLATFORM_ADMIN_USERNAME=",
        "PLATFORM_ADMIN_PASSWORD=<at least 12 characters>",
        "https://admin.savatchi.com/platform",
        "https://demo.savatchi.com",
        "docker compose -f docker-compose.prod.yml up -d",
        "50 new certificates",
        "/api/internal/tls-check",
    ):
        assert expected in section


def test_proxy_body_limit_is_not_below_the_largest_api_upload_limit():
    from app.api.upload_limit import UPLOAD_RULES

    assert max(limit for _, limit, _ in UPLOAD_RULES) <= 25 * 1000 * 1000


def test_every_variable_in_compose_and_caddyfile_is_in_the_deploy_reference():
    used = set(COMPOSE_VARIABLE.findall(PROD_COMPOSE.read_text(encoding="utf-8")))
    used |= set(CADDY_VARIABLE.findall(CADDYFILE.read_text(encoding="utf-8")))
    assert {"SITE_ADDRESS", "POSTGRES_PASSWORD", "BACKUP_KEEP_DAYS", "ACME_EMAIL"} <= used
    assert used - documented_variables() == set()


def test_every_container_environment_name_is_in_the_deploy_reference():
    names = {key for body in prod()["services"].values() for key in body.get("environment", {})}
    assert names - documented_variables() == set()


def test_every_app_setting_is_in_the_deploy_reference():
    names = {field.upper() for field in AppSettings.model_fields}
    assert "TRUSTED_PROXY_IPS" in names
    assert names - documented_variables() == set()


def test_every_variable_the_owner_must_set_is_in_env_example():
    example = {
        line.split("=", 1)[0]
        for line in ENV_EXAMPLE.read_text(encoding="utf-8").splitlines()
        if "=" in line
    }
    used = set(COMPOSE_VARIABLE.findall(PROD_COMPOSE.read_text(encoding="utf-8")))
    assert used - example - {"SEED_ON_STARTUP"} == set()


def test_deploy_doc_has_first_deploy_and_update_checklists_with_prod_commands():
    text = DEPLOY_DOC.read_text(encoding="utf-8")
    for heading in (
        "## Environment reference",
        "## First deploy checklist",
        "## Update checklist",
        "### Rollback",
        "## Backup and restore",
    ):
        assert heading in text
    first = text.split("## First deploy checklist", 1)[1].split("## Update checklist", 1)[0]
    update = text.split("## Update checklist", 1)[1].split("## Backup and restore", 1)[0]
    for section in (first, update):
        assert "docker compose -f docker-compose.prod.yml up -d" in section
        assert re.search(r"^1\. ", section, re.MULTILINE)
    assert "getWebhookInfo" in first
    assert "telegram.webapp_url" in first
    assert "git pull" in update
    assert "pg_restore" in text
    assert "openssl rand -hex 32" in text


def test_deploy_doc_names_the_same_webhook_path_and_proxy_address_as_the_files():
    text = DEPLOY_DOC.read_text(encoding="utf-8")
    assert WEBHOOK_PATH in text
    assert proxy_address() in text


def test_verify_script_checks_prod_compose_without_reading_the_real_env_file():
    text = VERIFY_SCRIPT.read_text(encoding="utf-8")
    assert "--env-file /dev/null" in text
    assert "-f docker-compose.prod.yml config -q" in text


def test_dev_compose_still_runs_in_dev_mode_with_published_dev_ports():
    dev = yaml.safe_load(DEV_COMPOSE.read_text(encoding="utf-8"))["services"]
    for name in APP_SERVICES:
        assert dev[name]["environment"]["APP_ENV"] == "dev"
        assert "TELEGRAM_WEBHOOK_URL" not in dev[name]["environment"]
    assert dev["py"]["ports"] == ["8042:8042"]
    assert dev["db"]["ports"] == ["5442:5432"]
