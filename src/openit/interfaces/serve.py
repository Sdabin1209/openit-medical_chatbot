"""`openit-serve`: the API under uvicorn, with JSON log lines only (ruling R16)."""

import argparse
from collections.abc import Sequence

import uvicorn

from openit.interfaces.logging import configure_logging

APP_FACTORY = "openit.interfaces.api.app:create_app_from_env"


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="openit-serve", description="Run the openit API.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args(argv)
    configure_logging()
    # log_config=None keeps uvicorn from installing its plain-text handlers, so its own
    # lines go through the JSON handler; the access log carries client addresses and
    # paths, which the logs must not hold (design §15.16).
    uvicorn.run(
        APP_FACTORY,
        factory=True,
        host=args.host,
        port=args.port,
        log_config=None,
        access_log=False,
    )
