# 운영 인증서는 서버의 certbot이 웹루트로 받고, 프록시는 폴더를 붙여 다시 읽는다

운영 서버의 TLS 인증서는 운영자가 서버에 설치한 certbot이 Let's Encrypt에서 HTTP-01 웹루트 방식(`--webroot`)으로 받고 갱신한다. 묶음은 certbot을 담지 않고, 받는 데 필요한 세 가지만 한다(사용자 결정 Q101, 방식 B, 설계 `docs/superpowers/specs/2026-12-01-tls-renewal-design.md`).

- **80번은 확인 경로 하나만 연다.** 프록시의 두 이름의 80번 서버는 `/.well-known/acme-challenge/<[A-Za-z0-9_-]+>`만 폴더 `OPENIT_ACME_WEBROOT`(컨테이너의 `/srv/acme`, 읽기 전용)에서 돌려준다. GET과 HEAD만 받고, 기호 링크를 따르지 않고(`disable_symlinks`), 폴더 목록을 보이지 않는다. 확인 경로의 오류는 로그에 남기지 않는다(`error_log … crit`). 남기면 찾아보는 요청마다 접속 주소가 기록되기 때문이다(요구사항 §9). 나머지 80번은 전처럼 https로 넘기거나 거절한다.
- **인증서는 폴더로 붙인다.** 프록시는 `OPENIT_TLS_DIR`을 `/etc/nginx/certs`에 읽기 전용으로 붙이고 그 안의 `tls.crt`(전체 체인)와 `tls.key`를 쓴다. 파일 단위로 붙이면 컨테이너가 만들어질 때의 파일을 계속 본다. 폴더로 붙이면 폴더 안에서 바꾼 파일을 `nginx -s reload`가 읽는다. 둘 다 컨테이너로 확인했다(`tests/deploy/test_proxy.py`). certbot의 `/etc/letsencrypt`는 붙이지 않는다. ACME 계정 키까지 프록시에 보이기 때문이다.
- **deploy hook `deploy/tls-renewed.sh`.** certbot이 발급과 갱신마다 부른다. 저장소의 `.env`에서 `OPENIT_TLS_DIR` 한 줄만 읽고(`source`하지 않는다), `RENEWED_LINEAGE`의 `fullchain.pem`과 `privkey.pem`을 같은 폴더에 다 쓴 뒤 이름을 바꿔 `tls.crt`(0644)와 `tls.key`(0600)로 넣는다. 그다음 저장소 루트에서 `docker compose exec -T proxy nginx -s reload`를 실행한다. 프록시가 떠 있지 않으면 파일만 바꾸고 0으로 끝난다. 실패하면 0이 아닌 값과 hook을 손으로 다시 돌리는 줄을 남긴다. certbot은 실패한 deploy hook을 다시 돌리지 않기 때문이다(`tests/deploy/test_tls_renewed.py`).
- **첫 발급 전의 임시 인증서.** 프록시는 인증서가 있어야 뜨고, 웹루트 발급에는 프록시가 떠 있어야 한다. 그래서 `deploy/new-env.sh prod`는 기본 폴더(저장소 안의 git이 무시하는 `tls/`와 `tls-acme/`, 0755)를 만들고, 두 파일이 없으면 두 이름의 자체 서명 임시 인증서를 둔다. 있는 두 파일은 덮어쓰지 않는다. 끝에 이름이 채워진 certbot 줄을 보여 준다(`tests/deploy/test_new_env.py`).

운영자가 할 일은 셋이다. certbot을 설치하고, `deploy/new-env.sh prod`를 실행하고(그다음 묶음을 띄운다), 출력된 줄을 실행한다.

```
sudo certbot certonly --webroot -w <OPENIT_ACME_WEBROOT> -d <OPENIT_DOMAIN> -d <OPENIT_AUTH_DOMAIN> --deploy-hook <저장소>/deploy/tls-renewed.sh
```

