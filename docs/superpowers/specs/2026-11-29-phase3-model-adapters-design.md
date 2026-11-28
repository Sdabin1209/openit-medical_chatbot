# 3단계 모델 연동 설계

- 날짜: 2026-11-29
- 정본: `NoneCommit/requirements.md`(이하 §, Q)
- 근거 자료:
  - `docs/research/vllm-and-token-budgets.md`(이하 "vLLM 노트", vLLM 0.34.0과 openai 3.60.0으로 실측)
  - 2단계 설계 `2026-11-29-phase2-engine-design.md`(이하 "엔진 설계")
  - 바른 전제 `2026-11-29-model-input-correction-design.md` §2·§9
- 표기: [R] 요구사항, [U] 사용자 결정, [D] 설계 판단(근거를 함께 적음)

## 1. 목적

2단계가 정한 포트 `Interpreter`와 `Counselor`를 vLLM의 OpenAI 호환 서버에 잇는 어댑터를 만든다. 모델은 학습 때와 같은 조건으로 부른다 [R Q30, Q80: 실행 환경과 입력 모양]. 모델 없이 끝까지 도는 시험에 쓸 가짜 OpenAI 서버도 만든다. 2단계에서 넘긴 수정 두 가지를 먼저 한다.

## 2. 목표, 비목표, 반목표

**목표**
- A 어댑터: 구조화 출력, 형식 위반 판정, 실패 종류 나누기
- B 어댑터: 스트리밍, 잘림 판정, 실패 종류 나누기
- A 출력 스키마를 문진표에서 만들기 [R §5]
- B 첫 토큰 뒤 30초 래퍼 [R Q73, 엔진 설계 10.1]
- 가짜 OpenAI 서버와 그것으로 하는 어댑터 시험
- 실제 모델 시험(표지 `e2e`). 서버 주소가 주어질 때만 돈다.

**비목표**
- 20초 첫 토큰 예산(그래프 취소)과 시험 설정 값 읽기는 4단계 application의 몫이다.
- vLLM 기동 플래그와 compose는 7단계 몫이다. 이 문서 8장에 정해 두기만 한다.

**반목표**
- 어댑터가 모델 출력을 고치거나 논리를 검사함 [R §0.2, §5]. 어댑터는 Pydantic으로 읽기만 한다.
- 생성 설정(temperature 등)을 코드에 적음 [R Q30]. 모델 폴더 값을 쓴다.
- SDK가 몰래 다시 부름. 다시 부르기는 서비스 규칙(한 번)에만 맡긴다 [R §5].

## 3. 접근 방식

실질적으로 하나뿐이다.
- 클라이언트는 OpenAI 공식 Python SDK(`AsyncOpenAI`)다 [전체 설계 8장].
- 구조화 출력은 `response_format` json_schema로 건다. 0.34.0의 현행 방식이다(vLLM 노트). 옛 `guided_json`은 조용히 무시되므로 쓰지 않는다.
- 가짜 서버는 Starlette + uvicorn이다 [D]. 버린 방식은 둘이다. respx는 openai 3.x를 가로채지 못하고, openai-responses는 openai<3을 요구한다(vLLM 노트 실측). `httpx2.ASGITransport`는 스트림을 한 번에 넘겨, 첫 토큰 시간을 시험할 수 없다.

## 4. 2단계에서 넘긴 수정(작업 1)

1. `apply_values`는 **저장할 값의 키와 대상 칸만** 문진표에서 찾는다 [R Q64 "만들 수 없어 진행이 불가능한 경우만"]. 저장하지 않고 대상도 아닌 알 수 없는 키는 그 턴에 아무 영향이 없으므로 무시한다.
2. 모양 시험 범주 (b)의 END 꼴 허용을 정확히 한다. END가 아닌 쪽의 `next`는 정확히 `question_id`, `text`, `type`이어야 한다.
3. 엔진 설계 §6.7의 낡은 문장 "시간 재기는 포트 구현(3단계)의 몫이다"를 10.1에 맞춘다.

