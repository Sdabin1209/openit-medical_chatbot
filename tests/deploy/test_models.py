"""The bundle's model services (phase 7 part 2 design §10): what compose.yaml says of
models-fetch, vllm-a and vllm-b, the fetch script, and the script model B starts with.

The scripts run here in the small Python image. Nothing reads a token of this machine or
reaches the private repository: the download test takes two folders of a small public test
repository, pinned to a commit, without a token.

- OPENIT_TEST_VLLM_IMAGE: a vLLM image on this computer. The download test then uses its
  Hugging Face client instead of installing one in the small image, and the smoke test
  starts it instead of the pinned one.
- OPENIT_TEST_MODELS_DIR: a directory with the two weight folders. Set, the smoke test
  starts model A from it on this computer's GPU.
- OPENIT_TEST_GPU_MEMORY_UTILIZATION: the smoke test's share of the GPU (default: the
  bundle's).
"""

import json
import os
import subprocess
import time
from collections.abc import Iterator, Mapping, Sequence
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest

from tests.deploy.compose_support import ROOT, Bundle, bundle
from tests.support.docker_probe import docker_unreachable

pytestmark = pytest.mark.integration

PYTHON_IMAGE = (
    "python:3.12.16-slim-trixie@sha256:"
    "5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016"
)
# docs/research/compose-bundle.md section 2: vLLM 0.34.0.
VLLM_IMAGE = (
    "vllm/vllm-openai:v0.34.0@sha256:"
    "20fdb089454afbb324efa4110a2c025ff7b27cc1a086e07aa580b18df8ad1ce1"
)
FOLDERS = {"a": "merged_A_1118_w4a16", "b": "merged_B_1118_w4a16"}
FETCH = ROOT / "deploy" / "models" / "fetch.py"
WAIT = ROOT / "deploy" / "vllm" / "wait_for.py"

# A public test repository with folders, at one commit. The two folders are a few small
# files; the others hold its (also small) weights, which must not be fetched.
PUBLIC_REPO = "hf-internal-testing/tiny-stable-diffusion-pipe"
PUBLIC_REVISION = "3ee6c9f225f088ad5d35b624b6514b091e6a4849"
PUBLIC_FOLDERS = ("scheduler", "tokenizer")
PUBLIC_FILES = {
    "scheduler/scheduler_config.json",
    "tokenizer/merges.txt",
    "tokenizer/special_tokens_map.json",
    "tokenizer/tokenizer_config.json",
    "tokenizer/vocab.json",
}
HUB_CLIENT = "huggingface_hub==2.5.0"

FAKE_TOKEN = "hf_not-a-real-token-0123456789"
COMMIT = "0" * 40


def _require_docker() -> None:
    unreachable = docker_unreachable()
    if unreachable is not None:
        pytest.skip(f"the Docker daemon is unreachable: {unreachable}")


def _docker(
    *args: str, env: Mapping[str, str] | None = None, timeout: int = 300
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["docker", *args],
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
        env={**os.environ, **(env or {})},
    )


def _bind(source: Path, target: str) -> list[str]:
    # Docker Desktop makes a missing source an empty directory, of root's, where it was.
    assert source.exists(), f"{source} is missing"
    return ["--mount", f"type=bind,source={source},target={target},readonly"]


def _run(
    command: Sequence[str],
    *,
    image: str = PYTHON_IMAGE,
    env: Mapping[str, str] | None = None,
    options: Sequence[str] = (),
    network: str = "none",
) -> tuple[int, str]:
    """A container that is removed when it ends; its exit status and all it said.

    The environment is passed by name, so no value is on a command line."""
    env = env or {}
    named = [argument for name in env for argument in ("--env", name)]
    result = _docker(
        "run", "--rm", "--network", network, "--entrypoint", command[0], *named, *options,
        image, *command[1:],
        env=env,
    )  # fmt: skip
    return result.returncode, result.stdout + result.stderr