certbot은 웹루트와 hook을 갱신 설정에 적어 두므로 이후 갱신은 certbot의 예약 실행이 같은 길로 한다. 갱신은 다시 읽기뿐이라 접속이 끊기지 않는다. Let's Encrypt가 아닌 인증서도 같은 폴더에 같은 이름으로 넣고 같은 다시 읽기 명령을 쓴다.

## Considered Options

- **A. 문서만 고친다:** 코드는 그대로이고, 운영자가 standalone 방식으로 갱신 전에 프록시를 멈추고 갱신 뒤에 다시 만드는 hook 두 개를 손으로 쓴다. 두 달에 한 번쯤 몇 초 끊기고, "다시 만들면 새 인증서를 쓴다"는 시험하지 않은 채 남는다.
- **B. 프록시를 발급에 맞게 조금 고친다: 채택.** 위의 결정이다. 운영자가 할 일은 셋이고 끊김이 없으며, 기관이 주는 인증서도 같은 폴더로 쓴다.
- **C. 묶음이 발급까지 한다**(certbot 컨테이너, nginx의 ACME 모듈, 다른 이미지): 운영자는 거의 할 일이 없다. 그러나 서비스가 늘고, 첫 기동 순서, 발급 횟수 제한, 실패 처리가 묶음의 일이 된다. nginx의 ACME 모듈을 쓰려면 고정 이미지(`nginx:1.30.8-alpine-slim`, 모듈 없음)도 바꿔야 한다. 컨테이너가 프록시에 다시 읽게 하려면 Docker 소켓이 필요하고, 그러면 그 컨테이너가 서버의 root와 같아진다.

## 누가 정했나

사용자 결정은 Q101이다. 운영 서버는 사용자가 설치하고 인증서는 직접 발급하며, 방식은 B다. 앞선 대화에서 사용자는 배치 방식을 프로그램에 넣지 않고 배포에 주는 영향을 작게 하라고 했다. 아래는 사용자 결정이 아니고, 설계 검토 뒤 조정자가 정한 것이다.

- 기본 폴더를 저장소 안의 git이 무시하는 `tls/`와 `tls-acme/`로 해서 `new-env.sh prod`가 root 없이 돈다. 다른 폴더는 `--tls-dir`, `--acme-webroot`로 주고, 그 폴더는 이미 있고 쓸 수 있어야 한다.
- 자동 갱신은 systemd나 cron이 늘 도는 일반 리눅스 서버에서만 약속한다(Q91의 첫째 구성). 운영 서버는 일반 리눅스로 예상한다.

## 대가

- **Docker Desktop(WSL2)에서는 자동 갱신을 약속하지 않는다.** 그 배포판이 늘 떠 있지 않거나 systemd가 없을 수 있어, certbot의 예약 실행이 돈다고 장담할 수 없다. 운영자가 매주 `sudo certbot renew`를 손으로 실행하고 만료일을 본다(설치 문서 2.2절, 운영 절차서 1.1절). 시험하지 않았다.
- certbot은 묶음 밖에서 운영자가 설치하고 판을 관리하는 프로그램이다. 묶음의 이미지 고정과 출시 점검(Trivy)은 certbot에 닿지 않는다.
- 첫 발급 전 몇 분은 브라우저가 임시 인증서에 경고한다. 자체 서명 인증서로 온 HSTS 헤더는 브라우저가 기록하지 않는다.
- certbot과 hook이 root로 돌므로 저장소 안의 두 폴더에 root의 파일이 생긴다.
- 실패한 hook은 certbot이 다시 돌리지 않는다. 그동안 프록시는 옛 인증서를 쓰고, 운영자는 hook이 남긴 줄을 실행해야 한다. 알림은 없고, 만료일 확인은 운영자의 일이다.
- 웹루트를 nginx 작업 프로세스(root가 아님)가 읽지 못하면 확인이 403으로 실패하는데, 확인 경로는 로그를 남기지 않으므로 프록시 로그로는 이유가 보이지 않는다. 설치 문서 2.2절이 먼저 볼 것으로 권한을 적는다.
- 폴더를 바꿔치면(이름 바꾸기, 링크) 프록시는 다시 만들어질 때까지 옛 폴더를 본다. 두 파일은 늘 제자리에서 바꾼다.
- DNS-01은 DNS 업체마다 달라 묶음이 돕지 않는다. certbot의 DNS 플러그인에 같은 hook을 달 수 있다(시험하지 않음).

