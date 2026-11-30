"""What the install bundle's files say, checked without a Docker daemon: the compose file,
the settings sample and what git ignores. The GPU override's tests render the model with
`docker compose config`, which needs the docker CLI and its compose plugin but no daemon;
they skip without them. What compose makes of the files is test_compose_core.py.
"""

import json
import re
import shutil
import subprocess
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
import yaml

from openit.interfaces.settings import AppSettings
from tests.deploy.compose_support import (
    COMPOSE_FILE,
    ENV_EXAMPLE,
    REQUIRED,
    ROOT,
    TEST_OVERRIDE,
    bundle,
    clean_environment,
)

GPU_OVERRIDE = ROOT / "tests" / "deploy" / "compose.gpu.yaml"

# Not the name of anything else: the volumes and networks carry it from the first install.
PROJECT = "openit-intake"


def _example() -> tuple[dict[str, str], dict[str, str]]:
    """The sample's settings: those to fill in, and the optional ones shown commented."""
    filled_in: dict[str, str] = {}
    optional: dict[str, str] = {}
    for line in ENV_EXAMPLE.read_text(encoding="utf-8").splitlines():
        if found := re.fullmatch(r"(# )?(OPENIT_[A-Z0-9_]+)=(.*)", line):
            (optional if found[1] else filled_in)[found[2]] = found[3]
    return filled_in, optional


def test_the_project_has_its_own_name() -> None:
    compose = COMPOSE_FILE.read_text(encoding="utf-8")
    assert re.search(rf"^name: {PROJECT}$", compose, re.M)


def test_the_sample_names_every_variable_compose_reads() -> None:
    filled_in, optional = _example()
    assert set(filled_in) == set(REQUIRED)
    assert set(filled_in.values()) == {""}, "no value, and so no secret, in the sample"

    compose = COMPOSE_FILE.read_text(encoding="utf-8")
    required = set(re.findall(r"\$\{(OPENIT_[A-Z0-9_]+):\?", compose))
    assert required == set(REQUIRED)
    defaulted = set(re.findall(r"\$\{(OPENIT_[A-Z0-9_]+):-", compose))
    # A name with an empty value under `environment:` passes through only when set.
    passed = set(re.findall(r"^\s+(OPENIT_[A-Z0-9_]+):$", compose, re.M))
    assert defaulted | passed == set(optional)


def test_the_sample_shows_the_defaults_that_apply() -> None:
    _, optional = _example()
    for name, shown in optional.items():
        field = AppSettings.model_fields.get(name.removeprefix("OPENIT_").lower())
        if field is not None:
            assert float(shown) == float(field.default), name
    compose = COMPOSE_FILE.read_text(encoding="utf-8")
    for name, default in re.findall(r"\$\{(OPENIT_[A-Z0-9_]+):-([^}]*)\}", compose):
        if name == "OPENIT_MODELS_DIR":
            # Unset, the weights are in the volume `models`: no value of the setting.
            assert (default, optional[name]) == ("models", "")
            continue
        assert optional[name] == default, name


def test_the_sample_says_how_to_recover_a_failed_first_start() -> None:
    sample = ENV_EXAMPLE.read_text(encoding="utf-8")
    assert f"docker volume rm {PROJECT}_postgres-data" in sample


# The proxy's two folders (compose.yaml): the certificate and its key, and the files of
# the ACME HTTP-01 challenge that certbot's --webroot writes (design 2026-12-01-tls-renewal).
CERTS_TARGET = "/etc/nginx/certs"
ACME_TARGET = "/srv/acme"
# The settings the two folders replace; no install takes them any more.
OLD_TLS_SETTINGS = ("OPENIT_TLS_CERT_FILE", "OPENIT_TLS_KEY_FILE")


def _proxy_mounts() -> dict[str, dict[str, Any]]:
    """The proxy's long-syntax volumes in compose.yaml, by target."""
    model = yaml.safe_load(COMPOSE_FILE.read_text(encoding="utf-8"))
    volumes = model["services"]["proxy"]["volumes"]
    return {volume["target"]: volume for volume in volumes if isinstance(volume, dict)}


