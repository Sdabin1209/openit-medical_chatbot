# 모델 입력 전제 바로잡기 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 1단계의 문진표 데이터와 문구 층을 바른 전제로 다시 맞춘다. 문진표의 정본은 공식 양식이고, 프레임워크는 해석·언어 처리를 하지 않으며, 모델 입력은 학습 데이터의 모양만 따른다.

**Architecture:** 본체(FHIR Questionnaire)는 공식 양식 기준으로 선택지와 분기를 고친다. 문구 층은 Jinja2 틀 엔진을 걷어내고, 데이터의 단순 문자열에 `{value}`만 넣는 `PhraseBook`으로 바꾼다. 문서와 `CLAUDE.md`는 바른 전제와 바뀐 검증 규칙을 적는다.

**Tech Stack:** Python 3.12, Pydantic v2, fhir.resources(R4B), PyYAML, pytest, import-linter. Jinja2는 뺀다.

**Spec:** `docs/superpowers/specs/2026-11-29-model-input-correction-design.md`(§9 확정 사항이 우선). 요구사항 정본은 `NoneCommit/requirements.md`(Q80, Q81 포함). 지울 것과 다시 설계할 것은 `docs/audit/2026-11-29-premise-audit.md` 목록 (1)에 있다.

## Global Constraints

- 프레임워크는 해석하지 않는다. 문법, 조사, 숫자 읽기 같은 언어 처리를 `src/`에 두지 않는다. 한국어 문구 문자열도 `src/`에 두지 않는다(오류 메시지 제외)(Q80).
- 문진표의 문항, 질문 문장, 칸, 선택지, 분기는 공식 양식(`docs/research/national-screening-form-2026.md`)이 정본이다. 모델이 쓰는 칸 키와 값 코드는 학습 데이터를 따르되, 양식이 더 넓으면 양식을 따른다(Q81).
- 문구는 단순 문자열이고 자리표는 `{value}` 하나뿐이다. 조건, 반복, 계산은 없다(설계 §3).
- 숫자 값 표기: 정수와 같은 값이면 소수점을 빼고(`3.0`→`"3"`), 그 밖에는 Python `str(float)`(`2.5`→`"2.5"`)로 쓴다.
- 문진표 판은 세 파일 모두 `1.1.0`이다. `url`은 그대로 `https://openit.local/fhir/Questionnaire/national-health-screening`이다.
- 학습 데이터 위치는 `OPENIT_DATASET_DIR` 환경 변수로만 받는다. 데이터 시험은 `@pytest.mark.dataset`을 붙이고, split마다 노드 ID로 하나씩 돌린다.
- 이미 있는 커밋을 고쳐 쓰지 않는다(rebase, amend, force-push 금지). 커밋 메시지 끝에 `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`을 붙인다. 브랜치는 `fix-input-premise`다.

## Review Focus

1. **A가 문진표에 없는 칸 키를 냄(Q64):** 문구 함수는 KeyError로 터지면 안 되고 `PhraseRenderError`를 내야 한다. 2단계가 이것을 "B 입력을 만들 수 없음"으로 센다. → Task 2 시험이 고정한다.
2. **문구가 빠진 선택지 코드나 boolean 값:** 문진 도중이 아니라 불러올 때 오류여야 한다. → Task 2 불러오기 시험이 고정한다.
3. **데이터에 `{value}` 말고 다른 자리표(`{unit}`)나 짝이 안 맞는 중괄호가 있음:** 불러올 때 거부해야 한다. → Task 2 시험이 고정한다.
4. **음주 하위 문항 조건에서 "술 안 마심" 칸이 비어 있음:** 횟수가 0보다 크면 열리고, 횟수가 비어 있으면 "앞 문항 답 없음"이어야 한다. → Task 1 시험이 고정한다.
5. **숫자 값 3.0과 2.5:** 각각 "3"과 "2.5"로 나와야 한다. → Task 2 시험이 고정한다.

---

### Task 1: 본체를 공식 양식 기준으로 맞추고 `!=` 분기 연산자를 더한다

**Files:**
- Modify: `src/openit/domain/questionnaire.py`(`Operator`에 `NE = "!="`)
- Modify: `src/openit/domain/enablement.py`
- Modify: `src/openit/adapters/questionnaire/body.py`(허용 연산자에 `!=`)
- Modify: `questionnaires/national-health-screening/questionnaire.json`, `phrases.yaml`·`phrase-tables.yaml`의 `questionnaire.version`(세 파일 모두 `1.1.0`. 표 파일은 지금 도구로 `--version 1.1.0` 다시 생성)
- Test: `tests/domain/test_enablement.py`, `tests/adapters/questionnaire/test_body.py`, `tests/questionnaires/test_national_health_screening.py`, `tests/questionnaires/expected_form.py`

