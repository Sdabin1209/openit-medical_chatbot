# Keycloak·Authlib 계정/보안 검증 노트 (openit 5단계용)

- 조사일: 2026-11-29. 아키텍처 설계 §9와 ADR 0005가 이미 정한 구조(Keycloak, 요청마다 토큰 검사, BFF + 서버 쪽 세션, API 키 = client credentials)를 다시 정하지 않고 사실만 검증했다.
- 대상 버전: **Keycloak 26.8.2**(GitHub 릴리스 2026-11-05, prerelease 아님), **Authlib 1.9.10**(PyPI 2026-11-20), **testcontainers 4.15.0**(PyPI 2026-07-24).
- 환경: 저장소 밖 `/tmp/kc/`(실험 스크립트), `/tmp/rs2/`(새 venv, Python 3.12, `-I`로 실행). 이 PC의 Docker 28.5.1에서 `quay.io/keycloak/keycloak:26.8.2`를 `start-dev`로 띄워 확인했고, 끝난 뒤 컨테이너를 모두 지웠다(`docker ps -a` 빈 목록).
- 표기:
  - **(문서)** 공식 문서를 읽었다.
  - **(소스)** GitHub 태그 `26.8.2` 소스나 설치한 패키지 소스를 읽었다.
  - **(PyPI)** `https://pypi.org/pypi/<패키지>/json` 메타데이터다.
  - **(실행)** 컨테이너나 스크립트로 직접 돌려 확인했다.
  - **(미검증)** 확인하지 못했다.
- 출처 약칭:
  - `[KC-rel]` = https://github.com/keycloak/keycloak/releases (API `releases?per_page=8`)
  - `[KC-quay]` = https://quay.io/repository/keycloak/keycloak?tab=tags
  - `[KC-db]` = https://www.keycloak.org/server/db
  - `[KC-imp]` = https://www.keycloak.org/server/importExport ("Importing a Realm during Startup")
  - `[KC-boot]` = https://www.keycloak.org/server/bootstrap-admin-recovery
  - `[KC-up268]` = https://github.com/keycloak/keycloak/blob/26.8.2/docs/documentation/upgrading/topics/changes/changes-26_8_0.adoc
  - `[KC-aud]` = https://github.com/keycloak/keycloak/blob/26.8.2/docs/documentation/server_admin/topics/admin-console-permissions/admin-api-audience.adoc
  - `[KC-intro]` = https://github.com/keycloak/keycloak/blob/26.8.2/services/src/main/java/org/keycloak/protocol/oidc/AccessTokenIntrospectionProvider.java
  - `[KC-root]` = https://github.com/keycloak/keycloak/blob/26.8.2/services/src/main/java/org/keycloak/services/resources/admin/AdminRoot.java
  - `[KC-pm]` = https://github.com/keycloak/keycloak/blob/26.8.2/services/src/main/java/org/keycloak/services/resources/admin/ProtocolMappersResource.java
  - `[KC-jpa]` = https://github.com/keycloak/keycloak/blob/26.8.2/model/jpa/src/main/java/org/keycloak/models/jpa/JpaClientProviderFactory.java
  - `[KC-pwd]` = https://www.keycloak.org/docs/latest/server_admin/#_password-policies
  - `[KC-bf]` = https://www.keycloak.org/docs/latest/server_admin/#threat-brute-force
  - `[AL-src]` = 설치한 `authlib/integrations/starlette_client/{apps,integration}.py`, `base_client/{framework_integration,registry,sync_app}.py`
  - `[TC-src]` = 설치한 `testcontainers/community/keycloak/__init__.py`

## 0. 현재 버전 한눈에

| 항목 | 값 | 근거 |
|---|---|---|
| Keycloak 최신 안정판 | 26.8.2 (2026-11-05). 앞은 26.8.1(2026-10-13), 26.8.0(2026-10-01), 26.7.5 | (소스) `[KC-rel]` |
| 컨테이너 이미지 | `quay.io/keycloak/keycloak:26.8.2` (태그 `26.8`, `latest`, 리비전 `26.8.2-0`~`-3`도 있음) | (문서) `[KC-quay]`, (실행) pull 성공, 로그 `Keycloak 26.8.2 on JVM (powered by Quarkus 3.40.1.1)` |
| 지원 DB | PostgreSQL 14~18, 시험 기준 버전 18. 설치 묶음의 `postgres:18`과 맞는다 | (문서) `[KC-db]` 표 |
| Authlib | 1.9.10, `requires_python >=3.10` | (PyPI) |
| testcontainers | 4.15.0, `requires_python >=3.10` | (PyPI) |
| python-keycloak (testcontainers 모듈이 쓴다) | 7.1.1 (2026-02-15) | (PyPI) |

- 패치 버전은 고정한다: `quay.io/keycloak/keycloak:26.8.2`. `latest`나 `26.8`은 쓰지 않는다. 26.8 계열에서 아래 3절·1.1절처럼 기본 동작이 바뀐 것이 이미 여럿 있다 (문서) `[KC-up268]`.
- Keycloak 서버는 `start`(운영)에서 호스트 이름과 TLS 설정을 요구한다. 이 노트는 `start-dev`로만 확인했다. 운영용 `start` 플래그와 Caddy 뒤 프록시 설정은 **(미검증)**이다.

## 1. 이미지, realm 가져오기, 첫 관리자

### 1.1 realm 가져오기

- `start`와 `start-dev`에 `--import-realm`을 주면 서버가 `data/import` 디렉터리의 `.json` 일반 파일을 모두 읽는다. 하위 디렉터리는 무시한다. 컨테이너에서는 `/opt/keycloak/data/import`다 (문서) `[KC-imp]`.
- 실제로 `-v ./import:/opt/keycloak/data/import:ro`로 마운트하고 `start-dev --import-realm`을 돌리자 로그에 `Realm 'openit' imported`, `KC-SERVICES0030: Full model import requested. Strategy: IGNORE_EXISTING`이 나왔다 (실행).
- **realm이 이미 있으면 가져오기는 건너뛴다.** 첫 기동에서만 적용되므로, 이후 realm 설정 변경(갱신)은 파일 교체로 되지 않는다. 변경은 Admin REST나 `kcadm`으로 하거나, 갱신 절차에 별도 단계를 둬야 한다 (문서) `[KC-imp]`, (실행) 로그의 `IGNORE_EXISTING`.
- realm 파일 안의 `${ENV_NAME}` 자리표시자는 환경 변수 값으로 치환된다. 어떤 변수든 참조할 수 있으므로 비밀값은 환경 변수로 넣되 노출에 주의하라고 문서에 적혀 있다. 치환 동작 자체는 직접 돌리지 않았다 (문서) `[KC-imp]`, (미검증: 실행).
- 부분 내보내기(`POST /admin/realms/{r}/partial-export?exportClients=false&exportGroupsAndRoles=true`)로 설정 견본 JSON을 뽑을 수 있다. 결과에 `components`의 `org.keycloak.userprofile.UserProfileProvider`(사용자 프로필)와 `defaultRole`이 들어 있다 (실행). 같은 JSON을 새 realm 이름으로 `POST /admin/realms`로 되먹이는 시험은 409(중복 리소스)로 끝나 끝까지 확인하지 못했다 (미검증).

