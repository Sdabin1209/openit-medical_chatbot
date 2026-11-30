"""The certbot deploy hook deploy/tls-renewed.sh: it installs a renewed certificate into
OPENIT_TLS_DIR by rename and has the proxy reload it.

The script is copied into a stand-in repository (it finds its root from its own location)
and run with a fake `docker` first on PATH that records its arguments and working directory.
"""

import os
import shlex
import shutil
import stat
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Final

import pytest

from tests.deploy.compose_support import ROOT

SCRIPT: Final = ROOT / "deploy" / "tls-renewed.sh"
CERT: Final = "-----BEGIN CERTIFICATE-----\nnew-chain\n-----END CERTIFICATE-----\n"
KEY: Final = "-----BEGIN PRIVATE KEY-----\nnew-secret-key\n-----END PRIVATE KEY-----\n"
FAKE_DOCKER: Final = """#!/bin/bash
echo "$PWD :: $*" >> "$FAKE_DOCKER_LOG"
if [[ "$1 $2" == "compose ps" ]]; then
    if [[ ${FAKE_DOCKER_PS_STATUS:-0} != 0 ]]; then
        echo "ps-broke: cannot reach the daemon" >&2
        exit "$FAKE_DOCKER_PS_STATUS"
    fi
    [[ ${FAKE_DOCKER_RUNNING:-yes} == yes ]] && echo "abc123"
    exit 0
fi
[[ -z ${FAKE_DOCKER_EXEC_STDERR:-} ]] || echo "$FAKE_DOCKER_EXEC_STDERR" >&2
exit "${FAKE_DOCKER_EXEC_STATUS:-0}"
"""


@dataclass
class Setup:
    repo: Path
    tls: Path
    lineage: Path
    log: Path
    env: dict[str, str]

    def run(self, **extra: str) -> subprocess.CompletedProcess[str]:
        env = {**self.env, **extra}
        return subprocess.run(
            [str(self.repo / "deploy" / "tls-renewed.sh")],
            capture_output=True,
            text=True,
            env=env,
            check=False,
            cwd="/",
        )

    def write_env(self, text: str) -> None:
        (self.repo / ".env").write_text(text)

    def calls(self) -> list[str]:
        return self.log.read_text().splitlines() if self.log.exists() else []


@pytest.fixture
def setup(tmp_path: Path) -> Setup:
    repo = tmp_path / "repo"
    (repo / "deploy").mkdir(parents=True)
    shutil.copy(SCRIPT, repo / "deploy" / "tls-renewed.sh")
    repo = repo.resolve()
    tls = tmp_path / "tls"
    tls.mkdir()
    (tls / "tls.crt").write_text("old-cert\n")
    (tls / "tls.key").write_text("old-key\n")
    lineage = tmp_path / "live" / "openit"
    archive = tmp_path / "archive"
    lineage.mkdir(parents=True)
    archive.mkdir()
    (archive / "fullchain1.pem").write_text(CERT)
    (archive / "privkey1.pem").write_text(KEY)
    (lineage / "fullchain.pem").symlink_to("../../archive/fullchain1.pem")
    (lineage / "privkey.pem").symlink_to("../../archive/privkey1.pem")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    docker = bin_dir / "docker"
    docker.write_text(FAKE_DOCKER)
    docker.chmod(0o755)
    log = tmp_path / "docker.log"
    env = {
        "PATH": f"{bin_dir}:{os.environ['PATH']}",
        "FAKE_DOCKER_LOG": str(log),
        "RENEWED_LINEAGE": str(lineage),
    }
    made = Setup(repo, tls, lineage, log, env)
    made.write_env(f"OPENIT_DOMAIN=x\nOPENIT_TLS_DIR={tls}\n")
    return made


def _unchanged(setup: Setup) -> None:
    assert (setup.tls / "tls.crt").read_text() == "old-cert\n"
    assert (setup.tls / "tls.key").read_text() == "old-key\n"
    assert sorted(p.name for p in setup.tls.iterdir()) == ["tls.crt", "tls.key"]
    assert setup.calls() == []


def test_installs_files_by_rename_with_modes(setup: Setup) -> None:
    before = {n: (setup.tls / n).stat().st_ino for n in ("tls.crt", "tls.key")}
    result = setup.run()
    assert result.returncode == 0, result.stderr
    assert (setup.tls / "tls.crt").read_text() == CERT
    assert (setup.tls / "tls.key").read_text() == KEY
    assert stat.S_IMODE((setup.tls / "tls.crt").stat().st_mode) == 0o644
    assert stat.S_IMODE((setup.tls / "tls.key").stat().st_mode) == 0o600
    for name in ("tls.crt", "tls.key"):
        assert not (setup.tls / name).is_symlink()
        assert (setup.tls / name).stat().st_ino != before[name]
    assert sorted(p.name for p in setup.tls.iterdir()) == ["tls.crt", "tls.key"]
    assert "new-secret-key" not in result.stdout + result.stderr


