"""The install bundle's core (phase 7 part 2 design §4, §5, §7, §8; carryover rulings R7,
"The app container"): PostgreSQL, the migrations, Keycloak with its realm, the app, and
which of them the proxy can be reached by (what the proxy does is in test_proxy.py).

First the compose model only; then installs that must not come up; then one install with
the fake model servers. Each removes what it made. What needs no Docker is in
test_compose_static.py.
"""

import json
import re
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

from tests.deploy.compose_support import (
    AUTH_DOMAIN,
    DOMAIN,
    LONG_RUNNING,
    ONE_SHOT,
    REQUIRED,
    ROOT,
    SECRET_NAMES,
    Bundle,
    bundle,
)
from tests.support.docker_probe import docker_unreachable
from tests.support.keycloak import (
    DEFAULT_CONFIG_IMAGE,
    config_cli_environment,
    install_values,
    master_url_environment,
)

pytestmark = pytest.mark.integration

# Which install secrets each service is given (ASVS 13.2.2): its own and no other.
SECRETS_OF = {
    "postgres": {
        "OPENIT_POSTGRES_PASSWORD",
        "OPENIT_APP_DB_PASSWORD",
        "OPENIT_KEYCLOAK_DB_PASSWORD",
    },
    # pg_dump's PGPASSWORD.
    "backup": {"OPENIT_POSTGRES_PASSWORD"},
    "db-upgrade": {"OPENIT_APP_DB_PASSWORD"},
    "keycloak": {"OPENIT_KEYCLOAK_DB_PASSWORD", "OPENIT_KEYCLOAK_CONFIG_SECRET"},
    "keycloak-config": {
        "OPENIT_KEYCLOAK_CONFIG_SECRET",
        "OPENIT_WEB_CLIENT_SECRET",
        "OPENIT_BACKEND_CLIENT_SECRET",
    },
    "keycloak-master": {"OPENIT_KEYCLOAK_CONFIG_SECRET"},
    "app": {
        "OPENIT_APP_DB_PASSWORD",
        "OPENIT_WEB_CLIENT_SECRET",
        "OPENIT_BACKEND_CLIENT_SECRET",
        "OPENIT_SESSION_SECRET",
        "OPENIT_VLLM_API_KEY",
    },
    "proxy": set(),
    # The Hugging Face token is not one of these: test_models.py.
    "models-fetch": set(),
    "vllm-a": {"OPENIT_VLLM_API_KEY"},
    "vllm-b": {"OPENIT_VLLM_API_KEY"},
}


def _require_docker() -> None:
    unreachable = docker_unreachable()
    if unreachable is not None:
        pytest.skip(f"the Docker daemon is unreachable: {unreachable}")


# --- The compose model ------------------------------------------------------------------


@pytest.fixture(scope="module")
def unstarted(tmp_path_factory: pytest.TempPathFactory) -> Bundle:
    _require_docker()
    return bundle(tmp_path_factory.mktemp("config"))


def _model(install: Bundle) -> dict[str, Any]:
    """compose.yaml alone, as the operator runs it, with the install's `.env`."""
    install.write_env(install.values)
    return install.config(override=False)


@pytest.mark.parametrize("name", REQUIRED)
@pytest.mark.parametrize("how", ["empty", "unset"])
def test_compose_refuses_a_missing_install_value(unstarted: Bundle, name: str, how: str) -> None:
    """Ruling R7: nothing is created from a value that is not there."""
    values = dict(unstarted.values)
    if how == "empty":
        values[name] = ""
    else:
        del values[name]
    unstarted.write_env(values)

    result = unstarted.compose("config", "--quiet", override=False, check=False)

    assert result.returncode != 0
    assert re.search(rf"required variable {name} is missing a value", result.stderr), result.stderr


def test_compose_refuses_the_settings_of_an_install_before_the_certificate_folder(
    unstarted: Bundle,
) -> None:
    """Design 2026-12-01-tls-renewal: the two file settings are not taken any more; a
    `.env` that has them and neither new setting stops, naming the folder's setting.
    Compose stops at the first missing value; the proxy's certificate mount comes before
    its challenge mount, so that one is OPENIT_TLS_DIR."""
    values = dict(unstarted.values)
    folder = Path(values.pop("OPENIT_TLS_DIR"))
    del values["OPENIT_ACME_WEBROOT"]
    values["OPENIT_TLS_CERT_FILE"] = str(folder / "tls.crt")
    values["OPENIT_TLS_KEY_FILE"] = str(folder / "tls.key")
    unstarted.write_env(values)

    result = unstarted.compose("config", "--quiet", override=False, check=False)

    assert result.returncode != 0
    assert "required variable OPENIT_TLS_DIR is missing a value" in result.stderr, result.stderr


