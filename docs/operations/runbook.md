# 운영 절차서

설치를 마친 서버에서 하는 일이다. 설치는 [설치 문서](install.md)에 있다. 명령은 모두 저장소 루트(`compose.yaml`과 `.env`가 있는 곳)에서, Docker를 쓸 수 있는 운영자가 실행한다. 운영자는 웹 계정이 아니라 서버 접근 권한으로 정한다(ADR 0006).

절마다 시험한 것과 시험하지 않은 것을 적는다. 시험하지 않은 것은 11절에 모았다.

## 1. 갱신(Q49)

새 판의 저장소를 받은 뒤 명령 하나로 갱신한다. 처음 띄울 때와 같은 명령이다. 그 전에 백업 회차를 하나 만들고, 그 명령이 성공했는지 본다(2.1절). 갱신이 데이터베이스 구조를 바꾸면 되돌릴 길은 그 회차의 복원뿐이다.

```
docker compose exec backup /opt/openit/backup.sh now; echo "exit $?"
```

`exit 0`과 회차 이름(`YYYYMMDD-HHMMSS`)이 나와야 한다. 그 이름을 적어 둔다. `another round is running; this one did nothing`(`exit 75`)이면 다른 회차가 도는 중이고, 이번 실행은 아무것도 만들지 않았다. 몇 분 기다렸다가 같은 명령을 다시 실행해 `exit 0`을 본다. 그 밖의 0 아닌 값이면 갱신하지 않고 `docker compose logs backup`으로 이유를 본다.

그다음 지금 판을 적어 두고(되돌릴 때 쓴다) 갱신한다.

```
git rev-parse HEAD
git pull
docker compose up -d --build --force-recreate
```

견본 `deploy/openit.env.example`에 새 설정이 생겼으면 `.env`에 손으로 더한다(설치 문서 4.1절).

이 명령이 하는 일:

- 앱 이미지를 새로 빌드하고, 모든 컨테이너를 새로 만든다.
- `db-upgrade`가 데이터베이스를 최신 구조로 옮긴다(`openit-admin db upgrade`). 기록은 그대로 남는다.
- `keycloak-config`가 `deploy/keycloak/openit-realm.json`을 다시 적용하고, `keycloak-master`가 master realm의 값(주소, 화면 CSP, 이벤트, 로그인 잠금)을 다시 건다. 관리자가 관리 화면에서 realm 파일에 있는 값을 바꿨다면 파일의 값으로 돌아간다.
- Keycloak 컨테이너가 새로 만들어지며 로그인 화면 테마(`deploy/keycloak/themes/openit/`)를 새로 읽는다. 컨테이너를 다시 시작(`restart`)만 하면 자원 주소가 그대로여서, 전에 로그인 화면을 연 브라우저는 옛 모양을 30일까지 보일 수 있다.
- `models-fetch`가 가중치를 확인하고, 두 모델 서버가 다시 뜬다.

대가:

- 모델 서버가 다시 뜨는 동안(GPU 서버 시험에서 컴파일 캐시가 있을 때 서버마다 약 30초, B는 A를 기다린다) 문진 턴이 실패한다. 진행 중인 문진이 없을 때 한다.
- 컨테이너를 새로 만들므로 갱신 전의 컨테이너 로그가 없어진다. 필요하면 먼저 서버 밖으로 복사한다(10절).
- `--build`마다 옛 앱 이미지가 이름 없이 남는다. 갱신 뒤에 지운다. `docker image prune`은 이 서버의 다른 프로젝트가 남긴 이름 없는 이미지도 함께 지운다. 다른 프로젝트가 있는 서버에서는 목록을 먼저 보고, 지울 것만 지운다.

  ```
  docker images --filter dangling=true
  docker image rm <이미지 ID>
  docker image prune       # 이 서버에 다른 프로젝트가 없을 때
  ```

갱신 뒤에 확인할 것:

- `docker compose ps --all`이 설치 문서 5절의 정상 상태인지.
- openit 관리 화면을 새 브라우저 프로필에서 열어, 비밀번호와 OTP를 묻는지. realm 파일은 관리 화면을 전용 로그인 흐름에 흐름 id로 묶는다. 다시 적용한 뒤 그 묶음이 남는 것과 OTP 없는 관리자가 비밀번호만으로 토큰을 얻지 못하는 것은 시험했다(`tests/deploy/test_realm_apply.py`). 갱신 뒤에 SSO 세션이 살아 있는 상태로 관리 화면을 여는 경우는 시험하지 않았다.

**갱신 되돌리기.** 옛 판으로 돌아가려면 먼저 옛 판을 받고, 그다음 갱신 전에 만든 회차로 복원한다(2.2절).

```
git checkout <갱신 전에 적어 둔 판>
deploy/restore.sh <갱신 전에 만든 회차>
```

순서를 바꾸지 않는다. 복원은 마지막에 갱신 명령으로 묶음을 다시 띄운다. 그때 저장소가 아직 새 판이면 새 판의 `db-upgrade`가 되살린 옛 회차를 곧바로 새 구조로 옮긴다. 옛 판을 먼저 받으면 복원 스크립트도 옛 판의 것이 돈다. 갱신 뒤에 쌓인 데이터는 없어진다(2.3절). 이 절차는 시험하지 않았다.

realm 파일에서 뺀 것이 설치된 realm에서 빠지지 않는 경우가 있다. config-cli는 모든 종류를 `no-delete`로 적용하므로, scope mapping 같은 목록 항목은 파일에서 빼도 남는다(`deploy/keycloak/config-cli.settings`의 설명). 그런 변경은 갱신과 따로, 관리 화면이나 kcadm으로 지운다.

설정을 바꾸는 갱신이면 설치 문서 4.8절의 한도를 지킨다. 한도를 벗어나면 앱이 시작하지 않는다.

판을 올릴 때(개발 쪽의 일): Keycloak을 올리면 컨테이너 시험을 다시 돌린다. 앱이 기대는 introspection 동작은 문서에 없다. 새 판의 기본 필수 동작은 realm 파일의 `requiredActions`에 더해야 한다(파일이 목록을 정하면 기본값을 모두 대신한다). 계정 REST의 새 판 경로가 생기면 프록시의 `DELETE` 차단에 더한다. `limits`를 올리면 `RateLimits.purge`를 다시 본다. Keycloak 화면의 알려진 접근성 문제(계정 화면의 언어 선택, 휴대폰의 행 메뉴 단추)는 `tests/browser/test_web_flow.py`가 알려진 것으로 적어 두었으므로, Keycloak을 올리면 다시 본다.

### 1.1 TLS 인증서(ADR 0019)

인증서는 서버의 certbot이 예약 실행으로 갱신하고, deploy hook `deploy/tls-renewed.sh`가 두 파일을 바꿔 넣고 프록시에 다시 읽게 한다(설치 문서 2.2절). 프록시는 멈추지도 다시 만들어지지도 않는다. 운영자가 할 일은 확인이다.

**갱신이 될지 미리 본다.** Let's Encrypt의 시험 서버로 갱신 전체를 해 보되, 인증서를 저장하지 않는다. deploy hook은 돌지 않는다. 첫 인증서를 받은 뒤와 서버나 방화벽을 바꾼 뒤에 실행한다. 첫 인증서 전에는 certbot에 갱신할 인증서가 없어, 시도한 갱신이 없다고만 한다.

```
sudo certbot renew --dry-run
```

**만료일을 본다.** 프록시가 지금 내주는 인증서와 certbot이 가진 인증서를 견준다. 서버에서 실행한다. 두 이름 모두 본다.

```
openssl s_client -connect 127.0.0.1:443 -servername <OPENIT_DOMAIN> </dev/null 2>/dev/null | openssl x509 -noout -subject -enddate
openssl s_client -connect 127.0.0.1:443 -servername <OPENIT_AUTH_DOMAIN> </dev/null 2>/dev/null | openssl x509 -noout -subject -enddate
sudo certbot certificates
```

certbot의 `Expiry Date`가 프록시의 `notAfter`보다 나중이면 갱신은 되었는데 hook이 반영하지 못한 것이다. 아래 "hook이 실패했을 때"로 간다. 둘 다 같고 만료가 가까운데 갱신되지 않으면, 예약 실행이 도는지(`systemctl list-timers | grep certbot`)와 certbot의 로그(`/var/log/letsencrypt/letsencrypt.log`)를 본다. Docker Desktop에서는 예약 실행을 약속하지 않는다. 매주 한 번 `sudo certbot renew`를 손으로 실행한다(설치 문서 2.2절).