@pytest.mark.parametrize(
    ("target", "setting"), [(CERTS_TARGET, "OPENIT_TLS_DIR"), (ACME_TARGET, "OPENIT_ACME_WEBROOT")]
)
def test_the_proxy_mounts_a_folder_of_the_operators_read_only(target: str, setting: str) -> None:
    """A folder, not its files: a file replaced in it is what nginx reads at the next
    reload, with no new container. Never made by Docker when missing."""
    mount = _proxy_mounts()[target]

    assert mount["type"] == "bind"
    assert re.fullmatch(rf"\$\{{{setting}:\?[^}}]+\}}", mount["source"]), mount["source"]
    assert mount["read_only"] is True
    assert mount["bind"] == {"create_host_path": False}


def test_the_proxy_mounts_no_single_certificate_file() -> None:
    assert [target for target in _proxy_mounts() if target.startswith(f"{CERTS_TARGET}/")] == []


def _old_tls_settings_in(paths: list[Path]) -> list[str]:
    return [
        f"{path.relative_to(ROOT)}: {name}"
        for path in paths
        for name in OLD_TLS_SETTINGS
        if name in path.read_text(encoding="utf-8")
    ]


def test_the_old_certificate_settings_are_named_nowhere() -> None:
    """Compose, the sample, the scripts, the tools and the documents of the current setup."""
    paths = [COMPOSE_FILE, *sorted((ROOT / "deploy").rglob("*.sh"))]
    paths += [ENV_EXAMPLE, *sorted((ROOT / "tools").rglob("*.py"))]
    paths += [*sorted((ROOT / "docs" / "operations").glob("*.md"))]
    paths += [ROOT / "docs" / "security" / "asvs-5-l2.md"]
    paths += [*sorted((ROOT / "tests" / "deploy").glob("*_support.py"))]
    assert all(path.is_file() for path in paths)

    assert _old_tls_settings_in(paths) == []


def test_the_filled_settings_file_cannot_be_committed() -> None:
    ignored = subprocess.run(
        ["git", "check-ignore", "--quiet", ".env"], cwd=ROOT, timeout=30, check=False
    )
    assert ignored.returncode == 0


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


def _merged(tmp_path: Path, override: Path | None) -> dict[str, Any]:
    """compose.yaml, with `override` over it unless None, rendered by `docker compose
    config`."""
    _require_compose_cli()
    install = bundle(tmp_path)
    command = ["docker", "compose", "--project-name", install.project]
    command += ["--env-file", str(install.env_file)]
    for file in (COMPOSE_FILE, override):
        if file is not None:
            command += ["--file", str(file)]
    result = subprocess.run(
        [*command, "config", "--format", "json"],
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
        env=clean_environment(),
    )
    assert result.returncode == 0, result.stderr
    model: dict[str, Any] = json.loads(result.stdout)
    return model


def _gpu_model(tmp_path: Path) -> dict[str, Any]:
    """compose.yaml with the GPU override, as the operator on the GPU server runs it."""
    return _merged(tmp_path, GPU_OVERRIDE)


def test_the_gpu_override_publishes_on_the_loopback_only(tmp_path: Path) -> None:
    services = _gpu_model(tmp_path)["services"]

    published = {
        (name, port.get("host_ip"), int(port["published"]), port["target"])
        for name, service in services.items()
        for port in service.get("ports", [])
    }

    assert published == {
        ("proxy", "127.0.0.1", 80, 80),
        ("proxy", "127.0.0.1", 443, 443),
        ("proxy", "127.0.0.1", 8443, 8443),
        ("vllm-a", "127.0.0.1", 8001, 8000),
        ("vllm-b", "127.0.0.1", 8002, 8000),
    }


def test_the_gpu_override_keeps_the_real_model_servers(tmp_path: Path) -> None:
    services = _gpu_model(tmp_path)["services"]
    real = re.search(r"^x-vllm-image: &vllm-image (\S+)$", COMPOSE_FILE.read_text("utf-8"), re.M)
    assert real is not None
    assert real[1].startswith("vllm/vllm-openai:v0.34.0@sha256:")

    for name in ("vllm-a", "vllm-b"):
        assert services[name]["image"] == real[1]


