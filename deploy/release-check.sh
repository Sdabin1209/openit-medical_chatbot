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
#     Images that only the tests start (tests/support: Keycloak, PostgreSQL, Playwright)
#     are not checked: they never run in an install, and are not pinned by digest.
#
# Accepted findings: deploy/trivyignore.yaml, Trivy's own YAML ignore file, read by the
# gate only (the whole report and the SBOM are never filtered). It is checked before
# anything runs: every entry needs a `statement` (the reason and who accepted it) and an
# `expired_at`; a missing one is refused (exit 4), an entry whose day has come fails the
# check (exit 5). Its header says how an entry is written. Each target's line counts the
# findings an entry accepted, and <name>.ignored.txt lists them.
#
# For each target, in <output dir> (new, or empty):
#   <name>.json          Trivy's whole report: every package, every known vulnerability
#   <name>.cdx.json      the SBOM, CycloneDX, made from that report
#   <name>.fixable.txt   the HIGH or CRITICAL vulnerabilities that have a fixed version
#   <name>.ignored.txt   those of them deploy/trivyignore.yaml accepts, with the reason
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
# The scan cache grows with each new image digest: delete the directory, or run
# `trivy clean --scan-cache` with it. Run one check at a time per cache: Trivy's cache is
# a BoltDB file that one process holds, and this script does not guard against a second.
# Needs bash 4.4 or later.
#
# Exit status:
#   0  every target checked; none has a fixable HIGH or CRITICAL vulnerability
#   1  every target checked; at least one has (see its line and <name>.fixable.txt)
#   2  wrong arguments, or <output dir> is not a new or empty directory: nothing ran
#   3  a database could not be downloaded, or a target could not be checked
#   4  deploy/trivyignore.yaml is refused (unreadable, or an entry without its reason or
#      expiry date): nothing ran
#   5  an entry of deploy/trivyignore.yaml has expired: nothing ran
set -euo pipefail
export LC_ALL=C
if ((BASH_VERSINFO[0] < 4 || (BASH_VERSINFO[0] == 4 && BASH_VERSINFO[1] < 4))); then
    echo "release-check: needs bash 4.4 or later" >&2
    exit 2
fi

readonly TRIVY_IMAGE=ghcr.io/aquasecurity/trivy:0.76.2@sha256:8f6bb947dbc528902e11f2f5be52f7b519f6a39d5d148f41166f2040499768fb
ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
readonly ROOT
# Each lockfile and the folder it is shown to the scanner in.
readonly LOCKFILES=(uv.lock:python web/package-lock.json:web)
readonly IGNORES=$ROOT/deploy/trivyignore.yaml
# The exit status Trivy gives when the gate finds something; its own errors are 1.
readonly FOUND=10
# One line per fixable HIGH or CRITICAL vulnerability (Trivy filters them): severity, ID,
# package, version, fixed versions, and the file it was found in (or the image's OS); then
# one line, `ignored ...` and the entry's statement, per one the ignore file accepted.
readonly TEMPLATE='{{- range . }}{{- $target := .Target }}{{- range .Vulnerabilities }}{{ .Severity }} {{ .VulnerabilityID }} {{ .PkgName }} {{ .InstalledVersion }} fixed in {{ .FixedVersion }} ({{ if .PkgPath }}{{ .PkgPath }}{{ else }}{{ $target }}{{ end }}){{ "\n" }}{{- end }}{{- range .ModifiedFindings }}{{- with .Finding }}ignored {{ .Severity }} {{ .VulnerabilityID }} {{ .PkgName }} {{ .InstalledVersion }} fixed in {{ .FixedVersion }} ({{ if .PkgPath }}{{ .PkgPath }}{{ else }}{{ $target }}{{ end }}){{ end }}: {{ .Statement }}{{ "\n" }}{{- end }}{{- end }}'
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

