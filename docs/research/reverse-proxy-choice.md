# 리버스 프록시 선택: nginx, Traefik, HAProxy, Caddy 비교

조사일: 2026-11-29. 7단계(배포)에서 쓸 단일 리버스 프록시를 고른다. 선택 규칙은 사용자 결정이다: **대안이 필요한 기능을 모두 하면서 결합성이 더 좋으면 그것을 쓰고, 기능이 같지 않으면 nginx를 쓴다.** (`asvs-exception-options.md` "사용자 결정 기록" 18번)

**확인 표시**
- **[실측]** 이번에 일회용 컨테이너에 실제 요청을 보내 확인함
- **[소스]** 설치된 라이브러리 소스를 읽음
- **[문서]** 공식 문서나 공지만 읽음
- **[미확인]** 확인하지 못함

## 1. 결론

**nginx를 쓴다.** 핀: `nginx:1.30.8-alpine-slim@sha256:e9eaa7298465eab06d618c51556fdcf3fb5061f9ff40bd28ee898fbd7ee7f900` (stable).

- **Caddy**(제3자 모듈 없음)는 속도 제한이 없어 탈락이다.
- **Traefik**은 필요한 기능을 대부분 한다. 그러나 "Keycloak이 안 보낸 머리글만 붙이기"가 안 되고, 요청을 거절하는 기능을 "아무도 통과 못 하는 허용 목록"으로 우회해야 한다. 장점인 Docker 자동 연동은 Docker 소켓을 넘겨야 해서 쓰지 않는 편이 낫다. 소켓을 빼면 결합성이 더 좋다고 할 근거가 남지 않는다.
- **HAProxy**는 거의 다 한다. 그러나 요청 본문 **크기 제한 설정이 없다.** 길이를 알리지 않은 요청을 통째로 거절하는 방식으로만 막을 수 있다. 결합성(설정 방식, Compose 연동)은 nginx와 비슷하고 더 낫지 않다.

두 대안 모두 "모든 기능 + 더 나은 결합성"을 채우지 못하므로 규칙에 따라 nginx다. nginx가 모든 면에서 낫다는 뜻은 아니다. nginx가 뒤지는 점은 4장에 적었다.

**프록시 선택과 별개로 먼저 알아야 할 것:** 이 PC(WSL2 + Docker Desktop 4.50.0)에서는 어느 프록시든 **접속자의 진짜 주소를 보지 못한다** [실측]. 그 환경에서는 주소별 속도 제한이 "모두 합쳐 한 통"이 된다(6장).

## 2. 프록시가 해야 하는 일

| # | 기능 | 근거 |
|---|---|---|
| F1 | 운영자 인증서로 TLS 종단(공인 인증서) | 요구사항 §9, ASVS 12.2.1, 12.2.2 |
| F2 | TLS 1.2·1.3만, 권장 암호 스위트만 | 12.1.1, 12.1.2 |
| F3 | 호스트 분기(`<domain>`은 앱, `auth.<domain>`은 Keycloak), 모르는 호스트 거절 | Q84, 3.5.4 |
| F4 | 80은 사람용 화면만 HTTPS로 이동, `/api`는 거절 | 4.1.2, 12.2.1 |
| F5 | 모든 응답에 HSTS(1년, 하위 도메인), nosniff, Referrer-Policy, CSP `frame-ancestors`, API 응답에 `sandbox` | 3.2.1, 3.4.1, 3.4.4~3.4.6 |
| F6 | `X-Forwarded-*`를 덮어쓰고, 앱과 Keycloak에 진짜 접속 주소 전달 | 4.1.3, 15.3.4, carryover |
| F7 | `auth.<domain>`의 login-actions(로그인·OTP), 가입, 토큰 주소에 주소별 속도 제한 | 2.4.1, 6.1.1, 6.3.1, 판정 R22 |
| F8 | 계정 REST의 OTP 삭제 네 경로에 `DELETE` 차단(`/realms/openit/account[/v1alpha1]/credentials/*`, 끝 `/` 유무) | 7.5.1, 판정 R23(출시 관문) |
| F9 | `/readyz`를 밖에서 차단. Keycloak 관리·지표 포트는 열지 않음 | 13.4.5 |
| F10 | 요청 본문 크기 제한 | 15.2.2 |
| F11 | SSE(`text/event-stream`, POST) 버퍼링 없음, 긴 침묵에도 끊지 않음 | ADR 0008, carryover |
| F12 | 접속자가 끊으면 앱까지 전달 | carryover, 요구사항 §4(세지 않는 실패) |
| F13 | TRACE 차단, 디렉터리 목록 없음, 응답 캐시 없음, 요청 밀반입 방지 | 13.4.3, 13.4.4, 14.2.2, 4.2.1 |
| F14 | 접속 로그 통제(JSON, UTC, OIDC `code`·`state` 같은 질의 문자열 제외) | 16.1.1, 16.2.3, 16.2.4, 설계 §15.16 |
| F15 | Compose healthcheck | 요구사항 §9 |
| F16 | 설치처 값(도메인, 인증서)을 설정에 넣기. 설치 도구나 직접 빌드 없음 | §0.1, §9, Q59 |
| F17 | 인증서 교체와 설정 재적용. 컨테이너를 다시 만든 앱·Keycloak을 따라감 | 운영 |

있으면 좋은 것(필수 아님): `/admin`을 허용 주소로 제한(`asvs-exception-options.md` 5번), 429에 `Retry-After`, IPv6를 /64 단위로 세기(앱의 판정 R15와 같은 취지).

## 3. 비교 결과

