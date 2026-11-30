"""Restoring both databases from one backup round (phase 7 part 3, Q27): deploy/restore.sh.

`deploy/restore.sh <round> [--yes]` checks the round, asks (unless `--yes`), stops the
proxy, the app, Keycloak and the backup service, drops and makes again both databases
with their owners and init.sh's privileges, restores them with pg_restore in the backup
service's image, starts the bundle with the update command and prints the `keys sweep`
listing.

The first part runs the script against a stand-in `docker` that records what it is asked
to do, so the order, the refusals and the exit codes are pinned without containers. The
second runs it on one whole bundle: a patient, a questionnaire with answers and an API
key, a round, a change, and the restore.
"""

import os
import pty
import re
import select
import subprocess
import time
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final
from uuid import uuid4

import httpx
import pytest

from tests.deploy.compose_support import (
    COMPOSE_FILE,
    LONG_RUNNING,
    ONE_SHOT,
    ROOT,
    TEST_OVERRIDE,
    Bundle,
    bundle,
    clean_environment,
)
from tests.deploy.proxy_support import APP, REALM_URL, Operator, Proxy, web_login
from tests.support.docker_probe import docker_unreachable

SCRIPT: Final = ROOT / "deploy" / "restore.sh"
ROUND: Final = "20261130-030000"
UPDATE: Final = "compose up -d --build --force-recreate"
SWEEP: Final = "compose exec -T app openit-admin keys sweep"
STOPS: Final = tuple(f"compose stop {name}" for name in ("proxy", "app", "keycloak", "backup"))
_IN_BACKUP: Final = "compose run --rm --no-deps -T --entrypoint bash backup -c"
CHECK: Final = f"{_IN_BACKUP} check_round {ROUND}"
RESTORE: Final = f"{_IN_BACKUP} restore_databases {ROUND}"
# The project name it shows, read without the settings' values; what was running.
CONFIG: Final = "compose config --no-interpolate --format yaml"
RUNNING: Final = "compose ps --services --status running"
BACK: Final = "compose up -d --no-deps proxy app keycloak backup"
ASKED: Final = [CHECK, CONFIG]
STOPPING: Final = [*ASKED, RUNNING, *STOPS]
WHOLE: Final = [*STOPPING, RESTORE, UPDATE, SWEEP]
# The switch that lets the tests point it at their own install (see the script).
TEST_SWITCH: Final = "OPENIT_RESTORE_TEST_COMPOSE_ENV"
SWEEP_LINE: Final = "database knows 1 of 1 key client(s); 0 without a row"

EXIT_USAGE: Final = 2
EXIT_NO_ROUND: Final = 3
EXIT_NOT_CONFIRMED: Final = 4
EXIT_NOT_RESTORED: Final = 5
EXIT_DROPPED: Final = 6
EXIT_NOT_STARTED: Final = 7


# --- The script against a stand-in docker -----------------------------------------------------

# Records each call, without the long script it hands to bash, and answers as told by
# FAKE_* variables.
_FAKE_DOCKER: Final = r"""#!/bin/bash
words=()
for arg in "$@"; do
    [[ $arg == *$'\n'* || ${#arg} -gt 200 ]] || words+=("$arg")
done
line="${words[*]}"
echo "$line" >>"$FAKE_LOG"
echo "$PWD" >"$FAKE_LOG.cwd"
case $line in
"compose config --no-interpolate --format yaml")
    printf 'name: openit-intake\nservices:\n' ;;
"compose ps --services --status running")
    printf '%b' "${FAKE_RUNNING-proxy\nvllm-a\napp\nkeycloak\npostgres\nbackup\n}"
    exit "${FAKE_PS:-0}" ;;
*" check_round "*)
    echo "openit.dump 1000 bytes, made 2026-11-30 03:00:01 KST"
    echo "keycloak.dump 2000 bytes, made 2026-11-30 03:00:02 KST"
    exit "${FAKE_CHECK:-0}" ;;
*" restore_databases "*) exit "${FAKE_RESTORE:-0}" ;;
"compose stop ${FAKE_STOP_FAILS:-none}") exit 1 ;;
"compose up "*) exit "${FAKE_UP:-0}" ;;
*" keys sweep")
    echo "database knows 1 of 1 key client(s); 0 without a row"
    exit "${FAKE_SWEEP:-0}" ;;
esac
"""


@dataclass(frozen=True)
class Run:
    returncode: int
    output: str
    calls: list[str]


def _fake_bin(directory: Path) -> Path:
    bin_dir = directory / "bin"
    bin_dir.mkdir(exist_ok=True)
    docker = bin_dir / "docker"
    docker.write_text(_FAKE_DOCKER, encoding="utf-8")
    docker.chmod(0o755)
    return bin_dir


def _fake_env(directory: Path, fake: Mapping[str, str]) -> dict[str, str]:
    return {
        **clean_environment(),
        "PATH": f"{_fake_bin(directory)}:/usr/bin:/bin",
        "FAKE_LOG": str(directory / "calls"),
        **fake,
    }


