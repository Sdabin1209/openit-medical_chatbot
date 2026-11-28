import dataclasses
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from jinja2.exceptions import SecurityError, UndefinedError

from openit.adapters.questionnaire.errors import QuestionnaireContractError
from openit.adapters.questionnaire.loader import (
    QuestionnaireFiles,
    load_questionnaire,
    read_questionnaire_dir,
)
from openit.adapters.questionnaire.phrase_models import HoldOverride, map_key
from openit.adapters.questionnaire.rendering import JinjaPhraseBook, make_environment
from openit.domain.ports import PhraseBook, PhraseRenderError
from openit.domain.questionnaire import SavedValue, ValueOut


def render(text: str, **context: object) -> str:
    return make_environment().from_string(text).render(context)


def test_filters_are_registered() -> None:
    assert render("{{ w | josa('을/를') }}{{ n | num }}{{ m | hm }}", w="소주", n=2.0, m=90) == (
        "를21시간 30분"
    )


def test_undefined_name_is_an_error() -> None:
    with pytest.raises(UndefinedError):
        render("{{ nothing }}")


def test_sandbox_blocks_unsafe_attributes() -> None:
    with pytest.raises(SecurityError):
        render("{{ x.__class__.__mro__ }}", x="s")


# --- JinjaPhraseBook on the mini fixture ---------------------------------------------

MINI = Path(__file__).parent / "fixtures" / "mini"
SOJU = "Q7_1[soju].amount"
SOJU_UNIT = "Q7_1[soju].unit"
MAX_SOJU = "Q7_2[soju].amount"
MAX_SOJU_UNIT = "Q7_2[soju].unit"


@pytest.fixture(scope="module")
def book() -> JinjaPhraseBook:
    return JinjaPhraseBook(load_questionnaire(read_questionnaire_dir(MINI)))


def out(key: str, value: SavedValue | None, *, approximate: bool = False) -> ValueOut:
    return ValueOut(key=key, value=value, approximate=approximate)


def test_book_satisfies_the_port(book: JinjaPhraseBook) -> None:
    port: PhraseBook = book
    assert port.topic("Q4") == "흡연"


def test_item_phrases(book: JinjaPhraseBook) -> None:
    assert book.topic("Q4_1") == "흡연 기간"
    assert book.question("Q4_1") == "흡연 기간은 몇 년입니까?"
    assert book.label("Q4_1") == "흡연 기간"


def test_display(book: JinjaPhraseBook) -> None:
    assert book.display("Q4_1.years", 20) == "20년"
    assert book.display("Q4.answer", False) == "아니오"
    assert book.display(SOJU_UNIT, "bottle") == "병"


def test_known_empty(book: JinjaPhraseBook) -> None:
    assert book.known([], {}) == ""


def test_known_boolean(book: JinjaPhraseBook) -> None:
    assert book.known([out("Q4.answer", True)], {}) == "담배를 피움"
    assert book.known([out("Q4.answer", False)], {}) == "담배를 피우지 않음"


def test_known_joins_in_value_order(book: JinjaPhraseBook) -> None:
    values = [out("Q4_1.period", "long"), out("Q4_1.years", 20)]
    assert book.known(values, {}) == "길게, 20년"


def test_known_pair_merge(book: JinjaPhraseBook) -> None:
    values = [out(SOJU, 2), out(SOJU_UNIT, "glass")]
    assert book.known(values, {}) == "소주 2잔"


def test_known_pair_merge_when_partner_comes_first(book: JinjaPhraseBook) -> None:
    values = [out(SOJU_UNIT, "glass"), out(SOJU, 2)]
    assert book.known(values, {}) == "소주 2잔"


def test_known_pair_from_saved(book: JinjaPhraseBook) -> None:
    assert book.known([out(SOJU, 2)], {SOJU_UNIT: "bottle"}) == "소주 2병"


def test_known_pair_not_from_saved_without_the_flag(book: JinjaPhraseBook) -> None:
    # Q7_2[*].amount has a pair but no pair_from_saved, so the saved unit is ignored.
    assert book.known([out(MAX_SOJU, 2)], {MAX_SOJU_UNIT: "bottle"}) == "소주 2 (단위는 아직 모름)"


