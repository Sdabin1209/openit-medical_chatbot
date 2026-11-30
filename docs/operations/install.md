# 설치

이 문서는 서버 한 대에 문진 서비스를 처음 세우는 순서다. 운영 중의 일(갱신, 백업과 복원, 사고 대응, 출시 점검)은 [운영 절차서](runbook.md)에 있다. 설치 묶음은 `compose.yaml` 하나와 `deploy/` 아래 파일이고, 표준 명령 `docker compose` 하나로 띄운다(ADR 0003, 요구사항 §9 Q59).

각 절에 무엇을 시험했고 무엇을 시험하지 않았는지 적는다. "시험하지 않음"이라고 적은 것은 문서와 동작 원리로 정한 권장이며, 확인된 것이 아니다.

## 1. 준비물

### 1.1 지원 구성(Q91)

둘 가운데 하나다.

- **GPU가 있는 일반 리눅스 서버의 Docker Engine.** Docker Engine 28 이상이어야 한다. 그 전 판에서는 같은 네트워크의 다른 기기가 127.0.0.1에 게시한 포트에 닿아, 서버 자신만 쓰는 8443(master 관리 화면, 6절)이 서버 밖에 열린다(ADR 0015).
- **Windows의 Docker Desktop이 WSL2에 Docker를 넘겨주는 구성(WSL 통합).** Docker Desktop이 127.0.0.1에 게시한 포트를 127.0.0.1에만 여는 것은 확인했다. WSL2 안에 Docker Engine을 따로 설치하는 구성은 대상이 아니다.

판을 확인한다.

```
docker version
docker compose version
```

Compose는 **2.40.3 이상**을 쓴다. 묶음을 돌려 본 판은 둘뿐이다.

| 구성 | Engine | Compose | 무엇을 돌렸나 |
|---|---|---|---|
| Docker Desktop 4.50.0, WSL2(개발 PC) | 28.5.1 | 2.40.3 | 묶음 시험 전체(가짜 모델) |
| 일반 리눅스 GPU 서버(Ubuntu 24.04.5, 2026-11-30) | 29.9.3 | v5.7.1 | 묶음과 실제 모델, 실제 문진 한 번(`docs/research/gpu-real-model-e2e.md`) |

이보다 낮은 판은 시험하지 않았다. 하한을 찾은 것이 아니라, 시험한 판 가운데 낮은 쪽을 요구한다.

실제 모델로 묶음 전체를 띄운 것은 일반 리눅스 GPU 서버뿐이다. Docker Desktop에서는 개발 PC의 12GB GPU가 모자라 실제 모델로 띄우지 못했다.

### 1.2 GPU

두 모델 서버(vLLM A, B)가 GPU 한 장을 메모리 비율로 나눠 쓴다. 기본은 서버마다 0.45(`OPENIT_VLLM_GPU_MEMORY_UTILIZATION`)이고, 24GB 이상의 카드를 전제로 한다. NVIDIA 드라이버와 NVIDIA Container Toolkit이 있어야 한다(GPU 서버 시험은 Toolkit 1.20.2).

24GB 카드에서는 시험하지 않았다. 48GB 카드(49,140 MiB)에서 비율 0.225로 같은 몫을 흉내 냈다. 그 결과로 추정하면, 카드가 보고하는 크기가 약 24,564 MiB일 때 0.45는 서버당 약 11,050 MiB이고 두 서버가 약 21GB를 쓰며 3GB 남짓이 남는다. 24GB로 팔려도 그보다 적게 보고하는 카드는 서버당 몫이 줄어, KV 캐시가 줄거나 서버가 뜨지 못할 수 있다. 다른 프로그램(데스크톱 화면 등)이 GPU 메모리를 쓰고 있어도 뜨지 못할 수 있다.

0.45를 믿기 전에 서버에서 카드가 보고하는 크기를 본다.

```
nvidia-smi --query-gpu=memory.total --format=csv
```

첫 기동 뒤에는 KV 캐시 크기를 로그에서 읽는다. GPU 서버 시험에서는 서버마다 20,992~25,600 토큰이었고, 같은 설정에서도 기동마다 달랐다.

```
docker compose logs vllm-a vllm-b | grep "GPU KV cache size"
```

GPU가 없는 서버에서 묶음이 어떻게 시작하는지는 시험하지 않았다.

### 1.3 디스크

GPU 서버 시험에서 잰 값이다. 고정 이미지 7개를 받는 데 약 9분이 걸렸고 대부분이 vLLM 이미지다. 가중치는 두 폴더가 각각 약 5.7GB다. 가중치의 새 판으로 바꿀 때는 받는 동안 옛 판과 새 판이 함께 있어야 한다(`deploy/openit.env.example`의 가중치 절). 백업 디렉터리(4.6절)도 같은 서버에 있다.

합계는 재지 않았다. 아는 값으로 어림하면 다음과 같다. 고정한 vLLM 이미지는 압축해 10.0GB이고, 이 PC의 다른 판 vLLM 이미지는 풀어서 약 35GB였다. 나머지 이미지는 합쳐 몇 GB다. 가중치는 한 판이 약 11.4GB, 판을 바꾸는 동안 약 23GB다. 이 서버에서 출시 점검을 돌리면 그 캐시가 약 3.3GB다. 그래서 백업을 빼고 약 60GB이고, 여기에 14일치 백업과 여유를 더한다. GPU 서버 시험은 251GB 디스크에서 모자람 없이 돌았다.

백업 디렉터리는 기본으로 PostgreSQL 볼륨(Docker의 데이터 디렉터리 아래)과 같은 파일 시스템에 있다. 디스크가 차면 백업과 함께 DB의 쓰기도 실패한다. 14일치는 대략 마지막 회차 크기의 14배다. 크기를 보는 명령과 찰 때 할 일은 운영 절차서 2.1절에 있다.

## 2. 이름과 인증서

### 2.1 두 이름

이름이 둘 있다.

- 서비스 이름 `OPENIT_DOMAIN`(예: `openit.example.org`): 환자 화면과 API.
- 로그인 서버 이름 `OPENIT_AUTH_DOMAIN`(예: `auth.openit.example.org`): Keycloak의 로그인과 계정 화면, openit 관리 화면.

두 이름 모두 서버의 IPv4 주소를 가리키게 한다. 프록시는 IPv4에만 포트를 게시한다(nginx의 제한이 IPv6 /64를 한 주소로 세지 못하기 때문이다). AAAA 기록을 두면 IPv6로 오는 접속이 닿지 않을 것이다(시험하지 않음).

서버 방화벽에서 80과 443을 연다(열 수 없으면 2.3절). 8443은 열지 않는다. 묶음이 127.0.0.1에만 게시한다.

**상위 도메인 주의(Q87 항목 1).** 로그인 서버 이름의 상위 도메인(위 예에서 `openit.example.org`, 그 위의 `example.org`)에는 믿지 못하는 서비스를 두지 않는다. Keycloak의 쿠키에는 `__Host-` 접두어가 없어서, 같은 상위 도메인의 다른 하위 도메인이 같은 이름의 쿠키를 심을 수 있다.

### 2.2 TLS 인증서(ASVS 12.2.2, ADR 0019)

