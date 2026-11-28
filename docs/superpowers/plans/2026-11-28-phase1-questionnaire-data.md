# 1단계 문진표 데이터 Implementation Plan

> **2026-11-29 일부 대체됨:** 이 계획의 문구 계층 부분(Global Constraints의 학습 문구 관련 줄, Jinja2 렌더링, 재현 시험)은 `docs/superpowers/plans/2026-11-29-model-input-correction.md`로 대체됐다.

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 국가건강검진 문진표를 FHIR Questionnaire와 문구 파일로 만든다. 그것을 검증하며 도메인 타입으로 불러오고, 분기를 평가하고, B 입력 문구를 그리는 코드를 만든다. 완료 조건은 학습 데이터 짝 전부에서 문구가 재현되는 것이다. (2026-11-29 폐기됨: 이 기준은 틀린 전제였다. 완료 조건은 모양 시험이다. `docs/superpowers/specs/2026-11-29-model-input-correction-design.md` 참고.)

**Architecture:** 도메인에는 순수 타입(`openit.domain.questionnaire`), 분기 평가(`openit.domain.enablement`), `PhraseBook` 포트(`openit.domain.ports`)만 둔다. 파일 읽기, FHIR 파싱, YAML, Jinja2 샌드박스 렌더링은 `openit.adapters.questionnaire` 패키지가 맡는다. 학습 데이터에서 문항별 구절을 뽑는 도구는 `tools/`에 둔다.

**Tech Stack:** Python 3.12, Pydantic v2, fhir.resources 8.x(R4B 모델), PyYAML, Jinja2(SandboxedEnvironment, StrictUndefined), pytest, import-linter

**Spec:** `docs/superpowers/specs/2026-11-28-phase1-questionnaire-data-design.md`(이하 "설계"). 문구 규칙의 정확한 구절과 예는 `docs/research/b-input-phrase-rules.md`(이하 "문구 분석")에, 표시 문구는 `docs/research/national-screening-form-2026.md`(이하 "양식 원문")에 있다.

## Global Constraints

- 문항 ID, 칸 키, 값 종류, 선택지 코드는 학습 데이터가 정본이다. 학습 데이터에 없는 코드를 넣지 않는다(설계 3장).
- 문진표별 규칙과 구절은 Python 코드에 들어가지 않는다. 문항 ID, 칸 키, 구절 문자열을 `src/`에 쓰지 않는다. 예외는 시험과 `tools/`의 학습 데이터 키 이름(`question_id`, `messages` 등)뿐이다.
- 학습 데이터 경로는 `OPENIT_DATASET_DIR`로만 받는다(`tests.support.dataset`). 무거운 시험에는 `@pytest.mark.dataset`을 붙인다.
- `fhir.resources`, `yaml`, `jinja2`는 `openit.adapters`와 `tools`에서만 import한다. Task 1에서 domain 금지 계약을 만든다.
- 분기 연산자는 `=`와 `>`뿐이다. 뜻은 R5 정의를 따르고, 평가 결과는 세 상태다(설계 6장, 8장).
- 틀은 `jinja2.sandbox.SandboxedEnvironment(undefined=StrictUndefined, autoescape=False)`에서만 돈다.
- 문진표 식별: `url = "https://openit.local/fhir/Questionnaire/national-health-screening"`, `version = "1.0.0"`.
- 커밋 메시지 끝에 `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`을 붙인다. 작업은 `phase1-questionnaire-data` 브랜치에서 한다.

## Review Focus

1. **틀이 정의 안 된 이름을 씀(오타 `{{ valeu }}`):** 불러올 때 오류여야 한다. 문진 중에 처음 그릴 때 터지면 안 된다. → Task 5에서 모든 틀을 견본 값으로 한 번씩 그려 보는 불러오기 검사로 고정한다.
2. **틀이 샌드박스를 벗어나려 함(`{{ ''.__class__ }}`):** 불러올 때 `SecurityError`로 거부해야 한다. → Task 6 시험이 고정한다.
3. **같은 판인데 내용이 다른 파일:** 해시가 달라야 한다. 해시는 세 파일 중 하나만 바뀌어도 바뀐다. → Task 5 시험이 고정한다.
4. **학습 데이터에 없는 (reason, 칸 묶음):** 칸별 문구로 만들 수 있으면 만들고, 없으면 예외가 아니라 `None`을 돌려줘야 한다. → Task 6 시험이 고정한다.
5. **문항이 섞인 values(Q4 답과 Q4_1.status 등):** 문항 접두가 바뀌는 첫 구절에만 붙어야 한다. → Task 6 시험과 Task 9 재현 시험이 고정한다.

