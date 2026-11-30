"""Run one visit turn by turn over the app's `/api/v1`, as a patient with an API key.

For the real-model run on the GPU server (docs/superpowers/specs/
2026-11-30-gpu-real-model-e2e-design.md): whoever plays the patient sends one utterance
per command and reads the counselor's reply, how long its first text took, the item now
asked and whether the questionnaire ended.

    read -rs OPENIT_VISIT_PASSWORD; export OPENIT_VISIT_PASSWORD
    uv run python -m tools.real_visit --state S --ca-file tls.crt \\
        setup --username U
    unset OPENIT_VISIT_PASSWORD
    uv run python -m tools.real_visit --state S --ca-file tls.crt start
    uv run python -m tools.real_visit --state S --ca-file tls.crt turn "TEXT"
    uv run python -m tools.real_visit --state S --ca-file tls.crt revisit ITEM
    uv run python -m tools.real_visit --state S --ca-file tls.crt form

Run it from the checkout. The install's names come from its `.env` (`--env-file`, default
`.env` here): OPENIT_DOMAIN and OPENIT_AUTH_DOMAIN, which `--domain` and `--auth-domain`
override. Requests name `https://<domain>` and `https://<auth domain>` and go to the proxy at
`--connect host:port` (its 443 listener; 8443 is `--admin-port` on the same host), with the
name kept for TLS and `Host`, through the loopback transport of the deploy tests. The
install's certificate is checked with `--ca-file`; `--insecure` turns checking off.

`setup` makes and approves a patient the way the deploy tests do (the Admin API on 8443 as
the master realm's `openit-config`, whose secret is OPENIT_KEYCLOAK_CONFIG_SECRET from the
environment or `--env-file`), logs in through the web flow and issues an API key. The
patient's password comes from OPENIT_VISIT_PASSWORD (set as above: `read -rs` neither
echoes it nor writes it into the shell history) or, when that is unset, a prompt that does
not echo (only on a terminal); either way it is in neither the process list nor the shell
history. Every other command takes a fresh token by client credentials, so a long visit
outlives tokens.

`first_text_s` is measured client-side: from just before this tool sends the turn request
to the arrival of the first event with counselor text. It includes the network, the proxy,
the wait for the session's turn slot and the server's work before A is called, so it is an
upper bound on the budget of requirements §6 (from the start of A's call on the server to
the first character). The output line says so: `first_text_s (client-side, upper bound)`.

The state file (`--state`, mode 600) holds the key's client id and secret, the session id
and the seq of the last message; nothing secret is printed. Every failure prints a line
`failure: ...` (a problem's type, an error event's kind, a stream without counselor text
or without `done`, a connection error, an answer without the keys it should have) and
exits 1. When the turn itself succeeded but a read after it fails, the reply is printed
before the failure.
"""

import argparse
import getpass
import json
import os
import re
import ssl
import sys
import tempfile
import time
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Any, Final, TextIO

import httpx
from tests.deploy.proxy_support import Operator, _ToLoopback, web_login
from tests.support.keycloak import REALM

CONFIG_SECRET_ENV: Final = "OPENIT_KEYCLOAK_CONFIG_SECRET"
PASSWORD_ENV: Final = "OPENIT_VISIT_PASSWORD"
FIRST_TEXT_LABEL: Final = "first_text_s (client-side, upper bound)"
DOMAIN_ENV: Final = "OPENIT_DOMAIN"
AUTH_DOMAIN_ENV: Final = "OPENIT_AUTH_DOMAIN"
KEY_LABEL: Final = "real-visit"
NO_TEXT: Final = "stream ended without counselor text"
NO_DONE: Final = "stream ended without done"
_TIMEOUT: Final = httpx.Timeout(30.0, read=300.0)


class Failure(Exception):
    """What a command prints after `failure: ` before it exits 1; `shown` is printed
    before that line (a reply that came before the failure)."""

    def __init__(self, message: str, shown: str = "") -> None:
        super().__init__(message)
        self.shown = shown


