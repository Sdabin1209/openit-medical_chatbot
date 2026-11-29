# Carried over to phase 6 (web screens)

Sources: phase 5 (accounts and security) rulings and reviews, and the "Phase 6" notes of the phase 4 final review (`.scratch/phase5-accounts-security/carryover.md`). Read this before designing phase 6.

## Credentials and routes (design §15.1, ADR 0011)

- Web routes authenticate with `web_patient` (session cookie only) and need CSRF on every method but GET, HEAD and OPTIONS. `/api/v1` stays bearer-only, so it is not CSRF-able. Do not accept both on one route.
- **CSRF token.** It comes from `GET /account/session` (or, server side, from `WebIdentity.csrf_token` when a template renders). Server-rendered forms send it as a hidden field named `csrf_token`. Script requests may send `X-CSRF-Token` instead; when the header is present it is the one checked.
- **No `Form()` or `File()` parameters on cookie routes** (ruling R14). FastAPI would read such a body before authentication, with default limits. Read forms through `csrf_token_from` or a bounded reader of the same kind. Declared JSON bodies are allowed. `test_no_web_route_declares_a_form_or_file` reads the OpenAPI schema, so a route with `include_in_schema=False` escapes it.
- **A web turn route over the same `TurnService`.** The limits live in the route code, not in the services, so it must call `services.rate_limits.check("turn", patient)` itself, as the first line, before `turns.begin` takes the lease. A web route that starts a questionnaire must call `check("session_start", patient)`. Use the same patient key, so web and API share one count. Follow `interfaces/api/turns.py`: the dependency owns the turn stream and closes it when the request ends.
- **401 and the cookie** (rulings R13, R16). A web 401 deletes the session cookie only when the request carried it and failed. API 401s never touch cookies, and neither does a request without the cookie (a cross-site POST). On the screen: 401 means log in again; 403 "not approved" says nothing about pending or revoked; a CSRF 403 asks for a reload; 503 means Keycloak does not answer; 429 has `Retry-After`.
- **Logout** is `POST /auth/logout` with CSRF, answers 204 and does not redirect. The screen moves the browser itself. It has no rate limit (R17).
- **Login.** `/auth/login?next=<internal path>`. A failed callback is a 400 problem detail in JSON, also when Keycloak is unreachable; a page for it may be wanted. A second login tab drops the first one's state.
- Import `Services` from `openit.interfaces.api.services`. Add new router modules to the import-linter contract "API routers do not import the app factory".
- **Authorization matrix.** `tests/support/authorization_matrix.py` lists only routes under `/api/v1` and `/account`. Widen `protected_routes` for the web prefix, or a new unprotected page passes the suite.
- `NoStoreMiddleware` marks every response but `/healthz` and `/readyz`, static files included. Decide whether static assets get their own caching.
- `jinja2` returns to the dependencies (ADR 0002) and joins both forbidden import-linter contracts in the same commit.
- `__Host-` cookies are `Secure`. Browser tests need https, or a browser that treats `localhost` as secure.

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
- 7.6.2: start a login only on an explicit user action. Today `GET /auth/login` alone creates a session when the SSO session is alive.
- 7.5.1 (part): decide whether issuing an API key needs a recent authentication (`max_age`).

## App gaps found while writing the checklist

Phase 5 did not fix these. If the phase 5 final review has not either, phase 6 does.

- 15.3.2: the openai SDK follows redirects by default. Give `AsyncOpenAI` in `interfaces/api/app.py` an HTTP client with redirects off.
- 11.5.1: Authlib's `nonce` has 20 alphanumerics (about 119 bits). Pass `nonce=secrets.token_urlsafe(32)` to `create_authorization_url`.
- 16.3.2: a 404 on another patient's questionnaire or key is not logged.
- 16.3.3: input validation failures (422) and the API key limit are not logged.

## API key screen

- The secret is in the issue response only. Label: 1 to 64 characters, no control characters. The sixth key is 409.
- Users get a token from Keycloak's token endpoint by client credentials and call `/api/v1` with it. The user-facing document for this is phase 7's.
