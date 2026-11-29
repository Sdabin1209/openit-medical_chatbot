# 1단계 문진표 데이터 설계

- 날짜: 2026-11-28
- 상위 설계: `docs/superpowers/specs/2026-11-28-architecture-design.md`(이하 "전체 설계"). 요구사항 정본: `NoneCommit/requirements.md`(이하 §).
- 근거 자료:
  - `docs/research/questionnaire-data-format.md`: 형식 조사
  - `docs/research/b-input-phrase-rules.md`: B 입력 문구 규칙(이하 "문구 분석")
  - `docs/research/national-screening-form-2026.md`: 공식 양식 원문(이하 "양식 원문")
- 표기: **[사용자 결정]**은 사용자가 정한 것, **[설계 판단]**은 설계자가 정한 것이다.

## 1. 목적

> **2026-11-29 바로잡는 설계로 대체됨.** 문진표(문항, 질문 문장, 칸, 선택지, 분기)는 공식 양식에서 가져온다(Q81). 추출 도구는 학습 데이터에서 내용을 뽑지 않고, `topic`과 `label`의 첫 값만 채운다. 그 값은 고칠 수 있는 데이터이고, 학습 데이터와 달라도 된다(Q80). 바른 계약은 `docs/superpowers/specs/2026-11-29-model-input-correction-design.md`다. 본문은 역사로 남겼다.

국가건강검진 문진표 한 벌을 프레임워크가 **읽기만 하면 되는 데이터**로 만든다(§1, Q77). 여기에는 문항, 순서, 분기, 칸, 선택지, 표시 문구, 모델 입력 문구가 들어간다. 그 형식과 계약을 정하고, 계약을 지키는지 검사하는 불러오기 코드와, 학습 데이터에서 내용을 뽑는 도구를 함께 만든다. 2단계(문진 엔진)는 이 단계의 산출물만 보고 다음 문항과 B 입력을 만든다.

## 2. 목표, 비목표, 반목표

> **2026-11-29 바로잡는 설계로 대체됨.** 재현 시험 목표(문구 그리기, 추출 도구가 문구를 뽑음 포함)는 폐기됐다. 목표는 모양 시험이고 추출 도구는 `topic`과 `label`만 만든다(§3, §6). 바른 계약은 `docs/superpowers/specs/2026-11-29-model-input-correction-design.md`다. 본문은 역사로 남겼다.

**목표**
- 문진표 데이터 파일 형식과 계약(이 문서 5~7장)
- 국가건강검진 문진표 데이터 파일 한 벌(`questionnaires/national-health-screening/`)
- 불러오기와 검증: 파일 → 도메인 타입. 계약 위반이면 서비스가 뜨지 않는다.
- 문구 그리기(phrase rendering): 칸 값, 사유, 대상 칸 → B 입력 문구
- 분기 조건 평가: 저장 값 → 문항이 적용되는지(`enableWhen`)
- 학습 데이터 추출 도구(`tools/`)
- 재현 시험: 문구 분석이 보인 규칙대로, 이 데이터 파일로 B 입력 문구를 학습 데이터 짝 전부에서 재현한다.

**비목표(다른 단계)**
- 다음 문항 정하기, 되묻기 한도, 되묻는 중 상태 이어 받기, A 입력(state) 만들기, B 입력 전체 조립은 2단계 도메인 모듈이다. 이 단계는 그 모듈이 쓸 재료(타입, 분기 평가, 문구 그리기)만 만든다.
- A 출력의 JSON Schema 만들기는 3단계(모델 연동)다. 필요한 허용 목록은 이 단계의 도메인 타입에서 얻는다.
- 문진표 판을 DB에 등록하는 일은 4단계다(ADR 0007). 화면 배치는 6단계다.

**반목표**
- 문진표별 규칙이 Python 코드에 들어감. 예: `if item == "Q7"`, "반년" 같은 문구가 코드에 있는 것(Q77)
- 데이터 틀이 임의 코드를 실행할 수 있음(틀은 샌드박스에서만 돈다)
- 계약을 어긴 파일이 조용히 불러와짐

## 3. 제약과 출처

> **2026-11-29 바로잡는 설계로 대체됨.** 모델 입력 문구를 학습 데이터에서 뽑는다는 항목, 6-1번 "아니요" 제외, 7-1·7-2 단위를 학습된 것으로 제한한 항목, 8-2·9-2 표시는 바뀌었다. 문구는 단순 문자열이고 질문 문장은 공식 양식의 문장이다. 6-1에 `none`을 더했고 모든 술에 네 단위를 둔다(§5, §9). 바른 계약은 `docs/superpowers/specs/2026-11-29-model-input-correction-design.md`다. 본문은 역사로 남겼다.