시험 판: nginx 1.30.8(Debian판과 alpine-slim판), Traefik 3.8.0, HAProxy 3.4.8, Caddy 2.11.9. 모두 Docker 공식 이미지 그대로이고 추가 모듈은 없다.

표기: **됨**(표준 설정), **우회**(되지만 돌아가는 설정이나 제약이 있음), **안 됨**.

| # | nginx | Traefik | HAProxy | Caddy |
|---|---|---|---|---|
| F1 TLS | 됨 [실측] `ssl_certificate` | 됨 [실측] `tls.certificates` | 됨 [실측] `bind ... ssl crt`(키는 `<crt>.key`) | 됨 [실측] `tls cert key` |
| F2 판·스위트 | 됨 [실측] `ssl_protocols`, `ssl_ciphers`를 **반드시 적는다** | 됨 [실측] `tls.options` | 됨 [실측] `ssl-default-bind-*` | 됨 [실측] 기본값 |
| F3 호스트 | 됨 [실측] `server_name`, `ssl_reject_handshake` | 됨 [실측] `Host()`, `sniStrict` | 됨 [실측] `hdr(host)`, `strict-sni` | 됨 [실측] (모르는 Host는 빈 200. 받아 버리는 규칙 필요) |
| F4 80 포트 | 됨 [실측] `/api` 403, 그 밖 308 | 우회 [실측] 거절용 라우터 필요 | 됨 [실측] | 시험 설정에서는 `/api`도 이동됨 [실측]. `handle`로 고칠 수 있음 [미확인] |
| F5 보안 머리글 | 됨 [실측] `add_header ... always`, `map`으로 "없을 때만" | **우회** [실측] 덮어쓰기만 됨. "없을 때만"이 없음 | 됨 [실측] `http-after-response ... unless` | 됨 [실측] `?Header`. 413 응답에는 빠짐(`handle_errors` 필요 [미확인]) |
| F6 전달 머리글 | 됨 [실측] `proxy_set_header`. `Forwarded`, `X-Real-IP`, `X-Forwarded-Prefix`는 따로 비움 | 됨 [실측] 기본으로 덮어씀 | 됨 [실측] `del-header`, `set-header`. `X_Forwarded_For`(밑줄)는 따로 지워야 함 | 우회 [실측] `Forwarded`, `X-Real-IP`, `X-Forwarded-Port`, `-Prefix`가 그대로 감. 따로 지움 |
| F7 속도 제한 | 됨 [실측] `limit_req` | 됨 [실측] `rateLimit` | 됨 [실측] stick table | **안 됨** [실측] 모듈 없음 |
| F8 DELETE 차단 | 됨 [실측] 정규식 `location` + `if` | 우회 [실측] 라우터 + 허용 목록 | 됨 [실측] `path,url_dec` + ACL | 됨 [실측] |
| F9 `/readyz` | 됨 [실측] | 우회 [실측] 같은 방식 | 됨 [실측] | 됨 [실측] |
| F10 본문 제한 | 됨 [실측] `client_max_body_size`. 길이 없는 요청도 413 | 됨 [실측] `buffering`(+`disableResponseBuffer`) | **우회** [실측] 아래 3.2 | 됨 [실측] `request_body` |
| F11 SSE | 됨 [실측] 앱의 `X-Accel-Buffering: no`를 따르고, `proxy_buffering off`도 가능 | 됨 [실측] | 됨 [실측] | 됨 [실측] |
| F12 끊김 전달 | 됨 [실측] HTTP/1.1, HTTP/2 연결 종료, HTTP/2 스트림 취소 | 됨 [실측] 같음 | 됨 [실측] 같음 | 됨 [실측] 같음 |
| F13 TRACE 등 | 됨 [실측] TRACE 405(내장) | 우회 [실측] 라우터로 403 | 됨 [실측] 405 | 됨 [실측] 405 |
| F14 로그 | **우회** [실측] 접속 로그는 됨. 오류 로그는 질의 문자열을 뺄 수 없음 | 됨 [실측] `queryParameters.defaultMode: drop` | 됨 [실측] `%HPO` | 됨 [실측] 접속 로그 `query` 필터(오류 로그는 [미확인]) |
| F15 healthcheck | 됨 [실측] `wget` | 됨 [실측] `traefik healthcheck` | 우회 [실측] 이미지에 `curl`·`wget` 없음(`bash`의 `/dev/tcp`) | 됨(`wget` 있음 [실측]) |
| F16 설치처 값 | 됨 [실측] `templates/*.template`(envsubst) | 됨 [실측] 파일 provider의 `{{ env }}` | 됨 [실측] `"${VAR}"` | 됨 [실측] `{$VAR}` |
| F17 교체·추종 | 됨 [실측] `nginx -s reload`, `resolve` | 우회 [실측] 인증서 파일만 바꾸면 안 읽음 | 됨 [실측] `HUP`, `resolvers` | [미확인] |

### 3.1 시험에서 실제로 보낸 것

