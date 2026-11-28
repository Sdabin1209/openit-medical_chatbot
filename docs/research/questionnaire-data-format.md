# 문진표 데이터 형식 조사: FHIR Questionnaire, SDC, Python 도구

- 조사일: 2026-11-28
- 범위: 국가건강검진 문진표(31문항, 일부 하위 필드 포함)를 "프레임워크는 읽기만 하는 순수 데이터"로 표현할 형식과 도구.
- 표기: 각 주장 뒤에 1차 출처 URL을 단다. **(미검증)** 은 1차 출처나 직접 실행으로 확인하지 못한 항목이다. **(로컬 검증)** 은 2026-11-28에 `/tmp` 가상환경에서 `fhir.resources 8.3.0`, `fhirpathpy 2.2.4`를 직접 실행해 확인한 결과다.

---

## 0. 요약

- 현재 공식 게시본은 FHIR **R5 (5.0.0, 2023-03-26)** 이다. R4 (4.0.1)는 "normative+trial-use" 혼합 릴리스이고, R6는 아직 ballot/snapshot(draft) 단계다. https://hl7.org/fhir/directory.html
- Questionnaire 리소스 자체는 R4에서 Maturity 3, R5에서 Maturity 5이며 둘 다 **Trial Use** 다. https://hl7.org/fhir/R4/questionnaire.html , https://hl7.org/fhir/R5/questionnaire.html
- SDC IG의 현재 게시본은 **STU 4 (4.0.0, 2026-03-24)** 이고 **FHIR R4 (4.0.1) 기반**이다. https://hl7.org/fhir/uv/sdc/history.html
- (a) 순서, (b) 타입과 선택지, (c) 단순 스킵 규칙은 **core Questionnaire만으로, 확장 없이** 표현된다. (d) LLM용 문구는 표준 요소로 거의 표현되지 않으므로 확장이나 별도 산출물이 필요하다.
- Python 쪽 사정:
  - 타입 파싱: `fhir.resources`(Pydantic v2)를 쓸 수 있다. 다만 코드값과 불변식(invariant)은 검사하지 않는다.
  - enableWhen 평가: 유지보수되는 Python 평가기를 찾지 못했다. 직접 구현해야 한다.
- 권장안은 **FHIR R4 형태 Questionnaire(a·b·c·e) + linkId로 연결한 자체 Pydantic "LLM 문구 팩"(d)** 이다. 자세한 내용은 6절에 있다.

---

## 1. HL7 FHIR Questionnaire: R4와 R5

### 1.1 버전 상태

| 버전 | 게시 | 상태 | 출처 |
|---|---|---|---|
| R4 4.0.1 | 2019-10-30 | 릴리스는 normative+trial-use. Questionnaire는 Maturity 3, Trial Use | https://hl7.org/fhir/directory.html , https://hl7.org/fhir/R4/questionnaire.html |
| R4B 4.3.0 | 2022-05-28 | Questionnaire는 "Changes since R4: No Changes" | https://hl7.org/fhir/R4B/questionnaire.html |
| R5 5.0.0 | 2023-03-26 | 현재 게시본(STU). Questionnaire는 Maturity 5, Trial Use | https://hl7.org/fhir/directory.html , https://hl7.org/fhir/R5/questionnaire.html |
| R6 | 6.0.0-ballot5 / 6.0.0-snapshot1 (2026-07-17) | draft. ballot5 페이지에 Questionnaire가 "Normative"로 표기됨(미게시 ballot 상태) | https://hl7.org/fhir/directory.html , https://hl7.org/fhir/6.0.0-ballot5/questionnaire.html |

### 1.2 요소별 정리 (R4/R5 공통이고, 차이는 따로 적음)

- **순서**: "The content of the questionnaire is constructed from an ordered, hierarchical collection of items." 즉 `item` 배열의 순서가 문항 순서다. https://hl7.org/fhir/R5/questionnaire-definitions.html
  - SDC는 표현식 평가 순서도 이 순서를 따르는 깊이 우선이라고 적는다. https://hl7.org/fhir/uv/sdc/STU4/expressions.html
- **중첩**: 항목은 `display` / `group` / question(데이터 타입별) 세 종류다.
  - question도 자식 항목을 가질 수 있다. 예: 상위 질문에 따라 노출되는 "panel". https://hl7.org/fhir/R5/questionnaire.html
  - 그룹이나 질문이 disabled 되면 하위 항목도 모두 disabled 된다. https://hl7.org/fhir/R5/questionnaire.html
