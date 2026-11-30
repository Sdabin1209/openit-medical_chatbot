from openit.domain.progress import (
    close_filled_items,
    first_open_item,
    progress_counts,
    values_to_save,
)
from openit.domain.types import END_ITEM, Action, SessionState
from tests.domain.turn.fakes import a_output, a_value, load_mini, make_session

MINI = load_mini().questionnaire


def test_values_to_save_keeps_save_true_values_with_a_value() -> None:
    kept = a_value("Q4_1.years", 10)
    output = a_output(
        Action.NEXT,
        kept,
        a_value("Q4_1.period", "long", save=False),
        a_value("Q7_1.amount", None, status="MISSING"),
    )
    assert values_to_save(output) == (kept,)


def test_first_open_item_is_the_first_applicable_unclosed_item() -> None:
    empty = SessionState(questionnaire_url=MINI.url, questionnaire_version=MINI.version)
    assert first_open_item(empty, MINI) == "Q4"
    # Q4_1 does not apply to a non-smoker.
    non_smoker = make_session(MINI, "Q4", {"Q4.answer": False}, closed=frozenset({"Q4"}))
    assert first_open_item(non_smoker, MINI) == "Q7_1"


def test_first_open_item_is_end_when_every_item_is_done() -> None:
    done = make_session(
        MINI, "Q7_2", {"Q4.answer": False}, closed=frozenset(item.id for item in MINI.items)
    )
    assert first_open_item(done, MINI) == END_ITEM == "END"


def test_close_filled_items_closes_enabled_items_with_all_fields_saved() -> None:
    # Q82: Q4_1 applies once Q4 is yes, and both its fields are saved.
    state = make_session(MINI, "Q4", {"Q4.answer": True, "Q4_1.years": 10, "Q4_1.period": "long"})
    assert close_filled_items(state, MINI).closed == {"Q4", "Q4_1"}


def test_close_filled_items_leaves_partly_answered_and_disabled_items() -> None:
    partly = make_session(MINI, "Q4", {"Q4.answer": True, "Q4_1.years": 10})
    assert close_filled_items(partly, MINI).closed == {"Q4"}
    # Q4_1 does not apply to a non-smoker, even with its fields saved.
    disabled = make_session(
        MINI, "Q4", {"Q4.answer": False, "Q4_1.years": 10, "Q4_1.period": "long"}
    )
    assert close_filled_items(disabled, MINI).closed == {"Q4"}


def test_progress_counts_a_fresh_state_has_nothing_done() -> None:
    empty = SessionState(questionnaire_url=MINI.url, questionnaire_version=MINI.version)
    done, total = progress_counts(empty, MINI)
    assert done == 0
    # Q4_1 waits for Q4's answer, so it is not counted yet.
    assert total == 3


def test_progress_counts_closed_enabled_items() -> None:
    state = make_session(MINI, "Q4", {"Q4.answer": True}, closed=frozenset({"Q4"}))
    assert progress_counts(state, MINI) == (1, 4)


def test_progress_counts_a_turned_off_item_leaves_both_counts() -> None:
    # Q4_1 does not apply to a non-smoker, even if it was closed while it applied.
    state = make_session(MINI, "Q4", {"Q4.answer": False}, closed=frozenset({"Q4", "Q4_1"}))
    assert progress_counts(state, MINI) == (1, 3)


def test_progress_counts_all_done_when_every_item_is_closed() -> None:
    state = make_session(
        MINI, "Q7_2", {"Q4.answer": False}, closed=frozenset(item.id for item in MINI.items)
    )
    assert progress_counts(state, MINI) == (3, 3)


def test_progress_counts_a_questionnaire_without_items_is_zero_of_zero() -> None:
    empty = MINI.model_copy(update={"items": ()})
    state = SessionState(questionnaire_url=MINI.url, questionnaire_version=MINI.version)
    assert progress_counts(state, empty) == (0, 0)
