# 4단계 API와 저장 설계

- 날짜: 2026-11-29
- 정본: `NoneCommit/requirements.md`(이하 §, Q)
- 근거 자료:
  - 전체 설계 `2026-11-28-architecture-design.md`(이하 "전체 설계") §6, §7, §10, §11
  - 2단계 설계 `2026-11-29-phase2-engine-design.md`(이하 "엔진 설계") §10
  - 3단계 설계 `2026-11-29-phase3-model-adapters-design.md`(이하 "어댑터 설계") §11
  - 3단계 최종 검토에서 넘긴 것: `.scratch/phase4-api-storage/carryover.md`
  - 도구 사실: `docs/research/api-and-storage-tooling.md`(이하 "도구 노트")
- 표기: [R] 요구사항, [U] 사용자 결정, [D] 설계 판단(근거를 함께 적음)

## 1. 목적

2·3단계가 만든 엔진과 모델 어댑터를 실제로 쓸 수 있게 한다.
- 문진(세션)과 턴을 DB에 저장하고, 재시작 뒤 이어 한다 [R §7].
- 환자가 공개 API로 문진을 시작하고, 턴마다 상담원 말을 스트리밍으로 받고, 채워진 문진표를 보고, 문진을 지운다 [R §2, §4].
- 한 턴의 시간 예산(20초), 같은 문진의 동시 턴 거절, 대기열, 연속 실패를 application이 맡는다 [R §4, §6].
- 문진표 판을 등록하고, 운영자가 올린 변경을 처리한다 [R §8].
- 운영자가 서버에서 모델 오류 기록을 보고 지운다 [R §5].

## 2. 목표, 비목표, 반목표

**목표**
- DB 표와 Alembic 마이그레이션, SQLAlchemy 저장소 어댑터
- application 유스케이스: 문진 시작, 턴 처리, 문진 목록·조회·대화 보기·삭제, 문진표 판 등록, 오류 기록 조회·삭제·정리
- 공개 API(REST + SSE)와 헬스체크
- 설정 연결: vLLM 주소·모델 이름, 지시문 위치, 문진표 위치, 30초 값, 대기열 크기, DB 주소
- 운영자 명령 `openit-admin`
- 모델 없는 E2E: 가짜 vLLM 서버와 PostgreSQL 컨테이너 위에서 API로 문진을 끝까지 진행

**비목표**
- 로그인, 토큰 검사, 승인 확인, API 키, 웹 세션 표: 5단계. 4단계는 "지금 환자가 누구인지"를 받는 이음매만 둔다(§4).
- 웹 화면: 6단계. 화면이 쓸 application 유스케이스는 이 단계가 만든다.
- Prometheus 지표, compose, 백업, 갱신 명령: 7단계.

**반목표**
- application이나 API가 모델 출력을 고치거나 해석함 [R §0.2, Q80]. 엔진의 `TurnResult`를 그대로 저장한다.
- 실패한 턴의 값, 되묻기 횟수, 대화 내역이 남음 [R Q72].
- 대기 시간이 20초에 들어감 [R §6].
- 인증 없이 열리는 API. 4단계의 기본 이음매는 모든 요청을 거절한다(§4).

## 3. 접근 방식

전체 설계가 도구를 이미 정했다 [전체 설계 §6, §7, §10]. FastAPI, PostgreSQL(공식 이미지), SQLAlchemy 2 비동기와 asyncpg, Alembic, structlog를 쓴다. 판과 확인한 동작은 도구 노트에 있다.
- 판(PyPI, 2026-11-29): FastAPI 0.165.0, SQLAlchemy 2.1.9, asyncpg 0.32.0, Alembic 1.20.1, pydantic-settings 2.16.3, structlog 26.1.0, testcontainers 4.15.0. 시험 DB 이미지는 `postgres:18`로 고정한다(19.0은 열흘 전에 나왔다).
- SSE는 FastAPI 내장 `fastapi.sse.EventSourceResponse`를 쓴다(0.135.0부터). POST에서도 되고 15초마다 ping을 보낸다. `sse-starlette`는 더하지 않는다 [R §0.1, 큰 도구 하나].

이 단계에서 고를 것은 둘이다.

**3.1 세션 상태를 어떻게 저장하나**

| 안 | 내용 | 판단 |
|---|---|---|
| (가) 상태 사본 | `SessionState`를 `model_dump(mode="json")`로 문진 행의 JSONB 한 칸에 둔다. 상태, 잠금, 문진표 판, 소유자, 턴 수는 따로 열로 둔다. | **선택 [D].** 엔진이 상태의 유일한 정의를 가진다. 저장과 읽기가 `model_validate` 하나이고, 상태 모양이 바뀌어도 표를 고치지 않는다. 문진표 페이지는 문진 하나씩만 그리므로 칸별 질의가 필요 없다. |
| (나) 칸별 표 | 저장 값, 빈칸 사유, 끝난 문항을 행으로 나눈다. | 버림. 같은 정보를 엔진 타입과 표가 둘로 가지게 되고, 턴마다 여러 표를 맞춰 고쳐야 한다. 칸별로 여러 문진을 가로지르는 질의는 요구가 없다 [R §4 "결과는 문진표"]. |

