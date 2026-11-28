# 2단계 문진 엔진 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 세션 상태와 문진표 데이터만으로 한 턴을 진행하는 LangGraph 턴 엔진(`run_turn`)을 만든다. 엔진은 A·B를 포트로 부르고, 값을 반영하고, 되묻기와 실패를 세고, 다음 문항을 정한다.

**Architecture:** 도메인 모듈 하나 = 파일 하나 = 노드 하나다(`openit/domain/turn/`). 각 파일에는 입력·출력 스키마, 핵심 순수 함수, 그 함수를 감싸는 얇은 노드 함수가 함께 든다. 노드는 `Runtime[Ports]`로 포트와 문진표를 받는다. 그래프 조립과 `run_turn`은 `openit/domain/turn_graph.py`에 둔다. 저장, 시간 예산, 직렬화는 엔진 밖에서 한다.

**Tech Stack:** Python 3.12, Pydantic v2, LangGraph `>=1.2,<2`, pytest(+pytest-asyncio 또는 anyio), import-linter

**Spec:** `docs/superpowers/specs/2026-11-29-phase2-engine-design.md`. 10장이 앞 장들보다 우선한다. 요구사항 정본은 `NoneCommit/requirements.md`(§4, §5, §11, Q20, Q21, Q64, Q72, Q75, Q76, Q79, Q80, Q82). LangGraph API는 `docs/research/langgraph-capabilities.md`의 "권장 사용법"을 따른다.

## Global Constraints

- 엔진은 해석하지 않는다. 문항은 칸 키의 접두로만 정하고, 문구는 `PhraseBook`에서 가져오며, 데이터의 규칙과 요구사항의 서비스 규칙만 적용한다(Q80). 한국어 문구 문자열을 `src/`에 두지 않는다(오류 메시지 제외).
- 노드는 자기 입력 스키마의 필드만 받고 자기 출력만 돌려준다. DB와 모델 서버는 포트로만 닿는다. 저장과 커밋은 엔진 밖에서 한다(§11).
- LangGraph 사용법:
  - 상태는 TypedDict 하나다.
  - 노드는 `add_node(name, fn, input_schema=...)`로 붙인다.
  - 포트는 `StateGraph(..., context_schema=Ports)`로 넣고, 노드는 `runtime: Runtime[Ports]`로 받는다.
  - 토큰과 모델 오류는 `get_stream_writer()`로 `{"type": "token", "text": ...}`와 `{"type": "model_error", ...}`를 내보낸다.
  - 라우터 반환형은 `Literal[...]`이다.
  - 옛 `input=`, `output=`, `config_schema=`는 쓰지 않는다.
- 세는 실패는 FORMAT_VIOLATION, SERVER_ERROR, TIMEOUT_AFTER_FIRST_TOKEN, TRUNCATED, UNBUILDABLE이다. NO_RESPONSE는 세지 않는다. 연속 3이면 ABORTED다(Q20, Q64).
- 문진표 판은 세 파일 모두 `1.2.0`이다(`closing` 문구를 더하므로).
- 학습 데이터는 `OPENIT_DATASET_DIR`로만 받는다. 데이터 시험은 `@pytest.mark.dataset`을 붙이고, split마다 노드 ID로 하나씩 돌린다.
- 커밋을 고쳐 쓰지 않는다. 커밋마다 `uv run pytest -q`가 통과해야 한다. 메시지 끝에 `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`을 붙인다. 브랜치는 `phase2-engine`이다.

## Review Focus

1. **세 번째 되묻기가 다른 문항으로 바뀌어서 나옴:** 횟수는 새 문항 기준 1부터 다시 센다. 한도 건너뜀이 아니다. → Task 4 시험이 고정한다.
2. **되묻기 한도로 건너뛴 문항이 마지막 적용 문항이라 다음이 END:** B를 부르지 않고 `closing` 문구를 상담원 말로 쓰며, `status`는 ENDED다. → Task 7 시험이 고정한다.
3. **정정으로 하위 문항이 다시 적용됨(Q4를 "예"로 고침):** 다음 문항은 다시 열린 하위 문항이고, 그것을 마치면 원래 묻던 문항으로 돌아온다. → Task 4와 Task 8 시나리오가 고정한다.
4. **세지 않는 실패(응답 없음)가 세는 실패 사이에 끼어 있음:** 연속 횟수를 늘리지도 0으로 되돌리지도 않는다. → Task 6 시험이 고정한다.
5. **첫 턴(`last_reply` 없음)에 환자 말이 함께 들어옴:** 첫 턴은 START 경로이고 환자 말은 쓰지 않는다. 그래프 입력 계약으로 이를 고정한다. → Task 7 시험이 고정한다.