def test_only_the_proxy_publishes_and_only_it_leads_outside(unstarted: Bundle) -> None:
    model = _model(unstarted)
    services = model["services"]
    assert set(services) == {*ONE_SHOT, *LONG_RUNNING}
    published = {
        name: [(p["host_ip"], p["published"], p["target"]) for p in service["ports"]]
        for name, service in services.items()
        if service.get("ports")
    }
    assert published == {
        "proxy": [("0.0.0.0", "80", 80), ("0.0.0.0", "443", 443), ("127.0.0.1", "8443", 8443)]
    }
    assert model["networks"]["internal"]["internal"] is True
    assert model["networks"]["edge"]["internal"] is True
    assert not model["networks"]["public"].get("internal")
    on = {
        network: {name for name, s in services.items() if network in s["networks"]}
        for network in ("edge", "public", "download")
    }
    assert on == {
        "edge": {"app", "keycloak", "proxy"},
        "public": {"proxy"},
        "download": {"models-fetch"},
    }
    assert model["name"] == unstarted.project


def test_the_app_and_keycloak_are_told_the_proxys_fixed_address(unstarted: Bundle) -> None:
    unstarted.write_env({**unstarted.values, "OPENIT_EDGE_SUBNET_PREFIX": "10.9.8"})
    model = unstarted.config(override=False)

    (subnet,) = model["networks"]["edge"]["ipam"]["config"]
    assert (subnet["subnet"], subnet["ip_range"]) == ("10.9.8.0/24", "10.9.8.128/25")
    proxy = model["services"]["proxy"]["networks"]["edge"]
    app = model["services"]["app"]["environment"]
    keycloak = model["services"]["keycloak"]["environment"]
    assert proxy["ipv4_address"] == app["OPENIT_FORWARDED_ALLOW_IPS"] == "10.9.8.2"
    assert keycloak["KC_PROXY_TRUSTED_ADDRESSES"] == "10.9.8.2"


def test_every_service_rotates_its_log_and_restarts_as_its_kind(unstarted: Bundle) -> None:
    services = _model(unstarted)["services"]
    for name, service in services.items():
        assert service["logging"]["driver"] == "local", name
    for name in LONG_RUNNING:
        assert services[name]["restart"] == "unless-stopped", name
    for name in ONE_SHOT:
        assert services[name]["restart"] == "no", name
    assert services["app"]["stop_grace_period"] == "1m30s"
    assert services["proxy"]["stop_grace_period"] == "1m30s"
    assert services["app"]["environment"]["OPENIT_SHUTDOWN_GRACE_SECONDS"] == "70"


def test_each_service_gets_only_its_own_secrets(unstarted: Bundle) -> None:
    services = _model(unstarted)["services"]
    for service, expected in SECRETS_OF.items():
        given = json.dumps(services[service].get("environment", {}))
        held = {name for name in SECRET_NAMES if unstarted.values[name] in given}
        assert held == expected, service
        # Nothing of the service's command line or mounts holds a secret.
        rest = {k: v for k, v in services[service].items() if k != "environment"}
        assert not any(unstarted.values[n] in json.dumps(rest) for n in SECRET_NAMES), service


def test_an_optional_setting_reaches_the_app_only_when_it_is_set(unstarted: Bundle) -> None:
    unset = _model(unstarted)["services"]["app"]["environment"]
    assert unset["OPENIT_SESSION_IDLE_MINUTES"] is None

    unstarted.write_env(
        {
            **unstarted.values,
            "OPENIT_SESSION_IDLE_MINUTES": "10",
            "OPENIT_SHUTDOWN_GRACE_SECONDS": "100",
            "OPENIT_STOP_GRACE_PERIOD": "120s",
        }
    )
    app = unstarted.config(override=False)["services"]["app"]

    assert app["environment"]["OPENIT_SESSION_IDLE_MINUTES"] == "10"
    assert app["environment"]["OPENIT_SHUTDOWN_GRACE_SECONDS"] == "100"
    assert app["stop_grace_period"] == "2m0s"


