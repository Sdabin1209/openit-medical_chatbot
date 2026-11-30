"""The settings-file maker (design 2026-11-30-env-maker): deploy/new-env.sh.

`deploy/new-env.sh test|prod [options]` writes the install's `.env` at the repository root,
mode 0600, from deploy/openit.env.example: every setting the sample requires, the secrets
new and random, the rest from the options or, on a terminal, from questions. Test mode
names the two `.localhost` names (RFC 6761: a browser on the server takes them to
127.0.0.1 with no hosts file), makes a self-signed certificate for them in the git-ignored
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
import pwd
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
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

import pytest
from cryptography import x509

from tests.deploy.compose_support import (
    LONG_RUNNING,
    ONE_SHOT,
    ROOT,
    SECRET_NAMES,
    Bundle,
    _certificate,
    _model_folders,
    clean_environment,
)
from tests.deploy.proxy_support import Proxy
from tests.support.docker_probe import docker_unreachable
from tests.support.keycloak import page_forms

SCRIPT: Final = ROOT / "deploy" / "new-env.sh"
# Test mode's names. Not the suite's own `.test` names (compose_support): a browser on
# the server, the test install's only client, resolves `.localhost` names to itself.
TEST_DOMAIN: Final = "openit.localhost"
TEST_AUTH_DOMAIN: Final = "auth.openit.localhost"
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


# A stand-in `docker` for test mode's two checks: `docker compose version --short` says
# FAKE_COMPOSE_VERSION, `docker compose ... config --format yaml` prints the proxy's ports
# as FAKE_PORTS says (as Compose writes them) or fails. Each call, and whether the
# `--env-file` it was given existed then, goes to FAKE_DOCKER_LOG.
_FAKE_DOCKER: Final = r"""#!/bin/bash
env_file=
previous=
for arg in "$@"; do
    [[ $previous != --env-file ]] || env_file=$arg
    previous=$arg
done
echo "$* env-file-exists=$([[ -s $env_file ]] && echo yes || echo no)" >>"$FAKE_DOCKER_LOG"
case " $* " in
*" version --short "*) echo "${FAKE_COMPOSE_VERSION:-2.40.3}" ;;
*" config "*)
    case ${FAKE_PORTS:-loopback} in
    fail) echo "a compose error" >&2; exit 1 ;;
    loopback) first="host_ip: 127.0.0.1" ;;
    public) first="host_ip: 0.0.0.0" ;;
    every) first="protocol: tcp" ;;
    none) printf 'name: openit-intake\nservices:\n  app:\n    image: x\n'; exit 0 ;;
    esac
    cat <<EOF
name: openit-intake
services:
  app:
    image: x
    networks:
      edge: null
  proxy:
    image: nginx
    ports:
      - mode: ingress
        $first
        target: 80
        published: "80"
        protocol: tcp
      - mode: ingress
        host_ip: 127.0.0.1
        target: 8443
        published: "8443"
        protocol: tcp
    volumes:
      - type: bind
        source: /x
        target: /y
networks:
  edge:
    internal: true
EOF
    ;;