@pytest.mark.parametrize(
    "override", [None, GPU_OVERRIDE, TEST_OVERRIDE], ids=["compose-only", "gpu", "fake-models"]
)
def test_every_service_that_publishes_is_on_a_network_that_is_not_internal(
    tmp_path: Path, override: Path | None
) -> None:
    """Docker publishes nothing for a container whose networks are all `internal: true`:
    the install as it ships (compose.yaml alone) and with each override over it."""
    model = _merged(tmp_path, override)
    internal = {name for name, net in model.get("networks", {}).items() if net.get("internal")}

    for name, service in model["services"].items():
        if service.get("ports"):
            attached = set(service.get("networks", {}))
            assert attached - internal, f"{name} publishes ports but only has internal networks"


# --- The proxy's configuration, as the image renders it -----------------------------------

NGINX = ROOT / "deploy" / "nginx"
# Where compose mounts deploy/nginx in the proxy (compose.yaml).
_MOUNTED = "/etc/nginx/openit/"
_NGINX_TOKEN = re.compile(r"\"(?:[^\"\\]|\\.)*\"|'(?:[^'\\]|\\.)*'|#[^\n]*|[{};]|[^\s{};\"'#]+")


@dataclass
class _Directive:
    name: str
    args: list[str]
    block: list["_Directive"] | None = None


# A directive's values at a level: each time it is given there, its arguments. A level
# that gives a directive replaces what it inherits of it (nginx's rule, for
# `proxy_set_header` too).
_Settings = dict[str, list[list[str]]]


def _rendered(text: str, values: dict[str, str]) -> str:
    """What the image's envsubst makes of a template: `${OPENIT_*}` only
    (`NGINX_ENVSUBST_FILTER`); nginx's own variables stay."""
    return re.sub(r"\$\{(OPENIT_[A-Z0-9_]+)\}", lambda found: values[found[1]], text)


def _parsed(text: str, values: dict[str, str]) -> list[_Directive]:
    """The directives of an nginx file, with every include of deploy/nginx put in place."""
    stack: list[list[_Directive]] = [[]]
    words: list[str] = []
    for token in _NGINX_TOKEN.findall(text):
        if token.startswith("#"):
            continue
        if token in (";", "{"):
            name, *args = words
            words = []
            if token == "{":
                block: list[_Directive] = []
                stack[-1].append(_Directive(name, args, block))
                stack.append(block)
            elif name == "include" and args[0].startswith(_MOUNTED):
                included = (NGINX / args[0].removeprefix(_MOUNTED)).read_text("utf-8")
                stack[-1].extend(_parsed(_rendered(included, values), values))
            else:
                stack[-1].append(_Directive(name, args))
        elif token == "}":
            assert not words, words
            stack.pop()
        else:
            words.append(token)
    assert len(stack) == 1 and not words
    return stack[0]


def _proxy_config(limits: str) -> list[_Directive]:
    """The http context of the proxy's configuration as rendered at start (conf.d, where
    the template goes, is included there)."""
    values = {
        "OPENIT_DOMAIN": "openit.test",
        "OPENIT_AUTH_DOMAIN": "auth.openit.test",
        "OPENIT_ADDRESS_LIMITS": limits,
        "OPENIT_PROXY_LIMIT_PER_MINUTE": "30",
        "OPENIT_PROXY_LIMIT_BURST": "10",
    }
    template = (NGINX / "templates" / "default.conf.template").read_text("utf-8")
    return _parsed(_rendered(template, values), values)


def _settings(directives: list[_Directive], inherited: _Settings) -> _Settings:
    own: _Settings = {}
    for directive in directives:
        if directive.block is None:
            own.setdefault(directive.name, []).append(directive.args)
    return {**inherited, **own}


def _blocks(
    directives: list[_Directive], inherited: _Settings
) -> Iterator[tuple[_Directive, _Settings]]:
    """Every block, with the settings in force in it."""
    here = _settings(directives, inherited)
    for directive in directives:
        if directive.block is not None:
            yield directive, _settings(directive.block, here)
            yield from _blocks(directive.block, here)


