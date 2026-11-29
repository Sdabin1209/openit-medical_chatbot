# 환자 OTP는 선택으로 두고, ASVS 6.3.3은 근거와 보완 통제를 남긴 예외로 한다

ASVS 5.0.0 6.3.3(L2) 원문은 다음과 같다.

> Verify that either a multi-factor authentication mechanism or a combination of single-factor authentication mechanisms, must be used in order to access the application. For L3, one of the factors must be a hardware-based authentication mechanism which provides compromise and impersonation resistance against phishing attacks while verifying the intent to authenticate by requiring a user-initiated action (such as a button press on a FIDO hardware key or a mobile phone). Relaxing any of the considerations in this requirement requires a fully documented rationale and a comprehensive set of mitigating controls.

요구사항은 OTP를 원하는 사람만 쓰게 한다(Q16). 그래서 환자는 비밀번호 하나로도 들어올 수 있고, 이 요구를 완화한다. 원문의 마지막 문장이 요구하는 근거와 보완 통제를 여기에 남긴다(요구사항 §10, Q71).

- **환자:** OTP는 선택이다(Q16). 계정 화면에서 켠 사람에게는 로그인할 때 묻는다.
- **관리자:** OTP가 필수다(Q83). `deploy/keycloak/openit-realm.json`의 조건부 브라우저 흐름 `openit browser`가 `realm-management.manage-users` 역할을 가진 사용자에게 OTP를 요구하고, 설정이 없으면 먼저 설정하게 한다(`openit browser admin OTP`). password grant 흐름 `openit direct grant`에도 같은 조건을 두었고, password grant를 여는 client는 없다(`admin-cli`도 끔). 관리 화면(`security-admin-console`)은 쿠키 단계가 없는 전용 흐름 `openit admin console`에 묶어 같은 OTP 규칙을 두고, 기존 SSO 세션을 쓰지 않는다(Q87). 그래서 관리 화면을 열거나 새로고침할 때마다 비밀번호(와 OTP)를 다시 묻는다. 시험: `tests/deploy/test_keycloak_realm.py`의 `test_admin_needs_totp_setup`, `test_first_admin_finishes_the_totp_setup`, `test_admin_with_otp_finishes_login_after_the_code`, `test_admin_console_flow_has_no_cookie_step`, `test_admin_granted_during_a_session_logs_in_again_and_sets_up_otp`, `test_admin_with_a_session_enters_password_and_code_at_the_console`.

## 근거

- 환자 OTP를 선택으로 두는 것은 사용자의 결정이다(Q16, Q71).
- 가입에서 받는 것은 아이디와 비밀번호뿐이고 이름이 없다. 다만 문진 내용은 건강 정보라 아래 통제를 둔다.
- 관리자 승인은 접근 통제이고 인증 요소가 아니므로 두 번째 요소로 세지 않는다.

## 보완 통제

| 통제 | 있는 곳 |
|---|---|
| 비밀번호 15자 이상, 아이디·이메일과 같지 않음, 최근 3개 재사용 금지, 차단 목록 | realm `passwordPolicy`. 차단 목록 `deploy/keycloak/openit-common-passwords.txt`는 아직 시험용이고 운영 목록은 7단계 |
| 로그인 잠금(계정별. 실패 5회부터 늘어나는 대기, 영구 잠금 없음) | realm `bruteForceProtected`, `failureFactor` |
| 가입만으로는 문진하지 못함(관리자가 `patient` 역할을 줘야 함) | realm 기본 역할에 `patient` 없음, `application/auth.py` |
| 요청마다 introspection과 지금 역할 확인, 회수·비활성화 즉시 차단, Keycloak에 닿지 않으면 거절 | `application/auth.py`(ADR 0005) |
| 세션 수명: 비활동 30분, 최대 12시간, 접근 토큰 5분 | realm `ssoSession*`, `accessTokenLifespan`; `interfaces/settings.py`, `application/auth.py` |
| 토큰은 서버에만, `__Host-` 세션 쿠키, CSRF 토큰 | `interfaces/api/auth.py`, `login.py`(ADR 0002, 0011) |
| 웹 토큰의 역할은 `patient`뿐이고 audience는 `openit-backend`뿐(Q87) | realm `openit-web`의 `fullScopeAllowed` 거짓과 `scopeMappings` |
| refresh 토큰 회전(재사용 0). 쓴 토큰을 다시 쓰면 그 로그인이 폐기됨(Q87) | realm `revokeRefreshToken`; 앱의 세션별 갱신 잠금 `application/auth.py` |
| 앱 경로의 속도 제한(앱의 `/auth/login`·`/auth/callback`과 Bearer 확인은 주소별, 턴·문진 시작·키 발급은 환자별). Keycloak의 로그인·가입 화면에는 걸리지 않는다 | `interfaces/api/rate_limit.py` |
| 앱 로그인마다 다시 인증(`prompt=login`을 보내고 ID 토큰의 `auth_time`을 확인, 시계 오차 5초), 비밀번호·OTP를 바꾸거나 지우는 계정 화면은 다시 인증 | `interfaces/api/login.py`; realm `requiredActions`의 `max_auth_age` |
| API 키는 웹 세션에서만 발급·폐기, 환자당 5개, 폐기 즉시 무효 | `interfaces/api/account.py`, `application/api_keys.py` |
| 로그인과 관리 작업 기록 | realm `eventsEnabled`, `adminEventsEnabled`, `adminEventsDetailsEnabled` |
| 누구나 OTP를 켤 수 있음 | Keycloak 계정 화면 |

