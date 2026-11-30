# 2단계 문진 엔진 설계

- 날짜: 2026-11-29
- 정본: `NoneCommit/requirements.md`(이하 §, Q). 전체 구조: `2026-11-28-architecture-design.md`(이하 "전체 설계"). 바른 전제: `2026-11-29-model-input-correction-design.md` §2, §9(이하 "바로잡기"). LangGraph 사실 확인: `docs/research/langgraph-capabilities.md`(이하 "LG 노트").
- 표기:
  - **[R]** 요구사항 문장에 근거한다(괄호에 § 또는 Q).
  - **[U]** 사용자 결정이다(바로잡기 §9 또는 해당 Q).
  - **[D]** 설계 판단이다. 근거를 한 줄 적는다.
  - [D] 가운데 표준과 상식으로 정할 수 없는 것은 없게 썼다. 있으면 검토에서 지적한다.

## 1. 목적

환자 말 한 턴(첫 턴은 환자 말 없음)을 받아, 세션 상태와 문진표 데이터만으로 그 턴을 끝까지 진행하는 엔진을 만든다. 엔진이 하는 일은 다음과 같다.
- A·B를 포트로 부른다.
- 모델 출력을 저장할 상태로 옮긴다.
- 되묻기 횟수를 센다.
- 다음 문항을 정한다.
- 실패를 센다.

**엔진은 해석하지 않는다 [U 바로잡기 §9.1, Q80].** 모델 출력은 옮기고, 문구는 데이터에서 찾아 넣고, 데이터의 규칙(순서, 분기)과 요구사항이 정한 서비스 규칙(되묻기 한도, 연속 실패)만 적용한다.

## 2. 목표, 비목표, 반목표

**목표**
- `run_turn` 하나로 쓰는 턴 엔진(LangGraph 그래프)
- 노드마다 도메인 모듈 하나 [R §11]
- 가짜 A·B로 하는 그래프 시험과 문진 전체 시나리오 시험
- 학습 데이터 짝으로 하는 A·B 입력 **모양** 시험 [R Q80]

**비목표(다른 단계)**
- vLLM 어댑터, 구조화 출력 스키마, 20초·30초 시간 재기: 3단계
- DB 저장, 문진 잠금, 대기열, API: 4단계
- 로그인: 5단계. 화면: 6단계

**반목표**
- 엔진이 환자 말이나 모델 출력의 뜻을 판단함 [R Q80, §0.2]
- 학습 데이터 문자열을 재현하려는 코드나 시험 [R Q80]
- 노드가 DB나 모델 서버를 직접 부름, 노드가 그래프 전체 상태를 앎 [R §11]

## 3. 접근 방식

실질적으로 하나뿐이다. §11이 "도메인 모듈 하나 = 파일 하나 = LangGraph 노드 하나, 입력·출력 스키마로만 이어짐, 저장과 커밋은 그래프 밖 한 곳"을 정한다.
- 남은 선택은 그래프를 어떻게 짜느냐인데, LG 노트의 권장 사용법을 따른다.
  - 상태는 TypedDict 하나다.
  - 노드는 `add_node(name, fn, input_schema=좁은 스키마)`로 붙인다.
  - 포트는 `context_schema`로 넣고, 노드는 `runtime: Runtime[Ports]`로 받는다.
  - B 토큰은 `get_stream_writer()`로 내보낸다.
  - 라우터는 `Literal` 반환형을 쓴다.
- 버린 방식: 순수 함수들을 application이 직접 차례로 부름. LangGraph와 §11에 어긋난다.
- **[D] 깊은 모듈 하나:** 바깥 인터페이스는 `run_turn` 하나다. 노드들은 그 안쪽의 이음매(seam)이고 각자 시험을 갖는다(codebase-design의 "deep module" 원칙).

## 4. 공용 타입

- **[D] 공용 타입 파일 이름:** 지금의 `openit/domain/questionnaire.py`를 `openit/domain/types.py`로 바꾸고 세션·턴 타입을 더한다. 근거: §11 "둘 이상이 쓰는 타입은 공용 타입 파일 하나". 이름이 내용과 맞아야 한다.
- 모두 Pydantic v2 frozen 모델이다.

