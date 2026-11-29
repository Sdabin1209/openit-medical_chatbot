# 5단계 계정과 보안 설계

- 날짜: 2026-11-29
- 정본: `NoneCommit/requirements.md`(이하 §, Q)
- 근거 자료:
  - 전체 설계 `2026-11-28-architecture-design.md`(이하 "전체 설계") §5, §9
  - ADR 0002(서버 렌더링, 토큰은 서버만), 0005(요청마다 회수 확인), 0006(운영자는 서버 접근)
  - 4단계 설계 `2026-11-29-phase4-api-storage-design.md`(이하 "4단계 설계") §4, §15
  - 4단계에서 넘긴 것: `.scratch/phase5-accounts-security/carryover.md`
  - Keycloak 사실: `docs/research/keycloak-and-auth.md`(이하 "KC 노트", Keycloak 26.8.2로 실측)
  - ASVS 항목: `docs/research/asvs-5-l2-checklist.md`(이하 "ASVS 표", 5.0.0 원문 253개)
- 표기: [R] 요구사항, [U] 사용자 결정, [D] 설계 판단(근거를 함께 적음)

## 1. 목적

4단계의 "늘 401" 이음매를 실제 계정으로 바꾼다.
- 승인된 환자만 문진하고, 승인을 회수하면 로그인과 API 키가 바로 막힌다 [R §2, §3, ADR 0005].
- 웹 로그인은 Keycloak 표준 흐름을 쓰고, 토큰은 서버에만 둔다 [R §3, ADR 0002].
- 환자가 API 키를 발급·조회·폐기한다 [R §3].
- ASVS 5.0.0 L2 점검표를 확정하고, 6.3.3 예외의 근거와 보완 통제를 문서로 남긴다 [R §10, Q71].
- 4단계에서 넘긴 수정 O1·N1·N2를 먼저 한다 [carryover, 판정 R22].

## 2. 목표, 비목표, 반목표

**목표**
- Keycloak realm 설정을 데이터(realm JSON)로 둔다. 가입은 아이디와 비밀번호만, 비밀번호 정책, 로그인 잠금, 원하는 사람만 OTP, 세션 수명.
- 웹 로그인: `/auth/login`, `/auth/callback`, `/auth/logout`. 서버 쪽 세션 표와 불투명 쿠키를 쓴다.
- 요청마다 확인: 웹 세션이든 API 키든 "지금 승인된 환자"인지 본다.
- API 키 유스케이스와 경로(발급, 목록, 폐기)
- CSRF 방어(쿠키로 인증한 상태 변경 요청), 인증된 응답의 `Cache-Control: no-store`, 요청 속도 제한, `/docs` 끄기
- ASVS L2 점검표 문서와 6.3.3 예외 문서(ADR)
- 인증 시험: 경로 × {토큰 없음, 남의 환자, 회수된 환자, 승인 안 된 사용자}

**비목표**
- 화면(로그인 뒤 문진 화면, API 키 화면): 6단계. 이 단계는 경로와 JSON만 낸다.
- Caddy, compose, 첫 관리자 만들기, 보안 머리글(HSTS 등): 7단계. 이 단계는 필요한 값을 정해 두기만 한다.
- 관리자 화면: Keycloak 관리 화면을 그대로 쓴다 [R §2].

**반목표**
- 브라우저에 토큰이 감 [ADR 0002]
- 토큰 수명만큼 늦게 막힘 [ADR 0005]
- 관리자가 환자로 들어가 결과를 봄 [전체 설계 §9, 대리 로그인 없음]
- 로그에 사용자 식별자나 내용이 들어감 [R §9, 4단계 판정 R13·R19]

## 3. 접근 방식

전체 설계가 이미 정했다: Keycloak, OIDC 인가 코드 + PKCE, app은 confidential client, 토큰은 서버 쪽 세션 저장소(DB), 라이브러리는 Authlib, 요청마다 토큰 검사(RFC 7662) [전체 설계 §9]. 이 단계에서 고를 것은 아래다.

**3.1 요청마다 회수를 어떻게 확인하나 [D, KC 노트 §2 실측]**
- **웹 세션:** introspection 한 번이다. 역할을 회수해도 `active`는 참이지만, 응답의 `realm_access.roles`는 지금 값이라 `patient`가 빠진다. 사용자 비활성화, 세션 로그아웃, 세션 만료는 `active: false`다.
- **API 키:** introspection(`active`)에 더해, 키 주인 환자의 `enabled`와 지금 realm 역할(`role-mappings/realm/composite`)을 Admin REST로 본다. 키 토큰은 환자가 아니라 키의 서비스 계정을 나타내기 때문이다.
- 이 동작은 문서에 명시되지 않았으므로 통합 시험으로 고정한다(KC 노트 권장).
- 버린 방식: JWT만 검증한다(회수가 토큰 수명만큼 늦다, ADR 0005에 어긋남). userinfo로 확인한다(회수 뒤에도 200, KC 노트 §2.1).

**3.2 Authlib의 state·nonce·PKCE 값을 어디에 두나 [D, KC 노트 §5]**

| 안 | 내용 | 판단 |
|---|---|---|
| (가) 서버 쪽 캐시 | `OAuth(cache=…)`에 프로세스 안 TTL 캐시를 준다. 쿠키에는 표시만 남는다. | **선택.** 앱은 프로세스 하나다(ADR 0004). 재시작하면 진행 중인 로그인만 처음부터 다시 하면 된다. |
| (나) 서명 쿠키 | Authlib 기본. `SessionMiddleware` 쿠키에 값이 들어간다. | 버림. 읽을 수 있는 쿠키에 nonce와 code_verifier가 든다. |

