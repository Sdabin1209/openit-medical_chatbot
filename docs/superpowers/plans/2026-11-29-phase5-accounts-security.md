# 5단계 계정과 보안 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 4단계의 "늘 401" 이음매를 Keycloak 계정으로 바꾼다. 승인된 환자만 문진하고, 승인을 회수하면 웹과 API 키가 바로 막힌다. 환자는 API 키를 다룬다. ASVS 5.0.0 L2 점검표와 6.3.3 예외를 문서로 남긴다.

**Architecture:**
- **domain:** `IdentityProvider` 포트, 웹 세션·API 키 저장소 포트, 값 타입을 둔다.
- **adapters:**
  - Keycloak 어댑터(httpx)
  - SQL 저장소(마이그레이션 0002)
- **application:** 유스케이스 `AuthService`와 `ApiKeyService`를 둔다.
- **interfaces:**
  - 세 가지 FastAPI 의존성(`api_patient`, `web_patient`, `web_session_optional`)
  - `/auth/*` 로그인 경로(Authlib, 서버 쪽 로그인 캐시)
  - `/account/*` 경로
  - CSRF, 속도 제한(`limits`), `no-store`
- **deploy:** Keycloak 설정은 `deploy/keycloak/`의 realm JSON에 데이터로 둔다.

**Tech Stack:** Keycloak 26.8.2(`quay.io/keycloak/keycloak:26.8.2`), Authlib 1.9, httpx, itsdangerous(Starlette `SessionMiddleware`), limits, cachetools, testcontainers `community.keycloak`(+ python-keycloak, requests: 시험만)

**Spec:** `docs/superpowers/specs/2026-11-29-phase5-accounts-security-design.md`(16장, 15장이 앞 장보다 우선). 근거는 아래와 같다.
- `docs/research/keycloak-and-auth.md`: 실측
- `docs/research/asvs-5-l2-checklist.md`: 원문 분류
- `NoneCommit/requirements.md`: §2, §3, §9, §10, Q16, Q23, Q42, Q71, Q83, Q84, Q85

## Global Constraints

- **커밋:**
  - 커밋을 고쳐 쓰지 않는다. 메시지 끝에 `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`을 붙인다. 브랜치는 `phase5-accounts-security`다.
  - 커밋마다 `uv run pytest -q`, `uv run mypy`, `uv run ruff check .`, `uv run ruff format --check .`, `uv run lint-imports`가 통과해야 한다.
  - 컨테이너 시험(`-m integration`)은 그 작업의 파일을 하나씩 따로 돌린다.
- **도구:**
  - 실행: `authlib>=1.9.10`, `itsdangerous`, `limits`, `cachetools`. httpx는 이미 실행 의존성이다.
  - 개발: `python-keycloak`, `requests`(testcontainers Keycloak이 요구)
  - slowapi는 쓰지 않는다(설계 15.3).
- **import 계약:**
  - domain·application 금지 계약에 `authlib`, `itsdangerous`, `limits`, `cachetools`를 더한다.
  - 새 router 모듈은 router 계약에 넣는다.
  - Keycloak 어댑터는 `openit.adapters.keycloak`에 둔다.
- **시험 Keycloak:**
  - `testcontainers.community.keycloak.KeycloakContainer`를 쓴다. 이미지는 `os.environ.get("OPENIT_TEST_KEYCLOAK_IMAGE", "quay.io/keycloak/keycloak:26.8.2")`다.
  - realm은 `deploy/keycloak/openit-realm.json`을 가져온다.
  - Docker에 닿지 않을 때만 건너뛴다.
- **비밀값:** 설정의 비밀값은 모두 `SecretStr`다. 로그, 문제 상세, 오류 메시지에 토큰, 비밀값, sub, 아이디를 넣지 않는다(R §9, 4단계 R13·R19).
- **인증 실패 로그:** `error_kind`로 남긴다. 값은 `auth:no_credentials`, `auth:inactive`, `auth:unknown_session`, `auth:session_expired`, `auth:unknown_key`, `auth:not_approved`, `auth:csrf`, `auth:rate_limited`, `auth:idp_unavailable`, `auth:callback`이다. 콜백 실패에 원인 예외가 있으면 `auth:callback:<예외 클래스>`다(판정 R18). 앱이 거절한 요청은 `refused:not_found`, `refused:invalid_input`, `refused:key_limit`이다(판정 R21).
- **응답:**
  - 401 "로그인이 필요함"이다. 세션 쿠키가 있으면 지운다.
  - 403 "승인되지 않음"이다. 승인 대기와 회수를 구분하지 않는다.
  - 429는 `Retry-After`를 붙인다. 503은 "인증 서버 응답 없음"이다.
  - 모두 문제 상세다.
