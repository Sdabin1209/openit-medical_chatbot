#!/bin/bash
# Restores both databases from one backup round (Q27): the app's (openit) and Keycloak's
# (keycloak), to the same round, so the API keys' clients and their rows agree again.
#
#   deploy/restore.sh <round> [--yes]
#
# <round> is the name of a folder in OPENIT_BACKUP_DIR, YYYYMMDD-HHMMSS (deploy/backup/
# backup.sh). It works on the install of the repository it is in, wherever it is run from:
# compose.yaml and .env at the repository root, as for the update command. It refuses to
# run while COMPOSE_PROJECT_NAME, COMPOSE_FILE or COMPOSE_ENV_FILES is set, which would
# point it at another install. Only the tests set OPENIT_RESTORE_TEST_COMPOSE_ENV=yes,
# which lets them through (tests/deploy/test_restore.py points it at a test install).
#
# 1. It checks the round, in a new container of the backup service (the rounds are
#    root's): both dumps there, each a whole dump of its own database. Nothing has been
#    stopped yet.
# 2. It shows the round, the install (its directory and compose project) and the two
#    databases. Without --yes it asks, and goes on only on "yes"; with no terminal to ask
#    on, it refuses.
# 3. It notes which of the proxy, the app, Keycloak and the backup service run, then stops
#    them in that order: the proxy first (no request comes in), the backup service too (no
#    round is taken of a database half-restored).
# 4. In a new container of the backup service (the same pinned PostgreSQL image; the
#    administrator password only in its environment, from compose), holding the lock
#    backup.sh takes on /backups, so a second restore or a backup round cannot overlap it:
#    it closes both databases to new connections and refuses, dropping nothing, while any
#    client is still connected; it drops them and makes them again with their owners,
#    init.sh's privileges and a connection limit of 0; it restores each with pg_restore as
#    its owner, in one transaction, and lifts the limit only when both are restored.
# 5. It starts the bundle with the update command and prints `openit-admin keys sweep`, the
#    key clients that no row names: compare them with the Keycloak admin console before
#    any `keys sweep --delete` (Q93). It never deletes them.
#
# Exit status:
#   0  restored; the bundle started again; the key clients listed
#   2  wrong arguments, <round> is not a round's name, or a COMPOSE_ setting is set:
#      nothing was changed
#   3  no such round, it is not complete, or it could not be checked: nothing was changed
#   4  not confirmed (an answer other than "yes", or no terminal and no --yes): nothing
#      was changed
#   5  stopped before this run dropped any database (another restore or round running, a
#      client still connected, PostgreSQL not answering, a stop that failed). It starts
#      again, as they were, only those of the four that were running; if none were (after
#      a failed restore), they stay stopped and the databases are as that restore left them
#   6  failed after the restore began: the databases may be empty or partial; the proxy,
#      the app, Keycloak and the backup service stay stopped. Run it again.
#   7  both databases were restored, but starting the bundle or listing the keys failed
set -euo pipefail
export LC_ALL=C

readonly ROUND_PATTERN='^[0-9]{8}-[0-9]{6}$'
readonly STOPPED=(proxy app keycloak backup)
readonly COMPOSE_SETTINGS=(COMPOSE_PROJECT_NAME COMPOSE_FILE COMPOSE_ENV_FILES)
# PostgreSQL gets this many tries of at most PG_WAIT_S seconds each, PG_WAIT_S apart:
# under 2 minutes in all.
readonly PG_TRIES=12 PG_WAIT_S=5
readonly REOPEN_SQL="ALTER DATABASE openit WITH ALLOW_CONNECTIONS true; ALTER DATABASE keycloak WITH ALLOW_CONNECTIONS true;"
# The same, for those of the two that exist.
readonly REOPEN_GEXEC="SELECT format('ALTER DATABASE %I WITH ALLOW_CONNECTIONS true', datname) FROM pg_database WHERE datname IN ('openit', 'keycloak') \\gexec"
round=
stage=start
# Which of STOPPED ran before this run stopped them.
was_running=()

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

wait_for_postgres() {
    local try
    for ((try = 1; try <= PG_TRIES; try++)); do
        pg_isready --quiet --timeout="$PG_WAIT_S" && return 0
        ((try == PG_TRIES)) || sleep "$PG_WAIT_S"
    done
    echo "restore: PostgreSQL does not answer within 2 minutes" >&2
    return 1
}

# Replaces both databases with round $1. Exit 5 while no database has been dropped (and
# then those it closed are open again), 6 after.
restore_databases() {
    local dir=/backups/$1 database clients tries lock
    local -a sql=(psql --no-password --no-psqlrc --quiet -v ON_ERROR_STOP=1 --dbname=postgres)
    closed=no
    dropping=no
    trap 'restore_ended' EXIT
    trap 'exit 143' TERM INT
    # The lock backup.sh takes: one restore at a time, and no backup round during one.
    exec {lock}</backups
    if ! flock --nonblock "$lock"; then
        echo "restore: another restore or backup round is running on OPENIT_BACKUP_DIR; it was left alone" >&2
        exit 1
    fi
    wait_for_postgres
    # The round again, now that no backup round can run.
    for database in openit keycloak; do
        pg_restore --list "$dir/$database.dump" >/dev/null
    done
    echo "restore: closing the databases openit and keycloak to new connections"
    closed=yes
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
    # healthcheck takes it for a finished install. Until both are restored, only a
    # superuser may connect: the app or Keycloak started by mistake fails.
    "${sql[@]}" <<'SQL'
DROP DATABASE IF EXISTS openit;
DROP DATABASE IF EXISTS keycloak;
CREATE DATABASE openit OWNER openit CONNECTION LIMIT 0;
CREATE DATABASE keycloak OWNER keycloak CONNECTION LIMIT 0;
REVOKE CONNECT, TEMPORARY ON DATABASE openit, keycloak FROM PUBLIC;
SQL
    for database in openit keycloak; do
        echo "restore: restoring $database from round $1"
        # As the database's owner, as the app and Keycloak made everything in it: what it
        # makes is the owner's, and the dump can do nothing the owner could not. In one
        # transaction (which also stops at the first error): a failure leaves it empty.
        pg_restore --no-password --exit-on-error --single-transaction \
            --no-owner --role="$database" --dbname="$database" "$dir/$database.dump"
    done
    "${sql[@]}" <<'SQL'
ALTER DATABASE openit WITH CONNECTION LIMIT -1;
ALTER DATABASE keycloak WITH CONNECTION LIMIT -1;
SQL
    echo "restore: both databases are as they were at round $1"
}

