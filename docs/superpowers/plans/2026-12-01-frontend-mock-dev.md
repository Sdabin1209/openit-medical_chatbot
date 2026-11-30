# Frontend Mock Development Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `npm --prefix web ci` and `npm --prefix web run dev:mock` show every screen in a browser with a fake API (MSW) and a scenario picker, with no server, Docker or network setup, and nothing of it in the production build.

**Architecture:** A mock layer under `web/src/mocks/` (handlers typed by the generated API types, a scenario store in `sessionStorage`, a dev-only picker) is loaded by `main.tsx` only in Vite's `mock` mode through a dynamic import; Vite's `mock` mode drops the `/account`, `/auth` proxy, serves the service worker from a mock-only `publicDir`, and answers the `/auth/login` page navigation with a dev-server middleware. Data builders shared with the component tests move to a `vi`-free module.

**Tech Stack:** React 19, Vite 8, TypeScript, MSW (browser + node), Vitest.

**Spec:** `docs/superpowers/specs/2026-12-01-frontend-mock-dev-design.md` (read "검토 뒤 정한 것").

## Global Constraints

- One new dependency, `msw`, as a devDependency, added with `npm --prefix web install -D msw --before=<date 7 days ago>`; no other new dependency.
- Production components are unchanged (`LoginPage`, `ExpiredPage`, `navigate.ts`, `auth.tsx`, pages); the only production file touched is `web/src/main.tsx`, with a block that runs only when `import.meta.env.MODE === "mock"` and is removed from the production build.
- `npm run dev` (proxy to the app on 127.0.0.1:8000) keeps working as today; `dev:mock` is `vite --mode mock`.
- In `mock` mode: no proxy; unhandled requests are errors (`onUnhandledRequest: "error"`); mock state (scenario, fake sessions) lives only in `sessionStorage` under one key owned by the mock layer.
- Handlers cover every `/account/…` and `/auth/…` route in `web/src/api/schema.d.ts` that the screens call: `/account/session`, `/account/sessions` (GET, POST), `/account/sessions/{id}` (DELETE), `…/messages`, `…/questionnaire`, `…/turns` and `…/revisit` (SSE as `web/src/api/turns.ts` reads it), `/account/api-keys` (GET, POST), `/account/api-keys/{client_id}` (DELETE), `/auth/session`, `/auth/logout`. Login extension is a re-read of `/account/session`.
- Handlers' response bodies are typed with the generated types (`web/src/api/types`); `npm --prefix web run typecheck` must fail when the API types change incompatibly.
- `web/dist` after `npm run build` contains no file name or content matching `msw` or `mockServiceWorker` (a test checks).
- Existing tests keep passing with unchanged assertions; every commit passes `npm --prefix web test`, `run lint`, `run typecheck`, `run build`, `run check:api` and `uv run pytest -q`. Never rewrite commits; trailer `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Do not edit `CLAUDE.md`.

## Review Focus

1. A route the screens call but no handler answers shows as a clear console error, not a silent hang (Task 1: a test calls an unknown route and sees the error).
2. A scenario change or reload keeps the chosen scenario and the fake data; "처음으로 되돌리기" clears it (Task 2).
3. The streamed reply arrives in pieces and ends with `done`, so the waiting dots, the reply and the form re-read behave as with the server (Task 1).
4. The login link in mock mode lands back on `next` as logged in, and logout lands on the welcome page (Task 1).
5. A production build stays free of the mock layer even though `main.tsx` mentions it (Task 1).

---

### Task 1: The mock layer, the dev mode and two scenarios

**Files:** `web/package.json` (+`msw`, script `dev:mock`), `web/vite.config.ts` (mode `mock`: no proxy, `publicDir` = `web/mock-public`, a plugin whose `configureServer` answers `GET /auth/login?next=…` by setting the scenario to logged-in and redirecting to `next`), `web/mock-public/mockServiceWorker.js` (from `npx msw init`), `web/src/main.tsx` (mode-guarded `await import("./mocks/browser")` before render), create `web/src/mocks/{handlers.ts, store.ts, browser.ts, scenarios.ts}`, `web/src/testData.ts` (the `vi`-free builders now in `web/src/chat/testServer.ts`: `message`, `madeUpPage`, `SESSION`), `web/src/chat/testServer.ts` (imports them), tests `web/src/mocks/*.test.ts(x)`.

**Interfaces:** Produces `type ScenarioId = string`; `scenarios: Record<ScenarioId, Scenario>` with `Scenario = { label: string; seed(): MockState }`; `loadState(): MockState`, `saveState(s: MockState): void`, `resetState(): void` in `store.ts`; `handlers: RequestHandler[]` in `handlers.ts` reading and writing `MockState`.

- [ ] Failing tests (MSW `setupServer` from `msw/node` with the same `handlers`, rendering the real `routes`):
  - scenario `logged-out`: the welcome page's link "로그인" is shown
  - scenario `active`: the session page shows the conversation and the form; sending a message streams a reply in more than one piece and ends with the form re-read (the reply text appears, the waiting dots go)
  - an unhandled route (`fetch("/account/nope")`) is reported as an error by the mock layer
  - the Vite config in mode `mock` has no proxy and the mock `publicDir`; in other modes the proxy is as today (read the config function's result)
  - the login middleware: `GET /auth/login?next=%2Fsessions%2Fs1` sets the stored scenario to logged-in and redirects to `/sessions/s1`
  - build check: `vite build` into a temporary folder leaves no file name or content with `msw` or `mockServiceWorker`
- [ ] Implement; full web checks; commit "Run the web app on a fake API in a mock mode".

### Task 2: All scenarios, the picker and the guide

**Files:** `web/src/mocks/scenarios.ts`, create `web/src/mocks/ScenarioPicker.tsx` (+ CSS beside it, tokens only), `web/src/mocks/browser.ts` (mount the picker in its own root outside the app tree), `web/README.md` (create), tests.

**Interfaces:** Consumes Task 1's `scenarios`, `loadState`/`saveState`/`resetState`.

- [ ] Failing tests: each scenario renders its screen:
  - `logged-out` → welcome page
  - `not-approved` → "관리자 승인 후 이용할 수 있습니다."
  - `login-service-down` → its alert
  - `empty` → the start screen with no sessions
  - `active` → conversation
  - `ended` → the list row link "대화 보기"
  - `aborted` → the aborted status line
  - `failed-turn` → the error strip after sending
  - `queued` → the waiting notice before the reply
  - `revisit` → the confirm box and a streamed re-ask
  - `expiring` → the session warning
  - `expired` → "로그인이 끝났습니다"

  Also:
  - the picker lists every scenario, has an accessible name, and passes axe
  - choosing one saves it and reloads (assert the save and the reload call)
  - "처음으로 되돌리기" clears the stored state
  - sessions created or deleted in a scenario survive a reload (store round trip)
- [ ] `web/README.md`: the two commands; how to switch scenarios; where handlers and data live; that typecheck fails when the API changes; that `npm run dev` still talks to a real app on 127.0.0.1:8000.
- [ ] Implement; full web checks; commit "Let a developer pick every screen's situation in the mock mode".