**hook이 실패했을 때.** certbot은 실패한 deploy hook을 다시 돌리지 않는다. hook이 남긴 `then run:` 줄을 그대로 실행한다. 줄을 잃었으면 다음과 같다(`<이름>`은 `sudo certbot certificates`의 `Certificate Name`).

```
sudo RENEWED_LINEAGE=/etc/letsencrypt/live/<이름> deploy/tls-renewed.sh
```

종료 코드는 설치 문서 2.2절에 있다. 4는 파일을 바꿨지만 nginx가 다시 읽지 않았다는 뜻이다. 프록시가 도는지 보고(`docker compose ps proxy`) 저장소 루트에서 다시 읽게 한다.

```
docker compose exec -T proxy nginx -s reload
```

**다른 곳의 인증서로 바꾼다.** 기관이 준 인증서와 같이 certbot 밖에서 온 인증서는, `OPENIT_TLS_DIR`의 두 파일을 같은 이름의 보통 파일로 제자리에서 바꾸고 다시 읽게 한다. 폴더를 바꿔치지 않는다. 프록시는 붙인 폴더를 본다.

```
sudo install -m 644 <중간 인증서까지 든 전체 체인> <OPENIT_TLS_DIR>/tls.crt
sudo install -m 600 <키> <OPENIT_TLS_DIR>/tls.key
docker compose exec -T proxy nginx -s reload
```

두 파일은 같은 짝이어야 한다. `nginx -s reload`는 신호를 보내기 전에 설정과 인증서를 먼저 읽어 본다. 짝이 맞지 않거나 PEM이 아니면 그 명령이 0이 아닌 값으로 끝나며 이유(`[emerg] … key values mismatch` 같은 줄)를 자기 오류 출력에 보이고, nginx는 아무것도 다시 읽지 않고 옛 인증서로 계속 돈다. `docker compose logs proxy`에는 이유가 남지 않는다. 두 파일을 맞는 짝으로 고칠 때까지 프록시를 다시 시작하지 않는다. 다시 시작하면 같은 까닭으로 뜨지 못한다. 짝이 맞지 않는 키로 이 동작을 묶음의 nginx 이미지에서 손으로 한 번 확인했다(2026-12-01). 시험으로 고정하지는 않았다. Let's Encrypt에서 옮겨 온 경우에는 certbot의 다음 갱신이 이 파일들을 덮어쓰므로 `sudo certbot delete --cert-name <이름>`으로 certbot의 인증서를 지운다. 이 항목의 명령은 시험하지 않았다. 폴더의 파일을 바꾸고 다시 읽게 하면 새 인증서가 쓰이는 것은 시험했다(`tests/deploy/test_proxy.py`).

## 2. 백업과 복원(Q27, ASVS 14.2.4)

### 2.1 매일의 백업

서비스 `backup`이 매일 `OPENIT_BACKUP_TIME`(기본 03:00, 한국 시간)에 앱 DB(`openit`)와 Keycloak DB(`keycloak`)를 함께 덤프한다(`pg_dump -Fc`). 한 회차는 `OPENIT_BACKUP_DIR` 아래 `<YYYYMMDD-HHMMSS>/` 폴더이고 `openit.dump`와 `keycloak.dump`가 든다. 폴더는 0700, 파일은 0600이며 root의 것이다.

- 회차는 두 덤프를 끝까지 쓰고 `pg_restore`가 읽는 것을 확인한 뒤에야 그 이름을 얻는다. 실패하거나 중간에 끊긴 회차는 회차 이름을 갖지 않는다.
- 성공한 회차 뒤에 14일 넘은 회차를 지운다. 가장 새 회차는 시계와 상관없이 남긴다. 디렉터리의 다른 것은 건드리지 않는다.
- 실패한 회차는 아무것도 남기지 않고, 이유를 `docker compose logs backup`에 남긴다. 다음 회차가 성공할 때까지 서비스가 unhealthy로 보인다.
- 회차 도중에 서비스를 멈추면(`docker compose stop`, `down`, 갱신 명령, 복원) Docker가 10초 기다린 뒤 회차를 강제로 끝낸다. 그 회차는 실패로 표시되지 않으므로 서비스가 그 때문에 unhealthy가 되지는 않는다. 이름 없는 임시 폴더만 남고, 다음 회차가 그것을 지운다. 빠진 회차는 아래의 시작 회차와 회차의 나이가 드러낸다.
- 덤프 하나가 `OPENIT_BACKUP_DUMP_TIMEOUT`(기본 1h)보다 오래 걸리면 그 회차는 실패한다. 연결은 30초, 표 잠금은 10분까지 기다린다.
- **시작 회차.** 서비스가 시작할 때(설치, 갱신, 복원, 서버나 Docker를 다시 켤 때) 가장 새 완성 회차가 24시간보다 오래되었으면 바로 한 회차를 만든다. 먼저 PostgreSQL이 연결을 받기를 5분까지 기다리고(서버를 다시 켜면 Docker는 서비스를 순서 없이 띄운다), 받지 않아도 만든다(실패하면 unhealthy로 보인다). 회차가 하나도 없으면 PostgreSQL이 연결을 받을 때만 만든다. 그래서 새 설치는 첫 시작에 아직 거의 빈 DB의 회차를 하나 갖고, 서버가 꺼져 있어 놓친 회차는 켠 뒤에 따라잡는다. 시작 회차가 도는 동안 서비스는 healthy로 보인다.
- **건강 상태.** 서비스는 마지막 회차가 실패한 동안 unhealthy다. 그리고 시작한 지 25시간이 지난 뒤에는 가장 새 완성 회차가 25시간보다 오래된 동안 unhealthy다. 완성 회차는 두 덤프가 다 든 회차 폴더이고, 나이는 폴더 이름의 시각으로 센다. 실패 표시는 컨테이너 안에 있어 컨테이너를 새로 만들면 없어지지만, 회차의 나이는 백업 디렉터리를 보므로 남는다. 새 설치는 회차가 없어도 첫 25시간 동안 healthy이고, 그 안에 첫 정해진 회차가 온다. 25시간은 매일의 회차에 한 시간의 여유를 더한 값이다(7단계 3부의 판단).
- 다른 회차가 돌고 있으면 새 회차는 10초 기다린 뒤 아무것도 하지 않고 끝난다(종료 코드 75). 이것은 로그에만 보이고 unhealthy가 되지 않는다.

Docker Desktop에서는 PC가 꺼져 있거나 절전하는 시각이 많다. `OPENIT_BACKUP_TIME`을 PC가 대개 켜져 있는 시각으로 둔다. 꺼져 있던 날은 다음 시작의 회차가 따라잡는다. 절전에서 깨어났을 때 정해진 시각이 지났으면 그 회차가 곧 돈다(스크립트가 1분마다 시계를 본다. 시험하지 않음).

지금 한 회차를 만든다(회차 이름을 출력한다). 설치를 마친 뒤 한 번 실행해(설치 문서 5절) `exit 0`으로 끝나고 회차가 생기고 서비스가 healthy인지 본다. 갱신 전에도 실행한다(1절).

```
docker compose exec backup /opt/openit/backup.sh now; echo "exit $?"
```

회차를 본다.

```
docker compose ps backup
sudo ls -l /srv/openit-backups
```

묶음 시험으로 확인한 것(`tests/deploy/test_backup.py`): 두 덤프가 한 회차에 생김, 폴더와 파일의 권한, 14일 넘은 회차만 지움과 가장 새 회차를 남김, 틀린 비밀번호로 실패한 회차가 아무것도 남기지 않고 unhealthy가 되었다가 다음 성공으로 돌아옴, 컨테이너를 강제로 죽인 회차가 회차 이름도 실패 표시도 남기지 않음, 덤프 시간 한도, `now` 두 개가 겹칠 때, 정해진 시각의 회차, 틀린 시각 설정의 거절. 시작 회차: 새 설치의 첫 시작에 회차 하나가 생김, 가장 새 회차가 이틀 전인 채 컨테이너를 새로 만들면 바로 한 회차가 생기고 23시간 전이면 생기지 않음, 시작 회차가 실패하면 Docker가 unhealthy로 봄. 회차의 나이 규칙은 시계를 앞당겨 확인했고, 25시간을 실제로 기다리지는 않았다: 회차 없이 24시간 뒤 healthy, 25.5시간 뒤 unhealthy, 새로 만든 컨테이너가 24시간 뒤 healthy, 26시간 뒤 unhealthy. `docker compose stop`으로 멈춘 회차, 서버를 끈 채 정해진 시각을 넘긴 경우, 절전에서 깨어난 경우는 그대로 돌려 보지 않았다. 서비스를 멈추면 Docker가 덤프를 강제로 끝낼 때까지 기다린다.

