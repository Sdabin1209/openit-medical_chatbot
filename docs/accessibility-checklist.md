# 접근성 점검 목록 (WCAG 2.2 AA)

요구사항 §10(Q50), 6단계 설계 §7. 화면을 바꾸면 다시 본다.

- **확인**: 2026-11-29, 이 PC의 자동 시험으로 확인한 것. 화면 디자인 개편(Q98, ADR 0018)이 건드린 줄은 2026-11-30에 다시 확인했다(그 줄에 날짜를 적었다).
- **사람 확인 필요**: 자동으로는 알 수 없어 실제 기기와 사람이 해야 하는 것. 아직 아무도 하지 않았다.

시험 브라우저는 Playwright 1.65 도커 이미지의 Chromium, Firefox, WebKit이다. 실제 Safari, Edge, 휴대폰 기기는 아니다.

## 자동 검사 (`tests/browser/test_web_flow.py`, 통합)

환자 한 사람의 전체 이용(가입, 로그인, 승인 대기, 문진, 실패한 턴, 거듭 실패해 중단된 문진, 결과, 삭제, API 키, 로그인 만료, 확인 못 한 로그아웃, 로그아웃)을 Chromium, Firefox, WebKit, iPhone 13 크기 Chromium, 320px 폭 Chromium에서 돌리며 거치는 화면마다 다음을 본다. 30분 비활동으로 지워진 화면은 따로 세 브라우저에서 본다. 아래의 "모든 화면"은 이 시험이 거치는 화면이다. 거치지 않는 것: 불러오는 중과 불러오기 실패, 로그인 서비스 불통, 없는 주소, 끝남·닫힘 문진(중단과 같은 자리에 문구만 다름), 턴의 "대기 중".

| 검사 | 결과 |
|---|---|
| axe `wcag2a`, `wcag2aa`, `wcag21a`, `wcag21aa`, `wcag22aa` (앱 화면) | 위반 0. Firefox는 아래 제한 |
| 창보다 넓은 페이지(가로 스크롤) | 없음 |
| CSP가 거절한 것 | 없음 |
| 화면마다 제목(`<title>`, 2.4.2)이 그 화면을 가리킴(앱 화면) | `화면 이름 - 문진` |
| 브라우저 저장소(local, session, IndexedDB), 스크립트가 읽는 쿠키(앱 화면) | 비어 있음 |

**Firefox의 제한:** Playwright의 Firefox는 문진 화면에서 axe 전체 규칙을 돌리면 자주 죽는다(segfault, libxul의 같은 명령). 같은 이용을 axe 없이 하면 죽지 않았다. 그래서 Firefox는 첫 대화 전의 화면(로그인, Keycloak 로그인·가입, 승인 대기, 빈 목록)에서만 전체 규칙을 돌리고, 그 뒤 화면은 대비(`color-contrast`)만 본다. 나머지 규칙은 Chromium과 WebKit이 모든 화면에서 본다.

### Keycloak 화면에서 나온 것 (앱이 그리는 화면이 아니어서 고치지 않음, 26.8.2)

| 화면 | axe 규칙 | 내용 |
|---|---|---|
| 계정 콘솔 개인 정보 | `label-content-name-mismatch` | 언어 선택 단추의 이름에 보이는 글자가 들어 있지 않다 |
| 계정 콘솔(휴대폰 크기) | `button-name` (critical) | 줄 메뉴(⋮) 단추에 이름이 없다 |

로그인, 가입, 틀린 비밀번호 화면은 위반이 없다. 계정 콘솔에 남은 영어는 `.scratch/phase7-deploy/carryover.md`에 적었다.

## 1. 키보드만으로 모든 일 (2.1.1, 2.1.2)

