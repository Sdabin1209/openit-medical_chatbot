# Phase 7 Part 1: App Changes Before the Install — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Close the phase 6 leftovers and give the install bundle (part 2) the app behaviour it relies on.

**Architecture:** Small, independent changes to the existing FastAPI app and React app. New behaviour comes from settings in `interfaces/settings.py`; the address-limit switch lives in `RateLimits`.

**Tech Stack:** FastAPI, pydantic-settings, prometheus-fastapi-instrumentator 8.1.0, React/Vitest, Playwright browser tests.

**Spec:** `docs/superpowers/specs/2026-11-29-phase7a-app-hardening-design.md` (with ADR 0014). Background: `.scratch/phase7-deploy/carryover.md`.

## Global Constraints

- TDD: write the failing test first and watch it fail.
- Every commit passes `uv run pytest -q`; web changes also `npm --prefix web test`, `run lint`, `run typecheck`, `run build`. `ruff`, `mypy`, `lint-imports` stay clean.
- Never rewrite commits; messages end with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
- Never commit `NoneCommit/`, `web/node_modules`, `web/dist`. Do not edit `CLAUDE.md` (the controller does).
- `problem_lines` must name every bad setting as `OPENIT_<NAME>: missing|invalid`; never print values.
- Logs carry only session_id, turn_seq, request_id, error_kind and event names.
- Container and browser tests: `-m integration`, one file at a time; iterate on browser tests with `-k` on one engine and run the whole file once at the end.
- An unexplained engine or tool failure gets at most 15 minutes of investigation, then is recorded in the report.
- npm additions only with `--before=<date 7 days ago>`. Python packages pinned by `uv.lock`.

## Review Focus

1. A newer login that is not yet approved must also clear older tabs (Task 1).
2. Two tabs of the same login loading one after the other must not clear each other (Task 1).
3. A database with no key rows must delete no key client (Task 3).
4. `OPENIT_ADDRESS_LIMITS` empty, `ON` or `true` refuses to start and names the setting (Task 4).
5. A too-small `stale_lock_seconds` is reported by name, not silently (Task 5).

---

### Task 1: A newer login clears older tabs; safe reload path

**Files:** Modify `web/src/sessionChannel.ts`, `web/src/auth.tsx`, `web/src/pages/ReplacedPage.tsx`; tests `web/src/sessionEnd.test.tsx`, `web/src/pages/ReplacedPage.test.tsx` (create)

**Interfaces:**
- `TabMessage` gains `{ type: "login"; login: string | null }`; `read()` accepts it (string or null).
- When `GET /account/session` makes the gate `ready`, it sends `{type: "login", login: <csrf token>}`; when it answers not-approved, `{type: "login", login: null}`. A tab holding a login different from the message's `login` (every login differs from null) moves to `replaced`. The same login does nothing. `seen` is unchanged.
- `ReplacedPage` reloads `/` when its path starts with `//` or does not start with `/`.

- [ ] **Step 1: Failing tests:** `a newer login clears an older tab`; `a not-approved newer login clears it too`; `the same login loading again clears nothing`; `ignores a login message without a string or null`; `reloads home for a path starting with //`.
- [ ] **Step 2–4:** implement; web checks pass. **Step 5: Commit** "Clear older tabs when another login loads".

### Task 2: The expiry warning stays reachable

**Files:** Modify `web/src/SessionWarning.tsx` (or where the warning state lives), `web/src/ConfirmDialog.tsx`, `web/src/styles/base.css` / `web/src/chat/chat.css`; tests `web/src/sessionWarning.test.tsx` or the existing warning tests, `web/src/ConfirmDialog.test.tsx` (create if missing)

**Interfaces:**
- While the warning shows, `.tab-list` is not sticky (e.g. `body:has(.session-warning) .tab-list { position: static; }`).
- When the warning appears while a `ConfirmDialog` is open and not busy, the dialog cancels (calls `onCancel`), so the warning's button can be used; a busy dialog stays.

- [ ] **Step 1: Failing tests:** `an open question is closed when the warning appears`; `a busy question stays`; the CSS rule asserted in a test that reads the stylesheet.
- [ ] **Step 2–4.** **Step 5: Commit** "Keep the expiry warning reachable".

### Task 3: The key sweep never deletes on a database that knows none of the keys

**Files:** Modify `src/openit/application/api_keys.py`; test `tests/application/test_api_keys.py`

**Interfaces:** `ApiKeyService.cleanup` deletes row-less key clients only when at least one key row's `client_id` is in the provider's fresh key-client list; otherwise it deletes none and logs a warning with `error_kind="cleanup:no_known_client"`. Row removal for missing owners is unchanged.

- [ ] **Step 1: Failing tests:** `test_cleanup_deletes_no_client_with_an_empty_key_table`; `test_cleanup_deletes_no_client_when_no_row_is_listed` (rows of other client ids); `test_cleanup_still_removes_a_stray_beside_a_known_key`. Update existing tests that relied on sweeping with no known key (this is the intended change; list them in the report).
- [ ] **Step 2–4:** also run `uv run pytest -q -m integration tests/interfaces/test_admin.py`. **Step 5: Commit** "Sweep key clients only when the database knows one of them".

### Task 4: The address-limit switch

