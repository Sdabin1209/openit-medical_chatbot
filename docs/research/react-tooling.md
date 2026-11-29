# React 화면 도구 조사: 빌드 도구, 라우터, 컴포넌트, 시험, 파일 고정

조사일: 2026-11-29. 웹 화면을 React로 쓰기로 정한 뒤(컴포넌트 단위 유지보수 때문, 사용자 결정, 다시 묻지 않음) 도구를 고르기 위한 조사다. 앞선 조사는 `docs/research/web-ui-tooling.md`(React 선택 전)이다.

이미 정해져서 다시 묻지 않은 것: 토큰은 서버에만 둔다(FastAPI가 BFF, 브라우저는 `__Host-` 세션 쿠키와 CSRF 토큰만 가짐), 같은 출처, 턴은 POST 응답의 SSE(`waiting`/`token`/`done`/`error`), 엄격한 CSP(가능하면 `script-src 'self'`, `style-src 'self'`, `unsafe-inline`·`unsafe-eval` 없음), 외부 자원 없음, 한국어 하나, WCAG 2.2 AA + axe-core 자동 시험, 최신 Chrome·Edge·Safari·Firefox와 휴대폰 브라우저, "큰 표준 도구 하나" 원칙, Docker Compose + nginx(뒷 단계).

**확인 표시**
- **[실측]** 이번에 /tmp에서 직접 설치·빌드·실행해 확인함
- **[문서]** 공식 문서, 레지스트리, 릴리스 노트만 읽음
- **[미확인]** 확인하지 못함

실험 디렉터리는 모두 `/tmp` 아래(`rr-exp`, `vite-exp`, `next-exp`, `pw-exp`, `lint-exp`, `ra-exp`)이고 저장소에는 아무것도 설치하지 않았다. 설치는 전부 `--ignore-scripts`로 했다.

## 1. 결론

1. **빌드·프레임워크는 "Vite + React + React Router(데이터 모드, `createBrowserRouter`)"다.** 세 후보를 같은 조건(`script-src 'self'; style-src 'self'`)에서 실제로 빌드해 보니, 이 구성만 `index.html`에 인라인 스크립트가 없다(3.3절). React Router 프레임워크 모드의 SPA 모드는 인라인 스크립트 4개를 내고, 같은 CSP에서 앱이 뜨지 않았다. Next.js 정적 내보내기도 인라인 스크립트 3개를 낸다.
2. **React 공식 문서는 지금도 "프레임워크로 시작하라"고 권한다.** 그러나 프레임워크 목록은 Next.js, React Router, Expo이고, 빌드 도구(Vite 등)에서 직접 쌓는 길도 공식 문서에 있다(3.1절). 이 서비스는 서버(FastAPI)가 이미 있어서 프레임워크의 서버 기능이 필요 없다.
3. **버전은 최신을 쓰되 TypeScript는 6.0.3이다.** TypeScript 7.0.2(npm `latest`)는 빌드에는 되지만 `typescript-eslint` 8.74.0이 `<6.1.0`만 받고, `openapi-typescript` 7.13.0은 `^5.x`만 받는다(2.2절).
4. **React Server Components 취약점은 클라이언트만 있는 SPA에 해당하지 않는다.** React 공식 글이 그렇게 밝힌다. 다만 잠금 파일에 `react-server-dom-*`가 없음을 시험으로 고정한다(2.3절).
5. **컴포넌트 라이브러리는 React Aria Components가 맞다. 처음에는 쓰지 않아도 된다.** 버튼·입력·라디오는 네이티브 요소로 충분하다. 탭·대화상자·콤보박스가 필요해지면 React Aria를 넣는다. MUI는 CSP 때문에 맞지 않는다(4장).
6. **서버 상태 라이브러리는 필요 없다.** 엔드포인트가 몇 개이고 라우터 loader/action이 있다(5장). SSE는 `fetch` + `eventsource-parser`로 읽는다.
7. **E2E는 Playwright for Python을 pytest 안에서 쓴다.** 기존 pytest + Testcontainers Keycloak 시험과 한 곳에서 돌아가기 때문이다. 컴포넌트 시험은 Vitest + Testing Library다. 이 PC에서도 `mcr.microsoft.com/playwright` 이미지로 Chromium·Firefox·WebKit이 `sudo` 없이 떴다(6.3절).
8. **npm 파일 고정은 `package-lock.json` + `npm ci --ignore-scripts` + `min-release-age`다.** 이 PC의 npm 11.9.0에는 `min-release-age`가 없다(11.10.0부터). npm을 올리거나 이미지의 npm 버전을 고정해야 한다(7장).

## 2. 버전과 보안 공지

### 2.1 현재 버전

모두 [실측] <https://registry.npmjs.org/패키지이름> 의 `latest` 태그와 공개일이다.

