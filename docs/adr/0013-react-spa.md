# 웹 화면은 React SPA이고, 토큰은 서버만 가진다

웹 화면은 `web/`의 React 앱(Vite, React Router 데이터 모드)이고, FastAPI가 빌드 결과(`web/dist`, 설정 `OPENIT_WEB_DIR`)를 API와 같은 출처에서 서빙한다(사용자 결정 Q89, 2026-11-29). [ADR 0002](0002-server-rendered-web.md)의 서버 렌더링과 htmx를 대신한다. ADR 0002의 둘째 결정은 그대로다: **OIDC 토큰은 서버만 가진다**(ASVS 10.1.1). 브라우저는 `__Host-` 세션 쿠키(`HttpOnly`)와 그 세션의 CSRF 토큰만 쓰고([ADR 0011](0011-credentials-per-route.md)), 토큰을 받는 경로는 없다. 화면이 부르는 것은 `/account`, `/auth` 아래의 웹 경로이고, 턴의 SSE는 `fetch`로 읽는다([ADR 0008](0008-turns-stream-over-post-sse.md)).

대가는 Node 빌드 단계와 npm 의존성이다. 운영 이미지에는 Node가 없다(7단계의 다단계 빌드가 결과만 넣는다). 판은 `package-lock.json`으로 고정하고 설치는 `npm ci --ignore-scripts`로 한다. 취약점을 살피는 `npm audit` 단계는 아직 없다(7단계 몫).

보안 머리글은 앱이 모든 응답에 붙인다: `script-src 'self'; style-src 'self'`를 포함한 CSP. 그래서 인라인 스크립트나 `<style>`을 만드는 도구는 쓰지 않는다.

## Considered Options

- 서버 렌더링(Jinja2) + htmx(ADR 0002): 사용자가 컴포넌트 단위의 유지보수를 위해 React를 정했다(Q89).
- React Router 프레임워크 모드(SPA 모드), Next.js 정적 내보내기: 인라인 스크립트를 만들어 `script-src 'self'`에서 깨진다(실측, `docs/research/react-tooling.md`).
- MUI: `<style>`을 주입한다.

## 화면 파일을 누가 주나: 앱(FastAPI), 프록시(nginx)가 아니라

(2026-12-01에 덧붙임. 처음 정할 때는 묶음에 프록시가 없었다.)

- **앱이 준다(채택):** 다단계 빌드가 `web/dist`를 앱 이미지에 넣고, 앱이 `OPENIT_WEB_DIR`에서 준다.
  - 화면과 API는 짝으로 바뀐다. 예를 들어 진행 막대는 응답의 `progress`와 그것을 그리는 화면이 함께 들어왔다. 그 짝이 한 이미지, 곧 한 커밋에서 오므로 배포와 되돌리기가 한 번에 된다.
  - 프록시는 공식 nginx 이미지를 그대로 쓴다.
  - 시험과 개발에서 앱 하나만 띄워도 화면이 나온다.
- **nginx가 준다(버림):** 업계에서 흔한 방식이고 파일 전달은 더 빠르다. 그러나 우리 파일을 넣은 nginx 이미지를 따로 만들거나 컨테이너끼리 나누는 폴더를 둬야 하고, 화면과 API를 두 곳에 나눠 배포하게 된다. 같은 명령으로 함께 빌드하면 판은 맞출 수 있지만 챙길 것이 하나 는다.
- **대가:** 파이썬이 파일을 준다. 한 기관 규모와 해시가 붙은 파일 이름(브라우저가 오래 저장)에서는 차이가 없다. 필요해지면 구조를 바꾸지 않고 프록시에 `/assets` 캐시를 더한다.

## React Aria의 `<template>` 예외

React Aria Components(탭)는 누를 수 있는 요소의 규칙 하나를 `<style id="react-aria-pressable-style">`로 문서에 넣는다. CSP `style-src 'self'`가 이것을 거절한다. 라이브러리는 그 ID의 요소가 이미 있으면 넣지 않으므로, `web/index.html`에 빈 `<template id="react-aria-pressable-style">`을 두고 그 규칙(`touch-action`)은 `web/src/styles/base.css`에 적는다.

- CSP에 해시를 더하는 길은 버렸다: 라이브러리 판을 올릴 때마다 해시가 바뀌고 정책이 느슨해진다. 탭을 직접 만드는 길은 키보드 동작을 다시 쓰는 일이라 버렸다.
- 라이브러리의 내부 동작에 기댄 것이다. 판을 올려 ID나 넣는 방식이 바뀌면 브라우저 시험(`tests/browser/test_web_flow.py`, CSP 위반 0건)과 `web/src/pages/SessionPage.test.tsx`가 알린다. 그때 이 절을 다시 본다.
- React Aria의 덮개(대화 상자, 팝오버)도 `<style>`을 넣는다. 확인 대화 상자는 네이티브 `<dialog>`를 쓴다(`web/src/ConfirmDialog.tsx`). 새 React Aria 위젯을 더할 때는 CSP 위반이 없는지 먼저 확인한다.
