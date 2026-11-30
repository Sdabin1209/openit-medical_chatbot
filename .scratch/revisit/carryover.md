# Carried over from "revisit an item" (Q97)

Sources: the reviews of the revisit work (branch `revisit`, spec `docs/superpowers/specs/2026-11-30-revisit-item-design.md`, ADR 0017). Each item below was found and deliberately left; none blocks the feature. Pick them up with the work named in each.

## Code

- **Loader message for `revisit_utterance` (T2).** `src/openit/adapters/questionnaire/loader.py` refuses a `{value}` in `revisit_utterance` with the wording of the number-phrase check ("`{value}`는 number 문구에만 쓸 수 있다"). It is true but says nothing about this phrase, whose one slot is `{label}`. The `{label}` slot is checked by count and filled by `str.replace`, so any other braces in the phrase are plain text, as in the other verbatim texts. Reword the message when the loader's messages are next touched.
- **Where the ENDED exemption lives (T1).** `src/openit/domain/turn/account_failure.py` does not count a failure on an ended session, because only a revisit runs on one. That holds while `run_turn` refuses sessions that are not active. If a turn on an ended session ever becomes possible, the exemption must move to the revisit path (for example a flag in the failure) instead of the session's status.
- **Two reads of the active questionnaire (T3).** The page view (`SessionService.page` in `src/openit/application/sessions.py`) judges `revisitable` on `self._questionnaires.active`, the request check (`TurnService.begin_revisit` in `src/openit/application/turns.py`) on `self._ports.questionnaire`. In production both come from the same startup read of the active version, so they agree; nothing checks that. A wiring test that builds the app and asserts both are the same object would close it.

## Screens (for the design overhaul)

- ~~**No reason on a disabled revisit button (T4).** The row's "다시 답하기" button and the confirmation's "이 문항 다시 답하기" are `aria-disabled` while a turn or revisit runs, or on an aborted or closed session, and say nothing about why.~~ Done in the design refresh (commit `a12acd3`): while they wait, both buttons point with `aria-describedby` to "지금은 누를 수 없습니다." (hidden on the row, visible in the confirmation; neutral since the final fix wave, because they also wait after an abort and while an outcome is read); the other `aria-disabled` buttons got reasons too. `web/src/questionnaire/QuestionnaireForm.test.tsx` "says why the buttons wait, and nothing once they work again"; `docs/accessibility-checklist.md` §4.
- ~~**Focus when a re-read removes an open confirmation (T4).** If another window revisits the same item, the page re-reads and the open confirmation that held the focus goes away; the focus falls to the page. Rare; not handled.~~ Done in the design refresh (commit `a12acd3`): the focus goes to the form (`article.paper`, `tabIndex=-1`), and only if it fell to the page. `web/src/questionnaire/QuestionnaireForm.test.tsx` "brings the focus to the form when a new reading takes away the confirmation that held it"; `docs/accessibility-checklist.md` §2.

## Model behaviour (next GPU run)

- **R12 observation.** When a revisit turns a child item off (Q4 answered "아니요"), its values stay stored and hidden (Q79). If that item is another item's reference item in `phrases.yaml` (`reference_items`, e.g. `Q5_1: [Q4_1]`), its values still reach A's `state` as ANSWERED. Fixed by `tests/domain/turn/test_interpreter_input.py::test_a_turned_off_reference_items_kept_values_still_reach_a`; the rule was not changed. See whether it blurs A's output on the real model.
- **Correction-scenario measurement.** With `tools/real_visit.py revisit ITEM`, run 20 to 30 correction scenarios (an earlier item, not the current one; an ended session; a correction that turns a child item off; a re-answer that also talks about another item). Measure the share of corrections that reach the saved values, the share of B's questions that ask the right item, and the time to the first token. If they are low, revisit ADR 0017 (its "다음 GPU 실행에서 잴 것").

## From the final re-review (2026-11-30)

- ~~The session list's ended-row link "대화 보기·다시 답하기" also shows for ended sessions of a questionnaire version that is no longer active, where nothing can be re-answered. Fix in the design overhaul: the list link says only "대화 보기"; the full text stays on the result page, which knows `revisitable`.~~ Done in the design refresh (commit `1ce20c3`): `web/src/pages/SessionsPage.tsx`, `web/src/sessionStatus.ts` `CONVERSATION_LINK_TEXT`; `web/src/pages/SessionsPage.test.tsx` "offers to continue and to view the form on an active row, the conversation too on an ended one, only the form on the others"; ADR 0018.
- The phase 6 web spec (ended rows: "문진표 보기" only) is older than this change; ADR 0017 records the new link.
