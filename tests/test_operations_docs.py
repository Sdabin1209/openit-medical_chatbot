"""The install and operations documents (docs/operations/) name only what exists: every
setting is in the settings sample or compose.yaml, every `deploy/` path is in the
repository, every `openit-admin` command and option is in the command's help, every
`/opt/openit/` script is a file under deploy/ that compose.yaml mounts, and the first-admin
command carries `--no-deps` (without it the run applies the realm again).
"""

import contextlib
import io
import re
from pathlib import Path

import pytest

from openit.interfaces.admin import main as admin_main

ROOT = Path(__file__).resolve().parents[1]
DOCS = [ROOT / "docs" / "operations" / name for name in ("install.md", "runbook.md")]
ENV_EXAMPLE = ROOT / "deploy" / "openit.env.example"
COMPOSE_FILE = ROOT / "compose.yaml"

# Settings that a host script the documents tell the operator to run reads itself, outside
# compose: the name and the script that reads it.
HOST_SCRIPT_SETTINGS = {"OPENIT_RELEASE_CHECK_CACHE": "deploy/release-check.sh"}
# Names only the tests use; an operator document must not offer them.
TEST_ONLY = ("OPENIT_RESTORE_TEST_COMPOSE_ENV", "OPENIT_TEST_")


def _text(doc: Path) -> str:
    assert doc.is_file(), f"{doc.relative_to(ROOT)} is missing"
    return doc.read_text(encoding="utf-8")


@pytest.fixture(params=DOCS, ids=lambda doc: doc.name)
def text(request: pytest.FixtureRequest) -> str:
    doc: Path = request.param
    return _text(doc)


def test_both_documents_exist_and_say_something() -> None:
    for doc in DOCS:
        assert len(_text(doc).strip()) > 1000, doc.name


def test_the_documents_name_settings_paths_commands_and_scripts() -> None:
    """So that the checks below have something to check."""
    both = "\n".join(_text(doc) for doc in DOCS)
    for pattern in (r"OPENIT_[A-Z]", r"deploy/\w", r"openit-admin [a-z]+ [a-z]", r"/opt/openit/\w"):
        assert re.search(pattern, both), pattern


def test_every_setting_named_is_in_the_sample_or_compose(text: str) -> None:
    known = ENV_EXAMPLE.read_text(encoding="utf-8") + COMPOSE_FILE.read_text(encoding="utf-8")
    defined = set(re.findall(r"OPENIT_[A-Z0-9_]*[A-Z0-9]", known))
    named = set(re.findall(r"OPENIT_[A-Z0-9_]+", text))
    unknown = []
    for name in sorted(named):
        if any(name.startswith(prefix) for prefix in TEST_ONLY):
            unknown.append(f"{name} (tests only)")
        elif name.endswith("_"):  # a group, as in "the three OPENIT_HF_ settings"
            if not any(full.startswith(name) for full in defined):
                unknown.append(name)
        elif name in HOST_SCRIPT_SETTINGS:
            script = ROOT / HOST_SCRIPT_SETTINGS[name]
            if name not in script.read_text(encoding="utf-8"):
                unknown.append(f"{name} (not read by {HOST_SCRIPT_SETTINGS[name]})")
        elif name not in defined:
            unknown.append(name)
    assert unknown == []


def test_every_deploy_path_named_exists(text: str) -> None:
    paths = {
        found.rstrip(".,:;)") for found in re.findall(r"(?<![\w/.-])deploy/[A-Za-z0-9_./-]*", text)
    }
    missing = sorted(path for path in paths if not (ROOT / path).exists())
    assert missing == []


def _admin_help(*words: str) -> tuple[int, str]:
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
        code = admin_main([*words, "--help"])
    return code, out.getvalue()


def test_every_openit_admin_command_named_exists(text: str) -> None:
    uses = re.findall(r"openit-admin ([a-z]+) ([a-z]+)([^`\n]*)", text)
    wrong = []
    for group, action, rest in uses:
        code, help_text = _admin_help(group, action)
        if code != 0 or not help_text.startswith(f"usage: openit-admin {group} {action}"):
            wrong.append(f"openit-admin {group} {action}")
            continue
        for option in re.findall(r"(?<![\w-])--[a-z][a-z-]*", rest):
            if not re.search(rf"(?<![\w-]){re.escape(option)}(?![\w-])", help_text):
                wrong.append(f"openit-admin {group} {action} {option}")
    assert wrong == []


def test_every_script_in_a_container_is_a_mounted_deploy_file(text: str) -> None:
    compose = COMPOSE_FILE.read_text(encoding="utf-8")
    names = set(re.findall(r"/opt/openit/([A-Za-z0-9_.-]+)", text))
    wrong = []
    for name in sorted(names):
        sources = [path for path in (ROOT / "deploy").rglob(name) if path.is_file()]
        mounted = re.search(
            rf"- \./(deploy/[A-Za-z0-9_./-]+):/opt/openit/{re.escape(name)}:ro", compose
        )
        if len(sources) != 1 or mounted is None:
            wrong.append(f"{name}: {len(sources)} file(s) under deploy/, mounted: {bool(mounted)}")
        elif mounted.group(1) != sources[0].relative_to(ROOT).as_posix():
            wrong.append(f"{name}: compose mounts {mounted.group(1)}")
    assert wrong == []


def test_the_first_admin_command_never_runs_the_realm_apply() -> None:
    lines = [
        line
        for doc in DOCS
        for line in _text(doc).splitlines()
        if "first-admin.sh" in line and "docker compose" in line
    ]
    assert lines, "the first-admin command is not given"
    without = [line for line in lines if "run --rm --no-deps keycloak-master " not in line]
    assert without == []


def test_no_path_outside_the_repository(text: str) -> None:
    assert re.findall(r"/home/[^\s`]*", text) == []