---

### Task 1: 공용 타입, 포트, LangGraph 의존성

**Files:**
- Rename: `src/openit/domain/questionnaire.py` → `src/openit/domain/types.py`(import를 모두 고친다)
- Modify: `src/openit/domain/types.py`, `src/openit/domain/ports.py`, `pyproject.toml`(`uv add "langgraph>=1.2,<2"`, 시험용 비동기 도구 하나)
- Test: `tests/domain/test_types.py`, `tests/domain/test_ports.py`

**Interfaces:**
- Produces(`openit.domain.types`, 모두 frozen Pydantic):
  - `Action(StrEnum)`: NEXT, CORRECT, REASK, CONFIRM, HOLD, SKIP, REDIRECT
  - `AValue`: `key: str`, `value: SavedValue | None`, `precision: str`, `status: str`, `save: bool`
  - `AOutput`: `values: tuple[AValue, ...]`, `action: Action`, `reason: str | None = None`, `targets: tuple[str, ...] | None = None`, `note: str | None = None`, `next_item: str`
  - `StateEntry`: `status: str`, `value: SavedValue | None`
  - `AInput`: `question_id: str`, `current_question: str`, `user_utterance: str`, `state: dict[str, StateEntry]`
  - `REASK_LIMIT: Final = "REASK_LIMIT"`(서비스가 만드는 유일한 빈칸 사유 코드)
  - `PendingReask`: `item_id: str`, `fields: dict[str, str]`(대상 칸 → A가 준 status), `ask: str`, `previous: str | None = None`, `current: str | None = None`
  - `SessionStatus(StrEnum)`: ACTIVE, ENDED, ABORTED
  - `SessionState`:
    - `questionnaire_url: str`, `questionnaire_version: str`
    - `saved: dict[str, SavedValue] = {}`, `blank_reasons: dict[str, str] = {}`, `closed: frozenset[str] = frozenset()`
    - `current_item: str | None = None`, `last_reply: str | None = None`
    - `reask_item: str | None = None`, `reask_count: int = 0`, `pending: PendingReask | None = None`
    - `failure_streak: int = 0`, `status: SessionStatus = ACTIVE`
  - `FailureKind(StrEnum)`: FORMAT_VIOLATION, SERVER_ERROR, NO_RESPONSE, TIMEOUT_AFTER_FIRST_TOKEN, TRUNCATED, UNBUILDABLE
  - `COUNTED_FAILURES: Final[frozenset[FailureKind]]`: NO_RESPONSE를 뺀 다섯
  - `TurnFailure`: `kind: FailureKind`, `counted`(프로퍼티 `kind in COUNTED_FAILURES`)
  - `ModelErrorRecord`: `kind: FailureKind`, `raw_output: str | None`, `model_input: dict[str, object]`
  - `TurnRecord`: `a_input: AInput | None`, `a_output_raw: str | None`, `b_input: dict[str, object] | None`, `reply: str`
  - `TurnResult`: `state: SessionState`, `reply: str | None`, `failure: TurnFailure | None`, `record: TurnRecord | None`, `model_errors: tuple[ModelErrorRecord, ...]`
- Produces(`openit.domain.ports`):
  - `InterpreterError(Exception)`: `kind: FailureKind`(FORMAT_VIOLATION, SERVER_ERROR, NO_RESPONSE 중 하나), `raw: str | None`
  - `Interpreter(Protocol)`: `async def interpret(self, a_input: AInput) -> tuple[AOutput, str]`. 두 번째 값은 원래 출력 문자열이다.
  - `CounselorError(Exception)`: `kind: FailureKind`(SERVER_ERROR, NO_RESPONSE, TRUNCATED 중 하나)
  - `Counselor(Protocol)`: `def stream(self, b_input: Mapping[str, object]) -> AsyncIterator[str]`
  - `Ports`: `@dataclass(frozen=True)`, 필드는 `interpreter`, `counselor`, `phrase_book: PhraseBook`, `questionnaire: Questionnaire`