def _calls(directory: Path) -> list[str]:
    log = directory / "calls"
    return log.read_text(encoding="utf-8").splitlines() if log.exists() else []


def _restore(
    directory: Path, *args: str, fake: Mapping[str, str] | None = None, cwd: Path = ROOT
) -> Run:
    """The script with stdin not a terminal; standard error and output together."""
    result = subprocess.run(
        [str(SCRIPT), *args],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        timeout=60,
        check=False,
        cwd=cwd,
        env=_fake_env(directory, fake or {}),
    )
    return Run(result.returncode, result.stdout, _calls(directory))


def _on_a_terminal(
    args: Sequence[str], answer: bytes, env: Mapping[str, str], timeout: float = 60.0
) -> tuple[int, str]:
    """The script with a terminal on stdin that types `answer` once it is asked."""
    leader, follower = pty.openpty()
    process = subprocess.Popen(
        [str(SCRIPT), *args],
        stdin=follower,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        cwd=ROOT,
        env=dict(env),
    )
    os.close(follower)
    try:
        assert process.stdout is not None
        output = b""
        deadline = time.monotonic() + timeout
        while b"Type yes" not in output and process.poll() is None:
            assert time.monotonic() < deadline, output.decode(errors="replace")
            ready, _, _ = select.select([process.stdout], [], [], 1.0)
            if ready:
                output += os.read(process.stdout.fileno(), 65536)
        os.write(leader, answer)
        rest, _ = process.communicate(timeout=timeout)
        return process.returncode, (output + rest).decode(errors="replace")
    finally:
        os.close(leader)
        if process.poll() is None:
            process.kill()
            process.wait()


def test_the_script_is_executable_in_the_repository() -> None:
    staged = subprocess.run(
        ["git", "ls-files", "--stage", "--", str(SCRIPT.relative_to(ROOT))],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=30,
        check=True,
    )
    assert staged.stdout.split()[:1] == ["100755"], staged.stdout


def test_the_script_puts_no_password_on_a_command_line_and_reads_no_settings_file() -> None:
    """pg_restore and psql read PGPASSWORD from the environment compose gives the backup
    service; the script itself never opens .env."""
    text = SCRIPT.read_text(encoding="utf-8")
    code = "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("#"))
    assert not re.search(r"PGPASSWORD=|password=|--password|\s-W\b|\.env\b", code, re.I)
    assert text.count("--no-password") >= 2
    assert "set -x" not in text


@pytest.mark.parametrize(
    "args",
    [
        [],
        ["--yes"],
        [ROUND, ROUND],
        [ROUND, "--yes", "--yes"],
        ["--force", ROUND],
        [ROUND, "-y"],
    ],
)
def test_wrong_arguments_are_refused_before_anything(tmp_path: Path, args: list[str]) -> None:
    run = _restore(tmp_path, *args)
    assert (run.returncode, run.calls) == (EXIT_USAGE, []), run.output
    assert "usage: deploy/restore.sh <round> [--yes]" in run.output


@pytest.mark.parametrize(
    "name",
    [
        f".{ROUND}.partial",
        "20261130-03000",
        "20261130-0300000",
        f"../{ROUND}",
        f"{ROUND}/",
        f"{ROUND}/..",
        "20261130_030000",
        "latest",
        "٢٠٢٦١١٣٠-٠٣٠٠٠٠",
        "",
    ],
)
def test_a_name_that_is_no_round_name_is_refused_before_anything(tmp_path: Path, name: str) -> None:
    run = _restore(tmp_path, name, "--yes")
    assert (run.returncode, run.calls) == (EXIT_USAGE, []), run.output
    assert "YYYYMMDD-HHMMSS" in run.output


def test_a_round_the_check_refuses_stops_nothing(tmp_path: Path) -> None:
    """check_round itself says why (the bundle tests below)."""
    run = _restore(tmp_path, ROUND, "--yes", fake={"FAKE_CHECK": "3"})
    assert (run.returncode, run.calls) == (EXIT_NO_ROUND, [CHECK]), run.output
    assert "could not be checked" not in run.output


def test_a_check_that_cannot_run_stops_nothing(tmp_path: Path) -> None:
    run = _restore(tmp_path, ROUND, "--yes", fake={"FAKE_CHECK": "1"})
    assert (run.returncode, run.calls) == (EXIT_NO_ROUND, [CHECK]), run.output
    assert "nothing was changed" in run.output


def test_without_a_terminal_and_without_yes_it_stops_nothing(tmp_path: Path) -> None:
    run = _restore(tmp_path, ROUND)
    assert (run.returncode, run.calls) == (EXIT_NOT_CONFIRMED, ASKED), run.output
    assert "--yes" in run.output and "nothing was changed" in run.output


