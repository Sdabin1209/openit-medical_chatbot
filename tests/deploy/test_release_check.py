"""The release check (ASVS 15.1.2, 15.2.1): deploy/release-check.sh.

`deploy/release-check.sh <output dir>` runs the pinned Trivy image on uv.lock,
web/package-lock.json and every image pinned in compose.yaml and the Dockerfile. It writes
a CycloneDX SBOM, Trivy's whole report and the list of fixable HIGH or CRITICAL
vulnerabilities for each target, prints a summary line per target, and exits 1 when any
target has such a vulnerability that deploy/trivyignore.yaml does not accept (that file
is read by the gate only; an entry needs a reason and an expiry, and an expired one fails
the check). `--list` prints the targets without running anything.

The first part reads the files and runs the script against a stand-in `docker` that
records what it is asked to do. The second (`integration`) runs the real scanner: it
downloads Trivy's databases and reads the pinned images from their registries.
"""

import json
import os
import re
import shutil
import subprocess
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

import pytest
import yaml

from tests.deploy.compose_support import COMPOSE_FILE, ROOT
from tests.support.docker_probe import docker_unreachable

SCRIPT: Final = ROOT / "deploy" / "release-check.sh"
DOCKERFILE: Final = ROOT / "Dockerfile"
NOTES: Final = ROOT / "docs" / "research" / "compose-bundle.md"
LOCKFILES: Final = ("uv.lock", "web/package-lock.json")
PINNED: Final = re.compile(r"[^\s\"'@]+:[^\s\"'@]+@sha256:[0-9a-f]{64}")
# The app's own image, built here from the Dockerfile; what it is made of is scanned.
APP_IMAGE: Final = "${COMPOSE_PROJECT_NAME}-app"

EXIT_FOUND: Final = 1
EXIT_USAGE: Final = 2
EXIT_NOT_SCANNED: Final = 3


# --- What it scans ----------------------------------------------------------------------------


def _compose_images() -> set[str]:
    services = yaml.safe_load(COMPOSE_FILE.read_text(encoding="utf-8"))["services"]
    return {service["image"] for service in services.values()}


def _dockerfile_images() -> set[str]:
    lines = DOCKERFILE.read_text(encoding="utf-8").splitlines()
    return {line.split()[1] for line in lines if line.startswith("FROM ")}


def _list(script: Path = SCRIPT) -> list[tuple[str, str]]:
    result = subprocess.run(
        [str(script), "--list"],
        capture_output=True,
        text=True,
        timeout=30,
        check=True,
        env={"PATH": "/usr/bin:/bin"},  # no docker: listing runs nothing
    )
    assert result.stderr == ""
    return [
        (kind, target)
        for kind, target in (line.split(" ", 1) for line in result.stdout.splitlines())
    ]


def test_the_script_is_executable_in_the_repository() -> None:
    staged = subprocess.run(
        ["git", "ls-files", "--stage", "--", str(SCRIPT.relative_to(ROOT))],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=30,
        check=True,
    )
    assert staged.stdout.split()[:1] == ["100755"], staged.stdout


def test_every_image_is_pinned_or_built_here() -> None:
    images = _compose_images() | _dockerfile_images()
    assert images - {APP_IMAGE}, "images found"
    for image in images - {APP_IMAGE}:
        assert PINNED.fullmatch(image), image


def test_it_scans_both_lockfiles_and_every_pinned_image() -> None:
    pinned = {
        image for image in _compose_images() | _dockerfile_images() if PINNED.fullmatch(image)
    }
    targets = _list()
    assert len(targets) == len(set(targets)), "each target once"
    assert [target for kind, target in targets if kind == "lockfile"] == list(LOCKFILES)
    assert {target for kind, target in targets if kind == "image"} == pinned
    assert {kind for kind, _ in targets} == {"lockfile", "image"}