- 상태 사본에는 모양 판 번호 열(`state_schema`)을 둔다. 엔진 타입이 바뀌면 Alembic 데이터 마이그레이션으로 옛 사본을 옮긴다 [D].

**3.2 턴의 상담원 말을 어떻게 흘려보내나**

| 안 | 내용 | 판단 |
|---|---|---|
| (가) POST 응답이 곧 SSE | `POST /sessions/{id}/turns`가 `text/event-stream`으로 답한다. 연결이 끊기면 턴을 취소한다. | **선택 [D].** LLM 채팅 API의 업계 표준 꼴이다(OpenAI, Anthropic의 `stream`). 턴 하나가 연결 하나라 "환자 쪽 연결 끊김"(세지 않음, 턴 버림, Q20·Q72)의 뜻이 분명하다. 잠금 실패(409)와 입력 오류(422)를 스트림 전에 HTTP 상태로 답한다. |
| (나) 접수와 수신을 나눔 | POST로 턴을 접수하고, GET으로 이벤트를 받는다. | 버림. 턴이 연결과 떨어져 돌아, 끊김의 뜻이 흐려진다. 받기 전 이벤트를 쌓아 두고 다시 보내는 상태가 더 생긴다. 장점은 브라우저 `EventSource`(GET만 됨)를 쓸 수 있다는 것뿐이다. |

- 웹 화면이 (가)를 어떻게 받을지는 6단계가 정한다. 브라우저의 `fetch` 스트림으로 받으면 되고, htmx SSE 확장(`EventSource`)을 꼭 써야 하면 6단계가 웹 전용 경로를 더한다. 같은 application 유스케이스를 부르므로 규칙은 바뀌지 않는다. 전체 설계 §4의 "htmx(SSE 확장 포함)"는 이 문장으로 바꿔 적는다.

## 4. 환자 식별 이음매(5단계와의 경계)

- 모든 API 요청은 FastAPI 의존성 `current_patient() -> PatientId`로 환자를 받는다. `PatientId`는 Keycloak 사용자 식별자(`sub`)를 담는 문자열 타입이다 [전체 설계 §9].
- 4단계의 기본 구현은 늘 401을 낸다 [D]. 시험은 FastAPI의 `dependency_overrides`로 바꾼다. 5단계가 토큰 검사와 승인 확인으로 이 의존성을 채운다. 그래서 4단계 산출물을 그대로 띄워도 인증 없이 열리지 않는다.
- 문진은 소유자(`owner_id`)를 가진다. 다른 사람의 문진은 없는 것처럼 404로 답한다 [D, 존재를 알리지 않음].

## 5. 설정

- pydantic-settings로 환경 변수(접두사 `OPENIT_`)와 `.env`를 읽는다 [D, 도구 노트]. 설정 객체는 조립 지점(`interfaces`)에서만 만든다.

| 설정 | 기본값 | 근거 |
|---|---|---|
| `database_url` | 없음(필수) | `postgresql+asyncpg://…` |
| `questionnaire_dir` | 없음(필수) | 문진표 데이터 세 파일이 든 폴더 [R §1, Q12] |
| `prompts_dir` | 없음(필수) | 어댑터 설계 §11.3 |
| `vllm_a_url`, `vllm_b_url` | 없음(필수) | …/v1 |
| `vllm_a_model`, `vllm_b_model` | `openit-a`, `openit-b` | 어댑터 설계 §8 |
| `a_max_model_len`, `b_max_model_len` | 5120, 4096 | 어댑터 설계 §11.1. 경고 기준은 `max-model-len − max_tokens`로 계산한다 |
| `after_first_token_seconds` | 30 | [R Q73] |
| `first_token_budget_seconds` | 20 | [R §6] |
| `turn_concurrency` | 1 | [R §6, 전체 설계 §7] |
| `model_error_retention_days` | 180 | [R §5] |

- 저장소 밖 경로를 코드에 적지 않는다 [CLAUDE.md]. 필수 값이 없으면 시작하지 않는다.

## 6. 저장

**6.1 표**

| 표 | 열 | 비고 |
|---|---|---|
| `questionnaire_versions` | `id`, `url`, `version`, `title`, `content_hash`, `questionnaire_json`, `phrases_yaml`, `phrase_tables_yaml`, `active`, `registered_at` | `(url, version)` 고유. 세 파일 내용을 그대로 둔다 [전체 설계 §10 "사본"]. 넣은 행은 바꾸지 않는다(`active` 제외). |
| `sessions` | `id`(UUID), `owner_id`, `questionnaire_version_id`, `status`, `state`(JSONB), `state_schema`, `turn_count`, `processing_since`(NULL 가능), `created_at`, `updated_at` | `status`는 상태 사본의 `status`와 같은 값을 열로도 둔다(목록과 잠금 조건). |
| `turns` | `id`, `session_id`, `seq`, `utterance`(NULL 가능), `reply`, `a_input`(JSONB), `a_output_raw`, `b_input`(JSONB), `created_at` | `(session_id, seq)` 고유. 성공한 턴만 [R Q72]. 첫 턴은 `utterance`가 NULL이다. |
| `model_errors` | `id`, `session_id`, `turn_seq`, `kind`, `raw_output`, `model_input`(JSONB), `detail`, `created_at` | `turn_seq`는 그 오류가 난 턴 시도의 순번(`turn_count + 1`)이다. `created_at`에 색인을 둔다(180일 정리). |