def test_reloads_nginx_from_the_repository_root(setup: Setup) -> None:
    assert setup.run().returncode == 0
    calls = setup.calls()
    assert f"{setup.repo} :: compose exec -T proxy nginx -s reload" in calls
    assert all(call.startswith(f"{setup.repo} :: ") for call in calls)


def test_proxy_not_running_swaps_files_and_says_what_to_run(setup: Setup) -> None:
    result = setup.run(FAKE_DOCKER_RUNNING="no")
    assert result.returncode == 0, result.stderr
    assert (setup.tls / "tls.crt").read_text() == CERT
    assert "docker compose exec -T proxy nginx -s reload" not in "\n".join(setup.calls())
    assert "docker compose up -d" in result.stdout + result.stderr


def test_failed_reload_exits_non_zero_after_swapping(setup: Setup) -> None:
    result = setup.run(FAKE_DOCKER_EXEC_STATUS="1")
    assert result.returncode != 0
    assert (setup.tls / "tls.crt").read_text() == CERT
    assert "nginx -s reload" in result.stdout + result.stderr


def test_a_good_reload_says_nothing_on_stderr(setup: Setup) -> None:
    # nginx writes "[notice] … signal process started" to stderr on every reload; certbot logs
    # any stderr of a hook as a WARNING ("ran with error output"), as on 2026-12-01.
    result = setup.run(FAKE_DOCKER_EXEC_STDERR="2026/12/01 [notice] 1#1: signal process started")
    assert result.returncode == 0, result.stderr
    assert result.stderr == ""
    assert "nginx reloaded" in result.stdout


def test_a_failed_reload_shows_nginx_reason(setup: Setup) -> None:
    result = setup.run(FAKE_DOCKER_EXEC_STATUS="1", FAKE_DOCKER_EXEC_STDERR="key values mismatch")
    assert result.returncode == 4
    assert "key values mismatch" in result.stderr


@pytest.mark.parametrize(
    "text", ["OPENIT_DOMAIN=x\n", "OPENIT_TLS_DIR=relative/tls\n", "OPENIT_TLS_DIR=\n"]
)
def test_missing_or_relative_setting_is_refused(setup: Setup, text: str) -> None:
    setup.write_env(text)
    result = setup.run()
    assert result.returncode != 0
    assert "OPENIT_TLS_DIR" in result.stdout + result.stderr
    _unchanged(setup)


def test_missing_env_file_is_refused(setup: Setup) -> None:
    (setup.repo / ".env").unlink()
    result = setup.run()
    assert result.returncode != 0
    assert "OPENIT_TLS_DIR" in result.stdout + result.stderr
    _unchanged(setup)


def test_unset_lineage_is_refused(setup: Setup) -> None:
    env = {k: v for k, v in setup.env.items() if k != "RENEWED_LINEAGE"}
    result = subprocess.run(
        [str(setup.repo / "deploy" / "tls-renewed.sh")],
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )
    assert result.returncode != 0
    assert "RENEWED_LINEAGE" in result.stdout + result.stderr
    _unchanged(setup)


def test_missing_lineage_file_changes_nothing(setup: Setup) -> None:
    (setup.lineage / "privkey.pem").unlink()
    result = setup.run()
    assert result.returncode != 0
    assert "privkey.pem" in result.stdout + result.stderr
    _unchanged(setup)


def test_value_with_spaces_and_quotes_is_a_literal_path(setup: Setup, tmp_path: Path) -> None:
    odd = tmp_path / "my certs $(touch pwned) 'q' \"d\""
    odd.mkdir()
    setup.write_env(f"OPENIT_TLS_DIR={odd}\n")
    result = setup.run()
    assert result.returncode == 0, result.stderr
    assert (odd / "tls.crt").read_text() == CERT
    assert not list(tmp_path.glob("**/pwned"))
    assert not (Path.cwd() / "pwned").exists()


def _as_new_env_writes(value: str) -> str:
    """A value as deploy/new-env.sh writes it: double-quoted, with \\, " and $ escaped."""
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"').replace("$", "\\$") + '"'