- **확인:** `test_everything_works_with_the_keyboard_alone`(세 브라우저와 320px)이 Tab, Enter, Escape, 화살표만으로 로그인, 문진 시작, 말 적고 보내기, 문진표 칸으로 가기(좁은 화면은 탭 전환), 삭제 확인 대화 상자(Escape로 닫으면 연 단추로 돌아감), 키 발급·닫기·폐기, 로그아웃을 마친다. 화면 사이는 머리의 메뉴 링크로 옮긴다(주소를 직접 여는 것은 처음 한 번뿐). 320px에서는 좌우로 넘치는 질병 표 칸까지 Tab으로 가서 화살표로 끝까지 넘긴다. 키보드 함정은 없었다. WebKit은 Safari처럼 Tab이 링크를 건너뛰므로 Option+Tab을 썼다.
- **확인:** 좌우로 넘쳐 스크롤하는 문진표 표는 그때만 탭 순서에 들고 이름이 있다(`web/src/questionnaire/QuestionnaireForm.layout.test.tsx`, axe `scrollable-region-focusable`).
- **사람 확인 필요:** 실제 Firefox에서 문진표를 열어 보기(문진을 시작해 몇 문항 답하고 문진표를 본다. Playwright의 Firefox가 axe 아래에서 죽는 화면이다). 실제 Safari(전체 키보드 접근 설정 켬·끔). Keycloak 가입 화면과 계정 콘솔(OTP 설정)을 키보드만으로. 채팅 기록 칸을 화살표로 읽어 올라가기.

## 2. 포커스 순서와 표시 (2.4.3, 2.4.7, 2.4.11)

- **확인:** 위 키보드 시험이 닿은 조작 요소마다 테두리(outline)가 그려지는 것을 본다(로그인 화면은 Keycloak의 것이라 보지 않음). 대비 있는 3px 테두리는 `web/src/styles/base.css`의 `:focus-visible`.
- **확인(2026-11-30, 개편 뒤):** 포커스 표시는 목업의 남색 3px 테두리(`--color-focus`, 강조색과 같은 값)이고 조작 요소에서 2px 떨어져 남색 단추와 구별된다. 흰 바탕·회색 바탕·오류 띠 바탕 위에서 13.3:1, 11.9:1, 12.4:1이다(3:1 이상, `web/src/styles/tokens.test.ts`가 계산하고 "the focus ring"이 강조색과 같은 값임을 본다; 고리와 2px는 `web/src/pages/shell.layout.test.ts` "focus and warning"). 입력칸의 포커스 표시는 이 테두리 하나뿐이다(포커스 때 입력칸 테두리 색을 바꾸던 규칙은 없앴다). 너무 긴 입력칸은 호박색 2px 테두리(`--color-warning`)로 포커스와 다르게 보인다(`web/src/chat/chat.layout.test.tsx` "draws one focus ring on the box, and a too-long box in the warning colour"). 키보드 시험은 Chromium(1280, 320)과 WebKit에서 다시 통과했다(`browser/test_web_flow::test_everything_works_with_the_keyboard_alone` (통합)). 새 상단 막대는 위에 붙지 않아(sticky 아님) 포커스를 가리지 않는다(2.4.11).
- **확인:** 사라지는 요소의 포커스는 갈 곳이 있다: 없어진 문진의 안내 제목, 삭제·폐기 뒤 목록 제목, 키 발급 뒤 비밀값 제목, 닫기 뒤 이름 칸, 보내기 뒤 입력칸, 문진이 끝나면 끝 안내(`web/src/pages/*.test.tsx`). 다른 창의 다시 답하기로 문진표를 새로 읽어 포커스를 가진 다시 답하기 확인 상자가 사라지면 포커스는 문진표(`article.paper`, 탭 순서에는 들지 않음)로 간다. 다른 곳에 있던 포커스는 그대로 둔다(2026-11-30, `web/src/questionnaire/QuestionnaireForm.test.tsx`의 "brings the focus to the form when a new reading takes away the confirmation that held it"과 "leaves the focus where it is …").
- **사람 확인 필요:** 화면마다 Tab 순서가 읽는 순서와 맞는지. 좁은 화면에서 위에 붙는 탭 줄이 포커스를 가리지 않는지(2.4.11). 시간 제한 경고가 보이는 동안은 탭 줄이 붙지 않고 경고 아래로 흐른다(`body:has(.session-warning) .tab-list`); 390px에서 스크롤한 채 겹치지 않음과, 경고가 뜨면 열린 삭제 확인창이 닫힘을 브라우저로 시험한다(`browser/test_web_flow::test_the_expiry_warning_leaves_the_tabs_and_the_questions_reachable` (통합)). 실제 낭독기와 키보드 포커스는 사람이 확인한다. 900px 경계를 넘어 창 크기를 바꾸면 대화 칸이 다시 만들어져 포커스와 조합 중인 글자를 잃을 수 있다(알려진 것).