---

### Task 1: 도메인 문진표 타입과 domain 금지 계약

**Files:**
- Create: `src/openit/domain/questionnaire.py`
- Test: `tests/domain/__init__.py`, `tests/domain/test_questionnaire.py`
- Modify: `pyproject.toml`(`uv add pydantic fhir.resources pyyaml jinja2`, `uv add --dev types-PyYAML`, import-linter forbidden 계약)

**Interfaces:**
- Produces(`openit.domain.questionnaire`, 모두 `pydantic.BaseModel`, `model_config = ConfigDict(frozen=True)`):
  - `ValueKind(StrEnum)`: `BOOLEAN="boolean"`, `INTEGER="integer"`, `DECIMAL="decimal"`, `CHOICE="choice"`
  - `Choice`: `code: str`, `display: str`
  - `Field`: `key: str`, `kind: ValueKind`, `text: str`, `choices: tuple[Choice, ...] = ()`
  - `Operator(StrEnum)`: `EQ="="`, `GT=">"`
  - `EnableCondition`: `field_key: str`, `operator: Operator`, `value: bool | int | float | str`
  - `EnableBehavior(StrEnum)`: `ALL="all"`, `ANY="any"`
  - `Item`: `id: str`, `prefix: str`, `text: str`, `section: str`, `fields: tuple[Field, ...]`, `conditions: tuple[EnableCondition, ...] = ()`, `behavior: EnableBehavior = EnableBehavior.ALL`
  - `Questionnaire`: `url: str`, `version: str`, `title: str`, `items: tuple[Item, ...]`. 메서드 `item(item_id) -> Item`(없으면 `KeyError`), `field(field_key) -> Field`, `item_of(field_key) -> Item`, `index(item_id) -> int`
  - `SavedValue = bool | int | float | str`. 저장 값 지도는 `Mapping[str, SavedValue]`(칸 키 → 값)
  - `Enablement(StrEnum)`: `ENABLED`, `NOT_APPLICABLE`, `PARENT_UNANSWERED`

- [ ] **Step 1: 시험을 먼저 쓴다.** `tests/domain/test_questionnaire.py`에 작은 `Questionnaire`(문항 둘, 칸 셋)를 만들고 다음을 확인한다.
  - `item("Q2").id == "Q2"`, `field("Q2.x").kind is ValueKind.INTEGER`, `item_of("Q2.x").id == "Q2"`, `index("Q2") == 1`
  - 없는 ID는 `KeyError`다.
  - frozen이라 속성을 바꾸면 `ValidationError`다.
- [ ] **Step 2: 실패를 확인한다.** `uv run pytest tests/domain -v` → `ModuleNotFoundError`
- [ ] **Step 3: 구현한다.** 의존성을 추가하고, `questionnaire.py`를 만들고, `pyproject.toml`에 아래 계약을 더한다.

```toml
[[tool.importlinter.contracts]]
name = "Domain knows no I/O or file-format libraries"
type = "forbidden"
source_modules = ["openit.domain"]
forbidden_modules = ["fhir", "yaml", "jinja2"]
```

`include_external_packages = true`를 `[tool.importlinter]`에 더한다. `fhir.resources`의 최상위 패키지 이름이 `fhir`인지 설치본에서 확인한다.
- [ ] **Step 4: 통과와 계약을 확인한다.** `uv run pytest -q && uv run mypy && uv run lint-imports` → 모두 통과, `Contracts: 2 kept`. 확인한 뒤에는 `openit/domain/questionnaire.py`에 임시로 `import yaml`을 넣어 BROKEN을 보고 되돌린다.
- [ ] **Step 5: 커밋한다.** `git commit -m "Add domain questionnaire types and forbid I/O libraries in domain"`

---

### Task 2: 분기 평가

**Files:**
- Create: `src/openit/domain/enablement.py`
- Test: `tests/domain/test_enablement.py`

**Interfaces:**
- Consumes: Task 1의 타입
- Produces: `enablement(item: Item, questionnaire: Questionnaire, saved: Mapping[str, SavedValue]) -> Enablement`

규칙(설계 6장):
- 조건이 없으면 `ENABLED`다.
- 조건 하나의 결과는 세 상태 중 하나다.
  - 가리키는 칸의 문항이 `ENABLED`가 아니면, 그 문항의 상태를 그대로 물려받는다(재귀).
  - 칸에 값이 없으면 `PARENT_UNANSWERED`다.
  - 값이 있으면 연산자로 비교해 참이면 `ENABLED`, 거짓이면 `NOT_APPLICABLE`이다. `=`는 같음, `>`는 숫자 비교다. 값 종류가 맞지 않으면 거짓이다.
