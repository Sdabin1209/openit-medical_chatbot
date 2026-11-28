# 4단계 API와 저장 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 엔진과 모델 어댑터를 DB와 공개 API에 잇는다. 환자는 문진을 시작하고, 턴마다 상담원 말을 SSE로 받고, 문진표와 대화를 보고, 문진을 지운다. 운영자는 모델 오류 기록을 서버 명령으로 다룬다.

**Architecture:** 각 계층이 맡는 것은 아래와 같다.
- domain: 저장소·문진표 읽기·시계·대기열 포트, 값 타입, `migrate_state`
- adapters: SQLAlchemy Core 저장소와 작업 단위, 패키지 안 Alembic, 문진표 읽기 어댑터, 대기열, 시계
- application: 유스케이스
  - `QuestionnaireService`: 판 등록과 변경
  - `SessionService`: 시작, 목록, 요약, 문진표 페이지, 대화, 삭제
  - `TurnService`: `begin`과 `stream`
  - `ModelErrorService`
- interfaces:
  - 설정, 로그
  - FastAPI 앱: `create_api`와 `create_app`
  - SSE 경로, 헬스, `openit-admin`

**Tech Stack:** Python 3.12, FastAPI 0.165(내장 SSE), SQLAlchemy 2.1(비동기 Core) + asyncpg, Alembic 1.20, pydantic-settings 2.16, structlog 26, testcontainers 4.15(`postgres:18`), httpx(시험)

**Spec:** `docs/superpowers/specs/2026-11-29-phase4-api-storage-design.md`. 15장이 앞 장보다 우선한다. 도구 사실은 `docs/research/api-and-storage-tooling.md`, 요구사항 정본은 `NoneCommit/requirements.md`(§4~§9, §11, Q15, Q18, Q20, Q22, Q26, Q54, Q60, Q63, Q69, Q72, Q73, Q78, Q79, Q82)다.

## Global Constraints

- **커밋:**
  - 커밋을 고쳐 쓰지 않는다. 메시지 끝에 `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`을 붙인다. 브랜치는 `phase4-api-storage`다.
  - 커밋마다 `uv run pytest -q`, `uv run mypy`, `uv run ruff check .`, `uv run ruff format --check .`, `uv run lint-imports`가 통과해야 한다.
  - 컨테이너 시험(`-m integration`)은 기본 실행에서 빠진다(Task 5가 `addopts`에 `-m "not integration"`을 더한다). 그 작업의 컨테이너 시험은 파일 하나씩 `uv run pytest -q -m integration <파일>`로 따로 돌려 통과시킨다.
- **도구 판:**
  - 실행: `fastapi>=0.165.0`, `sqlalchemy>=2.1.9`, `asyncpg>=0.32.0`, `alembic>=1.20.1`, `pydantic-settings>=2.16.3`, `structlog>=26.1.0`
  - 개발: `testcontainers>=4.15.0`, `httpx`
  - SSE는 `fastapi.sse.EventSourceResponse`·`ServerSentEvent`이고, `sse-starlette`는 쓰지 않는다.
- **import 계약:** 바깥 도구를 더하는 커밋에서 금지 계약을 같이 고친다.
  - domain 금지 계약에 `sqlalchemy`, `asyncpg`, `alembic`, `fastapi`, `pydantic_settings`, `structlog`, `testcontainers`를 더한다.
  - application 금지 계약을 새로 둔다: `fastapi`, `starlette`, `sqlalchemy`, `asyncpg`, `alembic`, `openai`, `httpx`, `httpx2`, `structlog`, `pydantic_settings`, `yaml`, `fhir`, `fhir_core`.
- **시험 DB:**
  - `from testcontainers.community.postgres import PostgresContainer`를 쓴다.
  - 이미지는 `os.environ.get("OPENIT_TEST_POSTGRES_IMAGE", "postgres:18")`이고, 드라이버는 `driver="asyncpg"`다.
  - Docker에 닿지 않으면 이유를 적고 건너뛴다.
- **시각:** DB는 `timestamptz`, UTC다. 지금 시각은 `Clock` 포트로만 받는다. 운영자 명령의 출력과 `--since`는 `Asia/Seoul`이다.
- **로그:**
  - 남기는 필드는 `session_id`, `turn_seq`, `request_id`, `error_kind`, 시각뿐이다.
  - 환자 말, 상담원 말, 예외 메시지, 역추적은 남기지 않는다. uvicorn 접근 로그는 끈다.
- **코드 위치:** `src/`에 한국어 문구를 두지 않는다. 오류 메시지는 예외다(문제 상세의 `detail` 등). application과 API는 엔진 결과를 고치거나 해석하지 않는다.
- **설정:** 환경 변수 접두사는 `OPENIT_`이고 `.env`도 읽는다. 저장소 밖 경로를 코드에 적지 않는다.
- **API:** 오류는 RFC 9457 `application/problem+json`이다. 남의 문진은 404다. 기본 환자 의존성은 늘 401이다. `/healthz`와 `/readyz`는 인증을 거치지 않는다.

## Review Focus

1. **앞 턴이 대기열에서 기다리는 중에 같은 문진으로 또 보냄:** 두 번째는 409다. 두 턴이 줄을 서지 않는다. → Task 9 `test_second_begin_while_waiting_is_busy`
2. **턴 도중 app이 다시 시작됨:** 남은 잠금이 풀리고, 마지막으로 저장된 상태에서 이어 한다. 그 턴은 없던 일이다. → Task 15 `test_restart_mid_turn_resumes_from_saved_state`
3. **한글 1,000자 말:** 받는다. 1,001자는 422다. 바이트가 아니라 글자로 센다. → Task 9 `test_utterance_length_counts_characters`, Task 12 `test_turn_1001_chars_is_422`
4. **턴이 흐르는 중에 문진 삭제:** 409다. 턴이 끝난 뒤에는 204이고, 그 문진의 턴과 오류 기록이 사라진다. → Task 8 `test_delete_while_turn_running_is_busy`, Task 6 계약 시험 `test_delete_cascades`
5. **운영자가 다른 판을 올린 뒤 옛 문진:**
   - 같은 url의 새 판이면 진행 중 문진이 이어진다.
   - 다른 문진표면 진행 중 문진은 닫히지만, 문진표 페이지는 DB 사본으로 그려진다.
   - → Task 7 `test_closed_session_page_renders_from_stored_copy`, Task 15 `test_new_version_continues_session`