# What a command reports as `failure: ...` instead of a traceback.
_UNREADABLE: Final = (Failure, httpx.TransportError, ValueError, KeyError, TypeError)


@dataclass(frozen=True)
class Names:
    """The install's two domain names, and the URLs built from them."""

    domain: str
    auth_domain: str

    @property
    def app(self) -> str:
        return f"https://{self.domain}"

    @property
    def master(self) -> str:
        return f"https://{self.auth_domain}:8443"

    @property
    def realm_url(self) -> str:
        return f"https://{self.auth_domain}/realms/{REALM}"


@dataclass(frozen=True)
class Event:
    """One server-sent event; `at` is the monotonic time its last line arrived."""

    name: str
    data: Any
    at: float


@dataclass(frozen=True)
class TurnResult:
    reply: str | None
    status: str | None
    first_text_s: float | None
    total_s: float
    failure: str | None


@dataclass(frozen=True)
class State:
    client_id: str
    client_secret: str
    session_id: str | None = None
    last_seq: int = 0


# --- Pure parts ---


def read_events(lines: Iterable[tuple[float, str]]) -> list[Event]:
    """The events of an SSE stream given as (arrival time, line). Comment lines (keep-alive
    pings) are skipped; an event whose blank line never came still counts."""
    events: list[Event] = []
    name: str | None = None
    data: list[str] = []
    last = 0.0

    def flush() -> None:
        nonlocal name, data
        if name is not None or data:
            text = "\n".join(data)
            events.append(Event(name or "message", json.loads(text) if text else None, last))
        name, data = None, []

    for at, line in lines:
        last = at
        if line == "":
            flush()
            continue
        if line.startswith(":"):
            continue
        field, _, value = line.partition(":")
        value = value.removeprefix(" ")
        if field == "event":
            name = value
        elif field == "data":
            data.append(value)
    flush()
    return events


def _text_of(event: Event) -> str:
    """The counselor text an event carries: a token's piece, or the reply of `done`."""
    if not isinstance(event.data, dict):
        return ""
    if event.name == "token":
        return str(event.data.get("text") or "")
    if event.name == "done":
        return str(event.data.get("reply") or "")
    return ""


def first_text_seconds(events: Sequence[Event], sent_at: float) -> float | None:
    """Seconds from sending the turn to the first event with counselor text, or None."""
    for event in events:
        if _text_of(event):
            return event.at - sent_at
    return None


def summarize(events: Sequence[Event], sent_at: float, ended_at: float) -> TurnResult:
    """What one streamed turn came to. Only `done` with a reply succeeds."""
    first = first_text_seconds(events, sent_at)
    total = ended_at - sent_at
    final = next((e for e in reversed(events) if e.name in {"done", "error"}), None)
    if final is not None and final.name == "error":
        data = final.data if isinstance(final.data, dict) else {}
        retry = "retryable" if data.get("retryable") else "not retryable"
        failure = (
            f"error event: {data.get('kind')} ({retry}, "
            f"failure_streak {data.get('failure_streak')})"
        )
        return TurnResult(None, data.get("status"), first, total, failure)
    if final is None and first is not None:
        return TurnResult(None, None, first, total, NO_DONE)
    if final is None or not _text_of(final):
        return TurnResult(None, None, first, total, NO_TEXT)
    return TurnResult(_text_of(final), final.data.get("status"), first, total, None)


def _seconds(value: float | None) -> str:
    return "none" if value is None else f"{value:.3f}"


def _reply_lines(result: TurnResult) -> list[str]:
    lines = [f"failure: {result.failure}"] if result.failure else [f"reply: {result.reply}"]
    return [
        *lines,
        f"{FIRST_TEXT_LABEL}: {_seconds(result.first_text_s)}",
        f"total_s: {result.total_s:.3f}",
    ]


def _status_lines(status: str | None) -> list[str]:
    if status is None:
        return []
    if status == "ended":
        ended = "yes"
    elif status == "active":
        ended = "no"
    else:
        ended = f"no (status {status})"
    return [f"status: {status}", f"ended: {ended}"]