**Files:** Modify `src/openit/interfaces/settings.py`, `src/openit/interfaces/api/rate_limit.py`, `src/openit/interfaces/api/app.py`; tests `tests/interfaces/test_settings.py`, `tests/interfaces/api/test_rate_limit.py`, `tests/interfaces/api/test_create_app.py`, and every helper that builds `AppSettings`

**Interfaces:**
- `AppSettings.address_limits: Literal["on", "off"]` — required, no default (`OPENIT_ADDRESS_LIMITS`).
- `RateLimits(storage, overrides=None, *, address_limits: bool = True)`; with `False`, `check("auth", ...)` and `check("bearer", ...)` count nothing. `turn`, `session_start`, `api_key_issue` unchanged.
- Startup logs the event `address_limits_on` or `address_limits_off` (follow the existing startup log pattern).

- [ ] **Step 1: Failing tests:** settings: missing → `OPENIT_ADDRESS_LIMITS: missing`; `""`, `"ON"`, `"true"` → `OPENIT_ADDRESS_LIMITS: invalid`; `on`/`off` load. rate limit: with off, 100 `auth` and `bearer` checks pass while `turn` still limits. create_app: the built app's limits follow the setting; the startup log line.
- [ ] **Step 2–4:** `uv run pytest -q` and `uv run pytest -q -m integration tests/e2e/test_login_flow.py`. **Step 5: Commit** "Choose address limits at install".

Note for the controller: add `OPENIT_ADDRESS_LIMITS` to CLAUDE.md's required settings.

### Task 5: Setting bounds, secret database URL, model key, shutdown grace

**Files:** Modify `src/openit/interfaces/{settings,serve,admin}.py`, `src/openit/interfaces/api/app.py`; tests `tests/interfaces/{test_settings,test_serve,test_admin_settings}.py`, `tests/interfaces/api/test_create_app.py`

**Interfaces:**
- `database_url: SecretStr` (callers use `.get_secret_value()`).
- Bounds: `turn_concurrency >= 1`; `first_token_budget_seconds > 0`; `after_first_token_seconds > 0`; `session_idle_minutes >= 6`; `session_max_hours >= 1`; `model_error_retention_days >= 1`; `api_key_issue_max_session_minutes >= 1`; `stale_lock_seconds > first_token_budget_seconds + after_first_token_seconds` (a field validator on `stale_lock_seconds`, so `problem_lines` names it).
- `AppSettings.vllm_api_key: SecretStr | None = None`; both vLLM clients use it, `"EMPTY"` when unset.
- `AppSettings.shutdown_grace_seconds: int = 70` (`>= 1`); `openit-serve` passes `timeout_graceful_shutdown`.

- [ ] **Step 1: Failing tests:** each bound refused with its `OPENIT_` line (parametrized), the stale-lock relation; `repr(settings)` and a validation error never show the database password or the vLLM key; the built vLLM clients carry the key (inspect `client.api_key`) and `"EMPTY"` without it; `serve.main` calls `uvicorn.run` with `timeout_graceful_shutdown=70` and the configured value.
- [ ] **Step 2–4:** `uv run pytest -q`, `uv run pytest -q -m integration tests/interfaces/test_admin.py`. **Step 5: Commit** "Bound the settings, key the model servers and drain on shutdown".

### Task 6: HTTP metrics

**Files:** Modify `pyproject.toml`, `uv.lock`, `src/openit/interfaces/api/app.py`; test `tests/interfaces/api/test_metrics.py` (create)

**Interfaces:** `prometheus-fastapi-instrumentator==8.1.0` (add to both import-linter forbidden contracts); the app serves `GET /metrics` (not in the OpenAPI schema), labelled by route template only; unmatched paths grouped. `FASTAPI_OTEL_AUTO_CONFIGURE` stays unset.

- [ ] **Step 1: Failing tests:** after `GET /api/v1/sessions/<uuid>`, `/metrics` names the template `/api/v1/sessions/{session_id}` and not the uuid; an unknown path with a secret-looking segment does not appear; `/metrics` is not in `openapi.json` (the committed `web/openapi.json` test still passes).
- [ ] **Step 2–4.** **Step 5: Commit** "Expose the standard HTTP metrics".

### Task 7: Browser checks and records

**Files:** Modify `tests/browser/test_web_flow.py` (or a new `tests/browser/test_session_end.py`), `docs/security/asvs-5-l2.md`, `docs/accessibility-checklist.md`, `.scratch/phase7-deploy/carryover.md`

- [ ] **Step 1: Browser tests** (chromium and one other engine): a second login in the same browser context clears the first tab; at a 390px width with the warning showing and the page scrolled, the tab row is not hidden behind it.
- [ ] **Step 2:** ASVS 14.3.1 wording matches Task 1; rows that the address switch affects (2.4.1, 6.1.1, 6.3.1) note "on: 프록시·앱 제한 / off(Docker Desktop): 예외" and stay 7단계 몫 for the proxy part; checklist 2.4.11 note; carryover: strike the items done in part 1, add "nginx blocks /metrics" and "nginx reads OPENIT_ADDRESS_LIMITS".
- [ ] **Step 3:** all checks; the browser file once. **Step 4: Commit** "Check the part 1 changes in browsers and record them".
