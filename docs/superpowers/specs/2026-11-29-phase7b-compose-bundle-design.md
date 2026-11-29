# 7단계 2부 설계: 설치 묶음

작성 2026-11-29. 상태: 사용자 승인(2026-11-29). 최상위 관리 화면 접속 방식은 승인 뒤 확인하며 고쳤다(6장).

근거 표시: [R] 요구사항(`NoneCommit/requirements.md`), [U] 사용자 결정, [이월] `.scratch/phase7-deploy/carryover.md`, [조사] `docs/research/compose-bundle.md`, [판단] 제가 정한 것. **함께 읽을 것: 이월 문서 전체.** 이 설계가 바꾸지 않은 이월 항목은 그대로 유효하다.

## 1. 의도

운영자가 설정 파일 하나를 채우고 `docker compose up -d` 하나로 서비스를 띄운다[R §9]. 일반 GPU 리눅스와 Docker Desktop의 WSL 통합에서 같은 묶음이 돈다[R Q91].

## 2. 목표와 목표가 아닌 것

목표: proxy(nginx), app, db-upgrade(일회성), keycloak, keycloak-config(일회성), postgres, models-fetch(일회성), vllm-a, vllm-b. 필수 설정이 비면 시작하지 않음. GPU 없는 개발 PC에서 가짜 모델로 전체를 시험. 7단계 몫 ASVS 행 가운데 설치 묶음이 정하는 것.

목표가 아닌 것(3부): 백업·복원 서비스, 첫 관리자 만들기, 운영·설치 문서 전체, 비밀번호 차단 목록 만드는 절차, SBOM·의존성 점검 절차.

이러면 실패: 비밀값이 기본값이나 `${...}` 글자 그대로 들어감[이월 R7]. 안쪽 서비스의 포트가 밖에 열림. 갱신(`up -d`)이 환자 계정이나 API 키를 지움.

## 3. 접근 방식

| 결정 | 고른 것 | 버린 것과 이유 |
|---|---|---|
| 구성 파일 | `compose.yaml` 하나 + 시험용 덮어쓰기 하나 | 환경별 파일 여러 개: 실수로 다른 것을 띄움 |
| 이미지 | 공식 이미지 + 설정 마운트, 앱만 자체 이미지 | Keycloak·nginx 사용자 이미지: 판 관리가 늘어남[R §0] |
| realm 적용 | keycloak-config-cli 하나로 처음부터 갱신까지[조사 권장] | `--import-realm`+config-cli 혼용: 처음과 갱신의 경로가 달라 어긋남 |
| config-cli 로그인 | Keycloak 시작 때 만드는 master realm의 서비스 계정 client(`KC_BOOTSTRAP_ADMIN_CLIENT_ID/SECRET`) 하나를 늘 씀[판단] | 사람 임시 관리자: 지우면(6.3.2) 다음 갱신이 실패해 앱이 뜨지 않음 |

## 4. 구성

```
 인터넷 ─80/443─▶ proxy ──▶ app ──▶ postgres
                    │         │──▶ keycloak(8080) ──▶ postgres
                    │         └──▶ vllm-a, vllm-b(8000)
                    └──▶ keycloak (auth.<도메인>)
 서버 자신 ─127.0.0.1:8443─▶ proxy ──▶ keycloak 전체 (master 관리 화면)
 일회성: db-upgrade, keycloak-config, models-fetch
```

