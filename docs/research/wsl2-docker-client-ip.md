# WSL2와 Docker에서 접속자 주소 보존

조사일: 2026-11-29. `reverse-proxy-choice.md` 6장에서 이 PC(Docker Desktop 4.50.0, WSL2 NAT)는 어느 프록시를 써도 접속자가 모두 Docker 망 게이트웨이로 보인다고 실측했다. 이 글은 어느 구성이 진짜 주소를 보존하는지를 공식 문서와 공식 이슈 추적기로 확인한다. 이번에는 **다른 기기에서 실제로 접속해 시험하지 않았다.** 읽기 전용 확인만 했다.

**확인 표시**
- **[문서]** 공식 문서(Microsoft, Docker, NVIDIA, nginx)에 적힘
- **[이슈]** 공식 저장소의 이슈 논의에서 확인(공식 보증은 아님)
- **[포럼]** Docker 포럼 사용자 보고(공식 아님)
- **[추론]** 문서에 직접 없고 동작 원리에서 이끌어 냄
- **[미확인]** 확인하지 못함

**추가 실측(2026-11-29):** 이 PC(Docker Desktop, WSL2)에 nginx를 `0.0.0.0:18080`으로 띄우고, 다른 기기(Android 휴대폰 Chrome)에서 **Tailscale 주소로** 접속했다(같은 공유기의 LAN 주소로는 시험하지 않았다). nginx가 본 주소는 Docker 망 게이트웨이(`172.16.0.1`)였고, WSL 셸에서 접속했을 때와 같았다. 아래의 "다른 기기에서는 시험하지 않았다"는 Docker Desktop에 대해서는 이 실측으로 바뀐다.

## 1. 결론

- 주소 보존이 **보고된** 구성은 "WSL2 안에 Docker Engine 직접 설치 + `networkingMode=mirrored`"와 "일반 리눅스의 Docker Engine(IPv4)"뿐이다. 앞의 것은 Microsoft나 Docker 공식 문서가 보존을 보증하지 않는다. 사용자 보고뿐이다 [포럼].
- Docker Desktop은 어떤 설정(host 네트워크, mirrored)에서도 보존된다는 공식 근거가 없고, 보존되지 않는다는 사용자 보고가 여럿이다 [포럼].
- WSL2 NAT + `netsh portproxy`는 TCP 중계라서 원래 주소가 사라진다고 보는 것이 맞다 [추론]. 공식 문서에 이 내용은 없다.
- 주소를 숨기는 구성에서 쓸 표준 수단은 PROXY protocol이다. 작은 설치에서는 보통 그만한 값이 없다(4장).

## 2. 질문 1: 접속자 주소가 보존되는가

### (a) Docker Desktop + WSL2

- 공식 네트워킹 문서는 게시한 포트가 기본으로 모든 인터페이스에 열리고(`0.0.0.0`) 방화벽은 `com.docker.backend`로 거를 수 있다고 하지만, 들어오는 접속의 원래 주소가 보존되는지는 말하지 않는다 [문서]. <https://docs.docker.com/desktop/features/networking/>
- 같은 문서는 컨테이너에서 나가는 모든 트래픽이 `com.docker.backend` 프로세스에서 나온다고 적는다 [문서]. 중계 프로세스가 가운데 있다는 뜻이다.
- host 네트워크 드라이버는 Docker Desktop 4.34 이상에서 설정으로 켜는 선택 기능이다. 제한: 컨테이너 프로세스가 호스트 IP에 바인드 못 함, "layer 4에서 동작", Enhanced Container Isolation과 함께 못 씀, 리눅스 컨테이너만 지원 [문서]. <https://docs.docker.com/engine/network/drivers/host/> 주소 보존에 대한 언급은 없다.
- 사용자 보고: 연결이 `192.168.65.1` 같은 게이트웨이에서 온 것으로 보인다. bridge 망도 host 네트워크도 같고, mirrored를 켜도 소용없었다. 한 답변은 "WSL2 유틸리티 VM이 이미 NAT 안에 있어 docker-desktop 안의 엔진이 진짜 주소를 얻을 방법이 없다"고 했다 [포럼]. <https://forums.docker.com/t/services-that-need-to-know-source-ip-host-networking-only/141884>
- 같은 글에 "WSL2 안의 docker-ce + mirrored에서는 되더라"는 보고와 "Windows 쪽에 PROXY protocol 리버스 프록시를 두라"는 제안이 있다 [포럼].
- Docker Desktop 4.26.0이 mirrored 모드를 지원한다는 글이 있으나(Docker 공식 블로그 성격의 dev.to 글), 주소 보존은 다루지 않는다 [문서, 간접]. <https://dev.to/docker/wsl-mirrored-mode-networking-in-docker-desktop-4260-4b86>
- 결론: 보존되지 않는다고 보는 것이 맞다. 이 PC의 실측(게이트웨이로 보임)과 일치한다. 다른 기기 접속은 시험하지 못했다 [미확인].

