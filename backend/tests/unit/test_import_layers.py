import os
import shutil
import subprocess
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[2]
CORE_ISOLATED = "core is independent of adapters and entry points"
CORE_FRAMEWORK_FREE = "core stays framework free"
API_BOT_INDEPENDENT = "api and bot do not import each other"
ONLY_DB_SQLALCHEMY = "only infra.db imports sqlalchemy"


def run_lint_imports(root: Path) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, "PYTHONPATH": str(root)}
    return subprocess.run(
        ["lint-imports", "--config", str(root / "pyproject.toml"), "--no-cache"],
        cwd=root,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


@pytest.fixture
def backend_copy(tmp_path: Path) -> Path:
    shutil.copytree(BACKEND / "app", tmp_path / "app", ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copy(BACKEND / "pyproject.toml", tmp_path / "pyproject.toml")
    return tmp_path


def test_layer_contracts_pass_on_the_real_tree(backend_copy: Path):
    result = run_lint_imports(backend_copy)
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize(
    ("module_path", "source", "contract"),
    [
        ("app/core/leak.py", "import app.infra.db\n", CORE_ISOLATED),
        ("app/core/leak.py", "from app.api import health\n", CORE_ISOLATED),
        ("app/core/leak.py", "import sqlalchemy\n", CORE_FRAMEWORK_FREE),
        ("app/api/leak.py", "import app.bot\n", API_BOT_INDEPENDENT),
        ("app/bot/leak.py", "import app.api\n", API_BOT_INDEPENDENT),
        ("app/api/leak.py", "import sqlalchemy\n", ONLY_DB_SQLALCHEMY),
    ],
)
def test_deliberate_layer_violation_fails_lint_imports(
    backend_copy: Path, module_path: str, source: str, contract: str
):
    (backend_copy / module_path).write_text(source)
    result = run_lint_imports(backend_copy)
    assert result.returncode != 0
    broken = [line for line in result.stdout.splitlines() if "BROKEN" in line]
    assert any(contract in line for line in broken), result.stdout
