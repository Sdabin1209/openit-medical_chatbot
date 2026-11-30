#!/bin/bash
# Restores both databases from one backup round (Q27): the app's (openit) and Keycloak's
# (keycloak), to the same round, so the API keys' clients and their rows agree again.
#
#   deploy/restore.sh <round> [--yes]
#
# <round> is the name of a folder in OPENIT_BACKUP_DIR, YYYYMMDD-HHMMSS (deploy/backup/
# backup.sh). It works on the install of the repository it is in, wherever it is run from:
# compose.yaml and .env at the repository root, as for the update command.
#
# 1. It checks the round, in a new container of the backup service (the rounds are
#    root's): both dumps there, each a whole dump of its own database. Nothing has been
#    stopped yet.
# 2. It shows the round and the two databases. Without --yes it asks, and goes on only on
#    "yes"; with no terminal to ask on, it refuses.
# 3. It stops the proxy (no request comes in), the app, Keycloak and the backup service (no
#    round is taken of a database half-restored), in that order.
# 4. In a new container of the backup service (the same pinned PostgreSQL image; the
#    administrator password only in its environment, from compose): it closes both
#    databases to new connections and refuses, dropping nothing, while any client is
#    still connected; it drops them, makes them again with their owners and init.sh's
#    privileges, and restores each with pg_restore as its owner, in one transaction.
# 5. It starts the bundle with the update command and prints `openit-admin keys sweep`, the
#    key clients that no row names: compare them with the Keycloak admin console before
#    any `keys sweep --delete` (Q93). It never deletes them.
#
# Exit status:
#   0  restored; the bundle started again; the key clients listed
#   2  wrong arguments, or <round> is not a round's name: nothing was changed
#   3  no such round, it is not complete, or it could not be checked: nothing was changed
#   4  not confirmed (an answer other than "yes", or no terminal and no --yes): nothing
#      was changed
#   5  stopped before any database was dropped (a client still connected, PostgreSQL not
#      answering, a stop that failed): no database was touched; the bundle was started again
#   6  failed after the restore began: the databases may be empty or partial; the proxy,
#      the app, Keycloak and the backup service stay stopped. Run it again.
#   7  both databases were restored, but starting the bundle or listing the keys failed
set -euo pipefail
export LC_ALL=C

readonly ROUND_PATTERN='^[0-9]{8}-[0-9]{6}$'
readonly STOPPED=(proxy app keycloak backup)
round=
stage=start

usage() {
    echo "usage: deploy/restore.sh <round> [--yes]" >&2
    echo "  <round>: the name of a folder in OPENIT_BACKUP_DIR, YYYYMMDD-HHMMSS" >&2
    exit 2
}

# docker compose on the install; never reading this script's standard input, which is
# the operator's answer.
compose() {
    docker compose "$@" </dev/null
}

# --- Run in the backup service's image, as root, with PGHOST, PGUSER and PGPASSWORD -------

# Whether /backups/$1 is a complete round: prints one line per dump. Exit 3 when not.
check_round() {
    local dir=/backups/$1 database dump header size made
    if [[ ! -d $dir || -L $dir ]]; then
        echo "restore: there is no round $1 in OPENIT_BACKUP_DIR; nothing was changed" >&2
        exit 3
    fi
    for database in openit keycloak; do
        dump=$dir/$database.dump
        if [[ ! -f $dump || -L $dump ]]; then
            echo "restore: round $1 has no $database.dump: it is not complete; nothing was changed" >&2
            exit 3
        fi
        if ! header=$(pg_restore --list "$dump" 2>&1); then
            echo "restore: round $1: pg_restore cannot read $database.dump; nothing was changed" >&2
            exit 3
        fi
        if ! grep -qx ";[[:space:]]*dbname: $database" <<<"$header"; then
            echo "restore: round $1: $database.dump is not a dump of $database; nothing was changed" >&2
            exit 3
        fi
        # --list reads only the table of contents: reading every row finds a cut-short file.
        if ! pg_restore --file=/dev/null "$dump" 2>/dev/null; then
            echo "restore: round $1: $database.dump is cut short or damaged; nothing was changed" >&2
            exit 3
        fi
        size=$(stat -c %s "$dump")
        made=$(sed -n 's/^;[[:space:]]*Archive created at //p' <<<"$header")
        echo "$database.dump $size bytes, made $made"
    done
}

