# ASVS 5.0.0 L2 점검표

작성일 2026-11-29, 5단계(계정과 보안) 끝 기준이고 같은 날 사용자 결정(Q87)을 반영했다. 같은 날 6단계(웹 화면) 끝에 6단계 몫 13행을 고쳤다. 2026-11-30, 7단계 2부(설치 묶음) 끝에 2부가 정하는 32행을 고쳤다([2부 설계](../superpowers/specs/2026-11-29-phase7b-compose-bundle-design.md) §13). 같은 날 7단계 3부(백업·복원, 첫 관리자, 출시 점검, 설치·운영 문서) 끝에 남은 17행을 충족 15행, 예외 2행으로 정했다([3부 설계](../superpowers/specs/2026-11-30-phase7c-operations-design.md) "기록"). 7단계 몫으로 남은 행은 없다. 요구사항 §10(Q23, Q71)이 정한 기준이고, 형식은 [5단계 설계](../superpowers/specs/2026-11-29-phase5-accounts-security-design.md) §10을 따른다.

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
  - 7단계 몫: 아직 충족하지 않는다. 7단계 3부 끝(2026-11-30)에 0행이다.
  - 예외: 충족하지 않으며, 이유를 근거 칸에 적었다. 요구사항(Q23, Q42, Q71 등)이 정한 것이 아니면 위 "사용자 결정"(Q87)에서 받아들인 것이다. 16.2.4만은 7단계 3부의 판단이고 사용자 결정이 아니다. 그 행에 이유와 남은 위험을 적었다.
  - 해당 없음: 그 기능이 없다.
- **조사 분류:** 조사 표의 처음 분류다. A4~A7 앱 단계, B Keycloak, C 프록시·배포.
- **시험 표기:** `파일::시험`이다. 파일은 `tests/` 아래 경로에서 확장자를 뺀 것이고, 앞에 web이 붙으면 `web/src/` 아래의 화면 시험(Vitest)이다. `(통합)`은 `-m integration`(Docker) 시험이다. 2026-11-29에 Q87의 고침 뒤 통합 시험 115개가 파일별로 모두 통과했다. 7단계 2부의 `deploy/` 묶음 시험(가짜 모델 서버, 자체 서명 인증서, `off`와 시험 안의 `on`)은 2부의 과제마다 파일별로 통과했고, 마지막 과제(2026-11-30)가 `test_app_image`와 `test_fake_vllm` 밖의 파일을 모두 다시 돌렸다. GPU가 있어야 하는 `deploy/test_models::test_model_a_serves_the_local_weights_on_this_gpu`는 건너뛰었다(2026-11-30 GPU 서버에서 따로 통과). 7단계 3부의 묶음 시험(`deploy/test_backup`, `deploy/test_restore`, `deploy/test_first_admin`, `deploy/test_realm_apply`, `deploy/test_proxy`, `deploy/test_release_check`)은 3부의 과제마다 파일별로 통과했다(2026-11-30). 실제 Trivy로 도는 `deploy/test_release_check::test_the_release_check_on_this_repository`는 받아들임 파일을 더하기 전의 판에서 두 번 통과했고, 그 뒤에 바뀐 부분은 실제 Trivy로 따로 확인했다.
- **절차 표기:** "설치 문서 n절"은 [설치 문서](../operations/install.md), "운영 절차서 n절"은 [운영 절차서](../operations/runbook.md)의 절이다. 절차로 충족한 행은 그 절과 함께 묶음이 자동으로 확인하는 것을 적고, 절차를 시험하지 않았으면 "시험하지 않음"이라고 적는다.
- **(grep):** 2026-11-29에 저장소를 검색해 "없음"을 확인했다. 회귀를 막는 시험은 아니다.
- **실측 Kn:** 부록 L. 시험 Keycloak 26.8.2에 realm 파일을 가져와 손으로 확인했다(K25는 realm 파일 없이). 시험이 같이 고정하는 것이 아니면 회귀 시험은 아니다.

## 요약

| 상태 | 개수 |
|---|---|
| 충족 | 174 |
| 7단계 몫 | 0 |
| 예외 | 25 |
| 해당 없음 | 54 |
| 합계 | 253 |

장별 집계.

| 장 | 충족 | 7단계 몫 | 예외 | 해당 없음 | 합 |
|---|---|---|---|---|---|
| V1 Encoding and Sanitization | 13 | 0 | 0 | 14 | 27 |
| V2 Validation and Business Logic | 9 | 0 | 1 | 1 | 11 |
| V3 Web Frontend Security | 15 | 0 | 4 | 0 | 19 |
| V4 API and Web Service | 4 | 0 | 0 | 6 | 10 |
| V5 File Handling | 0 | 0 | 0 | 9 | 9 |
| V6 Authentication | 25 | 0 | 3 | 7 | 35 |
| V7 Session Management | 15 | 0 | 3 | 0 | 18 |
| V8 Authorization | 6 | 0 | 0 | 1 | 7 |
| V9 Self-contained Tokens | 7 | 0 | 0 | 0 | 7 |
| V10 OAuth and OIDC | 20 | 0 | 3 | 6 | 29 |
| V11 Cryptography | 9 | 0 | 4 | 1 | 14 |
| V12 Secure Communication | 5 | 0 | 2 | 2 | 9 |
| V13 Configuration | 11 | 0 | 2 | 0 | 13 |
| V14 Data Protection | 9 | 0 | 0 | 0 | 9 |
| V15 Secure Coding and Architecture | 13 | 0 | 0 | 0 | 13 |
| V16 Security Logging and Error Handling | 13 | 0 | 3 | 0 | 16 |
| V17 WebRTC | 0 | 0 | 0 | 7 | 7 |

예외 항목: 2.2.3, 3.3.1, 3.3.2, 3.3.3, 3.4.3, 6.3.3, 6.4.1, 6.5.5, 7.4.2, 7.4.3, 7.5.2, 10.3.2, 10.4.1, 10.7.1, 11.2.2, 11.2.3, 11.4.1, 11.5.1, 12.3.1, 12.3.3, 13.2.1, 13.3.1, 16.2.1, 16.2.4, 16.4.3. L1은 3.3.1, 6.4.1, 7.4.2, 10.4.1, 11.4.1이다. 3.4.3은 Q95(2026-11-30)다. 7.4.2는 Q87 19이고, 16.2.4는 7단계 3부의 판단이다(사용자 결정 아님). 설치가 `OPENIT_ADDRESS_LIMITS=off`(Docker Desktop)이면 2.4.1, 6.1.1, 6.3.1도 예외다(ADR 0014). 표는 이 셋을 충족으로 센다.

7단계 3부가 정한 17행: 충족 4.2.1, 6.2.4, 6.2.11, 6.2.12, 6.3.4, 6.4.4, 11.1.1, 12.2.2, 14.2.4, 15.1.1, 15.1.2, 15.2.1, 16.1.1, 16.2.2, 16.4.2. 예외 7.4.2, 16.2.4. 절차로 충족한 행(6.2.4, 6.2.11, 6.2.12, 6.4.4, 11.1.1, 12.2.2, 16.2.2, 16.4.2와 6.3.4, 15.1.1의 일부)은 설치 문서나 운영 절차서의 절을 가리키고, 그 절차는 대부분 시험하지 않았다(운영 절차서 11절).

4·5단계 몫이었거나 realm 설정의 일인데 7단계로 넘긴 항목(각 행의 "넘김:"에 이유): 2.4.1, 6.1.1, 6.2.4, 6.2.11, 6.2.12, 6.3.1, 6.3.2, 6.3.4, 6.4.4, 7.4.2, 7.5.1, 11.1.1, 13.4.5, 14.2.4, 15.2.2, 15.2.3, 16.1.1, 16.2.2, 16.2.3, 16.2.4. 6단계 몫에서 7단계로 넘긴 항목: 3.4.3.

## 바로 볼 틈

7단계 3부 끝, 2026-11-30 기준으로 지금 운영하면 열려 있는 것이다.

| 항목 | 틈 |
|---|---|
| 2.4.1, 6.1.1, 6.3.1 | `OPENIT_ADDRESS_LIMITS=off`(Docker Desktop)이면 크리덴셜 스터핑과 자동 가입을 늦추는 것이 없다(ADR 0014). `on`에서도 여러 주소를 쓰는 공격은 막지 못한다 |
| 3.4.3 | Keycloak 화면에 스크립트가 주입되면 실행된다(`'unsafe-inline'`, Q95) |
| 6.2.4, 6.2.11, 6.2.12 | 묶음은 저장소의 시험용 5줄 목록으로도 시작한다. 운영 목록은 운영자가 설치 문서 9절대로 만들고, 그 줄 수는 묶음이 확인하지 않는다 |
| 7.4.2 | 계정을 비활성화해도 SSO 세션은 남아, 다시 켜면 되살아난다(Q87 19). 끈 뒤 "Logout all sessions"를 하는 절차가 막는다(운영 절차서 5.2절) |
| 6.3.4 | 관리자 권한을 받기 전에 관리 화면에 로그인해 받은 토큰은 권한을 받은 뒤 OTP 없이 관리 권한이 된다. 관리자를 언제나 새 전용 계정으로 만드는 절차가 막고(운영 절차서 6.1절), 관리 화면은 있던 계정에 권한을 주는 것을 막지 않는다. 사람 master 관리자는 있는 동안 OTP가 없다(운영 절차서 6.3절) |
| 15.2.1 | 첫 출시 점검(2026-11-30)이 이미지 다섯에서 고친 판이 있는 HIGH·CRITICAL을 찾았고, 점검은 판정할 때까지 코드 1로 실패한다. CRITICAL은 2026-12-15, HIGH는 2026-12-30까지 고치거나 이유와 기한을 적어 받아들인다(운영 절차서 3.2절). 기한은 운영자가 처음 본 날부터 세고, 여러 항목은 그보다 먼저 공개되어 실제 노출은 더 오래되었다 |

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
| 1.3.3 | L2 | 위험 문맥에 넘기는 데이터는 사전 정화(허용 문자, 길이) | A4 | 앱 4단계 | 충족 | 발화 1,000자: `application/test_turns::test_utterance_length_counts_characters`, `interfaces/api/test_turns_api::test_turn_1001_chars_is_422`. 키 이름: `interfaces/api/test_account_routes::test_bad_label_is_422`. `next`: `interfaces/api/test_login_routes::test_next_is_bounded`. 다시 답하기(Q97) 본문: `item_id` 1~100자, `after_seq` 0 이상(`interfaces/api/test_turns_api::test_revisit_body_needs_an_item_and_after_seq`). |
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
| 2.2.1 | L1 | 입력을 허용 목록, 패턴, 범위로 검증 | A4 | 앱 4단계 | 충족 | Pydantic 모델(경로 UUID, 본문)과 `application/test_turns::test_utterance_rules`, `interfaces/api/test_account_routes::test_bad_label_is_422`, `interfaces/api/test_login_routes::test_next_rejects_external_targets`, `interfaces/api/test_base::test_request_id_kept_or_replaced`. A 출력은 허용 목록 스키마(`adapters/llm/test_a_schema::test_choice_field_allows_only_its_codes_or_null`). 다시 답하기 본문 `RevisitRequest`는 `item_id`의 길이(1~100자)와 `after_seq`(0 이상, 필수)를 검증한다(`interfaces/api/test_turns_api::test_revisit_body_needs_an_item_and_after_seq`). `item_id`는 그 세션에서 다시 답할 수 있는 문항의 허용 목록과 대조한다(`interfaces/api/test_turns_api::test_revisit_of_an_item_not_revisitable_is_409_naming_it`, `application/test_turns::test_begin_revisit_refuses_an_item_by_name_and_commits_nothing`). |
| 2.2.2 | L1 | 입력 검증을 신뢰 서비스 계층에서 강제 | A4 | 앱 4단계 | 충족 | 검증은 모두 서버(`interfaces/api`, `application/turns.py`)에서 한다. `interfaces/api/test_turns_api::test_turn_1001_chars_is_422`. 다시 답할 수 있는 문항은 서버가 정한다(`domain/revisit.py`의 `revisitable_items`, `application/test_sessions::test_page_marks_exactly_the_revisitable_items`); 화면은 그 표시만 따른다. |
| 2.2.3 | L2 | 관련 데이터 조합이 규칙에 맞는지 확인 | A4 | 앱 4단계 | 예외 | 요구사항 §0.2(Q19, Q24): 프레임워크는 모델의 논리를 검사하지 않는다. 문진에서 서로 맞아야 하는 값의 조합은 모델 A가 정하며 그 타당성은 확인하지 않는다. 엔진은 문진표의 순서와 적용 조건만 적용하고 표에 없는 칸은 저장하지 않는다(`domain/test_enablement::test_inherits_parent_state`, `domain/turn/test_apply_values::test_unknown_saved_key_is_not_stored`). 사용자가 직접 넣는 값은 서로 묶이지 않는 한 칸짜리(환자 말, 키 이름)다. |
| 2.3.1 | L1 | 업무 흐름을 정해진 순서대로만 처리 | A4 | 앱 4단계 | 충족 | `application/test_turns::test_utterance_rules`, `application/test_turns::test_begin_locks_and_second_begin_is_busy`, `application/test_turns::test_begin_on_ended_or_closed_is_not_active`. 다시 답하기: 지난 화면에서 고른 요청(`after_seq`가 맞지 않음)과 턴이 도는 중의 요청은 거절되고 아무것도 커밋되지 않는다(`application/test_turns::test_begin_revisit_refuses_a_stale_page_and_commits_nothing`, `application/test_turns::test_begin_revisit_while_a_turn_runs_is_busy`, `interfaces/api/test_turns_api::test_revisit_from_a_stale_page_is_409_out_of_date`). 중단·닫힌 문진과 지금 쓰지 않는 판의 문진은 다시 열 수 없다(`application/test_turns::test_begin_revisit_on_aborted_or_closed_is_not_active`, `application/test_turns::test_begin_revisit_refuses_a_session_of_a_questionnaire_no_longer_active`). |
| 2.3.2 | L2 | 문서화된 업무 한도를 구현 | A5 | 앱 5단계 | 충족 | 부록 A의 한도: `application/test_turns::test_utterance_length_counts_characters`, `application/test_api_keys::test_limit_five_and_compensates`, `adapters/db/test_sql_uow::test_concurrent_api_key_issue_respects_limit`(통합), `interfaces/api/test_rate_limit::test_default_limits`. |
| 2.3.3 | L2 | 업무 작업은 전부 성공하거나 되돌림 | A4 | 앱 4단계 | 충족 | `support/uow_contract::test_contract_uncommitted_changes_roll_back`(메모리·PostgreSQL 공통), `application/test_turns::test_save_failure_unlocks_and_yields_internal`. |
| 2.3.4 | L2 | 한정 자원 이중 예약 방지 | N/A | 해당 없음 | 해당 없음 | 좌석 같은 한정 자원이 없다. 문진 잠금은 2.3.1, API 키 5개 한도는 2.3.2. |
| 2.4.1 | L2 | 과다 호출에 대한 자동화 방지 통제 | A5 | 앱 5단계 | 충족 | **on: 충족 / off(Docker Desktop): 예외**(ADR 0014, Q92). 앱 경로의 한도는 있다(`interfaces/api/test_rate_limit::test_turn_limit_rejects_before_lock`, `interfaces/api/test_rate_limit::test_session_start_limited_per_patient`, `interfaces/api/test_rate_limit::test_bearer_attempts_limited_per_address`, `interfaces/api/test_rate_limit::test_retry_after_header`, `interfaces/api/test_account_routes::test_api_key_issue_limited_per_patient`, `interfaces/api/test_login_routes::test_auth_routes_limited_per_address`; 부록 B). on이면 프록시가 Keycloak의 로그인·OTP 제출(`login-actions/*`)과 가입을 한 묶음으로, 토큰 주소와 client 자격 증명을 받는 주소를 다른 묶음으로 주소별로 세고, 넘으면 429다(`deploy/test_proxy::test_on_limits_login_registration_and_token_by_address`, `deploy/test_proxy::test_the_app_limits_each_client_by_its_own_address` (통합)). off에서는 프록시도 앱도 주소로 세지 않는다(`deploy/test_proxy::test_off_limits_nothing` (통합)). 그때는 자동 가입과 Bearer 시도를 주소별로 늦추는 것이 없고 환자별 한도와 계정 잠금만 남는다. 여러 주소를 쓰는 공격은 on에서도 막지 못한다(ADR 0012). (Q87 18) 다시 답하기도 턴과 같은 한도를 쓴다(`interfaces/api/test_rate_limit::test_revisits_count_against_the_turn_limit`). |

### V3 Web Frontend Security