## 3. 확대 200%와 320px 폭 (1.4.4, 1.4.10)

- **확인:** 1280px, 390px, 320px에서 모든 화면에 페이지 가로 스크롤이 없다. 320px는 1280px 창을 400% 확대한 것과 같은 CSS 폭이다. 확인 대화 상자의 폭은 CSS가 창 안으로 묶는다(`web/src/ConfirmDialog.css`; 처음에는 `web/src/pages/pages.css`, 커밋 `aea2be7`에서 320px로 보고 고침).
- **확인(2026-11-30, 개편 뒤):** 로고 두 개와 제목이 든 상단 막대, 메뉴, 진행 띠(상태 한 줄과 막대), 탭 줄이 함께 있어도 320px와 390px(iPhone 13)에서 가로 스크롤이 없다(`browser/test_web_flow::test_a_patients_whole_visit[chromium-narrow]`, `[chromium-phone]` (통합)). 막대와 메뉴와 띠는 줄을 바꾸고, 560px 아래에서 메뉴는 제 줄을 따로 쓰며 로고가 작아지고, 시작 단추는 폭을 넘지 않는다(`web/src/pages/shell.layout.test.ts`). 560px 아래에서 로그아웃은 테두리 없이 링크처럼 메뉴 링크 셋과 한 줄에 들어, 320px에서도 머리는 두 줄(로고 줄과 메뉴 줄)이다(`web/src/pages/shell.layout.test.ts` "keeps the menu and the logout on one row on a phone"; 브라우저 시험이 320px와 390px에서 메뉴 줄 수를 잰다). 대화 칸 높이의 가정(`--session-height-tabs`, 머리·띠·탭에 16rem)은 320px에서 약 15.3rem으로 맞는다. 글자를 키워 더 차지하면 대화 칸은 최소 높이(20rem)에 닿고 페이지가 세로로 스크롤한다(1.4.10이 허용하는 한 방향).
- **확인:** 320px에서 질병 표(진단·약물치료)는 둘째 열이 잘려 보이고 표 칸 안에서 좌우로 넘긴다. 자료 표라 1.4.10의 예외에 해당하고, 키보드로 넘길 수 있다. 390px 휴대폰 크기에서는 넘치지 않는다.
- **사람 확인 필요:** 실제 브라우저의 200% 확대와 글자만 확대, 휴대폰의 큰 글자 설정. 320px에서 표를 넘기는 것이 알아차릴 만한지.

## 4. 화면 낭독기로 대화와 문진표 읽기 (1.3.1, 4.1.2, 4.1.3)

- **확인(구조만):** 상담원 말은 조각마다가 아니라 끝난 뒤 한 번 알림 영역에 들어간다(`web/src/pages/SessionPage.test.tsx::test_live_region_announces_after_done_only`, 브라우저 시험). 말풍선마다 숨은 "나:", "상담원:"이 있다. 문진표는 행·열 머리가 있는 표이고, 선택한 칸에는 숨은 "선택됨"이 있고 ☐/☑ 글자는 낭독기에 숨긴다(`aria-hidden`)(`web/src/questionnaire/QuestionnaireForm.test.tsx`). 대기, 실패, 끝남은 `status`·`alert`로 알린다.
- **확인(2026-11-30, 개편 뒤, 1.1.1):** 상단 막대의 로고는 `alt="연세대학교"`, `alt="오픈잇"`이고 둘 사이의 선은 숨긴다(`web/src/brand/BrandBar.test.tsx`). 봇 아이콘(시작 화면, 상담원 말풍선 옆)은 꾸밈이라 `aria-hidden`이고 탭 순서에 들지 않는다(`web/src/brand/BotIcon.test.tsx`). 파비콘은 페이지 안의 그림이 아니다. 말풍선 위의 보이는 이름 "문진 도우미"와 기다리는 점 세 개도 숨기고, 숨은 "상담원:"과 점 아래에 보이는 작은 회색 글 "답을 기다리는 중입니다."가 그 몫을 한다. 그 글은 숨기지 않고 알림 영역도 아니어서 한 번만 읽힌다(`web/src/chat/ChatLog.test.tsx` "shows three dots while the reply is on its way, outside the list, and the words under them", 크기와 색은 `web/src/chat/chat.layout.test.tsx` "shows the waiting words in small muted text").
- **확인(2026-11-30, 개편 뒤, 4.1.2):** 진행 막대는 기본 `<progress>`(역할 `progressbar`)이고 이름은 "문진 진행", 값 글은 보이는 글과 같은 "12 / 31 항목" 또는 "완료"(`aria-valuetext`)다. 보이는 글은 숨겨 두 번 읽히지 않고, 알림 영역이 아니어서 턴마다 수를 읽어 주지 않는다. 언제나 값이 있어 "모름" 상태가 되지 않는다(`web/src/session/SessionStrip.test.tsx`). 기다리는 동안 누를 수 없는 단추(`aria-disabled`, 포커스는 받음)는 그동안만 `aria-describedby`로 이유를 단다: 다시 답하기 줄 단추와 확인 상자의 단추("지금은 누를 수 없습니다.", `web/src/questionnaire/QuestionnaireForm.test.tsx` "says why the buttons wait, and nothing once they work again"), 삭제·폐기 확인 대화 상자(`web/src/ConfirmDialog.test.tsx`), 키 발급(`web/src/pages/KeysPage.test.tsx`), 다시 로그아웃(`web/src/pages/LogoutUnconfirmedPage.test.tsx`).
- **사람 확인 필요:** NVDA(Windows), VoiceOver(macOS, iOS), TalkBack(Android)으로 한 문진을 처음부터 끝까지. 답이 한 번만 읽히는지, 문진표에서 행과 열 이름이 들리는지, 좁은 화면의 겹쳐 쌓는 표(`display: block`)가 표로 읽히는지. 진행 막대의 `aria-valuetext`를 낭독기마다 어떻게 읽는지(이름 "문진 진행"은 어느 쪽이든 맞다). 기다리는 단추의 이유가 들리는지.

