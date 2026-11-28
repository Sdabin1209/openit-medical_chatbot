import hashlib
from pathlib import Path

import pytest

from openit.adapters.questionnaire.errors import QuestionnaireContractError
from openit.adapters.questionnaire.loader import (
    QuestionnaireFiles,
    load_questionnaire,
    read_questionnaire_dir,
)

MINI = Path(__file__).parent / "fixtures" / "mini"
RULES = "fields:\n"


def mini() -> QuestionnaireFiles:
    return read_questionnaire_dir(MINI)


def reject(files: QuestionnaireFiles) -> str:
    with pytest.raises(QuestionnaireContractError) as caught:
        load_questionnaire(files)
    return str(caught.value)


def with_phrases(old: str, new: str) -> QuestionnaireFiles:
    files = mini()
    assert old in files.phrases_yaml
    return QuestionnaireFiles(
        files.questionnaire_json, files.phrases_yaml.replace(old, new, 1), files.phrase_tables_yaml
    )


def test_mini_loads() -> None:
    loaded = load_questionnaire(mini())
    assert loaded.questionnaire.version == "1.0.0"
    assert loaded.tables.items["Q4"].topic == "흡연"
    assert loaded.phrases.units["glass"] == "잔"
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


def test_ref_mismatch_rejected() -> None:
    files = mini()
    bad = QuestionnaireFiles(
        files.questionnaire_json,
        files.phrases_yaml.replace("version: 1.0.0", "version: 2.0.0", 1),
        files.phrase_tables_yaml.replace("mini", "other", 1),
    )
    message = reject(bad)
    assert "phrases.yaml: questionnaire" in message
    assert "phrase-tables.yaml: questionnaire" in message


def test_missing_item_phrases_rejected() -> None:
    files = mini()
    cut = files.phrase_tables_yaml.split("  Q7_1:")[0]
    message = reject(QuestionnaireFiles(files.questionnaire_json, files.phrases_yaml, cut))
    assert "phrase-tables.yaml: items.Q7_1" in message


def test_field_without_rule_rejected() -> None:
    message = reject(with_phrases('  "Q7_1.amount":', '  "Q7_9.amount":'))
    assert "Q7_1.amount" in message
    assert "맞는 무늬가 없다" in message


def test_field_matching_two_patterns_rejected() -> None:
    message = reject(
        with_phrases(
            '  "*.years":',
            '  "Q4_1.*":\n    render: x\n    display: x\n  "*.years":',
        )
    )
    assert "Q4_1.years" in message
    assert "둘 이상" in message


def test_pattern_matching_no_field_rejected() -> None:
    message = reject(
        with_phrases(
            '  "Q7_1.amount":', '  "Q9.*":\n    render: x\n    display: x\n  "Q7_1.amount":'
        )
    )
    assert "Q9.*" in message


def test_unknown_reference_item_rejected() -> None:
    message = reject(with_phrases("Q4_1: [Q4]", "Q4_1: [Q99]"))
    assert "reference_items" in message
    assert "Q99" in message


def test_unknown_hold_override_item_rejected() -> None:
    message = reject(with_phrases("  Q7_1:\n    - fields", "  Q8:\n    - fields"))
    assert "hold_overrides.Q8" in message


def test_template_syntax_error_rejected() -> None:
    message = reject(with_phrases('render: "{{ n | num }}년"', 'render: "{% if %}"'))
    assert "fields['*.years'].render" in message


def test_template_undefined_name_rejected() -> None:
    message = reject(with_phrases('render: "{{ n | num }}년"', 'render: "{{ nn | num }}년"'))
    assert "phrases.yaml: fields['*.years'].render" in message
    assert "nn" in message


def test_template_using_name_unavailable_for_the_kind_rejected() -> None:
    # `n` exists only for numeric fields; the boolean field must not use it.
    message = reject(with_phrases("render: '{{ \"담배를", "render: '{{ n }}{{ \"담배를"))
    assert "fields['*.answer'].render" in message


def test_ask_template_error_located_at_its_key() -> None:
    message = reject(with_phrases("{{ item.vars.thing | josa", "{{ item.vars.nothing | josa"))
    assert "fields['*.years'].ask['MISSING|UNCLEAR_TARGET']" in message


def test_all_problems_are_collected() -> None:
    files = mini()
    bad = QuestionnaireFiles(
        files.questionnaire_json,
        files.phrases_yaml.replace("Q4_1: [Q4]", "Q4_1: [Q99]"),
        files.phrase_tables_yaml.split("  Q7_1:")[0],
    )
    with pytest.raises(QuestionnaireContractError) as caught:
        load_questionnaire(bad)
    locations = {(problem.file, problem.location) for problem in caught.value.problems}
    assert ("phrases.yaml", "reference_items.Q4_1") in locations
    assert ("phrase-tables.yaml", "items.Q7_1") in locations


