# OWASP ASVS 5.0.0 Level 1·2 점검표

작성일 2026-11-29. 이 서비스(FastAPI 서버 렌더링 웹, Keycloak OIDC 인가 코드와 PKCE, 서버 쪽 토큰 보관, 요청마다 introspection, 환자 API 키는 client credentials, PostgreSQL, Caddy, 서버 한 대)에 ASVS 5.0.0 L1과 L2 요구를 하나씩 대응시킨 표다. 요구사항 §10이 정한 기준이다.

## 1. 출처

- 저장소: https://github.com/OWASP/ASVS
- 태그: `v5.0.0_release`, 커밋 `5cf9b032440be53ce345ab3c130fda46ba1ce7a2`(2025-05-30, 커밋 메시지 "Publish ASVS v5.0.0")
- 사용한 파일(CSV): https://github.com/OWASP/ASVS/blob/5cf9b032440be53ce345ab3c130fda46ba1ce7a2/5.0/docs_en/OWASP_Application_Security_Verification_Standard_5.0.0_en.csv
  - 원문 내려받기: https://raw.githubusercontent.com/OWASP/ASVS/5cf9b032440be53ce345ab3c130fda46ba1ce7a2/5.0/docs_en/OWASP_Application_Security_Verification_Standard_5.0.0_en.csv
  - git blob `184cf3b04a8fe1809dbed8b6e73be7a6fbaf8689`. 2026-11-29 현재 master(`d4f51a1c`, 2026-11-27)의 같은 경로 파일과 blob이 같다. 곧 5.0.0 이후 이 파일에 변경이 없다.
  - 같은 폴더에 JSON(`.json`, CycloneDX `.cdx.json`), markdown 장(`5.0/en/0x*.md`)도 있다. 이 문서는 CSV의 `req_id`, `req_description`, `L`(해당 레벨) 열을 썼다.
- 전체 345개 중 L1 70개, L2 183개, 합 253개를 다룬다. L3 전용 92개는 뺐다. CSV의 `L` 열은 그 요구가 처음 적용되는 레벨이고, L2는 L1 요구를 포함한다.
- 아래 한국어 요약은 영어 원문을 줄여 옮긴 것이다. 판정이 걸린 항목은 원문을 다시 확인한다(6.3.3은 3장에 전문).

## 2. 분류 기준과 집계

| 기호 | 뜻 |
|---|---|
| A(4단계, 완료) | 앱 코드가 하고, 4단계(API와 저장)에 이미 들어갔거나 4단계의 구조로 충족된다. 5단계 시험에서 다시 확인할 것은 비고에 적었다 |
| A(5단계) | 앱 코드나 앱 문서가 하고, 5단계(계정과 보안)에서 한다. 문서만 요구하는 항목은 비고가 "문서"로 시작하거나 설명에 "문서로 정의"가 들어 있다 |
| A(6단계) | 앱 코드가 하고, 6단계(웹 화면)에서 한다 |
| A(7단계) | 배포 단계에서 하는 앱 쪽 일(점검 절차, SBOM 등) |
| B(Keycloak) | Keycloak 설정이 충족한다. 설정 이름을 비고에 적었다. 설치 때 realm 설정 파일로 가져온다(설계서 §5) |
| C(Caddy·배포) | Caddy, Compose, 서버 운영이 충족한다 |
| N/A | 해당 없음. 이유를 한 줄로 적었다 |

한 요구에 여러 계층이 걸리면 주된 쪽 하나로 센다. 나머지는 비고에 적었다. Keycloak 설정은 "이름"을 영어 화면 이름으로 적었고, 버전마다 위치가 다를 수 있어 7단계에서 쓰는 버전으로 다시 확인해야 한다("확인 필요" 표시).

| 분류 | 개수 |
|---|---|
| A(4단계, 완료) | 38 |
| A(5단계) | 70 |
| A(6단계) | 13 |
| A(7단계) | 3 |
| B(Keycloak) | 46 |
| C(Caddy·배포) | 31 |
| N/A | 52 |
| 합계 | 253 |

장별 집계(A4, A5, A6, A7, B, C, N/A 순).

| 장 | L1 | L2 | A4 | A5 | A6 | A7 | B | C | N/A |
|---|---|---|---|---|---|---|---|---|---|
| V1 Encoding and Sanitization | 8 | 19 | 8 | 0 | 5 | 0 | 0 | 0 | 14 |
| V2 Validation and Business Logic | 4 | 7 | 5 | 5 | 0 | 0 | 0 | 0 | 1 |
| V3 Web Frontend Security | 8 | 11 | 2 | 7 | 3 | 0 | 0 | 6 | 1 |
| V4 API and Web Service | 2 | 8 | 1 | 0 | 0 | 0 | 0 | 3 | 6 |
| V5 File Handling | 4 | 5 | 0 | 0 | 0 | 0 | 0 | 0 | 9 |
| V6 Authentication | 13 | 22 | 0 | 5 | 0 | 0 | 24 | 0 | 6 |
| V7 Session Management | 6 | 12 | 0 | 13 | 1 | 0 | 4 | 0 | 0 |
| V8 Authorization | 4 | 3 | 2 | 4 | 0 | 0 | 0 | 0 | 1 |
| V9 Self-contained Tokens | 4 | 3 | 0 | 6 | 0 | 0 | 1 | 0 | 0 |
| V10 OAuth and OIDC | 5 | 24 | 0 | 11 | 0 | 0 | 13 | 0 | 5 |
| V11 Cryptography | 3 | 11 | 3 | 7 | 0 | 0 | 3 | 0 | 1 |
| V12 Secure Communication | 3 | 6 | 1 | 0 | 0 | 0 | 0 | 7 | 1 |
| V13 Configuration | 1 | 12 | 0 | 2 | 0 | 0 | 0 | 11 | 0 |
| V14 Data Protection | 2 | 7 | 2 | 3 | 3 | 0 | 0 | 1 | 0 |
| V15 Secure Coding and Architecture | 3 | 10 | 5 | 3 | 1 | 3 | 0 | 1 | 0 |
| V16 Security Logging and Error Handling | 0 | 16 | 9 | 4 | 0 | 0 | 1 | 2 | 0 |
| V17 WebRTC | 0 | 7 | 0 | 0 | 0 | 0 | 0 | 0 | 7 |

### 한눈에 보는 주의 사항

- **같은 호스트의 `/auth`(3.5.4).** 설계서 §5는 Caddy가 `/auth`를 Keycloak으로, 나머지를 app으로 보낸다. ASVS 3.5.4는 서로 다른 앱을 다른 호스트명에 두라고 한다. 쿠키 접두사 `__Host-`(3.3.3)도 같은 호스트를 나눠 쓰면 약해진다. Keycloak을 별도 호스트명으로 빼거나 예외를 적어야 한다. 7단계 결정이다.
- **Q23 예외가 덮는 것.** 12.3.1, 12.3.3, 12.3.4(같은 서버 안 TLS)는 Q23 예외다. 13.2.1(백엔드 사이 인증에서 불변 비밀번호 금지)과 16.4.3(로그를 분리된 시스템으로)은 Q23이 "연결"의 예외라서 그대로 덮는지 불분명하다. 5장 말미에 결정 항목으로 따로 적었다.
- **Keycloak 기본값이 부족한 곳.** 영역 키 RSA 2048은 112비트라 11.2.3(128비트)에 부족하다. 유출 비밀번호 대조(6.2.12)는 외부 서비스 없이 파일로 해야 한다. 임시 비밀번호는 짧은 만료가 없다(6.4.1).
- **L2에서 문서를 요구하는 항목이 많다.** 대표적으로 6.1.1, 6.1.3, 7.1.1~7.1.3, 8.1.1, 8.1.2, 11.1.1, 11.1.2, 13.1.1, 14.1.1, 14.1.2, 15.1.1, 15.1.3, 16.1.1. 5단계 보안 설계 문서 한 곳에 절을 나눠 모으면 된다.

## 3. 6.3.3 원문과 예외 근거

### 3.1 원문(V6.3.3, L2, 영어 그대로)

> Verify that either a multi-factor authentication mechanism or a combination of single-factor authentication mechanisms, must be used in order to access the application. For L3, one of the factors must be a hardware-based authentication mechanism which provides compromise and impersonation resistance against phishing attacks while verifying the intent to authenticate by requiring a user-initiated action (such as a button press on a FIDO hardware key or a mobile phone). Relaxing any of the considerations in this requirement requires a fully documented rationale and a comprehensive set of mitigating controls.

한국어 옮김: 애플리케이션에 접근하려면 다중 인증 수단 또는 단일 인증 수단의 조합을 반드시 써야 한다. L3는 하드웨어 기반 요소가 하나 있어야 하고, 피싱에 대한 침해와 사칭 저항을 주면서 사용자가 직접 하는 동작(FIDO 키의 버튼 등)으로 인증 의사를 확인해야 한다. 이 요구의 어떤 고려 사항이든 완화하려면 충분히 문서화한 근거와 포괄적인 완화 통제 묶음이 필요하다.

예외 조항은 마지막 문장("Relaxing any of the considerations ... requires a fully documented rationale and a comprehensive set of mitigating controls.")이다. 곧 OTP를 선택으로 두는 것(Q16)은 이 문장을 쓰는 완화이고, 근거 문서와 완화 통제 묶음이 있어야 한다. 요구사항 §10(Q71)의 처리와 같다. 요구는 "다중 인증 또는 **단일 인증 수단의 조합**"이라 비밀번호 하나만으로는 충족하지 못한다. 관리자 승인은 인증 수단이 아니므로 두 번째 요소로 세지 않고, 완화 통제로만 쓴다.

### 3.2 보완 통제 후보

근거 문서는 5단계 설계와 ADR에 쓴다. 근거의 핵심은 사용자 결정(Q16, Q71)과 위험 평가(수집 정보가 아이디와 비밀번호뿐이고 이름이 없다는 점, 문진 내용은 건강 정보라 민감하다는 점)다. 아래는 완화 통제로 묶을 수 있는 후보다. 후보 가운데 사용자 결정이 필요한 것은 "결정"으로 표시했다.