def test_the_keycloak_tests_apply_the_realm_with_the_bundles_environment(
    unstarted: Bundle,
) -> None:
    """tests/support/keycloak.py must not hand the one-shots more than the install does."""
    services = _model(unstarted)["services"]
    values = install_values("https://openit.test", "web", "backend", "config")
    applied = config_cli_environment(values)
    given = services["keycloak-config"]["environment"]

    assert set(applied) == set(given)
    for name in set(applied) - set(values):  # config-cli.settings; `config` doubles each $
        assert applied[name] == given[name].replace("$$", "$"), name
    assert set(master_url_environment(values)) == set(services["keycloak-master"]["environment"])
    assert services["keycloak-config"]["image"] == DEFAULT_CONFIG_IMAGE


def _until(condition: Callable[[], bool], what: str, seconds: float = 90.0) -> None:
    deadline = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < deadline, f"not within {seconds} s: {what}"
        time.sleep(1.0)


def _up(install: Bundle, *args: str) -> int:
    """`up --wait` on some services, expected to be able to fail; its exit status."""
    return install.compose(
        "up", "--detach", "--wait", "--wait-timeout", "120", *args, check=False
    ).returncode


# --- Installs that must not come up ------------------------------------------------------


def _failing_init(directory: Path, how: str) -> Path:
    """A first-start script that fails, and an override that mounts it instead of ours,
    with a healthcheck quick enough to watch."""
    real = (ROOT / "deploy" / "postgres" / "init.sh").read_text(encoding="utf-8")
    if how == "at-once":  # as an init.sh the server cannot read
        script = "#!/bin/sh\nexit 1\n"
    else:  # everything but the last statement
        assert real.count("\nREVOKE ") == 1
        script = real.replace("\nREVOKE ", "\nSELECT no_such_function();\nREVOKE ")
    broken = directory / "init.sh"
    broken.write_text(script, encoding="utf-8")
    broken.chmod(0o755)
    override = directory / "broken-init.yaml"
    override.write_text(
        "services:\n"
        "  postgres:\n"
        "    volumes:\n"
        f"      - {broken}:/docker-entrypoint-initdb.d/openit.sh:ro\n"
        "    healthcheck:\n"
        "      interval: 1s\n"
        "      start_period: 5s\n"
        "      retries: 5\n",
        encoding="utf-8",
    )
    return override


@pytest.mark.parametrize("how", ["at-once", "at-the-last-statement"])
def test_a_failed_first_start_of_postgres_never_counts_as_healthy(tmp_path: Path, how: str) -> None:
    """The restarted server skips the init script and serves without what it should have
    made; only removing the volume runs the script again."""
    _require_docker()
    with bundle(tmp_path) as install:
        install.extra_files = (_failing_init(tmp_path, how),)

        assert _up(install, "postgres") != 0

        def serves() -> bool:
            ready = install.exec(
                "postgres", "pg_isready", "-h", "127.0.0.1", "-U", "postgres", check=False
            )
            return ready.returncode == 0

        def health() -> str:
            state = install.containers()["postgres"]["State"]
            return str(state["Health"]["Status"])

        _until(serves, "the restarted server accepts connections")
        _until(lambda: health() == "unhealthy", "the restarted server is unhealthy")
        assert _up(install, "postgres") != 0
        assert serves() and health() != "healthy"
        assert "Skipping initialization" in install.logs(["postgres"], tail=200)


@pytest.fixture(scope="module")
def unlisted(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Bundle]:
    _require_docker()
    with bundle(tmp_path_factory.mktemp("no-list")) as install:
        yield install


@pytest.mark.parametrize("case", ["missing", "a-directory", "empty", "blank-lines", "unreadable"])
def test_keycloak_does_not_start_without_a_password_list(unlisted: Bundle, case: str) -> None:
    """ASVS 6.2.4: the realm's policy reads the file, and an empty one refuses nothing."""
    path = unlisted.directory / case
    if case == "a-directory":
        path.mkdir()
    elif case != "missing":
        content = {"empty": "", "blank-lines": "\n  \n\n", "unreadable": "passwordpassword\n"}
        path.write_text(content[case], encoding="utf-8")
        path.chmod(0 if case == "unreadable" else 0o644)
    unlisted.write_env({**unlisted.values, "OPENIT_PASSWORD_LIST": str(path)})

    result = unlisted.compose(
        "up", "--detach", "--wait", "--wait-timeout", "120", "--force-recreate", "keycloak",
        check=False,
    )  # fmt: skip

    assert result.returncode != 0
    if "bind source path does not exist" in result.stderr:
        assert case == "missing"  # Docker Engine on Linux refuses the mount itself
        return
    logs = unlisted.logs(["keycloak"], tail=200)
    assert "OPENIT_PASSWORD_LIST" in logs, logs or result.stderr
    assert "Listening on" not in logs