def render_turn(result: TurnResult, asked: tuple[str, str] | None) -> str:
    """The lines a turn prints; `asked` is the item now asked (id, question)."""
    item = "item: none" if asked is None else f"item: {asked[0]} {asked[1]}"
    return "\n".join([*_reply_lines(result), item, *_status_lines(result.status)])


def parse_connect(text: str) -> tuple[str, int]:
    host, colon, port = text.rpartition(":")
    if not colon or not host or not port.isdigit():
        raise ValueError(f"expected host:port, got {text!r}")
    return host, int(port)


# --- The state file ---


def save_state(path: Path, state: State) -> None:
    """Written whole to a mode-600 file beside `path`, then moved over it."""
    fd, temporary = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as file:
            json.dump(asdict(state), file)
        os.replace(temporary, path)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise


def load_state(path: Path) -> State:
    try:
        return State(**json.loads(path.read_text(encoding="utf-8")))
    except FileNotFoundError:
        raise Failure(f"no state file at {path}; run setup first") from None


# --- Talking to the app ---


def key_token(client: httpx.Client, state: State, realm_url: str) -> str:
    """A fresh access token of the API key, by client credentials."""
    response = client.post(
        f"{realm_url}/protocol/openid-connect/token",
        data={"grant_type": "client_credentials"},
        auth=(state.client_id, state.client_secret),
    )
    if response.status_code != 200:
        raise Failure(f"token refused (HTTP {response.status_code})")
    try:
        body = response.json()
    except ValueError:
        raise Failure("token response is not JSON") from None
    token = body.get("access_token") if isinstance(body, dict) else None
    if not isinstance(token, str) or not token:
        raise Failure("token response without an access_token")
    return token


def _problem(response: httpx.Response) -> Failure:
    status = response.status_code
    if not response.headers.get("content-type", "").startswith("application/problem+json"):
        return Failure(f"HTTP {status} without a problem body")
    try:
        body = response.json()
    except ValueError:
        body = None
    if not isinstance(body, dict):
        return Failure(f"HTTP {status} with an unreadable problem body")
    detail = f"\ndetail: {body['detail']}" if body.get("detail") else ""
    if not body.get("type"):
        return Failure(f"HTTP {status} problem without a type{detail}")
    return Failure(f"{body['type']} ({status}){detail}")


class _Api:
    """The app's /api/v1 sessions for one bearer token."""

    def __init__(self, client: httpx.Client, bearer: str) -> None:
        self._client = client
        self._headers = {"Authorization": f"Bearer {bearer}"}

    def call(self, method: str, path: str, **kwargs: Any) -> Any:
        response = self._client.request(
            method, f"/api/v1/sessions{path}", headers=self._headers, **kwargs
        )
        if not response.is_success:
            raise _problem(response)
        return response.json()

    def stream_turn(
        self, session_id: str, utterance: str | None, after_seq: int, revisit: str | None = None
    ) -> TurnResult:
        """One streamed turn; with `revisit` an item id, the revisit of that item instead."""
        if revisit is None:
            route, body = "turns", {"utterance": utterance, "after_seq": after_seq}
        else:
            route, body = "revisit", {"item_id": revisit, "after_seq": after_seq}
        headers = {**self._headers, "Accept": "text/event-stream"}
        sent_at = time.monotonic()
        with self._client.stream(
            "POST", f"/api/v1/sessions/{session_id}/{route}", json=body, headers=headers
        ) as response:
            if not response.is_success:
                response.read()
                raise _problem(response)
            events = read_events(_stamped(response.iter_lines()))
        return summarize(events, sent_at, time.monotonic())

    def last_seq(self, session_id: str) -> int:
        messages = self.call("GET", f"/{session_id}/messages")
        return max((int(m["seq"]) for m in messages), default=0)

    def page(self, session_id: str) -> Mapping[str, Any]:
        page: Mapping[str, Any] = self.call("GET", f"/{session_id}/questionnaire")
        return page


def _stamped(lines: Iterator[str]) -> Iterator[tuple[float, str]]:
    for line in lines:
        yield time.monotonic(), line


