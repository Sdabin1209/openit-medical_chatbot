"""The daily backup (phase 7 part 3, Q27): the service `backup` and deploy/backup/backup.sh.

A round is `<OPENIT_BACKUP_DIR>/<YYYYMMDD-HHMMSS>/{openit.dump,keycloak.dump}`, Korean time,
`pg_dump -Fc`, root's and readable by root only. It is made under a temporary name and
renamed only when both dumps are complete, so a failed or interrupted round never looks
finished; after a successful round, rounds older than 14 days are removed.

The script's own functions (the next run, the settings it refuses) run here in bash, with
no Docker. The rest starts postgres and backup only, under a project name of its own, and
removes them, their volume and the rounds they wrote.
"""

import re
import subprocess
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from tests.deploy.compose_support import (
    COMPOSE_FILE,
    ROOT,
    TEST_OVERRIDE,
    Bundle,
    bundle,
    clean_environment,
)
from tests.support.docker_probe import docker_unreachable

SCRIPT = ROOT / "deploy" / "backup" / "backup.sh"
SEOUL = ZoneInfo("Asia/Seoul")
ROUND = re.compile(r"[0-9]{8}-[0-9]{6}")
DUMPS = ("openit.dump", "keycloak.dump")
# A table made in each database before the rounds, so a dump shows it holds that database.
MARKERS = {"openit": "backup_marker_openit", "keycloak": "backup_marker_keycloak"}


# --- The script's functions, in bash -----------------------------------------------------


def _sourced(call: str, *args: str, tz: str = "UTC") -> subprocess.CompletedProcess[str]:
    """`call` in a bash that has sourced the script (which then runs nothing itself)."""
    return subprocess.run(
        ["bash", "-c", f'source "$1" && shift && {call}', "bash", str(SCRIPT), *args],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
        env={"PATH": "/usr/bin:/bin", "TZ": tz},
    )


def _kst(year: int, month: int, day: int, hour: int, minute: int, second: int = 0) -> datetime:
    return datetime(year, month, day, hour, minute, second, tzinfo=SEOUL)


@pytest.mark.parametrize(
    ("now", "at", "expected"),
    [
        (_kst(2026, 11, 30, 2, 59, 59), "03:00", _kst(2026, 11, 30, 3, 0)),
        # The time itself is not after itself: the round that just ran is not run again.
        (_kst(2026, 11, 30, 3, 0, 0), "03:00", _kst(2026, 12, 1, 3, 0)),
        (_kst(2026, 11, 30, 3, 0, 1), "03:00", _kst(2026, 12, 1, 3, 0)),
        (_kst(2026, 11, 30, 23, 59, 30), "00:00", _kst(2026, 12, 1, 0, 0)),
        (_kst(2026, 11, 30, 0, 0, 0), "23:59", _kst(2026, 11, 30, 23, 59)),
        (_kst(2026, 12, 31, 4, 0, 0), "03:00", _kst(2027, 1, 1, 3, 0)),
        (_kst(2028, 2, 28, 23, 40, 0), "23:30", _kst(2028, 2, 29, 23, 30)),
        # The night New York moves its clocks: Korean time does not.
        (_kst(2026, 3, 8, 15, 30, 0), "16:00", _kst(2026, 3, 8, 16, 0)),
        (_kst(2026, 11, 1, 15, 30, 0), "15:00", _kst(2026, 11, 2, 15, 0)),
    ],
)
@pytest.mark.parametrize("tz", ["UTC", "America/New_York", "Asia/Seoul"])
def test_the_next_round_is_the_first_set_time_in_korea_after_now(
    now: datetime, at: str, expected: datetime, tz: str
) -> None:
    result = _sourced('next_run "$1" "$2"', str(int(now.timestamp())), at, tz=tz)

    assert result.returncode == 0, result.stderr
    assert datetime.fromtimestamp(int(result.stdout), SEOUL) == expected


