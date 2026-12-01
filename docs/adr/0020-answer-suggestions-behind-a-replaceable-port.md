# 추천 응답은 바꿔 끼울 수 있는 포트 뒤에 두고, 지금은 미리 만든 문구 파일로 채운다

대화 화면은 지금 묻는 문항에 대해 "이렇게 답해 볼 수 있어요" 아래에 **추천 응답** 칩 두세 개를 보여 주고, 칩을 누르면 그 문장이 환자 말로 바로 보내진다(사용자 결정 Q102, 2026-12-01). 추천은 `Suggester` 포트(`src/openit/domain/ports.py`의 `Suggester`, 입력 `SuggestionInput`: 문진표 `url`·`version`, `item_id`, `state`) 하나로 받는다. 지금의 구현은 `FileSuggester`(`src/openit/adapters/questionnaire/file_suggestions.py`)다. 이 구현은 문진표 폴더의 `suggestions.yaml`(국민건강검진은 `questionnaires/national-health-screening/suggestions.yaml`)에 문항마다 적어 둔 문구를 돌려준다. `SuggestionService`(`src/openit/application/suggestions.py`)가 본인 문진인지 보고, 진행 중인 문진의 현재 문항일 때만 포트에 묻는다. 웹 화면 전용 경로 `GET /account/sessions/{session_id}/suggestions`가 `{"item_id", "suggestions"}`를 돌려준다. 화면은 문진표를 다시 읽을 때마다 이 경로를 **따로** 부른다(설계 `docs/superpowers/specs/2026-12-01-answer-suggestions-design.md`).

## 왜 이렇게 하나

정석은 LLM이 그때그때 추천을 만드는 것이지만, 지금은 응답이 느려져 쓸 수 없다. 시연에는 이 기능이 필요하므로 문구를 미리 만들어 둔다. 사용자는 이 하드코딩이 마음에 들지 않는다. 그래서 하드코딩을 데이터 파일 하나와 어댑터 하나에 가두고 세 가지를 지킨다.

- 다른 파이프라인을 만들지 않는다.
- 파일 하나를 지우면 꺼진다.
- 나중에 LLM 구현으로 바꿀 때 포트, 서비스, API 응답 모양, 화면은 그대로 둔다.

추천은 화면 도움말이다. 모델 A와 B의 입력, 턴, 문진표 읽기 응답은 바뀌지 않는다. 그래서 추천이 늦거나 실패해도 문진은 그대로 간다.

- 서비스는 포트가 예외를 던지거나 제한 시간(`SUGGESTION_SECONDS`, 2초)을 넘기면 빈 목록을 돌려준다.
- 화면은 턴 스트림 밖의 따로 된 요청으로 받는다. 늦으면 늦게, 실패하거나 비어 있으면 아무것도 그리지 않는다.

## Considered Options

설계 문서가 든 방식은 셋이다.

- (A) 포트 + 파일 구현 + 따로 요청하는 API: 채택(사용자, Q102). 하드코딩이 데이터 파일 하나와 어댑터 하나에 갇히고, LLM 구현과 바꿔 끼울 수 있다. 대가는 화면의 요청이 하나 느는 것이다.
- (B) 문진표 읽기 응답에 추천을 끼워 넣기: 요청은 하나 줄지만, LLM으로 바꾸면 문진표 읽기 전체가 느려지고 구조를 다시 바꿔야 한다.
- (C) 화면에 문구를 직접 넣기: 가장 빠르지만 문진표와 따로 논다. 판이 바뀌면 어긋나고 LLM으로 바꿀 수 없다.

## 누가 정했나

사용자 결정은 Q102다. 시연용 추천을 미리 만든 문구로 보여 주고, 4.03 목업처럼 모호한 답과 거절, 꼬리표는 넣지 않는다. 파일 하나를 지우면 걷어낼 수 있고, 나중에 LLM 생성으로 바꿀 수 있는 구조(방식 A)로 한다. 고정 목록, 누르면 바로 보내기, 문구를 그 문진표의 데이터 폴더에 두고 없으면 칩이 없는 것은 조정자가 제안하고 사용자가 동의했다.