- Authlib는 어느 쪽이든 `request.session`을 요구하므로 `SessionMiddleware`는 둔다. 비밀 키는 설정(`session_secret`)이다. 이 쿠키는 로그인 중에만 쓰이고, 로그인 세션 쿠키와 다르다.

**3.3 API 키 관리를 누가 부를 수 있나 [D]**
- 웹 세션으로만 부른다. API 키로는 API 키를 만들거나 지울 수 없다. 새는 키 하나가 키를 늘리지 못하게 하기 위해서다 [R §3 "환자가 웹에서 발급"].

## 4. Keycloak realm(데이터)

`deploy/keycloak/openit-realm.json`(Keycloak 표준 realm 가져오기, 첫 기동 때만) [D, KC 노트 §1]. 값은 아래다.

- realm `openit`. 가입 켬, 아이디로 로그인, 이메일을 아이디로 쓰지 않음 [R §3].
- 사용자 프로필: email, firstName, lastName을 필수에서 빼고 관리자만 보게 한다. Keycloak 26은 이 셋을 기본 필수로 두어, 그대로면 아이디·비밀번호만으로 가입한 사람이 로그인하지 못한다(KC 노트 §4, 실측).
- 역할 `patient`. 기본 역할(`default-roles-openit`)에 넣지 않는다. 그래서 가입만 한 사람은 문진하지 못한다 [R §2 승인].
- 비밀번호 정책: `length(12) and notUsername and notEmail and passwordHistory(3)` [D, ASVS 6.2.x]. 유출 비밀번호 확인은 Keycloak 기본 기능에 없어 7단계에 남긴다(ASVS 표 6.2.12 비고).
- 로그인 잠금: 켬. 실패 5회, 대기 증가, 영구 잠금 없음 [D, ASVS 6.3.1·6.1.1]. 관리자가 Keycloak 관리 화면에서 푼다 [R §2].
- OTP: 기본 브라우저 흐름이 OTP를 설정한 사람에게만 묻는다(KC 노트 §8, 실측). 환자는 원하는 사람만 계정 화면에서 켠다 [R §3, Q16].
- 세션 수명: SSO idle 30분, SSO max 12시간. 액세스 토큰 5분 [D, ASVS 7.3.1·7.3.2]. 앱 세션도 같은 값을 쓴다(§5).
- 이벤트 기록: 로그인·관리 이벤트 저장 켬 [D, ASVS 16.3.1]. 누가 로그인에 실패했는지는 Keycloak 기록에 남는다. 앱 로그는 R §9의 칸만 쓴다(§9).
- client:
  - `openit-web`: confidential, 표준 흐름만, PKCE `S256` 필수, 리디렉트 URI는 설치 값.
  - `openit-backend`: confidential, 서비스 계정만. introspection과 Admin REST(API 키 client 만들기·지우기, 사용자 조회)를 한다. 권한은 `realm-management`의 `create-client`, `manage-clients`, `view-users`, `query-users`뿐이다(KC 노트 §3, 최소 권한). `kc-admin-api` 범위를 기본으로 준다(KC 노트 함정 2).
  - audience 범위: 웹 토큰과 API 키 토큰의 `aud`에 `openit-backend`가 들어가게 realm 기본 client 범위를 둔다(KC 노트 함정 1).
- 관리자 역할: openit realm 사용자에게 `manage-users`, `view-users`, `query-users`만 준다. 대리 로그인(`impersonation`)은 주지 않는다 [전체 설계 §9]. 관리자 OTP는 §12 [U 대기].
- realm JSON의 설치처 값(도메인, 리디렉트 URI, client 비밀값)은 Keycloak 가져오기의 환경 변수 치환으로 넣는다. 정확한 문법은 빌더가 실측으로 정한다(§14).

## 5. 웹 세션

- 표 `web_sessions`(마이그레이션 0002):
  - `id_hash`(세션 ID의 SHA-256), `sub`, `access_token`, `refresh_token`, `id_token`
  - `access_expires_at`, `created_at`, `last_seen_at`, `csrf_token`
- 쿠키 `__Host-openit_session`: 32바이트 난수 세션 ID, `Secure`, `HttpOnly`, `SameSite=Lax`, `Path=/` [ASVS 3.3.x, 7.2.x]. DB에는 해시만 둔다 [D, 표 유출 때 세션 탈취를 막음].
- 로그인 흐름:
  1. `/auth/login`이 Keycloak으로 보낸다(state, nonce, PKCE).
  2. `/auth/callback`이 코드를 바꾸고 id_token(iss, aud, nonce)을 검증한다.
  3. 새 세션 ID를 만들어(세션 고정 방지) 표에 넣고 쿠키를 준다.
- 수명: 비활동 30분, 최대 12시간 [D, §4와 같음]. 넘으면 표에서 지우고 다시 로그인한다.
- 액세스 토큰이 끝나면 refresh 토큰으로 바꾼다. 실패하면 세션을 끝낸다.
- `/auth/logout`(POST, CSRF): Keycloak에 refresh 토큰을 폐기 요청하고(로그아웃), 표에서 지우고, 쿠키를 지운다 [ASVS 7.4.1].
- 토큰은 DB에 평문으로 둔다 [D]. DB는 같은 서버 안에서만 닿고, 백업은 운영자 몫이다(§9 R). 암호화 여부는 7단계 백업 설계에서 다시 본다(ASVS 표 비고).
- 오래된 세션 행은 시작할 때와 하루 한 번 지운다(모델 오류 정리와 같은 작업).

## 6. 요청마다 환자 확인(`current_patient`)

`current_patient`(4단계 이음매) 자리를 진짜로 바꾼다. 순서는 아래다.

