"""The visit tool: its pure parts, and `start`, `turn` and `form` against the real API in
process (memory storage, scripted models, the fake identity provider, a real uvicorn
socket so the reply streams as it would through the proxy). No Docker."""

import asyncio
import base64
import io
import json
import stat
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path

import httpx
import pytest
import pytest_asyncio
from tools.real_visit import (
    Event,
    State,
    TurnResult,
    first_text_seconds,
    load_state,
    parse_connect,
    read_events,
    render_turn,
    save_state,
    summarize,
)

from openit.domain.types import PatientId
from tests.application.test_turns import Setup, next_no
from tests.deploy.proxy_support import web_login
from tests.domain.turn.fakes import FakeCounselor, FakeInterpreter
from tests.interfaces.api.conftest import ROLE, ApiSetup
from tests.interfaces.api.test_real_disconnect import serving
from tools import real_visit

SECRET = "the-key-secret-that-must-not-be-printed"
NAMES = real_visit.Names("openit.localhost", "auth.openit.localhost")


def _lines(*timed: tuple[float, str]) -> list[tuple[float, str]]:
    return list(timed)


# --- The SSE reader ---


def test_read_events_skips_comments_and_stamps_each_event_when_it_ends() -> None:
    events = read_events(
        _lines(
            (0.1, ": ping"),
            (0.1, ""),
            (0.5, "event: waiting"),
            (0.5, "data: {}"),
            (0.6, ""),
            (1.0, "event: token"),
            (1.0, 'data: {"text": "안녕"}'),
            (1.2, ""),
            (2.0, "event: done"),
            (2.0, 'data: {"reply": "안녕",'),
            (2.0, 'data:  "status": "active"}'),
            (2.1, ""),
        )
    )
    assert events == [
        Event("waiting", {}, 0.6),
        Event("token", {"text": "안녕"}, 1.2),
        Event("done", {"reply": "안녕", "status": "active"}, 2.1),
    ]


def test_read_events_keeps_an_event_the_stream_ended_inside() -> None:
    events = read_events(_lines((1.0, "event: token"), (1.5, 'data: {"text": "a"}')))
    assert events == [Event("token", {"text": "a"}, 1.5)]


# --- The timing ---


def test_first_text_ignores_keep_alives_and_events_without_text() -> None:
    events = read_events(
        _lines(
            (10.5, ": ping"),
            (10.5, ""),
            (11.0, "event: waiting"),
            (11.0, "data: {}"),
            (11.0, ""),
            (12.0, "event: token"),
            (12.0, 'data: {"text": ""}'),
            (12.0, ""),
            (13.5, "event: token"),
            (13.5, 'data: {"text": "네"}'),
            (13.5, ""),
        )
    )
    assert first_text_seconds(events, sent_at=10.0) == pytest.approx(3.5)


def test_first_text_is_none_without_counselor_text() -> None:
    events = [Event("waiting", {}, 1.0), Event("error", {"kind": "no_response"}, 2.0)]
    assert first_text_seconds(events, sent_at=0.0) is None


def test_a_done_reply_counts_as_text_when_no_token_came() -> None:
    events = [Event("done", {"reply": "끝", "status": "ended"}, 4.0)]
    assert first_text_seconds(events, sent_at=1.0) == pytest.approx(3.0)


# --- What a turn comes to, and how it reads ---


def test_a_stream_without_text_is_a_failure_not_an_empty_reply() -> None:
    result = summarize([Event("waiting", {}, 1.0)], sent_at=0.0, ended_at=2.0)
    assert result.failure == "stream ended without counselor text"
    assert result.reply is None
    shown = render_turn(result, None)
    assert "failure: stream ended without counselor text" in shown
    assert "reply:" not in shown


def test_a_done_with_an_empty_reply_is_a_failure() -> None:
    result = summarize([Event("done", {"reply": "", "status": "active"}, 1.0)], 0.0, 1.0)
    assert result.failure == "stream ended without counselor text"


