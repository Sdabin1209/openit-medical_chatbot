# ASVS 5.0.0 L2 점검표

작성일 2026-11-29, 5단계(계정과 보안) 끝 기준이고 같은 날 사용자 결정(Q87)을 반영했다. 같은 날 6단계(웹 화면) 끝에 6단계 몫 13행을 고쳤다. 요구사항 §10(Q23, Q71)이 정한 기준이고, 형식은 [5단계 설계](../superpowers/specs/2026-11-29-phase5-accounts-security-design.md) §10을 따른다.

- 항목: [조사 표](../research/asvs-5-l2-checklist.md)의 L1·L2 253개 전부, ID와 장은 같다. 원문은 ASVS `v5.0.0_release`(커밋 `5cf9b032`). 요약은 조사 표의 것이고, 판정은 영어 원문으로 다시 확인했다.
- 판정이 바뀌면 이 문서를 고친다. 6·7단계는 자기 몫의 행을 "충족"이나 "예외"로 바꾼다.
- 7단계의 프록시는 Caddy 대신 nginx다(Q87, 비교 결과에 따름). 표의 "프록시"가 그것이고, 조사 표의 "Caddy"도 같은 자리다.

## 사용자 결정 (2026-11-29)

5단계 끝에 남은 예외와 위험 20건을 사용자가 항목별로 정했다(요구사항 §10, Q87). 대안과 근거는 [결정 자료](../research/asvs-exception-options.md)에 있다. 받아들인 항목의 행에는 "사용자 수용 2026-11-29"를 적는다.

| 번호 | ASVS | 결정 | 내용 |
|---|---|---|---|
| 1 | 3.3.1(L1)~3.3.3 | 받아들임 | Keycloak 쿠키에 `__Host-`·`__Secure-` 접두사가 없고 `SameSite=None`이다. 7단계 설치 문서에 `auth.<도메인>`의 상위 도메인을 신뢰할 수 없는 서비스와 함께 쓰지 말라고 적는다. |
| 2 | 6.5.5 | 받아들임 | TOTP 코드를 앞뒤 한 칸까지 받는 현행을 둔다. |
| 3 | 7.4.3 | 받아들임, 안내 | OTP를 지우는 화면에 '다른 세션 로그아웃'이 없다. 6단계가 "기기 목록에서 로그아웃하세요"를 안내한다. |
| 4 | 7.5.2 | 받아들임 | 계정 화면에서 세션을 끝낼 때 다시 인증하지 않는다. |
| 5 | 10.4.1(L1) | 받아들임 | Keycloak 내장 계정·관리 화면의 리디렉트 URI는 `/*`다. |
| 6 | 10.4.5(L1) | 고침 | refresh 토큰을 회전하고(재사용 0), 앱은 세션마다 갱신을 한 줄로 세운다. 판정 R5를 뒤집는다. 10.4.5는 충족이다. |
| 7 | 10.7.1 | 받아들임 | 내장 공개 client에 동의를 묻지 않는다. |
| 8 | 11.4.1(L1) | 받아들임 | TOTP와 로그인 중 쿠키 서명은 HMAC-SHA-1이다. |
| 9 | 11.2.3, 11.5.1 | 받아들임 | Keycloak의 TOTP 시드는 약 119비트다. |
| 10 | 10.3.2 | 받아들임 | 토큰의 `scope`로 인가하지 않는다. API 키는 주인 환자의 권한 전부다. |
| 11 | 11.2.2 | 받아들임 | 앱의 알고리즘은 코드 상수다. |
| 12 | 13.2.1 | 받아들임, 보강 | Q23("같은 서버 안 연결은 예외")을 인증까지로 읽는다. 7단계는 vLLM 포트를 내부망에만 두고 `--api-key`를 더한다. 앱은 키를 설정에서 받는다. |
| 13 | 16.4.3 | 받아들임 | 로그를 다른 시스템으로 보내지 않는다. 7단계 설치 설정에 로그 드라이버와 받을 주소를 바꿀 자리를 두고, 서버 밖 사본은 운영자 몫으로 적는다. |
| 14 | 10.4.11 | 고침 | `openit-web`의 `fullScopeAllowed`를 끄고 `patient` 역할만 연결한다. 10.4.11은 충족이다. |
| 15 | (ADR 0010 남은 위험 4) | 결정됨(Q86) | API 키는 비밀번호를 바꿔도 남는다. 운영자가 `openit-admin keys revoke`로 한 환자의 키를 모두 폐기한다. 비밀번호 재설정 때 자동 폐기는 하지 않는다. |
| 16 | 6.3.4 | 고침 | 관리 화면은 기존 로그인 상태를 쓰지 않는 전용 흐름 `openit admin console`을 쓴다. 관리자는 새 전용 계정으로 만든다(7단계 운영 절차). |
| 17 | (ADR 0010 남은 위험 3) | 받아들임, 관리 | `openit-backend` 비밀값이 새면 client를 고칠 수 있다. 7단계 문서에 비밀값 무작위 생성, 파일 권한, 교체 주기, 관리 이벤트 확인을 둔다. |
| 18 | 2.4.1, 6.1.1, 6.3.1 | 7단계에서 고침 | 프록시를 Caddy에서 nginx로 바꾸고 `limit_req`를 쓴다. 먼저 Traefik 등과 비교해, 필요한 기능을 모두 하면서 결합성이 더 좋으면 그것을 쓴다(비교: `../research/reverse-proxy-choice.md`). 비교 결과 nginx로 정했다(ADR 0012). |
| 19 | 7.4.2(L1) | 받아들임, 절차 | 비활성화해도 SSO 세션을 자동으로 끝내지 않는다. 7단계의 계정 사고 대응에 "Logout all sessions"를 넣는다. |
| 20 | 7.6.2 | 고침 | 로그인 `auth_time`의 시계 오차를 30초에서 5초로 줄였다. |

요구사항이나 앞선 사용자 답으로 이미 정해진 예외는 위 20건 밖이다: 2.2.3(§0.2), 6.3.3(Q16, Q71), 6.4.1(Q42, Q85), 12.3.1·12.3.3(Q23), 13.3.1(Q59), 16.2.1(§9).

## 읽는 법

- **맡는 곳:** 앱 4·5·6·7단계, Keycloak 설정, 프록시·배포, 해당 없음. "넘김:"으로 시작하는 근거는 4·5단계 몫이었다가 뒤 단계로 넘긴 것이고 이유를 적었다.
- **상태:**
  - 충족: 근거의 시험, 파일, 설정, 실측이 있다.
  - 7단계 몫: 아직 충족하지 않는다.
  - 예외: 충족하지 않으며, 이유를 근거 칸에 적었다. 요구사항(Q23, Q42, Q71 등)이 정한 것이 아니면 위 "사용자 결정"(Q87)에서 받아들인 것이다.
  - 해당 없음: 그 기능이 없다.
- **조사 분류:** 조사 표의 처음 분류다. A4~A7 앱 단계, B Keycloak, C 프록시·배포.
- **시험 표기:** `파일::시험`이다. 파일은 `tests/` 아래 경로에서 확장자를 뺀 것이고, 앞에 web이 붙으면 `web/src/` 아래의 화면 시험(Vitest)이다. `(통합)`은 `-m integration`(Docker) 시험이다. 2026-11-29에 Q87의 고침 뒤 통합 시험 115개가 파일별로 모두 통과했다.
- **(grep):** 2026-11-29에 저장소를 검색해 "없음"을 확인했다. 회귀를 막는 시험은 아니다.
- **실측 Kn:** 부록 L. 시험 Keycloak 26.8.2에 realm 파일을 가져와 손으로 확인했다. 시험이 같이 고정하는 것이 아니면 회귀 시험은 아니다.

## 요약

| 상태 | 개수 |
|---|---|
| 충족 | 128 |
| 7단계 몫 | 49 |
| 예외 | 22 |
| 해당 없음 | 54 |
| 합계 | 253 |

장별 집계.

| 장 | 충족 | 7단계 몫 | 예외 | 해당 없음 | 합 |
|---|---|---|---|---|---|
| V1 Encoding and Sanitization | 13 | 0 | 0 | 14 | 27 |
| V2 Validation and Business Logic | 8 | 1 | 1 | 1 | 11 |
| V3 Web Frontend Security | 9 | 7 | 3 | 0 | 19 |
| V4 API and Web Service | 1 | 3 | 0 | 6 | 10 |
| V5 File Handling | 0 | 0 | 0 | 9 | 9 |
| V6 Authentication | 17 | 8 | 3 | 7 | 35 |
| V7 Session Management | 14 | 2 | 2 | 0 | 18 |
| V8 Authorization | 6 | 0 | 0 | 1 | 7 |
| V9 Self-contained Tokens | 7 | 0 | 0 | 0 | 7 |
| V10 OAuth and OIDC | 20 | 0 | 3 | 6 | 29 |
| V11 Cryptography | 8 | 1 | 4 | 1 | 14 |
| V12 Secure Communication | 1 | 4 | 2 | 2 | 9 |
| V13 Configuration | 1 | 10 | 2 | 0 | 13 |
| V14 Data Protection | 7 | 2 | 0 | 0 | 9 |
| V15 Secure Coding and Architecture | 7 | 6 | 0 | 0 | 13 |
| V16 Security Logging and Error Handling | 9 | 5 | 2 | 0 | 16 |
| V17 WebRTC | 0 | 0 | 0 | 7 | 7 |

예외 항목: 2.2.3, 3.3.1, 3.3.2, 3.3.3, 6.3.3, 6.4.1, 6.5.5, 7.4.3, 7.5.2, 10.3.2, 10.4.1, 10.7.1, 11.2.2, 11.2.3, 11.4.1, 11.5.1, 12.3.1, 12.3.3, 13.2.1, 13.3.1, 16.2.1, 16.4.3. L1은 3.3.1, 6.4.1, 10.4.1, 11.4.1이다.

4·5단계 몫이었거나 realm 설정의 일인데 7단계로 넘긴 항목(각 행의 "넘김:"에 이유): 2.4.1, 6.1.1, 6.2.4, 6.2.11, 6.2.12, 6.3.1, 6.3.2, 6.3.4, 6.4.4, 7.4.2, 7.5.1, 11.1.1, 13.4.5, 14.2.4, 15.2.2, 15.2.3, 16.1.1, 16.2.2, 16.2.3, 16.2.4. 6단계 몫에서 7단계로 넘긴 항목: 3.4.3.

## 바로 볼 틈

지금 상태에서 운영하면 열려 있는 것이고, 모두 7단계가 닫는다.

| 항목 | 틈 |
|---|---|
| 2.4.1, 6.1.1, 6.3.1 | 크리덴셜 스터핑과 자동 가입을 막는 것이 없다 |
| 3.4.3 | Keycloak의 로그인·가입·계정 화면의 CSP에 `base-uri`와 스크립트 제한이 없다 |
| 7.5.1 | Keycloak 계정 REST API(`account/credentials`, `account/v1alpha1/credentials`)로 OTP를 재인증 없이 지울 수 있다 |
| 7.4.2 | 계정을 비활성화해도 SSO 세션은 남아, 다시 켜면 되살아난다 |
| 6.3.4 | 관리자 권한을 받기 전에 관리 화면에 로그인해 받은 토큰과 master realm 관리자에는 OTP가 없다 |
| 11.1.1 | DB 비밀번호를 세 구성요소가 함께 쓴다 |

앱의 남은 위험(API 키의 지속, 관리자 권한을 받기 전의 관리 화면 토큰, `openit-backend` 비밀값 유출, 임시 비밀번호)은 [ADR 0010](../adr/0010-asvs-6-3-3-optional-otp.md)에 있다.

## 항목

### V1 Encoding and Sanitization

| ID | 레벨 | 요약 | 조사 분류 | 맡는 곳 | 상태 | 근거 |
|---|---|---|---|---|---|---|
| 1.1.1 | L2 | 입력은 정규형으로 한 번만 디코딩한 뒤 처리 | A4 | 앱 4단계 | 충족 | 본문과 경로 값은 FastAPI·Pydantic이 한 번 디코딩한다. `src/openit/interfaces`·`application`에 `unquote`, `b64decode` 같은 직접 디코딩이 없다(grep). |
| 1.1.2 | L2 | 출력 인코딩은 해석기에 쓰기 직전 마지막 단계에서 | A6 | 앱 6단계 | 충족 | 화면의 HTML은 React가 그릴 때 텍스트를 인코딩한다(마지막 단계). 문자열로 HTML을 만들거나 `dangerouslySetInnerHTML`, `innerHTML`을 쓰는 곳이 `web/src`에 없다(grep). API의 JSON·SSE는 직렬화기가 보낼 때 만들고, SQL은 1.2.4. |
| 1.2.1 | L1 | HTTP·HTML 출력은 문맥에 맞게 인코딩 | A6 | 앱 6단계 | 충족 | React의 JSX 텍스트와 속성 인코딩에 맡긴다. 환자 말, 상담원 말, 문진표 문구는 텍스트로만 들어간다(web `pages/SessionPage.test.tsx::test_markup_in_a_token_shows_literally`, `questionnaire/QuestionnaireForm.test.tsx` "shows option text literally, never as markup"). HTTP 머리글에 사용자 값을 넣는 곳은 없다(`X-Request-ID`는 형식 검사 뒤 되돌린다). |
| 1.2.2 | L1 | URL을 동적으로 만들 때 문맥별 인코딩, 안전한 프로토콜만 | A6 | 앱 6단계 | 충족 | 화면이 동적 값으로 만드는 URL은 모두 `encodeURIComponent`를 거친다: 서버 호출 경로의 문진 ID와 키 ID, 화면 안 이동(router)의 문진 ID(web `pages/SessionsPage.test.tsx` "encodes the session ID into its links and into the screen a new session opens"), 로그인 뒤 돌아갈 `next`(web `auth.test.tsx`). 계정 콘솔 주소는 서버 설정에서 온 것뿐이고 `javascript:` 주소를 만들 길이 없다. 서버는 `next`로 내부 경로만 받는다(`interfaces/api/test_login_routes::test_next_rejects_external_targets`). |
| 1.2.3 | L1 | JS·JSON을 동적으로 만들 때 이스케이프 | A6 | 앱 6단계 | 충족 | 화면은 요청 본문을 `JSON.stringify`로, 서버는 JSON·SSE를 직렬화기(FastAPI, `ServerSentEvent`)로만 만든다. JS를 문자열로 만들거나 `eval`, `new Function`, 인라인 스크립트를 쓰지 않는다(grep; CSP `script-src 'self'`가 막는다, 3.4.3). |
| 1.2.4 | L1 | DB 질의는 매개변수화 또는 ORM | A4 | 앱 4단계 | 충족 | `adapters/db/unit_of_work.py`는 SQLAlchemy Core 식만 쓴다. 원문 SQL은 `interfaces/api/app.py`의 고정 문장 `SELECT 1`과 표 기본값뿐이다(grep). 조사 표가 적은 ruff S608 규칙은 켜져 있지 않다. |
| 1.2.5 | L1 | OS 명령 주입 방지 | A4 | 앱 4단계 | 충족 | `src/`에 `subprocess`, `os.system`, `shell=True`가 없다(grep). |
| 1.2.6 | L2 | LDAP 주입 방지 | N/A | 해당 없음 | 해당 없음 | LDAP을 쓰지 않는다. |
| 1.2.7 | L2 | XPath 주입 방지 | N/A | 해당 없음 | 해당 없음 | XML·XPath를 쓰지 않는다. |
| 1.2.8 | L2 | LaTeX 처리기 안전 설정 | N/A | 해당 없음 | 해당 없음 | LaTeX를 쓰지 않는다. |
| 1.2.9 | L2 | 정규식 특수문자 이스케이프 | A4 | 앱 4단계 | 충족 | 사용자 입력으로 정규식을 만들지 않는다. 패턴은 고정(`interfaces/api/request_id.py`, `account.py`)이거나 운영자 산출물인 문진표 데이터에서 만든다(`adapters/questionnaire/`). |
| 1.3.1 | L1 | WYSIWYG HTML은 검증된 라이브러리로 정화 | N/A | 해당 없음 | 해당 없음 | 사용자 HTML 입력이 없다. |
| 1.3.2 | L1 | eval 등 동적 코드 실행 금지 | A4 | 앱 4단계 | 충족 | `src/`에 `eval`, `exec`가 없다(grep). |
| 1.3.3 | L2 | 위험 문맥에 넘기는 데이터는 사전 정화(허용 문자, 길이) | A4 | 앱 4단계 | 충족 | 발화 1,000자: `application/test_turns::test_utterance_length_counts_characters`, `interfaces/api/test_turns_api::test_turn_1001_chars_is_422`. 키 이름: `interfaces/api/test_account_routes::test_bad_label_is_422`. `next`: `interfaces/api/test_login_routes::test_next_is_bounded`. |
| 1.3.4 | L2 | 사용자 SVG 정화 | N/A | 해당 없음 | 해당 없음 | SVG 입력이 없다. |
| 1.3.5 | L2 | 사용자 Markdown, CSS, XSL 등 스크립트형 콘텐츠 정화 | N/A | 해당 없음 | 해당 없음 | 사용자 글을 스크립트형 문법으로 해석하지 않는다. |
| 1.3.6 | L2 | SSRF 방지(프로토콜, 도메인, 경로, 포트 허용 목록) | N/A | 해당 없음 | 해당 없음 | 사용자가 준 URL로 서버가 요청하지 않는다. 바깥 주소는 모두 설정 값이다(`interfaces/settings.py`). |
| 1.3.7 | L2 | 사용자 입력으로 템플릿을 만들지 않음 | A6 | 앱 6단계 | 충족 | 실행 중에 템플릿을 해석하는 엔진이 없다. 화면은 빌드 때 컴파일한 React 컴포넌트이고 Jinja2는 의존성에서 빠졌다(ADR 0013). 사용자 값은 데이터로만 들어간다(1.2.1의 시험). |
| 1.3.8 | L2 | JNDI 주입 방지 | N/A | 해당 없음 | 해당 없음 | JNDI가 없다. |
| 1.3.9 | L2 | memcache 주입 방지 | N/A | 해당 없음 | 해당 없음 | memcache를 쓰지 않는다. |
| 1.3.10 | L2 | 위험한 포맷 문자열 정화 | A4 | 앱 4단계 | 충족 | 로그와 오류 문구는 고정 문구다(`interfaces/api/problems.py`). `interfaces/test_logging::test_log_line_is_json_with_allowed_fields_only`. |
| 1.3.11 | L2 | SMTP, IMAP 주입 방지 | N/A | 해당 없음 | 해당 없음 | 앱은 메일을 보내지 않는다. |
| 1.4.1 | L2 | 메모리 안전 문자열과 복사 | N/A | 해당 없음 | 해당 없음 | Python은 메모리 관리 언어다. |
| 1.4.2 | L2 | 정수 오버플로 방지 | N/A | 해당 없음 | 해당 없음 | Python 정수는 넘치지 않는다. |
| 1.4.3 | L2 | 해제된 메모리 참조 방지 | N/A | 해당 없음 | 해당 없음 | Python은 메모리 관리 언어다. |
| 1.5.1 | L1 | XML 파서의 XXE 방지 | N/A | 해당 없음 | 해당 없음 | XML을 받거나 해석하지 않는다. |
| 1.5.2 | L2 | 신뢰 안 되는 데이터의 안전한 역직렬화 | A4 | 앱 4단계 | 충족 | 문진표 YAML은 `yaml.safe_load`(`adapters/questionnaire/loader.py`), JSON은 Pydantic으로 읽는다. `pickle`이 없다(grep). |