| ID | 레벨 | 요약 | 조사 분류 | 맡는 곳 | 상태 | 근거 |
|---|---|---|---|---|---|---|
| 3.2.1 | L1 | 브라우저가 응답을 잘못된 문맥으로 렌더링하지 않게 하는 통제 | C | 프록시·배포 | 충족 | 앱: JSON, 문제 상세, SSE 응답의 CSP에 `sandbox`가 붙어, 직접 열어도 문서로 동작하지 않는다. HTML과 정적 파일은 3.4.3의 정책 그대로다(`interfaces/api/test_base::test_sandbox_only_on_data_responses`, `interfaces/api/test_base::test_security_headers_on_success_and_500`). 모든 응답에 `nosniff`가 하나 있다. 프록시는 앱의 머리글을 그대로 넘기고, 프록시 자신과 Keycloak의 응답에도 붙는다(`deploy/test_proxy::test_the_apps_headers_pass_unchanged`, `deploy/test_proxy::test_every_answer_carries_one_of_each_security_header` (통합)). Keycloak의 JSON 응답에는 `sandbox`가 없다(정책이 없는 응답에는 프록시가 `frame-ancestors 'none'`을 붙인다). |
| 3.2.2 | L1 | 텍스트는 textContent 등 안전한 함수로 렌더링 | A6 | 앱 6단계 | 충족 | 글자는 React의 텍스트 노드로만 넣는다. SSE 조각도 같다(web `pages/SessionPage.test.tsx::test_markup_in_a_token_shows_literally`). `innerHTML`, `dangerouslySetInnerHTML`은 `web/src`에 없다(grep). |
| 3.3.1 | L1 | 쿠키에 Secure, 이름에 __Host- 또는 __Secure- 접두사 | A5 | 앱 5단계 | 예외 | 앱의 두 쿠키는 `__Host-`와 `Secure`다(`interfaces/api/test_login_routes::test_login_callback_sets_session_cookie_and_redirects`, `interfaces/api/test_login_routes::test_login_redirects_to_the_public_authorize_endpoint`). Keycloak의 쿠키 다섯(`AUTH_SESSION_ID`, `KC_AUTH_SESSION_HASH`, `KC_RESTART`, `KEYCLOAK_IDENTITY`, `KEYCLOAK_SESSION`)은 모두 `Secure`지만 `__Host-`·`__Secure-` 접두사가 없다(`deploy/test_keycloak_realm::test_keycloak_cookie_attributes` (통합)). 이름은 Keycloak 26.8.2가 정하고 realm 설정과 서버 옵션에 바꾸는 항목이 없다. 제품을 고치지 않는다(판정 R22). 사용자 수용 2026-11-29(Q87, 1). 상위 도메인 주의는 설치 문서 2.1절에 있다. |
| 3.3.2 | L2 | 쿠키 SameSite를 용도에 맞게 | A5 | 앱 5단계 | 예외 | 앱의 두 쿠키는 `SameSite=Lax`다(3.3.1의 앱 시험). Keycloak의 쿠키는 모두 `SameSite=None`이다(`deploy/test_keycloak_realm::test_keycloak_cookie_attributes` (통합)). 다른 site의 client도 SSO를 쓰게 하는 값이어서, 앱과 `auth.<도메인>`이 같은 site인 이 서비스에는 필요한 것보다 넓다. 바꾸는 설정이 없고 제품을 고치지 않는다(판정 R22). 사용자 수용 2026-11-29(Q87, 1). |
| 3.3.3 | L2 | 쿠키 이름에 __Host- 접두사 | A5 | 앱 5단계 | 예외 | 앱은 `__Host-openit_session`(`interfaces/api/auth.py`), `__Host-openit_login`(`login.py`)이고 `Path=/`, `Domain` 없음이다(3.3.1의 앱 시험). Keycloak의 쿠키에는 `__Host-`가 없고 경로가 `/realms/openit/`다(`deploy/test_keycloak_realm::test_keycloak_cookie_attributes` (통합)). Keycloak은 다른 호스트라(Q84) 앱의 `__Host-` 쿠키를 덮지 못한다. 제품을 고치지 않는다(판정 R22). 사용자 수용 2026-11-29(Q87, 1). |
| 3.3.4 | L2 | 세션 토큰 쿠키에 HttpOnly, 값은 쿠키로만 전달 | A5 | 앱 5단계 | 충족 | 앱: `HttpOnly`(3.3.1의 앱 시험). 세션 ID는 `Set-Cookie`로만 가고 DB에는 해시만 둔다(`application/test_auth::test_session_id_stored_as_hash_only`). `/account/session`과 `/auth/session`의 본문은 CSRF 토큰이고 세션 ID가 아니다(`interfaces/api/test_account_routes::test_account_session_returns_csrf`, `interfaces/api/test_login_routes::test_unapproved_user_fetches_the_token_and_logs_out`). Keycloak: 세션 토큰이 든 `AUTH_SESSION_ID`, `KEYCLOAK_IDENTITY`, `KC_RESTART`는 `HttpOnly`다. 스크립트가 읽는 `KEYCLOAK_SESSION`, `KC_AUTH_SESSION_HASH`는 세션 ID의 SHA-384 해시만 담으며, Keycloak의 로그인 화면 스크립트와 세션 확인 iframe이 읽도록 만든 값이다(`deploy/test_keycloak_realm::test_keycloak_cookie_attributes` (통합)). |
| 3.4.1 | L1 | 모든 응답에 HSTS(1년 이상, L2는 하위 도메인 포함) | C | 프록시·배포 | 충족 | 프록시가 두 호스트의 443과 8443 응답에 `Strict-Transport-Security: max-age=31536000; includeSubDomains`를 하나만 붙인다(Keycloak의 것은 지운다). 위쪽의 응답과 프록시 자신의 응답(404, 405, 400, 403, 302, 429, 502·504)에서 확인했다(`deploy/test_proxy::test_every_answer_carries_one_of_each_security_header`, `deploy/test_proxy::test_the_answer_for_a_service_that_is_away_carries_them`, `deploy/test_proxy::test_on_limits_login_registration_and_token_by_address` (통합)). 80의 응답에는 없다(브라우저는 HTTP로 받은 HSTS를 무시한다, `deploy/test_proxy::test_the_plain_http_answers_carry_them_too` (통합)). `includeSubDomains`는 두 이름 각각의 아래에 걸린다. |
| 3.4.2 | L1 | CORS Access-Control-Allow-Origin은 고정값이거나 허용 목록 검증 | A4 | 앱 4단계 | 충족 | `src/`에 `CORSMiddleware`가 없고 `Access-Control-*` 머리글을 만들지 않는다(grep). |
| 3.4.3 | L2 | Content-Security-Policy 헤더 | A6 | Keycloak 설정 | 예외 | 앱의 응답은 충족한다: 모든 응답에 `default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self'; connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'`가 붙고(`interfaces/api/test_base::test_security_headers_on_success_and_500`, `interfaces/api/test_web_static::test_each_screen_path_answers_the_index`), 실제 화면에서 거절된 것이 없다(`browser/test_web_flow::test_a_patients_whole_visit` (통합)). API 문서를 켠 때의 `/docs`, `/redoc`만 CSP가 없다(`interfaces/api/test_base::test_docs_paths_keep_the_policy_while_the_docs_are_off`). 프록시 자신의 응답은 `default-src 'none'; base-uri 'none'; frame-ancestors 'none'`이다(`deploy/test_proxy::test_every_answer_carries_one_of_each_security_header` (통합)). **Keycloak 화면이 예외다(사용자 결정 Q95, 2026-11-30).** openit realm(realm 파일)과 master realm(일회성 `keycloak-master`)이 같은 정책 `frame-src 'self'; frame-ancestors 'self'; object-src 'none'; base-uri 'none'; script-src 'self' 'unsafe-inline';`을 보내고, 갱신 명령이 손으로 바꾼 값을 되돌린다(`deploy/test_realm_apply::test_the_screens_carry_the_policy_and_keycloaks_other_headers`, `deploy/test_content_policy::test_master_answers_carry_the_policy_and_keycloaks_other_headers`, `deploy/test_bundle_flow::test_the_bundle_serves_a_patient_and_keeps_them_through_an_update` (통합)). 막는 것: `<base>`, `<object>`, 다른 출처의 스크립트, `data:` 스크립트, `eval`, `new Function`, 문자열 `setTimeout`. 막지 못하는 것: 주입된 인라인 `<script>`, 이벤트 처리기 속성, `javascript:` 링크(시험이 이것들이 실행됨을 확인한다). `default-src`가 없어 스타일, 그림, 연결은 제한하지 않는다(`deploy/test_content_policy::test_the_policy_is_enforced`: 세 엔진, 로그인 화면과 계정 화면 (통합)). 이유: Keycloak 26.8.2 기본 화면의 인라인 스크립트가 로그인마다 달라지고 nonce가 없어 hash도 nonce도 걸 수 없다(`deploy/test_content_policy::test_no_hash_or_nonce_could_name_the_login_pages_scripts` (통합)). 자체 로그인 테마는 만들지 않는다(Q95). 이 정책에서 openit realm의 화면 24개와 master의 로그인·관리 화면 17개가 세 엔진에서 거절 없이 동작한다(`deploy/test_content_policy::test_every_screen_works_under_the_policy`, `deploy/test_content_policy::test_the_master_login_and_console_work_under_the_policy` (통합)). 브라우저로 돌리지 않은 화면: 보안 키(webauthn), 자격 증명 삭제 확인, 프로필 확인, 페이지 만료, 계정 화면에서 시작한 비밀번호·OTP 변경, OTP가 둘 이상일 때의 OTP 화면. 남은 위험: Keycloak 화면에 스크립트가 주입되면 실행된다. Keycloak을 올려 nonce가 생기거나 스크립트가 고정되면 위 hash·nonce 시험이 실패해 알린다. |
| 3.4.4 | L2 | 모든 응답에 X-Content-Type-Options: nosniff | C | 프록시·배포 | 충족 | 앱의 응답에는 6단계부터 붙는다(`interfaces/api/test_base::test_security_headers_on_success_and_500`). Keycloak 화면은 자기 `nosniff`를 보내고, `nosniff`가 없는 응답(프록시 자신의 응답, 그것을 보내지 않은 위쪽의 응답)에는 프록시가 붙인다. 응답마다 정확히 하나다: 두 호스트의 443·8443·80과 Keycloak의 정적 파일, 413, 429, 502·504(`deploy/test_proxy::test_every_answer_carries_one_of_each_security_header`, `deploy/test_proxy::test_the_plain_http_answers_carry_them_too`, `deploy/test_proxy::test_a_static_file_of_keycloak_carries_them`, `deploy/test_proxy::test_a_large_bodys_refusal_carries_them`, `deploy/test_proxy::test_on_limits_login_registration_and_token_by_address`, `deploy/test_proxy::test_the_answer_for_a_service_that_is_away_carries_them` (통합)). |
| 3.4.5 | L2 | Referrer-Policy 설정 | C | 프록시·배포 | 충족 | 앱: 모든 응답에 `Referrer-Policy: no-referrer`(`interfaces/api/test_base::test_security_headers_on_success_and_500`), 프록시를 지나도 그대로다(`deploy/test_proxy::test_the_apps_headers_pass_unchanged` (통합)). Keycloak: openit과 master realm의 화면이 `no-referrer`를 보낸다(`deploy/test_realm_apply::test_the_screens_carry_the_policy_and_keycloaks_other_headers`, `deploy/test_content_policy::test_master_answers_carry_the_policy_and_keycloaks_other_headers` (통합)). 그래서 OIDC `code`·`state`가 Referer로 새지 않는다. 프록시 자신의 응답(오류 화면, 리디렉트)에는 이 머리글이 없다. 그 화면은 아무것도 불러오지 않고(`default-src 'none'`) 링크도 없다. |
| 3.4.6 | L2 | 모든 응답에 CSP frame-ancestors | C | 프록시·배포 | 충족 | 앱: 모든 응답에 `frame-ancestors 'none'`(3.4.3의 시험). Keycloak: openit과 master realm의 HTML 화면은 `frame-ancestors 'self'`와 `X-Frame-Options: SAMEORIGIN`이다(3.4.3의 Keycloak 시험). 계정·관리 화면이 틀(iframe)로 불러 쓰는 세 쪽(`login-status-iframe.html`, `3p-cookies/step1.html`, `step2.html`)은 Keycloak이 `frame-ancestors`와 `X-Frame-Options`를 빼고 보내므로, 프록시가 openit과 master realm의 이 세 경로(Keycloak이 함께 내주는 끝 `/` 표기 포함)에만 두 번째 정책 `Content-Security-Policy: frame-ancestors 'self'`를 더한다(`deploy/nginx/templates/default.conf.template`의 `map`, `deploy/nginx/auth.conf`, 두 리스너). 다른 realm은 없다. 브라우저는 두 정책을 모두 지킨다. 이 쪽을 틀로 여는 것은 같은 출처의 콘솔뿐이다(앱은 keycloak-js를 쓰지 않는다). 443의 openit과 8443의 master·openit에서 Keycloak의 정책은 그대로이고 이 정책이 더해진다(`deploy/test_content_policy::test_the_framed_pages_may_be_framed_by_their_own_origin_only`, `deploy/test_content_policy::test_every_spelling_of_a_framed_page_carries_the_policy`, `deploy/test_proxy::test_every_answer_carries_one_of_each_security_header` (통합)). nginx가 읽기 전에 거절한 요청(읽을 수 없는 요청 줄, 414, 너무 긴 머리글, 잘못된 Host)도 오류 로그에 접속 주소를 남기지 않는다(`deploy/test_proxy::test_a_request_nginx_cannot_read_leaves_nothing_in_the_log` (통합)). openit의 계정·관리 화면과 master 관리 화면은 이 정책에서도 세 엔진에서 거절 없이 동작하고, 틀로 연 쪽이 두 정책을 받았다(`deploy/test_content_policy::test_every_screen_works_under_the_policy`, `deploy/test_content_policy::test_the_master_login_and_console_work_under_the_policy` (통합)). CSP가 없는 응답(Keycloak의 JSON 등, 프록시 자신의 응답)에는 프록시가 `frame-ancestors 'none'`을 붙인다(`deploy/test_proxy::test_every_answer_carries_one_of_each_security_header` (통합)). |
| 3.5.1 | L1 | CORS 사전 요청에 기대지 않는 요청은 앱 자신에서 왔는지 검증(CSRF 방어) | A5 | 앱 5단계 | 충족 | 동기화 토큰: `interfaces/api/test_auth_dependencies::test_cookie_post_needs_csrf_bearer_does_not`, `interfaces/api/test_auth_dependencies::test_unsafe_methods_need_csrf`, `interfaces/api/test_account_routes::test_api_key_changes_need_csrf`, `interfaces/api/test_login_routes::test_logout_requires_csrf_and_works_for_revoked_user`. 다시 답하기의 쿠키 경로도 토큰을 요구하고, 없으면 아무것도 바꾸지 않는다(`interfaces/api/test_turns_api::test_revisit_on_the_web_mount_needs_the_csrf_header`). |
| 3.5.2 | L1 | 사전 요청에 기대는 경우 사전 요청 없이는 호출 못 하게 | A5 | 앱 5단계 | 충족 | `/api/v1`은 `Authorization` 머리글만 받아 사전 요청이 필요하고, CORS 허용이 없다(`interfaces/api/test_auth_dependencies::test_api_routes_take_bearer_only`). 쿠키 경로는 3.5.1의 토큰을 요구한다. |
| 3.5.3 | L1 | 민감 기능은 POST, PUT, PATCH, DELETE로 | A4 | 앱 4단계 | 충족 | 상태 변경은 POST·DELETE뿐이다(`interfaces/api/sessions.py`, `turns.py`, `account.py`, `login.py`의 logout). `GET /auth/login`·`/auth/callback`은 OIDC 리디렉트이고 `state`가 지킨다(`interfaces/api/test_login_routes::test_callback_state_mismatch_or_replay_is_400`). 다시 답하기도 POST다(`turns.py`의 `/{session_id}/revisit`). 쿠키 경로는 CSRF 토큰을 요구한다(`interfaces/api/test_turns_api::test_revisit_on_the_web_mount_needs_the_csrf_header`). |
| 3.5.4 | L2 | 서로 다른 앱은 다른 호스트명에 둔다 | C | 프록시·배포 | 충족 | 서비스 도메인은 앱만, 인증 도메인(`auth.<도메인>`)은 Keycloak만 연다. 프록시는 이름마다 server를 두고, 모르는 이름에는 TLS를 맺지 않거나 답하지 않는다(`deploy/test_proxy::test_a_name_of_no_server_gets_no_handshake`, `deploy/test_proxy::test_a_host_of_no_server_gets_no_answer`, `deploy/test_proxy::test_the_allowed_paths_reach_keycloak` (통합)). `KC_HOSTNAME`은 공개 `https://auth.<도메인>`이고 토큰의 발급자도 그 주소다(`deploy/test_compose_core::test_the_realm_holds_the_install_values_and_public_addresses` (통합)). (Q84) |
| 3.5.5 | L2 | postMessage는 출처 검증 | N/A | 앱 6단계 | 충족 | `window.postMessage`는 쓰지 않는다. 탭끼리의 알림(로그아웃, 만료, 활동)은 브라우저가 같은 출처로 묶는 `BroadcastChannel`이고, 받는 쪽은 정해진 꼴의 메시지만 처리한다(`web/src/sessionChannel.ts`, web `sessionEnd.test.tsx` "ignores what is not one of its messages"). |
| 3.7.1 | L2 | 지원되는 안전한 클라이언트 기술만 | A6 | 앱 6단계 | 충족 | 플러그인, Flash, Java 애플릿, 외부 CDN 없이 자체 정적 파일(HTML, CSS, ES 모듈)만 쓴다. 빌드 결과에 외부에서 불러오는 자원이 없다(CSP `default-src 'self'`, `browser/test_web_flow::test_a_patients_whole_visit` (통합)). |
| 3.7.2 | L2 | 다른 호스트로 자동 이동은 허용 목록에서만 | A5 | 앱 5단계 | 충족 | 앱의 리디렉트는 설정의 Keycloak 공개 주소와 내부 경로뿐이다: `interfaces/api/test_login_routes::test_next_rejects_external_targets`, `interfaces/api/test_login_routes::test_login_redirects_to_the_public_authorize_endpoint`. |

### V4 API and Web Service