# --- The compose model ------------------------------------------------------------------


@pytest.fixture(scope="module")
def unstarted(tmp_path_factory: pytest.TempPathFactory) -> Bundle:
    _require_docker()
    return bundle(tmp_path_factory.mktemp("models-config"))


def _services(install: Bundle, **env: str) -> dict[str, Any]:
    """compose.yaml alone with the install's `.env`; an empty value takes a name out."""
    values = {**install.values, **env}
    install.write_env({name: value for name, value in values.items() if value})
    services: dict[str, Any] = install.config(override=False)["services"]
    return services


def _flags(service: dict[str, Any]) -> dict[str, str]:
    model, *rest = service["command"]
    assert len(rest) % 2 == 0, rest
    return {"model": model, **dict(zip(rest[::2], rest[1::2], strict=True))}


def _mounts(service: dict[str, Any]) -> dict[str, tuple[str, str, bool]]:
    return {
        v["target"]: (v["type"], v["source"], v.get("read_only", False)) for v in service["volumes"]
    }


@pytest.mark.parametrize(("name", "length"), [("a", "5120"), ("b", "4096")])
def test_each_model_server_serves_its_folder_with_the_flags(
    unstarted: Bundle, name: str, length: str
) -> None:
    services = _services(unstarted)
    server = services[f"vllm-{name}"]

    assert server["image"] == VLLM_IMAGE
    flags = _flags(server)
    assert json.loads(flags.pop("--default-chat-template-kwargs")) == {"enable_thinking": False}
    assert flags == {
        "model": f"/models/{FOLDERS[name]}",
        "--served-model-name": f"openit-{name}",
        "--max-model-len": length,
        "--gpu-memory-utilization": "0.45",
        "--structured-outputs-config.backend": "xgrammar",
    }
    environment = server["environment"]
    assert environment["HF_HUB_OFFLINE"] == "1"
    assert environment["VLLM_NO_USAGE_STATS"] == "1"
    # vLLM's --api-key, from the environment: never on a command line or in its log.
    assert environment["VLLM_API_KEY"] == unstarted.values["OPENIT_VLLM_API_KEY"]
    assert unstarted.values["OPENIT_VLLM_API_KEY"] not in json.dumps(
        {k: v for k, v in server.items() if k != "environment"}
    )
    assert server["deploy"]["resources"]["reservations"]["devices"] == [
        {"capabilities": ["gpu"], "driver": "nvidia", "count": -1}
    ]
    assert set(server["networks"]) == {"internal"}
    assert not server.get("ports")
    assert server["restart"] == "unless-stopped"
    assert server["stop_grace_period"] == "30s"
    # vLLM's processes talk through shared memory; Docker's default is 64 MB.
    assert server["shm_size"] == str(2 * 1024**3)
    check = server["healthcheck"]
    assert "/v1/models" in check["test"][-1] and "VLLM_API_KEY" in check["test"][-1]
    assert check["start_period"] == "30m0s"


def test_the_lengths_share_and_folders_are_settings_the_app_agrees_with(
    unstarted: Bundle,
) -> None:
    services = _services(
        unstarted,
        OPENIT_A_MAX_MODEL_LEN="6000",
        OPENIT_B_MAX_MODEL_LEN="3000",
        OPENIT_VLLM_GPU_MEMORY_UTILIZATION="0.4",
        OPENIT_VLLM_START_PERIOD="45m",
        OPENIT_A_MODEL_FOLDER="other-a",
        OPENIT_B_MODEL_FOLDER="other-b",
    )

    for name, length in (("a", "6000"), ("b", "3000")):
        server = services[f"vllm-{name}"]
        flags = _flags(server)
        assert flags["--max-model-len"] == length
        assert flags["--gpu-memory-utilization"] == "0.4"
        assert flags["model"] == f"/models/other-{name}"
        assert server["healthcheck"]["start_period"] == "45m0s"
        assert services["app"]["environment"][f"OPENIT_{name.upper()}_MAX_MODEL_LEN"] == length
        fetched = services["models-fetch"]["environment"]
        assert fetched[f"OPENIT_{name.upper()}_MODEL_FOLDER"] == f"other-{name}"