| 타입 | 내용 |
|---|---|
| `Action` | NEXT, CORRECT, REASK, CONFIRM, HOLD, SKIP, REDIRECT [R 부록 A] |
| `AValue` | `key`, `value`(값 또는 None), `precision`, `status`, `save` [R 부록 A] |
| `AOutput` | `values`, `action`, `reason`(선택), `targets`(선택), `note`(선택), `next_item`(쓰지 않음) [R 부록 A, Q75] |
| `BlankReason` | UNKNOWN(모름), REFUSED(거절), REASK_LIMIT(되묻기 한도) [R §16 "빈칸 사유"]. "앞 문항 답 없음"과 "해당 없음"은 저장하지 않는다. 분기 평가로 그때그때 낸다 [R Q78] |
| `PendingReask` | 되묻는 중 상태: `item_id`, 그때 보낸 `ask`, `previous`, `current`(없을 수 있음) |
| `SessionState` | `questionnaire`(url, version), `saved: dict[칸 키 → 값]`, `blank_reasons: dict[칸 키 → BlankReason]`, `closed: frozenset[문항 ID]`, `current_item: str \| None`, `last_reply: str \| None`, `reask_item: str \| None`, `reask_count: int`, `pending: PendingReask \| None`, `failure_streak: int`, `status`(ACTIVE, ENDED, ABORTED) |
| `TurnFailure` | `kind`: FORMAT_VIOLATION, SERVER_ERROR, NO_RESPONSE, TIMEOUT_AFTER_FIRST_TOKEN, TRUNCATED, UNBUILDABLE. 그리고 `counted: bool` [R Q20, Q54, Q64] |
| `ModelErrorRecord` | 위반 종류, 원래 출력, 그때의 모델 입력 [R Q22, Q60]. 시각과 문진 ID는 application이 붙인다 |
| `TurnResult` | 성공: 새 `SessionState`와 상담원 말 전체. 실패: `TurnFailure`와 `failure_streak`만 바뀐 `SessionState`. 둘 다 `model_errors: tuple[ModelErrorRecord, ...]`를 갖는다 |

## 5. 턴 흐름

```
run_turn(state, utterance | None, ports)
  ├ 첫 턴(last_reply 없음): counselor_input(START) → counsel → 끝
  └ 보통 턴: interpreter_input → interpret ─실패→ account_failure → 끝
                                   └→ apply_values → count_reasks → next_item
                                       → counselor_input ─고정 마침→ 끝
                                         └→ counsel ─실패→ account_failure → 끝
```

- **실패한 턴은 통째로 버린다 [R Q72].** 실패 결과에서 바뀌는 것은 `failure_streak`뿐이다. 세는 실패면 +1 하고, 3이 되면 `status=ABORTED`가 된다 [R Q20].
- **성공한 턴은 `failure_streak`를 0으로 되돌린다 [R Q69].** 세지 않는 실패는 그대로 둔다 [R Q20].
- **저장과 커밋은 엔진 밖에서 한다 [R §11].** 엔진은 `TurnResult`만 돌려주고, application(4단계)이 한 트랜잭션으로 저장한다.

## 6. 도메인 모듈(노드)

모두 `openit/domain/turn/` 아래에 파일 하나씩 둔다 [R §11]. 입력·출력은 그 파일 안의 Pydantic 스키마다.

**6.1 `interpreter_input`: A 입력 만들기**
- 모양 [R 부록 A, Q80]: `question_id`, `current_question`, `user_utterance`, `state`
- `question_id`는 `current_item`이고, `current_question`은 `last_reply`, `user_utterance`는 환자 말이다.
- `state`는 다음 세 문항에 속한 칸 중 저장 값이 있는 칸이다. 꼴은 `{칸 키: {"status": "ANSWERED", "value": 값}}`이다.
  - 지금 문항
  - 직전 문항: 문진표 순서상 지금 문항 바로 앞의, 적용되는 문항 [U 바로잡기 §9.5]
  - 지금 문항의 참조 문항: 데이터의 `references`

