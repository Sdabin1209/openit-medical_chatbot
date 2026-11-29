# Carried over to phase 7 (deploy and operations)

Sources: phase 5 (accounts and security) rulings and reviews, and the "Phase 7" notes of the phase 4 final review (`.scratch/phase5-accounts-security/carryover.md`). Read this before designing phase 7. The ASVS rows phase 7 owns are listed at the end; turn each into 충족 or 예외 in `docs/security/asvs-5-l2.md`.

## Release gates

Until these two tests exist and pass, the deployment is open; do not release without them.

- The proxy test that refuses the four account REST `DELETE` paths (ruling R23, "Proxy" below).
- The compose test that Keycloak does not start with an unset install value (ruling R7, "Keycloak" below).

Fixed first, from the final re-review of phase 6 (done in part 1 of phase 7, 2026-11-29; kept as the record):

- ~~**An old tab is not cleared when someone else logs in on the same browser** (shared PC). It keeps the previous patient's data, and its reads use the new cookie. Fix: a `{type: "login", login}` message in `web/src/sessionChannel.ts` (and `read()`), sent when the session loads; a tab holding another login moves to the replaced screen. Do not reuse `seen`. Update the ASVS 14.3.1 wording.~~ DONE (`login` message; browser test `test_a_newer_login_clears_the_older_tab`; ASVS 14.3.1 updated).
- ~~**The time-limit warning can cover the tab row on narrow screens** (WCAG 2.4.11, AA). `.session-warning` and `.tab-list` both stick at `top: 0`. For example `body:has(.session-warning) .tab-list { position: static; }`, and check focus under the banner.~~ DONE (rule in `base.css`; browser test `test_the_expiry_warning_leaves_the_tabs_and_the_questions_reachable`). Focus under the banner with a real keyboard and screen reader stays a human check (checklist 2.4.11).
- ~~`web/src/pages/ReplacedPage.tsx` passes the current path to `location.replace` without the internal-path check: use `/` when it starts with `//`.~~ DONE.
- ~~Smaller: the warning is inert while a confirm `<dialog>` is open.~~ DONE (the dialog closes when the warning shows; browser-tested).

## From the phase 7 part 1 re-review

Small behaviour changes, each needs its own test:

- `keys sweep --delete`'s 10 s settle is not a guarantee: an issue slower than that loses its client. Re-check the row right before each delete, or word the docstring and ADR 0010 accordingly.
- `keys sweep` reads rows before listing clients, so a key issued in between looks row-less in the list; list the clients first.
- `keys sweep --delete` should print the "database knows X of Y" line and each deleted ID as it deletes.
- A wrong `OPENIT_VLLM_API_KEY` looks healthy (`/health` is unguarded): readiness or a smoke turn must use `/v1`.
- Put the setting bounds (idle >= 6, stale lock above both turn budgets) in the settings sample and the upgrade notes.

## Rate limits at the proxy (ruling R22, ASVS item 18, Q87; ASVS 2.4.1, 6.1.1, 6.3.1)

- Nothing limits credential stuffing (one try on each of many accounts) or automated signup today. Keycloak's lockout is per account, and the app's `auth` limit covers only the app's `/auth/login` and `/auth/callback`; passwords and OTPs go straight to Keycloak's forms on `auth.<domain>`. 25 of 25 registrations from one address were accepted in 1.4 s.
- **The proxy is nginx** (Q87, ADR 0012). Read `docs/research/reverse-proxy-choice.md` before designing: it has the tested config sketch and the pin `nginx:1.30.8-alpine-slim@sha256:e9eaa7298465eab06d618c51556fdcf3fb5061f9ff40bd28ee898fbd7ee7f900` (stable). Re-check nginx.org/en/security_advisories.html when phase 7 starts and move the pin to a fixed release if a newer advisory applies.
- **Settle client addresses on WSL2 first** (report §6, measured): with Docker Desktop on WSL2 every client appears as the Docker gateway, so per-IP limits (proxy and app) become one shared bucket that an attacker can fill to block everyone's login. Decide which Docker setup WSL2 installs support, test from a second device, and set limit values for setups that hide addresses; ask the user if it changes requirements §9.
- `limit_req` by address on `auth.<domain>`: the login and OTP form posts (`/realms/openit/login-actions/*`), registration, and the token endpoint (API-key client secrets are not covered by brute-force protection either).
- Write the configured values into appendix B of the checklist.
- Check that the proxy sees the real client address (WSL2 and Docker may hide it, which would put everyone in one bucket).

## Proxy (nginx instead of Caddy, Q87)

