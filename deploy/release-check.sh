#!/bin/bash
# The release check (ASVS 15.1.2, 15.2.1): an SBOM and the known vulnerabilities of what
# the install runs, before each release.
#
#   deploy/release-check.sh <output dir>   check, writing the reports into <output dir>
#   deploy/release-check.sh --list         print the targets, run nothing
#
# One tool, Trivy (docs/research/compose-bundle.md section 2: the pin, the date checked
# and its own advisories), in its image pinned below, checks:
#   - uv.lock (dev dependencies too: they run on the machine that builds) and
#     web/package-lock.json, the app's locked dependencies;
#   - every image pinned (name:tag@sha256:...) in compose.yaml and the Dockerfile, read
#     from those two files each time, so a new pinned image is checked with no other list.
#     The app's own image is built from the Dockerfile's pinned images and the two
#     lockfiles. Images are read from their registries for linux/amd64, not from the
#     Docker daemon: the scanner gets no Docker socket (that would be root on this host).
#
# For each target, in <output dir> (new, or empty):
#   <name>.json          Trivy's whole report: every package, every known vulnerability
#   <name>.cdx.json      the SBOM, CycloneDX, made from that report
#   <name>.fixable.txt   the HIGH or CRITICAL vulnerabilities that have a fixed version
# and summary.txt (the summary lines printed at the end) and trivy-version.txt (Trivy's
# version and the dates of the vulnerability databases it used).
#
# Trivy's vulnerability databases are downloaded once at the start (from mirror.gcr.io,
# then ghcr.io) into OPENIT_RELEASE_CHECK_CACHE, by default
# ${XDG_CACHE_HOME:-~/.cache}/openit-release-check, together with its scan cache; delete
# that directory at any time. Nothing from the repository leaves this machine: the
# scanner sees only the two lockfiles (read-only), its cache and the output directory, no
# secret and no registry login of this machine; the version check, the usage data and the
# Maven lookups are off. It reaches only the databases' and the images' registries.
#
# Exit status:
#   0  every target checked; none has a fixable HIGH or CRITICAL vulnerability
#   1  every target checked; at least one has (see its line and <name>.fixable.txt)
#   2  wrong arguments, or <output dir> is not a new or empty directory: nothing ran
#   3  a database could not be downloaded, or a target could not be checked
set -euo pipefail
export LC_ALL=C

readonly TRIVY_IMAGE=ghcr.io/aquasecurity/trivy:0.76.2@sha256:8f6bb947dbc528902e11f2f5be52f7b519f6a39d5d148f41166f2040499768fb
ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
readonly ROOT
# Each lockfile and the folder it is shown to the scanner in.
readonly LOCKFILES=(uv.lock:python web/package-lock.json:web)
# The exit status Trivy gives when the gate finds something; its own errors are 1.
readonly FOUND=10
# One line per fixable HIGH or CRITICAL vulnerability (Trivy filters them): severity, ID,
# package, version, fixed versions, and the file it was found in (or the image's OS).
readonly TEMPLATE='{{- range . }}{{- $target := .Target }}{{- range .Vulnerabilities }}{{ .Severity }} {{ .VulnerabilityID }} {{ .PkgName }} {{ .InstalledVersion }} fixed in {{ .FixedVersion }} ({{ if .PkgPath }}{{ .PkgPath }}{{ else }}{{ $target }}{{ end }}){{ "\n" }}{{- end }}{{- end }}'
readonly PINNED="[^[:space:]\"'@]+:[^[:space:]\"'@]+@sha256:[0-9a-f]{64}"

usage() {
    echo "usage: deploy/release-check.sh <output dir> | --list" >&2
    exit 2
}

images() {
    grep -ohE "$PINNED" "$ROOT/compose.yaml" "$ROOT/Dockerfile" | awk '!seen[$0]++'
}

targets() {
    local entry
    for entry in "${LOCKFILES[@]}"; do
        echo "lockfile ${entry%%:*}"
    done
    images | sed 's/^/image /'
}

# The file name of a target's reports: its kind and name, without the digest.
report_name() {
    local kind=$1 target=$2
    echo "$kind-$(sed 's/[^A-Za-z0-9._-]/_/g' <<<"${target%%@*}")"
}

