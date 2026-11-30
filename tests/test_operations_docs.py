"""The install and operations documents (docs/operations/) name only what exists: every
setting is one the operator sets (the settings sample, or what compose.yaml reads), every
`deploy/` path is in the repository, every `openit-admin` command and option is in the
command's help (with its required options), every `/opt/openit/` script is a file under
deploy/ that compose.yaml mounts, and the first-admin command carries `--no-deps`
(without it the run applies the realm again).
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


def _unknown_settings(text: str) -> list[str]:
    """The `OPENIT_` names in `text` that are not settings the operator can set: those are
    the sample's lines (filled in or commented) and what compose.yaml reads as `${OPENIT_…`,
    not the names compose gives a container (such as OPENIT_PUBLIC_BASE_URL)."""
    sample = ENV_EXAMPLE.read_text(encoding="utf-8")
    compose = COMPOSE_FILE.read_text(encoding="utf-8")
    defined = set(re.findall(r"^(?:# )?(OPENIT_[A-Z0-9_]+)=", sample, re.MULTILINE))
    defined |= set(re.findall(r"\$\{(OPENIT_[A-Z0-9_]+)", compose))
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
    return unknown


def test_every_setting_named_is_one_the_operator_sets(text: str) -> None:
    assert _unknown_settings(text) == []


def test_a_name_compose_gives_a_container_is_not_a_setting() -> None:
    """compose.yaml sets OPENIT_PUBLIC_BASE_URL in the app from OPENIT_DOMAIN: not .env's."""
    assert _unknown_settings("`OPENIT_PUBLIC_BASE_URL`, `OPENIT_DOMAIN`") == [
        "OPENIT_PUBLIC_BASE_URL"
    ]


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


def _wrong_admin_uses(text: str) -> list[str]:
    """The `openit-admin` commands in `text` that its help does not have, or that lack an
    option the help shows as required."""
    uses = re.findall(r"openit-admin ([a-z]+) ([a-z]+)([^`\n]*)", text)
    wrong = []
    for group, action, rest in uses:
        code, help_text = _admin_help(group, action)
        if code != 0 or not help_text.startswith(f"usage: openit-admin {group} {action}"):
            wrong.append(f"openit-admin {group} {action}")
            continue
        usage = help_text.split("\n\n", 1)[0]
        required = re.findall(r"(?<![\w-])--[a-z][a-z-]*", re.sub(r"\[[^\]]*\]", "", usage))
        for option in required:
            if not re.search(rf"(?<![\w-]){re.escape(option)}(?![\w-])", rest):
                wrong.append(f"openit-admin {group} {action} without {option}")
        for option in re.findall(r"(?<![\w-])--[a-z][a-z-]*", rest):
            if not re.search(rf"(?<![\w-]){re.escape(option)}(?![\w-])", help_text):
                wrong.append(f"openit-admin {group} {action} {option}")
    return wrong


def test_every_openit_admin_command_named_exists(text: str) -> None:
    assert _wrong_admin_uses(text) == []


def test_an_openit_admin_command_without_a_required_option_is_wrong() -> None:
    assert _wrong_admin_uses("`openit-admin keys revoke`") != []
    assert _wrong_admin_uses("`openit-admin keys revoke --owner <ID>`") == []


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


def _first_admin_without_no_deps(text: str) -> tuple[int, list[str]]:
    """How many commands in `text` run first-admin.sh through compose, and those of them
    without `--no-deps`."""
    joined = re.sub(r"\\\n[ \t]*", " ", text)  # a command continued with a backslash
    commands = [
        line
        for line in joined.splitlines()
        if "first-admin.sh" in line and "docker compose" in line
    ]
    without = [line for line in commands if "run --rm --no-deps keycloak-master " not in line]
    return len(commands), without


def test_the_first_admin_command_never_runs_the_realm_apply() -> None:
    count, without = _first_admin_without_no_deps("\n".join(_text(doc) for doc in DOCS))
    assert count > 0, "the first-admin command is not given"
    assert without == []


def test_a_first_admin_command_on_two_lines_is_checked_too() -> None:
    text = "docker compose run --rm \\\n  keycloak-master /opt/openit/first-admin.sh x\n"
    assert _first_admin_without_no_deps(text)[1] != []


def test_no_path_outside_the_repository(text: str) -> None:
    assert re.findall(r"/home/[^\s`]*", text) == []


def _hook_reload() -> str:
    """The command deploy/tls-renewed.sh runs to have the proxy read a new certificate."""
    script = (ROOT / "deploy" / "tls-renewed.sh").read_text(encoding="utf-8")
    found = re.search(r'^readonly RELOAD="([^"]+)"$', script, re.MULTILINE)
    assert found is not None, "deploy/tls-renewed.sh names no RELOAD command"
    return found.group(1)


# The line deploy/new-env.sh prod prints (with the folder, the names and the hook filled in).
_CERTBOT_LINE = re.compile(
    r"sudo certbot certonly --webroot -w \S+ -d \S+ -d \S+ --deploy-hook \S*/deploy/tls-renewed\.sh"
)


def test_the_certificate_steps_are_the_ones_the_scripts_run() -> None:
    """The install document gives the certbot line deploy/new-env.sh prints; a certificate
    reaches the proxy by the reload the renewal hook runs, never by stopping or making the
    proxy again; the runbook checks the renewal without changing anything (ADR 0019)."""
    install, runbook = (_text(doc) for doc in DOCS)
    new_env = (ROOT / "deploy" / "new-env.sh").read_text(encoding="utf-8")
    assert "printf '  sudo certbot certonly --webroot -w %q -d %s -d %s --deploy-hook %q" in (
        new_env
    )
    assert _CERTBOT_LINE.search(install), "install.md gives no certbot line"
    reload = _hook_reload()
    assert reload in install and reload in runbook
    # The old renewal: a hook stopping the proxy for certbot --standalone, then making it again.
    for stale in ("standalone", "&& docker compose stop proxy", "--force-recreate proxy"):
        assert stale not in install + runbook, stale
    assert "sudo certbot renew --dry-run" in runbook
