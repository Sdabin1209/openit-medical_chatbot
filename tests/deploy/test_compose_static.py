"""What the install bundle's files say, checked without Docker: the compose file, the
settings sample and what git ignores. What compose makes of them is test_compose_core.py.
"""

import re
import subprocess

from openit.interfaces.settings import AppSettings
from tests.deploy.compose_support import COMPOSE_FILE, ENV_EXAMPLE, REQUIRED, ROOT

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