- **F8 경로 변형** [실측]: 네 경로 그대로와 `//`, `%61ccount`, `x/..`, `./`, `%2e%2e`, `%2F`, `;a=b`, 대소문자 변형. 네 경로는 네 프록시 모두 막았다.
- **실제 Keycloak 26.8.2가 받는 표기** [실측]: 계정 토큰으로 직접 보내 보니 정상 표기(끝 `/` 유무, `v1alpha1`)만 자원에 닿았다. `//`, `%xx`, `..`, `;` 변형은 400, `%2F`와 대문자 변형은 404였다. `X-HTTP-Method-Override: DELETE`를 단 POST는 405였다. 그래서 프록시는 정상 표기를 확실히 막으면 된다. Keycloak을 올릴 때 다시 확인한다.
- `;`가 든 경로는 nginx 기본 매칭을 지나간다 [실측]. Keycloak이 400으로 거절하지만, `auth.<domain>`에서는 `;`가 든 경로를 400으로 거절해 둔다.
- `/readyz;x`와 `/READYZ`는 앱까지 간다 [실측]. 앱에 그런 경로가 없어 404다 [소스].
- **속도 제한** [실측]: 시험 값(로그인 30/분, 가입 10/분, 토큰 60/분)에서 한도를 넘으면 429. nginx, Traefik, HAProxy는 `%72egistration`, `//realms/...`도 같은 통에 셌다(Traefik에서 통과한 1건은 그사이 다시 찬 몫이다). 같은 시험의 다른 경로(`certs`)는 제한되지 않았다. 값은 시험용이며 운영 값은 7단계가 정해 점검표 부록 B에 적는다.
- **SSE** [실측]: 0.5초 간격 이벤트가 0.5초 간격으로 도착했다. 75초 침묵 뒤에도 이어졌다(읽기 시간 초과를 120초로 둠). 앱은 15초마다 ping을 보내고 `X-Accel-Buffering: no`를 붙인다 [소스: FastAPI 0.165.0 `routing.py`]. nginx는 이 머리글이 없고 `proxy_buffering off`도 없으면 끝까지 모았다가 보낸다 [실측].
- **요청 밀반입** [실측]: `Content-Length`와 `Transfer-Encoding`을 함께 보내면 nginx만 400으로 거절했다. Traefik, HAProxy, Caddy는 한쪽으로 정리해 상류에 넘겼다. 서로 다른 `Content-Length` 두 개를 보낸 요청과 콜론 앞에 공백을 둔 머리글은 네 프록시 모두 400이었다. 이것은 전체 밀반입 시험이 아니다.
- **디렉터리 목록, 응답 캐시:** 어느 후보의 시험 설정도 파일을 내주거나 캐시를 켜지 않는다. 별도 시험은 하지 않았다 [미확인].
- **실제 Keycloak 뒤의 nginx** [실측]: 로그인 화면과 틀린 비밀번호 전송이 동작했다. Keycloak 이벤트의 `ipAddress`는 위조한 `X-Forwarded-For`가 아니라 프록시가 넣은 값이었다(`KC_PROXY_HEADERS=xforwarded`, `KC_HTTP_ENABLED=true`).

### 3.2 HAProxy의 본문 크기 제한 [실측]

| 설정 | 결과 |
|---|---|
| `req.body_size gt 65536`(기본 버퍼) | 길이를 알리지 않은(chunked) 100KB, 1MB가 **통과** |
| 버퍼 128KB + `wait-for-body` | HTTP/1.1 chunked는 413. **HTTP/2에서 `content-length` 없는 1MB는 통과** |
| `content-length` 없는 POST·PUT·PATCH 거절 | 막힘. 다만 "크기 제한"이 아니라 작은 chunked 요청도 400 |

마지막 방식은 브라우저의 보통 요청에는 문제가 없을 것으로 보이나 [미확인], API 사용자의 스트리밍 업로드 방식은 모두 거절한다.

### 3.3 Traefik의 우회 지점

- **거절 응답:** 상태 코드를 바로 돌려주는 미들웨어가 없다. `ipAllowList`에 아무도 아닌 주소(`255.255.255.255/32`)를 적어 403을 만든다 [실측].
- **머리글:** `headers` 미들웨어는 덮어쓰기만 한다. Keycloak은 화면마다 다른 CSP를 보내고, 로그인 상태 확인 iframe의 CSP에는 `frame-ancestors`가 없다 [실측]. `auth`에서 CSP를 일괄로 덮으면 계정 화면이 깨질 수 있고 [미확인], 안 붙이면 Keycloak이 CSP를 안 보내는 JSON 응답에 `frame-ancestors`가 없다(3.4.6).
- **본문 제한:** `buffering`에 `disableResponseBuffer: true`를 빠뜨리면 SSE가 막힌다 [문서].
- **경로:** `%2F`는 기본으로 통과한다. 진입점의 `allowEncodedSlash: false`로 400 [실측].
- **인증서 교체:** 인증서 파일 내용만 바꾸면 계속 옛 인증서를 낸다. 동적 설정 파일을 건드리면 읽는다 [실측].

## 4. 기능이 갈리는 곳

| 항목 | nginx | Traefik | HAProxy | Caddy |
|---|---|---|---|---|
| 속도 제한 | 됨 | 됨 | 됨 | **없음** |
| 본문 크기 제한 | 됨 | 됨 | **제한 설정 없음(거절로 대신)** | 됨 |
| Keycloak이 안 보낸 머리글만 붙이기 | 됨 | **안 됨** | 됨 | 됨 |
| 상태 코드로 바로 거절 | 됨 | **우회** | 됨 | 됨 |
| 오류 로그에서 질의 문자열 빼기 | **안 됨** | 됨 | 됨 | [미확인] |
| IPv6 /64 단위 제한 | **기본 설정 없음** [문서] | 됨 `ipv6Subnet` [문서] | 됨 `ipmask(32,64)` (IPv4로만 시험) | 해당 없음 |
| 429의 `Retry-After` | 없음 [실측] | 있음 [실측] | 없음 [실측] | 해당 없음 |
| 인증서 교체 | 명령 필요 | 파일만 바꾸면 안 됨 | 신호 필요 | [미확인] |

**nginx를 쓸 때 받아들이거나 챙겨야 하는 것**