- 문진을 지우면 그 문진의 `turns`와 `model_errors`가 함께 지워진다(외래 키 `ON DELETE CASCADE`) [R §4, §5].
- 시각은 모두 `timestamptz`, UTC다 [R §7]. 시각은 `Clock` 포트에서 받는다 [전체 설계 §6].
- API 키 대응과 웹 세션 표는 5단계가 더한다 [전체 설계 §10].

**6.2 저장소 포트와 작업 단위**
- 저장소 포트(Protocol)와 그 값 타입은 domain에 둔다. 포트는 핵심이 바깥에 요구하는 모양이고, adapters는 application을 import할 수 없기 때문이다 [CLAUDE.md 계층 방향].
- application은 작업 단위(`UnitOfWork`) 하나로 트랜잭션을 연다. 안에 `sessions`, `turns`, `model_errors`, `questionnaires` 저장소가 있고, `commit()`을 한 번 부른다 [R §11 "저장과 커밋은 그래프가 끝난 뒤 바깥 한 곳에서"].
- SQLAlchemy 어댑터는 `AsyncSession` 하나를 작업 단위로 쓴다. JSONB 열은 제자리에서 고치지 않고 새 `model_dump(mode="json")` 값을 넣는다. 제자리 변경은 저장되지 않는다(도구 노트, 실측).
- Alembic의 비동기 `env.py`는 `asyncio.run`을 부르므로, 돌고 있는 이벤트 루프 안에서는 `asyncio.to_thread`로 부른다(도구 노트, 실측). 메모리 어댑터를 application 시험용으로 둔다. 메모리 어댑터는 `tests/support`에 둔다 [D, 운영 코드에 시험용 구현을 두지 않음].

## 7. 턴 처리

`TurnService.run(patient, session_id, utterance) -> AsyncIterator[TurnEvent]`가 맡는다. 흐름은 전체 설계 §7을 따른다.

1. **입력 확인(스트림 전):** 환자 말은 1자 이상, 1,000자 이하다 [R Q26; 빈 말 거절은 D]. 첫 턴(`turn_count == 0`)은 말이 없어야 하고, 그 뒤 턴은 말이 있어야 한다(엔진 규칙).
2. **잠금(스트림 전):** 한 번의 조건부 UPDATE로 잠근다. 조건은 소유자, `status = 'active'`, `processing_since IS NULL`이다 [전체 설계 §7]. 행이 없으면 다시 읽어 404(없음·남의 것), 409 "처리 중"(Q18), 409 "끝난 문진"으로 나눈다. app이 시작할 때 남은 잠금을 모두 푼다. 그 턴들은 저장되지 않았으므로 버려진 것과 같다.
   - **지난 대화에 대한 말(6단계에서 더함):** 요청에 `after_seq`(보낸 쪽이 마지막으로 본 대화의 순번, 대화가 없으면 0)가 있으면, 잠근 뒤 `turn_count`와 비교한다. 다르면 아무것도 저장하지 않고 409 "지난 대화에 대한 말"(`/problems/turn-out-of-date`)이다. 늦게 저장된 턴이나 다른 창의 턴 뒤에 같은 말이 다음 문항의 답으로 다시 들어가는 것을 막는다(낙관적 잠금) [D].
3. **대기열:** 프로세스 안 `asyncio.Semaphore(turn_concurrency)`다 [전체 설계 §7]. 바로 들어가지 못하면 `waiting` 이벤트를 한 번 보낸다 [R §6 "대기 중이라고 보여 준다"].
4. **20초 시계:** 자리를 얻은 때부터 잰다 [R §6, 기다린 시간은 넣지 않음]. `run_turn`을 작업(task)으로 돌리고, `emit`이 이벤트를 `asyncio.Queue`에 넣는다. 첫 `token` 이벤트가 20초 안에 오지 않으면 작업을 취소하고 NO_RESPONSE(세지 않음)로 끝낸다 [엔진 설계 10.1]. 첫 토큰 뒤에는 application이 시간을 재지 않는다. 30초는 `TimedCounselor`가 잰다(어댑터 설계 §11.4).
   - B를 부르지 않는 턴(한도 건너뜀 뒤 END의 고정 마침 문장)은 토큰 없이 끝난다. 20초 안에 끝나면 성공이고, 상담원 말을 `token` 하나로 보낸다 [D].