- `ALL`: 하나라도 `PARENT_UNANSWERED`면 그것, 아니면 하나라도 `NOT_APPLICABLE`이면 그것, 아니면 `ENABLED`다.
- `ANY`: 하나라도 `ENABLED`면 그것, 아니면 하나라도 `PARENT_UNANSWERED`면 그것, 아니면 `NOT_APPLICABLE`이다.

- [ ] **Step 1: 시험을 먼저 쓴다.** 이름과 단언은 다음과 같다.
  - `test_no_condition_is_enabled`
  - `test_eq_true_saved_true_enabled`
  - `test_eq_true_saved_false_not_applicable`
  - `test_missing_value_parent_unanswered`
  - `test_gt_zero`: `days=0`이면 `NOT_APPLICABLE`, `days=3`이면 `ENABLED`
  - `test_gt_with_non_number_is_not_applicable`
  - `test_inherits_parent_state`: B가 A.x에 기대고 A가 `NOT_APPLICABLE`이면 B도 `NOT_APPLICABLE`
  - `test_all_combination_order`
  - `test_any_combination_order`
- [ ] **Step 2: 실패를 확인한다.** `uv run pytest tests/domain/test_enablement.py -v` → `ModuleNotFoundError`
- [ ] **Step 3: 구현한다.**
- [ ] **Step 4: 통과를 확인한다.** `uv run pytest -q && uv run mypy && uv run lint-imports`
- [ ] **Step 5: 커밋한다.** `git commit -m "Evaluate enableWhen conditions as three-state enablement"`

---

### Task 3: 한국어 필터

**Files:**
- Create: `src/openit/adapters/questionnaire/__init__.py`, `src/openit/adapters/questionnaire/korean.py`
- Test: `tests/adapters/__init__.py`, `tests/adapters/questionnaire/__init__.py`, `tests/adapters/questionnaire/test_korean.py`

**Interfaces:**
- Produces(`openit.adapters.questionnaire.korean`, 문진표와 무관한 순수 함수):
  - `josa(word: str, pair: str) -> str`: `pair`는 `"을/를"`, `"이/가"`, `"은/는"`, `"과/와"`다. 마지막 글자가 한글이면 받침으로 고른다. 받침이 있으면 앞쪽이다. 단어 끝의 괄호 덧말(예: `"양주(위스키 등)"`)은 무시하고 그 앞 글자로 판단한다. 한글이 아니면 뒤쪽이다.
  - `num_josa(n: float, pair: str) -> str`: 숫자를 한국어로 읽은 소리의 받침으로 고른다. 정수의 마지막 0이 아닌 자리를 기준으로 한다(1 일, 3 삼, 6 육, 7 칠, 8 팔은 받침, 2·4·5·9는 없음). 일의 자리가 0이면 그 자리 단위로 본다(십·백은 받침, 천·만은 받침). 소수(x.5 등)는 마지막 소수 자리 숫자로 본다.
  - `num(n: float) -> str`: 정수 값이면 `"3"`, 아니면 `repr`이 아닌 최단 표기(`"2.5"`)
  - `hm(minutes: int) -> str`: 60 미만이면 `"{m}분"`, 정확히 나누어떨어지면 `"{h}시간"`, 그 밖에는 `"{h}시간 {m}분"`

- [ ] **Step 1: 시험을 먼저 쓴다.** 표 기반 매개변수 시험이다.
  - `josa`: `("와인","을/를")→"을"`, `("맥주","을/를")→"를"`, `("양주(위스키 등)","을/를")→"를"`, `("막걸리","이/가")→"가"`
  - `num_josa(n, "이/가")`: 0.5→가, 1→이, 1.5→가, 2→가, 3→이, 4→가, 5→가, 6→이, 7→이, 8→이, 9→가, 10→이, 20→이. 관측값은 문구 분석 4.1에 있다.
  - `num`: 3.0→"3", 2.5→"2.5", 10→"10"
  - `hm`: 30→"30분", 60→"1시간", 90→"1시간 30분", 120→"2시간"
- [ ] **Step 2: 실패를 확인한다.** → `ModuleNotFoundError`
- [ ] **Step 3: 구현한다.** 받침 판단은 유니코드 한글 음절 산식 `(ord(c) - 0xAC00) % 28 != 0`으로 한다. 조사 라이브러리는 PyPI에서 유지보수되는 것(최근 1년 안 릴리스, 허용 라이선스)이 있으면 쓴다. 없거나 숫자 읽기를 지원하지 않으면 이 산식으로 직접 쓴다. 어느 쪽인지 장부에 판정(Ruling)으로 남긴다.
- [ ] **Step 4: 통과를 확인한다.** `uv run pytest tests/adapters -q && uv run mypy`
- [ ] **Step 5: 커밋한다.** `git commit -m "Add Korean particle and number formatting helpers"`