크리덴셜 스터핑(많은 계정에 한 번씩)과 자동 가입을 막는 통제는 아직 없다. 계정별 잠금은 이를 막지 못한다. 7단계가 프록시를 Caddy에서 nginx로 바꿔 `limit_req`로 막는다(ASVS 2.4.1, 6.1.1, 6.3.1; 판정 R22, Q87; 비교는 `../research/reverse-proxy-choice.md`).

API 키는 기계 자격 증명(Keycloak이 만든 긴 client secret)이다. 환자가 켠 OTP는 키 인증에는 적용되지 않는다. 대신 키는 웹 로그인 세션에서만 만들 수 있고 앱은 그 로그인을 위한 인증이 아니면 거절하므로(`interfaces/api/test_login_routes::test_authentication_from_before_the_login_is_refused`, `e2e/test_login_flow::test_login_with_prompt_taken_out_is_refused`), OTP를 켠 뒤의 새 로그인에서는 OTP를 거친 사람만 키를 만든다(다시 인증할 때 OTP를 묻는다: `deploy/test_keycloak_realm::test_reauthentication_asks_an_otp_user_for_the_code`). 예외는 시계 오차 5초 안에 앞선 인증뿐이다. 인증 경로 전체는 [ASVS 점검표](../security/asvs-5-l2.md) 부록 D에 있다.

## 남은 위험

1. **임시 비밀번호(Q85, 받아들임).** 관리자는 임시 비밀번호를 발급할 수 있으므로(Q42) 그 값으로 환자 계정에 들어갈 수 있다. 대리 로그인을 막아도 이 길은 남는다. 그 환자가 OTP를 켰어도 관리자는 OTP 자격 증명을 지울 수 있다.
   - 통제: 관리 이벤트 기록이 누가 언제 비밀번호를 바꿨는지 남긴다. 임시 비밀번호는 다음 로그인 때 반드시 바꾸게 한다(환자의 옛 비밀번호가 더는 통하지 않아 드러난다. 다만 그 사이에 만든 API 키는 남는다, 아래 4). 관리자는 `impersonation`, `realm-admin`, `manage-realm`을 스스로 얻지 못한다. 시험: `test_admin_can_grant_revoke_unlock_and_set_temporary_password`, `test_admin_cannot_impersonate_or_gain_realm_admin`.
2. **관리자 권한을 받기 전에 관리 화면에서 받은 토큰.** 관리 화면은 SSO 세션을 쓰지 않는 전용 흐름이라(Q87), OTP 없이 로그인해 있던 사람을 `openit-admins`에 넣어도 그 SSO 세션으로는 관리 화면이 열리지 않는다(`test_admin_granted_during_a_session_logs_in_again_and_sets_up_otp`). 남는 것: 권한을 받기 **전에** 관리 화면에 비밀번호만으로 로그인한 사람은 그 화면의 토큰을 가진다. 관리 API는 토큰을 쓸 때의 역할을 보므로, 권한을 준 뒤에는 같은 접근 토큰과 갱신한 토큰이 OTP 없이 관리 권한으로 통한다(26.8.2 실측: 403이던 것이 200). 그 창은 세션 수명(비활동 30분, 최대 12시간)까지다.
   - 통제(Q87, 운영 절차는 7단계 문서): 관리자는 새 전용 계정으로 만들고, 첫 로그인 전에 `openit-admins`에 넣는다. 환자 계정이나 로그인한 적 있는 계정을 관리자로 올리지 않는다. 어기고 올렸으면 바로 그 사용자의 Sessions에서 Logout all sessions(또는 `POST /admin/realms/openit/users/{id}/logout`)를 한다.