아래는 사용자 결정이 아니다. 설계 문서 "검토 뒤 정한 것"의 조정자 판단과 만드는 동안의 판단이다.

- 실제 모델 A로 칩을 확인하는 일은 이번에 하지 않는다. 돈이 드는 GPU 서버를 따로 열지 않고, 다음 GPU 실행 목록(`docs/research/gpu-real-model-e2e.md`)에 "모든 칩을 보내 저장되는 값을 본다"를 넣었다.
- 입력칸에 쓰던 글이 있으면 칩을 누를 수 없다(`aria-disabled`, 이유 "입력칸을 비우면 누를 수 있습니다."). 글을 지우면 다시 누를 수 있다. 쓰던 글을 잃지 않고, 보내기 버튼의 동작(`useConversation`의 `send`)은 바꾸지 않는다. 칩은 같은 턴 경로(`run`)로 보낸다.
- 상담원 답을 기다리는 동안(다시 읽는 중, 저장 여부를 모를 때, 요청 제한으로 기다릴 때도) 칩을 누를 수 없다. 이유 "지금은 누를 수 없습니다."는 화면 낭독기에만 읽힌다. 화면에는 대기 점이 이미 보인다.
- 빠르게 두 번 누르면 한 번만 보낸다. 턴이 도는 동안 막는 기존 장치(`busy`)를 그대로 쓴다.
- 칩을 누르면 포커스는 입력칸으로 간다. 다음 답을 쓸 곳이고, 누른 칩은 다음 문항의 칩으로 바뀌어 사라진다. 기다리는 칩에 포커스가 있던 채로(화면 낭독기 사용자, 마우스로 두 번 누른 경우) 칩이 사라지면 포커스를 입력칸으로 옮긴다. 포커스가 페이지로 떨어지지 않게 하려는 것이다(`ChatPanel.tsx`).
- 칩으로 보낸 턴이 실패하면 그 문장은 쓴 말과 똑같이 입력칸으로 돌아오고, "다시 보내 주세요." 알림이 뜬다. 입력칸에 글이 있으므로 칩은 칸을 비울 때까지 누를 수 없다. 환자는 보내기 버튼으로 다시 보내거나 칸을 비운다.
- 턴이 저장된 뒤 문진표를 다시 읽기 전까지는 지난 문항의 칩을 보이지 않는다. 그동안 대화가 다음 문항으로 넘어갔을 수 있기 때문이다. 추천을 요청할 때 그 요청을 부른 문진표 읽기와 그때의 마지막 턴 번호를 추천 상태(`suggested`)에 적어 두고, 둘 다 지금과 같을 때만 칩을 보인다. 늦게 온 추천도 이 규칙을 따른다.
- 파일 구현은 세션의 문진표 `url`·`version`이 파일과 같을 때만 문구를 낸다. 옛 판으로 진행 중인 문진에는 칩이 없다.

## 걷어내기와 바꾸기

### (가) 기능만 끄기

`questionnaires/national-health-screening/suggestions.yaml`을 지운다. 파일이 없으면 모든 문항의 추천이 빈 목록이고 화면에 칩이 그려지지 않는다. 오류는 없다(`tests/interfaces/api/test_create_app.py`가 파일 없는 문진표 폴더로 앱이 뜨는 것을 확인한다). 실제 데이터 시험(`tests/questionnaires/test_national_health_screening_suggestions.py`)은 파일이 없다는 이유를 대며 건너뛴다.

설치된 서버에서는 파일을 지운 판을 받은 뒤 갱신 명령을 실행해야 한다. 파일이 앱 이미지 안에 들어가기 때문이다(`Dockerfile`의 `COPY questionnaires/`).

```
docker compose up -d --build --force-recreate
```

켜고 끄는 설정 값은 두지 않았다(설계 문서 "하지 않는 것").

### (나) 뼈대까지 지우기

기존 동작을 바꾼 곳은 없다. 대화 상태의 다른 값(문진표, 턴, 입력칸, 보내기)은 추천을 모르고, 추천 상태만 그것들을 읽는다. 기존 줄을 고친 곳은 다음뿐이고, 나머지는 모두 더한 줄이다.