| ID | 레벨 | 요약 | 조사 분류 | 맡는 곳 | 상태 | 근거 |
|---|---|---|---|---|---|---|
| 4.1.1 | L1 | 본문 있는 응답은 Content-Type과 charset | A4 | 앱 4단계 | 충족 | JSON `application/json`, 문제 상세 `application/problem+json`(`interfaces/api/test_rate_limit::test_retry_after_header`), SSE는 `text/event-stream; charset=utf-8`(`interfaces/api/test_turns_api::test_turn_stream_event_names_and_data`, charset은 FastAPI `EventSourceResponse` 실측). 화면의 HTML과 스크립트도 `charset=utf-8`이다(`interfaces/api/test_web_static::test_each_screen_path_answers_the_index`, `interfaces/api/test_web_static::test_an_asset_is_cached_for_good`). |
| 4.1.2 | L2 | HTTP→HTTPS 자동 이동은 사람용 엔드포인트만 | C | 프록시·배포 | 충족 | 80에서는 화면 주소(`/`, `/keys`, `/login-error`, `/sessions/*`, 계정 화면, openit 관리 화면)의 GET·HEAD만 308로 https에 보내고, 그 밖(`/api`, 앱의 인증 경로, 토큰 주소, POST 등)은 403으로 거절한다(`deploy/test_proxy::test_http_sends_a_screen_to_https`, `deploy/test_proxy::test_http_refuses_everything_else` (통합)). 예외 하나: 두 이름의 `/.well-known/acme-challenge/<토큰>`은 읽기 전용으로 붙인 ACME 폴더(`OPENIT_ACME_WEBROOT`)의 확인 파일을 GET·HEAD로 평문 그대로 내준다. 사람용 주소가 아니라 Let's Encrypt의 HTTP-01 확인이고(RFC 8555 8.3은 80번의 HTTP로 정한다), 파일은 비밀이 아닌 토큰뿐이다(`deploy/test_proxy::test_a_challenge_file_comes_back_on_port_80` (통합), 13.4.3). |
| 4.1.3 | L2 | 중간 계층이 붙인 헤더는 사용자가 덮어쓸 수 없음 | C | 프록시·배포 | 충족 | 프록시가 `X-Forwarded-For`, `-Proto`, `-Host`, `-Port`를 자기 값으로 덮어쓰고 `Forwarded`, `X-Real-IP`, `X-Forwarded-Prefix`, `X-Forwarded-Server`, `X-HTTP-Method-Override`를 비운다(`deploy/nginx/forwarded.conf`). 앱(`OPENIT_FORWARDED_ALLOW_IPS`)과 Keycloak(`KC_PROXY_TRUSTED_ADDRESSES`)은 프록시의 고정 주소가 보낸 머리글만 믿는다. client가 위조한 `X-Forwarded-For`는 Keycloak 이벤트에도 앱의 주소별 한도에도 쓰이지 않고, 안쪽의 다른 서비스가 Keycloak에 보낸 것도 무시된다(`deploy/test_proxy::test_the_client_cannot_name_its_own_address`, `deploy/test_proxy::test_the_app_limits_each_client_by_its_own_address`, `deploy/test_proxy::test_keycloak_believes_forwarded_headers_from_the_proxy_alone`, `deploy/test_proxy::test_the_app_believes_forwarded_headers_from_the_proxy_alone`, `deploy/test_compose_core::test_the_app_and_keycloak_are_told_the_proxys_fixed_address` (통합)). |
| 4.2.1 | L2 | HTTP 요청 밀반입 방지 | C | 프록시·배포 | 충족 | 앞단 nginx 1.30.8만 클라이언트 요청의 길이를 읽는다. 본문을 끝까지 받은 뒤(설정에 적은 `proxy_request_buffering on`, `client_max_body_size 64k`) 위쪽(uvicorn의 h11, Keycloak)에는 자기 틀로 보낸다: HTTP/1.1, `Content-Length` 하나, 클라이언트의 `Transfer-Encoding`과 트레일러는 없음. 위쪽과의 연결은 요청 사이에 다시 쓴다(`upstream`마다 `keepalive 16`, 앱 쪽은 uvicorn의 5초보다 짧은 `keepalive_timeout 4s`, `deploy/nginx/templates/default.conf.template`). 다시 쓰는 연결에서도 위쪽이 읽는 틀은 nginx의 것뿐이다. 이 설정은 `deploy/test_compose_static::test_every_proxied_location_reads_the_whole_body_first`, `deploy/test_compose_static::test_the_proxy_keeps_connections_to_the_services_by_its_own_settings`가 고정한다. 서비스 이름과 로그인 이름의 443, 127.0.0.1:8443에서: `Content-Length`와 `Transfer-Encoding: chunked`를 함께(두 순서), 다른 `Content-Length` 둘, 같은 값 두 번, `n, n`, `+n`, `Transfer-Encoding` 두 번, `identity`가 든 값과 `xchunked`, 탭 뒤의 `chunked`, 콜론 앞 공백, 접힌 줄, 잘못된 chunk 크기(`zz`, 음수, `0x`, 64비트 초과, 크기보다 긴 chunk, LF만의 줄 끝), HTTP/1.0의 `Transfer-Encoding`은 nginx가 직접 400이나 501로 답하고 연결을 닫는다(`deploy/test_proxy::test_a_request_of_unclear_length_is_refused_by_the_proxy`, `deploy/test_proxy::test_transfer_encoding_in_an_http_1_0_request_is_refused`). HTTP/2에서 DATA 길이가 `content-length`와 다르면 nginx가 400으로 답한다(`deploy/test_proxy::test_an_http_2_body_of_another_length_than_declared_is_refused`). 이 경우들에서 서비스의 네트워크 네임스페이스로 들어온 바이트를 보는 시험 컨테이너에는 그 요청도, 본문에 숨긴 요청도 오지 않았다. 시험마다 끝에 정상 요청이 보이는지로 감시가 살아 있음을 함께 확인한다. nginx가 읽는 chunked 본문(대문자, 앞뒤 공백, 확장, 크기 뒤 공백, 트레일러, 여러 chunk, 헤더보다 늦게 오는 본문)은 디코딩한 길이의 `Content-Length`로 다시 짜여 가고, 그 안의 요청은 본문으로만 도착한다(`deploy/test_proxy::test_a_chunked_body_reaches_the_service_with_nginxs_own_length`, `deploy/test_proxy::test_a_chunked_body_sent_after_the_headers_reaches_the_service_whole`, `deploy/test_proxy::test_an_http_2_body_reaches_the_service_as_http_1_1_with_its_length`). 선언한 길이 뒤의 바이트는 클라이언트의 다음 요청으로 nginx의 규칙을 그대로 받는다(`deploy/test_proxy::test_what_follows_a_body_is_a_request_of_the_clients_own` (통합)). HTTP를 읽지 않고 TCP만 넘기는 프록시와 `proxy_request_buffering off`로 약하게 한 설정(커밋하지 않음)에서는 이 시험들이 실패했다. |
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
| 6.1.1 | L1 | 무차별 대입, 크리덴셜 스터핑 방어(속도 제한, 자동화 방지, 적응형 대응)를 문서로 정의. 악의적 계정 잠금을 막는 방법 포함 | A5 | 앱 5단계 | 충족 | **on: 충족 / off(Docker Desktop): 예외**(ADR 0014, Q92). 방어는 부록 B에 문서로 있다: 비밀번호·OTP 무차별 대입은 Keycloak의 계정별 잠금, 크리덴셜 스터핑과 자동 가입은 on일 때 프록시의 주소별 제한(값 포함), API 경로는 앱의 한도. 악의적 계정 잠금은 잠금이 시간이 지나면 풀리고 관리자가 바로 풀 수 있는 것으로 줄인다. off에서는 여러 계정에 대한 대입과 자동 가입을 늦추는 것이 없다. (판정 R22, Q87 18) |
| 6.1.2 | L2 | 비밀번호에 쓰지 못하게 할 맥락 단어 목록을 문서로 정의 | B | 앱 5단계 | 충족 | 이 문서 부록 C. |
| 6.1.3 | L2 | 여러 인증 경로를 모두 문서화하고 강도를 같게 유지 | A5 | 앱 5단계 | 충족 | 이 문서 부록 D. |
| 6.2.1 | L1 | 비밀번호 최소 8자(15자 권장) | B | Keycloak 설정 | 충족 | `deploy/keycloak/openit-realm.json`의 `passwordPolicy` `length(15)`. `deploy/test_keycloak_realm::test_password_policy_rejects_short_and_blacklisted`(통합). |
| 6.2.2 | L1 | 사용자가 비밀번호를 바꿀 수 있음 | B | Keycloak 설정 | 충족 | 계정 화면의 비밀번호 변경(실측 K5, `deploy/test_keycloak_realm::test_password_change_goes_through_after_the_password` (통합)). 기본 역할에 `account`의 `manage-account`가 있다(`deploy/keycloak/openit-realm.json`). |
| 6.2.3 | L1 | 비밀번호 변경에 현재와 새 비밀번호 필요 | B | Keycloak 설정 | 충족 | 필수 동작 `UPDATE_PASSWORD`의 `max_auth_age=0`: 계정 화면에서 비밀번호를 바꾸려면 현재 비밀번호를 다시 넣은 뒤 새 비밀번호를 넣는다(`deploy/test_keycloak_realm::test_credential_change_asks_for_the_password_again`, `deploy/test_keycloak_realm::test_password_change_goes_through_after_the_password` (통합); 시험은 로그인 2초 뒤). 계정 REST API로는 비밀번호를 바꾸거나 지울 수 없다(`deploy/test_keycloak_realm::test_account_rest_removes_otp_without_reauthentication` (통합)). |
| 6.2.4 | L1 | 가입과 변경 시 상위 3000개 흔한 비밀번호 대조 | B | Keycloak 설정 | 충족 | 넘김: 운영 차단 목록은 운영자가 넣는 파일이다(`OPENIT_PASSWORD_LIST`, 설계 §15.15). 바깥 목록은 저장소에 넣지 않는다(요구사항 §14). 정책 `passwordBlacklist`가 그 파일로 가입과 변경 때 대조하고(시험용 목록으로 `deploy/test_keycloak_realm::test_password_policy_rejects_short_and_blacklisted` (통합)), 묶음은 파일이 없거나 읽을 수 없거나 비어 있으면 Keycloak을 시작하지 않는다(`deploy/test_compose_core::test_keycloak_does_not_start_without_a_password_list` (통합)). 이 검사는 시작할 때만 한다. 운영 목록을 만드는 절차는 설치 문서 9절이다: 공개된 흔한 비밀번호 목록에서 정책에 맞는(15자 이상) 상위 3,000개 이상(9.1절), 만드는 명령과 `wc -l`로 개수 확인(9.2절), Bloom 필터의 거짓 거절 확인(9.3절). 이 절차는 시험하지 않았고, 목록의 줄 수는 묶음이 확인하지 않는다. 저장소의 `deploy/keycloak/openit-common-passwords.txt`는 시험용 5줄이고 묶음은 그것으로도 시작한다(바로 볼 틈). |
| 6.2.5 | L1 | 문자 구성 규칙 금지 | B | Keycloak 설정 | 충족 | `deploy/keycloak/openit-realm.json`의 `passwordPolicy`에 문자 구성 규칙이 없다. |
| 6.2.6 | L1 | 비밀번호 입력란 type=password | B | Keycloak 설정 | 충족 | Keycloak 로그인 화면의 입력란은 `type=password`(실측 K3). |
| 6.2.7 | L1 | 붙여넣기와 비밀번호 관리자 허용 | B | Keycloak 설정 | 충족 | 입력란에 `autocomplete=current-password`가 있고 붙여넣기를 막는 코드가 없다(실측 K3). 테마를 바꾸지 않는다. |
| 6.2.8 | L1 | 비밀번호를 받은 그대로 검증 | B | Keycloak 설정 | 충족 | 대소문자, 앞뒤 공백, 길이를 바꾼 값은 거절한다(실측 K4). |
| 6.2.9 | L2 | 64자 이상 허용 | B | Keycloak 설정 | 충족 | 129자 비밀번호 설정과 로그인(실측 K4). `maxLength` 정책이 없다. |
| 6.2.10 | L2 | 주기적 변경 강제 금지 | B | Keycloak 설정 | 충족 | `deploy/keycloak/openit-realm.json`의 `passwordPolicy`에 만료 정책(`forceExpiredPasswordChange`)이 없다. |
| 6.2.11 | L2 | 맥락 단어 목록으로 쉬운 비밀번호 차단 | B | Keycloak 설정 | 충족 | 넘김: 6.2.4와 같은 파일과 정책이다. 부록 C의 낱말(설치처의 기관 이름과 두 도메인 포함)을 15자 이상이 되는 변형으로 운영 목록에 넣는 절차는 설치 문서 9.1~9.2절이다(시험하지 않음). 15자보다 짧은 낱말 자체는 길이 규칙이 막고(6.2.1), 아이디와 같은 비밀번호는 `notUsername`이 막는다. |
| 6.2.12 | L2 | 가입과 변경 시 유출된 비밀번호 대조 | B | Keycloak 설정 | 충족 | 넘김: 6.2.4와 같은 파일과 정책이다. 오프라인으로 받은 유출 비밀번호 목록(평문)에서 15자 이상인 것을 운영 목록에 합치는 절차는 설치 문서 9.1~9.2절이다(시험하지 않음). 외부 조회 서비스는 쓰지 않는다(요구사항 §9, Q9). 해시만 배포되는 목록은 Keycloak이 평문으로 대조하므로 쓸 수 없다. |
| 6.3.1 | L1 | 크리덴셜 스터핑과 무차별 대입 방어를 문서대로 구현 | B | Keycloak 설정 | 충족 | **on: 충족 / off(Docker Desktop): 예외**(ADR 0014, Q92). 무차별 대입은 `bruteForceProtected`, `failureFactor` 5로 막는다(`deploy/test_keycloak_realm::test_brute_force_locks_after_five` (통합)). 크리덴셜 스터핑은 on일 때 프록시가 로그인·OTP 제출과 가입을 주소별로 함께 세고, 토큰 주소와 client 자격 증명을 받는 주소(`revoke`, `ext/ciba/auth`, `ext/par/request`, `auth/device`)를 따로 함께 센다. 같은 주소의 다른 표기도 같이 센다(`deploy/test_proxy::test_on_limits_login_registration_and_token_by_address` (통합)). 그래서 API 키 secret 시도도 주소별로 막힌다. 서버 자신의 8443에는 주소별 제한이 없다. master realm에도 openit realm과 같은 계정별 잠금이 걸리고, 설치와 갱신마다 다시 건다(`deploy/test_realm_apply::test_a_master_user_is_locked_out_after_the_failures_the_file_allows`, `deploy/test_realm_apply::test_an_update_puts_master_lockout_back` (통합)). off에서는 계정별 잠금만 남는다. (판정 R22, Q87 18) |
| 6.3.2 | L1 | 기본 계정(root, admin, sa 등) 없음 또는 비활성 | B | Keycloak 설정 | 충족 | 사람 bootstrap 관리자를 만들지 않는다. Keycloak은 첫 시작 때 master realm의 서비스 계정 client `openit-config` 하나만 만들고(비밀은 필수 설치 값 `OPENIT_KEYCLOAK_CONFIG_SECRET`), realm 적용이 그것으로 로그인한다([ADR 0015](../adr/0015-realm-by-config-cli-and-master-on-loopback.md)). 설치한 master realm에는 사용자가 없다(`deploy/test_realm_apply::test_the_realm_needs_no_keycloak_import` (통합)). 비밀이 비면 아무것도 시작하지 않는다(`deploy/test_compose_core::test_compose_refuses_a_missing_install_value` (통합)). client 이름은 기본값이 아니고, 비밀은 설치 때 난수로 만든다(견본 `deploy/openit.env.example`의 안내. 난수인지는 묶음이 확인하지 않는다). openit realm의 사용자는 `openit-backend` 서비스 계정뿐이다(`deploy/keycloak/openit-realm.json`). 사람 master 관리자가 필요하면 `kc.sh bootstrap-admin user`로 만들고, 서버 자신의 8443에서만 쓰고, 다 쓰면 지운다(운영 절차서 6.3절, 시험하지 않음). 그 계정에는 OTP가 없고, master에는 계정별 잠금이 걸린다(`deploy/test_realm_apply::test_a_master_user_is_locked_out_after_the_failures_the_file_allows` (통합)). |
| 6.3.3 | L2 | 다중 인증 또는 단일 인증 수단 조합 필수(L3는 하드웨어 요소) | B | Keycloak 설정 | 예외 | 환자 OTP는 선택(Q16, Q71). 근거와 보완 통제는 [ADR 0010](../adr/0010-asvs-6-3-3-optional-otp.md). |
| 6.3.4 | L2 | 다중 인증 경로에 문서에 없는 경로가 없고 강도 일관 | A5 | 앱 5단계 | 충족 | **관리자 승격의 틈은 절차로 충족(운영 절차서 6.1절).** 넘김: 문서에 없는 경로는 없다(부록 D). 앱에는 자체 로그인이 없고, realm 파일의 어느 client도 password grant를 열지 않으며(`deploy/test_keycloak_realm::test_admin_needs_totp_setup`), `account` client는 로그인을 받지 않는다(`deploy/test_keycloak_realm::test_account_client_cannot_start_a_login` (통합)). 관리 화면은 SSO 세션을 쓰지 않는 전용 흐름이라, 로그인해 있던 사람이 관리자가 되어도 비밀번호와 OTP(없으면 설정)를 거친다(Q87 16: `deploy/test_keycloak_realm::test_admin_console_flow_has_no_cookie_step`, `deploy/test_keycloak_realm::test_admin_granted_during_a_session_logs_in_again_and_sets_up_otp`, `deploy/test_keycloak_realm::test_admin_with_a_session_enters_password_and_code_at_the_console` (통합)). master realm에는 사람 관리자가 없고 설치 단계의 서비스 계정 client(비밀 하나)만 있으며, 서버 자신의 8443에서만 닿는다(Q94, 6.3.2). API 키는 기계 자격 증명이라 OTP가 적용되지 않는다(부록 D). 관리자 권한을 받기 전에 관리 화면에 비밀번호만으로 로그인해 받은 토큰은 권한을 받은 뒤 관리 권한으로 통하므로(실측 K23), 관리자는 첫 관리자부터 새 전용 계정이다(Q87 16). 첫 관리자는 명령 하나가 새 계정으로 만들고 `openit-admins`, 필수 동작 비밀번호 변경과 OTP 설정을 요청 하나로 함께 건다. 있는 아이디는 거절하므로 환자 계정이 관리자가 되지 않는다(`deploy/test_first_admin::test_a_username_that_is_taken_is_refused`, `deploy/test_first_admin::test_the_command_makes_a_new_admin_who_must_set_a_password_and_otp`, `deploy/test_first_admin::test_the_first_login_sets_a_password_and_otp_and_the_console_works` (통합), 설치 문서 6절). 그다음 관리자도 첫 로그인 전에 그룹에 넣는 새 계정이고, 있던 계정에 권한을 준 일이 있으면 바로 그 사용자의 세션을 모두 끝낸다(운영 절차서 6.1~6.2절, 사람이 따르는 절차). 사람 master 관리자는 고칠 일이 있을 때만 `kc.sh bootstrap-admin user`로 만들어 서버 자신의 8443에서만 쓰고, 다 쓰면 지운다(운영 절차서 6.3절, 시험하지 않음). 이 계정에는 OTP가 없다. 그 경로의 강도는 OTP 대신 서버 접근(Q94, ADR 0006)과 master의 계정별 잠금이다(`deploy/test_realm_apply::test_a_master_user_is_locked_out_after_the_failures_the_file_allows`, `deploy/test_realm_apply::test_an_update_puts_master_lockout_back` (통합)). (판정 R24) |
| 6.4.1 | L1 | 시스템이 만든 초기 비밀번호는 무작위, 정책 준수, 짧은 시간 또는 첫 사용 뒤 만료 | B | Keycloak 설정 | 예외 | 임시 비밀번호는 관리자가 정하고(Q42) 다음 로그인 때 반드시 바꾼다(`deploy/test_keycloak_realm::test_admin_can_grant_revoke_unlock_and_set_temporary_password`, `deploy/test_keycloak_realm::test_temporary_password_is_changed_during_the_login`, 통합). 만료 시각은 없다. 남은 위험은 ADR 0010(Q85). 무작위 값과 직접 전달은 운영 절차서 5.3절이다(시험하지 않음). 첫 관리자의 임시 비밀번호는 명령이 무작위로 만들고(영문자와 숫자 24자) 첫 로그인 때 바꾸게 한다(`deploy/test_first_admin::test_the_command_makes_a_new_admin_who_must_set_a_password_and_otp` (통합), 설치 문서 6절). |
| 6.4.2 | L1 | 비밀번호 힌트, 지식 기반 질문 없음 | B | Keycloak 설정 | 충족 | Keycloak에는 비밀번호 힌트와 지식 질문이 없다. 가입 화면은 아이디와 비밀번호만 받는다(`deploy/test_keycloak_realm::test_username_password_signup_can_log_in`, 통합). |
| 6.4.3 | L2 | 분실 비밀번호 재설정이 MFA를 우회하지 않음 | B | Keycloak 설정 | 충족 | `deploy/keycloak/openit-realm.json`의 `resetPasswordAllowed` false. 임시 비밀번호로 들어와도 OTP를 설정한 사람에게는 OTP를 먼저 묻는다(실측 K6, 흐름 `openit browser optional OTP`). |
| 6.4.4 | L2 | MFA 요소 분실 시 등록 때와 같은 수준의 신원 확인 | B | Keycloak 설정 | 충족 | 넘김: OTP를 잃은 사람의 OTP를 지우기 전에 본인을 확인하는 것은 사람이 하는 운영 절차다. 운영 절차서 5.3절: 가입 때 받는 것이 아이디와 비밀번호뿐이므로(Q16), 설치처가 정한 방법(예: 기관 창구에서 직접)으로 계정 주인인지 확인한 뒤 관리 화면에서 OTP를 지우고 그 사용자의 세션을 모두 끝낸다(시험하지 않음). 다시 인증하지 않는 계정 REST API의 OTP 삭제는 프록시가 막고(`deploy/test_proxy::test_no_spelling_of_the_account_credential_delete_gets_through` (통합)), 비밀번호 재설정으로 OTP를 건너뛰지 못한다(6.4.3). |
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
| 7.4.2 | L1 | 계정 비활성, 삭제 시 모든 세션 종료 | A5 | 앱 5단계 | 예외 | 넘김: 비활성·삭제한 계정은 바로 거절된다(`adapters/keycloak/test_provider::test_disable_user_makes_tokens_inactive` (통합), `application/test_auth::test_bearer_paths`; 앱 세션 행은 비활성 상태의 다음 요청 때 지운다, `application/test_auth::test_session_paths`). 삭제는 Keycloak 세션을 끝내지만, 비활성화는 SSO 세션을 남겨 다시 켜면 되살아난다(`deploy/test_keycloak_realm::test_disabling_keeps_the_sso_session_and_deleting_ends_it` (통합)). 자동 종료를 만들지 않는 것은 사용자 수용 2026-11-29(Q87, 19)이다. 남은 위험: 끈 계정을 그 세션의 비활동 한도(30분) 안에, 세션을 끝내지 않고 다시 켜면 그 세션이 되살아난다. 보완은 계정을 끈 다음, 그리고 다시 켜거나 승인하기 전에 그 사용자의 "Logout all sessions"를 하는 절차다(운영 절차서 5.1절 3단계, 5.2절). 삭제한 환자의 키는 정리 작업이 지운다(`application/test_api_keys::test_cleanup_removes_ownerless_rows_and_keeps_rowless_clients`). (판정 R24) |
| 7.4.3 | L2 | 인증 요소 변경 뒤 다른 세션 종료 선택지 제공 | B | Keycloak 설정 | 예외 | 비밀번호 변경과 OTP 설정 화면에는 '다른 세션 로그아웃'이 있다(실측 K5). OTP를 지우는 확인 화면에는 없다(실측 K5). 그때 환자는 계정 화면에서 세션을 끝낼 수 있다(`deploy/test_keycloak_realm::test_user_can_end_sessions_in_the_account_console` (통합)). Keycloak 26.8.2의 화면은 고치지 않는다(판정 R22). 사용자 수용 2026-11-29(Q87, 3). API 키 화면이 "기기 목록에서 로그아웃하세요"를 안내한다(web `pages/KeysPage.test.tsx`). |
| 7.4.4 | L2 | 인증이 필요한 모든 화면에 로그아웃이 눈에 잘 띔 | A6 | 앱 6단계 | 충족 | 로그인한 모든 화면의 머리에 로그아웃이 있고(web `pages/Shell.test.tsx`), 승인 대기 화면에도 있다. 세 브라우저에서 로그아웃까지 확인한다(`browser/test_web_flow::test_a_patients_whole_visit` (통합), `test_everything_works_with_the_keyboard_alone` (통합)). |
| 7.4.5 | L2 | 관리자가 개별, 전체 사용자 세션 종료 가능 | B | Keycloak 설정 | 충족 | 관리자가 사용자 하나와 realm 전체의 세션을 끝낸다(실측 K14). 앱 세션은 다음 요청의 introspection에서 끊긴다(`application/test_auth::test_session_paths`). |
| 7.5.1 | L2 | 인증에 영향을 주는 계정 속성 변경 전 완전 재인증 | B | Keycloak 설정 | 충족 | `UPDATE_PASSWORD`, `CONFIGURE_TOTP`, `delete_credential`의 `max_auth_age=0`으로 계정 화면은 다시 인증하게 한다(`deploy/test_keycloak_realm::test_credential_change_asks_for_the_password_again`, `deploy/test_keycloak_realm::test_removing_a_credential_asks_for_the_password_again` (통합)). 이메일·전화는 사용자가 고칠 수 없다(user profile). Keycloak 계정 REST API는 재인증 없이 OTP를 지우지만(`deploy/test_keycloak_realm::test_account_rest_removes_otp_without_reauthentication` (통합)), 프록시가 `/realms/<realm>/account/` 아래의 `credentials`(앞에 버전 칸 하나까지)에 대한 `DELETE`를 443과 8443에서 403으로 막는다. 네 경로(`credentials/{id}`, `v1alpha1/credentials/{id}`, 끝 `/` 유무), 다른 버전 칸, 인코딩·`.`·`..`·겹친 `/` 표기가 모두 막히고, `;`와 제어 문자가 든 표기는 400이다. 같은 요청을 안쪽에서 보내면 OTP가 지워져, 막은 것이 프록시임을 확인한다(`deploy/test_proxy::test_no_spelling_of_the_account_credential_delete_gets_through` (통합), 판정 R23의 출시 관문). 계정 화면의 다른 `DELETE`(다른 기기 로그아웃)는 된다(`deploy/test_proxy::test_other_deletes_of_the_account_console_still_work` (통합)). Keycloak을 올릴 때 새 버전 칸 이름을 확인한다. 6단계 결정: API 키 발급은 최근 로그인을 요구한다(`interfaces/api/test_account_routes::test_issue_needs_a_recent_login`, web `pages/KeysPage.test.tsx`). |
| 7.5.2 | L2 | 사용자가 활성 세션 목록을 보고 종료 | B | Keycloak 설정 | 예외 | 계정 화면의 Device activity에서 세션을 보고 끝낸다. 끝낼 때 다시 인증하게 하지 않는다: 로그인 때의 토큰만으로 끝난다(`deploy/test_keycloak_realm::test_user_can_end_sessions_in_the_account_console` (통합)). Keycloak 기본 기능을 고치거나 확장하지 않는다(판정 R22). 사용자 수용 2026-11-29(Q87, 4). |
| 7.6.1 | L2 | RP와 IdP 사이 세션 수명, 종료가 문서대로 동작 | A5 | 앱 5단계 | 충족 | 앱 최대 12시간과 SSO max 12시간이 같고, refresh가 거절되면 앱 세션을 끝낸다. refresh 토큰은 회전하며 앱은 세션마다 한 번에 하나만 갱신한다(10.4.5). `adapters/keycloak/test_provider::test_refresh_and_end_session`(통합), `application/test_auth::test_session_paths`. 부록 E. |
| 7.6.2 | L2 | 세션 생성에는 사용자 동의나 명시적 동작 필요 | A5 | 앱 5단계 | 충족 | 앱 세션은 `/auth/callback`에서만 만든다. `GET /auth/login`은 `prompt=login`을 보내고, 콜백은 ID 토큰의 `auth_time`이 이 로그인을 시작한 때(시계 오차 5초, Q87 20)보다 앞서거나 없으면 거절한다. 그래서 SSO 세션만으로는, 주소에서 `prompt`를 빼도, 앱 세션이 생기지 않는다(`interfaces/api/test_login_routes::test_login_asks_keycloak_to_authenticate_again`, `interfaces/api/test_login_routes::test_authentication_from_before_the_login_is_refused`, `e2e/test_login_flow::test_login_asks_for_the_password_though_the_sso_session_lives` (통합), `e2e/test_login_flow::test_login_with_prompt_taken_out_is_refused` (통합)). 남는 것: 비밀번호를 넣은 지 5초 안의 로그인은 그 인증을 받아들인다. |

