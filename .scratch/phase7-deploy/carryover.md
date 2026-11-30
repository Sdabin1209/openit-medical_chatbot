# Carried over to phase 7 (deploy and operations)

Sources: phase 5 (accounts and security) rulings and reviews, and the "Phase 7" notes of the phase 4 final review (`.scratch/phase5-accounts-security/carryover.md`). Read this before designing phase 7. The ASVS rows phase 7 owns are listed at the end; turn each into 충족 or 예외 in `docs/security/asvs-5-l2.md`.

**Status 2026-11-30:** part 2 (the install bundle: `compose.yaml`, `Dockerfile`, `deploy/`, `tests/deploy/`, ADR 0015) is done. What it did is struck through or marked "Part 2:" below; what it leaves to part 3 is collected in "For part 3" at the end. It settled 32 of the 49 ASVS rows.

**Status 2026-11-30, part 3:** part 3 (backups and restore, the first admin and master lockout, the release check, request-smuggling tests, the install and operations documents: `deploy/backup/`, `deploy/restore.sh`, `deploy/keycloak/first-admin.sh`, `deploy/release-check.sh`, `docs/operations/install.md` and `runbook.md`, ADR 0016) is done. What it did is struck through or marked "Part 3:" below, with a pointer. It settled the last 17 ASVS rows: 15 충족, 2 예외 (7.4.2 by Q87 item 19; 16.2.4 by part 3's judgment, not a user decision). What is left is collected in "After phase 7" at the end. "install §n" and "runbook §n" are the sections of the two documents in `docs/operations/`.

## Release gates

Until these two tests exist and pass, the deployment is open; do not release without them.

- ~~The proxy test that refuses the four account REST `DELETE` paths (ruling R23, "Proxy" below).~~ MET: `tests/deploy/test_proxy.py::test_no_spelling_of_the_account_credential_delete_gets_through`.
- ~~The compose test that Keycloak does not start with an unset install value (ruling R7, "Keycloak" below).~~ MET: `tests/deploy/test_compose_core.py::test_compose_refuses_a_missing_install_value` (every required value, empty and unset) and `test_realm_apply.py::test_an_unset_install_value_stops_the_apply`.

Fixed first, from the final re-review of phase 6 (done in part 1 of phase 7, 2026-11-29; kept as the record):

- ~~**An old tab is not cleared when someone else logs in on the same browser** (shared PC). It keeps the previous patient's data, and its reads use the new cookie. Fix: a `{type: "login", login}` message in `web/src/sessionChannel.ts` (and `read()`), sent when the session loads; a tab holding another login moves to the replaced screen. Do not reuse `seen`. Update the ASVS 14.3.1 wording.~~ DONE (`login` message; browser test `test_a_newer_login_clears_the_older_tab`; ASVS 14.3.1 updated).
- ~~**The time-limit warning can cover the tab row on narrow screens** (WCAG 2.4.11, AA). `.session-warning` and `.tab-list` both stick at `top: 0`. For example `body:has(.session-warning) .tab-list { position: static; }`, and check focus under the banner.~~ DONE (rule in `base.css`; browser test `test_the_expiry_warning_leaves_the_tabs_and_the_questions_reachable`). Focus under the banner with a real keyboard and screen reader stays a human check (checklist 2.4.11).
- ~~`web/src/pages/ReplacedPage.tsx` passes the current path to `location.replace` without the internal-path check: use `/` when it starts with `//`.~~ DONE.
- ~~Smaller: the warning is inert while a confirm `<dialog>` is open.~~ DONE (the dialog closes when the warning shows; browser-tested).

## From the phase 7 part 1 re-review

Small behaviour changes, each needs its own test:

- ~~`keys sweep --delete`'s 10 s settle is not a guarantee: an issue slower than that loses its client. Re-check the row right before each delete, or word the docstring and ADR 0010 accordingly.~~ DONE (part 2, task 1: the row is re-read before each delete).
- ~~`keys sweep` reads rows before listing clients, so a key issued in between looks row-less in the list; list the clients first.~~ DONE (part 2, task 1).
- ~~`keys sweep --delete` should print the "database knows X of Y" line and each deleted ID as it deletes.~~ DONE (part 2, task 1).
- ~~A wrong `OPENIT_VLLM_API_KEY` looks healthy (`/health` is unguarded): readiness or a smoke turn must use `/v1`.~~ DONE (part 2, task 1: `/readyz` and the model servers' healthcheck use `/v1/models` with the key).
- Put the setting bounds (idle >= 6, stale lock above both turn budgets) in the settings sample and the upgrade notes. **Part 2:** in `deploy/openit.env.example`. ~~The upgrade notes are part 3's.~~ **Part 3:** runbook §1 points at the bounds in install §4.8.

## Rate limits at the proxy (ruling R22, ASVS item 18, Q87; ASVS 2.4.1, 6.1.1, 6.3.1)

- Nothing limits credential stuffing (one try on each of many accounts) or automated signup today. Keycloak's lockout is per account, and the app's `auth` limit covers only the app's `/auth/login` and `/auth/callback`; passwords and OTPs go straight to Keycloak's forms on `auth.<domain>`. 25 of 25 registrations from one address were accepted in 1.4 s. **Part 2:** closed with `OPENIT_ADDRESS_LIMITS=on`; with `off` it stays open (ADR 0014).
- **The proxy is nginx** (Q87, ADR 0012). Read `docs/research/reverse-proxy-choice.md` before designing: it has the tested config sketch and the pin `nginx:1.30.8-alpine-slim@sha256:e9eaa7298465eab06d618c51556fdcf3fb5061f9ff40bd28ee898fbd7ee7f900` (stable). Re-check nginx.org/en/security_advisories.html when phase 7 starts and move the pin to a fixed release if a newer advisory applies. **Part 2:** pin kept; nginx advisories rechecked in task 5 (1.30.8 not affected).
- **Settle client addresses on WSL2 first** (report §6, measured): with Docker Desktop on WSL2 every client appears as the Docker gateway, so per-IP limits (proxy and app) become one shared bucket that an attacker can fill to block everyone's login. Decide which Docker setup WSL2 installs support, test from a second device, and set limit values for setups that hide addresses; ask the user if it changes requirements §9. **Part 2:** settled by Q91, Q92 and ADR 0014.
- ~~`limit_req` by address on `auth.<domain>`: the login and OTP form posts (`/realms/openit/login-actions/*`), registration, and the token endpoint (API-key client secrets are not covered by brute-force protection either).~~ DONE (`test_proxy.py::test_on_limits_login_registration_and_token_by_address`; also `revoke`, `ext/ciba/auth`, `ext/par/request`, `auth/device`).
- ~~Write the configured values into appendix B of the checklist.~~ DONE.
- Check that the proxy sees the real client address (WSL2 and Docker may hide it, which would put everyone in one bucket). **Part 2:** checked from a container on the public network (`test_proxy.py::test_the_app_limits_each_client_by_its_own_address`). Not checked on a real Linux host with outside clients (After phase 7; runbook §11).

## Proxy (nginx instead of Caddy, Q87)

- ~~Two hosts (Q84, ASVS 3.5.4): `auth.<domain>` goes to Keycloak, `<domain>` to the app.~~ DONE (`tests/deploy/test_proxy.py`).
- ~~**Block `DELETE` on both `/realms/openit/account/credentials/*` and `/realms/openit/account/v1alpha1/credentials/*`, each with and without a trailing slash,** on `auth.<domain>` (7.5.1, ruling R23). Keycloak serves the same account REST API under both, and removes an OTP credential there without re-authentication. A deploy test sends each of the four paths through the proxy; `tests/deploy/test_keycloak_realm.py::test_account_rest_removes_otp_without_reauthentication` lists them (the versioned one with a trailing slash answers 404 today; block it anyway). Matching only the unversioned path leaves the gap open. The re-review found `;` parameters and percent-encoded variants answered 400 by Keycloak; check how the proxy normalizes paths before matching. The account console UI does not call these (26.8.2 removes credentials through `kc_action=delete_credential`, which re-authenticates); on a Keycloak upgrade, look for new version segments.~~ DONE (`tests/deploy/test_proxy.py`).
- ~~**Block `/metrics` from outside** (part 1 added it to the app; it is not behind a login). Restrict the methods the proxy passes to the ones the app uses (no TRACE, no unlisted methods); the metrics label bounds the method, but the proxy is the first line.~~ DONE (`tests/deploy/test_proxy.py`).
- ~~**nginx reads `OPENIT_ADDRESS_LIMITS` (`on`/`off`, ADR 0014):** `on` applies `limit_req` by address; `off` (Docker Desktop) applies none by address. Same value as the app's setting, from one install variable. The ASVS rows 2.4.1, 6.1.1, 6.3.1 are written as "on: proxy and app limits / off (Docker Desktop): exception"; the proxy part is still yours.~~ DONE (`tests/deploy/test_proxy.py`).
- ~~Block `/readyz` from outside (13.4.5). It names the components. Keycloak's management and metrics endpoints stay inside too.~~ DONE (`tests/deploy/test_proxy.py`).
- No response buffering for `text/event-stream`, and forward client disconnects to the app. **Part 2:** buffering off (`test_proxy.py::test_a_reply_arrives_as_it_is_spoken`); the client disconnect is nginx's default and is not tested (After phase 7; runbook §11).
- ~~A request body size limit (nginx `client_max_body_size`). The app bounds only the CSRF form read; JSON bodies, also on web routes, are read before authentication (ruling R14, 15.2.2).~~ DONE (`tests/deploy/test_proxy.py`).
- **Which layer sends which security header** (phase 6): **Part 2:** done as written: nginx adds nosniff and a policy only where an answer has none (its own answers, 502, 504), plus a second policy `frame-ancestors 'self'` on Keycloak's three framed pages (`login-status-iframe.html`, `3p-cookies/step1.html`, `step2.html`, with the trailing slash Keycloak also serves; exact paths of the openit and master realms in a non-regex `map`), which Keycloak sends without one (ASVS 3.4.6). A realm added later would need its paths there; the app adds `sandbox` for JSON and SSE; HSTS once (`test_proxy.py::test_every_answer_carries_one_of_each_security_header`).
  - The app sends `Content-Security-Policy`, `X-Content-Type-Options: nosniff` and `Referrer-Policy: no-referrer` on every response of its own (`interfaces/api/security_headers.py`). nginx adds none of the three on the app host: a second CSP applies beside the first and drifts from it.
  - nginx sends HSTS (one year, subdomains) on both hosts. Keycloak already sends one; check that a response carries it once.
  - CSP `sandbox` for API responses (3.2.1) is not there yet. If phase 7 uses it, add the directive to the **app's** policy for the JSON and SSE routes, not in nginx. A `Sec-Fetch-*` rule instead would be a request check and may live in nginx.
  - Keycloak's host: Keycloak sends its own headers, from the realm's `browserSecurityHeaders`. nginx adds no CSP there either (see "Keycloak" below, 3.4.3).
- **Keep the app's caching:** `/assets/*` (content-hashed names) answers `public, max-age=31536000, immutable`; everything else `no-store`. The proxy passes both through, overrides neither, and keeps no response cache of its own. **Part 2:** DONE (`test_proxy.py::test_the_apps_headers_pass_unchanged`).
- ~~Port 80 redirects user pages only; `/api` is refused, not redirected (4.1.2). Overwrite `X-Forwarded-*` (4.1.3). Block TRACE, no directory listing, no response cache.~~ DONE (`tests/deploy/test_proxy.py`).
- ~~TLS 1.2 and 1.3 with the operator's publicly trusted certificate (12.x). nginx: name `ssl_protocols` and `ssl_ciphers`.~~ DONE (`tests/deploy/test_proxy.py`).

## Web screens (phase 6)

- **Open a questionnaire in a real Firefox** before release (start one, answer a few items, look at the form). Playwright's Firefox segfaults under axe on that screen; it never did without axe, but no real Firefox release has been tried. Still open (After phase 7; runbook §11).
- **Session limits reach the page:** `/account/session` gives the idle limit and the time left from `OPENIT_SESSION_IDLE_MINUTES` and `OPENIT_SESSION_MAX_HOURS`, and the page clears itself by them (ASVS 14.3.1). Changing them needs no web change. The page warns five minutes before either end (WCAG 2.2.1), so an idle limit of five minutes or less would show the warning all the time.
- ~~**`OPENIT_WEB_DIR`** points at the built web app. Unset, the app serves the API only; set without an `index.html`, it does not start. The app image sets it.~~ DONE (the image sets it; `test_app_image.py::test_environment_defaults_point_inside_the_image`).
- ~~**Node build stage:** a multi-stage Docker build runs `npm ci --ignore-scripts` and `npm run build` in `web/` and copies only `web/dist` into the app image. The runtime image has no Node. Pin the Node image by digest and use **npm >= 11.10** in it (`web/package.json` `engines`): older npm ignores `min-release-age`.~~ DONE (`Dockerfile`; npm 11.19.1 in the build stage).
- ~~**`npm audit` step** before a release, beside the Python dependency check (15.1.x, 15.2.1).~~ **Part 3:** DONE: `deploy/release-check.sh` checks `web/package-lock.json` and `uv.lock` with Trivy, no separate `npm audit` (runbook §3; ASVS 15.2.1 충족).
- ~~**Settings sample must list** `OPENIT_ADDRESS_LIMITS` (required, no default), `OPENIT_VLLM_API_KEY` and `OPENIT_SHUTDOWN_GRACE_SECONDS`, with their bounds (part 1).~~ DONE (`deploy/openit.env.example`, `test_compose_static.py`).
- **`OPENIT_API_KEY_ISSUE_MAX_SESSION_MINUTES`** (`api_key_issue_max_session_minutes`, default 10): how recent a web login must be to issue an API key (ASVS 7.5.1). Put it in the settings sample and the install document; bound it to a positive number. **Part 2:** in the sample with its bound. **Part 3:** install §4.8.
- **Korean screens stop at the `openit` realm** (Q39). The `master` realm and its admin console stay English: the realm file does not configure them. Say so in the install document, or turn internationalization on for `master` at install. The account console of `openit` is Korean except these strings of Keycloak 26.8.2 (checked 2026-11-29): the page title "Account Management", the client name "Account Console" (device activity and applications pages; a realm setting could rename the client), and the accessible names "navigation", "Global", "credential list", "device-sessions-content" and "Details". The realm's `displayName` "openit" heads the login pages. **Part 3:** DONE (install §7; the master realm is not translated; `test_content_policy.py` meets its English login).
- **Keycloak accessibility findings** (axe, 26.8.2, not fixed by us): the account console's language picker (`label-content-name-mismatch`) and its row menu button on a phone (`button-name`). `tests/browser/test_web_flow.py` lists them as known; recheck on a Keycloak upgrade. **Part 3:** in the upgrade notes (runbook §1).
- **Browser tests** need `web/node_modules` (they build `web/dist`) and the Playwright image; the server inside it downloads `playwright` with `npx` at each session, so they need network.

## The model servers (ASVS item 12, Q87)

- ~~vLLM A and B are on the compose internal network only, with no published host port.~~ DONE (`test_models.py::test_each_model_server_serves_its_folder_with_the_flags`).
- Start both with `--api-key` (or `VLLM_API_KEY`), and have the app read the key from `OPENIT_VLLM_API_KEY` (a `SecretStr`, done in part 1; **name it in the settings sample**, and give vLLM and the app the same random value). It guards only some path prefixes (`/v1` and others; vLLM 0.34.0), so the closed ports stay the main control. **Part 2:** DONE with `VLLM_API_KEY` (not on a command line). Real vLLM 0.34.0 refusing a request without the key is unchecked (GPU checklist).
- The exception to 13.2.1 stays (Q23 read to include authentication).

## The app container

- ~~**Exactly one app process** (ADR 0004). The turn queue, `clear_all_locks` at startup, the rate limits, the login cache, the API-key lock (ruling R6) and the per-session refresh lock (refresh tokens rotate, Q87) all live in it. No replicas, no overlapping rolling update. If that ever changes, the orphan sweep needs a grace period instead of the lock.~~ DONE (one `app` service, no replicas; the update command recreates it, it does not overlap).
- ~~Run `openit-serve --host 0.0.0.0` (there is no workers flag; keep it that way).~~ DONE (`test_app_image.py::test_declares_command_and_healthcheck`).
- ~~**`OPENIT_FORWARDED_ALLOW_IPS` is the proxy's address**, with a deploy test. Otherwise every client shares the proxy's address and one `bearer` and `auth` bucket, so a second patient is refused (requirements §6).~~ DONE (`test_proxy.py::test_the_app_believes_forwarded_headers_from_the_proxy_alone`, `::test_the_app_limits_each_client_by_its_own_address`).
- ~~**Migrations:** the app refuses a DB behind head, so compose needs a one-shot `openit-admin db upgrade` before the app starts. That is the 갱신 command (§9).~~ DONE (one-shot `db-upgrade`; `test_compose_core.py::test_the_update_command_runs_the_one_shots_again`).
- ~~**`OPENIT_PATIENT_ROLE` equals the role in `openit-web`'s `scopeMappings`** (realm file; default `patient`), or every web session is refused (ADR 0011). Leave it unset in the install unless the realm file changes with it.~~ DONE (the bundle leaves it unset).
- ~~**No HTTP proxy variables.** The app's httpx clients and Authlib honour `HTTP_PROXY`. The app container sets none, or sets `NO_PROXY` for Keycloak and vLLM, so client secrets and patient words stay inside.~~ DONE (`test_compose_core.py::test_the_app_is_not_root_and_has_no_proxy_settings`).
- ~~**Never start the app against an empty, new or foreign database while Keycloak holds keys:** the startup cleanup deletes them.~~ No longer needed (Q93): the automatic cleanup never deletes a key client without a row; it warns `cleanup:rowless_clients`. Keep the warning in the runbook.
- ~~**Add a guard in code first (phase 5 final re-review, ruling R30):** run the row-less client sweep only when at least one key row's `client_id` is among the listed clients. A key client with no row cannot authenticate to the app, so keeping it is harmless, while a recreated, half-restored or foreign database would otherwise delete every patient's key. `db upgrade` as a one-shot compose service makes that route realistic.~~ Superseded in part 1 (Q93): the cleanup no longer deletes row-less clients at all; `openit-admin keys sweep [--delete]` does, with the guard.
- ~~**Health checks:** the container healthcheck calls `/healthz`. `/readyz` (DB, Keycloak, vLLM) is for readiness and monitoring only: vLLM being down must not restart the app.~~ DONE (the app does not wait for the models, `test_models.py::test_model_b_waits_for_model_a_and_the_app_waits_for_neither`).
- **Shutdown (app side DONE in part 1: `timeout_graceful_shutdown` 70 s, `OPENIT_SHUTDOWN_GRACE_SECONDS`; the compose part stays):** ~~set uvicorn's `timeout_graceful_shutdown` (`openit-serve` does not set it yet) and compose `stop_grace_period` above the longest turn (about 60 s), so in-flight turns save or discard cleanly.~~ Still to do: **compose `stop_grace_period` above the app's 70 s shutdown grace** (for example 90 s), and name `OPENIT_SHUTDOWN_GRACE_SECONDS` in the settings sample. **Part 2:** DONE: `stop_grace_period` 90 s on app and proxy, `OPENIT_SHUTDOWN_GRACE_SECONDS` in the sample (`test_compose_core.py::test_every_service_rotates_its_log_and_restarts_as_its_kind`).
- ~~**Settings:** `database_url` as `SecretStr`; bounds on settings: `turn_concurrency >= 1`, positive budgets and session lifetimes, `stale_lock_seconds` above the longest turn, `model_error_retention_days >= 1`.~~ DONE in part 1.
- **Metrics:** `/metrics` with the standard HTTP metrics (bounded labels) is DONE in part 1; **nginx must block `/metrics` from outside and restrict the methods it passes** (see the proxy list). Keep FastAPI's OpenTelemetry module off (`FASTAPI_OTEL_AUTO_CONFIGURE` unset) unless it is chosen as the "API 서버 표준 라이브러리의 기본 HTTP 지표" of §9; check that it records no exception messages. Architecture design §5 names `prometheus-fastapi-instrumentator`. Metrics are not exposed outside. **Part 2:** blocked outside and methods restricted (`test_proxy.py::test_metrics_and_readiness_stay_inside`, `::test_the_app_gets_only_the_methods_it_uses`); `FASTAPI_OTEL_AUTO_CONFIGURE` is not set. **Part 3:** how to attach Prometheus is install §10 (requirements §9; untested).
- ~~Image: no `.git`, no tests or development dependencies, no debug or reload (13.4.1, 13.4.2, 15.2.3).~~ DONE (`test_app_image.py::test_has_no_source_control_tests_dev_tools_or_secrets`).

## Keycloak

- ~~**Compose must refuse to start Keycloak** unless `OPENIT_PUBLIC_BASE_URL`, `OPENIT_WEB_CLIENT_SECRET` and `OPENIT_BACKEND_CLIENT_SECRET` are set and non-empty, with a deploy test that no literal `${` reaches a client secret (ruling R7). An unset value stays as the public string `${OPENIT_WEB_CLIENT_SECRET}` and the import still succeeds.~~ DONE (release gate above).
- ~~`start`, not `start-dev`. `KC_HOSTNAME` is the public `https://auth.<domain>`.~~ DONE (`compose.yaml`; `test_compose_core.py::test_the_realm_holds_the_install_values_and_public_addresses`).
- ~~**Behind the proxy, Keycloak needs its proxy settings** (`KC_PROXY_HEADERS`, `KC_HTTP_ENABLED`). Without them its events record the proxy's address, not the client's.~~ DONE, with `KC_PROXY_TRUSTED_ADDRESSES` = the proxy (`test_proxy.py::test_the_client_cannot_name_its_own_address`, `::test_keycloak_believes_forwarded_headers_from_the_proxy_alone`).
- **App and Keycloak clocks** must agree within 5 s (Q87): a Keycloak clock more than 5 s behind the app refuses every login (`auth:callback:StaleAuthentication`), and one ahead widens the window by as much. On one host they share the clock. If Keycloak moves to another host, both hosts need NTP synchronisation. **Part 3:** DONE: install §8 (untested; ASVS 16.2.2 충족).
- ~~**Two distinct Keycloak URLs (design §15.5).** Every test so far gives the same address as public and internal (two addresses only against the fake). A compose test must check the login and the introspection with `keycloak_public_url` and `keycloak_internal_url` different.~~ DONE (`test_compose_core.py::test_the_realm_holds_the_install_values_and_public_addresses`, `test_bundle_flow.py`).
- ~~**Realm updates** go through `keycloak-config-cli` as a one-shot compose service, re-applying the same JSON (design §15.13). The import runs only at the first start.~~ DONE, and the first install too: there is no import at start (ADR 0015).
- **Realm changes still to make** (keep `tests/deploy/test_keycloak_realm.py` passing):
  - **A stricter CSP on Keycloak's screens (3.4.3, moved from phase 6).** Measured 2026-11-29 on 26.8.2 with the realm file: the login, registration, wrong-password, account console and error pages all send `Content-Security-Policy: frame-src 'self'; frame-ancestors 'self'; object-src 'none';` (with `X-Content-Type-Options: nosniff`, `X-Frame-Options: SAMEORIGIN`, `Referrer-Policy: no-referrer`, HSTS one year with subdomains). There is no `base-uri`, `default-src` or `script-src`, and the pages carry 3 to 7 inline scripts, an import map among them; none has a `<base>` element. Set `browserSecurityHeaders.contentSecurityPolicy` in the realm file: at least `base-uri 'none'` and `object-src 'none'`, and a script restriction if the 26.8.2 themes work under one. Inline scripts rule out a bare `script-src 'self'`; find out whether Keycloak can send nonces or whether hashes hold, and if neither works, ask the user about an exception. Check every screen in a browser (login, registration, OTP setup, account console) for CSP refusals, and test the headers. **Part 2:** DONE: `base-uri 'none'`, `object-src 'none'`, `script-src 'self' 'unsafe-inline'` on both realms; `'unsafe-inline'` is the user's exception (Q95, 2026-11-30, no custom theme). ASVS 3.4.3 = 예외.
  - An event retention (`eventsExpiration`); events, with usernames and IP addresses, grow without limit today. **Part 2:** DONE: 180 days for user events (`test_realm_apply.py::test_applying_the_same_files_puts_the_files_values_back`). Admin events have no expiry, kept as the temporary-password control (Q85).
  - Consider `sslRequired: all` behind the proxy. **Part 2:** considered and kept `external`: the app calls Keycloak over http inside (design §7).
  - Phase 5 already set `max_auth_age=0`, turned recovery codes and the `account` client's flow off, made the RSA keys 3072 and narrowed `openit-web`. The file now names `requiredActions` and the key providers, and naming any replaces all of Keycloak's defaults: after a Keycloak upgrade, add new default required actions to the file.
- `openit-backend`'s `manage-clients` stays (ASVS item 17, Q87, accepted; ADR 0010, residual risk 3). Fine-grained admin permissions v2 cannot scope it to `key-` clients. A later hardening candidate is `create-client` only (`docs/research/asvs-exception-options.md`, item 17).
- **Password blocklist for production:** mount it at `data/password-blacklists/openit-common-passwords.txt`. At least the top 3,000 passwords that fit the policy (15 or more), an offline breached list, and the context words of the checklist's appendix C (6.2.4, 6.2.11, 6.2.12). The committed file is five test entries. **Part 2:** the file is the required setting `OPENIT_PASSWORD_LIST`, and Keycloak does not start without a readable non-empty file (`test_compose_core.py::test_keycloak_does_not_start_without_a_password_list`). **Part 3:** how to make the production list is install §9; the list itself stays the operator's file, outside the repository (requirements §14). Untested; ASVS 6.2.4, 6.2.11, 6.2.12 충족.
- **Check the blocklist's false-positive rate** once the production list is mounted. Keycloak's blocklist is a Bloom filter: with the 5-line test file, the final review saw an ordinary passphrase ("a brand new long passphrase") refused as blacklisted, as were 2 of 300 random strings. **Part 3:** the check is install §9.3 (untested).

## Install and the first admin

- **Generate `session_secret` and the client secrets as random values at install;** the settings accept any non-empty string. **Part 3:** install §4.3.
- ~~The first admin is made at install, with the password shown once (Q59). Admins need OTP (Q83): put the user in `openit-admins` and check that the first login demands the OTP setup.~~ **Part 3:** DONE: `docker compose run --rm --no-deps keycloak-master /opt/openit/first-admin.sh <username>` (install §6, `tests/deploy/test_first_admin.py`).
- **Admins are new dedicated accounts** (ASVS item 16, Q87; the runbook rule below applies to the first admin too). **Part 3:** runbook §6.1; the first-admin command refuses a username that exists.
- ~~Delete the bootstrap admin of the master realm afterwards (6.3.2). The master realm is outside Q83; decide how the operator protects it.~~ Superseded in part 2 (ADR 0015): no human bootstrap admin is made; the install logs in as the master service client `openit-config`, and master is reached only on the server's `127.0.0.1:8443` (Q94). A human master admin, when needed, comes from `kc.sh bootstrap-admin user`. **Part 3:** runbook §6.3 (untested); master now has the openit realm's brute-force lockout, set on every install and update (`test_realm_apply.py::test_a_master_user_is_locked_out_after_the_failures_the_file_allows`).

## Install document and settings (Q87)

- **Parent domain warning** (item 1): do not share the parent domain of `auth.<domain>` with services that are not trusted. Keycloak's cookies have no `__Host-` prefix, so another subdomain could plant a cookie of the same name. **Part 2:** in the sample's `OPENIT_AUTH_DOMAIN` comment. **Part 3:** install §2.1.
- **Log driver and destination** (item 13): the install settings let the operator change the container log driver and where it sends (for example `journald` or a syslog server). No external SaaS. A copy off the server is the operator's job. **Part 2:** one `x-logging` block (`local`, 10m x 5); the operator replaces it with an override file. **Part 3:** install §11 (untested); `keycloak-master` stays on `local`, since its `run --rm` output carries secrets.
- **Backend secret management** (item 17): generate `openit-backend`'s secret (and the other secrets) randomly, restrict the settings file's permissions, rotate yearly and on suspected leak, and check the admin events for client changes. **Part 2:** the sample says random values and `chmod 600`. **Part 3:** rotation and the admin-event check are runbook §4 (untested).

## Operator runbook

**Part 3:** every item of this section is in `docs/operations/runbook.md`: disable then end sessions §5.2; the incident order and key revoke §5.1; restore together and the sweep comparison §2.2-§2.3 (`deploy/restore.sh` lists the sweep at the end; ADR 0016); one realm per app database §2.3; admins as new dedicated accounts and the browser profile §6.1 and install §6; temporary password and the OTP-loss identity check §5.3; cleanup events §10; secret rotation §4; how an API user gets a token §5.4; upgrade notes §1. Still open from it: opening the admin console with a live SSO session after an update (runbook §11).

- **After disabling an account, end its sessions** (Sessions, Logout all sessions). Disabling refuses it at once but keeps the SSO session, which works again if the account is enabled again (7.4.2).
- **Account incident runbook: include "Logout all sessions"** (ASVS item 19, Q87), as its own step for a compromised or disabled account, before it is enabled or approved again.
- **Before re-approving a compromised account, remove its API keys** (ruling R27, ADR 0010 risk 4). Removing the `patient` role or disabling the account only pauses them: the same secrets work again afterwards. Keycloak does not show whose a `key-<uuid>` client is.
  - Order (Q86, Q87): (1) remove the `patient` role, which blocks new key issue (the command is a separate process and does not share the app's lock); (2) `openit-admin keys revoke --owner <the user's ID on the user's page in the Keycloak admin console>`; (3) Logout all sessions; (4) reset the password; (5) approve again. The order is in the runbook, not enforced by the command.
  - Run it on the server inside the app image (ADR 0006); it needs `OPENIT_DATABASE_URL` and the Keycloak settings (`OPENIT_KEYCLOAK_INTERNAL_URL`, the two client secrets). Exit 0 revoked, 1 no keys for that owner, 2 bad settings, 3 identity server failed (the keys left are named by count; run it again).
  - Or the patient deletes them first. That works only while the patient is approved and enabled (`/account/api-keys` refuses otherwise), so before the role is removed.
  - A row left behind opens nothing; it stays in the patient's list and counts towards the five until the patient revokes it.
  - Decided (Q86): the `keys revoke` command above. Keys are not revoked automatically on password reset.
- **Back up Keycloak and the app DB together** (Q27: daily, 14 days), and restore them together. **Put this into the part 3 restore docs (ADR 0010):** after restoring, run `openit-admin keys sweep` and compare its row-less client IDs (not counts) with the `key-` clients in the Keycloak admin console. The app never deletes a `key-` client without a row; it logs `cleanup:rowless_clients`. Decide, then either run `openit-admin keys sweep --delete` (refuses when the database knows none of the clients; waits 10 s and re-reads the rows first) and tell those patients to issue new keys, or restore the two matching backups together. A row without a client is harmless. After restoring an older app DB, the keys issued after that backup have no row: the app refuses them and never deletes them by itself (ruling R19 no longer applies); `keys sweep` lists them. `keys sweep` runs on the server inside the app image, like `keys revoke`.
- One realm must not serve two app databases: each would delete the other's `key-` clients.
- **Admins are new dedicated accounts** (ASVS item 16, Q87). Make a new account for each admin and put it in `openit-admins` before its first login. Never grant admin to a patient account or to any account that has logged in before; an admin who is also a patient has two accounts.
  - Use a browser profile of its own for the admin console: while another account is logged in in the same browser, the console refuses the admin's login ("You are already authenticated as different user", K24).
  - Why: the admin console has its own login flow (`openit admin console`, no cookie step), so a live SSO session opens nothing there and the console asks for the password and OTP each time it is opened or reloaded. That covers new logins only. Someone who logged in at the admin console with a password alone *before* being granted admin holds that console's tokens, and they act as admin right after the grant (measured on 26.8.2: the same access token and a refreshed one).
  - If admin was ever granted to an existing account, end its sessions at once (Sessions, Logout all sessions, or `POST /admin/realms/openit/users/{id}/logout`).
- **Check the admin console binding after every realm update.** The realm file binds `security-admin-console` to the flow by a fixed flow id. Confirm that `keycloak-config-cli` keeps the binding when it re-applies the file (it may recreate a changed flow with a new id); add a deploy test that, after an update, reads the client's `authenticationFlowBindingOverrides` and opens the console with a live SSO session. **Part 2:** the deploy test exists: `test_realm_apply.py::test_applying_again_keeps_what_was_made_since` changes the console's, the browser's and the direct grant's flows, then checks the bindings by id and that an admin without OTP gets no token by password. Opening the console with a live SSO session after an update is not in it.
- Temporary password (Q42, Q85): a random value, handed over directly, with "Temporary" on. Identity check before removing someone's OTP (6.4.4).
- Watch the cleanup logs: `cleanup:rowless_clients` (key clients kept without a row; run `keys sweep`), `cleanup:idp_unavailable` and `cleanup:all_owners_missing` mean that run removed nothing, neither a row nor a client (rulings R20, R28). An owner check that always fails stalls the whole cleanup, as do rows that all belong to deleted patients when there are two or more of them. A row of a deleted patient whose client is already gone is never removed by the cleanup.
- Secret rotation (checklist appendix G): client secrets, `session_secret`, DB password, HF token; yearly and on suspected leak.
- How an API user gets a token (client credentials) and calls `/api/v1`.
- When upgrading `limits`, recheck `RateLimits.purge` (it uses `MemoryStorage.locks`). When upgrading Keycloak, rerun the container tests: the introspection behaviour the app relies on is not documented.

## Backups, logs, supply chain

- ~~**One DB account per service** (app, Keycloak): today one DB password has three holders (11.1.1, 13.2.2).~~ DONE (`test_compose_core.py::test_each_database_account_opens_its_own_database_only`).
- Choose the log processor and the Keycloak log format (16.2.4), and list every layer in the inventory before calling 16.2.3 met. **Part 3:** left to the operator with the copy off the server (install §11); ASVS 16.2.4 is 예외 (part 3's judgment, not a user decision).
- ~~Access control on backups; they hold health data and plaintext session tokens.~~ **Part 3:** DONE (rounds 0700/0600 root, `test_backup.py::test_a_round_is_roots_and_readable_by_root_only`; install §4.6, runbook §2.1; ASVS 14.2.4 충족). Revisit encrypting the tokens in the DB (design §5): still open (After phase 7).
- Fill the log inventory (appendix K) for the proxy, PostgreSQL and vLLM, with retention and access (16.1.1, 16.4.2). Host clock sync (16.2.2). A copy off the server is the operator's job (16.4.3). **Part 2:** filled, except whether vLLM 0.34.0 logs request content (GPU checklist). Host clock sync and the copy off the server stay part 3's. **Part 3:** DONE: the vLLM line from the GPU run (one access line per request; request content checked for the real-model test and one start only), `backup` and `keycloak-master` added; NTP install §8; the copy off the server runbook §2.1 and install §11 (ASVS 16.1.1, 16.2.2, 16.4.2 충족).
- ~~DB accounts with least privilege, no default credentials, secrets mounted per service, file permissions on the settings file, internal network only, outbound allowlist (13.2.x, 13.3.x, 12.3.3).~~ DONE (ASVS 13.2.2-13.2.5, 13.3.2; `test_compose_core.py::test_each_service_gets_only_its_own_secrets`). The settings file's permissions are the operator's (sample).
- ~~SBOM from `uv.lock` and the images, a dependency vulnerability check before deploy, and remediation times (15.1.1, 15.1.2, 15.2.1).~~ **Part 3:** DONE: `deploy/release-check.sh` (Trivy 0.76.2, CycloneDX per target, gate on fixable HIGH/CRITICAL, reviewed acceptance in `deploy/trivyignore.yaml`), deadlines in runbook §3.1. Deadlines and the monthly review (a part 3 ruling) in runbook §3.1. ASVS 15.1.1, 15.1.2 and 15.2.1 충족.

## Carried from earlier phases

- ~~The GPU e2e needs an overall time limit (phase 4 §15.19).~~ DONE (GPU checklist below).
- R12 interference to observe on the GPU run. Not exercised (After phase 7).

## ASVS rows owned by phase 7

2.4.1, 3.2.1, 3.4.1, 3.4.3, 3.4.4, 3.4.5, 3.4.6, 3.5.4, 4.1.2, 4.1.3, 4.2.1, 6.1.1, 6.2.4, 6.2.11, 6.2.12, 6.3.1, 6.3.2, 6.3.4, 6.4.4, 7.4.2, 7.5.1, 11.1.1, 12.1.1, 12.1.2, 12.2.1, 12.2.2, 13.2.2, 13.2.3, 13.2.4, 13.2.5, 13.3.2, 13.4.1, 13.4.2, 13.4.3, 13.4.4, 13.4.5, 14.2.2, 14.2.4, 15.1.1, 15.1.2, 15.2.1, 15.2.2, 15.2.3, 15.3.4, 16.1.1, 16.2.2, 16.2.3, 16.2.4, 16.4.2.

Exceptions with a deployment part: 12.3.1 (TLS for the weights download), 12.3.3, 13.3.1.

**Part 2 settled** 32 of them (31 충족, 3.4.3 예외; 2.4.1, 6.1.1, 6.3.1 are 예외 when installed with `off`). ~~**Still 7단계 몫** (each row says what part 3 does): 4.2.1, 6.2.4, 6.2.11, 6.2.12, 6.3.4, 6.4.4, 7.4.2, 11.1.1, 12.2.2, 14.2.4, 15.1.1, 15.1.2, 15.2.1, 16.1.1, 16.2.2, 16.2.4, 16.4.2.~~ **Part 3 settled** these 17: 충족 4.2.1, 6.2.4, 6.2.11, 6.2.12, 6.3.4, 6.4.4, 11.1.1, 12.2.2, 14.2.4, 15.1.1, 15.1.2, 15.2.1, 16.1.1, 16.2.2, 16.4.2; 예외 7.4.2 (Q87 item 19) and 16.2.4 (part 3's judgment). No row is 7단계 몫 now; the checklist's "바로 볼 틈" lists what stays open.

## For part 3 (from part 2, 2026-11-30)

Sources: the part 2 ledger (`.superpowers/sdd/2026-11-29-phase7b-compose-bundle/progress.md`), the task reports in that directory, and the ASVS rows still marked 7단계 몫.

### Backups and restore (Q27; ASVS 14.2.4)

**Part 3:** DONE: service `backup` (`deploy/backup/backup.sh`, `tests/deploy/test_backup.py`), `deploy/restore.sh` (`tests/deploy/test_restore.py`), ADR 0016, runbook §2; the volume names are in install §5.

- Daily backup of both databases (app and Keycloak) with the standard dump command, kept 14 days; restore is one command, and a test restores it. The two are backed up and restored together (see "Back up Keycloak and the app DB together" above, with the `keys sweep` step after a restore).
- Access control on the backup files: they hold health data and plaintext session tokens.
- The volume names carry the project name `openit-intake` (`openit-intake_postgres-data`).

### First admin and admins (Q59, Q83; ASVS 6.3.4)

**Part 3:** DONE: `deploy/keycloak/first-admin.sh` (install §6, `tests/deploy/test_first_admin.py`), master lockout (`set-master-url.sh`, `tests/deploy/test_realm_apply.py`), the human master admin runbook §6.3 (untested), the dedicated-account rule runbook §6.1.

- The first openit admin is made at install with the password shown once, as a new dedicated account in `openit-admins`, and its first login demands the OTP setup.
- A human admin of the master realm: none by default. When one is needed, make it with `kc.sh bootstrap-admin user` (in the Keycloak container, password from the environment, not the command line), use it on `127.0.0.1:8443`, and say what to do with it afterwards. It has no OTP.
- The rule that every admin is a new dedicated account (above) goes into the procedure.

### Install document (Q59, Q91, Q94)

**Part 3:** DONE in `docs/operations/install.md`: §1.1 supported setups, Engine 28 or later, Compose 2.40.3 or later (the lower of the two tested, not a found lower bound); §2 the two names, the parent-domain warning, the certificate and its renewal; §3 the checkout's file modes; §4 the settings (§4.5 address limits, §4.7 weights, §4.8 bounds); §6 the first admin; §7 the master console, English only, and its lockout; §8 NTP; §9 the password list; §10 Prometheus; §11 the log driver. Untested parts are marked there and in runbook §11.

- Fill `.env` from `deploy/openit.env.example` (mode 0600), every secret a new random value of letters and digits.
- Plain Linux needs **Docker Engine 28 or later** (before it, hosts on the same network reach ports published on 127.0.0.1, so 8443 would be open beyond the server). Docker Desktop with WSL integration was checked to open 127.0.0.1 only.
- **Compose version:** before the GPU run the bundle had only run on Docker Desktop's Compose 2.40.3 with Engine 28.5.1. No lower bound was found or tested. Either require 2.40.3 or later, or test an older one before naming it. The GPU run (2026-11-30) ran the bundle on Compose v5.7.1 with Engine 29.9.3. The test-only GPU override needs Compose 2.24.4 or later for `!override` (its header says where that comes from); the bundle itself still has no tested lower bound.
- `OPENIT_ADDRESS_LIMITS`: `on` on plain Linux, `off` on Docker Desktop (ADR 0014), and what `off` leaves open.
- The TLS certificate: publicly trusted, both names; after renewing it, run the update command (ASVS 12.2.2).
- **Certificate renewal:** port 80 serves only the screens' redirects, so an HTTP-01 challenge cannot pass through the proxy. Use DNS-01, or the ACME client's standalone mode with hooks that stop the proxy before and start it after. `docker compose up -d --no-deps --force-recreate proxy` takes up a new certificate without reloading the models (untested, like the update command's, below).
- ~~**Master realm logins:** the master realm has no brute-force protection and 8443 has no rate limit. Turn on brute-force protection on master, or give a human master admin an OTP.~~ **Part 3:** DONE: master has the openit realm's lockout (install §7, `test_realm_apply.py`); 8443 still has no rate limit by address.
- **The checkout's file modes:** the files mounted from `deploy/` must be readable by every user. A checkout made under umask 027 or 077 breaks Keycloak (the password list), config-cli (the realm file) and the PostgreSQL init script.
- The master console: on the server, or through an SSH tunnel of port 8443, with the auth domain pointing at 127.0.0.1 in the hosts file of the computer that opens it. The master realm and its console are English (Q39 covers the openit realm).
- Parent domain warning, log driver override, host clock sync (NTP), how to attach Prometheus (requirements §9), the production password list and its false-positive check, `OPENIT_API_KEY_ISSUE_MAX_SESSION_MINUTES` and the setting bounds.
- Weights: the three `OPENIT_HF_` settings for the private repository, or `OPENIT_MODELS_DIR`.

### Runbook additions

**Part 3:** DONE in `docs/operations/runbook.md`: proxy alone §7; secret rotation §4; failed model update §8; scope-mapping removals and dangling images §1; password list at start only §7; 504 while the app is away §7; stopping the bundle §9 (untested); logs lost on update §1 and §10; Keycloak and proxy log contents §10.

- **`docker compose up -d --no-deps proxy`** when the app or a one-shot failed: the proxy waits for a healthy app, so 8443 (the master console needed to fix it) can be down together with the app until this command.
- **Secret rotation:** the three database passwords and `OPENIT_KEYCLOAK_CONFIG_SECRET` apply at the first start only. Change each in PostgreSQL (`ALTER ROLE`) or in Keycloak (master realm, client `openit-config`) as well as in `.env`, or the next update fails. With a wrong config secret, config-cli retries for about 2 minutes and then fails, and the app does not start. The session secret follows `.env` on the next update. The two client secrets are placeholders in the realm file, so the next apply should set the new values in Keycloak too; a changed client secret on a second apply is untested.
- **A failed model update with a new revision:** both model servers stay down ("Created") until an `up` succeeds; the rest keeps running, only turns fail. The old weights stay in the volume: set the old hash back and run the update command again (no download needed). A revision change needs disk for both versions at once. Old weight folders are never removed after a folder-name change.
- **Scope-mapping removals** (and other list entries config-cli's `no-delete` keeps) need their own step: taking them out of the realm file does not take them out of an installed realm (`deploy/keycloak/config-cli.settings` lists what is kept).
- **The password list is checked only at Keycloak's start:** a list emptied while Keycloak runs is not caught until the next restart.
- While the app is stopped or recreated, a request through the proxy waits nginx's 60 s connect timeout before its 504.
- **Stopping the bundle fails running turns:** `docker compose stop` and `down` stop vllm-a and vllm-b first (they wait on models-fetch, which waits on the proxy), so a turn still running fails at the model servers. To let them end, stop the proxy first (`docker compose stop proxy`: nginx's SIGQUIT lets open connections end within its `stop_grace_period`), then the rest. Untested.
- The update command recreates every container, so the container logs from before the update are gone (copy them off first if needed).
- Every update with `--build` leaves the previous app image dangling: run `docker image prune` after it.
- Keycloak's server log has no line for a failed login: both realms have no event listener (`eventsListeners` `[]`, `test_realm_apply.py::test_a_failed_login_is_stored_as_an_event_and_never_logged`), and the events, with username and address, are stored in Keycloak's database for 180 days. Adding a listener (`jboss-logging`) in the console brings the WARN lines back until the next update. The proxy's error lines (502, 504, 413) have the client address, referrer and the query string, OIDC `code` included (ASVS appendix K).

### GPU-server checklist (requirements §12; the user opens the server)

**Part 3:** the results went into install §1.1-§1.3 and the ASVS rows (16.1.1, 13.2.1). The open items below are in "After phase 7".

Run on 2026-11-30 (about 06:40-07:20 KST) on a rented RTX A6000 reporting 49,140 MiB, with the shares at 0.225 (the 0.45 of a card reporting about 24,564 MiB); results in `docs/research/gpu-real-model-e2e.md`. The instance was terminated after the run through the provider API (2026-11-30 07:22 KST). The patient in the visit was played by an AI agent; every utterance quoted is synthetic.

- ~~vLLM 0.34.0 with these flags~~ DONE: both servers started with the bundle's arguments.
- ~~Both servers' arguments with a memory share each~~ DONE as 0.225 of a 49,140 MiB card: 9,982 MiB each at the first start, 10,632-10,702 MiB after the recreation; KV cache 20,992 tokens per server at the first start and 25,600 after the recreation (it varies between starts).
- A real 24 GB start and its KV cache: open. The 24 GB figures are an estimate that holds for a card reporting about 24,564 MiB (about 3 GB left free, so nothing else may hold GPU memory); a card sold as 24 GB that reports less gets less per server at 0.45. Before relying on 0.45, check `nvidia-smi --query-gpu=memory.total --format=csv` on the server, and read `GPU KV cache size` in the first start's log.
- ~~The private-repository download and the offline start after it~~ DONE: 210 s for both folders, then offline start.
- ~~B's real wait-then-serve~~ DONE.
- ~~`shm_size: 2gb` on a GPU~~ DONE (both servers, the visit and the real-model test). The GPU-missing start is still untested.
- ~~vLLM refuses `/v1` without the key; no request content in its log~~ DONE: 401 without or with a wrong key, on both servers. After the visit, the app, proxy and Keycloak containers that served it had no line with the visit's patient words. The vLLM containers had been recreated before that search, so their check covers only the real-model test and one later `start` (no request content; one access line per request). A whole visit against vLLM's log is not checked.
- ~~The GPU smoke test~~ DONE: `test_models.py::test_model_a_serves_the_local_weights_on_this_gpu` passed on the server (144 s).
- ~~The e2e overall time limit~~ DONE (`tests/e2e/test_real_vllm.py`, `OPENIT_E2E_TIMEOUT_SECONDS`, default 180).
- R12 interference (answers kept on an item that became disabled, Q79): not exercised; in the visit the disabled item had no stored answer yet.
- Model behaviour seen in the visit (corrections of earlier answers not applied, a CORRECT on the wrong field): a training-data matter, recorded in the research note from A's raw output (seq 23-25: A never sent the Q4_1 corrections; its one CORRECT went to Q5.answer).
- Two or more patients at once on the real models: not run.

### gpu-e2e deferred (minor findings of the run's reviews)

Not taken up in part 3 (developer tooling, not operator procedure); still open (After phase 7).

- `tools/real_visit.py` imports test helpers (`tests.deploy.proxy_support`, its private `_ToLoopback`): the tool needs the dev dependencies, and the helpers' `assert`s vanish under `python -O`.
- `setup` is not rerunnable: once it has made the user, a second run fails; use a new username.
- An event's time is that of its terminator (blank) line, not of its first line.
- `_asked` returns an empty question text silently when the current item is not in the page's items.
- The key test (`tests/e2e/test_real_vllm_key.py`) checks the module constant, not the key the clients send.
- `setup` has no offline test.
- R12 not exercised (above).
- Two or more patients at once not run (above).

### Not tested in part 2

**Part 3:** the items still open are listed in runbook §11, with the untested procedures of the two documents.

- A client disconnect reaching the app through nginx.
- The real host ports 80, 443 and 8443 (the tests publish on free loopback ports), and limits `on` on a real Linux host with outside clients.
- A renewed TLS certificate taken up by the update command.
- ~~The master refusal on 443 after the update (checked before it only);~~ DONE (`test_bundle_flow.py` checks it after the update too). No failure test for the `keycloak-master` one-shot.
- ~~HTTP request smuggling: ASVS 4.2.1 stays 7단계 몫 until a test sends conflicting `Content-Length` and `Transfer-Encoding`, a bad chunked body, and an HTTP/2 length mismatch through the proxy.~~ **Part 3:** DONE (`tests/deploy/test_proxy.py` "Request smuggling"; nginx refused or re-framed every case; `proxy_request_buffering on` and upstream `keepalive 16` are now explicit; ASVS 4.2.1 충족).
- Keycloak `/resources/` asked for a folder (ASVS 13.4.3 note).
- Keycloak screens not driven in a browser under the content policy: security keys (webauthn), credential removal confirmation, profile verification, page expired, password or OTP change started from the account console, the OTP page with two or more OTPs.
- The control-character rule sees the decoded path only: of the Korean cases in `test_proxy.py::test_korean_text_is_not_taken_for_a_control_character`, only the 4 path cases exercise it; the 3 query-only cases do not.
- A real Firefox on a questionnaire (above).
- Test containers (postgres, playwright, ryuk) publish on all interfaces (pre-existing, tests only).
- `test_compose_static.py` is not marked integration and runs in the plain suite only.

### Supply chain (ASVS 15.1.1, 15.1.2, 15.2.1)

- ~~SBOM from `uv.lock`, `web/package-lock.json` and the images; a dependency check (Python and `npm audit`) and the images' advisories before a release; remediation times.~~ **Part 3:** DONE (`deploy/release-check.sh`, runbook §3; see "Backups, logs, supply chain" above).
- Accepted in part 2 (a ruling, not a user decision): the app image build fetches `uv` (pip), `npm` (npm install -g) and the build backend `uv_build` (a range in `pyproject.toml`) by version only, without hashes. The locked dependencies are hash-checked.

### Found while recording

- `deploy/openit.env.example` names the private weights repository as its example value (Hugging Face section). Replace it with a neutral example; the repository's name should not be in a committed file.
- ~~`docs/security/asvs-5-l2.md` K25 measured the Keycloak event log line on the master realm only; check it on the openit realm when convenient.~~ DONE: the line was there on the openit realm too; both realms now have no event listener (`test_realm_apply.py::test_a_failed_login_is_stored_as_an_event_and_never_logged`).

## After phase 7

What part 3 leaves open (2026-11-30). Each item points where the detail is.

- **Release-time triage of the first release check** (runbook §3.2; ledger "Task 6/7 carry"). The check exits 1 today: fixable HIGH/CRITICAL in postgres (28, 26 of them Go stdlib in `gosu`), Keycloak (1, guava), vLLM (154, 137 of them `linux-libc-dev`), node (7, build stage only) and python (1); the lockfiles have none. Every pin was the newest digest of its tag that day. Each finding is fixed, accepted in `deploy/trivyignore.yaml` with a reason and an expiry, or the release waits. Deadlines count from 2026-11-30, the day the operator first saw them: CRITICAL by 2026-12-15, HIGH by 2026-12-30. Several were public earlier, so the real exposure is older.
- **Run the monthly review and check** (runbook §3.1 "정기 점검", a part 3 ruling of 2026-11-30, not a user decision; untested): at least once a month, and when an upstream advisory names a pinned component, review every pin and lockfile for newer releases and run `deploy/release-check.sh`. It closes ASVS 15.1.1 and keeps 15.2.1 true between releases. 16.2.4 is the one exception without a user decision; confirm it with the user or close it.
- **GPU items** (GPU-server checklist above; `docs/research/gpu-real-model-e2e.md` "남은 것"): a real 24 GB card's start and KV cache; a whole visit checked against vLLM's log; R12 (an answer kept on an item that became disabled, Q79); two or more patients at once; a start with no GPU.
- **Untested procedures and behaviour:** runbook §11 lists them (real host ports and `on` with outside clients, certificate renewal taken up, the proxy alone with a failed app, secret rotation, the human master admin, the password list and its false-positive check, NTP, Prometheus, the log driver, a restore from a round copied back, Ctrl-C during a restore, a real Firefox on a questionnaire, a client disconnect through nginx).
- **Deferred minors that still matter** (the part 3 ledger `.superpowers/sdd/2026-11-30-phase7c-operations/progress.md`, which is not committed):
  - `deploy/restore.sh`: a failing `compose config` exits with docker's status and no message; a failed reopen still restarts app and Keycloak (the SQL is printed); `COMPOSE_PROFILES`, `DOCKER_HOST` and `DOCKER_CONTEXT` are not refused (runbook §2.2 says to unset them).
  - `deploy/release-check.sh`: an ignore-file `statement` of `null`, `~` or blanks passes; the expiry-day boundary is untested; the Trivy image's signature is not verified with cosign; Trivy marks the YAML ignore format experimental.
  - Backups: a round missed while the server was off is not caught up, and a failed round shows only in the log and the health status, with no alert (ADR 0016).
  - `first-admin.sh`: two runs at once could both pass the empty-group check; a username clashing with a service account exits 1, not 4.
  - The runbook's curl snippet leaves `umask 077` set in the operator's shell.
  - `tests/deploy/test_compose_static.py` expects at least 16 proxied locations, so it trips when the config grows; the test has its own small nginx tokenizer.
- **Revisit encrypting the session tokens in the DB** (design §5): backups hold them in plaintext (ASVS appendix I).
- **`deploy/openit.env.example`** still names the private weights repository as its example value ("Found while recording" above).
- **gpu-e2e deferred** items for `tools/real_visit.py` (above).
- **Keycloak details not checked on 26.8.2:** whether a changed password list is reloaded without a restart (install §9.2 says to recreate Keycloak), and how `kc.sh bootstrap-admin user` interacts with the service's `KC_BOOTSTRAP_ADMIN_*` settings (runbook §6.3).
