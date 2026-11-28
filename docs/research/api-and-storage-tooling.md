# API·저장소 도구 검증 노트 (openit 4단계용)

- 조사일: 2026-11-29. 아키텍처 설계 §6, §7, §10이 이미 정한 도구(FastAPI, PostgreSQL, SQLAlchemy 2 async + asyncpg, Alembic, structlog, Testcontainers, pydantic-settings)를 다시 정하지 않고, 사실만 검증했다.
- 환경: 저장소 밖 `/tmp/rs/`의 새 venv(Python 3.12). 모든 Python은 `-I`로 돌렸다. 실험 스크립트는 `/tmp/rs/app/a.py`, `/tmp/rs/mig/t.py`, `/tmp/rs/ps.py`에 있다. 이 PC의 Docker는 클라이언트·데몬 모두 28.5.1이고 데몬에 닿는다(실행: `docker info`의 `Server Version: 28.5.1`).
- 표기:
  - **(문서)** 공식 문서를 읽었다.
  - **(소스)** 설치한 패키지 소스나 GitHub 릴리스를 읽었다.
  - **(PyPI)** `https://pypi.org/pypi/<패키지>/json`의 메타데이터다.
  - **(실행)** 실제로 돌려서 확인했다.
  - **(미검증)** 확인하지 못했다.
- 출처 약칭:
  - `[FA-sse]` = https://fastapi.tiangolo.com/tutorial/server-sent-events/
  - `[FA-rel]` = https://github.com/fastapi/fastapi/releases/tag/0.135.0
  - `[SA-async]` = https://docs.sqlalchemy.org/en/21/orm/extensions/asyncio.html
  - `[SA-pg]` = https://docs.sqlalchemy.org/en/21/dialects/postgresql.html
  - `[SA-mut]` = https://docs.sqlalchemy.org/en/21/orm/extensions/mutable.html
  - `[AL-cmd]` = https://alembic.sqlalchemy.org/en/latest/api/commands.html
  - `[AL-cook]` = https://alembic.sqlalchemy.org/en/latest/cookbook.html
  - `[TC-pg]` = https://testcontainers-python.readthedocs.io/en/latest/modules/postgres/README.html
  - `[PS]` = https://docs.pydantic.dev/latest/concepts/pydantic_settings/
  - `[SL-ctx]` = https://www.structlog.org/en/stable/contextvars.html
  - `[PG-ver]` = https://www.postgresql.org/support/versioning/

## 0. 현재 버전 한눈에 (PyPI)

| 패키지 | 최신 | 공개일 | 비고 |
|---|---|---|---|
| fastapi | 0.165.0 | 2026-11-18 | `starlette>=1.6.0`(범위 지정, 고정 아님) |
| starlette | 1.10.0 | 2026-10-24 | 저장소 dev 의존성과 `uv tree`가 같은 1.10.0 (실행) |
| sse-starlette | 3.7.1 | 2026-11-22 | |
| sqlalchemy | 2.1.9 | 2026-11-16 | 2.1 계열이 현재 안정판 |
| asyncpg | 0.32.0 | 2026-10-06 | 분류자에 Python 3.12·3.13·3.14 |
| alembic | 1.20.1 | 2026-10-22 | |
| testcontainers | 4.15.0 | 2026-07-24 | |
| pydantic-settings | 2.16.3 | 2026-11-13 | pydantic 2.14.4와 같이 설치됨 (실행) |
| structlog | 26.1.0 | 2026-06-06 | |

- 위 표의 모든 버전은 `requires_python`이 3.12를 포함한다 (PyPI).
- 저장소 `pyproject.toml`에는 위 패키지가 아직 없다. `starlette>=1.10.0`, `uvicorn>=0.55.0`은 dev 그룹에 있다. 실험에서 uvicorn 0.55.0을 썼다 (실행).

## 1. FastAPI SSE

