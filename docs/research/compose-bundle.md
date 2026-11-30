# Compose 설치 묶음 조사 노트 (7단계 2부용)

조사일: 2026-11-29. 대상: 서버 한 대에서 `docker compose up -d` 하나로 뜨는 묶음(proxy nginx, app, Keycloak, PostgreSQL, vLLM 둘, 나중에 백업). 지원 구성은 요구사항 §9(Q91): GPU 있는 일반 리눅스, 또는 Docker Desktop의 WSL 통합.

**확인 표시**
- **[문서]** 공식 문서나 공식 저장소 문서를 읽었다.
- **[소스]** 공식 저장소의 태그 소스를 읽었다.
- **[실측]** 이 PC(Docker Desktop 28.5.1, Compose 2.40.3, RTX 4070 SUPER, WSL2)에서 돌려 보았다. 포트를 게시한 컨테이너는 없다. 시험용 컨테이너와 망은 모두 지웠다.
- **[레지스트리]** Docker Hub나 quay.io의 API로 읽었다.
- **[미검증]** 확인하지 못했다.

출처 약칭:
- `[C-interp]` https://docs.docker.com/reference/compose-file/interpolation/
- `[C-spec]` https://github.com/docker/docs/tree/main/content/reference/compose-file 의 `container-spec.md`(env_file, logging, secrets, stop_grace_period, gpus)와 `workload-spec.md`(depends_on, healthcheck). 같은 내용이 https://docs.docker.com/reference/compose-file/ 에 있다.
- `[C-gpu]` https://docs.docker.com/compose/how-tos/gpu-support/
- `[DD-gpu]` https://docs.docker.com/desktop/features/gpu/
- `[WSL-cuda]` https://docs.nvidia.com/cuda/wsl-user-guide/index.html
- `[D-log]` https://docs.docker.com/engine/logging/configure/
- `[KC-proxy]` https://www.keycloak.org/server/reverseproxy
- `[KC-host]` https://www.keycloak.org/server/hostname
- `[KC-prod]` https://www.keycloak.org/server/configuration-production
- `[KCC]` https://github.com/adorsys/keycloak-config-cli (README, `docs/FEATURES.md`, 태그 `v6.6.0` 소스)
- `[vD-docker]` https://docs.vllm.ai/en/v0.34.0/deployment/docker/
- `[PG-sec]` https://www.postgresql.org/support/security/

## 0. 요약

- 모든 이미지는 판과 digest로 고정한다(7장 목록). 레지스트리에서 읽은 digest는 멀티 아키텍처 목록(index)의 것이다.
- 필수 설정은 `${VAR:?메시지}`로 막는다. 이것은 "비어 있지 않음"만 검사한다. on/off 같은 값 검사는 Compose에 없다. nginx 설정 파일 이름에 값을 넣는 방법(1.2절)과 앱의 `Literal["on","off"]`로 막는다.
- **keycloak-config-cli는 지금의 realm 파일을 그대로 적용하지 못한다.** 두 가지 막힘이 있다(4.3절). 첫째 인증기 설정 별칭의 `:`를 Keycloak 26.8.2가 Admin API에서 거절한다. 둘째 `realm-management` client를 파일에 두면 비밀 읽기가 403이다. 별칭을 바꾸고 그 client를 빼면 적용되고, 고정 flow id와 `security-admin-console`의 바인딩이 그대로 남는다(실측).
- config-cli는 `${...}` 자리표시자를 기본으로 바꾸지 않는다. 켜지 않으면 `${OPENIT_WEB_CLIENT_SECRET}` 글자 그대로 client 비밀이 된다(4.3절). 이것이 R7 시험이 막으려는 사고와 같은 종류다.
- Keycloak 이미지에는 curl도 wget도 없다. 헬스체크는 bash의 `/dev/tcp`로 관리 포트 9000에 한다(실측 200).
- 한 GPU에 vLLM 둘: `--gpu-memory-utilization` 0.45씩, A가 답한 뒤 B를 띄운다(`deploy/vllm/wait_for.py`, 3절). 24 GB에서의 동시 기동은 이 PC에서 못 쟀다.
- GPU 없는 PC에서는 vLLM 서비스를 가짜 OpenAI 서버로 바꾸는 compose 덮어쓰기 파일(`-f base -f fake`)로 시험한다. 단, 기본 파일의 `${VAR:?}`는 덮어써도 먼저 평가되므로 시험에서 더미 값을 줘야 한다(실측).

## 1. Compose 동작

### 1.1 필수 설정과 보간

- 문법 [C-interp]:
  - `${VAR:?오류}`: 값이 없거나 비어 있으면 오류로 멈춘다.
  - `${VAR?오류}`: 값이 없을 때만 멈춘다. 빈 값은 통과한다.
  - `${VAR:-기본}`, `${VAR:+대체}`. 중첩할 수 있다(`${A:-${B}}`).
  - 정규식 검사나 `${VAR/foo/bar}` 같은 확장 문법은 없다. "Other extended shell-style features ... are not supported".
- **[실측]** `docker compose config`에서 값이 없을 때와 빈 값일 때 모두 `required variable OPENIT_WEB_CLIENT_SECRET is missing a value: <메시지>`로 멈춘다. `up`은 컨테이너를 만들기 전에 멈춘다. 보간은 `environment`, `volumes.source` 등 어디서나 된다.
- **[실측]** 값 검사가 없으므로 `OPENIT_ADDRESS_LIMITS=maybe`는 보간을 통과한다.
- **보간은 파일마다 합치기 전에 한다 [실측].** `-f base.yaml -f override.yaml`에서 override가 해당 키를 `!override`로 바꿔도 base의 `${HF_TOKEN:?}`는 먼저 평가되어 멈춘다. 가짜 서버 시험에서도 `HF_TOKEN`에 더미 값이 필요하다. 해당 변수를 override에서 없애려면 base가 아닌 별도 파일로 나누어야 한다.
- 비밀값에 `$`가 들어가면 env 파일(`.env`)에서 보간된다 [실측]. `ab$cd`는 `The "cd" variable is not set` 경고와 함께 `ab`가 된다. 작은따옴표(`'ab$cd'`)로 감싸면 글자 그대로다 [C-spec "Env_file format"]. 그런데 `docker compose config`는 이 값을 `ab$$cd`로 표시한다(환경에는 `ab$cd`로 들어간다고 본다, 컨테이너 안에서는 시험하지 않았다, 미검증). **설치 때 만드는 난수 비밀은 영숫자와 `-`, `_`만 쓴다.** 그러면 이 문제가 없다.
- env 파일 형식 [C-spec]: `VAR=값`, 따옴표 규칙, `required: false`로 파일 없음 허용, `format: raw`로 보간 끄기. `environment:`가 `env_file:`보다 우선한다.
- **선택값을 `on`/`off`로 제한하는 방법 (Q92):**
  1. `${OPENIT_ADDRESS_LIMITS:?on 또는 off}`로 비어 있음을 막는다 [실측].
  2. 값이 on이나 off가 아니면 nginx가 시작하지 않게 한다 [실측]. 설정 조각을 `limits-on.conf`, `limits-off.conf`로 두고 디렉터리째 마운트한 뒤, 템플릿에서 `include /etc/nginx/openit-limits/limits-${OPENIT_ADDRESS_LIMITS}.conf;`로 읽는다. 공식 nginx 이미지는 `/etc/nginx/templates/*.template`을 시작 때 `envsubst`로 풀어 준다. 값이 `maybe`이면 `open() ".../limits-maybe.conf" failed (2: No such file or directory)`와 `nginx: configuration file ... test failed`로 멈췄다.
  3. 앱은 이미 `Literal["on","off"]`로 거절한다(`settings.py`).
  - **되지 않는 방법 [실측]:** `volumes`의 `bind: {create_host_path: false}`로 없는 파일 마운트를 막으려 했으나, Docker Desktop에서 `docker compose run`은 `limits-maybe.conf`라는 디렉터리를 만들고 계속 갔다. 이 속성에 기대지 않는다.
  - 대안: 설치 설정을 검사하는 일회성 서비스(`case "$X" in on|off) ;; *) exit 1;; esac`)를 두고 proxy와 app이 `service_completed_successfully`로 기다리게 한다. 서비스가 하나 늘어난다. 위 1~3으로 충분하면 쓰지 않는다.

### 1.2 일회성 서비스와 depends_on

- `condition` 값은 `service_started`, `service_healthy`, `service_completed_successfully`다. `required: false`와 `restart: true`도 있다 [C-spec "depends_on"].
- **[실측]** 일회성 서비스(`restart: "no"`)에 `service_completed_successfully`를 걸면 의존하는 서비스는 그것이 0으로 끝난 뒤에 시작한다. 이미 끝난 일회성 서비스도 **`docker compose up -d`를 할 때마다 다시 실행된다**(두 번째 `up`에서 `job-1 Starting`, 로그에 실행 두 번). 갱신 명령 하나(Q49)에는 맞는 성질이다: `up -d`가 `db upgrade`와 realm 적용을 매번 다시 한다.
- **[실측]** 일회성 서비스가 0이 아닌 코드로 끝나면 `up`은 `service "bad" didn't complete successfully: exit 3`로 실패하고 의존하는 서비스를 만들지 않는다.
- 권장 순서:
  - `postgres` (healthy) → `db-upgrade` (`openit-admin db upgrade`, 일회성) → `app` (`db-upgrade`가 `service_completed_successfully`, `keycloak`이 `service_healthy`).
  - `postgres` (healthy) → `keycloak` (healthy) → `keycloak-config` (config-cli, 일회성) → `app`. app이 realm 적용 뒤에 뜨도록 한다. (`openit-web`, `openit-backend`가 있어야 앱이 동작한다.)
  - `vllm-a` (healthy) → `vllm-b` (healthy) → `app`. 묶음은 이와 다르다: 앱은 모델 서버를 기다리지 않고, B는 `depends_on`이 아니라 `deploy/vllm/wait_for.py`로 A를 기다린다(3절).
  - `app` (healthy) → `proxy`.