### 1.2 첫 관리자

- 첫 기동에서만, master realm이 아직 없을 때만 `KC_BOOTSTRAP_ADMIN_USERNAME`/`KC_BOOTSTRAP_ADMIN_PASSWORD`(또는 `--bootstrap-admin-username/--bootstrap-admin-password`)로 **임시** 관리자가 master realm에 만들어진다 (문서) `[KC-boot]`.
- 실제 로그: `KC-SERVICES0077: Created temporary admin user with username bootadmin` (실행).
- 이 계정은 문서가 "임시"라고 못 박는다. 영구 관리자를 만든 뒤 수동으로 지우라고 하고, 관리 콘솔이 경고 배너를 띄운다 (문서) `[KC-boot]`.
- 서버를 띄우기 전에 `bootstrap-admin user --username X --password:env PASS_VAR` 명령으로 만들 수도 있다. 이 경우 나중의 기동 옵션은 무시된다 (문서) `[KC-boot]`.
- "첫 관리자 비밀번호를 한 번만 보여 준다"(요구사항 §9)와의 관계:
  - 설치 스크립트나 compose 쪽이 비밀번호를 난수로 만들어 `KC_BOOTSTRAP_ADMIN_PASSWORD`로 주고, 같은 값을 설치 끝에 한 번 출력하는 방식이 가장 단순하다. 이때 비밀번호는 컨테이너 환경 변수에 남는다(`docker inspect`로 보인다는 것은 Docker의 일반 동작이며 이 노트에서 따로 시험하지 않았다, 미검증).
  - 이 계정은 **master realm**의 운영자용이고, 환자 승인을 하는 `openit` realm 관리자와 다르다. 요구사항 §2는 관리자가 Keycloak 관리 화면에서 승인과 임시 비밀번호 발급을 한다고 했으므로, `openit` realm에 사용자 관리 전용 관리자(4.6절)를 따로 두는 선택지를 설계가 고려해야 한다. 어느 쪽으로 할지는 설계 판단이라 여기서 정하지 않는다.
  - 임시 관리자를 지우고 영구 관리자로 바꾸는 것이 문서의 권장이다. 설치 스크립트가 이를 자동화할지는 (미검증)이다.

## 2. 회수 의미론 (가장 중요)

실험 구성: realm `openit`, 공개되지 않은(confidential) 로그인 client `openit-web`(표준 흐름 + PKCE `S256`), 액세스 토큰 수명 300초, 사용자 `alice`(realm role `patient` 부여), 토큰은 **인가 코드 + PKCE로 실제 로그인**해서 받았다(비밀번호 grant 토큰도 같은 결과). 호출은 모두 `POST /realms/{r}/protocol/openid-connect/token/introspect`이고, client 인증은 `openit-web`의 secret이다 (실행).

### 2.1 결론 먼저

- **역할을 회수해도 introspection은 `active: true`를 돌려준다. 그러나 응답의 `realm_access.roles`는 현재 값이다.** 토큰(JWT) 안에는 옛 역할 `patient`가 그대로 있지만, introspection 응답에서는 `patient`가 빠졌다. Keycloak이 토큰을 살아 있는 세션과 현재 역할 매핑으로 다시 만들어(`transformIntrospectionAccessToken`) 응답하기 때문이다 (실행), (소스) `[KC-intro]` 163행 부근.
  - 수명이 남아 있어도(300초 중 몇 초) 회수 직후 호출에서 `patient`가 빠진 응답이 나왔다 (실행).
  - 같은 토큰으로 `userinfo`를 부르면 역할 회수 뒤에도 200이다 (실행). `userinfo`는 회수 확인 수단이 못 된다.
  - 같은 사용자의 refresh 토큰으로 새 토큰을 받으면 `patient`가 없는 토큰이 나온다 (실행).
- 따라서 **웹 로그인 토큰은 introspection 한 번으로 "활성 + 지금 patient 역할 보유"를 모두 확인할 수 있다.** 별도의 Admin REST 역할 조회가 필요 없다. 단 아래 2.5절의 전제(대상 client가 토큰 `aud`에 있어야 함, 역할이 client 범위에 포함되어야 함)를 지켜야 한다.
- 이 "역할이 현재 값"이라는 동작을 문서가 명시하는지는 찾지 못했다. 소스와 실행으로만 확인했다. 그래서 요청마다 `patient`가 응답에 있는지 보는 검사를 **통합 테스트로 고정**해야 한다 (권장 참조).

### 2.2 사용자 쪽 사건별 결과 (사용자 로그인 토큰)

| 사건 | introspection | 비고 |
|---|---|---|
| 발급 직후 | `active: true`, `realm_access.roles`에 `patient` | (실행) |
| 관리자가 `patient` 역할 제거 | `active: true`, **`patient` 없음** | (실행) 위 2.1 |
| 관리자가 사용자 비활성화(`PUT /users/{id}` `enabled:false`) | `active: false` | (실행) 같은 토큰, 수명 안 지남. 소스에 `isUserValid` 검사 `[KC-intro]` 223행 부근. `userinfo`는 401 |
| 비활성 상태로 새 로그인 | `invalid_grant: Account disabled` | (실행) |
| 다시 활성화 | 이전 세션의 토큰은 이미 `false`였으나, **새로 발급한 토큰은 `true`** | (실행) |
| 관리자가 그 사용자의 세션 전부 로그아웃(`POST /users/{id}/logout`) | `active: false` | (실행) |
| 세션 하나 삭제(`DELETE /sessions/{sid}`) | `active: false` | (실행) |
| 사용자 삭제(`DELETE /users/{id}`) | `active: false` | (실행) |
| SSO 세션 유휴 만료(realm `ssoSessionIdleTimeout`=10초, 토큰 수명은 300초) | 19초 뒤 `active: false`. refresh는 `400 Token is not active` | (실행) 토큰 수명이 남아 있어도 세션이 끝나면 비활성 |