def test_a_new_pinned_image_is_scanned_without_another_list(tmp_path: Path) -> None:
    """The script reads compose.yaml and the Dockerfile of the repository it is in."""
    (tmp_path / "deploy").mkdir()
    copy = tmp_path / "deploy" / SCRIPT.name
    shutil.copy2(SCRIPT, copy)
    added = "example.org/new/image:1.2.3@sha256:" + "ab" * 32
    compose = COMPOSE_FILE.read_text(encoding="utf-8")
    (tmp_path / "compose.yaml").write_text(
        compose + f"\n  newcomer:\n    image: {added}\n", encoding="utf-8"
    )
    base = "example.org/base:4.5@sha256:" + "cd" * 32
    dockerfile = DOCKERFILE.read_text(encoding="utf-8")
    (tmp_path / "Dockerfile").write_text(f"FROM {base} AS extra\n{dockerfile}", encoding="utf-8")
    images = {target for kind, target in _list(copy) if kind == "image"}
    assert {added, base} <= images
    assert {target for kind, target in _list() if kind == "image"} < images


def _trivy_image() -> str:
    found = re.search(r"^readonly TRIVY_IMAGE=(\S+)$", SCRIPT.read_text(encoding="utf-8"), re.M)
    assert found, "the script names its Trivy image"
    return found[1]


def test_trivy_is_pinned_by_tag_and_digest_and_recorded_in_the_notes() -> None:
    image = _trivy_image()
    assert re.fullmatch(r"ghcr\.io/aquasecurity/trivy:\d+\.\d+\.\d+@sha256:[0-9a-f]{64}", image)
    name, digest = image.split("@")
    tag = name.rsplit(":", 1)[1]
    notes = NOTES.read_text(encoding="utf-8")
    section = notes[notes.index("## 2. ") : notes.index("## 3. ")]
    row = next(line for line in section.splitlines() if f"trivy:{tag}`" in line)
    assert digest in row
    assert re.search(r"\d{4}-\d{2}-\d{2}", row), "the date checked"


# --- The script against a stand-in docker -----------------------------------------------------

# Records each call as a JSON line and answers like Trivy's image would, as told by FAKE_*:
# FAKE_FIXABLE names targets with two fixable HIGH or CRITICAL vulnerabilities
# (CVE-0000-0001 and CVE-0000-0002), FAKE_FAIL targets whose scan fails, FAKE_DB_FAIL a
# failed database download. The gate leaves out, as ignored, what the ignore file it is
# given names (by id).
_FAKE_DOCKER: Final = r"""#!/usr/bin/python3 -I
import json, os, re, sys

args = sys.argv[1:]
with open(os.environ["FAKE_LOG"], "a") as log:
    log.write(json.dumps(args) + "\n")
if args[:1] != ["run"]:
    sys.exit(0)
mounts = {}
for flag, value in zip(args, args[1:]):
    if flag == "-v":
        host, inside = value.split(":")[:2]
        mounts[inside] = host
image = next(i for i, arg in enumerate(args) if "aquasecurity/trivy" in arg)
trivy = args[image + 1:]
target = trivy[-1]
def host_path(inside):
    for mount, host in mounts.items():
        if inside == mount or inside.startswith(mount + "/"):
            return host + inside[len(mount):]
    raise SystemExit("not mounted: " + inside)
if os.environ.get("FAKE_DB_FAIL") and "--download-db-only" in trivy:
    sys.exit(1)
if trivy[:1] == ["version"]:
    print("Version: 0.0.0")
    sys.exit(0)
def matches(name):
    return any(part and part in target for part in os.environ.get(name, "").split(","))
if trivy[:1] in (["image"], ["fs"]) and "--download-db-only" not in trivy \
        and "--download-java-db-only" not in trivy and matches("FAKE_FAIL"):
    print("FATAL scan failed", file=sys.stderr)
    sys.exit(1)
if "--output" in trivy:
    path = host_path(trivy[trivy.index("--output") + 1])
    fmt = trivy[trivy.index("--format") + 1]
    lines, found = [], False
    if fmt == "template" and matches("FAKE_FIXABLE"):
        ignored = set()
        ignorefile = trivy[trivy.index("--ignorefile") + 1]
        if ignorefile:
            with open(host_path(ignorefile)) as file:
                ignored = set(re.findall(r"^  - id: (\S+)$", file.read(), re.M))
        for severity, vuln in (("HIGH", "CVE-0000-0001"), ("CRITICAL", "CVE-0000-0002")):
            line = f"{severity} {vuln} somepkg 1.0 fixed in 1.1 (x)"
            if vuln not in ignored:
                lines.append(line)
                found = True
            elif "--show-suppressed" in trivy:
                lines.append(f"ignored {line}: as the ignore file says")
    with open(path, "w") as file:
        if fmt == "cyclonedx":
            file.write('{"bomFormat": "CycloneDX"}')
        elif fmt == "json":
            file.write("{}")
        else:
            file.write("".join(line + "\n" for line in lines))
    if found:
        sys.exit(10)
"""