- `service_healthy`를 쓰는 서비스는 healthcheck가 있어야 한다. 없으면 `up`이 실패한다(공식 문서의 조건 정의, 이 PC에서 시험하지 않았다, 미검증).
- 일회성 서비스에는 `restart: "no"`(기본)를 둔다. `restart: unless-stopped`를 주면 끝난 뒤 다시 도는 문제가 생긴다(문서의 정의에서 읽었고 시험하지 않았다, 미검증).

### 1.3 비밀값 전달

- 최상위 `secrets:`에 `file:`이나 `environment:`를 쓰면 `/run/secrets/<이름>`에 읽기 전용으로 놓인다 [C-spec "secrets"]. 기본 모드는 0444다.
- **`file:` 원본이면 `uid`, `gid`, `mode`는 조용히 무시된다**(내부가 bind mount라서). 그 속성은 `environment:` 원본일 때만 적용된다 [C-spec]. 그러므로 `file:` 비밀의 보호는 호스트 파일의 권한(설치 설정 파일 0600, 상위 디렉터리)에 달려 있다.
- 앱 설정은 `OPENIT_*` 환경 변수와 `.env`만 읽는다(`settings.py`는 `secrets_dir`를 쓰지 않는다). 그래서 앱·Keycloak·config-cli에는 `environment:`로 넣는 것이 가장 단순하다. 환경 변수는 `docker inspect`로 보인다(Docker의 일반 동작, 이 노트에서 따로 시험하지 않았다, 미검증). 이 차이를 ASVS 13.3.x 행에 적는다. 파일 비밀을 쓰려면 이미지 쪽에서 `*_FILE`을 읽게 해야 한다.
  - Postgres 공식 이미지는 `POSTGRES_PASSWORD_FILE`을 읽는다(공식 이미지 문서, 이 노트에서 읽지 않았다, 미검증).
  - Keycloak은 `kc.sh`의 `--password:file`/`:env` 형식이 있다(키워드 `bootstrap-admin user --password:env`, `keycloak-and-auth.md`에 기록됨).
  - vLLM의 `HF_TOKEN`, `VLLM_API_KEY`는 환경 변수다. 파일 입력은 없다.
- 권장: 설치 설정 파일 하나(`.env`, 0600)에 설치처 값과 난수 비밀을 두고 `docker compose --env-file`로 읽는다. 서비스별로 필요한 변수만 `environment:`에 이름으로 적어 넘긴다(전체 `env_file:`을 모든 서비스에 주지 않는다). 그러면 DB 비밀번호 하나를 세 서비스가 갖는 문제(carryover "서비스마다 DB 계정")를 서비스별 변수로 나눌 수 있다.

### 1.4 헬스체크: 이미지마다 있는 도구

헬스체크 문법은 `test: ["CMD", ...]` 또는 `["CMD-SHELL", "..."]`, `interval`, `timeout`, `retries`, `start_period`, `start_interval`이다 [C-spec "healthcheck"]. 이미지가 가진 도구는 아래와 같다.

| 이미지 | 있는 것 | 없는 것 | 권장 `test` |
|---|---|---|---|
| `postgres:18.7-trixie` | `pg_isready` [실측] | (curl, wget은 확인 못함, 미검증) | `["CMD-SHELL","pg_isready -U $$POSTGRES_USER -d $$POSTGRES_DB"]` |
| `quay.io/keycloak/keycloak:26.8.2` | `bash`(UBI9 micro) [실측] | curl, wget, nc, python3, openssl [실측] | bash `/dev/tcp`로 `127.0.0.1:9000`의 `/health/ready` (아래) |
| `nginx:1.30.8-alpine-slim` | busybox `wget`, `nc` [실측] | curl [실측] | `["CMD","wget","-q","-O","/dev/null","http://127.0.0.1:<내부 상태 포트>/..."]` |
| `python:3.12.16-slim-trixie`(앱) | `python3` [실측] | curl, wget, uv [실측] | `["CMD","python3","-I","-c","import urllib.request as u;u.urlopen('http://127.0.0.1:8000/healthz',timeout=3)"]` |
| `vllm/vllm-openai:v0.34.0` | Dockerfile의 기본 단계가 `curl`을 설치한다 [소스: `docker/Dockerfile` v0.34.0 756행 부근] | (실행 이미지는 내려받지 않아 확인 못함, 미검증) | `["CMD","curl","-f","http://127.0.0.1:8000/health"]` |
| `adorsys/keycloak-config-cli:6.6.0-26.8.1` | `curl`, `wget`, `java`, `sh`(Ubuntu 26.04) [실측] | | 일회성이라 헬스체크 없음 |

- Keycloak 헬스체크 [실측]: `KC_HEALTH_ENABLED=true`를 주면 관리 인터페이스(9000)에 `/health/ready`가 열린다. 아래 명령은 `HTTP/1.1 200 OK`와 `"status": "UP"`을 돌려주었다.
  ```
  bash -c 'exec 3<>/dev/tcp/127.0.0.1/9000 && printf "GET /health/ready HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n" >&3 && head -1 <&3 | grep -q 200'
  ```
  `start-dev`와 `start` 둘 다 9000에서 관리 인터페이스가 올랐다(로그 "Management interface listening on http://0.0.0.0:9000"). 9000은 프록시하지 않는다 [KC-proxy "You should not proxy port 9000"].
- 이 PC에서 Keycloak(H2, `start-dev`)은 컨테이너 시작 약 10~15초 뒤 ready였다. PostgreSQL을 쓰는 첫 기동은 DB 구조를 만들기 때문에 더 길다(미검증). `start_period`를 넉넉히(60초 이상) 둔다.
- 앱의 `/healthz`는 컨테이너 헬스체크에, `/readyz`는 외부 감시에만 쓴다(carryover "Health checks"). vLLM이 죽었다고 앱을 재시작하지 않는다.
- vLLM `/health`는 `--api-key`가 있어도 인증 없이 200이다(carryover). 그래서 vLLM 헬스체크는 모델이 실제로 올랐는지 보지 못한다. 준비 확인은 `/v1/models`(키 필요)가 더 낫다. `curl -f -H "Authorization: Bearer $VLLM_API_KEY" http://127.0.0.1:8000/v1/models`.

### 1.5 stop_grace_period

- 기본은 10초다. 그 안에 끝나지 않으면 SIGKILL이다 [C-spec "stop_grace_period"]. 형식은 `1m30s`다.
- 값:
  - app: 앱의 종료 유예가 70초이므로(`OPENIT_SHUTDOWN_GRACE_SECONDS`, 기본 70) **90초**. 유예를 바꾸면 이 값이 항상 더 크도록 설치 설정에서 하나의 값으로 만든다(예: 유예 + 20).
  - vllm-a, vllm-b: 진행 중 요청이 한 턴 안에 끝나므로 30초로 충분하다(판단).
  - keycloak: 30초, postgres: 기본 10초보다 길게 30초(체크포인트, 판단).
  - proxy: nginx는 SIGQUIT이 느긋한 종료다. 공식 이미지의 STOPSIGNAL은 SIGQUIT으로 알고 있다(기억, 미검증). 열린 SSE 연결이 있으면 종료가 길어지므로 `stop_grace_period`를 앱의 값보다 짧게 둔다(앱을 먼저 멈추게 순서가 있다: Compose는 의존 순서의 역순으로 멈춘다 [C-spec "depends_on"]).

### 1.6 GPU 예약

- 문법 [C-gpu]:
  ```yaml
  deploy:
    resources:
      reservations:
        devices:
          - driver: nvidia
            count: all          # 또는 device_ids: ["0"]. 둘 중 하나만.
            capabilities: [gpu]
  ```
  `capabilities`가 없으면 배포가 실패한다. `count`와 `device_ids`를 함께 쓰면 오류다. 짧은 형태 `gpus: all`도 있다 [C-spec "gpus"].
- **[실측] Docker Desktop(WSL2)에서 된다.** `count: all`과 `device_ids: ["0"]` 모두 `docker compose run`으로 `nvidia-smi -L`이 `GPU 0: NVIDIA GeForce RTX 4070 SUPER`를 출력했다. `docker info`의 Runtimes에 `nvidia`가 있다.
- Docker Desktop 문서는 요구를 이렇게 적는다 [DD-gpu]: NVIDIA GPU가 있는 Windows, 최신 Windows 10/11, WSL 2를 지원하는 최신 NVIDIA 드라이버, `wsl --update`, Docker Desktop의 WSL 2 백엔드. 이 문서에 Compose 언급은 없다. 위 실측이 그 근거다.
- WSL의 제한 [WSL-cuda]: 드라이버는 Windows에만 둔다("you must not install any NVIDIA Linux GPU driver within WSL"). 컨테이너 툴킷은 `--gpus all`만 지원하고, 다중 GPU에서 특정 GPU를 고를 수 없다. 이 서버는 GPU가 한 장이므로 `count: all`이 WSL과 리눅스에 모두 통한다. `device_ids`는 쓰지 않는다.
- 일반 리눅스는 NVIDIA 드라이버와 NVIDIA Container Toolkit이 필요하다. 최신 툴킷은 v1.20.2(2026-11-17, GitHub 릴리스)다. 설치 문서에 "툴킷 판은 최신으로"를 적는다. 툴킷의 보안 권고는 이 노트에서 읽지 않았다(미검증).
- 한 GPU를 두 서비스가 예약해도 막지 않는다. 예약은 접근 권한이지 메모리 분할이 아니다. 분할은 vLLM의 `--gpu-memory-utilization`으로 한다(3장).