- **망**: `internal`(바깥 통신 없음): postgres, app, keycloak, keycloak-config, vllm. `edge`(바깥 통신 없음): proxy, app, keycloak. `public`: proxy만(게시 포트). `download`(바깥 통신 있음): models-fetch만. 나가는 목적지는 Hugging Face 하나라고 문서에 적는다(ASVS 13.2.4/13.2.5)[판단].
- **게시 포트**[판단]: proxy의 `0.0.0.0:80`, `0.0.0.0:443`, `127.0.0.1:8443`뿐이다. IPv6로는 열지 않는다(nginx의 제한이 IPv6를 /64로 묶지 못한다[조사]).
- **이미지**는 판과 digest로 고정한다[조사 2장]: postgres 18.7, Keycloak 26.8.2, keycloak-config-cli 6.6.0-26.8.1, vLLM 0.34.0, Python 3.12.16 slim, Node 24.22.3 slim(웹 빌드만), nginx 1.30.8 alpine-slim. 착수 때 보안 권고를 다시 확인한다.
- **시작 순서**[조사 1.2]: postgres → db-upgrade → app; postgres → keycloak → keycloak-config → keycloak-master → app; app → proxy; proxy(시작) → models-fetch → vllm-a, vllm-b. models-fetch가 proxy의 시작을 기다리는 것은 만들면서 바꿨다(2026-11-30): 처음 순서로는 내려받기가 실패하면 Compose 2.40.3이 아직 기다리던 app과 proxy를 "Created"로 남겨 로그인까지 막혔다. 대가는 모델이 1~2분 늦게 뜨는 것이다. **app은 모델 서버를 기다리지 않는다**[판단]: 첫 설치의 가중치 다운로드나 GPU 장애가 로그인과 문진표 보기까지 막지 않게 한다(모델이 없으면 턴만 실패한다). B는 자기 시작 스크립트에서 A의 `/v1/models`를 기다린다(재부팅 때는 `depends_on`이 적용되지 않으므로).
- **갱신 명령**[R Q49, 판단]: `docker compose up -d --build --force-recreate` 하나. `up -d`만으로는 바뀐 앱 코드, nginx 설정, 갱신한 인증서가 적용되지 않는다(검토에서 확인). 일회성 서비스(DB 변경, realm 적용)도 이때 다시 돈다. 모든 서비스가 다시 떠서 모델을 올리는 몇 분 동안 문진 턴이 안 된다.
- **필요한 Docker 판**: 일반 리눅스는 Docker Engine 28 이상(위 이유). Compose 판 하한은 쓰는 문법으로 정해 설치 문서에 적는다.
- 상시 서비스는 `restart: unless-stopped`, 로그는 `local` 드라이버(회전). 운영자는 덮어쓰기 파일로 로그 블록 전체를 바꾼다(드라이버마다 옵션이 다름)[R §10 13번].

## 5. 설정 파일

운영자가 채우는 `.env` 하나(권한 0600, 견본 `deploy/openit.env.example`)[R Q59]. 서비스마다 필요한 변수만 넘긴다(DB 비밀번호 하나를 여러 서비스가 갖지 않음[이월 13.2.2]).

필수(비면 시작하지 않음, `${VAR:?}`): 서비스 도메인과 인증 도메인, TLS 인증서·키 파일 경로, DB 계정 셋의 비밀번호(postgres 관리, app, keycloak), client 비밀 둘, 세션 비밀, Keycloak 서비스 계정 비밀, vLLM 접속 키, 비밀번호 차단 목록 경로, `OPENIT_ADDRESS_LIMITS`(`on`|`off`)[R Q92], 모델 위치(10장)[R Q17]. 설치 때 만드는 비밀은 영숫자만 쓴다[조사 1.1].

`OPENIT_ADDRESS_LIMITS`는 `on`/`off`만 받는다: nginx가 `limits-<값>.conf`를 include해 다른 값이면 시작하지 않고, 앱은 이미 거절한다[조사 1.1].

선택(기본값 있음): vLLM 메모리 비율(0.45), 앱 종료 유예와 app의 `stop_grace_period`(두 값, 기본 70과 90; compose는 계산하지 못한다), 속도 제한 값.

## 6. proxy (nginx)