def test_extra_yaml_key_rejected() -> None:
    message = reject(with_phrases("join:", "surprise: 1\njoin:"))
    assert "phrases.yaml" in message
    assert "surprise" in message


def test_invalid_yaml_rejected() -> None:
    message = reject(with_phrases("join:", "join: [\njoin2:"))
    assert "phrases.yaml" in message


def test_non_unit_choice_field_keyed_by_its_own_codes_loads() -> None:
    loaded = load_questionnaire(mini())
    assert loaded.questionnaire.field("Q4_1.period").choices[0].code == "short"


def test_unit_name_without_pair_guard_rejected() -> None:
    message = reject(
        with_phrases(
            "{{ unit_name if pair is not none else '' }}",
            "{{ unit_name }}",
        )
    )
    assert "fields['Q7_1[*].amount'].render" in message
    assert "unit_name" in message


def test_confirm_previous_star_count_mismatch_rejected() -> None:
    message = reject(
        with_phrases('"Q7_2[*].unit": "Q7_1[*].unit"', '"Q7_2[*].unit": "Q7_1.amount"')
    )
    assert "confirm_previous[0]" in message
    assert "Q7_2[*].unit" in message


def test_template_failing_only_when_approximate_rejected() -> None:
    message = reject(
        with_phrases(
            'render: "{{ n | num }}년"',
            "render: \"{{ n | num }}{{ nope if approximate else '' }}년\"",
        )
    )
    assert "fields['*.years'].render" in message
    assert "nope" in message


# --- static and AST checks ---------------------------------------------------------


def test_undeclared_name_in_an_untaken_branch_rejected() -> None:
    message = reject(
        with_phrases('render: "{{ n | num }}년"', 'render: "{{ n | num if true else nope }}년"')
    )
    assert "fields['*.years'].render (Q4_1.years)" in message
    assert "틀 문맥에 없는 이름" in message
    assert "nope" in message


@pytest.mark.parametrize(
    "expression",
    ["n.__class__", "n['__class__']", "n | attr('__class__')", "n._private"],
)
def test_underscore_attribute_rejected_as_a_sandbox_problem(expression: str) -> None:
    message = reject(
        with_phrases(
            'render: "{{ n | num }}년"', f'render: "{{{{ n | num if true else {expression} }}}}년"'
        )
    )
    assert "fields['*.years'].render (Q4_1.years)" in message
    assert "샌드박스" in message
    assert "보안" in message


def test_item_attribute_other_than_label_or_vars_rejected() -> None:
    message = reject(
        with_phrases(
            'render: \'{{ "담배를 피움" if value else "담배를 피우지 않음" }}\'',
            "render: '{{ \"담배를 피움\" if true else item.lable }}'",
        )
    )
    assert "fields['*.answer'].render (Q4.answer)" in message
    assert "'lable'" in message


def test_item_vars_name_missing_for_the_item_rejected() -> None:
    message = reject(with_phrases("{{ item.vars.thing | josa", "{{ item.vars.nothing | josa"))
    assert "fields['*.years'].ask['MISSING|UNCLEAR_TARGET'] (Q4_1.years)" in message
    assert "'nothing'" in message


def test_values_name_not_in_the_item_rejected() -> None:
    message = reject(with_phrases("else values.years ~ '년'", "else values.yeras ~ '년'"))
    assert "fields['*.period'].ask['VAGUE_QUANTITY'] (Q4_1.period)" in message
    assert "'yeras'" in message


@pytest.mark.parametrize(("expression", "what"), [("n | nmu", "필터"), ("n is nmu", "test")])
def test_unknown_filter_or_test_in_an_untaken_branch_rejected(expression: str, what: str) -> None:
    message = reject(
        with_phrases(
            'render: "{{ n | num }}년"', f'render: "{{{{ n | num if true else {expression} }}}}년"'
        )
    )
    assert what in message
    assert "nmu" in message


# --- sample grid -------------------------------------------------------------------

PERIOD_RENDER = '{{ {"short": "짧게", "long": "길게"}[value] }}'


def test_every_choice_code_is_sampled() -> None:
    message = reject(with_phrases(PERIOD_RENDER, '{{ {"short": "짧게", "lng": "길게"}[value] }}'))
    assert "fields['*.period'].render (Q4_1.period)" in message
    assert "'long'" in message