- 비활성화가 바로 듣는다는 것은 요구사항 §2("회수하면 로그인과 API 키가 바로 막힌다")의 "잠금"에도 쓸 수 있다는 뜻이다.
- 무차별 대입 보호로 잠긴 사용자(4.4절)는 이 표에서 따로 시험하지 않았다. 잠긴 사용자의 기존 토큰이 어떻게 되는지는 (미검증)이다.

### 2.3 client credentials 토큰 (API 키)

실험 구성: 환자 전용 client `key-alice-1`(서비스 계정 켬, 표준 흐름 끔). `client_credentials`로 받은 토큰은 `sid`가 없고(세션 없음), `azp`/`client_id`가 `key-alice-1`, `preferred_username`이 `service-account-key-alice-1`이다 (실행).

| 사건 | introspection | 비고 |
|---|---|---|
| 발급 직후 | `active: true` | 단, **토큰 `aud`에 introspection을 부르는 client가 있어야 한다**(2.5절). 없으면 `active:false` (실행) |
| 서비스 계정 사용자에게 `patient` 역할 부여 후 새 토큰 | 응답에 `patient` 있음 | (실행) |
| 그 역할 제거 | `active: true`, `patient`만 빠진 현재 값 | (실행) 사용자 토큰과 같은 동작 |
| 서비스 계정 사용자 비활성화 | `active: false`, 다시 켜면 `true` | (실행) |
| client 비활성화(`PUT /clients/{id}` `enabled:false`) | `active: false`. 새 토큰 요청은 `invalid_client` | (실행). 26.8부터 비활성 client는 토큰 `aud`에도 안 들어간다 (문서) `[KC-up268]` |
| client secret 재발급(`POST /clients/{id}/client-secret`) | 옛 secret으로 새 토큰은 `unauthorized_client`. **이미 받은 토큰은 계속 `active: true`**(수명까지) | (실행) secret 재발급은 즉시 차단 수단이 아니다 |
| client 삭제(`DELETE /clients/{id}`) | `active: false` | (실행) |

- **환자 본인(소유자)을 비활성화해도 그 환자의 API 키 토큰은 계속 활성이다.** API 키 토큰의 주체는 서비스 계정이지 환자가 아니기 때문이다 (실행으로 서비스 계정 쪽 사건만 확인, 소유자 쪽은 구조상 추론). 소유자 회수를 API 키에 반영하려면 소유자를 별도로 조회해야 한다(2.4절).
- API 키 client가 환자와 대응된다는 정보는 Keycloak이 알아서 연결해 주지 않는다. 이름 규칙이나 client 속성으로 우리가 둔다(3.4절).

### 2.4 요청마다 해야 할 최소 검사 (ADR 0005 구체화)

- **웹 세션(BFF가 서버 쪽에 들고 있는 액세스 토큰):** introspection 한 번. `active == true`이고 `realm_access.roles`에 `patient`가 있으면 통과 (실행 2.2절). 별도 Admin REST 호출은 필요 없다.
- **API 키(Bearer 토큰):** introspection 한 번으로 client 활성, 서비스 계정 활성, 토큰 유효를 확인한다. 거기에 더해 **소유 환자의 현재 상태**를 봐야 ADR 0005의 "API 키면 대응된 환자가 지금 문진 역할을 가졌는지"가 충족된다.
  - 소유자 조회: `GET /admin/realms/{r}/users/{ownerId}`의 `enabled`와 `GET /admin/realms/{r}/users/{ownerId}/role-mappings/realm/composite`(효과적인 역할, 합성·상속 포함)에 `patient`가 있는지 (실행, `view-users` 권한 필요: 3.5절).
  - `GET .../role-mappings/realm`은 **직접 매핑만** 준다. `default-roles-openit` 같은 합성 역할 안의 역할은 안 나온다. 문진 역할이 직접 매핑이면 둘 다 되지만, 합성 역할이나 그룹으로 줄 가능성이 있으면 `/composite`를 써야 한다 (실행).
  - `ownerId`는 우리 DB의 API 키 표나 client 속성에서 가져온다(3.4절). 매 요청마다 Keycloak에 client를 조회하지 않아도 되게 DB에 둔다.
- 대안으로 API 키 서비스 계정에 `patient` 역할을 직접 주면 introspection만으로 되지만, 소유자 회수 때 그 환자의 모든 키 서비스 계정에서 역할을 빼야 한다. 반영이 늦어지거나 빠지면 회수가 안 막힌다. 그래서 소유자 조회 방식이 더 안전하다고 본다 (설계 판단은 이 노트 범위 밖).
- 두 호출 모두 같은 서버 안 내부망 호출이다. 호출 지연은 이 노트에서 측정하지 않았다 (미검증).

### 2.5 introspection이 `active: false`만 줄 때의 함정 (둘 다 실제로 맞닥뜨렸다)

- **호출하는 client가 토큰 `aud`에 있어야 한다.** 아니면 이유 없이 `{"active": false}`다. 서버 로그에는 `error="invalid_token", reason="Client 'openit-web' is not in the token audience"`가 `INTROSPECT_TOKEN_ERROR`로 남는다 (실행). 소스에서 `verifyAudience()`가 인증한 client의 `clientId`가 `aud`에 있는지 본다 (소스) `[KC-intro]` 326행 부근. 서버 전체 또는 client별로 이 검사를 끄는 옵션(`allowTokenIntrospectionWithoutAudienceCheck`)이 있으나 끄지 않는다.
  - 해결: realm 기본 client scope에 oidc 대상(audience) 매퍼를 둔다. 이름 `openit-api` 범위를 만들고 매퍼 `oidc-audience-mapper`(`included.client.audience` = app의 client, `access.token.claim` = true, `introspection.token.claim` = true), 그리고 `PUT /admin/realms/{r}/default-default-client-scopes/{scopeId}`로 realm 기본으로 올렸다. 그러면 새로 만든 API 키 client가 이 범위를 자동으로 받아, 토큰 `aud`가 `['openit-app','account']`로 나오고 `openit-app`이 introspection을 부르면 `active: true`가 된다 (실행).
  - API 키 client 생성 때마다 `POST /clients/{id}/protocol-mappers/models`로 매퍼를 붙이는 방식은 `manage-clients`만 가진 계정으로는 403이다(3.5절). 이 realm 기본 범위 방식이 필요하다.