**디스크.** 기본으로 백업 디렉터리는 PostgreSQL 볼륨(Docker의 데이터 디렉터리 아래)과 같은 파일 시스템에 있다. 디스크가 차면 회차와 함께 DB의 쓰기도 실패한다. 남은 자리와 회차의 크기를 본다.

```
df -h /srv/openit-backups "$(docker info --format '{{.DockerRootDir}}')"
sudo du -sh /srv/openit-backups/<가장 새 회차>
```

보관하는 회차는 대략 마지막 회차 크기의 14배를 차지한다(`now`와 시작 회차가 더해지면 그만큼 더). 디스크가 차면 먼저 서버 밖 사본에 모든 회차가 있는지 보고, 없는 회차는 지금 복사한다. 그다음 가장 오래된 회차부터 sudo로 지운다. 가장 새 회차는 지우지 않는다.

```
sudo rm -rf /srv/openit-backups/<가장 오래된 회차>
```

Docker Desktop에서는 Docker의 데이터 디렉터리가 WSL 배포판 밖에 있어 위의 `df`가 그 디렉터리를 보지 못한다. 이 단락의 절차는 시험하지 않았다.

**서버 밖 사본은 운영자의 일이다.** 백업에는 모든 환자의 답, 모든 계정, 세션 토큰(평문)이 들어 있다. root 권한으로, 같은 수준으로 보호된 저장소에 회차 폴더를 통째로 복사한다. 복사한 곳의 권한도 root만 읽게 둔다. 백업 파일은 암호화하지 않는다.

`.env`도 함께 서버 밖에 둔다. 새 서버에서 회차를 되살리려면 옛 `.env`가 있어야 한다(2.4절). `.env`에는 모든 비밀값이 있으므로 백업과 같은 수준으로 보호한다. `.env`를 바꿀 때마다(비밀값 교체, 4절) 사본도 바꾸되, 옛 값이 필요한 회차가 남아 있는 동안 옛 `.env`도 남긴다(4절).

### 2.2 복원

두 DB를 같은 회차로 함께 되돌린다. 하나만 되돌리면 API 키의 Keycloak client와 앱의 키 행이 어긋난다.

```
deploy/restore.sh <round>          # 회차와 두 DB를 보여 주고 묻는다. yes를 쳐야 한다
deploy/restore.sh <round> --yes    # 묻지 않는다
```

`<round>`는 `YYYYMMDD-HHMMSS` 꼴의 회차 이름이다. 서버 밖 사본에서 되살리거나 새 서버로 옮길 때는 2.4절의 순서를 따른다.

실행하기 전에 셸에 `COMPOSE_PROJECT_NAME`, `COMPOSE_FILE`, `COMPOSE_ENV_FILES`가 없어야 한다(있으면 스크립트가 거절한다). 시험 설치의 `.env` 안에 있는 `COMPOSE_FILE` 줄(설치 문서 4.1절)은 셸의 것이 아니므로 거절되지 않고, 복원 중의 모든 compose 명령이 그대로 쓴다. `COMPOSE_PROFILES`, `DOCKER_HOST`, `DOCKER_CONTEXT`는 스크립트가 확인하지 않으므로 직접 지운다(`unset`). 이들이 있으면 다른 설치를 가리킬 수 있다.

하는 일, 차례대로:

1. 회차를 확인한다. 두 덤프가 있고, 각각 제 DB의 온전한 덤프여야 한다. 이때는 아무것도 멈추지 않는다.
2. 회차, 덤프 크기와 만든 시각(한국 시간), 설치 디렉터리와 compose 프로젝트, 두 DB를 보여 준다. `--yes`가 없으면 `yes`를 쳐야 계속한다. 터미널이 없으면 거절한다.
3. 프록시, 앱, Keycloak, 백업 서비스를 이 순서로 멈춘다. 모델 서버는 멈추지 않는다.
4. 두 DB를 새 연결에 닫고, 아직 붙어 있는 클라이언트가 있으면 아무것도 지우지 않고 거절한다. 두 DB를 지우고 주인과 권한을 처음 설치와 같게 다시 만든 뒤, 각각 한 트랜잭션으로 되살린다.
5. 갱신 명령으로 묶음을 다시 띄우고, `openit-admin keys sweep`의 결과(행이 없는 key client)를 보여 준다. 지우지는 않는다.

마지막의 갱신 명령 때문에 모델 서버도 다시 뜬다. 복원 동안 문진은 멈춘다.

종료 코드:

| 코드 | 뜻 | 할 일 |
|---|---|---|
| 0 | 복원했고, 묶음이 다시 떴고, key client를 나열했다 | 2.3절 |
| 2 | 인자가 틀렸거나, 회차 이름이 아니거나, `COMPOSE_` 설정이 있다. 바뀐 것 없음 | 고쳐서 다시 |
| 3 | 그런 회차가 없거나, 완전하지 않거나, 확인하지 못했다. 바뀐 것 없음 | 다른 회차 |
| 4 | 확인하지 않았다(`yes`가 아닌 답, 또는 터미널도 `--yes`도 없음). 바뀐 것 없음 | |
| 5 | 이번 실행은 DB를 지우기 전에 멈췄다(다른 복원이나 백업 회차가 돎, 클라이언트가 붙어 있음, PostgreSQL이 답하지 않음, 멈추기 실패). 돌고 있던 서비스만 그대로 다시 띄운다. 앞선 복원이 실패해(코드 6) 넷 다 멈춰 있었으면 그대로 멈춘 채 두고, DB도 그 복원이 남긴 상태다 | 메시지의 이유를 없애고 다시 |
| 6 | 복원을 시작한 뒤 실패했다. 두 DB가 비었거나 일부만 있을 수 있다. 프록시, 앱, Keycloak, 백업 서비스는 멈춘 채 둔다 | 아래 |
| 7 | 두 DB는 되살렸지만 묶음을 띄우거나 key client를 나열하지 못했다 | 메시지가 주는 명령을 실행한다 |

**종료 코드 6일 때.** 묶음을 손으로 띄우지 않는다. 두 DB는 연결 한도 0으로 닫혀 있어, 앱이 빈 DB를 옮기거나 Keycloak이 새 master realm을 만들지 못하게 되어 있다. 같은 회차나 다른 좋은 회차로 다시 실행한다. 다시 실행해도 안전하다.

```
deploy/restore.sh <round> --yes
```

이 경우(일부러 실패시킨 복원 뒤 좋은 회차로 다시 실행)는 묶음 시험으로 확인했다.

복원 중에 Ctrl-C를 누르지 않는다. 코드 6으로 끝나지만, 복원 컨테이너 안에서 무슨 일이 일어나는지는 시험하지 않았다. DB를 다시 여는 데 실패하면 스크립트가 다시 여는 SQL을 출력한다. 그대로 실행한다.

```
docker compose exec postgres psql -U postgres -c "ALTER DATABASE openit WITH ALLOW_CONNECTIONS true; ALTER DATABASE keycloak WITH ALLOW_CONNECTIONS true;"
```

복원은 묶음 시험으로 확인했다(`tests/deploy/test_restore.py`). 환자, 답이 든 문진, API 키를 만들고 백업한 뒤 답을 더하고 키를 폐기했다. 복원하자 옛 답이 돌아오고, 새 답은 없어지고, 키가 다시 통했다. 없는 회차, 반쯤 쓴 회차, 덤프가 잘린 회차, 확인 거절은 아무것도 바꾸지 않았다.

### 2.3 복원 뒤의 key client 확인(ADR 0010, Q93)

복원은 두 DB를 그 회차로 되돌린다. 그 회차 뒤에 한 일은 모두 없어진다. 그 뒤에 폐기한 API 키, 뺀 역할, 끈 계정, 바꾼 비밀번호도 회차 때로 돌아간다(위 시험에서 폐기한 키가 다시 통했다). 그 사이에 계정 사고 대응(5절)을 했다면 복원 뒤에 다시 한다.

