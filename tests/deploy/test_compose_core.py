"""The install bundle's core (phase 7 part 2 design §4, §5, §7, §8; carryover rulings R7,
"The app container"): PostgreSQL, the migrations, Keycloak with its realm, and the app.

The first half reads the compose model only. The second half starts one install with the
fake model servers and removes it again.
"""

import json
import re
import subprocess
from collections.abc import Iterator
from typing import Any

import pytest

from openit.interfaces.settings import AppSettings
from tests.deploy.compose_support import (
    AUTH_DOMAIN,
    COMPOSE_FILE,
    DOMAIN,
    ENV_EXAMPLE,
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

REQUIRED = (
    "OPENIT_DOMAIN",
    "OPENIT_AUTH_DOMAIN",
    *SECRET_NAMES,
    "OPENIT_PASSWORD_LIST",
    "OPENIT_ADDRESS_LIMITS",
)
ONE_SHOT = ("db-upgrade", "keycloak-config", "keycloak-master")
LONG_RUNNING = ("postgres", "keycloak", "app")
# Which install secrets each service is given (ASVS 13.2.2): its own and no other.
SECRETS_OF = {
    "postgres": {
        "OPENIT_POSTGRES_PASSWORD",
        "OPENIT_APP_DB_PASSWORD",
        "OPENIT_KEYCLOAK_DB_PASSWORD",
    },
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


def _example() -> tuple[dict[str, str], dict[str, str]]:
    """The sample's settings: those to fill in, and the optional ones shown commented."""
    filled_in: dict[str, str] = {}
    optional: dict[str, str] = {}
    for line in ENV_EXAMPLE.read_text(encoding="utf-8").splitlines():
        if found := re.fullmatch(r"(# )?(OPENIT_[A-Z0-9_]+)=(.*)", line):
            (optional if found[1] else filled_in)[found[2]] = found[3]
    return filled_in, optional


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
        assert optional[name] == default, name


def test_the_filled_settings_file_cannot_be_committed() -> None:
    ignored = subprocess.run(
        ["git", "check-ignore", "--quiet", ".env"], cwd=ROOT, timeout=30, check=False
    )
    assert ignored.returncode == 0


def test_nothing_is_published_and_the_networks_lead_nowhere(unstarted: Bundle) -> None:
    model = _model(unstarted)
    assert set(model["services"]) == {*ONE_SHOT, *LONG_RUNNING}
    assert not any(service.get("ports") for service in model["services"].values())
    assert model["networks"]["internal"]["internal"] is True
    assert model["networks"]["edge"]["internal"] is True
    on_edge = {name for name, s in model["services"].items() if "edge" in s["networks"]}
    assert on_edge == {"app", "keycloak"}
    assert model["name"] == unstarted.project
    assert re.search(r"^name: openit$", COMPOSE_FILE.read_text(encoding="utf-8"), re.M)


def test_every_service_rotates_its_log_and_restarts_as_its_kind(unstarted: Bundle) -> None:
    services = _model(unstarted)["services"]
    for name, service in services.items():
        assert service["logging"]["driver"] == "local", name
    for name in LONG_RUNNING:
        assert services[name]["restart"] == "unless-stopped", name
    for name in ONE_SHOT:
        assert services[name]["restart"] == "no", name
    assert services["app"]["stop_grace_period"] == "1m30s"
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
    for name in ("postgres", "keycloak", "app"):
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
        ("openit", "OPENIT_APP_DB_PASSWORD", "openit", "keycloak"),
        ("keycloak", "OPENIT_KEYCLOAK_DB_PASSWORD", "keycloak", "openit"),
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