---

### Task 4: 본체 불러오기와 계약 검사

**Files:**
- Create: `src/openit/adapters/questionnaire/errors.py`, `src/openit/adapters/questionnaire/body.py`
- Test: `tests/adapters/questionnaire/test_body.py`, 견본 `tests/adapters/questionnaire/fixtures/mini/questionnaire.json`(구역 하나, 문항 셋, 분기 하나, 선택지 칸, 술 종류 묶음 하나와 술 종류를 모르는 칸)

**Interfaces:**
- Produces:
  - `errors.ContractProblem`: frozen dataclass(`file: str`, `location: str`, `message: str`)
  - `errors.QuestionnaireContractError(ValueError)`: `problems: tuple[ContractProblem, ...]`. 메시지에 모든 문제를 한 줄씩 담는다.
  - `body.parse_body(text: str, *, file: str = "questionnaire.json") -> Questionnaire`: 설계 6장과 9장의 규칙을 모두 검사한다. 문제가 하나라도 있으면 전부 모아 `QuestionnaireContractError`를 낸다.

- [ ] **Step 1: 시험을 먼저 쓴다.**
  - `test_mini_fixture_parses`: 문항 순서, `prefix`, `text`, 칸 종류, 선택지(`code`, `display`), 조건, `section`
  - 계약 위반은 견본 JSON을 고쳐 만드는 매개변수 시험 하나(`test_contract_violation`)로 쓴다. 각 경우에 `problems`의 `message`가 기대한 조각을 담는지 본다.
    - `status`가 `active`가 아님
    - `linkId` 중복
    - 허용되지 않는 `type`
    - 깊이 2에 칸을 둠
    - 칸 키의 접두가 문항과 다름
    - `enableWhen` 대상이 없음
    - `enableWhen` 대상이 뒤에 있음
    - 자기 참조
    - 연산자 `!=`
    - 조건이 둘인데 `enableBehavior`가 없음
    - 칸이나 술 묶음에 `enableWhen`을 둠
    - `choice`에 `answerOption`이 없음
    - 선택지 `code`가 빔
    - `url`이나 `version`이 없음
    - `version`이 SemVer가 아님
  - `test_all_problems_reported_together`: 위반 셋을 섞은 파일 → `problems` 길이 3
- [ ] **Step 2: 실패를 확인한다.**
- [ ] **Step 3: 구현한다.** 먼저 `fhir.resources.R4B.questionnaire.Questionnaire.model_validate_json`으로 구조를 검사한다. 그 오류도 `ContractProblem`으로 옮긴다. 그다음 트리를 돌며 깊이별 역할을 확인하고 도메인 타입을 만든다.
- [ ] **Step 4: 통과를 확인한다.** `uv run pytest tests/adapters -q && uv run mypy && uv run lint-imports`
- [ ] **Step 5: 커밋한다.** `git commit -m "Parse and validate the FHIR questionnaire body"`

---

### Task 5: 문구 파일 모델, 묶어 불러오기, 판 해시

**Files:**
- Create: `src/openit/adapters/questionnaire/phrase_models.py`, `src/openit/adapters/questionnaire/loader.py`
- Test: `tests/adapters/questionnaire/test_loader.py`, 견본 `fixtures/mini/phrases.yaml`, `fixtures/mini/phrase-tables.yaml`