1. **오류 로그에 질의 문자열이 남는다** [실측]. 앱이나 Keycloak 연결 실패(502), 본문 초과(413)의 오류 줄에 `request: "GET /auth/callback?code=...&state=..."`가 그대로 적힌다. 뺄 수 있는 설정이 없다. `code`는 한 번 쓰면 끝이고 PKCE가 지키지만, 오류 로그는 "민감 값이 들 수 있는 로그"로 접근을 제한하고 점검표 부록 K에 적는다. Keycloak 주소의 `session_code`도 같다.
2. **속도 제한 거절은 기본으로 `[error]`에 질의 문자열과 함께 적힌다** [실측]. `limit_req_log_level info;`로 사라진다 [실측]. 429는 접속 로그에 남는다.
3. **이미지의 기본 `nginx.conf`가 `main` 형식 접속 로그를 켜 둔다** [실측]. `conf.d`의 `http` 수준에 `access_log`를 더하면 **둘 다** 적힌다. `server`마다 `access_log`를 적거나 `nginx.conf`를 바꿔 끼운다.
4. **기본 `ssl_ciphers`는 `HIGH:!aNULL:!MD5`라 CBC와 비전방향성 스위트가 든다** [문서]. 스위트를 적어야 12.1.2를 채운다. 점검표 12.1.1·12.1.2의 "Caddy 기본값" 근거는 고쳐야 한다.
5. `add_header`, `proxy_set_header`는 아래 수준에 하나라도 있으면 위 것이 사라진다. 머리글을 더하는 `location`에는 `add_header_inherit merge;`를 쓴다.
6. `upstream`에 `resolve`와 `resolver 127.0.0.11`이 없으면 시작할 때의 주소만 쓴다 [문서]. 넣으면 앱 컨테이너가 다른 주소로 다시 생겨도 4초 뒤 따라갔다. 20초 동안 없다가 돌아오면 20초 걸렸다 [실측].
7. **IPv6를 /64로 묶지 못한다.** IPv6를 열면 /64를 가진 한 사람이 주소를 바꿔 가며 제한을 피한다. 지금은 IPv4만 연다(`0.0.0.0:443:443`). IPv6를 열어야 하면 이 항목을 다시 정한다.

## 5. 결합성 비교

| 항목 | nginx | Traefik | HAProxy | Caddy |
|---|---|---|---|---|
| Compose 서비스 찾기 | Docker DNS(`resolve`) | 라벨(Docker 소켓 필요) 또는 파일 + DNS | Docker DNS(`resolvers`) | Docker DNS |
| 설정 형식 | 자체 지시문 | YAML 두 개(정적, 동적) | 자체 지시문 한 파일 | Caddyfile |
| 추가 구성 요소 | 없음 | 파일 방식은 없음. 소켓 보호 프록시를 두면 하나 늘어남 | 없음 | 속도 제한에 직접 빌드 필요 |
| 시험 설정 크기(빈 줄·주석 제외) | 94줄 | 149줄 | 83줄 | 56줄(속도 제한 없음) |
| 컨테이너 사용자 [실측] | root(작업 프로세스는 nginx) | root | uid 99 | root |
| 이미지 압축 크기(amd64) | 8.2MB(alpine-slim), 63.6MB(기본) | 64.2MB | 47.2MB, alpine 20.6MB | 24.8MB |
| 라이선스 | BSD-2-Clause | MIT | GPLv2(일부 LGPL) | Apache-2.0 |
| 지원 방식 | stable 가지에 보안 수정. 해마다 새 stable | 부 버전마다 6개월 [문서] | LTS 가지, 3.4는 2031년 2분기까지 [실측: `haproxy -v`] | 최신 판에만 수정 [미확인] |
| 최근 출시 | stable 1.30.0(04-14)부터 1.30.8(11-23)까지 | 3.8.0(11-23) | 3.4.8(11-18), 원본은 3.4.9(11-26) | 2.11.9(11-05) |

설정 크기는 이번 시험 설정의 줄 수라 운영 설정과 다를 수 있다.

**Traefik의 Docker provider.** 컨테이너 라벨로 라우팅을 적을 수 있는 것이 Traefik의 결합성 장점이다. 그러려면 `/var/run/docker.sock`을 프록시에 넘겨야 한다. Traefik 문서도 "Traefik이 공격당하면 호스트까지 넘어갈 수 있다"고 경고하고, 소켓 보호 프록시나 TLS 접근을 권한다 [문서]. 인터넷에 바로 열리는 컨테이너에 호스트 관리 권한을 주는 일이고, 보호 프록시를 두면 구성 요소가 늘어 §0.1과 멀어진다. 이 서비스는 경로 규칙이 고정이라 자동 발견의 이득도 작다. 파일 provider를 쓰면 설정 방식은 nginx와 다를 것이 없다. Docker provider는 이번에 시험하지 않았다.

**ACME(인증서 자동 발급)** 는 운영자가 인증서를 주는 요구(§9)라 비교 기준이 아니다.

## 6. WSL2에서 접속 주소

[실측] 이 PC(Docker Desktop 4.50.0, WSL2), 포트를 `0.0.0.0`에 열고 nginx가 본 주소:

| 보낸 곳 | 프록시가 본 주소 |
|---|---|
| WSL 셸 → `127.0.0.1` | Docker 망의 게이트웨이 |
| WSL 셸 → WSL `eth0` 주소 | 게이트웨이 |
| Windows → `127.0.0.1` | 게이트웨이 |
| Windows → 자기 LAN 주소 | 게이트웨이 |