**Interfaces:**
- Produces: `Operator.NE`. `enablement()`의 `!=` 뜻은 R5를 따른다. 가리키는 칸에 값이 없으면 그 조건은 참(`ENABLED`)이고, 값이 있으면 같지 않을 때 참이다. 조건 칸 문항이 적용되지 않으면 그 상태를 물려받는 규칙은 그대로다.

- [ ] **Step 1: 시험을 먼저 쓴다.**
  - `test_ne_missing_value_is_enabled`
  - `test_ne_equal_value_not_applicable`
  - `test_ne_different_value_enabled`
  - `test_drinking_condition`(실제 문진표 Q7_1·Q7_2, `ALL`):
    - frequency=2, dnd 없음 → `ENABLED`
    - frequency=2, dnd=false → `ENABLED`
    - frequency=2, dnd=true → `NOT_APPLICABLE`
    - frequency 없음 → `PARENT_UNANSWERED`
    - frequency=0 → `NOT_APPLICABLE`
  - `test_every_beverage_offers_four_units`: 모든 술의 unit 칸 코드가 `{"glass","bottle","can","cc"}`이고 display가 잔·병·캔·cc다.
  - `test_q6_1_offers_none`: Q6_1 선택지에 `none`(display "아니요")이 맨 앞에 있고, 나머지 네 코드가 양식 순서대로 있다.
  - `test_form_choices`: `expected_form.py`에 선택지 표시 문구를 더하고 본체와 대조한다(Q3, Q4_1·Q5_1 status, Q6_1, Q7 기간, 술 단위).
  - `@pytest.mark.dataset test_training_codes_are_in_questionnaire`: 학습 데이터의 문항 ID·칸 키·선택지 코드가 모두 본체에 있다. 본체가 더 넓어도 된다. 기존의 "같다" 시험을 이것으로 바꾼다.
  - 본체 계약 시험: `!=`를 허용한다. 허용하지 않는 연산자 예는 `<`로 바꾼다.
- [ ] **Step 2: 실패를 확인한다.** `uv run pytest tests/domain tests/adapters tests/questionnaires -q`
- [ ] **Step 3: 구현하고 데이터를 고친다.** Q7_1·Q7_2의 `enableWhen`은 `Q7.frequency > 0`과 `Q7.does_not_drink != true`이고, `enableBehavior`는 `all`이다. `description`에는 양식과 실제로 다른 점(분 단위 저장, 더한 분기 둘)만 적는다.
- [ ] **Step 4: 통과를 확인한다.** `uv run pytest -q && uv run mypy && uv run lint-imports`. 데이터 시험은 노드 ID로 하나씩 돌린다.
- [ ] **Step 5: 커밋한다.** `git commit -m "Follow the official form for choices and branching; add the != operator"`

---

### Task 2: 문구 층을 단순 문자열로 바꾸고 언어 처리를 지운다

**Files:**
- Delete:
  - `src/openit/adapters/questionnaire/korean.py`
  - `tests/questionnaires/test_phrase_reproduction.py`
  - `tests/support/b_input_emulation.py`
  - 한국어 필터 시험
- Rewrite:
  - `src/openit/adapters/questionnaire/phrase_models.py`
  - `src/openit/adapters/questionnaire/rendering.py`(파일 이름은 `phrase_book.py`로 바꾼다)
  - `src/openit/adapters/questionnaire/loader.py`의 문구 검사 부분
  - `src/openit/domain/ports.py`
  - `questionnaires/national-health-screening/phrases.yaml`
  - `tests/adapters/questionnaire/fixtures/mini/phrases.yaml`·`phrase-tables.yaml`
  - `tests/adapters/questionnaire/test_loader.py`·`test_rendering.py`(→ `test_phrase_book.py`)
- Modify:
  - `tools/extract_phrase_tables.py`: `question`을 빼고, `tests` 패키지를 import하지 않고 환경 변수를 직접 읽는다.
  - `phrase-tables.yaml`(도구로 다시 생성)
  - `src/openit/adapters/questionnaire/__init__.py`
  - `pyproject.toml`: `uv remove jinja2`를 하고 import-linter 금지 목록에서 `jinja2`를 뺀다.