- **쿠키:**
  - 세션 쿠키는 `__Host-openit_session`(32바이트 난수, `Secure`, `HttpOnly`, `SameSite=Lax`, `Path=/`)이다. DB에는 SHA-256 해시만 둔다.
  - 로그인 중 쿠키는 `__Host-openit_login`(`https_only`, 600초, lax)이다.
- **수명:** 웹 세션은 비활동 30분, 최대 12시간이다. Keycloak SSO idle 30분, max 12시간, 액세스 토큰 5분.
- **경로별 자격 증명(설계 15.1):**
  - `/api/v1/*`는 Bearer만 받는다.
  - `/account/*`는 웹 세션만 받는다. 상태를 바꾸는 요청은 CSRF를 확인한다.
  - `/auth/logout`은 `web_session_optional`과 CSRF로 받는다.
  - `/healthz`·`/readyz`는 인증하지 않는다.

## Review Focus

1. **세션 도중 승인을 회수당한 환자:** 웹과 API 키 모두 다음 요청이 바로 403이다. → Task 7 `test_role_removal_blocks_web_and_key_at_once`
2. **state가 다르거나 이미 쓴 콜백:** 400이고 세션이 생기지 않는다. → Task 10 `test_callback_state_mismatch_or_replay_is_400`
3. **`next=//evil.example`이나 `next=https://…`:** 무시하고 `/`로 간다. → Task 10 `test_next_rejects_external_targets`
4. **쿠키로 인증한 POST에 CSRF 토큰이 없음:** 403이다. Bearer POST에는 필요 없다. → Task 8 `test_cookie_post_needs_csrf_bearer_does_not`
5. **Keycloak이 응답하지 않음:** 503이다. 200이나 500이 아니다(열어 주지 않음). → Task 8 `test_idp_down_is_503_fail_closed`

---

### Task 1: 4단계에서 넘긴 수정(O1, N1, N2)

**Files:**
- Modify: `src/openit/interfaces/serve.py`, `tests/interfaces/test_serve.py`
- Modify: `tests/interfaces/api/test_real_disconnect.py`
- Modify: `docs/superpowers/specs/2026-11-29-phase4-api-storage-design.md` §15.16

**Interfaces:**
- Produces: `serve.main()`이 uvicorn을 띄우기 전에 `AppSettings()`를 만들어 본다. `ValidationError`면 문제가 있는 `OPENIT_<필드>` 이름만 stderr에 내고 2를 돌려준다. 값과 역추적은 내지 않는다.

- [ ] **Step 1: 시험을 먼저 쓴다.**
  - `test_serve_with_bad_settings_prints_names_only`: `OPENIT_DATABASE_URL=postgresql+asyncpg://u:SECRETPW@h/db`에 필수 값 하나가 빠진 상태다.
    - 종료 코드가 2다.
    - 출력에 빠진 이름이 있다.
    - 출력에 `SECRETPW`와 `Traceback`이 없다.
  - N1: GC 차단 장치를 시험 본문(또는 `serving()`) 안에서 설치한다. 요청 시점에 설치돼 있는지 확인하는 단언을 더한다.
    - 고친 뒤 옛 경로(`aclosing` 없음)로 돌리면 실패하는지 한 번 확인하고 보고서에 적는다. `-p no:logging`으로도 확인한다.
- [ ] **Step 2: 실패를 확인한다.**
- [ ] **Step 3: 구현한다.** N2는 §15.16에 `startup failed`(`error_kind=startup:<클래스>`) 줄을 적는다.
- [ ] **Step 4: 통과를 확인한다.**
- [ ] **Step 5: 커밋한다.** `git commit -m "Keep settings values out of serve errors; make the disconnect guard real"`

---

### Task 2: 신원 포트, 값 타입, 웹 세션·API 키 저장소(메모리)

**Files:**
- Modify: `src/openit/domain/types.py`, `src/openit/domain/ports.py`
- Modify: `tests/support/memory_uow.py`, `tests/support/uow_contract.py`
- Create: `tests/support/fake_identity.py`
- Test: `tests/adapters/test_memory_uow.py`(계약 모음이 새 시험을 가져온다), `tests/support/test_fake_identity.py`

**Interfaces:**
- Produces (domain `types.py`, 모두 `_Frozen`):
  - `Introspection(active: bool, sub: str | None = None, client_id: str | None = None, roles: frozenset[str] = frozenset())`
  - `UserStatus(enabled: bool, roles: frozenset[str])`
  - `Tokens(access_token: str, refresh_token: str, id_token: str | None, access_expires_at: datetime)`
  - `CreatedClient(client_id: str, client_uuid: str, secret: str)`
  - `StoredWebSession(id_hash: str, sub: str, tokens: Tokens, csrf_token: str, created_at: datetime, last_seen_at: datetime)`
  - `StoredApiKey(client_id: str, client_uuid: str, owner_sub: str, label: str, created_at: datetime)`