- 공인 인증 기관이 낸 인증서를 쓴다. 묶음은 공인 인증서인지 확인하지 않는다.
- 인증서 하나에 두 이름이 모두 들어 있어야 한다. 프록시는 두 이름에 같은 파일을 쓴다.
- 프록시는 폴더 `OPENIT_TLS_DIR`을 읽기 전용으로 붙이고, 그 안의 `tls.crt`(중간 인증서까지 든 전체 체인, PEM)와 `tls.key`(PEM)를 쓴다. 두 파일은 링크가 아닌 보통 파일이다. 프록시에는 이 폴더만 보이므로 링크는 가리킬 곳이 없다. 키는 그 주인만 읽을 수 있어도 된다(nginx의 root 프로세스가 읽는다). 그 폴더에는 이 두 파일만 둔다.
- 포트 80은 두 이름에서 폴더 `OPENIT_ACME_WEBROOT`의 확인 파일(`/.well-known/acme-challenge/<이름>`)만 돌려준다(GET과 HEAD만). 나머지는 화면 주소를 https로 넘기거나 거절한다.

**Let's Encrypt로 받기: 세 단계.**

1. 서버에 certbot을 설치한다(배포판 꾸러미나 snap). certbot의 예약 갱신(systemd 타이머나 cron)도 함께 설치된다. 묶음은 certbot을 담지 않는다.
2. `deploy/new-env.sh prod …`로 `.env`를 만들고(4.1절), 5절의 명령으로 묶음을 띄운다. `--tls-dir`과 `--acme-webroot`를 주지 않으면 이 명령이 저장소 안의 `tls/`와 `tls-acme/`(git이 무시한다, 0755)를 만든다. `tls/`에 두 파일이 없으면 두 이름의 자체 서명 임시 인증서를 넣어, 진짜 인증서가 없어도 프록시가 뜨고 80번에서 certbot의 확인에 답하게 한다. 있는 두 파일은 덮어쓰지 않는다.
3. `new-env.sh`가 끝에 보여 주는 certbot 줄을 저장소 루트에서 실행한다. 폴더, 이름, 경로가 채워져 있다. 예(저장소가 `/srv/openit`일 때):

   ```
   sudo certbot certonly --webroot -w /srv/openit/tls-acme -d openit.example.org -d auth.openit.example.org --deploy-hook /srv/openit/deploy/tls-renewed.sh
   ```

certbot은 확인 파일을 웹루트에 쓰고, Let's Encrypt는 두 이름의 80번으로 그 파일을 읽는다. 발급되면 deploy hook `deploy/tls-renewed.sh`가 인증서를 `tls.crt`와 `tls.key`로 바꿔 넣고 프록시에 다시 읽게 한다. 그 전 몇 분 동안은 브라우저가 임시 인증서에 경고한다. 자체 서명 인증서로 온 HSTS 헤더는 브라우저가 기록하지 않는다. 시험 모드(4.1절)는 자체 서명 인증서를 쓰고 certbot을 쓰지 않는다.

**갱신.** certbot은 웹루트와 deploy hook을 그 인증서의 갱신 설정(`/etc/letsencrypt/renewal/`)에 적어 두고, 예약 실행(`certbot renew`)이 만료가 가까워진 인증서를 같은 방식으로 갱신한다. 언제가 가까운지는 certbot이 정한다. 갱신마다 hook이 하는 일은 다음과 같다.

- certbot이 넘겨주는 폴더(`RENEWED_LINEAGE`)의 `fullchain.pem`과 `privkey.pem`을 `OPENIT_TLS_DIR`의 `tls.crt`(0644)와 `tls.key`(0600)로 바꿔 넣는다. 같은 폴더에 다른 이름으로 다 쓴 뒤 이름을 바꾸므로, nginx가 반쯤 쓰인 파일을 읽는 일이 없다. `OPENIT_TLS_DIR`은 저장소의 `.env`에서 그 한 줄만 읽는다.
- 저장소 루트로 가서 `docker compose exec -T proxy nginx -s reload`로 프록시에 다시 읽게 한다. 프록시를 멈추거나 다시 만들지 않으므로 접속이 끊기지 않는다.
- 프록시가 떠 있지 않으면 파일만 바꾸고 0으로 끝난다. 프록시는 뜰 때 새 파일을 읽는다.
- 실패하면 0이 아닌 값으로 끝나고, 무엇이 틀렸는지와 hook을 손으로 다시 돌리는 줄(`then run: sudo RENEWED_LINEAGE=… …/deploy/tls-renewed.sh`)을 보여 준다. certbot은 실패한 hook을 다시 돌리지 않으므로, 그 줄을 실행할 때까지 프록시는 옛 인증서를 쓴다. 종료 코드: 2 설정이나 폴더가 틀렸다(아무것도 바꾸지 않았다), 3 파일을 바꾸지 못했다(옛 두 파일이 남는다. 다만 메시지가 `tls.crt is new, tls.key is old`이면 새 인증서와 옛 키가 짝이 맞지 않으니, 프록시가 다시 시작하거나 다시 읽기 전에 그 줄을 실행한다), 4 파일은 바꿨지만 nginx가 다시 읽지 않았거나 프록시가 도는지 알 수 없다. 확인하는 법은 운영 절차서 1.1절에 있다.

**두 파일을 제자리에서 바꾼다. 폴더를 바꿔치지 않는다.** 프록시는 폴더를 붙이므로, 폴더를 다른 폴더로 바꾸면(이름 바꾸기나 링크) 컨테이너는 다시 만들어질 때까지 옛 폴더를 본다. certbot의 `/etc/letsencrypt/live/` 링크를 `OPENIT_TLS_DIR`로 쓰지 않는 것도 같은 까닭이다. 그 폴더를 통째로 붙이면 ACME 계정 키까지 프록시에 보인다.

**다른 곳의 인증서.** 기관이 주는 인증서처럼 Let's Encrypt가 아닌 인증서는, 같은 폴더에 두 파일을 같은 이름의 보통 파일로 넣고 저장소 루트에서 `docker compose exec -T proxy nginx -s reload`를 실행한다(운영 절차서 1.1절). certbot 줄은 실행하지 않는다. DNS-01 확인을 쓰려면 certbot의 DNS 플러그인에 같은 `--deploy-hook`을 단다(시험하지 않음).

**certbot이 403을 보고할 때 먼저 볼 것.** 웹루트와 그 아래 `.well-known/acme-challenge/`를 다른 사용자가 읽고 들어갈 수 있는지(폴더 `o+rx`, 파일 `o+r`) 본다. 파일을 읽는 nginx 작업 프로세스는 root가 아니다. 거절한 요청과 읽지 못한 파일은 로그에 아무것도 남기지 않는다(요구사항 §9: 접속 주소를 남기지 않는다).

```
namei -l /srv/openit/tls-acme/.well-known/acme-challenge
sudo chmod a+rx /srv/openit/tls-acme
```

404면 `-w`가 `OPENIT_ACME_WEBROOT`와 다른 폴더다. 연결 오류나 시간 초과면 이름의 A 기록이나 서버 방화벽의 80을 본다(2.1절).

**Docker Desktop의 한계.** 자동 갱신은 systemd나 cron이 늘 도는 일반 리눅스 서버에서만 약속한다. Docker Desktop(WSL2)에서는 그 배포판이 늘 떠 있지 않거나 systemd가 없을 수 있어, 예약 실행이 돈다고 장담할 수 없다. 그 구성에서는 매주 한 번 WSL2의 배포판에서 손으로 갱신하고(때가 안 된 인증서는 건드리지 않는다) 만료일을 본다(운영 절차서 1.1절).