복원은 마지막에 행이 없는 key client를 나열한다. 같은 목록은 언제든 볼 수 있다.

```
docker compose exec app openit-admin keys sweep
```

`no row: key-…` 줄과 `database knows N of M key client(s); K without a row`가 나온다. 개수가 아니라 ID를 본다. 그 ID가 Keycloak에 있는 `key-` client와 맞는지, 곧 회차 뒤에 발급된 키인지 확인한다. Keycloak의 `key-` client 목록은 kcadm으로 볼 수 있다(시험하지 않음).

```
docker compose run --rm --no-deps --entrypoint /bin/bash keycloak-master
# 컨테이너 안에서
kc=/opt/keycloak/bin/kcadm.sh
$kc config credentials --server http://keycloak:8080 --realm master --client openit-config
$kc get clients -r openit -q clientId=key- -q search=true -q max=-1 --fields clientId --format csv --noquotes
exit
```

판단한 뒤 둘 가운데 하나를 한다.

- 맞으면 지우고, 그 키의 환자에게 새 키를 발급하라고 알린다. `--delete`는 데이터베이스가 Keycloak의 key client를 하나도 모르면 거절하고(코드 4: 비었거나 새것이거나 남의 데이터베이스), 10초 기다린 뒤 지우기 직전에 행을 다시 읽는다.

  ```
  docker compose exec app openit-admin keys sweep --delete
  ```

- 맞지 않으면 짝이 맞는 다른 회차로 두 DB를 함께 다시 되살린다.

키 행이 없는 key client로는 앱에 들어오지 못한다. 앱은 그런 client를 스스로 지우지 않고 `cleanup:rowless_clients`만 남긴다. client가 없는 행은 해롭지 않다. realm 하나가 앱 DB 둘을 섬기게 하지 않는다. 각자 상대의 `key-` client를 행 없는 것으로 본다.

`keys sweep`의 종료 코드: 0 끝남, 2 설정 오류, 3 데이터베이스나 Keycloak 실패(아무것도 바꾸지 않았거나, `--delete` 도중이면 남은 수를 알림), 4 거절.

### 2.4 서버 밖 사본에서 되살리기와 새 서버

서버 밖에 둔 회차로 되살릴 때, 같은 서버든 새 서버든 이 순서로 한다. 이 절차는 시험하지 않았다. 시험은 백업 서비스가 그 자리에서 만든 회차만 썼다.

1. 새 서버라면 설치 문서대로 설치하되, 설치 문서 4절의 `.env`를 새로 만들지 않고 서버 밖에 둔 옛 `.env`를 쓴다(`install -m 600 <옛 .env> .env`). `OPENIT_KEYCLOAK_CONFIG_SECRET`은 되살릴 회차의 것과 같아야 한다(4절). 이 서버의 경로(`OPENIT_BACKUP_DIR`, `OPENIT_TLS_DIR`, `OPENIT_ACME_WEBROOT`, `OPENIT_PASSWORD_LIST`, `OPENIT_MODELS_DIR`)만 이 서버에 맞게 고친다. 첫 관리자(설치 문서 6절)는 만들지 않는다. 회차에 관리자가 들어 있다.
2. 회차를 되돌려 놓기 전에 백업 서비스를 멈춘다. 서비스가 돌고 있으면 다음 회차(정해진 회차나 시작 회차)가 성공한 뒤 되돌려 놓은 회차 가운데 14일 넘은 것을 지운다.

   ```
   docker compose stop backup
   ```

3. 회차 폴더를 `OPENIT_BACKUP_DIR` 아래 같은 이름으로 되돌려 놓는다. 폴더는 0700, 파일은 0600, 주인은 root다.

   ```
   sudo cp -r <사본 위치>/<round> /srv/openit-backups/
   sudo chown -R root:root /srv/openit-backups/<round>
   sudo chmod 700 /srv/openit-backups/<round>
   sudo chmod 600 /srv/openit-backups/<round>/openit.dump /srv/openit-backups/<round>/keycloak.dump
   ```

4. 곧바로 복원한다(2.2절). 복원은 마지막에 백업 서비스도 다시 띄운다. 그 뒤로는 14일 넘은 회차가 다시 지워지므로, 되돌려 놓은 옛 회차는 곧 없어질 수 있다.

   ```
   deploy/restore.sh <round>
   ```

5. 복원을 확인할 때까지(2.3절의 key client 확인, 관리 화면과 환자 로그인, 문진 기록) 서버 밖 사본을 지우지 않는다.

복원이 종료 코드 7로 끝나고 compose의 출력이 `keycloak-config`나 `keycloak-master`의 실패를 말하면, `.env`의 `OPENIT_KEYCLOAK_CONFIG_SECRET`이 회차의 값과 다를 수 있다. 두 서비스가 이 비밀로 Keycloak에 로그인한다. 4절의 그 항목대로 한다.

## 3. 출시 점검(ASVS 15.1.1, 15.1.2, 15.2.1)

출시마다, 그리고 고정한 이미지나 잠금 파일을 바꿀 때마다 돌린다. 출시 사이에도 3.1절의 정기 점검대로 돌린다.

```
deploy/release-check.sh <output dir>   # 새 디렉터리나 빈 디렉터리
deploy/release-check.sh --list         # 점검 대상만 보여 준다
```

Trivy 하나(고정 판, `docs/research/compose-bundle.md` §2)가 `uv.lock`, `web/package-lock.json`(둘 다 개발 의존성 포함)과 `compose.yaml`, `Dockerfile`에 판과 digest로 고정한 모든 이미지를 본다. Python 의존성 점검과 `npm audit`는 따로 돌리지 않는다. 두 잠금 파일을 이 점검이 본다. 대상마다 출력 디렉터리에 다음을 쓴다.

- `<name>.json`: 모든 패키지와 알려진 모든 취약점
- `<name>.cdx.json`: CycloneDX SBOM
- `<name>.fixable.txt`: 고친 판이 있는 HIGH, CRITICAL
- `<name>.ignored.txt`: 그 가운데 `deploy/trivyignore.yaml`이 받아들인 것과 그 이유

그리고 `summary.txt`(대상마다 한 줄과 합계), `trivy-version.txt`(Trivy 판과 취약점 DB의 날짜)를 쓴다.

종료 코드: 0 모두 점검했고 고칠 수 있는 HIGH·CRITICAL 없음, 1 하나 이상 있음, 2 인자가 틀렸거나 출력 디렉터리가 비어 있지 않음(아무것도 돌지 않음), 3 DB를 받지 못했거나 대상 하나를 점검하지 못함, 4 `deploy/trivyignore.yaml`을 거절함(읽지 못하거나, 항목에 이유나 기한이 없음), 5 그 파일의 항목 기한이 지났음.

- Docker를 쓸 수 있는 사용자로 돌리고, 네트워크가 필요하다(Trivy의 DB와 이미지 레지스트리). 저장소의 내용, 비밀값, 레지스트리 로그인은 밖으로 나가지 않는다. 스캐너는 Docker 소켓을 받지 않고 이미지를 레지스트리에서 digest로 읽는다.
- 2026-11-30 이 PC에서 빈 캐시로 약 14.5분 걸렸다. vLLM 이미지 하나가 약 11.5분이었고 19GB 넘게 받았다.
- DB와 스캔 캐시는 `OPENIT_RELEASE_CHECK_CACHE`(기본 `~/.cache/openit-release-check`, `XDG_CACHE_HOME`이 있으면 그 아래)에 쌓인다. 약 3.3GB이고 새 이미지 digest마다 커진다. 언제든 그 디렉터리를 지워도 된다. 캐시 하나에 점검은 한 번에 하나만 돌린다. 스크립트가 막아 주지 않는다.
- 앱 이미지 자체는 점검하지 않는다. 그 내용은 고정한 python 이미지, `uv.lock`의 실행 의존성, `package-lock.json`으로 빌드한 화면이다. 빌드 단계의 `uv`와 빌드 백엔드 `uv_build`는 점검 대상이 아니다.
- Trivy 이미지의 서명은 cosign으로 확인하지 않았다.

### 3.1 판정과 기한

`<name>.fixable.txt`의 줄마다 셋 가운데 하나를 정한다.