- **linkId**: Questionnaire 안에서 유일해야 한다(que-2, `descendants().linkId.isDistinct()`). QuestionnaireResponse와 연결하는 키다. https://hl7.org/fhir/R5/questionnaire.html
- **item.type**:
  - R4 값: `group, display, boolean, decimal, integer, date, dateTime, time, string, text, url, choice, open-choice, attachment, reference, quantity`. https://hl7.org/fhir/R4/codesystem-item-type.html
  - R5는 `choice`와 `open-choice`를 없애고 `coding`과 `answerConstraint`(`optionsOnly | optionsOrType | optionsOrString`)를 도입했다. https://hl7.org/fhir/R5/codesystem-item-type.html , https://hl7.org/fhir/R5/questionnaire.html
  - 우리 값 종류와의 대응: boolean→`boolean`, integer→`integer`, decimal→`decimal`, coded choice→R4 `choice` / R5 `coding`.
- **answerOption / answerValueSet**: 둘을 동시에 쓸 수 없다(que-4). answerOption은 coding뿐 아니라 integer, decimal, date, string 등에도 허용된다(que-5). https://hl7.org/fhir/R4/questionnaire.html , https://hl7.org/fhir/R5/questionnaire-definitions.html
- **repeats**:
  - question에서는 "하나의 item에 여러 answer"를 뜻한다.
  - group에서는 "같은 linkId 그룹의 반복"을 뜻한다. https://hl7.org/fhir/R5/questionnaire-definitions.html
- **required**: completed 응답에 반드시 있어야 한다는 뜻이다. https://hl7.org/fhir/R5/questionnaire-definitions.html
  - enableWhen이 거짓이면 required는 무시된다("required only has meaning ... if the condition evaluates to true").
  - required group은 자손 질문 중 하나 이상에 답이 있으면 충족된다.
- **enableWhen**: `question`(linkId), `operator`, `answer[x]`로 이루어지고, 여럿이면 `enableBehavior`(`all | any`)를 반드시 지정해야 한다(que-12). https://hl7.org/fhir/R5/questionnaire-definitions.html
  - 연산자는 `exists | = | != | > | < | >= | <=` 이고, `exists`이면 answer가 boolean이어야 한다(que-7).
  - answer[x]로 쓸 수 있는 타입: boolean, decimal, integer, date, dateTime, time, string, Coding, Quantity, Reference.
  - R4의 enableWhen 주석에는 "or로 결합"이라는 옛 문구가 남아 있지만, R4에도 `enableBehavior`와 que-12가 이미 있다. https://hl7.org/fhir/R4/questionnaire-definitions.html
  - R5에서 추가된 `disabledDisplay`(`hidden | protected`)는 표시 방식만 정한다. https://hl7.org/fhir/R5/questionnaire-definitions.html
- **답이 없을 때의 의미(중요)**: R5 연산자 정의는 다음과 같다. https://hl7.org/fhir/R5/codesystem-questionnaire-enable-operator.html
  - `=`, `>`, `<`, `>=`, `<=`: "True if **at least one answer** has a value ...". 답이 없으면 **false**.
  - `!=`: "True if **no answer** has a value that is equal". 답이 없으면 **true**.
  - `exists`: 답의 존재 여부를 boolean과 비교한다.
  - R4의 같은 정의는 "True if whether at least no answer ..."처럼 문장이 깨져 있다. 구현은 R5 문구를 따르는 것이 안전하다. https://hl7.org/fhir/R4/codesystem-questionnaire-enable-operator.html
  - 추가 규칙은 다음과 같다. https://hl7.org/fhir/R5/questionnaire-definitions.html
    - 참조 대상이 disabled이면 "the logic should proceed as though the item is not valued" 이다.
    - 반복 항목에 답이 여러 개면 하나만 일치해도 된다.
    - 같은 linkId가 여러 번 나오면 ancestor → preceding → following 축에서 가장 가까운 항목을 참조한다. 거리가 같으면 오류다.
  - boolean은 미응답 / true / false 세 상태라서 enableWhen 설계 때 미응답을 고려하라고 명시한다. https://hl7.org/fhir/R5/questionnaire.html
  - SDC는 비활성 항목의 답을 저장하지 않는다고 규정한다("no answers are stored for non-enabled content"). https://hl7.org/fhir/uv/sdc/STU4/behavior.html
- **식별과 버전(요구사항 e)**:
  - `url`은 canonical URL이며 "SHALL remain the same when the questionnaire is stored on different servers" 이다. https://hl7.org/fhir/R5/questionnaire-definitions.html
  - "Multiple instances may share the same URL if they have a distinct version" 이다. 출처는 위와 같다.
  - `version`은 작성자가 관리하는 임의 문자열이다. R5는 `versionAlgorithm`을 추가했고, R4에는 이 요소가 없다. 출처는 위와 같다.
  - 핵심 스펙은 SemVer를 권장하되 강제하지 않는다. MAJOR를 canonical URL에 넣는 방안도 고려하라고 한다. https://hl7.org/fhir/R5/resource.html
  - `derivedFrom`은 "이 Questionnaire의 기반"을 가리킨다. https://hl7.org/fhir/R5/questionnaire-definitions.html
  - 결론: **같은 문진표의 새 개정 = 같은 `url` + 새 `version`**, **다른 문진표 = 다른 `url`**.