3. **`openit-backend` 비밀값 유출.** API 키 client를 만들기 위해 `openit-backend`는 `manage-clients`를 가진다(5단계 설계 §4). 이 비밀값이 새면 아무 client나 고칠 수 있다. `admin-cli`의 password grant를 켜거나, client의 흐름 지정을 바꿔 Q83의 관리자 OTP를 풀 수 있고, `openit-web`이나 관리 화면의 리디렉트 URI를 바꿔 인가 코드를 가로챌 수 있다. 곧 "키를 만들 수 있다"보다 크다.
   - 통제: 비밀값은 설치 설정과 앱 프로세스에만 있고(`SecretStr`, 로그에 넣지 않음), client 변경은 관리 이벤트에 남는다. 유출이 의심되면 바로 바꾼다.
   - 결정(사용자, Q87): 받아들이고 관리한다. 7단계 문서에 비밀값의 무작위 생성, 파일 권한, 교체 주기, 관리 이벤트 확인을 둔다. fine-grained admin permissions v2로는 이 권한을 `key-` client에 좁힐 수 없다([결정 자료](../research/asvs-exception-options.md) 17번).
4. **API 키는 비밀번호를 다시 설정하거나 바꿔도 남고, 회수와 비활성화는 키를 잠시 막을 뿐이다(Q86으로 운영자 명령을 둔다).** 키 인증은 키 행, 주인의 `enabled`, 지금 역할만 본다(`application/auth.py`의 `authenticate_bearer`). 그래서 임시 비밀번호(Q85)나 훔친 비밀번호로 한 번 로그인한 사람은 키를 만들어, 환자가 비밀번호를 바꾸고 다른 세션을 끝낸 뒤에도 API로 환자의 문진을 읽고 쓸 수 있다. Keycloak의 관리 이벤트에 키 client를 만든 쪽은 `openit-backend`로 남아 누구였는지 드러나지 않고, 환자에게 알리는 것도 없다. Q85에서 받아들인 위험보다 넓다.
   - **회수와 비활성화는 폐기가 아니다.** `patient` 역할을 빼거나 계정을 꺼도 키 행(`api_keys`)과 Keycloak의 key client는 남는다. 다시 승인하거나 켜면 같은 비밀값이 그대로 되살아난다. 그래서 침해된 계정을 "회수, 비밀번호 재설정, 재승인"으로 되돌리면 공격자의 키가 건강 정보에 다시 닿는다. Keycloak의 `key-<uuid>` client에는 주인도 이름도 없어(판정 R8) Keycloak에서는 누구의 키인지 알 수 없고, 환자의 키를 지우는 운영자 명령은 Q86 전에는 없었다.
   - 통제: 역할 회수와 비활성화는 그 동안 키를 바로 막는다(`adapters/keycloak/test_provider::test_role_removal_blocks_web_and_key_at_once`, `application/test_auth::test_bearer_paths`). 승인된 환자는 자기 키를 보고(`GET /account/api-keys`) 폐기할 수 있다(`DELETE`, `interfaces/api/test_account_routes::test_api_key_routes_issue_list_revoke`). 회수된 환자는 이 경로를 쓰지 못한다. 화면은 6단계다.
   - 통제(Q86, 운영 절차는 7단계 문서, 판정 R27): 운영자는 서버에서 `openit-admin keys revoke --owner <Keycloak 사용자 ID>`로 한 환자의 키를 모두 지운다. ID는 Keycloak 관리 화면의 그 사용자 페이지에서 읽는다. 순서는 (1) `patient` 역할을 먼저 뺀다(새 키 발급이 막힌다), (2) `keys revoke`, (3) 그 사용자의 Logout all sessions(Q87), (4) 비밀번호 재설정, (5) 다시 승인이다. 명령은 앱과 다른 프로세스라 앱의 잠금을 공유하지 않으므로, 역할을 먼저 빼는 순서가 그 틈을 막는다. 순서는 명령이 강제하지 않고 절차가 지킨다. 종료 코드는 0 폐기함, 1 그 주인의 키 없음, 2 설정 오류, 3 인증 서버 실패(남은 키 수를 알리며, 지운 것은 그대로 지워진 채 남는다). 또는 회수하기 전에 환자가 먼저 폐기한다.
   - 결정(사용자, Q86): 위 운영자 명령을 둔다. 비밀번호를 다시 설정할 때 키를 자동으로 폐기하지는 않는다.
   - 일일 정리와 행 없는 key client(사용자 결정 Q93): 정리는 시작할 때와 매일 돌며 주인이 없어진 키 행과 그 client만 지운다. 행이 없는 `key-` client는 자동으로 지우지 않고 `cleanup:rowless_clients` 경고만 남긴다. 빈 데이터베이스, 새 데이터베이스, 남의 데이터베이스, 옛 백업을 되살린 데이터베이스는 정상 상태의 인증 서버와 구별되지 않고, 지운 키는 되살릴 수 없기 때문이다. 운영자가 `openit-admin keys sweep`으로 행 없는 client ID와 데이터베이스가 아는 client 수를 보고, 맞다고 판단하면 `openit-admin keys sweep --delete`로 지운다. `--delete`는 데이터베이스가 인증 서버의 key client를 하나도 모르면 거부하고(종료 코드 4), 10초 기다린 뒤 client마다 지우기 직전에 행을 다시 읽어 그때도 행이 없는 client만 지운다(앱에서 발급 중인 키를 잃지 않으려고). 데이터베이스나 인증 서버의 실패는 종료 코드 3이며 "할 일 없음"으로 보이지 않는다. 백업을 되살린 뒤에는 개수가 아니라 ID를 비교한다(`select client_id from api_keys`와 Keycloak 관리 화면의 `key-` client 목록). client가 없는 행은 해롭지 않다.