## 5. 모델 호출 조건 [R Q30, Q80]

| 항목 | A | B |
|---|---|---|
| 호출 | non-stream chat completions | stream chat completions |
| system 문장 | 학습 데이터 A system 문장 그대로 | 학습 데이터 B system 문장 그대로 |
| user 내용 | `json.dumps(AInput, sort_keys=True, ensure_ascii=False)` | `json.dumps(B 입력, sort_keys=True, ensure_ascii=False)` |
| `chat_template_kwargs` | `{"enable_thinking": false}` | 같음 |
| 생성 설정 | 요청에 넣지 않음(모델 폴더 값 0.6, 0.95, 20이 쓰임) | 같음 |
| `max_tokens` | 800 [R] | 150 = ceil(1.5 × 학습 최대 100) [R, vLLM 노트 실측] (→ §11.8: 152 = ceil(1.5 × (100 + EOS 1))) |
| 구조화 출력 | 7장 스키마 | 없음 |

- **system 문장 [D]:** 학습 데이터의 모든 행에서 같은 문장이고, 모델을 부르는 실행 환경의 일부다. 내용을 바꾸지 않는다. A 문장에는 next_item 규칙이 들어 있지만, 학습 조건이므로 그대로 둔다(엔진은 next_item을 무시한다, Q75).
  - 저장소 `src/openit/adapters/llm/prompts/interpreter.txt`·`counselor.txt`에 둔다. (→ §11.3: `src/` 밖 `model-prompts/national-health-screening-1118/interpreter.txt`·`counselor.txt`, 위치는 설정 값)
  - 데이터 시험이 학습 데이터 system 문장과 같은지 확인한다.
  - 이 문장은 모델 쌍에 딸린 것이다. 다른 모델 쌍으로 바꿀 때 함께 바꾼다(§1, Q12).
- **직렬화 [D, 엔진 설계 10.9]:** 키 순서는 입력의 모양이다. 바이트 일치를 요구하는 것은 아니다.

## 6. 어댑터

`src/openit/adapters/llm/`에 둔다. domain은 이 패키지를 모른다.

**6.1 `VllmInterpreter`(Interpreter 포트)**
- 생성자: `client: AsyncOpenAI`, `model: str`, `schema: dict`, `system_prompt: str`, `max_tokens: int = 800`
- `interpret(a_input) -> (AOutput, raw)`

| 결과 | 판정 |
|---|---|
| `finish_reason == "length"`, 또는 JSON·Pydantic 읽기 실패 | `InterpreterError(FORMAT_VIOLATION, raw)` [R §5 "읽기 실패(사실상 길이 상한으로 끊김)"] (→ §11.8: 읽기 실패만 형식 위반이다. `length`여도 읽히면 성공) |
| `APIStatusError` | `InterpreterError(SERVER_ERROR, raw=None)` (→ §11.9: 연결 오류가 아닌 모든 `openai.APIError`와 `choices`가 빈 응답도 SERVER_ERROR) |
| `APIConnectionError`(`APITimeoutError` 포함) | `InterpreterError(NO_RESPONSE)` |
| 그 밖 | 성공, `(AOutput, raw)` |

- 읽기는 `AOutput.model_validate_json(raw)` 하나다. 고쳐 쓰지 않는다.
- `usage.prompt_tokens`가 1,248을 넘으면(→ §11.1: 4,320 = 5120 − 800) 표준 `logging`으로 경고한다. 그 이상이면 vLLM이 출력 상한을 조용히 줄이기 때문이다(vLLM 노트). 구조화 로그 설정은 4단계 몫이다.

**6.2 `VllmCounselor`(Counselor 포트)**
- 생성자: `client`, `model`, `system_prompt`, `max_tokens: int = 150` (→ §11.8: 152)
- `stream(b_input)`은 조각마다 `delta.content`를 내보낸다.
  - 마지막 `finish_reason == "length"`면 `CounselorError(TRUNCATED)`다. (→ §11.9: `stop`과 `length`가 아닌 값은 내용을 다 낸 뒤 SERVER_ERROR)
  - 시작 전 `APIStatusError`는 SERVER_ERROR다.
  - `APIConnectionError`는 NO_RESPONSE다. (→ §11.2: 첫 토큰 전이면 NO_RESPONSE, 첫 토큰 뒤면 SERVER_ERROR)
  - 스트림 도중 `APIError`는 SERVER_ERROR다.