### 1.3 (a)~(c)를 확장 없이 표현할 수 있는가

표현할 수 있다. 근거는 다음과 같다.

- (a)는 item 배열 순서로 표현된다.
- (b)는 `type`, `answerOption`, 그리고 group과 자식 question으로 표현된다.
- (c)의 세 예는 모두 단일 조건이거나 같은 종류의 조건이라 `enableWhen` 하나로 된다.
- 다만 정수 범위는 확장이 필요하다. `minValue`와 `maxValue`는 core 확장 `http://hl7.org/fhir/StructureDefinition/minValue` 와 `.../maxValue` 이다. https://hl7.org/fhir/uv/sdc/STU4/behavior.html

예시는 R4 형태이고, R5라면 `"type": "choice"`를 `"coding"`으로 바꾼다.

**Q4(흡연) = false → Q4_1 건너뜀**

```json
{
  "linkId": "Q4", "type": "boolean", "required": true,
  "text": "현재 담배를 피우십니까?",
  "item": [
    { "linkId": "Q4_1", "type": "integer", "text": "흡연 기간은 몇 년입니까?",
      "enableWhen": [ { "question": "Q4", "operator": "=", "answerBoolean": true } ] }
  ]
}
```

- `= true`: Q4가 미응답이거나 false면 Q4_1이 비활성이다.
- `!= false`: 미응답일 때 Q4_1이 **활성**이 된다(R5 정의상 `!=`는 답이 없으면 true).
- 순차 대화에서 Q4가 required로 먼저 답해지면 두 방식의 결과는 같다. 의도("false일 때만 건너뜀"인지 "true일 때만 물음"인지)를 데이터에 명확히 남기는 쪽을 고른다.

**숫자 "== 0이면 건너뜀": Q8_1 일수 == 0 → Q8_2 건너뜀**

```json
{ "linkId": "Q8_1", "type": "integer", "text": "최근 1주일 동안 ... 며칠입니까?",
  "extension": [ { "url": "http://hl7.org/fhir/StructureDefinition/minValue", "valueInteger": 0 },
                 { "url": "http://hl7.org/fhir/StructureDefinition/maxValue", "valueInteger": 7 } ] },
{ "linkId": "Q8_2", "type": "integer", "text": "하루에 몇 분 정도 하십니까?",
  "enableWhen": [ { "question": "Q8_1", "operator": ">", "answerInteger": 0 } ] }
```

- `"operator": "!=", "answerInteger": 0`도 가능하다. 다만 이 경우 Q8_1이 미응답이면 Q8_2가 활성이 된다.

**Q7 does_not_drink = true → Q7_1, Q7_2 건너뜀 (주종별 하위 그룹 포함)**

```json
{ "linkId": "Q7", "type": "group", "text": "음주",
  "item": [
    { "linkId": "Q7.does_not_drink", "type": "boolean", "text": "술을 마시지 않는다" },
    { "linkId": "Q7_1", "type": "group",
      "enableWhen": [ { "question": "Q7.does_not_drink", "operator": "!=", "answerBoolean": true } ],
      "item": [ "... 빈도 필드 ..." ] },
    { "linkId": "Q7_2", "type": "group",
      "enableWhen": [ { "question": "Q7.does_not_drink", "operator": "!=", "answerBoolean": true } ],
      "item": [
        { "linkId": "Q7_2.soju", "type": "group", "text": "소주",
          "item": [
            { "linkId": "Q7_2.soju.amount", "type": "decimal" },
            { "linkId": "Q7_2.soju.unit", "type": "choice",
              "answerOption": [ { "valueCoding": { "system": "https://example.org/cs/drink-unit", "code": "glass", "display": "잔" } },
                                { "valueCoding": { "system": "https://example.org/cs/drink-unit", "code": "bottle", "display": "병" } } ] } ] },
        { "linkId": "Q7_2.beer", "type": "group", "text": "맥주", "item": [ "..." ] }
      ] }
  ] }
```

- `!= true`는 "명시적으로 true일 때만 건너뜀"이다. 체크박스형이라 미체크가 곧 미응답인 경우에 맞는다.
- group에 enableWhen을 걸면 자손 전체가 함께 비활성화된다. https://hl7.org/fhir/R5/questionnaire.html
- 주종 하위 그룹은 고정 5종이라 **비반복 group 5개**(linkId에 주종 키)로 두는 편이 단순하다.
  - 반복 group(`repeats: true`) + 주종 coding으로 만들면 반복 안의 linkId 참조 규칙(가장 가까운 항목, 거리가 같으면 오류)이 끼어든다. https://hl7.org/fhir/R5/questionnaire-definitions.html
  - 주종 중복 금지도 core만으로는 표현할 수 없다. 이 판단은 1차 출처의 규칙에서 추론한 것이다.