| 패키지 | latest | 공개일 | 비고 |
|---|---|---|---|
| react, react-dom | 19.3.1 | 2026-10-14 | MIT |
| react-router | 8.5.3 | 2026-11-24 | MIT, 노드 `>=22.22.0`은 `@react-router/dev` 쪽 |
| @react-router/dev | 8.5.3 | 2026-11-24 | 프레임워크 모드용. 데이터 모드는 불필요 |
| vite | 8.4.0 | 2026-11-26 | 노드 `^20.19 \|\| >=22.12` |
| @vitejs/plugin-react | 6.3.0 | 2026-11-09 | peer `vite ^8` |
| typescript | 7.0.2 | 2026-07-08 | 6.0.3도 있음 |
| vitest | 5.1.2 | 2026-11-25 | 노드 `^22.12 \|\| ^24 \|\| >=26`, peer `vite ^6.4 \|\| ^7 \|\| ^8` |
| @testing-library/react | 16.3.3 | 2026-08-27 | peer `@testing-library/dom ^10` |
| @testing-library/user-event | 14.6.13 | 2026-11-18 | |
| jsdom | 31.0.1 | 2026-11-13 | |
| eslint | 10.16.0 | 2026-11-27 | 9계열은 `maintenance` 태그 9.39.5(지원 종료 표시) |
| typescript-eslint | 8.74.0 | 2026-11-23 | peer `eslint ^8.57 \|\| ^9 \|\| ^10`, `typescript >=4.8.4 <6.1.0` |
| eslint-plugin-react-hooks | 7.1.1 | | peer에 eslint 10 포함 |
| eslint-plugin-jsx-a11y | 6.10.2 | 2026-11-16 수정 | peer가 `eslint ^9`까지, 10 없음 |
| @playwright/test | 1.65.1 | 2026-11-13 | Python `playwright`는 1.65.2 (PyPI) |
| pytest-playwright | 0.10.0 | | PyPI |
| axe-core | 4.14.1 | 2026-11-16 | MPL-2.0 |
| @axe-core/playwright | 4.14.1 | 2026-11-24 | MPL-2.0 |
| axe-playwright-python | 0.1.9 | 2026-11-23 | 안에 axe 4.14.0을 담음 [실측] |
| openapi-typescript | 7.13.0 | 2026-02-11 | peer `typescript ^5.x` |
| openapi-fetch | 0.17.0 | 2026-02-11 | |
| eventsource-parser | 4.1.3 | 2026-10-25 | MIT |
| react-aria-components | 1.22.1 | 2026-10-09 | Apache-2.0 |
| @tanstack/react-query | 5.108.4 | 2026-11-23 | 쓰지 않을 것(5장) |
| next | 16.4.6 | 2026-11-09 | |

주의할 두 가지.
- react.dev의 시작 안내는 아직 "React Router (v7)"라고 적는다 [문서] <https://react.dev/learn/creating-a-react-app>. 레지스트리의 현재 판은 8.5.3이다.
- Playwright 도커 문서는 v1.64.1을 예로 들지만 [문서] <https://playwright.dev/docs/docker>, 이미지는 `v1.65.1-noble`, `v1.65.2-noble`(Python)도 있다 [실측] `docker manifest inspect`.

### 2.2 TypeScript 7이 아니라 6.0.3인 이유

- [실측] TypeScript 7.0.2로도 `vite build`는 됐고 `tsc -v`는 7.0.2를 냈다. Vite는 타입 검사를 하지 않는다.
- [실측] `typescript-eslint@8.74.0`의 peer가 `typescript >=4.8.4 <6.1.0`이다. 7은 범위 밖이다.
- [실측] `openapi-typescript@7.13.0`의 peer가 `typescript ^5.x`다. TypeScript 6.0.3과 함께 설치하면 npm이 `ERESOLVE`로 실패한다. `package.json`에 `"overrides": {"openapi-typescript": {"typescript": "$typescript"}}`를 두면 설치되고 생성도 됐다(8장).
- 그래서 TypeScript는 6.0.3으로 고정하고, 7로 올리는 시점은 두 도구의 peer 범위가 넓어질 때로 미룬다. 6.0.3에서 `tsc`는 `typescript-eslint` 범위 안이다.
- [미확인] TypeScript 7이 내는 타입 오류가 6과 같은지, `vitest`의 타입 검사가 7에서 되는지는 보지 않았다.

### 2.3 보안 공지

