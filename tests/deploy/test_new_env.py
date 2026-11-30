"""The settings-file maker (design 2026-11-30-env-maker): deploy/new-env.sh.

`deploy/new-env.sh test|prod [options]` writes the install's `.env` at the repository root,
mode 0600, from deploy/openit.env.example: every setting the sample requires, the secrets
new and random, the rest from the options or, on a terminal, from questions. Test mode
names the two `.test` domains, makes a self-signed certificate for them in the git-ignored
test-tls/, uses the repository's test password list and adds deploy/compose.loopback.yaml
through a COMPOSE_FILE line, so every compose command on the install (the update command,
deploy/restore.sh) publishes on 127.0.0.1 only.

Each test runs the script in a copy of compose.yaml and deploy/, so the repository's own
`.env` is never touched. `docker compose config` needs the docker CLI only (no daemon);
those tests skip without it. The last test brings the bundle up from a test-mode `.env`.
"""

import json
import os
import pty
import re
import select
import shutil
import stat
import subprocess
import termios
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final
from uuid import uuid4

import pytest
from cryptography import x509

from tests.deploy.compose_support import (
    AUTH_DOMAIN,
    DOMAIN,
    LONG_RUNNING,
    ONE_SHOT,
    ROOT,
    SECRET_NAMES,
    Bundle,
    _certificate,
    _model_folders,
    clean_environment,
)
from tests.support.docker_probe import docker_unreachable

SCRIPT: Final = ROOT / "deploy" / "new-env.sh"
LOOPBACK: Final = ROOT / "deploy" / "compose.loopback.yaml"
REVISION: Final = "0123456789abcdef0123456789abcdef01234567"
REPO: Final = "Sdabin1209/OpenitModel"
TOKEN: Final = "hf_TokenThatMustNeverShow1234567890"
# Every value a line of compose's .env could take apart: spaces, both quotes, `$`, `#`, a
# backslash and what looks like an interpolation. No ":", which the short volume syntax
# of the backup and weights directories cannot hold (refused below).
SPECIAL: Final = "we ird 'q' \"d\" $HOME ${X} #c \\n back\\slash"


def _required() -> list[str]:
    sample = (ROOT / "deploy" / "openit.env.example").read_text(encoding="utf-8")
    return re.findall(r"^(OPENIT_[A-Z0-9_]+)=$", sample, re.M)


def _parse(text: str) -> dict[str, str]:
    """The settings of a `.env` the maker wrote: `NAME="value"` lines, `\\`, `"` and `$`
    escaped with a backslash; comments and blank lines skipped. Any other line fails."""
    values: dict[str, str] = {}
    for line in text.splitlines():
        if not line or line.startswith("#"):
            continue
        found = re.fullmatch(r'([A-Z][A-Z0-9_]*)="((?:[^"\\$]|\\.)*)"', line)
        assert found, f"not a quoted setting: {line!r}"
        assert found[1] not in values, f"{found[1]} twice"
        values[found[1]] = re.sub(r"\\(.)", r"\1", found[2])
    return values


@dataclass(frozen=True)
class Made:
    returncode: int
    output: str
    repo: Path

    @property
    def env_file(self) -> Path:
        return self.repo / ".env"

    def values(self) -> dict[str, str]:
        return _parse(self.env_file.read_text(encoding="utf-8"))


def _copy(tmp_path: Path) -> Path:
    """compose.yaml and deploy/, as a repository of their own."""
    repo = tmp_path / f"repo-{uuid4().hex[:6]}"
    repo.mkdir()
    shutil.copy2(ROOT / "compose.yaml", repo / "compose.yaml")
    shutil.copytree(ROOT / "deploy", repo / "deploy")
    return repo


def _make(
    tmp_path: Path, *args: str, repo: Path | None = None, env: Mapping[str, str] | None = None
) -> Made:
    """The maker of a repository copy, run from outside it with stdin not a terminal."""
    repo = repo or _copy(tmp_path)
    result = subprocess.run(
        [str(repo / "deploy" / "new-env.sh"), *args],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        timeout=120,
        check=False,
        cwd=tmp_path,
        env={**clean_environment(), **(env or {})},
    )
    return Made(result.returncode, result.stdout, repo)


def _token_file(tmp_path: Path, token: str = TOKEN) -> Path:
    path = tmp_path / "hf-token"
    path.write_text(token + "\n", encoding="utf-8")
    path.chmod(0o600)
    return path