- 양+단위는 `quantity` 타입 + core 확장 `questionnaire-unitOption`으로도 표현할 수 있다. https://hl7.org/fhir/uv/sdc/STU4/behavior.html
  - 위 예처럼 decimal + coding 두 필드로 두면 우리 값 종류 네 가지 안에 머문다.
  - 잔, 병, 캔 같은 단위는 UCUM이 아니므로 자체 CodeSystem URL이 필요하다. UCUM에 해당 단위가 없다는 것은 **(미검증)**.

---

## 2. SDC IG: 표현식 확장

출처: https://hl7.org/fhir/uv/sdc/STU4/expressions.html , https://hl7.org/fhir/uv/sdc/STU4/behavior.html

- **enableWhenExpression**
  - URL: `http://hl7.org/fhir/uv/sdc/StructureDefinition/sdc-questionnaire-enableWhenExpression`
  - 값은 Expression이며 FHIRPath 또는 CQL이다.
  - enableWhen과 "mutually exclusive" 이고, "If enableWhen can meet the need, it ought to be used instead as it will be more broadly supported" 라고 명시한다.
  - 빈 집합 결과는 **false**로 해석한다. boolean이 아니면 설계 오류다. https://hl7.org/fhir/uv/sdc/STU4/StructureDefinition-sdc-questionnaire-enableWhenExpression.html
- **variable**
  - core 확장 `http://hl7.org/fhir/StructureDefinition/variable` 이다.
  - 하위 답으로 계산한 값에 이름을 붙여 다른 표현식에서 `%name`으로 참조한다.
  - 같은 노드에서 이름이 중복되면 오류다.
- **calculatedExpression** (`sdc-questionnaire-calculatedExpression`): 다른 답으로 답을 계산한다. 점수 계산이 주된 용도다.
- **initialExpression**, **answerExpression**, **answerOptionToggleExpression**, **cqf-expression**: 초기값, 동적 선택지, 선택지 토글, 동적 required/readOnly 등에 쓴다.
- **targetConstraint**
  - core 확장 `http://hl7.org/fhir/StructureDefinition/targetConstraint` 이고, 하위 요소는 key, severity, expression, human 등이다.
  - 항목 간 제약을 검사한다. 'error' 제약은 complete 전에 true여야 한다.
  - https://hl7.org/fhir/uv/sdc/STU4/behavior.html , https://hl7.org/fhir/extensions/StructureDefinition-targetConstraint.html
- **entryMode** (`sdc-questionnaire-entryMode`): `sequential | prior-edit | random`. 한 번에 한 문항씩 진행하는 대화형 흐름은 `sequential` 또는 `prior-edit`에 대응한다. https://hl7.org/fhir/uv/sdc/STU4/CodeSystem-entryMode.html
- **FHIRPath 문맥**
  - `%resource`는 QuestionnaireResponse 루트이고, `%context`는 해당 linkId의 응답 item이다.
  - SDC 보충으로 `%questionnaire`, `%qitem`, `weight()`, `sum()`, `count()` 등이 있다.
  - 미응답 항목은 FHIRPath 규칙에 따라 빈 집합이 된다.
- FHIRPath의 현재 게시본은 v3.0.0이다. 단일 입력 연산자에 빈 컬렉션이 들어가면 결과도 빈 컬렉션이다. https://hl7.org/fhirpath/
- **Adaptive questionnaire**: 서버가 `$next-question`으로 다음 문항을 내려주는 모델이다. 우리 서비스의 대화 루프와 개념적으로 겹친다. https://hl7.org/fhir/uv/sdc/STU4/adaptive.html

**plain enableWhen으로 부족한 경우** (위 SDC 문구를 근거로 정리):

1. AND와 OR를 섞는 경우. 예: "A이고 (B 또는 C)". enableBehavior는 한 항목의 모든 조건에 한 가지 결합만 적용한다.
2. `not`, `nand` 등을 쓰는 경우.
3. 두 답끼리 비교하는 경우. 예: "Q_a > Q_b".
4. 계산값이나 점수로 판단하는 경우. 예: 주종별 합계, 개수.
5. 반복 그룹 안팎에서 참조가 모호한 경우.
6. launchContext(나이, 성별 등) 같은 외부 문맥으로 판단하는 경우.

요구사항 (c)의 세 예는 여기에 해당하지 않는다.

---

## 3. 사용자 정의 데이터 (d)를 붙이는 방법

### 3.1 스펙이 정한 방식: extension