| 통제 | 구현 위치 | 관련 ASVS | 비고 |
|---|---|---|---|
| 로그인 무차별 대입 잠금 | Keycloak: Realm settings → Security defenses → Brute force detection(Max login failures, Wait increment, 임시 또는 영구 잠금) | 6.3.1, 6.1.1 | 관리자 잠금 해제(§2)와 잠금 악용(DoS)의 균형을 문서에 적는다. 6.1.1이 요구 |
| 비밀번호 정책 | Keycloak: Password Policy의 Minimum Length 15, 구성 규칙 없음, Not Username, Password Blacklist | 6.2.1, 6.2.4, 6.2.5, 6.2.9~6.2.11 | 길이 우선 |
| 흔한, 유출된 비밀번호 차단 | Keycloak: Password Blacklist 정책의 파일(오프라인 목록) | 6.2.4, 6.2.12 | 외부 SaaS 금지라 HIBP API 대신 파일. 갱신은 운영자 절차 |
| 맥락 단어 차단 | 같은 Blacklist 파일에 서비스명, 병원명 등 | 6.1.2, 6.2.11 | 목록 자체를 문서화 |
| 요청마다 접근 권한 재확인 | 앱: introspection과 문진 역할(설계서 §9) | 7.4.2, 8.2.1 | 탈취된 토큰이나 회수된 계정이 바로 막힌다 |
| 세션 수명 | 앱 세션과 Keycloak: SSO Session Idle, SSO Session Max | 7.3.1, 7.3.2, 7.1.1 | 짧게 잡을수록 보완 효과 큼 |
| 동시 세션 한도 | Keycloak 사용자 세션 한도(버전 확인) 또는 앱 | 7.1.2 | 후보 |
| 가입 승인 | 관리자가 역할을 줘야 문진 가능(§2, §3) | (6.3.3 보완) | 인증 요소가 아니라 접근 통제. 가입한 계정은 승인 전에 문진 데이터에 접근하지 못한다 |
| 앱 속도 제한 | 앱(5단계) | 2.4.1, 6.1.1 | API 호출 쪽. 로그인 쪽은 Keycloak |
| 로그인 이벤트 기록 | Keycloak: Events → Save events | 16.3.1 | 관리자가 이상 징후를 확인 |
| OTP를 누구나 쉽게 켤 수 있게 | Keycloak 계정 화면(Configure OTP) | 6.5.x | 선택을 유지하되 안내. 6.5.x는 켠 사람에게 적용 |
| 관리자 계정 OTP 필수 | Keycloak: 관리자 역할에 조건부 흐름으로 OTP 요구 | 6.3.3 | **결정.** Q16은 "원하는 사람만"이라 환자에 해당한다고 읽으면 관리자는 필수로 둘 수 있다. 사용자가 정할 일 |
| API 키 | 고엔트로피 client secret, 키별 서비스 계정에 최소 scope, 환자가 폐기 | 10.4.10, 10.4.11 | API 경로는 다른 사람 문진을 못 보고 비밀번호를 쓰지 않는다 |
| 수집 정보 최소화 | 가입은 아이디와 비밀번호만(Q16) | 14.1.x | 계정이 탈취돼도 신원 정보가 없다 |
| 전송 보호 | Caddy: TLS 1.2 이상, HSTS | 12.1.x, 3.4.1 | 자격 증명 도청 방지 |

## 4. 4단계 산출물과 ASVS

### 4.1 로그에는 문진 ID, 턴 순번, 요청 ID, 오류 종류, 시각만 남긴다(§9)

관련 요구: 16.1.1, 16.2.1~16.2.5, 16.3.1~16.3.4, 16.4.1~16.4.3, 14.2.4, 15.3.4.

- ASVS가 요구하는 것: 로그 항목에 시각, 위치, 주체, 내용을 담아 사건의 시간 순서를 조사할 수 있어야 한다(16.2.1). 민감 데이터는 보호 수준대로만 남긴다(16.2.5). 모든 인증 시도(성공, 실패, 16.3.1), 인가 실패(16.3.2), 정의한 보안 이벤트와 통제 우회 시도(16.3.3), 예상 못한 오류(16.3.4)를 남긴다. 로그 주입 방지(16.4.1), 로그 보호(16.4.2), 분리된 시스템으로 전송(16.4.3). 계층별 로그 목록 문서(16.1.1).
- 4단계가 이미 맞는 것: 공통 JSON 형식과 UTC(16.2.2, 16.2.4), 민감 데이터 비로깅(16.2.5), 예외 안전망(16.3.4), 로그 주입 방지(16.4.1).
- 허용 필드와 충돌하는 곳: (a) 주체("누가", 16.2.1)가 필드에 없다. 문진 ID로 DB의 `owner_id`를 찾는 간접 방식으로 "조사할 수 있어야 한다"는 목적을 충족하는지 근거를 문서에 적는다. (b) 인증 시도 기록(16.3.1)은 앱 로그가 아니라 Keycloak 이벤트(DB)가 맡는 구조로 두고, 앱은 콜백 실패와 introspection 거부를 `error_kind`로만 남긴다. (c) 인가 실패와 통제 우회 시도(16.3.2, 16.3.3)는 새 `error_kind` 값(예: `authz_denied`, `csrf_failed`, `rate_limited`, `invalid_input`)으로 허용 필드 안에서 남길 수 있다. 필드를 더 늘릴 필요는 없다. (d) 16.4.3은 서버 한 대라는 전제와 부딪힌다(5장 말미).
- 5단계에서: 새 `error_kind` 값과 로그 목록 문서(16.1.1)를 더한다. IP를 쓰지 않는 현재 방침은 15.3.4와 충돌하지 않는다(15.3.4는 속도 제한 등에 올바른 IP를 쓰라는 것).

### 4.2 `/docs`와 `/openapi.json`이 공개다

관련 요구: 13.4.5(L2), 15.2.3(L2), 14.2.3(L2).

- ASVS가 요구하는 것: "문서(내부 API 등)와 모니터링 엔드포인트는 의도하지 않았다면 노출하지 않는다"(13.4.5). 운영에는 필요한 기능만 두고 테스트 코드, 예제, 개발 기능을 노출하지 않는다(15.2.3).
- 판정: 공개 API(환자가 API 키로 쓴다)의 문서를 공개하는 것이 "의도"라면 허용된다. 다만 그 의도를 보안 설계 문서에 적어야 한다. 의도하지 않는다면 끄거나(`docs_url=None`, `openapi_url=None`) 인증 뒤로 옮긴다.
- 추가 주의: FastAPI 기본 `/docs`(Swagger UI)는 JS와 CSS를 외부 CDN(jsdelivr)에서 불러온다. 외부 SaaS 금지(§9), 외부로 데이터 보내지 않기(14.2.3), 엄격한 CSP(3.4.3)와 맞지 않는다. 공개를 유지하려면 자체 호스팅 정적 파일로 바꾸거나 `/openapi.json`만 공개하고 `/docs`를 끈다.
- 5단계 코드: 설정 값 하나로 끄고 켜는 정도. 권장은 운영에서 `/docs`를 끄고 `/openapi.json`만 의도적으로 공개하거나 둘 다 끄는 것이다. 어느 쪽이든 결정과 이유를 문서에 적는다.

### 4.3 `/readyz`가 구성요소 상태를 노출한다

관련 요구: 13.4.5(모니터링 엔드포인트), 16.5.1(내부 정보 비노출), 15.2.3.
- ASVS가 요구하는 것: 모니터링 엔드포인트는 의도하지 않으면 노출하지 않는다(13.4.5). 오류 응답에 내부 구조를 넣지 않는다(16.5.1).
- 판정: 현재 `/readyz`는 DB, vLLM A·B 이름과 참거짓을 응답에 담는다(`checks`). 바깥에 열려 있으면 내부 구성이 드러나 13.4.5에 걸린다. `/healthz`는 `{"status":"ok"}`뿐이라 문제 없다.
- 처리 방안(둘 중 하나): (1) Caddy에서 `/readyz`와 `/metrics`를 바깥에 열지 않고, Compose healthcheck는 컨테이너 안에서 호출한다. 코드 변경이 없다(7단계). 설계서 §5는 이미 `/metrics`를 바깥에 열지 않는다고 적었다. (2) 바깥에 열 의도라면 본문의 `checks`를 빼고 상태 코드만 준다. 이 경우 의도를 문서에 적는다.

### 4.4 속도 제한이 없다

관련 요구: 2.4.1(L2), 6.1.1(L1), 6.3.1(L1), 15.2.2(L2), 2.3.2(L2), 16.3.3(L2).
- ASVS가 요구하는 것: 과다 호출에 대한 자동화 방지 통제를 둔다(데이터 유출, 쓰레기 데이터 생성, 할당량 소진, 서비스 거부, 비싼 자원 남용 방지, 2.4.1). 속도 제한, 자동화 방지, 적응형 대응을 어떻게 쓰는지와 악의적 계정 잠금 방지 방법을 문서에 정의하고(6.1.1), 문서대로 구현한다(6.3.1). 시간과 자원을 많이 쓰는 기능의 가용성 방어(15.2.2). 우회 시도 기록(16.3.3).
- 4단계 현황: 동시 턴 수 제한(대기열), 20초와 30초 시간 제한, 같은 문진의 동시 요청은 409가 있다. 이것은 모델 자원 보호(15.2.2)에는 해당하지만 사용자별 호출 빈도 제한(2.4.1)은 아니다. 문진 생성, 목록, 삭제, API 키 발급 등에는 제한이 없다.
- 로그인 쪽 무차별 대입은 Keycloak 설정(6.3.1)이 맡는다. API와 앱 경로는 앱 코드가 필요하다.
- 구현 주의: Caddy 표준 빌드에는 속도 제한 모듈이 없다(서드파티 모듈이라 사용자 빌드가 필요하고, 직접 만든 설치 도구 금지와 부딪힌다). 앱 코드로 두는 것이 맞다. 키는 인증된 `PatientId`(또는 API 키)가 낫다. 원래 IP는 신뢰하기 어렵고(15.3.4) 로그에도 IP를 남기지 않는다. 인증 전 경로(로그인 콜백 등)는 Keycloak 잠금에 맡긴다.
- 5단계 코드: 응답은 429와 `Retry-After`, 문제 상세 형식, 로그는 `error_kind=rate_limited`.