### V2 Validation and Business Logic

| ID | 레벨 | 요약 | 조사 분류 | 맡는 곳 | 상태 | 근거 |
|---|---|---|---|---|---|---|
| 2.1.1 | L1 | 입력 검증 규칙을 문서로 정의 | A5 | 앱 5단계 | 충족 | 이 문서 부록 A. |
| 2.1.2 | L2 | 결합 데이터의 논리적 일관성 규칙을 문서로 정의 | A5 | 앱 5단계 | 충족 | 이 문서 부록 A. |
| 2.1.3 | L2 | 비즈니스 로직 한도(사용자별, 전체)를 문서로 정의 | A5 | 앱 5단계 | 충족 | 이 문서 부록 A. |
| 2.2.1 | L1 | 입력을 허용 목록, 패턴, 범위로 검증 | A4 | 앱 4단계 | 충족 | Pydantic 모델(경로 UUID, 본문)과 `application/test_turns::test_utterance_rules`, `interfaces/api/test_account_routes::test_bad_label_is_422`, `interfaces/api/test_login_routes::test_next_rejects_external_targets`, `interfaces/api/test_base::test_request_id_kept_or_replaced`. A 출력은 허용 목록 스키마(`adapters/llm/test_a_schema::test_choice_field_allows_only_its_codes_or_null`). |
| 2.2.2 | L1 | 입력 검증을 신뢰 서비스 계층에서 강제 | A4 | 앱 4단계 | 충족 | 검증은 모두 서버(`interfaces/api`, `application/turns.py`)에서 한다. `interfaces/api/test_turns_api::test_turn_1001_chars_is_422`. |
| 2.2.3 | L2 | 관련 데이터 조합이 규칙에 맞는지 확인 | A4 | 앱 4단계 | 예외 | 요구사항 §0.2(Q19, Q24): 프레임워크는 모델의 논리를 검사하지 않는다. 문진에서 서로 맞아야 하는 값의 조합은 모델 A가 정하며 그 타당성은 확인하지 않는다. 엔진은 문진표의 순서와 적용 조건만 적용하고 표에 없는 칸은 저장하지 않는다(`domain/test_enablement::test_inherits_parent_state`, `domain/turn/test_apply_values::test_unknown_saved_key_is_not_stored`). 사용자가 직접 넣는 값은 서로 묶이지 않는 한 칸짜리(환자 말, 키 이름)다. |
| 2.3.1 | L1 | 업무 흐름을 정해진 순서대로만 처리 | A4 | 앱 4단계 | 충족 | `application/test_turns::test_utterance_rules`, `application/test_turns::test_begin_locks_and_second_begin_is_busy`, `application/test_turns::test_begin_on_ended_or_closed_is_not_active`. |
| 2.3.2 | L2 | 문서화된 업무 한도를 구현 | A5 | 앱 5단계 | 충족 | 부록 A의 한도: `application/test_turns::test_utterance_length_counts_characters`, `application/test_api_keys::test_limit_five_and_compensates`, `adapters/db/test_sql_uow::test_concurrent_api_key_issue_respects_limit`(통합), `interfaces/api/test_rate_limit::test_default_limits`. |
| 2.3.3 | L2 | 업무 작업은 전부 성공하거나 되돌림 | A4 | 앱 4단계 | 충족 | `support/uow_contract::test_contract_uncommitted_changes_roll_back`(메모리·PostgreSQL 공통), `application/test_turns::test_save_failure_unlocks_and_yields_internal`. |
| 2.3.4 | L2 | 한정 자원 이중 예약 방지 | N/A | 해당 없음 | 해당 없음 | 좌석 같은 한정 자원이 없다. 문진 잠금은 2.3.1, API 키 5개 한도는 2.3.2. |
| 2.4.1 | L2 | 과다 호출에 대한 자동화 방지 통제 | A5 | 앱 5단계 | 7단계 몫 | 넘김: 앱 경로의 한도는 있다(`interfaces/api/test_rate_limit::test_turn_limit_rejects_before_lock`, `interfaces/api/test_rate_limit::test_session_start_limited_per_patient`, `interfaces/api/test_rate_limit::test_bearer_attempts_limited_per_address`, `interfaces/api/test_rate_limit::test_retry_after_header`, `interfaces/api/test_account_routes::test_api_key_issue_limited_per_patient`, `interfaces/api/test_login_routes::test_auth_routes_limited_per_address`; 부록 B). Keycloak의 가입 화면에는 자동화 방지가 없어 한 주소의 가입 25건이 1.4초에 모두 받아들여졌다(2026-11-29 과제 12 리뷰 실측). 앱의 한도는 이 화면에 닿지 않는다. 주소 제한은 설치 선택이다(ADR 0014): **on: 프록시·앱 제한 / off(Docker Desktop): 예외**. 프록시의 몫은 계속 7단계다. off에서는 Bearer 확인(introspection)도 주소별로 늦추지 않는다(환자별 한도와 키별 구조는 그대로). 7단계가 프록시를 nginx로 바꿔 `limit_req`로 막는다(판정 R22, Q87 18). |

### V3 Web Frontend Security

| ID | 레벨 | 요약 | 조사 분류 | 맡는 곳 | 상태 | 근거 |
|---|---|---|---|---|---|---|
| 3.2.1 | L1 | 브라우저가 응답을 잘못된 문맥으로 렌더링하지 않게 하는 통제 | C | 프록시·배포 | 7단계 몫 | 앱의 모든 응답에 `X-Content-Type-Options: nosniff`와 CSP(`default-src 'self'` 등, 3.4.3)가 붙는다. API·웹 경로의 JSON·SSE 응답을 직접 열었을 때를 막는 CSP `sandbox` 지시어(또는 `Sec-Fetch-*` 확인)는 아직 없다. 7단계에서 정하며, `sandbox`는 앱의 정책에 더하고(nginx는 CSP를 붙이지 않음) `Sec-Fetch-*` 규칙은 nginx에 둘 수 있다. |
| 3.2.2 | L1 | 텍스트는 textContent 등 안전한 함수로 렌더링 | A6 | 앱 6단계 | 충족 | 글자는 React의 텍스트 노드로만 넣는다. SSE 조각도 같다(web `pages/SessionPage.test.tsx::test_markup_in_a_token_shows_literally`). `innerHTML`, `dangerouslySetInnerHTML`은 `web/src`에 없다(grep). |
| 3.3.1 | L1 | 쿠키에 Secure, 이름에 __Host- 또는 __Secure- 접두사 | A5 | 앱 5단계 | 예외 | 앱의 두 쿠키는 `__Host-`와 `Secure`다(`interfaces/api/test_login_routes::test_login_callback_sets_session_cookie_and_redirects`, `interfaces/api/test_login_routes::test_login_redirects_to_the_public_authorize_endpoint`). Keycloak의 쿠키 다섯(`AUTH_SESSION_ID`, `KC_AUTH_SESSION_HASH`, `KC_RESTART`, `KEYCLOAK_IDENTITY`, `KEYCLOAK_SESSION`)은 모두 `Secure`지만 `__Host-`·`__Secure-` 접두사가 없다(`deploy/test_keycloak_realm::test_keycloak_cookie_attributes` (통합)). 이름은 Keycloak 26.8.2가 정하고 realm 설정과 서버 옵션에 바꾸는 항목이 없다. 제품을 고치지 않는다(판정 R22). 사용자 수용 2026-11-29(Q87, 1). 설치 문서의 상위 도메인 주의는 7단계다. |
| 3.3.2 | L2 | 쿠키 SameSite를 용도에 맞게 | A5 | 앱 5단계 | 예외 | 앱의 두 쿠키는 `SameSite=Lax`다(3.3.1의 앱 시험). Keycloak의 쿠키는 모두 `SameSite=None`이다(`deploy/test_keycloak_realm::test_keycloak_cookie_attributes` (통합)). 다른 site의 client도 SSO를 쓰게 하는 값이어서, 앱과 `auth.<도메인>`이 같은 site인 이 서비스에는 필요한 것보다 넓다. 바꾸는 설정이 없고 제품을 고치지 않는다(판정 R22). 사용자 수용 2026-11-29(Q87, 1). |
| 3.3.3 | L2 | 쿠키 이름에 __Host- 접두사 | A5 | 앱 5단계 | 예외 | 앱은 `__Host-openit_session`(`interfaces/api/auth.py`), `__Host-openit_login`(`login.py`)이고 `Path=/`, `Domain` 없음이다(3.3.1의 앱 시험). Keycloak의 쿠키에는 `__Host-`가 없고 경로가 `/realms/openit/`다(`deploy/test_keycloak_realm::test_keycloak_cookie_attributes` (통합)). Keycloak은 다른 호스트라(Q84) 앱의 `__Host-` 쿠키를 덮지 못한다. 제품을 고치지 않는다(판정 R22). 사용자 수용 2026-11-29(Q87, 1). |
| 3.3.4 | L2 | 세션 토큰 쿠키에 HttpOnly, 값은 쿠키로만 전달 | A5 | 앱 5단계 | 충족 | 앱: `HttpOnly`(3.3.1의 앱 시험). 세션 ID는 `Set-Cookie`로만 가고 DB에는 해시만 둔다(`application/test_auth::test_session_id_stored_as_hash_only`). `/account/session`과 `/auth/session`의 본문은 CSRF 토큰이고 세션 ID가 아니다(`interfaces/api/test_account_routes::test_account_session_returns_csrf`, `interfaces/api/test_login_routes::test_unapproved_user_fetches_the_token_and_logs_out`). Keycloak: 세션 토큰이 든 `AUTH_SESSION_ID`, `KEYCLOAK_IDENTITY`, `KC_RESTART`는 `HttpOnly`다. 스크립트가 읽는 `KEYCLOAK_SESSION`, `KC_AUTH_SESSION_HASH`는 세션 ID의 SHA-384 해시만 담으며, Keycloak의 로그인 화면 스크립트와 세션 확인 iframe이 읽도록 만든 값이다(`deploy/test_keycloak_realm::test_keycloak_cookie_attributes` (통합)). |
| 3.4.1 | L1 | 모든 응답에 HSTS(1년 이상, L2는 하위 도메인 포함) | C | 프록시·배포 | 7단계 몫 | 프록시의 HSTS(7단계). Keycloak 응답은 기본 HSTS를 이미 보낸다(실측 K16). |
| 3.4.2 | L1 | CORS Access-Control-Allow-Origin은 고정값이거나 허용 목록 검증 | A4 | 앱 4단계 | 충족 | `src/`에 `CORSMiddleware`가 없고 `Access-Control-*` 머리글을 만들지 않는다(grep). |
| 3.4.3 | L2 | Content-Security-Policy 헤더 | A6 | Keycloak 설정 | 7단계 몫 | 넘김: 앱의 응답은 충족한다. 모든 응답에 `default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self'; connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'`가 붙고(`interfaces/api/test_base::test_security_headers_on_success_and_500`, `interfaces/api/test_web_static::test_each_screen_path_answers_the_index`), 실제 화면에서 거절된 것이 없다(`browser/test_web_flow::test_a_patients_whole_visit` (통합)). API 문서를 켠 때의 `/docs`, `/redoc`만 CSP가 없고, 꺼져 있으면 그 경로에도 붙는다(`interfaces/api/test_base::test_docs_paths_keep_the_policy_while_the_docs_are_off`). 그러나 Keycloak의 응답은 충족하지 않는다. 시험 Keycloak 26.8.2(배포 realm 파일)에서 2026-11-29에 로그인, 가입, 틀린 비밀번호, 계정 콘솔, 오류 화면이 보낸 정책은 모두 `frame-src 'self'; frame-ancestors 'self'; object-src 'none';`이었다. `base-uri`, `default-src`, `script-src`가 없고 화면마다 인라인 스크립트(import map 포함)가 3~7개 있다(`<base>` 요소는 없음). realm 파일은 `browserSecurityHeaders`를 정하지 않아 Keycloak 기본값이다. 7단계 일이다. |
| 3.4.4 | L2 | 모든 응답에 X-Content-Type-Options: nosniff | C | 프록시·배포 | 7단계 몫 | 앱의 응답에는 6단계부터 붙는다(`interfaces/api/test_base::test_security_headers_on_success_and_500`). 프록시와 Keycloak 쪽 응답의 확인은 7단계. |
| 3.4.5 | L2 | Referrer-Policy 설정 | C | 프록시·배포 | 7단계 몫 | 앱의 응답에는 6단계부터 `Referrer-Policy: no-referrer`가 붙는다(3.4.4의 시험). OIDC `code`·`state`가 Referer로 새지 않게 한다. 프록시와 Keycloak 쪽 확인은 7단계. |
| 3.4.6 | L2 | 모든 응답에 CSP frame-ancestors | C | 프록시·배포 | 7단계 몫 | 앱의 응답에는 6단계부터 `frame-ancestors 'none'`이 붙는다(3.4.3의 시험). 프록시는 겹쳐 붙이지 않고, Keycloak 쪽 확인은 7단계. |
| 3.5.1 | L1 | CORS 사전 요청에 기대지 않는 요청은 앱 자신에서 왔는지 검증(CSRF 방어) | A5 | 앱 5단계 | 충족 | 동기화 토큰: `interfaces/api/test_auth_dependencies::test_cookie_post_needs_csrf_bearer_does_not`, `interfaces/api/test_auth_dependencies::test_unsafe_methods_need_csrf`, `interfaces/api/test_account_routes::test_api_key_changes_need_csrf`, `interfaces/api/test_login_routes::test_logout_requires_csrf_and_works_for_revoked_user`. |
| 3.5.2 | L1 | 사전 요청에 기대는 경우 사전 요청 없이는 호출 못 하게 | A5 | 앱 5단계 | 충족 | `/api/v1`은 `Authorization` 머리글만 받아 사전 요청이 필요하고, CORS 허용이 없다(`interfaces/api/test_auth_dependencies::test_api_routes_take_bearer_only`). 쿠키 경로는 3.5.1의 토큰을 요구한다. |
| 3.5.3 | L1 | 민감 기능은 POST, PUT, PATCH, DELETE로 | A4 | 앱 4단계 | 충족 | 상태 변경은 POST·DELETE뿐이다(`interfaces/api/sessions.py`, `turns.py`, `account.py`, `login.py`의 logout). `GET /auth/login`·`/auth/callback`은 OIDC 리디렉트이고 `state`가 지킨다(`interfaces/api/test_login_routes::test_callback_state_mismatch_or_replay_is_400`). |
| 3.5.4 | L2 | 서로 다른 앱은 다른 호스트명에 둔다 | C | 프록시·배포 | 7단계 몫 | 결정은 끝났다(Q84: `auth.<도메인>`). 프록시와 `KC_HOSTNAME` 배포는 7단계. |
| 3.5.5 | L2 | postMessage는 출처 검증 | N/A | 앱 6단계 | 충족 | `window.postMessage`는 쓰지 않는다. 탭끼리의 알림(로그아웃, 만료, 활동)은 브라우저가 같은 출처로 묶는 `BroadcastChannel`이고, 받는 쪽은 정해진 꼴의 메시지만 처리한다(`web/src/sessionChannel.ts`, web `sessionEnd.test.tsx` "ignores what is not one of its messages"). |
| 3.7.1 | L2 | 지원되는 안전한 클라이언트 기술만 | A6 | 앱 6단계 | 충족 | 플러그인, Flash, Java 애플릿, 외부 CDN 없이 자체 정적 파일(HTML, CSS, ES 모듈)만 쓴다. 빌드 결과에 외부에서 불러오는 자원이 없다(CSP `default-src 'self'`, `browser/test_web_flow::test_a_patients_whole_visit` (통합)). |
| 3.7.2 | L2 | 다른 호스트로 자동 이동은 허용 목록에서만 | A5 | 앱 5단계 | 충족 | 앱의 리디렉트는 설정의 Keycloak 공개 주소와 내부 경로뿐이다: `interfaces/api/test_login_routes::test_next_rejects_external_targets`, `interfaces/api/test_login_routes::test_login_redirects_to_the_public_authorize_endpoint`. |

### V4 API and Web Service