- extension의 url은 "SHALL be a reference to the canonical URL of a StructureDefinition that defines the extension"이며 절대 URL이어야 한다(복합 확장의 자식은 예외). https://hl7.org/fhir/R5/extensibility.html
- 정의(StructureDefinition)는 소비자가 구할 수 있어야 한다(SHOULD). URL을 직접 resolve하거나 레지스트리에 게시하는 방법이 있다. 출처는 위와 같다.
- 무시해도 안전하지 않은 확장만 `modifierExtension`을 쓴다. LLM 문구는 의미를 바꾸지 않으므로 일반 extension이 맞다. 출처는 위와 같다.
- 관례적인 URL 형태:
  - HL7 core: `http://hl7.org/fhir/StructureDefinition/<code>`
  - Questionnaire 전용 core: `http://hl7.org/fhir/StructureDefinition/questionnaire-<code>`
  - SDC: `http://hl7.org/fhir/uv/sdc/StructureDefinition/sdc-questionnaire-<code>`
  - https://hl7.org/fhir/uv/sdc/STU4/rendering.html
  - 우리 확장이라면 `https://<우리 도메인>/fhir/StructureDefinition/<code>` 형태가 된다.
- 하나의 값에 여러 하위 값이 붙는 경우(예: (field, reason) → 문구)는 complex extension으로 만든다. 확장은 값이나 하위 확장 중 하나만 가질 수 있다. https://hl7.org/fhir/R5/extensibility.html

### 3.2 core와 SDC 요소가 (d)를 얼마나 덮는가

| (d) 항목 | 표준 후보 | 적합도 |
|---|---|---|
| 문항별 질문 문장 | `item.text` (+ `rendering-markdown`/`rendering-xhtml` 확장) | 적합 https://hl7.org/fhir/R5/questionnaire-definitions.html , https://hl7.org/fhir/uv/sdc/STU4/rendering.html |
| 문항 번호 표시 | `item.prefix` ("1(a)" 등) | 적합(표시용 라벨) https://hl7.org/fhir/R5/questionnaire-definitions.html |
| 주제 구절 | `sdc-questionnaire-shortText` ("short text ... alternate display ... on smaller devices") | 부분적. 의미는 다르지만 짧은 라벨로 쓸 수 있다 https://hl7.org/fhir/uv/sdc/STU4/rendering.html |
| 선택지 문구 | `answerOption.valueCoding.display`, `optionPrefix` | 코드값의 표시명까지만 덮는다 |
| 값→구절 렌더링 규칙 (true→"진단 받음", 숫자+단위→"1년에 10번", 근사값→"쯤") | 해당 없음 | 표준 없음. 자체 확장이나 별도 산출물이 필요하다. 근사값을 표현하는 표준 확장이 있는지는 **(미검증)** |
| (field, reason) 재질문 문구 | `targetConstraint.human`은 제약 위반 메시지 | 부분적. FHIRPath 제약에 묶인 오류문만 표현하며 LLM 사유 코드 체계는 없다 |
| 보류(hold) 라벨 | 해당 없음 | 표준 없음 |
| 의미 코드 | `item.code` (LOINC 등) | (d)와 무관. 추후 매핑용 https://hl7.org/fhir/R5/questionnaire-definitions.html |
| 다국어 | core `translation` 확장 | 현재 불필요 https://hl7.org/fhir/extensions/StructureDefinition-translation.html |

### 3.3 별도 산출물(companion artifact)

- 스펙과 SDC가 "Questionnaire 밖의 문구 팩"을 정의하거나 권장하는 문구는 찾지 못했다. 공식 권고가 없다는 점은 **(미검증)** 이다.
- 스펙이 제공하는 연결 수단은 다음과 같다.
  - 식별: `Questionnaire.url|version`
  - 항목 연결: `linkId`
  - linkId는 응답에서도 같은 값이므로 외부 산출물의 키로 안정적이다. https://hl7.org/fhir/R5/questionnaire.html
- 따라서 별도 산출물은 표준을 위반하지 않지만, 표준 도구(validator, 렌더러)가 해당 파일을 이해하지 못한다는 비용이 있다.

---

## 4. Python 도구

### 4.1 Questionnaire 파싱과 타입 모델

**fhir.resources**

- 버전 8.3.0 (2026-07-03), Python ≥3.8, PyPI 분류자 기준 BSD 라이선스. https://pypi.org/project/fhir.resources/
- GitHub 라이선스 표시는 NOASSERTION이다. 마지막 push는 2026-11-27, 열린 이슈는 61개다. https://github.com/nazrulworld/fhir.resources
- Pydantic v2 지원:
  - 7.1.0 (2023-12-14)에서 "Drop support for pydantic v1" 했다. https://pypi.org/project/fhir.resources/
  - 의존성 `fhir-core`(1.1.12, 2026-10-18)가 `pydantic>=2.7.4,<3`을 요구한다. https://pypi.org/project/fhir-core/