- **React2Shell(CVE-2025-55182)**: `react-server-dom-webpack`, `-parcel`, `-turbopack`의 19.0, 19.1.0, 19.1.1, 19.2.0이 영향을 받고 19.0.1, 19.1.2, 19.2.1에서 고쳤다. 영향받는 프레임워크로 `next`, `react-router`, `waku`, `@parcel/rsc`, `@vitejs/plugin-rsc`, `rwsdk`가 나온다 [문서] <https://react.dev/blog/2025/12/03/critical-security-vulnerability-in-react-server-components>.
- **클라이언트 SPA는 해당 없음**: 같은 글이 "서버를 쓰지 않는 React 코드는 영향이 없다", "React Server Components를 지원하는 프레임워크·번들러·플러그인을 쓰지 않으면 영향이 없다"고 밝힌다 [문서] 같은 글.
- **뒤따른 공지**: CVE-2025-55184(서비스 거부), CVE-2025-67779(55184의 불완전한 수정), CVE-2025-55183(소스 노출), CVE-2026-23864(서비스 거부, 2026-01-26 추가). 모두 RSC 서버 쪽이다. 글은 CVE별 고친 버전을 직접 적지 않고 후속 글을 가리킨다 [문서] 같은 글. 후속 글은 읽지 못했다 [미확인].
- [실측] 데이터 모드 실험의 `npm ls --all`에는 `react-server-dom-*`와 `@vitejs/plugin-rsc`가 없다. 프레임워크 모드 실험에서는 `@react-router/dev`의 선택 peer로 `UNMET OPTIONAL DEPENDENCY`(설치 안 됨)로만 나왔다.
- [실측] 실험 두 곳(`vite-exp`, `rr-exp`) `npm audit` 결과 취약점 0건.
- 버전 선택: react는 19.3.1(19.2.x의 모든 수정 이후). Next.js를 쓰지 않으므로 Next 쪽 패치 목록은 해당 없다.
- 이 서비스의 방어선: 잠금 파일에 `react-server-dom-`이 없음을 확인하는 시험 한 줄과 `npm audit`(7장).

## 3. 빌드·프레임워크 선택 (질문 1)

### 3.1 React 공식 문서의 권고

- "새 앱이나 웹사이트를 React로 만든다면 프레임워크로 시작하길 권한다." 목록은 Next.js(App Router), React Router(v7), Expo이고 TanStack Start(베타)와 RedwoodSDK도 언급한다 [문서] <https://react.dev/learn/creating-a-react-app>.
- 같은 쪽은 이 프레임워크들이 CSR·SPA·SSG를 지원해 서버 없이 CDN에 올릴 수 있다고 한다.
- "직접 쌓기"는 라우팅·데이터 가져오기 선택을 직접 해야 하는 대신 유연하다고 하고, 빌드 도구로 Vite, Parcel, RSbuild를 든다 [문서] 같은 쪽.
- Create React App은 이 쪽에 나오지 않는다.

### 3.2 React Router의 세 모드

[문서] <https://reactrouter.com/start/modes>

- 선언형: 기본 라우팅만. loader/action 없음.
- **데이터 모드**: 경로 설정을 React 밖에 두고 `loader`, `action`, `useFetcher`, 대기 상태를 추가한다. "번들링·데이터·서버 추상화를 직접 다루고 싶을 때" 쓴다.
- 프레임워크 모드: 데이터 모드에 Vite 플러그인을 씌워 타입 안전한 `href`, 타입 안전한 경로 모듈 API, 코드 분할, SPA/SSR/정적 렌더링을 더한다.

### 3.3 인라인 스크립트 실측

같은 최소 앱(제목 하나)을 세 도구로 빌드하고 `index.html`을 확인했다. 그 다음 `mcr.microsoft.com/playwright:v1.65.1-noble` 안의 Chromium·Firefox·WebKit에서 `Content-Security-Policy: default-src 'self'; script-src 'self'; style-src 'self'; object-src 'none'`을 붙여 열었다.

| 구성 | 인라인 `<script>` | 이 CSP에서 앱이 뜨는가 [실측] |
|---|---|---|
| Vite 8.4.0 + @vitejs/plugin-react 6.3.0 + react-router 8.5.3(데이터 모드) | **0개**. `<script type="module" crossorigin src="/assets/index-….js">` 하나. 번들 314 kB(gzip 99 kB) | 세 엔진 모두 뜸. CSP 위반 메시지 0건 |
| React Router 프레임워크 모드 `ssr:false`(@react-router/dev 8.5.3) | **4개** | 안 뜸. 세 엔진 모두 CSP 위반(예: "Refused to execute a script because its hash, its nonce, or 'unsafe-inline' does not appear in the script-src directive" 4건), `<h1>` 0개 |
| Next.js 16.4.6 `output: 'export'` | **3개**(`<script id="_R_">` 하나와 이름 없는 `<script>` 둘). 이 밖에 `async` 외부 스크립트 6개 | CSP 시험은 하지 않음. 인라인이 있다는 사실만 확인 |