def test_known_template_places_the_approximate_mark_itself(book: JinjaPhraseBook) -> None:
    # Q7_2[*].amount has no approximate_suffix flag; its template reads `approximate`.
    assert book.known([out(MAX_SOJU, 3, approximate=True)], {}) == "소주 3쯤 (단위는 아직 모름)"
    merged = [out(MAX_SOJU, 3, approximate=True), out(MAX_SOJU_UNIT, "bottle")]
    assert book.known(merged, {}) == "소주 3병쯤"
    assert book.known([out(MAX_SOJU, 3)], {}) == "소주 3 (단위는 아직 모름)"


def test_known_pair_missing_half(book: JinjaPhraseBook) -> None:
    assert book.known([out(SOJU, 2)], {}) == "소주 2 (단위는 아직 모름)"
    assert book.known([out(SOJU_UNIT, "glass")], {SOJU: 3}) == "소주, 단위 잔 (양은 아직 모름)"


def test_known_approximate_suffix_only_numbers(book: JinjaPhraseBook) -> None:
    assert book.known([out("Q4_1.years", 20, approximate=True)], {}) == "20년쯤"
    assert book.known([out("Q4.answer", True, approximate=True)], {}) == "담배를 피움"
    assert book.known([out("Q4_1.period", "long", approximate=True)], {}) == "길게"
    # A pair takes the suffix after the merged unit.
    merged = [out(SOJU, 3, approximate=True), out(SOJU_UNIT, "bottle")]
    assert book.known(merged, {}) == "소주 3병쯤"


def test_known_item_switch_prefix(book: JinjaPhraseBook) -> None:
    values = [out("Q4.answer", True), out("Q4_1.period", "long"), out("Q4_1.years", 20)]
    assert book.known(values, {}) == "담배를 피움, 흡연 기간: 길게, 20년"


def test_known_item_switch_prefix_each_time_the_item_changes(book: JinjaPhraseBook) -> None:
    values = [out("Q4_1.years", 20), out("Q4.answer", True), out("Q4_1.period", "short")]
    assert book.known(values, {}) == "20년, 흡연 여부: 담배를 피움, 흡연 기간: 짧게"


def test_known_skips_values_without_a_value(book: JinjaPhraseBook) -> None:
    values = [out("Q4_1.years", None), out("Q4_1.period", "long")]
    assert book.known(values, {}) == "길게"


def test_ask_set_takes_precedence(book: JinjaPhraseBook) -> None:
    # Both fields also have their own MISSING phrase; the ask set wins.
    assert book.ask("MISSING", [SOJU, SOJU_UNIT], [], {}) == "소주을 몇 잔 드십니까?"


def test_ask_set_needs_the_exact_field_set(book: JinjaPhraseBook) -> None:
    # Only amount is targeted, so the [amount, unit] ask set does not apply.
    assert book.ask("MISSING", [SOJU], [], {}) == "소주를 몇 단위 드시는지"


def test_ask_set_needs_a_listed_reason(book: JinjaPhraseBook) -> None:
    assert book.ask("UNCLEAR_TARGET", [SOJU, SOJU_UNIT], [], {}) is None


def test_ask_composed_from_field_phrases(book: JinjaPhraseBook) -> None:
    assert (
        book.ask("UNCLEAR_TARGET", ["Q4_1.years", "Q4_1.period"], [], {})
        == "담배를 몇 년 피우셨는지, 기간이 짧은지 긴지"
    )
    # A key may list several reasons separated by "|".
    assert book.ask("MISSING", ["Q4_1.years"], [], {}) == "담배를 몇 년 피우셨는지"


def test_ask_inserts_this_turns_values(book: JinjaPhraseBook) -> None:
    assert book.ask("MISSING", [SOJU], [out(SOJU_UNIT, "bottle")], {}) == "소주를 몇 병 드시는지"
    assert book.ask("MISSING", [SOJU_UNIT], [out(SOJU, 3)], {}) == "소주 3이 어느 단위인지"