### (b) WSL2 안의 Docker Engine + mirrored

- Microsoft는 mirrored를 Windows 11 22H2 이상에서 쓰는 새 네트워킹 구조로 설명하고, 이점으로 IPv6, localhost 연결, VPN 호환, 멀티캐스트, "LAN에서 WSL로 직접 연결"을 든다 [문서]. <https://learn.microsoft.com/en-us/windows/wsl/networking>
- 같은 문서의 주의: LAN의 들어오는 접속을 받으려면 Hyper-V 방화벽에서 허용해야 한다(`Set-NetFirewallHyperVVMSetting ... -DefaultInboundAction Allow` 또는 포트별 `New-NetFirewallHyperVRule`) [문서]. 이 PC에서는 설정을 바꾸지 않았다.
- mirrored의 원리상 WSL이 Windows의 네트워크 인터페이스를 거울처럼 가지므로 NAT 중계가 없다 [추론]. 그래서 LAN 접속자의 주소가 Docker 포트 게시(iptables DNAT)까지 그대로 온다고 기대할 수 있다. 이를 확인한 공식 문장은 찾지 못했다 [미확인].
- 이슈 #10494(WSL 2.0, "mirrored에서 Docker가 포트를 전달하지 못함"): 2024-10-14 완료로 닫힘. 원 보고자는 호스트 자신에서는 실패했지만 같은 망의 다른 기기에서는 게시한 포트에 닿았다고 했다. 관리자는 일부 앱이 호스트 이름을 loopback이 아닌 할당 IP로 풀므로 `[experimental] hostAddressLoopback=true`를 써 보라고 했고, Docker 27.3.0 이상에서 재발하면 새 이슈를 열라고 했다. 이후에도 2025~2026년 댓글에 같은 증상 보고가 있다 [이슈]. <https://github.com/microsoft/WSL/issues/10494>
- 이슈 #10683은 #10494의 중복으로 닫힘. Windows 호스트에서 `localhost`로 컨테이너 포트가 안 닿았고 NAT로 되돌리면 해결 [이슈]. <https://github.com/microsoft/WSL/issues/10683>
- 이슈 #11034: LAN에서 WSL로의 접속은 표에서 성공했다. 관리자 설명: 기본으로 WSL은 loopback(127.0.0.1) 트래픽만 Windows 호스트로 보낸다. 호스트의 LAN IP로 접속하려면 `hostAddressLoopback`이 필요하다. 2025-07-10에 비활동으로 자동 종료되었고 확정된 해결은 없다 [이슈]. <https://github.com/microsoft/WSL/issues/11034>
- 접속자 주소 자체가 보존되는지 직접 확인한 공식 글은 없다 [미확인]. 보고는 포럼 사용자의 "docker-ce + mirrored에서는 됐다" 한 건이다 [포럼].