| ID | 레벨 | 요약 | 조사 분류 | 맡는 곳 | 상태 | 근거 |
|---|---|---|---|---|---|---|
| 4.1.1 | L1 | 본문 있는 응답은 Content-Type과 charset | A4 | 앱 4단계 | 충족 | JSON `application/json`, 문제 상세 `application/problem+json`(`interfaces/api/test_rate_limit::test_retry_after_header`), SSE는 `text/event-stream; charset=utf-8`(`interfaces/api/test_turns_api::test_turn_stream_event_names_and_data`, charset은 FastAPI `EventSourceResponse` 실측). 화면의 HTML과 스크립트도 `charset=utf-8`이다(`interfaces/api/test_web_static::test_each_screen_path_answers_the_index`, `interfaces/api/test_web_static::test_an_asset_is_cached_for_good`). |
| 4.1.2 | L2 | HTTP→HTTPS 자동 이동은 사람용 엔드포인트만 | C | 프록시·배포 | 7단계 몫 | 프록시의 80 포트: `/api`는 리다이렉트하지 않고 거절한다. |
| 4.1.3 | L2 | 중간 계층이 붙인 헤더는 사용자가 덮어쓸 수 없음 | C | 프록시·배포 | 7단계 몫 | 프록시가 `X-Forwarded-*`를 덮어쓰고 `OPENIT_FORWARDED_ALLOW_IPS`를 프록시 주소로 둔다. |
| 4.2.1 | L2 | HTTP 요청 밀반입 방지 | C | 프록시·배포 | 7단계 몫 | 프록시와 uvicorn(h11)의 표준 파서. 배포 구성에서 확인한다. |
| 4.3.1 | L2 | GraphQL 질의 비용 제한 | N/A | 해당 없음 | 해당 없음 | GraphQL이 없다. |
| 4.3.2 | L2 | GraphQL 내부 조회 비활성 | N/A | 해당 없음 | 해당 없음 | GraphQL이 없다. |
| 4.4.1 | L1 | WebSocket은 WSS | N/A | 해당 없음 | 해당 없음 | WebSocket이 없다(SSE, ADR 0008). |
| 4.4.2 | L2 | WebSocket 핸드셰이크 Origin 검사 | N/A | 해당 없음 | 해당 없음 | WebSocket이 없다. |
| 4.4.3 | L2 | WebSocket 전용 토큰 | N/A | 해당 없음 | 해당 없음 | WebSocket이 없다. |
| 4.4.4 | L2 | WebSocket 토큰은 기존 HTTPS 세션에서 받음 | N/A | 해당 없음 | 해당 없음 | WebSocket이 없다. |

### V5 File Handling

| ID | 레벨 | 요약 | 조사 분류 | 맡는 곳 | 상태 | 근거 |
|---|---|---|---|---|---|---|
| 5.1.1 | L2 | 업로드 허용 형식, 크기를 문서로 정의 | N/A | 해당 없음 | 해당 없음 | 파일 업로드가 없다. |
| 5.2.1 | L1 | 처리 가능한 크기의 파일만 받음 | N/A | 해당 없음 | 해당 없음 | 파일 업로드가 없다. CSRF 폼 읽기는 파일을 받지 않는다(`interfaces/api/test_auth_dependencies::test_unreadable_or_oversized_form_is_a_csrf_failure`). |
| 5.2.2 | L1 | 파일 확장자와 내용 검사 | N/A | 해당 없음 | 해당 없음 | 파일 업로드가 없다. |
| 5.2.3 | L2 | 압축 파일 해제 한도 검사 | N/A | 해당 없음 | 해당 없음 | 파일 업로드가 없다. |
| 5.3.1 | L1 | 업로드 파일이 서버 코드로 실행되지 않음 | N/A | 해당 없음 | 해당 없음 | 파일 업로드가 없다. |
| 5.3.2 | L1 | 파일 경로는 내부 생성 값으로 | N/A | 해당 없음 | 해당 없음 | 파일 업로드가 없다. |
| 5.4.1 | L2 | 사용자 파일명 검증 | N/A | 해당 없음 | 해당 없음 | 파일 업로드와 내려받기가 없다(Q15). |
| 5.4.2 | L2 | 제공 파일명 인코딩 | N/A | 해당 없음 | 해당 없음 | 파일 내려받기가 없다. |
| 5.4.3 | L2 | 신뢰 안 되는 파일은 백신 검사 | N/A | 해당 없음 | 해당 없음 | 파일 업로드가 없다. |

### V6 Authentication

| ID | 레벨 | 요약 | 조사 분류 | 맡는 곳 | 상태 | 근거 |
|---|---|---|---|---|---|---|
| 6.1.1 | L1 | 무차별 대입, 크리덴셜 스터핑 방어(속도 제한, 자동화 방지, 적응형 대응)를 문서로 정의. 악의적 계정 잠금을 막는 방법 포함 | A5 | 앱 5단계 | 7단계 몫 | 넘김: 비밀번호·OTP 무차별 대입 방어와 악의적 잠금을 막는 방법은 부록 B에 있다. 크리덴셜 스터핑(여러 계정에 한 번씩)과 자동 가입의 방어는 아직 없다. Keycloak의 잠금은 계정별이고, 앱의 `auth` 한도는 Keycloak의 로그인 화면에 닿지 않는다. 7단계가 nginx의 `limit_req`를 두고 부록 B에 설정 값을 적는다(판정 R22, Q87 18). 주소 제한은 설치 선택이다(ADR 0014): **on: 프록시·앱 제한 / off(Docker Desktop): 예외**. 프록시의 몫은 계속 7단계다. |
| 6.1.2 | L2 | 비밀번호에 쓰지 못하게 할 맥락 단어 목록을 문서로 정의 | B | 앱 5단계 | 충족 | 이 문서 부록 C. |
| 6.1.3 | L2 | 여러 인증 경로를 모두 문서화하고 강도를 같게 유지 | A5 | 앱 5단계 | 충족 | 이 문서 부록 D. |
| 6.2.1 | L1 | 비밀번호 최소 8자(15자 권장) | B | Keycloak 설정 | 충족 | `deploy/keycloak/openit-realm.json`의 `passwordPolicy` `length(15)`. `deploy/test_keycloak_realm::test_password_policy_rejects_short_and_blacklisted`(통합). |
| 6.2.2 | L1 | 사용자가 비밀번호를 바꿀 수 있음 | B | Keycloak 설정 | 충족 | 계정 화면의 비밀번호 변경(실측 K5, `deploy/test_keycloak_realm::test_password_change_goes_through_after_the_password` (통합)). 기본 역할에 `account`의 `manage-account`가 있다(`deploy/keycloak/openit-realm.json`). |
| 6.2.3 | L1 | 비밀번호 변경에 현재와 새 비밀번호 필요 | B | Keycloak 설정 | 충족 | 필수 동작 `UPDATE_PASSWORD`의 `max_auth_age=0`: 계정 화면에서 비밀번호를 바꾸려면 현재 비밀번호를 다시 넣은 뒤 새 비밀번호를 넣는다(`deploy/test_keycloak_realm::test_credential_change_asks_for_the_password_again`, `deploy/test_keycloak_realm::test_password_change_goes_through_after_the_password` (통합); 시험은 로그인 2초 뒤). 계정 REST API로는 비밀번호를 바꾸거나 지울 수 없다(`deploy/test_keycloak_realm::test_account_rest_removes_otp_without_reauthentication` (통합)). |
| 6.2.4 | L1 | 가입과 변경 시 상위 3000개 흔한 비밀번호 대조 | B | Keycloak 설정 | 7단계 몫 | 넘김: 운영 차단 목록은 배포가 넣는 파일이다(설계 §15.15). 정책 `passwordBlacklist`는 걸려 있으나 파일 `deploy/keycloak/openit-common-passwords.txt`는 시험용 5줄이다. 정책에 맞는(15자 이상) 상위 3,000개 이상의 운영 목록은 7단계. |
| 6.2.5 | L1 | 문자 구성 규칙 금지 | B | Keycloak 설정 | 충족 | `deploy/keycloak/openit-realm.json`의 `passwordPolicy`에 문자 구성 규칙이 없다. |
| 6.2.6 | L1 | 비밀번호 입력란 type=password | B | Keycloak 설정 | 충족 | Keycloak 로그인 화면의 입력란은 `type=password`(실측 K3). |
| 6.2.7 | L1 | 붙여넣기와 비밀번호 관리자 허용 | B | Keycloak 설정 | 충족 | 입력란에 `autocomplete=current-password`가 있고 붙여넣기를 막는 코드가 없다(실측 K3). 테마를 바꾸지 않는다. |
| 6.2.8 | L1 | 비밀번호를 받은 그대로 검증 | B | Keycloak 설정 | 충족 | 대소문자, 앞뒤 공백, 길이를 바꾼 값은 거절한다(실측 K4). |
| 6.2.9 | L2 | 64자 이상 허용 | B | Keycloak 설정 | 충족 | 129자 비밀번호 설정과 로그인(실측 K4). `maxLength` 정책이 없다. |
| 6.2.10 | L2 | 주기적 변경 강제 금지 | B | Keycloak 설정 | 충족 | `deploy/keycloak/openit-realm.json`의 `passwordPolicy`에 만료 정책(`forceExpiredPasswordChange`)이 없다. |
| 6.2.11 | L2 | 맥락 단어 목록으로 쉬운 비밀번호 차단 | B | Keycloak 설정 | 7단계 몫 | 넘김: 6.2.4와 같은 파일이다. 부록 C의 낱말을 운영 차단 목록에 넣는다. |
| 6.2.12 | L2 | 가입과 변경 시 유출된 비밀번호 대조 | B | Keycloak 설정 | 7단계 몫 | 넘김: 6.2.4와 같은 파일이다. 유출 목록(오프라인 파일, 외부 SaaS 금지)을 운영 차단 목록에 합친다. |
| 6.3.1 | L1 | 크리덴셜 스터핑과 무차별 대입 방어를 문서대로 구현 | B | Keycloak 설정 | 7단계 몫 | 넘김: 무차별 대입은 `bruteForceProtected`, `failureFactor` 5로 막는다(`deploy/test_keycloak_realm::test_brute_force_locks_after_five` (통합)). 크리덴셜 스터핑을 막는 통제는 아직 없고, Keycloak 토큰 주소의 client secret 시도도 제한하지 않는다(secret은 Keycloak이 만든 긴 값). nginx의 `limit_req`는 7단계다(6.1.1, 부록 B, 판정 R22, Q87 18). 주소 제한은 설치 선택이다(ADR 0014): **on: 프록시·앱 제한 / off(Docker Desktop): 예외**. 프록시의 몫은 계속 7단계다. |
| 6.3.2 | L1 | 기본 계정(root, admin, sa 등) 없음 또는 비활성 | B | Keycloak 설정 | 7단계 몫 | 넘김: master realm의 bootstrap admin은 설치 때 생기므로 삭제는 7단계 설치 절차다. openit realm의 사용자는 `openit-backend` 서비스 계정뿐이다(`deploy/keycloak/openit-realm.json`). |
| 6.3.3 | L2 | 다중 인증 또는 단일 인증 수단 조합 필수(L3는 하드웨어 요소) | B | Keycloak 설정 | 예외 | 환자 OTP는 선택(Q16, Q71). 근거와 보완 통제는 [ADR 0010](../adr/0010-asvs-6-3-3-optional-otp.md). |
| 6.3.4 | L2 | 다중 인증 경로에 문서에 없는 경로가 없고 강도 일관 | A5 | 앱 5단계 | 7단계 몫 | 넘김: 문서에 없는 경로는 없다(부록 D). 앱에는 자체 로그인이 없고, realm 파일의 어느 client도 password grant를 열지 않으며(`deploy/test_keycloak_realm::test_admin_needs_totp_setup`), `account` client는 로그인을 받지 않는다(`deploy/test_keycloak_realm::test_account_client_cannot_start_a_login` (통합)). 관리 화면은 SSO 세션을 쓰지 않는 전용 흐름이라, 로그인해 있던 사람이 관리자가 되어도 비밀번호와 OTP(없으면 설정)를 거친다(Q87 16: `deploy/test_keycloak_realm::test_admin_console_flow_has_no_cookie_step`, `deploy/test_keycloak_realm::test_admin_granted_during_a_session_logs_in_again_and_sets_up_otp`, `deploy/test_keycloak_realm::test_admin_with_a_session_enters_password_and_code_at_the_console` (통합)). 강도가 같지 않은 곳 둘은 7단계의 절차가 닫는다: 관리자 권한을 받기 전에 관리 화면에 비밀번호만으로 로그인해 받은 토큰은 권한을 받은 뒤 관리 권한으로 통하고(실측 K23; 관리자는 새 전용 계정으로 만든다), master realm의 bootstrap 관리자에는 MFA가 없다(설치 때 지움). API 키는 기계 자격 증명이라 OTP가 적용되지 않는다(부록 D). (판정 R24) |
| 6.4.1 | L1 | 시스템이 만든 초기 비밀번호는 무작위, 정책 준수, 짧은 시간 또는 첫 사용 뒤 만료 | B | Keycloak 설정 | 예외 | 임시 비밀번호는 관리자가 정하고(Q42) 다음 로그인 때 반드시 바꾼다(`deploy/test_keycloak_realm::test_admin_can_grant_revoke_unlock_and_set_temporary_password`, `deploy/test_keycloak_realm::test_temporary_password_is_changed_during_the_login`, 통합). 만료 시각은 없다. 남은 위험은 ADR 0010(Q85). 무작위 값과 직접 전달은 7단계 운영 절차. |
| 6.4.2 | L1 | 비밀번호 힌트, 지식 기반 질문 없음 | B | Keycloak 설정 | 충족 | Keycloak에는 비밀번호 힌트와 지식 질문이 없다. 가입 화면은 아이디와 비밀번호만 받는다(`deploy/test_keycloak_realm::test_username_password_signup_can_log_in`, 통합). |
| 6.4.3 | L2 | 분실 비밀번호 재설정이 MFA를 우회하지 않음 | B | Keycloak 설정 | 충족 | `deploy/keycloak/openit-realm.json`의 `resetPasswordAllowed` false. 임시 비밀번호로 들어와도 OTP를 설정한 사람에게는 OTP를 먼저 묻는다(실측 K6, 흐름 `openit browser optional OTP`). |
| 6.4.4 | L2 | MFA 요소 분실 시 등록 때와 같은 수준의 신원 확인 | B | Keycloak 설정 | 7단계 몫 | 넘김: OTP를 잃은 사람의 OTP를 지우기 전에 본인을 확인하는 것은 사람이 하는 운영 절차라 7단계 운영 문서에 둔다. |
| 6.5.1 | L2 | 조회 비밀, 출처 외 인증 코드, TOTP는 한 번만 유효 | B | Keycloak 설정 | 충족 | 같은 TOTP 코드의 두 번째 사용은 거절한다(실측 K6, `otpPolicyCodeReusable` false). |
| 6.5.2 | L2 | 저장하는 조회 비밀은 해시 | N/A | Keycloak 설정 | 해당 없음 | 저장하는 조회 비밀이 없다. 필수 동작 `CONFIGURE_RECOVERY_AUTHN_CODES`를 껐고 로그인 흐름에 복구 코드 단계가 없다(`deploy/test_keycloak_realm::test_recovery_codes_are_off` (통합)). |
| 6.5.3 | L2 | OTP 시드, 코드는 CSPRNG로 생성 | B | Keycloak 설정 | 충족 | TOTP 시드는 `java.security.SecureRandom`으로 만든다(Keycloak 26.8.2 `server-spi/.../models/utils/HmacOTP.java`의 `generateSecret`). 길이는 11.5.1. |
| 6.5.4 | L2 | 코드는 최소 20비트 엔트로피 | B | Keycloak 설정 | 충족 | TOTP 6자리(`otpPolicyDigits` 6, 실측 K6). |
| 6.5.5 | L2 | 코드 수명 제한(TOTP 최대 30초) | B | Keycloak 설정 | 예외 | 주기는 30초지만 `otpPolicyLookAheadWindow` 1(Keycloak 기본, 실측 K6)이라 앞뒤 한 칸의 코드도 받아, 코드 하나가 30초보다 오래 통한다. realm 설정으로 0이 가능하지만 휴대폰 시계 오차를 받으려고 기본값을 둔다(판정 R22). 사용자 수용 2026-11-29(Q87, 2). 코드는 한 번만 쓴다(6.5.1). |
| 6.6.1 | L2 | 전화망(SMS, 음성) OTP | N/A | 해당 없음 | 해당 없음 | SMS·전화 OTP를 쓰지 않는다. |
| 6.6.2 | L2 | 출처 외 인증 요청 결합 | N/A | 해당 없음 | 해당 없음 | 출처 외 인증을 쓰지 않는다. |
| 6.6.3 | L2 | 코드 기반 출처 외 인증의 무차별 대입 방어 | N/A | 해당 없음 | 해당 없음 | 출처 외 인증을 쓰지 않는다. |
| 6.8.1 | L2 | 다중 IdP의 신원 위장 방지 | N/A | 해당 없음 | 해당 없음 | IdP는 Keycloak 하나다. |
| 6.8.2 | L2 | 인증 주장(JWT 등) 서명 존재와 유효성을 항상 검증 | A5 | 앱 5단계 | 충족 | ID 토큰 서명: `interfaces/api/test_login_routes::test_id_token_signature_and_presence_checked`, `interfaces/api/test_login_routes::test_id_token_algorithm_is_restricted`. 접근 토큰은 introspection(9.1.1). |
| 6.8.3 | L2 | SAML 주장 1회 사용 | N/A | 해당 없음 | 해당 없음 | SAML을 쓰지 않는다. |
| 6.8.4 | L2 | IdP가 돌려준 인증 강도, 방식, 최근성을 검증 | A5 | 해당 없음 | 해당 없음 | 앱에는 특정 인증 강도나 최근성을 요구하는 기능이 없다. 관리자 OTP는 Keycloak 흐름 `openit browser`와 `openit admin console`이 강제한다(`deploy/test_keycloak_realm::test_admin_with_otp_finishes_login_after_the_code`). |

### V7 Session Management