**6.2 `interpret`: A 부르기**
- `Interpreter` 포트를 부른다.
- 형식 위반이면 한 번만 다시 부르고, 두 번째도 형식 위반이면 FORMAT_VIOLATION(셈)이다 [R §5, Q20].
- 모델 서버 실패 응답은 SERVER_ERROR(셈), 응답 없음은 NO_RESPONSE(세지 않음)다 [R Q20].
- 형식 위반은 다시 불러 성공해도 `ModelErrorRecord`로 남긴다 [R Q22]. 두 번째에도 실패하면 둘 다 남긴다.

**6.3 `apply_values`: 값 반영** [R §4, Q64]
- `save=true`인 값을 `saved`에 넣는다. 고친 값(CORRECT)도 같다.
- HOLD·SKIP의 대상 칸 가운데 저장 값이 없는 칸에는 빈칸 사유를 둔다. HOLD는 UNKNOWN, SKIP은 REFUSED다 [R §16, 부록 A의 HOLD "모름", SKIP "거절·나중에"]. 이미 저장된 칸은 값을 유지하고 빈칸 사유를 두지 않는다 [R Q64]. (2026-11-30에 바뀌었다: 같은 출력에서 저장하지 않은 대상 칸은 전 값을 지우고 빈칸 사유를 둔다 [R Q100].)
- 값이 저장된 칸의 빈칸 사유는 지운다. [D] 값이 생기면 비어 있지 않기 때문이다.
- **끝난 문항** [R Q79]:
  - NEXT, HOLD, SKIP은 `current_item`을 끝낸다.
  - CORRECT는 저장한 값 가운데 `current_item`에 속한 값이 있을 때만 `current_item`을 끝낸다. 이전 문항을 고친 경우 그 문항은 이미 끝났다.
- **되묻는 중 상태** [R §4 되묻기, 바로잡기 §3]:
  - REASK·CONFIRM이면 6.6이 그 턴에 보낸 `ask`·`previous`·`current`를 `pending`으로 둔다.
  - REDIRECT는 `pending`을 그대로 둔다.
  - 그 밖의 행동은 `pending`을 지운다.
  - 이 갱신은 6.6이 문구를 정한 뒤에 하므로, 실제로는 6.6이 함께 돌려준다.

**6.4 `count_reasks`: 되묻기 세기** [R Q21, Q62, Q65, Q67]
- REASK·CONFIRM이면 다시 묻는 문항은 대상 칸의 문항이다(첫 대상 칸 기준).
  - 그 문항이 `reask_item`과 같으면 `reask_count`에 1을 더한다.
  - 다르면 그 문항으로 바꾸고 1부터 센다.
- REDIRECT는 그대로 둔다. 그 밖의 행동은 0으로 되돌린다.
- `reask_count`가 3이 되면 **한도 건너뜀**이다.
  - 그 문항을 끝낸다.
  - 저장되지 않은 대상 칸에 REASK_LIMIT 빈칸 사유를 둔다.
  - 그 턴의 `save=true` 값은 6.3에서 이미 저장됐다 [R Q21].
  - 횟수는 0으로 되돌린다.
- [D] 대상 칸이 없는 REASK·CONFIRM(학습되지 않은 꼴)은 `current_item`을 다시 묻는 문항으로 본다. 엔진은 학습되지 않은 조합을 감지하지 않는다 [R Q64]. 다만 문항이 필요하니 가장 보수적인 선택을 한 것이다.

**6.5 `next_item`: 다음 문항** [R Q75, Q79]
- 한도 건너뜀, 또는 NEXT·CORRECT·HOLD·SKIP이면: 문진표 순서상 처음으로 나오는, `enablement`가 ENABLED이고 끝나지 않은 문항. 없으면 END다.
- REASK·CONFIRM이면 6.4의 다시 묻는 문항, REDIRECT면 `current_item`이다.
- END가 아니면 `current_item`을 다음 문항으로 바꾼다. END면 `status=ENDED`다.

**6.6 `counselor_input`: B 입력 만들기** [R Q80, Q21, Q76, 바로잡기 §3]
- **모양은 학습 데이터 B 입력의 15가지 꼴을 따른다.** 키 목록은 아래와 같고, 내용은 `PhraseBook`과 A 출력에서 온다.