## 5. 장별 점검표

### V1 Encoding and Sanitization

| ID | 레벨 | 요약 | 분류 | 비고(단계, Keycloak 설정, 근거) |
|---|---|---|---|---|
| 1.1.1 | L2 | 입력은 정규형으로 한 번만 디코딩한 뒤 처리 | A(4단계, 완료) | FastAPI/Pydantic이 본문을 한 번만 디코딩한다. 직접 디코딩 코드를 더하지 않는다 |
| 1.1.2 | L2 | 출력 인코딩은 해석기에 쓰기 직전 마지막 단계에서 | A(6단계) | HTML은 Jinja2 자동 이스케이프(phase 6). SQL은 바인딩(4단계) |
| 1.2.1 | L1 | HTTP·HTML 출력은 문맥에 맞게 인코딩 | A(6단계) | Jinja2 자동 이스케이프를 끄지 않는다. 환자 말과 상담원 말도 텍스트로만 넣는다 |
| 1.2.2 | L1 | URL을 동적으로 만들 때 문맥별 인코딩, 안전한 프로토콜만 | A(6단계) | 템플릿의 url_for와 쿼리 인코딩 사용. 로그인 뒤 돌아갈 주소는 5단계에서 내부 경로만 허용(3.7.2) |
| 1.2.3 | L1 | JS·JSON을 동적으로 만들 때 이스케이프 | A(6단계) | SSE의 JSON은 직렬화기로만 만든다. 페이지에 값을 넣으면 tojson을 쓴다 |
| 1.2.4 | L1 | DB 질의는 매개변수화 또는 ORM | A(4단계, 완료) | SQLAlchemy 사용(4단계 완료). 문자열 이어 붙인 SQL 금지를 ruff 규칙(S608)으로 지킨다 |
| 1.2.5 | L1 | OS 명령 주입 방지 | A(4단계, 완료) | 앱은 셸을 부르지 않는다. 운영자 명령도 subprocess를 쓰지 않는다 |
| 1.2.6 | L2 | LDAP 주입 방지 | N/A | LDAP을 쓰지 않는다 |
| 1.2.7 | L2 | XPath 주입 방지 | N/A | XML과 XPath를 쓰지 않는다 |
| 1.2.8 | L2 | LaTeX 처리기 안전 설정 | N/A | LaTeX를 쓰지 않는다 |
| 1.2.9 | L2 | 정규식 특수문자 이스케이프 | A(4단계, 완료) | 사용자 입력으로 정규식을 만들지 않는다. 고정 패턴만 쓴다(X-Request-ID 검사 등) |
| 1.3.1 | L1 | WYSIWYG HTML은 검증된 라이브러리로 정화 | N/A | 사용자 HTML 입력이 없다 |
| 1.3.2 | L1 | eval 등 동적 코드 실행 금지 | A(4단계, 완료) | ruff S307, S102로 막는다 |
| 1.3.3 | L2 | 위험 문맥에 넘기는 데이터는 사전 정화(허용 문자, 길이) | A(4단계, 완료) | 발화는 InvalidUtterance 검사가 있다. 길이 상한이 정해져 있는지 5단계에서 확인한다 |
| 1.3.4 | L2 | 사용자 SVG 정화 | N/A | SVG 업로드가 없다 |
| 1.3.5 | L2 | 사용자 Markdown, CSS, XSL 등 스크립트형 콘텐츠 정화 | N/A | 사용자 글을 그런 문법으로 해석하지 않는다. 텍스트로만 보인다(3.2.2) |
| 1.3.6 | L2 | SSRF 방지(프로토콜, 도메인, 경로, 포트 허용 목록) | N/A | 사용자가 준 URL로 서버가 요청하는 기능이 없다. 외부 주소는 모두 설정 값이다(13.2.4는 별도) |
| 1.3.7 | L2 | 사용자 입력으로 템플릿을 만들지 않음 | A(6단계) | Jinja2 템플릿은 파일에서만 읽는다. from_string에 사용자 값을 넣지 않는다 |
| 1.3.8 | L2 | JNDI 주입 방지 | N/A | JNDI가 없다 |
| 1.3.9 | L2 | memcache 주입 방지 | N/A | memcache를 쓰지 않는다 |
| 1.3.10 | L2 | 위험한 포맷 문자열 정화 | A(4단계, 완료) | 로그와 오류 문구는 고정 문구다. 사용자 값을 포맷 문자열로 쓰지 않는다 |
| 1.3.11 | L2 | SMTP, IMAP 주입 방지 | N/A | 앱은 메일을 보내지 않는다. 가입은 아이디와 비밀번호뿐이다(Q16) |
| 1.4.1 | L2 | 메모리 안전 문자열과 복사 | N/A | Python은 메모리 관리 언어다 |
| 1.4.2 | L2 | 정수 오버플로 방지 | N/A | Python 정수는 무제한이다 |
| 1.4.3 | L2 | 해제된 메모리 참조 방지 | N/A | Python은 메모리 관리 언어다 |
| 1.5.1 | L1 | XML 파서의 XXE 방지 | N/A | XML을 받거나 해석하지 않는다. SAML도 쓰지 않는다 |
| 1.5.2 | L2 | 신뢰 안 되는 데이터의 안전한 역직렬화 | A(4단계, 완료) | pickle 등을 쓰지 않는다. 문진표 YAML은 safe_load만 쓰는지 4단계 로더에서 확인한다 |

### V2 Validation and Business Logic

| ID | 레벨 | 요약 | 분류 | 비고(단계, Keycloak 설정, 근거) |
|---|---|---|---|---|
| 2.1.1 | L1 | 입력 검증 규칙을 문서로 정의 | A(5단계) | Pydantic 스키마와 API 설계서를 근거 문서로 삼는다. 보안 설계 문서에 한 쪽으로 모은다 |
| 2.1.2 | L2 | 결합 데이터의 논리적 일관성 규칙을 문서로 정의 | A(5단계) | 문진 상태와 문진표 규칙이 해당한다. 문서에 가리키기만 하면 된다 |
| 2.1.3 | L2 | 비즈니스 로직 한도(사용자별, 전체)를 문서로 정의 | A(5단계) | 동시 턴 수, 발화 길이, 사용자당 문진 수와 API 키 수의 한도를 정한다. 사용자당 한도는 아직 없다 |
| 2.2.1 | L1 | 입력을 허용 목록, 패턴, 범위로 검증 | A(4단계, 완료) | Pydantic 모델과 문진표 데이터의 허용 값(4단계) |
| 2.2.2 | L1 | 입력 검증을 신뢰 서비스 계층에서 강제 | A(4단계, 완료) | 서버(Pydantic, 서비스 계층)에서 검증한다. 화면 검증에 기대지 않는다 |
| 2.2.3 | L2 | 관련 데이터 조합이 규칙에 맞는지 확인 | A(4단계, 완료) | 문진표의 순서와 적용 조건, 칸 규칙(엔진) |
| 2.3.1 | L1 | 업무 흐름을 정해진 순서대로만 처리 | A(4단계, 완료) | 문진 상태(ACTIVE만 턴 허용), 턴 순번, 처리 잠금(임대와 울타리 표, 4단계 §15.1) |
| 2.3.2 | L2 | 문서화된 업무 한도를 구현 | A(5단계) | 2.1.3에서 정한 사용자별 한도(동시 문진 수, API 키 수, 발화 길이)를 5단계에서 구현한다 |
| 2.3.3 | L2 | 업무 작업은 전부 성공하거나 되돌림 | A(4단계, 완료) | 작업 단위 트랜잭션(4단계 §15.2) |
| 2.3.4 | L2 | 한정 자원 이중 예약 방지 | N/A | 좌석처럼 한정된 자원이 없다. 문진별 처리 잠금은 2.3.1이 다룬다 |
| 2.4.1 | L2 | 과다 호출에 대한 자동화 방지 통제 | A(5단계) | 현재 속도 제한이 없다(4단계). 로그인(Keycloak)과 API 호출(앱) 둘 다 필요하다. 아래 5장 참고 |

### V3 Web Frontend Security