**Interfaces:**
- Produces(`openit.domain.ports`):
  - `PhraseRenderError(Exception)`: 문진표 데이터에 없는 문항이나 칸이라 문구를 만들 수 없을 때 낸다(Q64).
  - `PhraseBook(Protocol)`. 메서드는 모두 순수 함수다.
    - `topic(item_id: str) -> str`, `question(item_id: str) -> str`, `label(item_id: str) -> str`
    - `value_phrase(value: ValueOut) -> str`: 칸의 값 문구. 근사값이면 데이터의 근사 표지를 뒤에 붙인다.
    - `known(values: Sequence[ValueOut]) -> str`: 값 문구들을 데이터의 이음 문자열로 이은 것
    - `ask(reason: str, targets: Sequence[str]) -> str`: 칸마다 (reason, 칸) 문구를 쓰고, 없으면 칸 기본 문구를 쓴다. 이음 문자열로 잇는다.
    - `previous(reason: str, targets: Sequence[str], saved: Mapping[str, SavedValue]) -> str`: 대상 칸의 저장 값 문구다. 데이터에 그 사유의 비교 문항이 있으면, 대상 칸 키의 문항 부분을 비교 문항으로 바꾼 칸의 저장 값을 쓴다. 저장 값이 없는 칸은 건너뛴다.
    - `current(targets: Sequence[str], values: Sequence[ValueOut]) -> str`: 대상 칸의 이번 값 문구
    - `display(field_key: str, value: SavedValue) -> str`: 문진표 페이지용으로, 근사 표지가 없는 값 문구다.
- Produces(`openit.adapters.questionnaire.phrase_models`, Pydantic, `extra="forbid"`, frozen):
  - `ItemPhrases(topic: str, label: str)`
  - `PhraseTables(questionnaire: QuestionnaireRef, items: dict[str, ItemPhrases])`
  - `FieldPhrases(true: str | None = None, false: str | None = None, choices: dict[str, str] = {}, number: str | None = None, ask: str, ask_by_reason: dict[str, str] = {})`
  - `Phrases`:
    - `questionnaire: QuestionnaireRef`
    - `join: str`, `approximate_marker: str`
    - `questions: dict[str, str]`(문항 ID → 공식 양식 문장)
    - `reference_items: dict[str, tuple[str, ...]]`
    - `compare_items: dict[str, dict[str, str]]`(사유 → {대상 문항 → 비교 문항})
    - `fields: dict[str, FieldPhrases]`(칸 키 또는 `*` 한 마디 무늬 → 문구. 칸마다 맞는 무늬가 정확히 하나)
- Produces(`openit.adapters.questionnaire.phrase_book`): `DataPhraseBook(loaded: LoadedQuestionnaire)`
- 불러오기 검사(문제를 모두 모아 `QuestionnaireContractError`로 낸다):
  - 세 파일의 판이 같은지
  - 모든 문항에 topic·label·question이 있는지
  - 모든 칸에 맞는 무늬가 정확히 하나인지
  - 칸 종류에 맞는 문구가 있는지: boolean은 true·false, choice는 모든 코드, 숫자는 `{value}`를 담은 `number`
  - 모든 문구 문자열이 `string.Formatter().parse`로 읽혀 자리표가 `value`뿐인지
  - `reference_items`·`compare_items`가 가리키는 문항이 있는지

- [ ] **Step 1: 시험을 먼저 쓴다.** mini 견본으로 쓴다.
  - `test_value_phrase_boolean`
  - `test_value_phrase_choice`
  - `test_value_phrase_number_formats_integers_without_decimal`(3.0→"3", 2.5→"2.5"; Review Focus 5)
  - `test_value_phrase_appends_marker_when_approximate`
  - `test_known_joins_in_given_order`
  - `test_ask_uses_reason_phrase_then_field_default`
  - `test_ask_joins_targets`
  - `test_previous_uses_compare_item`
  - `test_previous_skips_unsaved`
  - `test_current`
  - `test_display_has_no_marker`
  - `test_unknown_field_raises_phrase_render_error`(Review Focus 1)
  - `test_missing_choice_phrase_rejected_at_load`(Review Focus 2)
  - `test_missing_boolean_phrase_rejected_at_load`
  - `test_placeholder_other_than_value_rejected`(Review Focus 3, `{unit}`과 짝 안 맞는 `{`)
  - `test_field_matching_two_patterns_rejected`
  - `test_version_mismatch_rejected`
  - 실제 문진표:
    - `test_loads_without_contract_errors`
    - `test_questions_are_official_form_sentences`: `phrases.yaml`의 `questions`가 `expected_form.py`의 문장과 같다. 1번·2번 질병 문항은 양식 문장 + " " + 질병 이름이다.
  - 도구: `test_tool_emits_topic_and_label_only`
  - `@pytest.mark.dataset test_phrase_tables_up_to_date`: 도구를 다시 돌린 출력이 커밋된 파일과 같다.