---

### Task 1: domain 준비와 3단계에서 넘긴 domain 손질

**Files:**
- Modify: `src/openit/domain/progress.py`, `src/openit/domain/turn/apply_values.py`. Q82 규칙을 옮긴다.
- Modify: `src/openit/domain/types.py`. `SessionStatus.CLOSED`, `PatientId`를 더한다.
- Modify: `src/openit/domain/turn/counsel.py`. `collect_reply`가 스트림을 `contextlib.aclosing`으로 닫는다.
- Modify: 문장만 고친다. `src/openit/domain/ports.py`(Counselor 설명), `src/openit/adapters/llm/timed_counselor.py`(설명), 어댑터 설계 §11.4, `.scratch/phase4-api-storage/carryover.md`의 "application이 감싼다"를 "조립 지점(interfaces)이 감싼다"로 고친다(4단계 설계 15.11).
- Test: `tests/domain/test_progress.py`, `tests/domain/turn/test_counsel.py`, `tests/domain/test_types.py`(없으면 만든다)

**Interfaces:**
- Produces:
  - `progress.close_filled_items(state: SessionState, questionnaire: Questionnaire) -> SessionState`
    - 지금 `apply_values` 안에 있는 Q82 규칙을 동작을 바꾸지 않고 옮긴다.
    - 적용되는(ENABLED) 문항의 칸에 모두 저장 값이 있으면 `closed`에 더한다.
    - `apply_values`는 이 함수를 부른다.
  - `SessionStatus.CLOSED = "closed"`
  - `PatientId = NewType("PatientId", str)`

- [ ] **Step 1: 시험을 먼저 쓴다.**
  - `test_close_filled_items_closes_enabled_items_with_all_fields_saved`
  - `test_close_filled_items_leaves_partly_answered_and_disabled_items`
  - `test_collect_reply_closes_stream_on_failure`: 안쪽 생성기의 `finally`가 돈다.
  - `test_run_turn_refuses_closed_session`: `ValueError`
- [ ] **Step 2: 실패를 확인한다.**
- [ ] **Step 3: 구현한다.** 기존 `apply_values` 시험이 바뀌지 않고 통과해야 한다.
- [ ] **Step 4: 통과를 확인한다.** 다섯 검사를 모두 돌린다.
- [ ] **Step 5: 커밋한다.** `git commit -m "Share the filled-item rule, add the closed status, and close the counselor stream"`

---

### Task 2: 3단계에서 넘긴 어댑터·시험 손질

**Files:**
- Modify: `src/openit/adapters/llm/timed_counselor.py`. 안쪽이 생성기가 아니어도 `aclose`가 있으면 닫는다(`getattr(chunks, "aclose", None)`).
- Modify: `src/openit/adapters/questionnaire/loader.py`. 선택지 없는 CHOICE 칸을 계약 문제로 낸다.
- Modify: `tests/support/fake_openai.py`. `first_delay`를 non-stream 응답과 상태 오류 응답에도 적용한다.
- Test:
  - `tests/adapters/llm/test_timed_counselor.py`
  - `tests/adapters/questionnaire/test_loader.py`
  - `tests/adapters/llm/test_a_schema.py`: `Draft202012Validator.check_schema` 시험
  - `tests/adapters/llm/test_interpreter.py`: 요청 본문 최상위 키 집합을 정확히 비교한다
  - `tests/support/test_fake_openai.py`

**Interfaces:**
- Produces: `FakeReply.first_delay`가 non-stream 응답에도 적용된다. Task 9·15가 느린 A를 이것으로 만든다.

- [ ] **Step 1: 시험을 먼저 쓴다.**
  - `test_closes_non_generator_inner_iterator_on_timeout`
  - `test_choice_field_without_choices_is_rejected`
  - `test_schema_is_valid_draft_2020_12`
  - `test_request_body_has_exact_keys`: `{"model", "messages", "max_tokens", "response_format", "chat_template_kwargs"}`. SDK가 넣는 키가 더 있으면 실제 본문으로 확인해 집합을 맞추고, 보고서에 적는다.
  - `test_non_stream_first_delay`
- [ ] **Step 2: 실패를 확인한다.** 이미 통과하는 시험은 보고서에 적는다.
- [ ] **Step 3: 구현한다.**
- [ ] **Step 4: 통과를 확인한다.**
- [ ] **Step 5: 커밋한다.** `git commit -m "Fold in the phase 3 follow-ups: wrapper close, choice check, fake delays, stricter tests"`

---

### Task 3: `migrate_state`

**Files:**
- Create: `src/openit/domain/migration.py`. 공용 순수 함수 모듈이고 노드가 아니다.
- Test: `tests/domain/test_migration.py`

**Interfaces:**
- Consumes: Task 1의 `close_filled_items`, `progress.first_open_item`, `enablement`, `END_ITEM`
- Produces: `migrate_state(state: SessionState, questionnaire: Questionnaire, closing: str) -> SessionState`. 규칙은 설계 15.5다.
  - `questionnaire_version`을 새 판으로 바꾼다. 저장 값, 빈칸 사유, 끝난 문항, `last_reply`, `failure_streak`은 그대로 둔다.
  - `current_item is None`이면 판만 바꾼다.
  - 묻던 문항이 새 판에 있고 적용되면 그대로 둔다.
  - 그렇지 않으면 다음 순서로 한다.
    1. `pending=None`, `reask_item=None`, `reask_count=0`
    2. `close_filled_items`
    3. `current_item = first_open_item(...)`
  - 그 결과가 END면 `current_item=END_ITEM`, `last_reply=closing`, `status=ENDED`다.

- [ ] **Step 1: 시험을 먼저 쓴다.** 작은 `Questionnaire`를 시험 안에서 만든다.
  - `test_before_first_turn_changes_version_only`
  - `test_current_item_kept_when_still_enabled`: `pending`도 그대로다.
  - `test_removed_current_item_clears_reask_and_picks_first_open`
  - `test_disabled_current_item_is_replaced`
  - `test_filled_items_closed_before_picking`
  - `test_end_after_migration_ends_with_closing`
  - `test_values_of_removed_fields_are_kept`
- [ ] **Step 2: 실패를 확인한다.**
- [ ] **Step 3: 구현한다.**
- [ ] **Step 4: 통과를 확인한다.**
- [ ] **Step 5: 커밋한다.** `git commit -m "Move an active session onto a new questionnaire version"`

