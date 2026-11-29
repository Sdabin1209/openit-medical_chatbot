# 접근성 점검 목록 (WCAG 2.2 AA)

요구사항 §10(Q50), 6단계 설계 §7. 화면을 바꾸면 다시 본다.

- **확인**: 2026-11-29, 이 PC의 자동 시험으로 확인한 것.
- **사람 확인 필요**: 자동으로는 알 수 없어 실제 기기와 사람이 해야 하는 것. 아직 아무도 하지 않았다.

시험 브라우저는 Playwright 1.65 도커 이미지의 Chromium, Firefox, WebKit이다. 실제 Safari, Edge, 휴대폰 기기는 아니다.

## 자동 검사 (`tests/browser/test_web_flow.py`, 통합)

환자 한 사람의 전체 이용(가입, 로그인, 승인 대기, 문진, 실패한 턴, 결과, 삭제, API 키, 로그인 만료, 로그아웃)을 Chromium, Firefox, WebKit, iPhone 13 크기 Chromium, 320px 폭 Chromium에서 돌리며 화면마다 다음을 본다.

| 검사 | 결과 |
|---|---|
| axe `wcag2a`, `wcag2aa`, `wcag21a`, `wcag21aa`, `wcag22aa` (앱 화면) | 위반 0. Firefox는 아래 제한 |
| 창보다 넓은 페이지(가로 스크롤) | 없음 |
| CSP가 거절한 것 | 없음 |
| 브라우저 저장소(local, session, IndexedDB), 스크립트가 읽는 쿠키(앱 화면) | 비어 있음 |

**Firefox의 제한:** Playwright의 Firefox는 문진 화면에서 axe 전체 규칙을 돌리면 자주 죽는다(segfault, libxul의 같은 명령). 같은 이용을 axe 없이 하면 죽지 않았다. 그래서 Firefox는 첫 대화 전의 화면(로그인, Keycloak 로그인·가입, 승인 대기, 빈 목록)에서만 전체 규칙을 돌리고, 그 뒤 화면은 대비(`color-contrast`)만 본다. 나머지 규칙은 Chromium과 WebKit이 모든 화면에서 본다.

### Keycloak 화면에서 나온 것 (앱이 그리는 화면이 아니어서 고치지 않음, 26.8.2)

| 화면 | axe 규칙 | 내용 |
|---|---|---|
| 계정 콘솔 개인 정보 | `label-content-name-mismatch` | 언어 선택 단추의 이름에 보이는 글자가 들어 있지 않다 |
| 계정 콘솔(휴대폰 크기) | `button-name` (critical) | 줄 메뉴(⋮) 단추에 이름이 없다 |

로그인, 가입, 틀린 비밀번호 화면은 위반이 없다. 계정 콘솔에 남은 영어는 `.scratch/phase7-deploy/carryover.md`에 적었다.

## 1. 키보드만으로 모든 일 (2.1.1, 2.1.2)

- **확인:** `test_everything_works_with_the_keyboard_alone`(세 브라우저와 320px)이 Tab, Enter, Escape, 화살표만으로 로그인, 문진 시작, 말 적고 보내기, 문진표 칸으로 가기(좁은 화면은 탭 전환), 삭제 확인 대화 상자(Escape로 닫으면 연 단추로 돌아감), 키 발급·닫기·폐기, 로그아웃을 마친다. 키보드 함정은 없었다. WebKit은 Safari처럼 Tab이 링크를 건너뛰므로 Option+Tab을 썼다.
- **확인:** 좌우로 넘쳐 스크롤하는 문진표 표는 그때만 탭 순서에 들고 이름이 있다(`web/src/questionnaire/QuestionnaireForm.layout.test.tsx`, axe `scrollable-region-focusable`).
- **사람 확인 필요:** 실제 Safari(전체 키보드 접근 설정 켬·끔). Keycloak 가입 화면과 계정 콘솔(OTP 설정)을 키보드만으로. 채팅 기록 칸을 화살표로 읽어 올라가기.

## 2. 포커스 순서와 표시 (2.4.3, 2.4.7, 2.4.11)