- Produces (domain `ports.py`):
  - `IdentityProviderError(Exception)`: 닿지 않음 또는 5xx다.
  - `IdentityProvider`(Protocol, 모두 async):
    - `introspect(token) -> Introspection`
    - `user_status(sub) -> UserStatus | None`: 사용자가 없으면 None이다.
    - `create_key_client(owner_sub: str, label: str) -> CreatedClient`
    - `delete_client(client_uuid: str) -> None`: 없으면 성공이다.
    - `list_key_clients() -> list[tuple[str, str]]`: `key-` 접두사인 (client_id, client_uuid)다.
    - `refresh(refresh_token: str) -> Tokens | None`: 거절되면 None이다.
    - `end_session(refresh_token: str) -> None`
    - `ping() -> bool`
  - `WebSessionRepository`:
    - `add(s) -> None`
    - `get(id_hash) -> StoredWebSession | None`
    - `update_tokens(id_hash, tokens, now) -> None`
    - `touch(id_hash, now) -> None`
    - `delete(id_hash) -> bool`
    - `purge(idle_before: datetime, created_before: datetime) -> int`: 둘 중 하나라도 넘은 행을 지운다.
  - `ApiKeyRepository`:
    - `add_if_under_limit(key: StoredApiKey, limit: int) -> bool`
    - `get(client_id) -> StoredApiKey | None`
    - `list_for(owner_sub) -> list[StoredApiKey]`: `created_at` 순이다.
    - `delete(client_id) -> bool`
    - `all() -> list[StoredApiKey]`
  - `UnitOfWork`에 `web_sessions`, `api_keys` 속성을 더한다.
- Produces (tests/support):
  - `FakeIdentityProvider`: 메모리 사용자·client·토큰. 시험이 사용자 추가, 역할 부여·회수, 비활성화, 토큰 발급, "닿지 않음" 켜기를 할 수 있다.
  - 메모리 작업 단위에 두 저장소를 더한다.

- [ ] **Step 1: 시험을 먼저 쓴다.** 계약 시험(`test_contract_*`):
  - `web_session_roundtrip_touch_update_delete`
  - `web_session_purge_by_idle_and_age`
  - `api_key_limit`: 한도에서 거짓, 다른 주인은 따로 센다
  - `api_key_get_list_delete_all`

  가짜 신원 시험:
  - `test_fake_identity_revocation_and_disable`
  - `test_fake_identity_unreachable_raises`
- [ ] **Step 2~4:** 실패를 확인하고, 구현하고, 통과를 확인한다.
- [ ] **Step 5: 커밋한다.** `git commit -m "Add the identity port, session and API-key storage ports, and in-memory fakes"`

---

### Task 3: 마이그레이션 0002와 SQL 저장소

**Files:**
- Modify: `src/openit/adapters/db/tables.py`, `src/openit/adapters/db/unit_of_work.py`
- Create: `src/openit/adapters/db/migrations/versions/0002_accounts.py`
- Test: `tests/adapters/db/test_sql_uow.py`(계약 모음이 자동으로 늘어남), `tests/adapters/db/test_migrations.py`

**Interfaces:**
- Produces:
  - 표 `web_sessions`: `id_hash` 기본 키, `sub` 색인, 토큰 셋, `access_expires_at`, `csrf_token`, `created_at`, `last_seen_at`
  - 표 `api_keys`: `client_id` 기본 키, `client_uuid`, `owner_sub` 색인, `label`, `created_at`
  - `add_if_under_limit`는 `pg_advisory_xact_lock(hashtext(owner_sub))` 안에서 세고 넣는다.

- [ ] **Step 1: 시험을 먼저 쓴다.**
  - 계약 모음 전체를 PostgreSQL로 돌린다.
  - `test_concurrent_api_key_issue_respects_limit`: 동시에 여섯 개를 넣으면 다섯만 참이다.
  - `test_upgrade_creates_0002_tables`
  - `test_migration_matches_metadata`(기존)
- [ ] **Step 2~4:** 실패를 확인하고, 구현하고, 통과를 확인한다. `-m integration`으로 두 파일을 돌린다.
- [ ] **Step 5: 커밋한다.** `git commit -m "Store web sessions and API keys in PostgreSQL"`

---

### Task 4: `AuthService`

**Files:**
- Modify: `src/openit/application/errors.py`
- Create: `src/openit/application/auth.py`
- Test: `tests/application/test_auth.py`(메모리 작업 단위, `FakeIdentityProvider`, 고정 시계)