- 프레임워크 모드 SPA의 인라인 스크립트 내용: `window.__reactRouterContext = {…}`와 `ReadableStream`을 만드는 스크립트, 모듈을 `import`하고 `window.__reactRouterRouteModules`를 채우는 스크립트(내용에 빌드마다 바뀌는 파일명이 들어감), 하이드레이션 데이터를 `streamController.enqueue(...)`로 넣는 스크립트, `streamController.close()` 스크립트 [실측]. 빌드마다 내용이 바뀌므로 고정 해시로 허용할 수 없고, 해시를 빌드 때 계산해 CSP에 넣는 후처리가 필요하다.
- 공식 문서의 SPA 모드 쪽은 이 인라인 스크립트와 CSP nonce를 다루지 않는다. 쪽에 적힌 것은 `build/client`를 정적 호스트에 올리고 모든 경로를 `index.html`로 다시 쓰라는 것, 빌드 때 루트 경로를 서버 렌더링해 `index.html`을 만든다는 것(그래서 `@react-router/node` 의존이 남음)이다 [문서] <https://reactrouter.com/how-to/spa>.
- Next.js 문서: nonce를 쓰려면 모든 페이지가 동적 렌더링이어야 하고, 정적 페이지는 빌드 때 요청 헤더가 없어 nonce를 넣을 수 없다. 대안으로 실험 기능 SRI(해시 방식)가 있고 "App Router 전용, 실험적"이다 [문서] <https://nextjs.org/docs/app/guides/content-security-policy>. 정적 내보내기와 서버 없는 FastAPI 서빙에는 맞지 않는다.
- [실측] 두 번들(Vite, 프레임워크 모드) 모두 `new Function(`·`eval(` 문자열이 없다. 즉 `unsafe-eval`은 필요 없다. Next 문서도 프로덕션은 `eval`을 쓰지 않는다고 적는다(개발 모드만 필요) [문서] 같은 쪽.
- 개발 서버(`vite dev`)는 이 PC에서 CSP 아래 확인하지 않았다 [미확인]. 시험은 빌드 결과물(`vite build`)로 한다.

### 3.4 한 도구로 가장 많이 덮는 쪽은?

- 기능 폭은 React Router 프레임워크 모드가 가장 넓다(타입 있는 경로, 코드 분할, 정적 렌더링). 이 서비스 CSP가 그 폭을 막는다.
- Vite + React Router 데이터 모드는 라우터 하나가 라우팅·loader·action·fetcher·대기 상태를 덮고, Vite 하나가 개발 서버·빌드·Vitest 기반을 덮는다. 이 둘이 "큰 표준 도구" 각각이다. 프레임워크 모드의 타입 있는 경로·코드 분할은 쓰지 못하지만, 화면 수가 적어 잃는 것이 작다. 코드 분할은 Vite의 `import()` 분할로 되고 [미확인: 이 서비스 규모에서 필요한지 보지 않음], 타입은 7장의 생성 타입으로 일부 덮는다.
- 프레임워크 모드를 쓰려면 `index.html`을 빌드 후 처리해 인라인 스크립트 해시를 CSP 헤더에 넣거나 스크립트를 외부 파일로 바꾸는 단계를 추가해야 한다. 이 후처리는 해 보지 않았다 [미확인].

## 4. 컴포넌트 라이브러리 (질문 3)

### 4.1 CSP에서 스타일이 어떻게 막히나

- `style-src 'self'`는 `<style>` 요소, HTML의 `style="…"` 속성, 자바스크립트의 `setAttribute("style", …)`와 `style.cssText = …`를 막는다. 반면 `element.style.display = "none"`처럼 속성을 하나씩 바꾸는 것은 막지 않는다. 또 `insertRule()` 같은 CSSOM 메서드는 현재 브라우저가 막지 않는다 [문서] <https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Headers/Content-Security-Policy/style-src>.
- React는 `style` prop을 객체로 받아 속성별로 설정하므로 위 허용 범위다. [미확인] React DOM 내부 구현을 이번에 읽지는 않았다. 실제 컴포넌트가 `cssText`나 `setAttribute('style')`를 쓰는지가 문제이고, 그 점을 라이브러리별로 axe와 CSP 시험으로 확인해야 한다.

### 4.2 후보별

| 후보 | 실행 중 `<style>`·스타일 속성 | 판단 |
|---|---|---|
| 네이티브 요소 + 직접 쓴 CSS | 없음 | 버튼·입력·라디오·체크박스·`<details>`·`<dialog>`는 네이티브 의미를 그대로 쓴다 |
| React Aria Components 1.22.1 | **(6단계에서 바로잡음: `<style>`을 넣는다.** 누를 수 있는 요소의 규칙과 덮개의 스크롤 잠금이 실행 중에 `<style>`을 만들어 CSP가 거절한다. 처음의 grep 0건은 이것을 놓쳤다. 대응은 ADR 0013.) 스타일은 기본 제공 안 함, 상태는 `data-*` 속성으로 노출, `className`·`style` prop을 받음 [문서] <https://react-aria.adobe.com/styling>. CSP를 다루는 문서는 못 찾음 | 필요할 때 쓸 후보 1순위. 접근성 동작(키보드, 포커스 관리, 읽기 도구 알림)을 맡음 |
| Radix Primitives(`@radix-ui/react-tabs` 1.2.1 등) | `<style>` 주입 흔적 없음 [실측: 같은 grep 0건]. 스타일 없음 [문서] <https://www.radix-ui.com/primitives/docs/overview/introduction> | 대안. 통합 패키지 `radix-ui` 또는 개별 패키지(개별이면 함께 올려야 함) |
| shadcn/ui | CLI가 컴포넌트 소스를 프로젝트에 복사. 수동 설치는 Tailwind를 요구 [문서] <https://ui.shadcn.com/docs/installation/vite> | Tailwind + Radix + 복사된 소스를 같이 얹게 되어 "큰 도구 하나" 원칙과 맞지 않고, 복사본을 우리가 유지해야 한다. 제외 |
| MUI 9.6.0 | Emotion이 `<style>` 태그를 주입하고 태그마다 nonce가 필요하다. 일부 컴포넌트가 동적 값에 인라인 `style` 속성을 쓰므로 `style-src-attr 'unsafe-inline'`도 안내한다 [문서] <https://mui.com/material-ui/guides/content-security-policy/>. 이 서비스의 정적 파일 서빙은 요청마다 nonce를 만들 수 없다 | 제외 |

