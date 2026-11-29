"""models-fetch: puts the two weight folders where the model servers read them
(phase 7 part 2 design §10). It runs in the vLLM image, before the servers start.

One of two sources, from the environment:

- OPENIT_HF_REPO, OPENIT_HF_REVISION (a full commit hash) and OPENIT_HF_TOKEN: the two
  folders of that repository at that commit are downloaded into the volume mounted at
  /download, with the image's Hugging Face client. What is there is not fetched again.
- OPENIT_MODELS_DIR: the folders are already on this computer, mounted at /models.
  Nothing is downloaded; it only checks that both are there.

OPENIT_A_MODEL_FOLDER and OPENIT_B_MODEL_FOLDER name the two folders, the same in both.
The token is never printed.
"""

import json
import os
import re
import shutil
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path

# Where compose mounts them, in the container.
DOWNLOAD = Path("/download")
MODELS = Path("/models")

HUB_SETTINGS = ("OPENIT_HF_REPO", "OPENIT_HF_REVISION", "OPENIT_HF_TOKEN")
FOLDER_SETTINGS = ("OPENIT_A_MODEL_FOLDER", "OPENIT_B_MODEL_FOLDER")
_ONE_OF = f"OPENIT_MODELS_DIR, or all of {', '.join(HUB_SETTINGS)}"
# What a finished download left: what it was of, and each file's size.
_MARKER = ".openit-models.json"
_INCOMING = ".incoming"


class Refused(Exception):
    """Why the weights cannot be had, in words for the operator."""


def _folders(env: Mapping[str, str]) -> list[str]:
    for name in FOLDER_SETTINGS:
        if not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9._-]*", env.get(name, "")):
            raise Refused(f"{name} must be the name of one folder")
    return [env[name] for name in FOLDER_SETTINGS]


def _check_source(env: Mapping[str, str]) -> None:
    directory = env.get("OPENIT_MODELS_DIR", "")
    hub = [name for name in HUB_SETTINGS if env.get(name)]
    if directory and hub:
        raise Refused(
            f"both sources of the weights are set (OPENIT_MODELS_DIR and {', '.join(hub)}): "
            f"set {_ONE_OF}"
        )
    if not directory and not hub:
        raise Refused(f"neither source of the weights is set: set {_ONE_OF}")
    if directory:
        if not directory.startswith("/"):
            raise Refused("OPENIT_MODELS_DIR must be an absolute path")
        return
    if missing := [name for name in HUB_SETTINGS if name not in hub]:
        raise Refused(f"missing: {', '.join(missing)}")
    # A branch or tag can move. The value is not echoed: it may be a misplaced token.
    if not re.fullmatch(r"[0-9a-f]{40}", env["OPENIT_HF_REVISION"]):
        raise Refused("OPENIT_HF_REVISION must be a full commit hash (40 hex digits)")


def _has(path: Path, size: int) -> bool:
    return path.is_file() and path.stat().st_size == size


def _already_there(target: Path, wanted: Mapping[str, object]) -> bool:
    try:
        found = json.loads((target / _MARKER).read_text(encoding="utf-8"))
        files = found.pop("files")
    except (OSError, ValueError, KeyError):
        return False
    return found == wanted and all(_has(target / path, size) for path, size in files.items())


def download(
    repo: str, revision: str, folders: Sequence[str], target: Path, token: str | bool
) -> None:
    """The folders of `repo` at the commit `revision`, as folders of `target`.

    They are downloaded aside and put in place only when every file is there, each folder
    as a whole, so nothing of another revision stays beside the new files. A download
    that stopped goes on where it was the next time."""
    folders = list(dict.fromkeys(folders))
    wanted = {"repo": repo, "revision": revision, "folders": folders}
    what = f"{', '.join(folders)} of {repo} at {revision}"
    if _already_there(target, wanted):
        # What another revision's unfinished download left.
        shutil.rmtree(target / _INCOMING, ignore_errors=True)
        print(f"{what}: already there, nothing to download", flush=True)
        return

    from huggingface_hub import HfApi, snapshot_download
    from huggingface_hub.hf_api import RepoFile

    # The list first: it fails where the repository cannot be reached or read, which the
    # download below may pass over when something is on disk already.
    tree = HfApi(token=token).list_repo_tree(repo, recursive=True, revision=revision)
    files = {
        entry.path: entry.size
        for entry in tree
        if isinstance(entry, RepoFile) and entry.path.split("/")[0] in folders
    }
    if absent := [f for f in folders if not any(path.startswith(f"{f}/") for path in files)]:
        raise Refused(f"{repo} at {revision} has no folder {', '.join(absent)}")

    incoming = target / _INCOMING / revision
    for other in (target / _INCOMING).glob("*"):
        if other != incoming:
            shutil.rmtree(other)
    print(f"downloading {what}", flush=True)
    snapshot_download(
        repo,
        revision=revision,
        allow_patterns=[f"{folder}/*" for folder in folders],
        local_dir=incoming,
        token=token,
    )
    if short := [path for path, size in files.items() if not _has(incoming / path, size)]:
        raise Refused(f"the download is incomplete: {', '.join(short)}")

    (target / _MARKER).unlink(missing_ok=True)
    for folder in folders:
        if (target / folder).exists():
            shutil.rmtree(target / folder)
        (incoming / folder).rename(target / folder)
    shutil.rmtree(target / _INCOMING)
    (target / _MARKER).write_text(json.dumps({**wanted, "files": files}), encoding="utf-8")
    print(f"{what}: downloaded", flush=True)


def fetch(env: Mapping[str, str]) -> None:
    folders = _folders(env)
    _check_source(env)
    if env.get("OPENIT_MODELS_DIR"):
        missing = [
            f"{f}/config.json" for f in folders if not (MODELS / f / "config.json").is_file()
        ]
        if missing:
            raise Refused(f"OPENIT_MODELS_DIR has no {', '.join(missing)}")
        print("the weights are in OPENIT_MODELS_DIR: nothing to download", flush=True)
        return
    token = env["OPENIT_HF_TOKEN"]
    try:
        download(env["OPENIT_HF_REPO"], env["OPENIT_HF_REVISION"], folders, DOWNLOAD, token)
    except Refused:
        raise
    except Exception as error:
        said = f"could not download: {type(error).__name__}: {error}"
        # One line, with the token taken out first.
        raise Refused(" ".join(said.replace(token, "***").split())) from None


def main() -> None:
    try:
        fetch(os.environ)
    except Refused as refused:
        sys.exit(f"models-fetch: {refused}")


if __name__ == "__main__":
    main()