def _hf(tmp_path: Path) -> list[str]:
    return [
        "--hf-repo", REPO, "--hf-revision", REVISION,
        "--hf-token-file", str(_token_file(tmp_path)),
    ]  # fmt: skip


def _test_args(tmp_path: Path, *extra: str) -> list[str]:
    """Test mode with the GPU server's choices."""
    return [
        "test", "--address-limits", "on", "--backup-dir", "/srv/openit-backups",
        *_hf(tmp_path), *extra,
    ]  # fmt: skip


@dataclass(frozen=True)
class ProdFiles:
    cert: Path
    key: Path
    passwords: Path
    models: Path


def _prod_files(directory: Path) -> ProdFiles:
    directory.mkdir(parents=True, exist_ok=True)
    cert, key = _certificate(directory)
    passwords = directory / "passwords.txt"
    passwords.write_text("passwordpassword\n", encoding="utf-8")
    passwords.chmod(0o644)
    return ProdFiles(cert, key, passwords, _model_folders(directory / "models"))


def _prod_args(files: ProdFiles, *extra: str, backups: str = "/srv/openit-backups") -> list[str]:
    return [
        "prod", "--domain", "openit.example.org", "--auth-domain", "auth.openit.example.org",
        "--tls-cert", str(files.cert), "--tls-key", str(files.key),
        "--password-list", str(files.passwords), "--address-limits", "off",
        "--backup-dir", backups, "--models-dir", str(files.models), *extra,
    ]  # fmt: skip


# --- The script ---------------------------------------------------------------------------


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


def test_no_secret_reaches_a_command_line() -> None:
    """The secrets come from `openssl rand` into variables, the token from a file or a
    prompt without echo; they are written with bash's own printf. No option takes one."""
    text = SCRIPT.read_text(encoding="utf-8")
    assert "set -x" not in text
    assert "read -rs" in text
    assert not re.search(r"--hf-token(?!-file)", text)


def test_the_generated_certificates_cannot_be_committed() -> None:
    ignored = subprocess.run(
        ["git", "check-ignore", "--quiet", "test-tls/tls.key"], cwd=ROOT, timeout=30, check=False
    )
    assert ignored.returncode == 0


# --- What it writes -----------------------------------------------------------------------


def test_test_mode_fills_every_required_setting(tmp_path: Path) -> None:
    made = _make(tmp_path, *_test_args(tmp_path))

    assert made.returncode == 0, made.output
    values = made.values()
    assert {name for name in _required() if values.get(name)} == set(_required())
    assert values["OPENIT_DOMAIN"] == DOMAIN
    assert values["OPENIT_AUTH_DOMAIN"] == AUTH_DOMAIN
    assert values["OPENIT_ADDRESS_LIMITS"] == "on"
    assert values["OPENIT_BACKUP_DIR"] == "/srv/openit-backups"
    repo = made.repo.resolve()
    assert values["OPENIT_PASSWORD_LIST"] == str(
        repo / "deploy" / "keycloak" / "openit-common-passwords.txt"
    )
    assert values["COMPOSE_FILE"] == f"{repo / 'compose.yaml'}:{repo / LOOPBACK.relative_to(ROOT)}"
    assert (values["OPENIT_HF_REPO"], values["OPENIT_HF_REVISION"]) == (REPO, REVISION)
    assert values["OPENIT_HF_TOKEN"] == TOKEN
    assert "OPENIT_MODELS_DIR" not in values


def test_test_mode_makes_a_certificate_for_both_names(tmp_path: Path) -> None:
    made = _make(tmp_path, *_test_args(tmp_path))

    assert made.returncode == 0, made.output
    values = made.values()
    cert_file, key_file = Path(values["OPENIT_TLS_CERT_FILE"]), Path(values["OPENIT_TLS_KEY_FILE"])
    assert cert_file.parent == made.repo.resolve() / "test-tls"
    certificate = x509.load_pem_x509_certificate(cert_file.read_bytes())
    names = certificate.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
    assert set(names.get_values_for_type(x509.DNSName)) == {DOMAIN, AUTH_DOMAIN}
    assert stat.S_IMODE(key_file.stat().st_mode) == 0o600
    assert b"PRIVATE KEY" in key_file.read_bytes()


