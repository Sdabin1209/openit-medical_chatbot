import hashlib
import re
from pathlib import Path

import pytest

from openit.adapters.questionnaire.errors import QuestionnaireContractError
from openit.adapters.questionnaire.loader import (
    QuestionnaireFiles,
    load_questionnaire,
    read_questionnaire_dir,
)

MINI = Path(__file__).parent / "fixtures" / "mini"


def mini() -> QuestionnaireFiles:
    return read_questionnaire_dir(MINI)


def reject(files: QuestionnaireFiles) -> str:
    with pytest.raises(QuestionnaireContractError) as caught:
        load_questionnaire(files)
    return str(caught.value)


def with_phrases(old: str, new: str) -> QuestionnaireFiles:
    files = mini()
    assert files.phrases_yaml.count(old) == 1, old
    return QuestionnaireFiles(
        files.questionnaire_json, files.phrases_yaml.replace(old, new), files.phrase_tables_yaml
    )


def with_tables(old: str, new: str) -> QuestionnaireFiles:
    files = mini()
    assert files.phrase_tables_yaml.count(old) == 1, old
    return QuestionnaireFiles(
        files.questionnaire_json, files.phrases_yaml, files.phrase_tables_yaml.replace(old, new)
    )


def test_mini_loads() -> None:
    loaded = load_questionnaire(mini())
    assert loaded.questionnaire.version == "1.0.0"
    assert loaded.tables.items["Q4"].topic == "흡연"
    assert loaded.phrases.questions["Q4"] == "현재 담배를 피우십니까?"
    assert loaded.phrases.compare_items == {"CONFLICT_MAX_BELOW_USUAL": {"Q7_2": "Q7_1"}}
    assert loaded.phrases.fields["*.answer"].true == "피움"
    assert len(loaded.content_hash) == 64


def test_items_carry_reference_items_from_phrases() -> None:
    questionnaire = load_questionnaire(mini()).questionnaire
    assert questionnaire.item("Q4_1").references == ("Q4",)
    assert questionnaire.item("Q4").references == ()


def test_hash_is_sha256_of_the_three_files_in_name_order() -> None:
    files = mini()
    joined = b"\0".join(
        text.encode("utf-8")
        for text in (files.phrase_tables_yaml, files.phrases_yaml, files.questionnaire_json)
    )
    assert load_questionnaire(files).content_hash == hashlib.sha256(joined).hexdigest()


def test_hash_stable() -> None:
    assert load_questionnaire(mini()).content_hash == load_questionnaire(mini()).content_hash


@pytest.mark.parametrize("which", ["questionnaire_json", "phrases_yaml", "phrase_tables_yaml"])
def test_hash_changes_when_any_file_changes(which: str) -> None:
    files = mini()
    changed = QuestionnaireFiles(
        **{
            "questionnaire_json": files.questionnaire_json,
            "phrases_yaml": files.phrases_yaml,
            "phrase_tables_yaml": files.phrase_tables_yaml,
            which: getattr(files, which) + "\n",
        }
    )
    assert load_questionnaire(changed).content_hash != load_questionnaire(files).content_hash


# --- the three files ---------------------------------------------------------------


def test_version_mismatch_rejected() -> None:
    files = mini()
    bad = QuestionnaireFiles(
        files.questionnaire_json,
        files.phrases_yaml.replace("version: 1.0.0", "version: 1.1.0", 1),
        files.phrase_tables_yaml.replace("version: 1.0.0", "version: 0.9.0", 1),
    )
    message = reject(bad)
    assert "phrases.yaml: questionnaire" in message
    assert "phrase-tables.yaml: questionnaire" in message
    assert "1.1.0" in message
    assert "0.9.0" in message


def test_url_mismatch_rejected() -> None:
    message = reject(with_tables("Questionnaire/mini", "Questionnaire/other"))
    assert "phrase-tables.yaml: questionnaire" in message


# --- items -------------------------------------------------------------------------


def test_missing_item_phrases_rejected() -> None:
    files = mini()
    cut = files.phrase_tables_yaml.split("  Q7_1:")[0]
    message = reject(QuestionnaireFiles(files.questionnaire_json, files.phrases_yaml, cut))
    assert "phrase-tables.yaml: items.Q7_1" in message


