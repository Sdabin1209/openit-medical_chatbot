# 0021. The counselor is given conversational question sentences

Date: 2026-12-04. Status: accepted (user decision Q103, narrows Q81).

## Context

Model B (the counselor) gets the next item's question as `next.text` and, as it was trained,
carries it into its reply almost word for word: in `lora_b_train.jsonl` the gold reply holds
`next.text` verbatim in 80% of NEXT rows (89% CORRECT, 85% SKIP, 83% HOLD). The training data's
`next.text` was already speech, so the copy read naturally.

Under Q81 the questionnaire data gave B the official form's sentences, for example
"다음과 같은 질병으로 진단을 받았거나, 현재 약물 치료 중이십니까? 당뇨병". B repeated them, and
the conversation read like a printed form; three such questions in a row made the demo
recording unusable.

## Decision

The `questions:` section of `phrases.yaml`, which only feeds B's `next.text`, holds
conversational sentences that keep each item's official meaning and key terms. The official
wording stays in `questionnaire.json`, so the results page and the record are unchanged. A test
checks that every question carries its item's key terms and is not the form's table sentence;
a dataset check confirms none of them equals a training `next.text` (Q80).

## Consequences

- The counselor's speech reads naturally without retraining.
- The form remains the authority for items, fields, choices and branching (Q81); only the
  spoken question moved away from the printed sentence.
- The better long-term fix is a B that rephrases whatever question it gets; that needs new
  training data, not a framework change.
