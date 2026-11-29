# 웹 화면 도구 조사: htmx, 직접 쓴 스크립트, CSS, 브라우저 시험, 파일 고정

조사일: 2026-11-29. 6단계(웹 화면)에서 쓸 화면 도구를 고르기 위한 조사다. 이미 정해져서 다시 묻지 않은 것: FastAPI + Jinja2 서버 렌더링, 토큰은 서버만 가짐(ADR 0002), 턴은 POST 응답의 SSE(ADR 0008), 엄격한 CSP와 외부 자원 없음, "큰 표준 도구 하나" 원칙(요구사항 §0), 한국어 하나, WCAG 2.2 AA + axe-core 시험, 최신 Chrome·Edge·Safari·Firefox·휴대폰 브라우저(§10).

**확인 표시**
- **[실측]** 이번에 파일을 내려받아 읽거나 실행해 확인함
- **[문서]** 공식 문서나 레지스트리 정보만 읽음
- **[미확인]** 확인하지 못함

## 1. 결론

1. **htmx 4는 2026-08-28에 4.0.0이 나왔고 현재 4.0.2다. 그러나 npm `latest` 태그는 아직 2.0.11이고 4.x는 `next`다.** 팀이 2027년 초까지 그렇게 둔다고 밝혔다.
2. **htmx 4의 SSE 확장(`hx-sse`)은 POST 응답의 `text/event-stream`을 읽는다.** 그러나 이 서비스의 이벤트 모양(이름 있는 JSON 이벤트)으로는 글자가 화면에 들어가지 않는다. 이름 있는 이벤트는 DOM 이벤트로만 올라가고, 끼워 넣기(swap)는 이름 없는 `data:` 이벤트에서만 일어난다. 그래서 htmx로 글자를 넣으려면 웹 전용 경로가 필요하고, 그 경로가 보내는 HTML 조각은 서버가 이스케이프해야 한다. 공백만 있는 토큰이 버려질 위험도 있다(2.3절).
3. **CSS는 직접 쓰는 쪽이 낫다.** KRDS는 npm 패키지(`krds-uiux`)로 받을 수 있고 Node 없이 파일만 가져다 쓸 수 있다. 그러나 라이선스 문구가 두 곳에서 다르고, 공식 CDN 빌드는 외부 주소를 부르고, WCAG 2.2 AA를 주장하는 공식 문구를 찾지 못했다(4장).
4. **브라우저 시험은 Playwright for Python + `axe-playwright-python`이다.** 이 패키지가 axe-core를 안에 담고 있어 Node가 필요 없다(5장). 이 PC(WSL2)에는 브라우저 실행 라이브러리가 없어 지금은 못 돌린다.
5. **외부 JS/CSS는 파일을 저장소에 넣고, 출처 주소와 해시를 적은 목록 하나와 해시를 검사하는 시험 하나로 고정한다.** 실제로 htmx 4.0.2로 해 보니 npm이 공개한 해시와 맞았다(6장).

## 2. htmx

### 2.1 버전과 상태

| 항목 | 값 | 출처 |
|---|---|---|
| npm `latest` | 2.0.11 (2026-09-22) | [실측] <https://registry.npmjs.org/htmx.org> |
| npm `next` | 4.0.2 (2026-11-18) | [실측] 같은 곳 |
| 4.0.0 | 2026-08-28 | [실측] 같은 곳 |
| 4.0.1 | 2026-11-01 | [실측] 같은 곳 |
| 라이선스 | BSD-0-Clause | [실측] 4.0.2 `package.json` |
| 4.x 공식 발표 | "4.0.0 is released" | [문서] <https://four.htmx.org/announcements/2026-08-28-htmx-4.0.0-is-released> |
| `latest` 태그 | 4.0은 2027년 초까지 `next`로 둠 | [문서] 같은 발표 |
| SSE 확장 패키지 (2.x) | `htmx-ext-sse` 2.2.4 (2025-10-18) | [실측] <https://registry.npmjs.org/htmx-ext-sse> |

