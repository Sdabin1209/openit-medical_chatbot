# Carried over to phase 6 (web screens)

Sources: phase 5 (accounts and security) rulings and reviews, and the "Phase 6" notes of the phase 4 final review (`.scratch/phase5-accounts-security/carryover.md`). Read this before designing phase 6.

## Credentials and routes (design §15.1, ADR 0011)

- Web routes authenticate with `web_patient` (session cookie only) and need CSRF on every method but GET, HEAD and OPTIONS. `/api/v1` stays bearer-only, so it is not CSRF-able. Do not accept both on one route.
- **CSRF token.** It comes from `GET /account/session` (or, server side, from `WebIdentity.csrf_token` when a template renders). Server-rendered forms send it as a hidden field named `csrf_token`. Script requests may send `X-CSRF-Token` instead; when the header is present it is the one checked.
- **CSRF token without approval (ruling R26).** `/account/session` and `WebIdentity` exist for approved patients only. `GET /auth/session` gives the same `{"csrf_token": …}` for any stored session (401 without one). The approval-pending and revoked page takes its token from the stored session, server side `web_session_optional` and `StoredWebSession.csrf_token`, so that it can log out. The token gives no access: approval is still checked on every other route.
- **No `Form()` or `File()` parameters on cookie routes** (ruling R14). FastAPI would read such a body before authentication, with default limits. Read forms through `csrf_token_from` or a bounded reader of the same kind. Declared JSON bodies are allowed. `test_no_web_route_declares_a_form_or_file` reads the OpenAPI schema, so a route with `include_in_schema=False` escapes it.
- **A web turn route over the same `TurnService`.** The limits live in the route code, not in the services, so it must call `services.rate_limits.check("turn", patient)` itself, as the first line, before `turns.begin` takes the lease. A web route that starts a questionnaire must call `check("session_start", patient)`. Use the same patient key, so web and API share one count. Follow `interfaces/api/turns.py`: the dependency owns the turn stream and closes it when the request ends.
- **401 and the cookie** (rulings R13, R16). A web 401 deletes the session cookie only when the request carried it and failed. API 401s never touch cookies, and neither does a request without the cookie (a cross-site POST). On the screen: 401 means log in again; 403 "not approved" says nothing about pending or revoked; a CSRF 403 asks for a reload; 503 means Keycloak does not answer; 429 has `Retry-After`.
- **Logout** is `POST /auth/logout` with CSRF, answers 204 and does not redirect. The screen moves the browser itself. It has no rate limit (R17).
- **Login.** `/auth/login?next=<internal path>`. A failed callback is a 400 problem detail in JSON, also when Keycloak is unreachable; a page for it may be wanted. A second login tab drops the first one's state.
- Import `Services` from `openit.interfaces.api.services`. Add new router modules to the import-linter contract "API routers do not import the app factory".
- **Authorization matrix.** `tests/support/authorization_matrix.py` lists only routes under `/api/v1` and `/account`, plus `/auth/session`. Widen `protected_routes` for the web prefix, or a new unprotected page passes the suite.
- `NoStoreMiddleware` marks every response but `/healthz` and `/readyz`, static files included. Decide whether static assets get their own caching.
- `jinja2` returns to the dependencies (ADR 0002) and joins both forbidden import-linter contracts in the same commit.
- `__Host-` cookies are `Secure`. Browser tests need https, or a browser that treats `localhost` as secure.

## Pages and navigation (phase 5 final review)

- **The approval-pending and revoked page.** Decide what it shows (the 403 is JSON today) and how it logs out (`GET /auth/session` above gives the token).
- **OTP removal guidance** (ASVS item 3, Q87). Keycloak's screen for removing OTP offers no "log out other sessions", and the user accepted that with guidance. Wherever the app points to the account console or explains OTP, tell the patient "기기 목록에서 로그아웃하세요" (sign out other devices from the device list) after removing OTP. The words are screen text, kept out of Python sources like other phrases.
- **Link to the Keycloak account console** (`https://auth.<domain>/realms/openit/account`). It is where a patient turns OTP on (Q16) and changes the password; nothing in the app points there.
- **`/`** is where a login lands without `next`, and it is a 404 today.
- **Shared PC.** With a live SSO session, the `prompt=login` page asks for the current user's password only. The next person must use "restart login", so make logout prominent.

- **Web routes use the one `services.auth`.** Refresh tokens rotate (Q87), and a second use of one ends the login. The per-session refresh lock lives in that `AuthService` instance; never build a second one or call the provider's `refresh` elsewhere.

## Streaming (phase 4 review)

- Turns stream over POST SSE (ADR 0008), so `EventSource` cannot read them. Use `fetch` streaming. ADR 0002's "htmx (SSE extension)" is to be reconsidered; if htmx's SSE extension is required, add a web-only route over the same use case.
- Handle `waiting`, `token`, `done` and `error` (with `retryable`), and the 409 and 422 problems that come before the stream.
- After a broken stream, reload `/messages` and the summary (phase 4 R10, m8).
- The same applies to htmx swaps: a 401, 403 or 429 answer is a problem detail, not a fragment.
- Put tokens on the page with `textContent`, never `innerHTML` (ASVS 3.2.2).

## The questionnaire page (phase 4 review)

- The page view carries ids, item text, applicability, value, display and a blank-reason code. The words for blank reasons come from the questionnaire data (engine design §10.7).
- A virtual form needs more: field labels and choices, and the item `prefix` and `section`. `ItemView` and `FieldView` grow additively.
- **Settle first (m6): values on `not_applicable` items.** `SessionService.page` sends the saved values of an item even when it is not applicable; requirements §4 say the page shows "해당 없음".

## Display

- Times are UTC ISO strings. Show them in Korean time (requirements §7).
- Korean only; WCAG 2.2 AA with an axe-core test and a manual list (§10).

## ASVS rows owned by phase 6 (`docs/security/asvs-5-l2.md`)

Turn each into 충족 or 예외 there.

- Templates and script: 1.1.2, 1.2.1, 1.2.2, 1.2.3, 1.3.7, 3.2.2, 3.4.3 (CSP), 3.7.1, 15.3.6. HTML responses carry a charset (4.1.1).
- Browser data: 14.2.3 (no external assets or trackers), 14.3.1 (`Clear-Site-Data` on logout, clear the DOM), 14.3.3 (no conversation in browser storage).
- 7.4.4: a visible logout on every page that needs login.
- 7.5.1 (part, the row is phase 7's): decide whether issuing an API key needs a recent authentication (`max_age`).

## Done in phase 5 that the screens build on

- `/auth/login` sends `prompt=login`, and the callback refuses an ID token whose `auth_time` is from before the login started, less 5 s (7.6.2, Q87; `auth:callback:StaleAuthentication`): Keycloak asks for the password every time, also with a live SSO session. Redirecting to it on a 401 therefore shows a password form; do not call it silently or in the background.
- Refused requests log `refused:not_found`, `refused:invalid_input` or `refused:key_limit` from the handlers in `interfaces/api/problems.py`. A web route that renders its own error page must keep that line.

## API key screen

- **Keys survive a password reset or change, and revocation or disabling only pauses them** (ADR 0010, residual risk 4, ruling R27; the user kept it that way and added the operator command, Q86). The screen is how a patient sees and revokes keys, so show the list plainly, with label and date.
- The secret is in the issue response only. Label: 1 to 64 characters, no control characters. The sixth key is 409.
- Users get a token from Keycloak's token endpoint by client credentials and call `/api/v1` with it. The user-facing document for this is phase 7's.
