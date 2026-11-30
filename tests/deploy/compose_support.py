"""The bundle under test: `docker compose` over compose.yaml and tests/deploy/compose.test.yaml.

`bundle(directory)` writes a throwaway install into `directory` (a `.env` with random
secrets, a folder with a self-signed certificate for the two test domains, an empty ACME
challenge folder, a password list, a weights directory without weights and an empty
backup directory) under a project name of its own.
`up()` starts it; leaving the `with` block (or `down()`) removes its containers, networks,
volumes and app image, and the backups it wrote. proxy_support.py reaches its proxy.
`root` names a copy of the repository (`copy_repository`) to run the install from, for a
test that changes its files or runs a script that finds the repository from its own place.

The test override replaces the model servers with fake_vllm.py. Nothing the operator or
the developer has set reaches compose: `OPENIT_*` and `COMPOSE_*` are taken out of the
environment, and `--env-file` replaces a `.env` at the repository root.
"""

import json
import os
import secrets
import shutil
import subprocess
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import TracebackType
from typing import Any, Self
from uuid import uuid4

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

ROOT = Path(__file__).resolve().parents[2]
COMPOSE_FILE = ROOT / "compose.yaml"
TEST_OVERRIDE = ROOT / "tests" / "deploy" / "compose.test.yaml"
ENV_EXAMPLE = ROOT / "deploy" / "openit.env.example"

# `.test` names, not `.localhost`: a browser in a container takes their address from its
# hosts file, where it would send any `.localhost` name to itself.
DOMAIN = "openit.test"
AUTH_DOMAIN = "auth.openit.test"

# The install secrets: each one random, letters, digits, `-` and `_` only.
SECRET_NAMES = (
    "OPENIT_POSTGRES_PASSWORD",
    "OPENIT_APP_DB_PASSWORD",
    "OPENIT_KEYCLOAK_DB_PASSWORD",
    "OPENIT_WEB_CLIENT_SECRET",
    "OPENIT_BACKEND_CLIENT_SECRET",
    "OPENIT_SESSION_SECRET",
    "OPENIT_KEYCLOAK_CONFIG_SECRET",
    "OPENIT_VLLM_API_KEY",
)
# The weight folders the bundle serves unless the settings name others.
MODEL_FOLDERS = ("merged_A_1118_w4a16", "merged_B_1118_w4a16")
# Every setting compose refuses to start without.
REQUIRED = (
    "OPENIT_DOMAIN",
    "OPENIT_AUTH_DOMAIN",
    *SECRET_NAMES,
    "OPENIT_PASSWORD_LIST",
    "OPENIT_ADDRESS_LIMITS",
    "OPENIT_TLS_DIR",
    "OPENIT_ACME_WEBROOT",
    "OPENIT_BACKUP_DIR",
)

# compose.yaml's services, by kind.
ONE_SHOT = ("db-upgrade", "keycloak-config", "keycloak-master", "models-fetch")
LONG_RUNNING = ("postgres", "backup", "keycloak", "app", "proxy", "vllm-a", "vllm-b")

_UP_TIMEOUT_S = 1200
_WAIT_TIMEOUT_S = 600


def _write(path: Path, data: bytes, mode: int) -> Path:
    path.write_bytes(data)
    path.chmod(mode)
    return path


def _certificate(directory: Path) -> tuple[Path, Path]:
    """A self-signed certificate naming both test domains, and its key."""
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, DOMAIN)])
    now = datetime.now(UTC)
    certificate = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=5))
        .not_valid_after(now + timedelta(days=2))
        .add_extension(
            x509.SubjectAlternativeName([x509.DNSName(DOMAIN), x509.DNSName(AUTH_DOMAIN)]),
            critical=False,
        )
        .sign(key, hashes.SHA256())
    )
    cert_file = _write(
        directory / "tls.crt", certificate.public_bytes(serialization.Encoding.PEM), 0o644
    )
    key_file = _write(
        directory / "tls.key",
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        ),
        0o600,
    )
    return cert_file, key_file