def test_ask_none_when_the_template_cannot_render_this_turn(book: JinjaPhraseBook) -> None:
    # The unit ask needs this turn's amount; without it the ask cannot be built.
    assert book.ask("MISSING", [SOJU_UNIT], [], {}) is None


def test_ask_values_offer_absent_fields_as_none(book: JinjaPhraseBook) -> None:
    assert book.ask("VAGUE_QUANTITY", ["Q4_1.period"], [], {}) == "몇 년인지 모름"
    assert book.ask("VAGUE_QUANTITY", ["Q4_1.period"], [out("Q4_1.years", 20)], {}) == "20년"


def test_ask_unit_name_is_none_without_a_unit_code(book: JinjaPhraseBook) -> None:
    assert book.ask("UNKNOWN_UNIT", [SOJU_UNIT], [], {}) == "소주 단위 모름"
    assert book.ask("UNKNOWN_UNIT", [SOJU_UNIT], [out(SOJU_UNIT, "glass")], {}) == "소주 잔"


def _book_with(pattern: str, **rule: Any) -> JinjaPhraseBook:
    """A book whose field rule `pattern` is changed past the loader's checks, to probe
    the runtime behaviour alone."""
    loaded = load_questionnaire(read_questionnaire_dir(MINI))
    changed = loaded.phrases.fields[pattern].model_copy(update=rule)
    fields = {**loaded.phrases.fields, pattern: changed}
    phrases = loaded.phrases.model_copy(update={"fields": fields})
    return JinjaPhraseBook(dataclasses.replace(loaded, phrases=phrases))


ESCAPE = "{{ ''.__class__.__mro__ }}"


def test_ask_does_not_swallow_a_sandbox_escape() -> None:
    book = _book_with("*.years", ask={"MISSING": ESCAPE})
    with pytest.raises(PhraseRenderError) as caught:
        book.ask("MISSING", ["Q4_1.years"], [], {})
    assert isinstance(caught.value.__cause__, SecurityError)


def test_ask_still_none_when_its_template_cannot_render() -> None:
    book = _book_with("*.years", ask={"MISSING": "{{ nope }}"})
    assert book.ask("MISSING", ["Q4_1.years"], [], {}) is None


RENDER_CALLS: dict[str, Callable[[JinjaPhraseBook], object]] = {
    "known": lambda book: book.known([out("Q4_1.years", 3)], {}),
    "current": lambda book: book.current(["Q4_1.years"], [out("Q4_1.years", 3)], {}),
    "previous": lambda book: book.previous(
        "CONFLICT_WITH_PREVIOUS", ["Q4_1.years"], {"Q4_1.years": 3}
    ),
    "display": lambda book: book.display("Q4_1.years", 3),
}


@pytest.mark.parametrize("call", list(RENDER_CALLS))
@pytest.mark.parametrize(
    ("template", "cause"), [("{{ nope }}", UndefinedError), (ESCAPE, SecurityError)]
)
def test_render_failures_raise_phrase_render_error(
    call: str, template: str, cause: type[Exception]
) -> None:
    book = _book_with("*.years", render=template, display=template)
    with pytest.raises(PhraseRenderError) as caught:
        RENDER_CALLS[call](book)
    assert isinstance(caught.value.__cause__, cause)


def test_hold_render_failure_raises_phrase_render_error() -> None:
    loaded = load_questionnaire(read_questionnaire_dir(MINI))
    overrides = {"Q7_1": (HoldOverride(fields=(SOJU,), text=ESCAPE),)}
    phrases = loaded.phrases.model_copy(update={"hold_overrides": overrides})
    book = JinjaPhraseBook(dataclasses.replace(loaded, phrases=phrases))
    with pytest.raises(PhraseRenderError) as caught:
        book.hold([SOJU], limit_reached=False)
    assert isinstance(caught.value.__cause__, SecurityError)


def test_ask_none_when_unbuildable(book: JinjaPhraseBook) -> None:
    assert book.ask("OUT_OF_RANGE", ["Q4_1.years"], [], {}) is None
    # One target without a phrase for the reason makes the whole ask unbuildable.
    assert book.ask("MISSING", ["Q4_1.years", "Q4_1.period"], [], {}) is None
    assert book.ask("MISSING", [], [], {}) is None