5. **열려 있는 브라우저에서 OTP 삭제(7단계까지).** Keycloak 계정 REST API는 SSO 세션만으로 받은 토큰으로 OTP 자격 증명을 재인증 없이 지운다(`deploy/test_keycloak_realm::test_account_rest_removes_otp_without_reauthentication`). 비밀번호는 이렇게 바꾸거나 지우지 못한다.
   - 통제(7단계, 판정 R23): 계정 화면은 이 요청을 쓰지 않으므로 nginx에서 `DELETE` `/realms/openit/account/credentials/*`와 `/realms/openit/account/v1alpha1/credentials/*`를 끝의 `/` 유무와 함께 막는다(ASVS 7.5.1).

4와 5는 6.3.3 예외의 결정이 아니라 인증 경로에서 함께 드러난 위험이라 여기에 모은다.

이 결정의 범위는 openit realm이다. Keycloak의 master realm 관리자(bootstrap)는 Q83 밖이며 7단계 설치 절차에서 다룬다.

## 예외 검토 결정(2026-11-29, Q87)

사용자가 [점검표](../security/asvs-5-l2.md)의 20건을 항목별로 정했다. 이 문서의 인증 경로에 닿는 것은 아래다.

- 고침: 관리 화면 전용 흐름과 새 전용 관리자 계정(위 2), refresh 토큰 회전(판정 R5를 뒤집음), 웹 토큰의 역할을 `patient`로 좁힘, 로그인 `auth_time`의 시계 오차 5초.
- 받아들임: TOTP 앞뒤 한 칸(6.5.5), OTP 삭제 화면에 '다른 세션 로그아웃' 없음(7.4.3, 6단계가 안내), 계정 화면의 세션 종료에 재인증 없음(7.5.2), 계정 비활성화 뒤 SSO 세션(7.4.2, 사고 대응에 Logout all sessions).

## Considered Options

- 환자에게도 OTP 필수: ASVS를 그대로 충족하지만 Q16과 어긋난다.
- 관리자 OTP도 선택: 관리자 계정 하나가 모든 환자의 승인과 비밀번호를 다루므로 버렸다(Q83).