- 서비스 도메인 → app, 인증 도메인 → Keycloak. TLS 1.2/1.3, 운영자 인증서, `ssl_ciphers` 명시, HSTS 1년(두 호스트, 응답에 한 번). HTTP는 화면 주소만 https로 넘기고 `/api`는 거절(4.1.2). TRACE 거절, `X-Forwarded-*` 덮어쓰기, 요청 본문 크기 제한, SSE 응답 버퍼링 끄고 끊김을 앱에 전달, 응답 캐시 없음, 앱의 캐시·보안 머리글은 그대로 통과(앱 호스트에 CSP를 더하지 않음)[이월].
- **접근 로그는 끈다**[R §9: 로그에 남기는 것 제한]: 기본 접근 로그는 접속 주소와 OIDC의 `code`, `state`까지 남긴다. 오류 로그는 `warn`, `limit_req_log_level info`(제한 기록이 주소를 남기지 않게). 오류 로그에 질의 문자열이 남을 수 있음은 적는다.
- **ASVS 3.2.1**[판단]: 앱이 JSON과 SSE 응답의 CSP에 `sandbox`를 더한다(앱 코드 변경).
- **막는 것**
  - 서비스 도메인: `/metrics`, `/readyz`(13.4.5).
  - 인증 도메인은 **허용 목록**으로 연다: `/realms/openit/`, `/resources/`, `/.well-known/`, openit 관리 화면이 쓰는 경로(`/admin/openit/`, `/admin/realms/openit`, 콘솔이 부르는 것)[U Q94]. 그 밖(master realm과 그 관리 화면 포함)은 거절. 콘솔이 실제로 부르는 경로는 브라우저 시험으로 정한다. 인증 도메인 전체에서 `;`가 든 경로를 거절한다(`/realms/openit/..;/master/` 시험).
  - **master 관리 화면은 서버 자신에서만**[U Q94]: `127.0.0.1:8443`의 두 번째 nginx 리스너가 인증 도메인의 모든 경로를 연다. 같은 서브넷의 다른 기기에서도 닿지 않는다(이 PC의 Docker Desktop에서 실측: 127.0.0.1만 열림. 일반 리눅스는 Docker Engine 28 이상이어야 한다. 그 전 판은 같은 L2의 기기가 localhost 게시 포트에 닿는다[Docker 문서]). **master realm의 frontend URL을 `https://<인증 도메인>:8443`으로 둔다**[판단]: 안 두면 Keycloak이 화면 주소를 443으로 만들어, 서버에서도 막힌 공개 주소로 넘어간다. openit realm은 그대로 443이다. 운영자는 서버에서(원격이면 SSH 터널로 8443을 넘겨) 그 PC의 hosts에 인증 도메인을 127.0.0.1로 적고 접속한다. 이 구성이 config-cli의 내부 접속과 함께 동작하는지 첫 작업에서 확인한다. 사람 master 관리자는 `kc.sh bootstrap-admin user`로 만든다(3부 문서).
  - 계정 REST의 `DELETE` 네 경로(`/realms/openit/account/credentials/*`, `/realms/openit/account/v1alpha1/credentials/*`, 끝 `/` 유무)[이월 R23, 출시 관문]. `;` 경로 매개변수와 인코딩 변형도 시험한다.
- **속도 제한**: `on`이면 로그인·OTP 제출(`/realms/openit/login-actions/*`), 가입, 토큰 주소에 주소별 `limit_req`. 값은 설정(기본: 주소당 분당 30, 짧은 몰림 허용)[판단]. `off`면 없음[R Q92].

## 7. Keycloak