- 지원 FHIR 버전:
  - 기본은 R5 (5.0.0)이고, 하위 패키지로 `R4B`와 `STU3`이 있다.
  - 순수 R4 하위 패키지는 7.0.0부터 없다. https://pypi.org/project/fhir.resources/
  - R4B의 Questionnaire는 R4와 변경이 없으므로 `fhir.resources.R4B.questionnaire`로 R4 형태 Questionnaire를 다룰 수 있다. https://hl7.org/fhir/R4B/questionnaire.html
- 한계:
  - README에 "doesn't enforce enum based validation"이라고 적혀 있다. https://pypi.org/project/fhir.resources/
  - **(로컬 검증)** 결과:
    - 잘못된 `item.type`(`"not-a-type"`)이 R4B와 R5 모두에서 통과했다.
    - 중복 linkId(que-2)가 통과했다.
    - enableBehavior 없이 enableWhen 2개를 둔 경우(que-12)가 통과했다.
    - `status` 누락과 `enableWhen.answer[x]` 누락은 거부됐다.
    - 즉 **구조와 cardinality는 검사하지만 코드값과 FHIRPath 불변식은 검사하지 않는다**.
    - 확장은 범용 `Extension` 객체로 파싱되므로, 우리 확장 내용의 타입 검증은 별도로 해야 한다.

**대안**

- `fhircraft` 0.9.0 (2026-09-06): MIT, Beta, Python ≥3.11, R4/R4B/R5 지원. https://pypi.org/project/fhircraft/ , https://github.com/luisfabib/fhircraft
  - StructureDefinition과 IG 패키지로 Pydantic 모델을 생성한다고 주장한다.
  - 제약 검증, FHIRPath, FHIR Mapping Language도 지원한다고 주장한다.
  - 위 주장은 **(미검증)**: 실행해 보지 않았다.
- `fhirpath`(nazrulworld) 0.10.5: 마지막 릴리스가 2020-12-17이고 GPLv3다. 유지보수가 중단된 것으로 보아 제외한다. https://pypi.org/project/fhirpath/

### 4.2 enableWhen / enableWhenExpression 평가기

- **유지보수되는 Python enableWhen 평가기는 찾지 못했다.** GitHub 저장소 검색과 아래 후보 확인 기준이며, 전수 조사는 아니므로 **(미검증)** 이다.
  - `beda-software/fhir-sdc` (MIT, 2026-11 활동)는 Python SDC 마이크로서비스다. https://github.com/beda-software/fhir-sdc
    - `$assemble`, `$populate`, `$extract`, `$constraint-check`를 제공한다.
    - `app/sdc/*.py` 소스에 enableWhen 처리 코드가 없다. 직접 grep으로 확인했다.
    - FHIRPath는 fhirpathpy를 쓴다.
  - 기준 구현으로 비교해 볼 만한 것은 JS/TS 렌더러다.
    - LHC-Forms: 자체 형식이 있고 SDC는 "partially supports" 한다. https://github.com/LHNCBC/lforms
    - Smart Forms: Apache-2.0. https://github.com/aehrc/smart-forms
    - Java HL7 Validator의 `EnableWhenEvaluator`. 4.3절 참조.
- **fhirpathpy**
  - 버전 2.2.4 (2026-08-25), MIT, Python ≥3.10. https://pypi.org/project/fhirpathpy/ , https://github.com/beda-software/fhirpath-py
  - DSTU2/STU3/R4/R5 모델과 사용자 정의 함수를 지원한다.
  - **(로컬 검증)** 결과:
    - `%resource`를 context로 직접 넘겨야 한다. 넘기지 않으면 `ValueError: undefined environment variable`이 난다.
    - SDC 보충 함수와 변수(`%questionnaire`, `%qitem`, `weight()`)는 패키지 안에 없다. 소스를 grep해 확인했다.
    - 미응답 항목과의 비교는 `[]`(빈 집합)을 반환하고 `.not()`도 `[]`다. 따라서 SDC 규칙인 "빈 집합 = false"는 호출하는 쪽에서 처리해야 한다.

### 4.3 HL7 FHIR Validator (Java CLI)

- 저장소는 `hapifhir/org.hl7.fhir.core`(Apache-2.0)이고 `validator_cli.jar`로 배포한다. 최신 릴리스는 7.0.8 (2026-11-26)이다. https://github.com/hapifhir/org.hl7.fhir.core/releases
- 빌드 최소 Java는 17이다. 내부는 R5 기반이지만 다른 버전도 검증한다. https://github.com/hapifhir/org.hl7.fhir.core
- CLI 옵션(소스 확인): https://github.com/hapifhir/org.hl7.fhir.core/tree/master/org.hl7.fhir.validation.cli/src/main/java/org/hl7/fhir/validation/cli/picocli/options
  - `-version`: 기본값은 5.0이다. R4는 `-version 4.0`으로 지정한다.
  - `-ig [package|file|folder|url]`: 로컬 폴더의 conformance 리소스를 불러온다. 자체 확장 StructureDefinition을 이 방법으로 넣는다. 버전을 지정하지 않으면 패키지 캐시를 우선 쓰고, 캐시에 없으면 온라인에서 받는다.
  - `-tx n/a`: 터미놀로지 서버 없이 실행한다.
  - `-no-http-access`: 모든 HTTP 접근을 막는다.
  - `-extension <domain|any>`: 확장을 허용할 URL 도메인을 지정한다.
  - `-questionnaire none|check|required`: QuestionnaireResponse를 Questionnaire에 대해 검증한다.