1. `Authorization: Bearer`가 있으면 API 키 경로다.
   1. introspection. `active`가 거짓이면 401이다.
   2. 그 토큰의 `client_id`로 `api_keys` 표에서 주인을 찾는다. 없으면 401이다.
   3. 주인의 `enabled`와 지금 realm 역할을 Admin REST로 본다. `patient`가 없으면 403이다.
   4. `PatientId(주인 sub)`를 돌려준다. 그래서 웹과 API가 같은 문진을 나눈다 [R §4 "웹과 API를 오가며"].
2. 아니면 세션 쿠키 경로다.
   1. 세션을 찾고 수명을 본다. 없거나 끝났으면 401이다.
   2. 필요하면 토큰을 새로 받는다.
   3. introspection. `active`가 거짓이면 세션을 지우고 401이다. 응답 역할에 `patient`가 없으면 403이다.
   4. 상태를 바꾸는 요청(POST, PUT, PATCH, DELETE)이면 `X-CSRF-Token` 머리글이 세션의 `csrf_token`과 같아야 한다. 다르면 403이다 [ASVS 3.5.1, 동기화 토큰 방식].
   5. `last_seen_at`을 고치고 `PatientId(sub)`를 돌려준다.
- 401은 "로그인이 필요함", 403은 "승인되지 않음"이다. 승인 대기와 회수를 구분해 알리지 않는다 [D, 계정 상태를 드러내지 않음].
- Keycloak 호출은 `httpx`로 하고 시간 제한은 5초다. Keycloak에 닿지 않으면 503 "인증 서버 응답 없음"이다. 열어 주지 않는다(fail closed) [D].
- `openit-backend`의 액세스 토큰(Admin REST용)은 수명이 끝날 때까지 프로세스 안에 둔다 [D, 같은 서버 안 호출].
- 인증 결과는 캐시하지 않는다 [ADR 0005].
- 인증 관련 경로는 application 포트로 감싼다. domain `ports.py`에 `IdentityProvider`를 둔다 [전체 설계 §6 포트 표]. 메서드는 `introspect`, `user_is_approved(sub)`, `create_api_key_client(owner)`, `delete_client(id)`이다. 구현은 `adapters/keycloak/`(httpx)다.

## 7. API 키

- 표 `api_keys`(마이그레이션 0002): `client_id`(Keycloak clientId, `key-<uuid>`), `client_uuid`(Keycloak 내부 id), `owner_sub`, `label`, `created_at`.
- 유스케이스 `ApiKeyService`(application):
  - `issue(patient, label) -> IssuedKey`: client를 만들고 비밀값을 한 번만 돌려준다.
  - `list(patient)`: DB에서 읽는다.
  - `revoke(patient, client_id)`: Keycloak client를 지우고 행을 지운다.
  - 환자 한 명당 최대 5개 [D, ASVS 2.4.1 자동화 방지].
- 경로(웹 세션 전용, §3.3): `POST /account/api-keys`(201, 비밀값 한 번), `GET /account/api-keys`, `DELETE /account/api-keys/{client_id}`(204).
- 키 사용법: API 사용자는 Keycloak 토큰 엔드포인트에 client credentials로 토큰을 받아 `Authorization: Bearer`로 `/api/v1`을 부른다. 문서는 7단계 운영 문서에 둔다.
- 남의 키를 지우려 하면 404다 [4단계 설계 §4와 같음].
- 키를 지우면 그 키의 토큰은 바로 비활성이다(KC 노트 §2.3, 실측).

## 8. 그 밖의 방어

- **요청 속도 제한 [ASVS 2.4.1]:** `slowapi`(FastAPI·Starlette 표준 속도 제한, 메모리 저장, 프로세스 하나) [D, 큰 표준 도구 하나].
  - 기준은 환자다. 인증 전 경로(`/auth/*`)는 주소 기준이다.
  - 값: 턴 30회/분, 문진 시작 10회/시, API 키 발급 10회/시, `/auth/*` 30회/분 [D, 동시 한 명 기준에서 사람이 넘기 어려운 값].
  - 넘으면 429 문제 상세와 `Retry-After`다.
- **`Cache-Control: no-store`:** 인증이 필요한 모든 응답 [ASVS 14.3.2].
- **`/docs`, `/redoc`, `/openapi.json`:** 설정 `expose_api_docs`(기본 거짓)일 때만 연다 [ASVS 13.4.5].
- **`/readyz`:** 앱은 그대로 두고, 7단계 Caddy가 밖에서 막는다 [ASVS 13.4.5]. Keycloak 확인을 더한다 [전체 설계 §5].
- **500 응답의 요청 ID:** 미들웨어 순서를 고쳐, 처리 못 한 예외의 응답과 로그에도 요청 ID가 붙게 한다(4단계 T11-M1).

## 9. 로그 [R §9, ASVS 16.x]

- 인증·인가 실패는 `error_kind`로 남긴다: `auth:no_credentials`, `auth:inactive`, `auth:not_approved`, `auth:csrf`, `auth:rate_limited`, `auth:idp_unavailable`. 요청 ID와 시각이 함께 남는다.
- 앱이 거절한 요청은 `refused:not_found`(남의 것이거나 없는 문진·API 키의 404), `refused:invalid_input`(입력 검증 422), `refused:key_limit`(API 키 한도)을 남긴다(§15.21).
- 사용자 식별자(sub, 아이디)는 앱 로그에 넣지 않는다. 누구인지는 Keycloak 이벤트 기록과 요청 ID로 찾는다 [D, R §9과 ASVS 16.2.1의 "누가"를 함께 만족시키는 방법]. 이 판단은 점검표에 적는다.

## 10. ASVS 점검표와 6.3.3 예외

