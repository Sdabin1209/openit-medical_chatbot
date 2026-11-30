# TLS Issuance and Renewal Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** An operator gets and keeps a Let's Encrypt certificate with three steps (install certbot, `deploy/new-env.sh prod`, the printed certbot line); renewal reaches nginx by a reload, with no stop and no recreate.

**Architecture:** The proxy mounts two folders read-only: `OPENIT_TLS_DIR` (holding `tls.crt`, `tls.key`) and `OPENIT_ACME_WEBROOT` (served on port 80 under `/.well-known/acme-challenge/` only). certbot runs on the host with `--webroot` and the deploy hook `deploy/tls-renewed.sh`, which swaps the two files atomically and runs `nginx -s reload`. `new-env.sh prod` makes the default folders and a self-signed placeholder so the proxy can start before the first issuance.

**Tech Stack:** nginx 1.30.8 (pinned), Docker Compose, bash, certbot (host, not bundled), pytest (+ integration with containers).

**Spec:** `docs/superpowers/specs/2026-12-01-tls-renewal-design.md` (read "검토 뒤 정한 것").

## Global Constraints

- Settings: `OPENIT_TLS_DIR` and `OPENIT_ACME_WEBROOT` replace `OPENIT_TLS_CERT_FILE` and `OPENIT_TLS_KEY_FILE`; the old names are not accepted anywhere (compose, sample, new-env, tests, docs).
- In the proxy: `OPENIT_TLS_DIR` → `/etc/nginx/certs` (read-only, directory), files `tls.crt` (full chain) and `tls.key`; `OPENIT_ACME_WEBROOT` → a read-only directory served for `/.well-known/acme-challenge/` on both names' port-80 servers, GET and HEAD only; everything else on port 80 unchanged.
- Defaults made by `new-env.sh prod` without root: `<repo>/tls/` and `<repo>/tls-acme/` (both added to `.gitignore`), modes 0755; placeholder key 0600, certificate 0644; other folders given by `--tls-dir`/`--acme-webroot` must exist and be writable, else refused by name with the `sudo install -d` line to make them.
- Test mode keeps `test-tls/` (certificate) and uses a webroot under it.
- Deploy hook `deploy/tls-renewed.sh`: reads `OPENIT_TLS_DIR` from the repo's `.env` by that one line (no `source`); installs `$RENEWED_LINEAGE/fullchain.pem` → `tls.crt` (0644) and `privkey.pem` → `tls.key` (0600) by write-then-rename in the same folder; runs `docker compose exec -T proxy nginx -s reload` from the repo root; exits 0 with a message when the proxy is not running; refuses a missing or relative `OPENIT_TLS_DIR` by name.
- The printed command: `sudo certbot certonly --webroot -w <OPENIT_ACME_WEBROOT> -d <OPENIT_DOMAIN> -d <OPENIT_AUTH_DOMAIN> --deploy-hook <repo>/deploy/tls-renewed.sh`.
- Auto-renewal is promised on plain Linux only; Docker Desktop gets a documented limit and the manual `sudo certbot renew`.
- TDD; every commit passes `uv run pytest -q`, ruff, mypy, lint-imports, and the web checks; container tests one file at a time with `-m integration`. Never rewrite commits; trailer `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Do not edit `CLAUDE.md`. Leave Docker objects named `openit_*` alone.

## Review Focus

1. A request under `/.well-known/acme-challenge/` that escapes the webroot (`..`, `%2e%2e`, a symlink) or lists it must be refused; nothing but those files is served on port 80 (Task 1).
2. A reload after the files change must serve the new certificate without recreating the container (Task 1).
3. A renewal while the proxy is down, or with `.env` missing the setting, must not fail certbot's run silently in a way that leaves an old certificate: files are swapped and the message says what to run (Task 2).
4. `new-env.sh prod` run twice must keep an existing real certificate, never overwrite it with a placeholder (Task 3).
5. The `.env` of an existing test install (old names) must fail loudly naming `OPENIT_TLS_DIR`, not start with no certificate (Task 1).

---

### Task 1: The proxy reads a certificate folder and answers the ACME challenge

**Files:** `compose.yaml` (proxy volumes), `deploy/nginx/templates/default.conf.template` (port-80 servers; `ssl_certificate` paths stay `/etc/nginx/certs/tls.*`), `deploy/openit.env.example`, `deploy/new-env.sh` (the settings it writes: test mode → `OPENIT_TLS_DIR=<repo>/test-tls`, `OPENIT_ACME_WEBROOT=<repo>/test-tls/acme` (made 0755); prod replaces `--tls-cert`/`--tls-key` by `--tls-dir DIR` (an existing folder holding `tls.crt` and `tls.key`) and `--acme-webroot DIR` (an existing folder), both required for now — Task 3 adds the defaults, the placeholder and the printed line), `tests/deploy/compose_support.py`, `tests/deploy/proxy_support.py`, `tests/deploy/test_compose_static.py`, `tests/deploy/test_proxy.py`, `tests/deploy/test_new_env.py`, `tools/real_visit.py` if it reads the old names, `docs/operations/install.md` and `runbook.md` (names only; `tests/test_operations_docs.py` green).

**Interfaces:** Produces the two settings and their container paths for Tasks 2–4.

- [ ] Failing tests:
  - static: proxy mounts `${OPENIT_TLS_DIR:?…}` at `/etc/nginx/certs` and `${OPENIT_ACME_WEBROOT:?…}` read-only; no `OPENIT_TLS_CERT_FILE`/`OPENIT_TLS_KEY_FILE` anywhere in compose, sample, scripts, tools, docs.
  - container (`test_proxy.py`): a file `token-abc_123` in the webroot comes back on `http://<name>/.well-known/acme-challenge/token-abc_123` for both names with 200; `..`, `%2e%2e%2f`, a symlink to outside, the folder itself, and POST are refused; `/` still 308 and other paths still 403.
  - new-env: test mode writes the two new settings and makes the webroot; prod takes `--tls-dir`/`--acme-webroot`, refuses a folder without `tls.crt`/`tls.key` by option name; `--tls-cert`/`--tls-key` are unknown options.
  - container: replacing `tls.crt`/`tls.key` in the mounted folder with a second certificate and running `nginx -s reload` makes 443 present the second certificate (compare serial or fingerprint) while the container id stays the same.