def test_prod_mode_fills_every_required_setting_from_the_options(tmp_path: Path) -> None:
    files = _prod_files(tmp_path / "files")
    made = _make(tmp_path, *_prod_args(files))

    assert made.returncode == 0, made.output
    values = made.values()
    assert {name for name in _required() if values.get(name)} == set(_required())
    assert values["OPENIT_DOMAIN"] == "openit.example.org"
    assert values["OPENIT_AUTH_DOMAIN"] == "auth.openit.example.org"
    assert values["OPENIT_TLS_CERT_FILE"] == str(files.cert)
    assert values["OPENIT_TLS_KEY_FILE"] == str(files.key)
    assert values["OPENIT_PASSWORD_LIST"] == str(files.passwords)
    assert values["OPENIT_ADDRESS_LIMITS"] == "off"
    assert values["OPENIT_MODELS_DIR"] == str(files.models)
    assert "COMPOSE_FILE" not in values
    assert not any(name.startswith("OPENIT_HF_") for name in values)


def test_the_file_is_the_owners_only(tmp_path: Path) -> None:
    made = _make(tmp_path, *_test_args(tmp_path))

    assert made.returncode == 0, made.output
    assert stat.S_IMODE(made.env_file.stat().st_mode) == 0o600
    assert not [path.name for path in made.repo.iterdir() if path.name.startswith(".env.")]


def test_the_secrets_are_new_random_letters_and_digits(tmp_path: Path) -> None:
    first = _make(tmp_path, *_test_args(tmp_path)).values()
    second = _make(tmp_path, *_test_args(tmp_path)).values()

    secrets = [first[name] for name in SECRET_NAMES] + [second[name] for name in SECRET_NAMES]
    assert len(set(secrets)) == len(secrets)
    for value in secrets:
        assert re.fullmatch(r"[A-Za-z0-9]{32,}", value), value


def test_optional_settings_are_set_by_name(tmp_path: Path) -> None:
    made = _make(
        tmp_path,
        *_test_args(
            tmp_path,
            "--set", "OPENIT_VLLM_GPU_MEMORY_UTILIZATION=0.225",
            "--set", "OPENIT_BACKUP_TIME=04:30",
        ),
    )  # fmt: skip

    assert made.returncode == 0, made.output
    values = made.values()
    assert values["OPENIT_VLLM_GPU_MEMORY_UTILIZATION"] == "0.225"
    assert values["OPENIT_BACKUP_TIME"] == "04:30"
    assert "OPENIT_PROXY_LIMIT_BURST" not in values


def test_the_file_keeps_the_samples_explanations(tmp_path: Path) -> None:
    made = _make(tmp_path, *_test_args(tmp_path))

    text = made.env_file.read_text(encoding="utf-8")
    assert "# OPENIT_PROXY_LIMIT_BURST=10" in text
    assert "# OPENIT_MODELS_DIR=" in text
    assert "deploy/compose.loopback.yaml" in text


def test_the_token_never_shows(tmp_path: Path) -> None:
    made = _make(tmp_path, *_test_args(tmp_path))

    assert made.returncode == 0, made.output
    assert TOKEN not in made.output
    for name in SECRET_NAMES:
        assert made.values()[name] not in made.output


def test_it_says_what_to_do_next(tmp_path: Path) -> None:
    args = _test_args(tmp_path)
    missing = tmp_path / "no-backups-yet"
    args[args.index("--backup-dir") + 1] = str(missing)
    made = _make(tmp_path, *args)

    assert made.returncode == 0, made.output
    assert "docker compose up -d --build --force-recreate" in made.output
    assert f"sudo install -d -m 700 {missing}" in made.output
    assert "/opt/openit/backup.sh now" in made.output
    assert "run --rm --no-deps keycloak-master /opt/openit/first-admin.sh" in made.output
    assert "ssh" in made.output
    assert f"127.0.0.1 {DOMAIN} {AUTH_DOMAIN}" in made.output


def test_special_characters_in_a_path_are_written_safely(tmp_path: Path) -> None:
    files = _prod_files(tmp_path / SPECIAL)
    backups = f"/srv/{SPECIAL}"
    made = _make(tmp_path, *_prod_args(files, backups=backups))

    assert made.returncode == 0, made.output
    values = made.values()
    assert values["OPENIT_TLS_CERT_FILE"] == str(files.cert)
    assert values["OPENIT_BACKUP_DIR"] == backups
    # compose config writes a "$" as "$$", so that its output reads back the same.
    model = json.loads(json.dumps(_config(made)).replace("$$", "$"))
    assert model["services"]["backup"]["environment"]["OPENIT_BACKUP_DIR"] == backups
    bound = {mount["target"]: mount["source"] for mount in model["services"]["proxy"]["volumes"]}
    assert bound["/etc/nginx/certs/tls.crt"] == str(files.cert)
    assert bound["/etc/nginx/certs/tls.key"] == str(files.key)