- `docs/security/asvs-5-l2.md`: ASVS 표를 정본으로 삼아 항목마다 다음을 적는다.
  - 맡는 곳: 앱 단계, Keycloak 설정, Caddy·배포, 해당 없음
  - 근거와 시험 이름 또는 설정 위치
  - 상태: 충족, 7단계 몫, 예외
  - 5단계가 끝날 때 4·5단계 몫은 모두 "충족"이거나 근거 있는 예외여야 한다.
- `docs/adr/0010-asvs-6-3-3-optional-otp.md`: 6.3.3 원문, 예외 근거(Q16 환자 OTP는 선택), 보완 통제(§4의 잠금·정책·세션 수명, §6의 요청마다 확인, §8의 속도 제한, 관리자 OTP §12)를 적는다 [R §10, Q71].
- 같은 서버 안 연결(app→PostgreSQL, vLLM, Keycloak)은 예외다 [R §10, Q23]. 13.2.1 등은 이 근거로 예외로 적는다.

## 11. 4단계에서 넘긴 수정(먼저)

- O1: `openit-serve`가 설정 오류에서 `OPENIT_*` 이름만 출력한다.
- N1: 끊김 시험의 GC 차단 장치를 시험 실행 안에서 설치하고 설치됐는지 확인한다.
- N2: 4단계 설계 §15.16에 `startup failed`(`error_kind=startup:<클래스>`) 줄을 적는다.

## 12. 사용자에게 묻는 것 [U 대기]

1. 관리자 계정의 OTP: 필수로 할지(권장), Q16대로 선택으로 둘지.
2. Keycloak의 주소: 앱과 다른 호스트 이름(예: `auth.<도메인>`, 권장, ASVS 3.5.4)으로 둘지, 같은 호스트의 `/auth` 경로(전체 설계 §5의 현재 안)로 둘지.

답이 오기 전에는 권장안으로 설계하고 시험한다. 답에 따라 realm JSON과 설정 값만 바뀐다.

## 13. 시험

| 시험 | 내용 | 표지 |
|---|---|---|
| 4단계 수정 | O1, N1 | 기본 |
| 인증 단위 | `current_patient`를 가짜 `IdentityProvider`로: 경로마다 401·403·통과, CSRF, 세션 수명, 토큰 갱신, Keycloak 무응답 503 | 기본 |
| 인증 행렬 | 모든 `/api/v1`·`/account` 경로 × {토큰 없음, 남의 환자, 회수됨, 승인 안 됨} | 기본 |
| 속도 제한 | 경로마다 넘으면 429 | 기본 |
| Keycloak 통합 | Keycloak 컨테이너에 realm JSON을 가져와서: 아이디·비밀번호 가입, 승인 전 403, 역할 주면 통과, 회수 즉시 403, 비활성화 즉시 401, API 키 발급·사용·폐기 즉시 401, 관리자가 대리 로그인 못 함 | `integration` |
| 로그인 흐름 | 컨테이너 Keycloak으로 `/auth/login`→`/auth/callback`→보호 경로→`/auth/logout` | `integration` |

## 14. 빌더에게 남긴 것

- realm JSON의 환경 변수 치환 문법과 사용자 프로필 가져오기(KC 노트 미검증 항목). 통합 시험이 통과하는 형태로 정한다.
- slowapi 키 함수와 저장소 연결 세부
- 표의 SQL 타입과 색인

## 15. 빌더 확인 뒤 정한 것(2026-11-29)

이 장이 위 장들과 어긋나면 이 장을 따른다. 괄호 안 번호는 빌더 확인 보고의 번호다.

1. **자격 증명을 경로별로 나눈다(1).**
   - `/api/v1/*`: Bearer(API 키)만 받는다. 쿠키는 보지 않는다. 그래서 CSRF 대상이 아니다(4단계 carryover).
   - `/account/*`와 6단계 웹 경로: 웹 세션 쿠키만 받는다. 상태를 바꾸는 요청에는 CSRF 확인을 한다.
   - `/auth/logout`: 승인 여부를 보지 않는 "세션이 있으면 끝내기" 의존성을 쓰고, CSRF 확인을 한다. 회수된 사람도 로그아웃할 수 있어야 하기 때문이다. 그 CSRF 토큰은 같은 의존성을 쓰는 `GET /auth/session`이 준다(2, 판정 R26).
   - 웹 화면의 턴은 6단계가 웹 전용 경로로 더한다. 같은 `TurnService`를 부른다(4단계 설계 §3.2).
   - FastAPI 의존성은 셋이다: `api_patient`, `web_patient`, `web_session_optional`. 4단계의 `current_patient`는 `api_patient`가 된다.
2. **CSRF 토큰을 건네는 길(2).**
   - `GET /account/session`(웹 세션)이 `{"csrf_token": …}`를 준다. 6단계 서버 렌더링 폼은 같은 값을 숨은 칸으로 넣는다.
   - 확인은 `X-CSRF-Token` 머리글이나 폼 칸 `csrf_token` 가운데 하나로 한다. 비교는 `hmac.compare_digest`다 [ASVS 3.5.1, 동기화 토큰].
   - **만든 뒤(판정 R26):** `/account/session`은 승인된 환자만 받는다. 그래서 승인 대기 중이거나 회수된 사람이 로그아웃할 토큰을 얻을 길이 없었다. `GET /auth/session`(`web_session_optional`: 저장된 세션이면 승인·수명을 보지 않음)이 같은 `{"csrf_token": …}`를 준다. 세션이 없으면 401이고, 쿠키는 실려 온 것이 맞지 않을 때만 지운다(R13). 활동으로 치지 않으며, 로그아웃처럼 주소별 한도가 없다(3).
