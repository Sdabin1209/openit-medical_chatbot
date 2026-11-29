import copy
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from openit.adapters.questionnaire.body import parse_body
from openit.adapters.questionnaire.errors import QuestionnaireContractError
from openit.domain.types import (
    Choice,
    EnableBehavior,
    EnableCondition,
    Operator,
    ValueKind,
)

FIXTURE = Path(__file__).parent / "fixtures" / "mini" / "questionnaire.json"

Doc = dict[str, Any]


def load() -> Doc:
    data: Doc = json.loads(FIXTURE.read_text(encoding="utf-8"))
    return data


def parse(doc: Doc) -> Any:
    return parse_body(json.dumps(doc, ensure_ascii=False))


def section(doc: Doc) -> Doc:
    result: Doc = doc["item"][0]
    return result


def node(doc: Doc, link_id: str) -> Doc:
    def find(items: list[Doc]) -> Doc | None:
        for entry in items:
            if entry["linkId"] == link_id:
                return entry
            found = find(entry.get("item", []))
            if found is not None:
                return found
        return None

    found = find(doc["item"])
    assert found is not None
    return found


def test_mini_fixture_parses() -> None:
    body = parse_body(FIXTURE.read_text(encoding="utf-8"))

    assert body.url == "https://openit.local/fhir/Questionnaire/mini"
    assert body.version == "1.0.0"
    assert body.title == "미니 문진표"
    assert [item.id for item in body.items] == ["Q4", "Q4_1", "Q7_1", "Q7_2"]
    assert [item.prefix for item in body.items] == ["4", "4-1", "7-1", "7-2"]
    assert body.items[0].text == "현재 담배를 피우십니까?"
    assert {item.section for item in body.items} == {"section.habit"}

    q4, q4_1, q7_1, _q7_2 = body.items
    assert [(f.key, f.kind, f.text) for f in q4.fields] == [
        ("Q4.answer", ValueKind.BOOLEAN, "흡연 여부")
    ]
    assert q4_1.conditions == (
        EnableCondition(field_key="Q4.answer", operator=Operator.EQ, value=True),
    )
    assert q4_1.behavior is EnableBehavior.ALL
    assert q4.conditions == ()
    assert [(f.key, f.kind) for f in q7_1.fields] == [
        ("Q7_1[soju].amount", ValueKind.DECIMAL),
        ("Q7_1[soju].unit", ValueKind.CHOICE),
        ("Q7_1.amount", ValueKind.DECIMAL),
    ]
    assert body.field("Q7_1[soju].unit").choices == (
        Choice(code="glass", display="잔"),
        Choice(code="bottle", display="병"),
    )
    assert body.field("Q7_1.amount").text == "술 종류 모름"


def _status(doc: Doc) -> None:
    doc["status"] = "draft"


def _dup(doc: Doc) -> None:
    node(doc, "Q4_1")["linkId"] = "Q4"


def _bad_type(doc: Doc) -> None:
    node(doc, "Q4.answer")["type"] = "string"


def _field_at_depth_2(doc: Doc) -> None:
    section(doc)["item"].append({"linkId": "Q9.x", "type": "integer", "text": "x"})


def _bad_prefix(doc: Doc) -> None:
    node(doc, "Q4_1.years")["linkId"] = "Q5.years"


def _missing_target(doc: Doc) -> None:
    node(doc, "Q4_1")["enableWhen"][0]["question"] = "Q4.nothing"


def _later_target(doc: Doc) -> None:
    node(doc, "Q4")["enableWhen"] = [
        {"question": "Q4_1.years", "operator": ">", "answerInteger": 0}
    ]


def _self_reference(doc: Doc) -> None:
    node(doc, "Q4_1")["enableWhen"][0]["question"] = "Q4_1.years"


def _less_than(doc: Doc) -> None:
    node(doc, "Q4_1")["enableWhen"][0]["operator"] = "<"


def _no_behavior(doc: Doc) -> None:
    node(doc, "Q4_1")["enableWhen"].append(
        {"question": "Q4.answer", "operator": "=", "answerBoolean": False}
    )


def _when_on_field(doc: Doc) -> None:
    node(doc, "Q4_1.years")["enableWhen"] = [
        {"question": "Q4.answer", "operator": "=", "answerBoolean": True}
    ]


def _when_on_beverage_group(doc: Doc) -> None:
    node(doc, "Q7_1[soju]")["enableWhen"] = [
        {"question": "Q4.answer", "operator": "=", "answerBoolean": True}
    ]


def _no_options(doc: Doc) -> None:
    del node(doc, "Q7_1[soju].unit")["answerOption"]


def _empty_code(doc: Doc) -> None:
    node(doc, "Q7_1[soju].unit")["answerOption"][0]["valueCoding"]["code"] = ""


