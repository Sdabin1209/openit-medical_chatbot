# 웹 화면은 React SPA이고, 토큰은 서버만 가진다

웹 화면은 `web/`의 React 앱(Vite, React Router 데이터 모드)이고, FastAPI가 빌드 결과(`web/dist`, 설정 `OPENIT_WEB_DIR`)를 API와 같은 출처에서 서빙한다(사용자 결정 Q89, 2026-11-29). [ADR 0002](0002-server-rendered-web.md)의 서버 렌더링과 htmx를 대신한다. ADR 0002의 둘째 결정은 그대로다: **OIDC 토큰은 서버만 가진다**(ASVS 10.1.1). 브라우저는 `__Host-` 세션 쿠키(`HttpOnly`)와 그 세션의 CSRF 토큰만 쓰고([ADR 0011](0011-credentials-per-route.md)), 토큰을 받는 경로는 없다. 화면이 부르는 것은 `/account`, `/auth` 아래의 웹 경로이고, 턴의 SSE는 `fetch`로 읽는다([ADR 0008](0008-turns-stream-over-post-sse.md)).

대가는 Node 빌드 단계와 npm 의존성이다. 운영 이미지에는 Node가 없다(7단계의 다단계 빌드가 결과만 넣는다). 판은 `package-lock.json`으로 고정하고 설치는 `npm ci --ignore-scripts`로 한다. 취약점을 살피는 `npm audit` 단계는 아직 없다(7단계 몫).

보안 머리글은 앱이 모든 응답에 붙인다: `script-src 'self'; style-src 'self'`를 포함한 CSP. 그래서 인라인 스크립트나 `<style>`을 만드는 도구는 쓰지 않는다.

## Considered Options

- 서버 렌더링(Jinja2) + htmx(ADR 0002): 사용자가 컴포넌트 단위의 유지보수를 위해 React를 정했다(Q89).
- React Router 프레임워크 모드(SPA 모드), Next.js 정적 내보내기: 인라인 스크립트를 만들어 `script-src 'self'`에서 깨진다(실측, `docs/research/react-tooling.md`).
- MUI: `<style>`을 주입한다.

## React Aria의 `<template>` 예외

React Aria Components(탭)는 누를 수 있는 요소의 규칙 하나를 `<style id="react-aria-pressable-style">`로 문서에 넣는다. CSP `style-src 'self'`가 이것을 거절한다. 라이브러리는 그 ID의 요소가 이미 있으면 넣지 않으므로, `web/index.html`에 빈 `<template id="react-aria-pressable-style">`을 두고 그 규칙(`touch-action`)은 `web/src/styles/base.css`에 적는다.

- CSP에 해시를 더하는 길은 버렸다: 라이브러리 판을 올릴 때마다 해시가 바뀌고 정책이 느슨해진다. 탭을 직접 만드는 길은 키보드 동작을 다시 쓰는 일이라 버렸다.
- 라이브러리의 내부 동작에 기댄 것이다. 판을 올려 ID나 넣는 방식이 바뀌면 브라우저 시험(`tests/browser/test_web_flow.py`, CSP 위반 0건)과 `web/src/pages/SessionPage.test.tsx`가 알린다. 그때 이 절을 다시 본다.
- React Aria의 덮개(대화 상자, 팝오버)도 `<style>`을 넣는다. 확인 대화 상자는 네이티브 `<dialog>`를 쓴다(`web/src/ConfirmDialog.tsx`). 새 React Aria 위젯을 더할 때는 CSP 위반이 없는지 먼저 확인한다.