@pytest.mark.parametrize("value", ["00:00", "03:00", "09:05", "23:59"])
def test_a_backup_time_of_hours_and_minutes_is_taken(value: str) -> None:
    result = _sourced('check_time "$1"', value)
    assert (result.returncode, result.stderr) == (0, "")


@pytest.mark.parametrize(
    "value",
    ["", "24:00", "25:00", "3:00", "03:60", "0300", "03:00 ", " 03:00", "03:00:00", "noon",
     "+3:00", "\u0660\u0663:\u0660\u0660", "03:0"],
)  # fmt: skip
def test_an_invalid_backup_time_is_refused_by_name(value: str) -> None:
    result = _sourced('check_time "$1"', value)
    assert result.returncode != 0
    assert "OPENIT_BACKUP_TIME" in result.stderr


@pytest.mark.parametrize("value", ["", "backups", "./backups", "~/backups", "srv/backups"])
def test_a_backup_directory_that_is_not_absolute_is_refused_by_name(value: str) -> None:
    result = _sourced('check_dir "$1"', value)
    assert result.returncode != 0
    assert "OPENIT_BACKUP_DIR" in result.stderr


def test_an_absolute_backup_directory_is_taken() -> None:
    result = _sourced('check_dir "$1"', "/srv/openit-backups")
    assert (result.returncode, result.stderr) == (0, "")


def test_the_script_is_executable_in_the_repository() -> None:
    """`docker compose exec backup /opt/openit/backup.sh now` runs the mounted file."""
    staged = subprocess.run(
        ["git", "ls-files", "--stage", "--", str(SCRIPT.relative_to(ROOT))],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=30,
        check=True,
    )
    assert staged.stdout.split()[:1] == ["100755"], staged.stdout


def test_the_script_puts_no_password_on_a_command_line() -> None:
    """pg_dump reads PGPASSWORD from the environment compose gives the service."""
    text = SCRIPT.read_text(encoding="utf-8")
    assert not re.search(r"PGPASSWORD=|password=|--password|\s-W\b", text, re.I)
    assert "--no-password" in text


def test_pg_dump_waits_for_a_lock_for_a_bounded_time() -> None:
    assert re.search(r"pg_dump --no-password --lock-wait-timeout=10min ", SCRIPT.read_text())


def _epoch(moment: datetime) -> str:
    return str(int(moment.timestamp()))


# A moment to judge health and the catch-up round at.
AT = _kst(2026, 11, 30, 15, 0)


@pytest.mark.parametrize(
    ("ran", "newest", "healthy"),
    [
        # A new install with no round: healthy for its first 25 hours, then not.
        (timedelta(hours=1), None, True),
        (timedelta(hours=25), None, True),
        (timedelta(hours=25, seconds=1), None, False),
        # Running longer: healthy while the newest round is at most 25 hours old.
        (timedelta(days=3), timedelta(hours=24, minutes=59), True),
        (timedelta(days=3), timedelta(hours=25), True),
        (timedelta(days=3), timedelta(hours=25, seconds=1), False),
        (timedelta(days=3), timedelta(days=20), False),
        (timedelta(days=3), None, False),
        # Just started (recreated) with an old round: the catch-up round decides.
        (timedelta(minutes=5), timedelta(days=3), True),
    ],
)
@pytest.mark.parametrize("tz", ["UTC", "Asia/Seoul"])
def test_the_service_is_unhealthy_once_it_ran_25_hours_without_a_round_in_25_hours(
    ran: timedelta, newest: timedelta | None, healthy: bool, tz: str
) -> None:
    name = "" if newest is None else _stamp(AT - newest)
    result = _sourced(
        'health_at "$1" "$2" "$3"', _epoch(AT), _epoch(AT - ran), name, tz=tz
    )  # fmt: skip

    assert (result.returncode == 0) == healthy, result.stderr
    if not healthy:
        assert "25 hours" in result.stderr, result.stderr