## 5. 목표 크기 (2.5.8)

- **확인:** axe `target-size`가 Chromium(1280, 390, 320)과 WebKit의 모든 화면에서 통과. 단추, 머리 메뉴, 탭의 높이는 44px다(`--target-size`).
- **확인(2026-11-30, 개편 뒤):** 새 상단 막대의 메뉴 링크는 줄을 바꿔도 44px 높이를 지키고(`web/src/pages/shell.layout.test.ts`), 보내기 단추, 시작 단추, 확인 대화 상자의 단추도 `.button`의 44px다. axe `target-size`는 Chromium(1280, 390, 320)과 WebKit에서 다시 통과했다(`browser/test_web_flow.py` (통합)). 로고는 링크가 아니라 누를 곳이 아니다.
- **사람 확인 필요:** 실제 휴대폰에서 누르기.

## 6. 움직임 줄이기 (2.2.2, 2.3.3)

- **확인(2026-11-30, 개편 뒤):** CSS 애니메이션은 상담원의 답을 기다리는 점 세 개(`.typing-dot`, 목업 `.dots`, 1초 주기로 흐려졌다 진해짐)뿐이고 전환은 없다(`web/src`의 CSS 검색). "움직임 줄이기"가 켜져 있으면 점은 멈춘다(`web/src/chat/chat.layout.test.tsx` "stops the waiting dots for reduced motion"). 깜빡임은 초당 한 번이라 2.3.1(초당 세 번)에 걸리지 않는다. 점은 답을 기다리는 동안만 보이는 진행 표시다(2.2.2). 지금 문항으로 문진표를 스크롤할 때 "움직임 줄이기"가 켜져 있으면 부드러운 스크롤을 쓰지 않는다(`web/src/questionnaire/QuestionnaireForm.test.tsx`).
- **사람 확인 필요:** 모델 서버가 느려 점이 5초 넘게 깜빡일 때 거슬리지 않는지(2.2.2: 기다림을 알리는 표시는 멈출 수단이 없어도 되는 경우로 본다).

## 7. 시간 제한 (2.2.1)