```
sudo certbot renew
```

**시험한 것.** Let's Encrypt의 시험 서버(Pebble)와 certbot 컨테이너로 처음부터 끝까지 돌렸다(`tests/deploy/test_tls_issuance.py`). 임시 인증서로 뜬 프록시의 80번을 지나 두 이름의 인증서가 발급되고, hook이 두 파일을 바꿔 넣고 프록시를 다시 읽게 하면 443과 8443이 새 인증서를 내주며, 강제 갱신이 인증서를 다시 바꾸는 동안 프록시 컨테이너는 그대로다. 그 시험에서 certbot은 이 서버의 root가 아니라 컨테이너에서 시험 사용자로 돌았고, hook은 certbot이 넘겨준 값으로 시험이 불렀다(certbot 이미지에 bash와 docker가 없다). 운영 모드 시험(2026-12-01)에서는 실제 도메인 두 개로 이 절의 세 단계를 그대로 했다. 실제 Let's Encrypt 발급, `certbot renew --dry-run`, root로 도는 certbot이 강제 갱신에서 hook을 스스로 불러 프록시를 다시 만들지 않고 새 인증서로 바꾸는 것까지 확인했다(ADR 0019). systemd 타이머가 스스로 돈 갱신, Docker Desktop에서 손으로 하는 갱신, DNS-01은 시험하지 않았다.

`docker compose` 명령은 모두 저장소 루트(`compose.yaml`과 `.env`가 있는 곳)에서 실행한다. 다른 곳에서 실행하면 compose가 다른 프로젝트로 보거나 설정을 찾지 못한다.

### 2.3 방화벽을 열 수 없을 때: 중계 서버

서버의 방화벽에서 80과 443을 열 수 없으면, 공인 IP가 있는 작은 서버(VPS) 하나를 중계 서버로 둔다. 묶음의 설정과 파일은 바꾸지 않는다. 이 절은 운영자가 서버 밖에 꾸리는 구성이고, 시험하지 않았다.

```
환자 브라우저 ──TLS──▶ 중계 서버(공인 IP) ──WireGuard──▶ 이 서버의 프록시(nginx)
                       암호를 풀지 않음                    인증서와 키, 암호를 푸는 곳
```

1. **연결은 서버가 건다.** 서버가 중계 서버로 WireGuard 연결을 건다. 나가는 연결이라 서버 방화벽에 들어오는 포트가 필요 없다. 연결이 끊기지 않게 서버 쪽 설정에 `PersistentKeepalive`(예: 25초)를 둔다.
2. **중계 서버는 포트만 넘긴다.** 공인 IP로 들어온 TCP 80과 443을 WireGuard 안의 서버 주소로 넘긴다(iptables나 nftables의 DNAT와 MASQUERADE). 중계 서버에는 nginx도 인증서도 두지 않는다. 웹 프록시를 두고 거기서 암호를 풀면, 환자의 대화가 중계 서버에서 평문이 된다. 중계 서버가 보는 것은 접속 주소, 시각, 양, 그리고 브라우저가 평문으로 보내는 이름(SNI)뿐이다.
3. **이름은 중계 서버를 가리킨다.** 2.1절의 두 이름의 A 기록을 중계 서버의 공인 IPv4로 둔다.
4. **인증서는 이 서버에 둔다(2.2절 그대로).** 인증서는 IP가 아니라 이름에 붙는다. 브라우저와 이 서버의 프록시가 직접 TLS를 맺고, 중계 서버는 그 바이트를 옮기기만 한다. Let's Encrypt의 HTTP-01 확인도 중계 서버의 80을 지나 이 서버의 프록시로 오므로, 2.2절의 세 단계가 그대로다. 중계 서버의 IP가 바뀌면 A 기록만 고친다.
5. **주소별 제한은 끈다(`OPENIT_ADDRESS_LIMITS=off`, 4.5절).** 모든 접속이 중계 서버의 주소 하나로 보이기 때문이다. `on`으로 두면 한 사람이 모두의 로그인을 막을 수 있다. `off`일 때 열려 있는 것과 ASVS 예외는 4.5절에 있다. 모든 접속이 중계 서버의 주소로 보이는 것은 2번의 MASQUERADE(SNAT)가 보낸 주소를 중계 서버의 것으로 바꾸기 때문이다. MASQUERADE 없이 이 서버에서 정책 라우팅(들어온 접속을 connmark로 표시하고, 그 응답을 WireGuard로 돌려보내는 라우팅 테이블)을 두면 코드를 바꾸지 않고 환자의 실제 주소를 받아 `on`을 쓸 수 있다. 다만 Docker가 거는 규칙 곁에 두기가 더 어렵고, 시험하지 않았다.

Cloudflare Tunnel처럼 남의 서버에서 TLS를 푸는 방식도 같은 설정으로 돌아간다. 다만 환자의 건강 정보가 그 업체에서 평문이 되므로, 이 안내는 권하지 않는다. 쓰려면 운영 기관이 그 처리를 받아들일지 먼저 정해야 한다.

## 3. 저장소 받기와 파일 권한

`deploy/`에서 마운트하는 파일은 모든 사용자가 읽을 수 있어야 한다. 컨테이너가 각자 다른 사용자로 돌기 때문이다. umask가 027이나 077인 셸에서 받으면 Keycloak(비밀번호 목록), keycloak-config(realm 파일), PostgreSQL 초기화 스크립트가 파일을 읽지 못해 설치가 멈춘다. 로그인 화면 테마(`deploy/keycloak/themes/openit/`)를 읽지 못하면 Keycloak은 멈추지 않고 기본 모양의 로그인 화면을 보인다.

```
umask 022
git clone <저장소 주소> openit
cd openit
ls -l deploy/keycloak/openit-realm.json   # -rw-r--r-- 이어야 한다
```

이미 받은 저장소라면 `chmod -R a+rX deploy`로 고친다.

Docker를 쓸 수 있는 사람(root, `docker` 그룹)은 서버의 root와 같다. 모든 컨테이너 로그와 비밀값을 읽을 수 있다. `docker` 그룹에는 운영자만 넣는다(ASVS 16.4.2).

## 4. 설정 파일

### 4.1 파일 만들기

설정은 `.env` 하나다. 견본 `deploy/openit.env.example`에 모든 설정과 그 뜻이 있다.

**명령으로 만들기.** `deploy/new-env.sh`가 견본으로 `.env`(0600)를 쓴다. 비밀값 여덟 개는 새 난수(영문자와 숫자)로 채우고 보여 주지 않는다. 사람이 정할 값은 옵션으로 주고, 빠진 것은 터미널에서 묻는다(터미널이 없으면 거절한다). 값은 쓰기 전에 확인하고, 틀리면 그 설정 이름을 말하며 아무것도 쓰지 않는다. 이미 `.env`가 있으면 거절한다. 다 쓰고 나면 다음에 할 일(5, 6절)을 보여 준다. 옵션 전체는 `deploy/new-env.sh --help`에 있다.