### (c) WSL2 NAT + Windows `netsh portproxy`

- Microsoft가 NAT 모드에서 LAN 접속을 열 때 안내하는 방법이다. `netsh interface portproxy add v4tov4 listenport=… listenaddress=0.0.0.0 connectport=… connectaddress=(wsl hostname -I)`. 문서는 WSL2가 자기 IP를 가진 가상 어댑터를 쓰기 때문에 가상 머신과 같은 절차가 필요하다고 한다 [문서]. <https://learn.microsoft.com/en-us/windows/wsl/networking>
- portproxy의 문법에는 원래 주소를 넘기는 옵션이 없고 `protocol=tcp`만 있다 [문서]. <https://learn.microsoft.com/en-us/windows-server/networking/technologies/netsh/netsh-interface-portproxy> (페이지 뒷부분 일부는 읽지 못함.)
- TCP를 새로 연결해 중계하므로 WSL 쪽에서는 Windows 호스트의 WSL 망 주소(게이트웨이)로 보일 것이다 [추론]. 직접 시험하지 않았다 [미확인].
- 문서의 이 방법은 IPv4 TCP만 다룬다. WSL VM 주소가 재시작마다 바뀌어 규칙을 다시 만들어야 한다는 사용자 보고가 많다 [포럼, 간접].

### (d) 일반 리눅스의 Docker Engine

- 기본 NAT 모드에서 IPv4 접속은 iptables DNAT로 컨테이너에 닿으므로 원래 주소가 보존된다고 알려져 있다 [추론, 널리 알려진 동작]. 이번 조사에서 이를 직접 말하는 공식 문장은 찾지 못했다. Docker 문서는 나가는 접속이 호스트 주소로 가장(masquerade)된다고만 적는다 [문서]. <https://docs.docker.com/engine/network/port-publishing/>
- userland proxy(`docker-proxy`): 공식 포트 게시 문서에서 이 항목은 한 줄뿐이다. "호스트 IPv6 주소의 포트는, 포트 매핑에 호스트 IP가 없고 bridge 망이 IPv4 전용이고 `--userland-proxy=true`(기본)이면 컨테이너의 IPv4 주소로 매핑된다" [문서]. 이 경우 접속자 주소가 어떻게 보이는지는 문서에 없다.
- IPv6: moby 이슈 #44408(2023-05-30 완료)에서 IPv6 접속자의 주소 대신 bridge 게이트웨이 주소가 보인 원인을 기여자가 ip6tables 미사용으로 짚었고, 보고자가 `"ip6tables": true`(당시 `"experimental": true` 필요)로 해결을 확인했다. IPv4 접속자는 처음부터 정상이었다. 대안으로 NAT 없는 전역 라우팅 IPv6 주소가 제안되었다 [이슈]. <https://github.com/moby/moby/issues/44408> Docker 문서의 IPv6 안내는 ip6tables가 기본으로 켜져 있다고 한다 [문서]. <https://docs.docker.com/engine/daemon/ipv6/>
- 그 밖에 Caddy 이슈 #4339(`userland-proxy: false`로도 IPv6 접속자가 게이트웨이로 보임)와 docs 이슈 #17312(IPv6 호스트 + ip6tables 꺼짐이면 주소가 게이트웨이로 바뀜)가 있다. 이번에 두 이슈를 직접 열어 보지는 못했고 검색 요약만 봤다 [미확인]. <https://github.com/caddyserver/caddy/issues/4339>, <https://github.com/docker/docs/issues/17312>
- Docker 28.0.0 릴리스 노트에 `docker-proxy` 갱신과 "userland proxy가 TCP 연결을 받을 수 있던 틈을 막음"이 있다. 주소 보존에 대한 직접 언급은 없다 [문서]. <https://docs.docker.com/engine/release-notes/28/> (이 페이지 끝 8천 자는 읽지 못함.)
- 정리: IPv4만 쓰는 배포면 안전하다고 본다. 이중 스택이면 IPv6로 접속해 프록시 로그를 확인하는 시험이 필요하다. 이 PC의 Docker Engine은 28.5.1이다(로컬 `docker --version`).

