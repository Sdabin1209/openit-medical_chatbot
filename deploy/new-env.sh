#!/bin/bash
# Writes the install's settings file, .env at the repository root (mode 0600), from
# deploy/openit.env.example: every setting the sample requires, the sample's comments kept
# (docs/superpowers/specs/2026-11-30-env-maker-design.md). It only writes the file; the
# install is then the standard command, docker compose up -d --build --force-recreate.
#
#   deploy/new-env.sh test|prod [options]
#   deploy/new-env.sh --help
#
# The secrets (the three database passwords, the two client secrets, the session secret,
# the config client's secret and the model servers' key) are new random letters and digits
# from openssl, never shown. What a person decides comes from the options or, when one is
# missing and stdin is a terminal, from a question; with no terminal a missing one is
# refused. A value is checked before anything is written, and refused by its setting's name.
#
#   both modes
#     --address-limits on|off     OPENIT_ADDRESS_LIMITS (no default, Q92)
#     --backup-dir PATH           OPENIT_BACKUP_DIR, absolute, outside the repository. It is
#                                 not made or written to here; if missing, the next steps say
#                                 how to make it.
#     the weights, one of:
#       --hf-repo OWNER/NAME --hf-revision HASH (40 hex digits) and the token, from
#       --hf-token-file PATH (its first line) or asked without echo; never an option itself
#       --models-dir PATH         OPENIT_MODELS_DIR, an existing absolute directory
#     --set NAME=VALUE            an optional setting of the sample (a "# OPENIT_" line),
#                                 VALUE letters, digits, ".", "_", ":" and "-"; repeatable
#   prod only
#     --domain NAME --auth-domain NAME           OPENIT_DOMAIN, OPENIT_AUTH_DOMAIN
#     --tls-dir DIR                              OPENIT_TLS_DIR, the folder of tls.crt (the
#                                                full chain) and tls.key; default the
#                                                repository's tls/ (git ignores it)
#     --acme-webroot DIR                         OPENIT_ACME_WEBROOT, the folder certbot
#                                                --webroot writes in; default the
#                                                repository's tls-acme/ (git ignores it);
#                                                readable and searchable by others
#     --password-list FILE                       OPENIT_PASSWORD_LIST (world-readable)
#
# prod mode needs no root. It makes the two default folders (mode 0755) when they are
# missing; a folder given instead must be absolute, exist and be yours to write in, or it
# is refused with the `sudo install -d` line that makes it. The challenge folder, given or
# the default one already there, must also be readable and searchable by others (nginx's
# workers read the challenge files), or it is refused with the `chmod a+rx` line that
# opens it. When the certificate folder holds neither tls.crt nor tls.key, it puts a
# self-signed placeholder for both names there (key 0600, certificate 0644), so that the
# proxy can start and answer certbot on port 80; an existing tls.crt and tls.key are
# never overwritten, and must be plain files, not links (the proxy sees only the folder).
# The next steps it prints hold the certbot line that gets the first certificate and
# installs each renewal (deploy/tls-renewed.sh).
#
# test mode names openit.localhost and auth.openit.localhost (RFC 6761: a browser on the
# server takes both to 127.0.0.1 with no hosts file), makes a self-signed certificate for
# both in test-tls/ (git ignores it) and the ACME challenge folder test-tls/acme, uses the
# repository's test password list, and adds a COMPOSE_FILE line: every docker compose
# command run in the repository (the update command, deploy/restore.sh, the backup and
# first-admin commands) then also reads deploy/compose.loopback.yaml, which publishes the
# proxy on 127.0.0.1 only. Its `ports: !override` needs Docker Compose 2.24.4 or later:
# test mode refuses an older one, and refuses COMPOSE_FILE or COMPOSE_ENV_FILES set in the
# shell (either would replace the line). Before the file is put in place, `docker compose
# config` renders it, and it is refused unless every port published is on 127.0.0.1. Prod
# mode needs no docker.
#
# The file is written to a temporary file beside it and linked into place only when it is
# whole: a run that stops half-way leaves no .env.
#
# Exit status:
#   0  .env written
#   2  wrong arguments, a value refused or missing: nothing was written
#   3  .env exists already (it holds the install's secrets): nothing was written
#   4  a tool is missing, too old or failed (test mode: docker compose, or a port it would
#      publish beyond 127.0.0.1), or the sample has a required setting this script does
#      not fill: nothing was written
set -euo pipefail
export LC_ALL=C
umask 077

ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)
readonly ROOT
readonly SAMPLE=$ROOT/deploy/openit.env.example
readonly TARGET=$ROOT/.env
readonly LOOPBACK=$ROOT/deploy/compose.loopback.yaml
readonly TEST_PASSWORDS=$ROOT/deploy/keycloak/openit-common-passwords.txt
readonly TEST_TLS_DIR=$ROOT/test-tls
readonly TEST_ACME_WEBROOT=$TEST_TLS_DIR/acme
readonly TEST_DOMAIN=openit.localhost TEST_AUTH_DOMAIN=auth.openit.localhost
readonly PROD_TLS_DIR=$ROOT/tls
readonly PROD_ACME_WEBROOT=$ROOT/tls-acme
readonly RENEWAL_HOOK=$ROOT/deploy/tls-renewed.sh
readonly SECRETS=(
    OPENIT_POSTGRES_PASSWORD OPENIT_APP_DB_PASSWORD OPENIT_KEYCLOAK_DB_PASSWORD
    OPENIT_WEB_CLIENT_SECRET OPENIT_BACKEND_CLIENT_SECRET OPENIT_SESSION_SECRET
    OPENIT_KEYCLOAK_CONFIG_SECRET OPENIT_VLLM_API_KEY
)
# Optional settings that have options of their own.
readonly OWN_OPTION=" OPENIT_HF_REPO OPENIT_HF_REVISION OPENIT_HF_TOKEN OPENIT_MODELS_DIR "
readonly VALUE_OPTIONS=" --address-limits --backup-dir --hf-repo --hf-revision --hf-token-file --models-dir --domain --auth-domain --tls-dir --acme-webroot --password-list "
readonly PROD_ONLY=" --domain --auth-domain --tls-dir --acme-webroot --password-list "
readonly DOMAIN_PATTERN='^([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?$'
readonly REPO_PATTERN='^[A-Za-z0-9][A-Za-z0-9._-]*/[A-Za-z0-9][A-Za-z0-9._-]*$'
readonly REVISION_PATTERN='^[0-9a-f]{40}$'
readonly SET_VALUE_PATTERN='^[A-Za-z0-9._:-]+$'
# Over `docker compose config --format yaml`: a line for each port published anywhere but
# on 127.0.0.1, or one when no port is found (the output could not be read).
readonly PORTS_AWK='
/^[^ ]/ { section = $0; ports = 0; next }
section != "services:" { next }
/^  [^ ]/ { service = $1; sub(/:$/, "", service); ports = 0; next }
/^    [^ ]/ { ports = ($0 == "    ports:"); next }
ports && /^      - / { n++; host[n] = ""; port[n] = "?"; name[n] = service }
ports && /^      (- |  )published: / { q = $0; sub(/^.*published: /, "", q); gsub(/"/, "", q); port[n] = q }
ports && /^      (- |  )host_ip: / { h = $0; sub(/^.*host_ip: /, "", h); gsub(/"/, "", h); host[n] = h }
END {
    if (n == 0) { print "no published port was found in it"; exit }
    for (i = 1; i <= n; i++)
        if (host[i] != "127.0.0.1")
            print name[i] " would publish port " port[i] " on " (host[i] == "" ? "every address" : host[i])
}'

mode=
declare -A given=()  # option -> its value
declare -A value=()  # setting -> the value written
sets=()
temp=
tls_temp=
placeholder=  # "yes": prod mode puts a self-signed certificate in OPENIT_TLS_DIR

usage() {
    echo "usage: deploy/new-env.sh test|prod [options]   (deploy/new-env.sh --help)" >&2
    exit 2
}

# A refused value or a missing one: exit 2, before anything is written.
refuse() {
    echo "new-env: $*; nothing was written" >&2
    exit 2
}

failed() {
    echo "new-env: $*; nothing was written" >&2
    exit 4
}

cleanup() {
    [[ -z $temp ]] || rm -f -- "$temp"
    [[ -z $tls_temp ]] || rm -rf -- "$tls_temp"
}

# The option's value, or the answer to a question on the terminal.
ask() {
    local option=$1 question=$2
    if [[ -n ${given[$option]+set} ]]; then
        REPLY=${given[$option]}
        return 0
    fi
    [[ -t 0 ]] || refuse "$option is missing, and there is no terminal to ask on"
    printf '%s: ' "$question" >&2
    IFS= read -r REPLY || refuse "no answer for $option"
}

is_given() {
    [[ -n ${given[$1]+set} ]]
}

# A path written into .env: absolute, one line.
check_path() {
    local name=$1 option=$2 path=$3
    [[ $path == /* ]] || refuse "$name ($option) must be an absolute path"
    [[ $path != *[[:cntrl:]]* ]] || refuse "$name ($option) holds a control character"
}

check_file() {
    check_path "$@"
    [[ -f $3 ]] || refuse "$1 ($2): $3 is not a file"
}

# The backup and weights directories go into compose's short volume syntax, split at ":".
check_directory_path() {
    check_path "$@"
    [[ $3 != *:* ]] || refuse "$1 ($2) must not hold \":\""
    [[ $3 != "$ROOT" && $3 != "$ROOT"/* ]] || refuse "$1 ($2) must be outside this repository"
}

# A folder prod mode writes in (OPENIT_TLS_DIR, OPENIT_ACME_WEBROOT) into value[$name]: the
# option's, which must exist and be writable, or the default in the repository, made later
# when it is missing. Refused with the line that makes the folder.
read_folder() {
    local name=$1 option=$2 default=$3 path
    if is_given "$option"; then
        path=${given[$option]}
        check_path "$name" "$option" "$path"
        [[ -e $path || -L $path ]] || refuse_folder "$name ($option): $path does not exist" "$path"
    else
        path=$default
    fi
    if [[ -e $path || -L $path ]]; then
        [[ -d $path ]] || refuse "$name ($option): $path is not a folder"
        [[ -w $path && -x $path ]] || refuse_folder "$name ($option): you cannot write in $path" "$path"
    fi
    value[$name]=$path
}

# OPENIT_ACME_WEBROOT, when it is there already (a missing default is made 0755 later):
# nginx's workers, another user, read and search it for the challenge files certbot writes.
check_webroot_open() {
    local path=${value[OPENIT_ACME_WEBROOT]} hint
    [[ -e $path ]] || return 0
    printf -v hint 'chmod a+rx %q' "$path"
    ((($(stat -L -c '0%a' -- "$path") & 5) == 5)) ||
        refuse "OPENIT_ACME_WEBROOT (--acme-webroot): every user must be able to read and search $path, for nginx's workers ($hint)"
}

refuse_folder() {
    local why=$1 path=$2 user group
    user=$(id -un) group=$(id -gn)
    echo "new-env: $why; nothing was written. Make it, yours to write in, then run this again:" >&2
    printf '  sudo install -d -m 755 -o %q -g %q %q\n' "$user" "$group" "$path" >&2
    exit 2
}

# OPENIT_TLS_DIR's tls.crt and tls.key: both there (kept as they are), or neither (a
# placeholder is made). The proxy mounts the folder alone, so a link would lead nowhere.
read_certificate_files() {
    local folder=${value[OPENIT_TLS_DIR]} file present=()
    for file in tls.crt tls.key; do
        if [[ -L $folder/$file ]]; then
            refuse "OPENIT_TLS_DIR (--tls-dir): $folder/$file is a link; tls.crt and tls.key must be plain files, not links (the proxy sees only the folder; deploy/tls-renewed.sh copies each renewal in)"
        elif [[ -e $folder/$file ]]; then
            [[ -f $folder/$file ]] ||
                refuse "OPENIT_TLS_DIR (--tls-dir): $folder/$file is not a plain file"
            present+=("$file")
        fi
    done
    case ${#present[@]} in
    0) placeholder=yes ;;
    2) placeholder= ;;
    *)
        file=tls.key
        [[ ${present[0]} == tls.crt ]] || file=tls.crt
        refuse "OPENIT_TLS_DIR (--tls-dir): $folder holds ${present[0]} but no $file; put both there, or neither for a self-signed placeholder"
        ;;
    esac
}

check_domain() {
    local name=$1 option=$2 domain=$3
    ((${#domain} <= 253)) && [[ $domain =~ $DOMAIN_PATTERN ]] ||
        refuse "$name ($option) must be a domain name in lower case, such as openit.example.org, without https://"
}

explain_address_limits() {
    cat >&2 <<'EOF'
OPENIT_ADDRESS_LIMITS: limits by client address, in the proxy and the app. No default:
  on   where the proxy sees each client's own address (Docker Engine on Linux)
  off  where every client shows the same address (Docker Desktop, also with WSL2):
       with "on" there, one attacker could use up the limit for everyone
EOF
}

read_arguments() {
    (($# >= 1)) || usage
    case $1 in
    -h | --help)
        (($# == 1)) || usage
        sed -n '2,/^set -euo/{/^set -euo/d;s/^# \{0,1\}//;p}' "${BASH_SOURCE[0]}"
        exit 0
        ;;
    test | prod) mode=$1 ;;
    *) usage ;;
    esac
    shift
    while (($#)); do
        if [[ $VALUE_OPTIONS == *" $1 "* ]]; then
            (($# >= 2)) || refuse "$1 needs a value"
            ! is_given "$1" || refuse "$1 is given twice"
            if [[ $mode == test && $PROD_ONLY == *" $1 "* ]]; then
                refuse "$1 is for prod only: test mode uses $TEST_DOMAIN, $TEST_AUTH_DOMAIN, its own certificate and the test password list"
            fi
            given[$1]=$2
            shift 2
        elif [[ $1 == --set ]]; then
            (($# >= 2)) || refuse "--set needs NAME=VALUE"
            sets+=("$2")
            shift 2
        else
            # Only an option's name is shown: a stray value might be a secret.
            if [[ $1 == --* ]]; then
                echo "new-env: unknown option ${1%%=*}" >&2
            else
                echo "new-env: unexpected argument" >&2
            fi
            usage
        fi
    done
}

# The sample's optional settings (its "# OPENIT_...=" lines), one per line.
optional_settings() {
    sed -n 's/^# \(OPENIT_[A-Z0-9_]*\)=.*/\1/p' "$SAMPLE"
}

read_sets() {
    local entry name setting known
    known=$(optional_settings)
    for entry in "${sets[@]}"; do
        [[ $entry == *=* ]] || refuse "--set needs NAME=VALUE"
        name=${entry%%=*}
        setting=${entry#*=}
        [[ $name =~ ^OPENIT_[A-Z0-9_]+$ ]] && grep -qx -- "$name" <<<"$known" ||
            refuse "$name (--set) is not an optional setting of deploy/openit.env.example"
        [[ $OWN_OPTION != *" $name "* ]] ||
            refuse "$name (--set) has an option of its own (deploy/new-env.sh --help)"
        [[ -z ${value[$name]+set} ]] || refuse "$name (--set) is given twice"
        [[ $setting =~ $SET_VALUE_PATTERN ]] ||
            refuse "the value of $name (--set) may hold only letters, digits, \".\", \"_\", \":\" and \"-\""
        value[$name]=$setting
    done
}

read_prod() {
    ask --domain "OPENIT_DOMAIN, the service's domain name (such as openit.example.org)"
    check_domain OPENIT_DOMAIN --domain "$REPLY"
    value[OPENIT_DOMAIN]=$REPLY
    ask --auth-domain "OPENIT_AUTH_DOMAIN, the login server's domain name (such as auth.openit.example.org)"
    check_domain OPENIT_AUTH_DOMAIN --auth-domain "$REPLY"
    [[ $REPLY != "${value[OPENIT_DOMAIN]}" ]] ||
        refuse "OPENIT_AUTH_DOMAIN (--auth-domain) must differ from OPENIT_DOMAIN"
    value[OPENIT_AUTH_DOMAIN]=$REPLY
    # No question for these two: the defaults serve, and an option replaces them.
    read_folder OPENIT_TLS_DIR --tls-dir "$PROD_TLS_DIR"
    read_certificate_files
    read_folder OPENIT_ACME_WEBROOT --acme-webroot "$PROD_ACME_WEBROOT"
    check_webroot_open
    ask --password-list "OPENIT_PASSWORD_LIST, the file of refused passwords (docs/operations/install.md 9)"
    check_file OPENIT_PASSWORD_LIST --password-list "$REPLY"
    [[ -r $REPLY && -s $REPLY ]] ||
        refuse "OPENIT_PASSWORD_LIST (--password-list): $REPLY is empty or you cannot read it"
    (($(stat -L -c '0%a' -- "$REPLY") & 4)) ||
        refuse "OPENIT_PASSWORD_LIST (--password-list): every user must be able to read it (chmod 644)"
    value[OPENIT_PASSWORD_LIST]=$REPLY
}

read_token() {
    local file token=
    if is_given --hf-token-file; then
        file=${given[--hf-token-file]}
        [[ -f $file && -r $file ]] || refuse "--hf-token-file: that is not a file you can read"
        IFS= read -r token <"$file" || true
        token=${token%$'\r'}
        [[ $token =~ ^[[:graph:]]+$ ]] ||
            refuse "OPENIT_HF_TOKEN: the first line of --hf-token-file is empty or holds spaces"
        if (($(stat -L -c '0%a' -- "$file") & 044)); then
            echo "new-env: warning: --hf-token-file can be read by others than its owner (chmod 600 it, or delete it once the install is up)" >&2
        fi
    else
        [[ -t 0 ]] ||
            refuse "OPENIT_HF_TOKEN is missing (--hf-token-file), and there is no terminal to ask on"
        IFS= read -rs -p "OPENIT_HF_TOKEN, a token that may read the repository (not shown): " token ||
            refuse "no answer for OPENIT_HF_TOKEN"
        echo >&2
        [[ $token =~ ^[[:graph:]]+$ ]] || refuse "OPENIT_HF_TOKEN: empty or holds spaces"
    fi
    value[OPENIT_HF_TOKEN]=$token
}

read_weights() {
    local source
    if is_given --models-dir && { is_given --hf-repo || is_given --hf-revision || is_given --hf-token-file; }; then
        refuse "OPENIT_MODELS_DIR (--models-dir) and the OPENIT_HF_ settings are two sources of the weights: give one"
    elif is_given --models-dir; then
        source=dir
    elif is_given --hf-repo || is_given --hf-revision || is_given --hf-token-file; then
        source=hf
    else
        [[ -t 0 ]] || refuse "the weights are missing: --hf-repo, --hf-revision and --hf-token-file, or --models-dir"
        printf 'The weights: hf or dir (download from Hugging Face, or a directory on this server): ' >&2
        IFS= read -r source || refuse "no answer for the weights"
        [[ $source == hf || $source == dir ]] || refuse "the weights: hf or dir"
    fi
    if [[ $source == dir ]]; then
        ask --models-dir "OPENIT_MODELS_DIR, the absolute path of the directory with both model folders"
        check_directory_path OPENIT_MODELS_DIR --models-dir "$REPLY"
        [[ -d $REPLY ]] || refuse "OPENIT_MODELS_DIR (--models-dir): $REPLY is not a directory"
        value[OPENIT_MODELS_DIR]=$REPLY
        return 0
    fi
    ask --hf-repo "OPENIT_HF_REPO, the Hugging Face repository (owner/name)"
    [[ $REPLY =~ $REPO_PATTERN ]] || refuse "OPENIT_HF_REPO (--hf-repo) must be owner/name"
    value[OPENIT_HF_REPO]=$REPLY
    ask --hf-revision "OPENIT_HF_REVISION, the full commit hash to serve (40 hex digits)"
    [[ $REPLY =~ $REVISION_PATTERN ]] ||
        refuse "OPENIT_HF_REVISION (--hf-revision) must be a full commit hash, 40 hex digits in lower case, not a branch or tag"
    value[OPENIT_HF_REVISION]=$REPLY
    read_token
}

read_values() {
    if [[ $mode == prod ]]; then
        read_prod
    else
        [[ $ROOT != *:* ]] || refuse "the repository's path holds \":\", which COMPOSE_FILE cannot hold"
        value[OPENIT_DOMAIN]=$TEST_DOMAIN
        value[OPENIT_AUTH_DOMAIN]=$TEST_AUTH_DOMAIN
        # The challenge folder inside the certificate folder, deliberately: the proxy only
        # reads both, and a test install's certificate is a throwaway one. Prod keeps them
        # apart (tls/, tls-acme/), as deploy/openit.env.example advises.
        value[OPENIT_TLS_DIR]=$TEST_TLS_DIR
        value[OPENIT_ACME_WEBROOT]=$TEST_ACME_WEBROOT
        [[ -f $TEST_PASSWORDS && -s $TEST_PASSWORDS ]] || failed "$TEST_PASSWORDS is missing"
        (($(stat -L -c '0%a' -- "$TEST_PASSWORDS") & 4)) ||
            refuse "OPENIT_PASSWORD_LIST: every user must be able to read $TEST_PASSWORDS (chmod -R a+rX deploy, docs/operations/install.md 3)"
        value[OPENIT_PASSWORD_LIST]=$TEST_PASSWORDS
    fi
    is_given --address-limits || [[ ! -t 0 ]] || explain_address_limits
    ask --address-limits "OPENIT_ADDRESS_LIMITS, on or off"
    [[ $REPLY == on || $REPLY == off ]] || refuse "OPENIT_ADDRESS_LIMITS (--address-limits) must be on or off"
    value[OPENIT_ADDRESS_LIMITS]=$REPLY
    ask --backup-dir "OPENIT_BACKUP_DIR, the absolute path of the backup directory (such as /srv/openit-backups)"
    check_directory_path OPENIT_BACKUP_DIR --backup-dir "$REPLY"
    [[ ! -e $REPLY || -d $REPLY ]] || refuse "OPENIT_BACKUP_DIR (--backup-dir): $REPLY is not a directory"
    value[OPENIT_BACKUP_DIR]=$REPLY
    read_weights
    read_sets
}

make_secrets() {
    local name secret
    command -v openssl >/dev/null || failed "openssl is not installed"
    for name in "${SECRETS[@]}"; do
        secret=$(openssl rand -hex 32 2>/dev/null) || failed "openssl rand failed"
        [[ $secret =~ ^[0-9a-f]{64}$ ]] || failed "openssl rand gave no secret"
        value[$name]=$secret
    done
}

# $1 as a double-quoted value of compose's .env: "\", '"' and "$" escaped.
quoted() {
    local text=$1
    text=${text//\\/\\\\}
    text=${text//\"/\\\"}
    text=${text//\$/\\\$}
    printf -v REPLY '"%s"' "$text"
}

# The sample with every value filled in, into $content. Exit 4 when the sample requires a
# setting with no value here, or a value has no line in the sample.
fill_sample() {
    local line name missing=() name_used
    declare -A used=()
    content="# Written by deploy/new-env.sh $mode on $(date -u +%Y-%m-%d). Never commit it."$'\n'
    if [[ $mode == test ]]; then
        quoted "$ROOT/compose.yaml:$LOOPBACK"
        content+="# A test install: every docker compose command in the repository also reads"$'\n'
        content+="# deploy/compose.loopback.yaml, which publishes the proxy on 127.0.0.1 only."$'\n'
        content+="COMPOSE_FILE=$REPLY"$'\n\n'
    fi
    while IFS= read -r line || [[ -n $line ]]; do
        if [[ $line =~ ^(OPENIT_[A-Z0-9_]+)=$ ]]; then
            name=${BASH_REMATCH[1]}
            if [[ -z ${value[$name]:-} ]]; then
                missing+=("$name")
                continue
            fi
        elif [[ $line =~ ^#\ (OPENIT_[A-Z0-9_]+)= && -n ${value[${BASH_REMATCH[1]}]+set} ]]; then
            name=${BASH_REMATCH[1]}
        else
            content+=$line$'\n'
            continue
        fi
        quoted "${value[$name]}"
        content+="$name=$REPLY"$'\n'
        used[$name]=yes
    done <"$SAMPLE"
    ((${#missing[@]} == 0)) ||
        failed "deploy/openit.env.example requires ${missing[*]}, which this script does not fill: add it here"
    for name_used in "${!value[@]}"; do
        [[ -n ${used[$name_used]:-} ]] || failed "$name_used has no line in deploy/openit.env.example"
    done
}

# A self-signed certificate for OPENIT_DOMAIN and OPENIT_AUTH_DOMAIN in OPENIT_TLS_DIR, key
# 0600 and certificate 0644. Test mode replaces the old pair; prod mode ("keep") puts it
# in place by hard links, which never replace a file that appeared meanwhile.
make_self_signed() {
    local how=$1 folder=${value[OPENIT_TLS_DIR]} domain=${value[OPENIT_DOMAIN]}
    local auth=${value[OPENIT_AUTH_DOMAIN]}
    tls_temp=$(mktemp -d "$folder/.new.XXXXXX") || failed "cannot write in $folder"
    openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:prime256v1 -nodes -days 365 \
        -subj "/CN=$domain" -addext "subjectAltName=DNS:$domain,DNS:$auth" \
        -keyout "$tls_temp/tls.key" -out "$tls_temp/tls.crt" >/dev/null 2>&1 ||
        failed "openssl could not make the self-signed certificate"
    chmod 600 -- "$tls_temp/tls.key"
    chmod 644 -- "$tls_temp/tls.crt"
    if [[ $how == replace ]]; then
        mv -f -- "$tls_temp/tls.key" "$folder/tls.key"
        mv -f -- "$tls_temp/tls.crt" "$folder/tls.crt"
    else
        ln -T -- "$tls_temp/tls.key" "$folder/tls.key" 2>/dev/null ||
            failed "$folder/tls.key appeared meanwhile; it was left alone"
        if ! ln -T -- "$tls_temp/tls.crt" "$folder/tls.crt" 2>/dev/null; then
            rm -f -- "$folder/tls.key"
            failed "$folder/tls.crt appeared meanwhile; it was left alone"
        fi
    fi
    rm -rf -- "$tls_temp"
    tls_temp=
}

# Test mode: the certificate in test-tls/ and the challenge folder under it. Both folders
# 0755 (the script's umask is 077): nginx's workers, another user, read the challenge's.
make_test_certificate() {
    mkdir -p -- "$TEST_TLS_DIR" "$TEST_ACME_WEBROOT"
    chmod 755 -- "$TEST_TLS_DIR" "$TEST_ACME_WEBROOT"
    make_self_signed replace
}

# Prod mode: the default folders when they are missing (0755, as above), and the
# placeholder when the certificate folder held neither file.
make_prod_folders() {
    local folder
    for folder in "${value[OPENIT_TLS_DIR]}" "${value[OPENIT_ACME_WEBROOT]}"; do
        [[ -d $folder ]] || mkdir -m 755 -- "$folder" || failed "cannot make $folder"
    done
    [[ -z $placeholder ]] || make_self_signed keep
}

# Test mode: Compose that understands deploy/compose.loopback.yaml's `ports: !override`.
check_compose_version() {
    local found version
    found=$(docker compose version --short </dev/null 2>/dev/null) ||
        failed "test mode needs docker compose (Docker Compose 2.24.4 or later), which did not answer"
    found=${found%%$'\n'*}
    version=${found#v}
    if [[ $version =~ ^([0-9]+)\.([0-9]+)\.([0-9]+) ]]; then
        local -i major=10#${BASH_REMATCH[1]} minor=10#${BASH_REMATCH[2]} patch=10#${BASH_REMATCH[3]}
        ((major > 2 || (major == 2 && (minor > 24 || (minor == 24 && patch >= 4))))) && return 0
    fi
    failed "test mode needs Docker Compose 2.24.4 or later (deploy/compose.loopback.yaml's ports: !override); docker compose version --short says $found"
}

# Test mode: the written file, rendered by Compose as every command in the repository will
# read it (its COMPOSE_FILE line included), publishes on 127.0.0.1 only. The rendering holds
# the secrets: it goes to awk through a pipe, and nowhere else.
check_published() {
    local verdict
    verdict=$(docker compose --project-directory "$ROOT" --env-file "$temp" config --format yaml \
        </dev/null | awk "$PORTS_AWK") ||
        failed "docker compose config refused the written file (above)"
    [[ -z $verdict ]] || failed "with the written file, $(tr '\n' ';' <<<"$verdict" | sed 's/;$//; s/;/; /g'), not on 127.0.0.1 only"
}

write_file() {
    temp=$(mktemp "$ROOT/.env.new.XXXXXX") || failed "cannot write in $ROOT"
    chmod 600 -- "$temp"
    printf '%s' "$content" >"$temp" || failed "cannot write $temp"
    [[ $mode != test ]] || check_published
    # A hard link: in place at once and whole, and never over a file that appeared meanwhile.
    if ! ln -T -- "$temp" "$TARGET" 2>/dev/null; then
        [[ ! -e $TARGET ]] || {
            echo "new-env: $TARGET appeared meanwhile; it was left alone" >&2
            exit 3
        }
        failed "cannot write $TARGET"
    fi
    rm -f -- "$temp"
    temp=
}

next_steps() {
    local backups=${value[OPENIT_BACKUP_DIR]}
    echo "Wrote $TARGET (mode 0600) for a $mode install."
    local folder=${value[OPENIT_TLS_DIR]} webroot=${value[OPENIT_ACME_WEBROOT]}
    local domain=${value[OPENIT_DOMAIN]} auth=${value[OPENIT_AUTH_DOMAIN]}
    if [[ $mode == test ]]; then
        echo "Its certificate, $TEST_TLS_DIR/tls.crt, is self-signed for $TEST_DOMAIN and $TEST_AUTH_DOMAIN."
    elif [[ -n $placeholder ]]; then
        echo "Its certificate is a self-signed placeholder for $domain and $auth,"
        echo "so that the proxy can start; browsers warn until the certbot line below replaces it."
    else
        echo "It kept the certificate already in $folder (tls.crt and tls.key)."
    fi
    if [[ -n ${SUDO_USER:-} ]]; then
        echo "It is root's (run with sudo): run docker compose with sudo too."
    fi
    echo
    echo "Next, in $ROOT (docs/operations/install.md 5 and 6):"
    if [[ ! -d $backups ]]; then
        echo "  sudo install -d -m 700 $backups    # the backup directory, before the first start"
    fi
    echo "  docker compose up -d --build --force-recreate"
    echo "  docker compose ps --all"
    if [[ $mode == prod ]]; then
        printf '  sudo certbot certonly --webroot -w %q -d %s -d %s --deploy-hook %q\n' \
            "$webroot" "$domain" "$auth" "$RENEWAL_HOOK"
    fi
    echo "  docker compose exec backup /opt/openit/backup.sh now"
    echo "  docker compose run --rm --no-deps keycloak-master /opt/openit/first-admin.sh <username>"
    if [[ $mode == test ]]; then
        echo
        echo "Then, in a browser on this server (accept the self-signed certificate; the admin in"
        echo "a private window, a patient in an ordinary one or another browser: private windows"
        echo "share their logins):"
        echo "  https://$TEST_AUTH_DOMAIN/admin/openit/console/    the first admin, made above"
        echo "  https://$TEST_DOMAIN/                              the patients' screens"
        echo "The proxy listens on 127.0.0.1:443 and 127.0.0.1:8443 of this server only;"
        echo "reaching them from another computer is up to the operator."
    else
        echo
        echo "The certbot line needs certbot on this server, and port 80 of both names reaching it."
        echo "It puts the first Let's Encrypt certificate in"
        echo "  $folder"
        echo "certbot's own timer renews it, and deploy/tls-renewed.sh installs each renewal and"
        echo "reloads the proxy. Leave the line out when the certificate there comes from elsewhere."
    fi
}

main() {
    read_arguments "$@"
    if [[ $mode == test ]]; then
        local setting
        for setting in COMPOSE_FILE COMPOSE_ENV_FILES; do
            [[ -z ${!setting+set} ]] ||
                refuse "$setting is set in this shell; it would replace the COMPOSE_FILE line test mode writes. Unset $setting"
        done
    fi
    if [[ -e $TARGET || -L $TARGET ]]; then
        echo "new-env: $TARGET exists already; it holds the install's secrets and was left alone (changing a secret: docs/operations/runbook.md 4)" >&2
        exit 3
    fi
    [[ -f $SAMPLE ]] || failed "$SAMPLE is missing"
    trap cleanup EXIT
    trap 'exit 130' INT
    trap 'exit 143' TERM
    [[ $mode != test ]] || check_compose_version
    read_values
    make_secrets
    fill_sample
    if [[ $mode == test ]]; then
        make_test_certificate
    else
        make_prod_folders
    fi
    write_file
    next_steps
}

if [[ ${BASH_SOURCE[0]} == "$0" ]]; then
    main "$@"
fi