5. **이벤트:** `token`은 받는 대로 보낸다. `model_error` 이벤트는 환자에게 보내지 않고 모아 둔다(엔진 설계 10.1).
6. **저장(한 트랜잭션):**
   - 성공: 새 상태 사본, `status`, `turn_count + 1`, 턴 행, 모델 오류 행(다시 불러 성공한 형식 위반 등).
   - 실패: `TurnResult.state`(연속 실패 횟수만 바뀐 상태, 세 번째면 ABORTED), 모델 오류 행. 턴 행은 없다 [R Q72].
   - 20초 초과와 환자 쪽 끊김: 상태는 그대로다(세지 않음). 그때까지 모은 `model_error` 이벤트를 오류 행으로 저장한다 [R §5 "모델 결함은 기록한다", 엔진 설계 10.1].
   - 모델 오류 기록의 출처는 하나만 쓴다. `run_turn`이 돌아오면 `TurnResult.model_errors`, 취소되면 모은 이벤트다(`run_turn` 설명).
7. **끝 이벤트:** 성공이면 `done`(상담원 말 전체, 문진 상태)이고, 실패면 `error`(실패 종류, 세는지, 같은 말을 다시 보낼 수 있는지, 연속 실패 횟수, 문진 상태)다 [R Q20 "같은 말을 다시 보낼 수 있다"].
8. **잠금 해제:** 어떤 경로로 끝나도 `finally`에서 푼다. 환자가 끊으면 생성기 안에서 `CancelledError`가 난다(도구 노트, 실측). 그때도 저장과 해제가 끝나도록 그 부분을 `asyncio.shield`로 감싸고, `CancelledError`는 삼키지 않고 다시 낸다 [D].
9. **예외 안전망:** 포트 오류가 아닌 예외는 프로그램 결함이다(어댑터 설계 §11.9). 턴을 버리고 상태를 바꾸지 않으며, 오류를 로그에 남기고 `error`(종류 `internal`)로 끝낸다. 세지 않는다 [D, 모델 결함이 아니라 환자에게 실패를 셀 근거가 없음].

- 문진 상태가 ENDED나 ABORTED가 되면 그 문진에서 턴을 더 받지 않는다(409) [R Q20 "새 문진을 할 수 있다"].

## 8. 공개 API(`/api/v1`)

| 요청 | 응답 | 비고 |
|---|---|---|
| `POST /sessions` | 201, 문진 요약 | 활성 문진표 판으로 연다. 첫 턴은 따로 부른다 |
| `GET /sessions` | 200, 자기 문진 목록 | 최근 순 |
| `GET /sessions/{id}` | 200, 문진 요약(상태, 시각, 문진표 제목과 판, 마지막 상담원 말) | (→ §15.8) |
| `GET /sessions/{id}/questionnaire` | 200, 문진표 페이지 자료 | 아래. 대화는 없다 (→ §15.8) |
| `GET /sessions/{id}/messages` | 200, 대화(턴 순번, 환자 말, 상담원 말, 시각) | 이어 하기 화면용 [D] |
| `DELETE /sessions/{id}` | 204 | 처리 중이면 409 [R §4 "지울 수 있다"] |
| `POST /sessions/{id}/turns` | 200 `text/event-stream` | 본문 `{"utterance": …, "after_seq": …}`. 첫 턴은 말이 없다. `after_seq`는 선택이고(6단계에서 더함), 그 순번 뒤에 저장된 턴이 있으면 409 `/problems/turn-out-of-date`다(§7). 빼면 이 검사를 하지 않아, 늦게 저장된 말을 다시 보낼 위험이 남는다. 화면은 늘 보낸다 |
| `GET /healthz` | 200 | 살아 있음 (→ §15.9) |
| `GET /readyz` | 200 또는 503 | DB, vLLM A·B의 `/health`. 확인마다 2초 안에 답이 없으면 실패로 본다 [D] (→ §15.9) |

- **문진표 페이지 자료** [R §4 "결과", Q15, Q63, Q78]: 문진의 문진표 판 순서대로 문항마다 다음을 담는다.
  - 문항 ID, 문항 문장
  - 적용 상태: 적용됨, 해당 없음, 앞 문항 답 없음
  - 칸마다 저장 값, 표시 문구(`PhraseBook.display`), 빈칸 사유 코드
  - 마지막 상담원 말(`last_reply`), 문진 상태 (→ §15.8: 대체됨. 페이지 자료에는 상담원 말을 넣지 않고, `last_reply`는 문진 요약에 둔다. 문진 상태는 페이지에 남는다)
  - 새 판에 없는 칸의 값은 보이지 않는다 [R §8].
  - 화면에 보일 빈칸 사유 말은 6단계가 문진표 데이터로 정한다(엔진 설계 10.7). API는 코드를 준다.