@pytest.mark.parametrize("answer", [b"no\n", b"y\n", b"YES\n", b"\n", b"\x04"])
def test_an_answer_other_than_yes_stops_nothing(tmp_path: Path, answer: bytes) -> None:
    status, output = _on_a_terminal([ROUND], answer, _fake_env(tmp_path, {}))
    assert (status, _calls(tmp_path)) == (EXIT_NOT_CONFIRMED, ASKED), output
    # What it would replace: the round, its two dumps, the install and the two databases.
    for shown in (ROUND, "openit.dump 1000 bytes", "keycloak.dump 2000 bytes", "openit-intake"):
        assert shown in output, output
    assert re.search(r"\bopenit\b.*\n.*\bkeycloak\b", output), output
    assert "nothing was changed" in output


def test_yes_at_the_terminal_restores(tmp_path: Path) -> None:
    status, output = _on_a_terminal([ROUND], b"yes\n", _fake_env(tmp_path, {}))
    assert (status, _calls(tmp_path)) == (0, WHOLE), output


def test_it_stops_what_writes_before_it_restores_then_starts_and_lists(tmp_path: Path) -> None:
    """The proxy first, so no request reaches the app; the backup service too, so no round
    is taken of a half-restored database. The update command, then the listing only."""
    run = _restore(tmp_path, ROUND, "--yes")
    assert (run.returncode, run.calls) == (0, WHOLE), run.output
    assert SWEEP_LINE in run.output
    assert "--delete" not in "".join(run.calls)


def test_it_works_on_the_install_of_its_repository_from_anywhere(tmp_path: Path) -> None:
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    run = _restore(tmp_path, ROUND, "--yes", cwd=elsewhere)
    assert run.returncode == 0, run.output
    assert (tmp_path / "calls.cwd").read_text(encoding="utf-8").strip() == str(ROOT)
    assert str(ROOT) in run.output  # Shown with what it replaces.


@pytest.mark.parametrize("service", ["proxy", "app", "keycloak", "backup"])
def test_a_stop_that_fails_restores_nothing_and_starts_the_bundle_again(
    tmp_path: Path, service: str
) -> None:
    run = _restore(tmp_path, ROUND, "--yes", fake={"FAKE_STOP_FAILS": service})
    stopped = STOPS[: STOPS.index(f"compose stop {service}") + 1]
    assert (run.returncode, run.calls) == (
        EXIT_NOT_RESTORED,
        [*ASKED, RUNNING, *stopped, BACK],
    )
    assert "no database was touched" in run.output


def test_a_refusal_before_the_drop_starts_again_what_was_serving(tmp_path: Path) -> None:
    """Only what was running, as it was: no build, no new containers, no one-shot."""
    run = _restore(tmp_path, ROUND, "--yes", fake={"FAKE_RESTORE": "5"})
    assert (run.returncode, run.calls) == (EXIT_NOT_RESTORED, [*STOPPING, RESTORE, BACK])
    assert "no database was touched" in run.output


def test_a_refusal_after_a_failed_restore_starts_nothing(tmp_path: Path) -> None:
    """The rerun that exit 6 asks for: the databases may be empty, so nothing may start on
    them, and it does not claim they are untouched."""
    run = _restore(tmp_path, ROUND, "--yes", fake={"FAKE_RESTORE": "5", "FAKE_RUNNING": ""})
    assert (run.returncode, run.calls) == (EXIT_NOT_RESTORED, [*STOPPING, RESTORE]), run.output
    assert "no database was touched" not in run.output
    assert "dropped no database" in run.output and "stay stopped" in run.output


def test_a_refusal_starts_again_only_what_was_running(tmp_path: Path) -> None:
    run = _restore(
        tmp_path, ROUND, "--yes", fake={"FAKE_RESTORE": "5", "FAKE_RUNNING": "postgres\nbackup\n"}
    )
    assert (run.returncode, run.calls) == (
        EXIT_NOT_RESTORED,
        [*STOPPING, RESTORE, "compose up -d --no-deps backup"],
    )
    assert "no database was touched" not in run.output
    assert "dropped no database" in run.output


def test_a_failed_listing_of_what_runs_stops_nothing(tmp_path: Path) -> None:
    run = _restore(tmp_path, ROUND, "--yes", fake={"FAKE_PS": "1"})
    assert (run.returncode, run.calls) == (EXIT_NOT_RESTORED, [*ASKED, RUNNING]), run.output
    assert "nothing was changed" in run.output


@pytest.mark.parametrize("name", ["COMPOSE_PROJECT_NAME", "COMPOSE_FILE", "COMPOSE_ENV_FILES"])
def test_compose_settings_in_the_environment_are_refused(tmp_path: Path, name: str) -> None:
    """They would point it at another install than the one of its repository."""
    run = _restore(tmp_path, ROUND, "--yes", fake={name: "elsewhere"})
    assert (run.returncode, run.calls) == (EXIT_USAGE, []), run.output
    assert name in run.output and "nothing was changed" in run.output


def test_the_test_switch_lets_compose_settings_through(tmp_path: Path) -> None:
    run = _restore(tmp_path, ROUND, "--yes", fake={"COMPOSE_PROJECT_NAME": "x", TEST_SWITCH: "yes"})
    assert (run.returncode, run.calls) == (0, WHOLE), run.output