def test_model_b_waits_for_model_a_and_the_app_waits_for_neither(unstarted: Bundle) -> None:
    services = _services(unstarted)

    # In the entrypoint, because `depends_on` does not hold after a reboot.
    assert services["vllm-b"]["entrypoint"] == [
        "python3", "-I", "/opt/openit/wait_for.py", "http://vllm-a:8000/v1/models",
        "vllm", "serve",
    ]  # fmt: skip
    assert services["vllm-a"].get("entrypoint") is None  # the image's own: vllm serve
    for name in ("vllm-a", "vllm-b"):
        assert set(services[name]["depends_on"]) == {"models-fetch"}, name
        condition = services[name]["depends_on"]["models-fetch"]["condition"]
        assert condition == "service_completed_successfully"
    for name, service in services.items():
        if name not in ("vllm-a", "vllm-b"):
            models = {"models-fetch", "vllm-a", "vllm-b"}
            assert not models & set(service.get("depends_on", {})), name
    # The weights come after the rest: when one of `up`'s services fails, Compose starts
    # none of those still waiting.
    after = services["models-fetch"]["depends_on"]
    assert {name: after[name]["condition"] for name in after} == {"proxy": "service_started"}


def test_only_models_fetch_reaches_hugging_face_and_holds_the_token(
    unstarted: Bundle,
) -> None:
    install_dir = unstarted.values["OPENIT_MODELS_DIR"]
    services = _services(
        unstarted,
        OPENIT_MODELS_DIR="",
        OPENIT_HF_REPO="owner/repo",
        OPENIT_HF_REVISION=COMMIT,
        OPENIT_HF_TOKEN=FAKE_TOKEN,
    )
    fetch = services["models-fetch"]

    assert fetch["image"] == VLLM_IMAGE
    assert fetch["entrypoint"] == ["python3", "-I", "/opt/openit/fetch.py"]
    assert fetch["restart"] == "no"
    # Python as the first process would not end on a stop in the middle of a download.
    assert fetch["init"] is True
    assert fetch["environment"]["OPENIT_HF_TOKEN"] == FAKE_TOKEN
    assert fetch["environment"]["OPENIT_HF_REVISION"] == COMMIT
    assert fetch["environment"]["OPENIT_HF_REPO"] == "owner/repo"
    assert not fetch["environment"].get("OPENIT_MODELS_DIR")
    assert set(fetch["networks"]) == {"download"}
    for name, service in services.items():
        if name != "models-fetch":
            assert FAKE_TOKEN not in json.dumps(service), name
            assert "download" not in service["networks"], name
    assert FAKE_TOKEN not in json.dumps({k: v for k, v in fetch.items() if k != "environment"})
    model = unstarted.config(override=False)
    assert not model["networks"]["download"].get("internal")

    # The weights are in a volume of the install: fetch writes it, the servers read it.
    assert _mounts(fetch)["/download"] == ("volume", "models", False)
    assert _mounts(fetch)["/models"] == ("volume", "models", True)
    for name in ("vllm-a", "vllm-b"):
        assert _mounts(services[name])["/models"] == ("volume", "models", True), name

    # With a directory of weights on this computer, that is what they read, read-only.
    services = _services(unstarted, OPENIT_MODELS_DIR=install_dir)
    assert services["models-fetch"]["environment"]["OPENIT_MODELS_DIR"] == install_dir
    for name in ("models-fetch", "vllm-a", "vllm-b"):
        assert _mounts(services[name])["/models"] == ("bind", install_dir, True), name


# --- The fetch script: which settings it takes ------------------------------------------


