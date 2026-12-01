# 웹 화면(web/)

문진 서비스의 React 화면이다. 운영에서는 FastAPI 앱이 `npm run build`의 결과(`web/dist`)를 준다.

## 백엔드 없이 화면 개발하기(가짜 API)

명령 두 개면 된다. 서버, Docker, Keycloak, 네트워크 설정은 필요 없다.

```
npm --prefix web ci
npm --prefix web run dev:mock
```

Vite가 알려 주는 주소(보통 `http://localhost:5173`)를 브라우저에서 연다. 화면이 부르는 `/account/…`, `/auth/…` 요청에는 브라우저 안의 가짜 API(MSW 서비스 워커)가 답한다. 문진 대화도 진짜 서버처럼 한 글자씩 흘러 들어온다.

- **로그인:** 처음 화면의 「로그인」을 누르면 Keycloak 대신 개발 서버가 받아, 로그인한 상태로 원래 화면에 돌려보낸다. 「로그아웃」은 처음 화면으로 돌아간다.
- **가짜 API가 모르는 요청은 오류다.** 브라우저 콘솔에 `[MSW] Error: intercepted a request without a matching request handler`와 그 경로가 찍히고, 요청은 실패한다(500). 화면이 새 경로를 부르면 아래 `handlers.ts`에 답을 더한다.

### 상황 바꾸기

화면 왼쪽 아래의 「가짜 API: …」를 열고, 「상황」에서 고른 뒤 「바꾸기」를 누른다. 고른 상황의 처음 자료로 페이지를 다시 읽는다. 앱은 처음 뜰 때 한 번만 로그인 상태를 읽기 때문이다.

| 상황 | 보이는 것 |
|---|---|
| 로그인 전 | 처음 화면. 로그인하면 진행 중 문진이 있다 |
| 승인 대기 | "관리자 승인 후 이용할 수 있습니다." |
| 로그인 서비스 연결 안 됨 | 로그인 서비스에 연결할 수 없다는 알림 |
| 빈 목록 | 시작 화면, 문진 없음 |
| 진행 중 문진 | 대화와 문진표. 보내면 답이 흘러 들어오고 문진표를 다시 읽는다(턴 성공) |
| 끝난 문진 | 목록의 「대화 보기」 |
| 중단된 문진 | "문진이 중단되었어요" |
| 턴 실패 | 보내면 오류 띠 "답을 만들지 못했습니다." |
| 대기열 기다림 | 보내면 "대기 중"이 1.5초 보인 뒤 답 |
| 다시 답하기 | 문진표의 1번 문항 두 개에 「다시 답하기」. 확인 상자 뒤 상담원이 다시 묻는다 |
| 로그인이 곧 끝남 경고 | 몇 초 뒤 로그인이 곧 끝난다는 경고와 「계속 이용」 |
| 로그인 끝남 | 몇 초 뒤 "로그인이 끝났습니다". 그 뒤 가짜 API는 요청을 거절한다(401) |

- 고른 상황과, 그 안에서 만들고 지우고 답한 가짜 문진은 새로고침해도 남는다. 탭의 `sessionStorage`(키 `openit-mock`) 하나에 있고, 탭을 닫으면 사라진다.
- 「처음으로 되돌리기」는 그것을 지우고 처음 상황(로그인 전)으로 돌아간다. 같은 상황을 다시 「바꾸기」 해도 그 상황의 처음 자료로 돌아간다.

### 가짜 응답과 자료가 있는 곳

모두 `web/src/mocks/` 아래에 있다.

- `handlers.ts`: 경로마다의 가짜 응답. 대화의 실시간 전송(SSE)과 거절(401, 403, 404, 409)도 여기 있다.
- `scenarios.ts`: 상황 목록. 각 상황은 이름(`label`)과 처음 자료(`seed()`)다. 상황을 더하려면 여기에 하나 더한다.
- `scenarios.ts`의 `SUGGESTIONS`: 가짜 서버가 문항마다 내주는 추천 응답(칩) 문구. 진행 중인 문진의 현재 문항에만 나온다.
- `state.ts`: 가짜 서버 상태의 모양. 모양을 바꾸면 `VERSION`을 올린다. 그러면 예전 모양으로 저장된 상태는 버리고 새로 시작한다.
- `store.ts`: 상태를 `sessionStorage`에 읽고 쓴다.
- `ScenarioPicker.tsx`: 상황 선택 상자. `browser.ts`가 앱과 따로 붙인다.
- 자료 만들기 함수(`message`, `summary`, `madeUpPage`)는 컴포넌트 시험과 함께 쓰는 `web/src/testData.ts`에 있다. 문진표는 시험 자료 `web/src/questionnaire/fixtures/made-up.json`이다.

### API가 바뀌면 타입 검사가 알린다

가짜 응답은 서버 API에서 만든 타입(`web/src/api/types.ts`, `web/src/api/schema.d.ts`)으로 적는다. 서버 API가 바뀌면 `npm --prefix web run gen:api`로 타입을 다시 만든다. 가짜 응답이 새 API와 맞지 않으면 그때 `npm --prefix web run typecheck`가 실패한다.

### 운영 빌드에는 없다

가짜 API와 선택 상자는 `dev:mock`(Vite 개발 서버의 `mock` 모드)에서만 켜진다. `npm run build`의 결과에는 MSW도, 서비스 워커 파일(`web/mock-public/mockServiceWorker.js`)도 들어가지 않는다. `vite build --mode mock`으로 빌드해도 마찬가지다. 이것은 시험(`src/mocks/build.test.ts`)이 확인한다.

msw를 올린 뒤에는 `npx msw init mock-public --save=false`(`web/`에서)로 서비스 워커 파일을 새로 받는다. 받지 않으면 시험이 알린다.

## 진짜 앱에 붙여 개발하기

```
npm --prefix web run dev
```

지금까지처럼 `/account`, `/auth` 요청을 `127.0.0.1:8000`의 앱(`uv run openit-serve`)에 넘긴다. 앱, Keycloak, 데이터베이스가 떠 있어야 하고, 대화에는 모델 서버도 필요하다.

## 시험과 검사

```
npm --prefix web test                               # 컴포넌트 시험과 가짜 API 시험(Vitest)
npm --prefix web run lint && npm --prefix web run typecheck
npm --prefix web run build
npm --prefix web run check:api                      # 생성된 API 타입이 web/openapi.json과 맞는지
uv run pytest -q -m integration tests/browser/test_mock_mode.py   # dev:mock을 진짜 Chromium(Docker)으로
```