- **모델이 다루는 것은 학습 데이터가 정본이다(§14).** 문항 ID(`Q1.D01`, `Q4_1` …), 칸 키(`Q1.D01.diagnosed`, `Q7_1[soju].amount`), 값 종류, 선택지 코드(`current`, `days_1_2`, `glass` …)가 여기에 든다. A의 출력 스키마가 이것으로 만들어지므로 학습 데이터에 없는 코드를 넣지 않는다.
- **표시 문구는 공식 양식이 출처다. [사용자 결정]** 표시 문구는 문진표 페이지에 보이는 번호, 문항 문장, 칸 이름, 선택지 이름이다. 공식 양식(2026년 별지 제1호 서식)에서 뽑아 쓰고, 가능한 한 같게 하되 꼭 같을 필요는 없다.
- **모델 입력 문구는 학습 데이터에서 뽑는다(§14, Q74).** 주제, 질문 문구(문항마다 하나), 값 구절, 되묻기 문구, 보류 라벨이 여기에 든다.
- **코드는 저장소 밖 경로를 적지 않는다(§14).** 추출 도구와 재현 시험은 `OPENIT_DATASET_DIR`로 학습 데이터를 받는다.
- **원문과 학습 데이터가 다른 곳 [설계 판단]**(양식 원문 마지막 표)
  - 6-1번 "① 아니요": 대응하는 값 코드가 학습 데이터에 없다. 그래서 선택지에 넣지 않는다. 페이지에는 학습된 선택지 네 개만 보인다. 원문과의 차이는 데이터 파일 주석에 남긴다.
  - 7-1·7-2번 단위: 원문은 술마다 잔·병·캔·cc를 모두 허용하지만, 학습 데이터의 단위 코드는 술마다 다르다(소주·양주·막걸리는 잔·병, 와인은 잔·병·cc, 맥주는 넷 다). 학습되지 않은 코드를 넣지 않으므로 술마다 학습된 단위만 선택지로 둔다(Task 8, 데이터 파일 `description`에도 적음).
  - 8-2·9-2번: 원문은 "( )시간 ( )분"이고 저장은 분(`duration_minutes`) 하나다. 페이지는 `page.fields`의 `split`(`[60, 1]`)으로 분을 시간과 분 두 칸에 나눠 그린다(1.3.0).
  - 분기: 원문에 있는 4·5·6번 분기에 A 지시문의 두 규칙을 더한다. 7번 "안 마심"이면 7-1·7-2를 건너뛰고, 8-1·9-1이 "0일"이면 8-2·9-2를 건너뛴다.

## 4. 접근 방식

> **2026-11-29 바로잡는 설계로 대체됨.** Jinja2 샌드박스 틀과 한국어 도우미(조사, 숫자 꼴)는 폐기됐다. 문구는 `{value}` 하나만 있는 단순 문자열이다(§3). 바른 계약은 `docs/superpowers/specs/2026-11-29-model-input-correction-design.md`다. 본문은 역사로 남겼다.

| 방식 | 결과 |
|---|---|
| **(가) FHIR Questionnaire(R4) 본체 + 별도 문구 파일(YAML, Jinja2 샌드박스 틀)** | **선택 [설계 판단].** 구조와 분기는 표준 요소(`item`, `type`, `answerOption`, `enableWhen`, `url`, `version`)로 담는다. 문진표마다 다른 문구 규칙(예: "쯤", "반년", 양·단위 합치기)은 데이터 틀에 남아 코드에 들어가지 않는다. 프레임워크는 문진표와 무관한 한국어 도우미(조사, 숫자 꼴)만 틀에 준다. |
| (나) FHIR 하나에 자체 확장으로 모두 넣기 | 버림. JSON이 장황해지고, 확장 내용은 어차피 자체 모델로 검증해야 한다. |
| (다) 자체 YAML 형식 하나 | 버림. 분기 조건의 뜻을 우리가 새로 정의해야 하고, FHIR 내보내기(§4의 "나중에 붙일 수 있게")와의 연결을 잃는다. |

FHIR 판은 R4 형태로 쓰고 `fhir.resources`의 R4B 모델로 읽는다. R4B Questionnaire는 R4와 같고, SDC STU4가 R4 기반이기 때문이다(형식 조사 6.1).

## 5. 파일 구성