- 운영 모드 `start`, `KC_HOSTNAME=https://<인증 도메인>`, `KC_HTTP_ENABLED`, `KC_PROXY_HEADERS=xforwarded`, PostgreSQL. 헬스체크는 bash로 관리 포트 9000(밖에 열지 않음)[조사 1.4]. 차단 목록 파일 마운트(realm 적용 전에 있어야 함)[조사 4.1].
- 앱은 공개 주소(브라우저용 issuer)와 내부 주소 `http://keycloak:8080`을 따로 받는다. 두 주소가 다른 상태의 로그인·introspection을 묶음 시험에서 확인한다[이월].
- **realm 파일 수정**[판단, 조사 4.3에서 필요 확인]: 인증기 설정 별칭 6개에서 `:` 제거, `realm-management` client를 파일에서 뺌, config-cli의 `${VAR}` 치환 켜기. 기존 realm 시험은 그대로 통과해야 한다.
- 이월된 realm 변경: `eventsExpiration` 180일(모델 오류 기록 보관과 같음)[판단], Keycloak 화면의 CSP 강화(3.4.3): `base-uri 'none'`, `object-src 'none'`과 가능하면 스크립트 제한. 화면 전체를 브라우저로 확인하고, 스크립트 제한이 인라인 스크립트 때문에 안 되면 **사용자에게 예외를 묻는다**[이월].
- `sslRequired`는 `external` 유지: app이 내부망에서 http로 부른다[판단].
- **갱신이 지우지 않아야 하는 것**: 환자·관리자 계정, 세션, API 키 client(`key-<uuid>`), 관리 화면의 흐름 바인딩. config-cli의 삭제 동작(`import.managed`)을 확인해 삭제하지 않게 두고, 다시 적용한 뒤에도 남는지 시험한다[조사: 미검증, 중요].
- config-cli 계정(master의 서비스 계정 client)은 재시작 뒤에도 쓰인다(검토에서 확인). master realm 전체 관리 권한을 계속 갖는다: 비밀은 `.env`에만 있고(그 파일을 읽는 사람은 이미 서버 전체를 통제한다), master는 밖에서 막힌다. ASVS 6.3.2(기본 계정 없음)는 사람 임시 관리자를 만들지 않고 이 client의 이름이 기본값이 아니며 비밀이 난수라는 것으로 충족으로 적는다[판단]. `.env`의 비밀을 바꿔도 Keycloak에는 반영되지 않을 수 있어 교체 절차를 3부 문서에 둔다.
- config-cli는 파일이 바뀌지 않으면 가져오기를 건너뛴다(검토에서 확인). 갱신 때마다 파일대로 되돌리도록 `IMPORT_CACHE_ENABLED=false`를 둔다[판단]. 바뀐 파일 재적용이 사용자, 역할, 그룹, `key-` client, 콘솔 흐름 바인딩을 남기는 것은 검토에서 확인했다.
- **realm 시험은 설치 방식(config-cli)으로 만든 realm에 돌린다.** config-cli는 `openit-backend`에 `service_account` 범위를 더하므로 그 차이를 시험에서 다루고 기록한다.

## 8. PostgreSQL

한 인스턴스에 DB 둘(문진, keycloak)과 계정 둘. 처음 기동 때 초기화 스크립트로 만든다. `pg_isready` TCP 헬스체크. 비밀번호를 바꾸는 절차는 3부 문서.

## 9. 앱 이미지

다단계: Node에서 `npm ci --ignore-scripts && npm run build`(npm 11.10 이상), Python 단계에서 `uv`로 잠긴 의존성만, 결과 `web/dist`와 질문지·프롬프트를 넣는다. root 아닌 사용자, 시험·개발 도구·`.git` 없음[이월 13.4]. `OPENIT_WEB_DIR` 설정, `openit-serve --host 0.0.0.0`(워커 하나), `OPENIT_FORWARDED_ALLOW_IPS`는 프록시 주소(시험으로 확인), `HTTP_PROXY` 없음. 헬스체크 `/healthz`. `db-upgrade`는 같은 이미지에서 `openit-admin db upgrade`.

## 10. 모델 서버

