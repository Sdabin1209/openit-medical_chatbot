"""A certificate issued and renewed end to end, against Let's Encrypt's test server (ADR 0019).

One install, run from a copy of the repository with its `.env` at the copy's root as an
operator's is, starts with a self-signed placeholder in its certificate folder. Pebble,
Let's Encrypt's ACME test server, runs on the proxy's public network, where both names are
the proxy's address, so it checks each HTTP-01 challenge on the proxy's port 80. certbot,
in its own image, asks Pebble for one certificate for both names with
`--webroot -w <OPENIT_ACME_WEBROOT>`, and later renews it with `certbot renew
--force-renewal`, which takes the webroot from what certbot saved at the first run.

certbot's image has neither bash nor docker, so the deploy hook certbot runs in it only
writes down the RENEWED_LINEAGE certbot gives a deploy hook. The test then runs
deploy/tls-renewed.sh on this computer with that value, from another folder, as certbot
runs the hook on a server. certbot runs as this computer's user, with its folders at the
same paths here and in its container, so the lineage it names is a path here.

The install's `.env` carries COMPOSE_PROJECT_NAME, so the hook's `docker compose` reaches
this install and not the `openit-intake` project.
"""

import json
import os
import shlex
import socket
import ssl
import subprocess
import time
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Final
from uuid import uuid4

import httpx
import pytest
from cryptography import x509
from cryptography.hazmat.primitives.serialization import Encoding

from tests.deploy.compose_support import (
    AUTH_DOMAIN,
    DOMAIN,
    Bundle,
    bundle,
    clean_environment,
    copy_repository,
)
from tests.deploy.proxy_support import Proxy
from tests.support.docker_probe import docker_unreachable

pytestmark = pytest.mark.integration

PEBBLE_IMAGE_ENV: Final = "OPENIT_TEST_PEBBLE_IMAGE"
PEBBLE_IMAGE: Final = (
    "ghcr.io/letsencrypt/pebble:2.10.3"
    "@sha256:0c81f05db371f436c97fb894bd6d2ab8fc9c8e2ce40f8bef8a8e15941bcd75ef"
)
CERTBOT_IMAGE_ENV: Final = "OPENIT_TEST_CERTBOT_IMAGE"
CERTBOT_IMAGE: Final = (
    "certbot/certbot:v5.10.0"
    "@sha256:c5698da859429ccee0fcc299a8000368198222d1f9e789ab6e388b491e8ce06d"
)

# Pebble's own: its ACME API answers with a certificate for `pebble` signed by this CA.
_PEBBLE_CA_IN_IMAGE: Final = "/test/certs/pebble.minica.pem"
# Its test configuration, except that it checks HTTP-01 on port 80 as Let's Encrypt does.
_PEBBLE_CONFIG: Final = {
    "pebble": {
        "listenAddress": "0.0.0.0:14000",
        "managementListenAddress": "0.0.0.0:15000",
        "certificate": "/test/certs/localhost/cert.pem",
        "privateKey": "/test/certs/localhost/key.pem",
        "httpPort": 80,
        "tlsPort": 5001,
        "ocspResponderURL": "",
        "externalAccountBindingRequired": False,
        "retryAfter": {"authz": 1, "order": 1},
    }
}
_PEBBLE_ENV: Final = {
    # Check at once rather than after a random wait.
    "PEBBLE_VA_NOSLEEP": "1",
    # Refuse no good nonce on purpose.
    "PEBBLE_WFE_NONCEREJECT": "0",
    # Check every name again at the renewal: it too comes through port 80.
    "PEBBLE_AUTHZREUSE": "0",
}
_DIRECTORY: Final = "https://pebble:14000/dir"
_LINEAGE_NAME: Final = DOMAIN  # certbot names the lineage after the first -d.
_READY_TIMEOUT_S: Final = 60.0
_SERVED_TIMEOUT_S: Final = 30.0
_CERTBOT_TIMEOUT_S: Final = 300


def _docker(*args: str, timeout: int = 120, check: bool = True) -> str:
    result = subprocess.run(
        ["docker", *args], capture_output=True, text=True, timeout=timeout, check=False
    )
    if check and result.returncode != 0:
        raise RuntimeError(f"docker {' '.join(args[:2])} failed:\n{result.stderr}")
    return result.stdout


@dataclass(frozen=True)
class Pebble:
    """The running ACME test server: its CA (for its own API) and its management port."""

    container: str
    api_ca: Path
    management_port: int

    def root(self) -> str:
        """The root its certificates chain to (PEM). Pebble makes a new one each start."""
        response = httpx.get(
            f"https://127.0.0.1:{self.management_port}/roots/0",
            verify=ssl.create_default_context(cafile=str(self.api_ca)),
            timeout=10,
        )
        response.raise_for_status()
        return response.text


