# 배포는 Docker Compose 하나로 한다

설치 묶음은 Docker Compose(v2)와 NVIDIA 컨테이너 런타임으로 만들고, 표준 명령 `docker compose up -d` 하나로 띄운다. 서버는 한 대이고, WSL2에서는 쿠버네티스와 GPU를 함께 쓰지 못하며, 설치 도구는 직접 만들지 않는다(요구사항 §0.1, §9). 같은 묶음이 WSL2와 GPU가 있는 일반 리눅스 모두에서 돈다. 운영 서버의 GPU는 약 24GB이고, 기본 구성은 GPU 한 장을 두 vLLM이 메모리 비율을 나눠 쓰는 것이다.