- **대화 보기 [D]:** 요구사항이 빼는 "대화 기록"은 결과 내보내기(인쇄, 파일, FHIR)와 나란히 적힌 결과물이다 [R §4 "결과"]. 문진을 이어 하는 화면에는 지금까지의 대화가 있어야 하고, 대화 내역은 이어 하기를 위해 저장한다 [R §7]. 그래서 소유자에게만 대화를 보인다. 내보내기는 만들지 않는다.
- **SSE 이벤트:** `waiting`, `token`(`text`), `done`, `error`. 이벤트마다 `event:` 이름과 JSON `data:`를 쓴다. 다시 연결(`Last-Event-ID`)은 없다. 끊긴 턴은 버려지므로 같은 말을 다시 보낸다 [R Q20].
- **오류 응답:** RFC 9457 문제 상세(`application/problem+json`)로 답한다 [D, 표준]. 메시지는 한국어다(화면이 한국어 하나, R §10).
- 요청마다 요청 ID를 받거나(`X-Request-ID`) 만들어 로그에 묶는다 [R §9 감시].

## 9. 문진표 판 등록과 변경 [R §8, 전체 설계 §10]

app이 시작할 때 설정의 문진표 폴더를 읽어 `(url, version)`을 본다.
- **이미 있는 판:** 내용 해시가 같으면 아무것도 하지 않는다. 다르면 시작하지 않는다 [D]. 넣은 판은 바꾸지 않으므로, 내용을 바꾸려면 판을 올려야 한다는 오류를 낸다.
- **같은 url의 새 판:** 판을 넣고 활성으로 한다. 옛 판은 비활성으로 한다. 진행 중 문진은 새 판으로 옮긴다. 옮기는 규칙은 domain의 순수 함수 `migrate_state(state, questionnaire) -> SessionState`다.
  - 저장 값, 빈칸 사유, 끝난 문항은 그대로 둔다. 새 판에 없는 칸의 값도 DB에 남는다 [R §8].
  - 묻던 문항·되묻던 문항이 새 판에 없거나 적용되지 않으면 되묻는 중 상태를 비우고, 묻던 문항을 `first_open_item`으로 다시 정한다 [D, Q79 규칙을 그대로 적용].
- **다른 url:** 판을 넣고 활성으로 한다. 옛 문진표의 판을 모두 비활성으로 한다. 그 문진표로 진행 중이던 문진은 닫는다. 닫힌 문진은 새 상태 `CLOSED`다. 저장된 답만 보이고 지울 수 있다 [R §8]. `SessionStatus`에 `CLOSED`를 더한다.
- 활성 판은 늘 하나다. 새 문진은 활성 판으로만 연다.
- 옛 판의 문진표 페이지는 DB의 사본으로 그린다. 판마다 한 번 읽어 둔다.

## 10. 운영자 명령과 정리 작업

- `openit-admin`(콘솔 스크립트, 표준 라이브러리 `argparse`) [전체 설계 §9; D, 명령 몇 개라 표준 라이브러리로 충분]:
  - `errors list [--session ID] [--since 날짜]`
  - `errors show ID`
  - `errors delete ID` / `errors delete --session ID`
  - `errors purge`: 보관 기간을 넘긴 기록을 지운다.
  - `db upgrade`: Alembic을 최신으로 올린다. 7단계 갱신 명령이 이것을 부른다.
- app은 하루 한 번 보관 기간을 넘긴 모델 오류 기록을 지운다(시작할 때 한 번, 그 뒤 24시간마다) [R §5 180일].

## 11. 로그와 헬스

- structlog로 JSON 로그를 쓴다 [전체 설계 §10]. 표준 `logging`도 같은 처리기로 보낸다. application은 표준 `logging`만 쓰고 structlog를 모른다 [D].
- 로그에 남기는 것은 문진 ID, 턴 순번, 요청 ID, 오류 종류, 시각뿐이다 [R §9]. 환자 말과 상담원 말은 남기지 않는다.
- 로그 문맥(contextvars)은 작업을 만들 때 복사된다. 그래서 턴 작업을 만들기 전에 문진 ID와 턴 순번을 묶는다(도구 노트).

## 12. 계층과 import 계약

- `interfaces`: FastAPI 앱 조립(lifespan에서 설정·DB 엔진·문진표·포트·서비스), API 경로, `openit-admin`, 로그 설정.
- `application`: 유스케이스, 잠금 흐름, 대기열, 시간 예산.
- `adapters`: SQLAlchemy 저장소와 작업 단위, Alembic 환경, 시계.
- domain 금지 계약에 `fastapi`, `sqlalchemy`, `asyncpg`, `alembic`, `pydantic_settings`, `structlog`을 더한다 [CLAUDE.md].
- application 금지 계약을 새로 만든다: `fastapi`, `starlette`, `sqlalchemy`, `asyncpg`, `alembic`, `openai`, `httpx`, `httpx2`, `structlog` [D, application이 바깥 도구를 모르게].

## 13. 시험