# --- The running install ----------------------------------------------------------------


@pytest.fixture(scope="module")
def running(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Bundle]:
    _require_docker()
    with bundle(tmp_path_factory.mktemp("install")) as install:
        install.up()
        yield install


_READYZ = """
import json, urllib.request
with urllib.request.urlopen('http://127.0.0.1:8000/readyz', timeout=10) as r:
    print(json.dumps([r.status, json.load(r)]))
"""


def _assert_ready(install: Bundle) -> None:
    status, body = json.loads(install.python("app", _READYZ))
    assert status == 200
    assert body["checks"] == {"database": True, "keycloak": True, "vllm_a": True, "vllm_b": True}


def _assert_one_shots_succeeded(containers: dict[str, dict[str, Any]]) -> None:
    for name in ONE_SHOT:
        state = containers[name]["State"]
        assert (state["Status"], state["ExitCode"]) == ("exited", 0), name


def test_the_one_shot_services_succeed_and_the_app_is_healthy(running: Bundle) -> None:
    containers = running.containers()
    _assert_one_shots_succeeded(containers)
    for name in LONG_RUNNING:
        assert containers[name]["State"]["Health"]["Status"] == "healthy", name


def test_readyz_reports_the_database_keycloak_and_both_models(running: Bundle) -> None:
    _assert_ready(running)


def test_the_model_servers_want_the_key(running: Bundle) -> None:
    """So `vllm_a: true` above says the app sent the install's key."""
    script = """
import urllib.request, urllib.error
for host in ('vllm-a', 'vllm-b'):
    try:
        urllib.request.urlopen(f'http://{host}:8000/v1/models', timeout=10)
    except urllib.error.HTTPError as error:
        print(error.code)
"""
    assert running.python("app", script).split() == ["401", "401"]


def test_the_app_is_not_root_and_has_no_proxy_settings(running: Bundle) -> None:
    assert int(running.exec("app", "id", "-u").stdout.strip()) != 0
    names = {line.split("=", 1)[0] for line in running.exec("app", "env").stdout.splitlines()}
    assert not {name for name in names if name.upper().endswith("_PROXY")}
    # Unset optional settings are absent, not empty, so the app's defaults apply.
    assert "OPENIT_SESSION_IDLE_MINUTES" not in names


def test_no_port_reaches_beyond_the_loopback_and_no_network_beyond_the_host(
    running: Bundle,
) -> None:
    containers = running.containers()
    for name, container in containers.items():
        bindings = (container["HostConfig"]["PortBindings"] or {}).values()
        assert {b["HostIp"] for found in bindings for b in found or []} <= {"127.0.0.1"}, name
    assert set(containers["app"]["NetworkSettings"]["Networks"]) == {
        f"{running.project}_internal",
        f"{running.project}_edge",
    }


_REALM = """
import base64, json, sys, urllib.parse, urllib.request

def post(path, client, secret, data):
    request = urllib.request.Request(
        'http://keycloak:8080' + path, data=urllib.parse.urlencode(data).encode())
    request.add_header('Authorization', 'Basic ' + base64.b64encode(
        f'{client}:{secret}'.encode()).decode())
    with urllib.request.urlopen(request, timeout=10) as response:
        return json.load(response)

def issuer(token):
    part = token.split('.')[1]
    return json.loads(base64.urlsafe_b64decode(part + '=' * (-len(part) % 4)))['iss']

web_secret, backend_secret, config_secret = sys.argv[1:4]
grant = {'grant_type': 'client_credentials'}
openit = '/realms/openit/protocol/openid-connect/token'
backend = post(openit, 'openit-backend', backend_secret, grant)['access_token']
master = post('/realms/master/protocol/openid-connect/token', 'openit-config',
              config_secret, grant)['access_token']
seen = post(openit + '/introspect', 'openit-web', web_secret, {'token': backend})
print(json.dumps([issuer(backend), issuer(master), 'active' in seen]))
"""