*) echo "fake docker: unexpected $*" >&2; exit 1 ;;
esac
"""


def _fake_docker(directory: Path) -> Path:
    bin_dir = directory / "fake-docker-bin"
    bin_dir.mkdir(exist_ok=True)
    docker = bin_dir / "docker"
    docker.write_text(_FAKE_DOCKER, encoding="utf-8")
    docker.chmod(0o755)
    return bin_dir


def _docker_calls(directory: Path) -> list[str]:
    log = directory / "docker-calls"
    return log.read_text(encoding="utf-8").splitlines() if log.exists() else []


def _make(
    tmp_path: Path,
    *args: str,
    repo: Path | None = None,
    env: Mapping[str, str] | None = None,
    real_docker: bool = False,
    first_on_path: Path | None = None,
) -> Made:
    """The maker of a repository copy, run from outside it with stdin not a terminal; with
    the stand-in docker unless `real_docker`, and `first_on_path` before everything."""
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
        env=_environment(tmp_path, real_docker, first_on_path, env),
    )
    return Made(result.returncode, result.stdout, repo)


def _environment(
    tmp_path: Path,
    real_docker: bool = False,
    first_on_path: Path | None = None,
    env: Mapping[str, str] | None = None,
) -> dict[str, str]:
    environment = clean_environment()
    path = environment.get("PATH", "/usr/bin:/bin")
    if not real_docker:
        path = f"{_fake_docker(tmp_path)}:{path}"
        environment["FAKE_DOCKER_LOG"] = str(tmp_path / "docker-calls")
    if first_on_path is not None:
        path = f"{first_on_path}:{path}"
    return {**environment, "PATH": path, **(env or {})}


def _token_file(tmp_path: Path, token: str = TOKEN) -> Path:
    tmp_path.mkdir(parents=True, exist_ok=True)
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
    tls: Path  # holding tls.crt and tls.key
    acme: Path
    passwords: Path
    models: Path


def _prod_files(directory: Path) -> ProdFiles:
    directory.mkdir(parents=True, exist_ok=True)
    tls = directory / "tls"
    tls.mkdir(mode=0o755)
    _certificate(tls)
    acme = directory / "acme"
    acme.mkdir(mode=0o755)
    passwords = directory / "passwords.txt"
    passwords.write_text("passwordpassword\n", encoding="utf-8")
    passwords.chmod(0o644)
    return ProdFiles(tls, acme, passwords, _model_folders(directory / "models"))


def _prod_args(files: ProdFiles, *extra: str, backups: str = "/srv/openit-backups") -> list[str]:
    return [
        "prod", "--domain", "openit.example.org", "--auth-domain", "auth.openit.example.org",
        "--tls-dir", str(files.tls), "--acme-webroot", str(files.acme),
        "--password-list", str(files.passwords), "--address-limits", "off",
        "--backup-dir", backups, "--models-dir", str(files.models), *extra,
    ]  # fmt: skip


def _without(args: list[str], *options: str) -> list[str]:
    """`args` without each of `options` and its value."""
    kept = list(args)
    for option in options:
        index = kept.index(option)
        del kept[index : index + 2]
    return kept


def _default_folders_args(files: ProdFiles) -> list[str]:
    """Prod mode with the certificate and challenge folders left to their defaults."""
    return _without(_prod_args(files), "--tls-dir", "--acme-webroot")


def _certbot_line(webroot: Path, repo: Path) -> str:
    """The command the operator runs once the bundle is up (plan, Global Constraints)."""
    return (
        f"sudo certbot certonly --webroot -w {webroot}"
        " -d openit.example.org -d auth.openit.example.org"
        f" --deploy-hook {repo}/deploy/tls-renewed.sh"
    )


def _lines(output: str) -> list[str]:
    return [line.strip() for line in output.splitlines()]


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


@pytest.mark.parametrize(
    "path", ["test-tls/tls.key", "tls/tls.key", "tls/tls.crt", "tls-acme/.well-known/x"]
)
def test_the_generated_certificates_cannot_be_committed(path: str) -> None:
    ignored = subprocess.run(
        ["git", "check-ignore", "--quiet", "--no-index", path], cwd=ROOT, timeout=30, check=False
    )
    assert ignored.returncode == 0, path


def test_help_describes_the_default_folders_and_the_placeholder(tmp_path: Path) -> None:
    made = _make(tmp_path, "--help")

    assert made.returncode == 0, made.output
    assert "tls/" in made.output and "tls-acme/" in made.output
    assert "placeholder" in made.output
    assert "self-signed" in made.output
    assert "never overwritten" in made.output
    assert "plain files" in made.output


def test_the_sample_says_the_certificate_files_are_plain_files() -> None:
    sample = (ROOT / "deploy" / "openit.env.example").read_text(encoding="utf-8")
    assert "plain files, not links" in sample


# --- What it writes -----------------------------------------------------------------------


def test_test_mode_fills_every_required_setting(tmp_path: Path) -> None:
    made = _make(tmp_path, *_test_args(tmp_path))

    assert made.returncode == 0, made.output
    values = made.values()
    assert {name for name in _required() if values.get(name)} == set(_required())
    assert values["OPENIT_DOMAIN"] == TEST_DOMAIN
    assert values["OPENIT_AUTH_DOMAIN"] == TEST_AUTH_DOMAIN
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
    folder = Path(made.values()["OPENIT_TLS_DIR"])
    assert folder == made.repo.resolve() / "test-tls"
    cert_file, key_file = folder / "tls.crt", folder / "tls.key"
    certificate = x509.load_pem_x509_certificate(cert_file.read_bytes())
    names = certificate.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
    assert set(names.get_values_for_type(x509.DNSName)) == {TEST_DOMAIN, TEST_AUTH_DOMAIN}
    assert certificate.subject.rfc4514_string() == f"CN={TEST_DOMAIN}"
    assert stat.S_IMODE(key_file.stat().st_mode) == 0o600
    assert b"PRIVATE KEY" in key_file.read_bytes()


def test_test_mode_makes_the_acme_challenge_folder(tmp_path: Path) -> None:
    """Under test-tls/, readable by nginx's workers although the script runs with umask 077."""
    made = _make(tmp_path, *_test_args(tmp_path))

    assert made.returncode == 0, made.output
    webroot = Path(made.values()["OPENIT_ACME_WEBROOT"])
    assert webroot == made.repo.resolve() / "test-tls" / "acme"
    assert webroot.is_dir()
    assert stat.S_IMODE(webroot.stat().st_mode) == 0o755
    assert stat.S_IMODE(webroot.parent.stat().st_mode) == 0o755