# --- What it refuses ----------------------------------------------------------------------


def test_an_existing_settings_file_is_refused(tmp_path: Path) -> None:
    repo = _copy(tmp_path)
    (repo / ".env").write_text("OPENIT_DOMAIN=kept\n", encoding="utf-8")

    made = _make(tmp_path, *_test_args(tmp_path), repo=repo)

    assert made.returncode == 3, made.output
    assert ".env" in made.output
    assert (repo / ".env").read_text(encoding="utf-8") == "OPENIT_DOMAIN=kept\n"


def test_without_the_address_limits_choice_and_no_terminal_it_refuses(tmp_path: Path) -> None:
    args = [arg for arg in _test_args(tmp_path) if arg not in ("--address-limits", "on")]
    made = _make(tmp_path, *args)

    assert made.returncode == 2, made.output
    assert "--address-limits" in made.output
    assert not made.env_file.exists()


@pytest.mark.parametrize(
    ("change", "named"),
    [
        (("--address-limits", "yes"), "OPENIT_ADDRESS_LIMITS"),
        (("--hf-revision", "main"), "OPENIT_HF_REVISION"),
        (("--hf-revision", REVISION[:-1]), "OPENIT_HF_REVISION"),
        (("--hf-repo", "OpenitModel"), "OPENIT_HF_REPO"),
        (("--backup-dir", "backups"), "OPENIT_BACKUP_DIR"),
        (("--backup-dir", "/srv/a:b"), "OPENIT_BACKUP_DIR"),
        (("--hf-token-file", "/nonexistent/token"), "--hf-token-file"),
        (("--set", "OPENIT_DOMAIN=x.org"), "OPENIT_DOMAIN"),
        (("--set", "OPENIT_NOT_A_SETTING=1"), "OPENIT_NOT_A_SETTING"),
        (("--set", "OPENIT_BACKUP_TIME=03:00 #x"), "OPENIT_BACKUP_TIME"),
        (("--set", "OPENIT_HF_TOKEN=hf_x"), "OPENIT_HF_TOKEN"),
        (("--domain", "openit.example.org"), "--domain"),
        (("--hf-token", "hf_x"), "--hf-token"),
        (("--models-dir", "/srv"), "OPENIT_MODELS_DIR"),
    ],
)
def test_a_bad_test_mode_value_is_refused_by_name(
    tmp_path: Path, change: tuple[str, str], named: str
) -> None:
    args = _test_args(tmp_path)
    option, value = change
    if option in args and option != "--set":
        args[args.index(option) + 1] = value
    else:
        args += [option, value]
    made = _make(tmp_path, *args)

    assert made.returncode == 2, made.output
    assert named in made.output
    assert not made.env_file.exists()
    assert TOKEN not in made.output


@pytest.mark.parametrize(
    ("option", "value", "named"),
    [
        ("--domain", "https://openit.example.org", "OPENIT_DOMAIN"),
        ("--domain", "localhost", "OPENIT_DOMAIN"),
        ("--auth-domain", "auth_openit.example.org", "OPENIT_AUTH_DOMAIN"),
        ("--auth-domain", "openit.example.org", "OPENIT_AUTH_DOMAIN"),
        ("--tls-cert", "/nonexistent/tls.crt", "OPENIT_TLS_CERT_FILE"),
        ("--tls-key", "/", "OPENIT_TLS_KEY_FILE"),
        ("--tls-key", "tls.key", "OPENIT_TLS_KEY_FILE"),
        ("--password-list", "/nonexistent", "OPENIT_PASSWORD_LIST"),
        ("--models-dir", "/nonexistent/models", "OPENIT_MODELS_DIR"),
    ],
)
def test_a_bad_prod_mode_value_is_refused_by_name(
    tmp_path: Path, option: str, value: str, named: str
) -> None:
    args = _prod_args(_prod_files(tmp_path / "files"))
    args[args.index(option) + 1] = value
    made = _make(tmp_path, *args)

    assert made.returncode == 2, made.output
    assert named in made.output
    assert not made.env_file.exists()


