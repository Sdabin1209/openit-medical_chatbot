"""The one check that may turn a container test into a skip: is the Docker daemon there?"""

from docker.errors import DockerException
from testcontainers.core.docker_client import DockerClient


def docker_unreachable() -> str | None:
    """Why the Docker daemon cannot be reached, or None when it answers.

    Only this probe may turn a failure into a skip. It names no image, so it can fail
    only on the daemon itself; a bad image or a failed pull or start comes later, from
    the container, and fails the tests.
    """
    try:
        # testcontainers' own client resolves the Docker host the way the container will.
        DockerClient().client.ping()
    except (DockerException, OSError) as error:  # requests' connection errors are OSErrors
        return f"{type(error).__name__}: {error}"
    return None