- `openit.adapters.questionnaire.loader`의 `_parse_yaml`을 공개 이름 `parse_yaml`로 바꿨다(정의와 부르는 곳 두 곳). 그대로 두어도 된다.
- `tests/interfaces/api/conftest.py`: `services()`와 `authenticating_app()`의 서명에 `suggester` 인자가 붙었고, import에 `Suggester`, `SuggestionInput`이 늘었다.
- `tests/interfaces/api/test_create_app.py`: `_start_without_database`가 만든 factory를 돌려주고, import 한 줄이 바뀌었다.
- import 줄에 이름 하나씩 더했다: `web/src/chat/testServer.ts`, `web/src/mocks/handlers.ts`, `web/src/pages/SessionPage.test.tsx`.
- `web/src/chat/useConversation.ts`: `Action` 합의 마지막 줄(`formStale`)이 세미콜론을 잃었다.

`git grep -il suggest`로 찾는다. 이 명령은 설계 문서(`docs/superpowers/specs/2026-12-01-answer-suggestions-design.md`), 계획(`docs/superpowers/plans/2026-12-01-answer-suggestions.md`)과 관계없는 `docs/agents/domain.md`(영어 낱말 "suggest")도 찾는다. 앞의 둘은 기록으로 남기고, 마지막은 지우지 않는다. 지울 것은 다음과 같다.

- 새 파일
  - 서버: `src/openit/adapters/questionnaire/file_suggestions.py`, `src/openit/application/suggestions.py`, `src/openit/interfaces/api/suggestions.py`
  - 데이터: `questionnaires/national-health-screening/suggestions.yaml`
  - 시험: `tests/adapters/questionnaire/test_file_suggestions.py`, `tests/adapters/questionnaire/fixtures/mini/suggestions.yaml`, `tests/application/test_suggestions.py`, `tests/interfaces/api/test_suggestions_api.py`, `tests/questionnaires/test_national_health_screening_suggestions.py`
  - 화면: `web/src/chat/Suggestions.tsx`, `web/src/chat/suggestions.css`, `web/src/chat/Suggestions.test.tsx`
- 기존 파일에 더한 줄
  - `src/openit/domain/ports.py`: 포트 클래스 `SuggestionInput`, `Suggester`
  - `src/openit/interfaces/api/app.py`(조립 지점): import 네 줄(`QuestionnaireContractError`, `FileSuggester`, `SuggestionService`, `suggestions_router`), `_BROKEN_SUGGESTIONS`, `FileSuggester.load`를 부르는 블록, `include_router(suggestions_router)`, `Services(...)`의 `suggestions=` 인자
  - `src/openit/interfaces/api/services.py`: import와 `suggestions` 필드
  - 시험 준비물: `tests/interfaces/api/conftest.py`의 `NoSuggestions`와 `suggester` 인자, `tests/interfaces/api/test_base.py`의 `suggestions=MagicMock()`, `tests/interfaces/api/test_create_app.py`의 시작 시험 세 개, `tests/support/authorization_matrix.py`의 경로 한 줄
  - 화면: `web/src/api/types.ts`의 `Suggestions`, `web/src/chat/useConversation.ts`의 import(`Suggestions` 타입, `SuggestionBlock`)와 `suggested` 상태(`State`와 `START`), `suggesting`·`suggested` 동작과 그 처리, `NO_SUGGESTIONS`, 추천 요청 effect(`const { page, status } = state;`), `const { suggested } = state;` 두 줄(처리와 돌려주는 값), 돌려주는 `suggestions`·`suggestionBlock`·`suggest`, `web/src/chat/ChatPanel.tsx`의 import, `chipsHadFocus`와 그 effect, `<Suggestions>`를 감싼 div, `web/src/styles/tokens.css`의 칩 토큰(`--chip-…`, `--font-size-chip…`, `--radius-chip`)
  - 가짜 API: `web/src/mocks/handlers.ts`의 경로와 import, `web/src/mocks/scenarios.ts`의 `SUGGESTIONS`
  - 화면 시험의 가짜 서버 `web/src/chat/testServer.ts`: `Suggestions` 타입 import, `hang` 도우미, `suggestions`·`asked` 필드, `/suggestions` 경로 분기
  - 화면 시험: `web/src/mocks/mockApp.test.tsx`의 추천 시험 둘, `web/src/pages/SessionPage.test.tsx`의 "SessionPage: suggested answers" 묶음과 접근성 시험 하나, `Suggestions` 타입 import
  - 기록: `docs/research/gpu-real-model-e2e.md`의 다음 실행 항목, `GLOSSARY.md`의 "추천 응답", `docs/operations/runbook.md` 7절의 한 문단, `web/README.md`의 `SUGGESTIONS` 한 줄