---

### Task 4: 저장·읽기 포트, 값 타입, 메모리 작업 단위, 계약 시험

**Files:**
- Modify: `src/openit/domain/types.py`, `src/openit/domain/ports.py`
- Create:
  - `src/openit/adapters/questionnaire/reader.py`
  - `src/openit/adapters/queue/__init__.py`, `src/openit/adapters/queue/local.py`
  - `src/openit/adapters/clock.py`
- Create: `tests/support/memory_uow.py`, `tests/support/uow_contract.py`
- Test:
  - `tests/adapters/test_memory_uow.py`: 계약 시험을 메모리 구현으로 돌린다.
  - `tests/adapters/questionnaire/test_reader.py`
  - `tests/adapters/test_local_slots.py`
  - `tests/adapters/test_clock.py`

**Interfaces:**
- Produces (domain `types.py`):
  - `QuestionnaireContent(questionnaire_json: str, phrases_yaml: str, phrase_tables_yaml: str)`
  - `QuestionnaireVersion(id: int, url: str, version: str, title: str, content_hash: str, content: QuestionnaireContent, active: bool, registered_at: datetime)`
  - `StoredSession(id: UUID, owner_id: PatientId, questionnaire_version_id: int, state: SessionState, turn_count: int, processing_token: UUID | None, processing_since: datetime | None, created_at: datetime, updated_at: datetime)`
  - `StoredTurn(session_id: UUID, seq: int, utterance: str | None, reply: str, a_input: dict[str, object] | None, a_output_raw: str | None, b_input: dict[str, object] | None, created_at: datetime)`
  - `StoredModelError(session_id: UUID, turn_seq: int, kind: FailureKind, raw_output: str | None, model_input: dict[str, object], detail: str | None, session_state: dict[str, object], created_at: datetime, id: int | None = None)`
- Produces (domain `ports.py`):
  - `QuestionnaireUnreadable(Exception)`
  - `ReadQuestionnaire`(frozen dataclass): `questionnaire: Questionnaire`, `phrase_book: PhraseBook`, `content_hash: str`
  - `QuestionnaireReader.read(content: QuestionnaireContent) -> ReadQuestionnaire`. 문제가 있으면 `QuestionnaireUnreadable`이고, 메시지에 계약 문제를 담는다.
  - `Clock.now() -> datetime`(UTC aware)
  - `TurnSlots`: `try_acquire() -> bool`, `async acquire() -> None`, `release() -> None`
  - `SessionRepository`:
    - `async add(session: StoredSession) -> None`
    - `async get(session_id: UUID) -> StoredSession | None`
    - `async list_for(owner: PatientId) -> list[StoredSession]`: `updated_at` 내림차순
    - `async list_active() -> list[StoredSession]`
    - `async try_lock(session_id: UUID, owner: PatientId, token: UUID, now: datetime, stale_before: datetime) -> bool`
      - 소유자가 같고, `state.status == ACTIVE`이고, 잠금이 없거나 `processing_since < stale_before`일 때만 참이다.
      - 참이면 `processing_token=token`, `processing_since=now`로 둔다.
    - `async refresh_lock(session_id: UUID, token: UUID, now: datetime) -> bool`
    - `async save_state(session_id: UUID, token: UUID, state: SessionState, turn_count: int, now: datetime) -> bool`: 표가 맞을 때만 저장하고 잠금을 푼다.
    - `async unlock(session_id: UUID, token: UUID) -> bool`
    - `async replace_state(session_id: UUID, state: SessionState, questionnaire_version_id: int, now: datetime) -> None`: 판 변경용이고 잠금을 보지 않는다.
    - `async clear_all_locks() -> int`
    - `async delete(session_id: UUID, stale_before: datetime) -> bool`: 잠겨 있고 오래되지 않았으면 거짓이다.
  - `TurnRepository`: `async add(turn: StoredTurn) -> None`, `async list_for(session_id: UUID) -> list[StoredTurn]`(seq 순)
  - `ModelErrorRepository`:
    - `async add(record: StoredModelError) -> None`
    - `async list(session_id: UUID | None = None, since: datetime | None = None) -> list[StoredModelError]`: `created_at` 순
    - `async get(record_id: int) -> StoredModelError | None`
    - `async delete(record_id: int) -> bool`
    - `async delete_for_session(session_id: UUID) -> int`
    - `async purge_before(cutoff: datetime) -> int`
  - `QuestionnaireRepository`:
    - `async add(version: QuestionnaireVersion) -> int`: `id`는 무시하고 새 id를 돌려준다.
    - `async get(version_id: int) -> QuestionnaireVersion | None`
    - `async get_by(url: str, version: str) -> QuestionnaireVersion | None`
    - `async active() -> QuestionnaireVersion | None`
    - `async set_active(version_id: int) -> None`: 나머지는 모두 비활성이 된다.
  - `UnitOfWork`:
    - 속성 `sessions`, `turns`, `model_errors`, `questionnaires`
    - `async commit() -> None`
    - `async with` 지원: commit하지 않고 나가면 되돌린다.
  - `UnitOfWorkFactory = Callable[[], UnitOfWork]`
- Produces (adapters):
  - `DataQuestionnaireReader()`: 기존 `load_questionnaire`와 `DataPhraseBook`을 감싼다. `content_hash`는 로더의 해시다.
  - `LocalTurnSlots(limit: int)`
  - `SystemClock()`
- Produces (tests/support):
  - `MemoryUnitOfWork`, `memory_uow_factory() -> UnitOfWorkFactory`. 모든 작업 단위가 하나의 저장 공간을 나눠 쓴다.
  - `uow_contract.py`: 계약 시험 함수 모음. 작업 단위 공장을 받는 픽스처 `uow_factory`로 돈다. Task 6이 PostgreSQL로 같은 모음을 돌린다.