- axe 시험은 컴포넌트 라이브러리와 관계없이 필요하다. 라이브러리가 접근성을 보장하지는 않는다.
- 판단: 화면은 입력 문항 위주여서 네이티브 요소로 시작한다. 탭이나 콤보박스 같은 복합 위젯이 필요해지는 시점에 React Aria Components를 넣는다. 그때 `vite build` 결과를 CSP 시험(6.3절 방식)에 한 번 더 통과시킨다 [미확인: React Aria 컴포넌트를 실제로 렌더링한 CSP 시험은 하지 않음].

## 5. 서버 상태와 SSE (질문 4)

### 5.1 서버 상태 라이브러리가 필요한가

- 데이터 모드의 `loader`로 읽고 `action`/`<Form>`/`useFetcher`로 쓰고, 대기 상태를 라우터가 준다 [문서] <https://reactrouter.com/start/modes>. 프레임워크 모드 문서에서는 `clientLoader`가 브라우저에서 데이터를 가져온다고 한다 [문서] <https://reactrouter.com/start/framework/data-loading>. 데이터 모드의 `loader`도 같은 역할이다.
- 이 서비스 엔드포인트는 몇 개(세션, 계정, 턴, 키 관리)다. 캐시 무효화·중복 요청 합치기·백그라운드 갱신이 필요한 양이 아니어서 `@tanstack/react-query`(5.108.4)는 쓰지 않는다. 한 도구로 덮이는 일에 도구를 더하지 않는 원칙(요구사항 §0)과도 맞다.
- action 뒤 loader 다시 읽기(재검증)가 기본으로 일어난다는 설명은 이번에 공식 문서에서 직접 확인하지 못했다 [미확인: 일반 지식].
- 턴 응답의 스트림은 loader/action이 아니라 컴포넌트에서 `fetch`로 읽는다. action은 응답을 끝까지 기다린 뒤 값을 돌려주는 구조여서 토큰 단위 표시에 맞지 않는다.

### 5.2 POST 응답의 SSE 읽기

- 브라우저의 `EventSource`는 GET만 되므로 POST에는 `fetch`를 쓴다.
- `eventsource-parser` 4.1.3은 `eventsource-parser/stream`의 `EventSourceParserStream`을 `response.body.pipeThrough(new TextDecoderStream()).pipeThrough(new EventSourceParserStream())`로 이어 쓴다. "최신 브라우저와 Node 22.12 이상"에서 되는 `TransformStream` 변형이다. README는 POST를 따로 다루지 않는다 [문서] <https://github.com/rexxars/eventsource-parser>.
- 직접 쓰기: SSE 줄 규칙(`event:`, `data:` 여러 줄, 빈 줄로 끝, `\r\n`, 청크가 줄 중간에서 끊김)을 다뤄야 한다. 100줄 안쪽이지만 청크 경계 시험이 필요하다.
- 판단: `eventsource-parser`를 쓴다. 의존이 하나 늘지만 줄 규칙 분할은 우리가 틀리기 쉬운 부분이다. 우리 이벤트(이름 있는 JSON)는 파서가 주는 `event`와 `data`를 `JSON.parse`로 받아 쓴다. 이 서비스의 언어 처리 금지 원칙과도 무관하다(파서는 바이트 분할만 한다).
- [미확인] 이 PC에서 FastAPI의 실제 SSE 응답을 이 파서로 읽는 시험은 하지 않았다. 가짜 `ReadableStream` 응답으로 Vitest 단위 시험부터 쓰면 된다.

## 6. 시험 (질문 5)

### 6.1 컴포넌트 시험