def test_an_error_event_is_a_failure_with_its_kind() -> None:
    error = {
        "kind": "format_violation",
        "counted": True,
        "retryable": True,
        "failure_streak": 1,
        "status": "active",
    }
    result = summarize([Event("error", error, 1.0)], 0.0, 1.0)
    assert result.failure == "error event: format_violation (retryable, failure_streak 1)"
    assert result.status == "active"


def test_a_good_turn_reads_reply_timing_item_and_end() -> None:
    events = [
        Event("token", {"text": "안"}, 1.25),
        Event("token", {"text": "녕"}, 1.5),
        Event("done", {"reply": "안녕", "status": "active"}, 2.0),
    ]
    result = summarize(events, sent_at=1.0, ended_at=2.5)
    assert result == TurnResult(
        reply="안녕", status="active", first_text_s=0.25, total_s=1.5, failure=None
    )
    shown = render_turn(result, ("Q1.D02", "문항의 말"))
    assert shown.splitlines() == [
        "reply: 안녕",
        "first_text_s (client-side, upper bound): 0.250",
        "total_s: 1.500",
        "item: Q1.D02 문항의 말",
        "status: active",
        "ended: no",
    ]


def test_an_ended_questionnaire_says_so() -> None:
    result = TurnResult(reply="끝", status="ended", first_text_s=1.0, total_s=2.0, failure=None)
    shown = render_turn(result, None)
    assert "item: none" in shown
    assert "ended: yes" in shown


# --- Arguments and the state file ---


def test_parse_connect() -> None:
    assert parse_connect("127.0.0.1:443") == ("127.0.0.1", 443)
    with pytest.raises(ValueError):
        parse_connect("127.0.0.1")


def test_the_state_file_is_mode_600_even_over_an_open_file(tmp_path: Path) -> None:
    path = tmp_path / "visit.json"
    path.write_text("{}")
    path.chmod(0o644)
    save_state(path, State("key-1", SECRET, "s-1", 3))
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert load_state(path) == State("key-1", SECRET, "s-1", 3)


def test_each_command_takes_a_fresh_client_credentials_token(tmp_path: Path) -> None:
    seen: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"access_token": f"t{len(seen)}"})

    client = httpx.Client(transport=httpx.MockTransport(answer))
    state = State("key-1", SECRET)
    assert real_visit.key_token(client, state, NAMES.realm_url) == "t1"
    assert real_visit.key_token(client, state, NAMES.realm_url) == "t2"
    request = seen[0]
    assert (
        str(request.url)
        == "https://auth.openit.localhost/realms/openit/protocol/openid-connect/token"
    )
    assert request.content == b"grant_type=client_credentials"
    credentials = base64.b64encode(f"key-1:{SECRET}".encode()).decode()
    assert request.headers["authorization"] == f"Basic {credentials}"


# --- Against the app ---


@pytest_asyncio.fixture
async def api() -> AsyncIterator[ApiSetup]:
    yield ApiSetup(await Setup().open())


@dataclass
class Served:
    api: ApiSetup
    port: int
    state_path: Path
    bearer: Callable[[], str]

    def client(self) -> httpx.Client:
        return httpx.Client(base_url=f"http://127.0.0.1:{self.port}", timeout=10.0)

    async def run(self, command: str, *args: str) -> tuple[int, str]:
        """One command of the tool, as main runs it after taking the token."""
        out = io.StringIO()

        def call() -> int:
            with self.client() as client:
                return real_visit.run_command(
                    command, list(args), client, self.bearer(), self.state_path, out
                )

        code = await asyncio.to_thread(call)
        return code, out.getvalue()