- **역할이 client의 범위(scope)에 들어 있어야 토큰과 introspection에 실린다.** 이 실험에서는 client의 `fullScopeAllowed`(기본 true)로 모든 realm role이 실렸다. 서버 로그가 **"`Full scope allowed` 스위치는 deprecated이며 앞으로 제거된다"**고 경고한다 (실행). 제거되면 `patient` 역할을 client의 범위 매핑(`/clients/{id}/scope-mappings/realm`)이나 client scope로 명시해야 `realm_access`에 나온다. 5단계에서 처음부터 `fullScopeAllowed: false` + 범위 매핑으로 두는 편이 낫다. 이 구성으로 다시 돌려 보지는 않았다 (미검증).
- introspection을 부르는 client 인증은 `client_secret_basic`(HTTP Basic)과 본문 `client_id`+`client_secret` 둘 다 쓸 수 있었다 (실행).

## 3. API 키: Admin REST 호출

26.8에서 Admin REST를 부르려면 먼저 3.0절을 지켜야 한다. 이후 호출은 모두 `Authorization: Bearer <app의 서비스 계정 토큰>`이고 기본 경로는 `/admin/realms/openit`이다 (실행).

### 3.0 Admin API 토큰 요건 (26.8, 기본 켜짐)

- 자기 client로 받은 토큰으로 Admin REST를 부르면 `kc-admin-api` client scope가 없을 때 **401**이다. 토큰에 Admin API 대상(`aud` = realm Admin API 기본 URL)과 `scope`에 `kc-admin-api`가 있어야 한다 (문서) `[KC-aud]`, (소스) `[KC-root]` 213~231행, (실행: 이 scope 없이 401, 붙이고 200).
- 해결: 내장 client scope `kc-admin-api`(realm에 이미 있고 optional도 default도 아님)를 app client에 **default**로 붙인다: `PUT /admin/realms/openit/clients/{appId}/default-client-scopes/{scopeId}` (실행, 204).
- 이 Admin API 대상 URL은 설정된 frontend URL에서 만들어진다. 호스트 이름 설정이 안정적이어야 한다 (문서) `[KC-aud]`. 즉 app이 부르는 주소와 토큰 발급 주소가 달라서는 안 된다. 개발 환경에서 `localhost`와 `127.0.0.1`을 섞어 쓰면 문제가 생길 수 있다(이 노트에서 마주친 쿠키 문제와는 별개다, 4.2절).
- 이 검사는 서버 설정(소스의 `Config.scope("admin").getBoolean("audienceCheckEnabled", true)`)으로 끌 수 있으나 문서가 강하게 비권장한다. 끄지 않는다. 실제 옵션 이름은 확인하지 않았다 (문서) `[KC-aud]`, (소스) `[KC-root]` 365행, (미검증: 옵션 이름).

### 3.1 API 키 client 만들기

- `POST /admin/realms/openit/clients`, 성공 시 `201`과 `Location: .../clients/{uuid}` 헤더 (실행). 본문 예(실제로 쓴 것):

```json
{"clientId": "key-<ownerId>-<n>", "name": "API key", "description": "owner=<ownerId>",
 "enabled": true, "publicClient": false, "clientAuthenticatorType": "client-secret",
 "serviceAccountsEnabled": true, "standardFlowEnabled": false,
 "implicitFlowEnabled": false, "directAccessGrantsEnabled": false,
 "protocol": "openid-connect",
 "attributes": {"openit.patient_id": "<ownerId>", "openit.kind": "api-key"}}
```

- 이렇게 만들면 `client_credentials`만 가능하다. 표준 흐름, 암시 흐름, 비밀번호 직접 grant를 모두 껐다 (실행: 이 client로 `client_credentials`만 성공). `directAccessGrantsEnabled`는 명시적으로 `false`로 준다. 생략했을 때의 기본값은 확인하지 않았다 (미검증).
- 서비스 계정 사용자 이름은 `service-account-<clientId 소문자>`로 만들어진다 (`service-account-key-p9-1`처럼 대문자가 소문자로 바뀐다) (실행). 이름에 대문자를 넣어도 사용자 이름은 소문자임에 주의한다.
- client를 만들 때 `protocolMappers`를 본문에 넣으면 `manage-clients`+`create-client`만 가진 계정은 **403**이다. 이유는 26.8의 프로토콜 매퍼 제한이다: `manage-realm`이 없으면 realm 속성 `allowedProtocolMapperTypesForClientAdministrators`에 있는 매퍼 종류만 쓸 수 있다 (소스) `[KC-pm]` 329~347행, (실행: 본문에 넣으면 403, 별도 POST도 403, 매퍼 없이 만들면 201). 대응은 2.5절의 realm 기본 client scope다.

### 3.2 secret을 한 번 읽기

- `GET /admin/realms/openit/clients/{uuid}/client-secret` → `{"type": "secret", "value": "<86자>"}` (실행). `manage-clients` 권한이 필요하다.
- 26.8.0부터 `GET /clients`와 `GET /clients/{id}`의 client 표현에서 `view-clients`만 가진 호출자는 secret이 `**********`로 가려진다. secret을 보려면 `manage-clients`가 필요하다 (문서) `[KC-up268]` "Client secret no longer returned for view-only client permissions".
- "한 번만 보여 준다"는 우리 쪽 규칙이다. Keycloak은 secret을 계속 읽게 해 준다. app은 발급 응답으로 사용자에게 한 번 보여 주고 저장하지 않으면 되고, 분실 시 재발급한다.
- 재발급: `POST /admin/realms/openit/clients/{uuid}/client-secret` (실행, 200). 앞의 2.3절처럼 이미 받은 토큰은 수명까지 살아 있다.

### 3.3 한 환자의 키 목록과 삭제

- 이름 규칙 방식: `GET /admin/realms/openit/clients?clientId=key-<ownerId>-&search=true`가 `clientId` 접두 일치로 찾는다 (실행: `key-alice-1`이 `key-`로 검색됨). 가장 단순하고 서버 설정이 필요 없다.
- 속성 방식: `GET .../clients?q=openit.patient_id:<id>`는 **기본으로 400**이다: `Attributes [openit.patient_id] not allowed for search` (실행). 서버 옵션으로 검색 가능한 속성을 열어야 한다 (소스) `[KC-jpa]` 46~64행.
  - 옵션: `--spi-client--jpa--searchable-attributes=openit.patient_id`. 이 옵션으로 `start-dev`를 띄우고 `?q=openit.patient_id:P1`이 해당 client를 돌려주는 것을 확인했다 (실행). 운영용 `start`(최적화 빌드)에서 빌드 시점 옵션인지는 (미검증)이다.