@pytest.mark.parametrize("status", ["6", "1", "125", "137"])
def test_a_failure_after_the_restore_began_says_the_databases_may_be_empty(
    tmp_path: Path, status: str
) -> None:
    """The bundle stays stopped: on an empty database the app would make new tables and
    Keycloak a new master realm."""
    run = _restore(tmp_path, ROUND, "--yes", fake={"FAKE_RESTORE": status})
    assert (run.returncode, run.calls) == (EXIT_DROPPED, [*STOPPING, RESTORE]), run.output
    assert "empty or partial" in run.output
    assert f"deploy/restore.sh {ROUND} --yes" in run.output


def test_a_bundle_that_does_not_start_again_is_reported(tmp_path: Path) -> None:
    run = _restore(tmp_path, ROUND, "--yes", fake={"FAKE_UP": "1"})
    assert (run.returncode, run.calls) == (EXIT_NOT_STARTED, [*STOPPING, RESTORE, UPDATE])
    assert "were restored" in run.output and "docker compose up -d --build --force-recreate" in (
        run.output
    )


def test_a_listing_that_fails_is_reported(tmp_path: Path) -> None:
    run = _restore(tmp_path, ROUND, "--yes", fake={"FAKE_SWEEP": "3"})
    assert (run.returncode, run.calls) == (EXIT_NOT_STARTED, WHOLE)
    assert "were restored" in run.output and "openit-admin keys sweep" in run.output


# --- Its functions for the backup image, sourced with stand-ins -------------------------------


def _sourced(body: str) -> subprocess.CompletedProcess[str]:
    """`body` in a bash that has sourced the script (which then runs nothing itself)."""
    return subprocess.run(
        ["bash", "-c", f'source "$1" && {body}', "bash", str(SCRIPT)],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
        env={"PATH": "/usr/bin:/bin"},
    )


def _in_image(body: str) -> subprocess.CompletedProcess[str]:
    """`body` after the script's functions for the backup image, as they reach it: written
    out by `backup_image_script` and read again by a new bash (no PostgreSQL here)."""
    return subprocess.run(
        [
            "bash",
            "-c",
            r'''source "$1" && exec bash -c "$(backup_image_script)"$'\n'"$2"''',
            "bash",
            str(SCRIPT),
            body,
        ],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
        env={"PATH": "/usr/bin:/bin"},
    )


_REOPEN: Final = (
    "ALTER DATABASE openit WITH ALLOW_CONNECTIONS true; "
    "ALTER DATABASE keycloak WITH ALLOW_CONNECTIONS true;"
)


def test_sourced_it_runs_nothing() -> None:
    result = _sourced("echo sourced")
    assert (result.returncode, result.stdout, result.stderr) == (0, "sourced\n", "")


def test_databases_it_could_not_open_again_are_reported_with_the_sql() -> None:
    result = _in_image(
        "psql() { cat >/dev/null; return 2; }; closed=yes dropping=no; "
        "trap restore_ended EXIT; false"
    )
    assert result.returncode == EXIT_NOT_RESTORED, result.stderr
    assert _REOPEN in result.stderr and "docker compose exec postgres psql" in result.stderr


def test_databases_opened_again_are_not_reported() -> None:
    result = _in_image(
        "psql() { cat >/dev/null; }; closed=yes dropping=no; trap restore_ended EXIT; false"
    )
    assert result.returncode == EXIT_NOT_RESTORED, result.stderr
    assert "ALLOW_CONNECTIONS" not in result.stderr


def test_databases_it_never_closed_are_left_alone() -> None:
    """A restore that refused before closing (another one holds the lock) must not open
    the databases that one has closed."""
    result = _in_image(
        "psql() { echo called; }; closed=no dropping=no; trap restore_ended EXIT; false"
    )
    assert (result.returncode, result.stdout) == (EXIT_NOT_RESTORED, "")


def test_after_the_drop_it_ends_with_6() -> None:
    result = _in_image("closed=yes dropping=yes; trap restore_ended EXIT; false")
    assert result.returncode == EXIT_DROPPED


def test_the_wait_for_postgresql_is_bounded() -> None:
    """At most 12 tries of at most 5 s each, 5 s apart: under 2 minutes."""
    result = _in_image(
        'pg_isready() { echo "$*"; return 2; }; sleep() { echo "sleep $*"; }; wait_for_postgres'
    )
    assert result.returncode != 0
    assert result.stdout.splitlines() == [
        *(["--quiet --timeout=5", "sleep 5"] * 11),
        "--quiet --timeout=5",
    ]
    assert "does not answer within 2 minutes" in result.stderr


def test_the_wait_for_postgresql_ends_when_it_answers() -> None:
    result = _in_image("pg_isready() { return 0; }; sleep() { echo slept; }; wait_for_postgres")
    assert (result.returncode, result.stdout) == (0, "")