| 시험 | 내용 | 표지 |
|---|---|---|
| domain | `migrate_state` | 기본 |
| application | 메모리 작업 단위와 가짜 포트로: 잠금 충돌 409, 대기 이벤트, 20초 초과(짧게 줄인 값), 끊김 취소, 성공 저장, 실패 저장, 세 번째 실패로 ABORTED, 끝난 문진 거절, 예외 안전망 | 기본 |
| 저장소 | PostgreSQL 컨테이너(`testcontainers.community.postgres`, `driver="asyncpg"`, `postgres:18`)로: 마이그레이션 올리고 내리기, 저장소마다 읽고 쓰기, 조건부 잠금, 지우기 연쇄, 180일 정리 | `integration` |
| API | 메모리 작업 단위와 가짜 포트를 넣은 앱을 ASGI로: 경로마다 상태 코드, SSE 이벤트 꼴, 문제 상세, 남의 문진 404, 기본 이음매 401 | 기본 |
| 판 등록 | 같은 판, 해시 다름, 새 판 옮기기, 다른 문진표 닫기 | 기본 + `integration` |
| 운영자 명령 | 컨테이너 DB로 각 명령 | `integration` |
| 모델 없는 E2E | 앱 + PostgreSQL 컨테이너 + 가짜 vLLM 서버로 문진을 첫 턴부터 END까지 진행하고, 재시작 뒤 이어 하기 | `integration` |

- 컨테이너 시험은 무거우므로 하나씩, 메모리를 제한해 돌린다 [R §12].

## 14. 빌더에게 남긴 것

- 표의 정확한 SQL 타입, 색인 이름, 마이그레이션 파일 나누기
- API 응답 JSON의 필드 이름(위 내용을 담는 한)
- `TurnEvent` 타입의 꼴

## 15. 빌더 확인 뒤 정한 것(2026-11-29)

이 장이 위 장들과 어긋나면 이 장을 따른다. 빌더 확인 보고의 번호를 괄호에 적는다.

1. **턴 유스케이스는 둘로 나눈다(1).** FastAPI는 SSE 생성기를 200 응답이 나간 뒤 따로 돌린다(FastAPI 0.165.0 소스). 그래서 생성기 안의 오류는 409·422·404가 될 수 없다.
   - `TurnService.begin(patient, session_id, utterance) -> TurnTicket`: 입력을 확인하고 잠근 뒤 커밋한다. 실패는 예외(`SessionNotFound`, `SessionBusy`, `SessionNotActive`, `InvalidUtterance`)로 내고, API가 404·409·409·422로 바꾼다.
   - `TurnService.stream(ticket) -> AsyncIterator[TurnEvent]`: 대기열, 실행, 저장, 잠금 해제를 맡는다.
   - **잠금은 임대(lease)와 울타리 표(fencing token)다 [D, 업계 표준].**
     - `begin`이 `processing_token`(UUID)과 `processing_since`를 적는다.
     - 마지막 저장과 해제는 `WHERE processing_token = :token`으로만 한다. 표가 바뀌었으면 그 턴의 결과를 버린다.
     - 잠금 시각이 `stale_lock_seconds`(기본 300)를 넘으면 새 `begin`이 잠금을 넘겨받는다. 생성기가 아예 시작되지 않은 경우(응답이 시작되기 전에 끊김)를 이렇게 풀고, app이 시작할 때도 모두 푼다.
     - 대기열 자리를 얻을 때 `processing_since`를 새로 적어 임대를 늘린다. 기다리는 동안 넘겨받히지 않게 하기 위해서다.
2. **트랜잭션은 셋이다(2).**
   - 잠금: `begin` 안의 짧은 트랜잭션 하나
   - 결과 저장과 해제: `stream` 끝의 트랜잭션 하나. 성공, 실패, 취소 모두 저장과 잠금 해제를 같은 트랜잭션에서 한다.
   - 작업 단위는 서비스가 가진 작업 단위 공장에서 새로 연다. 요청 범위의 DB 세션을 쓰지 않으므로 끊김 뒤에도 저장할 수 있다.
   - §6.2의 "`commit()`을 한 번"은 "작업 단위마다 한 번"으로 읽는다.
3. **문진표 읽기 포트(3).**
   - domain `types.py`에 `QuestionnaireContent(questionnaire_json, phrases_yaml, phrase_tables_yaml)`를 둔다.
   - domain `ports.py`에 `QuestionnaireReader.read(content) -> ReadQuestionnaire(questionnaire, phrase_book, content_hash)`를 둔다.
   - 구현은 기존 로더를 감싼 어댑터다. 폴더에서 내용을 읽는 일은 조립 지점(`interfaces`)이 한다. DB 사본도 같은 포트로 읽는다.