- [ ] **Step 1: 시험을 먼저 쓴다.**
  - `test_counted_failures_exclude_no_response`
  - `test_turn_failure_counted_property`
  - `test_session_state_defaults`
  - `test_a_output_ignores_nothing_it_receives`: 학습 데이터 꼴의 dict 하나를 `AOutput.model_validate`로 읽으면 `next_item`도 담긴다.
  - `test_interpreter_error_carries_kind_and_raw`
  - `test_ports_is_frozen`
- [ ] **Step 2: 실패를 확인한다.**
- [ ] **Step 3: 구현한다.** 파일 이름을 바꾸고 모든 import를 고친다. `lint-imports`를 통과해야 하며, `langgraph`는 domain 금지 목록에 넣지 않는다.
- [ ] **Step 4: 통과를 확인한다.** `uv run pytest -q && uv run mypy && uv run lint-imports`
- [ ] **Step 5: 커밋한다.** `git commit -m "Add turn and session types, interpreter/counselor ports, and LangGraph"`

---

### Task 2: 고정 마침 문구(`closing`)를 데이터에 더한다

**Files:**
- Modify:
  - `src/openit/adapters/questionnaire/phrase_models.py`(`Phrases.closing: str`)
  - `src/openit/domain/ports.py`(`PhraseBook.closing() -> str`)
  - `src/openit/adapters/questionnaire/phrase_book.py`
  - `src/openit/adapters/questionnaire/loader.py`(`closing`을 그대로 쓰는 문장 검사 대상에 넣음)
  - `questionnaires/national-health-screening/phrases.yaml`(`closing` 추가)
  - 세 파일의 `version`을 `1.2.0`으로 올리고, 표 파일은 도구로 다시 만든다
  - `tests/adapters/questionnaire/fixtures/mini/*`
- Test: `tests/adapters/questionnaire/test_phrase_book.py`, `test_loader.py`, `tests/questionnaires/test_national_health_screening.py`

**Interfaces:**
- Produces: `PhraseBook.closing() -> str`는 데이터의 문장을 그대로 돌려준다.

- [ ] **Step 1: 시험을 먼저 쓴다.**
  - `test_closing_is_verbatim`
  - `test_empty_closing_rejected`
  - `test_closing_with_value_slot_rejected`
  - 실제 문진표 시험: `version == "1.2.0"`, `closing`이 비어 있지 않음
- [ ] **Step 2: 실패를 확인한다.**
- [ ] **Step 3: 구현하고 데이터를 고친다.** 실제 문장은 "문진이 모두 끝났습니다. 협조해 주셔서 감사합니다."다. 공식 양식에는 마침 문장이 없으므로 짧은 고정 문장으로 정했다(설계 6.6, [D]).
- [ ] **Step 4: 통과를 확인한다.** `uv run pytest -q && uv run mypy && uv run lint-imports`, 그리고 데이터 시험을 노드 ID로 하나씩 돌린다.
- [ ] **Step 5: 커밋한다.** `git commit -m "Add the fixed closing sentence to the questionnaire data"`

---

### Task 3: A 입력 만들기와 A 부르기 노드

**Files:**
- Create: `src/openit/domain/turn/__init__.py`, `src/openit/domain/turn/interpreter_input.py`, `src/openit/domain/turn/interpret.py`
- Test: `tests/domain/turn/__init__.py`, `tests/domain/turn/test_interpreter_input.py`, `tests/domain/turn/test_interpret.py`, `tests/domain/turn/fakes.py`(가짜 Interpreter·Counselor, mini 문진표 불러오기 도우미)