### 1.7 로그 드라이버

- 기본은 `json-file`이고 **회전하지 않는다** [D-log "By default, no log-rotation is performed"]. 문서는 `local` 드라이버를 권한다. 회전이 기본이고 형식이 효율적이라고 한다.
- 서비스별: `logging: {driver: local, options: {max-size: "10m", max-file: "5"}}`. 모든 서비스에 같은 값을 YAML 앵커(`x-logging: &logging`)로 준다. 데몬 전체 기본은 `/etc/docker/daemon.json`의 `log-driver`, `log-opts`이고 새로 만든 컨테이너에만 적용된다 [D-log].
- 운영자가 바꿀 자리(요구사항 §10 항목 13, carryover "Log driver"): 앵커의 `driver`와 `options`를 설치 설정 값으로 받는다. `driver: ${OPENIT_LOG_DRIVER:-local}`처럼 하고, 옵션 맵은 드라이버마다 달라서(`syslog-address` 등) 설치 설정에서 옵션을 통째로 넘기는 방식은 Compose 보간만으로는 안 된다. 쉬운 길은 compose 파일에 드라이버 맵을 하나 두고 운영자가 `docker-compose.override.yaml`의 `x-logging`을 바꾸는 것이다(판단). journald와 syslog는 호스트에 해당 데몬이 있어야 한다 [D-log].
- `docker logs`는 `none` 드라이버에서만 비어 있다고 문서가 적는다. 다른 드라이버에서의 `docker logs` 동작은 읽지 못했다(미검증).
- Docker Desktop의 데몬 설정은 Desktop 설정 화면이나 `~/.docker/daemon.json`이다. 서비스별 `logging:`은 어느 쪽에서나 같다.

## 2. 이미지 판과 고정

레지스트리 API로 읽었다(2026-11-29). digest는 멀티 아키텍처 목록의 것이다. amd64만 쓴다.

| 용도 | 이미지와 판 | digest | 날짜 |
|---|---|---|---|
| PostgreSQL | `postgres:18.7-trixie` | `sha256:64c8b0d31e4ab6ea665e8426ea406a94bf52de3c05b3a4a8bf713704eefa9328` | 2026-11-26 |
| (alpine 대안) | `postgres:18.7-alpine3.24` | `sha256:0115267ab5a509022df9319c77be365cef335adb71556c75f60f5360ee247e71` | 2026-11-21 |
| Keycloak | `quay.io/keycloak/keycloak:26.8.2` | `sha256:7e66a96e4739239070aeaf72e4c5decf0f7f682cfc725b9f7ea2b336eaba38b3` | 릴리스 2026-11-05, 이미지 다시 빌드 2026-11-19(`26.8.2-3`과 같은 digest) |
| realm 적용 | `adorsys/keycloak-config-cli:6.6.0-26.8.1` | `sha256:1fafe0823820981c5d33d0e7682a27a817f4a178ab6933387a5c2fca366f92f2` | 2026-11-24 |
| 모델 서버 | `vllm/vllm-openai:v0.34.0` | `sha256:20fdb089454afbb324efa4110a2c025ff7b27cc1a086e07aa580b18df8ad1ce1` | 2026-11-16 (amd64 레이어 약 10 GB) |
| 앱 기반 | `python:3.12.16-slim-trixie` | `sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016` | 2026-11-28 |
| 웹 빌드 | `node:24.22.3-trixie-slim` | `sha256:4d00acb4bcc42c454c4eb801526f7ad7f772ea3bd4fd168c5cc2e384abcbb9d4` | 2026-11-24 |
| 프록시 | `nginx:1.30.8-alpine-slim` | `sha256:e9eaa7298465eab06d618c51556fdcf3fb5061f9ff40bd28ee898fbd7ee7f900` | `reverse-proxy-choice.md`의 값. 이번에 이 digest로 `nginx -t`와 템플릿 동작을 실측했다 |
| 출시 점검(7단계 3부) | `ghcr.io/aquasecurity/trivy:0.76.2` | `sha256:8f6bb947dbc528902e11f2f5be52f7b519f6a39d5d148f41166f2040499768fb` | 릴리스와 이미지 2026-11-05(Docker Hub `aquasec/trivy:0.76.2`도 같은 digest). 확인 2026-11-30: GitHub 릴리스, 두 레지스트리의 digest, Trivy 보안 권고(2.1절), Rekor 기록 |

- **config-cli와 Keycloak 26.8.2:** config-cli 6.6.0(2026-11-24)의 시험 목록은 Keycloak 26.0.5, 26.1.0, 26.5.5, 26.6.2, 26.7.4, 26.8.1이고 기본은 26.8.1이다 [KCC README "Compatibility with keycloak"]. **26.8.2용으로 빌드된 이미지는 없다**(`6.6.0-26.8.2` 태그 404). 가장 가까운 `6.6.0-26.8.1`을 26.8.2에 대해 돌려 realm 적용이 되는 것을 실측했다(4.3절). 이미지의 Keycloak 클라이언트 라이브러리 판과 서버 판이 다른 조합이라는 점은 알려진 위험으로 남는다. 26.8.3 이상이 나오면 `latest-26.8.x` 태그가 생기는지 본다.
- **Keycloak 이미지 태그:** `26.8.2`, `26.8`, `latest`, `26.8.2-3`이 같은 digest다. 리비전 `-0`~`-2`는 다른 digest다. 리비전 접미사는 기반 이미지의 보안 갱신이므로 digest로 고정하면 갱신 시 의식적으로 올린다.
- **Python:** 앱은 `requires-python >=3.12`다. 3.12.16은 3.12의 현재 패치이고 `3.12-slim-trixie`와 같은 digest다. 3.12의 지원 기간은 이 노트에서 읽지 않았다(미검증). 3.13을 쓰려면 `uv.lock`과 시험을 다시 돌려야 한다.
- **Node:** 24.22.3(코드명 Krypton)에 npm 11.19.1이 딸려 있다(nodejs.org `index.json`). `web/package.json`의 `engines.npm >=11.10.0`을 충족한다. 같은 `index.json`에 v26.13.1(Lithium, lts 표시)도 있다. 지금 `web/`는 24로 맞춰 시험했으므로 24를 쓰고, 26으로 올리는 일은 따로 한다. 이미지 안의 npm 판은 이 PC에 로컬로 있던 옛 `node:24-slim`만 있어 새 이미지에서는 확인하지 못했다(미검증). 빌드에서 `npm -v`를 출력해 검사한다.
- **PostgreSQL:** Debian(trixie)판을 권한다. 시험(`postgres:18`, `keycloak-and-auth.md`)과 같고, `pg_dump`가 백업에 쓰인다. alpine은 작지만 로케일·정렬 규칙이 다르다. DB를 한 번 만들면 바꾸기 어려우므로 첫 설치 전에 고른다.
- **vLLM의 Qwen3 GPTQ W4A16:** 모델은 `compressed-tensors`(llm-compressor) 형식 W4A16이다. 별도 플래그 없이 `config.json`의 `quantization_config`를 읽는다. 0.34.0에서 `quantization=compressed-tensors`, `MarlinLinearKernel`, `Model loading took 5.68 GiB`로 뜬다 [실측, `vllm-and-token-budgets.md` 4장, RTX 4070 SUPER]. 이 노트에서 다시 돌리지 않았다. 새 GPU에서의 첫 기동 로그를 배포 점검 항목으로 둔다.

### 2.1 최근 보안 권고

- **Keycloak:**
  - GHSA-6qm4-x97f-55fh(CVE-2026-18963, 2026-11-19, **Critical 9.1**): 인증 없이 아무 사용자의 비밀번호 재설정을 시작할 수 있는 reset-credentials flow 우회. 영향: 26.0.0~26.4.14, 26.5.0~26.6.5, 26.7.0~26.7.1. 고친 판: 26.4.15, 26.6.6, 26.7.2. **26.8 계열은 영향 목록에 없다.** 26.8.2가 이 수정을 포함하는지는 권고문에 직접 적혀 있지 않다(미검증). 우리 realm은 `resetPasswordAllowed: false`다. 이 권고는 `https://github.com/keycloak/keycloak/security/advisories/GHSA-6qm4-x97f-55fh`.
  - 2026-08~09의 다른 권고(제목만 읽음, 영향 판은 읽지 않음, 미검증): GHSA-xpwp-2pcm-8xq3(High, 재사용 방지 우회, DB 드라이버 불일치), GHSA-2888-g6qc-w4mj(High, 경로 매처의 URI 정규화 부족으로 인가 우회), GHSA-3692-rrj9-24qw(Moderate, 사용자 이벤트 지표의 무제한 cardinality), DCR 정책 두 건(High), SAML 중개 세 건(우리는 쓰지 않음), LDAP 한 건. 목록: `https://github.com/keycloak/keycloak/security/advisories`.
  - 경로 매처 건은 프록시가 `DELETE` 경로를 막는 규칙(R23)과 관련이 있을 수 있다. 영향 판을 읽어 26.8.2가 포함되는지 확인한다(미검증).