@asynccontextmanager
async def _served(tmp_path: Path, api: ApiSetup) -> AsyncIterator[Served]:
    api.idp.add_user("p1", roles=(ROLE,))
    key = await api.api_keys.issue(PatientId("p1"), "visit")
    state_path = tmp_path / "visit.json"
    save_state(state_path, State(key.client_id, key.secret))
    app = api.authenticating_app(
        FakeInterpreter(next_no()),
        FakeCounselor(["안녕", "하세요"], ["다음 ", "질문"], ["다시 ", "여쭐게요"]),
    )
    async with serving(app) as (_server, port):
        yield Served(api, port, state_path, lambda: api.idp.key_token(key.client_id))


@pytest.mark.asyncio
async def test_start_turn_and_form_against_the_app(tmp_path: Path, api: ApiSetup) -> None:
    async with _served(tmp_path, api) as served:
        started = await served.run("start")
        answered = await served.run("turn", "아니요, 없어요")
        form = await served.run("form")

    code, shown = started
    assert code == 0, shown
    lines = shown.splitlines()
    assert lines[0] == "reply: 안녕하세요"
    assert lines[1].startswith("first_text_s (client-side, upper bound): ")
    assert lines[3].startswith("item: Q1.D01 ")
    assert lines[-2:] == ["ended: no", f"session: {load_state(served.state_path).session_id}"]

    code, shown = answered
    assert code == 0, shown
    assert shown.splitlines()[0] == "reply: 다음 질문"
    assert "item: Q1.D01" not in shown

    code, shown = form
    assert code == 0, shown
    assert "status: active" in shown
    assert "Q1.D01" in shown

    state = load_state(served.state_path)
    assert state.session_id is not None
    assert state.last_seq == 2
    assert stat.S_IMODE(served.state_path.stat().st_mode) == 0o600
    for _code, text in (started, answered, form):
        assert SECRET not in text and state.client_secret not in text


@pytest.mark.asyncio
async def test_a_turn_out_of_date_prints_its_problem_type(tmp_path: Path, api: ApiSetup) -> None:
    async with _served(tmp_path, api) as served:
        code, _ = await served.run("start")
        assert code == 0
        stale = load_state(served.state_path)
        save_state(served.state_path, State(**{**vars(stale), "last_seq": 0}))
        code, shown = await served.run("turn", "아니요")

    assert code != 0
    assert "failure: /problems/turn-out-of-date (409)" in shown
    assert "reply:" not in shown
    # The tool catches up, so the next turn is about the conversation as it is now.
    assert load_state(served.state_path).last_seq == 1


@pytest.mark.asyncio
async def test_a_turn_before_start_is_a_failure(tmp_path: Path, api: ApiSetup) -> None:
    async with _served(tmp_path, api) as served:
        code, shown = await served.run("turn", "네")
    assert code != 0
    assert shown.startswith("failure: ")


def test_a_connection_error_is_a_failure(tmp_path: Path) -> None:
    path = tmp_path / "visit.json"
    save_state(path, State("key-1", SECRET, "00000000-0000-0000-0000-000000000000", 0))
    out = io.StringIO()
    with httpx.Client(base_url="http://127.0.0.1:1", timeout=2.0) as client:
        code = real_visit.run_command("turn", ["네"], client, "token", path, out)
    assert code != 0
    assert out.getvalue().startswith("failure: connection error")


def test_the_state_file_holds_json(tmp_path: Path) -> None:
    path = tmp_path / "visit.json"
    save_state(path, State("key-1", SECRET))
    assert json.loads(path.read_text()) == {
        "client_id": "key-1",
        "client_secret": SECRET,
        "session_id": None,
        "last_seq": 0,
    }


def test_an_unreadable_stream_is_a_failure(tmp_path: Path) -> None:
    path = tmp_path / "visit.json"
    save_state(path, State("key-1", SECRET, "s-1", 0))

    def answer(request: httpx.Request) -> httpx.Response:
        body = b"event: token\ndata: {not json\n\n"
        return httpx.Response(200, content=body, headers={"content-type": "text/event-stream"})

    out = io.StringIO()
    with httpx.Client(transport=httpx.MockTransport(answer), base_url="http://test") as client:
        code = real_visit.run_command("turn", ["네"], client, "token", path, out)
    assert code != 0
    assert out.getvalue().startswith("failure: unreadable answer")