- Two hosts (Q84, ASVS 3.5.4): `auth.<domain>` goes to Keycloak, `<domain>` to the app.
- **Block `DELETE` on both `/realms/openit/account/credentials/*` and `/realms/openit/account/v1alpha1/credentials/*`, each with and without a trailing slash,** on `auth.<domain>` (7.5.1, ruling R23). Keycloak serves the same account REST API under both, and removes an OTP credential there without re-authentication. A deploy test sends each of the four paths through the proxy; `tests/deploy/test_keycloak_realm.py::test_account_rest_removes_otp_without_reauthentication` lists them (the versioned one with a trailing slash answers 404 today; block it anyway). Matching only the unversioned path leaves the gap open. The re-review found `;` parameters and percent-encoded variants answered 400 by Keycloak; check how the proxy normalizes paths before matching. The account console UI does not call these (26.8.2 removes credentials through `kc_action=delete_credential`, which re-authenticates); on a Keycloak upgrade, look for new version segments.
- **Block `/metrics` from outside** (part 1 added it to the app; it is not behind a login). Restrict the methods the proxy passes to the ones the app uses (no TRACE, no unlisted methods); the metrics label bounds the method, but the proxy is the first line.
- **nginx reads `OPENIT_ADDRESS_LIMITS` (`on`/`off`, ADR 0014):** `on` applies `limit_req` by address; `off` (Docker Desktop) applies none by address. Same value as the app's setting, from one install variable. The ASVS rows 2.4.1, 6.1.1, 6.3.1 are written as "on: proxy and app limits / off (Docker Desktop): exception"; the proxy part is still yours.
- Block `/readyz` from outside (13.4.5). It names the components. Keycloak's management and metrics endpoints stay inside too.
- No response buffering for `text/event-stream`, and forward client disconnects to the app.
- A request body size limit (nginx `client_max_body_size`). The app bounds only the CSRF form read; JSON bodies, also on web routes, are read before authentication (ruling R14, 15.2.2).
- **Which layer sends which security header** (phase 6):
  - The app sends `Content-Security-Policy`, `X-Content-Type-Options: nosniff` and `Referrer-Policy: no-referrer` on every response of its own (`interfaces/api/security_headers.py`). nginx adds none of the three on the app host: a second CSP applies beside the first and drifts from it.
  - nginx sends HSTS (one year, subdomains) on both hosts. Keycloak already sends one; check that a response carries it once.
  - CSP `sandbox` for API responses (3.2.1) is not there yet. If phase 7 uses it, add the directive to the **app's** policy for the JSON and SSE routes, not in nginx. A `Sec-Fetch-*` rule instead would be a request check and may live in nginx.
  - Keycloak's host: Keycloak sends its own headers, from the realm's `browserSecurityHeaders`. nginx adds no CSP there either (see "Keycloak" below, 3.4.3).
- **Keep the app's caching:** `/assets/*` (content-hashed names) answers `public, max-age=31536000, immutable`; everything else `no-store`. The proxy passes both through, overrides neither, and keeps no response cache of its own.
- Port 80 redirects user pages only; `/api` is refused, not redirected (4.1.2). Overwrite `X-Forwarded-*` (4.1.3). Block TRACE, no directory listing, no response cache.
- TLS 1.2 and 1.3 with the operator's publicly trusted certificate (12.x). nginx: name `ssl_protocols` and `ssl_ciphers`.

## Web screens (phase 6)