> **2026-11-29 바로잡는 설계로 대체됨.** `phrase-tables.yaml`의 `topic`과 `label`은 고칠 수 있는 데이터다. 추출 도구는 그 첫 값만 채운다. 시험은 이 파일이 도구 출력과 바이트까지 같은지 보지 않는다(Q80, Q81, 감사 P12). 아래의 "손으로 고치지 않음"과 "학습 데이터가 바뀔 때만 바뀐다"는 폐기된 규칙이다. 바른 계약은 `docs/superpowers/specs/2026-11-29-model-input-correction-design.md`다. 본문은 역사로 남겼다.

```
questionnaires/national-health-screening/
├── questionnaire.json     FHIR Questionnaire(R4 형태). 구조, 분기, 표시 문구
├── phrases.yaml           손으로 쓰는 모델 입력 문구 틀
└── phrase-tables.yaml     추출 도구가 학습 데이터에서 만드는 조회 표(손으로 고치지 않음)
```

- 설정 값 하나(`OPENIT_QUESTIONNAIRE_DIR`)가 이 디렉터리를 가리킨다. 4단계에서 설정 모듈이 받는다. 설치 하나에 문진표 하나다(§1).
- **[설계 판단]** 문구를 두 파일로 나눈 이유는 바뀌는 이유가 달라서다. `phrase-tables.yaml`은 학습 데이터가 바뀔 때만, 도구를 다시 돌려 바뀐다. `phrases.yaml`은 사람이 문구 규칙을 고칠 때 바뀐다.

## 6. 본체 계약(`questionnaire.json`)

FHIR R4 Questionnaire를 쓰되, 아래 규칙을 더 지켜야 한다. 불러오기가 모두 검사한다.

**식별과 판**
- `url`은 문진표 식별이다. 바뀌면 "다른 문진표"다. 이 파일의 값은 `https://openit.local/fhir/Questionnaire/national-health-screening`이다. 표준상 절대 URL이면 되고, 실제로 열리는 주소일 필요는 없다.
- `version`은 SemVer다(R4에는 판 비교 규칙이 없어서 우리가 정한다). `url`이 같고 `version`만 다르면 "같은 문진표의 새 판"이다(§8, ADR 0007). 시작 판은 `1.0.0`이다.
- `status`는 `active`이어야 불러온다. `title`은 "건강검진 문진표"다.

**계층**(depth로 역할이 정해진다)

| 깊이 | 역할 | `type` | `linkId` |
|---|---|---|---|
| 1 | 구역(질환력, 흡연 및 전자담배, 음주, 신체활동) | `group` | `section.<이름>`(예: `section.history`) |
| 2 | **문항** | `group` | 문항 ID 그대로(`Q1.D01`, `Q4_1`, `Q7_1`) |
| 2 | 안내 문장(표시만) | `display` | `note.<이름>`(예: `note.q1`) |
| 3(술 문항만) | 하위 묶음(술 종류) | `group` | `Q7_1[soju]` 꼴 |
| 마지막 | **칸** | `boolean` / `integer` / `decimal` / `choice` | 칸 키 그대로(`Q1.D01.diagnosed`, `Q7_1[soju].amount`, 술 종류를 모르는 `Q7_1.amount`) |

- 문진표 순서는 문항(깊이 2의 `group`)의 문서 순서다. 구역과 안내 문장은 표시용일 뿐이고 순서에 들지 않는다. 다만 불러오기는 구역(`Section`: id, 제목, 문서 순서의 안내 문장과 문항 `entries`)과 칸이 속한 하위 묶음(`Field.group_id`, `group_text`)을 버리지 않고 `Questionnaire.sections`와 `Field`에 둔다(1.3.0, 6단계 화면이 본체만으로 양식을 그린다).
- `linkId`가 곧 모델이 쓰는 키다. 그래서 문항 ID와 칸 키를 따로 대응시키는 표가 필요 없다. 불러오기는 칸 키가 `문항.칸` 또는 `문항[종류].칸` 꼴이고 그 접두가 감싼 문항의 `linkId`와 같은지 검사한다.
- 선택지(`choice`)는 `answerOption.valueCoding`으로 적는다. `code`는 학습 데이터의 값 코드, `display`는 표시 이름, `system`은 칸마다 `https://openit.local/fhir/CodeSystem/<칸 키>`다.
- **술 종류를 모르는 칸:** 학습 데이터의 칸 72개에는 `Q7_1.amount`, `Q7_1.unit`, `Q7_2.amount`, `Q7_2.unit` 넷이 들어 있다. 술 종류 없이 양이나 단위만 말했을 때 A가 BEVERAGE_MISSING·OTHER_BEVERAGE의 대상 칸으로 쓰고, 값은 늘 비어 있다. 모델이 쓰는 키이므로 A 스키마 허용 목록에 있어야 한다. 그래서 본체의 Q7_1·Q7_2 문항 바로 아래(깊이 3, 술 종류 묶음과 나란히)에 칸으로 둔다. `text`는 "술 종류 모름"이다. 페이지에는 값이나 비움 사유가 있을 때만 보인다(`page.fields`의 `hidden_when_empty`). `render`·`display` 틀은 다른 칸과 똑같이 반드시 있어야 한다.
- `integer`와 `decimal`은 학습 데이터의 값 모양을 따른다. 소수가 나오는 칸은 `decimal`이다(예: `daily_count`, `years_since_quit`, `Q7.frequency`, 술 `amount`).

