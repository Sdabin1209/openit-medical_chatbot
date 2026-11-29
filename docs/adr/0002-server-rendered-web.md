# 웹 화면은 서버에서 그리고, 토큰은 서버만 가진다

> **2026-11-29 [ADR 0013](0013-react-spa.md)이 대신한다.** 서버 렌더링(Jinja2)과 htmx는 쓰지 않고 웹 화면은 React SPA다(사용자 결정 Q89). "토큰은 서버만 가진다"는 결정은 그대로다. 아래 본문은 역사로 남긴다.

웹 화면은 FastAPI가 Jinja2 템플릿으로 HTML을 만들고, 상담원 말 스트리밍과 페이지 갱신은 htmx(SSE 확장)로 한다. 로그인은 OIDC 인가 코드 흐름이고 app이 confidential client다. 토큰은 서버 쪽 세션 저장소에만 둔다. ASVS 5.0 10.1.1(L2)이 브라우저용 앱의 토큰을 백엔드만 갖게 요구하기 때문에, 토큰을 브라우저가 갖는 SPA+PKCE 방식은 쓸 수 없다. 화면이 대화 창과 읽기 전용 문진표 페이지뿐이라, React SPA+BFF가 더하는 Node 빌드 도구, 화면 시험 도구, BFF 층의 비용을 정당화하지 못했다.

## Considered Options

- React SPA + BFF: 표현력은 좋지만 도구와 층이 늘어 버렸다.
- SPA + PKCE: ASVS 10.1.1과 부딪혀 버렸다.