def _weights(directory: Path, folders: Sequence[str] = tuple(FOLDERS.values())) -> Path:
    for folder in folders:
        (directory / folder).mkdir(parents=True)
        (directory / folder / "config.json").write_text("{}", encoding="utf-8")
    return directory


def _fetch(env: Mapping[str, str], models: Path) -> tuple[int, str]:
    return _run(
        ["python3", "-I", "/opt/openit/fetch.py"],
        env={
            "OPENIT_A_MODEL_FOLDER": FOLDERS["a"],
            "OPENIT_B_MODEL_FOLDER": FOLDERS["b"],
            **env,
        },
        options=[*_bind(FETCH, "/opt/openit/fetch.py"), *_bind(models, "/models")],
    )


_HUB = {"OPENIT_HF_REPO": "owner/repo", "OPENIT_HF_REVISION": COMMIT}
_DIR = {"OPENIT_MODELS_DIR": "/somewhere/models"}


@pytest.mark.parametrize(
    ("env", "said"),
    [
        ({}, ["neither", "OPENIT_MODELS_DIR", "OPENIT_HF_REPO"]),
        ({"OPENIT_MODELS_DIR": "", "OPENIT_HF_REPO": ""}, ["neither"]),
        ({**_DIR, **_HUB, "OPENIT_HF_TOKEN": FAKE_TOKEN}, ["both", "OPENIT_MODELS_DIR"]),
        ({**_DIR, "OPENIT_HF_TOKEN": FAKE_TOKEN}, ["both", "OPENIT_HF_TOKEN"]),
        (_HUB, ["missing", "OPENIT_HF_TOKEN"]),
        ({"OPENIT_HF_TOKEN": FAKE_TOKEN}, ["missing", "OPENIT_HF_REPO", "OPENIT_HF_REVISION"]),
        # Compose takes these as paths. One without "./" it reads as the name of a volume
        # and refuses itself, so the script never sees it.
        *(
            ({"OPENIT_MODELS_DIR": directory}, ["absolute"])
            for directory in ("./models", "../models", "~/models")
        ),
        *(
            (
                {**_HUB, "OPENIT_HF_REVISION": revision, "OPENIT_HF_TOKEN": FAKE_TOKEN},
                ["OPENIT_HF_REVISION", "full commit hash"],
            )
            for revision in ("main", "v1.0", COMMIT[:12], f"{COMMIT}0", "G" * 40)
        ),
        # The token put in the revision's place.
        (
            {**_HUB, "OPENIT_HF_REVISION": FAKE_TOKEN, "OPENIT_HF_TOKEN": FAKE_TOKEN},
            ["OPENIT_HF_REVISION", "full commit hash"],
        ),
        ({**_DIR, "OPENIT_A_MODEL_FOLDER": "../elsewhere"}, ["OPENIT_A_MODEL_FOLDER"]),
        ({**_DIR, "OPENIT_B_MODEL_FOLDER": ".."}, ["OPENIT_B_MODEL_FOLDER"]),
    ],
)
def test_fetch_refuses_settings_that_do_not_name_one_source(
    tmp_path: Path, env: dict[str, str], said: list[str]
) -> None:
    _require_docker()
    code, output = _fetch(env, _weights(tmp_path))

    assert code != 0
    for word in said:
        assert word in output, output
    assert FAKE_TOKEN not in output
    assert "Traceback" not in output, output


def test_fetch_downloads_nothing_when_the_weights_are_here(tmp_path: Path) -> None:
    """The small image has no Hugging Face client and the container no network."""
    _require_docker()
    code, output = _fetch(_DIR, _weights(tmp_path))

    assert code == 0, output
    assert "nothing to download" in output


@pytest.mark.parametrize("present", [FOLDERS["a"], FOLDERS["b"]])
def test_fetch_refuses_a_weights_directory_without_both_folders(
    tmp_path: Path, present: str
) -> None:
    _require_docker()
    (missing,) = set(FOLDERS.values()) - {present}

    code, output = _fetch(_DIR, _weights(tmp_path, [present]))

    assert code != 0
    assert f"{missing}/config.json" in output and f"{present}/config.json" not in output, output