| 경우 | 키 |
|---|---|
| START(첫 턴) | `action`, `topic`, `next` |
| NEXT, CORRECT | `action`, `known`, `next`, `topic`, `user_utterance` |
| REASK | 위 + `ask`, `reason` |
| CONFIRM | 위 + `ask`, `previous`, `current`, `reason` |
| HOLD, SKIP | `action`, `hold`, `known`, `next`, `reason`, `topic`, `user_utterance` |
| REDIRECT | `action`, `known`, `next`, `reason`, `topic`, `user_utterance`, A에 `note`가 있으면 `note`, 같은 문항의 `pending`이 있으면 그 `ask`(그리고 있으면 `previous`·`current`) |
| 한도 건너뜀 | `action`="SKIP", `hold`, `known`, `next`, `reason`="LIMIT_REACHED", `topic`, `user_utterance` |

- 각 키의 내용:
  - `topic`은 그 턴이 다룬 문항의 주제다. 대상 칸이 있으면 첫 대상 칸의 문항, 없으면 저장한 첫 값의 문항, 그것도 없으면 `current_item`이다. [D] 키에서 문항을 얻는 기계적 규칙이고 뜻을 판단하지 않는다.
  - `known`은 그 턴에 저장한 값의 `PhraseBook.known`이다. 한도 건너뜀에서는 ""다. [D] 학습 데이터 LIMIT 꼴의 모양을 따른다.
  - `ask`는 `PhraseBook.ask(reason, targets)`다.
  - `previous`·`current`는 `PhraseBook.previous`·`current`다.
  - `hold`는 그 문항의 `label`이다.
  - `reason`과 `note`는 A 출력을 그대로 쓴다. 모양상 `reason`이 필요한데 A가 내지 않았으면 ""로 둔다 [D, 모양 유지, Q64에 따라 감지하지 않음].
  - `next`는 `{question_id, text: PhraseBook.question, type}`이다. `type`은 REASK·CONFIRM·REDIRECT면 SAME, 다음 문항이 END면 `{"type": "END"}`만, 그 밖에는 NEXT다.
- **한도 건너뜀 뒤 다음 문항이 END면 B를 부르지 않는다.** 서비스 고정 마침 문장을 상담원 말로 쓴다 [R §4]. 이 문장은 문진표 데이터 `phrases.yaml`의 `closing`에 둔다. [D] 환자에게 보이는 한국어 문구라 코드에 두지 않는다(Q80). 데이터 판은 1.2.0으로 올린다.
- `PhraseRenderError`(데이터에 문항이나 칸이 없음)는 UNBUILDABLE(셈, 다시 부르지 않음)이다 [R Q64].

**6.7 `counsel`: B 부르기** [R §4, Q20, Q54]
- `Counselor` 포트의 스트림을 읽으며 토큰을 `get_stream_writer()`로 내보낸다. 모은 전체 문장을 상담원 말로 돌려준다.
- 포트가 알리는 실패는 그대로 실패 종류가 된다. NO_RESPONSE(세지 않음), SERVER_ERROR(셈), TIMEOUT_AFTER_FIRST_TOKEN(셈), TRUNCATED(셈)이다. 30초 시간 재기는 application이 포트를 감싸 조립하는 어댑터 층 래퍼의 몫이다(3단계 설계 11.4).
- 성공하면 `last_reply`를 이 문장으로 바꾼다.

**6.8 `account_failure`: 실패 세기** [R Q20, Q69, Q72]
- 세는 실패면 `failure_streak`에 1을 더하고, 3이면 `status=ABORTED`다.
- 세지 않는 실패면 그대로 둔다.
- 그 밖의 상태 변경은 모두 버린다.

**6.9 `record_unbuildable`: UNBUILDABLE 기록(Q64, 10.8)**
- 6.3, 6.4, 6.6이 UNBUILDABLE로 끝나면 이 노드를 거쳐 6.8로 간다.
- 쓸 수 없었던 A 출력 원문과 그 출력이 답한 A 입력으로 `ModelErrorRecord`를 만든다. 첫 턴에는 A 입력과 출력이 없으므로 원문은 없고 모델 입력은 빈 객체다.
- 기록은 상태(`model_errors`)와 사용자 정의 스트림 이벤트로 함께 내보낸다(10.1).