- 4.0.0은 알파 8개와 베타 6개를 거쳐 2026-08-28에 나왔다. 정식 판이 맞다. 다만 2.0.11이 그 뒤인 2026-09-22에 나왔다. 2.x도 계속 고쳐진다.
- 4.x는 요청을 `fetch`로 보내고, 확장 만드는 방식과 이벤트 이름이 2.x와 다르다(`htmx:beforeRequest`가 `htmx:before:request`로). 이전 호환 확장 `htmx-2-compat`이 있다. [문서] <https://four.htmx.org/migration-guide-htmx-2> (검색 결과에 나온 요약, 본문은 못 읽음)

### 2.2 POST 응답의 SSE

- **2.x `htmx-ext-sse` 2.2.4는 `EventSource`를 쓴다.** [실측] 내려받은 `sse.js`에 `createEventSource`가 있다. `EventSource`는 GET만 되므로 이 서비스의 POST 스트림은 못 읽는다.
- **4.x `hx-sse` 확장(`dist/ext/hx-sse.js`)은 `fetch` 응답 본문을 직접 읽는다.** [실측] htmx.org 4.0.2 패키지 `dist/ext/hx-sse.js`. 요청 방식과 상관없이 응답의 `Content-Type`에 `text/event-stream`이 있으면 확장이 가로채 읽는다(`htmx_before_response`). 그래서 `hx-post`로 보낸 요청의 SSE 응답도 읽는다. 자기 SSE 파서를 갖고 있고, 요청에 `Accept: text/html, text/event-stream`을 덧붙인다.
- **이름 있는 이벤트는 끼워 넣지 않는다.** [실측] 같은 파일: `event:`가 있으면 `htmx.trigger(element, 이벤트이름, {data, id})`로 DOM 이벤트만 올리고 `continue`한다. 끼워 넣기(`htmx.swap`)는 `event:`가 없는 메시지에서만 일어난다.
- 지금 API(`src/openit/interfaces/api/turns.py`)는 `waiting`, `token`(`{"text": …}`), `done`(`{"reply", "status"}`), `error`(`{"kind", "counted", "retryable", "failure_streak", "status"}`)를 모두 이름 있는 JSON 이벤트로 보낸다. 그대로면 htmx는 글자를 넣지 못하고, 이벤트를 받아 `textContent`에 넣는 스크립트는 직접 써야 한다. `hx-on:token="…"`로 하면 `new Function`을 쓰므로 CSP에 `unsafe-eval`이 필요하다(2.4절). 그래서 직접 쓴 외부 스크립트에서 `addEventListener`로 받아야 한다.
- **htmx로 글자를 직접 넣으려면 웹 전용 경로가 필요하다.** 그 경로는 이름 없는 `data:`에 HTML 조각을 보내야 한다. FastAPI는 `ServerSentEvent(raw_data=…)`로 JSON 인코딩 없이 보낼 수 있다. [실측] 설치된 fastapi 0.165.0 `fastapi/sse.py`. 이 경우 ADR 0008이 말한 "웹 전용 경로"에 해당한다.
- **위험(소스 읽기만, 실행은 안 함):** SSE 끼워 넣기에는 `swapEmpty:false`가 강제로 붙는다. 그리고 `#processMainSwap`은 조각에 요소가 없고 `textContent.trim()`이 비면 끼워 넣기를 건너뛴다. 그러므로 공백만 있는 토큰(`" "`)은 화면에 안 들어갈 수 있다. [실측-소스] htmx 4.0.2 `dist/ext/hx-sse.js`, `dist/htmx.js`의 `#processMainSwap`. 한국어는 띄어쓰기 토큰이 따로 나올 수 있어 실제 영향이 있을 수 있다. [미확인] 실행해 보지 않았다.

### 2.3 글자를 넣는 방식과 이스케이프