IGNORES: Final = ROOT / "deploy" / "trivyignore.yaml"


@dataclass(frozen=True)
class Run:
    returncode: int
    output: str
    calls: list[list[str]]


def _run(
    directory: Path, *args: str, fake: Mapping[str, str] | None = None, script: Path = SCRIPT
) -> Run:
    bin_dir = directory / "bin"
    bin_dir.mkdir(exist_ok=True)
    docker = bin_dir / "docker"
    docker.write_text(_FAKE_DOCKER, encoding="utf-8")
    docker.chmod(0o755)
    log = directory / "calls"
    log.unlink(missing_ok=True)
    result = subprocess.run(
        [str(script), *args],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        timeout=60,
        check=False,
        cwd=directory,
        env={
            "PATH": f"{bin_dir}:/usr/bin:/bin",
            "HOME": str(directory),
            "OPENIT_RELEASE_CHECK_CACHE": str(directory / "cache"),
            "FAKE_LOG": str(log),
            **(fake or {}),
        },
    )
    calls = [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []
    return Run(result.returncode, result.stdout, calls)


def _repository(directory: Path, ignores: str) -> Path:
    """A copy of what the script reads, with `ignores` as deploy/trivyignore.yaml."""
    repository = directory / "repository"
    (repository / "deploy").mkdir(parents=True)
    script = repository / "deploy" / SCRIPT.name
    shutil.copy2(SCRIPT, script)
    shutil.copy2(COMPOSE_FILE, repository / "compose.yaml")
    shutil.copy2(DOCKERFILE, repository / "Dockerfile")
    (repository / "deploy" / "trivyignore.yaml").write_text(ignores, encoding="utf-8")
    return script


def _name(kind: str, target: str) -> str:
    """The file name the script gives a target's reports (see the script)."""
    return f"{kind}-" + re.sub(r"[^A-Za-z0-9._-]", "_", target.split("@")[0])


def _summary(output: str) -> dict[str, str]:
    lines = [line for line in output.splitlines() if line.startswith("release-check: ")]
    return {
        line.removeprefix("release-check: ").split(": ")[0]: line.split(": ", 2)[2]
        for line in lines
        if line.count(": ") >= 2
    }


CLEAN: Final = "0 fixable HIGH or CRITICAL, 0 ignored"


@pytest.mark.parametrize("args", [[], ["a", "b"], ["--nonsense"]])
def test_wrong_arguments_are_refused_before_anything(tmp_path: Path, args: list[str]) -> None:
    run = _run(tmp_path, *args)
    assert run.returncode == EXIT_USAGE, run.output
    assert run.calls == []


def test_an_output_directory_with_files_in_it_is_refused(tmp_path: Path) -> None:
    out = tmp_path / "out"
    out.mkdir()
    (out / "old.cdx.json").write_text("{}")
    run = _run(tmp_path, str(out))
    assert run.returncode == EXIT_USAGE, run.output
    assert run.calls == []
    assert [p.name for p in out.iterdir()] == ["old.cdx.json"]


def test_a_clean_run_writes_an_sbom_and_reports_for_every_target(tmp_path: Path) -> None:
    out = tmp_path / "out"
    run = _run(tmp_path, str(out))
    assert run.returncode == 0, run.output
    targets = _list()
    summary = _summary(run.output)
    assert set(summary) == {f"{kind} {target}" for kind, target in targets}
    assert set(summary.values()) == {CLEAN}
    for kind, target in targets:
        name = _name(kind, target)
        sbom = json.loads((out / f"{name}.cdx.json").read_text())
        assert sbom["bomFormat"] == "CycloneDX"
        assert (out / f"{name}.json").is_file()
        assert (out / f"{name}.fixable.txt").read_text() == ""
        assert (out / f"{name}.ignored.txt").read_text() == ""
    assert not list(out.glob("*.gate.txt"))
    assert (out / "summary.txt").read_text().splitlines() == [
        line for line in run.output.splitlines() if line.startswith("release-check: ")
    ]
    assert (out / "trivy-version.txt").read_text().strip() == "Version: 0.0.0"


def _runs(run: Run) -> list[list[str]]:
    return [call for call in run.calls if call[:1] == ["run"]]


@dataclass(frozen=True)
class DockerRun:
    """One `docker run`, read with the only options the script may give it."""

    user: str
    security: list[str]
    env: set[str]
    mounts: list[str]
    image: str
    trivy: list[str]


def _docker_run(call: list[str]) -> DockerRun:
    assert call[:2] == ["run", "--rm"], call
    user, security, env, mounts = "", [], set(), []
    rest = call[2:]
    while rest and rest[0].startswith("-"):
        flag, value, rest = rest[0], rest[1], rest[2:]
        if flag == "--user":
            user = value
        elif flag == "--security-opt":
            security.append(value)
        elif flag == "-e":
            env.add(value)
        elif flag == "-v":
            mounts.append(value)
        else:
            pytest.fail(f"an option the scanner is not given: {flag} in {call}")
    return DockerRun(user, security, env, mounts, rest[0], rest[1:])


def _trivy_args(call: list[str]) -> list[str]:
    return _docker_run(call).trivy


def test_every_docker_call_runs_the_pinned_trivy_as_this_user(tmp_path: Path) -> None:
    """No pull, no other image, no other docker command: only the pinned reference."""
    run = _run(tmp_path, str(tmp_path / "out"), fake={"FAKE_FIXABLE": "nginx"})
    assert run.calls
    assert run.calls == _runs(run), "only `docker run`"
    for call in run.calls:
        docker = _docker_run(call)
        assert docker.image == _trivy_image()
        assert docker.user == f"{os.getuid()}:{os.getgid()}"
        assert docker.security == ["no-new-privileges"]


def test_only_the_lockfiles_and_ignore_file_reach_the_scanner_and_no_docker_socket(
    tmp_path: Path,
) -> None:
    run = _run(tmp_path, str(tmp_path / "out"))
    assert run.returncode == 0, run.output
    calls = _runs(run)
    assert calls
    for call in calls:
        docker = _docker_run(call)
        assert all("docker.sock" not in arg for arg in call)
        gate = "--exit-code" in docker.trivy
        for mount in docker.mounts:
            host, inside, *mode = mount.split(":")
            if Path(host).resolve().is_relative_to(ROOT):
                allowed = {str(ROOT / name) for name in LOCKFILES}
                if gate:
                    allowed.add(str(IGNORES))
                assert host in allowed, mount
                assert mode == ["ro"], mount
            else:
                assert inside in {"/cache", "/out"}, mount
        # No call home, and no registry login of this machine: Trivy reads no settings.
        assert {"TRIVY_DISABLE_TELEMETRY=true", "TRIVY_SKIP_VERSION_CHECK=true"} <= docker.env
        assert not any(".docker" in arg for arg in call)


def test_each_scan_reads_the_databases_downloaded_once_at_the_start(tmp_path: Path) -> None:
    run = _run(tmp_path, str(tmp_path / "out"))
    calls = [_trivy_args(call) for call in _runs(run)]
    assert "--download-db-only" in calls[0]
    assert "--download-java-db-only" in calls[1]
    scans = [args for args in calls[2:] if args[0] in ("image", "fs")]
    assert len(scans) == 2 * len(_list())
    for args in scans:
        assert {"--skip-db-update", "--skip-java-db-update", "--offline-scan"} <= set(args)
        assert args[args.index("--scanners") + 1] == "vuln"
        assert args[args.index("--cache-dir") + 1] == "/cache"
        if args[0] == "image":
            assert args[args.index("--image-src") + 1] == "remote"
            assert args[args.index("--platform") + 1] == "linux/amd64"
        else:
            assert "--include-dev-deps" in args


def test_the_gate_is_trivys_own_fixable_high_or_critical_with_the_ignore_file(
    tmp_path: Path,
) -> None:
    run = _run(tmp_path, str(tmp_path / "out"))
    scans = [args for args in map(_trivy_args, _runs(run)) if args[0] in ("image", "fs")]
    scans = [args for args in scans if "--download-db-only" not in args]
    scans = [args for args in scans if "--download-java-db-only" not in args]
    gates = [args for args in scans if "--exit-code" in args]
    assert len(gates) == len(_list())
    for args in gates:
        assert args[args.index("--severity") + 1] == "HIGH,CRITICAL"
        assert "--ignore-unfixed" in args
        assert args[args.index("--exit-code") + 1] == "10"
        assert args[args.index("--ignorefile") + 1] == "/config/trivyignore.yaml"
        assert "--show-suppressed" in args
    # The whole report, and the SBOM made from it, are never filtered.
    for args in scans:
        if "--exit-code" not in args:
            assert args[args.index("--ignorefile") + 1] == ""
            assert "--severity" not in args
            assert "--ignore-unfixed" not in args


def test_a_fixable_high_or_critical_vulnerability_fails_the_check(tmp_path: Path) -> None:
    out = tmp_path / "out"
    run = _run(tmp_path, str(out), fake={"FAKE_FIXABLE": "postgres:18.7"})
    assert run.returncode == EXIT_FOUND, run.output
    summary = _summary(run.output)
    postgres = next(target for kind, target in _list() if "postgres:18.7" in target)
    name = _name("image", postgres)
    assert summary[f"image {postgres}"] == (
        f"2 fixable HIGH or CRITICAL, 0 ignored (see {name}.fixable.txt)"
    )
    others = {line for key, line in summary.items() if "postgres:18.7" not in key}
    assert others == {CLEAN}
    assert len((out / f"{name}.fixable.txt").read_text().splitlines()) == 2
    assert "1 of " in run.output.splitlines()[-1]


def test_a_target_that_cannot_be_scanned_fails_the_check_and_the_others_still_run(
    tmp_path: Path,
) -> None:
    run = _run(tmp_path, str(tmp_path / "out"), fake={"FAKE_FAIL": "/scan/python"})
    assert run.returncode == EXIT_NOT_SCANNED, run.output
    summary = _summary(run.output)
    assert summary["lockfile uv.lock"] == "not scanned (see the messages above)"
    assert len(summary) == len(_list())
    assert list(summary.values()).count(CLEAN) == len(summary) - 1


def test_not_scanned_wins_over_found(tmp_path: Path) -> None:
    fake = {"FAKE_FAIL": "/scan/web", "FAKE_FIXABLE": "nginx"}
    run = _run(tmp_path, str(tmp_path / "out"), fake=fake)
    assert run.returncode == EXIT_NOT_SCANNED, run.output


def test_a_failed_database_download_scans_nothing(tmp_path: Path) -> None:
    run = _run(tmp_path, str(tmp_path / "out"), fake={"FAKE_DB_FAIL": "yes"})
    assert run.returncode == EXIT_NOT_SCANNED, run.output
    assert len(_runs(run)) == 1
    assert "release-check: the vulnerability databases could not be downloaded" in run.output


# --- Accepted findings: deploy/trivyignore.yaml ------------------------------------------------

EXIT_IGNORES_REFUSED: Final = 4
EXIT_IGNORE_EXPIRED: Final = 5
_STATEMENT: Final = '    statement: "not reachable here; accepted by A. Releaser on 2026-11-30"\n'


def test_the_committed_ignore_file_accepts_nothing_and_says_how_to_accept() -> None:
    text = IGNORES.read_text(encoding="utf-8")
    assert yaml.safe_load(text) == {"vulnerabilities": []}
    header = " ".join(line.lstrip("# ") for line in text.splitlines() if line.startswith("#"))
    for needed in ("statement", "expired_at", "accepted by", "15 days for CRITICAL", "30 days"):
        assert needed in header, needed


def test_an_entry_accepts_a_finding_in_the_gate_only(tmp_path: Path) -> None:
    script = _repository(
        tmp_path,
        f"vulnerabilities:\n  - id: CVE-0000-0001\n{_STATEMENT}    expired_at: 2999-12-31\n",
    )
    out = tmp_path / "out"
    run = _run(tmp_path, str(out), fake={"FAKE_FIXABLE": "nginx"}, script=script)
    assert run.returncode == EXIT_FOUND, run.output
    nginx = next(target for kind, target in _list() if "nginx" in target)
    name = _name("image", nginx)
    assert _summary(run.output)[f"image {nginx}"] == (
        f"1 fixable HIGH or CRITICAL, 1 ignored (see {name}.fixable.txt, {name}.ignored.txt)"
    )
    assert (out / f"{name}.fixable.txt").read_text().startswith("CRITICAL CVE-0000-0002 ")
    ignored = (out / f"{name}.ignored.txt").read_text().splitlines()
    assert len(ignored) == 1
    assert ignored[0].startswith("ignored HIGH CVE-0000-0001 ")
    # Only the gate was given the file; the whole report and the SBOM were not.
    for call in _runs(run):
        docker = _docker_run(call)
        given = any(m.endswith(":/config/trivyignore.yaml:ro") for m in docker.mounts)
        assert given == ("--exit-code" in docker.trivy)
        assert given == ("/config/trivyignore.yaml" in docker.trivy)


def test_findings_all_accepted_pass_the_check_and_are_counted(tmp_path: Path) -> None:
    entries = "".join(
        f"  - id: {vuln}\n{_STATEMENT}    expired_at: 2999-12-31\n    purls:\n"
        '      - "pkg:generic/somepkg"\n'
        for vuln in ("CVE-0000-0001", "CVE-0000-0002")
    )
    script = _repository(tmp_path, "# accepted\nvulnerabilities:\n" + entries)
    run = _run(tmp_path, str(tmp_path / "out"), fake={"FAKE_FIXABLE": "nginx"}, script=script)
    assert run.returncode == 0, run.output
    nginx = next(target for kind, target in _list() if "nginx" in target)
    name = _name("image", nginx)
    assert _summary(run.output)[f"image {nginx}"] == (
        f"0 fixable HIGH or CRITICAL, 2 ignored (see {name}.ignored.txt)"
    )


@pytest.mark.parametrize(
    "ignores",
    [
        "vulnerabilities:\n  - id: CVE-0000-0001\n    expired_at: 2999-12-31\n",
        f"vulnerabilities:\n  - id: CVE-0000-0001\n{_STATEMENT}",
        'vulnerabilities:\n  - id: CVE-0000-0001\n    statement: ""\n    expired_at: 2999-12-31\n',
        "vulnerabilities:\n  - id: CVE-0000-0001\n    statement: >\n      folded\n"
        "    expired_at: 2999-12-31\n",
        f"vulnerabilities:\n  - id: CVE-0000-0001\n{_STATEMENT}    expired_at: 2999-02-30\n",
        f"vulnerabilities:\n  - id: CVE-0000-0001\n{_STATEMENT}    expired_at: soon\n",
        f"vulnerabilities: []\n  - id: CVE-0000-0001\n{_STATEMENT}    expired_at: 2999-12-31\n",
        f"secrets:\n  - id: CVE-0000-0001\n{_STATEMENT}    expired_at: 2999-12-31\n",
        f"vulnerabilities:\n- id: CVE-0000-0001\n{_STATEMENT}    expired_at: 2999-12-31\n",
    ],
    ids=[
        "no statement",
        "no expiry",
        "empty statement",
        "statement on other lines",
        "no such day",
        "not a date",
        "entry after an empty list",
        "not vulnerabilities",
        "another indentation",
    ],
)
def test_an_ignore_file_out_of_shape_is_refused_before_anything(
    tmp_path: Path, ignores: str
) -> None:
    script = _repository(tmp_path, ignores)
    out = tmp_path / "out"
    run = _run(tmp_path, str(out), script=script)
    assert run.returncode == EXIT_IGNORES_REFUSED, run.output
    assert run.calls == []
    assert "trivyignore.yaml" in run.output
    assert not out.exists()


RUNBOOK: Final = ROOT / "docs" / "operations" / "runbook.md"


def _skeleton_command() -> str:
    """The runbook's one-liner that turns `<name>.fixable.txt` ($f) into ignore entries."""
    lines = RUNBOOK.read_text(encoding="utf-8").splitlines()
    (command,) = [line for line in lines if line.startswith("awk ") and "statement" in line]
    return command


def test_the_runbooks_skeleton_is_refused_until_filled_in_and_then_accepts(
    tmp_path: Path,
) -> None:
    first = tmp_path / "first"
    first.mkdir()
    run = _run(first, str(first / "out"), fake={"FAKE_FIXABLE": "nginx"})
    assert run.returncode == EXIT_FOUND, run.output
    nginx = next(target for kind, target in _list() if "nginx" in target)
    fixable = first / "out" / f"{_name('image', nginx)}.fixable.txt"
    made = subprocess.run(
        ["bash", "-c", f'f="$1"\n{_skeleton_command()}', "bash", str(fixable)],
        capture_output=True, text=True, timeout=30, check=True,
    )  # fmt: skip
    skeleton = made.stdout
    assert re.findall(r"^  - id: (\S+)$", skeleton, re.M) == ["CVE-0000-0001", "CVE-0000-0002"]
    for line in fixable.read_text().splitlines():
        assert f"  # {line}\n" in skeleton

    unfilled = tmp_path / "unfilled"
    unfilled.mkdir()
    script = _repository(unfilled, "vulnerabilities:\n" + skeleton)
    run = _run(unfilled, str(unfilled / "out"), fake={"FAKE_FIXABLE": "nginx"}, script=script)
    assert run.returncode == EXIT_IGNORES_REFUSED, run.output

    filled = tmp_path / "filled"
    filled.mkdir()
    entries = skeleton.replace('    statement: ""\n', _STATEMENT).replace(
        "    expired_at:\n", "    expired_at: 2999-12-31\n"
    )
    script = _repository(filled, "vulnerabilities:\n" + entries)
    run = _run(filled, str(filled / "out"), fake={"FAKE_FIXABLE": "nginx"}, script=script)
    assert run.returncode == 0, run.output


def test_a_missing_ignore_file_is_refused(tmp_path: Path) -> None:
    script = _repository(tmp_path, "")
    (script.parent / "trivyignore.yaml").unlink()
    run = _run(tmp_path, str(tmp_path / "out"), script=script)
    assert run.returncode == EXIT_IGNORES_REFUSED, run.output
    assert run.calls == []


def test_an_expired_entry_fails_the_check_before_anything(tmp_path: Path) -> None:
    script = _repository(
        tmp_path,
        f"vulnerabilities:\n  - id: CVE-0000-0001\n{_STATEMENT}    expired_at: 2026-01-01\n"
        f"  - id: CVE-0000-0002\n{_STATEMENT}    expired_at: 2999-12-31\n",
    )
    run = _run(tmp_path, str(tmp_path / "out"), script=script)
    assert run.returncode == EXIT_IGNORE_EXPIRED, run.output
    assert run.calls == []
    assert "entry CVE-0000-0001 expired on 2026-01-01" in run.output


# --- The real scanner -------------------------------------------------------------------------


def _bom(path: Path) -> dict[str, Any]:
    bom: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return bom


@pytest.mark.integration
def test_the_release_check_on_this_repository(tmp_path: Path) -> None:
    """Downloads Trivy's databases into a fresh cache, removed afterwards (about 3.3 GB on
    2026-11-30), or into OPENIT_TEST_RELEASE_CHECK_CACHE, kept; reads every pinned image
    from its registry. The vLLM image is about 10 GB compressed: about 12 of the run's 14
    minutes on 2026-11-30. Nothing is pulled into the Docker daemon but Trivy's image."""
    if (reason := docker_unreachable()) is not None:
        pytest.skip(f"no Docker daemon: {reason}")
    kept = os.environ.get("OPENIT_TEST_RELEASE_CHECK_CACHE")
    cache = Path(kept) if kept else tmp_path / "cache"
    try:
        _check_this_repository(tmp_path / "out", cache, tmp_path)
    finally:
        if not kept:
            shutil.rmtree(cache, ignore_errors=True)


def _check_this_repository(out: Path, cache: Path, home: Path) -> None:
    before = _containers()
    status = _git_status()
    result = subprocess.run(
        [str(SCRIPT), str(out)],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        timeout=7200,
        check=False,
        env={
            "PATH": os.environ["PATH"],
            "HOME": str(home),
            "OPENIT_RELEASE_CHECK_CACHE": str(cache),
        },
    )
    print(result.stdout[-20000:])
    # Today's findings are the check's result, not the test's: both 0 and 1 are a run.
    assert result.returncode in (0, EXIT_FOUND), result.stdout[-5000:]
    assert _containers() == before, "every scanner container was removed"
    summary = _summary(result.stdout)
    targets = _list()
    assert set(summary) == {f"{kind} {target}" for kind, target in targets}
    for kind, target in targets:
        name = _name(kind, target)
        bom = _bom(out / f"{name}.cdx.json")
        assert bom["bomFormat"] == "CycloneDX"
        assert bom.get("components"), f"{target}: the SBOM lists components"
        report = json.loads((out / f"{name}.json").read_text(encoding="utf-8"))
        assert report["ArtifactName"]
        fixable = (out / f"{name}.fixable.txt").read_text(encoding="utf-8").splitlines()
        assert summary[f"{kind} {target}"].startswith(f"{len(fixable)} fixable HIGH or CRITICAL")
    assert (result.returncode == EXIT_FOUND) == any(
        not line.startswith("0 ") for line in summary.values()
    )
    # The databases are in the cache the operator can delete; nothing else was written.
    assert (cache / "db" / "trivy.db").is_file()
    assert (cache / "java-db" / "trivy-java.db").is_file()
    assert _git_status() == status


def _containers() -> list[str]:
    """The containers of the scanner's image, running or stopped."""
    listed = subprocess.run(
        ["docker", "ps", "-aq", "--filter", f"ancestor={_trivy_image()}"],
        capture_output=True,
        text=True,
        timeout=60,
        check=True,
    )
    return listed.stdout.split()


def _git_status() -> str:
    status = subprocess.run(
        ["git", "status", "--porcelain"], cwd=ROOT, capture_output=True, text=True, check=True
    )
    return status.stdout