def _asked(page: Mapping[str, Any]) -> tuple[str, str] | None:
    current = page.get("current_item")
    if current is None:
        return None
    text = next((i["text"] for i in page["items"] if i["id"] == current), "")
    return current, text


def _why(broken: Exception) -> str:
    """The text of a failure line for an exception of `_UNREADABLE`."""
    if isinstance(broken, Failure):
        return str(broken)
    if isinstance(broken, httpx.TransportError):
        return f"connection error ({type(broken).__name__}): {broken}"
    # JSON that does not parse, or a body or event without the keys it should have.
    return f"unreadable answer ({type(broken).__name__})"


def _run_turn(
    api: _Api, state_path: Path, state: State, utterance: str | None, revisit: str | None = None
) -> str:
    assert state.session_id is not None
    try:
        result = api.stream_turn(state.session_id, utterance, state.last_seq, revisit)
    except Failure as refused:
        if "/problems/turn-out-of-date" in str(refused):
            # Catch up, so the next turn is about the conversation as it is now.
            caught_up = replace(state, last_seq=api.last_seq(state.session_id))
            save_state(state_path, caught_up)
            raise Failure(f"{refused}\nlast_seq: {caught_up.last_seq} (caught up)") from None
        raise
    try:
        save_state(state_path, replace(state, last_seq=api.last_seq(state.session_id)))
        asked = _asked(api.page(state.session_id))
    except _UNREADABLE as broken:
        # The turn is done on the server: show what came, then why the rest is missing.
        shown = "\n".join([*_reply_lines(result), *_status_lines(result.status)])
        raise Failure(f"read after the turn: {_why(broken)}", shown) from None
    shown = render_turn(result, asked)
    if result.failure:
        raise Failure(shown.removeprefix("failure: "))
    return shown


def _start(api: _Api, state_path: Path, _args: Sequence[str]) -> str:
    state = load_state(state_path)
    session = api.call("POST", "")
    state = replace(state, session_id=str(session["id"]), last_seq=0)
    save_state(state_path, state)
    return _run_turn(api, state_path, state, None) + f"\nsession: {state.session_id}"


def _turn(api: _Api, state_path: Path, args: Sequence[str]) -> str:
    state = load_state(state_path)
    if state.session_id is None:
        raise Failure("no session yet; run start first")
    [text] = args
    return _run_turn(api, state_path, state, text)


def _revisit(api: _Api, state_path: Path, args: Sequence[str]) -> str:
    state = load_state(state_path)
    if state.session_id is None:
        raise Failure("no session yet; run start first")
    [item_id] = args
    return _run_turn(api, state_path, state, None, item_id)


def _value_text(field: Mapping[str, Any]) -> str:
    if field.get("value") is None:
        reason = field.get("blank_reason_text") or field.get("blank_reason")
        return f"blank ({reason})"
    display = field.get("display")
    return f"{display} [{json.dumps(field['value'], ensure_ascii=False)}]"


def _form(api: _Api, state_path: Path, _args: Sequence[str]) -> str:
    state = load_state(state_path)
    if state.session_id is None:
        raise Failure("no session yet; run start first")
    page = api.page(state.session_id)
    lines = [f"status: {page['status']}", f"current_item: {page.get('current_item') or 'none'}"]
    answered = 0
    for item in page["items"]:
        filled = [
            f
            for f in item["fields"]
            if f.get("value") is not None or f.get("blank_reason") is not None
        ]
        if not filled:
            continue
        lines.append(f"{item['id']} {item['text']}")
        for field in filled:
            lines.append(f"  {field['key']} ({field['label']}): {_value_text(field)}")
        answered += len(filled)
    lines.append(f"answered_fields: {answered}")
    return "\n".join(lines)


_COMMANDS: Final = {"start": _start, "turn": _turn, "revisit": _revisit, "form": _form}


