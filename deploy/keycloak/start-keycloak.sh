#!/bin/bash
# The Keycloak service's entrypoint: refuse to start without a password list, then run
# kc.sh with the given command. The realm's password policy refuses only what the file
# lists, so an empty file would let every common password through (ASVS 6.2.4); Keycloak
# itself accepts one. Runs at every start, also after a reboot.
set -eu
list=/opt/keycloak/data/password-blacklists/openit-common-passwords.txt
if [ ! -f "$list" ] || [ ! -r "$list" ] || ! grep -q '[^[:space:]]' "$list"; then
    echo "openit: OPENIT_PASSWORD_LIST must name a file with at least one password," \
        "readable by every user; it is missing, not a file, unreadable or empty." \
        "Keycloak is not started." >&2
    exit 1
fi
exec /opt/keycloak/bin/kc.sh "$@"