def _proxied(config: list[_Directive]) -> list[tuple[_Directive, _Settings]]:
    found = [
        (block, settings)
        for block, settings in _blocks(config, {})
        if any(d.name == "proxy_pass" for d in block.block or [])
    ]
    # The app's one, the login host's fourteen and the server's own one, at the time of writing.
    assert len(found) >= 16 and {block.name for block, _ in found} == {"location"}
    return found


@pytest.mark.parametrize("limits", ["on", "off"])
def test_every_proxied_location_reads_the_whole_body_first(limits: str) -> None:
    """ASVS 4.2.1: nginx alone reads the client's framing and sends the service a request
    of its own (test_proxy.py, "Request smuggling"). Said where the proxying is set, not
    left to nginx's default, and turned off nowhere."""
    config = _proxy_config(limits)

    for block, settings in _proxied(config):
        assert settings.get("proxy_request_buffering") == [["on"]], block.args
    given = [
        d.args
        for block, _ in _blocks(config, {})
        for d in block.block or []
        if d.name == "proxy_request_buffering"
    ]
    assert given and all(args == ["on"] for args in given), given


@pytest.mark.parametrize("limits", ["on", "off"])
def test_the_proxy_keeps_connections_to_the_services_by_its_own_settings(limits: str) -> None:
    """Reuse of a connection to a service is set here, not left to the version's default
    (on since nginx 1.29.7): HTTP/1.1 with no `Connection` header from the client, and a
    number of idle connections in each upstream."""
    config = _proxy_config(limits)

    upstreams = {d.args[0]: _settings(d.block or [], {}) for d in config if d.name == "upstream"}
    assert set(upstreams) == {"openit_app", "openit_keycloak"}
    for name, settings in upstreams.items():
        assert settings.get("keepalive") == [["16"]], name
    # Shorter than uvicorn's 5 s (its `timeout_keep_alive`): nginx lets go first.
    assert upstreams["openit_app"].get("keepalive_timeout") == [["4s"]]
    for block, settings in _proxied(config):
        assert settings.get("proxy_http_version") == [["1.1"]], block.args
        assert ["Connection", '""'] in settings.get("proxy_set_header", []), block.args


def _http_servers(config: list[_Directive]) -> dict[str, list[_Directive]]:
    """The port-80 servers that have a name, by name: their directives."""
    servers = {}
    for directive in config:
        body = directive.block or []
        listens = [d.args for d in body if d.name == "listen"]
        names = [d.args for d in body if d.name == "server_name"]
        if directive.name == "server" and listens == [["80"]] and names:
            servers[names[0][0]] = body
    return servers


@pytest.mark.parametrize("limits", ["on", "off"])
def test_both_names_answer_the_acme_challenge_from_the_mounted_folder_only(limits: str) -> None:
    """Design 2026-12-01-tls-renewal, goal 3: on port 80 a file under
    /.well-known/acme-challenge/ comes from the mounted folder, by a name an ACME token can
    have (base64url), never through a symbolic link; nothing else on port 80 changes."""
    servers = _http_servers(_proxy_config(limits))
    assert set(servers) == {"openit.test", "auth.openit.test"}

    for name, body in servers.items():
        found = [d for d in body if d.name == "location" and "acme-challenge" in " ".join(d.args)]
        assert len(found) == 1, name
        location = found[0]
        assert location.args == ["~", '"^/\\.well-known/acme-challenge/[A-Za-z0-9_-]+$"'], name
        settings = _settings(location.block or [], {})
        assert settings.get("root") == [[ACME_TARGET]], name
        assert settings.get("disable_symlinks") == [["on", "from=$document_root"]], name
        assert settings.get("default_type") == [["text/plain"]], name
        assert settings.get("error_log") == [["/var/log/nginx/error.log", "crit"]], name
        assert "autoindex" not in settings and "alias" not in settings, name
        assert [d for d in location.block or [] if d.block is not None] == [], name
        # GET and HEAD only, as for the rest of port 80.
        assert any(d.name == "if" and d.args == ["($openit_http_refuses)"] for d in body), name