- **확인:** 30분 비활동으로 로그인이 끝나기 5분 전에 끝나는 시각과 「계속 이용」 단추를 알린다(`role="alert"`, 포커스를 옮기지 않아 적던 글이 남는다). 단추는 `GET /account/session`을 불러 30분을 다시 센다. 몇 번이든 누를 수 있다(`web/src/sessionEnd.test.tsx`, `browser/test_web_flow::test_an_idle_screen_clears_itself_without_asking_the_server`). 적거나 읽는 것만으로는 활동이 아니다.
- **예외(보안 제한):** 로그인한 지 12시간이 지나면 끝나며 연장할 수 없다. 건강 정보가 담긴 로그인의 최대 수명은 보안에 필수인 제한이라 2.2.1의 필수(essential) 예외로 둔다. 5분 전에 연장할 수 없다는 것과 쓰던 말을 보내거나 복사하라는 것만 알린다.
- **사람 확인 필요:** 화면 낭독기가 알림을 읽는지. 좁은 화면에서 위에 붙는 알림이 포커스를 가리지 않는지(2.4.11). 경고가 보이는 동안 탭 줄은 붙지 않고, 열린 확인창은 경고에 자리를 내준다(2.4.11; 위 2장의 시험).

## 8. 그 밖

- **확인:** 화면마다 탭 제목이 다르다(2.4.2, `web/src/titles.test.tsx`). 앱 화면의 제목이 `index.html`의 `문진`에 머물면 브라우저 시험이 실패한다.
- **확인:** 글자 대비(1.4.3)는 axe가 세 브라우저의 모든 화면에서 본다. 문서 언어는 `ko`다(앱과 Keycloak 화면).
- **확인(2026-11-30, 개편 뒤, 1.4.3):** 색은 `web/src/styles/tokens.css` 한곳에만 있고(다른 CSS의 색 글자는 `web/src/styles/tokens.test.ts`가 막는다), 화면이 그리는 글자색·바탕색 짝마다 대비를 계산해 4.5:1 이상인지 본다: 본문 15.9/14.2, 보조 글자 7.0/6.3(목업의 `#9ca3af` 글씨는 2.5:1이라 쓰지 않음), 남색 링크·제목 13.3/11.9, 남색 위 흰 글자 13.3, 오류 띠 바탕 위 글자 8.5. 문진표의 제목과 절 이름도 남색이다. axe 대비 규칙은 Chromium(1280, 390, 320)과 WebKit의 모든 화면에서 다시 통과했다(`browser/test_web_flow.py` (통합)). 이번 개편에서 Firefox는 돌리지 않았다(axe 아래에서 대화 화면이 죽는 알려진 문제, 위 "Firefox의 제한").
- **확인(2026-11-30, 개편 뒤, 1.4.11):** 조작 요소의 테두리와 표 선(`--color-border` 3.4/3.0), 남색 표시(고른 탭, 지금 문항의 줄, 상태 점, 진행 막대의 채움 — 막대 바탕 위 10.8), 포커스 테두리(남색 13.3/11.9), 너무 긴 입력칸과 로그인 경고의 테두리(`--color-warning` 5.0/4.5)가 3:1 이상임을 `web/src/styles/tokens.test.ts`가 계산한다. 목업의 연한 선(`#e5e7eb`, 1.2:1)은 정보 없는 구분선과 틀에만 쓰며, 그 색을 써도 되는 규칙(머리 아래 선, 말풍선과 대화 칸의 틀, 목록 줄, 진행 막대의 바탕 등)을 같은 시험이 목록으로 묶는다. 문진표의 틀과 표 선은 3:1 색 그대로다(`web/src/questionnaire/QuestionnaireForm.layout.test.tsx`).
- **확인(2026-11-30, 개편 뒤, 1.4.11 강제 색):** 강제 색 모드(Windows 고대비)에서는 진행 막대가 사용자의 색으로 테두리와 채움을 그린다(`forced-color-adjust: none`, `CanvasText`의 테두리와 채움, `Canvas` 바탕). 그러지 않으면 채움(바탕색)이 사라진다(`web/src/pages/shell.layout.test.ts` "keeps the bar's fill visible in forced colours"). 자동 시험은 CSS 규칙만 본다.
- **확인:** 한글 조합 중의 Enter는 보내지 않는다(`web/src/chat/Composer.test.tsx::test_composing_enter_does_not_send`). 흉내 낸 사건이다.
- **사람 확인 필요:** 실제 한글 입력기(Safari, Android 키보드)의 Enter. 선택(☑)과 바뀐 칸 표시가 색 없이도 구별되는지. Windows 고대비 모드(진행 막대와 봇 아이콘이 보이는지 포함). 개편한 화면을 사람 눈으로(로고, 아이콘, 파비콘, 말풍선, 320px 머리; 다음 GPU 시험 때).