def _missing_code(doc: Doc) -> None:
    del node(doc, "Q7_1[soju].unit")["answerOption"][0]["valueCoding"]["code"]


def _when_on_section(doc: Doc) -> None:
    section(doc)["enableWhen"] = [{"question": "Q4.answer", "operator": "=", "answerBoolean": True}]


def _when_on_note(doc: Doc) -> None:
    node(doc, "note.q4")["enableWhen"] = [
        {"question": "Q4.answer", "operator": "=", "answerBoolean": True}
    ]


def _wrong_system(doc: Doc) -> None:
    node(doc, "Q7_1[soju].unit")["answerOption"][0]["valueCoding"]["system"] = "https://x.test/cs"


def _options_on_non_choice(doc: Doc) -> None:
    node(doc, "Q4.answer")["answerOption"] = [
        {
            "valueCoding": {
                "system": "https://openit.local/fhir/CodeSystem/Q4.answer",
                "code": "a",
                "display": "a",
            }
        }
    ]


def _empty_beverage_group(doc: Doc) -> None:
    node(doc, "Q7_1[soju]")["item"] = []


def _no_url(doc: Doc) -> None:
    del doc["url"]


def _no_version(doc: Doc) -> None:
    del doc["version"]


def _bad_version(doc: Doc) -> None:
    doc["version"] = "1.0"


def _note_at_depth_3(doc: Doc) -> None:
    node(doc, "Q4")["item"].append({"linkId": "note.x", "type": "display", "text": "x"})


def _when(doc: Doc, item_id: str, **when: Any) -> None:
    node(doc, item_id)["enableWhen"] = [when]


def _bool_target_integer_value(doc: Doc) -> None:
    _when(doc, "Q4_1", question="Q4.answer", operator="=", answerInteger=1)


def _bool_target_coding_value(doc: Doc) -> None:
    _when(doc, "Q4_1", question="Q4.answer", operator="=", answerCoding={"code": "yes"})


def _integer_target_boolean_value(doc: Doc) -> None:
    _when(doc, "Q7_1", question="Q4_1.years", operator="=", answerBoolean=True)


def _integer_target_string_value(doc: Doc) -> None:
    _when(doc, "Q7_1", question="Q4_1.years", operator="=", answerString="3")


def _choice_target_unknown_code(doc: Doc) -> None:
    _when(doc, "Q7_1", question="Q4_1.period", operator="=", answerCoding={"code": "medium"})


def _choice_target_boolean_value(doc: Doc) -> None:
    _when(doc, "Q7_1", question="Q4_1.period", operator="=", answerBoolean=True)


def _gt_on_boolean(doc: Doc) -> None:
    _when(doc, "Q4_1", question="Q4.answer", operator=">", answerBoolean=True)


def _gt_on_choice(doc: Doc) -> None:
    _when(doc, "Q7_1", question="Q4_1.period", operator=">", answerCoding={"code": "short"})


@pytest.mark.parametrize(
    ("mutate", "expected"),
    [
        (_bool_target_integer_value, "boolean 칸에는 answerBoolean만"),
        (_bool_target_coding_value, "boolean 칸에는 answerBoolean만"),
        (_integer_target_boolean_value, "answerInteger나 answerDecimal만"),
        (_integer_target_string_value, "answerInteger나 answerDecimal만"),
        (_choice_target_unknown_code, "선택지에 없는 code"),
        (_choice_target_boolean_value, "choice 칸에는 answerCoding만"),
        (_gt_on_boolean, "'>'는 integer나 decimal 칸에만"),
        (_gt_on_choice, "'>'는 integer나 decimal 칸에만"),
    ],
)
def test_condition_value_must_fit_the_target_kind(
    mutate: Callable[[Doc], None], expected: str
) -> None:
    doc = copy.deepcopy(load())
    mutate(doc)

    with pytest.raises(QuestionnaireContractError) as caught:
        parse(doc)

    assert any(expected in problem.message for problem in caught.value.problems), str(caught.value)


def test_condition_values_fitting_the_target_kind_parse() -> None:
    doc = copy.deepcopy(load())
    node(doc, "Q7_1")["enableWhen"] = [
        {"question": "Q4_1.years", "operator": ">", "answerDecimal": 0.5},
        {"question": "Q4_1.years", "operator": "=", "answerInteger": 3},
        {"question": "Q4_1.period", "operator": "=", "answerCoding": {"code": "long"}},
    ]
    node(doc, "Q7_1")["enableBehavior"] = "any"
    node(doc, "Q7_2")["enableWhen"] = [
        {"question": "Q7_1[soju].amount", "operator": "=", "answerInteger": 3}
    ]

    body = parse(doc)

    assert [c.value for c in body.item("Q7_1").conditions] == [0.5, 3, "long"]
    assert body.item("Q7_2").conditions[0].value == 3