**Interfaces:**
- Consumes: Task 1 타입·포트, 1단계 `enablement`, `Questionnaire`, `Item.references`
- Produces:
  - `build_a_input(state: SessionState, utterance: str, questionnaire: Questionnaire) -> AInput`(설계 6.1과 10.2)
    - `question_id`는 `current_item`, `current_question`은 `last_reply`다.
    - `state`에 넣는 것은 두 가지다.
      - 지금 문항, 직전 문항(문진표 순서상 바로 앞의, ENABLED인 문항), 지금 문항의 `references`에 속한 칸의 저장 값. `StateEntry("ANSWERED", 값)`으로 넣는다.
      - `pending`이 지금 문항의 것이면, 그 `fields`의 칸 중 저장 값이 없는 칸. `StateEntry(status, None)`으로 넣는다.
  - `async interpret_with_retry(interpreter: Interpreter, a_input: AInput) -> tuple[AOutput, str, list[ModelErrorRecord]]`
    - FORMAT_VIOLATION이면 한 번만 다시 부르고, 그 기록을 남긴다.
    - 두 번째도 FORMAT_VIOLATION이면 `InterpreterError(FORMAT_VIOLATION)`을 다시 낸다. 기록 둘은 예외의 `records` 속성으로 넘긴다.
    - SERVER_ERROR와 NO_RESPONSE는 바로 다시 낸다. SERVER_ERROR는 기록하고, NO_RESPONSE는 기록하지 않는다.
  - 노드 함수 이름은 `interpreter_input_node`, `interpret_node`이고, 입력·출력 스키마는 각 파일에 둔다. 노드는 기록을 `{"type": "model_error", ...}` 스트림 이벤트로도 내보낸다(설계 10.1).

- [ ] **Step 1: 시험을 먼저 쓴다.**
  - `test_a_input_shape_has_four_keys`
  - `test_state_includes_current_previous_and_reference_items`: mini 견본으로, 참조 문항이 있는 문항을 확인한다.
  - `test_previous_item_skips_not_enabled_items`
  - `test_state_includes_pending_fields_with_status_and_null`
  - `test_state_excludes_pending_fields_already_saved`
  - `test_retry_once_on_format_violation`
  - `test_two_format_violations_raise_with_two_records`
  - `test_server_error_recorded_and_raised`
  - `test_no_response_not_recorded`
- [ ] **Step 2: 실패를 확인한다.**
- [ ] **Step 3: 구현한다.**
- [ ] **Step 4: 통과를 확인한다.** `uv run pytest -q && uv run mypy && uv run lint-imports`
- [ ] **Step 5: 커밋한다.** `git commit -m "Build the interpreter input and call the interpreter with one retry"`

---

### Task 4: 값 반영, 되묻기 세기, 다음 문항 노드

**Files:**
- Create: `src/openit/domain/turn/apply_values.py`, `src/openit/domain/turn/count_reasks.py`, `src/openit/domain/turn/next_item.py`
- Test: `tests/domain/turn/test_apply_values.py`, `test_count_reasks.py`, `test_next_item.py`

**Interfaces:**
- Consumes: Task 1 타입, `enablement`, `Questionnaire.item_of`
- Produces(모두 순수 함수):
  - `apply_values(state: SessionState, output: AOutput, questionnaire: Questionnaire) -> SessionState`(설계 6.3, 10.5, 10.6, 10.7)
    - `save=true`이고 값이 null이 아닌 값을 저장하고, 그 칸의 빈칸 사유를 지운다.
    - HOLD·SKIP이면 대상 칸 중 저장 값이 없는 칸에 `output.reason`(없으면 `""`)을 빈칸 사유로 둔다.
    - 끝난 문항을 표시한다. NEXT·HOLD·SKIP은 `current_item`을 끝낸다. CORRECT는 `current_item`에 속한 값을 저장했을 때만 `current_item`을 끝낸다.
    - 그다음 ENABLED인 모든 문항 가운데 칸이 모두 저장된 문항도 끝낸다(Q82).
  - `count_reasks(state: SessionState, output: AOutput, questionnaire: Questionnaire) -> tuple[SessionState, str | None, bool]`(설계 6.4)
    - 반환값은 새 상태, 다시 묻는 문항(REASK·CONFIRM일 때), 한도 건너뜀 여부다.
    - 한도 건너뜀이면 그 문항을 끝내고, 저장되지 않은 대상 칸에 `REASK_LIMIT`을 두고, 횟수를 0으로 되돌린다.
  - `choose_next_item(state: SessionState, output: AOutput, reask_item: str | None, limit_skip: bool, questionnaire: Questionnaire) -> str`(설계 6.5)
    - 반환값은 문항 ID 또는 `"END"`다.
    - 한도 건너뜀 또는 NEXT·CORRECT·HOLD·SKIP이면 처음으로 나오는, ENABLED이고 끝나지 않은 문항이다.
    - REASK·CONFIRM이면 `reask_item`, REDIRECT면 `current_item`이다.
  - 노드 함수 이름은 `apply_values_node`, `count_reasks_node`, `next_item_node`다. `next_item_node`는 `current_item`을 갱신하고, END면 `status=ENDED`로 둔다.