- [ ] **Step 1: 시험을 먼저 쓴다.** 계약 시험(이름 앞에 `contract_`, 각 파일에서 픽스처로 묶는다):
  - `contract_try_lock_busy_then_stale_takeover`
  - `contract_try_lock_refuses_other_owner_and_inactive`
  - `contract_save_state_with_wrong_token_is_false`
  - `contract_refresh_and_unlock_need_token`
  - `contract_clear_all_locks`
  - `contract_delete_refused_while_locked`
  - `contract_delete_cascades`: 턴과 오류 기록이 함께 사라진다.
  - `contract_list_for_owner_newest_first`
  - `contract_turns_ordered_and_seq_unique`
  - `contract_model_error_filters_get_delete_purge`
  - `contract_single_active_questionnaire`
  - `contract_uncommitted_changes_roll_back`

  그 밖의 시험:
  - `test_reader_reads_national_questionnaire`: `phrase_book.closing()`이 데이터 문장이고, 해시가 로더와 같다.
  - `test_reader_wraps_contract_errors`
  - `test_local_slots_try_acquire_and_wait`
  - `test_system_clock_is_utc`
- [ ] **Step 2: 실패를 확인한다.**
- [ ] **Step 3: 구현한다.**
- [ ] **Step 4: 통과를 확인한다.**
- [ ] **Step 5: 커밋한다.** `git commit -m "Add the storage, questionnaire, clock and queue ports with in-memory and local adapters"`

---

### Task 5: DB 표와 패키지 안 Alembic

**Files:**
- Modify: `pyproject.toml`
  - `uv add sqlalchemy asyncpg alembic`, `uv add --dev testcontainers`
  - domain·application 금지 계약
  - pytest `addopts`에 `-m "not integration"`
- Create:
  - `src/openit/adapters/db/__init__.py`
  - `src/openit/adapters/db/tables.py`: SQLAlchemy Core `MetaData`와 `Table`
  - `src/openit/adapters/db/migrate.py`
  - `src/openit/adapters/db/migrations/env.py`
  - `src/openit/adapters/db/migrations/script.py.mako`
  - `src/openit/adapters/db/migrations/versions/0001_initial.py`
- Create: `tests/support/postgres.py`. 세션 범위 픽스처 `postgres_url`이고, 시험마다 빈 DB를 준다.
- Test: `tests/adapters/db/test_migrations.py`(`integration`)

**Interfaces:**
- Produces:
  - 표: 설계 §6.1과 15장이다.
    - `questionnaire_versions`
    - `sessions`: `processing_token`(UUID NULL), `processing_since`, `state` JSONB, `state_schema` INT 기본 1, `status`
    - `turns`: `a_input`·`a_output_raw`·`b_input`은 NULL 허용, `(session_id, seq)` 고유
    - `model_errors`: `session_state` JSONB, `created_at` 색인
    - 외래 키는 `ON DELETE CASCADE`다.
  - `alembic_config(database_url: str) -> alembic.config.Config`: `script_location`은 `importlib.resources`로 패키지 경로를 쓴다.
  - `async upgrade_to_head(database_url: str) -> None`: `asyncio.to_thread(command.upgrade, ...)`
  - `async is_at_head(database_url: str) -> bool`
  - `env.py`는 URL을 `Config`에서 받는다. 환경 변수를 읽지 않는다. 데이터 마이그레이션은 domain 타입을 import하지 않는다.

- [ ] **Step 1: 시험을 먼저 쓴다.**
  - `test_upgrade_creates_tables`
  - `test_downgrade_to_base_and_back`
  - `test_is_at_head_false_before_and_true_after_upgrade`
  - `test_migration_matches_metadata`: `alembic.autogenerate.compare_metadata`의 차이가 비어 있다.
  - `test_migration_scripts_are_packaged`: `importlib.resources`로 `versions/0001_initial.py`가 보인다.
- [ ] **Step 2: 실패를 확인한다.** `-m integration`으로 돌린다.
- [ ] **Step 3: 구현한다.**
- [ ] **Step 4: 통과를 확인한다.** 기본 다섯 검사에 더해 `uv run pytest -q -m integration tests/adapters/db/test_migrations.py`를 돌린다.
- [ ] **Step 5: 커밋한다.** `git commit -m "Add the database tables and packaged Alembic migrations"`

---

### Task 6: SQLAlchemy 저장소와 작업 단위

**Files:**
- Create: `src/openit/adapters/db/unit_of_work.py`
- Test: `tests/adapters/db/test_sql_uow.py`(`integration`). Task 4의 계약 시험 모음을 PostgreSQL로 돌린다.

**Interfaces:**
- Consumes: Task 4의 포트와 값 타입, Task 5의 표
- Produces: `SqlUnitOfWork(session_factory: async_sessionmaker[AsyncSession])`, `sql_uow_factory(engine: AsyncEngine) -> UnitOfWorkFactory`
  - 잠금 관련 메서드(`try_lock`, `refresh_lock`, `save_state`, `unlock`, `delete`)는 조건부 `update()`·`delete()`에 `.returning()`을 붙인 한 문장이다.
  - JSONB에는 새 `model_dump(mode="json")` 값을 넣는다.

- [ ] **Step 1: 시험을 먼저 쓴다.**
  - 계약 모음 전부를 PostgreSQL 매개변수로 돌린다.
  - `test_state_round_trips_through_jsonb`: 모든 필드를 채운 `SessionState`를 저장하고 읽으면 같다.
  - `test_concurrent_try_lock_has_one_winner`: 두 작업 단위가 동시에 잠그면 하나만 참이다.
- [ ] **Step 2: 실패를 확인한다.**
- [ ] **Step 3: 구현한다.**
- [ ] **Step 4: 통과를 확인한다.** `uv run pytest -q -m integration tests/adapters/db/test_sql_uow.py`
- [ ] **Step 5: 커밋한다.** `git commit -m "Implement the storage ports on PostgreSQL"`

---

### Task 7: 문진표 판 등록과 변경(`QuestionnaireService`)

**Files:**
- Create: `src/openit/application/errors.py`, `src/openit/application/questionnaires.py`
- Test: `tests/application/test_questionnaires.py`(메모리 작업 단위, 실제 국가건강검진 문진표와 그 변형본)