- **확인:** 위 키보드 시험이 닿은 조작 요소마다 테두리(outline)가 그려지는 것을 본다(로그인 화면은 Keycloak의 것이라 보지 않음). 대비 있는 3px 테두리는 `web/src/styles/base.css`의 `:focus-visible`.
- **확인:** 사라지는 요소의 포커스는 갈 곳이 있다: 삭제·폐기 뒤 목록 제목, 키 발급 뒤 비밀값 제목, 닫기 뒤 이름 칸, 보내기 뒤 입력칸, 문진이 끝나면 끝 안내(`web/src/pages/*.test.tsx`).
- **사람 확인 필요:** 화면마다 Tab 순서가 읽는 순서와 맞는지. 좁은 화면에서 위에 붙는 탭 줄이 포커스를 가리지 않는지(2.4.11). 900px 경계를 넘어 창 크기를 바꾸면 대화 칸이 다시 만들어져 포커스와 조합 중인 글자를 잃을 수 있다(알려진 것).

## 3. 확대 200%와 320px 폭 (1.4.4, 1.4.10)

- **확인:** 1280px, 390px, 320px에서 모든 화면에 페이지 가로 스크롤이 없다. 320px는 1280px 창을 400% 확대한 것과 같은 CSS 폭이다. 확인 대화 상자의 폭은 CSS가 창 안으로 묶는다(`web/src/pages/pages.css`, 커밋 `aea2be7`에서 320px로 보고 고침).
- **확인:** 320px에서 질병 표(진단·약물치료)는 둘째 열이 잘려 보이고 표 칸 안에서 좌우로 넘긴다. 자료 표라 1.4.10의 예외에 해당하고, 키보드로 넘길 수 있다. 390px 휴대폰 크기에서는 넘치지 않는다.
- **사람 확인 필요:** 실제 브라우저의 200% 확대와 글자만 확대, 휴대폰의 큰 글자 설정. 320px에서 표를 넘기는 것이 알아차릴 만한지.

## 4. 화면 낭독기로 대화와 문진표 읽기 (1.3.1, 4.1.2, 4.1.3)

- **확인(구조만):** 상담원 말은 조각마다가 아니라 끝난 뒤 한 번 알림 영역에 들어간다(`web/src/pages/SessionPage.test.tsx::test_live_region_announces_after_done_only`, 브라우저 시험). 말풍선마다 숨은 "나:", "상담원:"이 있다. 문진표는 행·열 머리가 있는 표이고, 선택한 칸에는 숨은 "선택됨"이 있다(`web/src/questionnaire/QuestionnaireForm.test.tsx`). 대기, 실패, 끝남은 `status`·`alert`로 알린다.
- **사람 확인 필요:** NVDA(Windows), VoiceOver(macOS, iOS), TalkBack(Android)으로 한 문진을 처음부터 끝까지. 답이 한 번만 읽히는지, 문진표에서 행과 열 이름이 들리는지, 좁은 화면의 겹쳐 쌓는 표(`display: block`)가 표로 읽히는지.

## 5. 목표 크기 (2.5.8)

- **확인:** axe `target-size`가 Chromium(1280, 390, 320)과 WebKit의 모든 화면에서 통과. 단추, 머리 메뉴, 탭의 높이는 44px다(`--target-size`).
- **사람 확인 필요:** 실제 휴대폰에서 누르기.

## 6. 움직임 줄이기

- **확인:** 화면에 CSS 애니메이션과 전환이 없다(`web/src`의 CSS 검색). 지금 문항으로 문진표를 스크롤할 때 "움직임 줄이기"가 켜져 있으면 부드러운 스크롤을 쓰지 않는다(`web/src/questionnaire/QuestionnaireForm.test.tsx`).
- **사람 확인 필요:** 없음.

## 7. 그 밖

- **확인:** 글자 대비(1.4.3)는 axe가 세 브라우저의 모든 화면에서 본다. 문서 언어는 `ko`다(앱과 Keycloak 화면).
- **확인:** 한글 조합 중의 Enter는 보내지 않는다(`web/src/chat/Composer.test.tsx::test_composing_enter_does_not_send`). 흉내 낸 사건이다.
- **사람 확인 필요:** 실제 한글 입력기(Safari, Android 키보드)의 Enter. 테두리·표시의 비글자 대비(1.4.11). 선택(☑)과 바뀐 칸 표시가 색 없이도 구별되는지. Windows 고대비 모드.