**Interfaces:**
- Produces:
  - 오류:
    - `NotAuthenticated(reason: str)`: reason은 `no_credentials`, `inactive`, `unknown_session`, `session_expired`, `unknown_key` 가운데 하나다.
    - `NotApproved`, `CsrfMismatch`, `IdentityUnavailable`
    - `RateLimited(retry_after: int)`, `ApiKeyLimitReached`, `ApiKeyNotFound`
  - `WebIdentity`(frozen): `patient: PatientId`, `csrf_token: str`
  - `NewSession`(frozen): `session_id: str`(쿠키 값), `csrf_token: str`
  - `AuthService(uow_factory, idp: IdentityProvider, clock: Clock, *, patient_role: str = "patient", idle: timedelta = timedelta(minutes=30), max_age: timedelta = timedelta(hours=12))`:
    - `async authenticate_bearer(token: str) -> PatientId`: 설계 §6 1번과 15.10이다.
      - introspect가 비활성이면 `NotAuthenticated("inactive")`다.
      - `client_id`가 표에 없으면 `unknown_key`다.
      - 주인이 없거나 비활성이면 `inactive`다.
      - 주인에게 역할이 없으면 `NotApproved`다.
    - `async authenticate_session(session_id: str) -> WebIdentity`: 설계 §6 2번이다.
      1. 해시로 찾는다. 없으면 `unknown_session`이다.
      2. idle이나 max를 넘었으면 행을 지우고 `session_expired`다.
      3. 액세스 토큰이 끝났으면 refresh한다. None이면 행을 지우고 `inactive`다.
      4. introspect가 비활성이면 행을 지우고 `inactive`다. 역할이 없으면 `NotApproved`다.
      5. `touch`한다.
    - `async session_for_logout(session_id: str) -> StoredWebSession | None`: 승인을 보지 않는다.
    - `async start_session(tokens: Tokens, sub: str, replace_session_id: str | None) -> NewSession`
      - `secrets.token_urlsafe(32)` 세션 ID와 CSRF 토큰을 만든다.
      - `replace_session_id`가 있으면 그 행을 먼저 지운다(ASVS 7.2.4).
    - `async end_session(session_id: str) -> None`: `idp.end_session`을 부른다. 실패해도 행은 지운다.
    - `@staticmethod verify_csrf(expected: str, given: str | None) -> None`: `hmac.compare_digest`다. 다르면 `CsrfMismatch`다.
    - `async purge_sessions() -> int`
  - `IdentityProviderError`는 모두 `IdentityUnavailable`로 바꾼다.

- [ ] **Step 1: 시험을 먼저 쓴다.**
  - `test_bearer_paths`: 통과, 비활성, 모르는 키, 주인 없음, 주인 비활성, 주인 회수
  - `test_session_paths`: 통과, 모르는 세션, idle 초과, max 초과, 토큰 갱신 성공·거절, introspect 비활성, 회수
  - `test_new_login_replaces_old_session`
  - `test_end_session_deletes_even_if_idp_fails`
  - `test_verify_csrf_constant_time_mismatch`
  - `test_idp_error_is_identity_unavailable`
  - `test_session_id_stored_as_hash_only`
- [ ] **Step 2~4:** 실패를 확인하고, 구현하고, 통과를 확인한다.
- [ ] **Step 5: 커밋한다.** `git commit -m "Authenticate bearer tokens and web sessions against live approval"`

---

### Task 5: `ApiKeyService`

**Files:**
- Create: `src/openit/application/api_keys.py`
- Test: `tests/application/test_api_keys.py`

**Interfaces:**
- Produces:
  - `IssuedKey(client_id: str, secret: str, label: str, created_at: datetime)`
  - `ApiKeyView(client_id: str, label: str, created_at: datetime)`
  - `ApiKeyService(uow_factory, idp, clock, *, limit: int = 5)`:
    - `issue(patient, label) -> IssuedKey`: 설계 15.10 순서다.
      - 한도를 넘으면 `ApiKeyLimitReached`이고 client를 지운다.
      - 행을 넣다 실패하면 client를 지우고 다시 낸다.
      - `label`은 1~64자다. 그 밖이면 `ValueError`이고, API에서 422다.
    - `list(patient) -> list[ApiKeyView]`
    - `revoke(patient, client_id) -> None`
      - 남의 키이거나 없는 키면 `ApiKeyNotFound`다.
      - Keycloak에서 지운 뒤 행을 지운다.
    - `cleanup() -> int`: 주인이 없는 행과 client를 지우고, 표에 없는 `key-` client를 지운다.