**Interfaces:**
- Produces:
  - `phrase_models`(Pydantic, `extra="forbid"`, frozen):
    - `QuestionnaireRef(url, version)`
    - `ItemPhrases(topic: str, question: str, label: str)`
    - `PhraseTables(questionnaire: QuestionnaireRef, items: dict[str, ItemPhrases])`
    - `FieldRule`:
      - `render: str`(틀), `display: str`(틀)
      - `ask: dict[str, str] = {}`(reason → 틀. 키 `"MISSING|UNCLEAR_TARGET"`처럼 `|`로 여러 reason을 묶을 수 있다)
      - `pair: str | None = None`(이 칸과 한 구절로 합칠 짝 칸 이름. 키가 아니라 이름 끝부분, 예 `"unit"`)
      - `pair_from_saved: bool = False`(이번 values에 짝이 없으면 저장 값에서 가져옴)
      - `approximate_suffix: bool = False`
    - `AskSet(reasons: tuple[str, ...], fields: tuple[str, ...], text: str)`: 칸 묶음 전체에 대한 틀
    - `HoldOverride(fields: tuple[str, ...], text: str)`
    - `ConfirmPrevious(reason: str, source: dict[str, str], prefix: str)`: 칸 무늬 → 비교할 칸 무늬
    - `Phrases`:
      - `questionnaire: QuestionnaireRef`
      - `join: str`, `item_prefix: str`(틀, `label`을 받음), `approximate_suffix: str`
      - `reference_items: dict[str, tuple[str, ...]]`
      - `item_vars: dict[str, dict[str, str]] = {}`(문항 무늬 → 틀에서 쓸 문항 고유 이름, 예 `{"disease": "고혈압"}`)
      - `beverages: dict[str, str]`, `units: dict[str, str]`
      - `fields: dict[str, FieldRule]`: 칸 무늬 → 규칙. 무늬에서 `*`는 키의 한 마디(문항 번호 `D03`이나 술 종류)와 맞는다. 칸마다 맞는 무늬가 정확히 하나여야 한다.
      - `ask_sets: tuple[AskSet, ...] = ()`, `hold_overrides: dict[str, tuple[HoldOverride, ...]] = {}`(문항 ID → 목록), `confirm_previous: tuple[ConfirmPrevious, ...] = ()`
  - `loader.QuestionnaireFiles`: frozen dataclass(`questionnaire_json: str`, `phrases_yaml: str`, `phrase_tables_yaml: str`)
  - `loader.read_questionnaire_dir(path: Path) -> QuestionnaireFiles`(파일 이름은 설계 5장)
  - `loader.LoadedQuestionnaire`: `questionnaire: Questionnaire`, `phrases: Phrases`, `tables: PhraseTables`, `content_hash: str`(소문자 hex SHA-256)
  - `loader.load_questionnaire(files: QuestionnaireFiles) -> LoadedQuestionnaire`
    - 본체를 불러온다(Task 4).
    - 두 YAML을 `yaml.safe_load`로 읽고 모델로 검증한다.
    - 교차 검사를 한다(설계 9장 마지막 항목).
      - `questionnaire` 참조가 같은지
      - 모든 문항에 `ItemPhrases`가 있는지
      - 모든 칸에 맞는 `FieldRule` 무늬가 정확히 하나인지
      - 무늬·`reference_items`·`hold_overrides`가 가리키는 대상이 있는지
      - 모든 틀이 컴파일되는지
      - 모든 `render`·`display`·`ask` 틀이 견본 값으로 그려지는지. 견본은 칸 종류별 대표값이고, 선택지는 첫 코드다.
    - 문제를 모두 모아 `QuestionnaireContractError`를 낸다.
    - 해시는 `sha256(b"\0".join([questionnaire_json, phrase_tables_yaml, phrases_yaml]의 UTF-8))`이다(파일 이름 순).

- [ ] **Step 1: 시험을 먼저 쓴다.**
  - `test_mini_loads`
  - `test_hash_changes_when_any_file_changes`(세 파일 각각)
  - `test_hash_stable`
  - `test_ref_mismatch_rejected`
  - `test_missing_item_phrases_rejected`
  - `test_field_without_rule_rejected`
  - `test_field_matching_two_patterns_rejected`
  - `test_unknown_reference_item_rejected`
  - `test_template_undefined_name_rejected`(Review Focus 1)
  - `test_extra_yaml_key_rejected`
- [ ] **Step 2: 실패를 확인한다.**
- [ ] **Step 3: 구현한다.** 틀 컴파일과 견본 그리기에는 Task 6의 환경 생성 함수 `make_environment()`가 필요하다. 그래서 이 작업에서 `rendering.py`에 `make_environment() -> SandboxedEnvironment`만 먼저 만든다. 필터 등록(Task 3 함수들)도 이때 한다.
- [ ] **Step 4: 통과를 확인한다.** `uv run pytest tests/adapters -q && uv run mypy && uv run lint-imports`
- [ ] **Step 5: 커밋한다.** `git commit -m "Load phrase files, cross-check them against the body, and hash the version"`

---

### Task 6: PhraseBook 포트와 Jinja2 구현

**Files:**
- Create: `src/openit/domain/ports.py`, `src/openit/adapters/questionnaire/rendering.py`(Task 5의 `make_environment` 포함)
- Test: `tests/adapters/questionnaire/test_rendering.py`