def run_command(
    command: str,
    args: Sequence[str],
    client: httpx.Client,
    bearer: str,
    state_path: Path,
    out: TextIO,
) -> int:
    """`start`, `turn`, `revisit` or `form` with a token already taken; prints, and returns the exit
    status. `client` sends relative paths to the app."""
    try:
        print(_COMMANDS[command](_Api(client, bearer), state_path, args), file=out)
    except _UNREADABLE as broken:
        if isinstance(broken, Failure) and broken.shown:
            print(broken.shown, file=out)
        print(f"failure: {_why(broken)}", file=out)
        return 1
    return 0


# --- The network of the install ---


@dataclass(frozen=True)
class _Network:
    host: str
    port: int
    admin_port: int
    context: ssl.SSLContext

    def client(self, base_url: str = "") -> httpx.Client:
        ports = {443: self.port, 8443: self.admin_port, 80: 80}
        return httpx.Client(
            base_url=base_url,
            transport=_ToLoopback(ports, self.context, self.host),
            follow_redirects=False,
            timeout=_TIMEOUT,
        )


def _context(ca_file: Path | None, insecure: bool) -> ssl.SSLContext:
    if insecure:
        context = ssl.create_default_context()
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE
        return context
    return ssl.create_default_context(cafile=None if ca_file is None else str(ca_file))


def env_values(path: Path) -> dict[str, str]:
    """The settings of a compose `.env` as deploy/new-env.sh writes it: `NAME=value`, a
    value in double quotes with `\\`, `"` and `$` escaped by a backslash (or in single
    quotes, or bare); comments and blank lines are skipped."""
    values: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        name, equals, value = line.strip().partition("=")
        if not equals or name.startswith("#"):
            continue
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] == '"':
            value = re.sub(r'\\([\\"$])', r"\1", value[1:-1])
        elif len(value) >= 2 and value[0] == value[-1] == "'":
            value = value[1:-1]
        values[name.strip()] = value
    return values


def _read_env(env_file: Path) -> dict[str, str]:
    try:
        return env_values(env_file)
    except OSError as unreadable:
        raise Failure(f"cannot read --env-file {env_file}: {unreadable.strerror}") from None


def install_names(values: Mapping[str, str], domain: str | None, auth_domain: str | None) -> Names:
    """The install's names: the overrides, else OPENIT_DOMAIN and OPENIT_AUTH_DOMAIN."""
    domain = domain or values.get(DOMAIN_ENV)
    auth_domain = auth_domain or values.get(AUTH_DOMAIN_ENV)
    for given, setting, option in (
        (domain, DOMAIN_ENV, "--domain"),
        (auth_domain, AUTH_DOMAIN_ENV, "--auth-domain"),
    ):
        if not given:
            raise Failure(f"{setting} is not set in the --env-file (or give {option})")
    assert domain and auth_domain
    return Names(domain, auth_domain)


def _config_secret(values: Mapping[str, str]) -> str:
    secret = values.get(CONFIG_SECRET_ENV) or os.environ.get(CONFIG_SECRET_ENV)
    if not secret:
        raise Failure(f"{CONFIG_SECRET_ENV} is not set (environment or --env-file)")
    return secret


def ask_without_echo(prompt: str) -> str:
    """A no-echo prompt on the terminal; without one, getpass would echo, so refuse."""
    if not sys.stdin.isatty():
        raise Failure(f"no terminal to ask for the password; set {PASSWORD_ENV}")
    try:
        return getpass.getpass(prompt)
    except EOFError:
        raise Failure("no password typed") from None


def visit_password(environ: Mapping[str, str], ask: Callable[[str], str]) -> str:
    """The patient's password: PASSWORD_ENV when set, else `ask` (a no-echo prompt)."""
    password = environ.get(PASSWORD_ENV) or ask(f"password for the patient ({PASSWORD_ENV}): ")
    if not password:
        raise Failure(f"no password ({PASSWORD_ENV} unset and nothing typed)")
    return password