```
# 운영: 두 이름, 운영 차단 목록(9절). 인증서 폴더는 저장소의 tls/와 tls-acme/(2.2절)
deploy/new-env.sh prod --domain openit.example.org --auth-domain auth.openit.example.org \
  --password-list /etc/openit/passwords.txt \
  --address-limits on --backup-dir /srv/openit-backups --models-dir /srv/openit-models

# 시험: 비공개 Hugging Face 저장소에서 가중치를 받고, 선택 설정 하나를 바꾼다
deploy/new-env.sh test --address-limits on --backup-dir /srv/openit-backups \
  --hf-repo Sdabin1209/OpenitModel --hf-revision <전체 커밋 해시 40자> \
  --hf-token-file <토큰 한 줄만 든 파일> \
  --set OPENIT_VLLM_GPU_MEMORY_UTILIZATION=0.225
```

- 주소별 제한 `--address-limits`는 기본값이 없다(4.5절). 빠지면 설명을 보이고 묻는다.
- **운영(`prod`)** 의 인증서 폴더 `OPENIT_TLS_DIR`과 확인 파일 폴더 `OPENIT_ACME_WEBROOT`는 기본으로 저장소 안의 `tls/`와 `tls-acme/`다. 명령이 0755로 만들고, `tls/`에 두 파일이 없으면 자체 서명 임시 인증서를 넣는다(2.2절). 다른 곳을 쓰려면 `--tls-dir`, `--acme-webroot`로 절대 경로를 준다. 그 폴더는 이미 있고 이 사용자가 쓸 수 있어야 하며, 아니면 설정 이름을 말하며 거절하고 만드는 `sudo install -d` 줄을 보여 준다. 다음에 할 일에는 첫 인증서를 받는 certbot 줄(2.2절의 셋째 단계)이 들어 있다. 웹루트는 다른 사용자가 읽고 들어갈 수 있어야 한다(2.2절의 403). 이미 있는 웹루트(준 것이나 저장소의 `tls-acme/`)가 그렇지 않으면 설정 이름을 말하며 거절하고 여는 `chmod a+rx` 줄을 보여 준다.
- 백업 디렉터리 `--backup-dir`는 저장소 밖의 절대 경로다. 명령은 그 안에 쓰지 않는다. 없으면 만드는 명령(4.6절)을 다음 할 일에 보여 준다.
- 가중치(4.7절)는 `--hf-repo`, `--hf-revision`과 토큰, 또는 `--models-dir` 가운데 하나다. 토큰은 명령줄에 두지 않는다. `--hf-token-file`의 첫 줄에서 읽거나, 화면에 보이지 않게 묻는다.
- `--set NAME=VALUE`는 견본에서 `# OPENIT_`로 시작하는 선택 설정만 받는다. 값은 영문자, 숫자, `.`, `_`, `:`, `-`만 된다. 범위(4.8절)는 앱과 compose가 확인한다.
- **시험(`test`)** 은 이름을 `openit.localhost`와 `auth.openit.localhost`로 하고, 두 이름의 자체 서명 인증서를 저장소의 `test-tls/`(git이 무시한다)에 만들고, 차단 목록은 저장소의 시험 목록(4.4절)을 쓴다. `.env`에 `COMPOSE_FILE` 줄을 넣어, 저장소 루트의 모든 `docker compose` 명령(5절의 설치, 갱신, 복원 명령 `deploy/restore.sh`, 백업과 첫 관리자 명령)이 `deploy/compose.loopback.yaml`을 함께 읽게 한다. 그 파일은 프록시를 서버의 127.0.0.1에만 게시한다. `.localhost`로 끝나는 이름은 브라우저가 hosts 파일 없이 127.0.0.1로 보내므로(RFC 6761), 서버의 브라우저에서 바로 열린다(아래 "시험 설치 열기"). 설치 명령에 `-f`로 주지 않는 까닭은, 그러면 복원 명령이 다시 띄울 때(`docker compose up -d --build --force-recreate`) 덮어쓰기가 빠져 80과 443이 모든 주소에 게시되기 때문이다.
- 시험 모드는 Docker Compose 2.24.4 이상이어야 한다(덮어쓰기의 `ports: !override`). 더 낮은 판이면 찾은 판을 말하며 거절한다. 셸에 `COMPOSE_FILE`이나 `COMPOSE_ENV_FILES`가 있어도 거절한다(`.env`의 줄을 대신하게 된다). 파일을 제자리에 두기 전에 `docker compose config`로 펼쳐 보고, 게시하는 포트가 하나라도 127.0.0.1 밖이면 거절한다. 운영 모드는 docker를 쓰지 않는다.
- `--hf-token-file`을 그룹이나 다른 사용자가 읽을 수 있으면 경고만 한다(`chmod 600`).
- 종료 코드: 0 썼다, 2 인자나 값이 틀렸거나 빠졌다, 3 `.env`가 이미 있다, 4 도구가 없거나 낮은 판이거나 실패했다(시험 모드에서 127.0.0.1 밖에 게시하게 되는 경우 포함), 또는 견본에 이 명령이 채우지 않는 필수 설정이 있다. 0이 아니면 `.env`는 없다. 도중에 끊겨도 `.env`는 다 쓴 뒤에야 생긴다.
- `sudo`로 실행하면 `.env`가 root의 것이 되어, `docker compose`도 `sudo`로 실행해야 한다.

**시험 설치 열기.** 시험 설치는 서버 자신에서 연다.

1. `deploy/new-env.sh test …`, 5절의 `docker compose up -d --build --force-recreate`, 6절의 첫 관리자 명령을 차례로 실행한다(`new-env.sh`가 끝에 이 순서를 보여 준다).
2. 서버의 브라우저에서 관리자용 사생활 보호 창으로 `https://auth.openit.localhost/admin/openit/console/`을 열고, 첫 관리자의 아이디와 임시 비밀번호로 로그인한다(6절의 첫 로그인).
3. 환자 화면 `https://openit.localhost/`은 보통 창이나 다른 브라우저에서 연다. 한 브라우저의 사생활 보호 창들은 로그인을 함께 쓰므로, 관리자와 환자를 같은 쪽에서 쓰면 관리 화면이 로그인을 거절한다(6절).
4. 인증서는 자체 서명이라 브라우저가 이름마다 경고한다. 받아들이고 넘어간다. master 관리 화면은 `https://auth.openit.localhost:8443/admin/master/console/`이다(7절).

프록시는 서버의 `127.0.0.1:443`과 `127.0.0.1:8443`에서만 듣는다. 다른 컴퓨터에서 이 두 포트에 닿는 방법은 운영자가 정한다.

시험(`tests/deploy/test_new_env.py`)이 이 명령이 견본의 모든 필수 설정을 채우는지, 시험 설치가 127.0.0.1에만 게시하는지(`docker compose config`), 시험 설치의 `.env`로 묶음이 뜨는지(가짜 모델), 그 묶음의 프록시에 두 `.localhost` 이름으로 보낸 요청(TLS와 `Host`에 이름을 싣고 loopback 포트로)이 인증서 확인을 지나고 로그인 이동과 두 realm의 issuer에 그 이름이 실리는지 본다. 견본에 필수 설정이 새로 생기면 명령이 그 이름을 말하며 거절하므로, 명령을 고치기 전에는 시험이 실패한다. 실제 GPU 서버에서는 아직 이 명령으로 설치해 보지 않았다.

