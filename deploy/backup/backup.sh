#!/bin/bash
# The daily backup of both databases (Q27), run by the service `backup` in the PostgreSQL
# image, as root:
#
#   backup.sh schedule   one round a day at OPENIT_BACKUP_TIME (HH:MM, Korean time)
#   backup.sh now        one round at once; prints the round's name
#
# A round is /backups/<YYYYMMDD-HHMMSS>/ (Korean time) with openit.dump and keycloak.dump,
# `pg_dump -Fc` of each database. It is written as /backups/.<name>.partial and renamed
# only when both dumps are complete and pg_restore reads them, so a failed or interrupted
# round never has a round's name. After a successful round, rounds whose names are more
# than 14 days old are removed, but never the newest, and so is what an interrupted round
# left; nothing else in /backups is touched. Folders are 0700 and files 0600, root's.
#
# pg_dump reads its server, account and password from PGHOST, PGUSER and PGPASSWORD, set
# by compose: the password is in no command line and no log. Nothing waits for ever: the
# connection (PGCONNECT_TIMEOUT), a table's lock (10 minutes) and each whole dump
# (OPENIT_BACKUP_DUMP_TIMEOUT) are bounded, and a round that finds another one running
# waits LOCK_WAIT_S seconds for it, then gives up.
#
# Sourced (the tests), it only defines its functions.
set -euo pipefail
export TZ=Asia/Seoul LC_ALL=C
umask 077

readonly BACKUPS=/backups
readonly KEEP_DAYS=14
readonly LOCK_WAIT_S=10
readonly DATABASES=(openit keycloak)
readonly ROUND_GLOB='[0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9]-[0-9][0-9][0-9][0-9][0-9][0-9]'
# There while the last round failed: the service's healthcheck reports it unhealthy.
readonly FAILED=/tmp/openit-backup.failed
# The round being written, until it has its name; then its name, and what it is doing.
partial=
complete=
step=

fail() {
    echo "backup: $*" >&2
    return 1
}

# OPENIT_BACKUP_TIME: HH:MM from 00:00 to 23:59.
check_time() {
    [[ $1 =~ ^([01][0-9]|2[0-3]):[0-5][0-9]$ ]] ||
        fail "OPENIT_BACKUP_TIME must be a time of day as HH:MM (00:00 to 23:59), not '$1'"
}