**표시 문구(공식 양식에서)**
- 문항: `prefix`는 양식 번호(`1`, `4-1`, `7-2`)이고, `text`는 양식 문항 문장이다. Q1·Q2 질병별 문항의 `text`는 질병 이름이다(`뇌졸중(중풍)`).
- 칸: `text`는 양식의 칸 이름이다. 값이 들어갈 자리는 `( )`로 적는다(`진단`, `약물치료`, `총 ( )년`, `하루평균 ( )개비` 등).
- **[설계 판단]** Q1의 11개 질병과 Q2의 5개 질환은 학습 데이터에서 각각 독립 문항이다. 그런데 양식에서는 번호 하나(1번, 2번) 아래의 표다. 그래서 깊이 1에 구역을 두고, 깊이 2의 Q1.D01~D11 문항 각각에 `prefix` "1"과 질병 이름을 둔다. 양식 1번·2번 문장("다음과 같은 질병으로 …")은 그 앞에 표준 `display` 항목(`note.q1`, `note.q2`)으로 둔다. 화면은 같은 `prefix`가 이어지면 표 하나로 그린다(6단계).

**분기(`enableWhen`)**
- 문항(깊이 2)에만 건다. 칸이나 술 묶음에는 걸지 않는다.
- 쓸 수 있는 연산자는 `=`와 `>`이고, 묶음 규칙은 `enableBehavior: all|any`다. 조건이 둘 이상이면 `enableBehavior`가 반드시 있어야 한다(FHIR que-12).
- `=`는 숫자끼리 값으로 비교한다(`answerInteger` 3과 저장 값 3.0은 같다). 참·거짓은 숫자가 아니다(`true`와 1은 다르다).
- **뜻은 R5 정의를 따른다.** 가리키는 칸에 저장 값이 없으면 `=`와 `>`는 거짓이다. 그래서 Q78(조건 칸이 비면 하위 문항은 적용되지 않음)이 나온다. 다만 평가 결과는 참·거짓이 아니라 세 상태다(8장 `Enablement`). 그래야 "해당 없음"과 "앞 문항 답 없음"을 구별한다. `!=`는 값이 없을 때 참이 되어 이 뜻과 맞지 않으므로 쓰지 않는다.
- 가리키는 칸은 이 문항보다 앞 문항의 칸이어야 한다. 가리키는 칸의 문항이 적용되지 않으면, 그 칸은 값이 없는 것으로 본다(조상에서 비활성이 이어짐).
- 이 문진표의 분기 다섯 가지:

| 문항 | 조건 |
|---|---|
| Q4_1 | `Q4.answer` = true |
| Q5_1 | `Q5.answer` = true |
| Q6_1 | `Q6.answer` = true |
| Q7_1, Q7_2 | `Q7.does_not_drink` = false |
| Q8_2 | `Q8_1.days` > 0 |
| Q9_2 | `Q9_1.days` > 0 |

- Q7_1·Q7_2의 조건 "`does_not_drink` = false"는 학습 데이터로 확인한 사실에 기댄다(A 출력 train·val·test 전체를 셈). A는 Q7에서 횟수를 처음 저장할 때 늘 `does_not_drink: false`를 함께 저장한다(NEXT 581건, REASK 41건). 횟수만 고친 CORRECT 74건은 이미 저장된 `false`가 유지된다. 나중에 "안 마셔요"로 고치면 A가 `true`를 저장하므로, 남은 옛 횟수와 상관없이 하위 문항이 닫힌다.

## 7. 문구 계약(`phrases.yaml`, `phrase-tables.yaml`)

> **2026-11-29 바로잡는 설계로 대체됨.** 문구는 단순 문자열이고 자리표는 `{value}`뿐이다. 질문 문장은 공식 양식의 문장이며, 추출 도구는 `topic`과 `label`만 만든다. 아래의 Jinja2 틀, 짝 합치기, `state_fallback` 등은 폐기된 설계다. 바른 계약은 `docs/superpowers/specs/2026-11-29-model-input-correction-design.md` §3·§9다. 역사를 남기려고 본문은 지우지 않았다.