# --- The script on a bundle -------------------------------------------------------------------

_SETTLE_TIMEOUT_S: Final = 600
_RESTORE_TIMEOUT_S: Final = 1800
_ANSWERS: Final = ("아니요, 진단받은 적 없습니다.", "그것도 아닙니다.")

# Who owns what and who may use it, in the cluster and in each database: what init.sh,
# the migrations and Keycloak made.
_DATABASES_SQL: Final = """
SELECT datname, pg_get_userbyid(datdba), coalesce(datacl::text, '-'), datallowconn,
       datconnlimit, pg_encoding_to_char(encoding), datcollate, datctype
FROM pg_database ORDER BY datname
"""
_OBJECTS_SQL: Final = """
SELECT 'schema', nspname, pg_get_userbyid(nspowner), coalesce(nspacl::text, '-')
FROM pg_namespace WHERE nspname !~ '^pg_' AND nspname <> 'information_schema'
UNION ALL
SELECT 'relation ' || c.relkind::text, n.nspname || '.' || c.relname, pg_get_userbyid(c.relowner),
       coalesce(c.relacl::text, '-')
FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE n.nspname !~ '^pg_' AND n.nspname <> 'information_schema'
UNION ALL
SELECT 'function', n.nspname || '.' || p.proname, pg_get_userbyid(p.proowner),
       coalesce(p.proacl::text, '-')
FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace
WHERE n.nspname !~ '^pg_' AND n.nspname <> 'information_schema'
UNION ALL
SELECT 'type', n.nspname || '.' || t.typname, pg_get_userbyid(t.typowner),
       coalesce(t.typacl::text, '-')
FROM pg_type t JOIN pg_namespace n ON n.oid = t.typnamespace
WHERE n.nspname !~ '^pg_' AND n.nspname <> 'information_schema'
UNION ALL
SELECT 'default acl', coalesce(defaclnamespace::regnamespace::text, '-'),
       pg_get_userbyid(defaclrole), defaclacl::text FROM pg_default_acl
UNION ALL
SELECT 'extension', extname, pg_get_userbyid(extowner), extversion FROM pg_extension
ORDER BY 1, 2
"""


# Both databases take connections again (template0 never does).
_OPEN_AGAIN: Final = (
    "SELECT bool_and(datallowconn) FROM pg_database WHERE datname IN ('openit', 'keycloak')"
)


def _require_docker() -> None:
    unreachable = docker_unreachable()
    if unreachable is not None:
        pytest.skip(f"the Docker daemon is unreachable: {unreachable}")


def _compose_env(install: Bundle) -> dict[str, str]:
    """What points `docker compose` in the script at the test's install: its project
    name, its settings file and the test override (the same files Bundle.compose uses)."""
    return {
        **clean_environment(),
        "COMPOSE_PROJECT_NAME": install.project,
        "COMPOSE_ENV_FILES": str(install.env_file),
        "COMPOSE_FILE": f"{COMPOSE_FILE}:{TEST_OVERRIDE}",
        TEST_SWITCH: "yes",
    }


def _restore_on(install: Bundle, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [str(SCRIPT), *args],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=_RESTORE_TIMEOUT_S,
        check=False,
        cwd=ROOT,
        env=_compose_env(install),
    )


def _psql(install: Bundle, database: str, sql: str) -> str:
    return install.exec(
        "postgres", "psql", "-X", "-v", "ON_ERROR_STOP=1", "-U", "postgres", "-d", database,
        "-At", "-c", sql,
    ).stdout  # fmt: skip


def _catalog(install: Bundle) -> dict[str, str]:
    return {
        "cluster": _psql(install, "postgres", _DATABASES_SQL),
        **{database: _psql(install, database, _OBJECTS_SQL) for database in ("openit", "keycloak")},
    }


def _in_backups(install: Bundle, script: str, *args: str) -> str:
    """A shell script as root in a new container of the backup service (the running one
    may be stopped by a restore)."""
    return install.compose(
        "run", "--rm", "--no-deps", "-T", "--entrypoint", "sh", "backup", "-c", script, "sh",
        *args,
    ).stdout  # fmt: skip


def _backup_now(install: Bundle) -> str:
    made = install.exec("backup", "/opt/openit/backup.sh", "now")
    name = made.stdout.strip()
    assert re.fullmatch(r"[0-9]{8}-[0-9]{6}", name), made
    return name


def _settled(install: Bundle) -> bool:
    containers = install.containers()
    running = all(
        containers[n]["State"].get("Health", {}).get("Status") == "healthy" for n in LONG_RUNNING
    )
    done = all(
        (containers[n]["State"]["Status"], containers[n]["State"]["ExitCode"]) == ("exited", 0)
        for n in ONE_SHOT
    )
    return running and done


def _wait_settled(install: Bundle) -> None:
    deadline = time.monotonic() + _SETTLE_TIMEOUT_S
    while not _settled(install):
        assert time.monotonic() < deadline, install.logs()
        time.sleep(2.0)


