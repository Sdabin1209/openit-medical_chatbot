#!/bin/sh
# What the install sets on the master realm: the address its console is reached at (the
# proxy's second listener, on the server itself only), the openit realm's content policy
# (ASVS 3.4.3, 3.4.6: one policy for every Keycloak screen), its events: stored for
# 180 days and no event listener, so Keycloak's default `jboss-logging` writes no failed
# login's username or address to the server log (requirements §9), and the openit realm's
# lockout after wrong passwords (Q94: master has no human user, but one made for a repair
# with `kc.sh bootstrap-admin user` is not open to guessing). Runs in the Keycloak image
# after keycloak-config-cli, on every install and update. Needs OPENIT_AUTH_DOMAIN
# and KC_CLI_CLIENT_SECRET, the secret of the master realm's service account (kcadm reads
# it there, so it is in no command line).
#
# Not part of config-cli's files: the new address changes the issuer of the token in use,
# so config-cli's next request is refused with 401. kcadm sends the one change, merged
# into the realm as it is (its other browser security headers stay), and nothing after it.
set -eu
: "${OPENIT_AUTH_DOMAIN:?}" "${KC_CLI_CLIENT_SECRET:?}"
kcadm=/opt/keycloak/bin/kcadm.sh
# As in openit-realm.json, like the events' and the lockout's settings below.
policy="frame-src 'self'; frame-ancestors 'self'; object-src 'none'; base-uri 'none'; script-src 'self' 'unsafe-inline';"
session=/tmp/kcadm.config
trap 'rm -f "$session"' EXIT

$kcadm config credentials --config "$session" \
  --server http://keycloak:8080 --realm master --client openit-config
$kcadm update realms/master --config "$session" \
  -s "attributes.frontendUrl=https://${OPENIT_AUTH_DOMAIN}:8443" \
  -s "browserSecurityHeaders.contentSecurityPolicy=${policy}" \
  -s eventsEnabled=true -s eventsExpiration=15552000 -s 'eventsListeners=[]' \
  -s bruteForceProtected=true -s permanentLockout=false -s failureFactor=5 \
  -s bruteForceStrategy=MULTIPLE -s waitIncrementSeconds=60 -s maxFailureWaitSeconds=900 \
  -s maxDeltaTimeSeconds=43200 -s quickLoginCheckMilliSeconds=1000 \
  -s minimumQuickLoginWaitSeconds=60