- 삭제: `DELETE /admin/realms/openit/clients/{uuid}` → `204`. 삭제 직후 그 client의 기존 토큰 introspection은 `active: false` (실행).
- 환자 계정을 지울 때 그 환자의 키 client도 모두 지워야 한다. 이름 접두 검색이 이 정리에 쓰인다. 키의 소유자는 우리 DB에도 기록해 두는 편이 요청마다 하는 검사(2.4절)에 유리하다.

### 3.4 app 자신의 서비스 계정 (최소 권한)

- 구성: confidential client `openit-app`(서비스 계정 켬, 표준 흐름과 직접 grant 끔). 그 서비스 계정 사용자에게 `realm-management` client 역할을 준다 (실행):
  - `create-client`: client 생성. `manage-clients`만으로는 생성이 **403**이다 (실행).
  - `manage-clients`: client 조회·수정·삭제, secret 읽기와 재발급, 서비스 계정 사용자 조회(`GET /clients/{id}/service-account-user`) (실행: 200).
  - `view-users`(합성으로 `query-users`, `query-groups`가 딸려 옴): 사용자 조회와 역할 매핑 조회(소유자 확인용, 2.4절). `view-users`를 빼면 `GET /users?username=...`이 **403**이다 (실행). `manage-clients`만 있으면 client 목록 200, 서비스 계정 사용자 조회 200, 사용자 검색 403이다 (실행).
  - 이 세 역할로 한 시험에서, 사용자에게 역할 매핑 추가(`POST /users/{id}/role-mappings/realm`)와 사용자 삭제, realm 수정은 모두 **403**이었다 (실행). 승인(역할 부여)은 app이 하지 않고 관리자가 Keycloak 관리 화면에서 한다는 설계(§9)와 맞는다.
- 더 낮출 수 있는 곳: 소유자 조회를 우리 DB와 introspection으로 대체할 수 있다면 `view-users`를 뺄 수 있다. 소유자의 현재 역할은 Keycloak만 알기 때문에 API 키 경로에서는 필요하다(2.4절).
- app 토큰에 `resource_access.realm-management.roles`로 `create-client`, `view-users`, `manage-clients`, `query-groups`, `query-users`가 실렸다 (실행).
- `realm-admin`은 모든 realm-management 역할의 합성이며 `impersonation`도 포함한다. app에 줘서는 안 된다 (실행: 합성 목록).
- app이 Admin REST용 토큰을 받을 때마다 `kc-admin-api` 범위가 default로 붙어 있어야 한다(3.0절). 토큰은 캐시해서 만료 전까지 재사용하는 것이 보통이다. 이 캐시의 구현은 이 노트 범위 밖이다.

## 4. 자체 가입(아이디 + 비밀번호), 비밀번호 정책, 잠금, OTP, 관리자 역할

### 4.1 realm 설정과 기본 역할

- realm JSON 키: `registrationAllowed: true`, `registrationEmailAsUsername: false`, `loginWithEmailAllowed: false`, `verifyEmail: false`, `editUsernameAllowed: false`, `duplicateEmailsAllowed: true`. 이 값으로 로그인 화면에 가입 링크가 보이고 실제로 가입된다 (실행).
- **26.x의 사용자 프로필이 기본으로 `email`, `firstName`, `lastName`을 사용자(`user` 역할)에게 필수로 요구한다.** 이대로면 가입 화면이 이 세 칸을 요구하고, 값이 없는 계정은 로그인 때 `invalid_grant: Account is not fully set up`로 막힌다 (실행). `registrationAllowed`만 켜서는 "아이디와 비밀번호만" 가입이 안 된다.
- 해결(실행): 사용자 프로필 `PUT /admin/realms/openit/users/profile`로
  - 세 속성의 `required`를 지우고,
  - 세 속성의 `permissions`를 `{"view": ["admin"], "edit": ["admin"]}`로 바꾼다.
  - 그러면 가입 화면 입력칸이 `username`, `password`, `password-confirm` 셋만 남고, 가입과 로그인이 된다 (실행).
  - `email` 속성은 **지울 수 없다**(`The attribute 'email' can not be removed`, 400) (실행). 그래서 권한으로 숨긴다. `username`만 남기려는 PUT은 400이다.
  - realm JSON에 `components` → `org.keycloak.userprofile.UserProfileProvider` 아래로 같은 설정을 넣어 가져올 수 있다. 가져오기 자체는 시험하지 않았다 (미검증: 가져오기. 부분 내보내기에 이 컴포넌트가 있음은 확인).
- 기본 역할: realm의 `defaultRole`은 `default-roles-openit`이고 합성 내용은 `view-profile`, `offline_access`, `manage-account`, `uma_authorization`이다 (실행: `GET /roles/default-roles-openit/composites`). **`patient`를 realm role로 만들기만 하고 이 합성에 넣지 않으면 가입한 사람은 `patient`가 없다.** 가입한 사용자의 직접 realm 역할은 `['default-roles-openit']` 하나뿐이고 효과적인 역할에도 `patient`가 없었다 (실행).
- 관리자가 `POST /users/{id}/role-mappings/realm`으로 `patient`를 주면 승인(실행, 204), `DELETE`(본문에 역할 배열)로 회수(실행, 204).
- 기본 역할에 `offline_access`가 들어 있다. 오프라인 토큰을 쓰지 않으려면 합성에서 빼는 것을 검토한다. 영향은 시험하지 않았다 (미검증).

### 4.2 가입 흐름을 스크립트로 시험하며 마주친 것 (테스트 작성에 필요)

- Keycloak이 로그인·가입 페이지 쿠키(`AUTH_SESSION_ID`, `KC_RESTART`)에 `Secure`를 붙이는 바람에, `http://` 개발·테스트 환경에서 `httpx` 쿠키 저장소가 쿠키를 보내지 않아 `Restart login cookie not found`(400)가 났다 (실행). `Set-Cookie`를 직접 읽어 `Cookie` 헤더로 보내면 된다. 또 쿠키 도메인 문제로 `localhost` 대신 `127.0.0.1`을 썼다 (실행). 브라우저 흐름을 스크립트로 구동하는 테스트가 이 처리를 알아야 한다.
- 가입 화면에서 약한 비밀번호(5자)는 `Invalid password: minimum length 12.`로 거부됐다 (실행).

### 4.3 비밀번호 정책