1. **고친다.** 고친 판이 든 새 이미지 태그나 digest가 있으면 고정 값을 바꾸고(`compose.yaml`이나 `Dockerfile`, 그리고 `docs/research/compose-bundle.md` §2에 날짜와 함께), 시험을 다시 돌린다. 잠금 파일의 패키지면 의존성을 올린다.
2. **받아들인다.** 이 설치에서 닿지 않거나 아직 고친 이미지가 없으면, 출시하는 사람이 `deploy/trivyignore.yaml`에 항목을 적고 커밋한다. 형식은 그 파일의 머리말에 있다.
   - `statement`: 받아들이는 이유, 누가, 언제. 실제 문장으로 쓴다. 점검은 빈 값과 여러 줄 값을 거절하지만, `null`이나 `~`, 공백만 있는 값은 거절하지 못한다.
   - `expired_at`: 처음 발견한 날부터 CRITICAL은 15일, HIGH는 30일 안. 그날(UTC 00:00)부터 Trivy가 그 항목을 쓰지 않고, 점검은 코드 5로 실패한다. 고치거나 다시 정할 때까지 그렇다.
   - 기한이 지난 항목을 다시 받아들이는 것은 새 판정이다. `statement`를 새로 쓴다: 새 이유, 고칠 때까지 위험을 줄이는 방법, 누가 언제 정했는지. `expired_at`은 다시 정한 날부터 같은 한도(CRITICAL 15일, HIGH 30일) 안으로 둔다. 날짜만 늦추지 않는다(7단계 3부의 판단, 사용자 결정 아님).
   - 고친 판으로 바꿔 그 취약점이 더 나오지 않으면 그 항목을 지운다. 남겨 두면, `paths`나 `purls`로 좁히지 않은 항목은 같은 ID가 다른 대상에서 새로 나와도 받아들인다.
3. **출시하지 않는다.** 위 둘이 안 되면.

**항목의 뼈대.** `<name>.fixable.txt`에서 받아들일 항목의 뼈대를 만든다. ID마다 항목 하나를 쓰고, 그 ID의 줄(심각도, 패키지, 판, 고친 판, 파일)을 그 위에 주석으로 남긴다. `statement`와 `expired_at`은 비어 있어서, 출시하는 사람이 채우기 전에는 점검이 그 파일을 거절한다(코드 4). 출력을 `deploy/trivyignore.yaml`의 `vulnerabilities:` 아래(`[]` 대신)에 붙이고, 받아들이지 않을 항목은 지우고, 남은 항목을 채운다. 좁히려면 주석의 파일을 `paths`로 적는다.

```
f=<output dir>/<name>.fixable.txt
awk 'NR == FNR { c[$2] = c[$2] "  # " $0 "\n"; next } !seen[$2]++ { printf "%s  - id: %s\n    statement: \"\"\n    expired_at:\n", c[$2], $2 }' "$f" "$f"
```

이 명령은 `tests/deploy/test_release_check.py`가 가짜 Trivy의 출력으로 돌려 본다. 채우지 않은 뼈대는 점검이 거절하고, 채운 항목은 받아들인다.

| 심각도 | 고칠 기한(처음 발견한 날부터) | 점검 |
|---|---|---|
| CRITICAL | 15일 | 고친 판이 있으면 실패 |
| HIGH | 30일 | 고친 판이 있으면 실패 |
| MEDIUM | 90일 | 실패하지 않는다. 전체 보고(`<name>.json`)에서 본다 |
| LOW | 180일, 또는 그 전에 오는 정기 갱신 | 실패하지 않는다. 전체 보고에서 본다 |

"처음 발견한 날"은 운영자가 그 항목을 처음 본 날, 곧 그 항목이 처음 나온 점검의 날이다. 취약점이 공개된 날이 아니다. 그보다 먼저 공개된 항목은 실제로 노출된 기간이 이 기한이 세는 것보다 길다.

**정기 점검(7단계 3부의 판단, 2026-11-30, 사용자 결정 아님).** 적어도 한 달에 한 번, 그리고 고정한 구성 요소를 가리키는 보안 권고가 나오면, 운영자는 모든 고정 값(`compose.yaml`과 `Dockerfile`의 이미지 판과 digest)과 두 잠금 파일에 새 판이 있는지 보고 `deploy/release-check.sh`를 돌린다. 나온 것은 위 기한을 따른다. 출시 사이에 새로 알려진 취약점과, 취약점이 없어도 낡아 가는 판을 이것으로 잡는다. 이 절차는 시험하지 않았다.

MEDIUM과 LOW는 점검이 막지 않으므로, 출시하는 사람이 전체 보고에서 기한을 넘긴 것이 없는지 본다. `deploy/trivyignore.yaml`은 점검이 막는 HIGH와 CRITICAL만 받아들이므로, 그 머리말에는 두 기한만 있다.

고친 판이 없는 취약점(`affected`, `fix_deferred` 등)은 점검이 세지 않는다. 전체 보고에는 있다.

Trivy의 YAML 무시 파일 형식은 Trivy 문서에서 실험 기능이다. Trivy 고정 판을 올릴 때 받아들인 항목이 같게 동작하는지 다시 확인한다. 기한 날의 경계는 시험하지 않았다.

### 3.2 첫 판정 거리(2026-11-30)

첫 점검은 코드 1로 끝났다. 커밋한 무시 파일은 비어 있다. 그날 모든 고정 값은 그 태그의 최신 digest였으므로, 고정 값을 바꿔 고칠 수 있는 것은 없었다. 다음 출시나 정기 점검 때 이 목록부터 판정한다. 기한은 그날, 곧 운영자가 이 항목들을 처음 본 첫 점검의 날(2026-11-30)부터 센다. CRITICAL은 2026-12-15, HIGH는 2026-12-30까지다. 여러 항목은 그보다 먼저 공개되었다(예: ID가 2025년인 CVE-2025-68121, CVE-2025-68973, CVE-2025-47273). 그래서 실제로 노출된 기간은 이 기한이 세는 것보다 길다.

| 대상 | 고칠 수 있는 HIGH·CRITICAL | 무엇 |
|---|---|---|
| `uv.lock`(105개, 개발 포함) | 0 | 알려진 취약점 없음 |
| `web/package-lock.json`(296개, 개발 포함) | 0 | 알려진 취약점 없음 |
| `postgres:18.7-trixie` | 28 | `/usr/local/bin/gosu` 안의 Go stdlib 1.24.6: 26(CRITICAL 1, CVE-2025-68121). `zstd`, `libzstd1`: 각 1(CVE-2026-124851) |
| `quay.io/keycloak/keycloak:26.8.2` | 1 | guava 33.6.0-jre CVE-2026-102554(33.7.2에서 고침) |
| `vllm/vllm-openai:v0.34.0` | 154 | `linux-libc-dev`(커널 헤더) 137, gnupg 묶음 10(CVE-2025-68973), `openssl`·`libssl3t64` 각 2, `apt`·`libapt-pkg6.0t64` 각 1, `setuptools` 70.3.0 1 |
| `adorsys/keycloak-config-cli:6.6.0-26.8.1` | 0 | |
| `nginx:1.30.8-alpine-slim` | 0 | |
| `node:24.22.3-trixie-slim`(빌드 단계만) | 7 | 이미지에 든 npm의 `undici` 4, `brace-expansion` 2(Dockerfile이 그 npm을 npm 11.19.1로 바꾼다), `libzstd1` 1 |
| `python:3.12.16-slim-trixie` | 1 | `libzstd1` CVE-2026-124851 |

## 4. 비밀값 교체(ASVS 11.1.1, 점검표 부록 G)

비밀값은 1년마다, 그리고 새었다고 의심되면 바로 바꾼다. 새 값은 설치 문서 4.3절처럼 만든다. 이 절의 절차는 시험하지 않았다.

**첫 시작에만 들어가는 것.** 아래 넷은 `.env`만 바꾸면 다음 갱신이 실패한다. 먼저 PostgreSQL이나 Keycloak에서 바꾸고, 그다음 `.env`를 고치고, 바로 갱신 명령을 실행한다. 둘 사이에는 새 연결이 실패한다.

- `OPENIT_APP_DB_PASSWORD`(계정 `openit`), `OPENIT_KEYCLOAK_DB_PASSWORD`(계정 `keycloak`), `OPENIT_POSTGRES_PASSWORD`(계정 `postgres`, 백업 서비스도 쓴다). psql의 `\password`는 새 값을 두 번 묻고, 명령줄과 셸 기록에 남기지 않는다.

  ```
  docker compose exec postgres psql -U postgres
  postgres=# \password openit
  postgres=# \q
  ```