**Interfaces:**
- Consumes: Task 3의 `migrate_state`, Task 4의 포트
- Produces:
  - `errors.py`:
    - `SessionNotFound`, `SessionBusy`, `SessionNotActive`
    - `InvalidUtterance(reason: str)`
    - `QuestionnaireVersionConflict(url: str, version: str)`
    - `NoActiveQuestionnaire`
  - `ActiveQuestionnaire`(frozen dataclass): `version_id: int`, `read: ReadQuestionnaire`
  - `QuestionnaireService(uow_factory: UnitOfWorkFactory, reader: QuestionnaireReader, clock: Clock)`
    - `async activate(content: QuestionnaireContent) -> ActiveQuestionnaire`: 설계 15.4다.
      - 해시가 다르면 `QuestionnaireVersionConflict`다.
      - 같은 url이면 진행 중 문진마다 `replace_state(id, migrate_state(...), new_id, now)`를 부른다. `closing`은 새 판의 `phrase_book.closing()`이다.
      - 다른 url이면 진행 중 문진을 `status=CLOSED`로 `replace_state`한다.
      - 한 작업 단위, 한 커밋이다.
    - `active -> ActiveQuestionnaire`(속성): `activate` 전이면 `NoActiveQuestionnaire`다.
    - `async version(version_id: int) -> ReadQuestionnaire`: DB 사본을 읽고, 판마다 한 번만 읽어 둔다.

- [ ] **Step 1: 시험을 먼저 쓴다.**
  - `test_first_activation_registers_and_activates`
  - `test_same_version_same_hash_reactivates_old_version`
  - `test_same_version_different_hash_is_conflict`
  - `test_new_version_same_url_migrates_active_sessions`
  - `test_different_url_closes_active_sessions_only`: ENDED는 그대로다.
  - `test_closed_session_page_renders_from_stored_copy`: `version(old_id)`가 옛 판을 돌려준다.
  - `test_stored_version_read_once`
- [ ] **Step 2: 실패를 확인한다.**
- [ ] **Step 3: 구현한다.**
- [ ] **Step 4: 통과를 확인한다.**
- [ ] **Step 5: 커밋한다.** `git commit -m "Register the configured questionnaire version and apply version changes"`

---

### Task 8: 문진 유스케이스(`SessionService`)

**Files:**
- Create: `src/openit/application/sessions.py`
- Test: `tests/application/test_sessions.py`

**Interfaces:**
- Consumes: Task 7의 `QuestionnaireService`, `enablement`
- Produces (Pydantic 모델, frozen):
  - `SessionSummary(id: UUID, status: SessionStatus, questionnaire_title: str, questionnaire_version: str, last_reply: str | None, created_at: datetime, updated_at: datetime)`
  - `FieldView(key: str, value: SavedValue | None, display: str | None, blank_reason: str | None)`
  - `ItemView(id: str, text: str, applicability: Literal["enabled", "not_applicable", "parent_unanswered"], fields: list[FieldView])`
  - `QuestionnairePage(session_id: UUID, status: SessionStatus, items: list[ItemView])`. 상담원 말은 없다(Q15).
  - `Message(seq: int, utterance: str | None, reply: str, created_at: datetime)`
  - `SessionService(uow_factory, questionnaires: QuestionnaireService, clock: Clock, stale_lock_seconds: float = 300.0)`:
    - `async start(patient: PatientId) -> SessionSummary`: 활성 판으로 연다. 상태는 `SessionState(questionnaire_url=…, questionnaire_version=…)`, `turn_count=0`이다.
    - `async list(patient) -> list[SessionSummary]`
    - `async summary(patient, session_id) -> SessionSummary`
    - `async page(patient, session_id) -> QuestionnairePage`: 그 문진의 판으로 그린다. `display`는 값이 있을 때 `phrase_book.display`다.
    - `async messages(patient, session_id) -> list[Message]`
    - `async delete(patient, session_id) -> None`: 잠겨 있으면 `SessionBusy`다.
    - 남의 문진과 없는 문진은 `SessionNotFound`다.

- [ ] **Step 1: 시험을 먼저 쓴다.**
  - `test_start_opens_on_active_version`
  - `test_list_only_own_newest_first`
  - `test_foreign_session_not_found`
  - `test_page_orders_items_and_marks_applicability`: 적용됨, 해당 없음, 앞 문항 답 없음을 하나씩 만든다.
  - `test_page_shows_display_and_blank_reason`
  - `test_page_hides_fields_absent_from_version`
  - `test_messages_in_seq_order`
  - `test_delete_while_turn_running_is_busy`
  - `test_delete_removes_session`
- [ ] **Step 2: 실패를 확인한다.**
- [ ] **Step 3: 구현한다.**
- [ ] **Step 4: 통과를 확인한다.**
- [ ] **Step 5: 커밋한다.** `git commit -m "Add the session use cases and the questionnaire page view"`

---

### Task 9: 턴 유스케이스(`TurnService`)

**Files:**
- Create: `src/openit/application/events.py`, `src/openit/application/turns.py`
- Test: `tests/application/test_turns.py`. 메모리 작업 단위, `LocalTurnSlots`, 실제 국가건강검진 문진표를 쓴다. A·B는 `tests/domain/turn/fakes.py`·`scripts.py`의 가짜이거나, 지연을 주는 시험용 가짜다.