- **Open a questionnaire in a real Firefox** before release (start one, answer a few items, look at the form). Playwright's Firefox segfaults under axe on that screen; it never did without axe, but no real Firefox release has been tried.
- **Session limits reach the page:** `/account/session` gives the idle limit and the time left from `OPENIT_SESSION_IDLE_MINUTES` and `OPENIT_SESSION_MAX_HOURS`, and the page clears itself by them (ASVS 14.3.1). Changing them needs no web change. The page warns five minutes before either end (WCAG 2.2.1), so an idle limit of five minutes or less would show the warning all the time.
- **`OPENIT_WEB_DIR`** points at the built web app. Unset, the app serves the API only; set without an `index.html`, it does not start. The app image sets it.
- **Node build stage:** a multi-stage Docker build runs `npm ci --ignore-scripts` and `npm run build` in `web/` and copies only `web/dist` into the app image. The runtime image has no Node. Pin the Node image by digest and use **npm >= 11.10** in it (`web/package.json` `engines`): older npm ignores `min-release-age`.
- **`npm audit` step** before a release, beside the Python dependency check (15.1.x, 15.2.1).
- **Settings sample must list** `OPENIT_ADDRESS_LIMITS` (required, no default), `OPENIT_VLLM_API_KEY` and `OPENIT_SHUTDOWN_GRACE_SECONDS`, with their bounds (part 1).
- **`OPENIT_API_KEY_ISSUE_MAX_SESSION_MINUTES`** (`api_key_issue_max_session_minutes`, default 10): how recent a web login must be to issue an API key (ASVS 7.5.1). Put it in the settings sample and the install document; bound it to a positive number.
- **Korean screens stop at the `openit` realm** (Q39). The `master` realm and its admin console stay English: the realm file does not configure them. Say so in the install document, or turn internationalization on for `master` at install. The account console of `openit` is Korean except these strings of Keycloak 26.8.2 (checked 2026-11-29): the page title "Account Management", the client name "Account Console" (device activity and applications pages; a realm setting could rename the client), and the accessible names "navigation", "Global", "credential list", "device-sessions-content" and "Details". The realm's `displayName` "openit" heads the login pages.
- **Keycloak accessibility findings** (axe, 26.8.2, not fixed by us): the account console's language picker (`label-content-name-mismatch`) and its row menu button on a phone (`button-name`). `tests/browser/test_web_flow.py` lists them as known; recheck on a Keycloak upgrade.
- **Browser tests** need `web/node_modules` (they build `web/dist`) and the Playwright image; the server inside it downloads `playwright` with `npx` at each session, so they need network.

## The model servers (ASVS item 12, Q87)

- vLLM A and B are on the compose internal network only, with no published host port.
- Start both with `--api-key` (or `VLLM_API_KEY`), and have the app read the key from `OPENIT_VLLM_API_KEY` (a `SecretStr`, done in part 1; **name it in the settings sample**, and give vLLM and the app the same random value). It guards only some path prefixes (`/v1` and others; vLLM 0.34.0), so the closed ports stay the main control.
- The exception to 13.2.1 stays (Q23 read to include authentication).

## The app container

- **Exactly one app process** (ADR 0004). The turn queue, `clear_all_locks` at startup, the rate limits, the login cache, the API-key lock (ruling R6) and the per-session refresh lock (refresh tokens rotate, Q87) all live in it. No replicas, no overlapping rolling update. If that ever changes, the orphan sweep needs a grace period instead of the lock.
- Run `openit-serve --host 0.0.0.0` (there is no workers flag; keep it that way).
- **`OPENIT_FORWARDED_ALLOW_IPS` is the proxy's address**, with a deploy test. Otherwise every client shares the proxy's address and one `bearer` and `auth` bucket, so a second patient is refused (requirements §6).
- **Migrations:** the app refuses a DB behind head, so compose needs a one-shot `openit-admin db upgrade` before the app starts. That is the 갱신 command (§9).
- **`OPENIT_PATIENT_ROLE` equals the role in `openit-web`'s `scopeMappings`** (realm file; default `patient`), or every web session is refused (ADR 0011). Leave it unset in the install unless the realm file changes with it.
- **No HTTP proxy variables.** The app's httpx clients and Authlib honour `HTTP_PROXY`. The app container sets none, or sets `NO_PROXY` for Keycloak and vLLM, so client secrets and patient words stay inside.
- ~~**Never start the app against an empty, new or foreign database while Keycloak holds keys:** the startup cleanup deletes them.~~ No longer needed (Q93): the automatic cleanup never deletes a key client without a row; it warns `cleanup:rowless_clients`. Keep the warning in the runbook.
- ~~**Add a guard in code first (phase 5 final re-review, ruling R30):** run the row-less client sweep only when at least one key row's `client_id` is among the listed clients. A key client with no row cannot authenticate to the app, so keeping it is harmless, while a recreated, half-restored or foreign database would otherwise delete every patient's key. `db upgrade` as a one-shot compose service makes that route realistic.~~ Superseded in part 1 (Q93): the cleanup no longer deletes row-less clients at all; `openit-admin keys sweep [--delete]` does, with the guard.
- **Health checks:** the container healthcheck calls `/healthz`. `/readyz` (DB, Keycloak, vLLM) is for readiness and monitoring only: vLLM being down must not restart the app.
- **Shutdown (app side DONE in part 1: `timeout_graceful_shutdown` 70 s, `OPENIT_SHUTDOWN_GRACE_SECONDS`; the compose part stays):** ~~set uvicorn's `timeout_graceful_shutdown` (`openit-serve` does not set it yet) and compose `stop_grace_period` above the longest turn (about 60 s), so in-flight turns save or discard cleanly.~~ Still to do: **compose `stop_grace_period` above the app's 70 s shutdown grace** (for example 90 s), and name `OPENIT_SHUTDOWN_GRACE_SECONDS` in the settings sample.
- ~~**Settings:** `database_url` as `SecretStr`; bounds on settings: `turn_concurrency >= 1`, positive budgets and session lifetimes, `stale_lock_seconds` above the longest turn, `model_error_retention_days >= 1`.~~ DONE in part 1.
- **Metrics:** `/metrics` with the standard HTTP metrics (bounded labels) is DONE in part 1; **nginx must block `/metrics` from outside and restrict the methods it passes** (see the proxy list). Keep FastAPI's OpenTelemetry module off (`FASTAPI_OTEL_AUTO_CONFIGURE` unset) unless it is chosen as the "API 서버 표준 라이브러리의 기본 HTTP 지표" of §9; check that it records no exception messages. Architecture design §5 names `prometheus-fastapi-instrumentator`. Metrics are not exposed outside.
- Image: no `.git`, no tests or development dependencies, no debug or reload (13.4.1, 13.4.2, 15.2.3).