- 문법: 정책을 ` and `로 이어 한 문자열로 쓴다. realm JSON `passwordPolicy`에 `"length(12) and notUsername"` (실행: 그대로 적용돼 위 거부가 나옴). 정책 종류에는 `length`, `digits`, `lowerCase`, `upperCase`, `specialChars`, `notUsername`, `notEmail`, `regexPattern`, `passwordHistory`, `forceExpiredPasswordChange`, `passwordBlacklist` 등이 있다 (문서) `[KC-pwd]`.
- 어떤 값을 쓸지는 ASVS 5단계 점검에서 정한다. 이 노트는 문법과 적용 여부만 확인했다.

### 4.4 무차별 대입 보호

- realm 설정: `bruteForceProtected: true`, `failureFactor`(연속 실패 횟수), `permanentLockout: false`(임시 잠금), `waitIncrementSeconds`, `maxFailureWaitSeconds`, `minimumQuickLoginWaitSeconds`, `quickLoginCheckMilliSeconds`, `maxDeltaTimeSeconds` (실행: realm JSON에 넣은 값이 그대로 읽힘) (문서) `[KC-bf]` (문서의 기본 최대 실패 횟수는 30).
- 이 실험에서 `failureFactor: 5`로 두고 비밀번호 직접 grant로 틀린 비밀번호를 6번 보냈다. 응답은 매번 `Invalid user credentials`로 같았다. **잠긴 뒤에 올바른 비밀번호를 보내도 같은 `Invalid user credentials`**다 (실행). 사용자 열거를 막는 동작이지만, 화면에서 "잠겼다"고 알려 주지 못한다는 뜻이다. 잠금 해제는 관리자 몫(요구사항 §2)이라 안내 문구가 필요하다.
- 상태 조회: `GET /admin/realms/openit/attack-detection/brute-force/users/{id}` → `{"disabled": true, "numFailures": ..., "lastFailure": ...}`. 해제: `DELETE .../attack-detection/brute-force/users/{id}` → 204, 해제 뒤 올바른 비밀번호가 통과 (실행). 이 경로가 요구사항 §2의 "잠금 해제"에 쓰인다. 관리 화면에서도 같은 일이 된다. 이 호출은 `view-users`로 조회가 됐다. 해제 쪽 필요 권한은 따로 확인하지 않았다 (미검증).

### 4.5 선택 OTP (원하는 사람만)

- 기본 browser 흐름이 이미 조건부 OTP를 갖고 있다. `GET /authentication/flows/browser/executions`에서 `forms` 아래 `Username Password Form`(REQUIRED), 이어서 `Browser - Conditional 2FA`(CONDITIONAL)가 있고 그 안에 `Condition - user configured`(REQUIRED), `Condition - credential`(REQUIRED), `OTP Form`(ALTERNATIVE)이 있다. WebAuthn과 복구 코드는 DISABLED다 (실행).
- 실제 동작(실행):
  - OTP 자격 증명이 있는 사용자(TOTP, `HmacSHA1`, 6자리, 30초)는 비밀번호 다음에 `otp` 입력 화면이 나왔다.
  - OTP를 설정하지 않은 사용자는 비밀번호만으로 인가 코드가 나왔다.
  - 즉 **흐름을 손대지 않아도 "설정한 사람만 OTP를 묻는다"는 요구사항 §3이 충족된다.**
- 필수 행동 `CONFIGURE_TOTP`: realm에 `enabled: true`, `defaultAction: false`로 이미 있다 (실행). 사용자에게 `PUT /users/{id}` `{"requiredActions": ["CONFIGURE_TOTP"]}`를 주면 다음 로그인에서 `.../login-actions/required-action?execution=CONFIGURE_TOTP`로 보내진다 (실행). 이것은 "관리자가 특정 사용자에게 OTP를 강제"할 때 쓴다. 모두에게 강제하면 요구사항과 어긋나므로 `defaultAction`은 켜지 않는다.
- 사용자 스스로 켜는 곳은 계정 화면(`/realms/openit/account`)이다. 기본 역할 `manage-account`가 이 화면을 쓰게 해 준다. 계정 화면 동작은 이 노트에서 구동해 보지 않았다 (미검증).
- OTP 정책 기본값: `totp`, `HmacSHA1`, 6자리, 30초, 허용 오차 1, 코드 재사용 금지(`otpPolicyCodeReusable: false`) (실행: realm 표현).
- 관리자가 admin API로 OTP 자격 증명을 가진 사용자를 만드는 방법(시험용)은 `credentials`에 `{"type": "otp", "secretData": "{\"value\":\"<base32>\"}", "credentialData": "{\"subType\":\"totp\",\"digits\":6,\"period\":30,\"algorithm\":\"HmacSHA1\",\"secretEncoding\":\"BASE32\"}"}`를 주는 것이고, 이 값으로 OTP 화면이 실제로 떴다 (실행). 인증 시험의 OTP 사용자 만들기에 쓸 수 있다.

### 4.6 사용자 관리 관리자 (impersonation 제외)

- realm-management 역할 중 `manage-users`, `view-users`는 합성 역할이 아니다(`manage-users` 합성 `[]`). `impersonation`은 별도 역할이고 `realm-admin` 합성 안에 든다 (실행: 각 역할의 `/composites`).
- 관리자 계정 하나에 **`manage-users` + `view-users`만** 줬다. 이 계정(`admin-cli`로 비밀번호 로그인해서 받은 토큰)으로 시험한 결과 (실행):
  - 사용자 목록 `GET /users`: 200
  - 임시 비밀번호 발급 `PUT /users/{id}/reset-password` (`temporary: true`로 쓸 수 있음): 204 (시험은 `temporary:false`로 했다)
  - 세션 로그아웃 `POST /users/{id}/logout`: 204
  - 역할 매핑 추가(승인) `POST /users/{id}/role-mappings/realm`: 204, 제거: 204
  - **가장 행세하기(impersonation) `POST /users/{id}/impersonation`: 403**
  - client 만들기: 403, realm 역할 목록 `GET /roles`: 403 (`view-realm` 필요)
- 이 계정으로 `GET /roles`가 안 되므로 관리 화면에서 역할을 고를 때 목록이 안 보일 수 있다. 관리 화면 표시를 확인하지 않았다 (미검증). 필요하면 `view-realm`을 더하되 `manage-realm`은 주지 않는다.
- `manage-users`가 `realm-management` 같은 관리 역할까지 부여할 수 있는지(권한 상승)는 시험하지 않았다 (미검증). `patient`가 아닌 역할 부여 가능성은 ASVS 점검에서 따져야 한다.
- 26.8 Admin API 요건(3.0절)은 관리 화면(`security-admin-console`)에는 기본으로 붙어 있어 별도 작업이 필요 없다 (문서) `[KC-aud]`.

## 5. Authlib + Starlette/FastAPI

