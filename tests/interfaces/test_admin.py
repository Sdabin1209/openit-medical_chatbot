"""`openit-admin` against a real database: the operator's list, show, delete, purge, upgrade."""

import asyncio
import json
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest
from sqlalchemy.ext.asyncio import create_async_engine

from openit.adapters.clock import SystemClock
from openit.adapters.db.migrate import is_at_head, upgrade_to_head
from openit.adapters.db.unit_of_work import sql_uow_factory
from openit.application.api_keys import ApiKeyService
from openit.domain.ports import IdentityProviderError
from openit.domain.types import PatientId, StoredModelError
from openit.interfaces.admin import main
from tests.support.fake_identity import FakeIdentityProvider
from tests.support.uow_contract import _error, _one_session

pytestmark = pytest.mark.integration


async def _run(argv: list[str]) -> int:
    # main starts its own event loop, so it runs where there is none.
    return await asyncio.to_thread(main, argv)


async def _seed(url: str, *records: Callable[[UUID], StoredModelError]) -> list[int]:
    """Migrate, add one session, and store one record per builder; return their ids."""
    await upgrade_to_head(url)
    engine = create_async_engine(url)
    try:
        factory = sql_uow_factory(engine)
        session = await _one_session(factory)
        ids: list[int] = []
        for build in records:
            async with factory() as uow:
                await uow.model_errors.add(build(session.id))
                await uow.commit()
        async with factory() as uow:
            ids = [r.id for r in await uow.model_errors.list() if r.id is not None]
        return ids
    finally:
        await engine.dispose()


def _at(created_at: datetime, detail: str = "d") -> Callable[[UUID], StoredModelError]:
    return lambda sid: _error(sid, created_at, detail)


@pytest.fixture(autouse=True)
def _env(monkeypatch: pytest.MonkeyPatch, postgres_url: str) -> None:
    monkeypatch.setenv("OPENIT_DATABASE_URL", postgres_url)


@pytest.mark.asyncio
async def test_db_upgrade_then_is_at_head(
    postgres_url: str, capsys: pytest.CaptureFixture[str]
) -> None:
    assert not await is_at_head(postgres_url)
    assert await _run(["db", "upgrade"]) == 0
    assert await is_at_head(postgres_url)


@pytest.mark.asyncio
async def test_errors_list_show_delete(
    postgres_url: str, capsys: pytest.CaptureFixture[str]
) -> None:
    created = datetime(2026, 11, 1, 15, 30, 5, tzinfo=UTC)  # 2026-11-02 00:30:05 in Seoul
    (record_id,) = await _seed(postgres_url, _at(created, "boom"))

    assert await _run(["errors", "list"]) == 0
    line = capsys.readouterr().out.strip()
    assert len(line.splitlines()) == 1
    assert "2026-11-02 00:30:05+09:00" in line
    assert "format_violation" in line
    assert line.split()[0] == str(record_id)

    assert await _run(["errors", "show", str(record_id)]) == 0
    shown = json.loads(capsys.readouterr().out)
    assert shown["id"] == record_id
    assert shown["detail"] == "boom"
    assert shown["created_at"] == "2026-11-02T00:30:05+09:00"
    assert {"session_id", "turn_seq", "kind", "raw_output", "model_input", "session_state"} <= set(
        shown
    )

    assert await _run(["errors", "delete", str(record_id)]) == 0
    capsys.readouterr()
    assert await _run(["errors", "list"]) == 0
    assert capsys.readouterr().out.strip() == ""


@pytest.mark.asyncio
async def test_errors_delete_for_session_and_list_filter(
    postgres_url: str, capsys: pytest.CaptureFixture[str]
) -> None:
    now = datetime.now(UTC)
    await _seed(postgres_url, _at(now), _at(now))
    engine = create_async_engine(postgres_url)
    try:
        async with sql_uow_factory(engine)() as uow:
            session_id = (await uow.model_errors.list())[0].session_id
    finally:
        await engine.dispose()

    assert await _run(["errors", "list", "--session", str(session_id)]) == 0
    assert len(capsys.readouterr().out.strip().splitlines()) == 2
    assert await _run(["errors", "delete", "--session", str(session_id)]) == 0
    capsys.readouterr()
    assert await _run(["errors", "list"]) == 0
    assert capsys.readouterr().out.strip() == ""