def _ids(install: Bundle) -> dict[str, tuple[str, str]]:
    return {
        name: (entry["Id"], entry["State"]["Status"])
        for name, entry in install.containers().items()
    }


@dataclass(frozen=True)
class Patient:
    client: httpx.Client
    csrf: dict[str, str]
    session_id: str

    def turn(self, utterance: str | None) -> None:
        url = f"{APP}/account/sessions/{self.session_id}/turns"
        with self.client.stream(
            "POST", url, json={"utterance": utterance}, headers=self.csrf
        ) as response:
            assert response.status_code == 200, response.read()
            events = [line for line in response.iter_lines() if line.startswith("event:")]
        assert events[-1] == "event: done", events


@dataclass(frozen=True)
class Key:
    client_id: str
    secret: str


def _token(proxy: Proxy, key: Key) -> httpx.Response:
    with proxy.client() as client:
        return client.post(
            f"{REALM_URL}/protocol/openid-connect/token",
            data={"grant_type": "client_credentials"},
            auth=(key.client_id, key.secret),
        )


def _read_with(proxy: Proxy, key: Key) -> dict[str, Any]:
    """The patient's questionnaire as a program with the key reads it."""
    token = _token(proxy, key)
    assert token.status_code == 200, token.text
    bearer = {"Authorization": f"Bearer {token.json()['access_token']}"}
    with proxy.client() as client:

        def read(path: str) -> Any:
            response = client.get(f"{APP}/api/v1/{path}", headers=bearer)
            assert response.status_code == 200, (path, response.text)
            return response.json()

        [session] = read("sessions")
        one = f"sessions/{session['id']}"
        return {
            "session": session,
            "messages": read(f"{one}/messages"),
            "questionnaire": read(f"{one}/questionnaire"),
        }


@pytest.fixture(scope="module")
def running(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Bundle]:
    _require_docker()
    with bundle(tmp_path_factory.mktemp("restore")) as install:
        install.up()
        yield install


@dataclass(frozen=True)
class Story:
    """What the module's patient has: a questionnaire with one answer and one key."""

    patient: Patient
    key: Key
    data: dict[str, Any]


@pytest.fixture(scope="module")
def story(running: Bundle) -> Iterator[Story]:
    proxy = Proxy(running)
    with proxy.client() as admin_client, proxy.client() as client:
        operator = Operator(admin_client, running.values["OPENIT_KEYCLOAK_CONFIG_SECRET"])
        username = f"patient-{uuid4().hex[:12]}"
        operator.patient(username)
        web_login(client, username)
        csrf = {"X-CSRF-Token": client.get(f"{APP}/auth/session").json()["csrf_token"]}
        created = client.post(f"{APP}/account/sessions", headers=csrf)
        assert created.status_code == 201, created.text
        patient = Patient(client, csrf, created.json()["id"])
        patient.turn(None)
        patient.turn(_ANSWERS[0])
        issued = client.post(f"{APP}/account/api-keys", json={"label": "monitor"}, headers=csrf)
        assert issued.status_code == 201, issued.text
        key = Key(issued.json()["client_id"], issued.json()["secret"])
        data = _read_with(proxy, key)
        assert [m["utterance"] for m in data["messages"]] == [None, _ANSWERS[0]]
        yield Story(patient, key, data)


def _assert_unchanged(install: Bundle, before: dict[str, tuple[str, str]], key: Key) -> None:
    """The same containers, still running, and the data as it was."""
    assert _ids(install) == before
    assert _token(Proxy(install), key).status_code == 200


@pytest.mark.integration
def test_a_missing_round_changes_nothing(running: Bundle, story: Story) -> None:
    before = _ids(running)
    result = _restore_on(running, ROUND, "--yes")
    assert result.returncode == EXIT_NO_ROUND, result.stderr
    assert f"no round {ROUND}" in result.stderr and "nothing was changed" in result.stderr
    _assert_unchanged(running, before, story.key)


@pytest.mark.integration
@pytest.mark.parametrize(
    ("make", "says"),
    [
        # What an interrupted round leaves, under the name it would have had.
        (
            'mkdir -m 700 "/backups/.$1.partial" && cp "/backups/$2/openit.dump" '
            '"/backups/.$1.partial/"',
            "no round",
        ),
        # A round's name with one dump.
        (
            'mkdir -m 700 "/backups/$1" && cp "/backups/$2/openit.dump" "/backups/$1/"',
            "has no keycloak.dump",
        ),
        # Both dumps, the second cut short.
        (
            'mkdir -m 700 "/backups/$1" && cp "/backups/$2/openit.dump" "/backups/$1/" && '
            'head -c "$(($(stat -c %s "/backups/$2/keycloak.dump") / 2))" '
            '"/backups/$2/keycloak.dump" > "/backups/$1/keycloak.dump"',
            "keycloak.dump",
        ),
        # The two dumps under each other's names.
        (
            'mkdir -m 700 "/backups/$1" && cp "/backups/$2/openit.dump" "/backups/$1/keycloak.dump"'
            ' && cp "/backups/$2/keycloak.dump" "/backups/$1/openit.dump"',
            "not a dump of openit",
        ),
        # A file with a round's name.
        ('touch "/backups/$1"', "no round"),
    ],
    ids=["partial", "one-dump", "cut-short", "swapped", "a-file"],
)
def test_a_round_that_is_not_complete_changes_nothing(
    running: Bundle, story: Story, make: str, says: str
) -> None:
    good = _backup_now(running)
    _in_backups(running, make, ROUND, good)
    before = _ids(running)
    try:
        result = _restore_on(running, ROUND, "--yes")
    finally:
        _in_backups(
            running, 'rm -rf "/backups/$1" "/backups/.$1.partial" "/backups/$2"', ROUND, good
        )
    assert result.returncode == EXIT_NO_ROUND, (result.stdout, result.stderr)
    assert says in result.stderr and "nothing was changed" in result.stderr, result.stderr
    _assert_unchanged(running, before, story.key)