| ID | 레벨 | 요약 | 분류 | 비고(단계, Keycloak 설정, 근거) |
|---|---|---|---|---|
| 3.2.1 | L1 | 브라우저가 응답을 잘못된 문맥으로 렌더링하지 않게 하는 통제 | C(Caddy·배포) | API의 JSON과 SSE에 X-Content-Type-Options와 CSP sandbox 또는 Sec-Fetch 검사. Caddy 헤더로 둔다. HTML 페이지는 6단계 |
| 3.2.2 | L1 | 텍스트는 textContent 등 안전한 함수로 렌더링 | A(6단계) | SSE 토큰을 화면에 붙일 때 innerHTML 금지 |
| 3.3.1 | L1 | 쿠키에 Secure, 이름에 __Host- 또는 __Secure- 접두사 | A(5단계) | 앱 세션 쿠키를 만들 때(5단계). 설계서 §9는 HttpOnly, Secure, SameSite만 적었으므로 접두사를 더한다 |
| 3.3.2 | L2 | 쿠키 SameSite를 용도에 맞게 | A(5단계) | 세션 쿠키는 Lax 또는 Strict. 로그인 콜백이 최상위 이동이므로 Lax가 현실적이다 |
| 3.3.3 | L2 | 쿠키 이름에 __Host- 접두사 | A(5단계) | Path=/, Domain 없음. Keycloak을 같은 호스트의 /auth 아래 두면 Keycloak 쿠키와 같은 호스트를 쓴다(3.5.4 참고) |
| 3.3.4 | L2 | 세션 토큰 쿠키에 HttpOnly, 값은 쿠키로만 전달 | A(5단계) | 설계서 §9에 있음. 토큰을 응답 본문과 URL에 넣지 않는다 |
| 3.4.1 | L1 | 모든 응답에 HSTS(1년 이상, L2는 하위 도메인 포함) | C(Caddy·배포) | Caddy header. 도메인이 한 단계 아래면 includeSubDomains 영향 범위를 확인한다 |
| 3.4.2 | L1 | CORS Access-Control-Allow-Origin은 고정값이거나 허용 목록 검증 | A(4단계, 완료) | 앱에 CORSMiddleware가 없다(4단계 확인). 같은 출처만 쓴다. 넣게 되면 허용 목록으로 한다 |
| 3.4.3 | L2 | Content-Security-Policy 헤더 | A(6단계) | 템플릿의 인라인 스크립트, 스타일 사용 여부로 정책이 갈린다. 6단계에서 정하고 헤더는 Caddy 또는 미들웨어로 보낸다 |
| 3.4.4 | L2 | 모든 응답에 X-Content-Type-Options: nosniff | C(Caddy·배포) | Caddy header |
| 3.4.5 | L2 | Referrer-Policy 설정 | C(Caddy·배포) | Caddy header(no-referrer 등). OIDC code와 state가 Referer로 새지 않게 한다 |
| 3.4.6 | L2 | 모든 응답에 CSP frame-ancestors | C(Caddy·배포) | Caddy header(frame-ancestors 'none') |
| 3.5.1 | L1 | CORS 사전 요청에 기대지 않는 요청은 앱 자신에서 왔는지 검증(CSRF 방어) | A(5단계) | 쿠키 인증이 붙는 상태 변경 요청에 CSRF 토큰 또는 Origin 검사(설계서 §9). Bearer 토큰 요청은 해당 없다 |
| 3.5.2 | L1 | 사전 요청에 기대는 경우 사전 요청 없이는 호출 못 하게 | A(5단계) | JSON Content-Type을 강제한다. text/plain 본문 파싱 금지. 쿠키 경로에는 3.5.1의 검사를 함께 둔다 |
| 3.5.3 | L1 | 민감 기능은 POST, PUT, PATCH, DELETE로 | A(4단계, 완료) | API 표(4단계 §8)에서 GET은 읽기뿐이다. 로그아웃도 POST로 한다(6단계) |
| 3.5.4 | L2 | 서로 다른 앱은 다른 호스트명에 둔다 | C(Caddy·배포) | 설계서 §5는 Caddy가 /auth는 Keycloak, 나머지는 app으로 보낸다. 같은 호스트명이라 위반이다. Keycloak을 별도 호스트명으로 분리하거나 예외를 문서화한다. 7단계 결정 사항 |
| 3.5.5 | L2 | postMessage는 출처 검증 | N/A | postMessage를 쓰지 않는다(쓰게 되면 6단계) |
| 3.7.1 | L2 | 지원되는 안전한 클라이언트 기술만 | A(6단계) | 플러그인 없음. 외부 CDN 없이 자체 정적 파일 |
| 3.7.2 | L2 | 다른 호스트로 자동 이동은 허용 목록에서만 | A(5단계) | 로그인 뒤 복귀 경로는 내부 경로만, 로그아웃 후 이동 주소는 고정. Keycloak 쪽 Valid redirect URIs는 10.4.1 |

### V4 API and Web Service

| ID | 레벨 | 요약 | 분류 | 비고(단계, Keycloak 설정, 근거) |
|---|---|---|---|---|
| 4.1.1 | L1 | 본문 있는 응답은 Content-Type과 charset | A(4단계, 완료) | JSON은 FastAPI 기본, SSE는 text/event-stream, 문제 상세는 application/problem+json. HTML은 6단계에서 charset을 붙인다 |
| 4.1.2 | L2 | HTTP→HTTPS 자동 이동은 사람용 엔드포인트만 | C(Caddy·배포) | Caddy는 80 포트를 전부 리다이렉트한다. API 경로(/api)는 리다이렉트 대신 거절하도록 80 포트 설정을 따로 쓴다 |
| 4.1.3 | L2 | 중간 계층이 붙인 헤더는 사용자가 덮어쓸 수 없음 | C(Caddy·배포) | Caddy가 X-Forwarded-*를 덮어쓰게 하고, uvicorn은 proxy 주소만 신뢰(forwarded-allow-ips)한다 |
| 4.2.1 | L2 | HTTP 요청 밀반입 방지 | C(Caddy·배포) | Caddy와 uvicorn(h11) 표준 구현. 앞단과 뒷단 모두 HTTP/1.1 파서가 엄격한 것을 쓴다 |
| 4.3.1 | L2 | GraphQL 질의 비용 제한 | N/A | GraphQL이 없다 |
| 4.3.2 | L2 | GraphQL 내부 조회 비활성 | N/A | GraphQL이 없다 |
| 4.4.1 | L1 | WebSocket은 WSS | N/A | WebSocket이 없다. SSE만 쓴다 |
| 4.4.2 | L2 | WebSocket 핸드셰이크 Origin 검사 | N/A | WebSocket이 없다 |
| 4.4.3 | L2 | WebSocket 전용 토큰 | N/A | WebSocket이 없다 |
| 4.4.4 | L2 | WebSocket 토큰은 기존 HTTPS 세션에서 받음 | N/A | WebSocket이 없다 |

### V5 File Handling

| ID | 레벨 | 요약 | 분류 | 비고(단계, Keycloak 설정, 근거) |
|---|---|---|---|---|
| 5.1.1 | L2 | 업로드 허용 형식, 크기를 문서로 정의 | N/A | 파일 업로드가 없다 |
| 5.2.1 | L1 | 처리 가능한 크기의 파일만 받음 | N/A | 파일 업로드가 없다. 요청 본문 크기 제한은 15.2.2에서 다룬다 |
| 5.2.2 | L1 | 파일 확장자와 내용 검사 | N/A | 파일 업로드가 없다 |
| 5.2.3 | L2 | 압축 파일 해제 한도 검사 | N/A | 파일 업로드가 없다 |
| 5.3.1 | L1 | 업로드 파일이 서버 코드로 실행되지 않음 | N/A | 파일 업로드가 없다 |
| 5.3.2 | L1 | 파일 경로는 내부 생성 값으로 | N/A | 파일 업로드가 없다 |
| 5.4.1 | L2 | 사용자 파일명 검증 | N/A | 파일 업로드와 다운로드가 없다(내보내기 없음, Q15) |
| 5.4.2 | L2 | 제공 파일명 인코딩 | N/A | 파일 다운로드가 없다 |
| 5.4.3 | L2 | 신뢰 안 되는 파일은 백신 검사 | N/A | 파일 업로드가 없다 |

### V6 Authentication