- [ ] **Step 1: 시험을 먼저 쓴다.**
  - `test_issue_returns_secret_once_and_lists_without_it`
  - `test_limit_five_and_compensates`
  - `test_insert_failure_deletes_client`
  - `test_revoke_foreign_is_not_found`
  - `test_revoke_deletes_client_then_row`
  - `test_cleanup_removes_orphans_both_ways`
- [ ] **Step 2~4:** 실패를 확인하고, 구현하고, 통과를 확인한다.
- [ ] **Step 5: 커밋한다.** `git commit -m "Issue, list and revoke patient API keys with compensation"`

---

### Task 6: Keycloak realm 데이터와 컨테이너 시험 바탕

**Files:**
- Create: `deploy/keycloak/openit-realm.json`, `deploy/keycloak/openit-common-passwords.txt`(시험용 작은 목록)
- Create: `tests/support/keycloak.py`: 세션 범위 컨테이너와 realm 가져오기. 시험용 사용자와 client 비밀값을 만드는 도우미를 둔다.
- Test: `tests/deploy/test_keycloak_realm.py`(`integration`)
- Modify: `pyproject.toml`(`uv add --dev python-keycloak requests`)

**Interfaces:**
- Produces:
  - realm 값은 설계 §4, 15.14, 15.15, §16이다.
    - 가입: 아이디·비밀번호만. email·firstName·lastName은 필수가 아니고 관리자만 본다.
    - `patient`는 기본 역할이 아니다. `offline_access`도 기본 역할에서 뺀다.
    - 비밀번호 정책: `length(15) and notUsername and notEmail and passwordHistory(3) and passwordBlacklist(openit-common-passwords.txt)`
    - 무차별 대입 보호: 5회
    - 세션 수명: SSO 30분·12시간, 토큰 5분
    - 이벤트: 로그인·관리 이벤트 저장
    - client:
      - `openit-web`: 표준 흐름, PKCE S256, audience 범위 직접
      - `openit-backend`: 서비스 계정. `create-client`, `manage-clients`, `view-users`, `query-users`, `kc-admin-api` 범위
    - 관리자 그룹 또는 역할 `openit-admin`: `manage-users`, `view-users`, `query-users`, `view-realm`. 대리 로그인은 없다. `CONFIGURE_TOTP` 필수다(Q83).
  - 설치처 값은 Keycloak 가져오기의 환경 변수 치환으로 넣는다. 리디렉트 URI, client 비밀값, 웹 주소가 여기에 든다.
  - `tests/support/keycloak.py`:
    - `keycloak` 픽스처가 `(public_url, admin client)`를 준다.
    - `make_user(username, password, roles=()) -> sub`
    - `user_token(username, password)`: 시험 전용이다. 시험 안에서만 직접 접근 grant를 켠 별도 시험 client로 받는다. 운영 realm에는 넣지 않는다.

- [ ] **Step 1: 시험을 먼저 쓴다.**
  - `test_username_password_signup_can_log_in`: 등록 양식을 HTTP로 제출하고, 로그인까지 된다.
  - `test_new_user_has_no_patient_role`
  - `test_password_policy_rejects_short_and_blacklisted`
  - `test_brute_force_locks_after_five`
  - `test_admin_needs_totp_setup`
  - `test_admin_can_grant_revoke_unlock_and_set_temporary_password`
  - `test_admin_cannot_impersonate_or_gain_realm_admin`
  - `test_tokens_carry_backend_audience`
- [ ] **Step 2~4:** 실패를 확인하고, 구현하고, 통과를 확인한다. `-m integration`으로 돌린다. KC 노트의 미검증 항목(사용자 프로필 가져오기, 환경 변수 치환)은 여기서 실측으로 정하고 보고서에 적는다.
- [ ] **Step 5: 커밋한다.** `git commit -m "Define the Keycloak realm as data and pin its behaviour in container tests"`

---

### Task 7: Keycloak 어댑터

**Files:**
- Create: `src/openit/adapters/keycloak/__init__.py`, `src/openit/adapters/keycloak/provider.py`
- Test: `tests/adapters/keycloak/test_provider.py`(`integration`, Task 6의 픽스처)