def test_prod_mode_fills_every_required_setting_from_the_options(tmp_path: Path) -> None:
    files = _prod_files(tmp_path / "files")
    made = _make(tmp_path, *_prod_args(files))

    assert made.returncode == 0, made.output
    values = made.values()
    assert {name for name in _required() if values.get(name)} == set(_required())
    assert values["OPENIT_DOMAIN"] == "openit.example.org"
    assert values["OPENIT_AUTH_DOMAIN"] == "auth.openit.example.org"
    assert values["OPENIT_TLS_DIR"] == str(files.tls)
    assert values["OPENIT_ACME_WEBROOT"] == str(files.acme)
    assert values["OPENIT_PASSWORD_LIST"] == str(files.passwords)
    assert values["OPENIT_ADDRESS_LIMITS"] == "off"
    assert values["OPENIT_MODELS_DIR"] == str(files.models)
    assert "COMPOSE_FILE" not in values
    assert not any(name.startswith("OPENIT_HF_") for name in values)


def test_prod_mode_makes_the_folders_and_a_placeholder_certificate_by_default(
    tmp_path: Path,
) -> None:
    """Design 2026-12-01-tls-renewal, "검토 뒤 정한 것" 1: no root needed, the proxy can
    start before the first issuance, and nginx's workers can read the challenge folder."""
    made = _make(tmp_path, *_default_folders_args(_prod_files(tmp_path / "files")))

    assert made.returncode == 0, made.output
    values = made.values()
    repo = made.repo.resolve()
    folder, webroot = repo / "tls", repo / "tls-acme"
    assert values["OPENIT_TLS_DIR"] == str(folder)
    assert values["OPENIT_ACME_WEBROOT"] == str(webroot)
    for made_folder in (folder, webroot):
        assert made_folder.is_dir()
        assert stat.S_IMODE(made_folder.stat().st_mode) == 0o755, made_folder
    cert_file, key_file = folder / "tls.crt", folder / "tls.key"
    assert stat.S_IMODE(cert_file.stat().st_mode) == 0o644
    assert stat.S_IMODE(key_file.stat().st_mode) == 0o600
    assert b"PRIVATE KEY" in key_file.read_bytes()
    certificate = x509.load_pem_x509_certificate(cert_file.read_bytes())
    names = certificate.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
    assert set(names.get_values_for_type(x509.DNSName)) == {
        "openit.example.org",
        "auth.openit.example.org",
    }
    assert certificate.subject.rfc4514_string() == "CN=openit.example.org"
    assert sorted(path.name for path in folder.iterdir()) == ["tls.crt", "tls.key"]
    assert list(webroot.iterdir()) == []
    assert "placeholder" in made.output


