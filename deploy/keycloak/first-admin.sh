#!/bin/sh
# The first openit admin (Q59, Q83, Q87 item 16), made once, right after the first
# `docker compose up -d`:
#
#   docker compose run --rm --no-deps keycloak-master /opt/openit/first-admin.sh <username>
#
# It makes a new account <username> in the openit realm, in the group openit-admins, with
# a temporary password and the required actions "update password" and "configure OTP":
# at the first login at the openit admin console the admin sets both before the console
# opens. The next admins are made in the console by an admin.
#
# The temporary password is made here, from /dev/urandom, and written once, to this
# command's standard output, with the username and where to log in. It is in no
# command line (the request that sets it reads it from a pipe) and no container's
# environment, and `run --rm` removes the container, and with it its log, at the end.
#
# `--no-deps`: without it Compose first runs the service's dependency keycloak-config
# again, which applies the realm file and takes back what an admin changed by hand since
# the last update. Keycloak must be up; when it does not answer, the exit code is 1.
#
# <username>: 3 to 64 of a-z, 0-9, `.`, `_` and `-`, starting with a letter or digit.
#
# Exit codes:
#   0  made; the username and the temporary password are on standard output
#   1  failed: Keycloak did not answer or refused (its message is on standard error)
#   2  usage: no username, more than one, or not a valid one
#   3  refused: openit-admins already has a member (enabled or not) or a subgroup
#   4  refused: the username is taken in the openit realm
#
# Runs in the Keycloak image as the keycloak-master service: kcadm logs in as the master
# realm's service account, whose secret it reads from KC_CLI_CLIENT_SECRET.
set -eu

usage() {
  echo "usage: docker compose run --rm --no-deps keycloak-master $0 <username>" >&2
  echo "  <username>: 3 to 64 of a-z, 0-9, '.', '_' and '-', starting with a letter or digit" >&2
  exit 2
}
[ "$#" -eq 1 ] || usage
username=$1
# Keycloak would store an upper-case name in lower case: refused rather than changed.
# In the C locale a-z is the 26 ASCII letters only, here and for tr below.
export LC_ALL=C
case $username in
  *[!a-z0-9._-]* | [!a-z0-9]*) usage ;;
esac
[ "${#username}" -ge 3 ] && [ "${#username}" -le 64 ] || usage

: "${OPENIT_AUTH_DOMAIN:?}" "${KC_CLI_CLIENT_SECRET:?}"
realm=openit
group=openit-admins
session=/tmp/kcadm.config
trap 'rm -f "$session"' EXIT

# kcadm on this session; any failure of it is exit code 1.
kcadm() {
  /opt/keycloak/bin/kcadm.sh "$@" --config "$session" || {
    echo "failed: kcadm $1 $2 (Keycloak's message above)" >&2
    exit 1
  }
}
# The values of one field of a response, one a line: `get <path> <field> [options]`.
get() {
  path=$1 field=$2
  shift 2
  kcadm get "$path" -r "$realm" "$@" --fields "$field" --format csv --noquotes
}

kcadm config credentials --server http://keycloak:8080 --realm master --client openit-config

# Assigned first: a failed request then stops the script, never reads as "none". A
# subgroup's members would hold the group's roles too.
group_id=$(get "group-by-path/$group" id)
members=$(get "groups/$group_id/members" id -q first=0 -q max=1)
subgroups=$(get "groups/$group_id/children" id -q first=0 -q max=1)
if [ -n "$members" ] || [ -n "$subgroups" ]; then
  echo "refused: $group already has a member (enabled or not) or a subgroup;" \
    "an admin makes the next admins in the admin console" >&2
  exit 3
fi
taken=$(get users id -q exact=true -q "username=$username")
if [ -n "$taken" ]; then
  echo "refused: the username $username is taken in the $realm realm; an admin is a new account" >&2
  exit 4
fi

# 24 of 62 letters and digits: 142 bits, and over the realm's 15 characters at least.
password=$(tr -dc 'A-Za-z0-9' </dev/urandom | head -c 24)
[ "${#password}" -eq 24 ]
# One request: the account, its group, password and required actions are made together or
# not at all. printf is the shell's own, so the password is in no command line.
printf '{"username":"%s","enabled":true,"groups":["/%s"],%s,%s}' \
  "$username" "$group" \
  '"requiredActions":["UPDATE_PASSWORD","CONFIGURE_TOTP"]' \
  "\"credentials\":[{\"type\":\"password\",\"value\":\"$password\",\"temporary\":true}]" |
  kcadm create users -r "$realm" -f - >/dev/null

echo "username: $username"
echo "temporary password: $password"
echo "Log in at https://${OPENIT_AUTH_DOMAIN}/admin/$realm/console/ to set a new password and OTP."