**식별**: 두 파일 모두 첫머리에 `questionnaire: {url, version}`을 적는다. 본체와 정확히 같아야 불러온다.

**판은 세 파일 전체다 [설계 판단].** 세 파일 중 어느 하나라도 바뀌면 `version`을 올린다. 불러오기는 세 파일 내용의 해시(SHA-256, 파일 이름 순으로 이어 붙임)를 함께 낸다. 4단계의 판 등록은 같은 `url|version`인데 해시가 다르면 서비스를 시작하지 않는다(운영자가 판을 올려야 함). 불러오기의 입력은 디렉터리가 아니라 세 파일의 내용(문자열 셋)이다. 그래서 4단계가 DB에 남긴 옛 판도 같은 함수로 다시 불러올 수 있다. 디렉터리에서 읽는 것은 얇은 도우미 하나다.

**`phrase-tables.yaml`(도구가 만듦)**: 문항마다 글자 그대로 나오는 구절이다.
- 문항별: `topic`, `question`(next.text), `label`(hold와 known 문항 접두)
- `question`은 문항마다 학습 데이터에서 가장 많이 나온 문구 하나다(Q74). 빈도가 같으면 사전순으로 앞선 것을 고른다.
- **[설계 판단]** 칸 단위 구절(boolean 참·거짓, 선택지, ask, 술 이름·단위)은 이 표에 넣지 않고 `phrases.yaml`의 틀로 쓴다. 대부분이 "{질병}", "{술}", "{n}"처럼 칸 자리표가 들어간 같은 꼴이라, 칸마다 글자 그대로 펼쳐 두면 학습 데이터에 안 나온 칸(예: 어느 질병의 UNCLEAR_TARGET)은 만들 수 없게 된다. 틀이 맞는지는 문구 재현 시험이 확인한다.

**`phrases.yaml`(손으로 씀)**: 문구 분석 13.2의 틀과, 13.3 중 문진표에 따라 달라지는 규칙이다.
- 칸별 `render` 틀: 값 하나 또는 짝 칸 묶음 → 구절. 예: `{{ n | num }}일`, 양·단위 합치기, 짝이 비었을 때의 "(단위는 아직 모름)", 0.5년 → "반년"
- 칸별 `display` 틀: 문진표 페이지용(예: 분 → "N시간 M분")
- `pairs`: 한 구절로 합칠 칸 짝(amount+unit, frequency+unit)
- `state_fallback`: 짝 값을 이 턴에서 못 찾으면 저장 값에서 가져올 칸(예: `Q7.frequency`의 기간 단위)
- `confirm_previous`: MAX_BELOW_USUAL에서 비교할 칸 대응(`Q7_2[술].*` → `Q7_1[술].*`)과 접두 "평소 "
- 전역: 구분자 `", "`, 문항 접두 `"{label}: "`, 근사 접미사 "쯤"과 붙일 칸 종류
- **틀 엔진 [설계 판단]:** Jinja2의 `SandboxedEnvironment`, `StrictUndefined`를 쓴다(정의 안 된 이름이면 오류). 틀이 쓸 수 있는 것은 프레임워크가 주는 이름과 필터뿐이다.
  - 프레임워크가 주는 필터는 문진표와 무관한 한국어 도우미다.
    - `josa(word, "을/를")`: 받침에 따른 조사
    - `num_josa(n, "이/가")`: 숫자를 읽는 소리의 받침에 따른 조사
    - `num(n)`: x.0이면 정수로, 그 밖에는 그대로 쓰는 숫자 꼴. 학습 데이터에는 x.0과 x.5만 있어 문구 분석의 "x.5가 아니면 정수로"와 결과가 같다. 학습되지 않은 값(예: 3.7)에서는 정보를 잃지 않는 쪽을 고른다
    - `hm(minutes)`: 분을 시간과 분으로
  - 조사 처리에 표준 라이브러리를 쓸 수 있으면 쓴다. 후보 조사와 고르는 일은 계획 단계에서 한다. 없으면 이 네 필터만 직접 만든다.