def test_missing_question_rejected() -> None:
    message = reject(with_phrases("  Q4_1: 흡연 기간은 몇 년입니까?\n", ""))
    assert "phrases.yaml: questions.Q4_1" in message


def test_question_of_unknown_item_rejected() -> None:
    message = reject(with_phrases("  Q4: 현재", "  Q9: 없는 문항\n  Q4: 현재"))
    assert "phrases.yaml: questions.Q9" in message


def test_unknown_reference_item_rejected() -> None:
    message = reject(with_phrases("Q4_1: [Q4]", "Q4_1: [Q99]"))
    assert "reference_items" in message
    assert "Q99" in message


@pytest.mark.parametrize(
    ("compare", "unknown"), [("{Q7_2: Q7_9}", "Q7_9"), ("{Q7_8: Q7_1}", "Q7_8")]
)
def test_unknown_compare_item_rejected(compare: str, unknown: str) -> None:
    message = reject(with_phrases("{Q7_2: Q7_1}", compare))
    assert "phrases.yaml: compare_items.CONFLICT_MAX_BELOW_USUAL" in message
    assert unknown in message


def test_compare_item_without_the_targets_field_rejected() -> None:
    # Q7_1 has no Q7_1.years, so Q4_1.years has nothing to be compared with.
    message = reject(with_phrases("{Q7_2: Q7_1}", "{Q4_1: Q7_1}"))
    assert "compare_items.CONFLICT_MAX_BELOW_USUAL" in message
    assert "Q7_1.years" in message


# --- field patterns ----------------------------------------------------------------


def test_field_without_pattern_rejected() -> None:
    message = reject(with_phrases('  "Q7_1.amount":', '  "Q7_9.amount":'))
    assert "Q7_1.amount" in message
    assert "맞는 무늬가 없다" in message


def test_field_matching_two_patterns_rejected() -> None:
    message = reject(
        with_phrases('  "*.years":', '  "Q4_1.*":\n    ask: x\n  "*.years":'),
    )
    assert "Q4_1.years" in message
    assert "둘 이상" in message


def test_pattern_matching_no_field_rejected() -> None:
    message = reject(with_phrases('  "Q7_1.amount":', '  "Q9.*":\n    ask: x\n  "Q7_1.amount":'))
    assert "Q9.*" in message


# --- value phrases by kind ---------------------------------------------------------


def test_missing_choice_phrase_rejected_at_load() -> None:
    message = reject(with_phrases("      long: 김\n", ""))
    assert "phrases.yaml: fields['*.period'].choices (Q4_1.period)" in message
    assert "long" in message


def test_choice_phrase_for_a_code_the_field_does_not_offer_rejected() -> None:
    message = reject(with_phrases("      long: 김\n", "      long: 김\n      botle: 병\n"))
    assert "phrases.yaml: fields['*.period'].choices (Q4_1.period)" in message
    assert "botle" in message


def test_choice_field_without_choices_is_rejected() -> None:
    files = mini()
    body = re.sub(
        r',\s*"answerOption": \[.*?\n\s*\]', "", files.questionnaire_json, count=1, flags=re.S
    )
    assert body != files.questionnaire_json
    message = reject(QuestionnaireFiles(body, files.phrases_yaml, files.phrase_tables_yaml))
    assert message == "questionnaire.json: Q4_1.period: choice 칸에 answerOption이 없다"


def test_missing_boolean_phrase_rejected_at_load() -> None:
    message = reject(with_phrases('    "false": 안 피움\n', ""))
    assert "phrases.yaml: fields['*.answer'].false (Q4.answer)" in message


def test_missing_number_phrase_rejected_at_load() -> None:
    message = reject(with_phrases('    number: "{value}년"\n', ""))
    assert "phrases.yaml: fields['*.years'].number (Q4_1.years)" in message


def test_unquoted_boolean_key_rejected() -> None:
    # YAML reads a bare `true:` as a boolean key, not the field name "true".
    message = reject(with_phrases('    "true": 피움', "    true: 피움"))
    assert "phrases.yaml: fields.*.answer" in message
    assert "Keys should be strings" in message