**Interfaces:**
- Produces:
  - `openit.domain.ports.ValueOut`: frozen Pydantic(`key: str`, `value: SavedValue | None`, `approximate: bool`). 2단계가 A 출력의 값에서 만든다.
  - `openit.domain.ports.PhraseBook(Protocol)`. 메서드는 모두 순수 함수다.
    - `topic(item_id: str) -> str`, `question(item_id: str) -> str`, `label(item_id: str) -> str`
    - `known(values: Sequence[ValueOut], saved: Mapping[str, SavedValue]) -> str`: 설계 7장과 문구 분석 3장을 따른다.
      - 짝 합치기를 한다. 짝 칸은 짝을 가진 쪽의 구절에 흡수된다.
      - `pair_from_saved`면 저장 값으로 보충한다.
      - `approximate_suffix`인 칸이 `approximate`이면 접미사를 붙인다.
      - 문항이 바뀌는 첫 구절에 `item_prefix`를 붙인다.
      - `join`으로 잇는다.
    - `ask(reason: str, targets: Sequence[str], values: Sequence[ValueOut], saved: Mapping[str, SavedValue]) -> str | None`: 설계 7장의 순서를 따른다(`ask_sets` → 칸별 `ask`를 `join`으로 잇기 → `None`).
    - `hold(targets: Sequence[str], *, limit_reached: bool) -> str`: `limit_reached`면 문항 라벨이다. 아니면 `hold_overrides`에서 칸 묶음이 정확히 같은 것을 찾고, 없으면 문항 라벨이다.
    - `previous(reason: str, targets: Sequence[str], saved: Mapping[str, SavedValue]) -> str`: 대상 칸(짝 포함)을 저장 값으로 그린다. `confirm_previous`에 맞는 reason이면 비교 칸으로 바꾸고 `prefix`를 붙인다. 접미사는 붙이지 않는다.
    - `current(targets: Sequence[str], values: Sequence[ValueOut], saved: Mapping[str, SavedValue]) -> str`: 대상 칸의 이번 값을 그린다. 짝 칸의 값이 이번 values에 없으면 저장 값을 쓴다. 접미사는 붙이지 않는다.
    - `display(field_key: str, value: SavedValue) -> str`
  - `rendering.JinjaPhraseBook(loaded: LoadedQuestionnaire)`: `PhraseBook` 구현. 틀에 주는 이름은 다음과 같다.
    - `value`
    - `pair`(짝 값 또는 `None`)
    - `beverage`(술 이름, 술 칸만)
    - `unit_name`(단위 이름, 짝이 unit일 때)
    - `item`(`label`과 `item_vars`)
    - `n`(`value`가 숫자일 때 같은 값)
    - 이번 values의 다른 값(`values`: 칸 이름 → 값. ask 끼워 넣기용)
    - 필터: `josa`, `num_josa`, `num`, `hm`

- [ ] **Step 1: 시험을 먼저 쓴다.** Task 5의 mini 견본에 칸 규칙을 넣어 단위 시험을 쓴다.
  - `test_known_boolean`
  - `test_known_pair_merge`
  - `test_known_pair_from_saved`
  - `test_known_pair_missing_half`: "(단위는 아직 모름)"꼴은 틀이 `pair is none`으로 그린다
  - `test_known_approximate_suffix_only_numbers`
  - `test_known_item_switch_prefix`(Review Focus 5)
  - `test_ask_set_takes_precedence`
  - `test_ask_composed_from_field_phrases`
  - `test_ask_none_when_unbuildable`(Review Focus 4)
  - `test_hold_override_exact_set`
  - `test_hold_limit_uses_label`
  - `test_previous_confirm_source_and_prefix`
  - `test_current_uses_saved_pair`
  - `test_sandbox_blocks_attribute_escape`: 틀 `{{ ''.__class__.__mro__ }}`가 불러오기에서 거부된다(Review Focus 2)
- [ ] **Step 2: 실패를 확인한다.**
- [ ] **Step 3: 구현한다.** 짝 합치기의 판단은 데이터(`pair`)로만 한다. 칸 이름을 코드에 적지 않는다.
- [ ] **Step 4: 통과를 확인한다.** `uv run pytest -q && uv run mypy && uv run lint-imports`
- [ ] **Step 5: 커밋한다.** `git commit -m "Render B-input phrases from data templates behind the PhraseBook port"`

---

### Task 7: 문항별 구절 추출 도구

**Files:**
- Create: `tools/__init__.py`, `tools/extract_phrase_tables.py`
- Test: `tests/tools/__init__.py`, `tests/tools/test_extract_phrase_tables.py`
- Modify: `pyproject.toml`(mypy `files`와 ruff 대상에 `tools` 포함)