| ID | 레벨 | 요약 | 분류 | 비고(단계, Keycloak 설정, 근거) |
|---|---|---|---|---|
| 6.1.1 | L1 | 무차별 대입, 크리덴셜 스터핑 방어(속도 제한, 자동화 방지, 적응형 대응)를 문서로 정의. 악의적 계정 잠금을 막는 방법 포함 | A(5단계) | 보안 설계 문서에 Keycloak 무차별 대입 감지 설정과 앱 속도 제한을 함께 적는다. 관리자 잠금 해제(§2)와 잠금 악용(DoS)의 균형도 적는다 |
| 6.1.2 | L2 | 비밀번호에 쓰지 못하게 할 맥락 단어 목록을 문서로 정의 | B(Keycloak) | 서비스 이름, 병원 이름 등을 Password Blacklist 파일에 넣고 Not Username 정책을 켠다. 목록 문서는 A5 |
| 6.1.3 | L2 | 여러 인증 경로를 모두 문서화하고 강도를 같게 유지 | A(5단계) | 경로: 웹 로그인(OIDC), API 키(client credentials), Keycloak 계정 화면과 관리 화면, 운영자 CLI(서버 권한). 5단계 문서에 표로 둔다 |
| 6.2.1 | L1 | 비밀번호 최소 8자(15자 권장) | B(Keycloak) | Authentication → Policies → Password Policy → Minimum Length를 15로 |
| 6.2.2 | L1 | 사용자가 비밀번호를 바꿀 수 있음 | B(Keycloak) | 계정 화면(Account console) 기본 기능 |
| 6.2.3 | L1 | 비밀번호 변경에 현재와 새 비밀번호 필요 | B(Keycloak) | 계정 화면의 비밀번호 변경이 현재 비밀번호를 요구한다. 확인 필요 |
| 6.2.4 | L1 | 가입과 변경 시 상위 3000개 흔한 비밀번호 대조 | B(Keycloak) | Password Policy의 Password Blacklist 정책에 파일(상위 3000 이상)을 넣는다. 파일은 Keycloak 데이터 폴더에 마운트(7단계) |
| 6.2.5 | L1 | 문자 구성 규칙 금지 | B(Keycloak) | Uppercase, Lowercase, Digits, Special Characters 정책을 쓰지 않는다 |
| 6.2.6 | L1 | 비밀번호 입력란 type=password | B(Keycloak) | Keycloak 기본 테마 |
| 6.2.7 | L1 | 붙여넣기와 비밀번호 관리자 허용 | B(Keycloak) | Keycloak 기본 테마. 테마를 바꾸더라도 막지 않는다 |
| 6.2.8 | L1 | 비밀번호를 받은 그대로 검증 | B(Keycloak) | Keycloak 기본 |
| 6.2.9 | L2 | 64자 이상 허용 | B(Keycloak) | Password Policy → Maximum Length를 쓰지 않거나 64 이상으로. 쓰는 Keycloak 버전의 기본값을 확인한다 |
| 6.2.10 | L2 | 주기적 변경 강제 금지 | B(Keycloak) | Expire Password 정책을 쓰지 않는다 |
| 6.2.11 | L2 | 맥락 단어 목록으로 쉬운 비밀번호 차단 | B(Keycloak) | 6.1.2의 Password Blacklist 파일 |
| 6.2.12 | L2 | 가입과 변경 시 유출된 비밀번호 대조 | B(Keycloak) | Password Blacklist 정책. 외부 SaaS 금지(§9)이므로 유출 목록 파일(오프라인)을 7단계에서 마운트한다. 파일 갱신은 운영자 절차 |
| 6.3.1 | L1 | 크리덴셜 스터핑과 무차별 대입 방어를 문서대로 구현 | B(Keycloak) | Realm settings → Security defenses → Brute force detection(임시 또는 영구 잠금, Max login failures, Wait increment). 관리자 잠금 해제는 §2. API 호출 쪽은 앱 속도 제한(5단계) |
| 6.3.2 | L1 | 기본 계정(root, admin, sa 등) 없음 또는 비활성 | B(Keycloak) | Keycloak 초기 임시 admin(bootstrap admin)을 설치 때 첫 관리자 계정을 만든 뒤 삭제한다(§9). 설치 절차는 7단계 |
| 6.3.3 | L2 | 다중 인증 또는 단일 인증 수단 조합 필수(L3는 하드웨어 요소) | B(Keycloak) | OTP 선택(Q16)이라 예외다. 3장에 근거와 보완 통제 |
| 6.3.4 | L2 | 다중 인증 경로에 문서에 없는 경로가 없고 강도 일관 | A(5단계) | 앱에 자체 로그인이 없다(Keycloak 하나). Keycloak의 Direct Access Grants를 끈다. 5단계 문서에 경로표 |
| 6.4.1 | L1 | 시스템이 만든 초기 비밀번호는 무작위, 정책 준수, 짧은 시간 또는 첫 사용 뒤 만료 | B(Keycloak) | 관리자가 임시 비밀번호를 발급(Q42)할 때 Temporary 켜서 첫 로그인에 변경하게 한다. 임시 값의 무작위성과 만료 시간은 Keycloak이 정하지 않는다. 운영 절차 문서화 필요 |
| 6.4.2 | L1 | 비밀번호 힌트, 지식 기반 질문 없음 | B(Keycloak) | Keycloak 기본으로 없다 |
| 6.4.3 | L2 | 분실 비밀번호 재설정이 MFA를 우회하지 않음 | B(Keycloak) | Realm settings → Login → Forgot password를 끈다(메일 없음, 관리자가 임시 비밀번호 발급). 임시 비밀번호로 들어와도 OTP가 등록된 사용자는 OTP를 요구받는다 |
| 6.4.4 | L2 | MFA 요소 분실 시 등록 때와 같은 수준의 신원 확인 | B(Keycloak) | 관리자가 OTP를 초기화(Credentials 삭제)하기 전 본인 확인 절차를 문서로 둔다(운영 절차) |
| 6.5.1 | L2 | 조회 비밀, 출처 외 인증 코드, TOTP는 한 번만 유효 | B(Keycloak) | Authentication → Policies → OTP Policy에서 Reusable code를 끈다(기본). 확인 필요 |
| 6.5.2 | L2 | 저장하는 조회 비밀은 해시 | N/A | 복구 코드(조회 비밀)를 쓰지 않는다. 쓰게 되면 Keycloak 해시 저장으로 충족 |
| 6.5.3 | L2 | OTP 시드, 코드는 CSPRNG로 생성 | B(Keycloak) | Keycloak 기본 |
| 6.5.4 | L2 | 코드는 최소 20비트 엔트로피 | B(Keycloak) | OTP Policy → Number of digits 6 |
| 6.5.5 | L2 | 코드 수명 제한(TOTP 최대 30초) | B(Keycloak) | OTP Policy → Period 30, Look around window 1. 확인 필요 |
| 6.6.1 | L2 | 전화망(SMS, 음성) OTP | N/A | SMS OTP를 쓰지 않는다 |
| 6.6.2 | L2 | 출처 외 인증 요청 결합 | N/A | 출처 외 인증 수단을 쓰지 않는다 |
| 6.6.3 | L2 | 코드 기반 출처 외 인증의 무차별 대입 방어 | N/A | 출처 외 인증 수단을 쓰지 않는다. TOTP 무차별 대입은 6.3.1 잠금이 막는다 |
| 6.8.1 | L2 | 다중 IdP의 신원 위장 방지 | N/A | IdP는 Keycloak 하나이고 외부 IdP 연동이 없다 |
| 6.8.2 | L2 | 인증 주장(JWT 등) 서명 존재와 유효성을 항상 검증 | A(5단계) | ID 토큰은 Authlib이 JWKS로 서명을 검증하게 한다. 접근 토큰은 introspection(9.1.1) |
| 6.8.3 | L2 | SAML 주장 1회 사용 | N/A | SAML을 쓰지 않는다 |
| 6.8.4 | L2 | IdP가 돌려준 인증 강도, 방식, 최근성을 검증 | A(5단계) | 특정 기능에 최근 인증이 필요하다고 정하면(예: API 키 발급) auth_time 또는 max_age로 확인한다. 정하지 않으면 해당 없음. 5단계 설계 결정 |

### V7 Session Management

| ID | 레벨 | 요약 | 분류 | 비고(단계, Keycloak 설정, 근거) |
|---|---|---|---|---|
| 7.1.1 | L2 | 비활동 타임아웃과 절대 수명을 문서로 정의 | A(5단계) | 앱 세션과 Keycloak SSO 세션 값을 한 표로. NIST SP 800-63B와 다르면 근거를 쓴다 |
| 7.1.2 | L2 | 동시 세션 수와 한도 도달 시 동작을 문서로 정의 | A(5단계) | 보완 통제 후보. Keycloak은 사용자 세션 한도 설정이 있다(B, 버전 확인) |
| 7.1.3 | L2 | 연합 세션 시스템과 수명 조정 방법을 문서로 정의 | A(5단계) | 앱 세션(DB)과 Keycloak SSO 세션이 두 겹이다. 상호 관계를 적는다 |
| 7.2.1 | L1 | 세션 토큰 검증은 신뢰하는 백엔드에서 | A(5단계) | 앱이 쿠키를 DB 세션으로 찾고, 접근 토큰은 introspection으로 확인한다(설계서 §9) |
| 7.2.2 | L1 | 세션 관리는 동적으로 만든 토큰(정적 API 비밀 아님) | A(5단계) | 불투명 세션 쿠키. API 키는 client secret으로 토큰을 받아 쓰는 구조라 요청마다 정적 비밀을 보내지 않는다 |
| 7.2.3 | L1 | 참조 토큰은 고유, CSPRNG, 128비트 이상 | A(5단계) | secrets.token_urlsafe(32) 이상. UUID를 세션 토큰으로 쓰지 않는다(11.5.1) |
| 7.2.4 | L1 | 로그인과 재인증 때 새 세션 토큰 발급, 이전 것 종료 | A(5단계) | OIDC 콜백에서 세션을 새로 만들고 로그인 전 세션을 삭제한다 |
| 7.3.1 | L2 | 비활동 타임아웃으로 재인증 강제 | A(5단계) | 앱 세션 만료와 Keycloak SSO Session Idle을 함께 정한다(B) |
| 7.3.2 | L2 | 절대 최대 수명으로 재인증 강제 | A(5단계) | 앱 세션 최대 수명과 Keycloak SSO Session Max를 함께 정한다(B) |
| 7.4.1 | L1 | 로그아웃 또는 만료 뒤 세션 사용 불가 | A(5단계) | DB 세션 삭제, Keycloak 로그아웃(RP 시작), 토큰 폐기(revocation) |
| 7.4.2 | L1 | 계정 비활성, 삭제 시 모든 세션 종료 | A(5단계) | 요청마다 introspection과 문진 역할 확인으로 회수 즉시 차단(설계서 §9). API 키도 같다 |
| 7.4.3 | L2 | 인증 요소 변경 뒤 다른 세션 종료 선택지 제공 | B(Keycloak) | Keycloak 계정 화면의 비밀번호 변경에 Log out from other sessions가 있다 |
| 7.4.4 | L2 | 인증이 필요한 모든 화면에 로그아웃이 눈에 잘 띔 | A(6단계) | 6단계 화면 공통 틀에 둔다 |
| 7.4.5 | L2 | 관리자가 개별, 전체 사용자 세션 종료 가능 | B(Keycloak) | Keycloak 관리 화면 Sessions. 앱 세션은 introspection이 비활성이 되어 같이 끊긴다 |
| 7.5.1 | L2 | 인증에 영향을 주는 계정 속성 변경 전 완전 재인증 | B(Keycloak) | 비밀번호와 OTP 변경은 Keycloak 계정 화면이 맡는다. 앱은 계정 변경 기능이 없다 |
| 7.5.2 | L2 | 사용자가 활성 세션 목록을 보고 종료 | B(Keycloak) | 계정 화면의 Device activity |
| 7.6.1 | L2 | RP와 IdP 사이 세션 수명, 종료가 문서대로 동작 | A(5단계) | 앱 세션 만료가 SSO 세션보다 길지 않게 하고, 갱신 실패 시 로그아웃한다. Keycloak 값은 B |
| 7.6.2 | L2 | 세션 생성에는 사용자 동의나 명시적 동작 필요 | A(5단계) | 로그인은 사용자가 누르는 동작(링크, POST)으로만 시작한다. 로그인 없이 자동 세션 생성 금지 |

### V8 Authorization