### V8 Authorization

| ID | 레벨 | 요약 | 조사 분류 | 맡는 곳 | 상태 | 근거 |
|---|---|---|---|---|---|---|
| 8.1.1 | L1 | 기능, 데이터별 접근 제한 규칙을 문서로 정의 | A5 | 앱 5단계 | 충족 | 이 문서 부록 F. |
| 8.1.2 | L2 | 필드 수준 접근 규칙을 문서로 정의 | A5 | 앱 5단계 | 충족 | 이 문서 부록 F. |
| 8.2.1 | L1 | 기능 수준 접근은 명시적 권한이 있는 소비자만 | A5 | 앱 5단계 | 충족 | 권한 행렬: `interfaces/api/test_authorization_matrix::test_every_protected_route_has_a_row`, `interfaces/api/test_authorization_matrix::test_authorization_matrix`, `e2e/test_login_flow::test_authorization_matrix`(통합). 다시 답하기는 두 경로(`/api/v1/sessions/{session_id}/revisit`, `/account/sessions/{session_id}/revisit`) 모두 행렬에 행이 있다(`tests/support/authorization_matrix.py`). |
| 8.2.2 | L1 | 데이터 수준 접근 통제(IDOR, BOLA 방지) | A4 | 앱 4단계 | 충족 | 행렬의 '남의 환자' 열은 404다(위 시험). `application/test_sessions::test_foreign_session_not_found`, `application/test_api_keys::test_revoke_foreign_is_not_found`. 다시 답하기도 남의 문진이면 404이고 잠금을 잡지 않는다(`interfaces/api/test_turns_api::test_revisit_of_another_patients_session_is_404`, `application/test_turns::test_begin_revisit_unknown_or_foreign_is_not_found`). |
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
| 10.4.11 | L2 | 클라이언트에는 필요한 scope만 | B | Keycloak 설정 | 충족 | API 키 client의 범위는 `openit-backend-audience` 하나이고 `fullScopeAllowed`가 거짓이다(`adapters/keycloak/test_provider::test_key_client_create_use_delete` (통합)). `openit-web`은 `fullScopeAllowed`를 끄고 realm 역할 `patient`만 연결했다. 웹 토큰은 `aud`가 `openit-backend`뿐이고 역할은 `patient`뿐이며, 계정 API는 그 토큰을 401로 거절한다(`deploy/test_keycloak_realm::test_web_token_carries_the_patient_role_and_nothing_else`, `deploy/test_keycloak_realm::test_account_api_rejects_the_web_token` (통합)). `openit-backend`의 토큰에는 그 서비스 계정의 `realm-management` 권한만 있다. client 범위는 셋 다 쓰는 것만이다(`deploy/test_keycloak_realm::test_our_clients_have_only_the_scopes_they_need` (통합)). `openit-backend`에는 realm 파일이 정하지 않은 Keycloak 내장 `service_account` 범위도 있다. config-cli가 Admin API로 client를 만들 때 Keycloak이 서비스 계정 client에 붙이는 것이고, client ID와 호출한 쪽의 호스트·주소를 이 client 자신의 토큰에 넣을 뿐 역할은 없다(같은 시험). Keycloak 내장 client의 범위는 기본 그대로다: `account-console`은 `manage-account`, `view-groups`뿐이고, `security-admin-console`은 full scope이지만 토큰에 역할을 담지 않으며(`deploy/test_keycloak_realm::test_admin_can_grant_revoke_unlock_and_set_temporary_password`) 관리 화면은 로그인한 관리자의 권한으로 일한다. (Q87 14) |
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
| 11.1.1 | L2 | 암호 키 관리 정책과 수명 주기를 문서로 정의 | A5 | 앱 5단계 | 충족 | 넘김: 정책과 목록은 부록 G다. DB 비밀번호는 서비스마다 나눴다: 앱과 Keycloak의 계정은 각자의 DB만 열고 superuser가 아니다(`deploy/test_compose_core::test_each_database_account_opens_its_own_database_only` (통합)). 비밀마다 받는 서비스가 정해져 있다(`deploy/test_compose_core::test_each_service_gets_only_its_own_secrets` (통합), 부록 G). 교체 절차는 운영 절차서 4절이다: 1년마다와 유출이 의심될 때 바꾼다. 첫 시작에만 들어가는 넷(DB 비밀번호 셋, Keycloak 서비스 계정 비밀)은 먼저 PostgreSQL(psql의 `\password`)이나 Keycloak(client `openit-config`가 새 비밀을 만든다)에서 바꾸고 `.env`를 고친 뒤 바로 갱신한다. 나머지는 `.env`와 갱신 명령이고, 교체 때와 의심될 때 관리 이벤트의 client 변경을 본다. 이 절차는 시험하지 않았다. (판정 R24) |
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
| 12.1.1 | L1 | TLS 1.2, 1.3만, 최신 선호 | C | 프록시·배포 | 충족 | 프록시의 443과 8443은 TLS 1.2와 1.3만 받고(`ssl_protocols`) 1.1은 거절한다(`deploy/test_proxy::test_tls_is_1_2_or_1_3_with_forward_secret_aead` (통합)). |
| 12.1.2 | L2 | 권장 암호 스위트만 | C | 프록시·배포 | 충족 | TLS 1.2는 ECDHE와 AEAD(AES-GCM, ChaCha20-Poly1305) 스위트만 쓰고(`ssl_ciphers`) CBC 스위트는 거절한다. TLS 1.3은 OpenSSL의 기본 스위트(모두 AEAD)다. 세션 티켓은 끈다(`deploy/test_proxy::test_tls_is_1_2_or_1_3_with_forward_secret_aead` (통합), `deploy/nginx/templates/default.conf.template`). |
| 12.1.3 | L2 | mTLS 클라이언트 인증서 신뢰 검증 | N/A | 해당 없음 | 해당 없음 | mTLS를 쓰지 않는다. |
| 12.2.1 | L1 | 외부 연결은 모두 TLS, 폴백 없음 | C | 프록시·배포 | 충족 | 바깥에 열린 포트는 프록시의 443(TLS)과 80뿐이고, 80은 화면 주소를 https로 보내거나 거절한다(4.1.2). 예외로 80은 읽기 전용 ACME 폴더의 확인 파일도 평문으로 내준다. HTTP-01 확인은 HTTP로만 되고, 그 파일에는 비밀도 사용자 데이터도 없다(`deploy/test_proxy::test_a_challenge_file_comes_back_on_port_80` (통합), 4.1.2). 모르는 이름에는 TLS를 맺지 않는다(`deploy/test_compose_core::test_only_the_proxy_publishes_and_only_it_leads_outside`, `deploy/test_proxy::test_tls_is_1_2_or_1_3_with_forward_secret_aead`, `deploy/test_proxy::test_http_refuses_everything_else`, `deploy/test_proxy::test_a_name_of_no_server_gets_no_handshake` (통합)). HSTS는 3.4.1. 가중치 내려받기도 TLS다(12.3.1). |
| 12.2.2 | L1 | 외부 서비스는 공인 TLS 인증서 | C | 프록시·배포 | 충족 | 묶음은 운영자의 인증서와 키 파일을 그대로 쓴다(필수 `OPENIT_TLS_DIR`의 `tls.crt`, `tls.key`). 공인 CA가 낸 것인지는 묶음이 확인하지 않는다. 설치 문서 2.2절이 공인 인증 기관의 인증서, 두 이름을 모두 담은 인증서 하나, 중간 인증서까지 든 PEM과 Let's Encrypt로 받는 세 단계(certbot 설치, `deploy/new-env.sh prod`, 그 명령이 보여 주는 `certbot certonly --webroot` 줄)를 적는다. 프록시의 80번은 `OPENIT_ACME_WEBROOT`의 확인 파일만 내주고, 갱신은 서버의 certbot 예약 실행과 deploy hook `deploy/tls-renewed.sh`가 두 파일을 바꿔 넣고 `nginx -s reload`로 반영한다. 프록시는 멈추지도 다시 만들어지지도 않는다(ADR 0019). Let's Encrypt의 시험 서버(Pebble)로 80번을 지나는 발급, 반영, 강제 갱신을 같은 프록시 컨테이너에서 시험했다(`tests/deploy/test_tls_issuance.py`). 실제 Let's Encrypt와 서버의 예약 실행은 시험하지 않았고, 운영 절차서 1.1절이 `sudo certbot renew --dry-run`과 만료일을 보는 명령을 적는다. 자동 갱신은 일반 리눅스에서만 약속하고, Docker Desktop에서는 손으로 갱신한다. |
| 12.3.1 | L2 | 앱의 모든 입출력 연결은 TLS(DB, 미들웨어 포함) | C | 프록시·배포 | 예외 | 같은 서버 안 연결(app↔PostgreSQL, Keycloak, vLLM)은 TLS 없이 둔다(요구사항 §10, Q23). 묶음에서 서버 밖으로 나가는 연결은 가중치 내려받기 하나이고(서버의 certbot이 Let's Encrypt에 가는 TLS 연결은 묶음 밖이다, 부록 H), `models-fetch`의 `huggingface_hub`가 인증서를 검증하는 HTTPS로 받는다(`deploy/models/fetch.py`; 공개 저장소에서 받는 `deploy/test_models::test_fetch_downloads_the_two_folders_once` (통합)). |
| 12.3.2 | L2 | TLS 클라이언트는 서버 인증서를 검증 | A4 | 앱 4단계 | 충족 | TLS 확인을 끄는 설정(`verify=False`)이 `src/`에 없다(grep). httpx와 openai SDK의 기본값을 쓴다. |
| 12.3.3 | L2 | 내부 HTTP 서비스 사이도 TLS | C | 프록시·배포 | 예외 | Q23: 같은 서버 안 HTTP는 TLS 없음. 그 연결은 바깥으로 나가지 않는 내부망(`internal`, `edge`)에만 있고, 호스트 포트는 프록시만 연다(`deploy/test_compose_core::test_only_the_proxy_publishes_and_only_it_leads_outside` (통합)). |
| 12.3.4 | L2 | 내부 TLS는 신뢰된 인증서 | C | 해당 없음 | 해당 없음 | 내부 TLS를 쓰지 않는다(Q23). |

### V13 Configuration

| ID | 레벨 | 요약 | 조사 분류 | 맡는 곳 | 상태 | 근거 |
|---|---|---|---|---|---|---|
| 13.1.1 | L2 | 모든 통신 요구를 문서화(외부 서비스 포함) | A5 | 앱 5단계 | 충족 | 이 문서 부록 H. |
| 13.2.1 | L2 | 백엔드 구성요소 사이 통신은 인증(서비스 계정, 단기 토큰, 인증서). 불변 비밀번호 금지 | C | 프록시·배포 | 예외 | Q23(설계 §15.12): PostgreSQL은 서비스별 비밀번호, Keycloak은 client secret, vLLM은 고정 키다. vLLM은 `VLLM_API_KEY`(`--api-key`)를 받고 앱은 `OPENIT_VLLM_API_KEY`로 같은 값을 보낸다. 앱이 그 키를 보내는 것은 키 없이는 401인 가짜 모델 서버로 시험하고(`deploy/test_compose_core::test_the_model_servers_want_the_key` (통합)), 모델 서버의 준비 확인은 키를 붙인 `/v1/models`다(`deploy/test_models::test_a_model_server_is_healthy_only_when_its_models_answer_to_the_key` (통합)). 진짜 vLLM 0.34.0은 키가 없거나 틀린 `/v1` 요청을 401로 거절했다(2026-11-30 GPU 서버, `docs/research/gpu-real-model-e2e.md`). 모두 같은 서버 안이다. 원문은 바뀌지 않는 비밀번호와 API 키도 막으므로 셋 다 이 예외에 든다. 사용자 수용 2026-11-29(Q87, 12). vLLM 포트는 내부망에만 있다(13.2.4). 키는 vLLM의 `/v1` 등 일부 경로만 지킨다. |
| 13.2.2 | L2 | 백엔드 통신 계정은 최소 권한 | C | 프록시·배포 | 충족 | DB: 앱과 Keycloak은 각자 계정으로 자기 DB만 열고, 두 계정 모두 superuser, 역할 생성, DB 생성 권한이 없다(`deploy/test_compose_core::test_each_database_account_opens_its_own_database_only` (통합)). Keycloak: `openit-backend`는 역할을 주지 못한다(`deploy/test_keycloak_realm::test_tokens_carry_backend_audience`). `manage-clients`의 폭은 ADR 0010에 있고 사용자 수용 2026-11-29(Q87, 17)이다. 설치 단계(`keycloak-config`, `keycloak-master`)가 쓰는 master의 서비스 계정 `openit-config`는 master realm 전체 관리 권한을 갖는다: realm을 만들고 고치는 데 필요하고, 앱은 갖지 않으며, master는 밖에서 닿지 않는다([ADR 0015](../adr/0015-realm-by-config-cli-and-master-on-loopback.md)). 비밀 관리는 13.3.x. |
| 13.2.3 | L2 | 서비스 인증에 기본 자격 증명 금지 | C | 프록시·배포 | 충족 | 비밀(DB 비밀번호 셋, client secret 둘, 세션 비밀, Keycloak 서비스 계정 비밀, vLLM 키)은 모두 기본값이 없는 필수 설치 값이고, 비거나 없으면 compose가 아무것도 만들지 않는다(`deploy/test_compose_core::test_compose_refuses_a_missing_install_value` (통합), 판정 R7). 견본에는 값이 없다(`deploy/test_compose_static::test_the_sample_names_every_variable_compose_reads`). client secret에 `${`가 남지 않고, 값이 없으면 realm 적용이 멈춘다(`deploy/test_realm_apply::test_secrets_are_the_given_values_and_no_placeholder_is_left`, `deploy/test_realm_apply::test_an_unset_install_value_stops_the_apply` (통합)). 앱도 빈 비밀값을 거절한다(`interfaces/test_settings::test_empty_secret_is_invalid`, `interfaces/test_settings::test_keycloak_and_session_values_are_required`). |
| 13.2.4 | L2 | 통신 허용 외부 자원 목록 | C | 프록시·배포 | 충족 | 허용 목록은 부록 H와 부록 M이다. 바깥으로 나가는 서비스는 `models-fetch` 하나이고 목적지는 Hugging Face 하나다(가중치 내려받기). 앱, Keycloak, PostgreSQL, vLLM, 설치 일회성은 바깥 통신이 없는 망(`internal: true`)에만 있다. 프록시는 바깥 망에 있지만 앱과 Keycloak에만 요청을 보낸다(설정의 `upstream` 둘). `models-fetch`만 바깥 망과 HF 토큰을 갖는다(`deploy/test_compose_core::test_only_the_proxy_publishes_and_only_it_leads_outside`, `deploy/test_models::test_only_models_fetch_reaches_hugging_face_and_holds_the_token` (통합)). 앱에는 HTTP 프록시 변수가 없다(`deploy/test_compose_core::test_the_app_is_not_root_and_has_no_proxy_settings` (통합)). vLLM은 `HF_HUB_OFFLINE=1`, `VLLM_NO_USAGE_STATS=1`이고 `models-fetch`는 `HF_HUB_DISABLE_TELEMETRY=1`이다. 남은 위험: `models-fetch`의 망은 목적지를 가리지 않는다. Hugging Face로만 간다는 것은 스크립트(`deploy/models/fetch.py`)의 동작이다. |
| 13.2.5 | L2 | 서버가 요청을 보낼 수 있는 곳의 허용 목록 | C | 프록시·배포 | 충족 | 13.2.4와 같다. 사용자가 준 주소로 서버가 요청하는 일은 없다(부록 H). |
| 13.3.1 | L2 | 비밀 관리 솔루션 사용 | C | 프록시·배포 | 예외 | 키 보관소 대신 설치 설정 파일 하나(`.env`)를 쓴다(Q59, 설계 §15.12). 비밀값은 저장소에 없고(`deploy/test_compose_static::test_the_filled_settings_file_cannot_be_committed`) 앱에서 `SecretStr`다(`interfaces/test_settings::test_settings_secrets_stay_hidden`). compose secrets는 쓰지 않고 서비스마다 필요한 변수만 넘긴다(13.3.2). 파일은 처음부터 주인만 읽게 만들고(설치 문서 4.1절), 비밀값은 무작위로 만들며(4.3절), 교체 절차는 운영 절차서 4절이다. |
| 13.3.2 | L2 | 비밀 접근은 최소 권한 | C | 프록시·배포 | 충족 | 서비스마다 자기 비밀만 이름으로 받는다(설정 파일 전체를 넘기지 않음). 명령줄과 마운트에는 비밀이 없다(`deploy/test_compose_core::test_each_service_gets_only_its_own_secrets` (통합)). HF 토큰은 `models-fetch`만 갖고(`deploy/test_models::test_only_models_fetch_reaches_hugging_face_and_holds_the_token` (통합)), vLLM 키는 환경 변수로만 받는다(`deploy/test_models::test_each_model_server_serves_its_folder_with_the_flags` (통합)). PostgreSQL은 첫 시작 때 두 계정을 만들므로 두 계정의 비밀번호도 갖는다. 서버의 root와 Docker를 쓸 수 있는 사람은 `docker inspect`로 모두 읽는다(운영자는 서버 접근, ADR 0006). 설정 파일 `.env`는 0600으로 둔다(견본의 안내, 묶음은 확인하지 않음). |
| 13.4.1 | L1 | .git 등 버전 관리 메타데이터 없음 | C | 프록시·배포 | 충족 | 앱 이미지에 `.git`, 시험, `NoneCommit`, `.env`, `node_modules`, 개발 도구, Node가 없다(`deploy/test_app_image::test_has_no_source_control_tests_dev_tools_or_secrets` (통합)). 빌드 문맥은 어느 깊이의 `.env`와 `node_modules`도, 저장소 안의 인증서 폴더(`tls/`, `tls-acme/`, `test-tls/`)도 뺀다(`deploy/test_app_image::test_the_build_context_leaves_out_env_files_and_node_modules` (통합)). 다른 서비스는 공식 이미지에 `deploy/`의 파일만 마운트한다. |
| 13.4.2 | L2 | 운영에서 디버그 모드 끔 | C | 프록시·배포 | 충족 | Keycloak은 운영 모드 `start`다(`compose.yaml`). 앱은 `openit-serve --host 0.0.0.0`이고 reload 옵션이 없다(`deploy/test_app_image::test_declares_command_and_healthcheck` (통합), `src/openit/interfaces/serve.py`). FastAPI의 `debug`를 켜는 곳이 없고(grep) API 문서는 기본으로 꺼져 있다(`interfaces/api/test_auth_dependencies::test_docs_hidden_by_default`). nginx의 오류 로그 수준은 `warn`이다. |
| 13.4.3 | L2 | 디렉터리 목록 노출 금지 | C | 프록시·배포 | 충족 | 프록시가 파일을 내주는 곳은 80번의 ACME 확인 위치 하나다. 설정의 `root`는 그 폴더(`/srv/acme`, 읽기 전용 마운트) 하나뿐이고, 그 위치는 토큰이 가질 수 있는 이름(`[A-Za-z0-9_-]+`)만 받는 정규식이며, `autoindex`가 없고 `disable_symlinks on`이라 링크를 따르지 않는다. 폴더 주소, 인코딩했든 아니든 `..`, 링크, 다른 메서드는 nginx가 스스로 거절한다(`deploy/test_compose_static::test_both_names_answer_the_acme_challenge_from_the_mounted_folder_only`, `deploy/test_proxy::test_nothing_else_comes_from_the_challenge_folder` (통합)). 그 밖의 모든 위치는 위쪽으로 넘기거나 정해진 답을 한다(`deploy/nginx`, grep). 앱은 빌드한 `/assets/` 파일과 화면 주소의 `index.html`만 내주고 그 밖은 404 문제 상세다(`interfaces/api/test_web_static::test_other_paths_stay_404_problems`, `interfaces/api/test_web_static::test_nothing_outside_assets_is_served`). Keycloak의 `/resources/`에 폴더 주소를 보내는 시험은 없다. |
| 13.4.4 | L2 | HTTP TRACE 미지원 | C | 프록시·배포 | 충족 | nginx가 TRACE를 스스로 405로 거절한다. 서비스 도메인의 443과 80, 인증 도메인의 443에서 확인했다(`deploy/test_proxy::test_trace_is_refused` (통합)). 앱 호스트는 GET, HEAD, POST, DELETE만 넘긴다(`deploy/test_proxy::test_the_app_gets_only_the_methods_it_uses` (통합)). |
| 13.4.5 | L2 | 문서와 모니터링 엔드포인트는 의도하지 않으면 노출 금지 | A5 | 앱 7단계 | 충족 | `/docs`, `/redoc`, `/openapi.json`은 기본으로 꺼져 있다(`interfaces/api/test_auth_dependencies::test_docs_hidden_by_default`). 프록시가 서비스 도메인의 `/metrics`, `/readyz`를 404로 막고, 다른 표기(인코딩, `.`·`..`, 겹친 `/`)와 경로 속 제어 문자(`%0A` 등, HTTP/1.1과 HTTP/2)도 막는다(`deploy/test_proxy::test_metrics_and_readiness_stay_inside`, `deploy/test_proxy::test_no_other_spelling_reaches_them`, `deploy/test_proxy::test_a_control_character_in_a_path_is_refused`, `deploy/test_proxy::test_a_control_character_is_refused_over_http_2` (통합)). 제어 문자 규칙은 디코딩한 경로(`$uri`)만 보고 질의 문자열은 보지 않는다. 한글이 든 경로는 이 규칙에 걸리지 않는다(`deploy/test_proxy::test_korean_text_is_not_taken_for_a_control_character` (통합): 이 규칙을 지나는 것은 경로 네 경우이고, 질의 세 경우는 규칙이 보지 않는 곳이다). Keycloak의 `/health`, `/metrics`는 관리 포트 9000에만 있고 게시하지도 프록시하지도 않는다(`deploy/test_compose_core::test_keycloak_metrics_stay_on_the_management_port`, `deploy/test_proxy::test_the_rest_of_keycloak_is_closed` (통합)). vLLM의 `/metrics`는 내부망에서만 닿는다. 서버 자신의 8443은 Keycloak 8080의 모든 경로를 연다(Q94). |

### V14 Data Protection

| ID | 레벨 | 요약 | 조사 분류 | 맡는 곳 | 상태 | 근거 |
|---|---|---|---|---|---|---|
| 14.1.1 | L2 | 민감 데이터를 식별하고 보호 수준으로 분류 | A5 | 앱 5단계 | 충족 | 이 문서 부록 I(접속 IP 주소 포함). |
| 14.1.2 | L2 | 보호 수준별 요구사항(암호화, 보존, 로깅, 접근)을 문서로 정의 | A5 | 앱 5단계 | 충족 | 이 문서 부록 I. |
| 14.2.1 | L1 | 민감 정보를 URL, 쿼리에 넣지 않음 | A4 | 앱 4단계 | 충족 | 환자 말과 비밀값은 본문과 머리글로만 받는다. URL에는 문진 ID(비밀 아님, 주인 확인), 키 client ID, 일회용 OIDC `code`·`state`만 있다(`interfaces/api/`의 경로). |
| 14.2.2 | L2 | 로드 밸런서, 캐시에 민감 데이터가 남지 않음 | C | 프록시·배포 | 충족 | 프록시에 응답 캐시가 없다(`proxy_cache` 없음, grep). 요청 본문은 64k까지 메모리에만 두고, 응답을 임시 파일에 쓰지 않는다(`client_body_buffer_size`, `proxy_max_temp_file_size 0`). 앱의 `Cache-Control`(`no-store`, 자산은 `immutable`)을 바꾸지 않고 넘긴다(`deploy/test_proxy::test_the_apps_headers_pass_unchanged` (통합)). 앱 안 캐시는 backend 토큰(수명까지)과 로그인 상태(10분)뿐이다. 프록시의 오류 로그 줄은 16.2.5와 부록 K. |
| 14.2.3 | L2 | 민감 데이터를 신뢰 안 되는 당사자에게 보내지 않음 | A6 | 앱 6단계 | 충족 | 트래커, 분석 도구, 외부 CDN, 외부 폰트가 없다. CSP `default-src 'self'`, `connect-src 'self'`가 다른 곳으로의 요청을 막고, 실제 화면에서 거절된 것이 없다(`browser/test_web_flow::test_a_patients_whole_visit` (통합)). `Referrer-Policy: no-referrer`(3.4.5). |
| 14.2.4 | L2 | 민감 데이터 통제(보존, 로깅, 접근)를 문서대로 구현 | A4 | 앱 4단계 | 충족 | 넘김: 앱의 통제는 있다(`application/test_model_errors::test_purge_removes_only_older_than_retention`, `application/test_auth::test_purge_sessions`, `support/uow_contract::test_contract_delete_cascades`, `interfaces/test_logging::test_log_line_is_json_with_allowed_fields_only`). 부록 I가 7단계로 둔 것 가운데 바깥 TLS(12.2.1)와 Keycloak 이벤트의 보존 기한(180일, 모델 오류 기록과 같음: `deploy/test_realm_apply::test_applying_the_same_files_puts_the_files_values_back` (통합))은 됐다. 관리 이벤트는 기한 없이 둔다(임시 비밀번호의 보완 통제, Q85). 백업(Q27, ADR 0016): 회차 폴더는 0700, 파일은 0600이고 root의 것이다(`deploy/test_backup::test_a_round_is_roots_and_readable_by_root_only` (통합)). 14일 넘은 회차만 지우고(`deploy/test_backup::test_rounds_older_than_14_days_go_and_nothing_else_is_touched` (통합)), 백업 로그에 비밀번호가 없다(`deploy/test_backup::test_no_password_reaches_the_log` (통합)). 백업 디렉터리는 compose보다 먼저 root만 읽게 만들고(설치 문서 4.6절), 서버 밖 사본은 같은 수준으로 보호된 곳에 root만 읽게 둔다(운영 절차서 2.1절, 운영자의 일). 백업은 암호화하지 않는다(부록 I). (판정 R24) |
| 14.3.1 | L1 | 로그아웃 뒤 클라이언트의 인증 데이터 삭제 | A6 | 앱 6단계 | 충족 | 화면이 로그인의 끝을 알게 되면 화면 전체를 지운다. (1) 로그아웃: 누르는 즉시 지우고 서버에 묻는다. 성공하면 응답의 `Clear-Site-Data: "cache", "storage"`(`interfaces/api/test_login_routes::test_logout_clears_site_data_only_with_the_cookie`) 뒤 `window.location.replace('/')`로 문서를 새로 연다. (2) 서버에 닿지 않거나 실패하거나 10초 안에 답이 없는 로그아웃: 지운 채로 서버 로그아웃을 확인하지 못했다고 알리며 다시 시도하게 한다(web `pages/Shell.test.tsx`, `auth.test.tsx`). (3) 시간 한도(30분 비활동, 12시간): `/account/session`이 서버 설정의 한도를 주고, 화면의 타이머가 서버에 닿은 마지막 요청부터 세어 지운다. 서버에 묻지 않는다. 30초를 넘겨 기다리지 않고 시계를 다시 읽으며, 탭이 다시 보이거나 창이 포커스를 받을 때도 확인한다(web `sessionEnd.test.tsx`, `browser/test_web_flow::test_an_idle_screen_clears_itself_without_asking_the_server` (통합)). (4) 거절된 요청: 401은 만료 화면, 403 not-approved는 승인 안내, 403 csrf(새 로그인이 이 화면의 로그인을 대신함)는 새로고침 안내로 바꾼다(web `api/client.test.ts`, `sessionEnd.test.tsx`, `pages/SessionPage.test.tsx`). 404(삭제된 문진)는 그 문진의 대화와 문진표를 지운다. (5) 다른 탭: `BroadcastChannel`로 알려 함께 지운다(web `sessionEnd.test.tsx`, `browser/test_web_flow::test_a_patients_whole_visit` (통합)). 발급한 키의 비밀값은 `pagehide`에서도 지운다(web `pages/KeysPage.test.tsx`). 이 "뒤로" 대비는 만들어 낸 `pagehide` 사건으로만 시험했고, 브라우저가 페이지를 실제로 되살리는 경우는 시험하지 못했다(시험 브라우저는 페이지를 보관하지 않는다). **한계(즉시 지우지 않는 경우):** 서버 쪽에서 끝난 로그인(계정 비활성화, Keycloak 세션 종료)과 쓰는 중의 승인 회수는 화면의 다음 요청에서야 안다. 그때까지는 화면에 남고, 길어도 (3)의 한도에서 지워진다. 같은 브라우저에서 새로 로그인하면, 새 화면이 로그인을 읽을 때 `login` 메시지로 알려 다른 로그인의 오래된 탭이 대신된 화면으로 바뀐다(web `sessionEnd.test.tsx`, `browser/test_web_flow::test_a_newer_login_clears_the_older_tab` (통합)). 아직 읽는 중인 오래된 탭, 그리고 새 탭의 세션 읽기가 실패한 경우(인증 서비스 불가)에도 `login` 메시지가 가지 않으므로 지워지지 않는다. 메시지를 받지 못하는 탭(BroadcastChannel이 없거나 다른 저장소 분할)은 다음 변경 요청(POST, DELETE)이나 「계속 이용」에서야 알고, 그 전의 읽기 요청은 새 로그인의 쿠키로 성공한다. 흐르는 턴은 30분 비활동 한도를 붙잡는다: 멈춘 스트림이면 12시간 한도까지 남을 수 있다(12시간 한도는 붙잡지 못한다). 컴퓨터가 잠든 뒤에는 깨어나서 길게는 30초 뒤에 지워진다. |
| 14.3.2 | L2 | 민감 데이터는 Cache-Control: no-store | A5 | 앱 5단계 | 충족 | `interfaces/api/test_auth_dependencies::test_no_store_on_authenticated_responses`, `interfaces/api/test_request_id_on_500::test_unhandled_500_has_request_id`. |
| 14.3.3 | L2 | 브라우저 저장소에 세션 토큰 외 민감 데이터 금지 | A6 | 앱 6단계 | 충족 | 화면은 대화, 문진표, 비밀값을 메모리에만 둔다. `localStorage`, `sessionStorage`, IndexedDB, 스크립트가 읽는 쿠키가 앱 화면마다 비어 있다(`browser/test_web_flow::test_a_patients_whole_visit` (통합); web `pages/KeysPage.test.tsx` "does not store the secret in the browser"). 세션 쿠키는 `HttpOnly`다. |

### V15 Secure Coding and Architecture

| ID | 레벨 | 요약 | 조사 분류 | 맡는 곳 | 상태 | 근거 |
|---|---|---|---|---|---|---|
| 15.1.1 | L1 | 취약한 구성요소의 위험 기반 수정 기한을 문서로 정의 | A7 | 앱 7단계 | 충족 | 취약점의 수정 기한은 운영 절차서 3.1절에 있다: 운영자가 처음 본 날부터 CRITICAL 15일, HIGH 30일, MEDIUM 90일, LOW 180일 또는 그 전의 정기 갱신. CRITICAL과 HIGH는 출시 점검이 막고, 받아들이려면 이유와 그 기한 안의 만료일을 적어야 한다(15.2.1). 라이브러리를 올리는 일반 기한(원문의 "for updating libraries in general")은 같은 절의 정기 점검이다: 적어도 한 달에 한 번, 그리고 고정한 구성 요소를 가리키는 보안 권고가 나오면, 운영자가 모든 고정 값과 두 잠금 파일에 새 판이 있는지 보고 출시 점검을 돌린다(시험하지 않음). MEDIUM과 LOW의 기한과 정기 점검은 7단계 3부의 판단이다(사용자 결정 아님). 이미지는 판과 digest로 고정했다(부록 M). |
| 15.1.2 | L2 | SBOM 등 타사 라이브러리 목록 유지 | A7 | 앱 7단계 | 충족 | `deploy/release-check.sh <디렉터리>`가 대상마다 CycloneDX SBOM(`<name>.cdx.json`)과 전체 보고(`<name>.json`)를 만든다(운영 절차서 3절). 대상은 `uv.lock`, `web/package-lock.json`(둘 다 개발 의존성 포함)과 `compose.yaml`, `Dockerfile`에 판과 digest로 고정한 모든 이미지다. 대상은 실행마다 그 파일들에서 읽으므로 손으로 따로 두는 목록이 없다(`deploy/test_release_check::test_it_scans_both_lockfiles_and_every_pinned_image`, `deploy/test_release_check::test_a_new_pinned_image_is_scanned_without_another_list`, `deploy/test_release_check::test_a_clean_run_writes_an_sbom_and_reports_for_every_target`; 실제 Trivy로 `deploy/test_release_check::test_the_release_check_on_this_repository` (통합)). 도구는 Trivy 0.76.2 하나이고 판과 digest로 고정했으며, 그 보안 권고를 2026-11-30에 확인했다(`docs/research/compose-bundle.md` §2, §2.2). 서명은 cosign으로 확인하지 않았다. 이미지는 각 프로젝트의 레지스트리에서 digest로 받고(부록 M), 잠금 파일의 의존성은 설치 때 hash로 확인한다(`uv sync --locked`, `npm ci`). 앱 이미지 자체는 점검하지 않는다. 그 내용은 고정한 python 이미지, `uv.lock`의 실행 의존성, `package-lock.json`으로 빌드한 화면이다. 앱 이미지 빌드가 따로 받는 `uv`(`pip install uv==0.13.7`), `npm`(`npm install --global npm@11.19.1`), 빌드 백엔드 `uv_build`(범위 `>=0.13.7,<0.14.0`)는 hash로 확인하지 않고 SBOM에도 없다. 빌드 단계에서만 쓰이며, 판이나 범위만 고정한 것으로 받아들인 위험이다(7단계 2부의 판단, 사용자 결정 아님). |
| 15.1.3 | L2 | 시간, 자원을 많이 쓰는 기능을 문서화하고 방어 방법 적기 | A5 | 앱 5단계 | 충족 | 이 문서 부록 J. |
| 15.2.1 | L1 | 수정 기한을 넘긴 구성요소 없음 | A7 | 앱 7단계 | 충족 | 출시 전 점검(`deploy/release-check.sh`, 운영 절차서 3절)이 대상마다 고친 판이 있는 HIGH·CRITICAL을 `<name>.fixable.txt`에 적고, 받아들이지 않은 것이 하나라도 있으면 코드 1로 실패한다(`deploy/test_release_check::test_the_gate_is_trivys_own_fixable_high_or_critical_with_the_ignore_file`, `deploy/test_release_check::test_a_fixable_high_or_critical_vulnerability_fails_the_check`). 점검하지 못한 대상이 있어도 실패한다(`deploy/test_release_check::test_a_target_that_cannot_be_scanned_fails_the_check_and_the_others_still_run`). 받아들이는 것은 출시하는 사람이 `deploy/trivyignore.yaml`에 이유와 기한 안의 만료일을 적을 때뿐이다. 그 모양이 아니면 거절하고, 만료일이 지나면 실패한다(`deploy/test_release_check::test_an_ignore_file_out_of_shape_is_refused_before_anything`, `deploy/test_release_check::test_an_expired_entry_fails_the_check_before_anything`). Python 의존성 점검과 `npm audit`는 따로 돌리지 않고, 두 잠금 파일을 이 점검이 본다. MEDIUM과 LOW는 막지 않으므로 출시하는 사람이 전체 보고에서 기한을 본다(운영 절차서 3.1절). 2026-11-30 기준: 첫 점검에서 두 잠금 파일에는 알려진 취약점이 없었고, 이미지 다섯에 고친 판이 있는 HIGH·CRITICAL이 있었다(postgres 28, Keycloak 1, vLLM 154, 빌드 단계의 node 7, python 1; 운영 절차서 3.2절). 그날의 고정 값은 모두 그 태그의 최신 digest였다. 기한은 "처음 발견한 날", 곧 운영자가 그 항목을 처음 본 첫 점검의 날(2026-11-30)부터 세므로 넘은 것은 아직 없다. CRITICAL은 2026-12-15, HIGH는 2026-12-30까지 판정해야 한다(바로 볼 틈). 여러 항목은 그보다 먼저 공개되었으므로(예: ID가 2025년인 CVE-2025-68121, CVE-2025-68973, CVE-2025-47273) 실제로 노출된 기간은 이 기한이 세는 것보다 길다. 출시 사이에는 한 달에 한 번 이상의 정기 점검이 돈다(운영 절차서 3.1절, 시험하지 않음, 15.1.1). |
| 15.2.2 | L2 | 시간, 자원을 많이 쓰는 기능의 가용성 방어 | A4 | 앱 4단계 | 충족 | 부록 J의 앱 방어(`application/test_turns::test_waiting_event_when_slot_busy`, `application/test_turns::test_no_first_token_in_budget_is_uncounted_no_response`, `adapters/llm/test_timed_counselor::test_timeout_after_first_token`, `interfaces/api/test_rate_limit::test_turn_limit_rejects_before_lock`). 프록시가 요청 본문을 64k로 제한하고, 길이를 밝히지 않은 chunked 본문도 넘으면 413이다(`deploy/test_proxy::test_a_large_request_body_is_refused` (통합)). 앱의 응답은 120초 동안 아무것도 오지 않으면 끊는다(`proxy_read_timeout`). |
| 15.2.3 | L2 | 운영에는 필요한 기능만 둠(테스트 코드, 개발 기능 금지) | A5 | 앱 7단계 | 충족 | API 문서는 꺼져 있다(`interfaces/api/test_auth_dependencies::test_docs_hidden_by_default`). 앱 이미지에 시험 코드, 개발 도구(pytest, ruff, mypy), Node, `node_modules`가 없고(`deploy/test_app_image::test_has_no_source_control_tests_dev_tools_or_secrets` (통합)), 의존성은 `uv sync --locked --no-dev`다(`Dockerfile`). |
| 15.3.1 | L1 | 데이터 객체에서 필요한 필드만 반환 | A4 | 앱 4단계 | 충족 | 응답 모델(`application/sessions.py`, `api_keys.py`): `application/test_api_keys::test_issue_returns_secret_once_and_lists_without_it`, `interfaces/api/test_sessions_api::test_questionnaire_page_has_items_and_no_reply`. |
| 15.3.2 | L2 | 외부 URL 호출은 리디렉션을 따르지 않음 | A5 | 앱 5단계 | 충족 | 앱이 만드는 vLLM client 둘은 리디렉트를 따르지 않는다(`interfaces/api/test_create_app::test_vllm_clients_follow_no_redirect`). Keycloak 호출(`adapters/keycloak/provider.py`), readiness, Authlib은 httpx이고 기본값이 리디렉트를 따르지 않는다. |
| 15.3.3 | L2 | 대량 할당 방어(허용 필드만) | A4 | 앱 4단계 | 충족 | 요청 모델은 받는 칸만 선언한다(`TurnRequest.utterance`, `NewApiKey.label`). 그 밖의 칸은 버려지고, 서비스에는 이름 붙은 인자만 넘긴다(`interfaces/api/turns.py`, `account.py`). 다시 답하기의 `RevisitRequest`는 `item_id`와 `after_seq`만 선언한다(`interfaces/api/turns.py`). |
| 15.3.4 | L2 | 프록시가 원래 IP를 신뢰 가능한 필드로 전달, 로깅과 속도 제한에 사용 | C | 프록시·배포 | 충족 | 프록시가 `X-Forwarded-For`를 접속한 주소 하나로 덮어쓰고(4.1.3), 앱(`OPENIT_FORWARDED_ALLOW_IPS`)과 Keycloak(`KC_PROXY_TRUSTED_ADDRESSES`)은 프록시의 고정 주소에서 온 것만 믿는다(`deploy/test_proxy::test_the_app_believes_forwarded_headers_from_the_proxy_alone`, `deploy/test_compose_core::test_the_app_and_keycloak_are_told_the_proxys_fixed_address` (통합), `interfaces/test_serve::test_serve_passes_proxy_settings`). Keycloak 이벤트에는 client의 주소가 남고(`deploy/test_proxy::test_the_client_cannot_name_its_own_address` (통합)), 앱의 주소별 한도는 client마다 따로 센다(`deploy/test_proxy::test_the_app_limits_each_client_by_its_own_address` (통합)). 프록시의 제한은 nginx가 본 접속 주소로 센다. 앱 로그에는 주소를 남기지 않는다(§9). Docker Desktop에서는 모든 client가 같은 주소로 보이므로 off로 설치한다(ADR 0014). |
| 15.3.5 | L2 | 변수 형식과 엄격한 비교 | A4 | 앱 4단계 | 충족 | mypy strict(`pyproject.toml`의 `[tool.mypy] strict = true`)와 Pydantic 타입. |
| 15.3.6 | L2 | JS 프로토타입 오염 방지 | A6 | 앱 6단계 | 충족 | 서버나 사용자에게서 온 이름으로 객체의 속성을 쓰거나 깊이 병합하는 코드가 없다(grep). 문항·칸 ID를 열쇠로 쓰는 곳은 `Map`과 `Set`이다(`web/src/questionnaire/layout.ts`, web `questionnaire/layout.test.ts`). |
| 15.3.7 | L2 | HTTP 매개변수 오염 방어 | A4 | 앱 4단계 | 충족 | 매개변수마다 출처(경로, 쿼리, 머리글, 본문)를 하나로 선언한다. CSRF는 머리글이 있으면 머리글만 본다(`interfaces/api/test_auth_dependencies::test_cookie_post_needs_csrf_bearer_does_not`, `interfaces/api/test_auth_dependencies::test_csrf_token_from_reads_header_or_form_field`). |

### V16 Security Logging and Error Handling

| ID | 레벨 | 요약 | 조사 분류 | 맡는 곳 | 상태 | 근거 |
|---|---|---|---|---|---|---|
| 16.1.1 | L2 | 계층별 로깅 목록(무엇, 형식, 저장 위치, 접근 통제, 보존) | A5 | 앱 5단계 | 충족 | 넘김: 목록은 부록 K에 있다(앱, Keycloak, 프록시, PostgreSQL, 백업, vLLM, `models-fetch`, 일회성 `keycloak-master`의 내용, 형식, 저장 위치, 접근, 보존). vLLM 0.34.0의 줄은 2026-11-30 GPU 서버의 실모델 실행으로 채웠다(`docs/research/gpu-real-model-e2e.md` "그 밖의 확인"). 요청마다 접근 로그 한 줄(호출한 주소, 경로, 상태)이고, 실모델 시험의 말과 그 뒤의 문진 시작 한 번에 대해 요청 내용이 든 줄은 0이었다. 같은 실행에서 문진 하나를 처리한 앱, 프록시, Keycloak의 로그에도 환자 말이 든 줄은 0이었다. 문진 하나 전체를 vLLM 로그로 확인하지는 못했다(그 전에 컨테이너를 다시 만들었다). 묶음은 vLLM에 요청 기록을 켜는 인자를 주지 않는다(`compose.yaml`). (판정 R24) |
| 16.2.1 | L2 | 로그 항목에 시각, 위치, 주체, 내용 | A4 | 앱 4단계 | 예외 | 앱 로그에는 '누가'가 없다(요구사항 §9, 설계 §15.11). 시각, 요청 ID, 사건, 오류 종류는 있다(`interfaces/test_logging::test_log_line_is_json_with_allowed_fields_only`, `interfaces/test_logging::test_contextvars_request_id_is_logged`). 사람은 Keycloak 이벤트와 시각으로 맞추고, 문진은 `session_id`로 DB에서 찾는다. 앱이 스스로 거절한 요청(승인 안 됨, CSRF, 속도 제한)은 누구인지 되찾지 못한다. |
| 16.2.2 | L2 | 시계 동기와 UTC | A4 | 앱 4단계 | 충족 | 넘김: 로그 시각은 UTC다(`interfaces/test_logging::test_log_line_is_json_with_allowed_fields_only`). 앱과 Keycloak은 한 서버에서 같은 시계를 쓴다. 호스트 시계 동기는 설치 문서 8절이다: 일반 리눅스는 NTP(systemd-timesyncd 또는 chrony)를 켜고 `timedatectl`로 확인하고, Docker Desktop은 Windows의 시간 동기를 켜고 절전 뒤 WSL2의 시계를 견주어 본다(시험하지 않음). Keycloak을 다른 서버로 옮기면 두 서버 모두 NTP가 필요하다(Q87 20). |
| 16.2.3 | L2 | 로그는 목록에 문서된 곳에만 저장, 전송 | A5 | 앱 5단계 | 충족 | 모든 서비스의 로그는 Docker `local` 드라이버(컨테이너마다 10 MB 파일 5개로 회전)로 서버에만 남는다(`deploy/test_compose_core::test_every_service_rotates_its_log_and_restarts_as_its_kind` (통합)). 앱은 stderr에만 쓰고(`interfaces/logging.py`의 `configure_logging`), Keycloak은 콘솔과 DB 이벤트에, nginx는 오류 로그를 stderr에 쓴다(공식 이미지의 `/var/log/nginx/error.log`는 `/dev/stderr`를 가리킨다, 2026-11-30 확인). 접근 로그는 앱과 프록시 모두 없다(`deploy/test_proxy::test_the_proxy_keeps_no_access_log` (통합)). 목록은 부록 K. 다른 곳으로 보내는 것은 운영자가 로그 블록을 바꿀 때뿐이다(16.4.3). (판정 R24) |
| 16.2.4 | L2 | 로그 처리기가 읽고 연결할 수 있는 공통 형식 | A4 | 앱 4단계 | 예외 | 넘김: 앱 로그는 JSON이다(`interfaces/test_logging::test_log_line_is_json_with_allowed_fields_only`, `interfaces/test_uvicorn_logging::test_real_uvicorn_logs_are_json_without_tracebacks`). Keycloak, nginx, PostgreSQL의 로그는 각자의 텍스트 형식이다. 묶음에는 로그 처리기가 없다. 로그는 Docker `local` 드라이버로 서버에만 남고 `docker compose logs`로 읽는다(16.2.3). 로그를 다른 시스템으로 보내지 않고 서버 밖 사본은 운영자 몫이므로(사용자 수용 2026-11-29, Q87 13, 16.4.3), 처리기를 고르는 것도 운영자의 일로 적었다(설치 문서 11절). 이 예외는 7단계 3부의 판단이고 사용자 결정이 아니다. 남은 위험: 운영자가 고른 처리기가 세 텍스트 형식을 읽지 못할 수 있고, 요청 ID는 앱 로그에만 있어 층 사이는 시각으로만 잇는다. (판정 R24) |
| 16.2.5 | L2 | 민감 데이터는 보호 수준에 따라 로깅 | A4 | 앱 4단계 | 충족 | 앱: `interfaces/api/test_auth_dependencies::test_auth_failures_log_error_kind_only`, `interfaces/api/test_refusal_logs::test_refused_requests_log_their_kind_only`, `interfaces/test_logging::test_third_party_record_keeps_no_text`, `interfaces/api/test_create_app::test_other_startup_failure_logs_its_class_only`. Keycloak: 관리 이벤트의 표현에서 client secret은 가려지고 비밀번호와 OTP 시드는 남지 않는다(`deploy/test_keycloak_realm::test_admin_events_hold_no_credentials` (통합)). |
| 16.3.1 | L2 | 모든 인증 작업을 로그(성공과 실패) | B | Keycloak 설정 | 충족 | 로그인과 키 인증의 성공·실패는 Keycloak 이벤트(`deploy/keycloak/openit-realm.json`의 `eventsEnabled`; `LOGIN`, `LOGIN_ERROR`, `CLIENT_LOGIN`, `CLIENT_LOGIN_ERROR`와 인증 방식, 실측 K13). master realm의 로그인도 저장한다(일회성 `keycloak-master`, `deploy/test_realm_apply::test_a_failed_login_is_stored_as_an_event_and_never_logged` (통합)). 앱의 인증 거절은 `auth:*`(`interfaces/api/test_auth_dependencies::test_auth_failures_log_error_kind_only`). |
| 16.3.2 | L2 | 인가 실패 로그 | A5 | 앱 5단계 | 충족 | 승인 안 됨과 CSRF 거절은 `auth:*`(`interfaces/api/test_auth_dependencies::test_auth_failures_log_error_kind_only`), 남의 것이거나 없는 문진·API 키의 404는 `refused:not_found`로 남긴다(`interfaces/api/test_refusal_logs::test_refused_requests_log_their_kind_only`). |
| 16.3.3 | L2 | 문서에 정의한 보안 이벤트와 통제 우회 시도 로그 | A5 | 앱 5단계 | 충족 | 부록 K에 정한 사건을 남긴다: 인증·CSRF·속도 제한 거절(`interfaces/api/test_auth_dependencies::test_auth_failures_log_error_kind_only`), 로그인 콜백 거절(`interfaces/api/test_login_routes::test_callback_state_mismatch_or_replay_is_400`), 입력 검증 실패 `refused:invalid_input`, API 키 한도 `refused:key_limit`(`interfaces/api/test_refusal_logs::test_refused_requests_log_their_kind_only`). 문진 상태 때문에 거절한 409(처리 중, 이미 끝남)는 보안 사건으로 정하지 않았다(부록 K). |
| 16.3.4 | L2 | 예상 못한 오류와 보안 통제 실패 로그 | A4 | 앱 4단계 | 충족 | `internal:<클래스>`, `startup:<클래스>`, `auth:idp_unavailable`: `application/test_turns::test_internal_error_is_uncounted_and_logs_class_only`, `interfaces/api/test_request_id_on_500::test_unhandled_500_has_request_id`, `interfaces/api/test_create_app::test_daily_maintenance_runs_every_job_though_one_fails`, `interfaces/api/test_auth_dependencies::test_auth_failures_log_error_kind_only`. |
| 16.4.1 | L2 | 로그 주입 방지(인코딩) | A4 | 앱 4단계 | 충족 | JSON 인코딩, `X-Request-ID`는 패턴 검사(`interfaces/api/test_base::test_request_id_kept_or_replaced`, `interfaces/test_logging::test_log_line_is_json_with_allowed_fields_only`). |
| 16.4.2 | L2 | 로그를 무단 접근과 변경에서 보호 | C | 프록시·배포 | 충족 | 컨테이너 로그는 Docker가 컨테이너 밖, 서버에 쓴다. 컨테이너 안의 프로세스는 그 파일에 닿지 않고, `docker logs`는 Docker를 쓸 수 있는 사람(root, docker 그룹)만 읽는다(Docker의 구조, 시험하지 않음). 설치 문서 3절이 Docker를 쓸 수 있는 사람은 서버의 root와 같으므로 `docker` 그룹에는 운영자만 넣는다고 적는다(운영자는 서버 접근, ADR 0006). DB에 저장되는 기록(Keycloak 이벤트, 모델 오류 기록)의 접근은 부록 K다. 갱신 명령은 컨테이너를 새로 만들므로 이전 컨테이너의 로그가 함께 지워진다(부록 K, 운영 절차서 1절). root는 로그를 고치거나 지울 수 있다. 그것을 막는 서버 밖 사본은 16.4.3이고 예외다. |
| 16.4.3 | L2 | 로그를 논리적으로 분리된 시스템으로 안전하게 전송 | C | 프록시·배포 | 예외 | 서버 한 대, 외부 SaaS 금지(요구사항 §9). 서버 밖 사본은 운영자 몫으로 문서화한다(설계 §15.12). 사용자 수용 2026-11-29(Q87, 13). `compose.yaml`의 로그 블록(`x-logging`)은 하나이고, 운영자는 덮어쓰기 파일로 그 블록을 바꿔 드라이버와 받을 곳을 정한다(7단계 2부 설계 §4). 방법은 설치 문서 11절이다(시험하지 않음). 비밀을 출력하는 `keycloak-master`는 `local`에 둔다. |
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
- master realm에도 같은 값을 일회성 `keycloak-master`가 설치와 갱신마다 건다(`deploy/test_realm_apply::test_a_master_user_is_locked_out_after_the_failures_the_file_allows`, `deploy/test_realm_apply::test_an_update_puts_master_lockout_back` (통합)). 평소 master에는 사람 사용자가 없다(6.3.2).

**프록시(nginx, 7단계 2부, ADR 0012, ADR 0014).** 로그인 비밀번호와 OTP는 `auth.<도메인>`의 Keycloak 화면으로 바로 가므로 앱의 한도는 닿지 않는다. 그 화면 앞의 한도는 프록시가 건다. `OPENIT_ADDRESS_LIMITS`(기본값 없음, Q92)가 정한다.
- `on`: 접속 주소마다 두 묶음을 센다. `openit_login`은 로그인·OTP 제출(`/realms/openit/login-actions/*`, 화면의 GET 포함)과 가입(`protocol/openid-connect/registrations`), `openit_token`은 client 자격 증명을 받는 주소(`token`, `token/*`, `revoke`, `ext/ciba/auth`, `ext/par/request`, `auth/device`)다. 같은 주소의 다른 표기도 같은 묶음이다. 값은 설정 `OPENIT_PROXY_LIMIT_PER_MINUTE`(기본 분당 30)와 `OPENIT_PROXY_LIMIT_BURST`(기본 10, 기다리지 않고 받음)다. 넘으면 429이고 `Retry-After`는 없다(nginx). 거절은 로그에 남기지 않는다(`limit_req_log_level info`). 시험: `deploy/test_proxy::test_on_limits_login_registration_and_token_by_address` (통합).
- `off`(Docker Desktop): 주소로 세지 않는다(`deploy/test_proxy::test_off_limits_nothing` (통합)). 모든 접속이 같은 주소로 보여, 세면 공격자 한 사람이 모두의 로그인을 막는다(ADR 0014). 그래서 크리덴셜 스터핑, 자동 가입, API 키 secret 시도를 주소별로 늦추는 것이 없다.
- 서버 자신의 8443에는 주소별 제한이 없다(master의 계정별 잠금은 위). 프록시는 IPv4로만 받는다(nginx가 IPv6 /64를 하나로 세지 못한다).
- 여러 주소를 쓰는 공격은 막지 못한다. 가입은 열려 있고(§3) 승인 전에는 문진하지 못하지만, 계정은 쌓인다.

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
- 프록시 뒤에서는 `OPENIT_FORWARDED_ALLOW_IPS`가 프록시 주소여야 한다. 아니면 모두가 한 통을 쓴다. 묶음은 프록시의 고정 주소를 넣는다(`deploy/test_proxy::test_the_app_believes_forwarded_headers_from_the_proxy_alone` (통합)). 앱의 주소별 한도(`auth`, `bearer`)도 `off`면 걸지 않는다.

## 부록 C. 비밀번호에 쓰지 못할 맥락 낱말 (6.1.2, 6.2.11)

`openit`, `문진`, `문진표`, `건강검진`, `국가건강검진`, `screening`, `healthcheck`, `patient`, `환자`, `admin`, `관리자`, `keycloak`, 그리고 설치처의 기관 이름과 도메인. 최소 길이가 15자이므로 운영 차단 목록에는 이 낱말의 반복, 숫자 덧붙임 같은 15자 이상 변형을 넣는다. 아이디와 같은 비밀번호는 `notUsername`이 막는다. 운영 목록에 넣는 방법은 설치 문서 9절이다.

## 부록 D. 인증 경로 (6.1.3, 6.3.4)

| 경로 | 인증 수단 | 통제 |
|---|---|---|
| 웹 로그인(`openit-web`, 코드 + PKCE, `prompt=login`, `auth_time` 확인) | 비밀번호, OTP를 설정했으면 OTP | 비밀번호 정책, 계정 잠금. 속도 제한은 없다(부록 B) |
| Keycloak 계정 화면(`account-console`) | 흐름 `openit browser`. SSO 세션이 있으면 다시 묻지 않는다 | 비밀번호·OTP 변경과 삭제는 다시 인증(`max_auth_age=0`). 내장 `account` client는 로그인을 받지 않는다 |
| Keycloak 계정 REST API(계정 화면의 토큰) | 위 토큰 | 비밀번호는 바꾸지 못한다. OTP 삭제는 재인증 없이 되므로 프록시가 그 `DELETE`를 막는다(7.5.1) |
| Keycloak 관리 화면(`security-admin-console`) | 비밀번호 + OTP 필수(Q83) | 전용 흐름 `openit admin console`: 쿠키 단계가 없어 SSO 세션이 있어도 열거나 새로고칠 때마다 다시 묻는다(Q87 16). OTP가 없으면 로그인 중에 설정(`deploy/test_keycloak_realm::test_admin_granted_during_a_session_logs_in_again_and_sets_up_otp`). 남은 틈은 ADR 0010 |
| API 키(키마다 client, client credentials) | Keycloak이 만든 client secret(실측 86자) | 발급·폐기는 웹 세션만. 토큰 5분, 범위는 audience 하나, 요청마다 주인의 승인 확인. 환자의 OTP는 적용되지 않는다(기계 자격 증명). 비밀번호를 바꿔도 남고, 역할 회수와 비활성화는 잠시 막을 뿐이다(ADR 0010) |
| 앱 backend(`openit-backend`, client credentials) | client secret | 서비스 계정 권한만(introspection, Admin REST) |
| master realm(설치 단계의 서비스 계정 `openit-config`) | client secret | 사람 관리자는 없다. realm 적용(config-cli, kcadm)만 쓰고, 서버 자신의 `127.0.0.1:8443`에서만 닿는다(Q94, ADR 0015). Q83 밖이다. 사람 master 관리자는 필요할 때 `kc.sh bootstrap-admin user`로 만들고 OTP가 없다. 서버 자신에서만 쓰고 다 쓰면 지우며, master에는 계정별 잠금이 걸린다(운영 절차서 6.3절, 6.3.4) |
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
| `/healthz`, `/readyz` | `/healthz`는 누구나. `/readyz`와 `/metrics`는 프록시가 밖에서 막는다(13.4.5) | 상태만 |
| 승인·회수·잠금 해제·임시 비밀번호 | 관리자(Keycloak 관리 화면). 결과는 보지 못하고 대리 로그인이 없다 | 계정만 |
| 모델 오류 기록 조회·삭제 | 운영자(`openit-admin`, 서버 접근) | 전체 |
| 한 환자의 API 키 모두 폐기(`openit-admin keys revoke`, Q86) | 운영자(서버 접근) | 한 환자 |

칸 단위 규칙(쓰기는 요청 모델의 칸, 읽기는 응답 모델의 칸뿐이다):
- 쓰기: 턴의 `utterance`, API 키의 `label`. 문진 상태, 소유자, 저장 값은 환자가 직접 쓰지 못한다.
- 읽기: 문진 요약(id, 상태, 문진표 제목·판, 마지막 상담원 말, 시각), 문진표 페이지(문항 id·문장·적용 여부, 칸의 key·값·표시·빈칸 사유, 상담원 말 없음), 대화(seq, 환자 말, 상담원 말, 시각), API 키(client id, 이름, 시각; 비밀값은 발급 응답 한 번), `/account/session`과 `/auth/session`(CSRF 토큰).
- 내보내지 않음: 모델 입력·출력, 모델 오류 기록, 소유자 `sub`, 토큰, 내부 상태.

## 부록 G. 암호 키 정책과 목록 (11.1.1, 11.1.2)

**정책(NIST SP 800-57을 따름).** 비밀값은 설치마다 새로 만들고 저장소에 두지 않는다. 공유 비밀은 두 쪽만 갖는다. DB 계정은 서비스마다 나눴다(11.1.1). 설치 단계의 일회성 서비스(DB 변경, realm 적용)는 그 비밀을 쓰는 쪽에 든다. 대칭 비밀값과 키는 1년마다, 유출이 의심되면 바로 바꾼다. 교체 절차는 운영 절차서 4절이다. DB 비밀번호 셋과 Keycloak 서비스 계정 비밀은 첫 시작 때만 적용되어, `.env`만 바꾸면 다음 갱신이 실패한다.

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
| 앱의 DB 비밀번호 | 문자열 | 설치 설정 | 앱(`db-upgrade` 포함), PostgreSQL | 문진 DB 접속 | Keycloak |
| Keycloak의 DB 비밀번호 | 문자열 | 설치 설정 | Keycloak, PostgreSQL | Keycloak DB 접속 | 앱 |
| PostgreSQL 관리자 비밀번호 | 문자열 | 설치 설정 | PostgreSQL, `backup`(복원도 그 환경으로 돈다) | 첫 시작의 초기화, 백업과 복원 | 앱, Keycloak |
| Keycloak 서비스 계정 비밀(`openit-config`) | 문자열 | 설치 설정 | Keycloak, `keycloak-config`, `keycloak-master` | master realm 관리(realm 적용, 첫 관리자 만들기) | 앱 |
| vLLM 키 | 문자열 | 설치 설정 | 앱, vLLM A·B | 모델 호출 | |
| HF 토큰 | 문자열 | 설치 설정 | 운영자, `models-fetch` | 가중치 내려받기 | 앱, vLLM |
| TLS 인증서·개인 키 | 운영자 공인 인증서 | 서버의 파일(설치 설정이 경로), 프록시에 읽기 전용 마운트. certbot의 인증서면 원본은 `/etc/letsencrypt`(root만)에 있고 deploy hook이 복사한다 | 프록시 | HTTPS | |
| ACME 계정 키(Let's Encrypt) | certbot이 만든 키 | 서버의 `/etc/letsencrypt`(root만 읽음). 어느 컨테이너에도 붙이지 않는다 | 서버의 certbot(root) | 인증서 발급·갱신 요청 서명 | 묶음, 프록시 |

해시: SHA-256(세션 ID, 문진표 내용, PKCE). 난수: `secrets`, Authlib(`SystemRandom`), Keycloak(`SecureRandom`). 앱은 데이터를 암호화하지 않는다.

## 부록 H. 통신 (13.1.1)

| 보내는 쪽 → 받는 쪽 | 내용 | 경계 |
|---|---|---|
| 브라우저 → 프록시 → 앱, Keycloak | HTTPS(웹, 로그인) | 바깥 |
| API 사용자 → 프록시 → Keycloak, 앱 | 토큰 발급, `/api/v1` | 바깥 |
| 앱 → PostgreSQL | 문진·세션·키 | 같은 서버 |
| 앱 → Keycloak(내부 주소) | 토큰, introspection, 로그아웃, Admin REST, 서명 키, 준비 확인 | 같은 서버 |
| Keycloak → PostgreSQL | 계정 | 같은 서버 |
| 앱 → vLLM A·B | `/v1`(준비 확인은 키를 붙인 `/v1/models`) | 같은 서버 |
| `models-fetch` → Hugging Face | 설치와 해시를 바꾼 갱신 때 가중치 두 폴더 내려받기. 묶음에서 바깥으로 나가는 유일한 연결(아래 certbot은 묶음 밖, 서버의 프로그램이다) | 바깥(TLS) |
| vLLM B → vLLM A | 시작 전 `/v1/models` 확인 | 같은 서버 |
| 프록시 → 앱, Keycloak | 바깥 요청을 넘김 | 같은 서버 |
| Let's Encrypt 확인 서버 → 프록시 :80 | HTTP-01 확인: `/.well-known/acme-challenge/<토큰>`의 확인 파일만(4.1.2) | 바깥(HTTP) |
| 서버의 certbot → Let's Encrypt ACME | 인증서 발급과 예약 실행의 갱신. 묶음 밖(서버의 프로그램, root) | 바깥(TLS) |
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
| 저장 암호화 | 없음(설계 §5 판단). 백업도 암호화하지 않고 파일 권한으로 보호한다(ADR 0016). DB의 토큰 암호화를 다시 보는 일은 7단계 뒤로 남겼다 | 비밀번호는 argon2id, 세션 ID는 해시, 토큰은 평문 | 없음 |
| 보존 | 환자가 지울 때까지. 모델 오류 기록은 180일. 문진 삭제는 함께 지움. 백업 회차에는 14일 남음 | 웹 세션은 수명이 지나면 하루 안에 지움. API 키는 폐기 때 | 계정과 함께. Keycloak 사용자 이벤트(IP 포함)는 180일, 관리 이벤트는 기한 없음(Q85). 앱의 IP는 메모리에만 있고 창이 비면 하루 안에, 재시작하면 바로 사라짐 |
| 로그 | 내용 금지 | 값도 해시도 금지 | 앱 로그에 `sub`·아이디·키 이름·IP 금지. Keycloak 이벤트에는 아이디와 IP가 남는다 |
| 접근 | 환자 본인. 관리자는 못 봄. 운영자는 서버 권한 | 해당 쪽만 | 관리자는 Keycloak에서 아이디 |
| 무결성 | DB 트랜잭션 | 서명, 해시 | DB 제약 |
| 최소화 | 문진표의 칸만 | | 가입은 아이디와 비밀번호뿐(Q16) |

백업(매일, 14일, Q27)은 위 데이터를 모두 담는다. 회차 폴더는 0700, 파일은 0600이고 root의 것이다. 서버 밖 사본은 운영자가 같은 수준으로 보호한다(14.2.4, 운영 절차서 2.1절).

## 부록 J. 시간·자원이 많이 드는 기능 (15.1.3, 15.2.2)

| 기능 | 위험 | 방어 |
|---|---|---|
| 턴(A·B 모델 호출, SSE) | GPU 점유, 긴 응답 | 동시 1개 대기열과 "대기 중" 이벤트, 첫 글자 20초, 그 뒤 30초, 출력 상한(A 800, B 152 토큰), 문진당 동시 1개(409), 30/분, 연결이 끊기면 버림 |
| 요청마다 Keycloak 확인 | Keycloak 지연·장애 | 호출 시간 제한 5초, 닿지 않으면 503(열지 않음), `bearer` 60/분 |
| API 키 발급(Keycloak client 생성) | client 쌓임 | 5개, 10/시. 행 없이 남은 client는 경고(`cleanup:rowless_clients`) 뒤 운영자가 `keys sweep`으로 지움 |
| 하루 정리 작업 | Keycloak·DB 지연 | 단계마다 따로 실패, 다음 날 다시 |
| 큰 요청 본문 | 메모리 | 프록시의 본문 크기 제한 64k(`deploy/test_proxy::test_a_large_request_body_is_refused` (통합)) |

SSE는 바로 시작해 대기를 알리므로, 대기 때문에 client 시간 초과가 응답 없이 끝나지 않는다.

## 부록 K. 로그 목록 (16.1.1, 16.2.3)

| 층 | 기록 | 형식 | 저장 | 보존·접근 |
|---|---|---|---|---|
| 앱 | 오류와 보안 사건만. 칸은 시각, 수준, 사건, `session_id`, `turn_seq`, `request_id`, `error_kind`(§9). 접근 로그 없음 | JSON(structlog) | stderr, 컨테이너 로그 | 컨테이너 로그(아래) |
| 앱 DB | 모델 오류 기록(내용 포함) | 표 | PostgreSQL | 180일, 운영자만 |
| Keycloak 사용자 이벤트 | 로그인·키 인증의 성공과 실패, 잠금(아이디, IP 포함). openit realm(realm 파일)과 master realm(일회성 `keycloak-master`) 모두 | Keycloak | DB | 180일(`eventsExpiration`), 관리자 |
| Keycloak 관리 이벤트 | 관리 작업(내용 포함, 비밀은 가림) | Keycloak | DB | 기한 없음(임시 비밀번호의 보완 통제, Q85), 관리자 |
| Keycloak 서버 | 시작과 오류. 두 realm 모두 이벤트 리스너가 없어(`eventsListeners` `[]`) 로그인 실패도 줄을 남기지 않고, 이벤트는 DB에만 저장된다(`deploy/test_realm_apply::test_a_failed_login_is_stored_as_an_event_and_never_logged` (통합)). 기본 리스너 `jboss-logging`은 실패 이벤트를 아이디, IP와 함께 WARN 줄로 남긴다(실측 K25) | 텍스트 | 콘솔, 컨테이너 로그 | 컨테이너 로그 |
| 프록시(nginx) | 오류 로그 `warn` 이상만. 접근 로그는 끄고, 주소별 제한의 거절은 남기지 않는다(`deploy/test_proxy::test_the_proxy_keeps_no_access_log`, `deploy/test_proxy::test_on_limits_login_registration_and_token_by_address` (통합)). 위쪽에 닿지 못함(502, 504), 너무 큰 본문(413) 같은 줄에는 접속 주소, 요청 줄(질의 문자열 포함), 호스트, referrer가 든다 | 텍스트 | stderr, 컨테이너 로그 | 컨테이너 로그 |
| PostgreSQL | 공식 이미지의 기본 설정: 시작과 종료, 접속 인증 실패, 오류와 그 SQL 문 | 텍스트 | stderr, 컨테이너 로그 | 컨테이너 로그 |
| vLLM A·B | 시작, 적재, 오류, 요청마다 접근 로그 한 줄(호출한 주소, 경로, 상태). 2026-11-30 GPU 실행에서 실모델 시험의 말과 문진 시작 한 번에 대해 요청 내용이 든 줄은 0이었다. 문진 하나 전체로는 확인하지 않았다(16.1.1) | 텍스트 | 컨테이너 로그 | 컨테이너 로그 |
| `backup` | 회차 이름, 실패와 그 이유(`pg_dump`의 오류 메시지 등), 다른 회차가 돌아 아무것도 하지 않음. 비밀번호는 남지 않는다(`deploy/test_backup::test_no_password_reaches_the_log` (통합)). 회차 자체는 부록 I | 텍스트 | stderr, 컨테이너 로그 | 컨테이너 로그 |
| `keycloak-master`(일회성) | master 값을 건 결과와 kcadm의 로그인 줄. 운영자가 `run --rm`으로 돌리는 `first-admin.sh`는 첫 관리자의 임시 비밀번호를, 운영 절차서 4절의 kcadm은 새 서비스 계정 비밀을 표준 출력에 낸다. 기본 드라이버에서는 그 컨테이너와 로그가 끝날 때 지워진다(`deploy/test_first_admin::test_the_password_is_left_in_no_log_and_no_container` (통합)) | 텍스트 | 컨테이너 로그 | 컨테이너 로그, `run --rm`은 끝날 때 지워짐 |
| `models-fetch` | 내려받기 결과. 실패는 한 줄이고 토큰은 `***`로 가린다(`deploy/test_models::test_a_download_that_fails_says_why_in_one_line_and_never_the_token` (통합)) | 텍스트 | 컨테이너 로그 | 컨테이너 로그 |

**컨테이너 로그:** 모든 서비스가 Docker `local` 드라이버(`max-size` 10m, `max-file` 5, 컨테이너마다 약 50 MB까지)를 쓴다(`deploy/test_compose_core::test_every_service_rotates_its_log_and_restarts_as_its_kind` (통합)). 컨테이너를 지우면 그 로그도 지워진다. 갱신 명령(`up -d --build --force-recreate`)은 모든 컨테이너를 새로 만들므로, 갱신 전의 로그는 남지 않는다. 읽는 사람은 Docker를 쓸 수 있는 사람(root, docker 그룹)이다(16.4.2). 서버 밖 사본은 운영자가 로그 블록을 바꿔 둔다(16.4.3, 설치 문서 11절). 바꿔도 `keycloak-master`는 `local`에 둔다. 호스트에서 도는 `deploy/restore.sh`와 `deploy/release-check.sh`는 운영자의 터미널에 쓰고 로그를 남기지 않는다. 복원 스크립트는 비밀을 명령줄에 두지 않는다(`deploy/test_restore::test_the_script_puts_no_password_on_a_command_line_and_reads_no_settings_file`).

**§9의 로그 규칙과 다른 곳(2부 설계 §6에서 적기로 함):** "문진 ID, 턴 순번, 요청 ID, 오류 종류, 시각만"은 앱의 로그가 지킨다. 프록시의 오류 줄은 접속 주소, referrer, 질의 문자열을 남긴다. 앱의 `/auth/callback`이 502를 받으면 그 줄에 OIDC `code`와 `state`가 든다. `code`는 한 번만 쓰이고 60초 안에 끝나며(실측 K7), `openit-web`의 client secret과 PKCE 검증값 없이는 토큰으로 바꿀 수 없다(`deploy/test_keycloak_realm::test_web_client_requires_pkce_s256` (통합)). 둘 다 서버 안에서 운영자만 읽는다. Keycloak 서버 로그에는 실패한 로그인의 아이디와 주소가 남지 않는다(위 표).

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
| K13 | 이벤트 종류 `LOGIN`, `LOGIN_ERROR`, `CLIENT_LOGIN`, `CLIENT_LOGIN_ERROR`, `CODE_TO_TOKEN`, `USER_DISABLED_BY_TEMPORARY_LOCKOUT` 등. `LOGIN`에 `auth_method`, `auth_type`, `selected_credential_id`. `eventsExpiration` 없음(그 뒤 7단계 2부가 180일로 정함) |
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
| K25 | (2026-11-30, realm 파일 없이 `start-dev`의 master realm) 틀린 password grant 한 번에 서버 로그에 WARN `[org.keycloak.events]` 줄이 남았다: `type="LOGIN_ERROR"`, `ipAddress`, `error`, `username`. 그 뒤 시험이 openit realm에서도 같은 줄(`realmName="openit"`, `username`, `ipAddress`)을 확인했고, 7단계 2부가 두 realm의 `eventsListeners`를 `[]`로 정해 이 줄이 없어졌다(이벤트는 저장된다, `deploy/test_realm_apply::test_a_failed_login_is_stored_as_an_event_and_never_logged` (통합)) |

## 부록 M. 설치 묶음 (7단계 2부)

`compose.yaml`, `Dockerfile`, `deploy/`. 설계는 [2부 설계](../superpowers/specs/2026-11-29-phase7b-compose-bundle-design.md), realm 적용과 master 관리 화면의 접속은 [ADR 0015](../adr/0015-realm-by-config-cli-and-master-on-loopback.md)다.

| 서비스 | 이미지(판과 digest 고정) | 컨테이너 사용자 | 망 | 게시 포트 |
|---|---|---|---|---|
| `proxy` | nginx 1.30.8 alpine-slim | 주 프로세스 root, 작업 프로세스 `nginx`(이미지 기본) | `edge`, `public` | `0.0.0.0:80`, `0.0.0.0:443`, `127.0.0.1:8443` |
| `app`, `db-upgrade` | 자체 이미지(Python 3.12.16 slim, 웹 빌드는 Node 24.22.3) | `openit`(uid 10001) | `internal`, `edge` / `internal` | 없음 |
| `keycloak`, `keycloak-master` | Keycloak 26.8.2 | uid 1000(이미지 기본) | `internal`, `edge` / `internal` | 없음 |
| `keycloak-config` | keycloak-config-cli 6.6.0-26.8.1 | uid 65534(이미지 기본) | `internal` | 없음 |
| `postgres` | PostgreSQL 18.7 | 시작 스크립트가 `postgres`(uid 999)로 바꿔 돈다 | `internal` | 없음 |
| `backup` | PostgreSQL 18.7(`postgres`와 같은 고정 값) | root(이미지 기본, 진입점은 `bash`) | `internal` | 없음 |
| `vllm-a`, `vllm-b` | vLLM 0.34.0 | root(이미지 기본) | `internal` | 없음 |
| `models-fetch` | vLLM 0.34.0 | root(이미지 기본) | `download` | 없음 |

- 앱이 root가 아님은 시험한다(`deploy/test_app_image::test_runs_as_a_non_root_user`, `deploy/test_compose_core::test_the_app_is_not_root_and_has_no_proxy_settings` (통합)). 다른 서비스의 사용자는 2026-11-30에 이미지 설정으로 확인했다(nginx는 설정 파일의 `user nginx`, PostgreSQL은 돌고 있는 프로세스). vLLM 0.34.0 이미지는 이 PC에 없어, 이 PC의 0.33.0 이미지(사용자 없음 = root)로 보았다.
- 공식 이미지의 사용자는 그대로 둔다(2부 설계 §12). 사용자 이미지를 만들면 판 관리가 늘어난다(요구사항 §0). nginx는 주 프로세스가 root라 80·443을 열고 소유자만 읽는 키를 읽는다. vLLM과 `models-fetch`는 내부망 또는 내려받기 망에만 있고 게시 포트가 없다. `read_only`, `cap_drop`, `no-new-privileges`는 어느 서비스에도 두지 않았다. 남은 위험: 이 컨테이너들의 코드가 뚫리면 컨테이너 안의 root다.
- 망: `internal`과 `edge`는 바깥 통신이 없는 망(`internal: true`)이다. `public`은 프록시가 접속을 받는 망이고, `download`는 `models-fetch`가 Hugging Face로 나가는 망이다(13.2.4, `deploy/test_compose_core::test_only_the_proxy_publishes_and_only_it_leads_outside` (통합)).
- 필요한 Docker: 일반 리눅스는 Docker Engine 28 이상이다. 그 전 판에서는 같은 네트워크의 다른 기기가 127.0.0.1에 게시한 포트에 닿아, 8443의 master 관리 화면이 서버 밖에 열린다(Q91, Q94, ADR 0015). Docker Desktop(WSL 통합)에서는 127.0.0.1만 열림을 이 PC에서 확인했다(2부 설계 §6). 묶음을 돌려 본 판은 Docker Desktop의 Compose 2.40.3, Engine 28.5.1과 GPU 서버의 Compose v5.7.1, Engine 29.9.3이다. 설치 문서 1.1절은 시험한 판 가운데 낮은 쪽인 Compose 2.40.3 이상을 요구한다. 하한을 찾은 것은 아니다.
- 게시 포트는 IPv4뿐이다(부록 B).
- 출시 점검의 Trivy 0.76.2(ghcr.io, 판과 digest 고정)는 묶음에 들지 않는다. 출시하는 사람이 호스트에서 돌리고, Docker 소켓 없이 이미지를 레지스트리에서 digest로 읽는다(15.1.2, 운영 절차서 3절).