- 접속 주소를 바꾸는 것은 Docker의 포트 전달이지 프록시가 아니다. **어느 프록시를 골라도 같다.**
- 영향: 이 환경에서는 프록시의 주소별 제한, 앱의 `auth`(30/분)·`bearer`(60/분) 한도, Keycloak 이벤트의 주소, `/admin` 주소 제한이 모두 한 주소를 본다. 한 사람이 한도를 채우면 모두가 막힌다.
- 다른 기기에서 보낸 접속은 시험하지 못했다 [미확인]. host 네트워크 모드는 이 PC에서 켜져 있지 않아 응답이 없었다 [실측]. Docker 포럼의 사용자 보고는 host 모드로도 주소가 보존되지 않는다고 한다 [문서, 공식 아님].
- WSL2 안에 Docker Engine을 직접 설치하고 mirrored 네트워크를 쓰면 보존된다는 사용자 보고가 있다 [문서, 공식 아님, 미확인]. 일반 리눅스의 Docker Engine은 IPv4 접속 주소를 보존하는 것으로 알려져 있으나 이번에 시험하지 않았다 [미확인].
- **7단계에서 정할 것:** WSL2 설치에서 어느 Docker 구성을 지원할지, 실제 다른 기기에서 접속해 프록시 로그의 주소를 확인하는 배포 시험, 주소가 보존되지 않는 구성의 한도 값.

## 7. 보안 이력과 판 선택

### 7.1 nginx: 최근 12개월 권고

출처: <https://nginx.org/en/security_advisories.html>, CVE 기록(`https://www.cve.org/CVERecord?id=<번호>`). 날짜는 CVE 공개일, 점수는 CVSS 3.1이다. 2025-11-29 이후 **37건**(7.0 이상 19, 4.0~6.9 17, 그 밖 1). "수정 판"은 stable과 mainline의 첫 수정 판이다.

| 공개일 | CVE | 점수 | 내용 | 수정 판 |
|---|---|---|---|---|
| 2026-11-23 | CVE-2026-132779 | 5.3 | TLS 1.3 early data에서 CPU 과다 사용 | 1.30.8, 1.31.10 |
| 2026-11-18 | CVE-2026-118899 | 7.5 | TLS 1.3 요청 본문 읽기 무한 반복 | 1.30.7, 1.31.9 |
| 2026-11-18 | CVE-2026-123007 | 8.1 | HTTP/2 흐름 제어 메모리 손상 | 1.30.7, 1.31.9 |
| 2026-11-18 | CVE-2026-123633 | 8.1 | HTTP/2 해제 후 사용 | 1.30.7, 1.31.9 |
| 2026-11-18 | CVE-2026-123634 | 8.1 | resolver 응답 처리 중 해제 후 사용 | 1.30.7, 1.31.9 |
| 2026-11-18 | CVE-2026-121810 | 8.1 | HTTP/3 해제 후 사용 | 1.30.7, 1.31.9 |
| 2026-11-18 | CVE-2026-113425 | 8.1 | 메일 프록시 해제 후 사용 | 1.30.7, 1.31.9 |
| 2026-11-18 | CVE-2026-125283 | 5.3 | `alias`+`try_files` 버퍼 넘침 | 1.30.7, 1.31.9 |
| 2026-11-18 | CVE-2026-120967 | 4.8 | stream 모듈 SNI 우회 | 1.30.7, 1.31.9 |
| 2026-11-18 | CVE-2026-123640 | 5.3 | stream `ssl_preread` 검증 부족 | 1.30.7, 1.31.9 |
| 2026-11-18 | CVE-2026-120993 | 5.3 | PROXY protocol v2 NULL 참조(mainline만) | 1.31.9 |
| 2026-10-14 | CVE-2026-15176 | 8.1 | `alias`+`rewrite` 버퍼 넘침 | 1.30.6, 1.31.7 |
| 2026-10-14 | CVE-2026-93479 | 8.1 | 문자열 식 평가 버퍼 넘침(정규식 `map`) | 1.30.6, 1.31.7 |
| 2026-10-14 | CVE-2026-97205 | 8.1 | SSI+AIO 해제 후 사용 | 1.30.6, 1.31.7 |
| 2026-10-14 | CVE-2026-97629 | 6.5 | TLS 세션 티켓 위조 | 1.30.6, 1.31.7 |
| 2026-10-14 | CVE-2026-95101 | 5.3 | HTTP/3 요청 본문 주입 | 1.30.6, 1.31.7 |
| 2026-09-15 | CVE-2026-90439 | 6.5 | HTTP/3 버퍼 넘침 | 1.30.5, 1.31.6 |
| 2026-07-15 | CVE-2026-42533 | 8.1 | 정규식 `map` 버퍼 넘침 | 1.30.4, 1.31.3 |
| 2026-07-15 | CVE-2026-60005 | 8.2 | `slice` 모듈 메모리 노출 | 1.30.4, 1.31.3 |
| 2026-07-15 | CVE-2026-56434 | 6.5 | SSI 해제 후 사용 | 1.30.4, 1.31.3 |
| 2026-06-17 | CVE-2026-42055 | 8.1 | HTTP/2 상류 프록시·gRPC 버퍼 넘침 | 1.30.3, 1.31.2 |
| 2026-06-17 | CVE-2026-42530 | 8.1 | HTTP/3 해제 후 사용(mainline만) | 1.31.2 |
| 2026-06-17 | CVE-2026-48142 | 4.8 | `charset` 모듈 범위 밖 읽기 | 1.30.3, 1.31.2 |
| 2026-05-22 | CVE-2026-9256 | 8.1 | `rewrite` 버퍼 넘침 | 1.30.2, 1.31.1 |
| 2026-05-13 | CVE-2026-42945 | 8.1 | `rewrite` 버퍼 넘침 | 1.30.1, 1.31.0 |
| 2026-05-13 | CVE-2026-42946 | 6.5 | scgi·uwsgi 범위 밖 읽기 | 1.30.1, 1.31.0 |
| 2026-05-13 | CVE-2026-40460 | 6.5 | HTTP/3 주소 위조(속도 제한 우회) | 1.30.1, 1.31.0 |
| 2026-05-13 | CVE-2026-42926 | 5.8 | HTTP/2 상류 요청 주입 | 1.30.1, 1.31.0 |
| 2026-05-13 | CVE-2026-40701 | 4.8 | OCSP resolver 해제 후 사용 | 1.30.1, 1.31.0 |
| 2026-05-13 | CVE-2026-42934 | 4.8 | `charset` 모듈 범위 밖 읽기 | 1.30.1, 1.31.0 |
| 2026-03-24 | CVE-2026-27654 | 8.2 | DAV 모듈 버퍼 넘침 | 1.28.3, 1.29.7 |
| 2026-03-24 | CVE-2026-27784 | 7.8 | mp4 모듈 버퍼 넘침 | 1.28.3, 1.29.7 |
| 2026-03-24 | CVE-2026-32647 | 7.8 | mp4 모듈 버퍼 넘침 | 1.28.3, 1.29.7 |
| 2026-03-24 | CVE-2026-27651 | 7.5 | 메일 인증 NULL 참조 | 1.28.3, 1.29.7 |
| 2026-03-24 | CVE-2026-28755 | 5.4 | stream OCSP 결과 우회 | 1.28.3, 1.29.7 |
| 2026-03-24 | CVE-2026-28753 | 3.7 | 메일 `auth_http` 주입 | 1.28.3, 1.29.7 |
| 2026-02-04 | CVE-2026-1642 | 5.9 | TLS 상류 연결 평문 주입 | 1.28.2, 1.29.5 |