- **PostgreSQL:** 18.7(2026-11 중순 이후)이 46건 이상을 고쳤다. 대부분 CVSS 8.8로 임의 코드 실행이다(plperl, 형 혼동, use-after-free 등). 클라이언트 쪽 `pg_dump`/`pg_restore`도 있다(CVE-2026-116330 tar 복원 psql 명령 주입, CVE-2026-116314 비평문 아카이브 검증 부족, CVE-2026-116318 NOT NULL 제약 이름을 통한 SQL 주입). **백업·복원 도구는 18.7 이상으로 맞춘다.** 목록은 [PG-sec]. 18.6 이하에서 쓰지 않는다.
- **vLLM:** GitHub 권고 목록(최근 10건, 제목만)에 GHSA-xgh8-qwjh-q853(Moderate 6.5, `/v1/system…` 경로가 `--trust-request-chat-template` 검사를 건너뜀, 요청의 `chat_template_kwargs`로 시스템 블록을 바꿀 수 있음)이 있다. 상세 쪽은 영향 범위를 "0.32.0rc0 이상 0.34.0 이하"와 "0.32.0rc0~0.33.0"으로 모순되게 적고, 고친 판을 0.34.0이라 한다(본문과 필드가 다름, 어느 쪽이 맞는지 미검증). 모델 서버는 내부망에서 `--api-key`로만 열려 있으므로 노출은 앱뿐이다. 앱이 보내는 요청에는 `chat_template_kwargs`로 `enable_thinking`만 넣는다. 그 밖의 Moderate는 멀티모달·음성 입력을 쓰는 경로라 우리와 관계가 없다(제목 기준, 미검증). 목록: `https://github.com/vllm-project/vllm/security/advisories`.
- **nginx:** `reverse-proxy-choice.md` 6.x의 표를 따른다. 1.30.8이 2026-11-23 현재의 stable 수정판이다.
- **Docker:** 최신 릴리스는 Docker Engine(moby) 29.10.1(2026-11-24), Compose 5.8.1(2026-11-27, GitHub)이다. 이 PC의 Desktop은 Engine 28.5.1, Compose 2.40.3이다. 이 노트의 Compose 동작은 2.40.3에서 시험했다. 문법에 필요한 최소 판: `!override`, `!reset`(2.24 이상으로 알고 있음, 기억, 미검증), `healthcheck.start_interval`(2.20.2), `depends_on.required`(2.20.0) [C-spec]. 설치 문서에 "Compose 2.24 이상"을 적고 `docker compose version`으로 검사하게 한다.
- Python 3.12.16, Node 24.22.3, 이미지 기반 OS의 보안 권고는 이 노트에서 따로 읽지 않는다. 출시 전 `deploy/release-check.sh`(Trivy)가 잠금 파일과 고정 이미지 전부의 알려진 취약점을 본다(2.2절).
- **Trivy(2026-11-30 확인):** 저장소의 보안 권고 다섯 건을 모두 읽었다(`https://github.com/aquasecurity/trivy/security/advisories`, GitHub API `security-advisories`).
  - GHSA-69fq-xp46-6x23(Critical, 2026-03-21, 갱신 2026-03-30): 탈취된 자격 증명으로 악성 v0.69.4 릴리스(GitHub, GHCR, ECR, Docker Hub, deb/rpm)와 Docker Hub의 악성 v0.69.5, v0.69.6 이미지가 올라갔고, `trivy-action`·`setup-trivy`의 태그가 바꿔치기되었다. 권고문은 "digest로 참조한 이미지"와 v0.69.3 이하는 영향이 없다고 하고, 악성 산출물은 모두 지웠다고 한다. 0.76.2는 그 뒤(2026-11-05)의 릴리스다. 우리는 GitHub Action을 쓰지 않고 이미지를 digest로 고정한다.
  - GHSA-mcj4-mphf-j9ff(High, <0.71.1, 조작된 DB 등 내려받은 산출물을 통한 경로 탐색), GHSA-8rc5-4fr6-64pw(Moderate, <0.72.0, 플러그인 관리자의 경로 탐색), GHSA-q3fv-x8vg-qqm4(Moderate, <0.71.0, Helm 차트 tar 폭탄), GHSA-xcq4-m2r3-cmrj(Moderate, <0.51.2, 악성 레지스트리로의 자격 증명 유출). **0.76.2는 어느 영향 범위에도 들지 않는다.** 자격 증명 유출 건은 우리 점검이 레지스트리 로그인을 컨테이너에 주지 않으므로 어느 판에서도 해당하지 않는다.
  - 0.76.2 릴리스 노트: Alpine 3.24.3 재빌드(musl CVE-2026-107891, libcurl 24건), golang.org/x/net 0.62.0, go-jose 4.1.6. 0.76.x 중 최신이며 그 뒤의 판은 없다(GitHub 릴리스 목록, 2026-11-30).
  - 서명: 공개 Rekor 로그(`rekor.sigstore.dev`, digest로 검색)에 이 digest를 담은 기록이 23건 있고, 그중 6건은 2026-11-05 12:49 UTC에 인증서 주체 `https://github.com/aquasecurity/trivy/.github/workflows/reusable-release.yaml@refs/tags/v0.76.2`(발급자 sigstore)로 서명되었다. Docker Hub의 태그 push 시각(12:48 UTC)과 맞는다. 서명 자체를 cosign으로 검증하지는 않았다(이 PC에 cosign이 없다, 미검증). 나머지 기록은 다른 주체(재배포 도구 등)의 것이다.

### 2.2 출시 점검: Trivy

`deploy/release-check.sh <출력 폴더>`가 Trivy 하나로 SBOM(CycloneDX)과 알려진 취약점을 본다(설계 "출시 점검" (A), "큰 표준 도구 하나"). 고른 이유: SBOM과 취약점 점검, 잠금 파일과 이미지를 한 도구가 한다. syft+grype, pip-audit, `npm audit`를 잇는 (B)보다 도구와 DB가 하나다.