4. **설정의 문진표가 늘 활성 판이다(4).**
   - 설정 폴더의 `(url, version)`이 이미 있으면, 해시가 같을 때 그 판을 활성으로 한다. 되돌리기와 옛 문진표로 돌아가기가 여기에 해당한다. 해시가 다르면 시작하지 않는다.
   - 없으면 넣고 활성으로 한다.
   - 그 뒤 직전 활성 판과 비교한다. url이 같으면 진행 중 문진을 옮기고, url이 다르면 다른 url의 진행 중 문진을 닫는다.
   - 해시 비교는 "이미 등록된 판 번호에 다른 파일을 올림"을 막는 안전장치다. 새 판인지 다른 문진표인지를 서비스가 내용으로 판단하는 것이 아니다 [R §8, ADR 0007]. 판단은 운영자가 적은 url과 판으로만 한다.
5. **`migrate_state`(5).**
   - 파일은 `src/openit/domain/migration.py`이고, 공용 순수 함수 모듈이며 노드가 아니다.
   - 저장 값, 빈칸 사유, 끝난 문항, `last_reply`, 연속 실패 횟수는 그대로 둔다.
   - 아직 첫 턴 전이면(`current_item is None`) 판 표시만 바꾼다.
   - 묻던 문항이 새 판에도 있고 적용되면 그대로 둔다.
   - 묻던 문항이 없거나 적용되지 않으면 되묻는 중 상태(`pending`, `reask_item`, `reask_count`)를 비우고 묻던 문항을 다시 정한다.
     - 먼저 Q82 규칙으로 칸이 모두 찬 문항을 끝난 것으로 둔다.
     - 다음 문항은 `first_open_item`이 정한다.
     - Q82 규칙은 지금 `apply_values` 노드 안에 있다. 이것을 공용 모듈 `progress.py`의 `close_filled_items(state, questionnaire)`로 옮겨, 노드와 `migrate_state`가 같은 함수를 쓴다.
   - 다시 정한 다음 문항이 END면 서비스 고정 마침 문장으로 끝낸다. 이것을 `last_reply`로 두고 상태는 ENDED다. 한도 건너뜀 뒤 END와 같은 길이다 [R §4 되묻기 한도; D].
   - 바뀐 문항과 직전 상담원 말이 어긋나는 것은 모델이 다룬다. 비정형 입력은 모델의 일이다 [R Q80].
6. **로그 문맥(6).**
   - application은 표준 `logging`에 `extra={"session_id": …, "turn_seq": …, "error_kind": …}`로 남긴다.
   - `interfaces`의 structlog 설정이 `ExtraAdder`로 이 값을 JSON 필드로 옮긴다.
   - 요청 ID는 `interfaces`의 미들웨어가 structlog 문맥에 묶는다. 턴 작업은 요청 안에서 만들어지므로 문맥이 복사된다.
7. **"같은 말을 다시 보낼 수 있다"(7) [R Q20]:** `error` 이벤트의 `retryable`은 실패 뒤에도 문진이 ACTIVE면 참이다. 실패한 턴은 통째로 버려지기 때문이다. ABORTED가 되었으면 거짓이다.
8. **문진표 페이지에 상담원 말을 넣지 않는다(8) [R Q15].**
   - `GET /sessions/{id}`는 문진 요약이다. 상태, 시각, 문진표 제목과 판, 마지막 상담원 말을 담는다.
   - `GET /sessions/{id}/questionnaire`는 문진표 페이지 자료이고, 대화가 없다.
   - `GET /sessions/{id}/messages`는 §8의 [D]대로 둔다. 이 판단은 사용자 보고에 올린다.
9. **헬스(9).**
   - 경로는 전체 설계 §5대로 `/healthz`(살아 있음)와 `/readyz`(DB, vLLM A·B)다.
   - 두 경로는 인증 이음매를 거치지 않는다.
   - vLLM 헬스 주소는 `vllm_*_url` 끝의 `/v1`을 떼고 `/health`를 붙인 것이다. vLLM은 `/health`를 루트에 둔다(어댑터 설계 §8).
10. **마이그레이션 위치(10).**
    - Alembic 스크립트는 패키지 안 `src/openit/adapters/db/migrations/`에 둔다. 앱 이미지 안의 `openit-admin db upgrade`가 쓰려면 함께 설치되어야 하기 때문이다. `script_location`은 코드에서 정한다.
    - 전체 설계 §13의 루트 `migrations/`는 이것으로 고친다.
    - 데이터 마이그레이션은 살아 있는 domain 타입을 import하지 않는다. JSON을 직접 고친다(Alembic 관행).
    - app은 시작할 때 DB가 최신 판인지 확인만 하고 올리지 않는다. 최신이 아니면 시작하지 않는다(18). 올리기는 운영자 명령이다 [D, 표준].
11. **`TimedCounselor`를 감싸는 자리(11).** 감싸는 일은 조립 지점(`interfaces`)이 한다. application은 adapters를 import할 수 없기 때문이다. `ports.py`, `timed_counselor.py`의 설명과 어댑터 설계 §11.4, carryover의 "application이 감싼다"를 "조립 지점이 감싼다"로 고친다.
12. **대기열 포트(12) [전체 설계 §7, ADR 0004].**
    - domain `ports.py`에 `TurnSlots`를 둔다. `try_acquire() -> bool`, `async acquire()`, `release()`다.
    - 구현은 `adapters/queue/local.py`(`asyncio.Semaphore`)다.
    - `try_acquire`가 거짓이면 `waiting`을 보내고 `acquire`를 기다린다.