**Interfaces:**
- Produces: `KeycloakIdentityProvider(internal_url: str, realm: str, web_client_id: str, web_client_secret: str, backend_client_id: str, backend_client_secret: str, *, timeout: float = 5.0, http: httpx.AsyncClient | None = None)`
  - `IdentityProvider`를 구현한다.
  - introspection은 backend client로 인증한다. refresh와 end_session은 web client로 한다.
  - Admin REST에는 backend 서비스 계정 토큰을 쓴다. 이 토큰은 만료 30초 전까지 프로세스 안에 둔다.
  - `create_key_client`:
    - 몸체는 `clientId=key-<uuid4>`, `serviceAccountsEnabled`, `standardFlowEnabled: false`, `directAccessGrantsEnabled: false`, `publicClient: false`다.
    - 기본 범위에 audience 범위를 붙인다.
    - 비밀값은 `GET /clients/{uuid}/client-secret`으로 한 번 읽는다.
    - 몸체에 `protocolMappers`를 넣지 않는다(403, KC 노트).
  - 연결 오류, 시간 초과, 5xx는 `IdentityProviderError`다. 그 밖의 4xx는 메서드 뜻에 따른다. 예를 들어 refresh의 400은 None이다.
  - `close()`

- [ ] **Step 1: 시험을 먼저 쓴다.**
  - `test_introspection_live_roles`: 역할을 회수하면 `active`는 참이고 `patient`가 없다.
  - `test_role_removal_blocks_web_and_key_at_once`: `AuthService`와 함께 쓴다. 웹 세션과 API 키 모두 다음 호출이 `NotApproved`다.
  - `test_disable_user_makes_tokens_inactive`
  - `test_key_client_create_use_delete`: 만든 client로 토큰을 받는다. 지우면 그 토큰이 비활성이다.
  - `test_refresh_and_end_session`: end_session 뒤 refresh가 거절된다.
  - `test_unreachable_is_identity_provider_error`: 닫힌 포트를 쓴다.
- [ ] **Step 2~4:** 실패를 확인하고, 구현하고, 통과를 확인한다. `-m integration`으로 돌린다.
- [ ] **Step 5: 커밋한다.** `git commit -m "Implement the identity port on Keycloak"`

---

### Task 8: 인증 의존성, CSRF, 쿠키, 문제 상세, `no-store`, 문서 끄기

**Files:**
- Modify: `src/openit/interfaces/settings.py`. 설계 15.5의 값을 더한다.
- Modify: `src/openit/interfaces/api/auth.py`, `problems.py`, `app.py`, `services.py`, `sessions.py`, `turns.py`, `health.py`
- Modify: `tests/interfaces/api/conftest.py`, `tests/e2e/test_model_free_flow.py`, `tests/interfaces/api/test_base.py`. 시험의 환자 바꾸기는 `api_patient`로 옮긴다.
- Test: `tests/interfaces/api/test_auth_dependencies.py`

**Interfaces:**
- Consumes: Task 4 `AuthService`
- Produces:
  - `auth.py`:
    - `api_patient(request) -> PatientId`: `Authorization: Bearer <token>`만 받는다. 없거나 꼴이 틀리면 `no_credentials`다.
    - `web_patient(request) -> WebIdentity`: 쿠키 `__Host-openit_session`을 읽는다. 상태를 바꾸는 메서드면 `X-CSRF-Token` 머리글이나 폼 칸 `csrf_token`을 확인한다.
    - `web_session_optional(request) -> StoredWebSession | None`
  - `Services`에 `auth: AuthService`, `api_keys: ApiKeyService`를 더한다.
  - `create_api(..., patient_dependency=...)`는 `api_patient`를 바꾼다(시험용). `web_identity_dependency`도 같은 방식으로 받는다.
  - 문제 처리기:
    - `NotAuthenticated` → 401. 쿠키를 지우고, `WWW-Authenticate: Bearer`를 붙인다.
    - `NotApproved`·`CsrfMismatch` → 403
    - `IdentityUnavailable` → 503
    - `RateLimited` → 429와 `Retry-After`
    - 모두 `error_kind`를 남긴다.
  - `/healthz`·`/readyz`를 뺀 모든 응답에 `Cache-Control: no-store`를 붙인다.
  - `expose_api_docs`가 거짓이면 `docs_url=None, redoc_url=None, openapi_url=None`이다.
  - `/readyz`에 `keycloak`(`idp.ping()`)을 더한다.

- [ ] **Step 1: 시험을 먼저 쓴다.** 가짜 신원과 메모리 작업 단위를 쓴다.
  - `test_api_routes_take_bearer_only`: 쿠키만 있으면 401이다.
  - `test_account_routes_take_cookie_only`
  - `test_cookie_post_needs_csrf_bearer_does_not`
  - `test_401_clears_session_cookie`
  - `test_revoked_is_403_without_distinguishing`
  - `test_idp_down_is_503_fail_closed`
  - `test_no_store_on_authenticated_responses`
  - `test_docs_hidden_by_default`
  - `test_readyz_includes_keycloak`
  - `test_auth_failures_log_error_kind_only`: 로그에 토큰, sub, 아이디가 없다.