def test_a_password_list_others_cannot_read_is_refused(tmp_path: Path) -> None:
    files = _prod_files(tmp_path / "files")
    files.passwords.chmod(0o600)
    made = _make(tmp_path, *_prod_args(files))

    assert made.returncode == 2, made.output
    assert "OPENIT_PASSWORD_LIST" in made.output


@pytest.mark.parametrize("args", [[], ["staging"], ["test", "extra"], ["--help", "x"]])
def test_wrong_arguments_are_refused(tmp_path: Path, args: list[str]) -> None:
    made = _make(tmp_path, *args)

    assert made.returncode == 2, made.output
    assert "usage: deploy/new-env.sh test|prod" in made.output
    assert not made.env_file.exists()


def test_a_new_required_setting_in_the_sample_is_refused_until_the_maker_fills_it(
    tmp_path: Path,
) -> None:
    repo = _copy(tmp_path)
    sample = repo / "deploy" / "openit.env.example"
    sample.write_text(sample.read_text(encoding="utf-8") + "OPENIT_NEW_SETTING=\n", "utf-8")

    made = _make(tmp_path, *_test_args(tmp_path), repo=repo)

    assert made.returncode == 4, made.output
    assert "OPENIT_NEW_SETTING" in made.output
    assert not made.env_file.exists()


def test_a_failure_half_way_leaves_no_settings_file(tmp_path: Path) -> None:
    """openssl fails after the checks: neither `.env` nor its temporary file is left."""
    fake = tmp_path / "bin"
    fake.mkdir()
    (fake / "openssl").write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
    (fake / "openssl").chmod(0o755)
    made = _make(tmp_path, *_test_args(tmp_path), env={"PATH": f"{fake}:/usr/bin:/bin"})

    assert made.returncode == 4, made.output
    assert not [path.name for path in made.repo.iterdir() if path.name.startswith(".env")]


# --- On a terminal ------------------------------------------------------------------------


def _on_a_terminal(
    script: Path,
    args: Sequence[str],
    answers: Sequence[tuple[bytes, bytes]],
    cwd: Path,
    hidden: bytes | None = None,
) -> tuple[int, str]:
    """The script with a terminal on stdin and stdout: each answer typed once its prompt
    shows; the answer to `hidden` only once the terminal stops echoing."""
    leader, follower = pty.openpty()
    process = subprocess.Popen(
        [str(script), *args],
        stdin=follower,
        stdout=follower,
        stderr=follower,
        cwd=cwd,
        env=clean_environment(),
    )
    os.close(follower)
    output = b""

    def read_until(wanted: bytes | None) -> None:
        nonlocal output
        deadline = time.monotonic() + 60
        while wanted is None or wanted not in output:
            if wanted is not None:
                assert time.monotonic() < deadline, output.decode(errors="replace")
            ready, _, _ = select.select([leader], [], [], 0.5)
            if ready:
                try:
                    chunk = os.read(leader, 65536)
                except OSError:  # the script ended: the terminal is closed
                    chunk = b""
                if not chunk:
                    return
                output += chunk
            elif wanted is None and process.poll() is not None:
                return

    try:
        for prompt, answer in answers:
            read_until(prompt)
            if hidden is not None and prompt == hidden:
                # Typed only once the terminal no longer echoes.
                deadline = time.monotonic() + 10
                while termios.tcgetattr(leader)[3] & termios.ECHO:
                    assert time.monotonic() < deadline, "the token prompt echoes"
                    time.sleep(0.05)
            os.write(leader, answer)
        read_until(None)
        return process.wait(timeout=60), output.decode(errors="replace")
    finally:
        os.close(leader)
        if process.poll() is None:
            process.kill()
            process.wait()


def test_on_a_terminal_it_asks_and_reads_the_token_without_echo(tmp_path: Path) -> None:
    repo = _copy(tmp_path)
    code, output = _on_a_terminal(
        repo / "deploy" / "new-env.sh",
        ["test"],
        [
            (b"on or off", b"on\n"),
            (b"OPENIT_BACKUP_DIR", b"/srv/openit-backups\n"),
            (b"hf or dir", b"hf\n"),
            (b"OPENIT_HF_REPO", f"{REPO}\n".encode()),
            (b"OPENIT_HF_REVISION", f"{REVISION}\n".encode()),
            (b"OPENIT_HF_TOKEN", f"{TOKEN}\n".encode()),
        ],
        tmp_path,
        hidden=b"OPENIT_HF_TOKEN",
    )

    assert code == 0, output
    assert TOKEN not in output
    assert "Docker Desktop" in output, "the choice is explained"
    values = _parse((repo / ".env").read_text(encoding="utf-8"))
    assert values["OPENIT_HF_TOKEN"] == TOKEN
    assert values["OPENIT_ADDRESS_LIMITS"] == "on"


