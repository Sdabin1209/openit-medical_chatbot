"""The app image (phase 7 part 2, task 2; design §9; carryover "The app container").

Builds the image from the repository's Dockerfile and looks inside it. The test removes
the image and every container it made.
"""

import shutil
import subprocess
from collections.abc import Iterator
from pathlib import Path
from uuid import uuid4

import pytest

from tests.support.docker_probe import docker_unreachable

pytestmark = pytest.mark.integration

_ROOT = Path(__file__).resolve().parents[2]
_TIMEOUT_S = 1800


def _docker(*args: str, timeout: int = 300) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["docker", *args], capture_output=True, text=True, timeout=timeout, check=False
    )


@pytest.fixture(scope="module")
def image() -> Iterator[str]:
    unreachable = docker_unreachable()
    if unreachable is not None:
        pytest.skip(f"the Docker daemon is unreachable: {unreachable}")
    tag = f"openit-app-test:{uuid4().hex[:12]}"
    try:
        built = _docker("build", "--tag", tag, str(_ROOT), timeout=_TIMEOUT_S)
        assert built.returncode == 0, built.stderr[-3000:]
        yield tag
    finally:
        _docker("image", "rm", "--force", tag)


def _run(image: str, *command: str) -> subprocess.CompletedProcess[str]:
    # An entrypoint-free one-off container; --rm removes it.
    return _docker("run", "--rm", "--entrypoint", "", image, *command)


def _sh(image: str, script: str) -> str:
    result = _run(image, "sh", "-c", script)
    assert result.returncode == 0, result.stderr
    return result.stdout


def test_the_build_context_leaves_out_env_files_and_node_modules(tmp_path: Path) -> None:
    """The web stage copies all of web/, and Vite reads a `.env` there into web/dist. The
    certificate folders new-env makes in the repository (tls/, tls-acme/, test-tls/) stay
    out too, as `.env` does."""
    unreachable = docker_unreachable()
    if unreachable is not None:
        pytest.skip(f"the Docker daemon is unreachable: {unreachable}")
    context, sent = tmp_path / "context", tmp_path / "sent"
    context.mkdir()
    shutil.copy(_ROOT / ".dockerignore", context / ".dockerignore")
    left_out = (
        ".env",
        ".env.local",
        "web/.env",
        "web/.env.production",
        "web/src/.env.local",
        "src/openit/.env",
        "node_modules/a.js",
        "web/node_modules/a.js",
        "web/src/node_modules/a.js",
        "tls/tls.key",
        "tls-acme/.well-known/acme-challenge/x",
        "test-tls/tls.key",
    )
    kept = ("web/src/main.ts", "web/src/env.ts", "src/openit/__init__.py")
    for name in (*left_out, *kept):
        (context / name).parent.mkdir(parents=True, exist_ok=True)
        (context / name).write_text("x", encoding="utf-8")
    dockerfile = tmp_path / "Dockerfile"
    dockerfile.write_text("FROM scratch\nCOPY . /\n", encoding="utf-8")

    built = _docker(
        "build", "--file", str(dockerfile), "--output", f"type=local,dest={sent}", str(context)
    )

    assert built.returncode == 0, built.stderr[-3000:]
    found = {path.relative_to(sent).as_posix() for path in sent.rglob("*") if path.is_file()}
    assert found - {".dockerignore"} == set(kept)


def test_runs_as_a_non_root_user(image: str) -> None:
    assert int(_sh(image, "id -u").strip()) != 0


def test_has_no_source_control_tests_dev_tools_or_secrets(image: str) -> None:
    script = (
        "for p in /app/.git /app/tests /app/NoneCommit /app/.env /app/web/node_modules "
        "/app/node_modules /app/.venv/bin/pytest /app/.venv/bin/ruff /app/.venv/bin/mypy "
        "/usr/bin/node /usr/local/bin/node; do [ -e $p ] && echo PRESENT $p; done; echo done"
    )
    assert _sh(image, script).strip() == "done"


def test_admin_command_runs(image: str) -> None:
    result = _run(image, "openit-admin", "--help")
    assert result.returncode == 0, result.stderr
    assert "usage" in result.stdout.lower()


def test_environment_defaults_point_inside_the_image(image: str) -> None:
    env = dict(line.split("=", 1) for line in _sh(image, "env").splitlines() if "=" in line)
    for name in ("OPENIT_WEB_DIR", "OPENIT_QUESTIONNAIRE_DIR", "OPENIT_PROMPTS_DIR"):
        assert env[name].startswith("/app/"), name
        assert _sh(image, f'[ -d "{env[name]}" ] && echo ok').strip() == "ok", name
    assert _sh(image, f'[ -f "{env["OPENIT_WEB_DIR"]}/index.html" ] && echo ok').strip() == "ok"
    assert not any(key.upper().endswith("_PROXY") for key in env)


def test_declares_command_and_healthcheck(image: str) -> None:
    inspected = _docker(
        "image", "inspect", "--format",
        "{{json .Config.Cmd}}|{{json .Config.Healthcheck.Test}}|{{.Config.User}}", image,
    )  # fmt: skip
    assert inspected.returncode == 0, inspected.stderr
    command, health, user = inspected.stdout.strip().split("|")
    assert '"openit-serve"' in command
    assert '"--host"' in command
    assert '"0.0.0.0"' in command
    assert "/healthz" in health
    assert "python3" in health
    assert user not in ("", "0", "root")