# A stand-in for the Hugging Face client whose error repeats what it was given, over
# several lines. The token is the one fetch.py handed it.
_LEAKING_CLIENT = """
class HfApi:
    def __init__(self, token):
        self.token = token

    def list_repo_tree(self, repo, **_):
        raise RuntimeError(
            f'401 for {repo}\\nAuthorization: Bearer {self.token}\\r\\n\\nrequest id 1'
        )

def snapshot_download(*_, **__):
    raise AssertionError('not reached')
"""


def test_a_download_that_fails_says_why_in_one_line_and_never_the_token(
    tmp_path: Path,
) -> None:
    """All three settings, so the real script goes to download, with the stand-in where
    the small image would have the client."""
    _require_docker()
    client = tmp_path / "huggingface_hub"
    client.mkdir()
    (client / "__init__.py").write_text(_LEAKING_CLIENT, encoding="utf-8")
    (client / "hf_api.py").write_text("class RepoFile:\n    pass\n", encoding="utf-8")

    code, output = _run(
        ["python3", "-I", "/opt/openit/fetch.py"],
        env={
            "OPENIT_A_MODEL_FOLDER": FOLDERS["a"],
            "OPENIT_B_MODEL_FOLDER": FOLDERS["b"],
            **_HUB,
            "OPENIT_HF_TOKEN": FAKE_TOKEN,
        },
        options=[
            *_bind(FETCH, "/opt/openit/fetch.py"),
            *_bind(client, "/usr/local/lib/python3.12/site-packages/huggingface_hub"),
        ],
    )

    assert code != 0
    assert FAKE_TOKEN not in output, output
    assert output.splitlines() == [
        "models-fetch: could not download: RuntimeError: 401 for owner/repo "
        "Authorization: Bearer *** request id 1"
    ]


# --- The fetch script: the download ------------------------------------------------------


_DOWNLOAD = """
import sys
from pathlib import Path
sys.path.insert(0, '/opt/openit')
import fetch
repo, revision, *folders = sys.argv[1:]
# token=False: send none, not even a saved one.
fetch.download(repo, revision, folders, Path('/download'), token=False)
"""
_LIST = """
import os
for root, _, files in os.walk('/download'):
    for name in files:
        print(os.path.relpath(os.path.join(root, name), '/download'))
"""


@pytest.fixture
def volume() -> Iterator[str]:
    _require_docker()
    name = f"openit-models-test-{uuid4().hex[:8]}"
    assert _docker("volume", "create", name).returncode == 0
    try:
        yield name
    finally:
        _docker("volume", "rm", "--force", name)


def _download(volume: str, *, network: str = "bridge", script: str = _DOWNLOAD) -> tuple[int, str]:
    """Run the script's `download` for the public repository into the volume. Without
    OPENIT_TEST_VLLM_IMAGE and with a network, the client is installed first."""
    image = os.environ.get("OPENIT_TEST_VLLM_IMAGE")
    command = ["python3", "-I", "-c", script, PUBLIC_REPO, PUBLIC_REVISION, *PUBLIC_FOLDERS]
    if image is None and network != "none":
        install = f'pip install --quiet --no-cache-dir --root-user-action=ignore "{HUB_CLIENT}"'
        command = ["sh", "-c", f'{install} && exec "$@"', "sh", *command]
    return _run(
        command,
        image=image or PYTHON_IMAGE,
        env={"HF_HUB_DISABLE_TELEMETRY": "1"},
        options=[
            *_bind(FETCH, "/opt/openit/fetch.py"),
            "--mount",
            f"type=volume,source={volume},target=/download",
        ],
        network=network,
    )


