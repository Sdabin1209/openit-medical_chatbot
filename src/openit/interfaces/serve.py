"""`openit-serve`: the API under uvicorn, with JSON log lines only (ruling R16)."""

import argparse
import sys
from collections.abc import Sequence

import uvicorn
from pydantic import ValidationError

from openit.interfaces.logging import configure_logging
from openit.interfaces.settings import AppSettings, problem_lines

APP_FACTORY = "openit.interfaces.api.app:create_app_from_env"


def main(argv: Sequence[str] | None = None) -> int | None:
    parser = argparse.ArgumentParser(prog="openit-serve", description="Run the openit API.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args(argv)
    try:
        settings = AppSettings()  # type: ignore[call-arg]  # read from the environment
    except ValidationError as error:
        # Names only: the factory would fail the same way, with values in its traceback.
        print("\n".join(problem_lines(error)), file=sys.stderr)
        return 2
    configure_logging()
    # log_config=None keeps uvicorn from installing its plain-text handlers, so its own
    # lines go through the JSON handler; the access log carries client addresses and
    # paths, which the logs must not hold (design §15.16).
    # Behind the proxy (nginx), the client address the rate limits key on comes from its forwarded
    # headers, which are believed only from `forwarded_allow_ips` (phase 5 design §15.3).
    uvicorn.run(
        APP_FACTORY,
        factory=True,
        host=args.host,
        port=args.port,
        log_config=None,
        access_log=False,
        proxy_headers=True,
        forwarded_allow_ips=settings.forwarded_allow_ips,
        timeout_graceful_shutdown=settings.shutdown_grace_seconds,
    )
    return None