**Interfaces:**
- Consumes: `run_turn`, Task 4·7의 포트와 서비스, Task 2의 느린 응답(시험)
- Produces:
  - `events.py`:
    - `TurnErrorKind(StrEnum)`: `FailureKind`의 모든 값과 `INTERNAL = "internal"`, `CLIENT_DISCONNECTED = "client_disconnected"`
    - frozen dataclass: `Waiting()`, `Token(text: str)`, `Done(reply: str, status: SessionStatus)`, `Failed(kind: TurnErrorKind, counted: bool, retryable: bool, failure_streak: int, status: SessionStatus)`
    - `TurnEvent = Waiting | Token | Done | Failed`
  - `TurnTicket`(frozen dataclass): `session_id: UUID`, `patient: PatientId`, `token: UUID`, `utterance: str | None`, `state: SessionState`, `turn_count: int`
  - `TurnService(uow_factory, ports: Ports, slots: TurnSlots, clock: Clock, *, first_token_budget: float = 20.0, stale_lock_seconds: float = 300.0)`
    - `async begin(patient, session_id, utterance: str | None) -> TurnTicket`
      - 잠근 뒤 커밋한다.
      - 첫 턴 판정은 `state.last_reply is None`이다.
      - 말 규칙: 첫 턴은 `None`이어야 한다. 그 뒤에는 `len(utterance) <= 1000`이고 `utterance.strip() != ""`다. 어기면 `InvalidUtterance`다.
      - 실패하면 다시 읽어 `SessionNotFound`, `SessionBusy`, `SessionNotActive`로 나눈다.
    - `stream(ticket) -> AsyncIterator[TurnEvent]`: 설계 §7과 15.1·15.2·15.7을 따른다. 순서는 아래와 같다.
      1. `slots.try_acquire()`가 거짓이면 `Waiting`을 내고 `await slots.acquire()`
      2. `refresh_lock`. 거짓이면 `Failed(INTERNAL, counted=False, retryable=True, …)`
      3. 문맥 로그 `extra`에 `session_id`, `turn_seq=turn_count+1`
      4. `run_turn(state, utterance, ports, emit)`을 작업으로 돌린다. `emit`은 `asyncio.Queue.put_nowait`다.
      5. 첫 `token` 이벤트 전에는 자리를 얻은 때부터 `first_token_budget`을 잰다. 넘으면 작업을 취소하고 `Failed(NO_RESPONSE, counted=False, retryable=True)`다.
      6. `token`은 `Token`으로 낸다. `model_error`는 모은다.
      7. 끝나면 한 작업 단위에서 저장하고 해제한다.
         - 성공: `save_state(..., turn_count+1)`, `turns.add`, 기록 추가, 그리고 `Done`
         - 실패: `save_state(result.state, turn_count)`, 기록 추가, 그리고 `Failed(kind, counted, retryable=state.status is ACTIVE)`
         - `save_state`가 거짓이면 되돌리고 `Failed(INTERNAL, …)`
      8. 취소(환자 끊김)·20초 초과·예외: 상태는 그대로 두고 `unlock`과 모은 기록 저장을 `asyncio.shield`로 한다. 끊김은 `CancelledError`를 다시 낸다. 예외는 `logging.error(extra={"error_kind": f"internal:{type(e).__name__}"})`로 남기고 `Failed(INTERNAL, counted=False, retryable=True)`다.
      9. 모델 오류 행: `turn_seq = turn_count+1`, `session_state = ticket.state.model_dump(mode="json")`, `created_at = clock.now()`
      10. `finally`에서 `slots.release()`. B를 부르지 않고 끝난 성공 턴은 상담원 말 전체를 `Token` 하나로 낸 뒤 `Done`이다.

- [ ] **Step 1: 시험을 먼저 쓴다.**
  - `test_begin_locks_and_second_begin_is_busy`
  - `test_second_begin_while_waiting_is_busy`
  - `test_begin_unknown_or_foreign_is_not_found`
  - `test_begin_on_ended_or_closed_is_not_active`
  - `test_utterance_rules`: 첫 턴에 말, 이후 None, 빈 말, 공백만
  - `test_utterance_length_counts_characters`: 한글 1,000자 통과, 1,001자 거절
  - `test_stale_lock_is_taken_over`
  - `test_first_turn_streams_tokens_and_saves`: 턴 행 seq 1, `utterance` None, 잠금 풀림
  - `test_waiting_event_when_slot_busy`
  - `test_waiting_time_not_in_budget`: 예산보다 오래 자리를 막았다가 풀어도 성공한다.
  - `test_no_first_token_in_budget_is_uncounted_no_response`: 느린 A. 상태가 같고, 다시 불러 생긴 형식 위반 기록은 저장된다.
  - `test_counted_failure_saves_streak_and_record`: 턴 행이 없고, 오류 행에 `session_state`가 있다.
  - `test_third_counted_failure_aborts_and_not_retryable`
  - `test_client_disconnect_discards_turn`: 첫 `Token` 뒤 `aclose()`. 상태가 같고 잠금이 풀린다.
  - `test_internal_error_is_uncounted_and_logs_class_only`: 로그에 예외 메시지가 없다.
  - `test_lost_lock_discards_result`
- [ ] **Step 2: 실패를 확인한다.**
- [ ] **Step 3: 구현한다.**
- [ ] **Step 4: 통과를 확인한다.** 시간을 짧게 줄인 시험을 다섯 번 거듭 돌려 흔들리지 않는지 본다.
- [ ] **Step 5: 커밋한다.** `git commit -m "Run a turn with locking, the queue, the 20 s budget and one-transaction saves"`

---

### Task 10: 모델 오류 유스케이스(`ModelErrorService`)

**Files:**
- Create: `src/openit/application/model_errors.py`
- Test: `tests/application/test_model_errors.py`

**Interfaces:**
- Produces: `ModelErrorService(uow_factory, clock: Clock, retention_days: int = 180)`
  - `async list(session_id: UUID | None = None, since: datetime | None = None) -> list[StoredModelError]`
  - `async get(record_id: int) -> StoredModelError | None`
  - `async delete(record_id: int) -> bool`
  - `async delete_for_session(session_id: UUID) -> int`
  - `async purge() -> int`: `clock.now() - retention_days` 이전을 지운다.

- [ ] **Step 1: 시험을 먼저 쓴다.**
  - `test_purge_removes_only_older_than_retention`: 경계 바로 앞과 뒤
  - `test_list_filters`
  - `test_delete_and_delete_for_session`
- [ ] **Step 2~4:** 실패를 확인하고, 구현하고, 통과를 확인한다.
- [ ] **Step 5: 커밋한다.** `git commit -m "Add the model-error record use cases with 180-day retention"`

---

### Task 11: 설정, 로그, API 바탕(인증 이음매, 문제 상세, 요청 ID, 헬스)

**Files:**
- Modify: `pyproject.toml`
  - `uv add fastapi pydantic-settings structlog`, `uv add --dev httpx`
  - 금지 계약에 더한다.
- Create:
  - `src/openit/interfaces/settings.py`
  - `src/openit/interfaces/logging.py`
  - `src/openit/interfaces/api/__init__.py`
  - `src/openit/interfaces/api/auth.py`
  - `src/openit/interfaces/api/problems.py`
  - `src/openit/interfaces/api/request_id.py`
  - `src/openit/interfaces/api/health.py`
  - `src/openit/interfaces/api/app.py`: 이 작업에서는 `create_api`만
- Test: `tests/interfaces/test_settings.py`, `tests/interfaces/test_logging.py`, `tests/interfaces/api/test_base.py`