- Vitest 5.1.2 + jsdom 31.0.1 + `@testing-library/react` 16.3.3 + `@testing-library/user-event` 14.6.13(+ peer인 `@testing-library/dom` 10). Vitest는 Vite 설정을 그대로 쓴다 [실측: peer 범위만 확인, 이번에 Vitest를 돌리지는 않음].
- axe 연결: `vitest-axe`는 0.1.0(2022-10) 이후 갱신이 없다 [실측: 레지스트리]. `jest-axe` 11.0.0(2026-07-26)은 Jest 예제만 있다 [문서] <https://github.com/nickcolley/jest-axe>. 가장 단순한 길은 `axe-core` 4.14.1을 Vitest에서 직접 `axe.run(container)`로 부르는 작은 보조 함수다 [미확인: 직접 해 보지 않음].
- **jsdom에서는 색 대비 검사가 안 된다**(jest-axe README: "Color contrast checks do not work in JSDOM") [문서] 같은 쪽. 대비는 실제 브라우저의 Playwright 시험에서 본다.
- Vitest 브라우저 모드(`@vitest/browser-playwright`)도 있다(peer 목록에 있음 [실측]). 이번에는 보지 않았다 [미확인].

### 6.2 E2E: Playwright Node 대 Python

| 항목 | Playwright for Python | Playwright Node(@playwright/test) |
|---|---|---|
| 기존 시험과의 결합 | `pytest`와 Testcontainers Keycloak, 앱 기동을 같은 pytest 세션에서 쓴다 | 별도 러너. Keycloak 컨테이너와 앱을 Node 쪽에서 띄우거나 pytest가 외부에서 띄워야 함 |
| 패키지 | `playwright` 1.65.2, `pytest-playwright` 0.10.0 (PyPI) | `@playwright/test` 1.65.1 |
| axe | `axe-playwright-python` 0.1.9. axe 4.14.0이 휠 안에 들어 있어 Node 불필요 [실측] | `@axe-core/playwright` 4.14.1. 엄격 CSP 아래에서 세 엔진 모두 주입·실행됨 [실측] |
| 추가 언어·도구 | 없음 | Node 도구가 이미 프런트 빌드로 있어 새로울 것은 적음 |

- `@axe-core/playwright`는 `browser.newContext()`로 만든 페이지만 받는다(`newPage()` 직접 호출은 오류) [실측].
- 판단: **E2E는 Playwright for Python**. 앞선 조사의 결론(`axe-playwright-python`)과 같다. 로그인(Keycloak), `__Host-` 쿠키, CSRF, SSE 턴은 모두 서버 쪽 시험과 같은 fixture를 쓰는 편이 유지가 쉽다.
- [미확인] `axe-playwright-python` 0.1.9가 `script-src 'self'` 아래에서 axe를 주입해 도는지는 Python으로 직접 돌려 보지 않았다. 같은 CSP에서 Node 쪽 `@axe-core/playwright`는 도는 것을 확인했다. Playwright의 `evaluate`는 CSP와 별개로 동작한다고 알려져 있지만 문서에서 확인하지 못했다.

### 6.3 이 PC의 브라우저 실행 문제와 Docker 이미지

- 앞선 조사: 이 PC(WSL2)에는 브라우저 실행 라이브러리가 없고 설치에 `sudo` 암호가 필요했다.
- [실측] 현재 사용자는 `docker` 그룹이고 Docker 28.5.1이 있다. `mcr.microsoft.com/playwright:v1.65.1-noble`(3.67 GB)을 받아 `docker run --rm --init --ipc=host`로 Chromium, Firefox, WebKit을 모두 띄우고 페이지를 열어 axe까지 돌렸다. `sudo` 없이 됐다. 첫 이미지 받기는 10분 넘게 걸렸다.
- 공식 문서: 이미지는 기본 root로 돌고 그러면 Chromium 샌드박스가 꺼진다. 신뢰하는 사이트의 E2E에는 괜찮다고 한다. `--ipc=host`와 `--init`를 권한다 [문서] <https://playwright.dev/docs/docker>. 이미지의 Playwright 버전과 프로젝트의 버전이 다르면 브라우저를 못 찾으니 같은 버전으로 고정한다.
- Python용 이미지는 `mcr.microsoft.com/playwright/python:v1.65.2-noble`(태그 존재 확인 [실측]). 이미지에 `playwright` 패키지는 없어서 `pip`로 따로 깔아야 한다 [문서] <https://playwright.dev/python/docs/docker>.
- 이 방식의 시험 구조: 앱·Keycloak·시험 러너를 컨테이너 네트워크에서 함께 돌리는 방식(이미지 안에서 pytest)이 가장 단순하다. Testcontainers가 Docker 소켓을 쓰므로 시험 러너 컨테이너에 소켓을 줄지 여부는 결정해야 한다 [미확인: 이번에 구성해 보지 않음].
- **WebKit이 `http://localhost`에서 `Secure`·`__Host-` 쿠키를 받는지는 이번에도 확인하지 못했다**(이번 실험은 쿠키를 쓰지 않음). 자체 서명 https 방식과 함께 E2E 단계에서 확인할 일이다 [미확인].
- 이 실험의 axe 위반(`landmark-one-main`, `region`, `document-title` 등)은 제목 하나뿐인 시험용 페이지라서 나온 것이다. 도구 동작 증거로만 쓴다.

## 7. npm 파일 고정과 Docker 빌드 (질문 6)

### 7.1 규칙