## Keycloak

- **Compose must refuse to start Keycloak** unless `OPENIT_PUBLIC_BASE_URL`, `OPENIT_WEB_CLIENT_SECRET` and `OPENIT_BACKEND_CLIENT_SECRET` are set and non-empty, with a deploy test that no literal `${` reaches a client secret (ruling R7). An unset value stays as the public string `${OPENIT_WEB_CLIENT_SECRET}` and the import still succeeds.
- `start`, not `start-dev`. `KC_HOSTNAME` is the public `https://auth.<domain>`.
- **Behind the proxy, Keycloak needs its proxy settings** (`KC_PROXY_HEADERS`, `KC_HTTP_ENABLED`). Without them its events record the proxy's address, not the client's.
- **App and Keycloak clocks** must agree within 5 s (Q87): a Keycloak clock more than 5 s behind the app refuses every login (`auth:callback:StaleAuthentication`), and one ahead widens the window by as much. On one host they share the clock. If Keycloak moves to another host, both hosts need NTP synchronisation.
- **Two distinct Keycloak URLs (design §15.5).** Every test so far gives the same address as public and internal (two addresses only against the fake). A compose test must check the login and the introspection with `keycloak_public_url` and `keycloak_internal_url` different.
- **Realm updates** go through `keycloak-config-cli` as a one-shot compose service, re-applying the same JSON (design §15.13). The import runs only at the first start.
- **Realm changes still to make** (keep `tests/deploy/test_keycloak_realm.py` passing):
  - **A stricter CSP on Keycloak's screens (3.4.3, moved from phase 6).** Measured 2026-11-29 on 26.8.2 with the realm file: the login, registration, wrong-password, account console and error pages all send `Content-Security-Policy: frame-src 'self'; frame-ancestors 'self'; object-src 'none';` (with `X-Content-Type-Options: nosniff`, `X-Frame-Options: SAMEORIGIN`, `Referrer-Policy: no-referrer`, HSTS one year with subdomains). There is no `base-uri`, `default-src` or `script-src`, and the pages carry 3 to 7 inline scripts, an import map among them; none has a `<base>` element. Set `browserSecurityHeaders.contentSecurityPolicy` in the realm file: at least `base-uri 'none'` and `object-src 'none'`, and a script restriction if the 26.8.2 themes work under one. Inline scripts rule out a bare `script-src 'self'`; find out whether Keycloak can send nonces or whether hashes hold, and if neither works, ask the user about an exception. Check every screen in a browser (login, registration, OTP setup, account console) for CSP refusals, and test the headers.
  - An event retention (`eventsExpiration`); events, with usernames and IP addresses, grow without limit today.
  - Consider `sslRequired: all` behind the proxy.
  - Phase 5 already set `max_auth_age=0`, turned recovery codes and the `account` client's flow off, made the RSA keys 3072 and narrowed `openit-web`. The file now names `requiredActions` and the key providers, and naming any replaces all of Keycloak's defaults: after a Keycloak upgrade, add new default required actions to the file.
- `openit-backend`'s `manage-clients` stays (ASVS item 17, Q87, accepted; ADR 0010, residual risk 3). Fine-grained admin permissions v2 cannot scope it to `key-` clients. A later hardening candidate is `create-client` only (`docs/research/asvs-exception-options.md`, item 17).
- **Password blocklist for production:** mount it at `data/password-blacklists/openit-common-passwords.txt`. At least the top 3,000 passwords that fit the policy (15 or more), an offline breached list, and the context words of the checklist's appendix C (6.2.4, 6.2.11, 6.2.12). The committed file is five test entries.
- **Check the blocklist's false-positive rate** once the production list is mounted. Keycloak's blocklist is a Bloom filter: with the 5-line test file, the final review saw an ordinary passphrase ("a brand new long passphrase") refused as blacklisted, as were 2 of 300 random strings.