- [ ] **Step 2~4:** 실패를 확인하고, 구현하고, 통과를 확인한다. 4단계 시험 전체가 그대로 통과해야 한다.
- [ ] **Step 5: 커밋한다.** `git commit -m "Split credentials per route: bearer for the API, sessions with CSRF for the web"`

---

### Task 9: 속도 제한, 프록시 머리글, 500의 요청 ID

**Files:**
- Create: `src/openit/interfaces/api/rate_limit.py`
- Modify: `src/openit/interfaces/api/auth.py`, `turns.py`, `sessions.py`, `request_id.py`, `app.py`, `src/openit/interfaces/serve.py`
- Test: `tests/interfaces/api/test_rate_limit.py`, `tests/interfaces/api/test_request_id_on_500.py`, `tests/interfaces/test_serve.py`

**Interfaces:**
- Produces:
  - `RateLimits(storage)`: `limits`의 `MemoryStorage`와 `MovingWindowRateLimiter`를 쓴다.
    - `check(name: str, key: str) -> None`: 넘으면 `RateLimited(retry_after)`다.
    - 이름과 값:
      - `turn` 30/분(환자)
      - `session_start` 10/시(환자)
      - `api_key_issue` 10/시(환자)
      - `auth` 30/분(주소)
      - `bearer` 60/분(주소, introspection 전)
  - 턴 의존성(`turn_events`)은 첫 줄에서 `check("turn", patient)`를 부른다. 그래서 잠금보다 먼저 거른다.
  - `serve.main()`은 설정 `forwarded_allow_ips`로 `uvicorn.run(..., proxy_headers=True, forwarded_allow_ips=...)`을 부른다.
  - 요청 ID 미들웨어는 Starlette `ServerErrorMiddleware` 바깥에 둔다. 처리 못 한 예외의 500 응답과 그 로그에도 요청 ID가 붙는다(4단계 T11-M1).

- [ ] **Step 1: 시험을 먼저 쓴다.**
  - `test_turn_limit_rejects_before_lock`: 31번째 턴은 429다. 그 문진은 잠기지 않는다.
  - `test_bearer_attempts_limited_per_address`
  - `test_retry_after_header`
  - `test_unhandled_500_has_request_id`
  - `test_serve_passes_proxy_settings`
- [ ] **Step 2~4:** 실패를 확인하고, 구현하고, 통과를 확인한다.
- [ ] **Step 5: 커밋한다.** `git commit -m "Rate-limit by patient and address before work starts; request IDs on every response"`

---

### Task 10: `/auth/*`와 `/account/*` 경로

**Files:**
- Create: `src/openit/interfaces/api/login.py`(`/auth/login`, `/auth/callback`, `/auth/logout`), `src/openit/interfaces/api/account.py`(`/account/session`, `/account/api-keys`)
- Modify: `app.py`(`SessionMiddleware`, 라우터). router 계약에 두 모듈을 더한다.
- Test: `tests/interfaces/api/test_login_routes.py`(가짜 OIDC 공급자), `tests/interfaces/api/test_account_routes.py`

**Interfaces:**
- Produces:
  - `/auth/login?next=…`
    - Authlib `OAuth(cache=TTLCache 감싼 것)`로 Keycloak에 보낸다(state, nonce, PKCE S256).
    - `next`는 설계 15.6 규칙을 통과할 때만 캐시에 둔다.
  - `/auth/callback`
    - 코드를 교환하고 id_token(iss=`keycloak_public_url/realms/{realm}`, aud, nonce)을 검증한다.
    - `AuthService.start_session(tokens, sub, replace_session_id=<기존 쿠키>)`를 부르고, 세션 쿠키를 준 뒤 `next` 또는 `/`로 303 보낸다.
    - 오류는 400 문제 상세이고 `auth:callback`으로 남긴다.
  - `POST /auth/logout`: `web_session_optional`과 CSRF로 받는다. `AuthService.end_session` 뒤 쿠키를 지우고 204다.
  - `GET /account/session` → `{"csrf_token": …}`
  - `POST /account/api-keys` `{label}` → 201 `{client_id, secret, label, created_at}`
  - `GET /account/api-keys` → 목록이고 비밀값은 없다.
  - `DELETE /account/api-keys/{client_id}` → 204
  - `ApiKeyLimitReached` → 409, `ApiKeyNotFound` → 404
  - `SessionMiddleware(secret_key=session_secret, session_cookie="__Host-openit_login", https_only=True, max_age=600, same_site="lax")`