| ID | 레벨 | 요약 | 분류 | 비고(단계, Keycloak 설정, 근거) |
|---|---|---|---|---|
| 8.1.1 | L1 | 기능, 데이터별 접근 제한 규칙을 문서로 정의 | A(5단계) | 문진 역할(승인), 소유자 본인만, 운영자는 서버 권한. 5단계 문서 |
| 8.1.2 | L2 | 필드 수준 접근 규칙을 문서로 정의 | A(5단계) | API 응답에 내보내는 필드 목록(모델 내부 입출력은 환자에게 보이지 않음), API 키 비밀값은 발급 때 한 번만 |
| 8.2.1 | L1 | 기능 수준 접근은 명시적 권한이 있는 소비자만 | A(5단계) | current_patient 의존성이 인증과 문진 역할을 확인한다. 4단계는 늘 401(이음매) |
| 8.2.2 | L1 | 데이터 수준 접근 통제(IDOR, BOLA 방지) | A(4단계, 완료) | 문진마다 owner_id, 남의 문진은 404(4단계 §4). 5단계 시험에서 다른 환자로 확인 |
| 8.2.3 | L2 | 필드 수준 접근 통제(BOPLA 방지) | A(4단계, 완료) | 응답 모델이 내보낼 필드만 담는다(4단계 §8). 요청 모델은 extra 금지 확인(15.3.3) |
| 8.3.1 | L1 | 인가 규칙은 신뢰 서비스 계층에서 강제 | A(5단계) | current_patient가 FastAPI 의존성에서 서버 쪽 introspection으로 판단 |
| 8.4.1 | L2 | 다중 테넌트 통제 | N/A | 테넌트가 하나다. 환자 사이 분리는 8.2.2 |

### V9 Self-contained Tokens

| ID | 레벨 | 요약 | 분류 | 비고(단계, Keycloak 설정, 근거) |
|---|---|---|---|---|
| 9.1.1 | L1 | 자체 포함 토큰은 서명, MAC으로 변조 검증 | A(5단계) | 접근 토큰은 introspection(참조 토큰처럼 취급)이라 앱이 JWT를 직접 풀지 않는다. ID 토큰은 Authlib이 검증 |
| 9.1.2 | L1 | 토큰 알고리즘 허용 목록 | A(5단계) | ID 토큰 서명 알고리즘을 RS256 등 하나로 고정하고 none 거부. Keycloak 서명 알고리즘도 맞춘다 |
| 9.1.3 | L1 | 검증 키는 신뢰하는 사전 설정 출처에서만 | A(5단계) | JWKS 주소를 설정(issuer)에서만 읽는다. 토큰 헤더의 jku, x5u, jwk를 따르지 않는다 |
| 9.2.1 | L1 | 유효 기간(nbf, exp) 검증 | A(5단계) | Authlib의 클레임 검증, introspection의 active |
| 9.2.2 | L2 | 토큰 종류와 용도 확인 | A(5단계) | 접근 토큰 자리에 ID 토큰을 받지 않는다. introspection의 token_type 또는 typ 확인 |
| 9.2.3 | L2 | 이 서비스용(audience) 토큰만 수락 | A(5단계) | introspection 응답의 aud를 앱 값과 비교한다. Keycloak에서 Audience mapper를 켠다(B) |
| 9.2.4 | L2 | 같은 키로 여러 audience에 발급하면 audience 제한을 포함 | B(Keycloak) | Keycloak 영역 키는 모든 클라이언트가 공유한다. 클라이언트마다 Audience 매퍼로 aud를 넣는다 |

### V10 OAuth and OIDC

| ID | 레벨 | 요약 | 분류 | 비고(단계, Keycloak 설정, 근거) |
|---|---|---|---|---|
| 10.1.1 | L2 | 토큰은 꼭 필요한 구성요소에만 전달 | A(5단계) | 서버 쪽 세션에만 두고 브라우저에는 불투명 쿠키(설계서 §9). 토큰을 로그, 페이지에 내지 않는다 |
| 10.1.2 | L2 | 인가 코드, ID 토큰은 같은 사용자 에이전트 세션에서 시작한 흐름의 값만 수락 | A(5단계) | state와 nonce를 로그인 전 세션에 묶는다(Authlib) |
| 10.2.1 | L2 | 코드 흐름의 CSRF 방어(PKCE 또는 state) | A(5단계) | PKCE(S256)와 state를 모두 쓴다 |
| 10.2.2 | L2 | 여러 인가 서버 사이 혼동 공격 방어 | N/A | 인가 서버가 Keycloak 하나다. iss 검증은 Authlib 기본으로 두 겹 방어가 된다 |
| 10.3.1 | L2 | 자원 서버는 이 서비스용 토큰만 수락 | A(5단계) | 9.2.3과 같다 |
| 10.3.2 | L2 | 위임 권한 클레임(sub, scope)으로 인가 결정 | A(5단계) | introspection의 scope와 realm 역할(문진 역할)로 결정한다 |
| 10.3.3 | L2 | 사용자 식별은 재할당되지 않는 클레임으로 | A(5단계) | PatientId는 sub(설계서 §9). preferred_username 등 바뀔 수 있는 값은 쓰지 않는다 |
| 10.3.4 | L2 | 필요한 인증 강도, 최근성을 토큰에서 확인 | A(5단계) | 6.8.4와 같다. 필요한 기능이 없으면 해당 없다 |
| 10.4.1 | L1 | 리디렉션 URI는 클라이언트별 사전 등록과 정확한 문자열 비교 | B(Keycloak) | app 클라이언트의 Valid redirect URIs에 와일드카드 없이 등록 |
| 10.4.2 | L1 | 인가 코드는 한 번만 사용 | B(Keycloak) | Keycloak 기본 |
| 10.4.3 | L1 | 인가 코드 수명 최대 10분 | B(Keycloak) | Realm settings → Tokens → Client login timeout(기본 1분) |
| 10.4.4 | L1 | 클라이언트가 쓰는 grant만 허용 | B(Keycloak) | app 클라이언트는 Standard flow만, Implicit과 Direct access grants 끔. API 키 클라이언트는 Service accounts만 |
| 10.4.5 | L1 | 공개 클라이언트의 refresh 토큰 재생 방어 | N/A | 공개 클라이언트가 없다(app은 confidential) |
| 10.4.6 | L2 | 코드 흐름은 PKCE를 필수로 | B(Keycloak) | Client → Advanced → Proof Key for Code Exchange Code Challenge Method = S256. 앱은 PKCE를 보낸다(A5) |
| 10.4.7 | L2 | 무인증 동적 클라이언트 등록 위험 완화 | B(Keycloak) | Client registration policies에서 익명 등록을 막는다. API 키 클라이언트는 앱이 관리 API로 만든다(인증됨) |
| 10.4.8 | L2 | refresh 토큰은 절대 만료가 있음 | B(Keycloak) | SSO Session Max와 Client Session Max. 슬라이딩이어도 상한을 둔다 |
| 10.4.9 | L2 | 사용자가 인가 서버 화면에서 refresh, 참조 접근 토큰 폐기 가능 | B(Keycloak) | 계정 화면의 Applications와 Device activity. API 키 폐기는 앱 화면(6단계)에서도 제공 |
| 10.4.10 | L2 | confidential 클라이언트는 백채널 요청에서 인증 | B(Keycloak) | Client authentication 켬. 앱이 client secret을 보낸다 |
| 10.4.11 | L2 | 클라이언트에는 필요한 scope만 | B(Keycloak) | Client scopes에서 쓰지 않는 기본 scope 제거. API 키 서비스 계정에는 최소 역할만 |
| 10.5.1 | L2 | ID 토큰 재생 방어(nonce) | A(5단계) | nonce를 보내고 검증한다(Authlib) |
| 10.5.2 | L2 | ID 토큰의 sub로 사용자 식별 | A(5단계) | 10.3.3과 같다 |
| 10.5.3 | L2 | 인가 서버 메타데이터의 issuer가 다르면 거부 | A(5단계) | issuer를 설정 값으로 고정하고 discovery의 issuer를 비교한다 |
| 10.5.4 | L2 | ID 토큰 aud가 client_id와 같음을 검증 | A(5단계) | Authlib 기본 검증 |
| 10.5.5 | L2 | 백채널 로그아웃 시 DoS와 JWT 혼동 방지 | N/A | 백채널 로그아웃을 쓰지 않는다. 요청마다 introspection으로 회수를 확인한다. 쓰게 되면 5단계 |
| 10.6.1 | L2 | OP의 response mode는 code 등만 | B(Keycloak) | Implicit과 Hybrid를 끈다(10.4.4) |
| 10.6.2 | L2 | 강제 로그아웃 DoS 완화 | B(Keycloak) | Keycloak 로그아웃은 id_token_hint나 사용자 확인을 요구한다(기본). post_logout_redirect_uri도 등록 |
| 10.7.1 | L2 | 인가 요청마다 사용자 동의 | B(Keycloak) | 우리 앱은 같은 서비스의 first-party 클라이언트라 Consent required를 끈다. 클라이언트 신원이 정확한 redirect URI로 확정되므로 근거를 문서에 적는다 |
| 10.7.2 | L2 | 동의 화면에 충분한 정보 | N/A | 동의 화면을 두지 않는다(first-party, Q38에서 개인정보 동의 화면도 지금 없음) |
| 10.7.3 | L2 | 사용자가 동의를 검토, 변경, 철회 | N/A | 동의를 받지 않는다 |

### V11 Cryptography