@pytest.mark.asyncio
async def test_errors_since_is_kst_date(
    postgres_url: str, capsys: pytest.CaptureFixture[str]
) -> None:
    before = datetime(2026, 11, 1, 14, 59, 59, tzinfo=UTC)  # 23:59:59 on 11-01 in Seoul
    start = datetime(2026, 11, 1, 15, 0, 0, tzinfo=UTC)  # 00:00:00 on 11-02 in Seoul
    ids = await _seed(postgres_url, _at(before), _at(start))

    assert await _run(["errors", "list", "--since", "2026-11-02"]) == 0
    lines = capsys.readouterr().out.strip().splitlines()
    assert [line.split()[0] for line in lines] == [str(ids[1])]


@pytest.mark.asyncio
async def test_errors_purge_uses_retention(
    postgres_url: str, capsys: pytest.CaptureFixture[str]
) -> None:
    now = datetime.now(UTC)
    ids = await _seed(postgres_url, _at(now - timedelta(days=181)), _at(now - timedelta(days=179)))

    assert await _run(["errors", "purge"]) == 0
    assert "1" in capsys.readouterr().out
    assert await _run(["errors", "list"]) == 0
    lines = capsys.readouterr().out.strip().splitlines()
    assert [line.split()[0] for line in lines] == [str(ids[1])]