**우리 설정에 걸리는 것.** 권고의 조건을 4장 설정에 대 보면 CVE-2026-118899, 123007, 123633(TLS 1.3 본문, HTTP/2)이 해당한다. 모두 1.30.7에서 고쳐졌다. 나머지는 HTTP/3, 메일, stream, DAV, mp4, SSI, slice, charset처럼 쓰지 않는 기능이나 쓰지 않는 지시문이 조건이다. 이 판단은 CVE 설명을 읽은 것이고 공격을 재현하지 않았다.

**그래서 설정에서 지킬 것:** HTTP/3(`quic`), `ssl_early_data`, stream·mail, `alias`, 캡처를 쓰는 `rewrite`, 정규식 `map`은 쓰지 않는다. `ssl_session_tickets off;`.

### 7.2 고를 판

- **판: 1.30.8 stable.** 2026-11-23 출시이고 지금까지의 권고가 모두 고쳐졌다. mainline 1.31.10도 고쳐졌지만 새 기능이 계속 들어가며, 최근 12개월에 mainline에만 있던 취약점이 있었다(CVE-2026-120993, 42530).
- **이미지: `nginx:1.30.8-alpine-slim`**
  - digest `sha256:e9eaa7298465eab06d618c51556fdcf3fb5061f9ff40bd28ee898fbd7ee7f900`(여러 아키텍처 목록의 digest. Docker Hub 갱신 2026-11-24)
  - 내용 [실측]: nginx 1.30.8, OpenSSL 3.5.9, Alpine 3.24.4, `wget`과 `envsubst` 있음, 동적 모듈 없음. 3장 시험 전체를 이 이미지로 다시 돌렸다.
  - 기본 이미지에 든 njs, xslt, image-filter, geoip, acme 모듈과 그 라이브러리가 없어 고칠 대상이 적다.
- 기본(Debian 13) 이미지가 필요하면 `nginx:1.30.8@sha256:755983e0e0e568e4c86297cc91485d7a6f9fb73e42d8a19cdba3eac9e8b8cfc9`(OpenSSL 3.5.9, `curl` 있음 [실측]).
- `stable`, `1.30` 같은 움직이는 태그는 쓰지 않는다. 7단계를 만들 때와 배포 전에 권고 페이지를 다시 본다. 09-15 이후에만 보안 출시가 네 번(09-15, 10-14, 11-18, 11-23)이었다. 점검표 15.1.1의 수정 기한 표에 프록시를 넣는다.
- 1.30 stable 가지는 다음 stable이 나오면 수정이 끝난다(예년 일정이면 2027년 봄 [미확인]).

### 7.3 다른 후보(참고)

- **Traefik:** 2025-11-29 이후 GitHub 보안 권고 **73건**(critical 2, high 42). Kubernetes 쪽이 많지만, 경로 규칙을 우회하는 것도 있었다(경로 매개변수 `..;`, 루트 없는 요청 대상 CVE-2026-88009, trailer로 머리글 정리 우회). 11-24에도 3건. 지금 고를 판은 `v3.8.0`(`sha256:00c9734983e74ae35a1fc18eaee9e9da13f3dde95c4e45b3b8c3b60e0dbd2d17`). 3.7은 보안 지원만 받는다(`v3.7.20`).
  - <https://github.com/traefik/traefik/security/advisories>, <https://doc.traefik.io/traefik/deprecation/releases/>
- **HAProxy:** 2026-11-19 공지 3건(HTTP/2 CONTINUATION·trailers, HTTP/3, 서비스 거부, CVE 번호 대기), 10-27 공지(CE 해당: CVE-2026-109575, 110353, 110354), 06월 CVE-2026-55204, 02월 QUIC 2건(CVE-2026-26080, 26081). 3.4.8에서 11-19 건이 고쳐졌다. 원본에는 3.4.9(11-26)가 있으나 조사 시점에 Docker Hub에는 없었다. `3.4.8`(`sha256:3e4e390ccc7208326607be371f4d14f6296af5cdb414315fadff50c5d785a478`).
  - <https://www.haproxy.com/blog/category/cve>, <https://www.haproxy.org/bugs/bugs-3.4.8.html>