@pytest.mark.parametrize(
    ("newest", "databases_up", "due"),
    [
        (timedelta(hours=24, seconds=1), "yes", True),
        # Overdue, so the round is made even if it fails: that shows.
        (timedelta(hours=24, seconds=1), "no", True),
        (timedelta(days=20), "yes", True),
        (timedelta(hours=24), "yes", False),
        (timedelta(hours=23, minutes=59), "yes", False),
        (timedelta(0), "yes", False),
        # No round yet: one at once if the databases answer, else at the set time.
        (None, "yes", True),
        (None, "no", False),
    ],
)
@pytest.mark.parametrize("tz", ["UTC", "Asia/Seoul"])
def test_a_round_is_made_at_start_when_the_newest_is_older_than_24_hours(
    newest: timedelta | None, databases_up: str, due: bool, tz: str
) -> None:
    name = "" if newest is None else _stamp(AT - newest)
    result = _sourced('catch_up_due "$1" "$2" "$3"', _epoch(AT), name, databases_up, tz=tz)

    assert (result.returncode == 0) == due, result.stderr


@pytest.mark.parametrize("value", ["1", "90s", "30m", "1h", "2d"])
def test_a_dump_timeout_of_a_number_and_a_unit_is_taken(value: str) -> None:
    result = _sourced('check_dump_timeout "$1"', value)
    assert (result.returncode, result.stderr) == (0, "")


@pytest.mark.parametrize("value", ["", "0", "0s", "-1h", "1.5h", "1 h", "1hour", "h", "01h"])
def test_an_invalid_dump_timeout_is_refused_by_name(value: str) -> None:
    result = _sourced('check_dump_timeout "$1"', value)
    assert result.returncode != 0
    assert "OPENIT_BACKUP_DUMP_TIMEOUT" in result.stderr


# --- The service -------------------------------------------------------------------------


def _require_docker() -> None:
    unreachable = docker_unreachable()
    if unreachable is not None:
        pytest.skip(f"the Docker daemon is unreachable: {unreachable}")


def _until(condition: Callable[[], bool], what: str, seconds: float = 90.0) -> None:
    deadline = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < deadline, f"not within {seconds} s: {what}"
        time.sleep(1.0)


def _backups(install: Bundle) -> Path:
    return Path(install.values["OPENIT_BACKUP_DIR"])


def _names(install: Bundle) -> set[str]:
    """What the backup directory holds, as the host sees it."""
    return {entry.name for entry in _backups(install).iterdir()}


def _round(install: Bundle, *env: str) -> subprocess.CompletedProcess[str]:
    """One round at once, as the operator runs it; `env` adds NAME=VALUE to its run."""
    options = [option for pair in env for option in ("--env", pair)]
    return install.compose(
        "exec", "--no-TTY", *options, "backup", "/opt/openit/backup.sh", "now", check=False
    )


def _round_in_background(install: Bundle, *env: str) -> subprocess.Popen[str]:
    """`_round`, not waited for."""
    options = [option for pair in env for option in ("--env", pair)]
    command = ["docker", "compose", "--project-name", install.project]
    command += ["--env-file", str(install.env_file)]
    command += ["--file", str(COMPOSE_FILE), "--file", str(TEST_OVERRIDE)]
    command += ["exec", "--no-TTY", *options, "backup", "/opt/openit/backup.sh", "now"]
    return subprocess.Popen(
        command,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env=clean_environment(),
    )


def _fake(install: Bundle, directory: str, command: str, body: str) -> str:
    """A shell script named `command` in `directory` of the backup service; the PATH
    setting that finds it before the real one."""
    _inside(
        install,
        'mkdir -p "$1" && printf "#!/bin/sh\\n%s\\n" "$3" > "$1/$2" && chmod 755 "$1/$2"',
        directory, command, body,
    )  # fmt: skip
    return f"PATH={directory}:" + _inside(install, 'printf %s "$PATH"')


def _partial_written(install: Bundle, dump: str = "") -> bool:
    """Whether a round is being written (and has written `dump`)."""
    listing = _inside(install, "ls -A /backups/.[!.]*/ 2>/dev/null || echo none")
    return "none" not in listing and dump in listing


