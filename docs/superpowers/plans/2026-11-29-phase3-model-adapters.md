# 3단계 모델 연동 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 2단계 포트 `Interpreter`·`Counselor`를 vLLM OpenAI 호환 서버에 잇는다. 모델은 학습 조건(실행 환경과 입력 모양)대로 부른다. 가짜 OpenAI 서버로 모델 없이 시험하고, 2단계에서 넘긴 수정을 먼저 한다.

**Architecture:** 어댑터는 `openit/adapters/llm/`에 둔다.
- `prompts.py`: system 문장 읽기
- `a_schema.py`: A 출력 스키마
- `serialization.py`: 입력 직렬화
- `interpreter.py`·`counselor.py`: vLLM 어댑터
- `timed_counselor.py`: 30초 래퍼

system 문장은 `src/` 밖 `model-prompts/`에 둔다. 가짜 서버는 `tests/support/fake_openai.py`(Starlette + uvicorn)에 둔다.

**Tech Stack:** Python 3.12, openai(AsyncOpenAI) 3.x, Starlette·uvicorn(개발), jsonschema(개발), pytest-asyncio

**Spec:** `docs/superpowers/specs/2026-11-29-phase3-model-adapters-design.md`(11장이 앞 장보다 우선). 근거 실측은 `docs/research/vllm-and-token-budgets.md`, 요구사항 정본은 `NoneCommit/requirements.md`(§5, §6, Q20, Q26, Q30, Q54, Q64, Q73, Q80)다.

## Global Constraints

- **요청 형식:** A·B 요청에는 `extra_body={"chat_template_kwargs": {"enable_thinking": False}}`를 넣는다. temperature, top_p, top_k는 넣지 않는다(Q30). `max_tokens`는 A 800, B 152다.
- **A 구조화 출력:** `response_format={"type": "json_schema", "json_schema": {"name": "a_output", "schema": ...}}`로 건다. `guided_json`은 쓰지 않는다.
- **직렬화:** user 내용은 `json.dumps(..., sort_keys=True, ensure_ascii=False)`다. system 문장은 학습 데이터 그대로다.
- **SDK 다시 부르기 금지:** 어댑터는 받은 클라이언트에 `with_options(max_retries=0)`를 건다. SDK 읽기 시간 초과는 60초다.
- **실패 종류**(설계 11.2):

  | 대상 | 상황 | 실패 종류 |
  |---|---|---|
  | A | 읽기 실패 | FORMAT_VIOLATION |
  | A | `APIStatusError` | SERVER_ERROR |
  | A | `APIConnectionError` | NO_RESPONSE |
  | B | 첫 토큰 전 연결 오류 | NO_RESPONSE |
  | B | 첫 토큰 뒤 끊김·오류, 상태 오류 | SERVER_ERROR |
  | B | `finish_reason == "length"` | TRUNCATED |

  `finish_reason == "length"`여도 A가 읽히면 성공이다.
- **스키마:** A 스키마에는 문진표 허용 목록(문항 ID+END, 칸 키, 칸별 값 종류·선택지)과 `action` 열거만 넣는다. `status`, `precision`, `reason`, `note`는 문자열이다. 속성은 사전순이다(§5, 설계 11.5).
- **코드 위치:** `src/`에 한국어 문구를 두지 않는다. `openai`, `starlette`, `uvicorn`, `httpx`, `httpx2`(openai 3.x가 가져오는 이름)를 domain 금지 계약에 더한다.
- **커밋:** 커밋을 고쳐 쓰지 않는다. 커밋마다 `uv run pytest -q`가 통과해야 한다. 메시지 끝에 `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`을 붙인다. 브랜치는 `phase3-model-adapters`다.
- **학습 데이터:** `OPENIT_DATASET_DIR`로 받는다. 데이터 시험은 `@pytest.mark.dataset`을 붙이고 split마다 노드 ID로 하나씩 돌린다. 실제 모델 시험은 `@pytest.mark.e2e`를 붙이고 `OPENIT_VLLM_A_URL`·`OPENIT_VLLM_B_URL`이 없으면 건너뛴다.

## Review Focus

1. **B가 첫 토큰 뒤 연결이 끊김:** SERVER_ERROR(셈)여야 한다. NO_RESPONSE가 아니다. → Task 6 시험
2. **A 출력이 길이 상한에서 끝났지만 JSON은 온전함:** 성공이다. 형식 위반이 아니다(§5 "읽기 실패만"). → Task 5 시험
3. **역할만 담긴 빈 첫 조각:** 30초 래퍼의 첫 토큰으로 세지 않는다. → Task 6 시험
4. **호출 측이 다시 부르기를 켠 클라이언트를 넘김:** 어댑터가 `max_retries=0`으로 덮는다. 가짜 서버가 요청 한 번만 받았는지로 확인한다. → Task 5·6 시험
5. **요청 본문:** 생성 설정 키가 없고, `chat_template_kwargs`와 `max_tokens`가 정확해야 한다. → Task 5·6 시험