## Install and the first admin

- **Generate `session_secret` and the client secrets as random values at install;** the settings accept any non-empty string.
- The first admin is made at install, with the password shown once (Q59). Admins need OTP (Q83): put the user in `openit-admins` and check that the first login demands the OTP setup.
- **Admins are new dedicated accounts** (ASVS item 16, Q87; the runbook rule below applies to the first admin too).
- Delete the bootstrap admin of the master realm afterwards (6.3.2). The master realm is outside Q83; decide how the operator protects it.

## Install document and settings (Q87)

- **Parent domain warning** (item 1): do not share the parent domain of `auth.<domain>` with services that are not trusted. Keycloak's cookies have no `__Host-` prefix, so another subdomain could plant a cookie of the same name.
- **Log driver and destination** (item 13): the install settings let the operator change the container log driver and where it sends (for example `journald` or a syslog server). No external SaaS. A copy off the server is the operator's job.
- **Backend secret management** (item 17): generate `openit-backend`'s secret (and the other secrets) randomly, restrict the settings file's permissions, rotate yearly and on suspected leak, and check the admin events for client changes.

## Operator runbook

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
- **Check the admin console binding after every realm update.** The realm file binds `security-admin-console` to the flow by a fixed flow id. Confirm that `keycloak-config-cli` keeps the binding when it re-applies the file (it may recreate a changed flow with a new id); add a deploy test that, after an update, reads the client's `authenticationFlowBindingOverrides` and opens the console with a live SSO session.
- Temporary password (Q42, Q85): a random value, handed over directly, with "Temporary" on. Identity check before removing someone's OTP (6.4.4).
- Watch the cleanup logs: `cleanup:rowless_clients` (key clients kept without a row; run `keys sweep`), `cleanup:idp_unavailable` and `cleanup:all_owners_missing` mean that run removed nothing, neither a row nor a client (rulings R20, R28). An owner check that always fails stalls the whole cleanup, as do rows that all belong to deleted patients when there are two or more of them. A row of a deleted patient whose client is already gone is never removed by the cleanup.
- Secret rotation (checklist appendix G): client secrets, `session_secret`, DB password, HF token; yearly and on suspected leak.
- How an API user gets a token (client credentials) and calls `/api/v1`.
- When upgrading `limits`, recheck `RateLimits.purge` (it uses `MemoryStorage.locks`). When upgrading Keycloak, rerun the container tests: the introspection behaviour the app relies on is not documented.

## Backups, logs, supply chain

- **One DB account per service** (app, Keycloak): today one DB password has three holders (11.1.1, 13.2.2).
- Choose the log processor and the Keycloak log format (16.2.4), and list every layer in the inventory before calling 16.2.3 met.
- Access control on backups; they hold health data and plaintext session tokens. Revisit encrypting the tokens in the DB (design §5).
- Fill the log inventory (appendix K) for the proxy, PostgreSQL and vLLM, with retention and access (16.1.1, 16.4.2). Host clock sync (16.2.2). A copy off the server is the operator's job (16.4.3).
- DB accounts with least privilege, no default credentials, secrets mounted per service, file permissions on the settings file, internal network only, outbound allowlist (13.2.x, 13.3.x, 12.3.3).
- SBOM from `uv.lock` and the images, a dependency vulnerability check before deploy, and remediation times (15.1.1, 15.1.2, 15.2.1).

## Carried from earlier phases

- The GPU e2e needs an overall time limit (phase 4 §15.19).
- R12 interference to observe on the GPU run.

## ASVS rows owned by phase 7

2.4.1, 3.2.1, 3.4.1, 3.4.3, 3.4.4, 3.4.5, 3.4.6, 3.5.4, 4.1.2, 4.1.3, 4.2.1, 6.1.1, 6.2.4, 6.2.11, 6.2.12, 6.3.1, 6.3.2, 6.3.4, 6.4.4, 7.4.2, 7.5.1, 11.1.1, 12.1.1, 12.1.2, 12.2.1, 12.2.2, 13.2.2, 13.2.3, 13.2.4, 13.2.5, 13.3.2, 13.4.1, 13.4.2, 13.4.3, 13.4.4, 13.4.5, 14.2.2, 14.2.4, 15.1.1, 15.1.2, 15.2.1, 15.2.2, 15.2.3, 15.3.4, 16.1.1, 16.2.2, 16.2.3, 16.2.4, 16.4.2.

Exceptions with a deployment part: 12.3.1 (TLS for the weights download), 12.3.3, 13.3.1.