- 끼워 넣기는 응답 문자열을 HTML로 해석한 뒤 DOM에 붙인다. 기본은 `innerHTML` 방식이다. [실측-소스] `htmx.js` `#parseSwapSpec`, 끼워 넣기 분기. `textContent` 방식(`hx-swap="textContent"`)도 있지만, 먼저 HTML로 해석한 조각의 `textContent`를 쓴다. 그래서 `<b>`처럼 생긴 글자는 이스케이프하지 않으면 사라지거나 태그로 먹힌다.
- 결론: htmx로 넣는 모든 글자는 **서버가 HTML로 이스케이프한 조각**이어야 한다(Jinja2 자동 이스케이프). 일반 글자를 그대로 보내 넣는 방식은 없다. 요구사항 이월 문서의 "글자는 `textContent`로, `innerHTML`은 안 쓴다(ASVS 3.2.2)"는 htmx 끼워 넣기로는 지켜지지 않고, 스크립트가 직접 `textContent`에 넣어야 지켜진다.
- 요청 본문은 폼 인코딩이 기본이고 JSON 인코딩 옵션은 코어에 없다. [실측-소스] `htmx.js`에서 `application/json`을 찾을 수 없음. 지금 `TurnRequest`는 JSON 본문이다. 웹 전용 경로가 폼을 받아야 한다. 이월 문서 R14는 쿠키 경로에서 `Form()`을 금지하므로 `csrf_token_from` 같은 제한된 읽기 함수를 써야 한다.

### 2.4 CSP

- **`unsafe-eval`:** htmx 4 코어는 `hx-on:`, `hx-vals`의 `js:`, `hx-confirm`의 `js:`, `hx-trigger`의 필터 식에서만 `new Function`을 쓴다. [실측-소스] `htmx.js`의 `#executeJavaScript` 호출 위치(521, 572, 811, 1730, 1887줄). 이 속성들을 안 쓰면 `unsafe-eval` 없이 돈다. 공식 확장 `hx-csp`는 `safeEval`로 이런 속성도 nonce 방식으로 돌리고, 모든 htmx 요소에 `hx-nonce`를 요구한다. [실측-소스] `dist/ext/hx-csp.js` 머리말
- **인라인 스크립트:** `<meta name="htmx-config">`는 스크립트가 아니라 CSP와 무관하다. 응답 조각 안의 `<script>`는 htmx가 다시 만들어 붙이고 `inlineScriptNonce` 설정이 있으면 nonce를 붙인다. [실측-소스] `#processScripts`. 조각에 `<script>`를 안 넣으면 된다.
- **인라인 스타일:** 표시자 CSS는 `<style>`이 아니라 `adoptedStyleSheets`(`new CSSStyleSheet()`)로 넣는다. `includeIndicatorCSS: false`로 끌 수 있다. [실측-소스] `#initRequestIndicatorCss`. `adoptedStyleSheets`가 `style-src`에 걸리는지는 확인하지 않았다. [미확인] 끄면 문제가 없다.
- 2.x는 `allowEval` 설정(기본 `true`), `inlineStyleNonce`가 있다. [실측-소스] 2.0.11 `dist/htmx.js` 154, 172줄. 2.x는 `<style>`을 만들 때 nonce를 붙이는 방식이다(5137줄).

### 2.5 오류 응답(401/403/409/422/429 problem+json)

- **4.x는 4xx·5xx 응답도 기본으로 끼워 넣는다.** [실측-소스] `htmx.js` 203줄 `noSwap: [204, 304]`뿐이다. 그래서 `application/problem+json` 본문(JSON 글자)이 대상 요소에 HTML처럼 들어간다. 400 이상이면 `htmx:response:error` 이벤트가 오른다(601줄). 상태별로 막으려면 `hx-status:4xx="swap:none"` 같은 속성을 쓴다(`#handleStatusCodes`, 2268줄 근처). 2.x는 기본으로 4xx·5xx를 끼워 넣지 않는다. [미확인] 2.x 기본값은 이번에 소스로 확인하지 않았다.
- 이월 문서에 적힌 "401은 다시 로그인, 403은 승인 안 됨/CSRF, 409는 처리 중, 422는 입력 오류, 429는 `Retry-After`"는 htmx가 알아서 해 주지 않는다. `htmx:response:error` 처리기를 직접 써야 하고, 그 처리기는 외부 스크립트여야 한다(`hx-on:`은 eval).
- **스트림이 시작된 뒤의 오류**는 `error` 이벤트로 오므로 상태 코드가 200이다. 위 처리와 따로 다룬다.

## 3. htmx 말고 서버 렌더링을 유지하는 방법

### 3.1 Datastar