- FastAPI는 SSE를 **자체 기능으로 지원한다**. `fastapi.sse`에서 `EventSourceResponse`와 `ServerSentEvent`를 가져온다 [FA-sse] (문서).
- **0.135.0(2026-03-01)에서 추가되었다.** 릴리스 노트는 "Add support for Server Sent Events"(PR #15030)이고, 문서에도 "Added in FastAPI 0.135.0"이라고 적혀 있다 [FA-rel], [FA-sse] (문서). 현재 0.165.0에 `fastapi/sse.py`가 있다 (소스, 실행).
- 사용법: 경로 함수에서 `yield`하고 `response_class=EventSourceResponse`를 준다. `event`, `id`, `retry`, `comment` 필드가 필요하면 평문 대신 `ServerSentEvent`를 yield한다 [FA-sse] (문서).
- **GET뿐 아니라 어떤 HTTP 메서드든 된다.** 문서에 `@app.post("/chat/stream", response_class=EventSourceResponse)` 예가 있다 [FA-sse] (문서). 우리 문진 턴은 POST로 보내므로 이것이 맞는 형태다. 0.165.0에서 POST로 실제 스트림이 나오는 것을 확인했다 (실행).
- **핑:** 15초 동안 항목이 없으면 `: ping\n\n` 주석을 자동으로 보낸다. `fastapi/sse.py`의 `_PING_INTERVAL = 15.0`, `KEEPALIVE_COMMENT = b": ping\n\n"` (소스). 문서도 같은 내용이다 [FA-sse] (문서). 간격을 바꾸는 설정은 문서에 없고, 소스에서도 모듈 상수다 (소스).
- **헤더:** `Cache-Control: no-cache`와 `X-Accel-Buffering: no`를 자동으로 붙인다 [FA-sse] (문서), `fastapi/routing.py` (소스).
- **`Last-Event-ID`:** 자동 재개는 **없다**. 브라우저가 재연결할 때 마지막 `id`를 `Last-Event-ID` 헤더로 보내고, 경로 함수가 `last_event_id: Annotated[int | None, Header()]`로 직접 받아 이어 보내야 한다 [FA-sse] (문서). 설계가 재개를 지원하려면 이벤트 `id`를 우리가 매기고 저장해야 한다.
- **sse-starlette와 비교:**
  - sse-starlette 3.7.1은 2026-11-22에 공개되어 유지되고 있다 (PyPI). 저장소는 https://github.com/sysid/sse-starlette 이다.
  - 핑 간격(`ping`, 기본 15, 0이면 끔), 사용자 핑 메시지(`ping_message_factory`), 끊김 콜백(`client_close_handler_callable`), 전송 시간 초과, 정리 유예 시간 같은 **더 많은 조절 손잡이**가 있다 (`sse_starlette/sse.py`, 소스).
  - `Last-Event-ID`를 자동 처리하는 코드는 `sse.py`에서 찾지 못했다 (소스: `Last-Event` grep 결과 없음).
  - FastAPI 내장판은 의존성이 하나 줄고 응답 모델·직렬화가 FastAPI와 통합된다. 문서가 권장하는 경로이기도 하다 [FA-sse] (문서).
  - FastAPI 문서에 "sse-starlette를 쓰라"는 권고는 없다. 내장 지원이 있는 현재는 필요 없다 (문서).
- **FastAPI가 고정하는 Starlette:** 고정이 아니라 하한 `starlette>=1.6.0`이다 (PyPI `requires_dist`). 설치된 것은 1.10.0이다 (실행).
- 실제 `ServerSentEvent`의 `data`에 Pydantic 모델이나 dict를 주면 JSON으로 직렬화되어 나왔다 (실행: `data: {"i": 0}` / `id: 0`).

## 2. SSE 중 클라이언트 연결 끊김

- **FastAPI 내장 SSE에서는 제너레이터 안에 `asyncio.CancelledError`가 들어온다.** `request.is_disconnected()`를 폴링할 필요가 없다 (실행).
  - 실험: uvicorn 0.55.0 + fastapi 0.165.0에서 `POST /s`가 0.5초마다 이벤트를 내보내게 하고, `curl`을 2초 뒤에 끊었다. 서버를 끄기 전에 로그를 읽으니 `GEN CancelledError` 다음에 `GEN finally`가 찍혔다 (실행).
- 구조 (소스, `fastapi/routing.py`):
  - 생산자 태스크가 사용자 제너레이터를 돌리고, 메모리 스트림과 키프얼라이브 태스크가 응답 본문을 만든다. 둘은 요청 범위 `AsyncExitStack` 안의 태스크 그룹에 있다.
  - 끊김은 아래 Starlette·uvicorn 경로로 응답 전송이 취소되면서 이 태스크 그룹의 취소로 이어지고, 제너레이터가 멈춘 `await` 지점에 `CancelledError`가 들어온다.
- Starlette 1.10.0 `StreamingResponse.__call__` (소스, `starlette/responses.py`):
  - ASGI spec_version이 2.4 이상이면 `stream_response`를 직접 `await`하고, 전송 중 `OSError`가 나면 `ClientDisconnect`로 바꾼다.
  - 2.4 미만이면 `listen_for_disconnect`가 `http.disconnect` 메시지를 기다리다가 전송 태스크 그룹을 취소한다.
  - 어느 경로든 제너레이터 쪽에서 보이는 결과는 취소다.
- 결론: 턴 처리 코드가 SSE 제너레이터 안에서 모델 호출·DB 락을 잡고 있다면 **`finally`(또는 `except CancelledError: raise`)에서 락 해제와 정리를 해야 한다.** `CancelledError`를 삼키면 안 된다.
- **주의(설계 검토 필요):** 끊김으로 취소되는 것은 제너레이터 태스크다. 턴 큐(동시성 1)가 별도 워커 태스크에서 턴을 처리한다면, 클라이언트가 끊겨도 그 턴은 계속 돌아가 DB 커밋까지 가는 쪽이 자연스럽다. 제너레이터는 큐에서 결과를 읽기만 하게 두면 된다 (추론, 미검증).
- sse-starlette 쪽은 끊김 처리가 다르다. 3.x는 `listen_for_disconnect`를 계속 돌리고, `client_close_handler_callable` 콜백과 "협력적 종료"(제너레이터가 `CancelledError` 대신 종료 신호를 받음)·정리 유예 시간 옵션을 제공한다 (소스, `sse_starlette/sse.py` 모듈 설명).

## 3. SQLAlchemy 2 async와 asyncpg

- SQLAlchemy 최신은 **2.1.9**(2026-11-16)이다 (PyPI). 문서 경로도 `/en/21/`이다 [SA-async] (문서).
- `create_async_engine`, `async_sessionmaker`, `AsyncSession`은 `sqlalchemy.ext.asyncio`에 있다 [SA-async] (문서). `create_async_engine("postgresql+asyncpg://...")`, `async_sessionmaker(engine, expire_on_commit=False)`, `session.begin()` 비동기 컨텍스트로 돌려 확인했다 (실행).
- **`UPDATE ... WHERE ... RETURNING`이 async에서 된다.** `update(S).where(S.id == 1, S.locked.is_(False)).values(locked=True).returning(S.id)`를 `await session.execute(...)`로 실행하고 `scalar_one_or_none()`으로 읽었다 (실행).
  - 첫 호출은 `1`, 두 번째 호출은 `None`을 돌려주었다. 세션 락을 조건부 UPDATE로 잡는 설계가 그대로 동작한다 (실행, PostgreSQL 18.7).
  - 락을 못 잡은 경우는 예외가 아니라 `None`(행 0개)이다. 이 규칙은 저장소 포트의 계약으로 써 둘 만하다.
- async 엔진은 `greenlet`이 필요하다. `sqlalchemy[asyncio]` 추가 요소가 greenlet 3.5.6을 함께 설치했다 (실행).
- asyncpg 최신은 **0.32.0**(2026-10-06)이고 분류자에 Python 3.12, 3.13, 3.14가 있다 (PyPI). 이 venv(Python 3.12)에서 위 실험이 돌았다 (실행). Python 3.13은 분류자로만 확인했다 (PyPI, 미실행).
- Alembic·테스트가 쓰는 동기 드라이버가 따로 필요 없다. 아래 두 절의 실험은 asyncpg만으로 돌았다 (실행).

## 4. Alembic과 async

- Alembic 최신은 **1.20.1**(2026-10-22)이다 (PyPI).
- 공식 async 템플릿은 `alembic init -t async <디렉터리>`다. 1.20.1에 `templates/async`와 `templates/pyproject_async`가 들어 있다 (소스, 실행: `alembic init -t async`가 성공). 템플릿 `env.py`는 `async_engine_from_config(..., poolclass=pool.NullPool)`로 연결하고 `connection.run_sync(do_run_migrations)`를 부르며, 진입점에서 `asyncio.run(run_async_migrations())`를 쓴다 (소스, 생성된 `env.py`). 공식 쿡북에도 같은 패턴이 있다 [AL-cook] (문서).
- 프로그램에서 실행: `alembic.config.Config("alembic.ini")`를 만들고 `alembic.command.upgrade(cfg, "head")`를 부른다 [AL-cmd] (문서). 앱 시작 명령과 테스트가 이 경로를 쓸 수 있다.
- **함정(실행):** async 템플릿의 `env.py`가 `asyncio.run()`을 부르므로, **이미 이벤트 루프가 돌고 있는 곳(async 테스트, async 앱 시작 코드)에서 `command.upgrade`를 직접 부르면 `RuntimeError: asyncio.run() cannot be called from a running event loop`로 실패한다.**
  - 같은 실험에서 `await asyncio.to_thread(command.upgrade, cfg, "head")`는 성공했다 (실행).
  - 선택지: (a) `asyncio.to_thread`로 감싼다, (b) 마이그레이션을 루프 밖의 동기 코드(별도 CLI 명령, 동기 pytest 픽스처)에서 돌린다, (c) 루프 안에서 도는 `env.py`로 바꾸고 `connection`을 `cfg.attributes`로 넘긴다(쿡북 방식, 이 노트에서는 미실행).
- URL 주입: 템플릿은 `alembic.ini`의 `sqlalchemy.url`을 읽는다. 환경 변수 값을 쓰려면 `env.py`에서 `config.set_main_option("sqlalchemy.url", ...)`을 하거나 `Config` 객체에서 같은 호출을 한다. 외부 값은 설정·환경 변수로만 받는다는 저장소 규칙 때문에 `alembic.ini`에 URL을 적지 않는다. `set_main_option`으로 URL을 넣고 업그레이드가 성공했다 (실행).
- 반복해서 쓸 수 있는 형태: `alembic.ini`는 `script_location = %(here)s/alembic`이다 (소스, 생성 파일). 패키지 안에 두려면 `Config`를 코드로 만들고 `script_location`을 `set_main_option`으로 지정한다 (추론, 미실행).

## 5. Testcontainers

- 최신은 **testcontainers 4.15.0**(2026-07-24)이다 (PyPI).
- **모듈 경로가 바뀌었다.** `testcontainers.postgres`는 있지만 import하면 `DeprecationWarning: testcontainers.postgres is deprecated, use testcontainers.community.postgres instead`가 난다 (소스, `testcontainers/postgres.py`). 새 코드는 `from testcontainers.community.postgres import PostgresContainer`를 쓴다 (실행). 저장소는 `-W error`류 경고 설정은 없지만 `--strict-config`가 켜져 있으니 새 경로를 쓰는 편이 안전하다.
- asyncpg URL: `PostgresContainer("postgres:18", driver="asyncpg")`로 만들고 `get_connection_url()`을 부르면 `postgresql+asyncpg://test:test@host:port/test` 형태가 나온다 (실행). 생성자 `driver` 기본값은 `psycopg2`이므로 반드시 지정한다 (소스, `testcontainers/community/postgres/__init__.py`). `driver=None`이면 드라이버 없는 URL이다 (소스).
- 준비 대기는 컨테이너 안에서 `psql ... select version()`을 실행하는 방식이라 호스트에 psycopg2가 필요 없다 (소스, `_connect`). `testcontainers[postgres]` 추가 요소가 따로 의존성을 끌어오지 않는다 (소스: 메타데이터에 `Provides-Extra: postgres`만 있고 `Requires-Dist`가 없음).
- **Docker가 필요하다.** 이 PC에서 `docker info`가 Server Version 28.5.1을 보여 데몬에 닿는다 (실행). 이 PC에서 `PostgresContainer`가 실제로 떠서 위 3·4·8절 실험이 돌았다 (실행).
- 이미지 태그: PostgreSQL 공식 이미지에서 **19.0이 2026-11-19에 나왔다**(10일 전) [PG-ver] (문서). 지원 중인 주 버전은 19(19.0), 18(18.7), 17(17.12), 16(16.16)이고 Docker Hub의 `postgres:19`, `postgres:18`, `postgres:17`, `postgres:16` 태그가 모두 2026-11-21~23에 갱신되었다 (Docker Hub API). 실험은 `postgres:18`(18.7, Debian)로 돌렸다 (실행).
- 앱 배포와 테스트가 **같은 주 버전 태그**를 쓰게 한다. 환경 변수 하나(예: `OPENIT_TEST_PG_IMAGE`)로 빼 두면 올릴 때 한 곳만 바꾸면 된다(저장소 규칙: 외부 위치는 설정으로).

## 6. pydantic-settings

- 최신은 **2.16.3**(2026-11-13)이다 (PyPI). pydantic 2.14.4와 함께 동작했다 (실행).
- 접두사·`.env`·중첩: `SettingsConfigDict(env_prefix="OPENIT_", env_nested_delimiter="__", env_file=".env", extra="ignore")` [PS] (문서)로 다음을 확인했다 (실행).
  - `OPENIT_DB__URL`, `OPENIT_DB__POOL_SIZE`가 중첩 모델 `db: Db`의 `url`, `pool_size`로 들어갔다.
  - `.env`의 `OPENIT_NAME=fromdot`가 읽혔다.
  - **환경 변수가 `.env`보다 우선한다.** `.env`에 `OPENIT_DEBUG=false`, 환경 변수에 `true`일 때 결과는 `true`였다.
  - `env_file`의 `.env`는 **프로세스 작업 디렉터리 기준 상대 경로**다. `-I`로 돌려도 읽혔다. 서비스 쪽은 작업 디렉터리에 의존하므로 컨테이너에서는 환경 변수로만 주고 `.env`는 개발용으로 둔다.
- `extra="ignore"`를 주지 않으면 `.env`에 이 접두사로 시작하지만 모델에 없는 키가 있을 때 오류가 난다 [PS] (문서, 이 동작은 이 노트에서 따로 돌려 보지 않음).
- FastAPI 패키지의 `standard` 추가 요소가 `pydantic-settings`를 끌어온다 (PyPI `requires_dist`). 우리는 `standard`를 쓰지 않고 필요한 것만 직접 고르는 편이 의존성이 작다.

## 7. structlog

- 최신은 **26.1.0**(2026-06-06)이다 (PyPI).
- JSON과 contextvars 표준 구성 [SL-ctx] (문서): 프로세서 목록 맨 앞에 `structlog.contextvars.merge_contextvars`, 끝에 `structlog.processors.JSONRenderer()`를 둔다. 요청 처리 시작 때 `bind_contextvars(request_id=..., session_id=..., turn=...)`, 끝에 `clear_contextvars()`를 부른다.
- 실제 출력 (실행): `{"ms": 12, "event": "turn_done", "session_id": "s1", "request_id": "r1", "turn": 3, "level": "info", "timestamp": "2026-11-28T17:57:01.402447Z"}`. 프로세서는 `merge_contextvars`, `add_log_level`, `TimeStamper(fmt="iso", utc=True)`, `format_exc_info`, `JSONRenderer`였다.
- 값이 요청마다 섞이지 않게 하려면 요청 시작에 `clear_contextvars()`를 불러야 한다. `contextvars`는 태스크가 만들어질 때의 컨텍스트 복사본을 쓰므로, 턴 큐 워커 태스크가 먼저 만들어져 있다면 요청 쪽에서 바인딩한 값이 워커에 보이지 않는다. 워커 안에서 세션 ID와 턴 번호를 다시 바인딩해야 한다 (추론: asyncio 태스크의 컨텍스트 복사 규칙, 미실행).
- 로그에 환자 발화·모델 출력을 넣을지는 설계 쪽 결정이다. 이 노트는 필드 이름만 다룬다.

## 8. JSONB

- 타입: `from sqlalchemy.dialects.postgresql import JSONB`, `Mapped[dict] = mapped_column(JSONB)` [SA-pg] (문서). `JSONB`로 Pydantic `model_dump(mode="json")` 결과를 넣고 읽어 오는 왕복이 동작했다 (실행).
- **변경 추적 함정:** 일반 `JSONB` 컬럼은 **제자리 변경을 추적하지 않는다.** `obj.state["a"] = 99`를 하고 커밋하면 DB에는 반영되지 않는다 (실행: 다시 읽은 값이 `{'a': 1, 'b': []}`). 같은 문서가 `sqlalchemy.ext.mutable`로 추적하는 방법을 설명한다 [SA-mut] (문서).
- 통째 교체는 된다. `obj.state = {**obj.state, "a": 99}`는 반영되었다 (실행: `{'a': 99, 'b': []}`).
- 우리 쓰임(상태를 Pydantic 모델로 들고 있다가 `model_dump(mode="json")`로 통째로 저장)이라면 **항상 새 dict를 대입**하는 규칙이 가장 단순하고, `MutableDict`는 필요 없다. 저장소 어댑터 한 곳에서만 대입하도록 하고, 제자리 변경은 하지 않는다.
- `mode="json"`이 필요한 이유: `mode="python"`은 `datetime`, `Enum` 등을 파이썬 객체로 남겨 JSON 직렬화에서 실패한다 (추론: Pydantic 동작, 이 노트에서는 미실행). `mode="json"`은 이미 JSON 호환 값이어서 드라이버 직렬화 단계에서 안전하다.
- 읽을 때는 `Model.model_validate(row.state)`로 되돌린다. JSONB는 키 순서와 중복 키를 보존하지 않는다 [SA-pg] (문서, PostgreSQL 일반 동작). 순서가 의미 있는 데이터는 배열로 저장한다.

## 9. 놀란 점

- FastAPI에 SSE가 내장되어 있다(0.135.0부터). `sse-starlette`는 필요 없다.
- `testcontainers.postgres`는 폐기 경고 대상이고 새 경로는 `testcontainers.community.postgres`다.
- 공식 async Alembic 템플릿을 async 코드 안에서 직접 호출하면 실패한다(`asyncio.run` 중첩). 스레드로 돌리거나 루프 밖에서 돌린다.
- PostgreSQL 19.0이 열흘 전(2026-11-19)에 나왔다. 가장 최신 주 버전이 이제 19다.
- SQLAlchemy는 2.1 계열이 안정판이다.

## 권장

- 고정할 하한(`pyproject.toml` 주 의존성, 이 날짜 기준):
  - `fastapi>=0.165,<1` (SSE는 0.135.0 이상이면 된다)
  - `sqlalchemy[asyncio]>=2.1.9,<3`
  - `asyncpg>=0.32,<1`
  - `alembic>=1.20.1,<2`
  - `pydantic-settings>=2.16.3,<3`
  - `structlog>=26.1,<27`
- dev 그룹: `testcontainers>=4.15,<5`. starlette(1.10.0)와 uvicorn(0.55.0)은 이미 있다. 앱 실행용으로 uvicorn도 주 의존성으로 올린다(설계 쪽 결정).
- **SSE는 FastAPI 내장**(`fastapi.sse.EventSourceResponse`, `ServerSentEvent`)을 쓴다. 턴 요청은 POST로 둔다. `sse-starlette`는 넣지 않는다. 15초 핑은 내장 값을 쓴다.
- 재연결 재개가 필요하면 `Last-Event-ID`는 우리가 `Header()`로 받아 처리한다. 자동 재개는 없다.
- 끊김은 `CancelledError`로 온다. 제너레이터에서 `finally`로 정리하고 `CancelledError`를 삼키지 않는다. 턴 처리가 클라이언트 끊김과 독립적으로 끝까지 가야 하는지는 설계에서 정한다.
- 테스트 이미지는 **`postgres:18`**(18.7 확인)로 고정하고, 앱 배포 이미지도 같은 주 버전으로 맞춘다. 19.0은 출시 열흘째라 18에서 시작한다. 태그는 환경 변수 하나로 뺀다.
- 테스트 컨테이너: `from testcontainers.community.postgres import PostgresContainer`, `PostgresContainer("postgres:18", driver="asyncpg")`. 통합 테스트는 `-m integration` 표시를 붙이고 한 번에 하나씩 돌린다.
- Alembic은 `alembic init -t async`로 시작하고, `env.py`가 URL을 설정(`OPENIT_` 환경 변수)에서 읽게 한다. 프로그램 실행은 루프 밖(동기 픽스처, CLI 명령)이나 `asyncio.to_thread(command.upgrade, cfg, "head")`로만 한다.
- 세션 락은 `update(...).where(id==..., locked.is_(False)).values(...).returning(...)` 후 `scalar_one_or_none()`이 `None`이면 실패로 처리한다. 계약으로 문서화한다.
- JSONB는 `Mapped[dict]` + `JSONB`로 두고, Pydantic 상태는 `model_dump(mode="json")`한 새 dict를 **통째로 대입**한다. `MutableDict`는 쓰지 않는다.
- 설정은 `SettingsConfigDict(env_prefix="OPENIT_", env_nested_delimiter="__", extra="ignore")`로 하고, `.env`는 개발용에만 쓴다. 환경 변수가 `.env`보다 우선한다.
- structlog는 `merge_contextvars` + `JSONRenderer` 구성으로 두고, 요청 시작에 `clear_contextvars()`를 부른다. 턴 큐 워커 안에서 `session_id`, `turn`을 다시 바인딩한다.
- 새 외부 I/O 라이브러리(fastapi, sqlalchemy, asyncpg, alembic, structlog, pydantic-settings 등)는 추가하는 같은 커밋에서 import-linter의 `openit.domain` 금지 계약에 넣는다.