# Replaces both databases with round $1. Exit 5 while no database has been dropped (and
# then they are open again as before), 6 after.
restore_databases() {
    local dir=/backups/$1 database clients tries
    local -a sql=(psql --no-password --no-psqlrc --quiet -v ON_ERROR_STOP=1 --dbname=postgres)
    dropping=no
    trap 'restore_ended' EXIT
    trap 'exit 143' TERM INT
    for tries in $(seq 30); do
        pg_isready --quiet && break
        ((tries < 30)) || {
            echo "restore: PostgreSQL does not answer" >&2
            exit 1
        }
        sleep 2
    done
    # The round again, now that no backup round can run.
    for database in openit keycloak; do
        pg_restore --list "$dir/$database.dump" >/dev/null
    done
    echo "restore: closing the databases openit and keycloak to new connections"
    "${sql[@]}" <<'SQL'
SELECT format('ALTER DATABASE %I WITH ALLOW_CONNECTIONS false', datname)
FROM pg_database WHERE datname IN ('openit', 'keycloak') \gexec
SQL
    # A stopped service's connections end as its container stops; wait a little for them.
    for tries in $(seq 15); do
        clients=$("${sql[@]}" -At <<'SQL'
SELECT usename || ' to ' || datname || coalesce(' (' || nullif(application_name, '') || ')', '')
FROM pg_stat_activity
WHERE datname IN ('openit', 'keycloak') AND backend_type = 'client backend'
SQL
        )
        [[ -n $clients ]] || break
        if ((tries == 15)); then
            echo "restore: still connected to the databases:" >&2
            sed 's/^/  /' <<<"$clients" >&2
            echo "restore: end these connections (or stop what holds them), then run it again" >&2
            exit 1
        fi
        sleep 1
    done
    dropping=yes
    echo "restore: dropping the databases openit and keycloak and making them again"
    # As deploy/postgres/init.sh makes them; the REVOKE right away, as postgres's
    # healthcheck takes it for a finished install.
    "${sql[@]}" <<'SQL'
DROP DATABASE IF EXISTS openit;
DROP DATABASE IF EXISTS keycloak;
CREATE DATABASE openit OWNER openit;
CREATE DATABASE keycloak OWNER keycloak;
REVOKE CONNECT, TEMPORARY ON DATABASE openit, keycloak FROM PUBLIC;
SQL
    for database in openit keycloak; do
        echo "restore: restoring $database from round $1"
        # As the database's owner, as the app and Keycloak made everything in it: what it
        # makes is the owner's, and the dump can do nothing the owner could not.
        pg_restore --no-password --exit-on-error --single-transaction \
            --no-owner --role="$database" --dbname="$database" "$dir/$database.dump"
    done
    echo "restore: both databases are as they were at round $1"
}

restore_ended() {
    local status=$?
    trap - EXIT
    ((status != 0)) || exit 0
    if [[ $dropping == no ]]; then
        psql --no-password --no-psqlrc --quiet --dbname=postgres >/dev/null 2>&1 <<'SQL' || true
SELECT format('ALTER DATABASE %I WITH ALLOW_CONNECTIONS true', datname)
FROM pg_database WHERE datname IN ('openit', 'keycloak') \gexec
SQL
        exit 5
    fi
    exit 6
}

# Runs one of the functions above in a new container of the backup service: its image,
# its environment (the password among it) and its /backups.
in_backup_image() {
    compose run --rm --no-deps -T --entrypoint bash backup -c \
        "set -euo pipefail; export LC_ALL=C TZ=Asia/Seoul; $(declare -f check_round restore_databases restore_ended)"$'\n''"$0" "$@"' \
        "$@"
}

# --- On the host --------------------------------------------------------------------------