def _setup(
    network: _Network,
    names: Names,
    values: Mapping[str, str],
    args: argparse.Namespace,
    out: TextIO,
) -> int:
    state_path: Path = args.state
    if state_path.exists():
        print(f"failure: {state_path} exists; give setup a new --state", file=out)
        return 1
    try:
        secret = _config_secret(values)
        password = visit_password(os.environ, ask_without_echo)
        with network.client() as admin:
            Operator(admin, secret, names.master).patient(args.username, password=password)
        with network.client() as browser:
            try:
                web_login(browser, args.username, password, names.app)
            except AssertionError:
                raise Failure("web login did not end in a session") from None
            session = browser.get(f"{names.app}/account/session")
            if session.status_code != 200:
                raise _problem(session)
            issued = browser.post(
                f"{names.app}/account/api-keys",
                json={"label": KEY_LABEL},
                headers={"X-CSRF-Token": session.json()["csrf_token"]},
            )
            if issued.status_code != 201:
                raise _problem(issued)
            key = issued.json()
        save_state(state_path, State(key["client_id"], key["secret"]))
    except Failure as failed:
        print(f"failure: {failed}", file=out)
        return 1
    except httpx.HTTPStatusError as refused:
        print(f"failure: Keycloak refused (HTTP {refused.response.status_code})", file=out)
        return 1
    except httpx.TransportError as broken:
        print(f"failure: connection error ({type(broken).__name__}): {broken}", file=out)
        return 1
    print(f"setup: patient {args.username} approved; API key {key['client_id']}", file=out)
    print(f"state: {state_path}", file=out)
    return 0


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m tools.real_visit",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--state", type=Path, required=True, help="the state file (mode 600)")
    parser.add_argument(
        "--connect",
        type=parse_connect,
        default="127.0.0.1:443",
        help="host:port of the proxy's 443 listener",
    )
    parser.add_argument("--admin-port", type=int, default=8443, help="its 8443 listener")
    parser.add_argument(
        "--env-file",
        type=Path,
        default=Path(".env"),
        help=f"the install's .env: {DOMAIN_ENV}, {AUTH_DOMAIN_ENV} and, for setup, "
        f"{CONFIG_SECRET_ENV} (default: .env here)",
    )
    parser.add_argument("--domain", help=f"the service's domain name (else {DOMAIN_ENV})")
    parser.add_argument("--auth-domain", help=f"the login server's name (else {AUTH_DOMAIN_ENV})")
    trust = parser.add_mutually_exclusive_group()
    trust.add_argument("--ca-file", type=Path, help="the install's certificate (tls.crt)")
    trust.add_argument("--insecure", action="store_true", help="do not check the certificate")
    commands = parser.add_subparsers(dest="command", required=True)
    setup = commands.add_parser("setup", help="make, approve and log in a patient; issue a key")
    setup.add_argument("--username", required=True)
    commands.add_parser("start", help="start a questionnaire and print the first reply")
    turn = commands.add_parser("turn", help="send one utterance and print the reply")
    turn.add_argument("text")
    revisit = commands.add_parser("revisit", help="answer a finished item again; print the reply")
    revisit.add_argument("item")
    commands.add_parser("form", help="print the answered fields")
    return parser


def main(argv: Sequence[str] | None = None, out: TextIO = sys.stdout) -> int:
    args = _parser().parse_args(argv)
    host, port = args.connect
    network = _Network(host, port, args.admin_port, _context(args.ca_file, args.insecure))
    try:
        named = args.domain and args.auth_domain
        values = {} if named and not args.env_file.exists() else _read_env(args.env_file)
        names = install_names(values, args.domain, args.auth_domain)
    except Failure as failed:
        print(f"failure: {failed}", file=out)
        return 1
    if args.command == "setup":
        return _setup(network, names, values, args, out)
    rest = {"turn": [getattr(args, "text", "")], "revisit": [getattr(args, "item", "")]}.get(
        args.command, []
    )
    with network.client(names.app) as client:
        try:
            bearer = key_token(client, load_state(args.state), names.realm_url)
        except Failure as failed:
            print(f"failure: {failed}", file=out)
            return 1
        except httpx.TransportError as broken:
            print(f"failure: connection error ({type(broken).__name__}): {broken}", file=out)
            return 1
        return run_command(args.command, rest, client, bearer, args.state, out)


if __name__ == "__main__":
    sys.exit(main())