---

### Task 1: 2단계에서 넘긴 수정

**Files:**
- Modify: `src/openit/domain/turn/apply_values.py`, `tests/domain/turn/test_apply_values.py`
- Modify: `tests/questionnaires/test_model_input_shape.py`
- Modify: `docs/superpowers/specs/2026-11-29-phase2-engine-design.md`(§6.7과 §10.1의 시간 재기 문장), `src/openit/domain/ports.py`(Counselor 설명). 설계 11.4와 맞춘다.

- [ ] **Step 1: 시험을 먼저 쓴다.**
  - `test_unknown_unsaved_non_target_key_is_ignored`: save=false이고 대상이 아닌 알 수 없는 키가 있어도 턴은 정상이고 저장되지 않는다(Q64).
  - `test_unknown_saved_key_is_unbuildable`와 `test_unknown_target_is_unbuildable`: 기존 시험을 유지한다.
  - 모양 시험 분류기: `test_category_b_end_form_requires_exact_next_on_other_side`. END가 아닌 쪽 `next`에 낯선 키가 있으면 범주 (b)가 아니다.
- [ ] **Step 2: 실패를 확인한다.**
- [ ] **Step 3: 구현한다.** `apply_values`는 `values_to_save(output)`의 키와 `output.targets`만 `item_of`로 찾는다.
- [ ] **Step 4: 통과를 확인한다.** `uv run pytest -q && uv run mypy && uv run lint-imports`, 그리고 모양 시험을 노드 ID로 하나씩 돌린다.
- [ ] **Step 5: 커밋한다.** `git commit -m "Look up only saved keys and targets; tighten the END-form category; fix stale timing text"`

---

### Task 2: system 문장 데이터와 읽기

**Files:**
- Create: `model-prompts/national-health-screening-1118/interpreter.txt`, `counselor.txt`(학습 데이터 system 문장 그대로, 끝 줄바꿈 없음)
- Create: `src/openit/adapters/llm/__init__.py`, `src/openit/adapters/llm/prompts.py`
- Test: `tests/adapters/llm/__init__.py`, `tests/adapters/llm/test_prompts.py`

**Interfaces:**
- Produces:
  - `SystemPrompts`: frozen dataclass(`interpreter: str`, `counselor: str`)
  - `load_system_prompts(directory: Path) -> SystemPrompts`: `interpreter.txt`와 `counselor.txt`를 UTF-8로 읽고, 끝의 줄바꿈 하나만 뗀다. 파일이 없거나 비었으면 `ValueError`다.

- [ ] **Step 1: 시험을 먼저 쓴다.**
  - `test_loads_both_prompts`
  - `test_strips_one_trailing_newline_only`
  - `test_missing_or_empty_file_rejected`
  - `@pytest.mark.dataset test_prompts_equal_training_system_messages`: A와 B 각각 train의 첫 행 system 문장과 같고, 세 split의 모든 행 system 문장도 하나로 같다.
- [ ] **Step 2: 실패를 확인한다.**
- [ ] **Step 3: 파일과 함수를 만든다.** 파일 내용은 학습 데이터에서 그대로 꺼낸다. 이 작업에서만 쓰는 일회용 스크립트로 꺼내고, 저장소에는 넣지 않는다.
- [ ] **Step 4: 통과를 확인한다.**
- [ ] **Step 5: 커밋한다.** `git commit -m "Add the model system prompts as data and a loader"`

---

### Task 3: A 출력 스키마

**Files:**
- Create: `src/openit/adapters/llm/a_schema.py`
- Modify: `pyproject.toml`(`uv add --dev jsonschema`)
- Test: `tests/adapters/llm/test_a_schema.py`

**Interfaces:**
- Consumes: `openit.domain.types.Questionnaire`, `Action`, `ValueKind`, `END_ITEM`
- Produces: `build_a_schema(questionnaire: Questionnaire) -> dict[str, Any]`(설계 6.4, 11.5)
  - 최상위 속성은 사전순으로 `action`(Action 열거), `next_item`(문항 ID + END 열거), `note`(문자열), `reason`(문자열), `targets`(칸 키 열거의 배열), `values`(배열)다.
  - 필수는 `action`, `next_item`, `values`이고, `additionalProperties: false`다.
  - `values`의 항목은 칸마다 하나씩 `anyOf`로 묶는다. 각 항목의 속성은 사전순으로 다음과 같고, 다섯 개 모두 필수다.
    - `key`: 그 칸 하나(`const`)
    - `precision`: 문자열
    - `save`: 불리언
    - `status`: 문자열
    - `value`: 값 종류에 따라 boolean, integer, number, 선택지 코드 열거 가운데 하나, 또는 `null`