- [ ] **Step 2: 실패를 확인한다.**
- [ ] **Step 3: 구현하고 데이터를 다시 쓴다.**
  - `phrases.yaml`의 값 문구와 되묻기 문구는 짧은 고정 문구로 쓴다. 예:
    - `Q1.*.diagnosed`: true "진단 받음", false "진단 안 받음", ask "진단을 받은 적이 있는지"
    - 술 양: `Q7_1[soju].amount`: number "소주 {value}"
    - 술 단위: `Q7_1[soju].unit`: choices {glass: "잔", …}
  - 학습 데이터 문자열을 글자까지 흉내 내지 않는다.
  - `compare_items`는 `{CONFLICT_MAX_BELOW_USUAL: {Q7_2: Q7_1}}`이다.
  - `approximate_marker`는 "쯤", `join`은 ", "다.
- [ ] **Step 4: 통과를 확인한다.** `uv run pytest -q && uv run ruff check . && uv run ruff format --check . && uv run mypy && uv run lint-imports`, 그리고 데이터 시험을 노드 ID로 하나씩 돌린다. `grep -rn "jinja2\|josa" src tools`가 아무것도 내지 않아야 한다.
- [ ] **Step 5: 커밋한다.** 바뀌는 이유마다 나눈다. 예: 포트와 모델, 구현과 불러오기, 데이터, 도구, 지운 것.

---

### Task 3: 문서와 지침을 바른 전제로 고친다

**Files:**
- Modify:
  - `CLAUDE.md`
  - `GLOSSARY.md`(`mattpocock-skills:domain-modeling` 기준)
  - `docs/superpowers/specs/2026-11-28-architecture-design.md` §8
  - `docs/superpowers/specs/2026-11-28-phase1-questionnaire-data-design.md` §7·§8·§9·§11
  - `docs/adr/0001-framework-decides-next-item.md`
  - `docs/research/b-input-phrase-rules.md`(머리말)
  - `docs/research/national-screening-form-2026.md`(대조 표)
  - `docs/research/langgraph-capabilities.md`(감사 정정 2건 반영 후 처음 커밋)

- [ ] **Step 1:** `CLAUDE.md`를 고친다.
  - "Neither is reinterpreted"를 "입력·출력의 모양이 정본"으로 고친다.
  - 불변식에 두 가지를 더한다.
    - "프레임워크는 해석·언어 처리를 하지 않는다. 모델 입력은 학습 데이터의 모양을 따르고 문자열은 따르지 않는다(Q80)."
    - "문진표의 정본은 공식 양식이다(Q81)."
  - 공용 순수 함수 모듈(`enablement`)을 허용한다는 줄을 더한다(설계 §9.4).
  - Working process에 세 가지를 더한다.
    - 검토자에게 `NoneCommit/requirements.md`와 사용자 결정을 주고, 각 결정이 요구사항·사용자 결정에 닿는지 확인하게 한다.
    - 커밋을 고쳐 쓰지 않는다.
    - 하위 에이전트는 백그라운드로 돌린다.
- [ ] **Step 2:** 설계 문서 두 개와 ADR 0001에서 "글자까지 재현" 문장을 모양 기준으로 바꾼다. 1단계 설계의 해당 절 머리에는 "2026-11-29 바로잡는 설계로 대체됨"을 단다. 역사는 지우지 않는다.
- [ ] **Step 3:** 분석 문서 머리말에 "이 문서의 규칙 정리는 참고 자료일 뿐 명세가 아니다(Q80)"를 단다. 양식 대조 표의 술 단위와 6-1 행을 고친다.
- [ ] **Step 4:** `GLOSSARY.md`를 고친다. "문진표 데이터 파일"의 출처를 공식 양식으로 적고, 질문 문장이 하나라는 점과 값 문구를 적는다.
- [ ] **Step 5:** LangGraph 문서의 정정 두 건(pyright → mypy, 엇갈린 문장)을 반영하고 커밋한다.
- [ ] **Step 6: 확인한다.** `grep -rn "글자까지" docs CLAUDE.md`의 결과가 모두 "대체됨" 표시나 잘못을 설명하는 문장이어야 한다. `uv run pytest -q`도 통과해야 한다.
- [ ] **Step 7: 커밋한다.** `git commit -m "Correct the docs and guidance to the shape-not-strings premise"`
