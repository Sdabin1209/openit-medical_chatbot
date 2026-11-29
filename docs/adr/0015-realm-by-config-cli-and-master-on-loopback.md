# realm은 keycloak-config-cli 하나로 적용하고, master 관리 화면은 서버 자신에서만 연다

openit realm은 처음 설치와 갱신 모두 keycloak-config-cli 하나가 `deploy/keycloak/openit-realm.json`에서 적용한다. Keycloak은 `--import-realm` 없이 `start`하고, 일회성 서비스 `keycloak-config`가 `up`마다 돈다. 바뀌지 않은 파일도 다시 적용하고(`IMPORT_CACHE_ENABLED=false`), 모든 종류를 `no-delete`로 두어 파일에 없는 것(환자·관리자 계정, 앱이 만든 `key-<uuid>` client, 운영자가 만든 것)을 지우지 않는다(`deploy/keycloak/config-cli.settings`). config-cli는 Keycloak이 첫 시작 때 `KC_BOOTSTRAP_ADMIN_CLIENT_ID/SECRET`으로 만드는 master realm의 서비스 계정 client `openit-config`로 로그인한다. 사람 bootstrap 관리자는 만들지 않는다(ASVS 6.3.2). config-cli가 하지 못하는 master realm의 값(frontend URL, 화면 CSP, 이벤트 저장과 리스너 없음)은 같은 client로 kcadm 일회성 `keycloak-master`가 요청 하나로 바꾼다. 주소를 바꾸면 쓰던 토큰의 발급자가 바뀌어 config-cli의 다음 요청이 401이 되기 때문이다.

master realm과 그 관리 화면은 인터넷에서 열지 않고 서버 자신에서만 연다(사용자 결정 Q94). 프록시의 443은 인증 도메인에서 openit realm과 openit 관리 화면이 쓰는 경로만 허용 목록으로 열고, 두 번째 리스너 `127.0.0.1:8443`이 모든 경로를 연다. master의 frontend URL은 `https://<인증 도메인>:8443`이다. 두지 않으면 Keycloak이 관리 화면의 주소를 443으로 만들어, 서버에서도 막힌 공개 주소로 넘어간다. 운영자는 서버에서(원격이면 SSH 터널로 8443을 넘겨) 그 컴퓨터의 hosts에 인증 도메인을 127.0.0.1로 적고 연다. 일반 리눅스는 Docker Engine 28 이상이어야 한다. 그 전 판에서는 같은 네트워크의 다른 기기가 127.0.0.1에 게시한 포트에 닿는다.

대가:

- `openit-config`는 master realm 전체 관리 권한을 계속 갖는다. 비밀은 `.env`와 그것을 받는 세 서비스(`keycloak`, `keycloak-config`, `keycloak-master`)에만 있고, 앱은 갖지 않으며, master는 밖에서 닿지 않는다.
- Keycloak은 이 비밀을 첫 시작 때만 읽는다. `.env`에서만 바꾸면 다음 갱신의 config-cli가 2분쯤 다시 시도한 뒤 실패하고, 앱이 시작되지 않는다. 프록시는 건강한 앱을 기다리므로 8443도 함께 닫힐 수 있다. 그때는 `docker compose up -d --no-deps proxy`로 프록시만 띄워 master에서 비밀을 고친다(3부 운영 문서).
- `no-delete`라서 파일에서 뺀 것이 설치된 realm에서 늘 빠지지는 않는다(scope mapping 등, `config-cli.settings`의 설명). 그런 변경에는 갱신과 따로 단계를 둔다.
- 서버 자신을 위한 8443에는 주소별 제한이 없다.

## Considered Options

- 처음은 Keycloak의 `--import-realm`, 갱신은 config-cli: 가져오기는 realm이 없을 때만 돌아 처음과 갱신의 경로가 달라진다. `--import-realm`은 Admin API의 검사(인증기 설정 별칭의 `:`)를 거치지 않아, 막힘이 첫 갱신 때에야 드러난다(`docs/research/compose-bundle.md` 4.3절).
- kcadm 스크립트로 realm 전체를 적용: 파일과 realm의 차이를 찾고 다시 적용해도 같은 결과가 되게 하는 일을 직접 짜야 한다. 직접 만든 설치 도구가 된다(요구사항 §0.1, Q59).
- 사람 임시 관리자(`KC_BOOTSTRAP_ADMIN_USERNAME/PASSWORD`)로 config-cli 로그인: 6.3.2대로 지우면 다음 갱신이 로그인하지 못해 앱이 뜨지 않고, 남기면 OTP 없는 기본 관리자가 된다.
- master 관리 화면을 443에 두고 접속 주소로 허용: Docker Desktop에서는 모든 접속이 같은 주소로 보여(ADR 0014) 허용 목록이 아무것도 가리지 못한다.