- [ ] **Step 1: 시험을 먼저 쓴다.**
  - `test_top_level_properties_sorted_and_required`
  - `test_next_item_enum_is_items_plus_end`
  - `test_value_item_per_field_with_kind`: 선택지 칸은 코드 열거와 null이다.
  - `test_status_and_precision_are_plain_strings`
  - `test_no_cross_field_rules`: if/then이나 dependentRequired가 없다.
  - `@pytest.mark.dataset test_all_training_a_outputs_validate[split]`: A 학습 출력 전부가 국가건강검진 문진표 스키마를 `jsonschema`로 통과한다.
- [ ] **Step 2: 실패를 확인한다.**
- [ ] **Step 3: 구현한다.**
- [ ] **Step 4: 통과를 확인한다.** 데이터 시험도 split마다 노드 ID로 하나씩 돌린다.
- [ ] **Step 5: 커밋한다.** `git commit -m "Build the interpreter output schema from the questionnaire"`

---

### Task 4: 가짜 OpenAI 서버

**Files:**
- Create: `tests/support/fake_openai.py`
- Modify: `pyproject.toml`(`uv add openai`, `uv add --dev starlette uvicorn`). domain 금지 계약에 `openai`, `starlette`, `uvicorn`, `httpx`를 더한다. httpx는 SDK가 가져오는 이름이 다르면 그 이름으로 넣는다.
- Test: `tests/support/test_fake_openai.py`

**Interfaces:**
- Produces:
  - `FakeReply`: dataclass
    - `chunks: list[str]`(non-stream이면 이어 붙여 하나로 보낸다)
    - `finish_reason: str = "stop"`
    - `status: int = 200`
    - `fail_after_chunks: int | None = None`(그만큼 보낸 뒤 연결을 끊는다)
    - `first_delay: float = 0.0`, `chunk_delay: float = 0.0`
    - `prompt_tokens: int = 10`
  - `FakeOpenAIServer`: async 컨텍스트 매니저
    - 빈 포트에 uvicorn을 띄운다.
    - `base_url`(…/v1)
    - `queue(*replies: FakeReply)`
    - `requests: list[dict]`(받은 본문)
    - `/v1/chat/completions`(stream 여부에 따라 SSE 또는 JSON)와 `/health`를 받는다.
  - 조각은 OpenAI 형식이다. 첫 조각은 역할만 담고 내용은 비운다. 마지막 조각에 `finish_reason`이 있다.

- [ ] **Step 1: 시험을 먼저 쓴다.**
  - `test_non_stream_reply`
  - `test_stream_chunks_arrive_with_delay`: 시각을 기록해 조각이 따로 도착하는지 본다.
  - `test_status_error`
  - `test_disconnect_mid_stream`
  - `test_records_request_bodies`
  - `test_health`
  - 진짜 `AsyncOpenAI`로 시험한다.
- [ ] **Step 2: 실패를 확인한다.**
- [ ] **Step 3: 구현한다.**
- [ ] **Step 4: 통과를 확인한다.** `uv run pytest -q && uv run lint-imports`
- [ ] **Step 5: 커밋한다.** `git commit -m "Add a scriptable fake OpenAI-compatible server for tests"`

---

### Task 5: 직렬화와 A 어댑터

**Files:**
- Create: `src/openit/adapters/llm/serialization.py`, `src/openit/adapters/llm/interpreter.py`
- Test: `tests/adapters/llm/test_interpreter.py`

**Interfaces:**
- Produces:
  - `dump_model_input(data: BaseModel | Mapping[str, object]) -> str`: BaseModel이면 `model_dump(mode="json")`한 뒤 `json.dumps(sort_keys=True, ensure_ascii=False)`로 쓴다.
  - `VllmInterpreter(client: AsyncOpenAI, model: str, schema: Mapping[str, Any], system_prompt: str, max_tokens: int = 800, prompt_token_warning: int = 4320)`
    - `Interpreter` 포트를 구현한다. 실패 종류는 Global Constraints 표를 따른다.
    - `prompt_tokens`가 `prompt_token_warning`(= 5120 − 800)을 넘으면 `logging.getLogger(__name__).warning`으로 경고한다.

- [ ] **Step 1: 시험을 먼저 쓴다.** 가짜 서버를 쓴다.
  - `test_success_returns_output_and_raw`
  - `test_request_body`: system 문장, 직렬화한 user, `chat_template_kwargs`, `max_tokens` 800, `response_format`, 생성 설정 키 없음(Review Focus 5)
  - `test_broken_json_is_format_violation_with_raw`
  - `test_length_with_valid_json_is_success`(Review Focus 2)
  - `test_length_with_cut_json_is_format_violation`
  - `test_status_error_is_server_error`
  - `test_connection_refused_is_no_response`
  - `test_client_retries_are_disabled`(Review Focus 4)
  - `test_large_prompt_tokens_logs_warning`