### 5.1 OIDC 인가 코드 + PKCE (confidential client)

- 등록: `oauth = OAuth(); oauth.register("kc", client_id=..., client_secret=..., server_metadata_url="<issuer>/.well-known/openid-configuration", client_kwargs={"scope": "openid", "code_challenge_method": "S256"})`. `code_challenge_method`가 있으면 `code_verifier`를 만들어 상태 데이터에 넣고 토큰 요청에 되돌려 보낸다 (소스) `[AL-src]` `base_client/sync_app.py` 267~285행.
- 로그인 시작: `await oauth.kc.authorize_redirect(request, redirect_uri)`. 인가 URL 매개변수는 `client_id`, `code_challenge`, `code_challenge_method`, `nonce`, `redirect_uri`, `response_type`, `scope`, `state` (실행).
- 콜백: `token = await oauth.kc.authorize_access_token(request)`. 상태 데이터에서 `nonce`를 꺼내 ID 토큰 서명·클레임을 검증하고(`userinfo`가 채워짐) 응답 키는 `access_token`, `refresh_token`, `id_token`, `expires_at`, `userinfo` 등이다 (실행: `userinfo` 있음 = nonce 검증 통과).
- Keycloak 쪽은 client 속성 `pkce.code.challenge.method: S256`로 PKCE를 강제할 수 있다. 강제 상태에서 PKCE 없이 가면 `error=invalid_request&error_description=Missing parameter: code_challenge_method`로 돌아온다 (실행).
- Authlib 1.9.10을 `import`하면 `AuthlibDeprecationWarning: The httpx module is deprecated; please use httpx2 instead`가 나온다 (실행). 저장소는 이미 `httpx2`를 의존성으로 두고 있다(`pyproject.toml` 주석). 경고를 테스트 설정에서 어떻게 다룰지는 5단계 구현에서 정한다.
- Starlette 1.10.0에서는 `middleware=[Middleware(SessionMiddleware, secret_key=...)]` 형식이어야 한다. `(Class, kwargs)` 튜플은 `ValueError`다 (실행).

### 5.2 state와 nonce는 어디에 저장되나 (`SessionMiddleware` 필요 여부)

- 기본값: 상태 데이터(`state`, `nonce`, `code_verifier`, `redirect_uri`)를 **`request.session`에 직접** 넣는다. 그래서 `request.session`이 있어야 한다. Starlette `SessionMiddleware`는 이것을 **서명만 한 쿠키**(암호화 아님)로 구현한다. 실제로 쿠키 내용에 `_state_kc_<state>`가 `data`(상태 데이터 전부)와 `exp`로 들어 있었고 쿠키 길이가 779자였다 (소스) `[AL-src]` `integration.py`, (실행). 즉 `code_verifier`와 `nonce`가 브라우저에 평문으로 간다.
- 서버 쪽 대안(실행으로 확인): `OAuth(cache=<객체>)`를 주면 상태 데이터는 **캐시에 저장**되고, 세션에는 `{"exp": ...}` 표지만 남는다. 쿠키 길이가 135자였고 내용은 `['exp']`뿐이었다. 콜백에서 표지가 없으면 `get_state_data`가 `None`을 돌려 거부한다. 이는 콜백이 로그인을 시작한 같은 브라우저에서 온 것임을 확인하는 구실을 한다(RFC 6749 §10.12) (소스) `[AL-src]` `integration.py` 15~25행, (실행: 로그인 전체 성공, 응답에 `userinfo` 포함).
  - 캐시 인터페이스(비동기): `async get(key)`, `async set(key, value, expires)`, `async delete(key)`. 값은 `json.dumps`한 문자열이다 (소스) `[AL-src]`. 시험에서는 사전 하나로 구현했다 (실행).
  - **그래도 `request.session`은 필요하다**(표지 때문에). `SessionMiddleware`를 그대로 쓰되 이 쿠키에는 비밀이 없게 된다. 아니면 `request.session`을 제공하는 직접 만든 미들웨어를 둬도 된다. 어느 쪽이든 Authlib는 `request.session` 딕셔너리만 본다 (소스).
  - 캐시를 우리 DB(Postgres) 표에 두면 만료가 서버에서 지켜지고 쿠키에 상태가 안 실린다. 이 구현은 시험하지 않았다 (미검증).
  - 상태 데이터 만료는 `FrameworkIntegration.expires_in = 3600`초(캐시에 만료로 전달) (소스).

### 5.3 BFF: 토큰은 서버 쪽에만, 브라우저에는 불투명 쿠키

- Authlib는 토큰을 저장해 주지 않는다. `authorize_access_token`이 돌려주는 사전을 app이 받아 **우리 DB 세션 표**에 넣고, 브라우저에는 무작위 세션 ID만 담은 `HttpOnly; Secure; SameSite=Lax` 쿠키를 준다. 이것이 설계 §9의 BFF다. Authlib의 `SessionMiddleware` 쿠키(5.2절)는 로그인 왕복 동안의 표지로만 쓰고, 로그인 후에는 우리 세션 쿠키가 따로 있다.
- 요청 처리에서는 세션 ID로 DB에서 액세스 토큰을 꺼내 introspection(2.4절)에 쓴다. 갱신이 필요하면 `refresh_token`으로 토큰 엔드포인트를 부른다. 갱신은 Keycloak 세션이 살아 있어야 한다(2.2절: 세션 만료 뒤 갱신은 400).
- 로그아웃: Keycloak의 RP-Initiated Logout을 `logout_redirect(request, post_logout_redirect_uri=..., id_token_hint=...)`로 시작할 수 있다. 콜백 검증용 `validate_logout_response`도 있다 (소스) `[AL-src]` `apps.py`. 구동은 해 보지 않았다 (미검증). 우리 쪽 세션 표 행은 로그아웃 때 직접 지워야 한다.
- 세션 쿠키와 DB 세션의 수명은 Keycloak SSO 세션 수명보다 짧거나 같게 둔다. 더 길어도 요청마다 introspection이 막아 주지만(2.2절), 같게 두는 편이 단순하다.

## 6. Testcontainers