- [ ] Implement; run the static suite and `uv run pytest -q -m integration tests/deploy/test_proxy.py`; commit "Read the certificate from a folder and answer the ACME challenge on port 80".

### Task 2: The renewal hook

**Files:** create `deploy/tls-renewed.sh` (executable), `tests/deploy/test_tls_renewed.py`.

**Interfaces:** Consumes `OPENIT_TLS_DIR` (Task 1). Run as `deploy/tls-renewed.sh` by certbot with `RENEWED_LINEAGE` set.

- [ ] Failing tests (fake `RENEWED_LINEAGE` folder with two PEM files; a fake `docker` first on `PATH` that records its arguments and working directory and can be told the proxy is not running):
  - files land as `tls.crt` 0644 and `tls.key` 0600 with the lineage's content; no temporary file is left; the replacement is a rename (inode changes, never a partial file)
  - the fake docker saw `compose exec -T proxy nginx -s reload` run from the repository root
  - proxy not running → exit 0, files swapped, a message naming the command to run
  - `.env` without `OPENIT_TLS_DIR`, or a relative value, or `RENEWED_LINEAGE` unset → non-zero exit naming the setting or variable, nothing changed
  - a value with spaces or quotes in `.env` is read as the literal path, never executed
- [ ] Implement; tests pass; commit "Install a renewed certificate and have the proxy reload it".

### Task 3: The settings command for production

**Files:** `deploy/new-env.sh` (prod: `--tls-dir`/`--acme-webroot` become optional with defaults `<repo>/tls`, `<repo>/tls-acme`; placeholder; the printed certbot line), `.gitignore` (`/tls/`, `/tls-acme/`), `tests/deploy/test_new_env.py`.

**Interfaces:** Consumes Task 1's settings and Task 2's script path.

- [ ] Failing tests:
  - prod with no TLS options makes `tls/` and `tls-acme/` (0755), a self-signed placeholder for both names (key 0600, certificate 0644, SANs = the two names), writes both settings as absolute paths
  - a second run keeps an existing `tls.crt`/`tls.key` byte for byte
  - `--tls-dir`/`--acme-webroot` to a missing or unwritable folder is refused by option name and prints the `sudo install -d` line; nothing written
  - the "Next" output contains exactly the Global Constraints' certbot line with the names, the webroot and the absolute script path
  - `--help` describes the defaults and the placeholder
- [ ] Implement; `uv run pytest -q tests/deploy/test_new_env.py` (and its integration file if it has one, one at a time); commit "Make the production settings ready for the first certificate".

### Task 4: End to end with Let's Encrypt's test server, and the records

**Files:** an integration test (e.g. `tests/deploy/test_tls_issuance.py`) using Pebble and a certbot container (images pinned by digest, overridable by `OPENIT_TEST_PEBBLE_IMAGE`/`OPENIT_TEST_CERTBOT_IMAGE`), `docs/operations/install.md` (§2.2 rewritten to the three steps, §2.3 one line on why the relay hides addresses (MASQUERADE) and the policy-routing alternative, §4.1 examples), `docs/operations/runbook.md` (renewal check: `sudo certbot renew --dry-run`, expiry check command, other certificate sources: same folder + reload), `docs/adr/0019-*.md` (webroot + folder mount + deploy hook; options A/B/C; Docker Desktop limit).

- [ ] Integration test: proxy up with the placeholder; certbot `--webroot` against Pebble issues for both names through the proxy's port 80 with `--deploy-hook deploy/tls-renewed.sh`; 443 then presents Pebble's certificate; a forced renewal swaps it again without the proxy container changing. If Pebble cannot be wired within reason, record why in the report and keep the Task 1 reload test as the evidence.
- [ ] Docs and ADR; `tests/test_operations_docs.py` green; commit "Test issuance end to end and record how certificates are kept".