def test_an_empty_given_certificate_folder_gets_the_placeholder(tmp_path: Path) -> None:
    files = _prod_files(tmp_path / "files")
    for name in ("tls.crt", "tls.key"):
        (files.tls / name).unlink()
    made = _make(tmp_path, *_prod_args(files))

    assert made.returncode == 0, made.output
    assert made.values()["OPENIT_TLS_DIR"] == str(files.tls)
    certificate = x509.load_pem_x509_certificate((files.tls / "tls.crt").read_bytes())
    names = certificate.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
    assert "auth.openit.example.org" in names.get_values_for_type(x509.DNSName)
    assert stat.S_IMODE((files.tls / "tls.key").stat().st_mode) == 0o600


def test_a_second_run_keeps_the_certificate_in_the_default_folder(tmp_path: Path) -> None:
    """Review focus 4: once certbot has put a real certificate there, a new `.env` never
    puts a placeholder over it."""
    files = _prod_files(tmp_path / "files")
    first = _make(tmp_path, *_default_folders_args(files))
    assert first.returncode == 0, first.output
    folder = first.repo / "tls"
    (folder / "tls.crt").write_bytes(b"the real certificate\n")
    (folder / "tls.key").write_bytes(b"the real key\n")
    first.env_file.unlink()

    second = _make(tmp_path, *_default_folders_args(files), repo=first.repo)

    assert second.returncode == 0, second.output
    assert (folder / "tls.crt").read_bytes() == b"the real certificate\n"
    assert (folder / "tls.key").read_bytes() == b"the real key\n"
    assert sorted(path.name for path in folder.iterdir()) == ["tls.crt", "tls.key"]
    assert "placeholder" not in second.output


def test_a_given_certificate_folder_keeps_its_files(tmp_path: Path) -> None:
    files = _prod_files(tmp_path / "files")
    before = {name: (files.tls / name).read_bytes() for name in ("tls.crt", "tls.key")}

    made = _make(tmp_path, *_prod_args(files))

    assert made.returncode == 0, made.output
    assert {name: (files.tls / name).read_bytes() for name in before} == before


def test_the_next_steps_give_the_certbot_line(tmp_path: Path) -> None:
    """The plan's command with the install's names, its webroot and the deploy hook's
    absolute path, whether the folders are the defaults or given."""
    files = _prod_files(tmp_path / "files")
    default = _make(tmp_path, *_default_folders_args(files))
    given = _make(tmp_path, *_prod_args(files))

    assert default.returncode == 0, default.output
    assert given.returncode == 0, given.output
    repo = default.repo.resolve()
    assert _certbot_line(repo / "tls-acme", repo) in _lines(default.output)
    assert _certbot_line(files.acme, given.repo.resolve()) in _lines(given.output)
    up = _lines(default.output).index("docker compose up -d --build --force-recreate")
    assert up < _lines(default.output).index(_certbot_line(repo / "tls-acme", repo))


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
    # A browser on the server opens the two names; reaching the server from elsewhere is
    # the operator's own business, so no tunnel or hosts file is described.
    assert f"https://{TEST_DOMAIN}/" in made.output
    assert f"https://{TEST_AUTH_DOMAIN}/admin/openit/console/" in made.output
    assert "127.0.0.1:443" in made.output
    assert "127.0.0.1:8443" in made.output
    assert "private window" in made.output
    assert "ssh" not in made.output
    assert "hosts" not in made.output


def test_prod_mode_names_no_test_address(tmp_path: Path) -> None:
    made = _make(tmp_path, *_prod_args(_prod_files(tmp_path / "files")))

    assert made.returncode == 0, made.output
    assert "localhost" not in made.output


