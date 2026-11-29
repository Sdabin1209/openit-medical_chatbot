"""`openit-admin`: the operator's command for model-error records, the database schema and
patient API keys.

Operators run it on the server, inside the app image (ADR 0006). Times are shown, and the
`--since` date is read, in Korean time (requirements §7). Exit codes: 0 done, 1 no such
record (or no keys for that owner), 2 bad arguments or missing settings, 3 the identity
server failed.

`keys revoke --owner <Keycloak user ID>` removes all of one patient's API keys. This is a
separate process from the app, so it does not share the app's lock. In an account incident
the order is: remove the `patient` role first (that blocks new keys), run `keys revoke`,
log out all of the user's sessions, reset the password, then approve the account again
(ADR 0010).

`keys sweep` lists the key clients at the identity server that no database row names, and
how many of its key clients the database knows. The app's daily cleanup never deletes them
(it only warns, `cleanup:rowless_clients`). `keys sweep --delete` deletes them, but refuses
(exit 4) when the database knows none of the provider's key clients, which is an empty,
new or foreign database. It waits 10 seconds, then reads the rows again right before each
delete, and deletes only the clients still without a row. Compare the list with the
Keycloak admin console before using `--delete` after a restore (user decision Q93).
"""

import argparse
import asyncio
import json
import sys
from collections.abc import Sequence
from datetime import UTC, date, datetime, time
from uuid import UUID
from zoneinfo import ZoneInfo

from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from openit.adapters.clock import SystemClock
from openit.adapters.db.migrate import upgrade_to_head
from openit.adapters.db.unit_of_work import sql_uow_factory
from openit.adapters.keycloak.provider import KeycloakIdentityProvider
from openit.application.api_keys import ApiKeyService
from openit.application.model_errors import ModelErrorService
from openit.domain.ports import IdentityProviderError
from openit.domain.types import PatientId, StoredModelError
from openit.interfaces.settings import DatabaseSettings, KeycloakSettings, problem_lines

KST = ZoneInfo("Asia/Seoul")
EXIT_OK = 0
EXIT_NOT_FOUND = 1
EXIT_USAGE = 2
EXIT_IDENTITY = 3
EXIT_REFUSED = 4
# How long `keys sweep --delete` waits before it reads the rows again, so that a key being
# issued in the app (client first, row after) is not taken for a stray.
SWEEP_SETTLE_SECONDS = 10


def _kst_since(text: str) -> datetime:
    """Midnight Korean time of a `YYYY-MM-DD` date, as the UTC instant the query needs."""
    try:
        day = date.fromisoformat(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"expected YYYY-MM-DD, got {text!r}") from None
    return datetime.combine(day, time(0), tzinfo=KST).astimezone(UTC)


def _uuid(text: str) -> UUID:
    try:
        return UUID(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"expected a UUID, got {text!r}") from None


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="openit-admin", description="Operator commands for openit."
    )
    groups = parser.add_subparsers(dest="group", required=True)

    errors = groups.add_parser("errors", help="model-error records").add_subparsers(
        dest="action", required=True
    )
    listing = errors.add_parser("list", help="one record per line")
    listing.add_argument("--session", type=_uuid, help="only this session's records")
    listing.add_argument("--since", type=_kst_since, help="from 00:00 Korean time of YYYY-MM-DD")
    show = errors.add_parser("show", help="one record as JSON")
    show.add_argument("id", type=int)
    delete = errors.add_parser("delete", help="delete one record, or all of a session's")
    delete.add_argument("id", type=int, nargs="?")
    delete.add_argument("--session", type=_uuid)
    errors.add_parser(
        "purge", help="delete records past the retention (OPENIT_MODEL_ERROR_RETENTION_DAYS)"
    )

    db = groups.add_parser("db", help="the database schema").add_subparsers(
        dest="action", required=True
    )
    db.add_parser("upgrade", help="migrate the database to the latest schema")

    keys = groups.add_parser("keys", help="patient API keys").add_subparsers(
        dest="action", required=True
    )
    revoke = keys.add_parser("revoke", help="remove all of one patient's API keys")
    revoke.add_argument("--owner", required=True, help="the Keycloak user ID")
    sweep = keys.add_parser(
        "sweep", help="list the key clients that no database row names; --delete removes them"
    )
    sweep.add_argument("--delete", action="store_true", help="delete them (see the module note)")
    return parser


def _kst(moment: datetime) -> datetime:
    return moment.astimezone(KST)


def _line(record: StoredModelError) -> str:
    stamp = _kst(record.created_at).isoformat(sep=" ", timespec="seconds")
    return f"{record.id} {stamp} {record.session_id} {record.turn_seq} {record.kind}"


def _json(record: StoredModelError) -> str:
    data = record.model_dump(mode="json")
    data["created_at"] = _kst(record.created_at).isoformat()
    return json.dumps(data, ensure_ascii=False, indent=2)