# Reads deploy/trivyignore.yaml in the one shape its header shows (one key per line) and
# refuses anything else; returns 4 when it is refused, 5 when an entry has expired.
check_ignores() {
    local line n=0 section= list= id= statement= expiry= today refused=0 expired=0
    today=$(date -u +%F)
    if [[ ! -f $IGNORES || ! -r $IGNORES ]]; then
        echo "release-check: $IGNORES: missing or unreadable" >&2
        return 4
    fi
    entry_done() {
        [[ -n $id ]] || return 0
        if [[ -z $statement || -z $expiry ]]; then
            echo "release-check: $IGNORES: entry $id needs a statement and an expired_at" >&2
            refused=1
        elif [[ $(date -u -d "$expiry" +%F 2>/dev/null) != "$expiry" ]]; then
            echo "release-check: $IGNORES: entry $id: expired_at $expiry is not a date" >&2
            refused=1
        elif [[ ! $expiry > $today ]]; then
            # Trivy stops applying an entry on its expired_at day (00:00 UTC).
            echo "release-check: $IGNORES: entry $id expired on $expiry" >&2
            expired=1
        fi
        id= statement= expiry= list=
    }
    while IFS= read -r line || [[ -n $line ]]; do
        n=$((n + 1))
        line=${line%$'\r'}
        if [[ $line =~ ^[[:space:]]*(#.*)?$ ]]; then
            continue
        elif [[ -z $section && $line =~ ^vulnerabilities:[[:space:]]*$ ]]; then
            section=entries
        elif [[ -z $section && $line =~ ^vulnerabilities:\ *\[\][[:space:]]*$ ]]; then
            section=none
        elif [[ $section == entries && $line =~ ^\ \ -\ id:\ *([^[:space:]#]+)[[:space:]]*$ ]]; then
            entry_done
            id=${BASH_REMATCH[1]}
        elif [[ -n $id && $line =~ ^\ \ \ \ statement:\ *(.*)$ ]]; then
            statement=${BASH_REMATCH[1]}
            [[ ! $statement =~ ^(\"\"|\'\'|[|>][-+]?|#.*)?[[:space:]]*$ ]] || statement=
            list=
        elif [[ -n $id && $line =~ ^\ \ \ \ expired_at:\ *([0-9]{4}-[0-9]{2}-[0-9]{2})[[:space:]]*$ ]]; then
            expiry=${BASH_REMATCH[1]}
            list=
        elif [[ -n $id && $line =~ ^\ \ \ \ (paths|purls):[[:space:]]*$ ]]; then
            list=yes
        elif [[ -n $list && $line =~ ^\ \ \ \ \ \ -\ .+$ ]]; then
            :
        else
            echo "release-check: $IGNORES: line $n is not in the shape the header shows" >&2
            refused=1
        fi
    done <"$IGNORES"
    entry_done
    ((refused == 0)) || return 4
    ((expired == 0)) || return 5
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
    local kind=$1 target=$2 name mounts=() scan subject rc fixable ignored see=()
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
    if ! in_trivy "${mounts[@]}" "${scan[@]}" --ignorefile "" --format json --list-all-pkgs \
            --output "/out/$name.json" "$subject" \
        || ! in_trivy convert --format cyclonedx --output "/out/$name.cdx.json" \
            "/out/$name.json"; then
        echo "release-check: $kind $target: not scanned (see the messages above)"
        return 3
    fi
    rc=0
    in_trivy "${mounts[@]}" -v "$IGNORES:/config/trivyignore.yaml:ro" "${scan[@]}" \
        --severity HIGH,CRITICAL --ignore-unfixed --exit-code "$FOUND" \
        --ignorefile /config/trivyignore.yaml --show-suppressed \
        --format template --template "$TEMPLATE" \
        --output "/out/$name.gate.txt" "$subject" || rc=$?
    if ((rc != 0 && rc != FOUND)) || [[ ! -f $out/$name.gate.txt ]]; then
        echo "release-check: $kind $target: not scanned (see the messages above)"
        return 3
    fi
    grep -v '^ignored ' "$out/$name.gate.txt" >"$out/$name.fixable.txt" || true
    grep '^ignored ' "$out/$name.gate.txt" >"$out/$name.ignored.txt" || true
    rm -f "$out/$name.gate.txt"
    fixable=$(grep -c . "$out/$name.fixable.txt" || true)
    ignored=$(grep -c . "$out/$name.ignored.txt" || true)
    ((fixable == 0)) || see+=("$name.fixable.txt")
    ((ignored == 0)) || see+=("$name.ignored.txt")
    local line="release-check: $kind $target: $fixable fixable HIGH or CRITICAL, $ignored ignored"
    case ${#see[@]} in
    0) echo "$line" ;;
    1) echo "$line (see ${see[0]})" ;;
    *) echo "$line (see ${see[0]}, ${see[1]})" ;;
    esac
    ((fixable == 0)) || return 1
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
rc=0
check_ignores || rc=$?
((rc == 0)) || exit "$rc"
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