restore_ended() {
    local status=$?
    trap - EXIT
    ((status != 0)) || exit 0
    if [[ $dropping == yes ]]; then
        exit 6
    fi
    if [[ $closed == yes ]]; then
        # A here-string: declare -f writes a here-document in an `if` out wrongly.
        if ! psql --no-password --no-psqlrc --quiet -v ON_ERROR_STOP=1 --dbname=postgres \
            >/dev/null <<<"$REOPEN_GEXEC"; then
            echo "restore: the databases could not be opened to connections again. Run:" >&2
            echo "  docker compose exec postgres psql -U postgres -c \"$REOPEN_SQL\"" >&2
        fi
    fi
    exit 5
}

# The functions above and what they read, as a script for the backup image's bash.
backup_image_script() {
    echo "set -euo pipefail; export LC_ALL=C TZ=Asia/Seoul"
    declare -p PG_TRIES PG_WAIT_S REOPEN_SQL REOPEN_GEXEC
    declare -f check_round wait_for_postgres restore_databases restore_ended
}

# Runs one of those functions in a new container of the backup service: its image, its
# environment (the password among it) and its /backups.
in_backup_image() {
    compose run --rm --no-deps -T --entrypoint bash backup -c \
        "$(backup_image_script)"$'\n''"$0" "$@"' "$@"
}

# --- On the host --------------------------------------------------------------------------

# Every one of the four was running: the bundle was serving.
was_serving() {
    ((${#was_running[@]} == ${#STOPPED[@]}))
}

# After a refusal: those of the four that ran, started again as they were (no build, no
# new containers, nothing else).
start_again() {
    if ((${#was_running[@]} == 0)); then
        echo "restore: none of ${STOPPED[*]} was running; they stay stopped" >&2
        return 0
    fi
    echo "Starting again: docker compose up -d --no-deps ${was_running[*]}"
    compose up -d --no-deps "${was_running[@]}"
}

refused() {
    if was_serving; then
        echo "restore: nothing was restored; no database was touched" >&2
    else
        echo "restore: nothing was restored; this run dropped no database. They are as they were before it; after a restore that failed, they may be empty or partial." >&2
    fi
    if ! start_again; then
        echo "restore: starting them again failed: run docker compose up -d --no-deps ${was_running[*]}" >&2
    fi
    exit 5
}

on_exit() {
    local status=$?
    trap - EXIT
    ((status != 0)) || exit 0
    case $stage in
    stopping)
        echo "restore: stopping the services failed" >&2
        refused
        ;;
    restoring)
        echo "restore: the restore failed after it began: the databases openit and keycloak may now be empty or partial." >&2
        echo "restore: the proxy, the app, Keycloak and the backup service stay stopped. Run deploy/restore.sh $round --yes again (or name another round)." >&2
        exit 6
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
    local yes=no named=no arg shown answer service status project running setting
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
    if [[ ${OPENIT_RESTORE_TEST_COMPOSE_ENV:-} != yes ]]; then
        for setting in "${COMPOSE_SETTINGS[@]}"; do
            if [[ -n ${!setting+set} ]]; then
                echo "restore: $setting is set; it restores only the install of its own repository, as the update command runs it. Unset $setting; nothing was changed" >&2
                exit 2
            fi
        done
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
    # Read without the settings' values, so no secret passes.
    project=$(compose config --no-interpolate --format yaml | sed -n 's/^name: //p')
    echo "Round $round in OPENIT_BACKUP_DIR:"
    sed 's/^/  /' <<<"$shown"
    echo "It replaces, in the install in $PWD (compose project $project), the databases"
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

    if ! running=$(compose ps --services --status running); then
        echo "restore: could not see which services run; nothing was changed" >&2
        exit 5
    fi
    for service in "${STOPPED[@]}"; do
        if grep -qx -- "$service" <<<"$running"; then
            was_running+=("$service")
        fi
    done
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
        refused
    fi
    ((status == 0)) || exit "$status"

    stage=starting
    echo "Starting the bundle: docker compose up -d --build --force-recreate"
    compose up -d --build --force-recreate
    stage=listing
    echo "Key clients at Keycloak that no database row names (openit-admin keys sweep, listing only):"
    compose exec -T app openit-admin keys sweep
    stage=done
    echo "Restored round $round. Compare the list with the Keycloak admin console before any keys sweep --delete."
}

if [[ ${BASH_SOURCE[0]} == "$0" ]]; then
    main "$@"
fi