def test_boolean_false_is_sampled() -> None:
    message = reject(
        with_phrases(
            'render: \'{{ "담배를 피움" if value else "담배를 피우지 않음" }}\'',
            "render: '{{ \"담배를 피움\" if value else none | num }}'",
        )
    )
    assert "fields['*.answer'].render (Q4.answer)" in message
    assert "value=False" in message


@pytest.mark.parametrize("failing", ["0", "2"])
def test_integer_samples(failing: str) -> None:
    message = reject(
        with_phrases(
            'render: "{{ n | num }}년"',
            f'render: "{{{{ none | num if n == {failing} else n | num }}}}년"',
        )
    )
    assert "fields['*.years'].render (Q4_1.years)" in message
    assert f"value={failing}" in message


@pytest.mark.parametrize("failing", ["0", "0.5", "3", "2.5"])
def test_decimal_samples(failing: str) -> None:
    message = reject(
        with_phrases(
            'display: "{{ beverage }} {{ n | num }}"\n    pair: unit\n    pair_from_saved',
            f'display: "{{{{ none | num if n == {failing} else n }}}}"\n'
            "    pair: unit\n    pair_from_saved",
        )
    )
    assert "fields['Q7_1[*].amount'].display (Q7_1[soju].amount)" in message
    assert f"value={failing}" in message


def test_every_pair_code_is_sampled() -> None:
    message = reject(
        with_phrases(
            "{{ unit_name if pair is not none else '' }}{{ ' (단위는",
            "{{ {'glass': '잔'}[pair] if pair is not none else '' }}{{ ' (단위는",
        )
    )
    assert "fields['Q7_1[*].amount'].render (Q7_1[soju].amount)" in message
    assert "pair='bottle'" in message


def test_absent_values_are_sampled_for_render() -> None:
    message = reject(with_phrases(PERIOD_RENDER, PERIOD_RENDER + "{{ values.years | num }}"))
    assert "fields['*.period'].render (Q4_1.period)" in message
    assert "values=없음" in message


def test_ask_must_render_when_every_other_value_is_present() -> None:
    message = reject(
        with_phrases('UNCLEAR_TARGET: "기간이 짧은지 긴지"', 'UNCLEAR_TARGET: "{{ none | num }}"')
    )
    assert "fields['*.period'].ask['UNCLEAR_TARGET'] (Q4_1.period)" in message


def test_ask_needing_another_fields_value_loads() -> None:
    # The unit ask reads this turn's amount; without it the ask is unbuildable (None),
    # which is not a load error.
    loaded = load_questionnaire(mini())
    assert "values.amount" in loaded.phrases.fields["Q7_1[*].unit"].ask["MISSING"]


def test_ask_set_checked_for_every_matched_field() -> None:
    message = reject(
        with_phrases('text: "{{ beverage }}을 몇 잔 드십니까?"', 'text: "{{ values.unit }}"')
    )
    assert "ask_sets[0].text (Q7_1[soju].unit)" in message
    assert "(Q7_1[soju].amount)" not in message


def test_hold_override_checked_for_every_matched_field() -> None:
    message = reject(
        with_phrases(
            '    - fields: ["Q7_1[*].amount"]\n      text: "{{ beverage }} 양은 보류합니다."',
            '    - fields: ["Q7_1[*].amount", "Q7_1[*].unit"]\n      text: "{{ values.unit }}"',
        )
    )
    assert "hold_overrides.Q7_1[0].text (Q7_1[soju].unit)" in message


def test_hold_override_field_of_another_item_rejected() -> None:
    message = reject(
        with_phrases('    - fields: ["Q7_1[*].amount"]', '    - fields: ["Q7_2[*].amount"]')
    )
    assert "hold_overrides.Q7_1[0].fields" in message
    assert "Q7_2[soju].amount" in message
    assert "문항에 속하지 않는다" in message


@pytest.mark.parametrize(
    ("old", "new", "location"),
    [
        ('join: ", "', 'join: "{{ beverage }}"', "join"),
        ('item_prefix: "{{ item.label }}: "', 'item_prefix: "{{ item.lable }}: "', "item_prefix"),
        ('prefix: "평소 "', 'prefix: "평소 {{ unit_name }} "', "confirm_previous[0].prefix"),
    ],
)
def test_global_templates_checked(old: str, new: str, location: str) -> None:
    message = reject(with_phrases(old, new))
    assert f"phrases.yaml: {location} (" in message


def test_confirm_prefix_rendered_with_the_compared_fields() -> None:
    # The prefix runs in the context of the compared fields (Q7_1[*]), which have
    # a beverage.
    files = with_phrases('prefix: "평소 "', 'prefix: "평소 {{ beverage }} "')
    assert load_questionnaire(files).phrases.confirm_previous[0].prefix == "평소 {{ beverage }} "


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