def _files(volume: str) -> set[str]:
    code, output = _run(
        ["python3", "-I", "-c", _LIST],
        options=["--mount", f"type=volume,source={volume},target=/download,readonly"],
    )
    assert code == 0, output
    return set(output.split())


def _in_volume(volume: str, script: str) -> None:
    code, output = _run(
        ["sh", "-c", script], options=["--mount", f"type=volume,source={volume},target=/download"]
    )
    assert code == 0, output


def test_fetch_downloads_the_two_folders_once(volume: str) -> None:
    marker = ".openit-models.json"

    code, output = _download(volume)

    assert code == 0, output
    assert _files(volume) == PUBLIC_FILES | {marker}

    # What is there is not fetched again: no client and no network are needed. What an
    # unfinished download of another revision left is removed.
    _in_volume(volume, "mkdir -p /download/.incoming/other && echo x > /download/.incoming/other/x")
    code, output = _download(volume, network="none")
    assert code == 0, output
    assert "already there" in output
    assert _files(volume) == PUBLIC_FILES | {marker}

    # A file that went missing is noticed, and without the network that is an error.
    _in_volume(volume, "rm /download/tokenizer/vocab.json")
    code, output = _download(volume, network="none")
    assert code != 0, output
    assert "already there" not in output

    # A folder is replaced as a whole: nothing of another revision stays beside the new.
    _in_volume(volume, "echo stale > /download/scheduler/left-over.bin")
    code, output = _download(volume)
    assert code == 0, output
    assert _files(volume) == PUBLIC_FILES | {marker}


def test_fetch_refuses_a_folder_the_repository_does_not_have(volume: str) -> None:
    script = _DOWNLOAD.replace("folders, Path", "[*folders, 'no-such-folder'], Path")

    code, output = _download(volume, script=script)

    assert code != 0
    assert "no-such-folder" in output
    assert not _files(volume)


# --- What model B starts with, and the servers' healthcheck -----------------------------


# A stand-in for model A that starts listening late and wants the key.
_LATE_SERVER = """
import http.server, os, time

class Models(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        right = self.headers.get('Authorization') == 'Bearer ' + os.environ['SERVER_KEY']
        self.send_response(200 if right and self.path == '/v1/models' else 401)
        self.end_headers()

time.sleep(float(os.environ.get('SERVER_DELAY', '0')))
print('the server listens', flush=True)
http.server.HTTPServer(('127.0.0.1', 8000), Models).serve_forever()
"""


def _beside_server(then: str, *, key: str, delay: float, command: Sequence[str]) -> tuple[int, str]:
    """Run `command` in a container where the stand-in server runs in the background."""
    script = f'python3 -I -c "$SERVER" & {then} exec "$@"'
    return _run(
        ["sh", "-c", script, "sh", *command],
        env={
            "SERVER": _LATE_SERVER,
            "SERVER_KEY": "the-key",
            "SERVER_DELAY": str(delay),
            "VLLM_API_KEY": key,
        },
        options=_bind(WAIT, "/opt/openit/wait_for.py"),
    )


_WAITING = ["python3", "-I", "/opt/openit/wait_for.py", "http://127.0.0.1:8000/v1/models"]


def test_the_wait_starts_the_server_only_once_the_other_answers_to_the_key() -> None:
    _require_docker()
    code, output = _beside_server(
        "", key="the-key", delay=3, command=[*_WAITING, "echo", "served", "--flag", "a b"]
    )

    assert code == 0, output
    assert output.index("the server listens") < output.index("served --flag a b"), output
    assert "the-key" not in output


def test_the_wait_goes_on_while_the_key_is_refused() -> None:
    _require_docker()
    code, output = _beside_server(
        "", key="another-key", delay=0, command=["timeout", "8", *_WAITING, "echo", "served"]
    )

    assert code == 124, output
    assert "served" not in output and "another-key" not in output
    assert "401" in output, output


