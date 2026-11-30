# Design Refresh — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The web app takes the designer's look (tokens, brand top bar, bot avatar, chat bubbles, start screen, progress bar) while keeping our paper-style form and every behaviour, built as maintainable components.

**Architecture:** Design values live only in `web/src/styles/tokens.css`; new visual pieces are small React components with their own CSS beside them; images are files; the server adds a progress count to the questionnaire page.

**Tech Stack:** React 19, Vite, CSS, Vitest + axe, Playwright (browsers in Docker), FastAPI.

**Spec:** `docs/superpowers/specs/2026-11-30-design-refresh-design.md` (read "설계 확인 뒤 정한 것"). Reference look: `NoneCommit/temp/referenceHTML/문진도우미_프론트_v4.02.html` — read its `<style>` and the rendering part (lines ~1039-1165) for values and shapes only; never copy its code, class names or base64 strings into the app (extract the two logo PNGs to files with a one-off script, not committed). Carry-over: `.scratch/revisit/carryover.md`.

## Global Constraints

- TDD; every commit passes `uv run pytest -q`, ruff, mypy, lint-imports, `npm --prefix web test`, `run lint`, `run typecheck`, `run build`, `run check:api`.
- Every color, size and font is a token in `web/src/styles/tokens.css`; no other file sets a color literal (a test enforces it, if one does not already).
- WCAG 2.2 AA: text contrast ≥ 4.5:1 (large ≥ 3:1), non-text ≥ 3:1, target size ≥ 24px, reflow at 320px, visible focus; axe passes on every screen test.
- No external fonts or CDN; strict CSP unchanged.
- Behaviour unchanged except the progress bar; existing tests keep passing (update selectors only where markup changed, never weaken an assertion).
- npm additions only with `--before=<date 7 days ago>`; avoid new dependencies.
- Never rewrite commits; trailer `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Do not edit `CLAUDE.md`.

## Review Focus

1. A token value that fails contrast on the surface it is used on (the mockup's light gray text) (Task 2).
2. The progress count for a session with turned-off items, an aborted session, and zero items (Task 1).
3. Reflow at 320px with the brand top bar, the progress strip and the tabs together (Task 3).
4. Screen-reader names for the logos (alt text), the bot avatar (decorative), and the progress bar (Task 3/4).
5. Existing browser tests keep finding their elements (Task 5).

---

### Task 1: The progress count in the questionnaire page

**Files:** `src/openit/application/sessions.py` (page view), a pure helper beside `src/openit/domain/progress.py`, `web/openapi.json` + generated types, tests.

**Interfaces:** `QuestionnairePage.progress: {done: int, total: int}` where total = items enabled now, done = those in `closed`; computed with the session's own questionnaire as the page is.

- [ ] Failing tests: counts for a fresh, a mid-way, an ended, an aborted session; a turned-off item leaves both counts; total 0. Implement; regenerate API types. Commit "Count the finished items for the progress bar".

### Task 2: Tokens and brand assets

**Files:** `web/src/styles/tokens.css`, `web/src/styles/base.css`, `web/src/assets/brand/{yonsei-seal.png, openit-logo.png}`, `web/src/brand/BotIcon.tsx` (SVG component), favicon (`web/index.html`, `web/public/` or asset), a token contrast test.

- [ ] Failing tests: the contrast test over the token pairs actually used (text on background, text on surface, accent text on accent, muted text, border/focus non-text); BotIcon renders a decorative SVG (`aria-hidden`). Set the tokens from the mockup (adjusted for contrast, reasons in comments), add the assets. Commit "Take the designer's colours, fonts and brand assets".

### Task 3: Top bar, session strip with progress, start screen

**Files:** `web/src/pages/Shell.tsx` (+ CSS), a `BrandBar` component, a `SessionStrip`/`ProgressBar` component used by `SessionPage` and `FormPage`, `web/src/pages/SessionsPage.tsx` (start hero; ended-row link text "대화 보기" per the carry-over), tests.

**Interfaces:** progress bar is a `role="progressbar"` (or `<progress>`) with an accessible name and the visible "N / M 항목" or "완료" (ENDED only); status line words per spec item 3.

- [ ] Failing tests per component (names, states, axe, 320px no horizontal scroll in the page tests). Implement. Commit "Put the brand bar, the progress strip and the start screen in".

### Task 4: Chat look and carried accessibility items

**Files:** `web/src/chat/ChatLog.tsx`, `Composer.tsx`, `ChatPanel.tsx`, `chat.css`, `ConfirmDialog.tsx`, `web/src/questionnaire/Revisit.tsx`, tests.

- [ ] Counselor bubble with BotIcon avatar and the name "문진 도우미" (avatar decorative; the existing visually hidden speaker label stays), patient bubble navy, waiting dots, composer, error strip and dialog per the mockup look. Carry-over: `aria-disabled` buttons expose why they are unavailable (e.g. `aria-describedby` to a short reason); focus goes somewhere sensible when a re-read removes an open revisit confirmation. Failing tests first; existing chat tests adjusted only for markup. Commit "Give the chat the designer's look".

### Task 5: Form colours, browser check and records

**Files:** `web/src/questionnaire/questionnaire.css`, `web/src/pages/pages.css` (token use only), `tests/browser/test_web_flow.py` (selectors only if needed), `docs/accessibility-checklist.md`, `docs/adr/0018-*.md`, `.scratch/revisit/carryover.md` (strike the items done).

- [ ] Form uses the new tokens (structure unchanged); the browser test file passes on Chromium and one other engine at wide and 320px; checklist rows updated (contrast, reflow, non-text contrast, target size); ADR 0018 (design values as tokens and components; options from the spec; Q98). Commit "Dress the form in the new look and record it".
