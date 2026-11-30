# Revisit an Item — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A patient picks an item they already finished, confirms "이 문항 다시 답하기", and the counselor asks it again naturally; after the answer the framework returns to the first open item (also from an ended session, which becomes active again).

**Architecture:** A pure domain function decides which items can be revisited and reopens one; a revisit entry in the turn graph skips A and builds B's `REASK`-shaped input from data phrases; the application and API run it as a turn (lock, queue, `after_seq`, SSE, turn record); the page view carries `revisitable` per item; the web form opens a confirmation on click and sends only on the button.

**Tech Stack:** Python 3.12, FastAPI, LangGraph, SQLAlchemy, React 19, Vitest, Playwright (browsers in Docker).

**Spec:** `docs/superpowers/specs/2026-11-30-revisit-item-design.md` (read "설계 확인 뒤 정한 것"). Requirements: `NoneCommit/requirements.md` Q97 (section 4). Background: `docs/research/b-input-phrase-rules.md`, `docs/adr/0001`, `0008`, `0009`.

## Global Constraints

- TDD: failing test first, watch it fail. Every commit passes `uv run pytest -q`, ruff, mypy, lint-imports; web changes also `npm --prefix web test`, `run lint`, `run typecheck`, `run build`, `run check:api`.
- The framework never checks or rewrites model logic; no language processing and no Korean phrase strings in `src/` (phrases live in `questionnaires/national-health-screening/`).
- B's input for a revisit has exactly the trained `REASK` keys: `action, ask, known, next{question_id, text, type="SAME"}, reason, topic, user_utterance`; `reason="MISSING"`; `ask` = the item's `topic` phrase; A is not called.
- One domain module = one file = one node; node modules never import each other (lint-imports contract "Turn nodes do not import each other": add any new node).
- The next item is decided by the framework from the questionnaire data (ADR 0001).
- Never rewrite commits; trailer `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Do not edit `CLAUDE.md`.

## Review Focus

1. A click alone must never send a request; only the confirmation button does (Task 4).
2. A revisit sent from a stale page (`after_seq` behind) or while a turn runs must be refused and change nothing (Task 3).
3. A revisit of an item that is current, disabled, not yet reached, or of another patient's session must be refused by name (Task 3).
4. A failed revisit (model down) on an ended session must leave it ended and not count towards aborting it (Task 3).
5. After the revisited item is answered, the conversation must continue at the first open item, or end again when none is left (Task 1).

---

### Task 1: Domain — which items can be revisited, reopening one, and the revisit turn

**Files:** a shared pure-function module beside `progress.py` / `enablement.py` for `revisitable_items(state, questionnaire) -> frozenset[str]` and `reopen(state, questionnaire, item_id) -> SessionState`; `src/openit/domain/turn_graph.py` (a revisit entry: `run_revisit(state, item_id, ports) -> TurnResult`); `src/openit/domain/turn/counselor_input.py` (revisit branch building the `REASK` input); `pyproject.toml` (lint-imports contract if a node is added); tests under `tests/domain/`.

**Interfaces:**
- `revisitable_items`: items that are ENABLED and in `state.closed`, minus `state.current_item` when the session is active.
- `reopen`: removes the item from `closed`, sets `current_item`, clears `pending`, sets the re-ask counters to a fresh start for that item, sets status ACTIVE (from ACTIVE or ENDED); raises a domain error naming the item when it is not in `revisitable_items`.
- `run_revisit`: no A call; B input as in Global Constraints; `user_utterance` from the phrase book (Task 2's `book.revisit_utterance(item_id)`); `known` by the usual `known` rule from the item's saved values (empty-`known` rule in the spec item 1); on success `last_reply` set; on failure the turn-start state is returned, with `failure_streak` not incremented when the session was ENDED.

- [ ] Failing tests: revisitable set (answered, held, skipped, limit-skipped items in; current, disabled, unreached out); reopen from active and from ended; reopen refuses by name; a revisit turn with a fake counselor sends exactly the trained keys and values (`reason` MISSING, `next.type` SAME, `ask` = topic, `known` from saved values); after the next ordinary turn answering the item, `current_item` is the first open item, or the session ends when none is left; a child item disabled by the new answer is hidden as today and its stored value kept; failure on an ended session keeps ENDED and `failure_streak` unchanged.
- [ ] Implement; checks pass. Commit "Reopen a finished item and ask it again".

### Task 2: The revisit phrase in the questionnaire data

**Files:** `questionnaires/national-health-screening/phrases.yaml` (or `phrase-tables.yaml`, beside `items.<id>.label`), the phrase-book loader and its port (`book.revisit_utterance(item_id) -> str`), tests.

**Interfaces:** a template in the data (e.g. `"{label} 다시 답할게요"`) filled with the item's `label`; the loader refuses a template without the placeholder; every item has a label (test over all items).

- [ ] Failing tests, implement, commit "Say a revisit in the questionnaire's words". (Task 1 may use a fake book until this lands; do Task 2 before Task 1 if simpler — the controller orders them.)

### Task 3: Application, API and page view

**Files:** `src/openit/application/turns.py` (`begin_revisit`), `src/openit/interfaces/api/turns.py` (route `POST {prefix}/{session_id}/revisit`, body `{item_id: str, after_seq: int}`, same SSE events), `src/openit/interfaces/api/problems.py` (problem type `/problems/item-not-revisitable`), `src/openit/application/sessions.py` (page view: `revisitable: bool` per item), `web/openapi.json` regenerated, tests under `tests/application/`, `tests/interfaces/api/`.

**Interfaces:** same lock, queue, rate limit, first-token budget and turn record as a turn (`utterance` = the phrase, `a_input`/`a_output_raw` NULL, `b_input` = the REASK input); allowed on ACTIVE and ENDED sessions; both prefixes (`/account/sessions`, `/api/v1/sessions`).

- [ ] Failing tests: success streams and records the turn and returns the session to ACTIVE; refused for an item not revisitable (name in the problem), stale `after_seq` (409 turn-out-of-date), busy session (409), another patient's session (404), aborted session; failure on an ended session leaves it ended; the page view marks exactly the revisitable items.
- [ ] Implement; regenerate `web/openapi.json` (`uv run python -m openit.interfaces.export_openapi web/openapi.json`, then `npm --prefix web run gen:api`). Commit "Let a patient revisit an item through the API".

### Task 4: The web form

**Files:** `web/src/questionnaire/QuestionnaireForm.tsx` (and its parts), `web/src/chat/useConversation.ts` (`revisit(itemId)`), `web/src/api/turns.ts` (stream for the revisit route), styles; tests `web/src/**/*.test.tsx`, one browser test in `tests/browser/`.

**Interfaces:** a row whose item is `revisitable` has a button (keyboard reachable, accessible name with the item label); clicking opens a confirmation beside the row with the item's current answer, "이 문항 다시 답하기" and "닫기"; only the confirmation button calls `revisit(itemId)`; disabled while a turn is pending or the session is neither active nor ended; the chat then shows the patient bubble and the streamed counselor reply like a turn; after done the form re-reads.

- [ ] Failing tests: click opens the confirmation and sends nothing; "닫기" sends nothing; the button sends one revisit with `after_seq`; disabled while pending; keyboard; axe passes; a browser test (one engine) revisits an item end to end with the fake model.
- [ ] Implement; web checks pass. Commit "Ask before revisiting an item on the form".

### Task 5: Records and the visit tool

**Files:** `GLOSSARY.md` ("다시 답하기"), `docs/adr/0017-*.md` (revisit through B's REASK shape: why, options from the spec), `tools/real_visit.py` (`revisit ITEM`), `tests/tools/test_real_visit.py`.

- [ ] Failing test for the tool command; implement; ADR and glossary. Commit "Record revisiting and let the visit tool do it".
