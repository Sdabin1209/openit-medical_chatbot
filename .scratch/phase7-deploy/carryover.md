# Carried over to phase 7 (deploy and operations)

Sources: phase 5 (accounts and security) rulings and reviews, and the "Phase 7" notes of the phase 4 final review (`.scratch/phase5-accounts-security/carryover.md`). Read this before designing phase 7. The ASVS rows phase 7 owns are listed at the end; turn each into 충족 or 예외 in `docs/security/asvs-5-l2.md`.

## Caddy

- Two hosts (Q84, ASVS 3.5.4): `auth.<domain>` goes to Keycloak, `<domain>` to the app.
- Block `/readyz` from outside (13.4.5). It names the components. Keycloak's management and metrics endpoints stay inside too.
- No response buffering for `text/event-stream`, and forward client disconnects to the app.
- A request body size limit (`request_body max_size`). The app bounds only the CSRF form read; JSON bodies, also on web routes, are read before authentication (ruling R14, 15.2.2).
- HSTS (one year, subdomains) and the security headers: `X-Content-Type-Options: nosniff`, `Referrer-Policy`, CSP `frame-ancestors 'none'`, and `sandbox` or a `Sec-Fetch-*` rule for API responses (3.2.1, 3.4.x).
- Port 80 redirects user pages only; `/api` is refused, not redirected (4.1.2). Overwrite `X-Forwarded-*` (4.1.3). Block TRACE, no directory listing, no response cache.
- TLS 1.2 and 1.3 with the operator's publicly trusted certificate (12.x).

## The app container

- **Exactly one app process** (ADR 0004). The turn queue, `clear_all_locks` at startup, the rate limits, the login cache and the API-key lock (ruling R6) all live in it. No replicas, no overlapping rolling update. If that ever changes, the orphan sweep needs a grace period instead of the lock.
- Run `openit-serve --host 0.0.0.0` (there is no workers flag; keep it that way).
- **`OPENIT_FORWARDED_ALLOW_IPS` is Caddy's address**, with a deploy test. Otherwise every client shares Caddy's address and one `bearer` and `auth` bucket, so a second patient is refused (requirements §6).
- **Migrations:** the app refuses a DB behind head, so compose needs a one-shot `openit-admin db upgrade` before the app starts. That is the 갱신 command (§9).
- **Health checks:** the container healthcheck calls `/healthz`. `/readyz` (DB, Keycloak, vLLM) is for readiness and monitoring only: vLLM being down must not restart the app.
- **Shutdown:** set uvicorn's `timeout_graceful_shutdown` (`openit-serve` does not set it yet) and compose `stop_grace_period` above the longest turn (about 60 s), so in-flight turns save or discard cleanly.
- **Settings:** `database_url` as `SecretStr`; bounds on settings: `turn_concurrency >= 1`, positive budgets and session lifetimes, `stale_lock_seconds` above the longest turn, `model_error_retention_days >= 1`.
- **Metrics:** keep FastAPI's OpenTelemetry module off (`FASTAPI_OTEL_AUTO_CONFIGURE` unset) unless it is chosen as the "API 서버 표준 라이브러리의 기본 HTTP 지표" of §9; check that it records no exception messages. Architecture design §5 names `prometheus-fastapi-instrumentator`. Metrics are not exposed outside.
- Image: no `.git`, no tests or development dependencies, no debug or reload (13.4.1, 13.4.2, 15.2.3).

## Keycloak

- **Compose must refuse to start Keycloak** unless `OPENIT_PUBLIC_BASE_URL`, `OPENIT_WEB_CLIENT_SECRET` and `OPENIT_BACKEND_CLIENT_SECRET` are set and non-empty, with a deploy test that no literal `${` reaches a client secret (ruling R7). An unset value stays as the public string `${OPENIT_WEB_CLIENT_SECRET}` and the import still succeeds.
- `start`, not `start-dev`. `KC_HOSTNAME` is the public `https://auth.<domain>`.
- **Two distinct Keycloak URLs (design §15.5).** Every test so far gives the same address as public and internal (two addresses only against the fake). A compose test must check the login and the introspection with `keycloak_public_url` and `keycloak_internal_url` different.
- **Realm updates** go through `keycloak-config-cli` as a one-shot compose service, re-applying the same JSON (design §15.13). The import runs only at the first start.
- **Realm changes still to make** (each found while writing the ASVS checklist; keep `tests/deploy/test_keycloak_realm.py` passing):
  - `max_auth_age=0` on the required actions `UPDATE_PASSWORD`, `CONFIGURE_TOTP` and `delete_credential` (6.2.3, 7.5.1). Today a fresh login changes the password without the current one.
  - Turn off `CONFIGURE_RECOVERY_AUTHN_CODES` (6.5.2); the login flow uses neither it nor security keys.
  - The built-in client `account` takes a code request without PKCE: turn its standard flow off or require S256 (10.4.6).
  - An RSA 3072 or larger signing key instead of the default 2048 (11.2.3). The app accepts RS256 only.
  - Fewer realm default client scopes, which the API-key clients get (10.4.11).
  - An event retention (`eventsExpiration`); events grow without limit today.
  - Consider `sslRequired: all` behind Caddy.