def test_ask_is_required() -> None:
    message = reject(with_phrases("    ask: 담배를 피우는지\n", ""))
    assert "phrases.yaml" in message
    assert "ask" in message


# --- placeholders ------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "what"),
    [
        ("{unit}년", "{unit}"),
        ("{value}{unit}년", "{unit}"),
        ("{value년", "읽을 수 없다"),
        ("{value}}년", "읽을 수 없다"),
        ("{value!r}년", "{value}"),
        ("{value:>3}년", "{value}"),
        ("{}년", "{value}"),
    ],
)
def test_placeholder_other_than_value_rejected(text: str, what: str) -> None:
    message = reject(with_phrases('number: "{value}년"', f'number: "{text}"'))
    assert "phrases.yaml: fields['*.years'].number" in message
    assert what in message


def test_number_phrase_needs_exactly_one_value() -> None:
    for text in ("년", "{value}~{value}년"):
        message = reject(with_phrases('number: "{value}년"', f'number: "{text}"'))
        assert "fields['*.years'].number" in message


@pytest.mark.parametrize(
    ("old", "new", "location"),
    [
        ('"true": 피움', '"true": "{value}"', "fields['*.answer'].true"),
        ('"false": 안 피움', '"false": "{x}"', "fields['*.answer'].false"),
        ("      short: 짧음", "      short: 짧음{", "fields['*.period'].choices.short"),
    ],
)
def test_placeholder_in_a_boolean_or_choice_phrase_rejected(
    old: str, new: str, location: str
) -> None:
    message = reject(with_phrases(old, new))
    assert f"phrases.yaml: {location}" in message


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("topic: 흡연 기간", "topic: '{x} 기간'"),
        ("label: 흡연 여부", "label: '흡연 {'"),
    ],
)
def test_braces_in_tool_written_text_load(old: str, new: str) -> None:
    # Topic and label are returned verbatim, so a brace in them is plain text.
    load_questionnaire(with_tables(old, new))


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("ask: 담배를 피우는지", "ask: 담배를 {x}번 피우는지"),
        ("VAGUE_QUANTITY: 기간을 하나로", "VAGUE_QUANTITY: '{x}'"),
        ('join: ", "', 'join: "{}"'),
        ("approximate_marker: 쯤", "approximate_marker: '{'"),
        ("  Q4: 현재 담배를", "  Q4: 현재 {0} 담배를"),
    ],
)
def test_braces_outside_value_phrases_load(old: str, new: str) -> None:
    load_questionnaire(with_phrases(old, new))


# Verbatim texts are never formatted, so a `{value}` in one would reach the model
# unreplaced; an empty one gives the model nothing.
_VERBATIM_PHRASES = [
    ("ask: 담배를 피우는지", "ask: {text}", "fields['*.answer'].ask"),
    (
        "VAGUE_QUANTITY: 기간을 하나로",
        "VAGUE_QUANTITY: {text}",
        "fields['*.period'].ask_by_reason.VAGUE_QUANTITY",
    ),
    ("  Q4: 현재 담배를 피우십니까?", "  Q4: {text}", "questions.Q4"),
    ('join: ", "', "join: {text}", "join"),
    ("approximate_marker: 쯤", "approximate_marker: {text}", "approximate_marker"),
    ("closing: 문진이 끝났습니다.", "closing: {text}", "closing"),
]
_VERBATIM_TABLES = [
    ("topic: 흡연 기간", "topic: {text}", "items.Q4_1.topic"),
    ("label: 흡연 여부", "label: {text}", "items.Q4.label"),
]
_TEXT_IDS = ["slot", "slot-in-text", "empty"]


@pytest.mark.parametrize(
    ("old", "new", "location"), _VERBATIM_PHRASES, ids=[case[2] for case in _VERBATIM_PHRASES]
)
@pytest.mark.parametrize("text", ["'{value}'", "'담배를 {value}번'", "''"], ids=_TEXT_IDS)
def test_value_slot_or_empty_verbatim_phrase_rejected(
    old: str, new: str, location: str, text: str
) -> None:
    message = reject(with_phrases(old, new.format(text=text)))
    assert f"phrases.yaml: {location}" in message