- **Caddy:** 2026-02 이후 GitHub 권고 23건(high 8). 최신 `2.11.9`(`sha256:4851e54a46b206517c574821bb5cc67f170d2156041e9fbc4c9193b45e84a75b`).
  - <https://github.com/caddyserver/caddy/security/advisories>

권고 건수는 조사와 신고가 얼마나 많은지도 반영하므로, 건수만으로 어느 제품이 더 안전하다고 말할 수 없다.

## 8. nginx 설정 뼈대

아래는 3장 시험에 쓴 설정이다 [실측]. 운영 설정이 아니다. 속도 값, 본문 크기(64k), 시간 초과는 7단계가 정한다.

`templates/default.conf.template`(공식 이미지가 환경 변수 `APP_DOMAIN`, `AUTH_DOMAIN`을 넣어 `conf.d`에 만든다)

```nginx
server_tokens off;
resolver 127.0.0.11 valid=10s ipv6=off;
ssl_protocols TLSv1.2 TLSv1.3;
ssl_ciphers ECDHE-ECDSA-AES128-GCM-SHA256:ECDHE-RSA-AES128-GCM-SHA256:ECDHE-ECDSA-AES256-GCM-SHA384:ECDHE-RSA-AES256-GCM-SHA384:ECDHE-ECDSA-CHACHA20-POLY1305:ECDHE-RSA-CHACHA20-POLY1305;
ssl_session_tickets off;
ssl_certificate     /etc/nginx/certs/site.crt;
ssl_certificate_key /etc/nginx/certs/site.key;
client_max_body_size 64k;

limit_req_zone $binary_remote_addr zone=kc_login:10m    rate=30r/m;
limit_req_zone $binary_remote_addr zone=kc_register:10m rate=10r/m;
limit_req_zone $binary_remote_addr zone=kc_token:10m    rate=60r/m;
limit_req_status 429;
limit_req_log_level info;

log_format openit escape=json '{"time":"$time_iso8601","addr":"$remote_addr","host":"$host","method":"$request_method","path":"$uri","status":$status,"seconds":$request_time}';

upstream app      { zone app 64k;      server app:8000      resolve; }
upstream keycloak { zone keycloak 64k; server keycloak:8080 resolve; }

# auth host: add a header only when Keycloak did not send it
map $upstream_http_x_content_type_options $kc_nosniff  { "" nosniff; }
map $upstream_http_referrer_policy        $kc_referrer { "" no-referrer; }
map $upstream_http_content_security_policy $kc_csp     { "" "frame-ancestors 'none'"; }

server { listen 127.0.0.1:8081; access_log off; location = /nginx-health { return 200; } }
server { listen 80 default_server; access_log off; return 444; }
server { listen 443 ssl default_server; ssl_reject_handshake on; }

server {
    listen 80;
    server_name ${APP_DOMAIN};
    access_log /var/log/nginx/access.log openit;
    location = /api { return 403; }
    location /api/  { return 403; }
    location /      { return 308 https://$host$request_uri; }
}
server {
    listen 80;
    server_name ${AUTH_DOMAIN};
    access_log /var/log/nginx/access.log openit;
    location /realms/ { if ($request_method !~ ^(GET|HEAD)$) { return 403; } return 308 https://$host$request_uri; }
    location /        { return 308 https://$host$request_uri; }
}

server {
    listen 443 ssl;
    http2 on;
    server_name ${APP_DOMAIN};
    access_log /var/log/nginx/access.log openit;
    include /etc/nginx/snippets/proxy.conf;
    add_header Strict-Transport-Security "max-age=31536000; includeSubDomains" always;
    add_header X-Content-Type-Options nosniff always;
    add_header Referrer-Policy no-referrer always;

    location / {
        add_header_inherit merge;
        add_header Content-Security-Policy "frame-ancestors 'none'" always;
        proxy_pass http://app;
    }
    location /api/ {
        add_header_inherit merge;
        add_header Content-Security-Policy "default-src 'none'; frame-ancestors 'none'; sandbox" always;
        proxy_read_timeout 120s;
        proxy_buffering off;
        proxy_pass http://app;
    }
    location = /readyz { add_header_inherit merge; return 404; }
    location /readyz/  { add_header_inherit merge; return 404; }
}

server {
    listen 443 ssl;
    http2 on;
    server_name ${AUTH_DOMAIN};
    access_log /var/log/nginx/access.log openit;
    include /etc/nginx/snippets/proxy.conf;
    if ($uri ~ ";") { return 400; }
    proxy_buffer_size 16k;
    proxy_buffers 8 16k;
    proxy_hide_header Strict-Transport-Security;
    add_header Strict-Transport-Security "max-age=31536000; includeSubDomains" always;
    add_header X-Content-Type-Options $kc_nosniff always;
    add_header Referrer-Policy $kc_referrer always;
    add_header Content-Security-Policy $kc_csp always;

    location / { proxy_pass http://keycloak; }

    location ~ ^/realms/[^/]+/account(/v1alpha1)?/credentials(/|$) {
        if ($request_method = DELETE) { return 403; }
        proxy_pass http://keycloak;
    }
    location ~ ^/realms/[^/]+/login-actions/registration$ { limit_req zone=kc_register burst=10 nodelay; proxy_pass http://keycloak; }
    location ~ ^/realms/[^/]+/protocol/openid-connect/registrations$ { limit_req zone=kc_register burst=10 nodelay; proxy_pass http://keycloak; }
    location ~ ^/realms/[^/]+/login-actions/ { limit_req zone=kc_login burst=10 nodelay; proxy_pass http://keycloak; }
    location ~ ^/realms/[^/]+/protocol/openid-connect/token { limit_req zone=kc_token burst=20 nodelay; proxy_pass http://keycloak; }
}
```