def _inside(install: Bundle, script: str, *args: str) -> str:
    """A shell script as root in the backup service; its output."""
    return install.exec("backup", "sh", "-c", script, "sh", *args).stdout


def _health(install: Bundle, *env: str) -> subprocess.CompletedProcess[str]:
    """The service's healthcheck, run at once; `env` adds NAME=VALUE to its run."""
    check = install.config()["services"]["backup"]["healthcheck"]["test"]
    assert check[0] == "CMD"
    options = [option for pair in env for option in ("--env", pair)]
    return install.compose("exec", "--no-TTY", *options, "backup", *check[1:], check=False)


def _healthy(install: Bundle, *env: str) -> bool:
    return _health(install, *env).returncode == 0


def _docker_health(install: Bundle) -> str:
    """The health Docker reports for the service."""
    status: str = install.containers()["backup"]["State"]["Health"]["Status"]
    return status


def _ahead(install: Bundle, hours: float) -> str:
    """The PATH setting under which the clock is `hours` ahead."""
    seconds = int(hours * 3600)
    return _fake(
        install, f"/tmp/ahead-{seconds}", "date",
        f'[ "$*" = "+%s" ] && exec /usr/bin/date -d "@$(( $(/usr/bin/date +%s) + {seconds} ))" '
        '+%s; exec /usr/bin/date "$@"',
    )  # fmt: skip


def _started(install: Bundle) -> bool:
    """Whether the schedule has started: it has made the round due at start, if any."""
    return _inside(install, "test -f /tmp/openit-backup.started && echo yes || :") == "yes\n"


def _rounds(install: Bundle) -> set[str]:
    return {name for name in _names(install) if ROUND.fullmatch(name)}


@contextmanager
def _only(install: Bundle, *rounds: str) -> Iterator[None]:
    """The rounds in the backup directory held aside, and `rounds` (each with two empty
    dumps) in their place; afterwards `rounds` go and the held ones come back. Rounds
    made meanwhile stay."""
    _inside(
        install,
        'cd /backups && mkdir held && for r in [0-9]*-[0-9]*; do [ -d "$r" ] && mv "$r" held/; '
        'done; for r in "$@"; do mkdir -m 700 "$r" && touch "$r/openit.dump" "$r/keycloak.dump"; '
        "done",
        *rounds,
    )  # fmt: skip
    try:
        yield
    finally:
        _inside(
            install,
            'cd /backups && rm -rf -- "$@" && mv held/* . 2>/dev/null; rmdir held', *rounds
        )  # fmt: skip


def _stamp(moment: datetime) -> str:
    return moment.astimezone(SEOUL).strftime("%Y%m%d-%H%M%S")


def _up_backup(install: Bundle) -> None:
    install.compose(
        "up", "--detach", "--wait", "--wait-timeout", "180", "--force-recreate", "--no-deps",
        "backup",
    )  # fmt: skip
    _until(lambda: _started(install), "the schedule starts")


@pytest.fixture(scope="module")
def unstarted(tmp_path_factory: pytest.TempPathFactory) -> Bundle:
    _require_docker()
    return bundle(tmp_path_factory.mktemp("backup-config"))