**Interfaces:**
- Produces:
  - `DatabaseSettings(BaseSettings)`: `database_url: str`. 설정은 `SettingsConfigDict(env_prefix="OPENIT_", env_file=".env", extra="ignore")`이다.
  - `AppSettings(DatabaseSettings)`: 설계 §5와 15.13의 값이다.
    - 필수: `questionnaire_dir: Path`, `prompts_dir: Path`, `vllm_a_url: str`, `vllm_b_url: str`
    - 기본값이 있는 것:
      - `vllm_a_model="openit-a"`, `vllm_b_model="openit-b"`
      - `a_max_model_len=5120`, `b_max_model_len=4096`
      - `after_first_token_seconds=30.0`, `first_token_budget_seconds=20.0`
      - `turn_concurrency=1`, `model_error_retention_days=180`, `stale_lock_seconds=300.0`
  - `configure_logging() -> None`:
    - structlog JSON 출력, `merge_contextvars`, 표준 `logging`을 `ProcessorFormatter`와 `ExtraAdder`로 받는다.
    - 허용 필드 밖의 `extra`는 버린다.
    - `uvicorn.access` 로거를 끈다.
  - `current_patient() -> PatientId`: 기본은 늘 401 문제 상세다.
  - `problem(status: int, title: str, detail: str) -> JSONResponse`(`application/problem+json`). application 오류의 처리기:
    - `SessionNotFound` → 404
    - `SessionBusy`·`SessionNotActive` → 409
    - `InvalidUtterance` → 422
    - `NoActiveQuestionnaire` → 503
  - `RequestIdMiddleware`: `X-Request-ID`가 `^[A-Za-z0-9._-]{1,64}$`면 그대로 쓰고, 아니면 `uuid4().hex`다. structlog 문맥에 묶고 응답 머리글로 돌려준다.
  - `Services`(dataclass): `sessions: SessionService`, `turns: TurnService`, `readiness: Callable[[], Awaitable[dict[str, bool]]]`
  - `create_api(services: Services | None = None, *, patient_dependency: Callable[..., Awaitable[PatientId]] | None = None, lifespan: Lifespan | None = None) -> FastAPI`
    - `services`가 없으면 lifespan이 `app.state.services`에 넣는다.
    - `/healthz`는 200 `{"status": "ok"}`다. `/readyz`는 `readiness()`가 모두 참이면 200, 아니면 503이고 본문에 항목별 결과가 있다.

- [ ] **Step 1: 시험을 먼저 쓴다.**
  - `test_settings_env_prefix_and_defaults`
  - `test_app_settings_missing_required_fails`
  - `test_database_settings_needs_only_url`
  - `test_log_line_is_json_with_allowed_fields_only`: `extra`에 넣은 환자 말 키가 출력에 없다.
  - `test_request_id_kept_or_replaced`
  - `test_default_patient_dependency_is_401_problem`
  - `test_healthz_ok_without_auth`
  - `test_readyz_503_names_failed_check`
  - `test_application_errors_map_to_problems`
- [ ] **Step 2~4:** 실패를 확인하고, 구현하고, 통과를 확인한다.
- [ ] **Step 5: 커밋한다.** `git commit -m "Add settings, JSON logs, and the API base: auth seam, problem details, request IDs, health"`

---

### Task 12: 문진·턴 API 경로

**Files:**
- Create: `src/openit/interfaces/api/sessions.py`, `src/openit/interfaces/api/turns.py`. `create_api`에 붙인다.
- Test: `tests/interfaces/api/test_sessions_api.py`, `tests/interfaces/api/test_turns_api.py`. `httpx.AsyncClient(transport=ASGITransport(app))`를 쓰고, 메모리 작업 단위와 가짜 포트, 실제 문진표로 만든 `Services`를 넣는다.

**Interfaces:**
- Consumes: Task 8·9·11
- Produces:
  - 경로: 설계 §8과 15.8이다.
    - `POST /api/v1/sessions` → 201
    - `GET /api/v1/sessions`
    - `GET /api/v1/sessions/{id}` → 요약
    - `GET /api/v1/sessions/{id}/questionnaire` → 페이지
    - `GET /api/v1/sessions/{id}/messages`
    - `DELETE /api/v1/sessions/{id}` → 204
    - `POST /api/v1/sessions/{id}/turns`
  - 턴 본문은 `TurnRequest(utterance: str | None = None)`다. 길이는 application이 본다. 경로는 `await turns.begin(...)`을 먼저 부르고, 오류는 문제 상세로 낸다. 그 뒤 `EventSourceResponse`로 `turns.stream(ticket)`을 `ServerSentEvent(event=<이름>, data=<JSON>)`으로 바꿔 낸다.
  - 이벤트 이름과 data:
    - `waiting`: `{}`
    - `token`: `{"text"}`
    - `done`: `{"reply", "status"}`
    - `error`: `{"kind", "counted", "retryable", "failure_streak", "status"}`

- [ ] **Step 1: 시험을 먼저 쓴다.**
  - `test_create_list_get_session`
  - `test_foreign_session_is_404_problem`
  - `test_questionnaire_page_has_items_and_no_reply`
  - `test_messages_after_two_turns`
  - `test_delete_204_then_404`
  - `test_turn_stream_event_names_and_data`: 첫 턴에 `token`이 하나 이상 있고, 마지막은 `done`이다.
  - `test_turn_busy_is_409_problem`
  - `test_turn_1001_chars_is_422`
  - `test_turn_on_ended_session_is_409`
  - `test_failed_turn_ends_with_error_event`
- [ ] **Step 2~4:** 실패를 확인하고, 구현하고, 통과를 확인한다.
- [ ] **Step 5: 커밋한다.** `git commit -m "Expose sessions and streamed turns over the public API"`

---

### Task 13: 앱 조립(`create_app`)

**Files:**
- Modify: `src/openit/interfaces/api/app.py`
- Test: `tests/interfaces/api/test_create_app.py`. 기본 시험은 가짜 조각으로 한다. `integration` 시험은 PostgreSQL 컨테이너와 가짜 OpenAI 서버를 쓴다.

