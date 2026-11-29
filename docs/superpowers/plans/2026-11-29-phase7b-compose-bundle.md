# Phase 7 Part 2: The Install Bundle — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** An operator fills one `.env` file and one `docker compose` command brings up proxy, app, Keycloak, PostgreSQL and two vLLM servers; the whole bundle is tested on this PC with a fake model server.

**Architecture:** Official images with mounted configuration, one own image for the app. Realm applied only by keycloak-config-cli. A test override replaces the model servers with a fake OpenAI server; deploy tests drive `docker compose` from pytest.

**Tech Stack:** Docker Compose, nginx 1.30.8, Keycloak 26.8.2 + keycloak-config-cli 6.6.0-26.8.1, PostgreSQL 18.7, vLLM 0.34.0, Python 3.12.16 slim, Node 24.22.3 slim, pytest.

**Spec:** `docs/superpowers/specs/2026-11-29-phase7b-compose-bundle-design.md` — read it. Also `.scratch/phase7-deploy/carryover.md` (still valid where the spec does not change it) and `docs/research/compose-bundle.md` (measured behaviour of each tool).

## Global Constraints

- TDD: write the failing test first. Deploy tests live in `tests/deploy/`, marked `integration`, run one file at a time; each uses its own compose project name and removes containers, networks and volumes afterwards.
- Every commit passes `uv run pytest -q`, `ruff`, `mypy`, `lint-imports`; web changes also the web checks.
- Images pinned by tag and digest exactly as `docs/research/compose-bundle.md` §2 lists them.
- Published ports: proxy `0.0.0.0:80`, `0.0.0.0:443`, `127.0.0.1:8443`. Nothing else. No IPv6 publish.
- Required settings use `${VAR:?message}`; install secrets are letters, digits, `-` and `_` only. Each service gets only the variables it needs.
- Tests never publish on non-loopback addresses (override published ports to `127.0.0.1` and free ports), never pull secrets from this machine, and never put anything of the user into outside requests.
- Never rewrite commits; messages end with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Never commit `NoneCommit/`, `.env` files with values, certificates or keys. Do not edit `CLAUDE.md`.
- An unexplained tool or container failure gets at most 15 minutes, then is recorded (and reported BLOCKED if it blocks the task).

## Review Focus

1. A required setting missing or empty: compose refuses before creating containers (Task 4).
2. No client secret holds the text `${` after the realm is applied (Task 3).
3. Applying the realm again, or updating, keeps patient accounts, `key-` clients and the admin-console flow binding (Tasks 3 and 7).
4. Percent-encoded, doubled-slash and `;` variants of blocked paths stay blocked (Task 5).
5. `master` paths are refused on 443 and served on `127.0.0.1:8443` (Tasks 5 and 7).

---

### Task 1: App changes the bundle needs

**Files:** `src/openit/interfaces/api/app.py` (readiness), `src/openit/interfaces/api/security_headers.py`, `src/openit/application/api_keys.py`, `src/openit/interfaces/admin.py`, their tests.

**Interfaces:**
- `/readyz` checks each vLLM with `GET <base>/v1/models` and `Authorization: Bearer <OPENIT_VLLM_API_KEY>` (no header without a key); 200 is up.
- JSON (`application/json`, `application/problem+json`) and `text/event-stream` responses carry the CSP plus `; sandbox`; HTML and static assets keep today's CSP exactly.
- `ApiKeyService.sweep`: lists the provider's clients before reading rows; re-reads the rows right before each delete; accepts `on_deleted: Callable[[str], None] | None`.
- `openit-admin keys sweep --delete` prints `database knows X of Y key client(s)` before deleting and each deleted ID as it goes.

- [ ] Failing tests for each line (a key wrong → that model down; the sandbox only on those content types; a row added between list and delete keeps its client; output order). Implement, `uv run pytest -q`, `-m integration tests/interfaces/test_admin.py` and `tests/e2e/test_login_flow.py`, and `tests/browser/test_web_flow.py` once (CSP change). Commit "Check the model servers with their key and tighten API responses".

### Task 2: App image

**Files:** `Dockerfile`, `.dockerignore`, `tests/deploy/test_app_image.py`.

**Interfaces:**
- Image builds the web app (Node 24.22.3 slim, `npm ci --ignore-scripts`, `npm run build`; make npm >= 11.10 in that stage) and installs locked runtime Python dependencies with uv onto Python 3.12.16 slim.
- Contains: the package, `questionnaires/`, `model-prompts/`, `web/dist`; env defaults `OPENIT_WEB_DIR`, `OPENIT_QUESTIONNAIRE_DIR`, `OPENIT_PROMPTS_DIR` pointing inside the image. Runs as a non-root user; `CMD` `openit-serve --host 0.0.0.0`; `HEALTHCHECK` calling `/healthz` with `python3`; no `.git`, tests, dev dependencies, `node_modules`, `NoneCommit`, `.env`.