@pytest.mark.integration
def test_the_backup_service_reads_the_database_and_nothing_waits_for_it(
    unstarted: Bundle,
) -> None:
    services = unstarted.config(override=False)["services"]
    backup = services["backup"]

    # The server's own pg_dump, pinned: and the image restore runs pg_restore in.
    assert backup["image"] == services["postgres"]["image"]
    assert re.fullmatch(r"postgres:18\.7-trixie@sha256:[0-9a-f]{64}", backup["image"])
    assert set(backup["networks"]) == {"internal"}
    assert not backup.get("ports")
    assert backup["restart"] == "unless-stopped"
    assert {name: d["condition"] for name, d in backup["depends_on"].items()} == {
        "postgres": "service_healthy"
    }
    for name, service in services.items():
        assert "backup" not in service.get("depends_on", {}), name
    # bash runs the script: a mounted file without its execute bit cannot keep the
    # container from starting, and so cannot hold back the services started after it.
    assert backup["init"] is True
    assert backup["entrypoint"][0] == "bash"
    # The script judges health: a failed last round, and the age of the newest round.
    assert backup["healthcheck"]["test"] == ["CMD", "bash", "/opt/openit/backup.sh", "health"]
    assert backup["environment"] == {
        "PGPASSWORD": unstarted.values["OPENIT_POSTGRES_PASSWORD"],
        "PGHOST": "postgres",
        "PGUSER": "postgres",
        "OPENIT_BACKUP_DIR": unstarted.values["OPENIT_BACKUP_DIR"],
        "OPENIT_BACKUP_TIME": "03:00",
        "OPENIT_BACKUP_DUMP_TIMEOUT": "1h",
        # Seconds; pg_dump also waits at most 10 minutes for a table's lock.
        "PGCONNECT_TIMEOUT": "30",
    }
    # Not the anonymous volume the image declares for a server's data, which it never has.
    (data,) = [v for v in backup["volumes"] if v["target"] == "/var/lib/postgresql"]
    assert data["type"] == "tmpfs"
    (mount,) = [v for v in backup["volumes"] if v["target"] == "/backups"]
    assert (mount["type"], mount["source"]) == ("bind", unstarted.values["OPENIT_BACKUP_DIR"])
    assert not mount.get("read_only")


@pytest.mark.integration
def test_the_backup_time_reaches_the_service_when_it_is_set(unstarted: Bundle) -> None:
    unstarted.write_env({**unstarted.values, "OPENIT_BACKUP_TIME": "04:30"})
    try:
        backup = unstarted.config(override=False)["services"]["backup"]
    finally:
        unstarted.write_env(unstarted.values)
    assert backup["environment"]["OPENIT_BACKUP_TIME"] == "04:30"


@pytest.fixture(scope="module")
def started(tmp_path_factory: pytest.TempPathFactory) -> Iterator[tuple[Bundle, set[str]]]:
    """postgres and backup, new, with a marker table in each database; what the backup
    directory held once the schedule had started."""
    _require_docker()
    with bundle(tmp_path_factory.mktemp("backup")) as install:
        install.compose("up", "--detach", "--wait", "--wait-timeout", "300", "backup")
        _until(lambda: _started(install), "the schedule starts")
        at_start = _names(install)
        for database, table in MARKERS.items():
            install.exec(
                "postgres", "psql", "-v", "ON_ERROR_STOP=1", "-U", "postgres", "-d", database,
                "-c", f"CREATE TABLE {table} (id integer)",
            )  # fmt: skip
        yield install, at_start


@pytest.fixture(scope="module")
def running(started: tuple[Bundle, set[str]]) -> Bundle:
    return started[0]


@pytest.mark.integration
def test_a_new_install_makes_its_first_round_at_start(started: tuple[Bundle, set[str]]) -> None:
    install, at_start = started
    (first,) = at_start
    assert ROUND.fullmatch(first), at_start
    assert sorted(_inside(install, 'ls -A "/backups/$1"', first).split()) == sorted(DUMPS)
    assert "no round yet: making one now" in install.logs(["backup"], tail=50)
    assert _healthy(install)


@pytest.mark.integration
def test_one_round_now_holds_both_databases_in_korean_time(running: Bundle) -> None:
    before = _names(running)
    started = datetime.now(SEOUL)

    result = _round(running)

    assert result.returncode == 0, result.stderr
    name = result.stdout.strip()
    assert ROUND.fullmatch(name), result.stdout
    assert _names(running) - before == {name}
    taken = datetime.strptime(name, "%Y%m%d-%H%M%S").replace(tzinfo=SEOUL)
    assert started - timedelta(seconds=5) <= taken <= datetime.now(SEOUL)
    assert sorted(_inside(running, 'ls -A "/backups/$1"', name).split()) == sorted(DUMPS)
    for database, table in MARKERS.items():
        listed = running.exec("backup", "pg_restore", "--list", f"/backups/{name}/{database}.dump")
        assert f"TABLE public {table} postgres" in listed.stdout, database