**손으로 만들기.** 처음부터 주인만 읽게 만든다.

```
install -m 600 deploy/openit.env.example .env
```

이 명령은 처음 설치할 때만 쓴다. 이미 있는 `.env`를 견본으로 덮어써, 모든 비밀값을 잃는다. 갱신 뒤에 견본에 새 설정이 생겼으면 `git diff`로 견본의 바뀐 줄을 보고 `.env`에 손으로 더한다.

`.env`는 커밋하지 않는다(`.gitignore`에 있다). 모든 비밀값이 들어 있다.

`#` 없는 줄은 모두 채운다. 하나라도 비어 있으면 compose가 아무것도 만들지 않고 멈추며, 빠진 이름을 말한다. `# OPENIT_`로 시작하는 줄은 선택이고, 주석인 동안 보이는 값이 쓰인다. 주석을 풀고 비워 두지 않는다.

### 4.2 이름

`OPENIT_DOMAIN`과 `OPENIT_AUTH_DOMAIN`에 2.1절의 두 이름을 `https://` 없이 적는다.

### 4.3 비밀값

`OPENIT_POSTGRES_PASSWORD`, `OPENIT_APP_DB_PASSWORD`, `OPENIT_KEYCLOAK_DB_PASSWORD`, `OPENIT_WEB_CLIENT_SECRET`, `OPENIT_BACKEND_CLIENT_SECRET`, `OPENIT_SESSION_SECRET`, `OPENIT_KEYCLOAK_CONFIG_SECRET`, `OPENIT_VLLM_API_KEY`는 각각 새 무작위 값이다. 영문자와 숫자만 쓴다(`$`, 공백, 따옴표는 안 된다). 설정은 빈 값이 아닌 아무 문자열이나 받으므로, 무작위로 만드는 것은 운영자의 일이다.

```
openssl rand -hex 32    # 값 하나. 여덟 번 실행해 하나씩 넣는다
```

DB 비밀번호 셋과 `OPENIT_KEYCLOAK_CONFIG_SECRET`은 첫 시작 때 데이터베이스와 Keycloak에 들어간다. 나중에 `.env`에서만 바꾸면 다음 갱신이 실패한다. 바꾸는 순서는 운영 절차서 4절에 있다.

### 4.4 비밀번호 차단 목록

`OPENIT_PASSWORD_LIST`는 Keycloak이 거절할 비밀번호 목록 파일의 경로다. 파일이 없거나 읽을 수 없거나 비어 있으면 Keycloak이 시작하지 않는다. 모든 사용자가 읽을 수 있어야 한다(`chmod 644`).

저장소의 `deploy/keycloak/openit-common-passwords.txt`는 시험용 다섯 줄이다. 그것으로도 묶음은 시작하지만 운영에 쓰는 목록이 아니다. 운영 목록은 9절의 방법대로 만든다.

### 4.5 주소별 제한(Q92, ADR 0014)

`OPENIT_ADDRESS_LIMITS`는 `on` 또는 `off`이고 기본값이 없다. 프록시의 로그인·가입·토큰 제한과 앱의 주소별 제한(로그인, API 토큰)에 함께 적용된다.

- 일반 리눅스: `on`. 프록시가 접속자마다 제 주소를 본다. GPU 서버 시험에서 `on`의 거절(429)을 확인했다. 다만 바깥의 여러 기기에서 오는 실제 접속으로는 시험하지 않았다.
- Docker Desktop: `off`. 모든 접속이 같은 주소로 보이므로(`docs/research/wsl2-docker-client-ip.md`), `on`으로 두면 공격자 한 사람이 모두의 로그인을 막을 수 있다.

`off`로 두면 다음이 열려 있다.

- 여러 계정에 한 번씩 비밀번호를 넣어 보는 공격과 자동 가입을 늦추는 장치가 없다. ASVS 2.4.1, 6.1.1, 6.3.1은 이 설치에서 예외다.
- 인증되지 않은 Bearer 시도가 주소별로 막히지 않아, 틀린 토큰을 보내는 만큼 Keycloak 확인 요청이 생긴다.
- 인증 없는 로그인 시작 요청이 주소별로 막히지 않아, 로그인 캐시(10,000건)를 채워 진행 중인 로그인을 밀어낼 수 있다.

계정별 잠금, 환자별 제한, 비밀번호 규칙은 `off`에서도 그대로다.

`on`의 한도는 `OPENIT_PROXY_LIMIT_PER_MINUTE`(기본 30)와 `OPENIT_PROXY_LIMIT_BURST`(기본 10)로 바꾼다.

### 4.6 백업 디렉터리

`OPENIT_BACKUP_DIR`는 매일 백업이 쌓일 서버의 절대 경로다. 저장소 밖에 둔다. compose보다 먼저, root만 읽는 디렉터리로 만든다. 없는 경로를 적으면 Docker가 누구나 읽는 디렉터리로 만든다.

```
sudo install -d -m 700 /srv/openit-backups
```

Docker Desktop에서는 이 디렉터리를 WSL 배포판 자신의 파일 시스템(위의 예처럼 `/srv` 아래)에 둔다. `/mnt/c` 같은 Windows 드라이브는 리눅스 파일 권한을 지키지 않아, 회차의 0700과 0600이 남지 않는다(시험하지 않음). 권한 시험은 WSL 배포판의 ext4에서 했다.

백업에는 모든 환자의 답과 모든 계정, 세션 토큰이 평문으로 들어 있다. 백업 시각은 `OPENIT_BACKUP_TIME`(기본 03:00, 한국 시간)이다. Docker Desktop에서는 PC가 대개 켜져 있는 시각으로 둔다. 백업과 복원은 운영 절차서 2절에 있다.

### 4.7 모델 가중치

둘 가운데 정확히 하나를 채운다. 둘 다 비었거나 둘 다 채우면 `models-fetch`가 멈추고 그 이유를 로그에 남긴다. 그래도 나머지는 먼저 떠서 돌고, 문진 턴만 실패한다.

1. **비공개 Hugging Face 저장소에서 받기:** `OPENIT_HF_REPO`(owner/name), `OPENIT_HF_REVISION`(전체 커밋 해시 40자, 브랜치나 태그가 아님), `OPENIT_HF_TOKEN`(그 저장소를 읽을 수 있는 토큰). 처음 한 번 볼륨 `openit-intake_models`에 받는다. 토큰은 `models-fetch`만 받고, 바깥으로 나가는 것도 그 서비스뿐이다. GPU 서버 시험에서 두 폴더를 받는 데 210초가 걸렸고, 그 뒤 모델 서버는 바깥 연결 없이 떴다.
2. **이 서버에 이미 있는 폴더:** `OPENIT_MODELS_DIR`에 두 폴더를 담은 디렉터리의 절대 경로를 적는다. 아무것도 받지 않는다.

폴더 이름은 `OPENIT_A_MODEL_FOLDER`, `OPENIT_B_MODEL_FOLDER`이고, 새 모델 한 쌍이 아니면 바꾸지 않는다.

### 4.8 선택 설정과 한도

선택 설정의 뜻과 기본값은 견본에 있다. 바꿀 때 지킬 한도는 다음이다. 앱은 한도를 벗어난 값으로 시작하지 않는다.