- [ ] **Step 1: 시험을 먼저 쓴다.**
  - apply:
    - `test_saves_only_save_true_non_null`
    - `test_hold_sets_reason_on_unsaved_targets_only`
    - `test_saved_value_clears_blank_reason`
    - `test_correct_of_earlier_item_does_not_close_current`
    - `test_correct_of_current_item_closes_it`
    - `test_item_with_all_fields_saved_is_closed`(Q82)
    - `test_partially_saved_item_stays_open`
  - reask:
    - `test_third_reask_same_item_is_limit_skip`
    - `test_reask_on_another_item_restarts_count`(Review Focus 1)
    - `test_redirect_keeps_count`
    - `test_other_action_resets_count`
    - `test_limit_sets_reask_limit_on_unsaved_targets`
    - `test_reask_without_targets_uses_current_item`
  - next:
    - `test_next_goes_to_first_enabled_unclosed_item`
    - `test_correct_reopening_subitem_goes_there_then_back`(Review Focus 3)
    - `test_confirm_previous_item_then_back`
    - `test_redirect_stays`
    - `test_end_when_nothing_left`
    - `test_not_applicable_and_parent_unanswered_items_are_skipped`
- [ ] **Step 2: 실패를 확인한다.**
- [ ] **Step 3: 구현한다.**
- [ ] **Step 4: 통과를 확인한다.** `uv run pytest -q && uv run mypy`
- [ ] **Step 5: 커밋한다.** `git commit -m "Apply interpreter values, count re-asks, and choose the next item"`

---

### Task 5: B 입력 만들기 노드

**Files:**
- Create: `src/openit/domain/turn/counselor_input.py`
- Test: `tests/domain/turn/test_counselor_input.py`

**Interfaces:**
- Consumes: Task 1 타입, `PhraseBook`, Task 4의 결과(다시 묻는 문항, 한도 건너뜀, 다음 문항)
- Produces:
  - `build_start_input(first_item: str, book: PhraseBook) -> dict[str, object]`
  - `build_b_input(turn_start: SessionState, output: AOutput, saved_now: Sequence[AValue], next_item: str, limit_skip: bool, skipped_item: str | None, utterance: str, book: PhraseBook, questionnaire: Questionnaire) -> tuple[dict[str, object], PendingReask | None]`
    - 키 모양은 설계 6.6의 표를 따르고, 내용 규칙은 6.6과 10.4, 10.10을 따른다.
    - 반환하는 `PendingReask`는 REASK·CONFIRM이면 새로 만든 것이고, REDIRECT면 그대로 유지한 것이며, 그 밖에는 `None`이다.
  - `PhraseRenderError`는 그대로 올린다. 그래프가 UNBUILDABLE로 바꾼다.
  - 노드 함수 이름은 `counselor_input_node`다. 한도 건너뜀 뒤 다음 문항이 END면 `b_input=None`, `reply=book.closing()`으로 표시한다.

- [ ] **Step 1: 시험을 먼저 쓴다.** 행동별 키 집합을 하나씩 확인하는 매개변수 시험이다(START, NEXT, CORRECT, REASK, CONFIRM, HOLD, SKIP, REDIRECT, 한도 건너뜀).
  - `test_end_next_has_type_only`
  - `test_same_type_for_reask_confirm_redirect`
  - `test_confirm_and_limit_known_is_empty`
  - `test_redirect_carries_pending_of_same_item`
  - `test_redirect_without_pending_has_no_ask`
  - `test_note_copied_only_when_present`
  - `test_missing_reason_becomes_empty_string`
  - `test_topic_rule_targets_then_values_then_turn_start_item`
  - `test_limit_then_end_uses_closing_and_no_b_input`
  - `test_unknown_field_raises_phrase_render_error`
- [ ] **Step 2: 실패를 확인한다.**
- [ ] **Step 3: 구현한다.**
- [ ] **Step 4: 통과를 확인한다.**
- [ ] **Step 5: 커밋한다.** `git commit -m "Build counselor inputs in the training shape"`