def test_special_characters_in_a_path_are_written_safely(tmp_path: Path) -> None:
    files = _prod_files(tmp_path / SPECIAL)
    backups = f"/srv/{SPECIAL}"
    made = _make(tmp_path, *_prod_args(files, backups=backups))

    assert made.returncode == 0, made.output
    values = made.values()
    assert values["OPENIT_TLS_DIR"] == str(files.tls)
    assert values["OPENIT_ACME_WEBROOT"] == str(files.acme)
    assert values["OPENIT_BACKUP_DIR"] == backups
    # compose config writes a "$" as "$$", so that its output reads back the same.
    model = json.loads(json.dumps(_config(made)).replace("$$", "$"))
    assert model["services"]["backup"]["environment"]["OPENIT_BACKUP_DIR"] == backups
    bound = {mount["target"]: mount["source"] for mount in model["services"]["proxy"]["volumes"]}
    assert bound["/etc/nginx/certs"] == str(files.tls)
    assert bound["/srv/acme"] == str(files.acme)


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
        (("--tls-dir", "/srv"), "--tls-dir"),
        (("--acme-webroot", "/srv"), "--acme-webroot"),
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
        ("--tls-dir", "/nonexistent/tls", "OPENIT_TLS_DIR"),
        ("--tls-dir", "tls", "OPENIT_TLS_DIR"),
        ("--acme-webroot", "/nonexistent/acme", "OPENIT_ACME_WEBROOT"),
        ("--acme-webroot", "acme", "OPENIT_ACME_WEBROOT"),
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


@pytest.mark.parametrize("missing", ["tls.crt", "tls.key"])
def test_a_certificate_folder_without_both_files_is_refused_by_option_name(
    tmp_path: Path, missing: str
) -> None:
    files = _prod_files(tmp_path / "files")
    (files.tls / missing).unlink()
    made = _make(tmp_path, *_prod_args(files))

    assert made.returncode == 2, made.output
    assert "--tls-dir" in made.output and "OPENIT_TLS_DIR" in made.output
    assert missing in made.output
    assert not made.env_file.exists()


_SETTING_OF: Final = {"--tls-dir": "OPENIT_TLS_DIR", "--acme-webroot": "OPENIT_ACME_WEBROOT"}


@pytest.mark.parametrize("option", ["--tls-dir", "--acme-webroot"])
@pytest.mark.parametrize("how", ["missing", "unwritable"])
def test_a_given_folder_that_is_missing_or_unwritable_is_refused_with_the_line_to_make_it(
    tmp_path: Path, option: str, how: str
) -> None:
    """Design "검토 뒤 정한 것" 1: a folder other than the default must exist and be
    writable; the refusal names it and says how to make it, as for the backups."""
    if how == "unwritable" and os.geteuid() == 0:
        pytest.skip("root can write in any folder")
    files = _prod_files(tmp_path / "files")
    args = _prod_args(files)
    folder = Path(args[args.index(option) + 1])
    if how == "missing":
        folder = tmp_path / "not made yet"
        args[args.index(option) + 1] = str(folder)
    else:
        folder.chmod(0o555)
    try:
        made = _make(tmp_path, *args)
    finally:
        if folder.exists():
            folder.chmod(0o755)

    assert made.returncode == 2, made.output
    assert option in made.output and _SETTING_OF[option] in made.output
    line = next(line for line in _lines(made.output) if line.startswith("sudo install -d"))
    assert line.endswith(str(folder).replace(" ", "\\ ")), line
    assert f"-o {pwd.getpwuid(os.geteuid()).pw_name}" in line, line
    assert not made.env_file.exists()
    assert not (made.repo / "tls").exists() and not (made.repo / "tls-acme").exists()
    assert how == "unwritable" or not folder.exists()


@pytest.mark.parametrize("name", ["tls.crt", "tls.key"])
def test_a_link_in_the_certificate_folder_is_refused(tmp_path: Path, name: str) -> None:
    """A link passes on the host but points nowhere inside the proxy (its target, such as
    /etc/letsencrypt/live/..., is not mounted): the two must be plain files."""
    files = _prod_files(tmp_path / "files")
    real = tmp_path / "files" / f"real-{name}"
    (files.tls / name).rename(real)
    (files.tls / name).symlink_to(real)
    made = _make(tmp_path, *_prod_args(files))

    assert made.returncode == 2, made.output
    assert "--tls-dir" in made.output and "OPENIT_TLS_DIR" in made.output
    assert name in made.output and "plain files" in made.output
    assert not made.env_file.exists()