- [ ] Failing test: builds the image and asserts user id != 0, the absent paths, `openit-admin --help` works, env defaults set, `web/dist/index.html` present. Implement. Commit "Build the app image".

### Task 3: Realm applied by keycloak-config-cli

**Files:** `deploy/keycloak/openit-realm.json` (and any master config file), `tests/support/keycloak.py`, `tests/deploy/test_keycloak_realm.py`, `tests/deploy/test_realm_apply.py` (create).

**Interfaces:**
- Realm file: no `:` in authenticator config aliases; no `realm-management` client; `eventsEnabled` as now with `eventsExpiration` 180 days.
- config-cli runs with variable substitution on (`${VAR}`), `IMPORT_CACHE_ENABLED=false`, against Keycloak 26.8.2 started without `--import-realm`, logging in with the bootstrap service client (`KC_BOOTSTRAP_ADMIN_CLIENT_ID/SECRET`) using client credentials.
- The `master` realm gets `frontendUrl = https://<auth domain>:8443` (by config-cli or `kcadm` in the same one-shot step — whichever keeps the rest of `master` untouched).
- The realm test fixture applies the realm with config-cli (the installed way). The scope difference config-cli leaves on `openit-backend` (`service_account`) is handled in the test and recorded in a comment.

- [ ] Failing tests (`test_realm_apply.py`): secrets equal the given values and contain no `${`; the service client still logs in after a Keycloak restart; master's `frontendUrl` set and master login still works; then a user with the patient role, an admin in `openit-admins` and a `key-` client are created, one realm-file value is changed, the realm applied again: all remain, the changed value applied, `security-admin-console`'s binding still the fixed flow id.
- [ ] Existing realm suite passes on the config-cli path. Run each integration file once. Commit "Apply the realm with keycloak-config-cli".

### Task 4: Compose core and settings

**Files:** `compose.yaml` (at repo root or `deploy/compose.yaml`; pick one and keep paths relative), `deploy/openit.env.example`, `deploy/postgres/init.sh`, `tests/deploy/compose_support.py`, `tests/deploy/fake_vllm.py`, `tests/deploy/compose.test.yaml`, `tests/deploy/test_compose_core.py`.