@pytest.mark.integration
def test_a_round_is_roots_and_readable_by_root_only(running: Bundle) -> None:
    result = _round(running)
    assert result.returncode == 0, result.stderr
    name = result.stdout.strip()

    folder = (_backups(running) / name).stat()  # as the host sees it
    assert (folder.st_mode & 0o7777, folder.st_uid) == (0o700, 0)
    files = _inside(running, 'stat -c "%a %u %g %n" "/backups/$1"/*', name).splitlines()
    assert sorted(files) == sorted(f"600 0 0 /backups/{name}/{dump}" for dump in DUMPS)


@pytest.mark.integration
def test_the_backup_container_makes_no_volume(running: Bundle) -> None:
    """The image declares one for a server's data; the service has no server."""
    mounts = running.containers()["backup"]["Mounts"]
    assert {m["Destination"]: m["Type"] for m in mounts} == {
        "/opt/openit/backup.sh": "bind",
        "/backups": "bind",
        "/var/lib/postgresql": "tmpfs",
    }


@pytest.mark.integration
def test_no_password_reaches_the_log(running: Bundle) -> None:
    assert _round(running).returncode == 0
    logs = running.logs(["backup"], tail=2000)
    assert running.values["OPENIT_POSTGRES_PASSWORD"] not in logs


@pytest.mark.integration
def test_rounds_older_than_14_days_go_and_nothing_else_is_touched(running: Bundle) -> None:
    now = datetime.now(SEOUL)
    old = _stamp(now - timedelta(days=14, hours=1))
    older = "20000101-000000"
    kept = _stamp(now - timedelta(days=14) + timedelta(hours=1))
    others = {"notes.txt", f"{older}.copy", f"{older}-x", "20000102-000000"}
    _inside(
        running,
        'cd /backups && mkdir "$1" "$2" "$3" "$4.copy" "$4-x" && touch "$1/openit.dump" '
        "notes.txt 20000102-000000",
        old, older, kept, older,
    )  # fmt: skip

    try:
        result = _round(running)

        assert result.returncode == 0, result.stderr
        names = _names(running)
        assert old not in names and older not in names
        assert {kept, result.stdout.strip(), *others} <= names
    finally:
        _inside(
            running,
            'cd /backups && rm -rf "$1" "$2" "$3" "$4.copy" "$4-x" notes.txt 20000102-000000',
            old, older, kept, older,
        )  # fmt: skip


@pytest.mark.integration
def test_the_newest_round_stays_whatever_the_clock_says(running: Bundle) -> None:
    """The clock jumps 30 days ahead while the round is written: by it, the new round
    is older than 14 days, and is kept all the same."""
    path = _fake(
        running, "/tmp/ahead", "date",
        '[ "$*" = "+%s" ] && exec /usr/bin/date -d "@$(( $(/usr/bin/date +%s) + 2592000 ))" '
        '+%s; exec /usr/bin/date "$@"',
    )  # fmt: skip

    result = _round(running, path)

    assert result.returncode == 0, result.stderr
    name = result.stdout.strip()
    assert ROUND.fullmatch(name), result.stdout
    assert name in _names(running)
    assert sorted(_inside(running, 'ls -A "/backups/$1"', name).split()) == sorted(DUMPS)


@pytest.mark.integration
def test_a_round_whose_old_rounds_cannot_be_removed_is_complete(running: Bundle) -> None:
    old = "20000101-000000"
    _inside(running, 'mkdir "/backups/$1"', old)
    path = _fake(
        running, "/tmp/stuck", "rm",
        f'case "$*" in *{old}*) exit 1;; esac; exec /usr/bin/rm "$@"',
    )  # fmt: skip
    try:
        result = _round(running, path)

        assert result.returncode != 0
        name = result.stdout.strip()
        assert ROUND.fullmatch(name), result.stdout
        assert f"round {name} is complete, but removing old rounds failed" in result.stderr
        assert "the round failed" not in result.stderr
        assert {name, old} <= _names(running)
        assert sorted(_inside(running, 'ls -A "/backups/$1"', name).split()) == sorted(DUMPS)
        assert not _healthy(running)
    finally:
        _inside(running, 'rm -rf "/backups/$1"', old)
    assert _round(running).returncode == 0
    assert _healthy(running)


