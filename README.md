# openit

직접 운영하는(self-hosted) 건강검진 문진 서비스. 환자가 상담원(미세 조정한 모델 두 개, vLLM)과 대화하면 문진표가 채워진다.

자세한 설치와 운영은 `docs/operations/install.md`(설치)와 `docs/operations/runbook.md`(운영 절차)에 있다. 아래는 빠른 시작이다.

## 서버 열기(운영)

**준비물**
- 리눅스 서버. 다음이 있어야 한다.
  - Docker Engine 28 이상과 Compose
  - NVIDIA 드라이버와 NVIDIA Container Toolkit
  - 24GB 이상 GPU 한 장
  - 작업 계정이 `docker` 그룹에 들어 있어야 한다.
- 이름 두 개: 서비스(예: `openit.example.org`)와 로그인 서버(예: `auth.openit.example.org`). 둘 다 서버의 IPv4를 가리키는 A 기록이 있어야 한다. 방화벽에서 80과 443을 연다(열 수 없으면 설치 안내 2.3절).
- certbot: `sudo snap install --classic certbot`
- 모델 가중치가 있는 비공개 Hugging Face 저장소(`Sdabin1209/OpenitModel`)를 읽을 수 있는 토큰
- 운영용 금지 비밀번호 목록 파일(설치 안내 9절)

**순서**

```
umask 022 && git clone <저장소 주소> openit && cd openit
sudo install -d -m 700 /srv/openit-backups

# HF 토큰을 파일로(화면과 명령 기록에 남지 않게)
umask 077; read -rs T; printf '%s\n' "$T" > ~/hf-token; unset T; umask 022

# 설정 파일 .env를 만든다(비밀값은 자동 생성, 임시 인증서도 만든다)
deploy/new-env.sh prod --domain openit.example.org --auth-domain auth.openit.example.org \
  --password-list <금지 비밀번호 목록 파일> --address-limits on --backup-dir /srv/openit-backups \
  --hf-repo Sdabin1209/OpenitModel --hf-revision <가중치 커밋 해시 40자리> --hf-token-file ~/hf-token
rm ~/hf-token   # 토큰은 이제 .env(권한 0600)에 들어 있다

docker compose up -d --build --force-recreate   # 처음 몇 분: 이미지와 가중치를 받는다
docker compose ps --all                         # 모두 healthy / Exited (0)인지 본다

# 진짜 인증서: new-env.sh가 마지막에 출력한 줄을 그대로 실행한다
sudo certbot certonly --webroot -w <저장소>/tls-acme -d <서비스 이름> -d <로그인 이름> \
  --deploy-hook <저장소>/deploy/tls-renewed.sh

# 첫 관리자(비밀번호는 한 번만 보인다)
docker compose run --rm --no-deps keycloak-master /opt/openit/first-admin.sh <관리자 아이디>
```

**인증서 다음**
- 관리 화면은 `https://<로그인 이름>/admin/openit/console/`이다. 처음 들어가면 비밀번호와 OTP를 새로 정한다.
- 환자는 `https://<서비스 이름>/`에서 가입하고, 관리자가 승인하면 쓸 수 있다.
- 인증서는 certbot이 알아서 갱신하고, 서비스는 끊기지 않는다.

**갱신:** `git pull` 뒤 `docker compose up -d --build --force-recreate`
**백업:** 매일 자동으로 한다. 지금 한 번 하려면 `docker compose exec backup /opt/openit/backup.sh now`. 되돌리기는 `deploy/restore.sh`(운영 절차서)

## 도메인 없이 서버에서 시험하기

```
deploy/new-env.sh test --address-limits on --backup-dir /srv/openit-backups \
  --hf-repo Sdabin1209/OpenitModel --hf-revision <해시> --hf-token-file ~/hf-token
docker compose up -d --build --force-recreate
```

- 서버 자신의 `127.0.0.1`에만 열리고, 서버의 브라우저에서 `https://openit.localhost/`로 들어간다. 자체 서명 인증서라 경고가 뜬다.
- 다른 컴퓨터에서 들어가는 방법(SSH 포트 넘기기 등)은 쓰는 사람의 몫이다(설치 안내 4.1절).

## 개발

```
uv sync && uv run pytest                 # 서버 시험(Docker·GPU가 필요한 시험은 빠진다)
npm --prefix web ci
npm --prefix web run dev:mock            # 서버 없이 모든 화면(가짜 API), web/README.md
```

명령 전체와 규칙은 `CLAUDE.md`에, 결정 기록은 `docs/adr/`에, 용어는 `GLOSSARY.md`에 있다.