---

### Task 6: B 부르기와 실패 세기 노드

**Files:**
- Create: `src/openit/domain/turn/counsel.py`, `src/openit/domain/turn/account_failure.py`
- Test: `tests/domain/turn/test_counsel.py`, `tests/domain/turn/test_account_failure.py`

**Interfaces:**
- Produces:
  - `async collect_reply(counselor: Counselor, b_input: Mapping[str, object], emit: Callable[[str], None]) -> str`
    - 토큰마다 `emit`을 부르고, 전체 문장을 돌려준다.
    - `CounselorError`는 그대로 올린다. TRUNCATED·SERVER_ERROR는 기록 대상이다.
    - 노드 함수 `counsel_node`는 `emit`으로 `get_stream_writer()`를 감싸 넘긴다.
  - `account_failure(state: SessionState, failure: TurnFailure) -> SessionState`
    - 세는 실패면 `failure_streak`에 1을 더하고, 3이면 ABORTED다.
    - 세지 않는 실패면 그대로 둔다.
    - application(4단계)도 이 함수를 쓴다(설계 10.1).
  - `reset_failures(state: SessionState) -> SessionState`: 성공한 턴에서 `failure_streak`을 0으로 되돌린다.

- [ ] **Step 1: 시험을 먼저 쓴다.**
  - `test_tokens_emitted_in_order_and_joined`
  - `test_counselor_error_propagates`
  - `test_counted_failure_increments`
  - `test_third_counted_failure_aborts`
  - `test_no_response_neither_counts_nor_resets`(Review Focus 4)
  - `test_success_resets_streak`
- [ ] **Step 2: 실패를 확인한다.**
- [ ] **Step 3: 구현한다.**
- [ ] **Step 4: 통과를 확인한다.**
- [ ] **Step 5: 커밋한다.** `git commit -m "Stream counselor replies and account for turn failures"`

---

### Task 7: 턴 그래프와 `run_turn`

**Files:**
- Create: `src/openit/domain/turn_graph.py`
- Test: `tests/domain/test_turn_graph.py`

**Interfaces:**
- Consumes: Task 3~6의 노드 전부, `Ports`
- Produces:
  - `TurnState(TypedDict, total=False)`: 그래프 상태 채널. `model_errors`는 `Annotated[list[ModelErrorRecord], operator.add]`다.
  - `build_turn_graph() -> CompiledStateGraph`: 경로는 설계 5장이다. 라우터는 `Literal` 반환형으로 시작 분기(첫 턴/보통 턴), A 실패, 고정 마침, B 실패를 가른다.
  - `async run_turn(state: SessionState, utterance: str | None, ports: Ports, emit: Callable[[Mapping[str, object]], None] | None = None) -> TurnResult`
    - `last_reply is None`이면 첫 턴이다. 이때 `utterance`는 `None`이어야 하고, 아니면 `ValueError`다(Review Focus 5).
    - 보통 턴에서 `utterance`가 `None`이면 `ValueError`다.
    - `astream(..., context=ports, stream_mode=["custom", "values"])`를 쓰고, custom 이벤트는 `emit`으로 넘긴다.
    - 실패면 Task 6 `account_failure`를 적용한 시작 상태만 돌려준다(Q72). 성공이면 `reset_failures`를 적용한 새 상태와 `TurnRecord`를 돌려준다.

- [ ] **Step 1: 시험을 먼저 쓴다.** 가짜 포트로 쓴다.
  - `test_first_turn_start_path`
  - `test_first_turn_with_utterance_rejected`
  - `test_normal_turn_success_updates_state_and_record`
  - `test_format_violation_then_success_records_one_error`
  - `test_two_format_violations_counted_and_state_discarded`
  - `test_server_error_counted`
  - `test_no_response_not_counted`
  - `test_truncated_counted`
  - `test_unbuildable_counted_no_retry`
  - `test_limit_skip_with_next_item`
  - `test_limit_skip_then_end_uses_closing`(Review Focus 2)
  - `test_end_sets_ended`
  - `test_three_counted_failures_abort`
  - `test_tokens_and_model_errors_are_emitted`
  - `test_router_returns_only_known_names`