# --- The patient's password for setup ---


def test_setup_takes_the_password_from_the_environment() -> None:
    def ask(_prompt: str) -> str:
        raise AssertionError("no prompt when the variable is set")

    environ = {real_visit.PASSWORD_ENV: "from the environment"}
    assert real_visit.visit_password(environ, ask) == "from the environment"


def test_setup_asks_without_echo_when_the_variable_is_unset() -> None:
    prompts: list[str] = []

    def ask(prompt: str) -> str:
        prompts.append(prompt)
        return "typed"

    assert real_visit.visit_password({}, ask) == "typed"
    assert len(prompts) == 1
    assert real_visit.visit_password({real_visit.PASSWORD_ENV: ""}, ask) == "typed"


def test_an_empty_password_is_a_failure() -> None:
    with pytest.raises(real_visit.Failure):
        real_visit.visit_password({}, lambda _prompt: "")


def test_setup_takes_no_password_argument(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as refused:
        real_visit.main(["--state", "s.json", "setup", "--username", "u", "--password", "p"])
    assert refused.value.code == 2
    assert "--password" in capsys.readouterr().err


def test_the_doc_says_first_text_is_measured_at_the_client() -> None:
    doc = real_visit.__doc__ or ""
    assert "client-side" in doc and "upper bound" in doc


def test_without_a_terminal_setup_refuses_to_prompt(monkeypatch: pytest.MonkeyPatch) -> None:
    """getpass would fall back to an echoing read; the variable is the way then."""
    monkeypatch.setattr("sys.stdin", io.StringIO("piped password\n"))
    with pytest.raises(real_visit.Failure, match=real_visit.PASSWORD_ENV):
        real_visit.ask_without_echo("password: ")


# --- Review fixes (final review of the GPU run) ---


def test_the_usage_example_keeps_the_password_out_of_the_shell_history() -> None:
    doc = real_visit.__doc__ or ""
    assert f"{real_visit.PASSWORD_ENV}=" not in doc
    assert f"read -rs {real_visit.PASSWORD_ENV}; export {real_visit.PASSWORD_ENV}" in doc


def test_a_stream_cut_after_text_says_done_never_came() -> None:
    events = [Event("token", {"text": "안"}, 1.5)]
    result = summarize(events, sent_at=1.0, ended_at=2.0)
    assert result.failure == "stream ended without done"
    assert result.first_text_s == pytest.approx(0.5)


@pytest.mark.parametrize("status", ["aborted", "closed"])
def test_only_the_ended_status_says_ended(status: str) -> None:
    result = TurnResult(reply="네", status=status, first_text_s=1.0, total_s=2.0, failure=None)
    shown = render_turn(result, None).splitlines()
    assert "ended: yes" not in shown
    assert shown[-2:] == [f"status: {status}", f"ended: no (status {status})"]


@pytest.mark.parametrize(
    "body",
    [b"{}", b'{"token_type": "Bearer"}', b"[]", b"not json"],
    ids=["empty", "no-access-token", "not-an-object", "not-json"],
)
def test_a_token_response_without_a_token_is_a_failure(body: bytes) -> None:
    def answer(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=body, headers={"content-type": "application/json"})

    client = httpx.Client(transport=httpx.MockTransport(answer))
    with pytest.raises(real_visit.Failure, match="token response"):
        real_visit.key_token(client, State("key-1", SECRET), NAMES.realm_url)


def _mock_run(
    tmp_path: Path, answer: Callable[[httpx.Request], httpx.Response], command: str = "turn"
) -> tuple[int, str, Path]:
    path = tmp_path / "visit.json"
    save_state(path, State("key-1", SECRET, "s-1", 0))
    out = io.StringIO()
    args = ["네"] if command == "turn" else []
    with httpx.Client(transport=httpx.MockTransport(answer), base_url="http://test") as client:
        code = real_visit.run_command(command, args, client, "token", path, out)
    return code, out.getvalue(), path


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        (b'{"title": "x", "status": 400}', "failure: HTTP 400 problem without a type"),
        (b"[]", "failure: HTTP 400 with an unreadable problem body"),
        (b"{not json", "failure: HTTP 400 with an unreadable problem body"),
    ],
    ids=["no-type", "not-an-object", "not-json"],
)
def test_a_problem_without_its_keys_is_a_failure(
    tmp_path: Path, body: bytes, expected: str
) -> None:
    def answer(request: httpx.Request) -> httpx.Response:
        headers = {"content-type": "application/problem+json"}
        return httpx.Response(400, content=body, headers=headers)

    code, shown, _ = _mock_run(tmp_path, answer)
    assert code == 1
    assert shown.splitlines() == [expected]