@pytest.mark.integration
def test_a_dump_that_hangs_ends_the_round_at_the_dump_timeout(running: Bundle) -> None:
    path = _fake(running, "/tmp/hang", "pg_dump", "exec sleep 600")
    before = _names(running)
    started = time.monotonic()

    result = _round(running, path, "OPENIT_BACKUP_DUMP_TIMEOUT=3s")

    assert time.monotonic() - started < 60
    assert result.returncode != 0
    assert result.stdout == ""
    assert "OPENIT_BACKUP_DUMP_TIMEOUT" in result.stderr, result.stderr
    assert _names(running) == before
    assert not _healthy(running)
    assert _round(running).returncode == 0
    assert _healthy(running)


@pytest.mark.integration
def test_a_second_round_does_not_wait_long_for_one_that_runs(running: Bundle) -> None:
    path = _fake(running, "/tmp/hang", "pg_dump", "exec sleep 600")
    first = _round_in_background(running, path, "OPENIT_BACKUP_DUMP_TIMEOUT=40s")
    try:
        _until(lambda: _partial_written(running), "the first round is being written")
        started = time.monotonic()

        second = _round(running)

        assert time.monotonic() - started < 30
        assert second.returncode != 0
        assert second.stdout == ""
        assert "another round is running" in second.stderr, second.stderr
        assert _healthy(running)  # no round failed
    finally:
        first.wait(timeout=120)
    assert first.returncode != 0
    assert _round(running).returncode == 0


@pytest.mark.integration
def test_a_failed_round_leaves_nothing_and_removes_nothing(running: Bundle) -> None:
    old = "20000101-000000"
    _inside(running, 'mkdir "/backups/$1"', old)
    before = _names(running)

    result = _round(running, "PGPASSWORD=not-the-password")

    assert result.returncode != 0
    assert result.stdout == ""
    assert "password authentication failed" in result.stderr, result.stderr
    assert _names(running) == before  # no round, no temporary one, the old one kept
    assert not _healthy(running)

    assert _round(running).returncode == 0
    assert _healthy(running)
    assert old not in _names(running)


@pytest.mark.integration
def test_an_interrupted_round_never_looks_finished(running: Bundle) -> None:
    """The container is killed while the second dump runs: what is left has a name no
    round has, and the next round removes it."""
    path = _fake(
        running, "/tmp/slow", "pg_dump",
        'case " $* " in *keycloak*) sleep 600;; esac; exec /usr/bin/pg_dump "$@"',
    )  # fmt: skip
    before = _names(running)
    halfway = _round_in_background(running, path)
    try:
        _until(lambda: _partial_written(running, "openit.dump"), "the first dump is written")
        running.compose("kill", "backup")
    finally:
        halfway.wait(timeout=60)
    assert halfway.returncode != 0

    left = _names(running) - before
    assert len(left) == 1 and not any(ROUND.fullmatch(name) for name in left), left
    (leftover,) = left
    assert leftover.startswith(".")

    running.compose("up", "--detach", "--wait", "--wait-timeout", "180", "backup")
    _until(lambda: _started(running), "the schedule starts again")
    # A killed round marks no failure: the age of the newest round is what shows it.
    assert _healthy(running)
    result = _round(running)
    assert result.returncode == 0, result.stderr
    assert _names(running) - before == {result.stdout.strip()}