- [ ] **Step 2: 실패를 확인한다.**
- [ ] **Step 3: 구현한다.**
- [ ] **Step 4: 통과를 확인한다.** `uv run pytest -q && uv run mypy && uv run lint-imports`
- [ ] **Step 5: 커밋한다.** `git commit -m "Assemble the turn graph and run_turn"`

---

### Task 8: 문진 전체 시나리오 시험

**Files:**
- Create: `tests/domain/test_interview_scenarios.py`, `tests/domain/turn/scripts.py`(대본 도우미)

**Interfaces:**
- Consumes: Task 7 `run_turn`, 실제 국가건강검진 문진표, `DataPhraseBook`, Task 3 가짜 포트

- [ ] **Step 1: 시나리오를 쓴다.** 가짜 A는 문항별 대본(행동, 값)을 내고, 가짜 B는 고정 문장을 낸다. 각 시나리오는 첫 턴부터 END까지 돌리고 마지막 `SessionState`의 `saved`, `blank_reasons`, `closed`, `status`를 단언한다.
  - `test_all_yes_smoker_drinker`
  - `test_non_smoker_skips_sub_items`
  - `test_non_drinker_skips_7_1_and_7_2`
  - `test_zero_exercise_days_skip_8_2_and_9_2`
  - `test_one_answer_fills_several_items`(Q82: 8-1에서 8-1·9-1·10이 모두 0으로 저장되면 9-1·10을 묻지 않음)
  - `test_correct_q4_reopens_4_1_then_returns`
  - `test_confirm_previous_item_then_returns`
  - `test_reask_limit_skips_and_records_reason`
  - `test_hold_and_skip_reasons_copied_from_a`
- [ ] **Step 2: 돌려서 확인한다.** 실패하면 원인을 Task 3~7의 해당 노드에서 찾아 그 노드의 단위 시험을 먼저 더한다.
- [ ] **Step 3: 통과를 확인한다.** `uv run pytest -q`
- [ ] **Step 4: 커밋한다.** `git commit -m "Walk the whole questionnaire through run_turn with scripted models"`

---

### Task 9: 학습 데이터 모양 시험

**Files:**
- Create: `tests/questionnaires/test_model_input_shape.py`

**Interfaces:**
- Consumes: Task 3 `build_a_input`, Task 4·5 함수, 실제 문진표, `tests.support.dataset`

- [ ] **Step 1: 시험을 쓴다**(설계 10.3). split마다 `@pytest.mark.dataset test_b_input_shape_matches_training[split]`, `test_a_input_shape_matches_training[split]`을 둔다.
  - 스냅숏은 A 입력에서 만든다.
    - `current_item`은 `question_id`, `saved`는 ANSWERED 값이다.
    - `pending`은 MISSING·UNCLEAR 칸이고, 그 문항과 status를 담는다.
    - `closed`는 `question_id` 앞의 모든 문항, `reask_count`는 0이다.
  - B 시험은 키 집합, 키별 내용 종류(문자열·객체, 빈 문자열인지), `action`·`reason`·`next.type`을 비교한다.
  - 다른 행은 모두 설계 10.3의 범주 (a)나 (b)여야 한다. 범주별 행 수를 실패 메시지와 시험 출력에 보인다.
  - B에만 있는 행(START, LIMIT)은 그 꼴의 키 집합을 따로 확인한다.
  - A 시험은 키 집합과 `state` 값 꼴(`status` 문자열, `value`)을 비교한다.
  - 문자열 내용은 비교하지 않는다(Q80).
- [ ] **Step 2: 돌려서 확인한다.** split마다 노드 ID로 하나씩, `OPENIT_DATASET_DIR=NoneCommit/openit-dataset1118`로 돌린다. 범주 밖에서 다른 행이 나오면 해당 노드의 규칙을 설계와 대조한다. 엔진이 틀렸으면 단위 시험을 먼저 더하고 고친다. 범주가 모자라면 고치지 말고 보고한다.
- [ ] **Step 3: 전체 설계의 합격 기준 문장을 고친다.** `docs/superpowers/specs/2026-11-28-architecture-design.md` §8의 "모든 짝이 같아야"를 설계 10.3의 기준(범주 (a)·(b)만 허용)으로 바꾼다.
- [ ] **Step 4: 커밋한다.** `git commit -m "Check model input shapes against all training pairs"`