**문구 분석 13.3의 규칙이 어디로 가는지**
- 데이터 틀과 필터(이 단계): 3~11. 칸 짝 합치기, 저장 값 보충, 숫자 꼴, 시간·분, "쯤", 문항 전환 접두, ask 값 끼워 넣기, 조사가 여기에 든다. 문구 분석은 이것들을 코드 규칙으로 분류했다. 그러나 "반년"이나 "쯤"처럼 문진표에 따라 달라지는 문구가 섞여 있다. 그래서 Q77에 따라 데이터로 옮긴다. 의도한 변경이다.
- `PhraseBook`(이 단계, 8장): 12 칸 묶음별 문구 잇기, 13 hold 라벨 고르기. 문구 단위의 일이라 여기 둔다.
- 2단계 도메인 모듈: 1 topic 문항 고르기, 2 저장 값 거르기와 CONFIRM·LIMIT의 빈 known, 14 next 모양, 15 되묻는 중 상태 이어 받기, 16 A state 만들기, 17 직렬화.

**ask를 만드는 순서와 "만들 수 없음"의 기준 [설계 판단]**
1. `phrases.yaml`의 `ask_templates`에서 (reason, 칸 묶음)을 찾는다. 값을 끼워 넣는 문구가 여기 있다. 횟수 "{n}번이 …", 술 "{술}{을/를} 몇 {단위}", UNKNOWN_UNIT 등이 그 예다. 칸 묶음은 칸 키 또는 `Q7_1[*].amount` 같은 술 종류 자리표로 적는다.
2. 없으면 대상 칸 하나하나의 (reason, 칸) 문구를 칸 순서대로 `", "`로 잇는다. MISSING과 UNCLEAR_TARGET은 칸별 기본 문구를 함께 쓴다(문구 분석 4.1).
3. 둘 다 없으면 `None`이다. 2단계는 이것을 Q64의 "B 입력을 만들 수 없음"으로 처리한다.
- 2를 두는 이유: Q64는 학습되지 않은 조합을 서비스가 판단하지 않고, 문구로 만들 수 없을 때만 오류로 하라고 한다. 칸별 문구로 만들 수 있는 조합은 만든다.

### `page`(1.3.0, `phrases.yaml`)

위 바로잡는 설계와 별개로 1.3.0에서 더한 부분이다. 웹 화면이 보여 주는 낱말과 칸 배치다. `boolean`(`"true"`, `"false"`), `blank_reasons`(사유 → 낱말), `not_applicable`, `parent_unanswered`, `fields`(칸 키 → `split` 또는 `hidden_when_empty`; 뒤의 것은 값이나 비움 사유가 있을 때만 칸을 보인다). 불러오기 검사(각각 `ContractProblem`): `blank_reasons`에 `REASK_LIMIT`이 있다, 빈 낱말이 없다, `fields`의 키는 모두 칸 키다, `split`은 integer·decimal 칸에만 쓰고 1 이상의 정수를 내림차순으로, 1로 끝나게, 칸 문구의 `( )` 수와 같게(2 이상) 적는다, `( )`가 둘 이상인 숫자 칸에는 `split`이 있어야 한다. `page`가 없는 내용도 `page = None`으로 불러와 저장된 옛 판은 읽히지만, `QuestionnaireService.activate`는 `page`가 없으면 `QuestionnaireUnreadable`로 거절한다.

## 8. 코드 경계

> **2026-11-29 바로잡는 설계로 대체됨.** `PhraseBook`은 `DataPhraseBook`(`phrase_book.py`)으로 바뀌었고 Jinja2와 `korean.py`는 없어졌다. `PhraseRenderError`는 항목이나 칸이 데이터에 없을 때만 난다. 분기는 `!=`도 쓰고 `ALL`은 Kleene 논리다. 아래 표는 처음 설계다.

전체 설계 6장의 계층을 따른다.

| 위치 | 내용 |
|---|---|
| `openit.domain.questionnaire`(공용 타입 파일) | 순수 타입: `Questionnaire`(url, version, 문항 목록), `Item`(id, prefix, text, 칸, 분기 조건, 참조 문항), `Field`(key, kind, choices, text), `Choice`, `EnableCondition`, `ValueKind` |
| `openit.domain.enablement` | `enablement(item, questionnaire, saved) -> Enablement`: R5 뜻의 분기 평가. 순수 함수. `Enablement`는 `ENABLED`(조건 없음 또는 참), `NOT_APPLICABLE`(조건 칸에 값이 있고 거짓, 페이지의 "해당 없음"), `PARENT_UNANSWERED`(조건 칸에 값이 없음, 빈칸 사유 "앞 문항 답 없음", Q78) 셋이다. 조건 칸의 문항이 적용되지 않으면 그 문항의 상태를 그대로 물려받는다. 2단계(다음 문항)와 6단계(페이지)가 같은 함수를 쓴다 |
| `openit.domain.ports` | `PhraseBook` 포트(아래 API) |
| `openit.adapters.questionnaire` | 세 파일 읽기, 계약 검사, 도메인 타입 만들기(`fhir.resources` R4B로 파싱). `PhraseBook` 구현(Jinja2 샌드박스) |
| `tools/extract_phrase_tables.py` | 학습 데이터 → `phrase-tables.yaml` |