- `prompt_tokens` 경고 기준은 874다. (→ §11.1: 3,944 = 4096 − 152)

**6.3 `TimedCounselor`(래퍼, Counselor 포트) [R Q73, 엔진 설계 10.1]**
- 생성자: `inner: Counselor`, `after_first_token_seconds: float = 30.0`
- 첫 토큰을 받은 뒤 이 시간 안에 스트림이 끝나지 않으면 `CounselorError(TIMEOUT_AFTER_FIRST_TOKEN)`을 낸다. 그때 안쪽 스트림을 닫는다.
- 첫 토큰 전의 시간은 재지 않는다. 20초 예산은 application의 몫이다.

**6.4 `build_a_schema(questionnaire) -> dict` [R §5]**
- 허용 목록만 담는다.
  - `action`: 7개 행동
  - `next_item`: 문항 ID와 END
  - `targets`: 칸 키 배열
  - `values`: 칸마다 `{key: 그 칸, value: 그 칸의 값 종류(boolean, integer, number, 선택지 코드 enum) 또는 null, precision, status, save}`를 `anyOf`로 묶은 배열
  - `status`: A 지시문의 7개 (→ §11.5: 문자열, 열거하지 않음)
  - `precision`: 학습 데이터의 exact, approximate, unspecified [D, 모델 어휘] (→ §11.5: 문자열, 열거하지 않음)
- `note`와 `reason`은 문자열이다. 허용 목록이 정해져 있지 않다.
- 필수는 `action`, `next_item`, `values`다. `additionalProperties: false`다.
- 속성 순서는 사전순이다. 학습 출력 키 순서가 사전순이기 때문이다(vLLM 노트, 모양).
- 칸끼리의 규칙은 넣지 않는다 [R §5]. 예: 저장 표시와 값, 대상 칸이 값 목록에 있는지, 숫자 범위.
- 2단계 최종 검토 m2에 따른 검토 포인트다. 스키마가 칸별 값 종류와 선택지를 강제하므로, 엔진의 `PhraseBook`이 종류가 틀린 값을 받는 일은 없어야 한다.

## 7. 가짜 OpenAI 서버(`tests/support/fake_openai.py`)

- Starlette 앱을 uvicorn으로 빈 포트에 띄운다. `/v1/chat/completions`와 `/health`를 받는다.
- 대본으로 응답을 정한다.
  - 내용, `finish_reason`(stop, length), HTTP 상태(500 등)
  - 스트림 도중 오류
  - 조각 사이 지연(첫 토큰 지연, 이후 지연)
- 받은 요청 본문을 남긴다. 시험이 다음을 확인할 수 있게 하려는 것이다.
  - `chat_template_kwargs`가 있는지
  - 생성 설정이 없는지
  - `max_tokens`와 `response_format`
  - system 문장과 직렬화된 user 내용
- 4단계 이후의 모델 없는 E2E에서도 이 서버를 쓴다.

## 8. 배포 값(7단계가 쓴다)

- 플래그
  - A: `--max-model-len 5120 --served-model-name openit-a --gpu-memory-utilization 0.45`
  - B: `--max-model-len 4096 --served-model-name openit-b --gpu-memory-utilization 0.45`
  - `--max-model-len`은 Q26 최악값(환자 말 1,000자)에 맞춘 §11.1의 값이다.