def test_a_stop_ends_the_wait_at_once() -> None:
    """As the container's first process, it gets no signal it has not asked for."""
    _require_docker()
    name = f"openit-models-test-{uuid4().hex[:8]}"
    try:
        started = _docker(
            "run", "--detach", "--name", name, "--network", "none", "--env", "VLLM_API_KEY",
            *_bind(WAIT, "/opt/openit/wait_for.py"), PYTHON_IMAGE,
            *_WAITING, "echo", "served",
            env={"VLLM_API_KEY": "the-key"},
        )  # fmt: skip
        assert started.returncode == 0, started.stderr
        time.sleep(3)

        before = time.monotonic()
        assert _docker("stop", "--time", "30", name).returncode == 0

        assert time.monotonic() - before < 15
        state = _docker("inspect", "--format", "{{.State.ExitCode}}", name).stdout.strip()
        assert state == "143"
    finally:
        _docker("rm", "--force", name)


@pytest.mark.parametrize(("key", "healthy"), [("the-key", True), ("another-key", False)])
def test_a_model_server_is_healthy_only_when_its_models_answer_to_the_key(
    unstarted: Bundle, key: str, healthy: bool
) -> None:
    services = _services(unstarted)
    check = services["vllm-a"]["healthcheck"]["test"]
    assert check == services["vllm-b"]["healthcheck"]["test"]
    assert check[0] == "CMD"

    code, output = _beside_server("sleep 2;", key=key, delay=0, command=check[1:])

    assert (code == 0) is healthy, output


# --- The install without its models -----------------------------------------------------


def test_the_rest_of_the_install_starts_when_the_weights_cannot_be_had(tmp_path: Path) -> None:
    """Neither source set: models-fetch fails and no model server starts, but the login
    and the app are there (design §4)."""
    _require_docker()
    with bundle(tmp_path) as install:
        del install.values["OPENIT_MODELS_DIR"]
        install.write_env(install.values)

        # The operator's command, without --wait.
        result = install.compose("up", "--detach", "--build", check=False, timeout=1200)

        assert result.returncode != 0
        # Compose starts nothing more after `up` has returned: what is not started now
        # stays so, and this waits only for the proxy's healthcheck.
        deadline = time.monotonic() + 60
        while True:
            containers = install.containers()
            health = containers["proxy"]["State"].get("Health", {}).get("Status")
            if health == "healthy":
                break
            assert time.monotonic() < deadline, f"{result.stderr[-3000:]}\n{install.logs()}"
            time.sleep(3)
        assert containers["app"]["State"]["Health"]["Status"] == "healthy"
        assert containers["models-fetch"]["State"]["ExitCode"] != 0
        assert "neither source of the weights is set" in install.logs(["models-fetch"])
        for name in ("vllm-a", "vllm-b"):
            assert containers[name]["State"]["Status"] == "created", name


# --- Smoke: model A on this computer's GPU ----------------------------------------------


_ASK = """
import json, os, sys, urllib.request

def call(path, body=None):
    request = urllib.request.Request('http://127.0.0.1:8000/v1' + path, headers={
        'Authorization': 'Bearer ' + os.environ['VLLM_API_KEY'],
        'Content-Type': 'application/json'})
    data = None if body is None else json.dumps(body).encode()
    with urllib.request.urlopen(request, data, timeout=120) as response:
        return json.load(response)

schema = {'type': 'object', 'properties': {'ok': {'type': 'boolean'}}, 'required': ['ok'],
          'additionalProperties': False}
reply = call('/chat/completions', {
    'model': 'openit-a', 'max_tokens': 20,
    'messages': [{'role': 'user', 'content': 'Say ok.'}],
    'chat_template_kwargs': {'enable_thinking': False},
    'response_format': {'type': 'json_schema',
                        'json_schema': {'name': 'ok', 'schema': schema}}})
served = call('/models')['data']
print(json.dumps([[m['id'] for m in served], [m['max_model_len'] for m in served],
                  json.loads(reply['choices'][0]['message']['content'])]))
"""
_SMOKE_SECONDS = 600