- Questionnaire 전용 검사(소스 확인): https://github.com/hapifhir/org.hl7.fhir.core/blob/master/org.hl7.fhir.validation/src/main/java/org/hl7/fhir/validation/instance/type/QuestionnaireValidator.java , 메시지는 `org.hl7.fhir.utilities/src/main/resources/Messages.properties`
  - 오류: enableWhen 대상 linkId 없음, 자기 참조, 내부(자식) 질문 참조.
  - 경고: "The target of this enableWhen rule ... comes after the question itself".
  - 확장 정의를 찾지 못하면 "could not be found so is not allowed here" 메시지를 낸다.
  - QR 검증 때 `EnableWhenEvaluator`가 enableWhen과 FHIRPath enableWhenExpression을 평가한다. https://github.com/hapifhir/org.hl7.fhir.core/blob/master/org.hl7.fhir.validation/src/main/java/org/hl7/fhir/validation/instance/utils/EnableWhenEvaluator.java
- **오프라인 검증 가능성**:
  - 옵션상으로는 가능하다. `hl7.fhir.r4.core`, 확장 팩, `hl7.fhir.uv.sdc` 패키지를 미리 캐시에 받아 두고 `-ig <로컬 폴더> -tx n/a -no-http-access`로 실행하면 된다.
  - 실제 실행은 하지 않았으므로(이 환경에 Java가 없음) **(미검증)** 이다.

---

## 5. FHIR 밖의 대안 (각 한 줄)

- **openEHR 템플릿(OPT)**: 아키타입을 평탄화한 데이터 모델 산출물이다. 템플릿 명세에는 스킵이나 표시 로직이 다뤄지지 않아 (c)를 따로 마련해야 한다. 적합도가 낮다. https://specifications.openehr.org/releases/AM/latest/OPT2.html
- **LHC-Forms 자체 형식**: NLM의 웹 컴포넌트 전용 형식이고 프로젝트 자체가 FHIR SDC 지원을 확대하는 중이다. 굳이 고를 이유가 없다. https://github.com/LHNCBC/lforms
- **SurveyJS JSON**: `visibleIf: "{age} >= 21"`와 `empty`/`notempty` 연산자로 (c)를 잘 표현한다. 라이브러리는 MIT다. 다만 Python 평가기와 의료 표준 연계가 없다. https://surveyjs.io/form-library/documentation/design-survey/conditional-logic , https://github.com/surveyjs/survey-library
- **ODK XLSForm**: 스프레드시트로 작성한다. `relevant`(`${likes_pizza} = 'yes'`), `begin repeat`, choices 시트, `label::언어`, settings `version`을 제공한다. 작성 편의성은 최고이고 `pyxform`(BSD-2-Clause)이 XForm으로 변환한다. 조건식은 XPath이고, 우리 런타임에서 쓰려면 XPath 평가기가 필요하다. https://xlsform.org/en/ , https://github.com/XLSForm/pyxform

---

## 6. 결론과 권장안

### 6.1 권장 형식

1. **정의 본체 = FHIR Questionnaire, R4 형태(R4B 모델로 파싱)**
   - R4 형태를 고르는 이유:
     - SDC STU4가 R4 기반이다.
     - 추후 QuestionnaireResponse를 R4 생태계로 내보내기 쉽다.
     - R4B의 Questionnaire는 R4와 같다.
   - R5를 고르면 `coding`과 `answerConstraint`가 더 깔끔하지만 SDC는 cross-version 확장으로만 R5 요소를 쓴다. https://hl7.org/fhir/uv/sdc/STU4/index.html
   - 대응 관계:
     - (a)는 item 순서, (b)는 type·answerOption·group, (e)는 `url`(정체성)과 `version`(개정)으로 표현한다.
     - (c)는 **core `enableWhen`만** 사용하고 enableWhenExpression은 쓰지 않는다. 필요해질 때만 도입한다.
     - `item.text`(질문 문장)와 `item.prefix`(번호)는 표준 요소로 둔다.