def _model_folders(directory: Path) -> Path:
    """A weights directory as models-fetch wants it, without weights: the fake model
    servers read nothing. World-readable: in the bundle tests the app image reads it."""
    for folder in MODEL_FOLDERS:
        (directory / folder).mkdir(parents=True, exist_ok=True)
        (directory / folder).chmod(0o755)
        _write(directory / folder / "config.json", b"{}", 0o644)
    directory.chmod(0o755)
    return directory


def _default_values(directory: Path) -> dict[str, str]:
    # The proxy mounts both folders; nginx's workers, another user, read the challenge's.
    tls = directory / "tls"
    tls.mkdir(mode=0o755, exist_ok=True)
    _certificate(tls)
    acme = directory / "acme"
    acme.mkdir(exist_ok=True)
    acme.chmod(0o755)
    # Keycloak runs as a user of its own, so the mounted list must be world-readable.
    password_list = _write(
        directory / "passwords.txt", b"passwordpassword\nqwertyuiopasdfgh\n", 0o644
    )
    models = _model_folders(directory / "models")
    # Made here, so it is the test's own: the backup service writes root-owned rounds in it.
    backups = directory / "backups"
    backups.mkdir(mode=0o700, exist_ok=True)
    return {
        "OPENIT_DOMAIN": DOMAIN,
        "OPENIT_AUTH_DOMAIN": AUTH_DOMAIN,
        **{name: secrets.token_urlsafe(32) for name in SECRET_NAMES},
        "OPENIT_PASSWORD_LIST": str(password_list),
        # Docker Desktop shows every client as one address (ADR 0014).
        "OPENIT_ADDRESS_LIMITS": "off",
        # The proxy's certificate and key (tls.crt, tls.key), and certbot's --webroot.
        "OPENIT_TLS_DIR": str(tls),
        "OPENIT_ACME_WEBROOT": str(acme),
        # Weights already on this computer, so models-fetch downloads nothing.
        "OPENIT_MODELS_DIR": str(models),
        "OPENIT_BACKUP_DIR": str(backups),
        # A network of this install's own: the proxy has a fixed address on `edge`, and
        # Docker refuses a second network on the same subnet.
        "OPENIT_EDGE_SUBNET_PREFIX": f"10.{64 + secrets.randbelow(64)}.{secrets.randbelow(256)}",
    }


def clean_environment() -> dict[str, str]:
    """The process environment without what compose would interpolate or be steered by."""
    return {
        name: value
        for name, value in os.environ.items()
        if not name.startswith(("OPENIT_", "COMPOSE_"))
    }


