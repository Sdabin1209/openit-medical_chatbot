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
| `GET /sessions/{id}` | 200, 문진표 페이지 자료 | 아래 |
| `GET /sessions/{id}/messages` | 200, 대화(턴 순번, 환자 말, 상담원 말, 시각) | 이어 하기 화면용 [D] |
| `DELETE /sessions/{id}` | 204 | 처리 중이면 409 [R §4 "지울 수 있다"] |
| `POST /sessions/{id}/turns` | 200 `text/event-stream` | 본문 `{"utterance": …}`. 첫 턴은 `{}` |
| `GET /health` | 200 | 살아 있음 |
| `GET /health/ready` | 200 또는 503 | DB, vLLM A·B의 `/health` |

- **문진표 페이지 자료** [R §4 "결과", Q15, Q63, Q78]: 문진의 문진표 판 순서대로 문항마다 다음을 담는다.
  - 문항 ID, 문항 문장
  - 적용 상태: 적용됨, 해당 없음, 앞 문항 답 없음
  - 칸마다 저장 값, 표시 문구(`PhraseBook.display`), 빈칸 사유 코드
  - 마지막 상담원 말(`last_reply`), 문진 상태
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