def test_the_realm_holds_the_install_values_and_public_addresses(running: Bundle) -> None:
    """The app reaches Keycloak at its internal address; the tokens name the public one."""
    values = running.values
    output = running.python(
        "app",
        _REALM,
        values["OPENIT_WEB_CLIENT_SECRET"],
        values["OPENIT_BACKEND_CLIENT_SECRET"],
        values["OPENIT_KEYCLOAK_CONFIG_SECRET"],
    )

    assert json.loads(output) == [
        f"https://{AUTH_DOMAIN}/realms/openit",
        f"https://{AUTH_DOMAIN}:8443/realms/master",
        True,
    ]
    environment = running.exec("app", "env").stdout.splitlines()
    assert f"OPENIT_PUBLIC_BASE_URL=https://{DOMAIN}" in environment
    assert f"OPENIT_KEYCLOAK_PUBLIC_URL=https://{AUTH_DOMAIN}" in environment


@pytest.mark.parametrize(
    ("account", "password", "own", "other"),
    [
        (account, password, own, other)
        for account, password, own, others in (
            ("openit", "OPENIT_APP_DB_PASSWORD", "openit", ("keycloak", "postgres", "template1")),
            (
                "keycloak",
                "OPENIT_KEYCLOAK_DB_PASSWORD",
                "keycloak",
                ("openit", "postgres", "template1"),
            ),
        )
        for other in others
    ],
)
def test_each_database_account_opens_its_own_database_only(
    running: Bundle, account: str, password: str, own: str, other: str
) -> None:
    def query(database: str, password_value: str) -> tuple[int, str]:
        # Over TCP to the container's own address, as the other services connect.
        script = (
            'PGPASSWORD="$1" psql -h "$(hostname -i | cut -d" " -f1)" -U "$2" -d "$3" -tAc '
            '"select bool_or(rolsuper or rolcreaterole or rolcreatedb) from pg_roles '
            "where rolname = current_user; "
            "select count(*) > 0 from pg_tables where schemaname = 'public' "
            'and tableowner = current_user"'
        )
        result = running.exec(
            "postgres", "sh", "-c", script, "sh", password_value, account, database, check=False
        )
        return result.returncode, result.stdout + result.stderr

    code, output = query(own, running.values[password])
    assert (code, output.split()) == (0, ["f", "t"]), output
    code, output = query(other, running.values[password])
    assert code != 0 and "permission denied for database" in output, output
    code, output = query(own, "not-the-password")
    assert code != 0 and "password authentication failed" in output, output


def test_the_update_command_runs_the_one_shots_again(running: Bundle) -> None:
    """Design §4: config-cli logs in again although master now has its public address."""
    before = running.containers()

    running.up("--force-recreate")

    after = running.containers()
    _assert_one_shots_succeeded(after)
    for name in after:
        assert after[name]["Id"] != before[name]["Id"], name
    _assert_ready(running)


def test_a_plain_up_runs_the_one_shots_again(running: Bundle) -> None:
    """The migrations and the realm are applied on every `up`, not on an update only."""
    before = running.containers()

    running.compose("up", "--detach", "--wait")

    def rerun() -> bool:
        now = running.containers()
        return all(
            now[name]["State"]["StartedAt"] > before[name]["State"]["StartedAt"]
            and now[name]["State"]["Status"] == "exited"
            for name in ONE_SHOT
        )

    _until(rerun, "every one-shot ran again", 180.0)
    after = running.containers()
    _assert_one_shots_succeeded(after)
    for name in LONG_RUNNING:
        assert after[name]["Id"] == before[name]["Id"], name


def test_keycloak_metrics_stay_on_the_management_port(running: Bundle) -> None:
    script = """
import urllib.request, urllib.error
try:
    print(urllib.request.urlopen('http://keycloak:8080/metrics', timeout=10).status)
except urllib.error.HTTPError as error:
    print(error.code)
"""
    assert running.python("app", script).strip() == "404"


def test_keycloak_is_not_ready_without_its_database(running: Bundle) -> None:
    check = running.config()["services"]["keycloak"]["healthcheck"]["test"]
    assert check[0] == "CMD"

    def ready() -> bool:
        return running.exec("keycloak", *check[1:], check=False).returncode == 0

    assert ready()
    running.compose("stop", "postgres")
    try:
        _until(lambda: not ready(), "Keycloak's healthcheck fails without PostgreSQL")
    finally:
        running.compose("start", "postgres")
    _until(ready, "Keycloak is ready again")