# --- What compose makes of it -------------------------------------------------------------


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


def _config(made: Made) -> dict[str, Any]:
    """`docker compose config` at the copy's root, as the operator runs compose: the files
    and settings from its `.env` alone."""
    _require_compose_cli()
    result = subprocess.run(
        ["docker", "compose", "config", "--format", "json"],
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
        cwd=made.repo,
        env=clean_environment(),
    )
    assert result.returncode == 0, result.stderr
    model: dict[str, Any] = json.loads(result.stdout)
    return model


def _published(model: dict[str, Any]) -> set[tuple[str, str | None, int]]:
    return {
        (name, port.get("host_ip"), int(port["published"]))
        for name, service in model["services"].items()
        for port in service.get("ports", [])
    }


def test_the_test_install_publishes_on_the_loopback_only(tmp_path: Path) -> None:
    made = _make(
        tmp_path, *_test_args(tmp_path, "--set", "OPENIT_VLLM_GPU_MEMORY_UTILIZATION=0.225")
    )
    assert made.returncode == 0, made.output

    model = _config(made)

    assert _published(model) == {
        ("proxy", "127.0.0.1", 80),
        ("proxy", "127.0.0.1", 443),
        ("proxy", "127.0.0.1", 8443),
    }
    assert "0.225" in model["services"]["vllm-a"]["command"]
    assert model["services"]["models-fetch"]["environment"]["OPENIT_HF_TOKEN"] == TOKEN


def test_the_prod_install_publishes_as_compose_yaml_says(tmp_path: Path) -> None:
    made = _make(tmp_path, *_prod_args(_prod_files(tmp_path / "files")))
    assert made.returncode == 0, made.output

    assert _published(_config(made)) == {
        ("proxy", "0.0.0.0", 80),
        ("proxy", "0.0.0.0", 443),
        ("proxy", "127.0.0.1", 8443),
    }


def test_the_loopback_override_changes_only_the_proxys_ports() -> None:
    text = LOOPBACK.read_text(encoding="utf-8")
    body = [line for line in text.splitlines() if line and not line.lstrip().startswith("#")]
    assert body == [
        "services:",
        "  proxy:",
        "    ports: !override",
        '      - "127.0.0.1:80:80"',
        '      - "127.0.0.1:443:443"',
        '      - "127.0.0.1:8443:8443"',
    ]


# --- The bundle from a test-mode .env -----------------------------------------------------


@pytest.mark.integration
def test_a_test_mode_settings_file_brings_the_bundle_up(tmp_path: Path) -> None:
    """With the fake models (tests/deploy/compose.test.yaml) over compose.yaml, the weights
    from a directory, and an edge subnet of its own so it can run beside another install."""
    if reason := docker_unreachable():
        pytest.skip(f"Docker is not reachable: {reason}")
    models = _model_folders(tmp_path / "models")
    backups = tmp_path / "backups"
    backups.mkdir(mode=0o700)
    prefix = f"10.{64 + int(uuid4().hex[:2], 16) % 64}.{int(uuid4().hex[:2], 16)}"
    made = _make(
        tmp_path,
        "test", "--address-limits", "off", "--backup-dir", str(backups),
        "--models-dir", str(models), "--set", f"OPENIT_EDGE_SUBNET_PREFIX={prefix}",
    )  # fmt: skip
    assert made.returncode == 0, made.output
    values = made.values()
    install = Bundle(
        project=f"openit-newenv-test-{uuid4().hex[:8]}",
        directory=made.repo,
        values=values,
    )
    with install:
        install.up()
        containers = install.containers()
        for service in LONG_RUNNING:
            health = containers[service]["State"].get("Health", {}).get("Status")
            assert health == "healthy", (service, install.logs([service]))
        for service in ONE_SHOT:
            assert containers[service]["State"]["ExitCode"] == 0, service
        install.published("proxy", 443)