- GitHub 최신 릴리스 v1.0.5 (2026-11-09). [실측] <https://api.github.com/repos/starfederation/datastar/releases/latest>. npm `@starfederation/datastar`는 1.0.0-beta.11(2025-03-30)에서 멈춰 있다. [실측] <https://registry.npmjs.org/@starfederation/datastar>. 파일은 GitHub나 jsDelivr에서 받아야 한다. Python SDK `datastar-py` 1.0.3. [실측] <https://pypi.org/pypi/datastar-py/json>
- `@post()`는 JSON 본문을 기본으로 보내고, 4xx·5xx는 `datastar-fetch` 이벤트의 `error`로 알린다. [문서] <https://data-star.dev/reference/actions>
- **기본은 `Function()` 생성자를 써서 CSP에 `unsafe-eval`이 필요하다.** `data-nonce`를 쓰는 CSP 모드가 있지만 "표현식은 신뢰 못 하는 내용에 안전하지 않다"고 적혀 있다. [문서] <https://data-star.dev/reference/security>
- 서버가 Datastar 고유 이벤트(`datastar-patch-elements` 등)를 보내야 한다. 지금 API 이벤트와 다르므로 웹 전용 경로가 필요하다. 화면 상태를 `data-*` 표현식으로 두는 방식이라 표현식 안전 문제가 늘어난다. 이 서비스 화면(대화 + 문진표)에서 htmx보다 나을 점을 찾지 못했다.

### 3.2 직접 쓴 `fetch` + `ReadableStream` (라이브러리 없음)

- 브라우저의 `EventSource`는 GET만 된다(ADR 0008). `fetch` 응답 본문의 `getReader()`로 읽으면 POST SSE를 읽을 수 있다. 이월 문서도 이 방식을 정해 두었다.
- **표준 파서가 필요한가:** 서버가 우리 것이면 필수는 아니다. FastAPI의 SSE 출력은 `event:`·`data:` 줄 + 빈 줄이고, 줄이 하나로 강제되며(`ServerSentEvent`가 `event`·`id`의 줄바꿈을 거부), 지켜보기용 주석(`: ping`)이 섞일 수 있다. [실측] fastapi 0.165.0 `fastapi/sse.py`, `routing.py`에 `KEEPALIVE_COMMENT`. 이벤트 구분은 빈 줄이고 조각이 중간에서 끊길 수 있으므로 버퍼가 필요하다. 그 정도의 파서는 30줄 안팎이다.
- 표준 파서를 쓰고 싶다면: `eventsource-parser` 4.1.3 (MIT, 2026-10-25). WHATWG SSE 명세 파서이고 `fetch` 스트림에 쓰는 용도다. [실측] <https://registry.npmjs.org/eventsource-parser> (압축 해제 98 KB는 소스 맵 등을 포함한 크기라 코드 크기가 아님. 번들 크기 [미확인]). `@microsoft/fetch-event-source`는 2021-04-25 이후 갱신이 없다. [실측] <https://registry.npmjs.org/@microsoft/fetch-event-source>
- **오류:** `fetch`는 상태 코드를 스트림 전에 주므로 `response.ok`가 아니면 `response.json()`으로 problem+json을 읽고 상태별 문구를 보인다. 스트림 중간에 끊기면 `error` 이벤트가 없이 `reader.read()`가 실패하거나 끝나므로, 이월 문서대로 `/messages`를 다시 불러온다.
- **CSP·이스케이프:** 외부 `.js` 파일 하나이므로 `script-src 'self'`로 충분하고 eval이 없다. 글자는 `textContent`로 넣는다.

## 4. CSS

### 4.1 KRDS