@dataclass
class Bundle:
    """One throwaway install under its own compose project name."""

    project: str
    directory: Path
    values: dict[str, str]
    # Further override files a test adds, after the test override.
    extra_files: tuple[Path, ...] = ()
    # The repository the compose files are read from: this one, or a test's copy of it.
    root: Path = ROOT

    @property
    def env_file(self) -> Path:
        return self.directory / ".env"

    @property
    def app_image(self) -> str:
        return f"{self.project}-app"

    def write_env(self, values: Mapping[str, str]) -> None:
        """Replace the `.env` file; `values` itself is left alone."""
        text = "".join(f"{name}={value}\n" for name, value in values.items())
        _write(self.env_file, text.encode(), 0o600)

    def compose(
        self,
        *args: str,
        override: bool = True,
        check: bool = True,
        timeout: int = 300,
    ) -> subprocess.CompletedProcess[str]:
        """`docker compose` on this install. `override=False` is what the operator runs:
        compose.yaml alone."""
        files = [self.root / COMPOSE_FILE.relative_to(ROOT)]
        if override:
            files += [self.root / TEST_OVERRIDE.relative_to(ROOT), *self.extra_files]
        command = ["docker", "compose", "--project-name", self.project]
        command += ["--env-file", str(self.env_file)]
        for file in files:
            command += ["--file", str(file)]
        result = subprocess.run(
            [*command, *args],
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
            env=clean_environment(),
        )
        if check and result.returncode != 0:
            raise RuntimeError(f"docker compose {' '.join(args[:3])} failed:\n{result.stderr}")
        return result

    def config(self, *, override: bool = True) -> dict[str, Any]:
        """The merged and interpolated compose model."""
        result = self.compose("config", "--format", "json", override=override)
        model: dict[str, Any] = json.loads(result.stdout)
        return model

    def up(self, *args: str) -> None:
        """Build, start and wait until every service is healthy and every one-shot has
        succeeded. A failure carries the logs."""
        result = self.compose(
            "up",
            "--detach",
            "--build",
            "--wait",
            "--wait-timeout",
            str(_WAIT_TIMEOUT_S),
            *args,
            check=False,
            timeout=_UP_TIMEOUT_S,
        )
        if result.returncode != 0:
            raise RuntimeError(f"up failed:\n{result.stderr[-4000:]}\n{self.logs()}")

    def published(self, service: str, port: int) -> int:
        """The loopback port the test override published the service's `port` on. It
        changes when the container is made again."""
        address = self.compose("port", service, str(port)).stdout.strip()
        host, _, number = address.rpartition(":")
        if host != "127.0.0.1":
            raise RuntimeError(f"{service}:{port} is published on {address!r}")
        return int(number)

    def exec(
        self, service: str, *command: str, check: bool = True
    ) -> subprocess.CompletedProcess[str]:
        """Run a command in the service's running container."""
        return self.compose("exec", "--no-TTY", service, *command, check=check)

    def python(self, service: str, script: str, *args: str) -> str:
        """Run a Python script in a service built on the app image; its output."""
        return self.exec(service, "python3", "-I", "-c", script, *args).stdout

    def containers(self) -> dict[str, dict[str, Any]]:
        """`docker inspect` of every container of the install, by service name."""
        ids = self.compose("ps", "--all", "--quiet").stdout.split()
        if not ids:
            return {}
        inspected = subprocess.run(
            ["docker", "inspect", *ids], capture_output=True, text=True, timeout=60, check=True
        )
        return {
            entry["Config"]["Labels"]["com.docker.compose.service"]: entry
            for entry in json.loads(inspected.stdout)
        }

    def logs(self, services: Sequence[str] = (), *, tail: int = 40) -> str:
        return self.compose(
            "logs", "--no-color", "--tail", str(tail), *services, check=False
        ).stdout

    def remove_backups(self) -> None:
        """Empty the backup directory. Its rounds are root's, readable by root only, so
        root in the backup service's image removes them."""
        backups = Path(self.values.get("OPENIT_BACKUP_DIR", ""))
        if not backups.is_absolute() or not backups.is_dir() or not any(backups.iterdir()):
            return
        self.compose(
            "run", "--rm", "--no-deps", "--entrypoint", "find", "backup",
            "/backups", "-mindepth", "1", "-delete",
            check=False,
        )  # fmt: skip

    def down(self) -> None:
        """Remove the containers, networks, volumes, backups and the app image."""
        self.remove_backups()
        self.compose("down", "--volumes", "--remove-orphans", "--timeout", "10", check=False)
        subprocess.run(
            ["docker", "image", "rm", "--force", self.app_image],
            capture_output=True,
            timeout=120,
            check=False,
        )

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.down()


def bundle(tmp_path: Path, *, env: Mapping[str, str] | None = None, root: Path = ROOT) -> Bundle:
    """A throwaway install in `tmp_path`, not started yet; `env` adds to or replaces the
    `.env` values. Use it as a context manager, which removes it again."""
    install = Bundle(
        project=f"openit-bundle-test-{uuid4().hex[:8]}",
        directory=tmp_path,
        values={**_default_values(tmp_path), **(env or {})},
        root=root,
    )
    install.write_env(install.values)
    return install


def copy_repository(destination: Path) -> Path:
    """The working tree's files in `destination`, without what git ignores: what an
    operator has. For `bundle(..., root=...)` when a test changes files or runs a script
    that finds the repository from its own place."""
    listed = subprocess.run(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=60,
        check=True,
    )
    for name in filter(None, listed.stdout.split("\0")):
        source = ROOT / name
        if not source.is_file():  # Deleted, not committed yet.
            continue
        target = destination / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)  # With its mode: mounted files must stay readable.
    return destination