- [ ] **Step 1: 시험을 먼저 쓴다.** 가짜 OIDC 공급자를 쓴다. Starlette로 discovery, authorize, token, jwks를 흉내 낸다.
  - `test_login_callback_sets_session_cookie_and_redirects`
  - `test_callback_state_mismatch_or_replay_is_400`
  - `test_next_rejects_external_targets`: `//evil.example`, `https://evil`, `/\evil`
  - `test_id_token_nonce_and_iss_checked`
  - `test_logout_requires_csrf_and_works_for_revoked_user`
  - `test_account_session_returns_csrf`
  - `test_api_key_routes_issue_list_revoke`
  - `test_api_key_routes_reject_bearer`
- [ ] **Step 2~4:** 실패를 확인하고, 구현하고, 통과를 확인한다.
- [ ] **Step 5: 커밋한다.** `git commit -m "Add the login, logout and account routes"`

---

### Task 11: 조립과 실제 Keycloak 위의 흐름 시험

**Files:**
- Modify: `src/openit/interfaces/api/app.py`(`create_app` 조립)
- Test: `tests/e2e/test_login_flow.py`(`integration`). Keycloak 컨테이너, PostgreSQL 컨테이너, 가짜 vLLM을 쓴다.

**Interfaces:**
- Produces:
  - `create_app`이 다음을 만든다.
    - `KeycloakIdentityProvider`(설정으로 만든다)
    - `AuthService`, `ApiKeyService`
    - `RateLimits`
  - 매일 정리 작업에 `purge_sessions`와 `api_keys.cleanup`을 더한다.
  - 종료할 때 공급자를 닫는다.

- [ ] **Step 1: 시험을 쓴다.**
  - `test_web_login_to_api_key_to_turn`
    1. 시험 사용자를 만든다.
    2. 관리자가 `patient`를 준다.
    3. 브라우저 흐름은 httpx로 Keycloak 로그인 양식을 제출해 흉내 낸다. `/auth/login`에서 시작해 Keycloak 로그인 양식, `/auth/callback`을 거쳐 세션을 얻는다.
    4. `/account/session`에서 CSRF를 받고, API 키를 발급한다.
    5. 키로 Keycloak 토큰을 받아 `/api/v1/sessions`를 만들고 첫 턴을 받는다.
    6. 역할을 회수하면 웹(`/account/api-keys`)과 API 모두 403이다.
    7. 로그아웃하면 세션이 끝난다.
  - `test_authorization_matrix`
    - 대상은 모든 `/api/v1`·`/account` 경로다.
    - 경우는 토큰 없음, 남의 환자, 회수됨, 승인 안 됨이다.
    - 각 경우의 기대 상태를 표로 단언한다.
- [ ] **Step 2: 돌린다.** `-m integration tests/e2e/test_login_flow.py`. 실패하면 원인을 고치고 보고서에 적는다.
- [ ] **Step 3: 커밋한다.** `git commit -m "Compose Keycloak auth at startup; run login to turn on real containers"`

---

### Task 12: ASVS 점검표, ADR, 문서

**Files:**
- Create:
  - `docs/security/asvs-5-l2.md`: 설계 §10 형식이다. 253개 전부를 담는다. 4·5단계 몫은 충족이거나 예외다.
  - `docs/adr/0010-asvs-6-3-3-optional-otp.md`: 6.3.3 원문, Q16, Q83(관리자 필수), 보완 통제, Q85 남은 위험
  - `docs/adr/0011-credentials-per-route.md`: 설계 15.1
- Modify:
  - `CLAUDE.md` Commands: Keycloak 컨테이너 시험 줄과 `OPENIT_TEST_KEYCLOAK_IMAGE`
  - 전체 설계 §9: 15.1, 15.7, 16의 결과
- Create: `.scratch/phase6-web/carryover.md`(6단계로 넘김)
  - 웹 경로의 CSRF 폼 칸
  - 웹 턴 경로(웹 세션 + CSRF, 같은 `TurnService`)
  - 4단계 최종 검토의 6단계 항목
- Modify: `.scratch/phase7-deploy/carryover.md`(없으면 만든다, 7단계로 넘김)
  - Caddy(`auth.<도메인>`, `/readyz` 막기, SSE 버퍼링 끄기)
  - `keycloak-config-cli` 갱신
  - 운영용 비밀번호 목록
  - `forwarded_allow_ips`
  - 첫 관리자 OTP
  - 4단계 최종 검토의 7단계 항목

- [ ] **Step 1: 점검표를 쓴다.** 항목마다 근거로 시험 이름이나 설정 위치를 적는다. 근거 없이 "충족"이라 쓰지 않는다.
- [ ] **Step 2: ADR과 문서를 쓴다.**
- [ ] **Step 3: 다섯 검사를 돌린다.**
- [ ] **Step 4: 커밋한다.** `git commit -m "Record the ASVS 5.0 L2 checklist, the 6.3.3 exception and the per-route credentials"`