3. **속도 제한은 `limits` 라이브러리를 의존성 안에서 직접 쓴다(3, 16) [D].**
   - slowapi를 버린 이유: 턴 의존성(`turn_events`)보다 늦게 돌고, 생성기 경로와 맞지 않고, 미들웨어가 스트리밍과 부딪칠 수 있다.
   - `limits`(slowapi의 바탕 엔진, `MemoryStorage` + 이동 창)를 턴 의존성 첫 줄과 각 의존성 안에서 부른다. 그래서 잠금보다 먼저 거른다.
   - 기준:
     - 인증 전: `/auth/*`와 Bearer 확인 전 단계는 주소 기준이다.
     - 인증 뒤: 환자 기준이다.
     - 값은 §8과 같고, Bearer 시도는 주소당 60회/분이다.
     - /auth/logout에는 주소 제한을 두지 않는다(판정 R17): 로그인 시도로 찬 공용 통 때문에 로그아웃이 막히면 안 되기 때문이다. 로그아웃에 필요한 `/auth/session`도 같다(R26).
   - Caddy 뒤의 실제 주소: `openit-serve`가 uvicorn의 `proxy_headers`와 `forwarded_allow_ips`(설정)를 쓴다. 7단계가 Caddy 주소를 넣는다.
4. **이름 붙은 부품(4).**
   - domain `ports.py`:
     - `IdentityProvider`:
       - `introspect(token) -> Introspection(active, sub, client_id, roles)`
       - `user_status(sub) -> UserStatus | None(enabled, roles)`
       - `create_key_client(owner_sub, label) -> CreatedClient(client_id, client_uuid, secret)`
       - `delete_client(client_uuid)`(없으면 성공)
       - `list_key_clients() -> [(client_id, client_uuid)]`(만든 뒤 더함: 정리 작업이 쓴다)
       - `refresh(refresh_token) -> Tokens | None`(만든 뒤: Keycloak이 refresh 토큰을 거절하면 None)
       - `end_session(refresh_token)`
       - `ping() -> bool`
     - 작업 단위에 `web_sessions`와 `api_keys` 저장소를 더한다.
   - domain `types.py`: `Introspection`, `UserStatus`, `Tokens`, `StoredWebSession`, `StoredApiKey`, `CreatedClient`.
   - application:
     - `AuthService`: `authenticate_bearer`, `authenticate_session`, `start_session(tokens, sub, replace_session_id) -> NewSession(session_id, csrf_token)`(만든 뒤: 주인 `sub`와 바꿀 옛 세션 ID를 받는다), `end_session`
     - `ApiKeyService`
     - 오류: `NotAuthenticated`, `NotApproved`, `CsrfMismatch`, `RateLimited`, `IdentityUnavailable`
   - `patient` 역할 이름은 설정(`patient_role`, 기본 `patient`)이고 `AuthService`가 받는다.
   - Authlib(인가 코드 교환, id_token 검증)은 interfaces의 `/auth/*` 경로 안에만 둔다. 교환 결과 `Tokens`를 `AuthService.start_session`에 넘긴다. Keycloak 서버 대 서버 호출은 adapters `keycloak/`(httpx)다.
5. **설정(5).** `AppSettings`에 더한다. 비밀값은 모두 `SecretStr`다.
   - Keycloak 주소:
     - `keycloak_public_url`: 브라우저가 보는 주소이자 `iss`의 바탕이다.
     - `keycloak_internal_url`: 서버 대 서버 호출에 쓴다.
     - `keycloak_realm`(기본 `openit`)
   - client: `web_client_id`, `web_client_secret`, `backend_client_id`, `backend_client_secret`.
   - 앱 주소: `public_base_url`. 리디렉트 URI는 `public_base_url + /auth/callback`이다.
   - 세션: `session_secret`, `session_idle_minutes`(30), `session_max_hours`(12).
   - 그 밖: `expose_api_docs`(거짓), `forwarded_allow_ips`(`127.0.0.1`), `patient_role`.
   - Keycloak은 `KC_HOSTNAME`을 공개 주소로 두어, 내부 주소로 받은 토큰도 `iss`가 공개 주소다(KC 노트 §3.0). 시험은 두 값을 같은 컨테이너 주소로 준다. 두 주소가 다른 구성의 확인은 7단계 compose 시험의 몫이다.