@pytest.mark.integration
def test_without_a_terminal_and_without_yes_nothing_changes(running: Bundle, story: Story) -> None:
    good = _backup_now(running)
    before = _ids(running)
    try:
        result = _restore_on(running, good)
    finally:
        _in_backups(running, 'rm -rf "/backups/$1"', good)
    assert result.returncode == EXIT_NOT_CONFIRMED, result.stderr
    assert good in result.stdout and "openit.dump" in result.stdout
    _assert_unchanged(running, before, story.key)


@pytest.mark.integration
def test_no_at_the_terminal_changes_nothing(running: Bundle, story: Story) -> None:
    good = _backup_now(running)
    before = _ids(running)
    try:
        status, output = _on_a_terminal([good], b"no\n", _compose_env(running))
    finally:
        _in_backups(running, 'rm -rf "/backups/$1"', good)
    assert status == EXIT_NOT_CONFIRMED, output
    made = r"\d+ bytes, made \d{4}-\d\d-\d\d \d\d:\d\d:\d\d KST"  # as the rounds are named
    assert re.search(rf"{good}(.|\n)*openit\.dump {made}(.|\n)*keycloak\.dump {made}", output)
    _assert_unchanged(running, before, story.key)


@pytest.mark.integration
def test_a_restore_brings_both_databases_back_to_the_round(running: Bundle, story: Story) -> None:
    """The story of design "시험 / 복원": back up, change, restore, and all is as it was."""
    catalog = _catalog(running)
    name = _backup_now(running)
    # With the round the backup service made when it started.
    rounds = _in_backups(running, 'ls -A "/backups"').split()
    assert name in rounds

    # After the round: one more answer, and the key revoked (its client and its row).
    story.patient.turn(_ANSWERS[1])
    changed = _read_with(Proxy(running), story.key)["messages"]
    assert [m["utterance"] for m in changed] == [None, *_ANSWERS]
    revoked = story.patient.client.delete(
        f"{APP}/account/api-keys/{story.key.client_id}", headers=story.patient.csrf
    )
    assert revoked.status_code == 204, revoked.text
    assert _token(Proxy(running), story.key).status_code == 401

    result = _restore_on(running, name, "--yes")

    assert result.returncode == 0, (result.stdout[-3000:], result.stderr[-3000:])
    assert SWEEP_LINE in result.stdout, result.stdout
    _wait_settled(running)
    proxy = Proxy(running)  # New containers, new published ports.
    # The answer from before the round is back, the one after it is gone, the key works.
    assert _read_with(proxy, story.key) == story.data
    # Owners and privileges as the install made them; postgres's healthcheck holds.
    assert _catalog(running) == catalog
    assert "{openit=CTc/openit}" in catalog["cluster"]
    assert "{keycloak=CTc/keycloak}" in catalog["cluster"]
    # Nothing of the restore is left behind.
    assert _in_backups(running, 'ls -A "/backups"').split() == rounds


# A function and an event trigger, which only a superuser may make: the trigger is near the
# end of a dump, after every table and its rows, and its owner cannot restore it.
_SUPERUSER_ONLY: Final = """
CREATE FUNCTION public.restore_test_noop() RETURNS event_trigger LANGUAGE plpgsql
    AS 'BEGIN END';
CREATE EVENT TRIGGER restore_test_noop ON ddl_command_start
    EXECUTE FUNCTION public.restore_test_noop();
"""
_TABLES: Final = "SELECT count(*) FROM pg_tables WHERE schemaname = 'public'"
_LIMITS: Final = (
    "SELECT datname || ' ' || datconnlimit FROM pg_database "
    "WHERE datname IN ('openit', 'keycloak') ORDER BY 1"
)
_WRITERS: Final = ("proxy", "app", "keycloak", "backup")


def _running_writers(install: Bundle) -> set[str]:
    containers = install.containers()
    return {n for n in _WRITERS if containers[n]["State"]["Status"] == "running"}