- **참조 문항**(문구 분석 11장: Q5→Q4, Q5_1→Q4_1, Q6→Q5, Q7_2→Q7_1, Q9_1→Q8_1, Q9_2→Q8_2, Q10→Q9_1)은 A state를 만들 때 쓰는 문진표 고유 정보다. 그래서 데이터에 둔다. **[설계 판단]** 표준에 맞는 요소가 없으므로 `phrases.yaml`의 `reference_items`에 둔다. 본체는 표준 요소만 쓰는 상태로 남긴다. 불러오기가 이 값을 도메인 `Item.references`에 채우므로, 2단계 도메인 모듈은 adapters 없이 참조 문항을 읽는다.
- **`PhraseBook` API(2단계가 씀)**: 모두 순수 함수이고, 입력은 도메인 타입이다.
  - `topic(item_id) -> str`
  - `question(item_id) -> str`
  - `known(values, saved) -> str`: 이 턴의 저장할 값 목록 → known 구절. 거르기와 CONFIRM 처리는 호출하는 쪽이 한다.
  - `ask(reason, targets, values, saved) -> str | None`: 표에 없는 (reason, 칸 묶음)이면 `None`이다. 호출하는 쪽은 이것을 Q64의 "B 입력을 만들 수 없음"으로 처리한다.
  - `hold(targets, limit_reached: bool) -> str`
  - `previous(reason, targets, saved) -> str`, `current(values) -> str`
  - `display(field_key, value) -> str`: 문진표 페이지용
- 외부 라이브러리 `fhir.resources`, `pyyaml`, `jinja2`는 adapters와 tools에서만 쓴다. 이 단계에서 domain 금지 계약(import-linter `forbidden`)을 만든다(CLAUDE.md 규칙).

## 9. 불러오기 검사(계약 위반이면 서비스 시작 실패)

> **2026-11-29 바로잡는 설계로 대체됨.** 틀 검사와 견본 격자는 없어졌다. 연산자는 `=`, `!=`, `>`이다. 아래는 처음 설계다.

- FHIR 구조: `fhir.resources` R4B 파싱. 구조와 개수를 확인한다.
- `fhir.resources`가 놓치는 것(형식 조사 6.4):
  - `linkId` 중복이 없는지
  - `type`이 허용 집합 안인지
  - `enableWhen` 대상이 있는지, 앞에 있는지
  - 연산자가 `=`나 `>`인지
  - 비교 값이 대상 칸의 값 종류에 맞는지: `boolean`은 `answerBoolean`, `integer`·`decimal`은 `answerInteger`·`answerDecimal`, `choice`는 대상 칸 선택지에 있는 `answerCoding`만. `>`는 `integer`·`decimal` 칸에만
  - 둘 이상이면 `enableBehavior`가 있는지
  - 자기 참조가 없는지
- 계층 규칙(6장): 깊이별 역할, 칸 키의 접두, 선택지 `code`가 비어 있지 않은지
- 문구 교차 검사:
  - 모든 문항에 `topic`, `question`, `label`이 있는지
  - 모든 칸에 `render`와 `display`가 있는지
  - 문구 파일이 가리키는 문항과 칸이 본체에 있는지
  - 모든 틀이 샌드박스에서 컴파일되는지
  - 틀을 그리지 않고 보는 검사: 틀이 쓰는 이름(`jinja2.meta.find_undeclared_variables`)이 그 틀의 문맥이 주는 이름 안에 있는지, `_`로 시작하는 속성이나 상수 키가 없는지(샌드박스·보안 문제로 보고), `item`의 속성은 `label`·`vars`뿐인지, `item.vars`·`values`의 이름이 그 문항에 있는지, 필터와 test가 있는지. 그리지 않는 분기도 검사한다
  - 견본 격자로 그리기: 틀이 런타임에 받을 수 있는 문맥 전부에서 그려지는지. 참·거짓 둘 다, 선택지와 짝 칸 선택지는 코드 전부, 숫자는 0·0.5·정수·x.5(값 종류가 허용하는 것), 짝 값과 `values`는 있음·없음, `approximate`는 둘 다. ask 문구는 이번 턴의 다른 칸 값이 없어서 못 그리는 경우만 허용한다(런타임에 `None`). `ask_sets`와 `hold_overrides` 문구는 맞는 칸 전부로, 전역 틀(`join`, `item_prefix`, `approximate_suffix`, `confirm_previous.prefix`)은 그 틀이 붙는 칸의 문맥으로 그린다
  - `hold_overrides`의 칸 무늬가 그 문항의 칸에만 맞는지
  - 두 문구 파일의 `questionnaire`가 본체와 같은지