6. **로그인 뒤 가는 곳(6) [ASVS 1.2.2].**
   - 성공하면 `/`로 간다.
   - `next`는 `/`로 시작하고 `//`나 `/\`로 시작하지 않는 상대 경로만 받는다. 서버 쪽 로그인 캐시에 넣었다가 콜백 때 꺼낸다.
   - 콜백 오류(state 불일치, 코드 교환 실패, id_token 검증 실패)는 400 문제 상세다. 이때 `auth:callback`으로 남긴다.
7. **로그아웃은 Keycloak 세션까지 끝낸다(7).** 서버 대 서버로 `POST {internal}/realms/{r}/protocol/openid-connect/logout`을 부른다(`refresh_token` + client 인증). 이것은 SSO 세션을 끝낸다. 같은 PC에서 다음 로그인 때 비밀번호를 다시 묻는다. 그 뒤 표의 행을 지우고 쿠키를 지운다.
8. **관리자가 임시 비밀번호로 환자 계정에 들어갈 수 있다(8).**
   - Q42의 임시 비밀번호 발급(`manage-users`)으로 관리자가 환자 계정에 로그인할 수 있다. 대리 로그인을 막아도 이 길은 남는다. §2 반목표를 기술로 완전히 막을 수는 없다.
   - 남은 위험으로 문서에 적는다(ADR 0010).
   - 보완:
     - Keycloak 관리 이벤트 기록을 켠다(누가 언제 비밀번호를 바꿨는지).
     - 임시 비밀번호는 다음 로그인 때 반드시 바꾸게 한다.
     - 관리자가 스스로 `impersonation`이나 `realm-admin`을 얻지 못하는지 통합 시험으로 본다.
   - 이 위험을 받아들일지는 §16에서 사용자에게 묻는다.
9. **관리자 콘솔 권한(9).**
   - 관리자에게 `view-realm`을 더한다. 역할 목록을 보고 부여하는 데 필요하다(KC 노트 §4.6).
   - 통합 시험에서 관리자 계정으로 다음을 확인한다:
     - 역할 부여(승인)
     - 잠금 해제
     - 임시 비밀번호 발급
     - 역할 회수
10. **API 키 주인과 정합성(10).**
    - 주인이 없거나 비활성: 401이다. 주인에게 역할이 없으면 403이다.
    - 발급 순서:
      1. Keycloak client를 만든다.
      2. 행을 넣는다.
      3. 행을 넣지 못하면 client를 지운다(최선 노력).
    - 폐기 순서: Keycloak에서 지우고(404도 성공), 그 뒤 행을 지운다.
    - 매일 정리 작업이 두 경우를 정리한다. 주인이 Keycloak에 없는 행과 client를 지우고, `key-` 접두사인데 표에 없는 client도 지운다.
    - 5개 한도는 `pg_advisory_xact_lock(주인 해시)` 안에서 센다. 만든 뒤: 메모리 구현에는 잠금이 없다(판정 R3). 시험용 대역이고, 실제로 지키는 것은 PostgreSQL 잠금이다.
11. **"누가"의 한계(11) [R §9, ASVS 16.2.1].**
    - 앱 로그는 R §9 칸만 쓰므로 실패한 사람을 담지 않는다. Keycloak 이벤트와 시각으로 맞춘다.
    - 앱이 스스로 판정하는 실패(승인 안 됨, CSRF, 속도 제한)는 누구인지 앱 로그로 되찾을 수 없다. 이것은 R §9이 정한 것이고 점검표에 예외로 적는다.
    - `error_kind`를 더한다: `auth:session_expired`, `auth:unknown_session`, `auth:unknown_key`, `auth:callback`.
    - 콜백 실패의 원인 예외가 있으면 `auth:callback:<예외 클래스>`로 남긴다. 메시지는 남기지 않는다. 틀린 client secret과 닿지 않는 Keycloak을 운영자가 가릴 수 있게 하기 위해서다(판정 R18).
12. **ASVS 결정(12).**
    - 13.2.1(같은 서버 안 서비스 사이 인증): R §10·Q23의 "같은 서버 안 연결은 예외"로 답이 이미 있다.
    - 16.4.3(로그를 다른 시스템으로 보냄): 서버는 한 대다(R §9 Q9). 서버 밖 사본은 운영자 몫이다(R §9 백업과 같은 방식). 예외로 적는다.
    - 13.3.1(비밀값 관리): 설치 설정 파일(R Q59)이다. 파일 권한과 compose 비밀값은 7단계다.
    - 3.5.4와 관리자 OTP는 §16에서 묻는다.
    - 점검표에 결정이 남은 다른 항목이 있으면 같은 방식으로 요구사항에서 답을 찾는다. 찾지 못하면 [D]로 정하고 사용자 보고에 올린다.
13. **realm 갱신(13).**
    - realm 가져오기는 첫 기동 때만 된다. 설치 뒤의 realm 변경은 선언형 도구 `keycloak-config-cli`(adorsys, 업계 표준)로 같은 JSON을 다시 적용한다. compose의 일회성 서비스로 7단계가 넣는다 [R §9 갱신 Q49].
    - 5단계 시험은 가져오기를 쓴다.
14. **realm 세부(14).**
    - `fullScopeAllowed`는 기본값(참)이다. 거짓에 명시 매핑을 두는 구성은 검증되지 않았다(KC 노트).
    - `openit-web`과 API 키 client는 audience 범위를 client의 기본 범위로 직접 가진다. realm 기본 범위는 새 client에만 붙기 때문이다.
    - API 키 client는 `create_key_client`가 이 범위를 붙여 만든다.
    - `offline_access`를 기본 역할에서 뺀다. 오프라인 토큰을 쓰지 않는다.
15. **비밀번호 정책(15) [D].**
    - 정책은 `length(15) and notUsername and notEmail and passwordHistory(3) and passwordBlacklist(openit-common-passwords.txt)`다. OTP가 선택이라 비밀번호가 단일 요소인 경우가 많다. NIST SP 800-63B-4는 단일 요소 비밀번호를 최소 15자로 요구하고, ASVS 6.2.1은 15자를 강하게 권한다.
    - `passwordBlacklist`의 파일은 Keycloak 데이터 폴더에 둔다. 시험용 파일은 저장소에 두고, 운영용 목록은 7단계가 넣는다.
16. **`openit-serve`가 Caddy 뒤 주소를 믿는 범위(16):** §15.3과 같다.
17. **import 계약과 도구(17).**
    - `authlib`, `itsdangerous`, `limits`, `cachetools`를 domain·application 금지 계약에 더한다. 새 router는 router 계약에 넣는다.
    - Keycloak 어댑터는 `httpx`를 쓴다. Authlib의 httpx 경고는 기록만 한다.
    - 로그인 캐시는 `cachetools.TTLCache`(표준 TTL 캐시)를 Authlib의 캐시 인터페이스로 감싼 것이다. 수명은 10분이다.
18. **쿠키와 세션 세부(18).**
    - 로그인 중 쓰는 `SessionMiddleware` 쿠키: 이름 `__Host-openit_login`, `https_only`, `max_age=600`, `same_site="lax"`.
    - 새 로그인 콜백에서 이미 세션 쿠키가 있으면 그 행을 먼저 지운다 [ASVS 7.2.4].
    - 401 응답은 세션 쿠키를 지운다(판정 R13으로 좁혀짐, 20).
    - 활동 중에는 5분마다 refresh로 Keycloak 세션도 이어진다. 그래서 두 비활동 시계는 최대 토큰 수명(5분)만큼만 어긋난다.
    - `no-store`는 `/healthz`·`/readyz`를 뺀 모든 응답에 붙인다.
19. **O1(19).** `serve.main()`이 uvicorn을 띄우기 전에 `AppSettings()`를 만들어 본다. 오류면 `OPENIT_*` 이름만 출력하고 2로 끝낸다.
20. **구현 중 판정으로 동작이 바뀐 것(20).** 위 장들과 어긋나면 이 항목을 따른다.
    - **R13(§6, §15.18):** 세션 쿠키는 웹 경로의 쿠키 인증이 실패했고 그 요청에 쿠키가 실렸을 때만 지운다. API(Bearer) 401은 쿠키를 건드리지 않는다. 다른 사이트의 링크가 환자를 로그아웃시키면 안 되기 때문이다. 로그아웃도 쿠키가 실린 요청에서만 지운다(R16).
    - **R14(§6, §15.2):** 쿠키 인증 경로는 `Form()`·`File()` 매개변수를 선언하지 않는다. 폼은 `csrf_token_from`(파일 없음, 작은 한도)으로만 읽는다. 선언한 JSON 본문은 허용한다(메모리, 크기는 Caddy).
    - **R17(§8, §15.3):** `/auth/logout`에는 주소별 속도 제한을 두지 않는다.
    - **R20(§15.10):** 정리 작업은 주인 확인 중 Keycloak 오류가 하나라도 나면 행을 하나도 지우지 않는다(`cleanup:idp_unavailable`). 서로 다른 주인이 둘 이상인데 모두 없다고 나오면 역시 지우지 않는다(`cleanup:all_owners_missing`). 삭제는 되돌릴 수 없고 정리는 매일 다시 돌기 때문이다.
    - **R28(§15.10):** 위 두 경우에는 그 실행을 거기서 끝낸다. 행이 없는 `key-` client도 지우지 않는다(다른 DB를 보는 앱이라면 그것이 realm의 모든 키다). 또 주인 없는 행은 그 `client_id`가 처음 받은 client 목록에 있을 때만 지운다.

21. **ASVS 점검표를 쓰며 찾은 틈을 5단계에서 닫는다(판정 R21).** 위 장들과 어긋나면 이 항목을 따른다.
    - **realm(§4, §15.14):**
      - 필수 동작 `UPDATE_PASSWORD`, `CONFIGURE_TOTP`, `delete_credential`의 `max_auth_age`는 0이다. 복구 코드 필수 동작은 끈다.
      - 내장 client `account`의 표준 흐름을 끈다. 계정 화면은 `account-console`로 로그인하므로 그대로 동작한다.
      - realm의 RSA 키(서명 RS256, 암호화 RSA-OAEP)는 3072비트다.
      - `openit-web`의 client 범위는 `basic`, `roles`, `openit-backend-audience`다. 앱이 쓰지 않는 `profile`, `web-origins`, `acr`는 뺐다.
    - **API 키 client(§15.14):** `fullScopeAllowed`는 거짓이고, client 범위는 `openit-backend-audience` 하나다. realm 기본·선택 범위와 `service_account` 범위를 두지 않는다.
    - **vLLM client:** 리디렉트를 따르지 않는다.
    - **로그인(§3, §5):** 앱이 256비트 `nonce`를 만들고, 인가 요청에 `prompt=login`을 보낸다. `prompt`는 브라우저를 거치므로 뺄 수 있다. 그래서 앱은 로그인 시작 때를 서버의 로그인 캐시에 두고, 콜백에서 ID 토큰의 `auth_time`이 그보다 5초(시계 오차, Q87에서 30초를 줄임) 넘게 앞서거나 없으면 400(`auth:callback:StaleAuthentication`)으로 거절한다. SSO 세션이 살아 있어도 다시 인증해야 앱 세션이 생긴다.
    - **로그(§9):** 남의 것이거나 없는 문진·API 키의 404는 `refused:not_found`, 입력 검증 422는 `refused:invalid_input`, API 키 한도는 `refused:key_limit`이다. 누구인지, 무엇인지는 남기지 않는다. 없는 경로의 404와 405는 남기지 않는다.

22. **고치지 않는 Keycloak 동작과 남은 방어(판정 R22).**
    - Keycloak 제품의 동작은 고치지 않고 점검표에 예외로 적어 사용자 결정 목록에 올린다: 쿠키 이름과 속성, 내장 화면 client의 `/*` 리디렉트와 refresh 회전 없음, TOTP 앞뒤 1칸, TOTP와 로그인 쿠키의 HMAC-SHA-1, 동의 화면 없음, 세션 목록에서 재인증 없음, TOTP 시드 길이.
    - 크리덴셜 스터핑과 자동 가입의 방어는 7단계 프록시의 속도 제한이 맡는다. 앱의 `auth` 한도는 Keycloak의 로그인 화면에 닿지 않는다.
    - Keycloak 계정 REST API의 OTP 삭제(재인증 없음)는 7단계가 프록시에서 막는다. `DELETE` `/realms/openit/account/credentials/*`와 `/realms/openit/account/v1alpha1/credentials/*`를 끝의 `/` 유무와 함께 막는다(판정 R23).

23. **§10의 "4·5단계 몫은 충족이거나 예외"에서 벗어난 것(판정 R23~R25).**
    - 7단계로 넘긴다. 아래 사실은 배포와 로그 층이 생기기 전에는 만들거나 확인할 수 없다(R24).
      - 6.3.4: master realm의 bootstrap 관리자 삭제, 관리자 권한을 준 뒤 로그아웃하는 절차
      - 7.4.2(L1): 계정을 끈 뒤 세션을 끝내는 운영 절차. 사용자 결정 목록에 올린다.
      - 11.1.1: 서비스마다 DB 계정(compose)
      - 14.2.4: 바깥 TLS, Keycloak 이벤트 보존 기한, 백업 접근 통제
      - 16.2.3: Caddy, PostgreSQL, vLLM의 로그 목록
      - 16.2.4: 로그 처리기와 Keycloak 로그 형식
    - 7.5.1은 7단계의 프록시 차단으로 넘긴다(R23). 프록시가 생기기 전에는 배포가 없고, 지금 막으려면 환자에게 필요한 계정 화면을 없애야 할 것으로 본다.
    - 10.4.11은 `openit-web`에 대해 예외다(R25). 토큰에 사용자의 역할이 모두 담긴다. `fullScopeAllowed`를 끄는 구성은 26.8.2에서 확인하지 않았다.

24. **만들며 정한 값(판정 R29).** API 키 이름은 1~64자(제어 문자 없음), 진행 중 로그인 캐시는 10,000건, 비밀값 설정 셋은 빈 문자열을 받지 않음, `next`는 2,048자 이하, 접근 토큰은 만료 10초 전에 끝난 것으로 봄, CSRF를 보지 않는 메서드는 GET·HEAD·OPTIONS, realm은 잠금 시간 값(대기 증가 60초·최대 900초, 1초 안 연속 실패는 60초, 기록 12시간)과 `bruteForceStrategy=MULTIPLE`, `duplicateEmailsAllowed=true`, `rememberMe=false`, `sslRequired=external`, `adminEventsDetailsEnabled=true`다.

## 16. 사용자 결정(2026-11-29)

§12와 §4·§15의 [U 대기]는 아래로 정해졌다.

1. **관리자 계정은 OTP 필수다 [U Q83].**
   - realm의 관리자 사용자에게 `CONFIGURE_TOTP` 필수 동작을 건다.
   - 관리자 역할을 가진 사용자는 OTP 없이 로그인하지 못한다.
   - 환자는 Q16대로 선택이다.
   - 통합 시험: OTP를 설정하지 않은 관리자는 OTP 설정 화면으로 보내진다.
2. **Keycloak은 앱과 다른 호스트 이름이다 [U Q84, ASVS 3.5.4].**
   - `keycloak_public_url`은 `https://auth.<도메인>` 꼴이다.
   - 전체 설계 §5의 "Caddy: /auth → keycloak"는 "Caddy: auth.<도메인> → keycloak, <도메인> → app"으로 바꾼다.
   - 쿠키는 `__Host-`라 호스트 사이에 나뉘지 않는다.
3. **임시 비밀번호의 남은 위험은 기록과 함께 받아들인다 [U Q85].**
   - ADR 0010에 위험과 보완을 적는다.
   - 보완: 관리 이벤트 기록, 임시 비밀번호는 다음 로그인 때 반드시 바꿈.
4. **운영자는 서버 명령으로 한 환자의 API 키를 모두 폐기한다 [U Q86, 2026-11-29].**
   - API 키는 비밀번호를 바꿔도 남고, 회수나 비활성화는 키를 잠시 막을 뿐이다. 그래서 계정 사고 대응에 한 단계를 넣는다.
   - 명령은 `openit-admin keys revoke --owner <Keycloak 사용자 ID>`다. 종료 코드는 0 폐기, 1 키 없음, 2 설정 오류, 3 인증 서버 실패다.
   - 순서는 `patient` 역할 빼기, 폐기, 모든 세션 로그아웃, 비밀번호 재설정, 다시 승인이다(세션 로그아웃은 Q87의 19번에서 더함). 명령은 앱과 다른 프로세스라 앱의 잠금을 공유하지 않는다. 순서는 절차에 적고 명령이 강제하지 않는다(ADR 0010 남은 위험 4).
5. **ASVS 예외와 남은 위험 20건을 항목별로 정했다 [U Q87, 2026-11-29].** 근거와 대안은 `docs/research/asvs-exception-options.md`, 항목별 결정은 점검표의 "사용자 결정"이다. 위 장(§4, §12, §15.14, §15.18, §15.21~§15.23, 판정 R5·R25)과 어긋나면 이 항목을 따른다.
   - **14:** `openit-web`은 `fullScopeAllowed`가 거짓이고 realm 역할 `patient`만 `scopeMappings`로 연결한다. realm 파일 가져오기로 됨을 26.8.2에서 확인했다. 10.4.11은 충족이다(R25를 뒤집음).
   - **16:** `security-admin-console`은 쿠키 단계가 없는 전용 흐름 `openit admin console`에 고정 id로 묶는다. OTP 규칙은 `openit browser`와 같다. 환자의 흐름은 그대로다. 관리자는 새 전용 계정으로 만든다(7단계 운영 절차).
   - **6:** `revokeRefreshToken` 참, 재사용 0(R5를 뒤집음). 앱은 세션 ID 해시마다 잠금을 걸어 한 번만 갱신한다(ADR 0011).
   - **20:** 로그인 `auth_time`의 시계 오차는 5초다.
   - **18:** 7단계의 프록시는 Caddy 대신 nginx의 `limit_req`를 쓴다. Traefik 등이 필요한 기능을 모두 하면서 결합성이 더 좋으면 그것을 쓴다(`docs/research/reverse-proxy-choice.md`). 비교 결과 nginx로 정했다(ADR 0012).
   - **그 밖:** 1~5, 7~13, 17, 19는 받아들였고, 따라오는 일(설치 문서, 안내 문구, vLLM `--api-key`, 로그 설정 자리, 비밀값 관리, 사고 대응)은 6·7단계의 carryover에 있다. 15는 Q86이다.