def test_a_page_without_its_keys_is_a_failure(tmp_path: Path) -> None:
    def answer(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"items": []})

    code, shown, _ = _mock_run(tmp_path, answer, command="form")
    assert code == 1
    assert shown.startswith("failure: unreadable answer (KeyError)")


def test_a_failed_read_after_the_turn_still_prints_the_reply(tmp_path: Path) -> None:
    stream = 'event: token\ndata: {"text": "안녕"}\n\nevent: done\n'
    stream += 'data: {"reply": "안녕", "status": "active"}\n\n'

    def answer(request: httpx.Request) -> httpx.Response:
        if request.method == "POST":
            sse = {"content-type": "text/event-stream"}
            return httpx.Response(200, content=stream.encode(), headers=sse)
        return httpx.Response(502, content=b"bad gateway")

    code, shown, path = _mock_run(tmp_path, answer)
    assert code == 1
    lines = shown.splitlines()
    assert lines[0] == "reply: 안녕"
    assert lines[1].startswith("first_text_s (client-side, upper bound): ")
    assert lines[-1] == "failure: read after the turn: HTTP 502 without a problem body"
    # The seq is unknown, so the state keeps the old one; the next turn catches up (409).
    assert load_state(path).last_seq == 0


# --- The install's names ---


def _env(tmp_path: Path, text: str) -> Path:
    path = tmp_path / ".env"
    path.write_text(text, encoding="utf-8")
    return path


def test_the_names_come_from_the_env_file_as_new_env_writes_it(tmp_path: Path) -> None:
    path = _env(
        tmp_path,
        '# Written by deploy/new-env.sh\nOPENIT_DOMAIN="openit.localhost"\n'
        'OPENIT_AUTH_DOMAIN="auth.openit.localhost"\n'
        'OPENIT_KEYCLOAK_CONFIG_SECRET="a\\\\b\\"c\\$d"\n',
    )
    values = real_visit.env_values(path)
    assert real_visit.install_names(values, None, None) == NAMES
    assert values["OPENIT_KEYCLOAK_CONFIG_SECRET"] == 'a\\b"c$d'


def test_the_overrides_win_over_the_env_file() -> None:
    values = {"OPENIT_DOMAIN": "a.example", "OPENIT_AUTH_DOMAIN": "auth.a.example"}
    names = real_visit.install_names(values, "b.example", None)
    assert names == real_visit.Names("b.example", "auth.a.example")
    assert real_visit.install_names({}, "b.example", "auth.b.example").app == "https://b.example"


@pytest.mark.parametrize("missing", ["OPENIT_DOMAIN", "OPENIT_AUTH_DOMAIN"])
def test_a_missing_name_is_refused_naming_it(
    tmp_path: Path, missing: str, capsys: pytest.CaptureFixture[str]
) -> None:
    lines = {"OPENIT_DOMAIN": "x.example", "OPENIT_AUTH_DOMAIN": "auth.x.example"}
    del lines[missing]
    path = _env(tmp_path, "".join(f"{k}={v}\n" for k, v in lines.items()))
    out = io.StringIO()
    code = real_visit.main(["--state", str(tmp_path / "s"), "--env-file", str(path), "form"], out)
    assert code == 1
    assert out.getvalue().startswith(f"failure: {missing} is not set")