## 3. 질문 2: GPU 컨테이너

- NVIDIA CUDA on WSL 사용자 안내: WSL의 Docker는 "최신 NVIDIA Container Toolkit과 함께, Docker CLI 또는 Docker Desktop으로" 지원된다 [문서]. NVIDIA Container Toolkit 쪽에서는 `--gpus all`만 지원하고 GPU 번호 선택은 안 된다 [문서]. Windows용 NVIDIA 드라이버만 설치하고 WSL 안에 리눅스 GPU 드라이버를 설치하면 안 된다 [문서]. <https://docs.nvidia.com/cuda/wsl-user-guide/index.html>
- 이 안내는 mirrored 네트워킹을 언급하지 않는다 [문서]. GPU는 네트워킹 모드와 별개의 가상화 경로(para-virtualization)라서 (b), (c)에서도 같다고 본다 [추론]. mirrored + GPU 조합을 직접 시험한 자료는 못 찾았다 [미확인].
- (a) Docker Desktop: WSL2 백엔드를 켜고 최신 NVIDIA 드라이버와 최신 WSL2 커널(`wsl --update`)이 필요하다. `--gpus` 전달은 Windows의 WSL2 백엔드에서만 된다 [문서]. <https://docs.docker.com/desktop/features/gpu/>
- (b), (c): Docker Engine 쪽은 NVIDIA Container Toolkit 설치 후 `sudo nvidia-ctk runtime configure --runtime=docker`로 `/etc/docker/daemon.json`을 고치고 데몬을 다시 시작한다 [문서]. <https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/install-guide.html> 이 설치 안내는 리눅스 배포판용이고 WSL2를 따로 언급하지 않는다 [문서]. Compose의 GPU 예약(`deploy.resources.reservations.devices`)이 WSL2 위 Engine에서 되는지는 이번에 확인하지 못했다 [미확인].
- (d): 일반 GPU 리눅스는 위 Toolkit 절차 그대로다 [문서].

## 4. 질문 3: mirrored + Docker에 대해 문서가 말하는 제한

- Microsoft: mirrored는 Windows 11 22H2 이상 전용이다. 인바운드 연결에는 Hyper-V 방화벽 설정이 필요하다. 이 모드의 알려진 문제는 WSL 저장소 이슈로 모은다고만 적는다 [문서]. <https://learn.microsoft.com/en-us/windows/wsl/networking>
- `.wslconfig` 문서: `localhostForwarding`은 mirrored에서 무시된다. 실험 설정 `ignoredPorts`(mirrored 전용)는 "Docker Desktop을 위해 WSL이 리눅스에서 53번 포트 바인드를 허용"하는 예를 든다. `hostAddressLoopback`(mirrored 전용, 기본 false)은 호스트에 할당된 IPv4 주소로 컨테이너와 호스트가 서로 접속하게 한다. 모드 값에는 `nat`, `mirrored`, `consomme`(NAT 실패 시 WSL 2.3.25부터 대체되는 모드), `bridged`(2.4.5부터 deprecated)가 있다 [문서]. <https://learn.microsoft.com/en-us/windows/wsl/wsl-config>
- 알려진 문제(이슈): 2장 (b)의 #10494, #10683, #11034. 요약하면 호스트 자신에서 게시 포트 접근이 안 되는 증상이 반복되고, 다른 기기에서는 되는 경우가 있다. 이 증상은 호스트 자신의 접근에 관한 것이라서, 외부 접속자를 받는 이 서비스에는 영향이 작다고 본다 [추론].
- Docker 쪽: Docker Desktop 문서는 mirrored를 언급하지 않았다. Docker Desktop host 네트워크와 mirrored 조합이 안 된다는 포럼 글이 있다 [포럼]. <https://forums.docker.com/t/host-networking-not-working-on-docker-desktop-in-wsl2-with-mirrored-mode/147994> (내용은 직접 열어 보지 못함.)
- Docker Engine을 WSL2 안에 직접 설치하는 구성에 대한 Docker의 공식 지원 문구는 못 찾았다 [미확인]. 일반 리눅스 설치 절차를 따르는 것이다.

