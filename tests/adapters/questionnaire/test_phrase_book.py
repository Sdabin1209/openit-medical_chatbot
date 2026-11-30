import dataclasses
import re
from collections.abc import Callable
from pathlib import Path

import pytest

from openit.adapters.questionnaire.loader import load_questionnaire, read_questionnaire_dir
from openit.adapters.questionnaire.phrase_book import DataPhraseBook
from openit.domain.ports import PhraseBook, PhraseRenderError
from openit.domain.types import SavedValue, ValueOut

MINI = Path(__file__).parent / "fixtures" / "mini"
SOJU = "Q7_1[soju].amount"
SOJU_UNIT = "Q7_1[soju].unit"
MAX_SOJU = "Q7_2[soju].amount"
MAX_SOJU_UNIT = "Q7_2[soju].unit"


@pytest.fixture(scope="module")
def book() -> DataPhraseBook:
    return DataPhraseBook(load_questionnaire(read_questionnaire_dir(MINI)))


def out(key: str, value: SavedValue | None, *, approximate: bool = False) -> ValueOut:
    return ValueOut(key=key, value=value, approximate=approximate)


def test_book_satisfies_the_port(book: DataPhraseBook) -> None:
    port: PhraseBook = book
    assert port.topic("Q4") == "흡연"


def test_item_phrases(book: DataPhraseBook) -> None:
    assert book.topic("Q4_1") == "흡연 기간"
    assert book.question("Q4_1") == "흡연 기간은 몇 년입니까?"
    assert book.label("Q4_1") == "흡연 기간"


def test_closing_is_verbatim(book: DataPhraseBook) -> None:
    assert book.closing() == "문진이 끝났습니다."


def test_revisit_utterance_fills_the_items_label(book: DataPhraseBook) -> None:
    assert book.revisit_utterance("Q4_1") == "흡연 기간 다시 답할게요"
    assert book.revisit_utterance("Q4") == "흡연 여부 다시 답할게요"


def test_revisit_utterance_of_unknown_item_is_a_render_error(book: DataPhraseBook) -> None:
    with pytest.raises(PhraseRenderError):
        book.revisit_utterance("Q99")


def test_value_phrase_boolean(book: DataPhraseBook) -> None:
    assert book.value_phrase(out("Q4.answer", True)) == "피움"
    assert book.value_phrase(out("Q4.answer", False)) == "안 피움"


def test_value_phrase_choice(book: DataPhraseBook) -> None:
    assert book.value_phrase(out("Q4_1.period", "long")) == "김"
    assert book.value_phrase(out(SOJU_UNIT, "bottle")) == "병"


def test_value_phrase_number_formats_integers_without_decimal(book: DataPhraseBook) -> None:
    assert book.value_phrase(out(SOJU, 3.0)) == "소주 3"
    assert book.value_phrase(out(SOJU, 2.5)) == "소주 2.5"
    assert book.value_phrase(out(SOJU, 3)) == "소주 3"
    assert book.value_phrase(out("Q4_1.years", 20)) == "20년"


def test_value_phrase_appends_marker_when_approximate(book: DataPhraseBook) -> None:
    assert book.value_phrase(out("Q4_1.years", 20, approximate=True)) == "20년쯤"
    assert book.value_phrase(out(SOJU, 0.5, approximate=True)) == "소주 0.5쯤"


def test_known_joins_in_given_order(book: DataPhraseBook) -> None:
    values = [out(SOJU_UNIT, "glass"), out(SOJU, 3.0), out("Q4.answer", True)]
    assert book.known(values) == "잔, 소주 3, 피움"


def test_known_empty(book: DataPhraseBook) -> None:
    assert book.known([]) == ""


def test_known_skips_values_without_a_value(book: DataPhraseBook) -> None:
    assert book.known([out(SOJU, None), out(SOJU_UNIT, "glass")]) == "잔"


def test_ask_uses_reason_phrase_then_field_default(book: DataPhraseBook) -> None:
    assert book.ask("VAGUE_QUANTITY", ["Q4_1.period"]) == "기간을 하나로"
    assert book.ask("MISSING", ["Q4_1.period"]) == "기간이 짧은지 긴지"


def test_ask_joins_targets(book: DataPhraseBook) -> None:
    assert book.ask("VAGUE_QUANTITY", ["Q4_1.years", "Q4_1.period"]) == (
        "몇 년 피웠는지, 기간을 하나로"
    )


def test_previous_uses_compare_item(book: DataPhraseBook) -> None:
    saved: dict[str, SavedValue] = {SOJU: 3.0, SOJU_UNIT: "bottle", MAX_SOJU: 1}
    assert book.previous("CONFLICT_MAX_BELOW_USUAL", [MAX_SOJU, MAX_SOJU_UNIT], saved) == (
        "소주 3, 병"
    )