- `OPENIT_KEYCLOAK_CONFIG_SECRET`(master realm의 client `openit-config`). `.env`에 옛 값이 있는 동안, 그 client 스스로 새 비밀을 만들게 한다. 새 값이 출력되면 `.env`에 넣는다.

  ```
  docker compose run --rm --no-deps --entrypoint /bin/bash keycloak-master
  # 컨테이너 안에서
  kc=/opt/keycloak/bin/kcadm.sh
  $kc config credentials --server http://keycloak:8080 --realm master --client openit-config
  id=$($kc get clients -r master -q clientId=openit-config --fields id --format csv --noquotes)
  $kc create clients/$id/client-secret -r master -o --fields value
  exit
  ```

  새 비밀은 화면과 이 `run --rm` 컨테이너의 로그에 나온다. 기본 로그 드라이버(`local`)에서는 컨테이너가 끝날 때 그 로그도 지워진다. 그래서 `keycloak-master`의 로그 드라이버는 바꾸지 않는다(설치 문서 11절).

  틀린 비밀로 갱신하면 config-cli가 2분쯤 다시 시도한 뒤 실패하고, 앱이 시작하지 않는다. 프록시도 앱을 기다리므로 8443이 함께 닫힌다. 그때는 7절의 명령으로 프록시만 띄운다.

  바꾸기 전에 만든 회차에는 옛 값이 들어 있다. Keycloak 덤프에 client `openit-config`의 비밀이 든다. 그런 회차로 복원하려면 먼저 `.env`에 옛 값을 넣는다. 새 값인 채로 복원하면 두 DB는 되살아나지만, 마지막의 갱신 명령에서 `keycloak-config`와 `keycloak-master`가 로그인하지 못해 복원이 종료 코드 7로 끝난다. 그때는 `.env`에 옛 값을 넣고 복원이 알려 준 명령을 실행한다. 새 값이 필요하면 그 뒤에 이 항목대로 다시 바꾼다. 그래서 옛 값은 바꾸기 전의 회차가 남아 있는 동안(서버 밖 사본 포함) 옛 `.env`와 함께 보관한다(2.1절).

**갱신 명령으로 들어가는 것.** `.env`를 고치고 갱신 명령을 실행한다.

- `OPENIT_WEB_CLIENT_SECRET`, `OPENIT_BACKEND_CLIENT_SECRET`: realm 파일에서 자리표시자이므로 config-cli가 다시 적용할 때 Keycloak에도 새 값을 넣는다. 두 번째 적용에서 client secret을 바꾸는 것은 시험하지 않았다. 갱신 뒤에 웹 로그인과 `docker compose exec app openit-admin keys sweep`(backend client를 쓴다)이 되는지 본다.
- `OPENIT_SESSION_SECRET`: 진행 중이던 로그인은 실패하고, 다시 시작하면 된다.
- `OPENIT_VLLM_API_KEY`: 모델 서버와 앱이 함께 바뀐다. 모델 서버가 다시 뜬다.

**그 밖.**

- `OPENIT_HF_TOKEN`: Hugging Face에서 옛 토큰을 폐기하고 새 토큰을 넣는다. 가중치를 받을 때만 쓰인다.
- TLS 키: certbot의 인증서면 `sudo certbot renew --force-renewal --cert-name <이름>`으로 새 키의 인증서를 받는다. `<이름>`은 인증서 이름(보통 첫 `-d` 이름, `sudo certbot certificates`의 `Certificate Name`)이다. `--cert-name` 없이는 이 서버의 모든 인증서를 다시 받는다. hook이 바꿔 넣고 프록시에 다시 읽게 한다. 다른 곳의 인증서면 새 인증서와 키를 받아 1.1절의 "다른 곳의 인증서로 바꾼다"대로 넣는다. 키가 샜으면 옛 인증서를 발급 기관에서 폐기한다(시험하지 않음).

**client 변경 확인.** `openit-backend`의 비밀이 새면 아무 client나 고칠 수 있다(ADR 0010 남은 위험 3). 교체 때와 의심될 때 openit realm의 관리 이벤트에서 client 변경을 본다. 관리자 그룹에는 이벤트를 볼 권한이 없으므로 kcadm으로 본다(시험하지 않음). 앱이 키를 발급할 때마다 `openit-backend`가 `key-` client를 만드는 기록은 정상이다. `openit-web`, `openit-backend`, `security-admin-console`, `admin-cli`가 바뀐 기록을 찾는다.

```
docker compose run --rm --no-deps --entrypoint /bin/bash keycloak-master
# 컨테이너 안에서
kc=/opt/keycloak/bin/kcadm.sh
$kc config credentials --server http://keycloak:8080 --realm master --client openit-config
$kc get admin-events -r openit -q resourceTypes=CLIENT
exit
```

## 5. 계정 사고와 API 키(ADR 0010, Q86, Q87 항목 19)

### 5.1 침해된 계정

이 순서대로 한다. 명령이 순서를 강제하지 않는다.

1. 관리 화면에서 그 사용자의 `patient` 역할을 뺀다. 새 키 발급이 막힌다. 키 폐기 명령은 앱과 다른 프로세스라 앱의 잠금을 함께 쓰지 않으므로, 이 단계가 그 틈을 막는다.
2. 그 사용자의 API 키를 모두 지운다. ID는 관리 화면의 그 사용자 페이지에 있는 사용자 ID다.

   ```
   docker compose exec app openit-admin keys revoke --owner <사용자 ID>
   ```

   종료 코드: 0 폐기함, 1 그 주인의 키 없음, 2 설정 오류, 3 Keycloak 실패(남은 키 수를 알린다. 다시 실행한다).
3. 그 사용자의 Sessions에서 "Logout all sessions"를 한다. 관리 API로는 `POST /admin/realms/openit/users/{id}/logout`이고, kcadm으로는 `$kc create users/<사용자 ID>/logout -r openit`이다(4절의 kcadm 셸에서, 시험하지 않음).
4. 비밀번호를 다시 설정한다(아래 임시 비밀번호).
5. 다시 승인한다(`patient` 역할).

역할을 빼거나 계정을 끄는 것은 키를 잠시 막을 뿐이다. 다시 승인하거나 켜면 같은 비밀값이 그대로 다시 통한다. 비밀번호를 다시 설정해도 키는 자동으로 폐기되지 않는다(Q86). Keycloak의 `key-<uuid>` client에는 주인이 적혀 있지 않다.

환자가 먼저 자기 키를 폐기할 수도 있다. 그것은 환자가 승인되고 켜져 있는 동안만 되므로, 1단계 전이어야 한다. 남은 키 행은 아무것도 열지 않지만, 환자의 목록에 남아 다섯 개 한도에 셈한다.

### 5.2 계정을 끈 뒤

계정을 끄면 바로 거절되지만 SSO 세션은 남는다. 다시 켜면 그 세션이 되살아난다(ASVS 7.4.2). 끈 다음에는 그 사용자의 Sessions에서 "Logout all sessions"를 한다. 다시 켜거나 승인하기 전에도 한다.

### 5.3 임시 비밀번호와 OTP 분실(Q42, Q85, ASVS 6.4.4)

- 임시 비밀번호는 무작위 값으로 만들고, 본인에게 직접 건네며, "Temporary"를 켠다. 다음 로그인 때 바꾸게 된다. 관리자가 비밀번호를 바꾼 기록은 관리 이벤트에 기한 없이 남는다.
- OTP를 잃은 사람의 OTP를 지우기 전에, 그 사람이 계정 주인인지 확인한다. 가입 때 받는 것은 아이디와 비밀번호뿐이므로, 설치처가 정한 방법(예: 기관 창구에서 직접)으로 확인한다. 확인한 뒤 관리 화면의 Credentials에서 OTP를 지우고, Logout all sessions를 한다.

### 5.4 API 키 사용자에게 알릴 것

키는 환자가 웹의 키 화면에서 만든다. 웹 로그인 뒤 `OPENIT_API_KEY_ISSUE_MAX_SESSION_MINUTES`(기본 10분) 안에만 만들 수 있고, 환자당 다섯 개까지다. 키의 client ID와 secret으로 접근 토큰을 받고, 그 토큰으로 `/api/v1`을 부른다. 토큰은 5분짜리라 길게 쓰면 다시 받는다.

secret과 토큰은 명령줄에 쓰지 않는다. 명령줄은 셸 기록과 프로세스 목록에 남는다. 아래처럼 secret은 curl이 묻게 하고, 토큰은 주인만 읽는 파일에 둔다(이대로 돌려 보지는 않았다).