- 모듈: **`testcontainers.community.keycloak.KeycloakContainer`**. 옛 경로 `testcontainers.keycloak`은 `DeprecationWarning: ...use testcontainers.community.keycloak instead`를 내는 재수출이다 (실행), (소스) `[TC-src]`. testcontainers 4.15.0에 들어 있고 extras `[keycloak]`가 `python-keycloak>=6`을 끌어온다 (PyPI 메타데이터). 모듈은 `requests`와 `python-keycloak`을 import한다 (소스). 이 둘은 `openit.domain` import-linter 금지 대상이 되어야 한다(테스트 전용이면 dev 그룹에만 둔다).
- API (소스 `[TC-src]`):
  - `KeycloakContainer(image="quay.io/keycloak/keycloak:latest", username=None, password=None, port=8080, management_port=9000, cmd="start-dev")`. 이미지는 고정 태그로 준다.
  - `with_realm_import_file(path)`, `with_realm_import_folder(dir)`: 볼륨을 `/opt/keycloak/data/import/`에 마운트하고 `--import-realm`을 자동으로 붙인다.
  - `get_url()`, `get_management_url()`, `get_client(**kwargs)`(`python-keycloak`의 `KeycloakAdmin`, 기본 master realm).
  - 관리자 계정 환경 변수는 `KC_BOOTSTRAP_ADMIN_USERNAME`/`..._PASSWORD`로 넣고, 기본값은 사용자 `test` 비밀번호 `test`다.
  - 시작 시 `KC_HEALTH_ENABLED=true`를 주고, `/health/ready`를 확인하고, 로그에서 `started in` 과 `Created temporary admin user`를 기다리고, 마지막에 컨테이너 안 `kcadm.sh`로 master realm의 `sslRequired=none`을 설정한다. 시작이 끝난 뒤 `get_url()`은 `http://localhost:<무작위 포트>`를 준다 (실행: 시험에서 `http://localhost:58520`).
- 기동 시간: 이미지가 이미 내려받아진 상태에서 `with_realm_import_folder`로 realm 하나를 가져오면서 `start()`가 **15.3초**였다 (실행). 같은 이미지로 직접 `docker run`한 `start-dev`도 첫 응답까지 16초였고, Keycloak 로그의 자체 측정은 7.8초였다 (실행). 이미지 내려받기 시간(첫 실행)은 포함하지 않았다. 테스트 스위트에서는 세션 범위 fixture 하나로 띄워 모든 인증 테스트가 공유하는 것이 맞다.
- 가져온 realm의 secret 같은 값은 시험 전용이다. 실제 설정 파일을 그대로 쓰는 시험이 되려면 `deploy/`의 realm 파일을 `with_realm_import_file`로 가져오는 방식이 좋다. 이 realm 파일에 `${ENV}` 자리표시자가 있으면 `with_env`로 같은 값을 줘야 한다.

## 권장

- 이미지는 `quay.io/keycloak/keycloak:26.8.2`로 고정하고, DB는 `postgres:18`(Keycloak 시험 기준 버전)을 쓴다. 패치를 올릴 때마다 아래 통합 테스트를 다시 돌린다.
- **요청마다 introspection 한 번으로 웹 토큰의 활성과 현재 `patient` 역할을 함께 확인한다.** `active`가 true이고 `realm_access.roles`에 `patient`가 있어야 통과시킨다. 이 동작은 문서에 명시되지 않았으므로 "역할 회수 직후 `patient`가 빠진다" 통합 테스트를 둬서 Keycloak 갱신 때 깨지면 바로 잡는다.
- API 키 토큰은 introspection(client와 서비스 계정 활성)에 더해, 우리 DB에 기록한 소유 환자 ID로 `GET /users/{id}`의 `enabled`와 `GET /users/{id}/role-mappings/realm/composite`의 `patient`를 확인한다. `view-users`가 필요하다.
- 모든 토큰의 `aud`에 app client가 들어가게 realm 기본 client scope(오디언스 매퍼)를 둔다. 안 그러면 introspection이 이유 없이 `active: false`다. `fullScopeAllowed`는 deprecated이므로 처음부터 끄고 `patient` 역할을 client 범위에 명시한다(후자는 재검증 필요).
- app의 서비스 계정은 `create-client` + `manage-clients` + `view-users`만 준다. `realm-admin`과 `manage-users`는 주지 않는다. `kc-admin-api` client scope를 default로 붙여야 Admin REST가 401이 아니다.
- API 키 client 이름은 `key-<소유자 사용자 ID>-<번호>`로 하고 접두 검색으로 목록을 만든다. 속성 검색은 서버 옵션(`--spi-client--jpa--searchable-attributes`)이 필요하므로 쓰지 않는다. 소유자는 우리 DB에도 기록한다. 만들 때 `protocolMappers`를 본문에 넣지 않는다(403).
- 가입 화면을 아이디와 비밀번호만으로 하려면 사용자 프로필에서 `email`/`firstName`/`lastName`의 `required`를 지우고 `permissions`를 `admin` 전용으로 한다. 지우지 않으면 가입 직후 로그인이 `Account is not fully set up`으로 막힌다. `patient`는 realm role로 만들되 기본 역할 합성에 넣지 않는다.
- 관리자(승인 담당)는 `openit` realm 사용자에 `manage-users` + `view-users`(필요하면 `view-realm`)만 준다. `impersonation`은 이 조합에서 403이다. `realm-admin`은 주지 않는다. `manage-users`의 권한 상승 가능성은 ASVS 점검에서 따로 본다.
- OTP는 browser 흐름을 그대로 둔다. 기본 흐름이 이미 "설정한 사람만 묻는" 조건부 OTP다. 강제는 사용자별 `CONFIGURE_TOTP` 필수 행동으로만 한다.
- 무차별 대입 보호와 비밀번호 정책(`length(12) and notUsername` 등)은 realm 파일에 넣는다. 잠긴 사용자도 화면에서 같은 오류를 받으므로 관리자 해제 절차(`DELETE .../attack-detection/brute-force/users/{id}`)를 운영 문서에 둔다.
- realm 파일 가져오기는 첫 기동에서만 적용된다(`IGNORE_EXISTING`). 이후 변경은 갱신 절차에서 Admin REST 등으로 따로 적용해야 한다.
- Authlib는 `OAuth(cache=<DB 쪽 비동기 캐시>)`로 상태·nonce·code_verifier를 서버에 두고, `SessionMiddleware`는 비밀 없는 표지 쿠키로만 쓴다. 토큰은 우리 DB 세션 표에, 브라우저에는 무작위 ID의 HttpOnly 쿠키만 준다. PKCE `S256`은 client 속성으로 강제한다.
- 테스트는 `testcontainers.community.keycloak.KeycloakContainer`를 세션 범위 fixture 하나로 쓰고(기동 약 15초), 이미지 태그와 realm 파일을 `deploy/`와 같은 것으로 쓴다. 브라우저 흐름 시험은 `Secure` 쿠키 처리를 직접 해야 한다(4.2절).
