"""Browsers for end-to-end tests, run in a container.

This PC lacks the system libraries to launch browsers, so the three engines run in
Playwright's own image and the tests drive them over a websocket. `expose_network`
lets those browsers reach an app served on the test host's loopback.
"""

import datetime
import os
import socket
import threading
import time
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest
import uvicorn
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID
from fastapi import FastAPI
from playwright.async_api import Browser, BrowserContext, Playwright
from testcontainers.core.container import DockerContainer
from testcontainers.core.wait_strategies import LogMessageWaitStrategy

from tests.support.docker_probe import docker_unreachable

IMAGE_ENV = "OPENIT_TEST_PLAYWRIGHT_IMAGE"
DEFAULT_IMAGE = (
    "mcr.microsoft.com/playwright:v1.65.1-noble"
    "@sha256:1507cbfc550a63a6b7396791ca4f00df17beb56342d2447b3f106c306f525579"
)
SERVER_VERSION = "1.65.1"
PORT = 3000

BROWSERS: tuple[str, ...] = ("chromium", "firefox", "webkit")


@pytest.fixture(scope="session")
def browser_server() -> Iterator[str]:
    """The websocket endpoint of a Playwright server running all three engines."""
    unreachable = docker_unreachable()
    if unreachable is not None:
        pytest.skip(f"the Docker daemon is unreachable: {unreachable}")
    container = (
        DockerContainer(os.environ.get(IMAGE_ENV, DEFAULT_IMAGE))
        .with_exposed_ports(PORT)
        .with_kwargs(user="pwuser", init=True, ipc_mode="host")
        .with_command(f"npx -y playwright@{SERVER_VERSION} run-server --port {PORT} --host 0.0.0.0")
    )
    container.waiting_for(LogMessageWaitStrategy("Listening on").with_startup_timeout(120))
    try:
        # The wait runs inside start(); a timeout there must still stop the container.
        container.start()
        yield f"ws://{container.get_container_host_ip()}:{container.get_exposed_port(PORT)}/"
    finally:
        container.stop()


@contextmanager
def browser_server_on(network: str, hosts: Mapping[str, str]) -> Iterator[str]:
    """A Playwright server inside an existing Docker network, resolving `hosts` (name to
    address) from its hosts file; its websocket endpoint. Its browsers reach those names
    on their real ports; connect without `expose_network`. Published on the loopback only.

    The network must lead outside: the server downloads `playwright` with `npx`."""
    container = (
        DockerContainer(os.environ.get(IMAGE_ENV, DEFAULT_IMAGE))
        .with_exposed_ports(PORT)
        .with_kwargs(
            user="pwuser", init=True, ipc_mode="host", network=network, extra_hosts=dict(hosts)
        )
        .with_command(f"npx -y playwright@{SERVER_VERSION} run-server --port {PORT} --host 0.0.0.0")
    )
    container.ports[PORT] = ("127.0.0.1", None)  # type: ignore[index,assignment]
    container.waiting_for(LogMessageWaitStrategy("Listening on").with_startup_timeout(120))
    try:
        container.start()
        yield f"ws://127.0.0.1:{container.get_exposed_port(PORT)}/"
    finally:
        container.stop()


async def connect(playwright: Playwright, name: str, endpoint: str) -> Browser:
    """Connect to engine `name` on the server, with the host's loopback reachable from it."""
    browser: Browser = await getattr(playwright, name).connect(
        endpoint, expose_network="<loopback>"
    )
    return browser


async def new_context(browser: Browser) -> BrowserContext:
    """A context that accepts the test app's self-signed certificate."""
    return await browser.new_context(ignore_https_errors=True)


def _self_signed(directory: Path) -> tuple[Path, Path]:
    """A throwaway certificate for localhost, written into `directory`."""
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "localhost")])
    now = datetime.datetime.now(datetime.UTC)
    certificate = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(minutes=5))
        .not_valid_after(now + datetime.timedelta(days=1))
        .add_extension(x509.SubjectAlternativeName([x509.DNSName("localhost")]), critical=False)
        .sign(key, hashes.SHA256())
    )
    key_file, cert_file = directory / "key.pem", directory / "cert.pem"
    key_file.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    cert_file.write_bytes(certificate.public_bytes(serialization.Encoding.PEM))
    return key_file, cert_file


def free_port() -> int:
    """A loopback port nothing listens on right now."""
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port: int = probe.getsockname()[1]
    return port


@contextmanager
def served(app: FastAPI, port: int | None = None) -> Iterator[str]:
    """Serve `app` over https (self-signed) with its lifespan on `port` (by default a free
    one) of the loopback and yield its base URL. WebKit keeps no Secure cookie over plain
    http://localhost, so every engine gets https; contexts must ignore certificate errors
    (`new_context`)."""
    if port is None:
        port = free_port()
    with TemporaryDirectory() as directory:
        key_file, cert_file = _self_signed(Path(directory))
        server = uvicorn.Server(
            uvicorn.Config(
                app,
                host="127.0.0.1",
                port=port,
                lifespan="on",
                log_level="warning",
                ssl_keyfile=str(key_file),
                ssl_certfile=str(cert_file),
            )
        )
        thread = threading.Thread(target=server.run, daemon=True)
        thread.start()
        deadline = time.monotonic() + 15
        while not server.started:
            if not thread.is_alive() or time.monotonic() > deadline:
                raise RuntimeError("the test app server did not start")
            time.sleep(0.02)
        try:
            yield f"https://localhost:{port}"
        finally:
            server.should_exit = True
            thread.join(timeout=15)