| ID | 레벨 | 요약 | 분류 | 비고(단계, Keycloak 설정, 근거) |
|---|---|---|---|---|
| 11.1.1 | L2 | 암호 키 관리 정책과 수명 주기를 문서로 정의 | A(5단계) | Keycloak 영역 키, 앱 세션 비밀, DB 비밀번호, client secret, HF 토큰, TLS 키 |
| 11.1.2 | L2 | 암호 자산 목록을 유지 | A(5단계) | 알고리즘, 키, 인증서 목록을 5단계 문서에 표로 |
| 11.2.1 | L2 | 검증된 암호 구현 사용 | A(4단계, 완료) | Python 표준 secrets와 hashlib, Authlib. 직접 구현 없음 |
| 11.2.2 | L2 | 암호 방식을 바꿀 수 있는 설계(crypto agility) | A(5단계) | 알고리즘을 설정 값으로 두고 문서화한다 |
| 11.2.3 | L2 | 모든 암호 요소는 128비트 이상 보안 | B(Keycloak) | Keycloak 영역 키 RSA 3072 이상 또는 ES256(Realm settings → Keys → Providers). 기본 RSA 2048은 112비트라 부족하다 |
| 11.3.1 | L1 | ECB 등 취약한 블록 모드, 패딩 금지 | A(5단계) | 앱이 세션 DB의 토큰을 응용 수준에서 암호화하기로 하면 적용. 안 하면 해당 없음. 5단계 결정 |
| 11.3.2 | L1 | AES-GCM 같은 승인된 암호와 모드만 | A(5단계) | 위와 같은 조건. 쓰면 cryptography의 AESGCM |
| 11.3.3 | L2 | 암호화 데이터는 변조 방지(인증된 암호화) | A(5단계) | 위와 같은 조건 |
| 11.4.1 | L1 | 승인된 해시 함수만 | A(4단계, 완료) | 문진표 해시(content_hash)가 SHA-256 이상인지 4단계 구현에서 확인 |
| 11.4.2 | L2 | 비밀번호는 승인된 KDF로 저장 | B(Keycloak) | Authentication → Policies → Password Policy → Hashing Algorithm(argon2 또는 pbkdf2-sha512, 반복 횟수는 최신 권고대로) |
| 11.4.3 | L2 | 서명, 무결성용 해시는 충돌 저항 256비트 이상 | A(4단계, 완료) | SHA-256 이상 |
| 11.4.4 | L2 | 비밀번호에서 키를 유도 | N/A | 비밀번호로 키를 만들지 않는다 |
| 11.5.1 | L2 | 추측 불가 값은 CSPRNG로 128비트 이상(UUID는 부적합) | A(5단계) | 세션 쿠키, CSRF 토큰, state, nonce는 secrets 사용. 4단계가 쓰는 UUID(문진 ID, 처리 표)는 비밀이 아니고 접근 통제가 지킨다는 점을 문서에 적는다 |
| 11.6.1 | L2 | 키 생성, 서명에 승인된 알고리즘만 | B(Keycloak) | Keycloak 키 공급자 설정, TLS는 Caddy 기본 |

### V12 Secure Communication

| ID | 레벨 | 요약 | 분류 | 비고(단계, Keycloak 설정, 근거) |
|---|---|---|---|---|
| 12.1.1 | L1 | TLS 1.2, 1.3만, 최신 선호 | C(Caddy·배포) | Caddy 기본값 |
| 12.1.2 | L2 | 권장 암호 스위트만 | C(Caddy·배포) | Caddy 기본값 |
| 12.1.3 | L2 | mTLS 클라이언트 인증서 신뢰 검증 | N/A | mTLS를 쓰지 않는다 |
| 12.2.1 | L1 | 외부 연결은 모두 TLS, 폴백 없음 | C(Caddy·배포) | Caddy 443. 80은 리다이렉트 전용(4.1.2) |
| 12.2.2 | L1 | 외부 서비스는 공인 TLS 인증서 | C(Caddy·배포) | 설계서 §5의 운영자 인증서는 공인 CA 발급이어야 한다. 자체 서명이면 위반 |
| 12.3.1 | L2 | 앱의 모든 입출력 연결은 TLS(DB, 미들웨어 포함) | C(Caddy·배포) | 예외(Q23): 같은 서버 안의 app↔postgres, app↔keycloak, app↔vllm. 예외 근거를 문서에 적는다. 서버 밖으로 나가는 연결(모델 가중치 내려받기 등)은 TLS |
| 12.3.2 | L2 | TLS 클라이언트는 서버 인증서를 검증 | A(4단계, 완료) | httpx와 openai 클라이언트의 verify를 끄지 않는다(4단계 확인) |
| 12.3.3 | L2 | 내부 HTTP 서비스 사이도 TLS | C(Caddy·배포) | 예외(Q23): 같은 서버 안은 TLS 없음. 도커 내부 네트워크 전용이고 호스트에 포트를 열지 않는다 |
| 12.3.4 | L2 | 내부 TLS는 신뢰된 인증서 | C(Caddy·배포) | 예외(Q23): 내부 TLS를 쓰지 않으므로 해당 없음 |

### V13 Configuration

| ID | 레벨 | 요약 | 분류 | 비고(단계, Keycloak 설정, 근거) |
|---|---|---|---|---|
| 13.1.1 | L2 | 모든 통신 요구를 문서화(외부 서비스 포함) | A(5단계) | app→Keycloak, postgres, vLLM A·B, 모델 가중치 내려받기(HF) |
| 13.2.1 | L2 | 백엔드 구성요소 사이 통신은 인증(서비스 계정, 단기 토큰, 인증서). 불변 비밀번호 금지 | C(Caddy·배포) | app→postgres는 비밀번호, app→vLLM은 인증이 없다. 같은 서버 예외(Q23)로 볼지 결정이 필요하다. vLLM은 --api-key를 쓸 수 있다 |
| 13.2.2 | L2 | 백엔드 통신 계정은 최소 권한 | C(Caddy·배포) | 문진 DB 계정은 Keycloak DB를 못 본다(설계서 §5). app의 Keycloak 관리 API 서비스 계정에는 필요한 realm-management 역할만, 대리 로그인 제외(B) |
| 13.2.3 | L2 | 서비스 인증에 기본 자격 증명 금지 | C(Caddy·배포) | compose에서 비밀번호를 필수로 받고 기본값을 두지 않는다 |
| 13.2.4 | L2 | 통신 허용 외부 자원 목록 | C(Caddy·배포) | app 컨테이너의 바깥 연결은 허용 목록(내부 네트워크, 모델 서버)만. 컨테이너 네트워크 설정 |
| 13.2.5 | L2 | 서버가 요청을 보낼 수 있는 곳의 허용 목록 | C(Caddy·배포) | 13.2.4와 같다 |
| 13.3.1 | L2 | 비밀 관리 솔루션 사용 | C(Caddy·배포) | 외부 SaaS 금지(§9)이므로 Compose secrets와 파일 권한. 키 보관소 수준이 아님을 근거로 적는다 |
| 13.3.2 | L2 | 비밀 접근은 최소 권한 | C(Caddy·배포) | 서비스마다 필요한 비밀만 마운트 |
| 13.4.1 | L1 | .git 등 버전 관리 메타데이터 없음 | C(Caddy·배포) | 이미지에 .git을 넣지 않는다(.dockerignore, 필요한 것만 COPY) |
| 13.4.2 | L2 | 운영에서 디버그 모드 끔 | C(Caddy·배포) | FastAPI debug=False, uvicorn reload 금지, Keycloak은 start-dev가 아니라 start |
| 13.4.3 | L2 | 디렉터리 목록 노출 금지 | C(Caddy·배포) | Caddy file_server의 browse를 끈다 |
| 13.4.4 | L2 | HTTP TRACE 미지원 | C(Caddy·배포) | Caddy에서 TRACE를 막는다 |
| 13.4.5 | L2 | 문서와 모니터링 엔드포인트는 의도하지 않으면 노출 금지 | A(5단계) | /docs, /openapi.json, /readyz, /metrics. 5장 참고 |

### V14 Data Protection

| ID | 레벨 | 요약 | 분류 | 비고(단계, Keycloak 설정, 근거) |
|---|---|---|---|---|
| 14.1.1 | L2 | 민감 데이터를 식별하고 보호 수준으로 분류 | A(5단계) | 문진 내용(건강 정보), 계정, 세션 토큰, API 키 비밀값, 모델 오류 기록 |
| 14.1.2 | L2 | 보호 수준별 요구사항(암호화, 보존, 로깅, 접근)을 문서로 정의 | A(5단계) | 보존: 모델 오류 180일(§5), 문진 삭제 시 연쇄 삭제. 로그: §9 |
| 14.2.1 | L1 | 민감 정보를 URL, 쿼리에 넣지 않음 | A(4단계, 완료) | 문진 ID(경로)는 비밀이 아니다. 발화는 POST 본문. OIDC code와 state는 표준상 쿼리이고 일회용 |
| 14.2.2 | L2 | 로드 밸런서, 캐시에 민감 데이터가 남지 않음 | C(Caddy·배포) | Caddy 응답 캐시를 쓰지 않는다 |
| 14.2.3 | L2 | 민감 데이터를 신뢰 안 되는 당사자에게 보내지 않음 | A(6단계) | 트래커, 외부 CDN, 외부 폰트 금지(외부 SaaS 금지, §9) |
| 14.2.4 | L2 | 민감 데이터 통제(보존, 로깅, 접근)를 문서대로 구현 | A(4단계, 완료) | 4단계에서 로그 필드 제한, 보존 정리, 연쇄 삭제를 구현했다. 5단계에서 문서와 대조 |
| 14.3.1 | L1 | 로그아웃 뒤 클라이언트의 인증 데이터 삭제 | A(6단계) | 로그아웃 응답에 Clear-Site-Data를 붙이고 DOM의 대화를 비운다 |
| 14.3.2 | L2 | 민감 데이터는 Cache-Control: no-store | A(5단계) | 인증이 필요한 응답 전부(API JSON, SSE, HTML). 앱 미들웨어. 4단계에는 없다 |
| 14.3.3 | L2 | 브라우저 저장소에 세션 토큰 외 민감 데이터 금지 | A(6단계) | localStorage, sessionStorage에 대화를 넣지 않는다 |

### V15 Secure Coding and Architecture