@contextmanager
def _pebble(install: Bundle, directory: Path) -> Iterator[Pebble]:
    """Pebble on the install's public network as `pebble`, where both names are the
    proxy's address there."""
    network = f"{install.project}_public"
    address = install.containers()["proxy"]["NetworkSettings"]["Networks"][network]["IPAddress"]
    config = directory / "pebble-config.json"
    config.write_text(json.dumps(_PEBBLE_CONFIG), encoding="utf-8")
    config.chmod(0o644)
    name = f"tls-issuance-pebble-{uuid4().hex[:8]}"
    command = ["run", "--detach", "--name", name, "--network", network]
    command += ["--network-alias", "pebble", "--publish", "127.0.0.1::15000"]
    command += ["--add-host", f"{DOMAIN}:{address}", "--add-host", f"{AUTH_DOMAIN}:{address}"]
    command += ["--volume", f"{config}:/config/pebble.json:ro"]
    for key, value in _PEBBLE_ENV.items():
        command += ["--env", f"{key}={value}"]
    command += [os.environ.get(PEBBLE_IMAGE_ENV, PEBBLE_IMAGE), "-config", "/config/pebble.json"]
    _docker(*command, timeout=600)
    try:
        api_ca = directory / "pebble-api-ca.pem"
        _docker("cp", f"{name}:{_PEBBLE_CA_IN_IMAGE}", str(api_ca))
        api_ca.chmod(0o644)
        port = int(_docker("port", name, "15000").strip().rpartition(":")[2])
        pebble = Pebble(name, api_ca, port)
        until = time.monotonic() + _READY_TIMEOUT_S
        while True:
            try:
                pebble.root()
                break
            except httpx.HTTPError:
                if time.monotonic() > until:
                    raise RuntimeError(_docker("logs", name, check=False)) from None
                time.sleep(0.5)
        yield pebble
    finally:
        _docker("rm", "--force", name, check=False)


@dataclass(frozen=True)
class Certbot:
    """certbot in its own image, as this computer's user, on the install's public network.
    Its configuration, work and log folders are under `home`, mounted at the same path."""

    network: str
    home: Path
    webroot: Path
    api_ca: Path

    @property
    def deployed(self) -> Path:
        """One line per deploy-hook run: the RENEWED_LINEAGE certbot gave it."""
        return self.home / "deployed"

    def lineage(self) -> Path:
        return self.home / "config" / "live" / _LINEAGE_NAME

    def run(self, *args: str) -> subprocess.CompletedProcess[str]:
        command = ["docker", "run", "--rm", "--network", self.network]
        command += ["--user", f"{os.getuid()}:{os.getgid()}", "--env", "HOME=/tmp"]
        # certbot trusts Pebble's API by this CA, not by turning verification off.
        command += ["--env", "REQUESTS_CA_BUNDLE=/pebble/ca.pem"]
        command += ["--volume", f"{self.api_ca}:/pebble/ca.pem:ro"]
        command += ["--volume", f"{self.home}:{self.home}"]
        command += ["--volume", f"{self.webroot}:{self.webroot}"]
        command += [os.environ.get(CERTBOT_IMAGE_ENV, CERTBOT_IMAGE), *args]
        command += ["--non-interactive", "--config-dir", str(self.home / "config")]
        command += ["--work-dir", str(self.home / "work"), "--logs-dir", str(self.home / "logs")]
        return subprocess.run(
            command, capture_output=True, text=True, timeout=_CERTBOT_TIMEOUT_S, check=False
        )

    def certonly(self) -> subprocess.CompletedProcess[str]:
        """The line deploy/new-env.sh prints, against Pebble, with a hook that only writes
        down what certbot gave it."""
        record = f'echo "$RENEWED_LINEAGE" >>{shlex.quote(str(self.deployed))}'
        return self.run(
            "certonly", "--server", _DIRECTORY, "--agree-tos",
            "--register-unsafely-without-email",
            "--webroot", "-w", str(self.webroot), "-d", DOMAIN, "-d", AUTH_DOMAIN,
            "--deploy-hook", record,
        )  # fmt: skip

    def renew(self) -> subprocess.CompletedProcess[str]:
        """What certbot's timer runs, made due now. It reads the server, the webroot and
        the hook from what certbot saved for the lineage. Off a terminal certbot first waits
        up to eight minutes at random (spreading the timers' load on Let's Encrypt); not
        here."""
        return self.run("renew", "--force-renewal", "--no-random-sleep-on-renew")


def _hook(repository: Path, lineage: str) -> subprocess.CompletedProcess[str]:
    """deploy/tls-renewed.sh as certbot runs it: from elsewhere, with RENEWED_LINEAGE."""
    return subprocess.run(
        [str(repository / "deploy" / "tls-renewed.sh")],
        cwd="/",
        env={**clean_environment(), "RENEWED_LINEAGE": lineage},
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )


def _presented(port: int, name: str, context: ssl.SSLContext) -> bytes:
    """The DER of the certificate the proxy presents for `name`, after `context` accepted
    it."""
    with (
        socket.create_connection(("127.0.0.1", port), timeout=10) as plain,
        context.wrap_socket(plain, server_hostname=name) as tls,
    ):
        der = tls.getpeercert(binary_form=True)
    assert der is not None
    return der