def test_empty_closing_rejected() -> None:
    message = reject(with_phrases("closing: 문진이 끝났습니다.", "closing: ''"))
    assert "phrases.yaml: closing" in message


def test_revisit_template_without_label_slot_rejected() -> None:
    message = reject(
        with_phrases(
            "revisit_utterance: '{label} 다시 답할게요'", "revisit_utterance: 다시 답할게요"
        )
    )
    assert "phrases.yaml: revisit_utterance" in message
    assert "{label}" in message


def test_revisit_template_with_two_label_slots_rejected() -> None:
    message = reject(
        with_phrases(
            "revisit_utterance: '{label} 다시 답할게요'", "revisit_utterance: '{label} {label}'"
        )
    )
    assert "phrases.yaml: revisit_utterance" in message


def test_revisit_template_with_other_slot_rejected() -> None:
    message = reject(
        with_phrases(
            "revisit_utterance: '{label} 다시 답할게요'",
            "revisit_utterance: '{label} {value} 다시'",
        )
    )
    assert "phrases.yaml: revisit_utterance" in message


def test_closing_with_value_slot_rejected() -> None:
    message = reject(with_phrases("closing: 문진이 끝났습니다.", "closing: '끝 {value}'"))
    assert "phrases.yaml: closing" in message


@pytest.mark.parametrize(
    ("old", "new", "location"), _VERBATIM_TABLES, ids=[case[2] for case in _VERBATIM_TABLES]
)
@pytest.mark.parametrize("text", ["'{value}'", "'흡연 {value}'", "''"], ids=_TEXT_IDS)
def test_value_slot_or_empty_table_text_rejected(
    old: str, new: str, location: str, text: str
) -> None:
    message = reject(with_tables(old, new.format(text=text)))
    assert f"phrase-tables.yaml: {location}" in message


@pytest.mark.parametrize(
    ("pattern", "extra", "kind", "location"),
    [
        ("*.period", 'number: "{value}"', "choice", "number (Q4_1.period)"),
        ("*.answer", 'number: "{value}"', "boolean", "number (Q4.answer)"),
        ("*.years", '"true": 예', "integer", "true (Q4_1.years)"),
        ("*.period", '"false": 아니요', "choice", "false (Q4_1.period)"),
        ("*.answer", "choices: {a: b}", "boolean", "choices (Q4.answer)"),
        ("Q7_1.amount", "choices: {a: b}", "decimal", "choices (Q7_1.amount)"),
    ],
)
def test_phrase_of_another_kind_rejected(
    pattern: str, extra: str, kind: str, location: str
) -> None:
    message = reject(with_phrases(f'  "{pattern}":\n', f'  "{pattern}":\n    {extra}\n'))
    assert f"phrases.yaml: fields['{pattern}'].{location}" in message
    assert kind in message


def test_escaped_braces_load() -> None:
    loaded = load_questionnaire(with_phrases('number: "{value}년"', 'number: "{{{value}}}년"'))
    assert loaded.phrases.fields["*.years"].number == "{{{value}}}년"


# --- reporting ---------------------------------------------------------------------


def test_all_problems_are_collected() -> None:
    files = mini()
    bad = QuestionnaireFiles(
        files.questionnaire_json,
        files.phrases_yaml.replace("Q4_1: [Q4]", "Q4_1: [Q99]").replace("      long: 김\n", ""),
        files.phrase_tables_yaml.split("  Q7_1:")[0],
    )
    with pytest.raises(QuestionnaireContractError) as caught:
        load_questionnaire(bad)
    locations = {(problem.file, problem.location) for problem in caught.value.problems}
    assert ("phrases.yaml", "reference_items.Q4_1") in locations
    assert ("phrases.yaml", "fields['*.period'].choices (Q4_1.period)") in locations
    assert ("phrase-tables.yaml", "items.Q7_1") in locations


def test_extra_yaml_key_rejected() -> None:
    message = reject(with_phrases("join:", "surprise: 1\njoin:"))
    assert "phrases.yaml" in message
    assert "surprise" in message