- **가중치**[R Q17]: 일회성 `models-fetch`가 비공개 HF 저장소(한 저장소 안에 A·B 폴더[R §14])에서 커밋 해시의 두 폴더만 영구 볼륨으로 받는다. HF 토큰과 바깥 통신은 이 서비스에만 있다. 이미 받았으면 다시 받지 않는다. 받아 둔 경로를 쓰면 아무것도 하지 않는다. 저장소+해시+토큰 또는 경로 가운데 하나라는 검사는 이 스크립트가 한다(compose 보간은 "둘 중 하나"를 못 한다)[판단].
- vLLM 둘은 늘 로컬 경로를 `HF_HUB_OFFLINE=1`로 서빙한다(안쪽 망). 한 GPU, `--gpu-memory-utilization 0.45`씩.
- 실행 인자는 3단계 설계 §8·§11에서 채택한 값을 따른다(`--max-model-len`은 A 5120, B 4096이고 앱의 `OPENIT_A_MAX_MODEL_LEN`, `OPENIT_B_MAX_MODEL_LEN`과 같은 설정 값에서 나온다; 서빙 이름 `openit-a`/`openit-b`; `enable_thinking=false`). `vllm-and-token-budgets.md`의 2048/1024는 대체된 값이다.
- `--api-key`, 호스트 포트 없음[R Q87 12]. 준비 확인은 키를 붙인 `/v1/models`(`/health`는 키 없이도 200). 다운로드와 첫 적재를 감당하는 긴 `start_period`(설정 값).
- **앱의 `/readyz`도 `/v1/models`를 키로 부른다**(지금은 `/health`라 키가 틀려도 정상으로 보임)[이월, 앱 코드 변경].

## 11. 1부에서 넘긴 앱 변경

`keys sweep`: 지우기 직전에 행을 다시 확인, 목록은 client를 먼저 읽음, `--delete`가 "DB가 아는 키 X/Y"와 지운 ID를 하나씩 출력.

## 12. 시험

- 묶음 시험(`tests/deploy/`, 통합 표시): `docker compose -f compose.yaml -f <시험 덮어쓰기>`로 vLLM을 가짜 OpenAI 서버로 바꾸고, 자체 서명 인증서와 시험 도메인(`localhost` 계열)으로 띄운다. 이 PC는 Docker Desktop이므로 `off`로 시험하고, `on`의 제한은 설정이 켜졌을 때 429가 나는지 따로 확인한다.
- 갱신 시험은 앱 코드와 nginx 설정을 바꾼 뒤 갱신 명령으로 반영되는지 보고, 재적용 시험은 realm 파일을 바꾼다. 컨테이너가 root가 아닌지는 앱만 확인한다(공식 nginx·vLLM 이미지의 사용자는 그대로 두고 ASVS에 적는다). 확인할 것: 필수 설정이 비면 거절(R7), `${`가 client 비밀에 남지 않음, `on|off` 외 거절, DELETE 네 경로·`/metrics`·`/readyz`·master 경로 차단, openit 관리 화면 로그인과 승인, 앱 로그인부터 문진 한 턴까지(브라우저 한 엔진), 내부·공개 Keycloak 주소, SSE 통과, 갱신 뒤에도 계정·API 키 유지, master 관리 화면이 밖에서 막히고 `127.0.0.1:8443`에서는 열림.
- 실제 모델(GPU 24GB) 확인은 이 묶음 시험이 끝난 뒤 사용자가 서버를 열면 한다[R Q31].
- 이번 단계의 교훈: 작업을 작게 나누고, 원인 모를 실패의 조사는 15분 상한.

## 13. ASVS

2부가 정하는 7단계 몫 행(프록시, TLS, 머리글, 경로 차단, 컨테이너, DB 계정 분리, Keycloak CSP 등)을 충족 또는 예외로 바꾼다. 백업·운영 절차가 필요한 행은 3부에 남긴다.

## 14. 만드는 사람에게 맡기는 것

파일 배치(`deploy/` 아래), 서비스 이름·볼륨 이름, nginx 설정의 구성, 시험 도구 함수, 가짜 모델 서버 구현.