13. **설정 손질(13).**
    - 20초 설정은 [D]다. 시험과 운영을 위해 바꿀 수 있게 두고, 기본값은 요구사항의 20이다.
    - §2의 "대기열 크기"는 "동시 턴 수(`turn_concurrency`)"다.
    - 시험 DB 이미지는 환경 변수 `OPENIT_TEST_POSTGRES_IMAGE`(기본 `postgres:18`)로 받는다.
    - 설정은 둘로 나눈다. `DatabaseSettings`(`database_url`)는 운영자 명령이 쓴다. `AppSettings`는 그것에 나머지를 더한다(17). (→ 최종 검토 R20: `model_error_retention_days`도 `DatabaseSettings`에 둔다. app과 `openit-admin errors purge`가 같은 보존 기간을 읽어야 하기 때문이다.)
14. **첫 턴 판정(14)** 은 엔진과 같게 `state.last_reply is None`이다.
15. **모델 오류 기록에 문진 상태를 더한다(15) [R Q22, Q60 "문진 상태"].** `model_errors`에 `session_state`(JSONB, 그 턴 시작 때의 상태 사본) 열을 둔다. B 입력에는 문진 상태가 없기 때문이다.
16. **로그에 들어가는 것(16) [R §9].**
    - uvicorn 접근 로그는 끈다. 주소, 경로, IP가 들어가기 때문이다.
    - 예외 안전망은 예외 클래스 이름만 `error_kind`(`internal:<클래스>`)로 남기고, 메시지와 역추적은 남기지 않는다. 값이 섞일 수 있기 때문이다. 원인 추적이 어려워지는 대가가 있다 [D].
    - 시작 실패(`startup failed`)는 `error_kind=startup:<클래스>`와 고정 문구만 남기고, 메시지와 역추적은 남기지 않는다.
    - `X-Request-ID`는 64자 이하의 `[A-Za-z0-9._-]`일 때만 받고, 아니면 새로 만든다.
    - (→ 최종 검토 R19) `openit` 밖 로거의 기록은 시각과 수준만 남긴다. 문구는 고정 문구(`third-party log`)로 바꾸고, 예외가 붙어 있으면 그 클래스 이름을 `error_kind`로 둔다. 파이썬 경고도 로그로 보내 같은 규칙을 따른다. 시작 거절(DB가 최신 판이 아님, 문진표 판 충돌)은 `StartupRefused`로 내고, 값을 담지 않은 고정 영어 운영자 문구를 `openit` 로거로 남긴다.
17. **운영자 명령(17).** `DatabaseSettings`만 요구한다. 시각 출력과 `--since`는 한국 시간이다 [R §7 "한국 시간으로 표시"].
18. **모델 없는 E2E(18).** 앱 공장이 환자 식별 의존성을 바꿀 수 있게 받는다. 시험은 프로세스 안에서 ASGI로 돌리고, 마이그레이션을 먼저 올린다.
19. **carryover 처리(20).** 이번 단계에 넣는 것과 남기는 것을 가른다.
    - 넣는다:
      - 가짜 서버의 non-stream 지연. 느린 A로 20초를 시험해야 한다.
      - `collect_reply`의 `contextlib.aclosing`
      - A 요청 시험의 정확한 키 집합
      - A 스키마의 `check_schema` 시험
      - 선택지 없는 CHOICE 칸을 로더가 거절
      - `TimedCounselor`의 비생성기 안쪽 닫기
    - 남긴다: e2e 전체 시간 제한. 손으로 GPU 서버에서 돌리므로 7단계로 남긴다.
20. **잔손질(D).**
    - `turns`의 `a_input`, `a_output_raw`, `b_input`은 NULL을 허용한다. 첫 턴에는 A가 없고, 마침 길에는 B가 없다.
    - API 이벤트의 실패 종류는 `FailureKind`에 `internal`과 `client_disconnected`를 더한 API 타입이다. domain `FailureKind`는 바꾸지 않는다.
    - 작업 단위 Protocol과 저장소 값 타입은 domain `ports.py`·`types.py`에 둔다. `PatientId`는 `types.py`에 둔다.
    - CLOSED 문진의 문진표 페이지는 다른 문진과 같게 적용 상태까지 보인다. 다른 점은 상태가 closed이고 턴을 받지 않는 것뿐이다.
21. **판을 올리는 법(D) [R §8, ADR 0007].** 운영자는 url과 판을 세 문진표 파일(`questionnaire.json`, `phrases.yaml`, `phrase-tables.yaml`)에서 함께 올린다. 로더가 세 파일의 url과 판이 같은지 확인하므로, 한 파일만 고치면 app이 시작하지 않는다. 모델 없는 E2E가 이렇게 올린 폴더로 새 판과 다른 문진표를 시험한다.