- 양자화 플래그는 주지 않는다. `--generation-config`는 기본값으로 둔다.
- 안전망으로 `--default-chat-template-kwargs '{"enable_thinking": false}'`와 `--structured-outputs-config.backend xgrammar`를 준다.
- 가중치: `--revision <커밋 sha>`, `HF_TOKEN`은 비밀값이다. `HF_HOME`과 `VLLM_CACHE_ROOT`는 영구 볼륨에 둔다. 다시 띄울 때는 `HF_HUB_OFFLINE=1`과 같은 sha를 쓴다. 로컬 경로도 받는다 [R Q17].
- 헬스: `GET /health == 200`. A가 건강해진 뒤 B를 띄운다.
- GPU 메모리 0.45씩의 분배는 24 GB 카드에서 실측하지 않았다(vLLM 노트, 미검증). 실제 모델 시험 때 기동 로그의 KV 캐시 크기로 확인한다.

## 9. 시험

| 시험 | 내용 | 표지 |
|---|---|---|
| 스키마 | 국가건강검진 문진표로 만든 스키마의 허용 목록, 키 순서, 필수, 칸별 anyOf | 기본 |
| 스키마 대 학습 데이터 | A 학습 출력 전부가 스키마를 통과하는지(`jsonschema`로 검사) | `dataset` |
| system 문장 | 저장소의 두 문장이 학습 데이터의 system 문장과 같은지 | `dataset` |
| A 어댑터 | 가짜 서버로 확인한다. 성공, length, 깨진 JSON, 500, 연결 안 됨. 요청 본문(enable_thinking, 생성 설정 없음, max_tokens 800, response_format, 직렬화)도 본다 | 기본 |
| B 어댑터 | 가짜 서버로 확인한다. 조각 순서, length → TRUNCATED, 500, 스트림 중 오류, 연결 안 됨, max_tokens 150 (→ §11.8: 152) | 기본 |
| 30초 래퍼 | 짧게 줄인 시간으로 확인한다. 첫 토큰 뒤 초과면 TIMEOUT_AFTER_FIRST_TOKEN, 첫 토큰 전 지연은 재지 않음 | 기본 |
| 엔진 + 어댑터 | 가짜 서버 위에서 `run_turn` 두 턴(첫 턴, 보통 턴)을 돈다 | 기본 |
| 실제 모델 | `OPENIT_VLLM_A_URL`과 `OPENIT_VLLM_B_URL`이 있을 때만 돈다. 실제 A·B로 첫 턴과 보통 턴 하나. 모델 이름은 `OPENIT_VLLM_A_MODEL`·`OPENIT_VLLM_B_MODEL`(기본 `openit-a`·`openit-b`, 8장) | `e2e` |

## 10. 빌더에게 남긴 것

- 가짜 서버 대본의 자료 형식
- 모듈 안 함수 이름
- `jsonschema` 개발 의존성 판 선택

## 11. 설계 검토 뒤 정한 것(2026-11-29)

이 장이 위 장들과 어긋나면 이 장을 따른다.

1. **토큰 예산은 환자 말 1,000자(Q26)의 최악값을 기준으로 잡는다 [R Q26, Q30].** 한글 1,000자는 드문 글자면 바이트 토큰으로 쪼개져 3,000토큰 안팎까지 갈 수 있다(토크나이저 실측).
   - `--max-model-len`은 A 5120, B 4096으로 한다. 출력 상한은 줄어들지 않는다(A 800, B 152). Q26 안의 말로 400 오류가 나지 않는다.
   - KV 캐시는 토큰당 144 KiB라 이 길이에서도 인스턴스당 1 GiB 안팎이다.
   - `prompt_tokens` 경고 기준은 각각 `max-model-len − max_tokens`로 둔다.
2. **B 스트림 실패 종류 [R Q20, Q54]:**
   - 첫 토큰 전의 연결 오류·시간 초과는 NO_RESPONSE(세지 않음)다. 응답이 아예 없는 경우다.
   - 첫 토큰 뒤의 연결 끊김과 스트림 오류는 SERVER_ERROR(셈)다. 글자가 이미 나갔으므로 "응답 없음"이 아니다.
   - 예외를 잡는 순서는 하위 클래스(`APIConnectionError`)를 먼저 잡고, 첫 토큰을 받았는지로 가른다.
   - SDK 읽기 시간 초과는 60초로 둔다. 30초 래퍼(TIMEOUT_AFTER_FIRST_TOKEN)와 20초 첫 토큰 예산(application)이 SDK보다 먼저 판정하게 하려는 것이다.
   - 빈 조각(역할만 담긴 첫 조각)은 첫 토큰으로 치지 않는다.