## 5. 질문 4: 주소를 숨기는 구성에서 주소를 얻는 표준 방법

- PROXY protocol은 "여러 겹의 NAT나 TCP 프록시를 지나서도 접속자 주소 같은 연결 정보를 안전하게 전달하는" 표준 방식이다. v1은 한 줄 텍스트 머리글(`PROXY TCP4 <src> <dst> <sport> <dport>`)이다. 명세는 받는 쪽이 신뢰하는 송신자만 이 프로토콜을 쓰도록 접근 제한을 해야 한다고 적는다(위조 가능) [문서]. <https://www.haproxy.org/download/1.8/doc/proxy-protocol.txt>
- nginx는 `listen … proxy_protocol;`로 받고 `real_ip_header proxy_protocol;`로 접속자 주소를 바꾼다. `set_real_ip_from`은 올바른 대체 주소를 보내는 신뢰 주소다 [문서]. <https://nginx.org/en/docs/http/ngx_http_realip_module.html> (`real_ip_header proxy_protocol`에서 `set_real_ip_from`이 꼭 필요한지는 문서에 없고 확인하지 못했다.)
- 문제는 **보내는 쪽**이다. Windows 쪽에서 PROXY protocol 머리글을 붙여 주는 전달자(예: Windows에서 도는 프록시 프로그램)가 필요하다. 다만 그 전달자가 접속자 진짜 주소를 보려면 Windows 쪽에서는 NAT 이전이므로 보일 것이다 [추론]. `netsh portproxy`는 이 머리글을 붙이지 못한다 [추론]. 그런 전달자를 Compose 묶음 밖에 따로 설치·운영해야 한다.
- 작은 설치에서 값이 있는가: 별도 Windows 프로그램 설치, 서비스 등록, 포트 충돌, 재시작 때 주소 갱신이 모두 운영자 몫이 된다. 이 프로젝트의 규칙("직접 만든 설치 프로그램 금지, 큰 표준 도구 하나")과도 맞지 않는다. 대신 주소 보존이 되는 구성(WSL2 안의 Engine + mirrored, 또는 일반 리눅스)을 권하는 편이 낫다고 본다 [판단].
- 보존되지 않는 구성을 허용한다면: 주소별 한도가 "모두 합쳐 한 통"이 되므로 한도 값을 따로 정해야 하고, Keycloak 이벤트 주소와 `/admin` 주소 제한은 쓸 수 없다고 문서에 못 박아야 한다 (`reverse-proxy-choice.md` 6장과 같은 내용).

## 6. 요약표

| 구성 | 접속자 주소 보존 | GPU | 확신 |
|---|---|---|---|
| (a) Docker Desktop + WSL2 (NAT, host 네트워크, mirrored 포함) | 아니오(이 PC 실측과 포럼 보고) | 예(Docker 문서) | 높음(주소), 높음(GPU) |
| (b) WSL2 안의 Docker Engine + mirrored | 예일 가능성 높음(포럼 한 건, 원리상 추론), Hyper-V 방화벽 인바운드 허용 필요 | 예일 가능성 높음(NVIDIA 문서는 Docker CLI 지원, mirrored 조합은 미시험) | 중간(주소), 중간(GPU) |
| (c) WSL2 안의 Docker Engine + NAT + `netsh portproxy` | 아니오로 봄(TCP 중계, 추론) | 예일 가능성 높음 | 중간(주소), 중간(GPU) |
| (d) 일반 리눅스 Docker Engine | IPv4는 예, IPv6는 ip6tables 설정과 userland proxy에 달림(시험 필요) | 예(NVIDIA Toolkit 절차) | 높음(IPv4), 낮음(IPv6) |