- Consider scoping `openit-backend`'s `manage-clients` with fine-grained admin permissions v2 (ADR 0010, residual risk 3).
- **Password blocklist for production:** mount it at `data/password-blacklists/openit-common-passwords.txt`. At least the top 3,000 passwords that fit the policy (15 or more), an offline breached list, and the context words of the checklist's appendix C (6.2.4, 6.2.11, 6.2.12). The committed file is five test entries.

## Install and the first admin

- The first admin is made at install, with the password shown once (Q59). Admins need OTP (Q83): put the user in `openit-admins` and check that the first login demands the OTP setup.
- Check once that the admin event of a user created over the Admin API with credentials holds no password (`adminEventsDetailsEnabled` is on).
- Delete the bootstrap admin of the master realm afterwards (6.3.2). The master realm is outside Q83; decide how the operator protects it.

## Operator runbook

- **Back up Keycloak and the app DB together** (Q27: daily, 14 days), and restore them together. After restoring an older app DB, the keys issued after that backup are removed at the next cleanup (ruling R19).
- One realm must not serve two app databases: each would delete the other's `key-` clients.
- **After granting admin, log that user out** (Sessions, Logout all sessions, or `POST /admin/realms/openit/users/{id}/logout`). Otherwise the SSO session opens the admin console without OTP (ADR 0010, residual risk 2).
- Temporary password (Q42, Q85): a random value, handed over directly, with "Temporary" on. Identity check before removing someone's OTP (6.4.4).
- Watch the cleanup logs: `cleanup:idp_unavailable` and `cleanup:all_owners_missing` mean no row was removed. An owner check that always fails stalls the sweep (ruling R20).
- Secret rotation (checklist appendix G): client secrets, `session_secret`, DB password, HF token; yearly and on suspected leak.
- How an API user gets a token (client credentials) and calls `/api/v1`.
- When upgrading `limits`, recheck `RateLimits.purge` (it uses `MemoryStorage.locks`). When upgrading Keycloak, rerun the container tests: the introspection behaviour the app relies on is not documented.

## Backups, logs, supply chain

- Access control on backups; they hold health data and plaintext session tokens. Revisit encrypting the tokens in the DB (design §5).
- Fill the log inventory (appendix K) for Caddy, PostgreSQL and vLLM, with retention and access (16.1.1, 16.4.2). Host clock sync (16.2.2). A copy off the server is the operator's job (16.4.3).
- DB accounts with least privilege, no default credentials, secrets mounted per service, file permissions on the settings file, internal network only, outbound allowlist (13.2.x, 13.3.x, 12.3.3).
- SBOM from `uv.lock` and the images, a dependency vulnerability check before deploy, and remediation times (15.1.1, 15.1.2, 15.2.1).

## Carried from earlier phases

- The GPU e2e needs an overall time limit (phase 4 §15.19).
- R12 interference to observe on the GPU run.

## ASVS rows owned by phase 7

3.2.1, 3.4.1, 3.4.4, 3.4.5, 3.4.6, 3.5.4, 4.1.2, 4.1.3, 4.2.1, 6.2.3, 6.2.4, 6.2.11, 6.2.12, 6.3.2, 6.4.4, 6.5.2, 7.5.1, 10.4.6, 10.4.11, 11.2.3, 12.1.1, 12.1.2, 12.2.1, 12.2.2, 13.2.2, 13.2.3, 13.2.4, 13.2.5, 13.3.2, 13.4.1, 13.4.2, 13.4.3, 13.4.4, 13.4.5, 14.2.2, 15.1.1, 15.1.2, 15.2.1, 15.2.2, 15.2.3, 15.3.4, 16.1.1, 16.2.2, 16.4.2.

Exceptions with a deployment part: 12.3.1 (TLS for the weights download), 12.3.3, 13.3.1.