def test_extra_table_key_rejected() -> None:
    # The tables hold topic and label only; the question lives in phrases.yaml.
    message = reject(with_tables("    topic: 흡연\n", "    topic: 흡연\n    question: 질문\n"))
    assert "phrase-tables.yaml" in message
    assert "question" in message


def test_invalid_yaml_rejected() -> None:
    message = reject(with_phrases("join:", "join: [\njoin2:"))
    assert "phrases.yaml" in message


def test_body_and_yaml_problems_reported_together() -> None:
    files = mini()
    bad = QuestionnaireFiles(
        files.questionnaire_json.replace('"status": "active"', '"status": "draft"', 1),
        files.phrases_yaml.replace("join:", "surprise: 1\njoin:", 1),
        files.phrase_tables_yaml.replace("  Q4:\n", "  Q4:\n    extra: 1\n", 1),
    )
    with pytest.raises(QuestionnaireContractError) as caught:
        load_questionnaire(bad)
    files_with_problems = {problem.file for problem in caught.value.problems}
    assert files_with_problems == {"questionnaire.json", "phrases.yaml", "phrase-tables.yaml"}
    assert "surprise" in str(caught.value)


# --- the page section --------------------------------------------------------------

NATIONAL = Path(__file__).resolve().parents[3] / "questionnaires" / "national-health-screening"


def national() -> QuestionnaireFiles:
    return read_questionnaire_dir(NATIONAL)


def national_with(old: str, new: str) -> QuestionnaireFiles:
    files = national()
    assert files.phrases_yaml.count(old) == 1, old
    return QuestionnaireFiles(
        files.questionnaire_json, files.phrases_yaml.replace(old, new), files.phrase_tables_yaml
    )


def test_page_section_loads() -> None:
    page = load_questionnaire(national()).page

    assert page is not None
    assert (page.boolean_true, page.boolean_false) == ("예", "아니요")
    assert page.blank_reasons == {
        "UNCERTAIN": "모름",
        "REFUSED": "거절",
        "REQUEST_SKIP": "나중에",
        "REASK_LIMIT": "되묻기 한도",
    }
    assert page.not_applicable == "해당 없음"
    assert page.parent_unanswered == "앞 문항 답 없음"
    assert page.split == {"Q8_2.duration_minutes": (60, 1), "Q9_2.duration_minutes": (60, 1)}
    assert page.hidden_when_empty == frozenset(
        {"Q7_1.amount", "Q7_1.unit", "Q7_2.amount", "Q7_2.unit"}
    )


def test_content_without_page_loads_with_page_none() -> None:
    assert load_questionnaire(mini()).page is None


@pytest.mark.parametrize(
    ("old", "new", "expected"),
    [
        ("REASK_LIMIT: 되묻기 한도", "OTHER: 되묻기 한도", "REASK_LIMIT"),
        (
            '"Q8_2.duration_minutes": {split: [60, 1]}',
            '"Q8_2.duration_minutes": {split: [60, 1]}\n    "Q4.answer": {split: [60, 1]}',
            "integer나 decimal",
        ),
        (
            '"Q8_2.duration_minutes": {split: [60, 1]}',
            '"Q8_2.duration_minutes": {split: [60, 1]}\n    "Q8_1.days": {split: [60, 1]}',
            "( ) 수",
        ),
        (
            '"Q8_2.duration_minutes": {split: [60, 1]}',
            '"Q8_2.duration_minutes": {split: [1, 60]}',
            "내림차순",
        ),
        (
            '"Q8_2.duration_minutes": {split: [60, 1]}',
            '"Q8_2.duration_minutes": {split: [60, 2]}',
            "1로 끝",
        ),
        (
            '"Q8_2.duration_minutes": {split: [60, 1]}',
            '"Q8_2.duration_minutes": {}',
            "split이 있어야",
        ),
        (
            '"Q7_1.unit": {hidden_when_empty: true}',
            '"Q7_1.nope": {hidden_when_empty: true}',
            "칸 키가 아니다",
        ),
        ("not_applicable: 해당 없음", 'not_applicable: ""', "비어 있다"),
    ],
)
def test_page_problems(old: str, new: str, expected: str) -> None:
    message = reject(national_with(old, new))

    assert expected in message
    assert "phrases.yaml: page" in message