**Interfaces:**
- Services here: `postgres` (two databases, accounts `openit` and `keycloak`, TCP `pg_isready`), `db-upgrade`, `keycloak` (`start`, `KC_HOSTNAME=https://$OPENIT_AUTH_DOMAIN`, `KC_HTTP_ENABLED`, `KC_PROXY_HEADERS=xforwarded`, health on 9000 via bash `/dev/tcp`, password list mounted from `OPENIT_PASSWORD_LIST`), `keycloak-config`, `app` (stop_grace_period 90s, shutdown grace 70, `OPENIT_KEYCLOAK_PUBLIC_URL=https://$OPENIT_AUTH_DOMAIN`, internal `http://keycloak:8080`, vLLM URLs to `vllm-a`/`vllm-b`, model key). Networks `internal` and `edge` both `internal: true`. Log anchor with the `local` driver.
- The env example lists every variable with a comment; required ones have empty values; it states the bounds (idle >= 6, stale lock above both budgets) and how to choose `OPENIT_ADDRESS_LIMITS`.
- `compose_support.py`: `bundle(tmp_path, *, env: dict[str, str] | None = None) -> Bundle` that writes a throwaway `.env` (random secrets, self-signed certs for two test domains, a test password list), starts with the test override, offers `exec`, `up`, `down -v`.
- `fake_vllm.py`: serves `/health`, `/v1/models` (key checked) and `/v1/chat/completions` (stream; A's requests with `response_format` get a valid action JSON) under the names `vllm-a`/`vllm-b`.

- [ ] Failing tests: each required variable missing or empty → `docker compose config` fails naming it; up with the override: one-shots succeed, app healthy, `/readyz` (from inside) reports database, keycloak, both models; no published ports except the override's loopback ones; app container is not root.
- [ ] Implement; commit "Bring up the database, login server and app with compose".

### Task 5: The proxy

**Files:** `deploy/nginx/` (templates, `limits-on.conf`, `limits-off.conf`), `compose.yaml`, `tests/deploy/test_proxy.py`.

**Interfaces (spec §6):** service domain → app, auth domain → Keycloak; TLS 1.2/1.3 with explicit ciphers; one HSTS header (1 year) on both; HTTP redirects screen paths only, `/api` refused; TRACE refused; `X-Forwarded-*` overwritten; body size limit; no buffering of SSE; no response cache; app headers passed unchanged; access log off, error log `warn`, `limit_req_log_level info`; `;` in any auth-domain path refused; the four account REST `DELETE` paths refused; service domain `/metrics`, `/readyz` refused; auth domain allowlist (`/realms/openit/`, `/resources/`, `/.well-known/`, what the openit admin console needs under `/admin/`); a second server on container port 8443 (published `127.0.0.1:8443`) with every auth path; `limit_req` on login-action, registration and token paths only when `limits-on`; `include .../limits-${OPENIT_ADDRESS_LIMITS}.conf` so any other value stops nginx. `OPENIT_FORWARDED_ALLOW_IPS` is the proxy's fixed address on `edge`. Network `public` only for the proxy.

- [ ] Failing tests: each blocked path and variant (percent-encoded, `//`, `;`, trailing slash) → refused, allowed paths reach their service; headers present once; `/api` over HTTP refused; `limits-on` gives 429 after the burst and `off` never; bad value → proxy does not start; the app sees the client address the proxy forwards; an SSE turn arrives in pieces.
- [ ] Commit "Put nginx in front of the bundle".

### Task 6: Stricter CSP on Keycloak's screens

**Files:** `deploy/keycloak/openit-realm.json` (`browserSecurityHeaders`), `tests/deploy/test_proxy.py` or a browser test.

- [ ] Add at least `base-uri 'none'; object-src 'none'` and the strictest script restriction 26.8.2's login, registration, OTP setup, account console and admin console work under. Browser-check every screen for CSP refusals. If no script restriction works without breaking screens, keep `base-uri`/`object-src`, report DONE_WITH_CONCERNS with the evidence (the controller asks the user about an exception). Commit "Tighten Keycloak's content policy".

### Task 7: Model services

**Files:** `compose.yaml`, `deploy/models/fetch.sh` (or `.py`), `deploy/vllm/` (entrypoint waiting for A), `tests/deploy/test_models.py`.

**Interfaces (spec §10):** `models-fetch` (vLLM image, `download` network) downloads only the two weight folders of `OPENIT_HF_REPO` at `OPENIT_HF_REVISION` (a full commit hash) with `OPENIT_HF_TOKEN` into a named volume, skips what is there; with `OPENIT_MODELS_DIR` set it downloads nothing; neither or both → exits non-zero saying which. Both vLLM services serve the local folders with `HF_HUB_OFFLINE=1`, served names `openit-a`/`openit-b`, `--max-model-len` from `OPENIT_A_MAX_MODEL_LEN` (5120)/`OPENIT_B_MAX_MODEL_LEN` (4096), `--gpu-memory-utilization` 0.45, `--api-key`, the flags of phase 3 design §11 (structured-outputs backend, chat template kwargs), GPU reservation `count: all`; `vllm-b` waits for A's `/v1/models` in its entrypoint; health via `/v1/models` with the key, long configurable `start_period`. The app does not depend on them.

- [ ] Failing tests: `docker compose config` shows the flags; the fetch script's validation and local-path no-op (run in a small image); the download mode against a small public model repository pinned to a commit (no token).
- [ ] Optional smoke, on this PC's GPU: start `vllm-a` alone from the local weights directory given by an environment variable, until `/v1/models` answers; record the result, then remove it. Commit "Serve the two models in the bundle".

### Task 8: The whole bundle, updates and records

**Files:** `tests/deploy/test_bundle_flow.py`, `docs/security/asvs-5-l2.md`, `docs/adr/0015-*.md` (config-cli and the bootstrap service client; master console on loopback), `.scratch/phase7-deploy/carryover.md`.

- [ ] Flow test, one browser engine (`tests/support/browser.py`) through the proxy: an openit admin logs in to the admin console on the public auth domain and approves a new user; the patient logs in, starts a questionnaire, gets a reply (fake model), sends one answer and sees the form; `master` refused on 443, served on 8443 with the master service of the test; `docker compose up -d --build --force-recreate` after changing an app file and an nginx file: both changes visible, the account, its session data and an API key still work.
- [ ] Records: the ASVS rows part 2 settles (each 충족 or 예외 with its test; Docker Engine >= 28 requirement; root users of official images), ADR 0015, carryover for part 3 (backup/restore, first admin, master human admin by `kc.sh bootstrap-admin`, install and runbook documents, secret rotation, password list, Compose minimum version found).
- [ ] Commit "Check the whole bundle and record it".