2. **LLM 문구 팩 = 별도 JSON/YAML + 자체 Pydantic 모델**
   - 키는 `(questionnaire_url, version_range)`와 `linkId`다.
   - 내용: 주제 구절, 값→구절 렌더링 규칙(boolean 매핑, 숫자+단위 템플릿, 근사 접미사), `(linkId, reason_code)`별 재질문 문구, 보류 라벨.
   - 이유:
     - fhir.resources는 확장 내용을 타입 검증하지 않는다.
     - complex extension으로 넣으면 JSON이 장황해지고 어차피 자체 모델이 필요하다.
     - FHIR 본체는 표준 validator를 깨끗하게 통과하는 상태로 유지된다.
   - 대안: 문구를 자체 extension(자체 StructureDefinition + 절대 URL)으로 Questionnaire 안에 넣고 validator `-ig`로 검증하는 방법도 스펙에 맞는다. "한 파일"이 운영상 중요하면 이 방법을 고른다.

### 6.2 도구

- 파싱: `fhir.resources` 8.x (`fhir.resources.R4B.questionnaire.Questionnaire`). Pydantic v2라 FastAPI와 그대로 맞물린다.
- 불변식과 참조 검사: CI에서 HL7 `validator_cli.jar`(Java 17)를 패키지 캐시를 미리 받아 둔 오프라인 모드로 실행한다. 이 실행은 **(미검증)** 이다.
- FHIRPath: enableWhenExpression을 도입할 때만 `fhirpathpy`를 쓴다.
- 교차 확인: LHC-Forms나 Smart Forms에 같은 Questionnaire를 띄워 enableWhen 결과를 비교한다(선택).

### 6.3 트레이드오프

- 장점:
  - 표준 형식이라 추후 QR 내보내기가 linkId 그대로 이어진다.
  - 외부 렌더러와 validator로 정의를 교차 검증할 수 있다.
  - 규칙이 데이터(enableWhen)에 있어 "하드코딩 금지"를 만족한다.
- 단점:
  - Python에 enableWhen 런타임이 없어 직접 써야 한다.
  - fhir.resources가 코드값과 불변식을 검사하지 않는다.
  - 문구 팩과 본체의 동기화 검사가 필요하다.
  - Validator가 Java라 CI 의존성이 생긴다.
  - R4의 연산자 정의 문구가 부정확해 R5 문구를 기준으로 삼아야 한다.

### 6.4 직접 구현해야 하는 부분

1. **enableWhen 평가기**:
   - 연산자 7종을 R5 정의대로 구현한다. 특히 `!=`는 미응답이면 true, 나머지는 미응답이면 false다.
   - `enableBehavior`의 all/any를 처리한다.
   - 조상이 비활성이면 자손도 비활성으로 전파한다.
   - "비활성 항목 참조 = 미응답"으로 취급한다.
   - Coding은 system+code로 비교하고, integer와 decimal 비교를 처리한다.
2. **진행 엔진**:
   - 깊이 우선 순서로 "다음 활성·미응답 항목"을 고른다.
   - 답이 바뀌면 다시 평가한다.
   - 비활성이 된 항목의 저장된 답을 제거하거나 무시한다(SDC "no answers are stored for non-enabled content").
3. **답 검증**:
   - type, answerOption 소속 여부, `minValue`/`maxValue` 확장 값을 확인한다.
   - required는 활성 항목에만 적용한다.
4. **로드 시 린트**(fhir.resources가 놓치는 것):
   - linkId 유일성(que-2), que-12
   - `item.type` 코드값
   - enableWhen 대상이 존재하고 앞에 있는지
   - 자기 참조나 자식 참조가 없는지
5. **문구 팩**:
   - Pydantic 스키마를 둔다.
   - 모든 linkId와 필드 키가 본체에 존재하는지, 모든 질문 항목에 필수 문구가 있는지 교차 검증한다.
   - 값→구절 렌더러(템플릿, "쯤" 처리)를 만든다.
     - **2026-11-29 대체됨(감사 R12-5).** 이 권고는 채택하지 않는다. 프레임워크는 언어 처리를 하지 않는다(Q80). 값 문구는 자리표 `{value}` 하나만 있는 단순 문자열이고, 근사 표지는 데이터에 적힌 문자열을 뒤에 붙일 뿐이다. 바른 계약은 `docs/superpowers/specs/2026-11-29-model-input-correction-design.md` §3이다.
6. **버전 정책**:
   - `url` 고정 + `version` 증가 = 개정이고, 다른 `url` = 다른 문진표다.
   - 문구 팩이 어떤 version 범위에 적용되는지 선언하고, 저장된 응답이 어느 `url|version`에 묶이는지 기록한다.
   - R4에는 `versionAlgorithm`이 없으므로 비교 규칙(예: SemVer)은 우리가 정한다.
7. **근사값("쯤")**: 답 모델에 근사 플래그를 따로 두어야 한다. QR로 내보낼 때 쓸 표준 요소가 있는지는 **(미검증)** 이고, 없으면 자체 확장이 필요하다.