- 경로를 지운 뒤 `uv run python -m openit.interfaces.export_openapi web/openapi.json`과 `npm --prefix web run gen:api`로 API 문서와 생성 타입을 다시 만든다.

### (다) LLM으로 바꾸기

- 같은 포트를 따르는 어댑터를 더한다. 예를 들면 `src/openit/adapters/llm/suggester.py`의 `LlmSuggester`다. 입력의 `state`(문진 상태)는 지금의 파일 구현은 쓰지 않지만, 이때 쓰라고 미리 둔 것이다.
- 조립 지점(`src/openit/interfaces/api/app.py`의 `FileSuggester.load` 블록) 한 곳에서 설정에 따라 구현을 고르게 바꾼다.
- 프롬프트 문구는 데이터나 `model-prompts/`에 둔다(`src/`에 한국어 문구를 두지 않는다). 그리고 `suggestions.yaml`을 지운다.
- 포트, 서비스, API 응답 모양, 화면, 가짜 API는 그대로다. 화면이 추천을 따로 요청하므로 느려도 대화와 문진표에는 영향이 없다.
- 서비스의 제한 시간(`SUGGESTION_SECONDS`, 2초)은 파일 구현에 맞춘 값이다. LLM의 응답 시간에 맞게 다시 정한다.

## 운영

- `suggestions.yaml`은 문진표의 내용 해시(`loader._content_hash`: `phrase-tables.yaml`, `phrases.yaml`, `questionnaire.json`)에 들어가지 않는다. 그래서 문구만 고칠 때는 문진표 판(`version`)을 올리지 않아도 된다. 반대로 문구가 바뀐 기록은 데이터베이스의 문진표 판에 남지 않고 저장소 이력에만 남는다.
- 문진표의 `version`을 올리면 `suggestions.yaml`의 `version`도 같이 올려야 한다. 아니면 앱이 아래의 로그 줄을 남기고 시작하지 않는다.
- 파일이 문진표와 맞지 않으면 앱이 시작하지 않는다. 다른 이름이나 판, 없는 문항 번호, 빈 목록, 빈 문구, 읽을 수 없는 YAML이 그런 경우다. 오타가 조용히 묻히지 않게 하려는 것이다. 로그에는 `suggestions.yaml in the questionnaire folder breaks its contract; fix it, or delete it to show no suggestions`가 남고, 파일 이름은 나오지만 문항 번호는 나오지 않는다. 어느 문항인지는 개발 쪽에서 `uv run pytest -q tests/questionnaires/test_national_health_screening_suggestions.py`를 실행해 본다. 실패 메시지가 문항과 이유를 댄다. 급하면 파일을 지우고 갱신 명령을 실행한다(`docs/operations/runbook.md` 7절).

## 대가

- 문구는 문항마다 고정 목록 하나다. 답한 칸에 따라 바뀌지 않는다.
- 칩 문장을 모델 A가 어떻게 읽는지는 시험하지 않았다. 다음 GPU 실행에서 본다.
- 화면의 요청이 문진표를 읽을 때마다 하나 는다. 서버는 다른 문진 읽기와 같은 인증을 쓰고, 다른 읽기처럼 요청 제한은 따로 두지 않는다.
- 문구가 바뀌어도 문진표 판이 바뀌지 않으므로, 어느 문진이 어떤 칩을 보았는지는 남지 않는다. 대화 기록에는 보낸 문장만 환자 말로 남는다.