```
umask 077
# secret은 curl이 묻는다. 묻지 않고 쓰려면 주인만 읽는 netrc 파일
# (machine <OPENIT_AUTH_DOMAIN> login <client ID> password <secret>)을 두고 -u 대신 --netrc-file <파일>
curl -s -u '<client ID>' -d grant_type=client_credentials \
  https://<OPENIT_AUTH_DOMAIN>/realms/openit/protocol/openid-connect/token > token.json
python3 -I -c 'import json,sys; print("Authorization: Bearer " + json.load(sys.stdin)["access_token"])' \
  < token.json > bearer.header
curl -s -H @bearer.header https://<OPENIT_DOMAIN>/api/v1/sessions
rm -f token.json bearer.header
```

API의 모양은 `web/openapi.json`에 있다. 토큰 주소는 `on`일 때 주소별 제한을 받는다.

## 6. 관리자

### 6.1 관리자는 새 전용 계정이다(ASVS 6.3.4, Q87 항목 16)

첫 관리자(설치 문서 6절)부터 모두 그렇다.

- 관리자마다 새 계정을 만들고, 첫 로그인 전에 `openit-admins`에 넣는다.
- 환자 계정이나 로그인한 적 있는 계정에 관리자 권한을 주지 않는다. 관리자이면서 환자인 사람은 계정이 둘이다.
- 관리 화면은 전용 브라우저 프로필에서 쓴다.

이유: 관리 화면은 SSO 세션을 쓰지 않는 전용 로그인 흐름이라 열 때마다 비밀번호와 OTP를 묻는다. 그러나 권한을 받기 **전에** 관리 화면에 비밀번호만으로 로그인해 받은 토큰은, 권한을 받은 뒤 OTP 없이 관리 권한으로 통한다(26.8.2 실측). 그 창은 세션 수명(비활동 30분, 최대 12시간)까지다.

이미 있던 계정에 관리자 권한을 준 일이 있으면, 바로 그 사용자의 Sessions에서 "Logout all sessions"를 한다.

### 6.2 다음 관리자

관리자가 openit 관리 화면에서 만든다. `first-admin.sh`는 `openit-admins`에 누가 있으면(꺼진 계정 포함) 거절한다.

1. Users에서 새 사용자를 만들고, 첫 로그인 전에 그룹 `openit-admins`에 넣는다.
2. 임시 비밀번호를 건다(5.3절).
3. 그 사람이 첫 로그인에서 비밀번호를 바꾸고 OTP를 설정한다. `openit-admins`의 사용자에게는 OTP가 필수다(Q83).

### 6.3 사람 master 관리자(Q94, ASVS 6.3.2)

평소 master realm에는 사람 관리자가 없다. 고칠 일이 있을 때만 만들고, 다 쓰면 지운다. 이 계정에는 OTP가 없다. master에 걸린 로그인 잠금(설치 문서 7절)이 무차별 대입을 늦출 뿐이다. 이 절차는 시험하지 않았다.

`kc.sh bootstrap-admin user`는 Keycloak이 멈춘 상태에서 서버와 같은 설정(데이터베이스)으로 돌려야 한다(Keycloak 문서). 비밀번호는 명령줄이 아니라 환경 변수로 준다. 그동안 로그인이 멈춘다.

```
docker compose stop keycloak
read -rs TMP_ADMIN_PASSWORD && export TMP_ADMIN_PASSWORD   # 화면에 보이지 않게 입력
docker compose run --rm --no-deps -e TMP_ADMIN_PASSWORD keycloak \
  bootstrap-admin user --username <임시 아이디> --password:env TMP_ADMIN_PASSWORD
unset TMP_ADMIN_PASSWORD
docker compose start keycloak
```

비밀번호는 15자 이상의 무작위 값으로 한다. `keycloak` 서비스의 시작 스크립트는 받은 인자를 그대로 `kc.sh`에 넘긴다.

쓰는 곳은 서버 자신의 8443뿐이다: `https://<OPENIT_AUTH_DOMAIN>:8443/admin/master/console/`(설치 문서 7절). 다 쓰면 master realm의 Users에서 그 계정을 지운다. 관리 화면에서 지우기 어려우면 kcadm으로 지운다.

```
docker compose run --rm --no-deps --entrypoint /bin/bash keycloak-master
# 컨테이너 안에서
kc=/opt/keycloak/bin/kcadm.sh
$kc config credentials --server http://keycloak:8080 --realm master --client openit-config
$kc delete users/$($kc get users -r master -q exact=true -q username=<임시 아이디> --fields id --format csv --noquotes) -r master
exit
```

## 7. 앱이나 일회성 서비스가 실패했을 때

프록시는 건강한 앱을 기다린다. 앱이나 그 앞의 일회성 서비스(`db-upgrade`, `keycloak-config`, `keycloak-master`)가 실패하면 프록시가 뜨지 않고, 서버 자신의 8443(고치는 데 필요한 master 관리 화면)도 함께 닫힌다. 프록시만 띄운다.

```
docker compose up -d --no-deps proxy
```

이 명령으로 앱 없이 프록시가 뜨는 것은 시험하지 않았다. 프록시가 앱의 주소를 찾지 못해 시작하지 못하면, 앱 컨테이너가 있는지(`docker compose ps --all app`) 먼저 본다.

이유는 `docker compose logs <서비스>`로 본다. 고친 뒤 갱신 명령을 실행한다.

앱 로그에 `suggestions.yaml in the questionnaire folder breaks its contract`가 있으면 추천 응답 파일(`questionnaires/national-health-screening/suggestions.yaml`)이 문진표와 맞지 않는 것이다. 로그는 파일만 대고 문항은 대지 않는다. 어느 문항인지는 개발 쪽에서 `uv run pytest -q tests/questionnaires/test_national_health_screening_suggestions.py`로 본다. 급하면 그 파일을 지운 판으로 갱신 명령을 실행한다. 파일은 앱 이미지에 들어가므로 갱신 명령이 있어야 바뀐다. 추천 칩만 사라지고 문진은 그대로다(ADR 0020).

앱이 멈췄거나 다시 만들어지는 동안, 프록시를 지나는 요청은 nginx의 연결 대기 60초를 기다린 뒤 504를 받는다.

비밀번호 목록은 Keycloak이 시작할 때만 확인한다. Keycloak이 도는 동안 목록 파일이 비면, 다음 재시작 때에야 Keycloak이 시작하지 않는 것으로 드러난다.

## 8. 모델 가중치의 새 판

`OPENIT_HF_REVISION`을 새 커밋 해시로 바꾸고 갱신 명령을 실행한다. `models-fetch`가 그 판을 볼륨에 받아 폴더를 바꾼다. 받는 동안 옛 판과 새 판이 함께 디스크에 있어야 한다. `OPENIT_MODELS_DIR`를 쓰면 그 디렉터리의 두 폴더를 바꾸고 갱신 명령을 실행한다.

받기가 실패하면 두 모델 서버는 `up`이 성공할 때까지 `Created`에 머문다. 나머지는 계속 돌고, 문진 턴만 실패한다. 옛 가중치는 볼륨에 남아 있으므로, 옛 해시로 되돌리고 갱신 명령을 다시 실행한다(다시 받지 않는다). 이유는 `docker compose logs models-fetch`에 한 줄로 남고, 토큰은 가린다.

폴더 이름(`OPENIT_A_MODEL_FOLDER`, `OPENIT_B_MODEL_FOLDER`)을 바꾸면 옛 이름의 폴더는 지워지지 않는다. 볼륨의 크기는 `docker system df -v`로 본다.

## 9. 묶음 멈추기

`docker compose stop`과 `down`은 모델 서버를 먼저 멈춘다(모델 서버가 `models-fetch`를, 그것이 프록시를 기다리기 때문이다). 그래서 진행 중이던 턴은 모델 서버에서 실패한다. 턴이 끝나게 하려면 프록시를 먼저 멈추고, 그다음 나머지를 멈춘다. nginx는 SIGQUIT를 받고 열린 연결이 `OPENIT_STOP_GRACE_PERIOD` 안에 끝나게 한다. 이 순서는 시험하지 않았다.

```
docker compose stop proxy
docker compose stop
```

## 10. 로그

로그마다 무엇이 들어 있고 얼마나 남는지는 ASVS 점검표 부록 K(`docs/security/asvs-5-l2.md`)에 있다. 요점:

