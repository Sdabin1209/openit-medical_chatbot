"""`openit-admin`: the operator's command for model-error records and the database schema.

Operators run it on the server, inside the app image (ADR 0006). Times are shown, and the
`--since` date is read, in Korean time (requirements §7). Exit codes: 0 done, 1 no such
record, 2 bad arguments or missing settings.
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
from sqlalchemy.ext.asyncio import create_async_engine

from openit.adapters.clock import SystemClock
from openit.adapters.db.migrate import upgrade_to_head
from openit.adapters.db.unit_of_work import sql_uow_factory
from openit.application.model_errors import ModelErrorService
from openit.domain.types import StoredModelError
from openit.interfaces.settings import DatabaseSettings

KST = ZoneInfo("Asia/Seoul")
EXIT_OK = 0
EXIT_NOT_FOUND = 1
EXIT_USAGE = 2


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
    engine = create_async_engine(settings.database_url)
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


async def _run(args: argparse.Namespace, settings: DatabaseSettings) -> int:
    if args.group == "db":
        await upgrade_to_head(settings.database_url)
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
    except SystemExit as stop:
        return stop.code if isinstance(stop.code, int) else EXIT_USAGE
    try:
        settings = DatabaseSettings()  # type: ignore[call-arg]  # read from the environment
    except ValidationError as error:
        names = ", ".join(f"OPENIT_{str(e['loc'][0]).upper()}" for e in error.errors() if e["loc"])
        print(f"invalid or missing settings: {names}", file=sys.stderr)
        return EXIT_USAGE
    return asyncio.run(_run(args, settings))


if __name__ == "__main__":
    raise SystemExit(main())