@pytest.mark.parametrize("name", ["tls", "my certs $(touch pwned) 'q' \"d\" back\\slash"])
def test_reads_the_value_as_new_env_writes_it(setup: Setup, tmp_path: Path, name: str) -> None:
    # The production run on 2026-12-01: new-env.sh wrote OPENIT_TLS_DIR="/home/…/tls" and the
    # hook took the quote for part of the path. It reads the quoted form compose reads.
    folder = tmp_path / name
    folder.mkdir(exist_ok=True)
    setup.write_env(f"OPENIT_DOMAIN=x\nOPENIT_TLS_DIR={_as_new_env_writes(str(folder))}\n")
    result = setup.run()
    assert result.returncode == 0, result.stderr
    assert (folder / "tls.crt").read_text() == CERT
    assert not list(tmp_path.glob("**/pwned"))


def _rerun(setup: Setup) -> str:
    script = shlex.quote(str(setup.repo / "deploy" / "tls-renewed.sh"))
    return f"sudo RENEWED_LINEAGE={shlex.quote(str(setup.lineage))} {script}"


def test_failing_compose_ps_is_not_taken_for_a_stopped_proxy(setup: Setup) -> None:
    result = setup.run(FAKE_DOCKER_PS_STATUS="1")
    out = result.stdout + result.stderr
    assert result.returncode == 4
    assert (setup.tls / "tls.crt").read_text() == CERT
    assert "docker compose exec -T proxy nginx -s reload" in out
    assert "ps-broke" in out
    assert _rerun(setup) in out


def test_failed_reload_prints_the_rerun_line(setup: Setup) -> None:
    result = setup.run(FAKE_DOCKER_EXEC_STATUS="1")
    assert _rerun(setup) in result.stdout + result.stderr


@pytest.mark.parametrize("text", ["OPENIT_DOMAIN=x\n", "OPENIT_TLS_DIR=relative/tls\n"])
def test_env_refusal_prints_the_rerun_line(setup: Setup, text: str) -> None:
    setup.write_env(text)
    result = setup.run()
    assert _rerun(setup) in result.stdout + result.stderr


def test_lineage_file_refusal_prints_the_rerun_line(setup: Setup) -> None:
    (setup.lineage / "privkey.pem").unlink()
    result = setup.run()
    assert _rerun(setup) in result.stdout + result.stderr


def test_unset_lineage_refusal_says_to_set_it(setup: Setup) -> None:
    env = {k: v for k, v in setup.env.items() if k != "RENEWED_LINEAGE"}
    result = subprocess.run(
        [str(setup.repo / "deploy" / "tls-renewed.sh")],
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )
    out = result.stdout + result.stderr
    assert "/etc/letsencrypt/live/" in out
    assert "RENEWED_LINEAGE=" in out


def test_copy_failure_prints_the_rerun_line(setup: Setup) -> None:
    setup.tls.chmod(0o500)
    try:
        result = setup.run()
    finally:
        setup.tls.chmod(0o700)
    if os.geteuid() == 0:
        pytest.skip("root writes anywhere")
    assert result.returncode != 0
    assert _rerun(setup) in result.stdout + result.stderr


def test_a_key_not_replaced_after_the_certificate_says_the_pair_is_mismatched(
    setup: Setup, tmp_path: Path
) -> None:
    """The second rename failing leaves the new tls.crt beside the old tls.key: the message
    says so, and that the hook must run again before the proxy restarts (nginx would not
    start on a mismatched pair). A stand-in `mv`, first on PATH, refuses only tls.key."""
    real_mv = shutil.which("mv")
    assert real_mv is not None
    fake = tmp_path / "fake-mv"
    fake.mkdir()
    (fake / "mv").write_text(
        "#!/bin/bash\n"
        '[[ ${*: -1} != */tls.key ]] || { echo "mv-broke" >&2; exit 1; }\n'
        f'exec {shlex.quote(real_mv)} "$@"\n'
    )
    (fake / "mv").chmod(0o755)

    result = setup.run(PATH=f"{fake}:{setup.env['PATH']}")

    out = result.stdout + result.stderr
    assert result.returncode == 3, out
    assert "tls.crt is new, tls.key is old: rerun before the proxy restarts" in out
    assert _rerun(setup) in out
    assert (setup.tls / "tls.crt").read_text() == CERT
    assert (setup.tls / "tls.key").read_text() == "old-key\n"
    assert sorted(p.name for p in setup.tls.iterdir()) == ["tls.crt", "tls.key"]
    assert setup.calls() == []
    assert "new-secret-key" not in out