- 모든 서비스가 Docker `local` 드라이버(컨테이너마다 10MB × 5개)를 쓴다. 갱신은 모든 컨테이너를 새로 만들어 그 전의 로그를 지운다. 서버 밖 사본과 로그 처리기는 운영자의 일이다(설치 문서 11절). 로그를 읽는 사람은 Docker를 쓸 수 있는 사람이고, 그것은 운영자로 한정한다(ASVS 16.4.2).
- 앱: JSON 한 줄. 시각, 수준, 사건, `session_id`, `turn_seq`, `request_id`, `error_kind`만 남는다. 접근 로그는 없다.
- Keycloak 서버 로그: 시작과 오류뿐이다. 두 realm 모두 이벤트 리스너가 없어 실패한 로그인도 줄을 남기지 않는다. 로그인 이벤트(아이디와 주소 포함)는 Keycloak DB에 180일 저장된다. 관리 화면에서 리스너 `jboss-logging`을 더하면 다음 갱신까지 실패 로그인이 아이디, 주소와 함께 WARN 줄로 남는다.
- 프록시: 접근 로그는 없고 `warn` 이상의 오류 줄만 있다. 위쪽에 닿지 못함(502, 504), 너무 큰 본문(413, 본문 한도 64KB) 같은 줄에는 접속 주소, 질의 문자열을 포함한 요청 줄, 호스트, referrer가 든다. 앱의 `/auth/callback`이 502를 받으면 그 줄에 OIDC `code`와 `state`가 든다(`code`는 한 번만 쓰이고 60초 안에 끝난다). 길이가 분명하지 않은 요청(`Content-Length`와 `Transfer-Encoding`이 함께 옴 등)은 프록시가 400이나 501로 직접 거절한다(`tests/deploy/test_proxy.py`).
- 모델 오류 기록(환자 말 포함)은 로그가 아니라 앱 DB에 180일(`OPENIT_MODEL_ERROR_RETENTION_DAYS`) 있다. 운영자만 본다.

  ```
  docker compose exec app openit-admin errors list --since 2026-11-30
  docker compose exec app openit-admin errors show <id>
  docker compose exec app openit-admin errors delete <id>
  docker compose exec app openit-admin errors purge
  ```

  `errors delete <id>`는 기록 하나를, `errors delete --session <세션 ID>`는 한 문진의 기록을 모두 지운다. `errors purge`는 보존 기한(`OPENIT_MODEL_ERROR_RETENTION_DAYS`)이 지난 기록을 지운다. 지운 기록은 되살릴 수 없다(백업 회차에는 남아 있다).

**지켜볼 정리 작업 사건.** 앱은 시작할 때와 매일 정리 작업을 돌린다.

```
docker compose logs app | grep cleanup:
```

- `cleanup:rowless_clients`: 행 없는 key client를 지우지 않고 남겼다. `openit-admin keys sweep`으로 보고 2.3절의 방법대로 판단한다.
- `cleanup:idp_unavailable`, `cleanup:all_owners_missing`: 그 회차는 행도 client도 아무것도 지우지 않았다. 주인 확인이 늘 실패하면 정리 전체가 멈춘다. 지워진 환자의 행만 둘 이상 남은 경우도 그렇다. client가 이미 없는 지워진 환자의 행은 정리 작업이 지우지 않는다.

## 11. 시험하지 않은 것

이 묶음과 이 문서에서 시험하지 않은 것이다. 확인된 것처럼 기대지 않는다.

설치와 운영 절차:

- 실제 24GB GPU 한 장에서의 기동과 그 KV 캐시(48GB 카드에서 비율로 흉내 냈다). GPU가 없을 때의 시작.
- Compose 2.40.3, v5.7.1과 Engine 28.5.1, 29.9.3 밖의 판.
- 실제 서버의 80, 443, 8443(시험은 loopback의 빈 포트에 게시했다)과, 실제 리눅스 서버에서 바깥 기기들로 본 주소별 제한 `on`.
- 시험 설치의 두 `.localhost` 이름(설치 문서 4.1절)을 서버의 실제 브라우저로 여는 것. 묶음 시험은 이름을 TLS와 `Host`에 실어 loopback 포트로 보냈다.
- 실제 Let's Encrypt에서의 발급과 갱신, 서버의 certbot이 root로 예약 실행에서 deploy hook을 스스로 부르는 것(설치 문서 2.2절의 "시험한 것": 시험의 certbot은 컨테이너에서 시험 사용자로 돌았고, hook은 시험이 certbot이 넘겨준 값으로 불렀다), `sudo certbot renew --dry-run`, Docker Desktop에서 손으로 하는 갱신, DNS-01, 중계 서버(설치 문서 2.3절)를 지나는 HTTP-01 확인, 다른 곳의 인증서로 바꾸는 명령(1.1절).
- 앱이 실패한 채로 `up -d --no-deps proxy`로 프록시만 띄우는 것(7절).
- 갱신 되돌리기(1절).
- 실제로 25시간이 지나 바뀌는 백업 서비스의 건강 상태(시계를 앞당겨 확인했다), `docker compose stop`으로 멈춘 회차, 서버를 끈 채 넘긴 백업 시각과 절전에서 깨어난 뒤의 회차, 디스크 확인과 찰 때의 정리(2.1절).
- 서버 밖 사본에서 되살리기와 새 서버로 옮기기(2.4절), 비밀을 바꾸기 전 회차의 복원(4절).
- API 키 사용자용 curl 명령(5.4절)을 적힌 그대로 돌리는 것. 토큰을 받는 흐름 자체는 실모델 문진에서 썼다.
- `keycloak-master` 일회성 서비스가 실패하는 경우.
- 비밀값 교체(4절), 사람 master 관리자(6.3절), 관리 이벤트 확인, kcadm으로 하는 key client 목록.
- 운영 비밀번호 목록 만들기와 거짓 거절 확인(설치 문서 9절), 바꾼 목록을 Keycloak이 시작 없이 다시 읽는지.
- NTP(설치 문서 8절), Prometheus 붙이기(설치 문서 10절), 로그 드라이버 바꾸기(설치 문서 11절).
- 프록시를 먼저 멈춰 턴을 끝내는 순서(9절).
- 갱신 뒤에 SSO 세션이 살아 있는 상태로 관리 화면을 여는 것.
- 두 번째 realm 적용에서 client secret이 바뀌는 것.
- 복원 중 Ctrl-C. `COMPOSE_PROFILES`, `DOCKER_HOST`, `DOCKER_CONTEXT`가 있을 때의 복원.
- 출시 점검 항목의 기한 날 경계, Trivy 이미지의 cosign 서명.
- 한 달에 한 번 이상의 정기 점검(3.1절)을 실제로 돌리는 것, 기한이 지난 항목을 다시 정하는 것(3.1절).
- 두 사람이 동시에 실행한 `first-admin.sh`.

요청과 화면:

- 클라이언트가 끊은 것이 nginx를 지나 앱에 닿는지.
- Keycloak `/resources/`에 폴더를 요청하는 경우.
- 화면 CSP 아래에서 브라우저로 돌려 보지 않은 Keycloak 화면: 보안 키(webauthn), 자격 증명 삭제 확인, 프로필 확인, 페이지 만료, 계정 화면에서 시작한 비밀번호나 OTP 변경, OTP가 둘 이상인 OTP 화면.
- 제어 문자 규칙은 디코딩한 경로만 본다. 한국어 시험 가운데 질의 문자열만 있는 3건은 그 규칙을 지나지 않는다.
- 실제 Firefox로 문진 하나를 여는 것. Playwright의 Firefox는 그 화면에서 axe와 함께 멈췄다. 출시 전에 실제 Firefox로 문진을 시작해 몇 문항 답해 본다.

실제 모델:

- 문진 하나 전체에 대한 vLLM 로그 확인(실모델 시험의 말과 그 뒤의 시작 한 번만 확인했다. 요청마다 접근 로그 한 줄이었다).
- 꺼진 문항에 저장된 답이 이후 대화에 끼어드는지(R12, Q79).
- 둘 이상의 환자가 동시에 쓰는 경우의 대기와 지연.

시험 자체에 관한 것(설치에는 영향이 없다):

- 시험용 컨테이너(postgres, playwright, ryuk)는 모든 인터페이스에 게시한다.
- `tests/deploy/test_compose_static.py`는 통합 표시가 없어 기본 시험에서만 돈다.