**Interfaces:**
- Produces:
  - `Pair`: frozen dataclass(`a_input: Mapping[str, Any]`, `a_output: Mapping[str, Any]`, `b_input: Mapping[str, Any]`). scenario_id로 짝지은 A·B 행이다.
  - `topic_item(a_input, a_output) -> str`: 문구 분석 2장 규칙이다. `targets[0]`의 문항, 없으면 `values[0].key`의 문항, 없으면 `question_id`다. 칸 키에서 문항 ID를 얻는 규칙은 `문항.칸` / `문항[종류].칸`의 접두이고, Q1·Q2는 `Q1.D01`처럼 두 마디다.
  - `extract(pairs: Iterable[Pair], b_only: Iterable[Mapping[str, Any]]) -> dict[str, ItemPhrases]`. `b_only`는 짝 없는 B 행(START, LIMIT_REACHED)이다. 규칙:
    - `topic`: 짝의 `topic_item`별 B `topic`
    - `question`: 모든 B 행의 `next.question_id`별 `next.text` 빈도 1위다. 같으면 사전순이다.
    - `label`: LIMIT_REACHED 행의 `hold`를 그 행 topic의 문항 라벨로 쓴다(문구 분석 5장: LIMIT은 언제나 문항 라벨). LIMIT 행이 없는 문항은 HOLD·SKIP 짝 중 targets가 그 문항의 칸을 둘 이상 덮거나 status가 아닌 칸인 행의 `hold`다.
    - 한 문항에 topic이나 label이 둘 이상 나오면 `ValueError`다. 학습 데이터에는 그런 문항이 없다(문구 분석 2장).
  - CLI: `python tools/extract_phrase_tables.py --out PATH --url URL --version VER`. `OPENIT_DATASET_DIR`에서 `lora_a_train.jsonl`과 `lora_b_train.jsonl`을 읽는다. 출력은 `PhraseTables` 모양의 YAML이다. 키는 정렬하고 `allow_unicode=True`로 쓴다. 같은 입력이면 같은 바이트가 나와야 한다.

- [ ] **Step 1: 시험을 먼저 쓴다.** 가짜 행 몇 개로 다음을 확인한다.
  - `test_question_most_frequent`
  - `test_question_tie_breaks_lexicographically`
  - `test_topic_item_rule`(targets → values → question_id)
  - `test_topic_and_label_per_item`
  - `test_conflicting_topic_raises`
  - `test_output_is_deterministic`: 두 번 쓴 YAML 바이트가 같다
- [ ] **Step 2: 실패를 확인한다.**
- [ ] **Step 3: 구현한다.**
- [ ] **Step 4: 통과를 확인한다.** `uv run pytest tests/tools -q && uv run mypy`
- [ ] **Step 5: 커밋한다.** `git commit -m "Add the phrase-table extraction tool"`

---

### Task 8: 국가건강검진 문진표 데이터 파일

**Files:**
- Create: `questionnaires/national-health-screening/questionnaire.json`, `phrase-tables.yaml`(Task 7 도구로 생성), `phrases.yaml`
- Create: `src/openit/adapters/questionnaire/__init__.py`에 공개 이름 정리(`load_questionnaire`, `read_questionnaire_dir`, `JinjaPhraseBook`)
- Test: `tests/questionnaires/__init__.py`, `tests/questionnaires/test_national_health_screening.py`, `tests/questionnaires/expected_form.py`(양식 원문의 번호와 문항 문장 목록)

**Interfaces:**
- Consumes: Task 4~7 전부
- Produces: 실제 문진표 디렉터리. 시험은 그 위치를 저장소 안 상대 경로(`questionnaires/national-health-screening`)로 찾는다. 저장소 안 경로이므로 §14에 걸리지 않는다.

- [ ] **Step 1: 시험을 먼저 쓴다.**
  - `test_loads_without_contract_errors`
  - `test_identity`: url, `version == "1.0.0"`
  - `test_item_order`: 문항 ID 31개가 설계·문구 분석 순서와 같다. 기대 목록은 시험에 적는다.
  - `test_enable_conditions`: 설계 6장 표의 다섯 가지
  - `test_reference_items`: 문구 분석 11장 표
  - `test_form_wording`: 문항 `prefix`·`text`가 `expected_form.py`와 같다(차이는 설계 3장의 것만)
  - `@pytest.mark.dataset test_items_fields_and_codes_match_training_data`: A 학습 데이터 세 split의 모든 `question_id`, values `key`, 선택지 값 집합이 본체의 문항·칸·선택지 코드와 같다. 값 종류도 맞아야 한다. 정수만 나오면 integer, 소수가 하나라도 나오면 decimal, 문자열이면 choice다.
  - `@pytest.mark.dataset test_phrase_tables_up_to_date`: 도구를 다시 돌린 출력이 커밋된 파일과 바이트까지 같다.
  - `@pytest.mark.dataset test_q7_drinking_condition_assumption`: 설계 11장 "분기 가정"