@pytest.mark.asyncio
async def test_errors_purge_reads_the_configured_retention(
    postgres_url: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("OPENIT_MODEL_ERROR_RETENTION_DAYS", "400")
    now = datetime.now(UTC)
    ids = await _seed(postgres_url, _at(now - timedelta(days=401)), _at(now - timedelta(days=200)))

    assert await _run(["errors", "purge"]) == 0
    assert "purged 1 record(s)" in capsys.readouterr().out
    assert await _run(["errors", "list"]) == 0
    lines = capsys.readouterr().out.strip().splitlines()
    assert [line.split()[0] for line in lines] == [str(ids[1])]


@pytest.mark.asyncio
async def test_missing_id_exit_code_1(
    postgres_url: str, capsys: pytest.CaptureFixture[str]
) -> None:
    await upgrade_to_head(postgres_url)
    assert await _run(["errors", "show", "999"]) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "999" in captured.err
    assert await _run(["errors", "delete", "999"]) == 1
    assert "999" in capsys.readouterr().err


@pytest.mark.asyncio
async def test_argument_errors_exit_code_2(capsys: pytest.CaptureFixture[str]) -> None:
    assert await _run(["errors", "show", "not-a-number"]) == 2
    assert await _run(["errors", "list", "--since", "11/02"]) == 2
    assert await _run(["errors", "delete"]) == 2
    assert await _run(["errors", "delete", "1", "--session", str(UUID(int=1))]) == 2
    assert await _run([]) == 2


@pytest.mark.asyncio
async def test_needs_only_database_url(
    postgres_url: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    # The autouse fixture set the URL; nothing of AppSettings is set, and the run works.
    for name in ("OPENIT_QUESTIONNAIRE_DIR", "OPENIT_PROMPTS_DIR", "OPENIT_VLLM_A_URL"):
        monkeypatch.delenv(name, raising=False)
    await upgrade_to_head(postgres_url)
    assert await _run(["errors", "list"]) == 0


# openit-admin keys revoke

_KEYCLOAK_ENV = {
    "OPENIT_KEYCLOAK_INTERNAL_URL": "http://keycloak.invalid",
    "OPENIT_WEB_CLIENT_SECRET": "web-secret-value",
    "OPENIT_BACKEND_CLIENT_SECRET": "backend-secret-value",
}


class _ClosableFake(FakeIdentityProvider):
    closed = False

    async def close(self) -> None:
        self.closed = True


async def _seed_keys(url: str, idp: FakeIdentityProvider, owner: str, count: int) -> list[str]:
    await upgrade_to_head(url)
    engine = create_async_engine(url)
    try:
        service = ApiKeyService(sql_uow_factory(engine), idp, SystemClock(), limit=count)
        return [(await service.issue(PatientId(owner), f"k{i}")).client_id for i in range(count)]
    finally:
        await engine.dispose()


@pytest.fixture
def _keycloak_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for name, value in _KEYCLOAK_ENV.items():
        monkeypatch.setenv(name, value)


def _use(monkeypatch: pytest.MonkeyPatch, idp: FakeIdentityProvider) -> None:
    monkeypatch.setattr("openit.interfaces.admin._identity_provider", lambda _settings: idp)


@pytest.mark.asyncio
@pytest.mark.usefixtures("_keycloak_env")
async def test_keys_revoke_prints_each_key_and_exits_0(
    postgres_url: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    idp = _ClosableFake()
    ids = await _seed_keys(postgres_url, idp, "owner-1", 2)
    _use(monkeypatch, idp)
    assert await _run(["keys", "revoke", "--owner", "owner-1"]) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[:-1] == [f"revoked {client_id}" for client_id in ids]
    assert out[-1] == "revoked 2 key(s)"
    assert await idp.list_key_clients() == []
    assert idp.closed


@pytest.mark.asyncio
@pytest.mark.usefixtures("_keycloak_env")
async def test_keys_revoke_without_keys_exits_1(
    postgres_url: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    idp = _ClosableFake()
    await upgrade_to_head(postgres_url)
    _use(monkeypatch, idp)
    assert await _run(["keys", "revoke", "--owner", "nobody"]) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "no API keys for owner ID nobody" in captured.err
    assert idp.closed


@pytest.mark.asyncio
@pytest.mark.usefixtures("_keycloak_env")
async def test_keys_revoke_identity_failure_exits_3(
    postgres_url: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    idp = _ClosableFake()
    await _seed_keys(postgres_url, idp, "owner-1", 2)
    idp.unreachable = True
    _use(monkeypatch, idp)
    assert await _run(["keys", "revoke", "--owner", "owner-1"]) == 3
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err.strip() == "identity server failed; 2 key(s) remain"
    assert "Traceback" not in captured.err
    assert idp.closed


@pytest.mark.asyncio
async def test_keys_revoke_missing_settings_exit_2_names_only(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("OPENIT_WEB_CLIENT_SECRET", "web-secret-value")
    for name in ("OPENIT_KEYCLOAK_INTERNAL_URL", "OPENIT_BACKEND_CLIENT_SECRET"):
        monkeypatch.delenv(name, raising=False)
    assert await _run(["keys", "revoke", "--owner", "x"]) == 2
    err = capsys.readouterr().err
    assert "OPENIT_KEYCLOAK_INTERNAL_URL: missing" in err
    assert "OPENIT_BACKEND_CLIENT_SECRET: missing" in err
    assert "web-secret-value" not in err
    assert "postgres" not in err


@pytest.mark.asyncio
async def test_errors_list_does_not_need_keycloak_settings(
    postgres_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in _KEYCLOAK_ENV:
        monkeypatch.delenv(name, raising=False)
    await upgrade_to_head(postgres_url)
    assert await _run(["errors", "list"]) == 0


@pytest.mark.asyncio
@pytest.mark.usefixtures("_keycloak_env")
@pytest.mark.parametrize("owner", ["", "   "])
async def test_keys_revoke_blank_owner_exits_2(owner: str) -> None:
    assert await _run(["keys", "revoke", "--owner", owner]) == 2


@pytest.mark.asyncio
@pytest.mark.usefixtures("_keycloak_env")
async def test_keys_revoke_strips_the_owner_and_names_it_when_none(
    postgres_url: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    idp = _ClosableFake()
    await upgrade_to_head(postgres_url)
    _use(monkeypatch, idp)
    assert await _run(["keys", "revoke", "--owner", " nobody "]) == 1
    assert capsys.readouterr().err.strip() == "no API keys for owner ID nobody"


@pytest.mark.asyncio
@pytest.mark.usefixtures("_keycloak_env")
async def test_keys_revoke_partial_failure_exits_3(
    postgres_url: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    class SecondFails(_ClosableFake):
        calls = 0

        async def delete_client(self, client_uuid: str) -> None:
            self.calls += 1
            if self.calls == 2:
                raise IdentityProviderError("down")
            await super().delete_client(client_uuid)

    idp = SecondFails()
    ids = set(await _seed_keys(postgres_url, idp, "owner-1", 2))
    idp.calls = 0
    _use(monkeypatch, idp)
    assert await _run(["keys", "revoke", "--owner", "owner-1"]) == 3
    captured = capsys.readouterr()
    (line,) = captured.out.splitlines()
    assert line.removeprefix("revoked ") in ids
    assert captured.err.strip() == "identity server failed; 1 key(s) remain"
    assert idp.closed


@pytest.mark.asyncio
@pytest.mark.usefixtures("_keycloak_env")
async def test_keys_revoke_unexpected_error_exits_3_without_detail(
    postgres_url: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    idp = _ClosableFake()
    await upgrade_to_head(postgres_url)
    _use(monkeypatch, idp)

    async def boom(self: ApiKeyService, owner: PatientId) -> None:
        raise RuntimeError("secret-detail")

    monkeypatch.setattr(ApiKeyService, "revoke_all", boom)
    assert await _run(["keys", "revoke", "--owner", "x"]) == 3
    err = capsys.readouterr().err
    assert err.strip() == "key revocation failed: RuntimeError"
    assert idp.closed


@pytest.fixture
def _no_settle(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("openit.interfaces.admin.SWEEP_SETTLE_SECONDS", 0)


@pytest.mark.asyncio
@pytest.mark.usefixtures("_keycloak_env")
async def test_keys_sweep_lists_rowless_clients_and_deletes_nothing(
    postgres_url: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    idp = _ClosableFake()
    [kept] = await _seed_keys(postgres_url, idp, "owner-1", 1)
    stray = await idp.create_key_client("owner-1", "no row")
    _use(monkeypatch, idp)
    assert await _run(["keys", "sweep"]) == 0
    out = capsys.readouterr().out.splitlines()
    assert out == [
        f"no row: {stray.client_id}",
        "database knows 1 of 2 key client(s); 1 without a row",
    ]
    assert len(await idp.list_key_clients()) == 2
    assert kept not in "".join(out)
    assert idp.closed


@pytest.mark.asyncio
@pytest.mark.usefixtures("_keycloak_env", "_no_settle")
async def test_keys_sweep_delete_removes_them(
    postgres_url: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    idp = _ClosableFake()
    [kept] = await _seed_keys(postgres_url, idp, "owner-1", 1)
    stray = await idp.create_key_client("owner-1", "no row")
    _use(monkeypatch, idp)
    assert await _run(["keys", "sweep", "--delete"]) == 0
    out = capsys.readouterr().out.splitlines()
    assert out == [
        "database knows 1 of 2 key client(s)",
        f"deleted {stray.client_id}",
        "deleted 1 key client(s)",
    ]
    assert [client_id for client_id, _ in await idp.list_key_clients()] == [kept]


@pytest.mark.asyncio
@pytest.mark.usefixtures("_keycloak_env", "_no_settle")
async def test_keys_sweep_delete_refuses_when_the_database_knows_none(
    postgres_url: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    idp = _ClosableFake()
    await upgrade_to_head(postgres_url)
    await idp.create_key_client("owner-1", "one")
    _use(monkeypatch, idp)
    assert await _run(["keys", "sweep", "--delete"]) == 4
    captured = capsys.readouterr()
    assert "knows none of the 1 key client(s)" in captured.err
    assert len(await idp.list_key_clients()) == 1


@pytest.mark.asyncio
@pytest.mark.usefixtures("_keycloak_env")
async def test_keys_sweep_with_nothing_to_do_exits_0(
    postgres_url: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    idp = _ClosableFake()
    await _seed_keys(postgres_url, idp, "owner-1", 1)
    _use(monkeypatch, idp)
    assert await _run(["keys", "sweep"]) == 0
    assert capsys.readouterr().out.splitlines() == [
        "database knows 1 of 1 key client(s); 0 without a row"
    ]


@pytest.mark.asyncio
@pytest.mark.usefixtures("_keycloak_env", "_no_settle")
@pytest.mark.parametrize("extra", [[], ["--delete"]])
async def test_keys_sweep_identity_failure_exits_3(
    postgres_url: str,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    extra: list[str],
) -> None:
    idp = _ClosableFake()
    await _seed_keys(postgres_url, idp, "owner-1", 1)
    idp.unreachable = True
    _use(monkeypatch, idp)
    assert await _run(["keys", "sweep", *extra]) == 3
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "identity server failed" in captured.err
    assert "Traceback" not in captured.err


@pytest.mark.asyncio
@pytest.mark.usefixtures("_keycloak_env", "_no_settle")
async def test_keys_sweep_delete_partial_failure_exits_3(
    postgres_url: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    idp = _ClosableFake()
    await _seed_keys(postgres_url, idp, "owner-1", 1)
    await idp.create_key_client("owner-1", "no row")

    async def down(client_uuid: str) -> None:
        raise IdentityProviderError("down")

    idp.delete_client = down  # type: ignore[method-assign]
    _use(monkeypatch, idp)
    assert await _run(["keys", "sweep", "--delete"]) == 3
    captured = capsys.readouterr()
    assert "identity server failed" in captured.err
    assert captured.out.splitlines() == ["database knows 1 of 2 key client(s)"]


@pytest.mark.asyncio
@pytest.mark.usefixtures("_keycloak_env")
async def test_keys_sweep_database_failure_exits_3_without_detail(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    # No migration was run: the table is missing, which must not look like "nothing to do".
    idp = _ClosableFake()
    _use(monkeypatch, idp)
    assert await _run(["keys", "sweep"]) == 3
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "key sweep failed" in captured.err
    assert "Traceback" not in captured.err