- `package-lock.json`을 커밋하고, 설치는 `npm ci`(잠금 파일을 그대로 설치, 어긋나면 실패)만 쓴다.
- `.npmrc`에 `ignore-scripts=true`. [실측] 이번 실험의 모든 설치를 `--ignore-scripts`로 했고 `vite build`와 `react-router build`가 그대로 됐다. 설치 스크립트가 필요한 의존이 생기면 그 하나만 따로 허용한다.
- `.npmrc`에 `save-exact=true`로 `package.json`에 정확한 버전을 적는다 [문서] <https://docs.npmjs.com/cli/v11/using-npm/config>.
- **최소 공개 후 경과일**: `min-release-age=<일>`: "주어진 일수보다 오래 전에 공개된 버전만 설치한다" [문서] 같은 쪽. npm CHANGELOG에는 11.10.0(2026-02-11)에서 추가된 것으로 나온다 [문서] <https://github.com/npm/cli/blob/latest/CHANGELOG.md>. **이 PC의 npm은 11.9.0이라 이 설정이 없다**(`npm help config`에 항목 없음 [실측]). 이미지 빌드에서 npm을 `>=11.10`으로 고정하거나(npm 11.21.3, 12.2.3이 레지스트리에 있음 [실측]) 대안으로 `before=<날짜>`를 쓴다. 참고로 `npm ci`는 잠금 파일 버전을 쓰므로 이 설정은 주로 의존을 새로 넣거나 올릴 때 효과가 있다.
- `npm audit --audit-level=high`를 시험·CI의 한 단계로 둔다(`audit-level`은 종료 코드를 바꾸는 최소 등급 [문서] 같은 쪽).
- Dependabot·Renovate 같은 자동 갱신은 이번 범위가 아니다.
- 의존 수: 데이터 모드 실험 `npm install`은 27개, 프레임워크 모드는 85개 패키지였다 [실측]. 데이터 모드가 의존 표면도 작다.

### 7.2 Docker 다단계 빌드 초안

[미확인: 이번에 이 Dockerfile을 빌드해 보지 않음. 구조 제안이다.]

```
FROM node:24-<고정 태그 또는 다이제스트> AS web
WORKDIR /web
COPY web/package.json web/package-lock.json web/.npmrc ./
RUN npm ci --ignore-scripts
COPY web/ ./
RUN npm run build          # vite build → dist/

FROM python:<버전> AS app
...
COPY --from=web /web/dist /app/static
```