| ID | 레벨 | 요약 | 조사 분류 | 맡는 곳 | 상태 | 근거 |
|---|---|---|---|---|---|---|
| 7.1.1 | L2 | 비활동 타임아웃과 절대 수명을 문서로 정의 | A5 | 앱 5단계 | 충족 | 이 문서 부록 E. |
| 7.1.2 | L2 | 동시 세션 수와 한도 도달 시 동작을 문서로 정의 | A5 | 앱 5단계 | 충족 | 이 문서 부록 E(동시 로그인 수는 제한하지 않는다). |
| 7.1.3 | L2 | 연합 세션 시스템과 수명 조정 방법을 문서로 정의 | A5 | 앱 5단계 | 충족 | 이 문서 부록 E. |
| 7.2.1 | L1 | 세션 토큰 검증은 신뢰하는 백엔드에서 | A5 | 앱 5단계 | 충족 | 세션은 서버의 `web_sessions`에서 찾고 요청마다 introspection한다(`application/auth.py`). `application/test_auth::test_session_paths`, `e2e/test_login_flow::test_web_login_to_api_key_to_turn`(통합). |
| 7.2.2 | L1 | 세션 관리는 동적으로 만든 토큰(정적 API 비밀 아님) | A5 | 앱 5단계 | 충족 | 웹은 불투명 세션 쿠키, API는 client credentials로 받은 5분짜리 토큰이다. client secret은 Keycloak 토큰 주소에만 간다(`interfaces/api/test_auth_dependencies::test_api_routes_take_bearer_only`). |
| 7.2.3 | L1 | 참조 토큰은 고유, CSPRNG, 128비트 이상 | A5 | 앱 5단계 | 충족 | `secrets.token_urlsafe(32)`(256비트, `application/auth.py`의 `start_session`). `application/test_auth::test_session_id_stored_as_hash_only`. |
| 7.2.4 | L1 | 로그인과 재인증 때 새 세션 토큰 발급, 이전 것 종료 | A5 | 앱 5단계 | 충족 | `application/test_auth::test_new_login_replaces_old_session`, `interfaces/api/test_login_routes::test_callback_replaces_the_session_the_browser_had`. |
| 7.3.1 | L2 | 비활동 타임아웃으로 재인증 강제 | A5 | 앱 5단계 | 충족 | 비활동 30분: `application/test_auth::test_session_idle_and_max_age`, `application/test_auth::test_not_approved_traffic_does_not_extend_idle`, `deploy/test_keycloak_realm::test_session_lifetimes_and_event_storage`(통합). |
| 7.3.2 | L2 | 절대 최대 수명으로 재인증 강제 | A5 | 앱 5단계 | 충족 | 최대 12시간: 위와 같은 시험. |
| 7.4.1 | L1 | 로그아웃 또는 만료 뒤 세션 사용 불가 | A5 | 앱 5단계 | 충족 | `e2e/test_login_flow::test_web_login_to_api_key_to_turn`(통합: Keycloak 세션 종료와 옛 쿠키 401), `e2e/test_login_flow::test_never_approved_user_can_log_out`(통합: 승인 전에도 로그아웃), `application/test_auth::test_end_session_deletes_even_if_idp_fails`, `application/test_auth::test_session_idle_and_max_age`. |
| 7.4.2 | L1 | 계정 비활성, 삭제 시 모든 세션 종료 | A5 | 앱 5단계 | 7단계 몫 | 넘김: 비활성·삭제한 계정은 바로 거절된다(`adapters/keycloak/test_provider::test_disable_user_makes_tokens_inactive` (통합), `application/test_auth::test_bearer_paths`; 앱 세션 행은 비활성 상태의 다음 요청 때 지운다, `application/test_auth::test_session_paths`). 삭제는 Keycloak 세션을 끝내지만, 비활성화는 SSO 세션을 남겨 다시 켜면 되살아난다(`deploy/test_keycloak_realm::test_disabling_keeps_the_sso_session_and_deleting_ends_it` (통합)). 계정을 끈 다음 그 사용자의 세션을 끝내는 운영 절차("Logout all sessions")를 7단계가 둔다. 자동 종료를 만들지 않는 것은 사용자 수용 2026-11-29(Q87, 19)이다. 삭제한 환자의 키는 정리 작업이 지운다(`application/test_api_keys::test_cleanup_removes_ownerless_rows_and_keeps_rowless_clients`). (판정 R24) |
| 7.4.3 | L2 | 인증 요소 변경 뒤 다른 세션 종료 선택지 제공 | B | Keycloak 설정 | 예외 | 비밀번호 변경과 OTP 설정 화면에는 '다른 세션 로그아웃'이 있다(실측 K5). OTP를 지우는 확인 화면에는 없다(실측 K5). 그때 환자는 계정 화면에서 세션을 끝낼 수 있다(`deploy/test_keycloak_realm::test_user_can_end_sessions_in_the_account_console` (통합)). Keycloak 26.8.2의 화면은 고치지 않는다(판정 R22). 사용자 수용 2026-11-29(Q87, 3). API 키 화면이 "기기 목록에서 로그아웃하세요"를 안내한다(web `pages/KeysPage.test.tsx`). |
| 7.4.4 | L2 | 인증이 필요한 모든 화면에 로그아웃이 눈에 잘 띔 | A6 | 앱 6단계 | 충족 | 로그인한 모든 화면의 머리에 로그아웃이 있고(web `pages/Shell.test.tsx`), 승인 대기 화면에도 있다. 세 브라우저에서 로그아웃까지 확인한다(`browser/test_web_flow::test_a_patients_whole_visit` (통합), `test_everything_works_with_the_keyboard_alone` (통합)). |
| 7.4.5 | L2 | 관리자가 개별, 전체 사용자 세션 종료 가능 | B | Keycloak 설정 | 충족 | 관리자가 사용자 하나와 realm 전체의 세션을 끝낸다(실측 K14). 앱 세션은 다음 요청의 introspection에서 끊긴다(`application/test_auth::test_session_paths`). |
| 7.5.1 | L2 | 인증에 영향을 주는 계정 속성 변경 전 완전 재인증 | B | Keycloak 설정 | 7단계 몫 | 넘김: `UPDATE_PASSWORD`, `CONFIGURE_TOTP`, `delete_credential`의 `max_auth_age=0`으로 계정 화면은 다시 인증하게 한다(`deploy/test_keycloak_realm::test_credential_change_asks_for_the_password_again`, `deploy/test_keycloak_realm::test_removing_a_credential_asks_for_the_password_again` (통합)). 이메일·전화는 사용자가 고칠 수 없다(user profile). 그러나 Keycloak 계정 REST API는 SSO 세션만으로 받은 계정 화면의 토큰으로 OTP를 재인증 없이 지운다. 경로는 `/realms/openit/account/credentials/{id}`와 `/realms/openit/account/v1alpha1/credentials/{id}`다(`deploy/test_keycloak_realm::test_account_rest_removes_otp_without_reauthentication` (통합)). 계정 화면은 이 요청을 쓰지 않으므로 7단계가 프록시에서 두 경로를 끝의 `/` 유무와 함께 막는다(판정 R23). 6단계 결정: API 키 발급은 최근 로그인을 요구한다. 웹 세션을 만든 지 `api_key_issue_max_session_minutes`(기본 10분)가 지났으면 403 `/problems/reauthentication-required`이고 화면은 다시 로그인시킨다(`interfaces/api/test_account_routes::test_issue_needs_a_recent_login`, web `pages/KeysPage.test.tsx`). 남은 것은 위의 계정 REST 경로를 막는 7단계 일이다. |
| 7.5.2 | L2 | 사용자가 활성 세션 목록을 보고 종료 | B | Keycloak 설정 | 예외 | 계정 화면의 Device activity에서 세션을 보고 끝낸다. 끝낼 때 다시 인증하게 하지 않는다: 로그인 때의 토큰만으로 끝난다(`deploy/test_keycloak_realm::test_user_can_end_sessions_in_the_account_console` (통합)). Keycloak 기본 기능을 고치거나 확장하지 않는다(판정 R22). 사용자 수용 2026-11-29(Q87, 4). |
| 7.6.1 | L2 | RP와 IdP 사이 세션 수명, 종료가 문서대로 동작 | A5 | 앱 5단계 | 충족 | 앱 최대 12시간과 SSO max 12시간이 같고, refresh가 거절되면 앱 세션을 끝낸다. refresh 토큰은 회전하며 앱은 세션마다 한 번에 하나만 갱신한다(10.4.5). `adapters/keycloak/test_provider::test_refresh_and_end_session`(통합), `application/test_auth::test_session_paths`. 부록 E. |
| 7.6.2 | L2 | 세션 생성에는 사용자 동의나 명시적 동작 필요 | A5 | 앱 5단계 | 충족 | 앱 세션은 `/auth/callback`에서만 만든다. `GET /auth/login`은 `prompt=login`을 보내고, 콜백은 ID 토큰의 `auth_time`이 이 로그인을 시작한 때(시계 오차 5초, Q87 20)보다 앞서거나 없으면 거절한다. 그래서 SSO 세션만으로는, 주소에서 `prompt`를 빼도, 앱 세션이 생기지 않는다(`interfaces/api/test_login_routes::test_login_asks_keycloak_to_authenticate_again`, `interfaces/api/test_login_routes::test_authentication_from_before_the_login_is_refused`, `e2e/test_login_flow::test_login_asks_for_the_password_though_the_sso_session_lives` (통합), `e2e/test_login_flow::test_login_with_prompt_taken_out_is_refused` (통합)). 남는 것: 비밀번호를 넣은 지 5초 안의 로그인은 그 인증을 받아들인다. |

### V8 Authorization

| ID | 레벨 | 요약 | 조사 분류 | 맡는 곳 | 상태 | 근거 |
|---|---|---|---|---|---|---|
| 8.1.1 | L1 | 기능, 데이터별 접근 제한 규칙을 문서로 정의 | A5 | 앱 5단계 | 충족 | 이 문서 부록 F. |
| 8.1.2 | L2 | 필드 수준 접근 규칙을 문서로 정의 | A5 | 앱 5단계 | 충족 | 이 문서 부록 F. |
| 8.2.1 | L1 | 기능 수준 접근은 명시적 권한이 있는 소비자만 | A5 | 앱 5단계 | 충족 | 권한 행렬: `interfaces/api/test_authorization_matrix::test_every_protected_route_has_a_row`, `interfaces/api/test_authorization_matrix::test_authorization_matrix`, `e2e/test_login_flow::test_authorization_matrix`(통합). |
| 8.2.2 | L1 | 데이터 수준 접근 통제(IDOR, BOLA 방지) | A4 | 앱 4단계 | 충족 | 행렬의 '남의 환자' 열은 404다(위 시험). `application/test_sessions::test_foreign_session_not_found`, `application/test_api_keys::test_revoke_foreign_is_not_found`. |
| 8.2.3 | L2 | 필드 수준 접근 통제(BOPLA 방지) | A4 | 앱 4단계 | 충족 | 응답 모델이 내보낼 필드만 담는다: `application/test_api_keys::test_issue_returns_secret_once_and_lists_without_it`, `interfaces/api/test_sessions_api::test_questionnaire_page_has_items_and_no_reply`. |
| 8.3.1 | L1 | 인가 규칙은 신뢰 서비스 계층에서 강제 | A5 | 앱 5단계 | 충족 | 서버의 FastAPI 의존성이 판정한다(`interfaces/api/auth.py`). `interfaces/api/test_auth_dependencies::test_api_routes_take_bearer_only`, `interfaces/api/test_auth_dependencies::test_revoked_is_403_without_distinguishing`. |
| 8.4.1 | L2 | 다중 테넌트 통제 | N/A | 해당 없음 | 해당 없음 | 테넌트가 하나다. |

### V9 Self-contained Tokens

| ID | 레벨 | 요약 | 조사 분류 | 맡는 곳 | 상태 | 근거 |
|---|---|---|---|---|---|---|
| 9.1.1 | L1 | 자체 포함 토큰은 서명, MAC으로 변조 검증 | A5 | 앱 5단계 | 충족 | ID 토큰 서명 검증(`interfaces/api/test_login_routes::test_id_token_signature_and_presence_checked`). 접근 토큰은 내용을 믿지 않고 introspection한다(`application/auth.py`). |
| 9.1.2 | L1 | 토큰 알고리즘 허용 목록 | A5 | 앱 5단계 | 충족 | RS256만: `interfaces/api/test_login_routes::test_id_token_algorithm_is_restricted`(`none`, HS256, RS512 거절). |
| 9.1.3 | L1 | 검증 키는 신뢰하는 사전 설정 출처에서만 | A5 | 앱 5단계 | 충족 | `jwks_uri`는 설정의 내부 주소로 고정(`interfaces/api/login.py`의 `LoginFlow`). 모르는 키의 서명은 거절(`interfaces/api/test_login_routes::test_id_token_signature_and_presence_checked`). |
| 9.2.1 | L1 | 유효 기간(nbf, exp) 검증 | A5 | 앱 5단계 | 충족 | `exp`: `interfaces/api/test_login_routes::test_id_token_nonce_and_iss_checked`. 접근 토큰은 introspection `active`(`application/test_auth::test_bearer_paths`). |
| 9.2.2 | L2 | 토큰 종류와 용도 확인 | A5 | 앱 5단계 | 충족 | `/api/v1`은 `client_id`가 우리 키 표에 있는 토큰만 받고, 웹 경로는 서버에 둔 접근 토큰만 쓴다. 사용자 토큰을 Bearer로 내면 401(`e2e/test_login_flow::test_authorization_matrix`의 'never' 열, 통합). |
| 9.2.3 | L2 | 이 서비스용(audience) 토큰만 수락 | A5 | 앱 5단계 | 충족 | `openit-backend`가 `aud`에 없는 토큰은 introspection이 `active: false`다(`deploy/test_keycloak_realm::test_token_without_the_backend_audience_is_inactive` (통합)). 앱은 비활성을 401로 한다(`application/test_auth::test_bearer_paths`). 앱은 `aud`를 스스로 보지 않으므로 Keycloak을 올릴 때 이 시험을 다시 돌린다. |
| 9.2.4 | L2 | 같은 키로 여러 audience에 발급하면 audience 제한을 포함 | B | Keycloak 설정 | 충족 | `deploy/keycloak/openit-realm.json`의 `openit-backend-audience` 범위. `deploy/test_keycloak_realm::test_tokens_carry_backend_audience`(통합). |

### V10 OAuth and OIDC

