# Carried over from phase 4 (API and storage)

Source: the phase 4 final whole-branch review and its scoped re-review. Phase 4 was merged to main at the merge commit "Merge phase 4: API and storage". Read this file before designing phase 5.

## Fix first (ruling R22: phase 5 cannot merge with these open)

1. **O1. A settings error leaks part of the DB password.**
   - `openit-serve` prints a plain-text pydantic `ValidationError` traceback when a setting is missing or invalid.
   - The traceback's `input_value` shows part of the DB password.
   - Fix it the way `openit-admin` already does: catch the error and print only the `OPENIT_*` names.
2. **N1. The disconnect test's guard does nothing.**
   - In `tests/interfaces/api/test_real_disconnect.py`, the `no_asyncgen_finalization` fixture is a no-op, because pytest-asyncio restores the asyncgen hooks.
   - Install the keeper finalizer inside the test's own run and assert that it is installed. That makes R21's guard real.
3. **N2.** Spec §15.16 should record the `startup failed` line with `error_kind=startup:<class>`.

## For phase 5–7

### Phase 5 (Keycloak auth)

- **The seam.** Replace `current_patient` (`interfaces/api/auth.py:14`) itself with the real dependency: bearer token → introspection → patient role → `PatientId`. Do not do it through `dependency_overrides`; keep `patient_dependency` for tests only. `create_app_from_env` must keep answering 401 until then.
- **API keys must resolve to the human patient's `sub`.** Otherwise sessions opened with an API key get the client's service-account id as `owner_id`. The web and API would then stop sharing sessions (§4 "웹과 API를 오가며 이어 한다"), and foreign-session 404s would block the patient's own sessions.
- **Public surface to decide:**
  - `/docs`, `/redoc` and `/openapi.json` are public today. Disable them in production with `FastAPI(docs_url=None, redoc_url=None, openapi_url=None)` behind a setting, or justify exposing them. ASVS 5.0 V13 covers exposed documentation and monitoring endpoints; check the exact item.
  - `/readyz` reveals component status. Keep it internal, at Caddy or on a separate port.
  - Add Keycloak to `/readyz` (architecture design §5 says DB, Keycloak and vLLM).
- **ASVS V16 security logging vs §9.** V16 wants authentication and authorization failures logged, with the actor. §9 allows only session id, turn seq, request id, error kind and time. Decide and document it: for example, the app logs `error_kind=auth:*` with `request_id`, and Keycloak's own event log holds the user.
- **Authorization tests:** a matrix of every route × {no token, other patient, revoked role}. Today the API-level foreign-patient turn test is missing (T12-M5).
- **Anti-automation.** One approved patient can open unlimited sessions and turns, and every turn costs GPU time. Decide rate limits (app or Caddy).
- **The middleware stack.** Fix the 500 path's missing request id (T11-M1) when the auth middleware goes in.
- **The new tables** (API-key mapping, web sessions) go in migration 0002. The app refuses to start until `openit-admin db upgrade` runs, which is the intended behaviour.

### Phase 6 (web)

- **SSE.** Turns stream over POST SSE (ADR 0008). Use `fetch` streaming. Handle `waiting`, `token`, `done` and `error` with `retryable`, and the 409 and 422 problems before the stream. After a broken stream, reload `/messages` and the summary (R10, m8).
- **The page view.** It carries ids, item text, applicability, value, display and a blank-reason code. The words for blank reasons come from the questionnaire data (engine design 10.7). A virtual form needs more, and `ItemView` and `FieldView` would have to grow (additive):
  - field labels and choices;
  - the item `prefix` and `section`.

  Settle m6 (values on not_applicable items) first.
- **Times** are UTC ISO strings; convert to KST on display (§7).
- **CSRF.** Web routes authenticate with cookies and need CSRF protection. Keep `/api/v1` bearer-only so it is not CSRF-able.
- Import `Services` from its own module (m3) when adding web routers.

### Phase 7 (deploy)

- **Exactly one app process** (ADR 0004, R7). `clear_all_locks` at startup and the in-process `LocalTurnSlots` assume it, so no second replica and no overlapping rolling update. Run `openit-serve --host 0.0.0.0` (there is no workers flag; keep it that way).
- **Migrations.** The app refuses a DB behind head, so compose needs a one-shot `openit-admin db upgrade` service, or an entrypoint step, before the app starts. That is the 갱신 command (§9).
- **Health checks.** Point the container healthcheck at `/healthz`. Use `/readyz` for readiness and monitoring only: vLLM being down should not restart the app.
- **Shutdown.** Set uvicorn `timeout_graceful_shutdown` and compose `stop_grace_period` above the worst turn (about 60 s), so in-flight turns save or discard cleanly.
- **Caddy:**
  - body size limit (m7);
  - no response buffering for `text/event-stream`;
  - forward client disconnects;
  - HSTS and security headers.
- **Settings:** `database_url` as `SecretStr`; bounds on `turn_concurrency ≥ 1`, positive budgets, `stale_lock_seconds` above the worst turn, and `model_error_retention_days ≥ 1` (T10, T11-M6). Fix I2 first, so the operator command and the app read one retention value.
- **Metrics.** FastAPI 0.165 ships an OpenTelemetry module, off unless `FASTAPI_OTEL_AUTO_CONFIGURE=true`. Check whether it is the "API 서버 표준 라이브러리의 기본 HTTP 지표" of §9 before adding another library. Make sure it does not record exception messages.
- **Carried from earlier phases:** the GPU e2e overall time limit (§15.19); R12 interference to observe on the GPU run.