def _unchecked() -> ssl.SSLContext:
    context = ssl.create_default_context()
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE
    return context


def _der(pem: bytes) -> bytes:
    return x509.load_pem_x509_certificate(pem).public_bytes(Encoding.DER)


def _wait_until_served(
    proxy: Proxy, places: Sequence[tuple[int, str]], context: ssl.SSLContext, expected: bytes
) -> None:
    """Each (port, name) presents `expected` and `context` verifies it: nginx's new workers
    take over a moment after the reload. A connection reset or refused meanwhile, or a
    handshake failing (ssl.SSLError is an OSError), is tried again."""
    for port, name in places:
        until = time.monotonic() + _SERVED_TIMEOUT_S
        while True:
            try:
                presented = _presented(proxy.ports[port], name, context)
            except OSError:
                presented = b""
            if presented == expected:
                break
            assert time.monotonic() < until, f"{name}:{port} does not present the new certificate"
            time.sleep(0.5)


def _proxy_container(install: Bundle) -> tuple[str, str]:
    proxy = install.containers()["proxy"]
    return proxy["Id"], proxy["State"]["StartedAt"]


@pytest.fixture(scope="module")
def running(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Bundle]:
    """The install, from a copy of the repository whose root holds its `.env` and its
    certificate folder (with the placeholder), as an operator's does."""
    unreachable = docker_unreachable()
    if unreachable is not None:
        pytest.skip(f"the Docker daemon is unreachable: {unreachable}")
    repository = copy_repository(tmp_path_factory.mktemp("repository"))
    with bundle(repository, root=repository) as install:
        # What `docker compose` run by the hook at the repository root takes as the project.
        install.values["COMPOSE_PROJECT_NAME"] = install.project
        install.write_env(install.values)
        install.up()
        yield install


_PLACES: Final = ((443, DOMAIN), (443, AUTH_DOMAIN), (8443, AUTH_DOMAIN))


def test_a_certificate_issued_through_port_80_is_served_and_renewed_without_a_restart(
    running: Bundle, tmp_path: Path
) -> None:
    install = running
    proxy = Proxy(install)
    tls = Path(install.values["OPENIT_TLS_DIR"])
    webroot = Path(install.values["OPENIT_ACME_WEBROOT"])
    started = _proxy_container(install)
    # The placeholder is what the proxy presents before the first certificate.
    placeholder = _der((tls / "tls.crt").read_bytes())
    assert _presented(proxy.ports[443], DOMAIN, _unchecked()) == placeholder

    home = tmp_path / "letsencrypt"
    home.mkdir()
    with _pebble(install, tmp_path) as pebble:
        certbot = Certbot(f"{install.project}_public", home, webroot, pebble.api_ca)
        trusted = ssl.create_default_context(cadata=pebble.root())
        served: list[bytes] = []

        for step, run in (("issue", certbot.certonly), ("renew", certbot.renew)):
            done = run()
            assert done.returncode == 0, f"certbot {step}:\n{done.stdout}\n{done.stderr}"
            lineage = certbot.lineage()
            # certbot ran its deploy hook once per certificate, naming the lineage.
            recorded = certbot.deployed.read_text(encoding="utf-8").splitlines()
            assert recorded == [str(lineage)] * (len(served) + 1), step
            leaf = (lineage / "cert.pem").read_bytes()
            names = (
                x509.load_pem_x509_certificate(leaf)
                .extensions.get_extension_for_class(x509.SubjectAlternativeName)
                .value.get_values_for_type(x509.DNSName)
            )
            assert sorted(names) == sorted([DOMAIN, AUTH_DOMAIN])

            hooked = _hook(install.root, str(lineage))
            assert hooked.returncode == 0, f"{step}:\n{hooked.stdout}\n{hooked.stderr}"
            assert "nginx reloaded" in hooked.stdout, hooked.stdout
            assert (tls / "tls.crt").read_bytes() == (lineage / "fullchain.pem").read_bytes()
            assert (tls / "tls.key").read_bytes() == (lineage / "privkey.pem").read_bytes()
            assert (tls / "tls.crt").stat().st_mode & 0o777 == 0o644
            assert (tls / "tls.key").stat().st_mode & 0o777 == 0o600
            assert sorted(path.name for path in tls.iterdir()) == ["tls.crt", "tls.key"]

            # Both names, on 443 and on the login server's own 8443, present the new
            # certificate, and it chains to Pebble's root.
            _wait_until_served(proxy, _PLACES, trusted, _der(leaf))
            served.append(_der(leaf))
            # Reloaded, not restarted or made again.
            assert _proxy_container(install) == started, step

        assert served[0] != served[1]
        assert placeholder not in served
        # certbot left no challenge file behind in the folder port 80 serves.
        challenges = webroot / ".well-known" / "acme-challenge"
        assert not challenges.exists() or not any(challenges.iterdir())