- [ ] **Step 2: 실패를 확인한다.** 파일이 없어서 실패해야 한다.
- [ ] **Step 3: 파일을 쓴다.**
  - `questionnaire.json`은 양식 원문과 학습 데이터 칸 목록으로 손으로 쓴다. 공식 양식과 다른 점(설계 3장: 6-1 "아니요" 뺌, 8-2·9-2 분 저장, 더한 분기 둘)은 Questionnaire `description`(표준 요소, markdown)에 적는다.
  - `phrase-tables.yaml`은 도구로 만든다(`OPENIT_DATASET_DIR=NoneCommit/openit-dataset1118 uv run python tools/extract_phrase_tables.py --out …`).
  - `phrases.yaml`은 문구 분석 3~6장의 표를 틀로 옮겨 쓴다.
- [ ] **Step 4: 통과를 확인한다.** `uv run pytest -q`, 이어서 `OPENIT_DATASET_DIR=NoneCommit/openit-dataset1118 uv run pytest -m dataset tests/questionnaires -v`
- [ ] **Step 5: 커밋한다.** `git commit -m "Add the national health screening questionnaire data files"`

---

### Task 9: 학습 데이터 문구 재현 시험

**Files:**
- Create: `tests/questionnaires/test_phrase_reproduction.py`, `tests/support/b_input_emulation.py`(2단계 몫의 규칙을 흉내 내는 시험 도우미)
- Modify: 재현이 안 되는 곳을 고치기 위해 `phrases.yaml`(필요하면 Task 6 코드)

**Interfaces:**
- Consumes: Task 6 `JinjaPhraseBook`, Task 8 실제 파일
- Produces: `tests.support.b_input_emulation.expected_phrase_fields(a_input: dict, a_output: dict, book: PhraseBook) -> dict[str, str]`. 이 함수는 문구 분석의 2단계 몫 규칙으로 B 입력의 `topic`, `known`, `ask`, `hold`, `previous`, `current` 중 해당하는 키만 만든다.
  - 규칙: topic 문항 고르기(2장), 저장 값 거르기와 CONFIRM의 빈 known(3.1), REDIRECT 이어 받기 중 A 입력으로 재현되는 398행꼴(6장)
  - `saved`는 A 입력 state의 ANSWERED 값으로 만든다.

- [ ] **Step 1: 시험을 먼저 쓴다.** `@pytest.mark.dataset test_phrases_reproduce_training_pairs[split]`(train, val, test)
  - A와 B를 scenario_id로 짝짓는다. B의 scenario_id가 겹치는 START는 뺀다. LIMIT_REACHED와 START처럼 짝이 없는 B 행은 따로 검사한다. LIMIT은 `hold(…, limit_reached=True)`와 topic, START는 Q1.D01의 topic이다.
  - 비교에서 빼는 것은 "CONFIRM 뒤 REDIRECT의 current" 행뿐이다. 문구 분석 6장 기준으로 train 812, val 102, test 93행이다. 이 행은 `previous`·`current`를 비교하지 않고 나머지 키만 비교한다.
  - 실패하면 다른 행 수와 앞의 20개 예(시나리오 ID, 키, 기대, 실제)를 보인다.
  - 메모리 때문에 split마다 A를 scenario_id → (입력, 출력) dict로 먼저 읽고 B를 흘려 읽는다. train A는 약 137MB다.
- [ ] **Step 2: 실패를 확인한다.** 처음에는 틀 다듬기 전이라 다른 행이 나온다. 다른 행 수를 장부에 적는다.
- [ ] **Step 3: 틀을 고쳐 0행으로 만든다.** 원인이 데이터 규칙이면 `phrases.yaml`을 고치고, 일반 규칙이면 Task 6 코드를 고친다. 일반 규칙을 고칠 때는 그 규칙의 단위 시험을 먼저 더한다. 문진표별 분기를 코드에 넣지 않는다.
- [ ] **Step 4: 통과를 확인한다.** `OPENIT_DATASET_DIR=NoneCommit/openit-dataset1118 uv run pytest -m dataset -v`를 split마다 하나씩 돌린다. 마지막에 `uv run pytest -q && uv run ruff check . && uv run ruff format --check . && uv run mypy && uv run lint-imports`를 돌린다.
- [ ] **Step 5: 커밋한다.** `git commit -m "Reproduce B-input phrases across all training pairs"`