- 결과물은 `dist/index.html`과 `dist/assets/*`(내용 해시 이름) 뿐이다. FastAPI가 정적 파일로 주거나(경로 `/assets`), 뒷 단계에서 nginx가 직접 준다.
- 해시 이름 파일은 오래 캐시해도 되고 `index.html`만 `no-cache`로 두면 된다. 지금 `NoStoreMiddleware`가 `/healthz`·`/readyz` 말고 모든 응답(정적 파일 포함)에 붙으니(이월 문서의 열린 문제), 정적 파일 캐시 정책은 따로 정해야 한다.
- 클라이언트 경로(`/session/...`)가 있으면 모르는 경로를 `index.html`로 돌려주는 규칙이 필요하다(React Router 문서가 호스트 설정으로 같은 말을 한다 [문서] <https://reactrouter.com/how-to/spa>). 이 서비스의 서버 경로(`/api`, 로그인 콜백 등)와 겹치지 않게 접두사를 나눠야 한다 [미확인: 실제 경로 설계는 보지 않음].
- 빌드 단계는 최종 이미지에 들어가지 않으므로 Node와 `node_modules`는 운영 이미지에 없다.

## 8. TypeScript 타입 생성 (질문 7)

- 표준은 **`openapi-typescript`**: OpenAPI 3.0·3.1 스키마를 TypeScript 타입으로 바꾼다. Node만 필요(Java 불필요, 실행 중인 서버 불필요). `npx openapi-typescript ./schema.yaml -o ./schema.d.ts` [문서] <https://openapi-ts.dev/introduction>. 호출 클라이언트로는 같은 계열의 `openapi-fetch` 0.17.0이 있다.
- FastAPI는 `/openapi.json`을 낸다(이 앱은 `expose_api_docs`가 켜졌을 때만, `src/openit/interfaces/api/app.py`). 권장 흐름은 서버 코드에서 스키마 파일을 `app.openapi()`로 뽑아 커밋하고, 타입 파일을 거기서 생성해 커밋하고, 시험이 "스키마와 생성 타입이 최신인가"를 검사하는 것이다 [미확인: 이 흐름 자체는 공식 문서가 아니라 일반 관행으로 적음].
- [실측] 간단한 OpenAPI 3.1 JSON으로 7.13.0이 `.d.ts`를 만들었다. 앞서 말한 peer 충돌은 `overrides`로 해결된다(2.2절).
- **SSE 이벤트는 OpenAPI에 타입이 안 담긴다.** `text/event-stream` 응답 본문은 스키마로 쓸 수 없으니 `waiting`/`token`/`done`/`error`의 JSON 모양은 Pydantic 모델을 응답 `responses`나 별도 스키마 컴포넌트로 노출시켜야 생성 타입에 들어온다 [미확인: FastAPI가 이 모델을 스키마에 넣는 구체 방법은 보지 않음].
- 호출은 `openapi-fetch`를 쓰지 않고 직접 `fetch` 보조 함수 하나로 해도 된다. 쿠키·CSRF 헤더 처리가 한 곳에 모이는 편이 이 서비스에 맞다. 판단은 구현 때 한다.

## 9. 권고 구성

| 부분 | 선택 | 한 줄 이유 |
|---|---|---|
| 런타임 | react / react-dom 19.3.1 | 현재 최신, RSC 서버 패키지 없는 클라이언트 SPA |
| 빌드·개발 서버 | vite 8.4.0 + @vitejs/plugin-react 6.3.0 | 인라인 스크립트 0개, 세 엔진에서 엄격 CSP 통과 [실측] |
| 라우터·데이터 | react-router 8.5.3, 데이터 모드(`createBrowserRouter`) | 라우팅·loader·action·대기 상태를 하나로 덮고 서버 상태 라이브러리가 필요 없음 |
| 언어 | typescript 6.0.3 | typescript-eslint(`<6.1`)와 openapi-typescript 범위 때문. 7.0.2는 보류 |
| 컴포넌트 | 네이티브 요소 + 직접 쓴 CSS, 복합 위젯이 필요하면 react-aria-components 1.22.1 | `<style>`을 넣으므로 예외 처리가 필요(6단계에서 바로잡음, ADR 0013), 접근성 동작을 맡음 |
| SSE | fetch + eventsource-parser 4.1.3 | 줄 규칙 분할을 직접 쓰지 않음 |
| 타입 | openapi-typescript 7.13.0 (`overrides`로 peer 해결) | FastAPI 스키마에서 타입 생성 |
| 단위·컴포넌트 시험 | vitest 5.1.2 + jsdom 31.0.1 + @testing-library/react 16.3.3 + user-event 14.6.13 + axe-core 4.14.1 | Vite 설정 공유. 대비 검사는 jsdom에서 불가 |
| E2E·접근성 | Playwright for Python 1.65.2 + pytest-playwright 0.10.0 + axe-playwright-python 0.1.9, `mcr.microsoft.com/playwright/python:v1.65.2-noble` | 기존 pytest·Testcontainers Keycloak과 한 세션, 이 PC에서 sudo 없이 세 엔진 실행 |
| 린트 | eslint 10.16.0 + typescript-eslint 8.74.0 + eslint-plugin-react-hooks 7.1.1 | jsx-a11y는 eslint 10을 peer로 받지 않아 뺌(axe 시험이 대신함) |
| 파일 고정 | package-lock.json + `npm ci --ignore-scripts` + `.npmrc`(save-exact, min-release-age) + `npm audit` | 공급망 방어. npm은 11.10 이상으로 고정 |

**주된 대안**: React Router 프레임워크 모드 `ssr:false`(@react-router/dev 8.5.3). 타입 있는 경로와 코드 분할이 공짜로 따라오지만, 인라인 스크립트 4개 때문에 빌드 후 `index.html`에서 해시를 계산해 CSP에 넣는 후처리가 필요하다(해 보지 않음). 부차적 대안: 린트에 jsx-a11y를 꼭 쓰려면 ESLint 9.39.5(지원 종료 표시)로 내리고 TypeScript 6.0.3과 함께 쓴다 [실측: 이 조합의 설치는 됨].

## 10. 확인하지 못한 것

- 프레임워크 모드 SPA에서 인라인 스크립트 해시를 빌드 후 처리로 CSP에 넣는 방법이 실제로 되는지.
- `vite dev`(개발 서버)가 CSP 아래에서 어떻게 도는지.
- React Aria Components를 실제로 그린 페이지의 CSP 시험, React Aria의 CSP 공식 설명.
- `axe-playwright-python`이 `script-src 'self'` 아래에서 axe를 주입해 도는지(Node 쪽은 확인).
- WebKit이 `http://localhost`에서 `Secure`·`__Host-` 쿠키를 받는지, 자체 서명 https 방식.
- Testcontainers를 쓰는 시험 러너를 Playwright 이미지 안에서 돌릴 구성(Docker 소켓 전달).
- TypeScript 7의 타입 검사 동작, Vitest 실제 실행, Vitest 브라우저 모드.
- 뒤따른 RSC CVE(55184, 67779, 55183, 23864)별 고친 버전.
- 7.2절 Dockerfile 빌드, FastAPI 정적 서빙·SPA 경로 규칙, SSE 응답을 `eventsource-parser`로 읽는 실제 시험.
- FastAPI가 SSE 이벤트 모델을 OpenAPI 스키마에 넣는 구체 방법.
- action 뒤 loader 재검증의 공식 설명 확인.