`snippets/proxy.conf`

```nginx
proxy_set_header Host               $host;
proxy_set_header X-Forwarded-For    $remote_addr;
proxy_set_header X-Forwarded-Proto  $scheme;
proxy_set_header X-Forwarded-Host   $host;
proxy_set_header X-Forwarded-Port   443;
proxy_set_header Forwarded          "";
proxy_set_header X-Real-IP          "";
proxy_set_header X-Forwarded-Prefix "";
```

Compose healthcheck: `["CMD", "wget", "-q", "-O", "/dev/null", "http://127.0.0.1:8081/nginx-health"]`

인증서 교체: 파일을 바꾸고 `docker compose exec proxy nginx -s reload`. 진행 중이던 SSE 응답은 12/12 이벤트까지 끝났다 [실측].

## 9. 7단계에 넘길 것

- `OPENIT_FORWARDED_ALLOW_IPS`: 프록시와 앱이 함께 쓰는 망의 프록시 고정 주소나 그 망의 대역으로 둔다. uvicorn 0.55.0은 대역(CIDR)도 받는다 [소스].
- Keycloak: `KC_PROXY_HEADERS=xforwarded`, `KC_HTTP_ENABLED=true`, `KC_HOSTNAME=https://auth.<domain>`. Keycloak의 9000(관리) 포트는 열지 않는다.
- `auth`의 관리 화면에서 큰 파일을 올리는 작업(realm 가져오기 등)이 본문 제한에 걸릴 수 있다 [미확인].
- 로그인 뒤 큰 쿠키·머리글에서 `proxy_buffer_size 16k`로 충분한지 E2E 로그인으로 확인한다. 이번에는 로그인 화면(응답 머리글 약 2KB)만 봤다.
- 배포 시험: 네 `DELETE` 경로(출시 관문), `/readyz`, 속도 제한, SSE, 전달 머리글, 실제 다른 기기의 접속 주소.
- 문서 고치기: 설계 §5의 proxy 행, carryover의 "Caddy" 절과 "Decide how first", 점검표의 Caddy 표기(특히 12.1.1, 12.1.2, 부록 B, 부록 K).

## 10. 시험 방법과 한계

- 프록시 하나와 시험용 상류 하나(요청을 되돌려 주고 SSE를 내는 Python 서버, 두 포트가 앱과 Keycloak 역할)를 띄웠다. Keycloak 항목은 실제 `quay.io/keycloak/keycloak:26.8.2`(`start-dev`, master realm)를 썼다. 동시에 띄운 컨테이너는 둘 이하였고, 끝난 뒤 컨테이너, 망, 이번에 받은 이미지를 지웠다.
- 인증서는 시험용 자체 CA다. 공인 인증서 체인은 시험하지 않았다.
- 실제 FastAPI 앱, 실제 브라우저, openit realm 전체 로그인, IPv6, 다른 기기의 접속, 부하는 시험하지 않았다.
- Traefik, HAProxy, Caddy 설정은 비교에 필요한 만큼만 다듬었다. 운영에 쓸 만큼 최적화하지 않았다.

## 출처

- nginx: <https://nginx.org/en/security_advisories.html>, <https://nginx.org/news.html>, <https://nginx.org/en/download.html>, <https://nginx.org/en/CHANGES-1.30>, <https://nginx.org/en/docs/http/ngx_http_limit_req_module.html>, <https://nginx.org/en/docs/http/ngx_http_ssl_module.html>, <https://nginx.org/en/docs/http/ngx_http_upstream_module.html>
- CVE 기록: `https://cveawg.mitre.org/api/cve/<번호>`(위 37건)
- Docker Hub 태그와 digest(2026-11-29 조회): <https://hub.docker.com/_/nginx/tags>, <https://hub.docker.com/_/traefik/tags>, <https://hub.docker.com/_/haproxy/tags>, <https://hub.docker.com/_/caddy/tags>
- Traefik: <https://doc.traefik.io/traefik/reference/routing-configuration/http/middlewares/buffering/>, <https://doc.traefik.io/traefik/reference/routing-configuration/http/middlewares/ratelimit/>, <https://doc.traefik.io/traefik/reference/install-configuration/providers/docker/>, <https://doc.traefik.io/traefik/deprecation/releases/>, <https://github.com/traefik/traefik/security/advisories>
- HAProxy: <https://www.haproxy.com/blog/november-2026-cve-security-bulletin>, <https://www.haproxy.com/blog/october-2026-cve-security-bulletin>, <https://www.haproxy.org/download/3.4/src/CHANGELOG>
- Caddy: <https://github.com/caddyserver/caddy/security/advisories>
- 접속 주소(사용자 보고, 공식 아님): <https://forums.docker.com/t/services-that-need-to-know-source-ip-host-networking-only/141884>, <https://forums.docker.com/t/get-client-ip-when-using-bridge-network/147086>
- 저장소: `.scratch/phase7-deploy/carryover.md`, `docs/security/asvs-5-l2.md`, `docs/research/asvs-exception-options.md`, `src/openit/interfaces/{serve,settings}.py`, `api/{turns,rate_limit}.py`