@pytest.mark.parametrize("option", ["--tls-dir", "--acme-webroot"])
def test_a_file_for_a_folder_is_refused_by_option_name(tmp_path: Path, option: str) -> None:
    files = _prod_files(tmp_path / "files")
    args = _prod_args(files)
    args[args.index(option) + 1] = str(files.tls / "tls.crt")
    made = _make(tmp_path, *args)

    assert made.returncode == 2, made.output
    assert option in made.output
    assert not made.env_file.exists()


@pytest.mark.parametrize("option", ["--tls-cert", "--tls-key"])
def test_the_old_certificate_options_are_unknown(tmp_path: Path, option: str) -> None:
    files = _prod_files(tmp_path / "files")
    made = _make(tmp_path, *_prod_args(files, option, str(files.tls / "tls.crt")))

    assert made.returncode == 2, made.output
    assert f"unknown option {option}" in made.output
    assert not made.env_file.exists()


@pytest.mark.parametrize("mode", [0o700, 0o750, 0o751, 0o754], ids=oct)
@pytest.mark.parametrize("given", [True, False], ids=["given", "default"])
def test_a_challenge_folder_others_cannot_read_and_search_is_refused(
    tmp_path: Path, mode: int, given: bool
) -> None:
    """nginx's workers, another user, read the challenge files certbot writes there: the
    folder, given or the default one already there, must be readable and searchable by
    others, as the password list must be readable."""
    files = _prod_files(tmp_path / "files")
    repo = _copy(tmp_path)
    if given:
        args, webroot = _prod_args(files), files.acme
    else:
        args, webroot = _without(_prod_args(files), "--acme-webroot"), repo / "tls-acme"
        webroot.mkdir()
    webroot.chmod(mode)
    made = _make(tmp_path, *args, repo=repo)

    assert made.returncode == 2, made.output
    assert "OPENIT_ACME_WEBROOT (--acme-webroot)" in made.output
    assert f"chmod a+rx {webroot.resolve()}" in made.output
    assert not made.env_file.exists()


@pytest.mark.parametrize("mode", [0o755, 0o705, 0o775], ids=oct)
@pytest.mark.parametrize("given", [True, False], ids=["given", "default"])
def test_a_challenge_folder_others_can_read_and_search_is_taken(
    tmp_path: Path, mode: int, given: bool
) -> None:
    files = _prod_files(tmp_path / "files")
    repo = _copy(tmp_path)
    if given:
        args, webroot = _prod_args(files), files.acme
    else:
        args, webroot = _without(_prod_args(files), "--acme-webroot"), repo / "tls-acme"
        webroot.mkdir()
    webroot.chmod(mode)
    made = _make(tmp_path, *args, repo=repo)

    assert made.returncode == 0, made.output
    assert made.values()["OPENIT_ACME_WEBROOT"] == str(webroot.resolve())
    assert stat.S_IMODE(webroot.stat().st_mode) == mode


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


def _failing(tmp_path: Path, name: str, body: str) -> Path:
    """A directory with a stand-in `name` that runs `body`."""
    fake = tmp_path / f"failing-{name}"
    fake.mkdir()
    (fake / name).write_text(f"#!/bin/bash\n{body}\n", encoding="utf-8")
    (fake / name).chmod(0o755)
    return fake


def _settings_files(made: Made) -> list[str]:
    return [path.name for path in made.repo.iterdir() if path.name.startswith(".env")]


def test_a_failure_before_writing_leaves_no_settings_file(tmp_path: Path) -> None:
    """openssl fails after the checks: neither `.env` nor its temporary file is left."""
    fake = _failing(tmp_path, "openssl", "exit 1")
    made = _make(tmp_path, *_test_args(tmp_path), first_on_path=fake)

    assert made.returncode == 4, made.output
    assert _settings_files(made) == []