## 7. 포트(`openit/domain/ports.py`)

| 포트 | 인터페이스 | 어댑터 |
|---|---|---|
| `Interpreter` | `async interpret(a_input: AInput) -> tuple[AOutput, str]`. A의 읽은 출력과 원래 출력 문자열이다. 실패는 `InterpreterError(kind, raw)`로 알린다. kind는 FORMAT_VIOLATION, SERVER_ERROR, NO_RESPONSE다 | 가짜(2단계), vLLM(3단계) |
| `Counselor` | `stream(b_input: Mapping[str, object]) -> AsyncIterator[str]`. 실패는 `CounselorError(kind)`로 알린다 | 가짜(2단계), vLLM(3단계) |
| `PhraseBook` | 1단계 그대로 | 1단계 `DataPhraseBook` |

- 그래프에는 `Ports`(frozen dataclass: interpreter, counselor, phrase_book, questionnaire)를 `context`로 넣는다 [LG 노트 권장 6].
- 직렬화(JSON 문자열로 만들기)는 어댑터의 몫이다. 표준 JSON(`ensure_ascii=False`)이면 되고 바이트 규칙은 없다 [U 바로잡기 §4].

## 8. 시험

| 시험 | 내용 |
|---|---|
| 노드 단위 | 노드마다 입력 스키마 → 출력. 반환 키가 상태 키 안에 드는지 확인한다(LG 노트 권장 4) |
| 그래프 | 가짜 A·B로 경로 전부: 첫 턴, 보통 턴, 형식 위반 뒤 성공, 형식 위반 두 번, 서버 실패, 응답 없음, 첫 글자 뒤 시간 초과, 잘림, 만들 수 없음, 한도 건너뜀(다음 문항 있음·END), END, 연속 실패 3번 |
| 시나리오 | 가짜 A를 대본으로 국가건강검진 문진표 전체를 끝까지 진행한다. 분기(흡연 아니요, 술 안 마심, 운동 0일), 정정으로 하위 문항이 다시 열림, 지난 문항 확인 뒤 돌아옴을 담는다 [R Q79] |
| **모양**(`dataset`) | 학습 데이터 A·B 짝마다 두 가지를 본다. 하나는 A 입력 state로 스냅숏을 만들고 A 출력을 엔진에 넣었을 때, 만든 B 입력이 학습 B 입력과 **키 집합**이 같고 `action`·`reason`·`next.type`이 같은지다. 다른 하나는 만든 A 입력의 키 집합과 state 값 꼴이 학습 A 입력과 같은지다. **문자열은 비교하지 않는다** [R Q80]. 직전 턴 정보가 있어야 키가 같아지는 행(CONFIRM 뒤 REDIRECT의 `previous`·`current`)은 이유를 적은 목록으로 뺀다 |

## 9. 빌더에게 남긴 것

- 노드 파일 이름, 스키마 필드 이름, 그래프 노드 이름
- 가짜 A·B의 대본 형식
- 시나리오 시험의 대본 내용. 위 분기를 모두 덮어야 한다.

## 10. 설계 검토 뒤 정한 것(2026-11-29)

이 장이 위 장들과 어긋나면 이 장을 따른다.

1. **한 턴 시간 예산은 application이 잰다 [D, 전체 설계 §7과 일치].**
   - 20초는 턴 시작부터 B의 첫 토큰 이벤트까지, 30초는 첫 토큰부터 끝까지다.
   - 20초: application이 `astream`을 `asyncio.timeout`으로 감싸 잰다. 넘으면 그래프 실행을 취소하고 NO_RESPONSE(세지 않음)로 처리한다.
   - 30초: 조립 지점(interfaces)이 감싸 조립하는(4단계 설계 15.11) 어댑터 층 래퍼(`Counselor` 포트를 감싼다)가 첫 토큰부터 잰다(3단계 설계 11.4). 넘으면 래퍼가 `CounselorError(TIMEOUT_AFTER_FIRST_TOKEN)`(셈)을 낸다. 그래프는 취소하지 않는다. `counsel` 노드가 이 실패를 다른 B 실패처럼 받아, 그때까지 나온 상담원 말과 B 입력으로 `ModelErrorRecord`를 남기고 턴을 버린다 [R §5 "원래 출력, 그때의 모델 입력", Q72]. 그래프를 취소하면 B 입력이 기록에 남지 않기 때문이다.
   - 실패 세기 규칙은 도메인 공용 함수 `account_failure(state, failure) -> SessionState` 하나다. 그래프와 application이 같은 함수를 쓴다(공용 순수 함수 모듈, 바로잡기 §9.4).
   - 취소되어도 기록을 잃지 않도록, 노드는 `ModelErrorRecord`를 생길 때마다 사용자 정의 스트림 이벤트(`{"type": "model_error", ...}`)로도 내보낸다. application이 이벤트를 모은다.
   - 포트 구현(3단계)이 알리는 것은 서버 실패, 연결 안 됨, 잘림뿐이다. 첫 토큰 뒤 시간 초과는 위의 어댑터 층 래퍼만 알린다.
