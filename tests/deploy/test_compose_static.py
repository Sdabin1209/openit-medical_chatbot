"""What the install bundle's files say, checked without a Docker daemon: the compose file,
the settings sample and what git ignores. The GPU override's tests render the model with
`docker compose config`, which needs the docker CLI and its compose plugin but no daemon;
they skip without them. What compose makes of the files is test_compose_core.py.
"""

import json
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest

from openit.interfaces.settings import AppSettings
from tests.deploy.compose_support import (
    COMPOSE_FILE,
    ENV_EXAMPLE,
    REQUIRED,
    ROOT,
    TEST_OVERRIDE,
    bundle,
    clean_environment,
)

GPU_OVERRIDE = ROOT / "tests" / "deploy" / "compose.gpu.yaml"

# Not the name of anything else: the volumes and networks carry it from the first install.
PROJECT = "openit-intake"


def _example() -> tuple[dict[str, str], dict[str, str]]:
    """The sample's settings: those to fill in, and the optional ones shown commented."""
    filled_in: dict[str, str] = {}
    optional: dict[str, str] = {}
    for line in ENV_EXAMPLE.read_text(encoding="utf-8").splitlines():
        if found := re.fullmatch(r"(# )?(OPENIT_[A-Z0-9_]+)=(.*)", line):
            (optional if found[1] else filled_in)[found[2]] = found[3]
    return filled_in, optional


def test_the_project_has_its_own_name() -> None:
    compose = COMPOSE_FILE.read_text(encoding="utf-8")
    assert re.search(rf"^name: {PROJECT}$", compose, re.M)


def test_the_sample_names_every_variable_compose_reads() -> None:
    filled_in, optional = _example()
    assert set(filled_in) == set(REQUIRED)
    assert set(filled_in.values()) == {""}, "no value, and so no secret, in the sample"

    compose = COMPOSE_FILE.read_text(encoding="utf-8")
    required = set(re.findall(r"\$\{(OPENIT_[A-Z0-9_]+):\?", compose))
    assert required == set(REQUIRED)
    defaulted = set(re.findall(r"\$\{(OPENIT_[A-Z0-9_]+):-", compose))
    # A name with an empty value under `environment:` passes through only when set.
    passed = set(re.findall(r"^\s+(OPENIT_[A-Z0-9_]+):$", compose, re.M))
    assert defaulted | passed == set(optional)


def test_the_sample_shows_the_defaults_that_apply() -> None:
    _, optional = _example()
    for name, shown in optional.items():
        field = AppSettings.model_fields.get(name.removeprefix("OPENIT_").lower())
        if field is not None:
            assert float(shown) == float(field.default), name
    compose = COMPOSE_FILE.read_text(encoding="utf-8")
    for name, default in re.findall(r"\$\{(OPENIT_[A-Z0-9_]+):-([^}]*)\}", compose):
        if name == "OPENIT_MODELS_DIR":
            # Unset, the weights are in the volume `models`: no value of the setting.
            assert (default, optional[name]) == ("models", "")
            continue
        assert optional[name] == default, name


def test_the_sample_says_how_to_recover_a_failed_first_start() -> None:
    sample = ENV_EXAMPLE.read_text(encoding="utf-8")
    assert f"docker volume rm {PROJECT}_postgres-data" in sample


def test_the_filled_settings_file_cannot_be_committed() -> None:
    ignored = subprocess.run(
        ["git", "check-ignore", "--quiet", ".env"], cwd=ROOT, timeout=30, check=False
    )
    assert ignored.returncode == 0


def _require_compose_cli() -> None:
    """Skip when the docker CLI or its compose plugin is missing (no daemon is needed)."""
    if shutil.which("docker") is None:
        pytest.skip("the docker CLI is not installed")
    probe = subprocess.run(
        ["docker", "compose", "version"],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
        env=clean_environment(),
    )
    if probe.returncode != 0:
        pytest.skip(f"the docker compose plugin is not available: {probe.stderr.strip()}")


def _merged(tmp_path: Path, override: Path | None) -> dict[str, Any]:
    """compose.yaml, with `override` over it unless None, rendered by `docker compose
    config`."""
    _require_compose_cli()
    install = bundle(tmp_path)
    command = ["docker", "compose", "--project-name", install.project]
    command += ["--env-file", str(install.env_file)]
    for file in (COMPOSE_FILE, override):
        if file is not None:
            command += ["--file", str(file)]
    result = subprocess.run(
        [*command, "config", "--format", "json"],
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
        env=clean_environment(),
    )
    assert result.returncode == 0, result.stderr
    model: dict[str, Any] = json.loads(result.stdout)
    return model


def _gpu_model(tmp_path: Path) -> dict[str, Any]:
    """compose.yaml with the GPU override, as the operator on the GPU server runs it."""
    return _merged(tmp_path, GPU_OVERRIDE)


def test_the_gpu_override_publishes_on_the_loopback_only(tmp_path: Path) -> None:
    services = _gpu_model(tmp_path)["services"]

    published = {
        (name, port.get("host_ip"), int(port["published"]), port["target"])
        for name, service in services.items()
        for port in service.get("ports", [])
    }

    assert published == {
        ("proxy", "127.0.0.1", 80, 80),
        ("proxy", "127.0.0.1", 443, 443),
        ("proxy", "127.0.0.1", 8443, 8443),
        ("vllm-a", "127.0.0.1", 8001, 8000),
        ("vllm-b", "127.0.0.1", 8002, 8000),
    }


def test_the_gpu_override_keeps_the_real_model_servers(tmp_path: Path) -> None:
    services = _gpu_model(tmp_path)["services"]
    real = re.search(r"^x-vllm-image: &vllm-image (\S+)$", COMPOSE_FILE.read_text("utf-8"), re.M)
    assert real is not None
    assert real[1].startswith("vllm/vllm-openai:v0.34.0@sha256:")

    for name in ("vllm-a", "vllm-b"):
        assert services[name]["image"] == real[1]


@pytest.mark.parametrize(
    "override", [None, GPU_OVERRIDE, TEST_OVERRIDE], ids=["compose-only", "gpu", "fake-models"]
)
def test_every_service_that_publishes_is_on_a_network_that_is_not_internal(
    tmp_path: Path, override: Path | None
) -> None:
    """Docker publishes nothing for a container whose networks are all `internal: true`:
    the install as it ships (compose.yaml alone) and with each override over it."""
    model = _merged(tmp_path, override)
    internal = {name for name, net in model.get("networks", {}).items() if net.get("internal")}

    for name, service in model["services"].items():
        if service.get("ports"):
            attached = set(service.get("networks", {}))
            assert attached - internal, f"{name} publishes ports but only has internal networks"