@pytest.mark.integration
def test_a_restore_that_fails_after_the_drop_leaves_both_empty_and_the_bundle_stopped(
    running: Bundle, story: Story
) -> None:
    """The destructive part for real: a round whose openit.dump its owner cannot restore.
    Each database is restored in one transaction, so openit is left empty, not partial;
    nothing starts on it; a new connection limit of 0 keeps an accidental `up` out. The
    rerun the message asks for, with a good round, brings everything back."""
    _wait_settled(running)
    catalog = _catalog(running)
    good = _backup_now(running)
    _psql(running, "openit", _SUPERUSER_ONLY)
    bad = _backup_now(running)
    try:
        failed = _restore_on(running, bad, "--yes")

        assert failed.returncode == EXIT_DROPPED, (failed.stdout[-3000:], failed.stderr[-3000:])
        assert "permission denied" in failed.stderr, failed.stderr[-3000:]
        assert "empty or partial" in failed.stderr
        assert f"deploy/restore.sh {bad} --yes" in failed.stderr
        assert _psql(running, "openit", _TABLES).strip() == "0"
        assert _psql(running, "keycloak", _TABLES).strip() == "0"
        assert _psql(running, "postgres", _LIMITS).split("\n")[:2] == ["keycloak 0", "openit 0"]
        assert _running_writers(running) == set()

        rerun = _restore_on(running, good, "--yes")

        assert rerun.returncode == 0, (rerun.stdout[-3000:], rerun.stderr[-3000:])
        assert SWEEP_LINE in rerun.stdout
        _wait_settled(running)
        assert _catalog(running) == catalog
        assert _read_with(Proxy(running), story.key) == story.data
    finally:
        _in_backups(running, 'rm -rf "/backups/$1" "/backups/$2"', good, bad)


@pytest.mark.integration
def test_a_restore_while_another_holds_the_backups_refuses_and_touches_nothing(
    running: Bundle, story: Story
) -> None:
    """The lock backup.sh takes on /backups: held by a restore still running (one whose
    script was interrupted) or by a backup round. The second refuses before it closes
    anything, and starts again exactly the containers it stopped."""
    _wait_settled(running)
    good = _backup_now(running)
    holder = running.compose(
        "run", "--detach", "--rm", "--no-deps", "--entrypoint", "flock", "backup",
        "/backups", "sleep", "600",
    ).stdout.strip()  # fmt: skip
    try:
        deadline = time.monotonic() + 60
        while "held" not in _in_backups(running, "flock -n /backups true || echo held"):
            assert time.monotonic() < deadline, "the lock was not taken"
            time.sleep(1.0)
        before = {name: entry for name, entry in _ids(running).items() if name in _WRITERS}

        result = _restore_on(running, good, "--yes")

        assert result.returncode == EXIT_NOT_RESTORED, (result.stdout, result.stderr)
        assert "another restore or backup round" in result.stderr
        assert "no database was touched" in result.stderr
        assert UPDATE.removeprefix("compose ") not in result.stdout + result.stderr
        _wait_settled(running)
        after = {name: entry for name, entry in _ids(running).items() if name in _WRITERS}
        assert after == before  # The same containers, running again.
        assert _psql(running, "postgres", _OPEN_AGAIN).strip() == "t"
        assert _token(Proxy(running), story.key).status_code == 200
    finally:
        subprocess.run(
            ["docker", "rm", "--force", holder], capture_output=True, timeout=60, check=False
        )
        _in_backups(running, 'rm -rf "/backups/$1"', good)


@pytest.mark.integration
def test_a_client_still_connected_stops_the_restore_before_any_drop(
    running: Bundle, story: Story
) -> None:
    """Something other than the bundle holds a connection to the app's database: nothing
    is dropped, and the bundle is started again."""
    _wait_settled(running)
    good = _backup_now(running)
    holder = running.compose(
        "run", "--detach", "--rm", "--no-deps", "--entrypoint", "psql", "backup",
        "-X", "-d", "openit", "-c", "SELECT pg_sleep(600)",
    ).stdout.strip()  # fmt: skip
    try:
        marker = f"restore-marker-{uuid4().hex[:8]}"
        _psql(running, "openit", f"CREATE TABLE {marker.replace('-', '_')} (id integer)")

        result = _restore_on(running, good, "--yes")

        assert result.returncode == EXIT_NOT_RESTORED, (result.stdout, result.stderr)
        assert "still connected" in result.stderr and "no database was touched" in result.stderr
        _wait_settled(running)
        tables = _psql(running, "openit", "SELECT tablename FROM pg_tables")
        assert marker.replace("-", "_") in tables.split()
        assert _token(Proxy(running), story.key).status_code == 200
        allowed = _psql(running, "postgres", _OPEN_AGAIN)
        assert allowed.strip() == "t"
    finally:
        subprocess.run(
            ["docker", "rm", "--force", holder], capture_output=True, timeout=60, check=False
        )
        _in_backups(running, 'rm -rf "/backups/$1"', good)
