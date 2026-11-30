# Welcome Page Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Every screen outside the login frame gets the brand top bar and a card; the first screen becomes a welcome page with the bot icon, a large login button, a sign-up note and three steps.

**Architecture:** One `SignedOutFrame` component (banner with `BrandBar`, one `<main>`, a card) used by every signed-out screen; `LoginPage` fills it with the welcome content; styles in `signedOut.css` with tokens only.

**Tech Stack:** React 19, Vite, CSS, Vitest + axe, Playwright (browsers in Docker).

**Spec:** `docs/superpowers/specs/2026-11-30-welcome-page-design.md`

## Global Constraints

- TDD; every commit passes `uv run pytest -q`, ruff, mypy, lint-imports, `npm --prefix web test`, `run lint`, `run typecheck`, `run build`, `run check:api`.
- Colours and sizes only from `web/src/styles/tokens.css` (`tokens.test.ts` enforces colour literals and unused tokens).
- WCAG 2.2 AA; one `main` and one `banner` per screen; axe passes; reflow at 320px.
- Behaviour and wording of the existing screens unchanged; browser selectors (`link` "로그인") unchanged.
- Never rewrite commits; trailer `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Do not edit `CLAUDE.md`.

## Review Focus

1. A screen ends up with two `main` landmarks or none (the not-found page inside `Shell`, the router's error screen outside it).
2. The welcome text promises something the service does not do.
3. 320px: the steps and the large button fit without sideways scrolling.
4. The loading state and the login-service-down state still announce themselves (`role="status"`/`"alert"`).
5. The browser tests still find "로그인" and the not-approved text.

---

### Task 1: The signed-out frame and the welcome page

**Files:** create `web/src/pages/SignedOutFrame.tsx`, `web/src/pages/signedOut.css`, `web/src/pages/SignedOutFrame.test.tsx`, `web/src/pages/LoginPage.test.tsx`; modify `LoginPage.tsx`, `ExpiredPage.tsx`, `LoginErrorPage.tsx`, `ReplacedPage.tsx`, `NotApprovedPage.tsx`, `LoggingOutPage.tsx`, `LogoutUnconfirmedPage.tsx`, `web/src/auth.tsx` (loading, login-service-down, failed), `web/src/routes.tsx` (`Problem`), `web/src/styles/tokens.css`.

**Interfaces:** `SignedOutFrame({ children, wide? }: { children: ReactNode; wide?: boolean })` renders `<header className="shell-header">` with `BrandBar`, then `<main className="page signed-out">` holding `<div className="signed-out-card">{children}</div>`.

- [ ] Failing tests: frame has one banner with both logo links and one main containing the children; the welcome page has the h1 "건강 문진 도우미", a link "로그인" whose href is `loginHref(next)`, the sign-up note, an ordered list of three steps with the spec's titles, no axe violations; each other signed-out page renders inside the frame (banner present, exactly one main); the not-found page inside `Shell` leaves exactly one main.
- [ ] Implement; full web checks; commit "Give the screens outside the login a frame and a welcome page".

### Task 2: Browser check and records

- [ ] Browser test file passes; screenshots of the welcome page wide and at 320px (`OPENIT_SCREENSHOT_DIR`); ADR 0018 change note; commit "Record the welcome page".