# The stand-in `ln` gets `-T -- <temporary file> .env`: it notes how much of the file was
# written by then, then fails or has the script stopped.
_LN_SIZE = 'wc -c <"$3" >"$FAKE_LN_LOG"'


@pytest.mark.parametrize(
    ("body", "code"),
    [
        (f"{_LN_SIZE}; exit 1", 4),
        (f"{_LN_SIZE}; kill -TERM $PPID; sleep 0.2; exit 1", 143),
    ],
    ids=["link-fails", "terminated"],
)
def test_a_run_stopped_after_the_file_is_written_leaves_no_settings_file(
    tmp_path: Path, body: str, code: int
) -> None:
    """Stopped when the whole file is written but not yet in place (a failing `ln`, or
    SIGTERM): neither `.env` nor its temporary file is left. A script that wrote .env
    directly would leave a whole .env here."""
    fake = _failing(tmp_path, "ln", body)
    log = tmp_path / "ln-size"
    made = _make(tmp_path, *_test_args(tmp_path), first_on_path=fake, env={"FAKE_LN_LOG": str(log)})

    assert made.returncode == code, made.output
    assert _settings_files(made) == []
    assert log.exists(), "the file was never put in place through ln"
    assert int(log.read_text(encoding="utf-8")) > 1000, "the file was written by then"


# --- Test mode's Compose checks -----------------------------------------------------------


@pytest.mark.parametrize("version", ["2.24.3", "v2.20.2", "1.29.2", "2.24.3-desktop.1", "junk"])
def test_test_mode_refuses_a_compose_that_cannot_override_the_ports(
    tmp_path: Path, version: str
) -> None:
    """`ports: !override` (deploy/compose.loopback.yaml) needs Compose 2.24.4 or later."""
    made = _make(tmp_path, *_test_args(tmp_path), env={"FAKE_COMPOSE_VERSION": version})

    assert made.returncode == 4, made.output
    assert version in made.output and "2.24.4" in made.output
    assert _settings_files(made) == []


@pytest.mark.parametrize("version", ["2.24.4", "v2.40.3", "2.40.3-desktop.1", "5.7.1", "10.0.0"])
def test_test_mode_takes_a_compose_that_can(tmp_path: Path, version: str) -> None:
    made = _make(tmp_path, *_test_args(tmp_path), env={"FAKE_COMPOSE_VERSION": version})

    assert made.returncode == 0, made.output


def test_test_mode_without_docker_compose_is_refused(tmp_path: Path) -> None:
    fake = _failing(tmp_path, "docker", "exit 1")
    made = _make(tmp_path, *_test_args(tmp_path), first_on_path=fake)

    assert made.returncode == 4, made.output
    assert "docker compose" in made.output
    assert _settings_files(made) == []


def test_test_mode_checks_the_written_file_before_it_is_in_place(tmp_path: Path) -> None:
    made = _make(tmp_path, *_test_args(tmp_path))

    assert made.returncode == 0, made.output
    configs = [call for call in _docker_calls(tmp_path) if " config " in call]
    assert len(configs) == 1, _docker_calls(tmp_path)
    assert f"--project-directory {made.repo.resolve()}" in configs[0]
    assert re.search(r"--env-file \S*/\.env\.new\.\S+ ", configs[0]), configs[0]
    assert configs[0].endswith("env-file-exists=yes")


@pytest.mark.parametrize(
    ("ports", "named"),
    [
        ("public", "0.0.0.0"),
        ("every", "every address"),
        ("none", "no published port"),
        ("fail", "a compose error"),
    ],
)
def test_test_mode_refuses_a_file_that_would_publish_beyond_the_loopback(
    tmp_path: Path, ports: str, named: str
) -> None:
    made = _make(tmp_path, *_test_args(tmp_path), env={"FAKE_PORTS": ports})

    assert made.returncode == 4, made.output
    assert named in made.output
    assert _settings_files(made) == []
    assert TOKEN not in made.output


