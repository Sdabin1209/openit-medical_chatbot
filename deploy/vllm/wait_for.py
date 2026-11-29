"""Model B's entrypoint: wait until model A's server answers to the key, then become the
given program (`vllm serve`), so that the two do not claim the one GPU's memory at once
(phase 7 part 2 design §4). Here, not in `depends_on`, which does not hold when Docker
restarts the containers after a reboot.

    wait_for.py URL PROGRAM [ARGUMENT...]

It sends VLLM_API_KEY, the key both servers require, and waits as long as it takes.
"""

import http.client
import os
import signal
import sys
import time
import urllib.error
import urllib.request

_PAUSE_SECONDS = 2.0


def _stop(*_: object) -> None:
    sys.exit(128 + signal.SIGTERM)


def wait(url: str, key: str) -> None:
    request = urllib.request.Request(url, headers={"Authorization": f"Bearer {key}"})
    said = ""
    while True:
        try:
            with urllib.request.urlopen(request, timeout=5):
                return
        except urllib.error.HTTPError as error:
            reason = f"HTTP {error.code}"
        except (OSError, http.client.HTTPException) as error:
            reason = type(error).__name__
        if reason != said:  # once for each change, not every two seconds
            print(f"waiting for {url}: {reason}", flush=True)
            said = reason
        time.sleep(_PAUSE_SECONDS)


def main() -> None:
    url, program, *arguments = sys.argv[1:]
    # As the container's first process, this ignores a stop it has not asked for.
    signal.signal(signal.SIGTERM, _stop)
    wait(url, os.environ["VLLM_API_KEY"])
    print(f"{url} answers: starting {program}", flush=True)
    os.execvp(program, [program, *arguments])


if __name__ == "__main__":
    main()