async def _errors(args: argparse.Namespace, settings: DatabaseSettings) -> int:
    engine = create_async_engine(settings.database_url.get_secret_value())
    try:
        service = ModelErrorService(
            sql_uow_factory(engine), SystemClock(), settings.model_error_retention_days
        )
        if args.action == "list":
            for record in await service.list(session_id=args.session, since=args.since):
                print(_line(record))
        elif args.action == "show":
            found = await service.get(args.id)
            if found is None:
                print(f"no model-error record with id {args.id}", file=sys.stderr)
                return EXIT_NOT_FOUND
            print(_json(found))
        elif args.action == "delete":
            if args.session is not None:
                print(f"deleted {await service.delete_for_session(args.session)} record(s)")
            elif not await service.delete(args.id):
                print(f"no model-error record with id {args.id}", file=sys.stderr)
                return EXIT_NOT_FOUND
            else:
                print(f"deleted record {args.id}")
        else:
            print(f"purged {await service.purge()} record(s)")
        return EXIT_OK
    finally:
        await engine.dispose()


def _identity_provider(settings: KeycloakSettings) -> KeycloakIdentityProvider:
    return KeycloakIdentityProvider(
        settings.keycloak_internal_url,
        settings.keycloak_realm,
        settings.web_client_id,
        settings.web_client_secret.get_secret_value(),
        settings.backend_client_id,
        settings.backend_client_secret.get_secret_value(),
    )


async def _keys(args: argparse.Namespace, settings: KeycloakSettings) -> int:
    idp = _identity_provider(settings)
    engine: AsyncEngine | None = None
    try:
        engine = create_async_engine(settings.database_url.get_secret_value())
        service = ApiKeyService(sql_uow_factory(engine), idp, SystemClock())
        if args.action == "sweep":
            return await _sweep(service, args.delete)
        try:
            result = await service.revoke_all(PatientId(args.owner))
        except Exception as error:  # a database outage must not look like "no keys"
            print(f"key revocation failed: {type(error).__name__}", file=sys.stderr)
            return EXIT_IDENTITY
        for client_id in result.client_ids:
            print(f"revoked {client_id}")
        if result.failed:
            print(f"identity server failed; {result.remaining} key(s) remain", file=sys.stderr)
            return EXIT_IDENTITY
        if not result.client_ids:
            print(f"no API keys for owner ID {args.owner}", file=sys.stderr)
            return EXIT_NOT_FOUND
        print(f"revoked {len(result.client_ids)} key(s)")
        return EXIT_OK
    finally:
        await idp.close()
        if engine is not None:
            await engine.dispose()


async def _sweep(service: ApiKeyService, delete: bool) -> int:
    def report(client_id: str) -> None:
        print(f"deleted {client_id}", flush=True)

    try:
        if delete:
            # The count comes first, so the operator sees it before anything is deleted.
            found = await service.sweep(delete=False)
            print(f"database knows {found.known} of {found.listed} key client(s)", flush=True)
        result = await service.sweep(
            delete=delete, settle_seconds=SWEEP_SETTLE_SECONDS, on_deleted=report
        )
    except IdentityProviderError:
        print("identity server failed; nothing was changed", file=sys.stderr)
        return EXIT_IDENTITY
    except Exception as error:  # a database outage must not look like "nothing to do"
        print(f"key sweep failed: {type(error).__name__}", file=sys.stderr)
        return EXIT_IDENTITY
    if result.refused:
        print(
            f"refused: the database knows none of the {result.listed} key client(s); "
            "it may be empty, new or foreign. Nothing was deleted.",
            file=sys.stderr,
        )
        return EXIT_REFUSED
    if not delete:
        for client_id in result.rowless:
            print(f"no row: {client_id}")
        summary = f"database knows {result.known} of {result.listed} key client(s)"
        print(f"{summary}; {len(result.rowless)} without a row")
        return EXIT_OK
    if result.failed:
        left = len(result.rowless) - len(result.deleted)
        print(f"identity server failed; up to {left} key client(s) remain", file=sys.stderr)
        return EXIT_IDENTITY
    print(f"deleted {len(result.deleted)} key client(s)")
    return EXIT_OK


async def _run(args: argparse.Namespace, settings: DatabaseSettings) -> int:
    if args.group == "db":
        await upgrade_to_head(settings.database_url.get_secret_value())
        print("database is at the latest schema")
        return EXIT_OK
    return await _errors(args, settings)


def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_parser()
    try:
        args = parser.parse_args(argv)
        if (
            args.group == "errors"
            and args.action == "delete"
            and (args.id is None) == (args.session is None)
        ):
            parser.error("delete takes either an ID or --session, not both or neither")
        if args.group == "keys" and args.action == "revoke":
            args.owner = args.owner.strip()
            if not args.owner:
                parser.error("--owner must not be empty")
    except SystemExit as stop:
        return stop.code if isinstance(stop.code, int) else EXIT_USAGE
    try:
        settings: DatabaseSettings = (
            KeycloakSettings()  # type: ignore[call-arg]  # read from the environment
            if args.group == "keys"
            else DatabaseSettings()  # type: ignore[call-arg]
        )
    except ValidationError as error:
        print("\n".join(problem_lines(error)), file=sys.stderr)
        return EXIT_USAGE
    if isinstance(settings, KeycloakSettings):
        return asyncio.run(_keys(args, settings))
    return asyncio.run(_run(args, settings))


if __name__ == "__main__":
    raise SystemExit(main())