- 공식 npm 패키지 `krds-uiux` 1.1.0 (2026-01-12), 관리자 이메일 `uiux@nia.or.kr`, `package.json` 라이선스 ISC. [실측] <https://registry.npmjs.org/krds-uiux>. 소스 저장소: <https://github.com/krds-uiux/krds-uiux> (GitHub API는 라이선스 파일을 못 찾았다고 답함 [실측]).
- 구성(압축 해제 [실측]): `resources/cdn/krds.min.css` 594 KB, `krds.min.js` 188 KB, `resources/css/component/component.css` 542 KB, `resources/js/component/ui-script.js` 96 KB, 글꼴 `PretendardGOV` 3종(woff/woff2), SVG 아이콘 91개, SCSS 원본, 디자인 토큰 CSS(51 KB).
- **라이선스가 일치하지 않는다.** `package.json`은 ISC인데 `README.md`는 "본 패키지는 KRDS 이용약관을 따름"이라 하고 저작권 정책 페이지(<https://www.krds.go.kr/html/site/utility/utility_06.html>)를 가리킨다. 공식 누리집 하단은 "© 2023 Ministry of the Interior and Safety. All rights reserved."다. [문서] <https://www.krds.go.kr/html/eng/utility/utility_04.html>. **저작권 정책 페이지의 본문은 읽지 못했다.** [미확인] 재배포·수정 허용 여부, 글꼴 라이선스를 확정하지 못했다.
- **접근성:** 공식 영문 안내는 "접근성 기준을 지키도록 돕게 설계됨"이라고만 한다. WCAG나 KWCAG 버전과 등급은 적혀 있지 않다. [문서] <https://www.krds.go.kr/html/eng/utility/utility_01.html>. WCAG 2.2 AA를 보장하는 공식 문구는 찾지 못했다. [미확인] 컴포넌트별 접근성 표에 대한 2차 자료 설명은 있으나 공식 근거가 아니다.
- **CDN 빌드를 그대로 쓰면 외부 주소를 부른다.** [실측] `krds.min.css`에 `url(https://www.krds.go.kr/resources/img/component/icon/…)`이 있다. 요구사항의 "외부 자원 없음(ASVS 14.2.3)"과 부딪힌다. 상대 경로를 쓰는 `resources/css/*`를 써야 하고, 그러려면 파일 배치를 맞춰야 한다(`url(../../img/component/icon/…)`).
- 자바스크립트는 `ui-script.js`가 메뉴·탭 등을 `style.` 속성으로 조작한다. [실측] CSS 개체 모델로 스타일을 바꾸는 것은 일반적으로 `style-src`에 안 걸리지만 이번에 브라우저로 확인하지는 않았다. [미확인]
- **판단:** 이 서비스 화면은 대화 창, 폼 한 장, 버튼, 탭 정도다. 540 KB짜리 CSS에서 쓰는 부분은 아주 작고, 라이선스와 접근성 근거가 확정되지 않았고, 외부 주소 때문에 손질이 필요하다. KRDS가 줄 이익(공공 서비스의 일관된 모양)이 비용보다 작다고 본다. 나중에 모양을 맞추고 싶으면 디자인 토큰(색·간격)만 참고하는 쪽이 낫다.

### 4.2 직접 쓰는 CSS

- 한 파일(수백 줄 안팎)로 `prefers-reduced-motion`, 포커스 표시(WCAG 2.4.11, 2.4.13), 목표 크기 24×24 CSS px(WCAG 2.5.8), 대비 4.5:1, 좁은 화면에서 탭으로 바꾸는 `@media` 규칙을 직접 정한다. 이 서비스의 요구는 화면 하나라 범위가 작다.
- 작은 CSS 프레임워크(Pico, Bootstrap 등)는 이번에 조사하지 않았다. [미확인] 필요하면 별도로 조사한다.

## 5. Python에서 브라우저 시험

| 항목 | 값 | 출처 |
|---|---|---|
| `playwright` (PyPI) | 1.65.2 (2026-11-14), Apache-2.0, Python ≥3.10 | [실측] <https://pypi.org/pypi/playwright/json> |
| `pytest-playwright` | 0.10.0 (2026-10-08) | [실측] <https://pypi.org/pypi/pytest-playwright/json> |
| `axe-playwright-python` | 0.1.9 (2026-11-23), Python ≥3.8, `playwright>=1.36` | [실측] <https://pypi.org/pypi/axe-playwright-python/json> |
| 그 안의 axe-core | v4.14.0, MPL-2.0 (파일 `axe.min.js` 652 KB가 휠 안에 있음) | [실측] 휠 내용 |
| axe-core npm 최신 | 4.14.1 (2026-11-16), MPL-2.0 | [실측] <https://registry.npmjs.org/axe-core> |

- **axe를 넣는 방법 둘:**
  1. `axe-playwright-python`의 `Axe().run(page)`. axe-core가 휠에 들어 있어 Node가 필요 없고 `uv.lock`이 해시로 고정한다. `Axe.from_file(경로)`로 다른 axe 파일도 쓸 수 있다. [실측] 휠의 `base.py`. 패키지는 개인 프로젝트(pamelafox)이고 갱신은 2026-11-23까지 이어지고 있다. axe-core 판이 npm 최신보다 한 단계 뒤다(4.14.0 대 4.14.1).
  2. `axe.min.js`를 직접 고정(6장)하고 `page.add_script_tag(path=…)` 후 `page.evaluate("axe.run(...)")`. 이 서비스의 CSP는 `script-src 'self'`이므로 `add_script_tag`는 `page.add_init_script` 또는 `Page`에서 CSP를 우회(`bypass_csp=True`)해야 할 수 있다. `axe-playwright-python`도 같은 문제를 가진다. [미확인] 우리 CSP에서 어느 쪽이 되는지는 실행해 보지 않았다. 시험에서만 `bypass_csp=True`를 쓰는 것이 쉽지만, 그러면 CSP 위반이 시험에서 안 보인다. CSP는 따로 응답 머리글 시험으로 본다.
- **WCAG 2.2 AA 태그:** axe의 `wcag22aa` 태그가 있다(`wcag2a`, `wcag2aa`, `wcag21a`, `wcag21aa`와 함께 쓴다). [문서] <https://raw.githubusercontent.com/dequelabs/axe-core/HEAD/doc/API.md>, Playwright 예시는 2.2 태그를 쓰지 않음 <https://playwright.dev/docs/accessibility-testing>. 자동 검사는 일부만 찾으므로 요구사항 §10대로 점검 목록이 따로 필요하다.
- **CI와 WSL2 요건:**
  - 지원 OS: Debian 12/13, Ubuntu 22.04/24.04/26.04, Windows 11+, **WSL** 포함, macOS 14+. [문서] <https://playwright.dev/python/docs/intro>
  - 설치: `playwright install --with-deps chromium`. 머리 없는 CI는 `--only-shell`로 줄일 수 있다. [문서] <https://playwright.dev/python/docs/browsers>
  - Edge는 `--browser-channel msedge` 또는 `channel="msedge"`이고 설치는 `playwright install msedge`. 전역 설치 위치에 깔려 기존 설치를 덮을 수 있다고 경고한다. [문서] 같은 곳
  - 브라우저는 Chromium, Firefox, WebKit 셋. `--browser`를 여러 번 주면 여러 브라우저로 돈다. [문서] <https://playwright.dev/python/docs/test-runners> **Safari 자체는 못 돌리고 WebKit이 대신**이다. 실제 Safari와 차이가 있을 수 있다. 휴대폰은 `playwright.devices`의 에뮬레이션이다. [미확인] 실제 기기 시험은 못 한다.
  - **이 PC에서 실측:** `playwright 1.65.2`로 세 브라우저를 내려받았지만 실행이 모두 실패했다. 시스템 라이브러리가 없다(Chromium `libnspr4.so`, Firefox `libasound2t64`, WebKit `libgtk-4.so.1`, `libgraphene-1.0.so.0`). 라이브러리 설치(`playwright install-deps`는 `apt`)에 `sudo` 암호가 필요해 하지 못했다. **사용자가 한 번 `sudo` 설치를 해 주어야 이 PC에서 돌릴 수 있다.** 내려받은 파일은 `/tmp` 아래에만 두었고 저장소는 건드리지 않았다.
  - `pytest-asyncio`가 `strict` 모드(`pyproject.toml`)이므로 동기 Playwright는 비동기 시험과 같은 스레드에서 쓰면 안 된다. 동기 `page` 시험은 `async` 아닌 함수로 쓰고, 앱은 별도 스레드나 프로세스의 uvicorn으로 띄운다. [미확인] 이 저장소에서 실제로 맞물리는지는 해 보지 않았다.
- **`__Host-` Secure 쿠키를 localhost에서 시험:**
  - MDN: "`Secure`를 localhost가 설정할 때는 https 요건이 무시된다." `__Host-`는 `Secure` + `Path=/` + `Domain` 없음 + 보안 페이지에서 설정을 요구한다. [문서] <https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Headers/Set-Cookie>. 그러므로 `http://localhost`에서 Chromium과 Firefox가 받는다고 기대할 수 있다. 프로젝트의 쿠키는 `__Host-openit_session` (`secure=True, path="/"`)다.
  - **WebKit이 http localhost에서 `Secure` 쿠키를 받는지 확인하지 못했다.** [미확인] 브라우저 호환표를 읽지 못했고, 이 PC에서 실행도 못 했다. 안 받으면 WebKit만 https가 필요하다.
  - 안전한 방법: 시험용 자체 서명 인증서로 uvicorn을 `--ssl-keyfile/--ssl-certfile`로 띄우고 컨텍스트를 `ignore_https_errors=True`로 연다. 이러면 세 브라우저가 같은 조건이다. [미확인] 이 방법도 이번에 실행해 보지 않았다. 로그인(Keycloak) 연결이 필요한 시험은 Keycloak 컨테이너와 리다이렉트 주소(`OPENIT_PUBLIC_BASE_URL`)를 시험 주소에 맞춰야 한다.

## 6. Node 없이 외부 JS/CSS를 재현 가능하게 고정하기

업계 표준 방식은 "파일을 저장소에 넣고(vendoring), 어디서 받았는지와 해시를 목록에 적고, 해시를 검사한다"이다. 해시 문자열은 W3C 하위 자원 무결성(SRI)과 같은 꼴(`sha384-…` 또는 `sha256-…` 뒤에 base64)로 적으면 읽기 쉽다.

- **받는 곳:** npm 레지스트리의 타르볼(`https://registry.npmjs.org/<이름>/-/<이름>-<판>.tgz`)은 `curl`로 받을 수 있고, 메타데이터에 `dist.integrity`(sha512)가 있다. [실측] htmx.org 4.0.2 타르볼의 sha512가 레지스트리 값과 일치했다. jsDelivr API(`https://data.jsdelivr.com/v1/packages/npm/<이름>@<판>`)는 파일별 sha256(base64)을 준다. [실측] `htmx.min.js`는 `/SW6P+XkR2h1byOGKm2qT5KBkhmaEh6CXogucZvIqr0=`(37,477바이트)로 내려받은 파일의 해시와 일치했고, `ext/hx-sse.min.js`는 5,912바이트다. 이 두 출처가 독립이므로 둘을 맞춰 보면 한 곳이 변조된 경우를 알 수 있다.
- **고정 목록:** 파일마다 `이름, 판, 출처 주소, sha256, 라이선스`를 적은 TOML 파일 하나(예: `src/openit/interfaces/web/static/vendor.toml`). 도구를 새로 만들지 않고, 받는 방법은 문서에 `curl` 한 줄로 적는다.
- **검사:** 목록을 읽어 파일 해시를 비교하는 pytest 시험 하나가 CI의 `uv run pytest`에 들어간다. 파일이 바뀌면 시험이 깨진다.
- **Python 쪽 대안:** 파일이 PyPI 패키지 안에 들어 있으면 `uv.lock`이 해시로 고정한다(axe-core가 그 경우). htmx를 담은 믿을 만한 PyPI 패키지는 찾지 못했다. [미확인] 찾기를 길게 하지는 않았다.
- **서빙:** 고정한 파일은 앱이 `StaticFiles`로 서빙한다. `NoStoreMiddleware`가 정적 파일에도 `no-store`를 붙이므로 캐시 정책은 정해야 한다(이월 문서). 해시가 파일 이름이나 쿼리에 들어가면 SRI `integrity` 속성을 `<script>`에 붙일 수 있다.
- 라이선스: htmx BSD-0-Clause, axe-core MPL-2.0(파일을 수정하지 않고 쓰면 파일 단위 조건만 따르면 된다), KRDS는 4.1절의 이유로 [미확인].

## 7. 접근 방식 비교와 권고

| | A. 직접 쓴 스크립트만 | B. htmx 4 + `hx-sse` | C. htmx 2.0.11 + 직접 쓴 스트림 스크립트 |
|---|---|---|---|
| 외부 파일 | 없음 (axe는 시험용) | `htmx.min.js` 37 KB + `hx-sse.min.js` 6 KB (고정) | `htmx.min.js` (고정) |
| 글자 넣기 | 외부 스크립트가 `textContent` | 웹 전용 경로가 이스케이프한 HTML 조각을 SSE로 보냄, 공백 토큰 위험 | 외부 스크립트가 `textContent` (2.x SSE 확장은 GET 전용이라 못 씀) |
| 문진표 갱신 | `fetch`로 조각 받아 교체 | `hx-get` 등으로 선언 | `hx-get` 등으로 선언 |
| 오류 처리 | 직접 | `htmx:response:error` 처리기 직접 (4xx 기본 swap) | 직접 |
| CSP | 쉬움 | `hx-on` 안 쓰고 표시자 CSS 끄면 됨 | `allowEval:false` 설정 |
| 위험 | 직접 쓴 코드 유지 | `latest` 아님, 2027 초까지 `next`, 이름 있는 이벤트 불가 | htmx를 쓰는 이유가 약함 |
| ADR 0002 | 바꿔야 함 | "htmx(SSE 확장)" 그대로이나 웹 전용 경로 필요 | 부분적으로 바꿈 |

**권고: A(직접 쓴 스크립트)와 직접 쓴 CSS, 시험은 Playwright + `axe-playwright-python`.**

- 이유: 이 화면이 하는 동적 일은 POST SSE 읽기, 글자 이어 붙이기, 턴 뒤에 문진표 조각 다시 받기, 오류 문구 보이기, 로그아웃이다. 이 가운데 가장 큰 일(스트림과 오류)을 htmx가 대신해 주지 못한다(이름 있는 이벤트, 오류 기본 swap, 공백 토큰). htmx를 넣어도 같은 크기의 스크립트를 따로 써야 한다.
- A의 비용: 외부 스크립트 한 파일(스트림 읽기와 `textContent` 넣기 + 조각 교체, 100~150줄 정도로 추정)을 Playwright로 시험한다. 새 외부 파일이 없어 6장의 고정 문제가 시험 도구(axe) 하나로 줄고 CSP가 가장 단순하다.
- "큰 표준 도구 하나" 원칙과는 어긋나 보일 수 있다. 그러나 A는 작은 도구를 이어 붙이는 것이 아니라 도구를 안 쓰는 것이고, 브라우저 표준(`fetch`, `ReadableStream`, `TextDecoder`)이 그 일을 한다. 파서를 표준 라이브러리로 쓰고 싶으면 `eventsource-parser` 하나만 고정한다.
- B는 htmx 4가 `latest`가 되는 2027 초 이후 다시 본다. 문진표 쪽 상호작용이 늘어나면 C가 가장 작은 변경이다.
- KRDS는 쓰지 않는다. 라이선스와 접근성 근거를 사용자가 확정하면 디자인 토큰만 가져오는 것을 검토한다.
- 이 권고는 ADR 0002의 "htmx(SSE 확장)" 문구를 바꾸는 새 ADR을 요구한다(ADR 0008이 이미 6단계에서 다시 본다고 적었다).

## 8. 확인하지 못한 것

- KRDS 저작권 정책 페이지 본문(재배포, 수정, 글꼴 라이선스)과 WCAG 2.2 AA에 대한 공식 문구.
- WebKit이 `http://localhost`에서 `Secure`/`__Host-` 쿠키를 받는지, 자체 서명 https 방식이 세 브라우저에서 되는지(이 PC에 브라우저 실행 라이브러리가 없고 `sudo` 암호가 필요).
- 우리 CSP(`script-src 'self'`) 아래에서 axe 주입 방법 두 가지가 각각 되는지.
- `adoptedStyleSheets`와 CSSOM 스타일 변경이 `style-src`에 걸리는지.
- 공백만 있는 SSE 토큰이 htmx 4에서 실제로 버려지는지(소스 읽기만 했고 실행은 하지 않음).
- htmx 2.x의 4xx·5xx 기본 처리, `eventsource-parser`의 번들 크기, 작은 CSS 프레임워크(Pico 등).
- 요구사항 §0, §4, §6, §10, §11은 읽었지만 이 문서의 어떤 항목이 요구사항 문구와 충돌하는지의 검토는 하지 않았다(설계 단계의 일).
