# Answer Suggestions Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The chat shows "이렇게 답해 볼 수 있어요" chips with ready-made answers for the item being asked, from one optional data file, behind a port an LLM implementation can replace later.

**Architecture:**
- A `Suggester` port in `domain/ports.py`, with a `FileSuggester` adapter that reads `questionnaires/<folder>/suggestions.yaml` when it exists.
- A `SuggestionService` in `application/` finds the session's current item.
- A separate web route `GET /account/sessions/{id}/suggestions`, called by the screen after each form re-read.
- One line in `interfaces/api/app.py` picks the adapter.
- Deleting the data file turns the feature off; the model inputs are untouched.

**Tech Stack:** Python 3.12, FastAPI, PyYAML (already used by the questionnaire loader), React 19, Vitest, MSW (mock mode).

**Spec:** `docs/superpowers/specs/2026-12-01-answer-suggestions-design.md` (read "검토 뒤 정한 것").

## Global Constraints

- Port: `class Suggester(Protocol): async def suggest(self, request: SuggestionInput) -> tuple[str, ...]`. `SuggestionInput` is a frozen model with `questionnaire_url: str`, `questionnaire_version: str`, `item_id: str`, `state: SessionState`.
- Data file: `questionnaires/national-health-screening/suggestions.yaml` = `questionnaire: {url, version}` + `items: {<item id>: [<text>, …]}`. It is optional: when absent, every answer is empty. Only normal answers go in: no vague or refusal answers, and no tags.
- Load-time refusals, by name: a url/version different from the folder's questionnaire, an unknown item id, an empty list, an empty text.
- API: `GET {/account}/sessions/{session_id}/suggestions` → `{"item_id": str | null, "suggestions": [str]}`. It is a web route only, not under `/api/v1`, with the same auth and rate limits as the other session reads.
- The service returns an empty list for a session that is not active, for no current item, and when the port raises or exceeds its time limit. Someone else's session is refused the way the other reads are.
- No Korean phrase strings in `src/`. Model A and B inputs, turns and the questionnaire page response are unchanged. Every layer rule holds (`uv run lint-imports`).
- Chips: "이렇게 답해 볼 수 있어요"; pressing one sends its text. A chip cannot be pressed while a turn waits or while the input box holds text (`aria-disabled` with a one-line reason). Tokens only; axe passes; mock mode serves the route.
- TDD; every commit passes `uv run pytest -q`, ruff, mypy, lint-imports, `npm --prefix web test`, `run lint`, `run typecheck`, `run build`, `run check:api`. Never rewrite commits; trailer `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Do not edit `CLAUDE.md`.

## Review Focus

1. A session on an older questionnaire version gets no chips rather than another version's (Task 1).
2. A slow or failing suggester never delays or breaks the chat or the form (Task 1 service time limit; Task 3 separate request).
3. A chip pressed twice quickly sends one turn (Task 3).
4. The install without `suggestions.yaml` starts and shows no chips (Tasks 1 and 2).
5. A chip sentence that names a choice exactly matching a form option still reads as natural speech: the wording is judged by people, and the next GPU run checks how model A reads it (Task 2 record).

---

### Task 1: Port, file adapter, service and route

**Files:**
- `src/openit/domain/ports.py` (`SuggestionInput`, `Suggester`)
- create `src/openit/adapters/questionnaire/file_suggestions.py` (`FileSuggester.load(folder: Path, questionnaire: Questionnaire) -> FileSuggester`, `async suggest(...)`)
- create `src/openit/application/suggestions.py` (`SuggestionService(uow_factory, suggester, timeout_seconds)`, `async for_session(patient, session_id) -> Suggestions` with `Suggestions(item_id: str | None, suggestions: list[str])`)
- create `src/openit/interfaces/api/suggestions.py` (router for the account prefix only)
- `src/openit/interfaces/api/app.py` and `services.py` (wiring)
- `web/openapi.json` + the generated web types
- tests under `tests/adapters/questionnaire/`, `tests/application/`, `tests/interfaces/api/`, with fixtures beside the mini questionnaire in `tests/adapters/questionnaire/fixtures/mini/`

**Interfaces:** Produces the port and the route above.

- [ ] Failing tests:
  - adapter: no file → empty for any item; matching url/version/item → the list in order; another version or url → empty; each load-time refusal raises naming the file and the cause
  - service: someone else's session → the same refusal as `SessionService.page`; an ended or aborted session → `item_id` None and empty; a suggester that raises or sleeps past the limit → empty, no exception
  - API: the response shape for an active session; unauthenticated → 401; not under `/api/v1`
  - the app starts with a questionnaire folder that has no `suggestions.yaml`
- [ ] Implement. Regenerate the API types (`uv run python -m openit.interfaces.export_openapi web/openapi.json`, then `npm --prefix web run gen:api`). Commit "Ask a suggester for the asked item's answers".

### Task 2: The suggestions of the national screening form

**Files:** create `questionnaires/national-health-screening/suggestions.yaml`; test `tests/questionnaires/test_national_health_screening_suggestions.py`; the next-run list in `docs/research/gpu-real-model-e2e.md` (add "send every chip and note what is saved").

**Interfaces:** Consumes Task 1's `FileSuggester.load`.

- [ ] Failing tests (skip with a reason when the file is absent):
  - the file loads through `FileSuggester` against the real questionnaire
  - every item a patient answers has at least 2 texts
  - no text contains "말하고 싶지 않", "대답하기 싫", "글쎄", "가끔", "그때그때" or "모르겠"
  - "확인한 적이 없어요" (the form's "모름" for Q3) is allowed
- [ ] Write the texts from the 4.03 mockup (`NoneCommit/temp/referenceHTML/문진도우미_프론트_v4.03.html`, chips) fitted to our item ids, fields and the official form's choices (`docs/research/national-screening-form-2026.md`). Write new ones in the same style where 4.03 has none (for example Q8_2, Q9_2, Q10, Q7_2, Q5_1). Use no training-data sentences. Commit "Give each screening item a few ready answers".

### Task 3: The chips on the screen, and the records

**Files:**
- create `web/src/chat/Suggestions.tsx` and its CSS beside it, with its test
- `web/src/chat/useConversation.ts` (fetch the suggestions after each form read; no change to sending)
- `web/src/chat/ChatPanel.tsx` (place the chips above the composer)
- `web/src/api/` client (the route)
- `web/src/mocks/handlers.ts` and `scenarios.ts` (serve the route from mock data)
- `docs/adr/0020-*.md`, `GLOSSARY.md` ("추천 응답")

**Interfaces:** Consumes the route from Task 1.

- [ ] Failing tests:
  - chips show under "이렇게 답해 볼 수 있어요" for the active item
  - pressing one sends exactly that text once (a fast double press sends once)
  - not pressable while a turn waits or while the box has text, with the reason given; pressable again when the box is empty
  - an empty list draws nothing
  - a failed or slow suggestions request leaves the chat working
  - axe passes
  - in mock mode the `active` scenario shows chips
- [ ] Implement. Write the ADR (port + replaceable implementations; options A/B/C from the spec; how to switch the feature off, remove it or replace it with an LLM) and the glossary entry. Commit "Show the ready answers as chips".