def test_previous_without_compare_item_uses_the_target(book: DataPhraseBook) -> None:
    saved: dict[str, SavedValue] = {SOJU: 3.0, MAX_SOJU: 1}
    assert book.previous("CONFLICT_WITH_PREVIOUS", [MAX_SOJU], saved) == "소주 1"


def test_previous_skips_unsaved(book: DataPhraseBook) -> None:
    saved: dict[str, SavedValue] = {"Q4_1.period": "short"}
    assert book.previous("CONFLICT_WITH_PREVIOUS", ["Q4_1.years", "Q4_1.period"], saved) == "짧음"


def test_previous_has_no_marker(book: DataPhraseBook) -> None:
    assert book.previous("CONFLICT_WITH_PREVIOUS", ["Q4_1.years"], {"Q4_1.years": 20}) == "20년"


def test_current(book: DataPhraseBook) -> None:
    values = [out(MAX_SOJU, 1.0, approximate=True), out(MAX_SOJU_UNIT, "glass"), out(SOJU, 9)]
    assert book.current([MAX_SOJU_UNIT, MAX_SOJU], values) == "잔, 소주 1쯤"


def test_current_skips_targets_without_a_value(book: DataPhraseBook) -> None:
    assert book.current([MAX_SOJU, MAX_SOJU_UNIT], [out(MAX_SOJU_UNIT, "glass")]) == "잔"


def test_display_has_no_marker(book: DataPhraseBook) -> None:
    assert book.display("Q4_1.years", 20) == "20년"
    assert book.display(SOJU, 2.0) == "소주 2"
    assert book.display("Q4.answer", False) == "안 피움"


@pytest.mark.parametrize(
    "call",
    [
        lambda b: b.value_phrase(out("Q9.nothing", 1)),
        lambda b: b.known([out("Q9.nothing", 1)]),
        lambda b: b.ask("MISSING", ["Q9.nothing"]),
        lambda b: b.previous("MISSING", ["Q9.nothing"], {}),
        lambda b: b.current(["Q9.nothing"], []),
        lambda b: b.display("Q9.nothing", 1),
        lambda b: b.topic("Q9"),
        lambda b: b.question("Q9"),
        lambda b: b.label("Q9"),
    ],
    ids=[
        "value_phrase",
        "known",
        "ask",
        "previous",
        "current",
        "display",
        "topic",
        "question",
        "label",
    ],
)
def test_unknown_field_raises_phrase_render_error(
    book: DataPhraseBook, call: Callable[[DataPhraseBook], object]
) -> None:
    with pytest.raises(PhraseRenderError):
        call(book)


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("Q4.answer", "yes"),
        ("Q4.answer", 1),
        (SOJU, True),
        (SOJU, "3"),
        ("Q4_1.period", 1),
        ("Q4_1.period", False),
    ],
)
def test_value_of_the_wrong_kind_raises_type_error(
    book: DataPhraseBook, key: str, value: SavedValue
) -> None:
    # Not Q64: the data has the field; the value does not fit its kind.
    with pytest.raises(TypeError, match=re.escape(key)):
        book.value_phrase(out(key, value))
    with pytest.raises(TypeError):
        book.display(key, value)


def test_code_the_field_does_not_offer_raises_value_error(book: DataPhraseBook) -> None:
    with pytest.raises(ValueError, match="medium"):
        book.value_phrase(out("Q4_1.period", "medium"))


def test_wrong_values_are_not_phrase_render_errors(book: DataPhraseBook) -> None:
    for value in (out("Q4.answer", "yes"), out("Q4_1.period", "medium"), out(SOJU, None)):
        with pytest.raises(Exception) as caught:
            book.value_phrase(value)
        assert not isinstance(caught.value, PhraseRenderError), value


def test_item_phrases_and_asks_are_verbatim() -> None:
    # Only value phrases are format strings; other text is returned as written.
    files = read_questionnaire_dir(MINI)
    files = dataclasses.replace(
        files,
        phrase_tables_yaml=files.phrase_tables_yaml.replace(
            "topic: 흡연 기간", "topic: '{x} 흡연 기간 {{'"
        ),
        phrases_yaml=files.phrases_yaml.replace(
            "Q4_1: 흡연 기간은 몇 년입니까?", "Q4_1: '흡연 기간은 {}년입니까?'"
        )
        .replace("ask: 몇 년 피웠는지", "ask: '{x}년 피웠는지 }'")
        .replace('join: ", "', 'join: " {} "'),
    )
    book = DataPhraseBook(load_questionnaire(files))
    assert book.topic("Q4_1") == "{x} 흡연 기간 {{"
    assert book.question("Q4_1") == "흡연 기간은 {}년입니까?"
    assert book.ask("MISSING", ["Q4_1.years", "Q4_1.period"]) == (
        "{x}년 피웠는지 } {} 기간이 짧은지 긴지"
    )


def test_value_phrase_needs_a_value(book: DataPhraseBook) -> None:
    with pytest.raises(ValueError, match=re.escape(SOJU)):
        book.value_phrase(out(SOJU, None))