| ID | 레벨 | 요약 | 조사 분류 | 맡는 곳 | 상태 | 근거 |
|---|---|---|---|---|---|---|
| 10.1.1 | L2 | 토큰은 꼭 필요한 구성요소에만 전달 | A5 | 앱 5단계 | 충족 | 토큰은 `web_sessions`에만 있고 브라우저에는 불투명 쿠키만 간다(`interfaces/api/test_login_routes::test_login_callback_sets_session_cookie_and_redirects`, ADR 0002). |
| 10.1.2 | L2 | 인가 코드, ID 토큰은 같은 사용자 에이전트 세션에서 시작한 흐름의 값만 수락 | A5 | 앱 5단계 | 충족 | `state`·`nonce`·`code_verifier`는 로그인마다 새로 만들어 서버 캐시와 `__Host-openit_login` 쿠키로 묶는다: `interfaces/api/test_login_routes::test_callback_state_mismatch_or_replay_is_400`, `interfaces/api/test_login_routes::test_id_token_nonce_and_iss_checked`, `interfaces/api/test_login_routes::test_login_redirects_to_the_public_authorize_endpoint`. |
| 10.2.1 | L2 | 코드 흐름의 CSRF 방어(PKCE 또는 state) | A5 | 앱 5단계 | 충족 | PKCE S256과 `state`(`interfaces/api/test_login_routes::test_login_redirects_to_the_public_authorize_endpoint`, `interfaces/api/test_login_routes::test_callback_state_mismatch_or_replay_is_400`). |
| 10.2.2 | L2 | 여러 인가 서버 사이 혼동 공격 방어 | N/A | 해당 없음 | 해당 없음 | 인가 서버가 Keycloak 하나다. (조사 표 정정) `iss` 확인을 Authlib 기본에 맡기지 않고 앱이 명시한다(`login.py`의 `claims_options`, `interfaces/api/test_login_routes::test_id_token_nonce_and_iss_checked`). |
| 10.3.1 | L2 | 자원 서버는 이 서비스용 토큰만 수락 | A5 | 앱 5단계 | 충족 | 9.2.3과 같다. |
| 10.3.2 | L2 | 위임 권한 클레임(sub, scope)으로 인가 결정 | A5 | 앱 5단계 | 예외 | 토큰의 `scope`를 위임 권한으로 쓰지 않는다. 앱이 정의한 위임 범위가 없고 키는 주인 환자의 권한 전부다. 판정은 `sub`(웹), `client_id`→키 주인(API), 지금 realm 역할로 한다(`application/auth.py`). 사용자 수용 2026-11-29(Q87, 10). |
| 10.3.3 | L2 | 사용자 식별은 재할당되지 않는 클레임으로 | A5 | 앱 5단계 | 충족 | `PatientId`는 `sub`다(발급자는 하나): `e2e/test_login_flow::test_web_login_to_api_key_to_turn`(통합), `application/test_auth::test_session_with_mismatched_sub_is_rejected`, `adapters/keycloak/test_provider::test_introspection_sub_matches_login_sub`(통합). |
| 10.3.4 | L2 | 필요한 인증 강도, 최근성을 토큰에서 확인 | A5 | 해당 없음 | 해당 없음 | 특정 인증 강도나 최근성을 요구하는 기능이 없다(6.8.4). |
| 10.4.1 | L1 | 리디렉션 URI는 클라이언트별 사전 등록과 정확한 문자열 비교 | B | Keycloak 설정 | 예외 | `openit-web`은 정확한 URI 하나다(`deploy/test_keycloak_realm::test_install_values_come_from_environment` (통합); 뒤에 경로를 더하면 400, 실측 K7). Keycloak 내장 `account-console`, `security-admin-console`은 자기 origin의 `/*` 경로를 쓴다(`account`도 `/*`지만 표준 흐름을 껐다). 두 화면은 PKCE S256이 필수다(`deploy/test_keycloak_realm::test_account_client_cannot_start_a_login` (통합)). Keycloak 기본 설정을 고치지 않는다(판정 R22). 사용자 수용 2026-11-29(Q87, 5). |
| 10.4.2 | L1 | 인가 코드는 한 번만 사용 | B | Keycloak 설정 | 충족 | 코드를 다시 쓰면 400이고 먼저 낸 토큰도 비활성이 된다(실측 K7). |
| 10.4.3 | L1 | 인가 코드 수명 최대 10분 | B | Keycloak 설정 | 충족 | `accessCodeLifespan` 60초(실측 K7). |
| 10.4.4 | L1 | 클라이언트가 쓰는 grant만 허용 | B | Keycloak 설정 | 충족 | implicit과 password grant를 여는 client가 없고(`deploy/keycloak/openit-realm.json`, `deploy/test_keycloak_realm::test_admin_needs_totp_setup`), 코드 흐름을 받는 client는 `openit-web`, `account-console`, `security-admin-console`뿐이다(`deploy/test_keycloak_realm::test_account_client_cannot_start_a_login` (통합); 내장 `account`의 표준 흐름은 껐고 `broker`, `realm-management`는 bearer-only다). `openit-backend`와 API 키 client는 client credentials만 쓴다(`adapters/keycloak/test_provider::test_key_client_create_use_delete` (통합)). |
| 10.4.5 | L1 | 공개 클라이언트의 refresh 토큰 재생 방어 | N/A | Keycloak 설정 | 충족 | realm의 `revokeRefreshToken`이 참이고 `refreshTokenMaxReuse`가 0이다. refresh 토큰을 받는 공개 client인 내장 `account-console`, `security-admin-console`에서 갱신마다 새 토큰이 오고, 쓴 토큰을 다시 쓰면 400이며 최신 토큰까지 폐기된다(`deploy/test_keycloak_realm::test_refresh_token_is_rotated_and_reuse_is_refused`, `deploy/test_keycloak_realm::test_session_lifetimes_and_event_storage` (통합)). `account`, `admin-cli`도 공개지만 열린 grant가 없다. 회전은 realm 전체 설정이라 `openit-web`에도 걸리므로 앱은 세션마다 갱신을 한 줄로 세운다(`application/test_auth::test_concurrent_requests_on_an_expired_session_refresh_once`, `e2e/test_login_flow::test_concurrent_requests_on_an_expired_session_both_succeed` (통합)). (조사 표 정정, Q87 6: 판정 R5를 뒤집음) |
| 10.4.6 | L2 | 코드 흐름은 PKCE를 필수로 | B | Keycloak 설정 | 충족 | 코드 흐름을 받는 client 셋은 모두 PKCE S256이 필수이고 내장 `account`는 코드 요청을 받지 않는다(`deploy/test_keycloak_realm::test_account_client_cannot_start_a_login` (통합)). `openit-web`은 challenge 없는 요청과 `plain`을 거절한다(`deploy/test_keycloak_realm::test_web_client_requires_pkce_s256` (통합)). |
| 10.4.7 | L2 | 무인증 동적 클라이언트 등록 위험 완화 | B | Keycloak 설정 | 충족 | 인증 없는 동적 등록은 403(실측 K8). API 키 client는 `openit-backend`가 Admin REST로 만든다. |
| 10.4.8 | L2 | refresh 토큰은 절대 만료가 있음 | B | Keycloak 설정 | 충족 | `ssoSessionMaxLifespan` 43200(`deploy/test_keycloak_realm::test_session_lifetimes_and_event_storage`). `offline_access`는 기본 역할에서 뺐다(`deploy/test_keycloak_realm::test_new_user_has_no_patient_role`, 통합). |
| 10.4.9 | L2 | 사용자가 인가 서버 화면에서 refresh, 참조 접근 토큰 폐기 가능 | B | Keycloak 설정 | 충족 | 계정 화면에서 세션을 끝내면 그 세션의 접근 토큰이 바로 비활성이 되고 refresh 토큰이 거절된다(`deploy/test_keycloak_realm::test_user_can_end_sessions_in_the_account_console` (통합)). API 키(client credentials, refresh 토큰 없음)는 앱의 `/account/api-keys`에서 폐기하면 바로 비활성이다(`interfaces/api/test_account_routes::test_api_key_routes_issue_list_revoke`, `adapters/keycloak/test_provider::test_key_client_create_use_delete` (통합); 화면에서의 폐기는 `browser/test_web_flow::test_a_patients_whole_visit` (통합)). |
| 10.4.10 | L2 | confidential 클라이언트는 백채널 요청에서 인증 | B | Keycloak 설정 | 충족 | `openit-web`, `openit-backend`, 키 client는 confidential이다. secret 없는 요청은 401(실측 K8). |
| 10.4.11 | L2 | 클라이언트에는 필요한 scope만 | B | Keycloak 설정 | 충족 | API 키 client의 범위는 `openit-backend-audience` 하나이고 `fullScopeAllowed`가 거짓이다(`adapters/keycloak/test_provider::test_key_client_create_use_delete` (통합)). `openit-web`은 `fullScopeAllowed`를 끄고 realm 역할 `patient`만 연결했다. 웹 토큰은 `aud`가 `openit-backend`뿐이고 역할은 `patient`뿐이며, 계정 API는 그 토큰을 401로 거절한다(`deploy/test_keycloak_realm::test_web_token_carries_the_patient_role_and_nothing_else`, `deploy/test_keycloak_realm::test_account_api_rejects_the_web_token` (통합)). `openit-backend`의 토큰에는 그 서비스 계정의 `realm-management` 권한만 있다. client 범위는 셋 다 쓰는 것만이다(`deploy/test_keycloak_realm::test_our_clients_have_only_the_scopes_they_need` (통합)). Keycloak 내장 client의 범위는 기본 그대로다: `account-console`은 `manage-account`, `view-groups`뿐이고, `security-admin-console`은 full scope이지만 토큰에 역할을 담지 않으며(`deploy/test_keycloak_realm::test_admin_can_grant_revoke_unlock_and_set_temporary_password`) 관리 화면은 로그인한 관리자의 권한으로 일한다. (Q87 14) |
| 10.5.1 | L2 | ID 토큰 재생 방어(nonce) | A5 | 앱 5단계 | 충족 | `interfaces/api/test_login_routes::test_id_token_nonce_and_iss_checked`(`nonce`). |
| 10.5.2 | L2 | ID 토큰의 sub로 사용자 식별 | A5 | 앱 5단계 | 충족 | ID 토큰의 `sub`로 세션을 만든다(`interfaces/api/test_login_routes::test_login_callback_sets_session_cookie_and_redirects`, `interfaces/api/test_login_routes::test_id_token_nonce_and_iss_checked`). |
| 10.5.3 | L2 | 인가 서버 메타데이터의 issuer가 다르면 거부 | A5 | 해당 없음 | 해당 없음 | (조사 표 정정) discovery 메타데이터를 쓰지 않는다. 발급자와 주소는 설정 값으로 하나씩 등록한다(`login.py`의 `LoginFlow`). ID 토큰의 `iss`는 확인한다(`interfaces/api/test_login_routes::test_id_token_nonce_and_iss_checked`). |
| 10.5.4 | L2 | ID 토큰 aud가 client_id와 같음을 검증 | A5 | 앱 5단계 | 충족 | (조사 표 정정) Authlib은 `aud`를 기본으로 확인하지 않는다. 앱이 `aud`=client_id를 필수로 건다(`login.py`의 `claims_options`). `interfaces/api/test_login_routes::test_id_token_nonce_and_iss_checked`. |
| 10.5.5 | L2 | 백채널 로그아웃 시 DoS와 JWT 혼동 방지 | N/A | 해당 없음 | 해당 없음 | 백채널 로그아웃을 쓰지 않는다. 회수는 요청마다 introspection으로 본다. |
| 10.6.1 | L2 | OP의 response mode는 code 등만 | B | Keycloak 설정 | 충족 | implicit·hybrid가 꺼져 있다(`deploy/keycloak/openit-realm.json`). `response_type=token`은 거절(실측 K7). |
| 10.6.2 | L2 | 강제 로그아웃 DoS 완화 | B | Keycloak 설정 | 충족 | `id_token_hint` 없는 로그아웃 GET은 확인 화면만 보이고 세션을 끝내지 않는다(실측 K12). |
| 10.7.1 | L2 | 인가 요청마다 사용자 동의 | B | Keycloak 설정 | 예외 | 동의 화면을 두지 않는다(`consentRequired` false). `openit-web`은 secret과 정확한 리디렉트 URI로 신원이 정해지는 이 서비스의 client다. 그러나 Keycloak 내장 `account-console`, `security-admin-console`은 secret이 없는 공개 client이고 `/*` 리디렉트를 쓰므로(10.4.1) 신원을 보장할 수 없는데도 동의를 묻지 않는다. 두 client는 PKCE가 필수이고 익명 등록은 막혀 있다(10.4.7). Keycloak 기본을 고치지 않는다(판정 R22). 사용자 수용 2026-11-29(Q87, 7). |
| 10.7.2 | L2 | 동의 화면에 충분한 정보 | N/A | 해당 없음 | 해당 없음 | 동의 화면이 없다. |
| 10.7.3 | L2 | 사용자가 동의를 검토, 변경, 철회 | N/A | 해당 없음 | 해당 없음 | 동의를 받지 않는다. |

### V11 Cryptography