- `OPENIT_SESSION_IDLE_MINUTES`는 6 이상이다. 화면이 끝나기 5분 전에 알리므로, 5 이하이면 알림이 계속 떠 있다. `OPENIT_SESSION_MAX_HOURS`는 1 이상이다.
- `OPENIT_STALE_LOCK_SECONDS`는 `OPENIT_FIRST_TOKEN_BUDGET_SECONDS`와 `OPENIT_AFTER_FIRST_TOKEN_SECONDS`를 더한 것보다 커야 한다.
- `OPENIT_API_KEY_ISSUE_MAX_SESSION_MINUTES`(기본 10)는 API 키를 발급하려면 웹 로그인이 얼마나 최근이어야 하는지다. 1 이상이다.
- `OPENIT_SHUTDOWN_GRACE_SECONDS`(기본 70)는 두 턴 예산의 합보다 크게, `OPENIT_STOP_GRACE_PERIOD`(기본 90s)는 그보다 크게 둔다. compose가 둘을 맞춰 주지 않는다.
- `OPENIT_TURN_CONCURRENCY`, `OPENIT_MODEL_ERROR_RETENTION_DAYS`는 1 이상이다.
- `OPENIT_EDGE_SUBNET_PREFIX`(기본 `10.213.94`)는 compose가 주소 대역이 겹친다고 하면 바꾼다.

## 5. 처음 띄우기

```
docker compose up -d --build --force-recreate
```

갱신할 때도 같은 명령이다(운영 절차서 1절). 순서는 다음과 같다. postgres가 데이터베이스와 계정 둘을 만들고, `db-upgrade`가 앱의 표를 만들고, Keycloak이 뜬다. 그다음 `keycloak-config`가 openit realm을, `keycloak-master`가 master realm의 값을 적용하고, 앱과 프록시가 뜬다. 마지막으로 `models-fetch`가 가중치를 준비하고, 모델 서버 A가 뜬 뒤 B가 뜬다. 앱은 모델 서버를 기다리지 않는다. GPU 서버 시험에서 이 명령은 142초 만에 끝났고, 앱과 프록시가 모델보다 먼저 healthy가 되었다. 모델 서버 A는 그 뒤 약 2분 20초에 준비되었다.

상태를 본다.

```
docker compose ps --all
```

정상이면 이렇게 보인다.

- `postgres`, `backup`, `keycloak`, `app`, `proxy`: STATUS가 `Up … (healthy)`.
- `vllm-a`, `vllm-b`: 가중치를 올리는 동안 `Up … (health: starting)`, 그다음 `(healthy)`. 첫 기동은 컴파일 때문에 더 걸린다.
- 일회성 서비스 `db-upgrade`, `keycloak-config`, `keycloak-master`, `models-fetch`: `Exited (0)`.

`Exited (0)`이 아닌 일회성 서비스가 있으면 `docker compose logs <서비스>`로 이유를 본다. 하나가 실패하면 그 뒤를 기다리는 서비스는 `Created`에 머문다. 앱이 뜨지 못하면 프록시도 기다리므로 8443도 닫힌다. 그때 쓰는 명령은 운영 절차서 7절에 있다.

**첫 백업을 확인한다.** 백업 서비스는 첫 시작에 아직 거의 빈 DB의 회차 하나를 스스로 만든다. 띄운 뒤 한 번 직접 회차를 만들어, 백업이 되는지 본다.

```
docker compose exec backup /opt/openit/backup.sh now; echo "exit $?"
sudo ls -l /srv/openit-backups
docker compose ps backup
```

`exit 0`과 회차 이름(`YYYYMMDD-HHMMSS`)이 나오고, 그 이름의 폴더가 `drwx------ … root root`로 있고, `backup`이 `(healthy)`여야 한다. `another round is running`(`exit 75`)이면 첫 시작의 회차가 도는 중이다. 잠시 뒤 다시 실행한다. 그 밖의 실패는 `docker compose logs backup`으로 이유를 본다(운영 절차서 2.1절).

**첫 시작에서 postgres가 계속 unhealthy일 때.** 첫 시작이 도중에 실패하면 데이터 디렉터리가 반쯤 만들어진 채 남고, 다시 시작해도 다시 만들어지지 않는다. 데이터가 아직 없을 때만, 볼륨을 지우고 다시 시작한다. 데이터베이스 전체가 지워진다.

```
docker compose down && docker volume rm openit-intake_postgres-data
```

볼륨 이름에는 프로젝트 이름 `openit-intake`가 붙는다(`openit-intake_postgres-data`, `openit-intake_models`, `openit-intake_vllm-cache`).

## 6. 첫 관리자(Q59, Q83, Q87 항목 16)

첫 `up -d`가 끝나고 Keycloak이 떠 있을 때 한 번 실행한다.

```
docker compose run --rm --no-deps keycloak-master /opt/openit/first-admin.sh <username>
```

- `--no-deps`를 빼지 않는다. 빼면 compose가 먼저 `keycloak-config`를 다시 돌려 realm 파일을 다시 적용하고, 그동안 관리자가 손으로 바꾼 것을 되돌린다.
- `<username>`은 3~64자의 `a-z`, `0-9`, `.`, `_`, `-`이고 영문 소문자나 숫자로 시작한다. 대문자는 바꾸지 않고 거절한다.
- openit realm에 새 계정을 만들어 `openit-admins` 그룹에 넣고, 임시 비밀번호(영문자와 숫자 24자)와 필수 동작 "비밀번호 변경", "OTP 설정"을 건다. 계정, 그룹, 비밀번호, 필수 동작은 요청 하나로 함께 만들어지거나 하나도 만들어지지 않는다.
- 성공하면 표준 출력에 한 번만 이렇게 나온다. 비밀번호는 명령줄, 컨테이너 환경, 셸 기록에 없다. 기본 로그 드라이버(`local`)에서는 `run --rm`이 끝나면 컨테이너와 그 로그가 함께 지워진다. `keycloak-master`의 로그 드라이버를 journald나 syslog로 바꾸면 이 출력이 그쪽에 남거나 서버 밖으로 나간다. 그래서 바꾸지 않는다(11절). 터미널 화면에는 남으므로, 받아 적은 뒤 화면 기록을 지운다.

  ```
  username: <username>
  temporary password: <24자>
  Log in at https://<OPENIT_AUTH_DOMAIN>/admin/openit/console/ to set a new password and OTP.
  ```

종료 코드:

| 코드 | 뜻 |
|---|---|
| 0 | 만들었다. 아이디와 임시 비밀번호가 표준 출력에 있다 |
| 1 | 실패했다. Keycloak이 답하지 않았거나 거절했다(메시지는 표준 오류) |
| 2 | 사용법: 아이디가 없거나, 둘 이상이거나, 규칙에 맞지 않는다 |
| 3 | 거절: `openit-admins`에 이미 구성원(꺼진 계정 포함)이나 하위 그룹이 있다 |
| 4 | 거절: openit realm에 같은 아이디가 있다 |

`service-account-`로 시작하는 아이디처럼 Keycloak의 서비스 계정과 겹치는 이름은 4가 아니라 1로 끝날 수 있다. 두 사람이 동시에 실행하면 둘 다 빈 그룹 확인을 지날 수 있으므로, 한 사람이 한 번만 실행한다.

첫 로그인:

1. 관리자 전용 브라우저 프로필을 연다. 같은 브라우저에 다른 계정이 로그인해 있으면 관리 화면이 로그인을 거절한다("You are already authenticated as different user").
2. 출력의 주소(`https://<OPENIT_AUTH_DOMAIN>/admin/openit/console/`)에서 아이디와 임시 비밀번호로 로그인한다.
3. Keycloak이 새 비밀번호와 OTP 설정(인증 앱)을 요구한다. 둘을 마치면 관리 화면이 열린다.

이 흐름은 기본 로그 드라이버로 묶음 시험에서 확인했다(`tests/deploy/test_first_admin.py`: 첫 로그인의 두 요구, 그 뒤 환자 승인, 로그와 컨테이너 목록에 비밀번호 없음, 두 번째 실행의 거절).

관리자 화면은 열 때와 새로 고칠 때마다 비밀번호와 OTP를 다시 묻는다(ADR 0010). 그다음 관리자는 이 관리 화면에서 관리자가 만든다. 관리자는 언제나 새 전용 계정이다(운영 절차서 6절).

## 7. master 관리 화면(Q94, ADR 0015)

master realm과 그 관리 화면은 인터넷에서 열리지 않는다. 프록시가 서버 자신의 `127.0.0.1:8443`에만 연다. 주소는 `https://<OPENIT_AUTH_DOMAIN>:8443/admin/master/console/`이다.

- 서버에서 브라우저를 쓰면 서버의 hosts 파일에 `127.0.0.1 <OPENIT_AUTH_DOMAIN>`을 적고 연다. 시험 설치의 `auth.openit.localhost`는 hosts 줄 없이 열린다(4.1절).
- 다른 컴퓨터에서 쓰면 SSH 터널로 8443을 넘기고, 그 컴퓨터의 hosts 파일에 같은 줄을 적는다.

  ```
  ssh -L 8443:127.0.0.1:8443 <운영자>@<서버>
  ```

  hosts 줄이 있는 동안 그 컴퓨터에서는 로그인 서버 이름의 443(환자와 openit 관리 화면)이 열리지 않는다. 다 쓰면 그 줄을 지운다.

평소 master에는 사람 관리자가 없다. 묶음은 서비스 계정 client `openit-config`로만 master를 다룬다. 사람 master 관리자가 필요할 때 만드는 법은 운영 절차서 6.3절에 있다.

master realm과 그 관리 화면은 영어다. 한국어 화면(Q39)은 openit realm까지다. openit의 계정 화면에도 Keycloak 26.8.2가 번역하지 않은 영어가 남는다: 페이지 제목 "Account Management", client 이름 "Account Console"(기기 활동, 애플리케이션 화면), 접근성 이름 "navigation", "Global", "credential list", "device-sessions-content", "Details"(2026-11-29 확인).

master에도 openit realm과 같은 로그인 잠금이 걸린다(틀린 비밀번호 5번부터 늘어나는 대기, 영구 잠금 없음). 설치와 갱신마다 `keycloak-master`가 다시 건다(`tests/deploy/test_realm_apply.py`). 8443에는 주소별 제한이 없다.

## 8. 시계(NTP, ASVS 16.2.2)

로그 시각은 UTC이고, 앱과 Keycloak은 같은 서버의 시계를 쓴다. 앱은 로그인의 인증 시각을 5초 오차까지만 받는다. Keycloak의 시계가 앱보다 5초 넘게 늦으면 모든 로그인이 거절된다(`auth:callback:StaleAuthentication`). 한 서버에서는 같은 시계라 어긋나지 않지만, 로그의 시각이 맞으려면 서버 시계를 맞춰 둔다.

일반 리눅스에서는 NTP 동기를 켜고 확인한다(systemd-timesyncd 또는 chrony).

```
timedatectl set-ntp true
timedatectl status    # "System clock synchronized: yes"
```

Docker Desktop에서는 WSL2의 시계가 Windows의 시계를 따른다. Windows의 시간 동기를 켜 둔다. 절전에서 깨어난 뒤 WSL2의 시계가 늦는 일이 알려져 있으므로, `date -u`를 믿을 만한 시계와 견주어 본다. 이 절은 시험하지 않았다.

Keycloak을 다른 서버로 옮기면 두 서버 모두 NTP로 맞춰야 한다. 이 묶음은 한 서버를 전제로 한다.

## 9. 운영용 비밀번호 차단 목록(ASVS 6.2.4, 6.2.11, 6.2.12)

목록 파일은 저장소에 넣지 않는다. 바깥 자료는 잠시 받아 읽기만 한다(요구사항 §14). 만든 파일은 서버의 저장소 밖에 두고(예: `/srv/openit/password-list.txt`), 그 경로를 `OPENIT_PASSWORD_LIST`에 적는다.

### 9.1 담을 것

- **흔한 비밀번호:** 공개된 흔한 비밀번호 목록에서, 정책에 맞는 것(15자 이상) 가운데 상위 3,000개 이상(6.2.4). 15자보다 짧은 것은 길이 규칙이 이미 막으므로 넣지 않아도 된다.
- **유출된 비밀번호:** 오프라인으로 받은 유출 비밀번호 목록(평문)에서 15자 이상인 것(6.2.12). 외부 조회 서비스(SaaS)는 쓰지 않는다. 해시만 배포되는 목록은 Keycloak이 평문으로 대조하므로 쓸 수 없다.
- **맥락 낱말:** `openit`, `문진`, `문진표`, `건강검진`, `국가건강검진`, `screening`, `healthcheck`, `patient`, `환자`, `admin`, `관리자`, `keycloak`, 설치처의 기관 이름과 두 도메인(ASVS 점검표 부록 C, 6.2.11). 낱말 자체는 15자가 안 되므로, 15자 이상이 되는 변형(반복, 숫자나 연도 덧붙임, 도메인 전체)을 넣는다.

파일 형식(Keycloak 문서): UTF-8 평문, 유닉스 줄 끝, 한 줄에 하나. Keycloak은 대소문자를 가리지 않고 견주며, 목록은 소문자로 쓴다.

### 9.2 만드는 법

저장소 밖의 빈 작업 디렉터리에서 한다. 받은 목록은 신뢰하지 않는 자료로 다룬다.

```
mkdir -m 700 /tmp/pwlist && cd /tmp/pwlist
# 공개 목록을 이 디렉터리에 받는다(흔한 비밀번호 목록, 유출 비밀번호 목록).
# 맥락 낱말의 15자 이상 변형은 context.txt에 손으로 적는다.
cat <받은 목록들> context.txt \
  | tr -d '\r' \
  | LC_ALL=C.UTF-8 awk 'length($0) >= 15' \
  | LC_ALL=C.UTF-8 tr '[:upper:]' '[:lower:]' \
  | LC_ALL=C sort -u > password-list.txt
wc -l password-list.txt
sudo install -m 644 password-list.txt /srv/openit/password-list.txt
cd / && rm -rf /tmp/pwlist
```

흔한 비밀번호 목록은 많이 쓰이는 순서로 되어 있는 것을 골라, 15자 이상인 것이 3,000개 넘게 남는지 `wc -l`로 본다. 위 명령은 시험하지 않았다.