2. **A 입력 state에는 되묻는 중인 칸도 넣는다 [D, Q80 모양].** 학습 데이터 state의 내용 종류는 둘이다. 하나는 저장 값(`ANSWERED`, 값)이고, 다른 하나는 직전 REASK의 대상 칸(그때 A가 준 status, `value: null`)이다. 이것은 A 자신의 출력을 옮기는 것이라 해석이 아니다. `PendingReask`에 대상 칸과 그 status를 함께 둔다.
3. **모양 시험의 기준 [D].**
   - 학습 표본은 한 턴짜리다. 그래서 스냅숏은 A 입력에서 다음처럼 만든다.
     - `current_item`은 `question_id`다.
     - `saved`는 state의 ANSWERED 값이다.
     - `pending`은 state의 MISSING·UNCLEAR 칸이다.
     - `closed`는 `question_id` 앞의 모든 문항이다.
     - `reask_count`는 0이다.
   - 비교하는 것은 B 입력의 키 집합, 키별 내용 종류(문자열·객체, 빈 문자열인지), `action`, `reason`, `next.type`이다. 객체(`next`)는 안쪽의 키 집합과 내용 종류까지 본다. 문자열 내용은 비교하지 않는다 [R Q80].
   - 다를 수 있는 행은 정해진 범주에 들어야 한다. 시험은 다른 행이 모두 아래 범주 중 하나인지 행마다 확인한다. 범주에 든 행이라도 그 밖의 차이가 있으면 실패다.
     - (a) CONFIRM 뒤 REDIRECT에서 이어 받는 `ask`·`previous`·`current`. 셋 다 직전 턴의 되묻는 중 상태가 있어야 만들 수 있다. 행마다 다음을 확인한다.
       - `action`이 REDIRECT다.
       - 학습 B 입력에 `ask`·`previous`·`current`가 모두 있다.
       - 스냅숏에 그 문항의 `pending`이 없다.
       - 차이는 이 세 키가 빠진 것뿐이다.
     - (b) 학습 데이터의 next_item과 Q79 규칙이 갈라 `next.type`이 달라지는 행 [R Q75]. 시험이 두 규칙의 결과를 직접 계산해 확인한다. 한쪽만 END면 END의 `next`는 `type` 하나뿐이므로 `next`의 키 집합도 다르다. 그 차이만 함께 허용한다.
   - B에만 있는 행(START, LIMIT)은 각각의 꼴로 키 집합을 따로 확인한다.
   - A 입력 시험은 키 집합, state 키 집합, state 값 꼴(`status` 코드, `value` 종류)을 비교한다. 허용하는 차이는 한 범주뿐이다.
     - 스냅숏에 분기 부모가 없어 빠진 state 키. 행마다 빠진 키가 모두 다음 조건을 갖춘 문항에 속하는지 확인한다.
       - 그 문항이 스냅숏에서 PARENT_UNANSWERED다.
       - 그 문항의 적용 조건 칸이 학습 A 입력 state에 없다.
     - 이 범주에서도 우리 쪽에만 있는 키, 다른 이유로 빠진 키는 실패다. 부모 값을 지어내 넣지 않는다.
   - 위 두 범주(B의 (a)와 A의 분기 부모)는 모두 학습 표본이 한 턴짜리라서 생긴다. 직전 턴의 상태와 분기 부모의 값이 표본에 없다.
   - 전체 설계 §8의 "모든 짝이 같아야"는 이 기준으로 고친다.