def _gpu_used() -> str:
    found = subprocess.run(
        ["nvidia-smi", "--query-gpu=memory.used,memory.total", "--format=csv,noheader"],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    return found.stdout.strip()


def test_model_a_serves_the_local_weights_on_this_gpu(tmp_path: Path) -> None:
    weights = os.environ.get("OPENIT_TEST_MODELS_DIR")
    if not weights:
        pytest.skip("OPENIT_TEST_MODELS_DIR is not set")
    _require_docker()
    env = {"OPENIT_MODELS_DIR": weights}
    if share := os.environ.get("OPENIT_TEST_GPU_MEMORY_UTILIZATION"):
        env["OPENIT_VLLM_GPU_MEMORY_UTILIZATION"] = share
    image = os.environ.get("OPENIT_TEST_VLLM_IMAGE")
    if image is None and _docker("image", "inspect", VLLM_IMAGE).returncode != 0:
        pytest.skip("the pinned vLLM image is not here and OPENIT_TEST_VLLM_IMAGE is not set")

    print("GPU memory before:", _gpu_used())
    with bundle(tmp_path, env=env) as install:
        if image is not None:
            override = tmp_path / "image.yaml"
            override.write_text(
                f"services:\n  vllm-a:\n    image: {image}\n    pull_policy: never\n",
                encoding="utf-8",
            )
            # compose.yaml and this file only: not the fake model servers.
            files = ["--file", str(override)]
        else:
            files = []
        compose = [
            "compose", "--project-name", install.project, "--env-file", str(install.env_file),
            "--file", str(ROOT / "compose.yaml"), *files,
        ]  # fmt: skip
        name = f"{install.project}-smoke"
        log = tmp_path / "vllm-a.log"
        follower: subprocess.Popen[bytes] | None = None

        def said() -> str:
            return log.read_text(encoding="utf-8", errors="replace")

        try:
            # One container: vllm-a as the compose file has it, nothing it depends on.
            started = _docker(
                *compose, "run", "--rm", "--detach", "--no-deps", "--name", name, "vllm-a"
            )
            assert started.returncode == 0, started.stderr
            # `--rm` takes the logs with a server that ends, so they are followed.
            with log.open("wb") as file:
                follower = subprocess.Popen(
                    ["docker", "logs", "--follow", name], stdout=file, stderr=subprocess.STDOUT
                )
            before = time.monotonic()
            health = ""
            while health != "healthy":
                found = _docker("inspect", "--format", "{{.State.Health.Status}}", name)
                assert found.returncode == 0, f"the server ended:\n{said()[-6000:]}"
                health = found.stdout.strip()
                assert time.monotonic() - before < _SMOKE_SECONDS, said()[-6000:]
                time.sleep(5)
            print(f"healthy after {time.monotonic() - before:.0f} s")
            print("GPU memory serving:", _gpu_used())

            answer = _docker("exec", name, "python3", "-I", "-c", _ASK)
            assert answer.returncode == 0, answer.stderr
            served, lengths, content = json.loads(answer.stdout)
            assert (served, lengths) == (["openit-a"], [5120])
            assert set(content) == {"ok"}
            assert _docker("port", name).stdout.strip() == ""
            assert install.values["OPENIT_VLLM_API_KEY"] not in said()
            for line in said().splitlines():
                if any(
                    word in line
                    for word in ("vLLM API server version", "KV cache", "generation_config")
                ):
                    print(line)
        finally:
            _docker("rm", "--force", name)
            if follower is not None:
                follower.wait(timeout=60)
            # With these files: the test override, which removes the install, has no
            # volume for vLLM's cache.
            _docker(*compose, "down", "--volumes", "--remove-orphans")
    time.sleep(5)
    print("GPU memory after:", _gpu_used())
