#!/bin/bash
# certbot's deploy hook: installs a renewed certificate into the proxy's certificate
# folder and has nginx reload it. certbot runs it as root after each renewal, with
# RENEWED_LINEAGE set to the certificate's folder (/etc/letsencrypt/live/<name>):
#
#   sudo certbot certonly --webroot -w <OPENIT_ACME_WEBROOT> -d <domain> ... \
#       --deploy-hook <repository>/deploy/tls-renewed.sh
#
# It reads OPENIT_TLS_DIR from the .env at the repository root (found from this file's
# location) by that one line; the file is never sourced. It copies the content of
# $RENEWED_LINEAGE/fullchain.pem to tls.crt (0644) and privkey.pem to tls.key (0600)
# there, each by writing a temporary file in the same folder and renaming it over the old
# one (the proxy mounts the folder, so the folder itself is never swapped and no link is
# made). Then it runs `docker compose exec -T proxy nginx -s reload` from the repository
# root. It never prints the key and asks nothing.
#
# Exit status:
#   0  installed; nginx reloaded, or the proxy is not running (the message names the
#      command that starts it: it reads the new files when it starts)
#   2  OPENIT_TLS_DIR or RENEWED_LINEAGE is missing or unusable: nothing was changed
#   3  the files could not be installed: the old pair stays, unless the message says
#      tls.crt is new and tls.key old (a mismatched pair: run it again before the
#      proxy restarts or reloads)
#   4  installed, but nginx did not reload, or docker compose could not say whether the
#      proxy runs: run the command in the message
#   Every failure also prints the line that runs this hook again by hand (certbot does not).
set -euo pipefail
export LC_ALL=C
umask 077

ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)
readonly ROOT
readonly RELOAD="docker compose exec -T proxy nginx -s reload"

# certbot runs a deploy hook once per renewal and never again, so every failure says how to
# run it again by hand.
rerun_line() {
    local lineage
    if [[ -n ${RENEWED_LINEAGE:-} ]]; then
        printf -v lineage '%q' "$RENEWED_LINEAGE"
    else
        lineage='<the certificate folder under /etc/letsencrypt/live/>'
    fi
    printf 'then run: sudo RENEWED_LINEAGE=%s %q\n' "$lineage" "$ROOT/deploy/tls-renewed.sh"
}

refuse() {
    echo "tls-renewed.sh: $1" >&2
    rerun_line >&2
    exit "${2:-2}"
}

[[ -n ${RENEWED_LINEAGE:-} ]] || refuse "RENEWED_LINEAGE is not set (certbot sets it when it runs a deploy hook)"

dir=
if [[ -r $ROOT/.env ]]; then
    while IFS= read -r line || [[ -n $line ]]; do
        [[ $line == OPENIT_TLS_DIR=* ]] && dir=${line#OPENIT_TLS_DIR=}
    done <"$ROOT/.env"
fi
# The value as compose reads it: deploy/new-env.sh writes it in double quotes with "\", '"'
# and "$" escaped by a backslash; a hand-written line may be single-quoted or bare. It is
# text, never run.
dir=${dir%$'\r'}
if [[ ${#dir} -ge 2 && $dir == \"*\" ]]; then
    quoted=${dir:1:${#dir}-2}
    dir=
    while [[ -n $quoted ]]; do
        if [[ $quoted == \\?* ]]; then
            dir+=${quoted:1:1}
            quoted=${quoted:2}
        else
            dir+=${quoted:0:1}
            quoted=${quoted:1}
        fi
    done
elif [[ ${#dir} -ge 2 && $dir == \'*\' ]]; then
    dir=${dir:1:${#dir}-2}
fi
[[ -n $dir ]] || refuse "OPENIT_TLS_DIR is not set in $ROOT/.env"
[[ $dir == /* ]] || refuse "OPENIT_TLS_DIR in $ROOT/.env is not an absolute path"
[[ -d $dir && -w $dir ]] || refuse "OPENIT_TLS_DIR ($dir) is not a writable folder"

for file in fullchain.pem privkey.pem; do
    [[ -s $RENEWED_LINEAGE/$file && -r $RENEWED_LINEAGE/$file ]] \
        || refuse "RENEWED_LINEAGE: $RENEWED_LINEAGE/$file is missing, empty or unreadable"
done

tmp_crt=
tmp_key=
cleanup() {
    [[ -z $tmp_crt ]] || rm -f -- "$tmp_crt"
    [[ -z $tmp_key ]] || rm -f -- "$tmp_key"
}
trap cleanup EXIT

# Both temporary files are whole before either is renamed.
tmp_crt=$(mktemp -- "$dir/.tls.crt.XXXXXX") || refuse "cannot write in $dir" 3
tmp_key=$(mktemp -- "$dir/.tls.key.XXXXXX") || refuse "cannot write in $dir" 3
cat -- "$RENEWED_LINEAGE/fullchain.pem" >"$tmp_crt" || refuse "cannot copy fullchain.pem" 3
cat -- "$RENEWED_LINEAGE/privkey.pem" >"$tmp_key" || refuse "cannot copy privkey.pem" 3
chmod 0644 -- "$tmp_crt"
chmod 0600 -- "$tmp_key"
mv -f -- "$tmp_crt" "$dir/tls.crt" || refuse "cannot replace $dir/tls.crt" 3
tmp_crt=
# The first rename is done: a failure here leaves the new certificate with the old key.
mv -f -- "$tmp_key" "$dir/tls.key" ||
    refuse "cannot replace $dir/tls.key; tls.crt is new, tls.key is old: rerun before the proxy restarts" 3
tmp_key=
echo "tls-renewed.sh: installed the renewed certificate in $dir"

cd "$ROOT"
ps_error=$(mktemp) || ps_error=/dev/null
if ! running=$(docker compose ps --status running -q proxy 2>"$ps_error"); then
    {
        echo "tls-renewed.sh: could not ask docker compose whether the proxy runs: $(cat "$ps_error")"
        echo "tls-renewed.sh: nginx was not told; run: cd $ROOT && $RELOAD"
        rerun_line
    } >&2
    [[ $ps_error == /dev/null ]] || rm -f -- "$ps_error"
    exit 4
fi
[[ $ps_error == /dev/null ]] || rm -f -- "$ps_error"
if [[ -z $running ]]; then
    echo "tls-renewed.sh: the proxy is not running; it reads the new certificate when it starts (docker compose up -d), or run: cd $ROOT && $RELOAD"
    exit 0
fi
# nginx writes a notice to stderr on every reload, and certbot logs any stderr of a hook as a
# warning: its output is shown only when the reload fails, where it names the reason.
if reload_output=$($RELOAD 2>&1); then
    echo "tls-renewed.sh: nginx reloaded"
else
    [[ -z $reload_output ]] || echo "$reload_output" >&2
    echo "tls-renewed.sh: nginx did not reload; run: cd $ROOT && $RELOAD" >&2
    rerun_line >&2
    exit 4
fi