# OPENIT_BACKUP_DIR, as compose read it: the host directory mounted on /backups.
check_dir() {
    [[ $1 == /* ]] ||
        fail "OPENIT_BACKUP_DIR must be an absolute path (starting with /), not '$1'"
}

# OPENIT_BACKUP_DUMP_TIMEOUT: a whole number above 0, and s, m, h or d (seconds without).
check_dump_timeout() {
    [[ $1 =~ ^[1-9][0-9]*[smhd]?$ ]] ||
        fail "OPENIT_BACKUP_DUMP_TIMEOUT must be a whole number above 0 with s, m, h or d (for example 1h), not '$1'"
}

# The first time after the epoch second $1 that is $2 (HH:MM) in Korean time, in epoch
# seconds. Never $1 itself: after a round that took no time, the next is tomorrow's.
next_run() {
    local now=$1 at=$2 day target
    day=$(date -d "@$now" +%F)
    target=$(date -d "$day $at" +%s)
    if ((target <= now)); then
        # Tomorrow, from noon today: no clock change is near noon.
        day=$(date -d "@$(($(date -d "$day 12:00" +%s) + 86400))" +%F)
        target=$(date -d "$day $at" +%s)
    fi
    echo "$target"
}

check_round_settings() {
    [[ -f /usr/share/zoneinfo/$TZ ]] || fail "the time zone $TZ is not in this image"
    check_dir "${OPENIT_BACKUP_DIR:-}"
    [[ -d $BACKUPS && ! -L $BACKUPS ]] ||
        fail "$BACKUPS is not a directory: OPENIT_BACKUP_DIR must name a directory"
    [[ -n ${PGPASSWORD:-} ]] || fail "no PostgreSQL password (OPENIT_POSTGRES_PASSWORD)"
    check_dump_timeout "${OPENIT_BACKUP_DUMP_TIMEOUT:-}"
}

# Removes rounds older than KEEP_DAYS by their names, and what interrupted rounds left.
# Never the newest round, nor the one just made, whatever the clock says. Run under the
# lock, after a successful round; fails when something could not be removed.
remove_old() {
    local cutoff entry name newest= failed=0
    cutoff=$(date -d "@$(($(date +%s) - KEEP_DAYS * 86400))" +%Y%m%d-%H%M%S)
    for entry in "$BACKUPS"/$ROUND_GLOB; do # in order of name
        if [[ -d $entry && ! -L $entry ]]; then
            newest=${entry##*/}
        fi
    done
    for entry in "$BACKUPS"/$ROUND_GLOB "$BACKUPS"/.$ROUND_GLOB.partial; do
        [[ -d $entry && ! -L $entry ]] || continue
        name=${entry##*/}
        [[ $name != "$newest" && $name != "$complete" ]] || continue
        if [[ $name == .* || $name < $cutoff ]]; then
            if rm -rf -- "$entry"; then
                echo "backup: removed $name" >&2
            else
                echo "backup: could not remove $name" >&2
                failed=1
            fi
        fi
    done
    return "$failed"
}

# Ends the round after a dump that failed ($1: its status) of the database $2.
dump_failed() {
    if (($1 == 124 || $1 == 137)); then
        fail "the dump of $2 did not end within OPENIT_BACKUP_DUMP_TIMEOUT ($OPENIT_BACKUP_DUMP_TIMEOUT)"
    fi
    fail "the dump of $2 failed"
}

# What a round leaves when it ends: the partial round removed, and FAILED unless it
# succeeded.
end_round() {
    local status=$? left=
    if [[ -n $partial ]]; then
        rm -rf -- "$partial"
        left=" and left no round"
    fi
    if ((status != 0)); then
        touch "$FAILED"
        if [[ -n $complete ]]; then
            echo "backup: round $complete is complete, but $step failed" >&2
        else
            echo "backup: the round failed$left" >&2
        fi
    fi
}

# One round. Prints its name on standard output; everything else goes to standard error.
# Ends the script on any failure (set -e): call it from nowhere but `now`.
round() {
    local lock name database
    trap end_round EXIT
    trap 'exit 143' TERM INT
    check_round_settings
    # One round at a time, also from another container on the same directory.
    exec {lock}<"$BACKUPS"
    if ! flock --wait "$LOCK_WAIT_S" "$lock"; then
        trap - EXIT # no round failed
        echo "backup: another round is running; this one did nothing" >&2
        exit 75
    fi
    name=$(date +%Y%m%d-%H%M%S)
    while [[ -e $BACKUPS/$name ]]; do # a round already started this second
        sleep 1
        name=$(date +%Y%m%d-%H%M%S)
    done
    partial=$BACKUPS/.$name.partial
    mkdir -m 700 -- "$partial"
    for database in "${DATABASES[@]}"; do
        timeout --kill-after=30s "$OPENIT_BACKUP_DUMP_TIMEOUT" \
            pg_dump --no-password --lock-wait-timeout=10min --format=custom \
            --dbname="$database" --file="$partial/$database.dump" ||
            dump_failed "$?" "$database"
        pg_restore --list "$partial/$database.dump" >/dev/null
        chmod 600 -- "$partial/$database.dump"
    done
    sync -- "$partial"/*.dump "$partial"
    mv -T -- "$partial" "$BACKUPS/$name"
    partial=
    complete=$name
    step="writing it to disk"
    sync -- "$BACKUPS"
    echo "backup: round $name complete" >&2
    echo "$name"
    step="removing old rounds"
    remove_old
    rm -f "$FAILED"
}

# Runs `now` as its own process at each OPENIT_BACKUP_TIME, so a failed round ends that
# round only.
schedule() {
    local at=${OPENIT_BACKUP_TIME:-} next now
    check_time "$at"
    check_round_settings
    trap 'exit 143' TERM INT
    while true; do
        next=$(next_run "$(date +%s)" "$at")
        echo "backup: next round at $(date -d "@$next" '+%Y-%m-%d %H:%M %Z')"
        # In steps, so a suspended or corrected clock does not make the round late.
        while now=$(date +%s) && ((now < next)); do
            sleep $((next - now > 60 ? 60 : next - now)) &
            wait $! # so a stop is not held up by the sleep
        done
        "$BASH" "${BASH_SOURCE[0]}" now >/dev/null || true
    done
}

main() {
    case ${1:-} in
    schedule) schedule ;;
    now) round ;;
    *) fail "usage: backup.sh schedule|now" ;;
    esac
}

if [[ ${BASH_SOURCE[0]} == "$0" ]]; then
    main "$@"
fi