3. **system 문장 위치 [D, §1 Q12, CLAUDE.md]:**
   - `src/` 밖 데이터로 둔다: `model-prompts/national-health-screening-1118/interpreter.txt`, `counselor.txt`.
   - 위치는 설정 값으로 받는다(모델 쌍 교체 = 설정 변경, Q12).
   - 이 문장은 학습 데이터의 행이 아니라 모델을 부르는 지시문이다. 서비스가 돌려면 설치 묶음에 있어야 하므로 비공개 저장소에 커밋한다.
4. **30초 래퍼의 자리 [D]:**
   - `TimedCounselor`는 포트를 감싸는 데코레이터 어댑터이므로 `adapters/llm/`에 둔다. 조립(감싸기)은 조립 지점(interfaces)이 한다(4단계 설계 15.11).
   - 엔진 설계 10.1과 `ports.py` 설명의 "application의 래퍼"는 "조립 지점(interfaces)이 감싸 조립하는 어댑터 층 래퍼"로 고친다(4단계 설계 15.11).
5. **스키마 열거 [R §5]:**
   - `action`만 열거한다. 엔진 타입(`Action`)이 요구하는 모양이라, 열거하지 않으면 읽기 실패가 뻔한 값을 허용하게 되기 때문이다.
   - `status`, `precision`, `reason`, `note`는 문자열이다. 문진표의 허용 목록이 아니기 때문이다(§5 "문진표의 허용 목록만").
6. **A 다시 부르기와 20초 [R §6, Q20]:** 길이 상한까지 내는 A를 한 번 더 부르면 20초를 넘을 수 있다. 그때는 요구사항대로 NO_RESPONSE(세지 않음)다. 20초는 한 턴 전체에 하나이기 때문이다(§6). 바꾸지 않고 기록해 둔다.
7. **GPU 최소 사양은 24 GB로 고친다 [사실 정정].**
   - 실측한 인스턴스당 고정비(약 7.65 GiB)로는 두 서버가 16 GB 카드에 들어가지 않는다.
   - 운영 서버는 24 GB다(2026-11-28 사용자 답). 전체 설계 3장의 "최소 16GB"를 "최소 24GB"로 고친다.
8. **잔손질**
   - B `max_tokens`는 152다. vLLM은 EOS도 출력 토큰으로 세므로, 학습 출력 최대 100 + EOS 1 = 101에 1.5를 곱했다.
   - 형식 위반은 **읽기 실패만**이다 [R §5]. `finish_reason == "length"`여도 읽기에 성공하면 성공이다.
   - 6.4의 "숫자 범위" 예는 칸끼리의 규칙이 아니라, 허용 목록에 들지 않는 규칙이라서 넣지 않는 것이다.
   - `max_retries=0`은 어댑터가 받은 클라이언트에 `with_options(max_retries=0)`로 강제한다.
9. **최종 검토 뒤 판정(2026-11-29, 진행 기록의 Ruling) [R Q20, Q54]**
   - 두 어댑터는 따로 나누지 않은 모든 `openai.APIError`를 SERVER_ERROR로 바꾼다. A 응답에 `choices`가 없어도 SERVER_ERROR다. 그 밖의 예외는 프로그램 결함이므로 그대로 올라가고, 4단계 턴 실행기가 모두 받는다.
   - B의 `finish_reason`은 `stop`이면 성공, `length`면 TRUNCATED, 그 밖의 값(vLLM 0.34의 `abort`)이면 내용을 다 낸 뒤 SERVER_ERROR다. 서버가 끊은 일부 답은 상담원의 답이 아니다. A는 §5대로 읽기만 본다.
   - SDK 호출 정책(`max_retries=0`, 읽기 60초, 연결 5초)은 `adapters/llm/client_policy.py` 한 곳에 둔다.