목록을 바꾼 뒤에는 Keycloak 컨테이너를 다시 만든다(갱신 명령). 묶음의 "파일이 있고 비어 있지 않다" 검사는 Keycloak이 시작할 때만 돈다. 바꾼 파일을 Keycloak 26.8.2가 시작 없이 다시 읽는지는 확인하지 않았다.

### 9.3 거짓 거절 확인

Keycloak은 목록을 Bloom 필터로 읽는다. 목록에 없는 비밀번호도 거절될 수 있다. Keycloak 문서는 기본 거짓 양성 확률을 0.01%라고 한다(2026-11-30 읽음, 최신 판 문서). 그런데 시험용 다섯 줄 목록으로는 평범한 문장 하나("a brand new long passphrase")와 무작위 문자열 300개 가운데 2개가 거절되었다. 그래서 운영 목록을 넣은 뒤 직접 확인한다.

openit realm에 확인용 계정을 하나 만들고, 목록에 없는 15자 이상의 무작위 비밀번호 수백 개를 차례로 설정해 거절된 수를 센다. 다 하면 그 계정을 지운다. kcadm으로 하는 예는 다음과 같다(시험하지 않음).

```
docker compose run --rm --no-deps --entrypoint /bin/bash keycloak-master
# 컨테이너 안에서. kcadm은 서비스 계정의 비밀을 환경에서 읽는다.
kc=/opt/keycloak/bin/kcadm.sh
$kc config credentials --server http://keycloak:8080 --realm master --client openit-config
$kc create users -r openit -s username=fp-check -s enabled=true
refused=0
for i in $(seq 300); do
  p=$(tr -dc 'a-z0-9' </dev/urandom | head -c 20)
  $kc set-password -r openit --username fp-check --new-password "$p" >/dev/null 2>&1 || refused=$((refused + 1))
done
echo "refused $refused of 300"
$kc delete users/$($kc get users -r openit -q exact=true -q username=fp-check --fields id --format csv --noquotes) -r openit
exit
```

비밀번호를 바꿀 때마다 관리 이벤트가 하나씩 남는다(기한 없이 보관). 거절이 몇 개를 넘으면 목록 형식(소문자, 줄 끝)부터 확인한다. 결과는 설치 기록에 남긴다.

## 10. Prometheus 붙이기(요구사항 §9, Q53, Q57)

Prometheus 서버는 묶음에 없다. 지표는 둘뿐이다. 앱의 표준 HTTP 지표(`app:8000/metrics`)와 vLLM의 기본 지표(`vllm-a:8000/metrics`, `vllm-b:8000/metrics`)다. 셋 다 묶음 안쪽 망 `openit-intake_internal`에만 있고, 프록시는 바깥에서 오는 `/metrics`를 막는다. 이 절은 시험하지 않았다.

운영자의 Prometheus를 별도 compose 프로젝트로 두고 그 망에 붙인다. 이미지는 판과 digest로 고정한다.

```yaml
# 저장소 밖, 운영자의 Prometheus 프로젝트의 compose.yaml
services:
  prometheus:
    image: prom/prometheus:<판>@sha256:<digest>
    volumes:
      - ./prometheus.yml:/etc/prometheus/prometheus.yml:ro
    ports:
      - "127.0.0.1:9090:9090"
    networks: [openit, default]
networks:
  openit:
    external: true
    name: openit-intake_internal
```

```yaml
# prometheus.yml
scrape_configs:
  - job_name: openit-app
    static_configs:
      - targets: ["app:8000"]
  - job_name: openit-vllm
    static_configs:
      - targets: ["vllm-a:8000", "vllm-b:8000"]
```

- 안쪽 망에만 붙은 서비스에는 Docker가 포트를 게시하지 않으므로 `default` 망을 함께 둔다. 화면은 127.0.0.1에만 게시한다.
- Prometheus는 안쪽 망의 다른 서비스(PostgreSQL 등)에도 닿는다. 비밀값은 주지 않는다.
- vLLM은 `/v1` 경로에만 키를 요구한다. `/metrics`가 키 없이 답하는지는 확인하지 않았다. 401이면 scrape 설정에 `OPENIT_VLLM_API_KEY`의 값을 Bearer로 준다(값은 파일로, 권한 0600).
- 이 망에 붙은 컨테이너가 있으면 `docker compose down`이 망을 지우지 못한다. 묶음을 내리기 전에 Prometheus를 먼저 멈춘다.

## 11. 로그 드라이버 바꾸기(Q87 항목 13)

모든 서비스가 Docker `local` 드라이버를 쓴다(컨테이너마다 10MB × 5개). 컨테이너를 지우면 그 로그도 지워지고, 갱신 명령은 모든 컨테이너를 새로 만든다. 서버 밖에 사본을 두는 것은 운영자의 일이다(ASVS 16.4.3). 외부 SaaS로 보내지 않는다.

드라이버를 바꾸려면 저장소 루트에 `compose.override.yaml`을 둔다. `docker compose`는 이 파일을 `compose.yaml`과 자동으로 합친다. 갱신 명령과 `deploy/restore.sh`도 저장소 루트에서 compose를 부르므로 같이 읽는다. `compose.yaml`의 `x-logging` 블록은 그 파일 안에서만 쓰이므로, 서비스마다 바꾼다.

**`keycloak-master`는 `local`에 둔다.** 운영자가 `docker compose run --rm`으로 돌리는 이 서비스의 출력에는 첫 관리자의 임시 비밀번호(6절)와, 다시 만든 Keycloak 서비스 계정 비밀(운영 절차서 4절)이 나온다. `local`에서는 `run --rm`이 끝나면 그 로그가 지워진다. journald나 syslog로 보내면 그 값이 서버의 로그 저장소에 남거나 서버 밖으로 나간다. 비밀을 출력하는 `run --rm` 일회성 서비스를 새로 두면 그것도 `local`에 둔다.

journald 예(시험하지 않음):

```yaml
services:
  postgres:        {logging: !override {driver: journald}}
  backup:          {logging: !override {driver: journald}}
  db-upgrade:      {logging: !override {driver: journald}}
  keycloak:        {logging: !override {driver: journald}}
  keycloak-config: {logging: !override {driver: journald}}
  app:             {logging: !override {driver: journald}}
  models-fetch:    {logging: !override {driver: journald}}
  vllm-a:          {logging: !override {driver: journald}}
  vllm-b:          {logging: !override {driver: journald}}
  proxy:           {logging: !override {driver: journald}}
  # keycloak-master는 넣지 않는다: local 그대로
```

- `!override`는 Compose 2.24.4 이상이 읽는다. 이 묶음은 2.40.3 이상을 요구한다.
- journald나 syslog를 쓰려면 서버에 그 데몬이 있어야 한다. syslog 서버로 보내려면 `options`에 `syslog-address`를 준다.
- 합친 결과를 `docker compose config`로, 갱신 뒤의 실제 드라이버를 `docker inspect --format '{{.HostConfig.LogConfig.Type}}' <컨테이너>`로 확인한다.
- 이 파일은 설치처의 파일이다. 저장소에 커밋하지 않는다.

로그 처리기와 Keycloak·nginx·PostgreSQL 로그의 형식(앱 로그만 JSON이고 나머지는 텍스트)은 정하지 않았다. 고르는 것은 서버 밖 사본과 함께 운영자의 일이다(ASVS 16.2.4). 로그마다 무엇이 들어 있는지는 운영 절차서 10절에 있다.