- [ ] **Step 2: 실패를 확인한다.**
- [ ] **Step 3: 구현한다.**
- [ ] **Step 4: 통과를 확인한다.**
- [ ] **Step 5: 커밋한다.** `git commit -m "Call the interpreter model through vLLM with structured output"`

---

### Task 6: B 어댑터와 30초 래퍼

**Files:**
- Create: `src/openit/adapters/llm/counselor.py`, `src/openit/adapters/llm/timed_counselor.py`
- Test: `tests/adapters/llm/test_counselor.py`, `tests/adapters/llm/test_timed_counselor.py`

**Interfaces:**
- Produces:
  - `VllmCounselor(client: AsyncOpenAI, model: str, system_prompt: str, max_tokens: int = 152, prompt_token_warning: int = 3944)`
    - `Counselor` 포트를 구현한다. 내용이 빈 조각은 내보내지 않는다.
    - 첫 내용 조각을 받았는지에 따라 연결 오류를 NO_RESPONSE 또는 SERVER_ERROR로 가른다(설계 11.2).
  - `TimedCounselor(inner: Counselor, after_first_token_seconds: float = 30.0)`
    - 첫 내용 조각을 받은 뒤 이 시간 안에 끝나지 않으면 안쪽 스트림을 닫는다(`aclose`). 그리고 `CounselorError(TIMEOUT_AFTER_FIRST_TOKEN)`을 낸다.

- [ ] **Step 1: 시험을 먼저 쓴다.**
  - B:
    - `test_streams_content_chunks_in_order`
    - `test_request_body`: `max_tokens` 152, 생성 설정 없음, `chat_template_kwargs`
    - `test_length_is_truncated`
    - `test_status_error_is_server_error`
    - `test_refused_before_first_token_is_no_response`
    - `test_disconnect_after_first_token_is_server_error`(Review Focus 1)
    - `test_client_retries_are_disabled`
  - 래퍼(시간을 짧게 줄여서):
    - `test_timeout_after_first_token`
    - `test_slow_first_token_is_not_timed`
    - `test_empty_role_chunk_is_not_first_token`(Review Focus 3)
    - `test_inner_stream_closed_on_timeout`
- [ ] **Step 2: 실패를 확인한다.**
- [ ] **Step 3: 구현한다.**
- [ ] **Step 4: 통과를 확인한다.**
- [ ] **Step 5: 커밋한다.** `git commit -m "Stream the counselor model and time out after the first token"`

---

### Task 7: 엔진 위 통합 시험과 실제 모델 시험

**Files:**
- Create: `tests/adapters/llm/test_engine_over_fake_vllm.py`, `tests/e2e/__init__.py`, `tests/e2e/test_real_vllm.py`
- Modify: `CLAUDE.md`. Commands 절에 e2e 실행법 한 줄을 더한다. 예: `OPENIT_VLLM_A_URL=… OPENIT_VLLM_B_URL=… uv run pytest -m e2e`

**Interfaces:**
- Consumes: 2단계 `run_turn`, 1단계 문진표 불러오기와 `DataPhraseBook`, Task 2~6 전부
- Produces: 시험만 만든다.

- [ ] **Step 1: 통합 시험을 쓴다.**
  - `test_first_and_second_turn_over_fake_vllm`: 실제 국가건강검진 문진표를 쓴다. 가짜 B의 인사와 가짜 A의 NEXT, 가짜 B의 질문을 거친다. 상태와 기록이 맞고, 가짜 서버가 받은 A·B 요청의 모양이 맞는지 본다.
  - `test_counselor_timeout_flows_to_counted_failure`: `TimedCounselor`를 짧은 시간으로 건다.
- [ ] **Step 2: 실제 모델 시험을 쓴다.** `@pytest.mark.e2e test_real_models_first_and_second_turn`. 환경 변수가 없으면 건너뛴다. 실제 A·B로 첫 턴과 보통 턴 하나를 돌린다. 응답 내용은 단언하지 않고, A 출력이 스키마로 읽히는지와 B 문장이 비어 있지 않은지만 본다.
- [ ] **Step 3: 통과를 확인한다.** `uv run pytest -q`를 돌리면 e2e는 건너뛰어야 한다. 이어서 `uv run mypy && uv run ruff check . && uv run lint-imports`.
- [ ] **Step 4: 커밋한다.** `git commit -m "Run the engine over the fake vLLM server; add real-model e2e tests"`