**Interfaces:**
- Produces:
  - `create_app(settings: AppSettings, *, patient_dependency=None) -> FastAPI`. lifespan이 다음 순서로 조립한다.
    1. `configure_logging()`
    2. `create_async_engine(settings.database_url)`
    3. `is_at_head`가 거짓이면 시작을 거절한다. 오류는 `openit-admin db upgrade`를 안내한다.
    4. 문진표 폴더를 `QuestionnaireContent`로 읽고 `QuestionnaireService.activate`
    5. 지시문은 `load_system_prompts(settings.prompts_dir)`
    6. A·B마다 `AsyncOpenAI(base_url=…, api_key="EMPTY")`를 하나씩 만든다.
    7. `VllmInterpreter(…, build_a_schema(active.read.questionnaire), …, prompt_token_warning=a_max_model_len-800)`
    8. `TimedCounselor(VllmCounselor(…, prompt_token_warning=b_max_model_len-152), settings.after_first_token_seconds)`
    9. `Ports(...)`, `LocalTurnSlots(turn_concurrency)`, `SystemClock()`, 서비스들
    10. 작업 단위 하나로 `uow.sessions.clear_all_locks()`를 부르고 커밋한다.
    11. 정리 작업(시작할 때 한 번, 그 뒤 24시간마다 `ModelErrorService.purge`)
    12. `readiness`는 DB `SELECT 1`과 A·B `<url에서 /v1을 뗀 것>/health`를 확인한다.
    - 끝날 때 정리 작업을 취소하고, 두 클라이언트를 `aclose`하고, 엔진을 `dispose`한다.
  - `create_app_from_env() -> FastAPI`: `AppSettings()`로 만든다. `uvicorn --factory`가 쓴다.
  - `pyproject.toml` `[project.scripts]`는 Task 14가 더한다.

- [ ] **Step 1: 시험을 먼저 쓴다.**
  - `test_vllm_health_url_strips_v1`
  - `test_startup_refuses_db_behind_head`(`integration`)
  - `test_startup_activates_questionnaire_and_clears_locks`(`integration`)
  - `test_readyz_reports_vllm_down`(`integration`, 가짜 서버를 닫은 상태)
- [ ] **Step 2~4:** 실패를 확인하고, 구현하고, 통과를 확인한다. 기본 검사에 더해 `-m integration tests/interfaces/api/test_create_app.py`를 돌린다.
- [ ] **Step 5: 커밋한다.** `git commit -m "Compose the application at startup from settings"`

---

### Task 14: 운영자 명령 `openit-admin`

**Files:**
- Create: `src/openit/interfaces/admin.py`
- Modify: `pyproject.toml` `[project.scripts] openit-admin = "openit.interfaces.admin:main"`
- Test: `tests/interfaces/test_admin.py`(`integration`)

**Interfaces:**
- Produces: `main(argv: list[str] | None = None) -> int`. `argparse`를 쓰고 `DatabaseSettings`만 읽는다.
  - `errors list [--session UUID] [--since YYYY-MM-DD]`: 한 줄에 하나씩, id, 시각(KST), 문진 ID, 턴 순번, 종류
  - `errors show ID`: 기록 전체를 JSON으로 낸다. 시각은 KST다.
  - `errors delete ID`, `errors delete --session UUID`
  - `errors purge`
  - `db upgrade`
  - 종료 코드: 성공 0, 없는 ID 1, 인자 오류 2

- [ ] **Step 1: 시험을 먼저 쓴다.**
  - `test_db_upgrade_then_is_at_head`
  - `test_errors_list_show_delete`
  - `test_errors_since_is_kst_date`
  - `test_errors_purge_uses_retention`
  - `test_missing_id_exit_code_1`
  - `test_needs_only_database_url`: 다른 설정 없이 돈다.
- [ ] **Step 2~4:** 실패를 확인하고, 구현하고, 통과를 확인한다. `-m integration tests/interfaces/test_admin.py`를 돌린다.
- [ ] **Step 5: 커밋한다.** `git commit -m "Add the openit-admin operator command"`

---

### Task 15: 모델 없는 E2E와 문서 정리

**Files:**
- Create: `tests/e2e/test_model_free_flow.py`(`integration`). 실제 앱(`create_app`, 환자 의존성은 바꿔 넣음), PostgreSQL 컨테이너, 가짜 OpenAI 서버(A·B), 실제 문진표를 쓴다.
- Modify:
  - `CLAUDE.md` Commands: 컨테이너 시험 실행 줄, `openit-admin` 줄, 앱 실행 줄 `uv run uvicorn openit.interfaces.api.app:create_app_from_env --factory`
  - 전체 설계 §4: htmx SSE 문장을 4단계 설계 §3.2대로 고친다.
  - 전체 설계 §13: `migrations/` 위치를 고친다(4단계 설계 15.10).
- Create: `docs/adr/0008-turns-stream-over-post-sse.md`와 `docs/adr/0009-session-state-as-jsonb-snapshot.md`. 4단계 설계 §3.1·§3.2의 두 선택이다. 되돌리기 어렵고, 맥락 없이는 놀랍고, 실제로 갈라 고른 것이다. 기존 ADR 형식을 따른다.

**Interfaces:**
- Consumes: Task 1~14 전부

- [ ] **Step 1: 시험을 쓴다.**
  - `test_full_questionnaire_to_end`: 가짜 A가 문항마다 NEXT를 내는 대본으로, 첫 턴부터 END까지 API로 진행한다.
    - 마지막 `done`의 status는 `ended`다.
    - 문진표 페이지의 모든 적용 문항에 값이 있다.
    - 대화 수는 턴 수와 같다.
    - A 응답은 문진표 데이터로 만들고, 학습 행을 베끼지 않는다.
  - `test_restart_mid_turn_resumes_from_saved_state`:
    1. 느린 B로 턴 중간에 앱을 닫는다.
    2. 새 앱으로 다시 띄운다.
    3. 그 문진이 잠겨 있지 않고, 마지막으로 저장된 상태의 다음 턴을 받는다.
  - `test_new_version_continues_session`: 판만 올린 문진표 폴더로 다시 띄우면 진행 중 문진이 이어진다.
  - `test_other_questionnaire_closes_session`: url이 다른 폴더로 다시 띄우면 그 문진은 `closed`다. 페이지는 열리고, 턴은 409다.
  - `test_deleting_session_removes_its_records`
- [ ] **Step 2: 돌려 본다.** `-m integration tests/e2e/test_model_free_flow.py`. 이미 통과하면 그대로 기록하고, 실패하면 원인을 고친다. 고친 것은 보고서에 적는다.
- [ ] **Step 3: 문서를 고친다.**
- [ ] **Step 4: 다섯 검사와 이 단계의 컨테이너 시험 파일들을 하나씩 돌린다.**
- [ ] **Step 5: 커밋한다.** `git commit -m "Run the whole questionnaire over the API without models; update docs"`