def test_not_equal_operator_parses() -> None:
    doc = copy.deepcopy(load())
    node(doc, "Q7_1")["enableWhen"] = [
        {"question": "Q4.answer", "operator": "!=", "answerBoolean": True},
        {"question": "Q4_1.years", "operator": "!=", "answerInteger": 0},
        {"question": "Q4_1.period", "operator": "!=", "answerCoding": {"code": "long"}},
    ]
    node(doc, "Q7_1")["enableBehavior"] = "all"

    body = parse(doc)

    assert body.item("Q7_1").conditions == (
        EnableCondition(field_key="Q4.answer", operator=Operator.NE, value=True),
        EnableCondition(field_key="Q4_1.years", operator=Operator.NE, value=0),
        EnableCondition(field_key="Q4_1.period", operator=Operator.NE, value="long"),
    )


def test_not_equal_value_must_fit_the_target_kind() -> None:
    doc = copy.deepcopy(load())
    _when(doc, "Q4_1", question="Q4.answer", operator="!=", answerInteger=1)

    with pytest.raises(QuestionnaireContractError) as caught:
        parse(doc)

    assert any("boolean 칸에는 answerBoolean만" in p.message for p in caught.value.problems)


@pytest.mark.parametrize(
    ("mutate", "expected"),
    [
        (_status, "status"),
        (_dup, "중복"),
        (_bad_type, "허용되지 않는 type"),
        (_field_at_depth_2, "깊이 2"),
        (_bad_prefix, "접두"),
        (_missing_target, "대상 칸이 없다"),
        (_later_target, "뒤에 있다"),
        (_self_reference, "자기 참조"),
        (_less_than, "허용되지 않는 연산자"),
        (_no_behavior, "enableBehavior"),
        (_when_on_field, "칸에는 enableWhen"),
        (_when_on_beverage_group, "하위 묶음에는 enableWhen"),
        (_no_options, "answerOption"),
        (_empty_code, "pattern"),
        (_missing_code, "code가 비어"),
        (_when_on_section, "구역에는 enableWhen"),
        (_when_on_note, "안내 문장에는 enableWhen"),
        (_wrong_system, "system"),
        (_options_on_non_choice, "choice가 아닌 칸"),
        (_empty_beverage_group, "칸이 없다"),
        (_no_url, "url이 없다"),
        (_no_version, "version이 없다"),
        (_bad_version, "SemVer"),
        (_note_at_depth_3, "안내 문장"),
    ],
)
def test_contract_violation(mutate: Callable[[Doc], None], expected: str) -> None:
    doc = copy.deepcopy(load())
    mutate(doc)

    with pytest.raises(QuestionnaireContractError) as caught:
        parse(doc)

    assert any(expected in problem.message for problem in caught.value.problems)
    assert all(problem.file == "questionnaire.json" for problem in caught.value.problems)


def test_invalid_structure_is_reported_as_problems() -> None:
    with pytest.raises(QuestionnaireContractError) as caught:
        parse_body('{"resourceType": "Questionnaire"}', file="x.json")

    assert caught.value.problems
    assert all(problem.file == "x.json" for problem in caught.value.problems)


def test_all_problems_reported_together() -> None:
    doc = copy.deepcopy(load())
    doc["status"] = "draft"
    doc["version"] = "one"
    node(doc, "Q4_1")["enableWhen"][0]["operator"] = "<"

    with pytest.raises(QuestionnaireContractError) as caught:
        parse(doc)

    assert len(caught.value.problems) == 3
    assert len(str(caught.value).splitlines()) == 3


NATIONAL = (
    Path(__file__).resolve().parents[3]
    / "questionnaires"
    / "national-health-screening"
    / "questionnaire.json"
)


def test_body_keeps_sections_notes_and_subgroups() -> None:
    body = parse_body(NATIONAL.read_text(encoding="utf-8"))

    first = body.sections[0]
    assert first.id == "section.history"
    assert first.title == "질환력(과거력, 가족력)"
    assert (
        first.entries[0].note == "다음과 같은 질병으로 진단을 받았거나, 현재 약물 치료 중이십니까?"
    )
    assert first.entries[0].item_id is None
    assert first.entries[1].item_id == "Q1.D01"
    assert first.entries[1].note is None
    assert body.field("Q7_1[soju].amount").group_id == "Q7_1[soju]"
    assert body.field("Q7_1[soju].amount").group_text == "소주"
    assert body.field("Q4.answer").group_id is None
    assert body.field("Q4.answer").group_text is None
    listed = [e.item_id for s in body.sections for e in s.entries if e.item_id is not None]
    assert listed == [item.id for item in body.items]


def test_mini_sections_follow_the_body() -> None:
    body = parse(load())

    assert [s.id for s in body.sections] == [s["linkId"] for s in load()["item"]]