## 시험

- 프록시(컨테이너): 확인 파일이 두 이름의 80번에서 오고, 폴더 밖 경로, 인코딩한 `..`, 기호 링크, 폴더 목록, GET과 HEAD 밖의 요청은 거절되며, 로그에 남지 않는다. 폴더의 두 파일을 바꾸고 다시 읽게 하면 같은 컨테이너의 443이 새 인증서를 내준다(`tests/deploy/test_proxy.py`).
- 처음부터 끝까지(`tests/deploy/test_tls_issuance.py`): Let's Encrypt의 시험 서버 Pebble이 두 이름을 프록시의 주소로 보고 80번에서 확인한다. 임시 인증서로 뜬 묶음에서 certbot(공식 이미지, digest로 고정)이 `--webroot`로 두 이름의 인증서를 받고, hook이 두 파일을 바꿔 넣고 다시 읽게 한다. 그러면 443과 8443이 Pebble의 루트로 이어지는 새 인증서를 내준다. `certbot renew --force-renewal`이 저장된 웹루트로 80번을 다시 지나 인증서를 바꾸는 동안 프록시 컨테이너의 id와 시작 시각은 그대로다. certbot 이미지에는 bash와 docker가 없어서, 그 안의 deploy hook은 certbot이 넘겨준 `RENEWED_LINEAGE`를 적기만 한다. 시험은 그 값으로 이 컴퓨터에서 `deploy/tls-renewed.sh`를 다른 폴더에서 부른다. certbot은 root가 아니라 시험 사용자로 돈다.
- 운영 모드 시험(2026-12-01, GPU 서버, 실제 도메인 두 개, 바깥에서 80·443이 바로 닿는 구성): `deploy/new-env.sh prod`의 임시 인증서와 안내 줄 그대로, 서버에 snap으로 설치한 certbot이 실제 Let's Encrypt에서 두 이름의 인증서를 받았다(먼저 `--dry-run`). `certbot renew --dry-run`이 성공했다. root로 도는 certbot이 강제 갱신(`--force-renewal --cert-name`, 무작위 대기 뒤)에서 hook을 스스로 불렀고, 새 인증서가 들어가 바깥에서 받는 인증서가 바뀌는 동안 프록시 컨테이너의 시작 시각은 그대로였다.
  - 그 시험에서 찾아 고친 결함 둘: `new-env.sh`가 쓰는 큰따옴표 값을 hook이 경로로 읽지 못해 첫 발급의 설치를 거절했다(hook이 그 꼴을 읽도록 고침, 시험 `test_reads_the_value_as_new_env_writes_it`). 다시 읽을 때 nginx가 stderr에 쓰는 알림을 certbot이 매 갱신 경고("ran with error output")로 남겼다(hook이 성공한 다시 읽기의 출력을 감추고, 실패할 때만 이유로 보임).
- 시험하지 않은 것: systemd 타이머가 스스로 돈 예약 갱신(같은 `certbot renew`이고, 강제 갱신으로 같은 길을 확인했다), Docker Desktop의 손 갱신, DNS-01, 중계 서버(설치 문서 2.3절)를 지나는 확인.

## 기록

설치 문서 2.2절(세 단계, 갱신, 403일 때 먼저 볼 것, 다른 곳의 인증서, Docker Desktop의 한계), 2.3절, 4.1절과 운영 절차서 1.1절(미리 보기, 만료일, hook 실패, 다른 곳의 인증서), 4절, 11절을 고쳤다. ASVS 점검표 12.2.2 행도 이 방식으로 고쳤다.