- 오류는 한꺼번에 모아, 파일과 위치를 붙여 보고한다.

## 10. 추출 도구

> **2026-11-29 바로잡는 설계로 대체됨.** 추출 도구는 `topic`과 `label`만 만들고 질문 문구는 뽑지 않는다. 문진표 판은 `1.1.0`이다(§1, §9). 바른 계약은 `docs/superpowers/specs/2026-11-29-model-input-correction-design.md`다. 본문은 역사로 남겼다.

- 명령:
  ```
  OPENIT_DATASET_DIR=<학습 데이터 디렉터리> uv run python tools/extract_phrase_tables.py \
    --out questionnaires/national-health-screening/phrase-tables.yaml \
    --url https://openit.local/fhir/Questionnaire/national-health-screening \
    --version 1.0.0
  ```
  학습 데이터 위치는 `OPENIT_DATASET_DIR`로 받는다(없으면 종료 코드 2). `--url`과 `--version`은 표 첫머리의 `questionnaire`에 들어가며, 본체와 같아야 불러와진다(7장).
- train만 읽어 표를 만든다(문구 분석과 같다). 결과는 결정적이어야 한다. 같은 입력이면 바이트까지 같은 출력을 내고, 키는 정렬한다.
- 문구 분석의 `/tmp/openit-phrase/build.py`는 탐색용 참고일 뿐이다. 도구는 시험을 먼저 쓰며 새로 만든다.

## 11. 시험(완료 조건)

> **2026-11-29 바로잡는 설계로 대체됨.** 문구 재현 시험과 필터 시험은 폐기됐다. 완료 조건은 불러오기, 계약 위반, 분기 평가, 모양 시험(2단계)이다. 아래 표는 역사로 남긴 것이다.

| 시험 | 내용 | 표지 |
|---|---|---|
| 불러오기 | 실제 데이터 파일이 오류 없이 불러와지고, 문항 31개·칸 72개가 학습 데이터 목록과 같다(문항 ID, 칸 키, 값 종류, 선택지 코드) | 기본 |
| 계약 위반 | 9장의 검사마다 그것을 어기는 작은 파일로 오류가 나는지 | 기본 |
| 분기 평가 | 세 상태(`ENABLED`, `NOT_APPLICABLE`, `PARENT_UNANSWERED`), `=`·`>`의 값 있음·없음, `all`/`any`, 조건 칸 문항의 상태 물려받기, 이 문진표의 분기 다섯 가지 | 기본 |
| 분기 가정 | A 학습 데이터에서 `Q7.frequency`를 처음 저장하는 출력은 모두 `Q7.does_not_drink: false`도 저장한다(6장) | `dataset` |
| 필터 | 조사(받침 있음·없음, 숫자 0~9와 10, 소수), 숫자 꼴, 시간·분 | 기본 |
| 추출 도구 | 작은 가짜 학습 데이터로 표 만들기. 결정적 출력, 빈도가 같을 때 고르는 규칙 | 기본 |
| 표가 최신인지 | 실제 학습 데이터로 도구를 다시 돌린 결과가 커밋된 `phrase-tables.yaml`과 같은지 | `dataset` |
| **문구 재현** | 학습 데이터 짝 전부(train·val·test)에서 topic, known, ask, hold, previous, current가 글자까지 같은지(틀린 전제로 폐기됨). 문구 분석의 규칙 중 2단계 몫(topic 문항 고르기, 거르기, 이어 받기)은 시험 쪽 도우미가 흉내 낸다. 흉내 낼 수 없는 "CONFIRM 뒤 REDIRECT의 current" 행은 알려진 차이 목록으로 뺀다. 그 밖에는 0행이 달라야 통과한다 | `dataset` |
| 공식 양식 대조 | 문항 `prefix`와 `text`가 양식 원문 목록과 같은지(차이는 3장에 적은 것만) | 기본 |

- 2단계는 시험 쪽 흉내를 실제 도메인 모듈로 옮기고, 같은 짝으로 B 입력 전체를 재현하는 시험을 갖는다.

## 12. 빌더에게 남긴 것

- `phrases.yaml`의 정확한 키 이름과 중첩 모양: 7장의 내용을 담기만 하면 된다. 계획에서 Pydantic 모델로 고정한다.
- 조사 처리 라이브러리를 쓸지(7장)
- 구역 `linkId`의 정확한 이름과, 구역 `text`(양식의 "질환력(과거력, 가족력)" 등)