| ID | 레벨 | 요약 | 분류 | 비고(단계, Keycloak 설정, 근거) |
|---|---|---|---|---|
| 15.1.1 | L1 | 취약한 구성요소의 위험 기반 수정 기한을 문서로 정의 | A(7단계) | 운영 문서에 기한 표(예: 치명적 7일) |
| 15.1.2 | L2 | SBOM 등 타사 라이브러리 목록 유지 | A(7단계) | uv.lock에서 CycloneDX 생성. 이미지(Keycloak, Caddy, Postgres, vLLM)도 포함 |
| 15.1.3 | L2 | 시간, 자원을 많이 쓰는 기능을 문서화하고 방어 방법 적기 | A(5단계) | 모델 호출과 SSE, 동시 턴 대기열, 20초와 30초 시간 제한(4단계 설계에 있음) |
| 15.2.1 | L1 | 수정 기한을 넘긴 구성요소 없음 | A(7단계) | pip-audit 또는 동등한 점검을 배포 전에 돌린다 |
| 15.2.2 | L2 | 시간, 자원을 많이 쓰는 기능의 가용성 방어 | A(4단계, 완료) | 동시 턴 수 제한, 시간 제한(4단계). 요청 본문 크기 제한은 Caddy(request_body max_size). 속도 제한은 2.4.1 |
| 15.2.3 | L2 | 운영에는 필요한 기능만 둠(테스트 코드, 개발 기능 금지) | A(5단계) | /docs 등 개발용 노출 제거, 이미지에 tests 제외 |
| 15.3.1 | L1 | 데이터 객체에서 필요한 필드만 반환 | A(4단계, 완료) | 응답 모델이 필드를 고른다(4단계 §8) |
| 15.3.2 | L2 | 외부 URL 호출은 리디렉션을 따르지 않음 | A(5단계) | Keycloak과 vLLM 호출의 follow_redirects=False를 명시한다 |
| 15.3.3 | L2 | 대량 할당 방어(허용 필드만) | A(4단계, 완료) | 요청 모델에 extra="forbid"를 쓰는지 4단계에서 확인한다 |
| 15.3.4 | L2 | 프록시가 원래 IP를 신뢰 가능한 필드로 전달, 로깅과 속도 제한에 사용 | C(Caddy·배포) | Caddy가 X-Forwarded-For를 정하고 uvicorn이 신뢰 주소만 받는다. 로그에는 IP를 남기지 않는다(§9). 속도 제한 키로는 5단계에서 필요 |
| 15.3.5 | L2 | 변수 형식과 엄격한 비교 | A(4단계, 완료) | mypy strict, Pydantic |
| 15.3.6 | L2 | JS 프로토타입 오염 방지 | A(6단계) | JS를 최소로 쓰고 객체 대신 Map |
| 15.3.7 | L2 | HTTP 매개변수 오염 방어 | A(4단계, 완료) | 쿼리와 본문의 같은 이름 중복을 단일 값으로 받는 Pydantic 모델 |

### V16 Security Logging and Error Handling

| ID | 레벨 | 요약 | 분류 | 비고(단계, Keycloak 설정, 근거) |
|---|---|---|---|---|
| 16.1.1 | L2 | 계층별 로깅 목록(무엇, 형식, 저장 위치, 접근 통제, 보존) | A(5단계) | app, Keycloak(이벤트), Caddy, Postgres, vLLM의 로그를 표로. §9 로그 정책 포함 |
| 16.2.1 | L2 | 로그 항목에 시각, 위치, 주체, 내용 | A(4단계, 완료) | 시각, 요청 ID, 문진 ID, 턴 순번, 오류 종류(4단계). 주체(누가)는 허용 필드에 없다. 문진 ID로 DB의 owner_id를 찾아 보완한다 |
| 16.2.2 | L2 | 시계 동기와 UTC | A(4단계, 완료) | 로그 시각은 UTC. 호스트 시계는 NTP가 필요하다(C) |
| 16.2.3 | L2 | 로그는 목록에 문서된 곳에만 저장, 전송 | A(5단계) | 16.1.1의 목록과 일치 |
| 16.2.4 | L2 | 로그 처리기가 읽고 연결할 수 있는 공통 형식 | A(4단계, 완료) | structlog JSON |
| 16.2.5 | L2 | 민감 데이터는 보호 수준에 따라 로깅 | A(4단계, 완료) | 환자 말, 상담원 말, 예외 메시지와 역추적을 로그에 남기지 않는다(4단계 §15.16). 세션 토큰은 로그에 해시도 남기지 않는다 |
| 16.3.1 | L2 | 모든 인증 작업을 로그(성공과 실패) | B(Keycloak) | Realm settings → Events → Event listeners와 Save events에서 LOGIN, LOGIN_ERROR 등을 저장. 앱의 콜백 실패와 introspection 거부는 error_kind로 남긴다(A5) |
| 16.3.2 | L2 | 인가 실패 로그 | A(5단계) | 앱이 인가 거부를 error_kind(예: authz_denied)로 남긴다. 허용 필드 안에서 가능 |
| 16.3.3 | L2 | 문서에 정의한 보안 이벤트와 통제 우회 시도 로그 | A(5단계) | 검증 실패, CSRF 실패, 속도 제한 초과를 error_kind로 남긴다. 허용 필드 안에서 가능 |
| 16.3.4 | L2 | 예상 못한 오류와 보안 통제 실패 로그 | A(4단계, 완료) | 예외 안전망이 error_kind(internal:클래스)를 남긴다(4단계) |
| 16.4.1 | L2 | 로그 주입 방지(인코딩) | A(4단계, 완료) | JSON 인코딩. 사용자 값을 로그에 넣지 않고 X-Request-ID는 패턴 검사(4단계) |
| 16.4.2 | L2 | 로그를 무단 접근과 변경에서 보호 | C(Caddy·배포) | 컨테이너 로그 저장소의 파일 권한과 접근. 운영자만 읽게 한다 |
| 16.4.3 | L2 | 로그를 논리적으로 분리된 시스템으로 안전하게 전송 | C(Caddy·배포) | 서버 한 대, 외부 SaaS 금지라 요구와 부딪힌다. 서버 밖 사본은 운영자 몫으로 문서화(§9). Q23 예외는 연결에 한정되므로 이 항목의 예외는 별도 결정이 필요하다 |
| 16.5.1 | L2 | 예상 못한 오류에는 일반 메시지(스택, 쿼리, 비밀 비노출) | A(4단계, 완료) | RFC 9457 문제 상세와 예외 안전망(4단계). 검증 오류에 입력값이 되돌아가지 않는지 확인 |
| 16.5.2 | L2 | 외부 자원 실패 시 안전하게 동작 | A(4단계, 완료) | 모델 실패는 NO_RESPONSE와 오류 이벤트, readyz 503(4단계). Keycloak 장애 시에도 접근을 열지 않는다(5단계) |
| 16.5.3 | L2 | 오류 시 안전하게 실패(fail-closed) | A(4단계, 완료) | current_patient 기본 구현이 늘 401(4단계). 5단계에서도 introspection 실패는 거부 |

### V17 WebRTC

| ID | 레벨 | 요약 | 분류 | 비고(단계, Keycloak 설정, 근거) |
|---|---|---|---|---|
| 17.1.1 | L2 | TURN 서버 접근 제한 | N/A | WebRTC를 쓰지 않는다 |
| 17.2.1 | L2 | DTLS 인증서 키 관리 | N/A | WebRTC를 쓰지 않는다 |
| 17.2.2 | L2 | 미디어 서버 DTLS 암호 스위트 | N/A | WebRTC를 쓰지 않는다 |
| 17.2.3 | L2 | SRTP 인증 검사 | N/A | WebRTC를 쓰지 않는다 |
| 17.2.4 | L2 | 잘못된 SRTP 패킷 처리 | N/A | WebRTC를 쓰지 않는다 |
| 17.3.1 | L2 | 시그널링 서버 홍수 대응 | N/A | WebRTC를 쓰지 않는다 |
| 17.3.2 | L2 | 잘못된 시그널링 메시지 처리 | N/A | WebRTC를 쓰지 않는다 |

### 결정이 필요한 항목

1. **3.5.4와 3.3.3, Keycloak 호스트명.** `/auth` 경로 방식을 유지하면 3.5.4 위반이다. 별도 호스트명(예: 인증용 하위 도메인)으로 분리할지, 예외로 문서화할지 정한다. 별도 호스트로 나누면 `__Host-` 쿠키와 SameSite 설계가 깨끗해진다.
2. **13.2.1.** app→postgres는 비밀번호, app→vLLM은 인증이 없다. 요구사항 §10의 Q23 예외가 "같은 서버 안 연결"의 인증까지 덮는지 사용자가 확인한다. 덮지 않으면 vLLM `--api-key`와 DB 인증 방식을 정한다.
3. **16.4.3.** 서버 한 대와 외부 SaaS 금지에서 "논리적으로 분리된 시스템"은 별도 로그 볼륨, 운영자 서버 밖 사본 정도다. 이 요구에 예외를 쓸지 정한다. 예외로 쓰면 6.3.3처럼 근거와 보완 통제를 문서로 남긴다.
4. **13.3.1.** 비밀 관리 솔루션(키 보관소)은 Compose secrets와 파일 권한으로 대체한다. 충족 근거를 적을지, 예외로 둘지 정한다.
5. **6.3.3의 관리자 OTP 필수 여부(3.2).**
6. **4.2와 4.3.** `/docs`, `/openapi.json`, `/readyz`를 열 의도가 있는지.

## 6. 이 점검표의 한계

- 분류는 설계서와 4단계 설계, 그리고 `src/openit/interfaces/api/health.py`와 `app.py`를 읽고 한 것이다. "A(4단계, 완료)"로 둔 항목 가운데 비고에 "확인"이라고 적은 것은 코드로 직접 확인하지 않았다(1.3.3, 1.5.2, 11.4.1, 12.3.2, 15.3.3, 16.5.1).
- Keycloak 설정 이름은 Keycloak 24 이후 관리 화면 이름을 기준으로 적었고, 쓸 버전에서 확인해야 한다.
- ASVS는 문서화 요구가 많다. 이 점검표는 어디에 쓸지만 정했고 문서 본문은 5단계에서 쓴다.