@pytest.mark.parametrize("name", ["COMPOSE_FILE", "COMPOSE_ENV_FILES"])
def test_test_mode_refuses_a_compose_setting_that_would_replace_the_files_line(
    tmp_path: Path, name: str
) -> None:
    made = _make(tmp_path, *_test_args(tmp_path), env={name: "compose.yaml"})

    assert made.returncode == 2, made.output
    assert name in made.output
    assert _settings_files(made) == []


def test_prod_mode_needs_no_docker(tmp_path: Path) -> None:
    fake = _failing(tmp_path, "docker", "exit 1")
    made = _make(tmp_path, *_prod_args(_prod_files(tmp_path / "files")), first_on_path=fake)

    assert made.returncode == 0, made.output


# --- The token file -----------------------------------------------------------------------


@pytest.mark.parametrize("mode", [0o640, 0o604, 0o644])
def test_a_token_file_others_can_read_is_warned_about(tmp_path: Path, mode: int) -> None:
    args = _test_args(tmp_path)
    Path(args[args.index("--hf-token-file") + 1]).chmod(mode)
    made = _make(tmp_path, *args)

    assert made.returncode == 0, made.output
    assert "warning" in made.output and "--hf-token-file" in made.output
    assert TOKEN not in made.output


def test_a_token_file_of_the_owner_only_is_not_warned_about(tmp_path: Path) -> None:
    made = _make(tmp_path, *_test_args(tmp_path))

    assert made.returncode == 0, made.output
    assert "warning" not in made.output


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
        env=_environment(cwd),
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
    """With the real docker CLI: the script's own checks pass, and so does the operator's."""
    _require_compose_cli()
    made = _make(
        tmp_path,
        *_test_args(tmp_path, "--set", "OPENIT_VLLM_GPU_MEMORY_UTILIZATION=0.225"),
        real_docker=True,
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


def test_a_token_with_special_characters_reaches_models_fetch_unchanged(tmp_path: Path) -> None:
    _require_compose_cli()
    token = "hf_a$b\"c\\d#e'f${X}"
    args = _test_args(tmp_path)
    args[args.index("--hf-token-file") + 1] = str(_token_file(tmp_path / "special", token))
    made = _make(tmp_path, *args, real_docker=True)
    assert made.returncode == 0, made.output
    assert made.values()["OPENIT_HF_TOKEN"] == token

    # compose config writes a "$" as "$$", so that its output reads back the same.
    environment = _config(made)["services"]["models-fetch"]["environment"]
    assert environment["OPENIT_HF_TOKEN"].replace("$$", "$") == token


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
        real_docker=True,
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
        _the_localhost_names_lead_through_the_proxy(install, values)


def _the_localhost_names_lead_through_the_proxy(install: Bundle, values: Mapping[str, str]) -> None:
    """Requests for the `.localhost` names (sent to the published loopback ports, the names
    in TLS and `Host`, like curl's --resolve) are checked against the written certificate,
    and the login redirect, Keycloak's acceptance of it and both issuers carry the names."""
    proxy = Proxy(install)
    assert proxy.certificate == Path(values["OPENIT_TLS_DIR"]) / "tls.crt"
    app, auth = f"https://{TEST_DOMAIN}", f"https://{TEST_AUTH_DOMAIN}"
    with proxy.client() as client:
        start = client.get(f"{app}/auth/login")
        assert start.status_code == 302, start.text
        location = start.headers["location"]
        assert location.startswith(f"{auth}/realms/openit/protocol/openid-connect/auth?")
        query = parse_qs(urlsplit(location).query)
        assert query["redirect_uri"] == [f"{app}/auth/callback"]
        page = client.get(location)
        assert page.status_code == 200, page.text
        assert "kc-form-login" in page_forms(page.text).actions
        for base, realm in ((auth, "openit"), (f"{auth}:8443", "master")):
            found = client.get(f"{base}/realms/{realm}/.well-known/openid-configuration")
            assert found.status_code == 200, (realm, found.text)
            assert found.json()["issuer"] == f"{base}/realms/{realm}"
        console = client.get(f"{auth}/admin/openit/console/")
        assert console.status_code == 200, console.text