def test_hold_override_exact_set(book: JinjaPhraseBook) -> None:
    assert book.hold([SOJU], limit_reached=False) == "소주 양은 보류합니다."
    assert book.hold([SOJU, SOJU_UNIT], limit_reached=False) == "한 번 음주량"
    assert book.hold(["Q4_1.years"], limit_reached=False) == "흡연 기간"


def test_hold_limit_uses_label(book: JinjaPhraseBook) -> None:
    assert book.hold([SOJU], limit_reached=True) == "한 번 음주량"


def test_previous_draws_saved_values_with_pair(book: JinjaPhraseBook) -> None:
    saved: dict[str, SavedValue] = {MAX_SOJU: 2, MAX_SOJU_UNIT: "glass", SOJU: 4}
    assert book.previous("CONFLICT_WITH_PREVIOUS", [MAX_SOJU], saved) == "소주 2잔"


def test_previous_confirm_source_and_prefix(book: JinjaPhraseBook) -> None:
    saved: dict[str, SavedValue] = {
        SOJU: 4,
        SOJU_UNIT: "bottle",
        MAX_SOJU: 2,
        MAX_SOJU_UNIT: "bottle",
    }
    assert (
        book.previous("CONFLICT_MAX_BELOW_USUAL", [MAX_SOJU, MAX_SOJU_UNIT], saved)
        == "평소 소주 4병"
    )


def test_previous_has_no_suffix(book: JinjaPhraseBook) -> None:
    assert book.previous("CONFLICT_WITH_PREVIOUS", ["Q4_1.years"], {"Q4_1.years": 20}) == "20년"


def test_map_key_carries_star_segments() -> None:
    assert map_key("B[*].x", "A[*].x", "B[k].x") == "A[k].x"
    assert map_key("B[*].x", "A[*].x", "C[k].x") is None
    with pytest.raises(ValueError):
        map_key("B[*].x", "A.x", "B[k].x")


def test_current_and_previous_never_mark_approximate(book: JinjaPhraseBook) -> None:
    assert book.current([MAX_SOJU], [out(MAX_SOJU, 3, approximate=True)], {}) == (
        "소주 3 (단위는 아직 모름)"
    )
    assert book.previous("CONFLICT_WITH_PREVIOUS", [MAX_SOJU], {MAX_SOJU: 3}) == (
        "소주 3 (단위는 아직 모름)"
    )


def test_current_uses_saved_pair(book: JinjaPhraseBook) -> None:
    saved: dict[str, SavedValue] = {MAX_SOJU: 2, MAX_SOJU_UNIT: "bottle"}
    assert book.current([MAX_SOJU], [out(MAX_SOJU, 1)], saved) == "소주 1병"


def test_current_prefers_this_turns_pair(book: JinjaPhraseBook) -> None:
    values = [out(MAX_SOJU, 1, approximate=True), out(MAX_SOJU_UNIT, "glass")]
    saved: dict[str, SavedValue] = {MAX_SOJU_UNIT: "bottle"}
    assert book.current([MAX_SOJU, MAX_SOJU_UNIT], values, saved) == "소주 1잔"


def test_current_only_draws_targets(book: JinjaPhraseBook) -> None:
    values = [out("Q4_1.years", 30, approximate=True), out("Q4_1.period", "long")]
    assert book.current(["Q4_1.years"], values, {}) == "30년"


def test_sandbox_blocks_attribute_escape() -> None:
    files = read_questionnaire_dir(MINI)
    escape = "render: \"{{ ''.__class__.__mro__ }}\""
    bad = QuestionnaireFiles(
        files.questionnaire_json,
        files.phrases_yaml.replace('render: "{{ n | num }}년"', escape, 1),
        files.phrase_tables_yaml,
    )
    with pytest.raises(QuestionnaireContractError) as caught:
        load_questionnaire(bad)
    assert "SecurityError" in str(caught.value)
    assert "fields['*.years'].render" in str(caught.value)