| ID | 레벨 | 요약 | 조사 분류 | 맡는 곳 | 상태 | 근거 |
|---|---|---|---|---|---|---|
| 11.1.1 | L2 | 암호 키 관리 정책과 수명 주기를 문서로 정의 | A5 | 앱 5단계 | 7단계 몫 | 넘김: 정책과 목록은 부록 G다. DB 비밀번호를 앱, Keycloak, PostgreSQL 셋이 함께 가져 '공유 비밀은 두 쪽까지'를 아직 지키지 못한다. 서비스마다 DB 계정을 나누는 것은 compose를 만드는 7단계이고, 교체 절차도 7단계 운영 문서다. (판정 R24) |
| 11.1.2 | L2 | 암호 자산 목록을 유지 | A5 | 앱 5단계 | 충족 | 이 문서 부록 G. |
| 11.2.1 | L2 | 검증된 암호 구현 사용 | A4 | 앱 4단계 | 충족 | Python `secrets`·`hashlib`·`hmac`, Authlib/joserfc, itsdangerous, Keycloak만 쓴다(`application/auth.py`, `interfaces/api/login.py`). 직접 구현한 암호가 없다. |
| 11.2.2 | L2 | 암호 방식을 바꿀 수 있는 설계(crypto agility) | A5 | 앱 5단계 | 예외 | 앱의 알고리즘(ID 토큰 RS256, 세션 해시 SHA-256)은 코드에 한 곳씩 있고 설정 값이 아니다. 바꾸려면 새 판을 배포한다. 비밀번호 해시와 realm 키는 Keycloak 설정으로, 비밀값은 설치 설정으로 바꾼다. 앱은 데이터를 암호화하지 않아 다시 암호화할 것이 없다. 사용자 수용 2026-11-29(Q87, 11). |
| 11.2.3 | L2 | 모든 암호 요소는 128비트 이상 보안 | B | Keycloak 설정 | 예외 | realm의 RSA 키(서명, 암호화)는 3072비트다(`deploy/test_keycloak_realm::test_realm_keys_are_rsa_3072_or_longer` (통합)). 그 밖은 HS512, AES, SHA-256, argon2id다(실측 K1, K2). 남은 하나: Keycloak이 만드는 TOTP 시드(HMAC 키)는 영숫자 20자(약 119비트)로 128비트에 모자란다. 길이를 정하는 realm 설정이 없다(판정 R22). 사용자 수용 2026-11-29(Q87, 9). |
| 11.3.1 | L1 | ECB 등 취약한 블록 모드, 패딩 금지 | A5 | Keycloak 설정 | 충족 | Keycloak이 암호화하는 것은 `KC_RESTART` 쿠키뿐이고 `dir`, `A256GCM`(인증된 암호화, ECB나 PKCS#1 v1.5 패딩 아님)이다. 토큰은 서명만 한다. realm의 암호화 키는 AES와 RSA-OAEP뿐이다(`deploy/test_keycloak_realm::test_keycloak_cookie_attributes`, `deploy/test_keycloak_realm::test_no_client_turns_on_token_encryption` (통합)). 앱은 데이터를 암호화하지 않는다. Keycloak은 client가 고르면 `RSA1_5`(약한 패딩)로도 그 client에게 보내는 것을 암호화할 수 있으나 어느 client도 암호화를 켜지 않았다. RS256의 서명 패딩은 이 항목(암호화)의 대상이 아니다. |
| 11.3.2 | L1 | AES-GCM 같은 승인된 암호와 모드만 | A5 | Keycloak 설정 | 충족 | 쓰는 암호와 모드는 AES-GCM(`KC_RESTART`)과 RSA-OAEP 키뿐이다(11.3.1과 같은 시험, 실측 K18). client별 토큰 암호화를 켜면 다시 판정한다. |
| 11.3.3 | L2 | 암호화 데이터는 변조 방지(인증된 암호화) | A5 | Keycloak 설정 | 충족 | 암호화한 값(`KC_RESTART`)은 AES-GCM의 인증 태그가 변조를 막는다(`deploy/test_keycloak_realm::test_keycloak_cookie_attributes` (통합)). 서명만 하는 쿠키와 토큰은 HS512, RS256이다. |
| 11.4.1 | L1 | 승인된 해시 함수만 | A4 | 앱 4단계 | 예외 | 세션 해시와 문진표 해시는 SHA-256(`adapters/questionnaire/test_loader::test_hash_is_sha256_of_the_three_files_in_name_order`). 로그인 중 쿠키의 서명은 itsdangerous 기본인 HMAC-SHA-1이고(Starlette `SessionMiddleware`에 바꾸는 인자가 없다), TOTP는 Keycloak 기본 `HmacSHA1`이다(`otpPolicyAlgorithm` 설정으로 바꿀 수 있으나 SHA-1만 지원하는 인증 앱이 있어 둔다). ASVS 부록 C는 HMAC-SHA-1을 legacy로 둔다. 그 쿠키는 10분짜리 표시만 담고 실제 상태는 서버에 있다(판정 R22). 사용자 수용 2026-11-29(Q87, 8). |
| 11.4.2 | L2 | 비밀번호는 승인된 KDF로 저장 | B | Keycloak 설정 | 충족 | argon2id, 메모리 7168 KiB, 반복 5, 병렬 1(실측 K1). |
| 11.4.3 | L2 | 서명, 무결성용 해시는 충돌 저항 256비트 이상 | A4 | 앱 4단계 | 충족 | SHA-256(`application/test_auth::test_session_id_stored_as_hash_only`, `adapters/questionnaire/test_loader::test_hash_is_sha256_of_the_three_files_in_name_order`). |
| 11.4.4 | L2 | 비밀번호에서 키를 유도 | N/A | 해당 없음 | 해당 없음 | 비밀번호에서 키를 만들지 않는다. |
| 11.5.1 | L2 | 추측 불가 값은 CSPRNG로 128비트 이상(UUID는 부적합) | A5 | 앱 5단계 | 예외 | 앱이 만드는 세션 ID, CSRF 토큰, 로그인 `nonce`는 256비트다(`interfaces/api/test_login_routes::test_login_nonce_has_256_bits_and_differs_each_time`). Authlib의 `state`와 `code_verifier`는 영숫자 30자, 48자(178비트 이상)다. 남은 하나: Keycloak의 TOTP 시드는 영숫자 20자(약 119비트)이고 바꾸는 설정이 없다(11.2.3, 판정 R22). 사용자 수용 2026-11-29(Q87, 9). |
| 11.6.1 | L2 | 키 생성, 서명에 승인된 알고리즘만 | B | Keycloak 설정 | 충족 | realm 키는 Keycloak이 만든 RSA 3072(RS256 서명, RSA-OAEP), HS512, AES다(`deploy/test_keycloak_realm::test_realm_keys_are_rsa_3072_or_longer` (통합), 실측 K2). 앱은 RS256만 받는다(`interfaces/api/test_login_routes::test_id_token_algorithm_is_restricted`). TLS는 12장. |

### V12 Secure Communication

| ID | 레벨 | 요약 | 조사 분류 | 맡는 곳 | 상태 | 근거 |
|---|---|---|---|---|---|---|
| 12.1.1 | L1 | TLS 1.2, 1.3만, 최신 선호 | C | 프록시·배포 | 7단계 몫 | 프록시 설정(TLS 1.2·1.3만. nginx는 `ssl_protocols`를 적는다). |
| 12.1.2 | L2 | 권장 암호 스위트만 | C | 프록시·배포 | 7단계 몫 | 프록시 설정(nginx는 `ssl_ciphers`를 적는다). |
| 12.1.3 | L2 | mTLS 클라이언트 인증서 신뢰 검증 | N/A | 해당 없음 | 해당 없음 | mTLS를 쓰지 않는다. |
| 12.2.1 | L1 | 외부 연결은 모두 TLS, 폴백 없음 | C | 프록시·배포 | 7단계 몫 | 프록시 443, 80은 리다이렉트만. |
| 12.2.2 | L1 | 외부 서비스는 공인 TLS 인증서 | C | 프록시·배포 | 7단계 몫 | 운영자 인증서는 공인 CA가 낸 것이어야 한다. |
| 12.3.1 | L2 | 앱의 모든 입출력 연결은 TLS(DB, 미들웨어 포함) | C | 프록시·배포 | 예외 | 같은 서버 안 연결(app↔PostgreSQL, Keycloak, vLLM)은 TLS 없이 둔다(요구사항 §10, Q23). 서버 밖 연결(가중치 내려받기)은 TLS다(7단계). |
| 12.3.2 | L2 | TLS 클라이언트는 서버 인증서를 검증 | A4 | 앱 4단계 | 충족 | TLS 확인을 끄는 설정(`verify=False`)이 `src/`에 없다(grep). httpx와 openai SDK의 기본값을 쓴다. |
| 12.3.3 | L2 | 내부 HTTP 서비스 사이도 TLS | C | 프록시·배포 | 예외 | Q23: 같은 서버 안 HTTP는 TLS 없음. 내부 네트워크 전용으로 두고 호스트 포트를 열지 않는다(7단계). |
| 12.3.4 | L2 | 내부 TLS는 신뢰된 인증서 | C | 해당 없음 | 해당 없음 | 내부 TLS를 쓰지 않는다(Q23). |

### V13 Configuration

| ID | 레벨 | 요약 | 조사 분류 | 맡는 곳 | 상태 | 근거 |
|---|---|---|---|---|---|---|
| 13.1.1 | L2 | 모든 통신 요구를 문서화(외부 서비스 포함) | A5 | 앱 5단계 | 충족 | 이 문서 부록 H. |
| 13.2.1 | L2 | 백엔드 구성요소 사이 통신은 인증(서비스 계정, 단기 토큰, 인증서). 불변 비밀번호 금지 | C | 프록시·배포 | 예외 | Q23(설계 §15.12): PostgreSQL은 비밀번호, vLLM은 인증 없음(`api_key="EMPTY"`), Keycloak은 client secret. 모두 같은 서버 안이다. 원문은 바뀌지 않는 비밀번호와 API 키도 막으므로 PostgreSQL 비밀번호와 Keycloak client secret도 이 예외에 든다. 사용자 수용 2026-11-29(Q87, 12). 7단계는 vLLM 포트를 내부망에만 두고 `--api-key`를 더한다(고정 키라 충족이 되지는 않는다). |
| 13.2.2 | L2 | 백엔드 통신 계정은 최소 권한 | C | 프록시·배포 | 7단계 몫 | Keycloak 권한은 최소(`deploy/test_keycloak_realm::test_tokens_carry_backend_audience`: backend는 역할을 주지 못한다). `manage-clients`의 폭은 ADR 0010에 있고, 그 폭은 사용자 수용 2026-11-29(Q87, 17)다. 비밀값 관리는 7단계다. DB 계정 분리는 7단계. |
| 13.2.3 | L2 | 서비스 인증에 기본 자격 증명 금지 | C | 프록시·배포 | 7단계 몫 | 앱은 빈 비밀값을 거절한다(`interfaces/test_settings::test_empty_secret_is_invalid`, `interfaces/test_settings::test_keycloak_and_session_values_are_required`). compose에 기본 비밀번호를 두지 않는 것은 7단계(판정 R7). |
| 13.2.4 | L2 | 통신 허용 외부 자원 목록 | C | 프록시·배포 | 7단계 몫 | 컨테이너 네트워크의 바깥 연결 허용 목록. |
| 13.2.5 | L2 | 서버가 요청을 보낼 수 있는 곳의 허용 목록 | C | 프록시·배포 | 7단계 몫 | 13.2.4와 같다. |
| 13.3.1 | L2 | 비밀 관리 솔루션 사용 | C | 프록시·배포 | 예외 | 키 보관소 대신 설치 설정 파일을 쓴다(Q59, 설계 §15.12). 비밀값은 저장소에 없고 앱에서 `SecretStr`다(`interfaces/test_settings::test_settings_secrets_stay_hidden`). 파일 권한, compose secrets, `database_url`의 `SecretStr`는 7단계. |
| 13.3.2 | L2 | 비밀 접근은 최소 권한 | C | 프록시·배포 | 7단계 몫 | 서비스마다 필요한 비밀만 준다. |
| 13.4.1 | L1 | .git 등 버전 관리 메타데이터 없음 | C | 프록시·배포 | 7단계 몫 | 이미지에 `.git`을 넣지 않는다. |
| 13.4.2 | L2 | 운영에서 디버그 모드 끔 | C | 프록시·배포 | 7단계 몫 | uvicorn reload 금지, Keycloak은 `start`(start-dev 아님). |
| 13.4.3 | L2 | 디렉터리 목록 노출 금지 | C | 프록시·배포 | 7단계 몫 | 프록시의 디렉터리 목록을 켜지 않는다. |
| 13.4.4 | L2 | HTTP TRACE 미지원 | C | 프록시·배포 | 7단계 몫 | 프록시에서 TRACE를 막는다. |
| 13.4.5 | L2 | 문서와 모니터링 엔드포인트는 의도하지 않으면 노출 금지 | A5 | 앱 7단계 | 7단계 몫 | 넘김: `/docs`, `/redoc`, `/openapi.json`은 기본으로 꺼져 있다(`interfaces/api/test_auth_dependencies::test_docs_hidden_by_default`). `/readyz`는 구성 요소 상태를 담아 프록시가 밖에서 막아야 한다. |

### V14 Data Protection

| ID | 레벨 | 요약 | 조사 분류 | 맡는 곳 | 상태 | 근거 |
|---|---|---|---|---|---|---|
| 14.1.1 | L2 | 민감 데이터를 식별하고 보호 수준으로 분류 | A5 | 앱 5단계 | 충족 | 이 문서 부록 I(접속 IP 주소 포함). |
| 14.1.2 | L2 | 보호 수준별 요구사항(암호화, 보존, 로깅, 접근)을 문서로 정의 | A5 | 앱 5단계 | 충족 | 이 문서 부록 I. |
| 14.2.1 | L1 | 민감 정보를 URL, 쿼리에 넣지 않음 | A4 | 앱 4단계 | 충족 | 환자 말과 비밀값은 본문과 머리글로만 받는다. URL에는 문진 ID(비밀 아님, 주인 확인), 키 client ID, 일회용 OIDC `code`·`state`만 있다(`interfaces/api/`의 경로). |
| 14.2.2 | L2 | 로드 밸런서, 캐시에 민감 데이터가 남지 않음 | C | 프록시·배포 | 7단계 몫 | 프록시에 응답 캐시를 두지 않는다. 앱 안 캐시는 backend 토큰(수명까지)과 로그인 상태(10분)뿐이다. |
| 14.2.3 | L2 | 민감 데이터를 신뢰 안 되는 당사자에게 보내지 않음 | A6 | 앱 6단계 | 충족 | 트래커, 분석 도구, 외부 CDN, 외부 폰트가 없다. CSP `default-src 'self'`, `connect-src 'self'`가 다른 곳으로의 요청을 막고, 실제 화면에서 거절된 것이 없다(`browser/test_web_flow::test_a_patients_whole_visit` (통합)). `Referrer-Policy: no-referrer`(3.4.5). |
| 14.2.4 | L2 | 민감 데이터 통제(보존, 로깅, 접근)를 문서대로 구현 | A4 | 앱 4단계 | 7단계 몫 | 넘김: 앱의 통제는 있다(`application/test_model_errors::test_purge_removes_only_older_than_retention`, `application/test_auth::test_purge_sessions`, `support/uow_contract::test_contract_delete_cascades`, `interfaces/test_logging::test_log_line_is_json_with_allowed_fields_only`). 부록 I가 7단계로 둔 것(바깥 TLS, Keycloak 이벤트의 보존 기한, 백업의 접근 통제)이 아직 없다. (판정 R24) |
| 14.3.1 | L1 | 로그아웃 뒤 클라이언트의 인증 데이터 삭제 | A6 | 앱 6단계 | 충족 | 화면이 로그인의 끝을 알게 되면 화면 전체를 지운다. (1) 로그아웃: 누르는 즉시 지우고 서버에 묻는다. 성공하면 응답의 `Clear-Site-Data: "cache", "storage"`(`interfaces/api/test_login_routes::test_logout_clears_site_data_only_with_the_cookie`) 뒤 `window.location.replace('/')`로 문서를 새로 연다. (2) 서버에 닿지 않거나 실패하거나 10초 안에 답이 없는 로그아웃: 지운 채로 서버 로그아웃을 확인하지 못했다고 알리며 다시 시도하게 한다(web `pages/Shell.test.tsx`, `auth.test.tsx`). (3) 시간 한도(30분 비활동, 12시간): `/account/session`이 서버 설정의 한도를 주고, 화면의 타이머가 서버에 닿은 마지막 요청부터 세어 지운다. 서버에 묻지 않는다. 30초를 넘겨 기다리지 않고 시계를 다시 읽으며, 탭이 다시 보이거나 창이 포커스를 받을 때도 확인한다(web `sessionEnd.test.tsx`, `browser/test_web_flow::test_an_idle_screen_clears_itself_without_asking_the_server` (통합)). (4) 거절된 요청: 401은 만료 화면, 403 not-approved는 승인 안내, 403 csrf(새 로그인이 이 화면의 로그인을 대신함)는 새로고침 안내로 바꾼다(web `api/client.test.ts`, `sessionEnd.test.tsx`, `pages/SessionPage.test.tsx`). 404(삭제된 문진)는 그 문진의 대화와 문진표를 지운다. (5) 다른 탭: `BroadcastChannel`로 알려 함께 지운다(web `sessionEnd.test.tsx`, `browser/test_web_flow::test_a_patients_whole_visit` (통합)). 발급한 키의 비밀값은 `pagehide`에서도 지운다(web `pages/KeysPage.test.tsx`). 이 "뒤로" 대비는 만들어 낸 `pagehide` 사건으로만 시험했고, 브라우저가 페이지를 실제로 되살리는 경우는 시험하지 못했다(시험 브라우저는 페이지를 보관하지 않는다). **한계(즉시 지우지 않는 경우):** 서버 쪽에서 끝난 로그인(계정 비활성화, Keycloak 세션 종료)과 쓰는 중의 승인 회수는 화면의 다음 요청에서야 안다. 그때까지는 화면에 남고, 길어도 (3)의 한도에서 지워진다. 같은 브라우저에서 새로 로그인하면, 새 화면이 로그인을 읽을 때 `login` 메시지로 알려 다른 로그인의 오래된 탭이 대신된 화면으로 바뀐다(web `sessionEnd.test.tsx`, `browser/test_web_flow::test_a_newer_login_clears_the_older_tab` (통합)). 아직 읽는 중인 오래된 탭, 그리고 새 탭의 세션 읽기가 실패한 경우(인증 서비스 불가)에도 `login` 메시지가 가지 않으므로 지워지지 않는다. 메시지를 받지 못하는 탭(BroadcastChannel이 없거나 다른 저장소 분할)은 다음 변경 요청(POST, DELETE)이나 「계속 이용」에서야 알고, 그 전의 읽기 요청은 새 로그인의 쿠키로 성공한다. 흐르는 턴은 30분 비활동 한도를 붙잡는다: 멈춘 스트림이면 12시간 한도까지 남을 수 있다(12시간 한도는 붙잡지 못한다). 컴퓨터가 잠든 뒤에는 깨어나서 길게는 30초 뒤에 지워진다. |
| 14.3.2 | L2 | 민감 데이터는 Cache-Control: no-store | A5 | 앱 5단계 | 충족 | `interfaces/api/test_auth_dependencies::test_no_store_on_authenticated_responses`, `interfaces/api/test_request_id_on_500::test_unhandled_500_has_request_id`. |
| 14.3.3 | L2 | 브라우저 저장소에 세션 토큰 외 민감 데이터 금지 | A6 | 앱 6단계 | 충족 | 화면은 대화, 문진표, 비밀값을 메모리에만 둔다. `localStorage`, `sessionStorage`, IndexedDB, 스크립트가 읽는 쿠키가 앱 화면마다 비어 있다(`browser/test_web_flow::test_a_patients_whole_visit` (통합); web `pages/KeysPage.test.tsx` "does not store the secret in the browser"). 세션 쿠키는 `HttpOnly`다. |

### V15 Secure Coding and Architecture

| ID | 레벨 | 요약 | 조사 분류 | 맡는 곳 | 상태 | 근거 |
|---|---|---|---|---|---|---|
| 15.1.1 | L1 | 취약한 구성요소의 위험 기반 수정 기한을 문서로 정의 | A7 | 앱 7단계 | 7단계 몫 | 취약 구성 요소의 수정 기한 표를 운영 문서에 둔다. |
| 15.1.2 | L2 | SBOM 등 타사 라이브러리 목록 유지 | A7 | 앱 7단계 | 7단계 몫 | `uv.lock`과 컨테이너 이미지에서 SBOM을 만든다. |
| 15.1.3 | L2 | 시간, 자원을 많이 쓰는 기능을 문서화하고 방어 방법 적기 | A5 | 앱 5단계 | 충족 | 이 문서 부록 J. |
| 15.2.1 | L1 | 수정 기한을 넘긴 구성요소 없음 | A7 | 앱 7단계 | 7단계 몫 | 배포 전에 의존성 취약점 점검을 돌린다. |
| 15.2.2 | L2 | 시간, 자원을 많이 쓰는 기능의 가용성 방어 | A4 | 앱 4단계 | 7단계 몫 | 넘김: 부록 J의 앱 방어는 있다(`application/test_turns::test_waiting_event_when_slot_busy`, `application/test_turns::test_no_first_token_in_budget_is_uncounted_no_response`, `adapters/llm/test_timed_counselor::test_timeout_after_first_token`, `interfaces/api/test_rate_limit::test_turn_limit_rejects_before_lock`). 요청 본문 크기 제한은 7단계 프록시다. |
| 15.2.3 | L2 | 운영에는 필요한 기능만 둠(테스트 코드, 개발 기능 금지) | A5 | 앱 7단계 | 7단계 몫 | 넘김: API 문서는 꺼져 있다(`interfaces/api/test_auth_dependencies::test_docs_hidden_by_default`). 이미지에서 시험 코드와 개발 의존성을 빼는 것은 7단계. |
| 15.3.1 | L1 | 데이터 객체에서 필요한 필드만 반환 | A4 | 앱 4단계 | 충족 | 응답 모델(`application/sessions.py`, `api_keys.py`): `application/test_api_keys::test_issue_returns_secret_once_and_lists_without_it`, `interfaces/api/test_sessions_api::test_questionnaire_page_has_items_and_no_reply`. |
| 15.3.2 | L2 | 외부 URL 호출은 리디렉션을 따르지 않음 | A5 | 앱 5단계 | 충족 | 앱이 만드는 vLLM client 둘은 리디렉트를 따르지 않는다(`interfaces/api/test_create_app::test_vllm_clients_follow_no_redirect`). Keycloak 호출(`adapters/keycloak/provider.py`), readiness, Authlib은 httpx이고 기본값이 리디렉트를 따르지 않는다. |
| 15.3.3 | L2 | 대량 할당 방어(허용 필드만) | A4 | 앱 4단계 | 충족 | 요청 모델은 받는 칸만 선언한다(`TurnRequest.utterance`, `NewApiKey.label`). 그 밖의 칸은 버려지고, 서비스에는 이름 붙은 인자만 넘긴다(`interfaces/api/turns.py`, `account.py`). |
| 15.3.4 | L2 | 프록시가 원래 IP를 신뢰 가능한 필드로 전달, 로깅과 속도 제한에 사용 | C | 프록시·배포 | 7단계 몫 | 앱은 준비됨(`interfaces/test_serve::test_serve_passes_proxy_settings`). 프록시의 `X-Forwarded-For`와 `OPENIT_FORWARDED_ALLOW_IPS`는 7단계. |
| 15.3.5 | L2 | 변수 형식과 엄격한 비교 | A4 | 앱 4단계 | 충족 | mypy strict(`pyproject.toml`의 `[tool.mypy] strict = true`)와 Pydantic 타입. |
| 15.3.6 | L2 | JS 프로토타입 오염 방지 | A6 | 앱 6단계 | 충족 | 서버나 사용자에게서 온 이름으로 객체의 속성을 쓰거나 깊이 병합하는 코드가 없다(grep). 문항·칸 ID를 열쇠로 쓰는 곳은 `Map`과 `Set`이다(`web/src/questionnaire/layout.ts`, web `questionnaire/layout.test.ts`). |
| 15.3.7 | L2 | HTTP 매개변수 오염 방어 | A4 | 앱 4단계 | 충족 | 매개변수마다 출처(경로, 쿼리, 머리글, 본문)를 하나로 선언한다. CSRF는 머리글이 있으면 머리글만 본다(`interfaces/api/test_auth_dependencies::test_cookie_post_needs_csrf_bearer_does_not`, `interfaces/api/test_auth_dependencies::test_csrf_token_from_reads_header_or_form_field`). |

### V16 Security Logging and Error Handling

| ID | 레벨 | 요약 | 조사 분류 | 맡는 곳 | 상태 | 근거 |
|---|---|---|---|---|---|---|
| 16.1.1 | L2 | 계층별 로깅 목록(무엇, 형식, 저장 위치, 접근 통제, 보존) | A5 | 앱 5단계 | 7단계 몫 | 넘김: 앱과 Keycloak의 목록은 부록 K에 있다. 프록시, PostgreSQL, vLLM의 층과 로그 보존·접근 통제는 compose를 만드는 7단계에서 채운다. |
| 16.2.1 | L2 | 로그 항목에 시각, 위치, 주체, 내용 | A4 | 앱 4단계 | 예외 | 앱 로그에는 '누가'가 없다(요구사항 §9, 설계 §15.11). 시각, 요청 ID, 사건, 오류 종류는 있다(`interfaces/test_logging::test_log_line_is_json_with_allowed_fields_only`, `interfaces/test_logging::test_contextvars_request_id_is_logged`). 사람은 Keycloak 이벤트와 시각으로 맞추고, 문진은 `session_id`로 DB에서 찾는다. 앱이 스스로 거절한 요청(승인 안 됨, CSRF, 속도 제한)은 누구인지 되찾지 못한다. |
| 16.2.2 | L2 | 시계 동기와 UTC | A4 | 앱 4단계 | 7단계 몫 | 넘김: 로그 시각은 UTC다(`interfaces/test_logging::test_log_line_is_json_with_allowed_fields_only`). 호스트 시계 동기(NTP)는 7단계 운영. |
| 16.2.3 | L2 | 로그는 목록에 문서된 곳에만 저장, 전송 | A5 | 앱 5단계 | 7단계 몫 | 넘김: 앱은 stderr에만 쓰고(`interfaces/logging.py`의 `configure_logging`), Keycloak은 콘솔과 DB 이벤트에 쓴다(부록 K). 프록시, PostgreSQL, vLLM의 로그는 아직 목록에 없다(16.1.1). compose를 만드는 7단계가 채운다. (판정 R24) |
| 16.2.4 | L2 | 로그 처리기가 읽고 연결할 수 있는 공통 형식 | A4 | 앱 4단계 | 7단계 몫 | 넘김: 앱 로그는 JSON이다(`interfaces/test_logging::test_log_line_is_json_with_allowed_fields_only`, `interfaces/test_uvicorn_logging::test_real_uvicorn_logs_are_json_without_tracebacks`). Keycloak 서버 로그는 텍스트이고 쓸 로그 처리기를 정하지 않았다. 7단계. (판정 R24) |
| 16.2.5 | L2 | 민감 데이터는 보호 수준에 따라 로깅 | A4 | 앱 4단계 | 충족 | 앱: `interfaces/api/test_auth_dependencies::test_auth_failures_log_error_kind_only`, `interfaces/api/test_refusal_logs::test_refused_requests_log_their_kind_only`, `interfaces/test_logging::test_third_party_record_keeps_no_text`, `interfaces/api/test_create_app::test_other_startup_failure_logs_its_class_only`. Keycloak: 관리 이벤트의 표현에서 client secret은 가려지고 비밀번호와 OTP 시드는 남지 않는다(`deploy/test_keycloak_realm::test_admin_events_hold_no_credentials` (통합)). |
| 16.3.1 | L2 | 모든 인증 작업을 로그(성공과 실패) | B | Keycloak 설정 | 충족 | 로그인과 키 인증의 성공·실패는 Keycloak 이벤트(`deploy/keycloak/openit-realm.json`의 `eventsEnabled`; `LOGIN`, `LOGIN_ERROR`, `CLIENT_LOGIN`, `CLIENT_LOGIN_ERROR`와 인증 방식, 실측 K13). 앱의 인증 거절은 `auth:*`(`interfaces/api/test_auth_dependencies::test_auth_failures_log_error_kind_only`). |
| 16.3.2 | L2 | 인가 실패 로그 | A5 | 앱 5단계 | 충족 | 승인 안 됨과 CSRF 거절은 `auth:*`(`interfaces/api/test_auth_dependencies::test_auth_failures_log_error_kind_only`), 남의 것이거나 없는 문진·API 키의 404는 `refused:not_found`로 남긴다(`interfaces/api/test_refusal_logs::test_refused_requests_log_their_kind_only`). |
| 16.3.3 | L2 | 문서에 정의한 보안 이벤트와 통제 우회 시도 로그 | A5 | 앱 5단계 | 충족 | 부록 K에 정한 사건을 남긴다: 인증·CSRF·속도 제한 거절(`interfaces/api/test_auth_dependencies::test_auth_failures_log_error_kind_only`), 로그인 콜백 거절(`interfaces/api/test_login_routes::test_callback_state_mismatch_or_replay_is_400`), 입력 검증 실패 `refused:invalid_input`, API 키 한도 `refused:key_limit`(`interfaces/api/test_refusal_logs::test_refused_requests_log_their_kind_only`). 문진 상태 때문에 거절한 409(처리 중, 이미 끝남)는 보안 사건으로 정하지 않았다(부록 K). |
| 16.3.4 | L2 | 예상 못한 오류와 보안 통제 실패 로그 | A4 | 앱 4단계 | 충족 | `internal:<클래스>`, `startup:<클래스>`, `auth:idp_unavailable`: `application/test_turns::test_internal_error_is_uncounted_and_logs_class_only`, `interfaces/api/test_request_id_on_500::test_unhandled_500_has_request_id`, `interfaces/api/test_create_app::test_daily_maintenance_runs_every_job_though_one_fails`, `interfaces/api/test_auth_dependencies::test_auth_failures_log_error_kind_only`. |
| 16.4.1 | L2 | 로그 주입 방지(인코딩) | A4 | 앱 4단계 | 충족 | JSON 인코딩, `X-Request-ID`는 패턴 검사(`interfaces/api/test_base::test_request_id_kept_or_replaced`, `interfaces/test_logging::test_log_line_is_json_with_allowed_fields_only`). |
| 16.4.2 | L2 | 로그를 무단 접근과 변경에서 보호 | C | 프록시·배포 | 7단계 몫 | 컨테이너 로그는 운영자만 읽는다. |
| 16.4.3 | L2 | 로그를 논리적으로 분리된 시스템으로 안전하게 전송 | C | 프록시·배포 | 예외 | 서버 한 대, 외부 SaaS 금지(요구사항 §9). 서버 밖 사본은 운영자 몫으로 문서화한다(설계 §15.12). 사용자 수용 2026-11-29(Q87, 13). 7단계 설치 설정에 로그 드라이버와 받을 주소를 바꿀 자리를 둔다. |
| 16.5.1 | L2 | 예상 못한 오류에는 일반 메시지(스택, 쿼리, 비밀 비노출) | A4 | 앱 4단계 | 충족 | 고정 문구의 문제 상세: `interfaces/api/test_request_id_on_500::test_unhandled_500_has_request_id`, `interfaces/test_uvicorn_logging::test_real_uvicorn_logs_are_json_without_tracebacks`, `interfaces/api/test_auth_dependencies::test_auth_failures_log_error_kind_only`. |
| 16.5.2 | L2 | 외부 자원 실패 시 안전하게 동작 | A4 | 앱 4단계 | 충족 | `interfaces/api/test_auth_dependencies::test_idp_down_is_503_fail_closed`, `interfaces/api/test_auth_dependencies::test_readyz_keycloak_check_that_hangs_counts_as_down`, `adapters/keycloak/test_provider::test_unreachable_is_identity_provider_error`, `application/test_api_keys::test_cleanup_does_nothing_when_the_provider_is_unreachable`, `application/test_turns::test_no_first_token_in_budget_is_uncounted_no_response`. |
| 16.5.3 | L2 | 오류 시 안전하게 실패(fail-closed) | A4 | 앱 4단계 | 충족 | fail closed: `interfaces/api/test_auth_dependencies::test_idp_down_is_503_fail_closed`, `interfaces/api/test_base::test_default_patient_dependency_is_401_problem`, `application/test_turns::test_save_failure_unlocks_and_yields_internal`. |

### V17 WebRTC

| ID | 레벨 | 요약 | 조사 분류 | 맡는 곳 | 상태 | 근거 |
|---|---|---|---|---|---|---|
| 17.1.1 | L2 | TURN 서버 접근 제한 | N/A | 해당 없음 | 해당 없음 | WebRTC를 쓰지 않는다. |
| 17.2.1 | L2 | DTLS 인증서 키 관리 | N/A | 해당 없음 | 해당 없음 | WebRTC를 쓰지 않는다. |
| 17.2.2 | L2 | 미디어 서버 DTLS 암호 스위트 | N/A | 해당 없음 | 해당 없음 | WebRTC를 쓰지 않는다. |
| 17.2.3 | L2 | SRTP 인증 검사 | N/A | 해당 없음 | 해당 없음 | WebRTC를 쓰지 않는다. |
| 17.2.4 | L2 | 잘못된 SRTP 패킷 처리 | N/A | 해당 없음 | 해당 없음 | WebRTC를 쓰지 않는다. |
| 17.3.1 | L2 | 시그널링 서버 홍수 대응 | N/A | 해당 없음 | 해당 없음 | WebRTC를 쓰지 않는다. |
| 17.3.2 | L2 | 잘못된 시그널링 메시지 처리 | N/A | 해당 없음 | 해당 없음 | WebRTC를 쓰지 않는다. |

## 부록 A. 입력 검증 규칙과 업무 한도 (2.1.1~2.1.3)

| 입력 | 규칙 | 강제하는 곳 |
|---|---|---|
| 환자 말 | 첫 턴은 없어야 하고, 그 뒤로는 있어야 한다. 1~1,000자, 공백만은 안 됨(Q26) | `application/turns.py` |
| 문진 ID | UUID | FastAPI 경로 타입 |
| API 키 이름 | 앞뒤 공백을 뺀 1~64자, 제어 문자 없음 | `interfaces/api/account.py` |
| API 키 client ID | `[A-Za-z0-9-]{1,64}` | `account.py` |
| 로그인 뒤 `next` | `/`로 시작하는 앱 안 경로, `//`·역슬래시·제어 문자 없음, 2,048자 이하 | `interfaces/api/login.py` |
| CSRF 폼 | 파일 없음, 칸 20개, 칸 하나 4,096바이트 이하 | `interfaces/api/auth.py` |
| `X-Request-ID` | `[A-Za-z0-9._-]{1,64}`, 아니면 새로 만든다 | `interfaces/api/request_id.py` |
| A 출력 | 구조화 출력 스키마(문진표의 허용 목록)와 Pydantic 읽기. 논리는 검사하지 않는다(Q19, Q24) | `adapters/llm/` |

**결합 데이터의 일관성:** 문진의 문항 순서와 적용 조건은 문진표 데이터가 정하고 엔진이 그 규칙만 적용한다(`domain/enablement.py`, 전체 설계와 2단계 설계). 프레임워크는 모델 값의 논리를 검사하지 않는다(요구사항 §0.2).

**업무 한도:**

| 대상 | 한도 |
|---|---|
| 환자당 API 키 | 5개(동시 발급에도 DB 잠금으로 지킨다) |
| 환자당 문진 수 | 제한 없음(§4 "여러 번, 동시에도"). 시작 속도만 10회/시 |
| 문진 하나의 동시 턴 | 1(나머지는 409) |
| 서버 전체의 동시 턴 | 설정 `turn_concurrency`(기본 1), 나머지는 대기 |
| 턴 시간 | 첫 글자 20초, 첫 글자 뒤 30초(설정) |
| 되묻기, 연속 실패 | 문항당 되묻기 2번, 연속 실패 3번에 중단(§4) |
| 진행 중 로그인 | 10,000건, 10분 |

## 부록 B. 무차별 대입과 자동화 방지 (6.1.1, 2.4.1, 6.3.1)

**Keycloak(비밀번호, OTP).** `bruteForceProtected`, 전략 `MULTIPLE`, 실패 5회마다 대기가 60초씩 늘어 최대 900초, 1초 안의 연속 실패는 최소 60초 대기, 실패 기록은 12시간 뒤 지운다. `permanentLockout`은 끈다.
- 악의적 계정 잠금: 잠금은 시간이 지나면 풀리고 영구 잠금이 없다. 관리자는 Keycloak 관리 화면에서 바로 푼다(§2, `deploy/test_keycloak_realm::test_admin_can_grant_revoke_unlock_and_set_temporary_password`).
- 적응형 대응은 Keycloak의 늘어나는 대기뿐이다.
- 이 잠금은 계정 하나에 대한 반복만 막는다.

**아직 없는 것(7단계).** 로그인 비밀번호와 OTP는 `auth.<도메인>`의 Keycloak 화면으로 바로 간다. 앱의 한도는 여기에 닿지 않는다.
- 크리덴셜 스터핑(많은 계정에 한 번씩)을 막는 통제가 없다.
- 가입 자동화를 막는 통제가 없다. 가입은 열려 있고(§3) 승인 전에는 문진하지 못하지만, 계정은 쌓인다.
- Keycloak 토큰 주소의 client 인증(API 키 secret) 시도에도 한도가 없다.
- 계획(판정 R22, Q87 18): 프록시에서 주소별 속도 제한을 건다. 표준 Caddy 빌드에는 속도 제한 모듈이 없으므로([조사 표](../research/asvs-5-l2-checklist.md)) nginx로 바꿔 `limit_req`를 로그인·OTP 전송(`/realms/openit/login-actions/*`), 가입, 토큰 주소에 건다. 프록시 비교 결과는 `../research/reverse-proxy-choice.md`이고, 설정 값은 7단계가 여기에 적는다.

**앱(`limits`, 이동 창, 프로세스 메모리).** 앱 경로에만 걸린다. 넘으면 429와 `Retry-After`, 로그 `auth:rate_limited`. 거절한 요청은 세지 않는다.

| 이름 | 한도 | 기준 | 거는 곳 |
|---|---|---|---|
| `turn` | 30/분 | 환자 | 턴 의존성의 첫 줄(잠금보다 먼저) |
| `session_start` | 10/시 | 환자 | `POST /api/v1/sessions` |
| `api_key_issue` | 10/시 | 환자 | `POST /account/api-keys` |
| `auth` | 30/분 | 주소 | 앱의 `/auth/login`, `/auth/callback`(로그인 시작과 콜백뿐, 비밀번호 입력은 아니다) |
| `bearer` | 60/분 | 주소 | `/api/v1`의 Bearer 확인(introspection 전) |

알아 둘 것:
- IPv6 주소는 /64 하나로 센다(판정 R15).
- `/auth/logout`과 `/auth/session`에는 한도가 없다(판정 R17, R26). 로그인 시도로 찬 공용 통 때문에 로그아웃이 막히면 안 된다. 세션이 없으면 로그아웃은 204, `/auth/session`은 401뿐이다.
- `bearer`는 성공한 요청도 센다. NAT 뒤의 여러 환자나 통합 서버 하나는 60/분을 나눠 쓴다. 턴을 보내고 문진표를 읽는 client는 턴마다 2를 쓴다. 동시 한 명 기준에서 받아들인 한계다.
- 키 수는 주소의 수로만 묶인다. 하루 한 번 창이 빈 키를 지우고(`RateLimits.purge`, `limits`의 내부 `MemoryStorage.locks`를 쓰므로 판을 올릴 때 확인), 재시작하면 모두 사라진다.
- `/account`의 GET·DELETE와 `/api/v1`의 읽기는 따로 한도를 두지 않는다(`/api/v1`은 `bearer`가 덮는다).
- 프록시 뒤에서는 `OPENIT_FORWARDED_ALLOW_IPS`가 프록시 주소여야 한다. 아니면 모두가 한 통을 쓴다(7단계).

## 부록 C. 비밀번호에 쓰지 못할 맥락 낱말 (6.1.2, 6.2.11)

`openit`, `문진`, `문진표`, `건강검진`, `국가건강검진`, `screening`, `healthcheck`, `patient`, `환자`, `admin`, `관리자`, `keycloak`, 그리고 설치처의 기관 이름과 도메인. 최소 길이가 15자이므로 운영 차단 목록에는 이 낱말의 반복, 숫자 덧붙임 같은 15자 이상 변형을 넣는다. 아이디와 같은 비밀번호는 `notUsername`이 막는다. 목록 파일 반영은 7단계다.

## 부록 D. 인증 경로 (6.1.3, 6.3.4)

| 경로 | 인증 수단 | 통제 |
|---|---|---|
| 웹 로그인(`openit-web`, 코드 + PKCE, `prompt=login`, `auth_time` 확인) | 비밀번호, OTP를 설정했으면 OTP | 비밀번호 정책, 계정 잠금. 속도 제한은 없다(부록 B) |
| Keycloak 계정 화면(`account-console`) | 흐름 `openit browser`. SSO 세션이 있으면 다시 묻지 않는다 | 비밀번호·OTP 변경과 삭제는 다시 인증(`max_auth_age=0`). 내장 `account` client는 로그인을 받지 않는다 |
| Keycloak 계정 REST API(계정 화면의 토큰) | 위 토큰 | 비밀번호는 바꾸지 못한다. OTP 삭제는 재인증 없이 된다(7.5.1, 7단계에서 프록시가 막음) |
| Keycloak 관리 화면(`security-admin-console`) | 비밀번호 + OTP 필수(Q83) | 전용 흐름 `openit admin console`: 쿠키 단계가 없어 SSO 세션이 있어도 열거나 새로고칠 때마다 다시 묻는다(Q87 16). OTP가 없으면 로그인 중에 설정(`deploy/test_keycloak_realm::test_admin_granted_during_a_session_logs_in_again_and_sets_up_otp`). 남은 틈은 ADR 0010 |
| API 키(키마다 client, client credentials) | Keycloak이 만든 client secret(실측 86자) | 발급·폐기는 웹 세션만. 토큰 5분, 범위는 audience 하나, 요청마다 주인의 승인 확인. 환자의 OTP는 적용되지 않는다(기계 자격 증명). 비밀번호를 바꿔도 남고, 역할 회수와 비활성화는 잠시 막을 뿐이다(ADR 0010) |
| 앱 backend(`openit-backend`, client credentials) | client secret | 서비스 계정 권한만(introspection, Admin REST) |
| master realm 관리자(bootstrap) | Keycloak 기본 | Q83 밖이다. 7단계에서 첫 관리자를 만든 뒤 지운다 |
| 운영자 CLI(`openit-admin`) | 서버 접근 권한(ADR 0006) | 네트워크로 열지 않는다 |

password grant(`directAccessGrantsEnabled`)는 realm 파일의 어느 client에도 없다. 앱에는 자체 로그인이 없다. 복구 코드는 껐다. 계정 화면에서 보안 키를 등록할 수는 있으나 어느 로그인 흐름도 보안 키를 쓰지 않는다.

## 부록 E. 세션 (7.1.1~7.1.3, 7.6.1)

| 세션 | 비활동 | 최대 |
|---|---|---|
| 앱 웹 세션(`web_sessions`) | 30분 | 12시간 |
| Keycloak SSO 세션 | 30분 | 12시간 |
| 접근 토큰 | 해당 없음 | 5분 |

- **값의 근거:** NIST SP 800-63B-4의 AAL2 권고(비활동 1시간 이하, 전체 24시간 이하)보다 짧다. 벗어난 것이 없다. 건강 정보를 다루므로 비활동은 30분으로 둔다.
- 앱의 비활동 시계는 승인까지 통과한 요청만 늦춘다(CSRF 실패, 승인 안 됨, 토큰 갱신은 늦추지 않는다).
- **새 로그인:** `/auth/login`은 `prompt=login`을 보내고, 콜백은 `auth_time`이 로그인 시작(시계 오차 5초) 뒤인지 확인한다. SSO 세션이 살아 있어도 다시 인증해야 앱 세션이 생긴다(7.6.2).
- **동시 로그인:** 계정당 웹 세션 수를 제한하지 않는다. 그래서 한도에 닿는 동작도 없다. 환자는 계정 화면에서 SSO 세션을 보고 끝낸다.
- **연합(앱 ↔ Keycloak):**
  - 앱 세션은 요청마다 introspection한다. 관리자·환자가 Keycloak에서 세션을 끝내거나 계정을 끄면 다음 요청이 401이다.
  - 접근 토큰이 끝나면(5분) refresh한다. 그래서 활동 중에는 SSO 비활동 시계가 같이 늦춰지고, 두 시계는 최대 5분 어긋난다. refresh 토큰은 회전하고(재사용 0) 쓴 것을 다시 쓰면 그 로그인이 폐기된다. 그래서 앱은 세션마다 잠금을 걸어 한 번만 갱신한다(10.4.5). refresh가 거절되면 앱 세션을 지운다.
  - 앱 로그아웃은 서버 간 호출로 Keycloak SSO 세션까지 끝낸 뒤 앱 행과 쿠키를 지운다. Keycloak 호출이 실패하면 `auth:idp_unavailable`을 남기며, SSO 세션은 비활동 30분까지 남을 수 있다.
  - 새 로그인은 브라우저가 가진 앱 세션을 먼저 지운다.
  - API 키 토큰은 SSO 세션과 무관하다. 5분 뒤 끝나고, 요청마다 주인을 확인한다.

## 부록 F. 접근 규칙 (8.1.1, 8.1.2)

| 기능 | 누가 | 데이터 범위 |
|---|---|---|
| `/api/v1/*` | 승인된(`patient` 역할) 환자의 API 키. 승인된 적 없는 사용자는 키를 만들 수 없어 401 | 주인의 문진만. 남의 것은 404 |
| `/account/*` | 승인된 환자의 웹 세션. 상태 변경은 CSRF 토큰 | 자기 API 키만. 남의 것은 404 |
| `/auth/session` | 저장된 웹 세션(승인·수명 무관) | 그 세션의 CSRF 토큰 |
| `/auth/logout` | 저장된 웹 세션(승인 여부 무관) + CSRF | 그 세션 |
| `/auth/login`, `/auth/callback` | 누구나 | 없음 |
| `/healthz`, `/readyz` | 누구나. `/readyz`는 7단계에서 밖에서 막는다 | 상태만 |
| 승인·회수·잠금 해제·임시 비밀번호 | 관리자(Keycloak 관리 화면). 결과는 보지 못하고 대리 로그인이 없다 | 계정만 |
| 모델 오류 기록 조회·삭제 | 운영자(`openit-admin`, 서버 접근) | 전체 |
| 한 환자의 API 키 모두 폐기(`openit-admin keys revoke`, Q86) | 운영자(서버 접근) | 한 환자 |

칸 단위 규칙(쓰기는 요청 모델의 칸, 읽기는 응답 모델의 칸뿐이다):
- 쓰기: 턴의 `utterance`, API 키의 `label`. 문진 상태, 소유자, 저장 값은 환자가 직접 쓰지 못한다.
- 읽기: 문진 요약(id, 상태, 문진표 제목·판, 마지막 상담원 말, 시각), 문진표 페이지(문항 id·문장·적용 여부, 칸의 key·값·표시·빈칸 사유, 상담원 말 없음), 대화(seq, 환자 말, 상담원 말, 시각), API 키(client id, 이름, 시각; 비밀값은 발급 응답 한 번), `/account/session`과 `/auth/session`(CSRF 토큰).
- 내보내지 않음: 모델 입력·출력, 모델 오류 기록, 소유자 `sub`, 토큰, 내부 상태.

## 부록 G. 암호 키 정책과 목록 (11.1.1, 11.1.2)

**정책(NIST SP 800-57을 따름).** 비밀값은 설치마다 새로 만들고 저장소에 두지 않는다. 공유 비밀은 두 쪽만 갖는다(지금 DB 비밀번호는 셋이 함께 갖는다. 7단계가 DB 계정을 나눈다, 11.1.1). 대칭 비밀값과 키는 1년마다, 유출이 의심되면 바로 바꾼다. 교체 절차는 7단계 운영 문서가 적는다.

| 자산 | 알고리즘·형식 | 두는 곳 | 가진 쪽 | 쓰는 데 | 쓰지 않는 데 |
|---|---|---|---|---|---|
| realm 서명 키 | RSA 3072, RS256 | Keycloak DB | Keycloak(공개 키는 앱) | ID·접근 토큰 서명 | 데이터 암호화 |
| realm 내부 키 | RSA-OAEP 3072, AES, HS512 | Keycloak DB | Keycloak | Keycloak 내부 토큰·쿠키 | 앱 |
| `openit-web`, `openit-backend` secret | 무작위 문자열 | 설치 설정 | 앱, Keycloak | client 인증 | 서명, 암호화 |
| API 키 secret | Keycloak 생성 | Keycloak DB(앱은 저장하지 않음) | 환자, Keycloak | 키 인증 | |
| `session_secret` | HMAC-SHA-1(itsdangerous) | 설치 설정 | 앱 | 로그인 중 쿠키 서명 | 웹 세션 |
| 웹 세션 ID, CSRF 토큰 | 256비트 CSPRNG, DB에는 ID의 SHA-256 | 브라우저, DB | 사용자, 앱 | 세션 | |
| 접근·refresh·ID 토큰 | Keycloak 서명 토큰 | `web_sessions`(평문, 설계 §5) | 앱 | Keycloak 호출 | 브라우저 |
| 비밀번호 | argon2id | Keycloak DB | Keycloak | 로그인 | |
| TOTP 시드 | HMAC-SHA-1, 영숫자 20자(약 119비트, 11.2.3) | Keycloak DB | 사용자, Keycloak | OTP | |
| DB 비밀번호 | 문자열 | 설치 설정 | 앱, Keycloak, PostgreSQL | DB 접속(계정 분리는 7단계) | |
| HF 토큰 | 문자열 | 설치 설정 | 운영자, vLLM | 가중치 내려받기 | 앱 |
| TLS 인증서·개인 키 | 운영자 공인 인증서 | 프록시(7단계) | 프록시 | HTTPS | |

해시: SHA-256(세션 ID, 문진표 내용, PKCE). 난수: `secrets`, Authlib(`SystemRandom`), Keycloak(`SecureRandom`). 앱은 데이터를 암호화하지 않는다.

## 부록 H. 통신 (13.1.1)

| 보내는 쪽 → 받는 쪽 | 내용 | 경계 |
|---|---|---|
| 브라우저 → 프록시 → 앱, Keycloak | HTTPS(웹, 로그인) | 바깥 |
| API 사용자 → 프록시 → Keycloak, 앱 | 토큰 발급, `/api/v1` | 바깥 |
| 앱 → PostgreSQL | 문진·세션·키 | 같은 서버 |
| 앱 → Keycloak(내부 주소) | 토큰, introspection, 로그아웃, Admin REST, 서명 키, 준비 확인 | 같은 서버 |
| Keycloak → PostgreSQL | 계정 | 같은 서버 |
| 앱 → vLLM A·B | `/v1`, `/health` | 같은 서버 |
| vLLM → Hugging Face | 첫 배치 때 가중치 내려받기 | 바깥(TLS) |
| 운영자 → 서버 | 설치, 갱신, 백업, `openit-admin` | 서버 접근 |

사용자가 준 주소로 앱이 접속하는 일은 없다. 외부 SaaS는 쓰지 않는다(Q9).

## 부록 I. 민감 데이터와 보호 요구 (14.1.1, 14.1.2)

| 수준 | 데이터 |
|---|---|
| 건강 정보 | 저장 값, 빈칸 사유, 대화(환자 말·상담원 말), A 원문 출력, B 입력, 모델 오류 기록 |
| 자격 증명 | 비밀번호, TOTP 시드(Keycloak), 접근·refresh·ID 토큰, 세션 쿠키와 해시, CSRF 토큰, API 키 secret, client secret, `session_secret`, DB 비밀번호, HF 토큰 |
| 식별자 | 아이디(Keycloak), `sub`(문진 소유자), API 키 이름(환자가 적는 글), 접속 IP 주소(Keycloak 이벤트와 세션, 앱 속도 제한의 키) |

| 요구 | 건강 정보 | 자격 증명 | 식별자 |
|---|---|---|---|
| 전송 | 밖은 TLS, 같은 서버 안은 평문(Q23) | 같음 | 같음 |
| 저장 암호화 | 없음(설계 §5 판단, 백업과 함께 7단계에서 다시 봄) | 비밀번호는 argon2id, 세션 ID는 해시, 토큰은 평문 | 없음 |
| 보존 | 환자가 지울 때까지. 모델 오류 기록은 180일. 문진 삭제는 함께 지움 | 웹 세션은 수명이 지나면 하루 안에 지움. API 키는 폐기 때 | 계정과 함께. Keycloak 이벤트(IP 포함)는 보존 기한 없음(7단계). 앱의 IP는 메모리에만 있고 창이 비면 하루 안에, 재시작하면 바로 사라짐 |
| 로그 | 내용 금지 | 값도 해시도 금지 | 앱 로그에 `sub`·아이디·키 이름·IP 금지. Keycloak 이벤트에는 아이디와 IP가 남는다 |
| 접근 | 환자 본인. 관리자는 못 봄. 운영자는 서버 권한 | 해당 쪽만 | 관리자는 Keycloak에서 아이디 |
| 무결성 | DB 트랜잭션 | 서명, 해시 | DB 제약 |
| 최소화 | 문진표의 칸만 | | 가입은 아이디와 비밀번호뿐(Q16) |

백업(매일, 14일, Q27)은 위 데이터를 모두 담는다. 백업 파일의 접근 통제는 7단계다.

## 부록 J. 시간·자원이 많이 드는 기능 (15.1.3, 15.2.2)

| 기능 | 위험 | 방어 |
|---|---|---|
| 턴(A·B 모델 호출, SSE) | GPU 점유, 긴 응답 | 동시 1개 대기열과 "대기 중" 이벤트, 첫 글자 20초, 그 뒤 30초, 출력 상한(A 800, B 152 토큰), 문진당 동시 1개(409), 30/분, 연결이 끊기면 버림 |
| 요청마다 Keycloak 확인 | Keycloak 지연·장애 | 호출 시간 제한 5초, 닿지 않으면 503(열지 않음), `bearer` 60/분 |
| API 키 발급(Keycloak client 생성) | client 쌓임 | 5개, 10/시. 행 없이 남은 client는 경고(`cleanup:rowless_clients`) 뒤 운영자가 `keys sweep`으로 지움 |
| 하루 정리 작업 | Keycloak·DB 지연 | 단계마다 따로 실패, 다음 날 다시 |
| 큰 요청 본문 | 메모리 | 프록시의 본문 크기 제한(7단계) |

SSE는 바로 시작해 대기를 알리므로, 대기 때문에 client 시간 초과가 응답 없이 끝나지 않는다.

## 부록 K. 로그 목록 (16.1.1, 16.2.3)

| 층 | 기록 | 형식 | 저장 | 보존·접근 |
|---|---|---|---|---|
| 앱 | 오류와 보안 사건만. 칸은 시각, 수준, 사건, `session_id`, `turn_seq`, `request_id`, `error_kind`(§9). 접근 로그 없음 | JSON(structlog) | stderr | 7단계(컨테이너 로그) |
| 앱 DB | 모델 오류 기록(내용 포함) | 표 | PostgreSQL | 180일, 운영자만 |
| Keycloak 이벤트 | 로그인·키 인증의 성공과 실패, 잠금, 관리 작업(내용 포함) | Keycloak | DB | 보존 기한 없음(7단계), 관리자 |
| Keycloak 서버 | `jboss-logging` | 텍스트 | 콘솔 | 7단계 |
| 프록시, PostgreSQL, vLLM | 7단계에서 정한다 | | | |

**앱이 남기기로 정한 보안 사건(16.3.2, 16.3.3):** 인증·인가 거절, CSRF 실패, 속도 제한, 로그인 콜백 실패, 남의 것이거나 없는 문진·API 키의 404, 입력 검증 실패, API 키 한도. 누구인지, 무엇을 넣었는지는 남기지 않는다(시각, 요청 ID, 종류뿐). 없는 경로의 404와 405, 문진 상태 때문에 거절한 409(처리 중, 이미 끝남)는 정상 사용에서도 생겨 보안 사건으로 정하지 않았다.

앱의 `error_kind`:
- 인증·인가: `auth:no_credentials`, `auth:inactive`, `auth:unknown_session`, `auth:session_expired`, `auth:unknown_key`, `auth:not_approved`, `auth:csrf`, `auth:rate_limited`, `auth:idp_unavailable`, `auth:callback`, `auth:callback:<예외 클래스>`(다시 인증하지 않은 로그인은 `auth:callback:StaleAuthentication`)
- 거절한 요청: `refused:not_found`, `refused:invalid_input`, `refused:key_limit`
- 정리 작업: `cleanup:idp_unavailable`, `cleanup:all_owners_missing`, `cleanup:rowless_clients`
- 시작: `startup_refused`, `startup:<예외 클래스>`
- 그 밖: `internal:<예외 클래스>`, 턴 실패 종류

## 부록 L. Keycloak 실측 (2026-11-29, 26.8.2, `deploy/keycloak/openit-realm.json` 가져오기)

K2, K5, K10, K11, K15, K17, K18, K19, K21, K22, K24는 realm을 고친 뒤의 값이고 통합 시험이 같은 것을 고정한다. K23은 시험이 고정하지 않는다.

| 번호 | 확인한 것 |
|---|---|
| K1 | 비밀번호 저장: argon2id, 메모리 7168 KiB, 반복 5, 병렬 1, 해시 32바이트 |
| K2 | realm 키: RSA 3072(RS256 서명, RSA-OAEP), HS512, AES. RSA 2048 기본 키는 만들어지지 않는다 |
| K3 | 로그인 화면 입력란: `type="password"`, `autocomplete="current-password"`, `onpaste` 없음 |
| K4 | 129자 비밀번호 설정 204. 똑같은 값만 로그인되고, 소문자, 앞뒤 공백 제거, 100자로 자른 값은 400 |
| K5 | 비밀번호 변경 화면은 새 비밀번호 두 칸과 `logout-sessions`, OTP 설정 화면에도 `logout-sessions`가 있다. OTP 삭제 확인 화면에는 없다. `max_auth_age=0`이라 계정 화면에서 이 셋을 열면 먼저 비밀번호를 다시 묻는다(시험) |
| K6 | TOTP: 6자리, 30초, look-ahead 1, HMAC-SHA-1, 시드 20자. 같은 코드의 두 번째 로그인은 실패. OTP를 설정한 환자는 OTP를 요구받고, 임시 비밀번호여도 같다 |
| K7 | 인가 코드 재사용 400이고 먼저 낸 접근 토큰도 비활성. `redirect_uri`에 경로를 더하면 400. `response_type=token` 거절. `accessCodeLifespan` 60 |
| K8 | 인증 없는 동적 client 등록 403. secret 없는 `openit-backend` 토큰 요청 401 |
| K9 | `openit-backend`가 `aud`에 없는 client의 토큰은 introspection `active: false` |
| K10 | API 키 client: `fullScopeAllowed` 거짓, 기본 범위 `openit-backend-audience`뿐, 선택 범위 없음. 토큰 claim은 `aud`, `azp`, `exp`, `iat`, `iss`, `jti`, `scope`(빈 값), `sub`, `typ`. 다른 scope 요청은 `invalid_scope` |
| K11 | 내장 client `account`: 인가 요청은 `unauthorized_client`(표준 흐름 꺼짐). 계정 화면과 계정 REST API는 `account-console`로 동작한다 |
| K12 | `id_token_hint` 없는 로그아웃 GET: 확인 화면, 세션 유지 |
| K13 | 이벤트 종류 `LOGIN`, `LOGIN_ERROR`, `CLIENT_LOGIN`, `CLIENT_LOGIN_ERROR`, `CODE_TO_TOKEN`, `USER_DISABLED_BY_TEMPORARY_LOCKOUT` 등. `LOGIN`에 `auth_method`, `auth_type`, `selected_credential_id`. `eventsExpiration` 없음 |
| K14 | openit-admins 관리자의 `POST users/{id}/logout` 204, `POST logout-all` 200 |
| K15 | 계정 API `sessions/devices` 200, 세션 하나의 `DELETE` 204 뒤 그 토큰은 비활성 |
| K16 | Keycloak 응답 머리글 기본: HSTS 1년(`includeSubDomains`), `nosniff`, `no-referrer`, `frame-ancestors 'self'`. `sslRequired` `external` |
| K17 | 필수 동작 `CONFIGURE_RECOVERY_AUTHN_CODES`는 껐고, `webauthn-register` 등은 기본대로 켜져 있다 |
| K18 | 쿠키: `AUTH_SESSION_ID`, `KC_RESTART`(`alg` dir, `enc` A256GCM), `KEYCLOAK_IDENTITY`는 `Secure; HttpOnly; SameSite=None`. `KEYCLOAK_SESSION`, `KC_AUTH_SESSION_HASH`는 `Secure; SameSite=None`이고 값은 세션 ID의 SHA-384. 경로 `/realms/openit/`, 접두사 없음. 두 해시 쿠키는 테마의 `authChecker.js`와 `login-status-iframe.ftl`이 읽는다 |
| K19 | 계정 API의 자격 증명 `DELETE`(계정 화면 토큰): `credentials/{id}`, `credentials/{id}/`, `v1alpha1/credentials/{id}`는 204, `v1alpha1/credentials/{id}/`는 404. `openit-web` 토큰은 계정 역할이 없어 읽기, 세션 삭제, 자격 증명 삭제 모두 401(Q87 14 뒤) |
| K20 | discovery는 토큰 암호화 방식으로 `RSA1_5`, `RSA-OAEP`, `ECDH-ES`류와 `A*GCM`, `A*CBC-HS*`를 알린다. 어느 client도 켜지 않았다 |
| K21 | `openit-web`의 접근 토큰(`fullScopeAllowed` 거짓, `scopeMappings`를 realm 파일로 가져옴): claim은 `aud`(`openit-backend`), `auth_time`, `azp`, `exp`, `iat`, `iss`, `jti`, `realm_access`(`patient`), `scope`(`openid`), `sid`, `sub`, `typ`. introspection의 역할은 회수·재부여를 바로 따른다 |
| K22 | refresh 회전(`revokeRefreshToken`, 재사용 0): 이전 접근 토큰은 계속 active. 쓴 refresh 토큰을 다시 쓰면 400 `Stale token`이고 그 client의 세션이 폐기되어 최신 접근·refresh 토큰도 무효. 쓴 refresh 토큰으로도 로그아웃은 204이고 세션이 끝난다 |
| K23 | 관리자가 아닌 사용자가 관리 화면에 비밀번호만으로 로그인해 받은 토큰(Admin API 403)은, 그 사용자를 `openit-admins`에 넣으면 같은 접근 토큰도 갱신한 토큰도 Admin API 200 |
| K24 | 흐름 `openit admin console`을 realm 파일에서 고정 id로 가져와 `security-admin-console`의 `authenticationFlowBindingOverrides`에 묶었다. SSO 세션이 있어도 `prompt=none`은 `login_required`, 그냥 열면 로그인 화면이다. 다른 사용자의 SSO 세션이 있는 브라우저에서는 비밀번호와 OTP를 받은 뒤 400과 Keycloak의 한국어 안내("현재 세션에서 다른 사용자 ...로 인증되었습니다. 먼저 로그아웃하세요.")로 거절한다. 그 사용자가 로그아웃하거나 다른 브라우저 프로필을 써야 한다 |