## 7. 권고

1. 주소별 한도, Keycloak 이벤트 주소, `/admin` 주소 제한이 의미를 가지려면 WSL2 지원 구성을 "WSL2 안에 Docker Engine 직접 설치 + `networkingMode=mirrored` + Hyper-V 방화벽 인바운드 허용"으로 정한다. Docker Desktop은 "주소 보존 없음, 한도가 한 통"인 제한 구성으로 따로 적는다.
2. 배포 시험에 다른 기기에서 접속해 프록시 접속 로그의 주소를 확인하는 단계를 넣는다(IPv4와, 이중 스택이면 IPv6도). 이 글의 (b)와 (d) 판정은 그 시험으로 확정한다.
3. 일반 리눅스는 IPv4 우선으로 두고 IPv6를 열면 ip6tables 기본값(켜짐)을 유지한 채 시험한다. 첫 배포에서는 userland proxy 기본값을 건드리지 않는다.
4. PROXY protocol 전달자는 도입하지 않는다.

## 8. 확인하지 못한 것

- 다른 기기에서 실제로 접속해 본 시험 전부(모든 구성).
- (b)에서 mirrored + Docker Engine이 접속자 주소를 보존한다는 공식 문장. 포럼 보고 한 건과 원리 추론뿐이다.
- (c)에서 portproxy 중계 때 보이는 주소(추론만).
- Docker Desktop의 최신 판(4.50 이후)에 주소 보존 옵션이 생겼는지. 공식 네트워킹 문서에는 없었으나 릴리스 노트는 보지 못했다.
- Compose의 GPU 예약이 WSL2 위 Engine + mirrored에서 되는지.
- moby 이슈 #44408 이후 Docker 28.x에서 IPv6 접속자 주소 동작이 바뀌었는지, `userland-proxy`와 IPv6 조합의 현재 동작.
- Docker 공식 문서 중 포럼 글(`host-networking-not-working-on-docker-desktop-in-wsl2-with-mirrored-mode`)과 Caddy 이슈 #4339, docs 이슈 #17312의 본문.

## 출처

- Microsoft: <https://learn.microsoft.com/en-us/windows/wsl/networking>, <https://learn.microsoft.com/en-us/windows/wsl/wsl-config>, <https://learn.microsoft.com/en-us/windows-server/networking/technologies/netsh/netsh-interface-portproxy>
- WSL 이슈: <https://github.com/microsoft/WSL/issues/10494>, <https://github.com/microsoft/WSL/issues/10683>, <https://github.com/microsoft/WSL/issues/11034>
- Docker: <https://docs.docker.com/desktop/features/networking/>, <https://docs.docker.com/engine/network/drivers/host/>, <https://docs.docker.com/desktop/features/gpu/>, <https://docs.docker.com/engine/network/port-publishing/>, <https://docs.docker.com/engine/daemon/ipv6/>, <https://docs.docker.com/engine/release-notes/28/>
- Docker 이슈와 포럼: <https://github.com/moby/moby/issues/44408>, <https://forums.docker.com/t/services-that-need-to-know-source-ip-host-networking-only/141884>, <https://forums.docker.com/t/host-networking-not-working-on-docker-desktop-in-wsl2-with-mirrored-mode/147994>, <https://dev.to/docker/wsl-mirrored-mode-networking-in-docker-desktop-4260-4b86>
- NVIDIA: <https://docs.nvidia.com/cuda/wsl-user-guide/index.html>, <https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/install-guide.html>
- PROXY protocol와 nginx: <https://www.haproxy.org/download/1.8/doc/proxy-protocol.txt>, <https://nginx.org/en/docs/http/ngx_http_realip_module.html>