bring_back() {
    echo "Starting the bundle: docker compose up -d --build --force-recreate"
    compose up -d --build --force-recreate
}

on_exit() {
    local status=$?
    trap - EXIT
    ((status != 0)) || exit 0
    case $stage in
    stopping)
        echo "restore: stopping the services failed; no database was touched" >&2
        bring_back || echo "restore: starting the bundle failed too: run docker compose up -d --build --force-recreate" >&2
        exit 5
        ;;
    restoring)
        echo "restore: the restore failed after it began: the databases openit and keycloak may now be empty or partial." >&2
        echo "restore: the proxy, the app, Keycloak and the backup service stay stopped. Run deploy/restore.sh $round --yes again (or name another round)." >&2
        exit 6
        ;;
    refused)
        echo "restore: starting the bundle again failed: run docker compose up -d --build --force-recreate" >&2
        exit 5
        ;;
    starting)
        echo "restore: both databases were restored from round $round, but starting the bundle failed." >&2
        echo "restore: run docker compose up -d --build --force-recreate, then docker compose exec app openit-admin keys sweep" >&2
        exit 7
        ;;
    listing)
        echo "restore: both databases were restored from round $round and the bundle started, but listing the key clients failed." >&2
        echo "restore: run docker compose exec app openit-admin keys sweep" >&2
        exit 7
        ;;
    esac
    exit "$status"
}

main() {
    local yes=no named=no arg shown answer service status
    for arg in "$@"; do
        case $arg in
        --yes)
            [[ $yes == no ]] || usage
            yes=yes
            ;;
        -*) usage ;;
        *)
            [[ $named == no ]] || usage
            named=yes
            round=$arg
            ;;
        esac
    done
    [[ $named == yes ]] || usage
    if [[ ! $round =~ $ROUND_PATTERN ]]; then
        echo "restore: '$round' is not a round's name (YYYYMMDD-HHMMSS, a folder in OPENIT_BACKUP_DIR)" >&2
        exit 2
    fi
    cd "$(dirname "${BASH_SOURCE[0]}")/.."
    trap on_exit EXIT
    trap 'exit 130' INT
    trap 'exit 143' TERM

    if shown=$(in_backup_image check_round "$round"); then
        status=0
    else
        status=$?
    fi
    if ((status != 0)); then
        # 3: check_round said why.
        ((status == 3)) || echo "restore: round $round could not be checked; nothing was changed" >&2
        exit 3
    fi
    echo "Round $round in OPENIT_BACKUP_DIR:"
    sed 's/^/  /' <<<"$shown"
    echo "It replaces, in the install in $PWD, the databases"
    echo "  openit    the app's: questionnaires, answers, logins and API keys"
    echo "  keycloak  Keycloak's: accounts, sessions and the API keys' clients"
    echo "with what they held at that round; everything written since is lost. The proxy,"
    echo "the app, Keycloak and the backup service stop until it is done."
    if [[ $yes == no ]]; then
        if [[ ! -t 0 ]]; then
            echo "restore: no terminal to ask on; nothing was changed. Add --yes to restore without asking." >&2
            exit 4
        fi
        printf 'Type yes to restore: '
        read -r answer || answer=
        if [[ $answer != yes ]]; then
            echo "restore: not confirmed; nothing was changed" >&2
            exit 4
        fi
    fi

    stage=stopping
    for service in "${STOPPED[@]}"; do
        echo "Stopping $service"
        compose stop "$service"
    done

    stage=restoring
    if in_backup_image restore_databases "$round"; then
        status=0
    else
        status=$?
    fi
    if ((status == 5)); then
        stage=refused
        echo "restore: nothing was restored; no database was touched" >&2
        bring_back
        exit 5
    fi
    ((status == 0)) || exit "$status"

    stage=starting
    bring_back
    stage=listing
    echo "Key clients at Keycloak that no database row names (openit-admin keys sweep, listing only):"
    compose exec -T app openit-admin keys sweep
    stage=done
    echo "Restored round $round. Compare the list with the Keycloak admin console before any keys sweep --delete."
}

main "$@"