# Trivy in its pinned image, as this user; `-v` options first, then Trivy's arguments.
in_trivy() {
    local mounts=()
    while [[ ${1-} == -v ]]; do
        mounts+=("$1" "$2")
        shift 2
    done
    docker run --rm --user "$(id -u):$(id -g)" --security-opt no-new-privileges \
        -e HOME=/tmp -e TRIVY_DISABLE_TELEMETRY=true -e TRIVY_SKIP_VERSION_CHECK=true \
        -e TRIVY_NO_PROGRESS=true \
        -v "$cache:/cache" -v "$out:/out" "${mounts[@]}" \
        "$TRIVY_IMAGE" "$@"
}

# Checks one target; prints its summary line; returns 0 clean, 1 found, 3 not checked.
check() {
    local kind=$1 target=$2 name mounts=() scan subject rc
    name=$(report_name "$kind" "$target")
    local common=(--cache-dir /cache --skip-db-update --skip-java-db-update --offline-scan
        --scanners vuln --timeout 60m)
    if [[ $kind == lockfile ]]; then
        local entry folder
        for entry in "${LOCKFILES[@]}"; do
            [[ ${entry%%:*} == "$target" ]] && folder=${entry#*:}
        done
        mounts=(-v "$ROOT/$target:/scan/$folder/$(basename "$target"):ro")
        scan=(fs "${common[@]}" --include-dev-deps)
        subject=/scan/$folder
    else
        scan=(image "${common[@]}" --image-src remote --platform linux/amd64)
        subject=$target
    fi
    if ! in_trivy "${mounts[@]}" "${scan[@]}" --format json --list-all-pkgs \
            --output "/out/$name.json" "$subject" \
        || ! in_trivy convert --format cyclonedx --output "/out/$name.cdx.json" \
            "/out/$name.json"; then
        echo "release-check: $kind $target: not scanned (see the messages above)"
        return 3
    fi
    rc=0
    in_trivy "${mounts[@]}" "${scan[@]}" --severity HIGH,CRITICAL --ignore-unfixed \
        --exit-code "$FOUND" --format template --template "$TEMPLATE" \
        --output "/out/$name.fixable.txt" "$subject" || rc=$?
    if ((rc == 0)); then
        echo "release-check: $kind $target: 0 fixable HIGH or CRITICAL"
    elif ((rc == FOUND)); then
        echo "release-check: $kind $target: $(grep -c . "$out/$name.fixable.txt")" \
            "fixable HIGH or CRITICAL (see $name.fixable.txt)"
        return 1
    else
        echo "release-check: $kind $target: not scanned (see the messages above)"
        return 3
    fi
}

(($# == 1)) || usage
if [[ $1 == --list ]]; then
    targets
    exit 0
fi
[[ $1 != -* ]] || usage
out=$1
if [[ -e $out && ! -d $out ]] || [[ -d $out && -n $(ls -A "$out") ]]; then
    echo "release-check: $out is not a new or empty directory" >&2
    exit 2
fi
mkdir -p "$out"
out=$(cd "$out" && pwd)
cache=${OPENIT_RELEASE_CHECK_CACHE:-${XDG_CACHE_HOME:-$HOME/.cache}/openit-release-check}
mkdir -p "$cache"
cache=$(cd "$cache" && pwd)
readonly out cache

if ! in_trivy image --cache-dir /cache --download-db-only \
    || ! in_trivy image --cache-dir /cache --download-java-db-only \
    || ! in_trivy version --cache-dir /cache >"$out/trivy-version.txt"; then
    echo "release-check: the vulnerability databases could not be downloaded"
    exit 3
fi

total=0 found=0 failed=0
while read -r kind target; do
    rc=0
    check "$kind" "$target" | tee -a "$out/summary.txt" || rc=$?
    total=$((total + 1))
    ((rc != 1)) || found=$((found + 1))
    ((rc != 3)) || failed=$((failed + 1))
done < <(targets)

echo "release-check: $found of $total target(s) with fixable HIGH or CRITICAL," \
    "$failed not scanned; reports in $out" | tee -a "$out/summary.txt"
((failed == 0)) || exit 3
((found == 0)) || exit 1