- **`uv.lock` 지원 [문서]:** v0.59.0(2025-01-30)의 "add support for uv"(#8080)와 "uv dev and optional dependencies"(#8134), v0.75.0의 "support uv workspace lockfiles"(#10553)(태그 v0.76.2의 `CHANGELOG.md`). 태그 v0.76.2의 `docs/guide/coverage/language/python.md`: uv는 SBOM·취약점 ✓, "Trivy uses `uv.lock` to identify dependencies", 개발 의존성은 `--include-dev-deps`로만 넣는다. `package-lock.json`은 같은 문서 묶음의 Node.js 쪽(npm)에 있다.
- **이미지는 레지스트리에서 [문서]:** `--image-src remote`(기본 순서는 docker, containerd, podman, remote; `docs/guide/target/container_image.md`). Docker 소켓을 넘기지 않는다. 소켓은 읽기 전용으로 붙여도 API 전체(컨테이너 생성 포함)를 주므로 호스트의 root와 같다. 레지스트리에서 digest 그대로 읽으므로 점검하는 것이 배포하는 것과 같다. `--platform linux/amd64`.
- **DB [문서]:** `trivy-db`와 `trivy-java-db`(Java 아티팩트 색인, jar 식별용)를 `mirror.gcr.io/aquasec`에서, 안 되면 `ghcr.io/aquasecurity`에서 받는다(`docs/guide/configuration/db.md` "Default Locations"). 처음에 한 번 받고 (`--download-db-only`, `--download-java-db-only`) 대상마다 `--skip-db-update --skip-java-db-update`로 같은 DB를 쓴다. 캐시 폴더(`--cache-dir`)에 DB와 스캔 캐시가 함께 있다(`docs/guide/configuration/cache.md`).
- **밖으로 가는 것 [문서]:** 사용 통계와 판 확인은 `check.trivy.dev`로 가며 둘 다 꺼야 연결이 없다(`docs/guide/advanced/air-gap.md`, `telemetry.md`): `TRIVY_DISABLE_TELEMETRY`, `TRIVY_SKIP_VERSION_CHECK`. Maven Central 조회는 `--offline-scan`으로 끈다(`coverage/language/java.md`; 잠금 파일 둘에는 해당 없고 이미지의 jar는 Java DB로 식별한다).
- **판정 [문서]:** 대상마다 두 번 본다. 한 번은 모든 심각도의 JSON 보고서(`--format json --list-all-pkgs`)이고, `trivy convert --format cyclonedx`로 SBOM을 만든다. 또 한 번은 `--severity HIGH,CRITICAL --ignore-unfixed --exit-code 10`이다(스캔 캐시로 다시 내려받지 않는다). `convert`에는 `--ignore-unfixed`가 없어(CLI 참조 `trivy_convert.md`) 판정은 스캔 쪽에서 한다.
- **받아들인 발견 [문서, 실측]:** `deploy/trivyignore.yaml`은 Trivy의 YAML 무시 파일 형식(`id`, `paths`, `purls`, `statement`, `expired_at`; `docs/guide/configuration/filtering.md` ".trivyignore.yaml", 실험 기능 표시)이고, 판정 스캔에만 읽기 전용으로 주어 `--ignorefile`과 `--show-suppressed`로 읽힌다. 전체 보고서와 SBOM은 `--ignorefile ""`로 거르지 않는다. Trivy는 만료된 항목을 그냥 적용하지 않을 뿐이므로(실측: `expired_at: 2000-01-01`이면 다시 보고), 스크립트가 먼저 파일을 읽어 `statement`나 `expired_at`이 없는 항목을 거절하고(종료 4) 만료된 항목이 있으면 실패한다(종료 5). 받아들인 것은 템플릿의 `.ModifiedFindings`로 `<name>.ignored.txt`에 이유와 함께 적힌다(실측: 판정 범위 밖의 MEDIUM이나 고칠 판 없는 HIGH는 거기 나오지 않는다). 커밋된 파일은 항목 없이 시작한다. 받아들이는 일은 출시하는 사람이 출시 때 정한다.
- **SBOM에는 취약점이 없다 [실측]:** `convert --format cyclonedx`는 구성요소만 쓴다(Trivy가 "`--format cyclonedx` disables security scanning"이라고 알린다). 취약점은 같은 대상의 JSON 보고서와 `.fixable.txt`에 있다. CycloneDX 판은 1.7이다.
- **이 PC의 첫 실행 [실측, 2026-11-30]:** 대상 9개(잠금 파일 둘, 이미지 일곱)에 약 14분. DB 받기 약 1분 30초(취약점 DB 15초, Java DB 77초), 캐시는 약 3.3 GB. vLLM 이미지(amd64 압축 10.0 GB) 첫 스캔이 약 11분 30초이고, 그동안 컨테이너의 수신량이 19 GB를 넘었다(압축 크기의 두 배 가까이, 원인은 보지 않았다). 같은 캐시로 다시 보는 판정 스캔은 몇 초다. Docker 데몬에는 Trivy 이미지 말고 아무 이미지도 받지 않는다(레지스트리에서 직접 읽는다).
- **그날의 결과 [실측, 2026-11-30, DB 2026-11-30 01:09 UTC]:** 잠금 파일 둘(`uv.lock` 105개, `package-lock.json` 296개, 개발 의존성 포함)은 알려진 취약점 0건. 고칠 판이 있는 HIGH/CRITICAL: postgres 28(이미지에 든 `gosu`의 Go 표준 라이브러리 1.24.6 26건, `zstd`/`libzstd1` CVE-2026-124851), Keycloak 1(guava 33.6.0-jre, CVE-2026-102554, 고친 판 33.7.2), vLLM 154(`linux-libc-dev` 137, gnupg 계열, openssl, apt, setuptools 70.3.0), node 7(이미지에 딸린 npm 안의 `undici` 6.28.0, `brace-expansion` 5.0.9, `libzstd1`), python 1(`libzstd1`). config-cli와 nginx는 0. 모든 고정 digest는 그날 각 태그의 최신 digest였다(Docker Hub API) — 고정을 올려서 고칠 수 있는 것은 없었다. 기한과 판단은 운영 문서의 수정 기한 표(ASVS 15.1.1)를 따른다.


## 3. 한 GPU에 vLLM 둘

`vllm-and-token-budgets.md` 4, 6장과 채택값(3단계 설계 §11)을 따른다. 채택값은 `--max-model-len` A 5120, B 4096이다(설정의 `a_max_model_len`, `b_max_model_len` 기본값). 아래 산술은 이전 노트의 2048/1024 기준과 다르므로 다시 계산해야 한다.

- **메모리:** `--gpu-memory-utilization`은 **인스턴스별 상한**이고 `총 메모리 × 값`이다. 비워 두면 0.34.0에서는 1.0이 된다 [`vllm-and-token-budgets.md` 4장, 소스]. 두 서버 모두 값을 명시한다. 이전 노트의 산술: 가중치와 고정비가 인스턴스당 약 7.65 GiB(RTX 4070 SUPER, 12 GB, `max-model-len 2048`)이고, 24 GB에서 0.45씩이면 인스턴스당 KV가 약 2.9 GiB(약 21,000토큰)다. **채택 길이(5120, 4096)에서 KV가 한 시퀀스(A 5120토큰 = 약 720 MiB)를 담는지는 24 GB에서 재야 한다**(토큰당 144 KiB, 5120 × 144 KiB = 720 MiB). 합 0.90, 남는 10%(약 2.3 GiB)는 드라이버와 기타 몫이다. **24 GB에서의 동시 기동은 못 쟀다(미검증).** 첫 배포에서 기동 로그의 `GPU KV cache size`를 확인한다.
- **순서:** 두 서버가 동시에 시작하면 각자 "현재 비어 있는 메모리"를 보고 예산을 잡는 방식과 부딪힐 수 있다. 0.34.0은 다른 프로세스가 나중에 메모리를 잡는 경우를 문서가 경고한다 [`vllm-and-token-budgets.md` 4장]. 그러므로 A가 답한 뒤에 B를 띄운다. 묶음은 `depends_on`이 아니라 B의 진입점 `deploy/vllm/wait_for.py`로 한다: A의 `/v1/models`가 키에 답할 때까지 기다린 뒤 `vllm serve`가 된다. `depends_on`은 재부팅 뒤 Docker가 컨테이너를 다시 시작할 때 지켜지지 않기 때문이다. 이 순서는 판단이고 두 서버 동시 기동을 실측하지 않았다(미검증). 기동 시간이 길어지는 대가가 있다. 이 PC에서 모델 하나의 기동은 44초(컴파일 18.8초 포함)였다.
- **공통 플래그:** `--served-model-name openit-a`/`openit-b`, `--api-key`(또는 `VLLM_API_KEY`, 앱의 `OPENIT_VLLM_API_KEY`와 같은 값), `--default-chat-template-kwargs '{"enable_thinking": false}'`, `--max-model-len`. 양자화 플래그는 없다. 포트는 컨테이너 안에서 둘 다 8000이어도 된다(서비스 이름으로 구분). 호스트 포트는 게시하지 않는다.
- **컨테이너 인자:** 이미지의 ENTRYPOINT는 `vllm serve`다(Dockerfile v0.34.0). compose의 `command:`에는 모델과 플래그만 적는다. `command: ["/models/A", "--served-model-name", "openit-a", ...]`.
- **공유 메모리:** 공식 예시는 `--ipc=host`다. `--shm-size`도 된다 [vD-docker]. 텐서 병렬이 아니면 크게 필요하지 않다. Compose에는 `ipc: host` 또는 `shm_size: 2gb`가 있다(shm 크기는 판단, 미검증).
- **사용자:** 이미지는 기본이 root다. `--user 2000:0`으로 `vllm` 사용자(UID 2000)로 돌릴 수 있고, 그때 캐시 볼륨은 `/home/vllm/.cache/huggingface`에 마운트하고 그룹 0이 쓸 수 있어야 한다. 공식 `vllm-openai-nonroot` 빌드 대상은 있으나 Docker Hub에 그 이름의 태그는 없다 [vD-docker, 레지스트리 조회]. ASVS 13.4.x/15.2.x의 "root가 아닌 실행"을 맞추려면 `user: "2000:0"`과 볼륨 쓰기 권한을 시험한다(미검증).
- **가중치(비공개 HF 저장소, 커밋 고정, Q17):**
  - 첫 기동(온라인): `command: [<저장소>, "--revision", "<커밋 해시>", ...]`, `environment: HF_TOKEN`, 볼륨 `hf:/root/.cache/huggingface`(비루트면 `/home/vllm/...`)와 `VLLM_CACHE_ROOT`. `--tokenizer-revision`은 비우면 `--revision`을 따른다.
  - 다시 띄울 때: 캐시가 있으면 다시 받지 않는다. 오프라인 `HF_HUB_OFFLINE=1`로 띄우려면 **같은 `--revision <해시>`를 계속 줘야 한다**(해시 없이 `main`이면 `LocalEntryNotFoundError`) [`vllm-and-token-budgets.md` 6장, 공개 소형 저장소로 실측. 비공개 저장소는 미검증].
  - HF 토큰은 비밀값이다(`--hf-token` 인자는 프로세스 목록에 보이므로 환경 변수를 쓴다).
  - 두 서버(A, B)가 같은 캐시 볼륨을 함께 쓰면 동시에 내려받을 때 겹칠 수 있다. A가 healthy가 된 뒤 B가 뜨는 순서가 이것도 피한다(판단).
  - 12.3.1 예외(가중치 다운로드의 TLS)는 HF가 HTTPS로 내려준다는 것이다.
- **미리 받아 둔 경로:** `command: ["/models/merged_A_1118_w4a16", ...]`에 `volumes: ["${OPENIT_MODELS_DIR:?}/A:/models/A:ro"]`처럼 읽기 전용으로 마운트하고 `HF_HUB_OFFLINE=1`을 준다. 이 PC에서 같은 방식(로컬 경로 + `HF_HUB_OFFLINE=1`)으로 정상 기동했고 폴더의 템플릿과 생성 설정이 적용되었다 [`vllm-and-token-budgets.md` 6장, 실측]. 이 경로에서는 `--revision`이 쓰이지 않는다. 경로 값은 설정 값에서 받는다(CLAUDE.md "외부 위치는 설정에서").
- **헬스:** 위 1.4절. 첫 기동에서 가중치를 받는 동안 헬스체크가 실패하므로 `start_period`를 매우 길게(모델 내려받기 시간만큼, 예: 600초 이상) 두거나 첫 배포 때 미리 받아 두는 절차를 문서화한다.

## 4. Keycloak 운영 모드

### 4.1 필요한 설정 [KC-host, KC-proxy, KC-prod]

- `start`(개발 모드 `start-dev`가 아님). 운영 모드에서 `--hostname` 또는 `--hostname-strict false`가 반드시 있어야 하고, 둘 다 없으면 시작하지 않는다 [KC-host].
- **[실측] `start`에 설정을 하나도 주지 않으면** "Key material not provided to setup HTTPS ... see the `http-enabled` option"로 멈춘다. 아래를 주면 `Profile prod activated`, `started in 3.5s`(H2, 시험용 DB)로 떴다:
  ```
  KC_HOSTNAME=https://auth.example.test   # 공개 URL 전체
  KC_HTTP_ENABLED=true                     # 프록시가 TLS를 끝낸다
  KC_PROXY_HEADERS=xforwarded              # 또는 forwarded
  KC_HEALTH_ENABLED=true                   # 관리 포트 9000의 /health
  KC_DB=postgres  KC_DB_URL=jdbc:postgresql://postgres:5432/keycloak  KC_DB_USERNAME=…  KC_DB_PASSWORD=…
  ```
  (DB는 시험에서 `dev-file`을 썼고 PostgreSQL로는 이 노트에서 시험하지 않았다, 미검증. 옵션 이름 `KC_DB*`는 Keycloak 환경 변수 규칙이고 문서의 DB 안내를 이 노트에서 읽지 않았다, 미검증.)
- 환경 변수 이름은 옵션 이름을 `KC_`와 대문자·밑줄로 바꾼 것이다. 시험에서 `KC_HOSTNAME`, `KC_HTTP_ENABLED`, `KC_PROXY_HEADERS`, `KC_HEALTH_ENABLED`, `KC_BOOTSTRAP_ADMIN_USERNAME/PASSWORD`가 적용된 것을 확인했다.
- `KC_PROXY_HEADERS`: `forwarded`(RFC 7239) 또는 `xforwarded`. 프록시가 이 헤더를 **덮어써야** 한다. 잘못 구성하면 클라이언트가 값을 위조할 수 있다 [KC-proxy]. 또 `proxy-trusted-addresses`로 프록시 주소를 제한할 수 있다(주소는 위조될 수 있음) [KC-proxy]. 이 설치에서는 Keycloak 포트가 내부망에만 있으므로 프록시 말고는 닿지 않는다.
- **프록시에 노출할 경로 [KC-proxy]:** `/realms/`, `/resources/`, `/.well-known/`은 노출. `/admin/`과 `/realms/master/`는 **내부에서만**. `/metrics`, `/health`는 노출하지 않는다. `/`는 노출하지 않는다(전체를 열면 admin 경로도 열린다). 현재 설계(carryover)는 `auth.<도메인>`에서 관리 화면을 쓰는 것을 전제로 한다. 관리 화면(`/admin/`)을 바깥에 열 것인지는 사용자 결정이다(10장 질문 3).
- `hostname-backchannel-dynamic`(기본 false): 앱이 사설망 주소(`keycloak_internal_url`)로 Keycloak을 부를 때 토큰 응답·발견 문서에 들어가는 주소를 정한다. true이면 요청 헤더에서 동적으로 정하고 `hostname`이 전체 URL이어야 한다 [KC-host]. 앱이 내부 주소로 부를 때 발견 문서의 엔드포인트 주소가 공개 주소인지 내부 주소인지는 설계 §15.5의 "두 개의 Keycloak 주소" 시험이 확인해야 한다(이 노트에서 시험하지 않았다, 미검증).
- 운영 점검표 [KC-prod]: 관리 API와 콘솔은 별도 호스트나 경로, 프록시로 숨기기, 지원하는 운영 DB, `/health/ready`가 초기화 끝까지 DOWN, `http-max-queued-requests`(기본은 제한 없음, 설정 권고), IPv4만 쓰면 `JAVA_OPTS_APPEND=-Djava.net.preferIPv4Stack=true`.
- `start`는 시작 때마다 빌드 단계를 먼저 돈다(로그의 `build-15`). 시작이 몇 초 느려진다. `kc.sh build`로 만든 사용자 이미지에서 `--optimized`로 시작하면 줄지만 이미지가 하나 늘어난다. 이 묶음은 공식 이미지를 그대로 쓰므로(설치 도구와 이미지를 늘리지 않는다) 시작 때 빌드하는 쪽을 권한다(판단).
- **첫 관리자(master realm, 6.3.2):** 첫 기동에서 master realm이 아직 없을 때만 `KC_BOOTSTRAP_ADMIN_USERNAME`/`KC_BOOTSTRAP_ADMIN_PASSWORD`가 **임시** 관리자를 만든다(로그 `Created temporary admin user with username …` [실측]). 이미 master가 있으면 무시된다. 다른 방법: 기동 전에 `kc.sh bootstrap-admin user --username X --password:env VAR`(`keycloak-and-auth.md`, https://www.keycloak.org/server/bootstrap-admin-recovery). 비밀번호는 컨테이너 환경에 남으므로 설치 후 지우는 단계(6.3.2)와 짝으로 문서화한다.
- **`realm`의 비밀번호 차단 목록은 import 전에 있어야 한다 [실측].** 목록 파일(`openit-common-passwords.txt`)이 `data/password-blacklists/`에 없으면 Admin API의 realm 생성이 `Password denylist openit-common-passwords.txt not found!`로 500이 난다. 마운트: `./deploy/keycloak/…:/opt/keycloak/data/password-blacklists/openit-common-passwords.txt:ro`. 이 파일을 Keycloak(`keycloak` 서비스)에 마운트한다(config-cli에는 필요 없다).

### 4.2 realm 첫 가져오기와 다시 적용

- 두 방법이 있다.
  1. Keycloak 자체 `start --import-realm`과 `/opt/keycloak/data/import/*.json`: 첫 기동에서만 가져온다. 전략은 `IGNORE_EXISTING`이다(로그 `Full model import requested. Strategy: IGNORE_EXISTING`). 자리표시자 `${OPENIT_*}`는 **Keycloak 서버의 환경 변수**에서 풀린다 [실측: 비밀 `websecret1`, 리다이렉트 `https://example.test/auth/callback`].
  2. config-cli만 사용(`--import-realm` 없이): 빈 Keycloak에 realm을 만들고 이후에도 같은 명령으로 다시 적용한다 [실측, 아래 4.3절의 조건에서 성공, 두 번째 실행도 오류 없음 0.6초].
- **권장은 2다(단일 경로).** 이유: 방법 1과 2를 섞으면 첫 적용은 Keycloak이, 이후는 config-cli가 해서 어긋날 수 있고, 4.3절의 막힘을 첫 설치 때 알아챈다. 방법 2에서는 config-cli가 쓸 **관리자 로그인**이 필요하다. 6.3.2(임시 관리자 삭제) 이후에는 `admin-cli`와 임시 사용자가 없으므로, master realm에 서비스 계정 client를 두고 `KEYCLOAK_CLIENTID`, `KEYCLOAK_CLIENTSECRET`, `KEYCLOAK_GRANTTYPE=client_credentials`로 쓰는 방식이 맞다고 보지만 이 노트에서 시험하지 않았다(미검증). 설치 직후 한 번만 임시 관리자로 돌리는 방식이 가장 단순하다.

### 4.3 keycloak-config-cli 실측

환경: Keycloak 26.8.2(`start-dev`, 내부 Docker 망, 게시 포트 없음) + `adorsys/keycloak-config-cli:6.6.0-26.8.1` + `deploy/keycloak/openit-realm.json`(복사본). 파일은 건드리지 않았다.

| 번호 | 시험 | 결과 |
|---|---|---|
| 1 | 기본 설정(`var-substitution` 꺼짐), 파일 그대로 | client 생성이 `400 invalid_input`. `${OPENIT_PUBLIC_BASE_URL}` 등이 글자 그대로 남아서다 |
| 2 | `IMPORT_VARSUBSTITUTION_ENABLED=true`, 접두사 `${`, 접미사 `}`, `UNDEFINEDISERROR=false`, 파일 그대로, 빈 Keycloak | `Authenticator Config 'openit browser: is admin' not found. Config must be used in execution`. realm이 반쯤 만들어진 채 남는다(비원자적) |
| 3 | 2의 설정으로 `--import-realm`이 만든 realm에 다시 적용 | 흐름(flow)은 `No need to update flow`로 통과, 이어서 인증기 설정 갱신에서 `400`. Keycloak 로그: `ReservedCharValidator ... Character ':' not allowed.` |
| 4 | 별칭의 `:` 제거(`openit browser is admin` 등 6개), 파일에 `realm-management` client가 있음 | `403 Forbidden` (`ClientRepository.getClientSecret`, `realm-management` client). 같은 호출을 관리자 토큰으로 직접 해도 `HTTP 403`, 다른 client는 200 |
| 5 | 4에서 `realm-management` client도 뺌 | **성공**(오류 없음) |
| 6 | 5의 realm에서 `openit admin console` 하위 흐름의 requirement를 바꿔 다시 적용 | 로그 `Recreate top-level flow: openit admin console`. 적용 뒤 **flow id가 그대로(`ce6d1962-…`)이고 `security-admin-console`의 `authenticationFlowBindingOverrides.browser`도 그대로** |
| 7 | 5의 파일, 빈 Keycloak에 config-cli만(`--import-realm` 없이) | 성공. 고정 flow id가 그대로(`ce6d1962-…`) 만들어졌고 바인딩도 맞음. 같은 파일을 한 번 더 적용해도 오류 없음 |

해석:
- **고정 flow id와 바인딩(carryover의 질문):** 유지된다 [실측 6, 7]. 소스상 이유: client의 override 값이 이미 존재하는 flow의 id이면 그대로 쓰고, 아니면 별칭으로 보고 id로 바꾼다 [`ClientImportService.updateAuthenticationFlowBindingOverrides`]. 최상위 flow를 다시 만들 때는 먼저 그 flow를 쓰는 client의 바인딩을 임시 flow로 옮기고, 만든 뒤 옛 id로 되돌린다 [`UsedAuthenticationFlowWorkaroundFactory`]. 다시 만들 때 쓰는 요청 본문의 `id`는 기존 flow의 id다(`CloneUtil.patch(existing, import, "id")`). Keycloak이 본문의 id를 받아들여서 id가 같게 남았다. 이 동작은 Keycloak 판에 달려 있으므로 **Keycloak을 올릴 때마다 시험으로 확인한다**(carryover의 시험 항목). 바인딩이 어긋나면 되돌리기 실패는 경고(`Could not restore client authentication flow overrides`)만 남기고 계속될 수 있다 [소스], 그러므로 적용 뒤 바인딩을 직접 읽는 시험이 필요하다.
- **별칭의 `:` (시험 3):** Keycloak 26.8.2의 Admin API가 인증기 설정 별칭의 `:`를 거절한다. Keycloak 자체 `--import-realm`은 이 검사를 거치지 않아 통과한다. **realm 파일의 별칭 6개를 `:` 없이 바꿔야 config-cli 경로가 열린다**(예: `openit browser is admin`). 파일은 바꾸지 않았다(이 노트의 범위 밖). 별칭을 바꾸면 이미 설치된 realm에는 새 설정이 생기고 옛 설정은 `deleteUnused`로 지워질 것이다(소스상 추정, 미검증).
- **`realm-management` client (시험 4, 5):** 26.8.2에서 관리자 토큰으로도 이 client의 `client-secret` 읽기가 403이다. config-cli는 파일에 있는 client마다 비밀을 읽어 비교한다(`isClientEqual → getClientSecret`). 파일에서 `realm-management`를 빼면 통과한다. 이 client는 Keycloak이 realm마다 자동으로 만드는 것이므로 파일에 없어도 된다고 본다(`openit-backend`의 역할 매핑 등 파일의 다른 부분이 이 client의 역할을 참조하므로 빼도 되는지는 `clientScopeMappings`·`users`·`roles` 쪽까지 시험해야 한다. 시험 5에서는 오류가 없었지만 결과 상태를 모두 비교하지는 않았다, 미검증). 원인(26.8의 권한 변경 `changes-26_8_0.adoc` "Client secret no longer returned for view-only client permissions" 등과의 관계)은 추적하지 못했다(미검증).
- **자리표시자 (시험 1, 2):** config-cli의 치환은 꺼져 있고(기본), 켜면 기본 접두사 `$(`, 접미사 `)`다. 켜지 않으면 `${OPENIT_WEB_CLIENT_SECRET}`가 비밀로 들어가는 사고가 난다 [소스 `ImportConfigProperties`: `@DefaultValue("$(")`, `")"`, `undefinedIsError` 기본 true]. 켜고 접두사를 `${`로 바꾸면 Keycloak 내장 `${role_manage-events}` 같은 값(파일에 약 60개)도 읽는데, `undefinedIsError=false`일 때 그대로 남는다 [실측: 파일 그대로 적용하고 오류 없음]. README는 `${`를 쓰면 내장 변수를 `$${...}`로 이스케이프하라고 한다 [KCC README]. 이스케이프 없이 `UNDEFINEDISERROR=false`로 남기는 방식은 시험에서 통했지만 공식 권고와 다르다. 대안은 파일의 자리표시자를 `$(env:OPENIT_WEB_CLIENT_SECRET)` 형식으로 바꾸는 것이다. 이 경우 `--import-realm` 방식과는 맞지 않아 방법 2(config-cli 단독)로 가야 한다.
  - **비밀 값의 `$`·`+` 문제:** config-cli는 client 비밀을 HTTP Basic에 넣기 전에 직접 인코딩한다. 비밀을 이미 인코딩해서 주지 말라고 README가 적는다 [KCC README "Client-secret Basic authentication"]. 난수는 영숫자만 쓰므로 문제없다.
  - 설치 값이 비어 있으면 `${...:?}`가 compose 단계에서 먼저 막는다(1.1절). config-cli 서비스에도 같은 세 변수를 `${VAR:?}`로 준다. 그러면 R7의 시험(compose가 시작을 거절한다)이 config-cli 쪽까지 덮는다.
- **config-cli의 보호 역할:** 로그에 `Skipping update of client-level role 'manage-clients' for client 'realm-management' ... this role is protected`가 나온다(`import.protected-roles.client-roles`). 이 client의 역할 정의를 갱신하지 않을 뿐 우리 파일이 쓰는 매핑을 막는지는 확인하지 못했다(미검증).
- 환경 변수: `KEYCLOAK_URL`(내부 주소 `http://keycloak:8080`), `KEYCLOAK_USER`/`KEYCLOAK_PASSWORD`, `KEYCLOAK_AVAILABILITYCHECK_ENABLED=true`, `IMPORT_FILES_LOCATIONS=/config/*`(이미지 기본값은 `file:/config/*`), `IMPORT_VARSUBSTITUTION_*` [KCC README]. 이미지는 `/__cacert_entrypoint.sh`로 시작하고 `JAVA_OPTS`를 받는다 [실측: `docker image inspect`].
- 가용성 확인: 이미지가 `KEYCLOAK_AVAILABILITYCHECK_ENABLED`(기본 120초)를 갖고 있어 `depends_on: keycloak: service_healthy`와 함께 쓰면 이중이다. healthy 조건만 쓰고 이 옵션은 켜 두어도 해가 없다.
- **재적용이 지우는 것:** `import.managed.*`와 `remote-state`는 이 시험에서 건드리지 않았다. 기본 동작이 파일에 없는 것을 지우는지는 README의 `import.managed` 표를 읽어야 한다(미검증). 운영자가 관리 화면에서 만든 사용자 계정(환자, 관리자)은 파일의 `users`에 없으면 지워질 위험이 있는지 확인이 필요하다. 파일에는 `users` 키가 있다. 이 부분은 `import.managed.*` 기본값이 "no-delete"인지를 시험으로 확인해야 한다(미검증, 중요). 환자 계정과 API 키 client(`key-<uuid>`)를 재적용이 지우면 안 된다.

## 5. 개발 PC에서 24 GB GPU 없이 묶음 시험

- 표준 도구는 Compose 자체의 **여러 파일 합치기**다: `docker compose -f compose.yaml -f compose.fake-models.yaml up`. 덮어쓰기 파일은 서비스 일부를 바꾼다. Compose 2.24 이후의 `!override`(값 통째 교체)와 `!reset`(키 삭제) 태그를 쓴다 [C-spec "merge" 문서, https://docs.docker.com/reference/compose-file/merge/ 를 이 노트에서 읽지 않았다, 미검증]. **[실측]** Compose 2.40.3에서 `command: !override [...]`, `volumes: !override [...]`, `environment: !override {...}`, `deploy: !reset null`, `healthcheck: !override {...}`가 모두 의도대로 합쳐졌다(`docker compose config` 출력으로 확인).
- 이 방식으로 `vllm-a`, `vllm-b`를 가짜 OpenAI 서버로 바꾼다:
  - 이미지: 앱과 같은 `python:3.12.16-slim-trixie`(또는 앱 이미지 자체). 서버 코드는 시험용 디렉터리에 둔 Starlette + uvicorn 스크립트를 읽기 전용으로 마운트한다. `vllm-and-token-budgets.md` 9장의 권장(작은 Starlette 앱, 실제 소켓과 SSE)과 같다. `deploy`(GPU 예약), `HF_TOKEN`, 모델 볼륨은 지운다.
  - 가짜 서버가 `/health`, `/v1/models`, `/v1/chat/completions`(스트림과 `response_format`), `chat_template_kwargs` 확인, `--api-key` 확인을 지원한다.
  - 이름과 포트가 진짜와 같아야 앱 설정(`OPENIT_VLLM_A_URL` 등)과 `depends_on`이 그대로다.
  - 기본 파일에 `${HF_TOKEN:?}` 같은 필수 변수가 있으면 덮어써도 먼저 평가된다(1.1절). 시험에서는 더미 값을 준다. 또는 모델 서버 서비스를 `profiles: ["gpu"]`에 두고 시험에서는 가짜 서비스를 `profiles: ["fake"]`로 둔 파일을 쓰는 방법도 있다(앱의 `depends_on`이 서비스 이름을 고정하므로 프로파일 구성은 더 번거롭다, 판단).
- 시험 위치: 이 저장소의 pytest(`tests/deploy/`, 통합 시험 표시)가 `docker compose -f … -p <임시 프로젝트명> up -d --wait`를 부르고 `down -v`로 정리한다. 이 PC의 Docker Desktop에서 돈다. 표준 도구 후보:
  - `testcontainers`의 `DockerCompose`(이미 `keycloak-and-auth.md`가 testcontainers 4.15.0을 쓴다). compose 파일 경로와 `wait` 조건을 줄 수 있다. 이 노트에서 `DockerCompose` 모듈의 동작은 시험하지 않았다(미검증).
  - 그냥 `subprocess`로 `docker compose`를 부르는 방법(의존성 없음, 판단).
- 검사 항목(가짜 모델로도 가능한 것): `docker compose config`로 필수 변수 거절(R7), 서비스 순서와 일회성 서비스(`db-upgrade`, `keycloak-config`), 프록시의 4개 `DELETE` 경로 차단(R23), `/metrics`·`/readyz` 차단, Keycloak 공개·내부 두 주소, 주소별 제한 on/off(`limits-<값>.conf`), 로그 드라이버 옵션, `stop_grace_period`.
- 가짜로는 못 보는 것: 실제 모델의 GPU 메모리(`GPU KV cache size`), 두 서버 동시 기동, 20초 예산, WSL2 GPU 통과. 이것은 GPU 서버에서 한다(요구사항 §12).
- 이 PC에는 12 GB GPU가 있고 Docker Desktop의 GPU 예약이 동작한다(1.6절). vLLM 하나(가중치 5.9 GB)는 올릴 수 있다. 두 서버 동시 시험은 불가능하다.
- Docker Hub에 `vllm/vllm-openai-cpu` 저장소가 있다(레지스트리 조회). CPU로 Qwen3 W4A16 양자화 모델을 서빙할 수 있는지는 확인하지 못했다(미검증). 가짜 서버가 더 빠르고 단순하다.
- 이 PC의 Docker Desktop에서는 접속자 주소가 게이트웨이로 보여서 `OPENIT_ADDRESS_LIMITS=off`로 시험한다(`wsl2-docker-client-ip.md`).

## 6. 그 밖에 확인한 것

- PostgreSQL 공식 이미지는 `/docker-entrypoint-initdb.d/*.sql|*.sh`를 **데이터 디렉터리가 비어 있을 때만** 실행한다(공식 이미지 문서, 이 노트에서 읽지 않았다, 미검증). 문진 DB와 Keycloak DB를 각자의 계정으로 만드는 초기화 스크립트는 첫 기동 때만 돈다. 비밀번호를 바꾸는 절차는 별도(`ALTER ROLE`)로 문서화한다.
- Postgres의 헬스체크가 통과해도 초기화 스크립트 단계의 임시 서버일 수 있다는 점이 알려져 있다(공식 이미지가 초기화 중에는 TCP를 열지 않는 것으로 알고 있다, 기억, 미검증). `pg_isready -h 127.0.0.1`처럼 TCP로 확인하면 초기화 단계의 소켓 전용 서버를 피한다고 본다(판단, 미검증).
- 이 PC에서 시험에 쓴 임시 컨테이너(Keycloak, config-cli, nginx, busybox, postgres, python)와 `cmpnet` 등 망은 모두 지웠다. 이미지는 로컬 캐시에 남았다(`quay.io/keycloak/keycloak:26.8.2`, `python:3.12.16-slim-trixie`, `nginx:1.30.8-alpine-slim`, `adorsys/keycloak-config-cli:6.6.0-26.8.1` 등). 모두 게시 포트 없음.

## 7. 권장 서비스 목록

| 서비스 | 이미지(판 + digest 고정) | 비고 |
|---|---|---|
| `proxy` | `nginx:1.30.8-alpine-slim@sha256:e9eaa729…7ff0e` | 유일하게 호스트 포트(80, 443) 게시. 설정 템플릿 + `limits-on/off.conf`(1.1절) + 운영자의 인증서. `app`이 healthy가 된 뒤 시작. 이미지의 진입점 스크립트 `10-listen-on-ipv6-by-default.sh`는 기본 `conf.d/default.conf`에 `listen [::]:80`을 더하지만, 그 뒤의 `20-envsubst-on-templates.sh`가 우리 템플릿으로 같은 파일을 바꿔 쓰므로 `[::]` 리스너는 실행 설정에 남지 않는다(스크립트를 읽어 확인) |
| `app` | 자체 이미지, 기반 `python:3.12.16-slim-trixie@sha256:5b5fe805…15016`, 웹 빌드 단계 `node:24.22.3-trixie-slim@sha256:4d00acb4…9d4` | 프로세스 하나. `stop_grace_period: 90s`. `HTTP_PROXY` 없음. `OPENIT_FORWARDED_ALLOW_IPS`는 프록시 주소. 헬스체크는 `python3 -c urllib /healthz` |
| `db-upgrade` | 앱 이미지, `openit-admin db upgrade` | 일회성. `postgres` healthy 뒤. `app`이 `service_completed_successfully`로 기다림 |
| `keycloak` | `quay.io/keycloak/keycloak:26.8.2@sha256:7e66a96e…38b3` | `start`, `KC_HOSTNAME`, `KC_HTTP_ENABLED`, `KC_PROXY_HEADERS`, `KC_HEALTH_ENABLED`, `KC_DB=postgres`, 차단 목록 마운트. 헬스체크는 bash `/dev/tcp` 9000 |
| `keycloak-config` | `adorsys/keycloak-config-cli:6.6.0-26.8.1@sha256:1fafe082…92f2` | 일회성. 4.3절의 두 가지 파일 수정이 먼저 필요하다 |
| `postgres` | `postgres:18.7-trixie@sha256:64c8b0d3…9328` | DB 둘, 계정 둘(서비스별). `pg_isready` 헬스체크. 내부망만 |
| `vllm-a`, `vllm-b` | `vllm/vllm-openai:v0.34.0@sha256:20fdb089…1ce1` | 둘 다 `--gpu-memory-utilization 0.45`, `count: all`, B는 A가 답한 뒤(`deploy/vllm/wait_for.py`). 호스트 포트 없음. `--api-key` |
| `backup`(나중) | `postgres:18.7-trixie`(같은 이미지에 `pg_dump`) | 매일 `pg_dump`, 14일 보관. 18.7 이상(2.1절). 서비스 형태(cron 이미지, 호스트 cron, 앱 서비스 안의 스케줄러)는 미정 |

- 망: `edge`(proxy ↔ app, proxy ↔ keycloak)와 `internal`(`internal: true`: app, postgres, keycloak, vllm, config 서비스). 공통 `logging` 앵커. 모든 서비스에 `restart: unless-stopped`(일회성 제외), `init`/`read_only`/`cap_drop` 점검은 서비스별 시험이 필요하다(미검증).
- 호스트 포트는 `proxy`의 80, 443만이다(요구사항 §9). Keycloak 9000, vLLM 8000, postgres 5432는 게시하지 않는다.

## 8. 사용자에게 필요한 결정 (열린 질문)

1. **realm 파일 수정을 허락하는가.** config-cli로 적용하려면 `deploy/keycloak/openit-realm.json`의 인증기 설정 별칭 6개에서 `:`를 빼야 하고(4.3절), `realm-management` client를 파일에서 빼야 한다. 이미 이 파일을 따르는 시험(`tests/deploy/test_keycloak_realm.py`)과 7단계 1부 결정을 고치는 일이다. 허락하지 않으면 realm 갱신은 Keycloak 자체 `--import-realm`(첫 기동만)과 관리 화면 수작업이 되고, "config-cli로 다시 적용"(설계 §15.13)은 포기해야 한다.
2. **realm 적용을 config-cli 단독으로 할 것인가**(권장), 아니면 첫 설치는 `--import-realm`, 갱신은 config-cli로 할 것인가. 단독이면 설치 때 한 번 임시 관리자로 적용하고, 그 뒤 master의 임시 관리자를 지우는 절차(6.3.2)와 이후의 갱신 로그인(서비스 계정)을 정해야 한다.
3. **Keycloak 관리 화면(`/admin/`)과 master realm을 바깥에 열 것인가.** Keycloak 문서는 내부에서만 열라고 한다[KC-proxy]. 현재 설계는 운영자가 `auth.<도메인>`에서 관리 화면을 쓴다. 닫으면 SSH 터널이나 별도 내부 접속이 필요하다.
4. **로그 목적지(요구사항 §10 항목 13).** 기본 `local` 드라이버(회전)로 두고 운영자가 `x-logging` 앵커를 바꾸는 방식이면 충분한가, 아니면 설치 설정에 `OPENIT_LOG_DRIVER` 등을 넣을 것인가(1.7절).
5. **백업 서비스의 형태**(요구사항 §9): compose 서비스(스케줄러 포함 이미지), 호스트 cron, 또는 `pg_dump`를 부르는 일회성 서비스를 운영자 cron이 부르는 방식. 7단계 3부에서 정하기로 되어 있다.
6. **GPU 서버 접근.** 이 노트의 vLLM 두 서버 동시 기동 값(0.45, 순서, 채택 길이 5120/4096에서의 KV)은 24 GB에서 시험하지 못했다. 사용자가 서버를 열어 줄 때까지 값은 "첫 기동 점검 항목"이다(비용이 드는 결정, 요구사항 §12).
7. **Docker Compose 최소 판.** `!override`, `!reset`을 쓰려면 Compose 2.24 이상(미검증)을 설치 문서에 요구해야 한다. Docker Desktop과 일반 리눅스 모두에서 `docker compose version`을 검사하게 해도 되는가.

## 9. 확인하지 못한 것 (모음)

- 24 GB GPU에서 vLLM 두 서버 동시 기동, 채택 길이에서의 KV 크기, 순서의 필요성.
- 비공개 HF 저장소에서 `--revision <해시>` + 오프라인 재기동. vLLM 실행 이미지의 `curl` 유무, `--user 2000:0` 동작.
- PostgreSQL을 DB로 쓰는 Keycloak 운영 모드 첫 기동 시간과 `KC_DB*` 이름. Keycloak 26.8.2가 CVE-2026-18963 수정을 포함하는지. 경로 매처 권고(GHSA-2888-g6qc-w4mj)의 영향 판.
- config-cli: `import.managed.*` 기본 동작(파일에 없는 사용자·client·역할을 지우는지), `realm-management` client 403의 원인, 별칭 변경 뒤 옛 설정이 지워지는지, 서비스 계정으로 로그인, `6.6.0-26.8.1` 이미지와 26.8.2의 조합이 다른 파일 변경에서도 안전한지.
- 앱 ↔ Keycloak의 두 주소(공개와 내부)에서 발견 문서와 `hostname-backchannel-dynamic`의 영향.
- `service_healthy`가 healthcheck 없는 서비스에 거절되는 동작, `restart` 정책과 일회성 서비스의 상호작용, `!override`/`!reset`의 최소 Compose 판.
- 환경 변수로 넘긴 비밀이 `docker inspect`에 보이는 점, `file:` 비밀의 모드 무시를 이 PC에서 시험하지 않았다.
- Python 3.12, Node 24, NVIDIA Container Toolkit, Docker Engine의 보안 권고. 이미지의 새 `node:24.22.3` 안의 npm 판.
- 로그 드라이버가 `local`일 때 `docker logs` 동작, `daemon.json` 설정이 Docker Desktop에서 적용되는 방법.
- Trivy 0.76.2 이미지의 서명을 cosign으로 검증하지 않았다(Rekor 기록의 주체와 시각만 읽었다, 2.1절). vLLM 이미지 스캔의 수신량이 압축 크기의 두 배 가까운 까닭(2.2절).