def test_requests_go_to_the_configured_names(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[httpx.URL] = []

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(request.url)
        return httpx.Response(500)

    monkeypatch.setattr(real_visit, "_ToLoopback", lambda *_a, **_k: httpx.MockTransport(answer))
    path = _env(
        tmp_path,
        "OPENIT_DOMAIN=openit.localhost\nOPENIT_AUTH_DOMAIN=auth.openit.localhost\n"
        "OPENIT_KEYCLOAK_CONFIG_SECRET=s\n",
    )
    state = tmp_path / "visit.json"
    save_state(state, State("key-1", SECRET))
    out = io.StringIO()
    real_visit.main(["--state", str(state), "--env-file", str(path), "form"], out)
    assert [(u.host, u.path) for u in seen] == [
        ("auth.openit.localhost", "/realms/openit/protocol/openid-connect/token")
    ]
    seen.clear()
    monkeypatch.setenv(real_visit.PASSWORD_ENV, "pw")
    real_visit.main(
        [
            "--state",
            str(tmp_path / "new.json"),
            "--env-file",
            str(path),
            "setup",
            "--username",
            "u",
        ],
        out,
    )
    assert [(u.host, u.port) for u in seen] == [("auth.openit.localhost", 8443)]
    seen.clear()
    with (
        httpx.Client(transport=httpx.MockTransport(answer)) as client,
        pytest.raises(AssertionError),
    ):
        web_login(client, "u", "pw", NAMES.app)
    assert [u.host for u in seen] == ["openit.localhost"]


@pytest.mark.asyncio
async def test_revisit_asks_a_finished_item_again_against_the_app(
    tmp_path: Path, api: ApiSetup
) -> None:
    async with _served(tmp_path, api) as served:
        await served.run("start")
        await served.run("turn", "아니요, 없어요")
        code, shown = await served.run("revisit", "Q1.D01")

    assert code == 0, shown
    lines = shown.splitlines()
    assert lines[0] == "reply: 다시 여쭐게요"
    assert lines[1].startswith("first_text_s (client-side, upper bound): ")
    assert lines[2].startswith("total_s: ")
    assert lines[3].startswith("item: Q1.D01 ")
    assert lines[-2:] == ["status: active", "ended: no"]
    assert load_state(served.state_path).last_seq == 3


@pytest.mark.asyncio
async def test_revisit_of_the_current_item_prints_its_problem_type(
    tmp_path: Path, api: ApiSetup
) -> None:
    async with _served(tmp_path, api) as served:
        await served.run("start")
        code, shown = await served.run("revisit", "Q1.D01")

    assert code != 0
    assert "failure: /problems/item-not-revisitable (409)" in shown
    assert "reply:" not in shown


def test_revisit_posts_the_item_and_the_last_seq(tmp_path: Path) -> None:
    seen: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(
            409,
            headers={"content-type": "application/problem+json"},
            json={"type": "/problems/turn-out-of-date", "status": 409},
        )

    path = tmp_path / "visit.json"
    save_state(path, State("key-1", SECRET, "s-1", 7))
    out = io.StringIO()
    with httpx.Client(transport=httpx.MockTransport(answer), base_url="http://test") as client:
        code = real_visit.run_command("revisit", ["Q4"], client, "token", path, out)

    assert code == 1
    post = next(r for r in seen if r.method == "POST")
    assert post.url.path == "/api/v1/sessions/s-1/revisit"
    assert json.loads(post.content) == {"item_id": "Q4", "after_seq": 7}
    assert "failure: /problems/turn-out-of-date (409)" in out.getvalue()