4. **`known`이 빈 문자열인 경우 [D, Q21, Q80].** CONFIRM과 한도 건너뜀에서는 `known=""`다. 학습 데이터의 입력 설계에서 이 두 경우는 저장 값을 `known`으로 전하지 않는다. CONFIRM은 `previous`·`current`로 전한다. Q21은 LIMIT 꼴을 "그대로" 보내라고 한다. 이것은 각 키가 무엇을 나르는지(모양)를 따르는 것이고, 문자열을 흉내 내는 것이 아니다.
5. **칸이 모두 찬 문항도 끝난 것으로 본다 [U, Q82].**
   - 적용되는(ENABLED) 문항의 칸에 모두 저장 값이 있으면, 그 문항에서 NEXT가 나오지 않았어도 끝남이다.
   - 6.3에서 값을 반영한 뒤 모든 문항에 대해 확인한다.
   - 판단 근거는 저장 상태뿐이고 뜻을 해석하지 않는다.
   - 칸 중 일부만 답하는 문항(술 종류별 칸, 끊은 경우에만 있는 칸 등)은 이 규칙으로 끝나지 않는다. 이런 문항은 원래대로 그 문항의 NEXT 등으로 끝난다.
6. **`save=true`인데 값이 null이면 저장하지 않는다 [D].** 저장할 값이 없기 때문이다. 모델 논리를 검사하는 것이 아니라 "값이 있어야 저장한다"는 저장의 뜻이다.
7. **빈칸 사유는 A의 사유 코드를 그대로 옮긴다 [D, Q80].**
   - HOLD·SKIP이면 A가 준 `reason`(예: UNCERTAIN, REQUEST_SKIP, REFUSED)을 저장한다. 서비스가 만드는 것은 되묻기 한도(REASK_LIMIT) 하나다.
   - 엔진이 "거절"이나 "모름"이라는 뜻을 붙이지 않는다.
   - 화면에 보일 말(모름, 거절, 나중에 등)은 6단계가 문진표 데이터로 정한다.
   - `BlankReason`은 열거형이 아니라 문자열 코드다.
8. **기록 [R §7, Q22, Q60, Q64].**
   - 성공한 `TurnResult`에는 그 턴의 A 입력, A 출력 원문, B 입력, 상담원 말을 담는다. 대화 내역으로 저장하기 위해서다.
   - `ModelErrorRecord`는 FORMAT_VIOLATION(다시 불러 성공한 경우 포함), UNBUILDABLE, TRUNCATED, TIMEOUT_AFTER_FIRST_TOKEN, SERVER_ERROR에서 남긴다. NO_RESPONSE와 환자 쪽 연결 끊김은 모델 결함이 아니라 남기지 않는다.
   - UNBUILDABLE 기록의 `detail`에는 문진표 데이터에 없는 A의 키, 또는 `PhraseRenderError`의 메시지를 둔다. 운영자가 무엇이 없었는지 바로 보게 하기 위해서다. 다른 종류에서는 비어 있다.
9. **직렬화는 `json.dumps(sort_keys=True, ensure_ascii=False)`다 [D, Q30·Q80].** 키 순서는 모델이 보는 입력의 모양이고 맞추는 비용이 없다. 바이트 단위 일치를 요구하는 것이 아니다. 어댑터(3단계)가 한다.
10. **잔손질**
    - 6.6의 topic 마지막 대체 값은 그 턴이 시작할 때의 `current_item`(`question_id`)이다.
    - 6.1의 "직전 문항" 근거 표시는 [D]다. 학습 데이터 A state 전체에서 이 뜻으로 맞는다(b-input-phrase-rules §11).
    - 6.4의 "첫 대상 칸 기준"과 6.3의 `pending` 이어 받기는 [D]다. 근거는 분석 문서 §6의 관찰이다.
    - REDIRECT가 같은 문항의 `pending`을 이어 받는 것은 사유와 상관없다. 되묻는 중이라는 상태를 옮기는 것이다.