@pytest.mark.integration
def test_an_invalid_backup_time_stops_the_service_by_name(running: Bundle) -> None:
    running.write_env({**running.values, "OPENIT_BACKUP_TIME": "25:00"})
    try:
        running.compose("up", "--detach", "--force-recreate", "--no-deps", "backup")

        def stopped() -> bool:
            state = running.containers()["backup"]["State"]
            return state["Status"] in {"exited", "restarting"} and state["ExitCode"] != 0

        _until(stopped, "the backup service stops")
        logs = running.logs(["backup"], tail=50)
        assert "OPENIT_BACKUP_TIME" in logs, logs
        assert running.containers()["postgres"]["State"]["Health"]["Status"] == "healthy"
    finally:
        running.write_env(running.values)
        _up_backup(running)


@pytest.mark.integration
def test_the_daily_round_runs_at_the_set_time(running: Bundle) -> None:
    at = datetime.now(SEOUL).replace(second=0, microsecond=0) + timedelta(minutes=2)
    running.write_env({**running.values, "OPENIT_BACKUP_TIME": at.strftime("%H:%M")})
    try:
        _up_backup(running)
        before = _names(running)

        def ran() -> bool:
            return any(ROUND.fullmatch(name) for name in _names(running) - before)

        _until(ran, "the scheduled round", seconds=240)
        (name,) = _names(running) - before
        assert name.startswith(_stamp(at)[:13]), name  # at that minute
        assert sorted(_inside(running, 'ls -A "/backups/$1"', name).split()) == sorted(DUMPS)
        assert running.containers()["backup"]["State"]["Health"]["Status"] == "healthy"
    finally:
        running.write_env(running.values)
        _up_backup(running)


# --- Health that survives a recreate, and the round at start ------------------------------


@pytest.mark.integration
def test_without_a_round_the_service_is_healthy_for_its_first_25_hours(running: Bundle) -> None:
    """A new install whose first round is not made yet stays healthy until that round is
    due; the marker of a failed round is not all health looks at."""
    with _only(running):
        assert _healthy(running)
        assert _healthy(running, _ahead(running, 24))
        late = _health(running, _ahead(running, 25.5))
        assert late.returncode != 0
        assert "25 hours" in late.stderr + late.stdout, late


@pytest.mark.integration
def test_a_service_recreated_with_an_old_newest_round_makes_one_at_once(running: Bundle) -> None:
    old = _stamp(datetime.now(SEOUL) - timedelta(days=2))
    with _only(running, old):
        started = datetime.now(SEOUL)
        _up_backup(running)

        made = _rounds(running) - {old}
        assert len(made) == 1, made
        (name,) = made
        taken = datetime.strptime(name, "%Y%m%d-%H%M%S").replace(tzinfo=SEOUL)
        assert started - timedelta(seconds=5) <= taken <= datetime.now(SEOUL)
        assert sorted(_inside(running, 'ls -A "/backups/$1"', name).split()) == sorted(DUMPS)
        assert f"the newest round, {old}, is more than 24 hours old" in running.logs(["backup"])
        assert _healthy(running)
        # The new container has no marker of the past: the age of the newest round tells.
        assert _healthy(running, _ahead(running, 24))
        assert not _healthy(running, _ahead(running, 26))


@pytest.mark.integration
def test_a_service_recreated_with_a_round_of_the_last_24_hours_makes_none(
    running: Bundle,
) -> None:
    recent = _stamp(datetime.now(SEOUL) - timedelta(hours=23))
    with _only(running, recent):
        _up_backup(running)

        assert _rounds(running) == {recent}
        assert _healthy(running)
        assert _docker_health(running) == "healthy"


@pytest.mark.integration
def test_a_round_at_start_that_fails_leaves_the_service_unhealthy(running: Bundle) -> None:
    old = _stamp(datetime.now(SEOUL) - timedelta(days=2))
    with _only(running, old):
        running.write_env({**running.values, "OPENIT_POSTGRES_PASSWORD": "not-the-password"})
        try:
            running.compose("up", "--detach", "--force-recreate", "--no-deps", "backup")
            _until(lambda: _docker_health(running) == "unhealthy", "Docker sees it unhealthy")
            assert "password authentication failed" in running.logs(["backup"], tail=50)
            assert _rounds(running) == {old}
        finally:
            running.write_env(running.values)
    _up_backup(running)
    assert _healthy(running)
