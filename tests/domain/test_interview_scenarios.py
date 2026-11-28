"""Whole-questionnaire scenarios: a scripted A and a fixed B walk the national health
screening questionnaire through `run_turn`, from the first turn to END (design §8).

Each scenario compares the items the engine asked with its script, so an item asked out
of turn fails it, and checks the final saved values, blank reasons, closed items and status.
"""

from collections.abc import Sequence

import pytest

from openit.adapters.questionnaire.phrase_book import DataPhraseBook
from openit.domain.types import REASK_LIMIT, Action, SessionStatus
from tests.domain.turn.fakes import load_national
from tests.domain.turn.scripts import (
    REPLY,
    Turn,
    Walk,
    answered,
    blank_turn,
    conflicting,
    correct_turn,
    corrected,
    next_turn,
    replacing,
    scripted_saves,
    targeted_turn,
    unsaved,
    walk,
)

LOADED = load_national()
NATIONAL = LOADED.questionnaire
ALL_ITEMS = frozenset(item.id for item in NATIONAL.items)


# --- Sections of a plain walk -------------------------------------------------------------


def _history(value: bool) -> list[Turn]:
    """Q1 and Q2: every disease item, each of its fields (from the data) answered `value`."""
    return [
        next_turn(item.id, *(answered(field.key, value) for field in item.fields))
        for item in NATIONAL.items
        if item.id.startswith(("Q1.", "Q2."))
    ]


def _hepatitis(code: str) -> Turn:
    return next_turn("Q3", answered("Q3.answer", code))


def _smoker() -> list[Turn]:
    return [
        next_turn("Q4", answered("Q4.answer", True)),
        next_turn(
            "Q4_1",
            answered("Q4_1.status", "current"),
            answered("Q4_1.total_years", 10),
            answered("Q4_1.daily_count", 10),
        ),
        next_turn("Q5", answered("Q5.answer", True)),
        next_turn(
            "Q5_1",
            answered("Q5_1.status", "former"),
            answered("Q5_1.total_years", 2),
            answered("Q5_1.daily_count", 5),
            answered("Q5_1.years_since_quit", 1),
        ),
        next_turn("Q6", answered("Q6.answer", True)),
        next_turn("Q6_1", answered("Q6_1.use_pattern", "days_1_2")),
    ]


def _non_smoker() -> list[Turn]:
    return [
        next_turn("Q4", answered("Q4.answer", False)),
        next_turn("Q5", answered("Q5.answer", False)),
        next_turn("Q6", answered("Q6.answer", False)),
    ]


def _drinker() -> list[Turn]:
    return [
        next_turn(
            "Q7",
            answered("Q7.does_not_drink", False),
            answered("Q7.frequency", 2),
            answered("Q7.unit", "week"),
        ),
        next_turn("Q7_1", answered("Q7_1[soju].amount", 1), answered("Q7_1[soju].unit", "bottle")),
        next_turn("Q7_2", answered("Q7_2[soju].amount", 2), answered("Q7_2[soju].unit", "bottle")),
    ]


def _exerciser() -> list[Turn]:
    return [
        next_turn("Q8_1", answered("Q8_1.days", 3)),
        next_turn("Q8_2", answered("Q8_2.duration_minutes", 60)),
        next_turn("Q9_1", answered("Q9_1.days", 2)),
        next_turn("Q9_2", answered("Q9_2.duration_minutes", 30)),
        next_turn("Q10", answered("Q10.days", 2)),
    ]


def _assert_walked(
    result: Walk,
    script: Sequence[Turn],
    *,
    closed: frozenset[str],
    blank_reasons: dict[str, str] | None = None,
) -> None:
    """The engine asked exactly the script's items and ended with the script's answers saved."""
    assert result.asked == tuple(turn.asked for turn in script)
    final = result.final
    assert final.status is SessionStatus.ENDED
    assert final.saved == scripted_saves(script)
    assert final.blank_reasons == (blank_reasons or {})
    assert final.closed == closed


# --- Scenarios ----------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_all_yes_smoker_drinker() -> None:
    script = [*_history(True), _hepatitis("yes"), *_smoker(), *_drinker(), *_exerciser()]
    result = await walk(LOADED, script)

    # Every item applies, so the walk is the questionnaire order itself.
    assert result.asked == tuple(item.id for item in NATIONAL.items)
    _assert_walked(result, script, closed=ALL_ITEMS)
    assert result.start.reply == REPLY
    assert result.start.state.current_item == "Q1.D01"
    last = result.turns[-1].record
    assert last is not None
    assert last.b_input is not None
    assert last.b_input["next"] == {"type": "END"}
    assert last.reply == REPLY


@pytest.mark.asyncio
async def test_non_smoker_skips_sub_items() -> None:
    script = [*_history(False), _hepatitis("no"), *_non_smoker(), *_drinker(), *_exerciser()]
    result = await walk(LOADED, script)

    _assert_walked(result, script, closed=ALL_ITEMS - {"Q4_1", "Q5_1", "Q6_1"})
    assert result.asked[17:21] == ("Q4", "Q5", "Q6", "Q7")


@pytest.mark.asyncio
async def test_non_drinker_skips_7_1_and_7_2() -> None:
    script = [
        *_history(False),
        _hepatitis("no"),
        *_non_smoker(),
        next_turn("Q7", answered("Q7.does_not_drink", True)),
        *_exerciser(),
    ]
    result = await walk(LOADED, script)

    _assert_walked(result, script, closed=ALL_ITEMS - {"Q4_1", "Q5_1", "Q6_1", "Q7_1", "Q7_2"})
    assert result.asked[20:22] == ("Q7", "Q8_1")


@pytest.mark.asyncio
async def test_zero_exercise_days_skip_8_2_and_9_2() -> None:
    script = [
        *_history(False),
        _hepatitis("no"),
        *_non_smoker(),
        *_drinker(),
        next_turn("Q8_1", answered("Q8_1.days", 0)),
        next_turn("Q9_1", answered("Q9_1.days", 0)),
        next_turn("Q10", answered("Q10.days", 1)),
    ]
    result = await walk(LOADED, script)

    _assert_walked(result, script, closed=ALL_ITEMS - {"Q4_1", "Q5_1", "Q6_1", "Q8_2", "Q9_2"})
    assert result.asked[-3:] == ("Q8_1", "Q9_1", "Q10")


@pytest.mark.asyncio
async def test_one_answer_fills_several_items() -> None:
    # Q82: "no exercise at all" at 8-1 saves 8-1, 9-1 and 10; 9-1 and 10 are not asked.
    script = [
        *_history(False),
        _hepatitis("no"),
        *_non_smoker(),
        *_drinker(),
        next_turn(
            "Q8_1",
            answered("Q8_1.days", 0),
            answered("Q9_1.days", 0),
            answered("Q10.days", 0),
        ),
    ]
    result = await walk(LOADED, script)

    _assert_walked(result, script, closed=ALL_ITEMS - {"Q4_1", "Q5_1", "Q6_1", "Q8_2", "Q9_2"})
    assert result.asked[-1] == "Q8_1"
    assert result.final.saved["Q9_1.days"] == 0
    assert result.final.saved["Q10.days"] == 0


@pytest.mark.asyncio
async def test_correct_q4_reopens_4_1_then_returns() -> None:
    # At Q5 the patient says they did smoke after all: 4-1 now applies, is asked at once,
    # and then the engine returns to Q5, which the correction did not finish (Q79).
    script = [
        *_history(False),
        _hepatitis("no"),
        next_turn("Q4", answered("Q4.answer", False)),
        correct_turn("Q5", corrected("Q4.answer", True)),
        next_turn(
            "Q4_1",
            answered("Q4_1.status", "current"),
            answered("Q4_1.total_years", 10),
            answered("Q4_1.daily_count", 10),
        ),
        next_turn("Q5", answered("Q5.answer", False)),
        next_turn("Q6", answered("Q6.answer", False)),
        *_drinker(),
        *_exerciser(),
    ]
    result = await walk(LOADED, script)

    _assert_walked(result, script, closed=ALL_ITEMS - {"Q5_1", "Q6_1"})
    assert result.asked[17:22] == ("Q4", "Q5", "Q4_1", "Q5", "Q6")
    assert result.final.saved["Q4.answer"] is True


@pytest.mark.asyncio
async def test_double_correction_reopens_held_subitem() -> None:
    # 4-1 is held (closed, no saved value), a correction to "never smoked" makes it not
    # apply, and a second correction back to "smoked" makes it apply again. It was closed,
    # so the engine must reopen it, ask it at once and then return to the first item not
    # finished (requirements §4). Nothing of 4-1 is saved, so Q82 cannot keep it closed.
    q4_1_fields = ("Q4_1.status", "Q4_1.total_years", "Q4_1.daily_count")
    script = [
        *_history(False),
        _hepatitis("no"),
        next_turn("Q4", answered("Q4.answer", True)),
        blank_turn("Q4_1", Action.HOLD, "UNCERTAIN", "UNKNOWN", *q4_1_fields),
        correct_turn("Q5", corrected("Q4.answer", False)),
        next_turn("Q5", answered("Q5.answer", False)),
        correct_turn("Q6", corrected("Q4.answer", True)),
        next_turn(
            "Q4_1",
            answered("Q4_1.status", "current"),
            answered("Q4_1.total_years", 10),
            answered("Q4_1.daily_count", 10),
        ),
        next_turn("Q6", answered("Q6.answer", False)),
        *_drinker(),
        *_exerciser(),
    ]
    result = await walk(LOADED, script)

    # The answers given after the reopen replace the held fields' blank reasons.
    _assert_walked(result, script, closed=ALL_ITEMS - {"Q5_1", "Q6_1"})
    assert result.asked[17:25] == ("Q4", "Q4_1", "Q5", "Q5", "Q6", "Q4_1", "Q6", "Q7")
    held = result.turns[18].state
    assert "Q4_1" in held.closed
    assert held.blank_reasons == dict.fromkeys(q4_1_fields, "UNCERTAIN")
    reopened = result.turns[21].state
    assert "Q4_1" not in reopened.closed
    assert reopened.current_item == "Q4_1"


def test_replacing_rejects_an_item_no_turn_asks() -> None:
    with pytest.raises(ValueError, match="Q4_9"):
        replacing(_non_smoker(), next_turn("Q4_9", answered("Q4.answer", True)))


@pytest.mark.asyncio
async def test_confirm_previous_item_then_returns() -> None:
    # At Q1.D02 the patient's words conflict with Q1.D01's saved answer: A asks to confirm
    # it, the engine asks Q1.D01 again, and after the correction returns to Q1.D02 (Q79).
    history = _history(False)
    script = [
        next_turn(
            "Q1.D01",
            answered("Q1.D01.diagnosed", True),
            answered("Q1.D01.on_medication", False),
        ),
        targeted_turn(
            "Q1.D02",
            Action.CONFIRM,
            "CONFLICT_WITH_PREVIOUS",
            ("Q1.D01.on_medication",),
            conflicting("Q1.D01.on_medication", True),
        ),
        correct_turn("Q1.D01", corrected("Q1.D01.on_medication", True)),
        *history[1:],
        _hepatitis("no"),
        *_non_smoker(),
        *_drinker(),
        *_exerciser(),
    ]
    result = await walk(LOADED, script)

    _assert_walked(result, script, closed=ALL_ITEMS - {"Q4_1", "Q5_1", "Q6_1"})
    assert result.asked[:5] == ("Q1.D01", "Q1.D02", "Q1.D01", "Q1.D02", "Q1.D03")
    assert result.final.saved["Q1.D01.on_medication"] is True
    confirm = result.turns[1].record
    assert confirm is not None
    assert confirm.b_input is not None
    assert confirm.b_input["action"] == "CONFIRM"
    assert confirm.b_input["next"] == {
        "question_id": "Q1.D01",
        "text": DataPhraseBook(LOADED).question("Q1.D01"),
        "type": "SAME",
    }
    assert result.turns[2].state.pending is None


@pytest.mark.asyncio
async def test_reask_limit_skips_and_records_reason() -> None:
    # Q21: the third REASK of one item in a row skips it. The values A saved in those turns
    # stay; only the unsaved targets get REASK_LIMIT. At Q10 the skip goes to END, so the
    # service's closing sentence ends the interview instead of B.
    # 7-1 and 7-2 apply when Q7.frequency > 0 and Q7.does_not_drink != true (user decision);
    # `!=` holds for an empty field too. Saving does_not_drink=false keeps this scenario
    # about the re-ask limit alone, not about that empty-field rule.
    q7_reask = targeted_turn(
        "Q7",
        Action.REASK,
        "MISSING",
        ("Q7.unit",),
        answered("Q7.does_not_drink", False),
        answered("Q7.frequency", 2),
        unsaved("Q7.unit", "MISSING"),
    )
    q10_reask = targeted_turn(
        "Q10", Action.REASK, "MISSING", ("Q10.days",), unsaved("Q10.days", "MISSING")
    )
    script = [
        *_history(False),
        _hepatitis("no"),
        *_non_smoker(),
        q7_reask,
        q7_reask,
        q7_reask,
        next_turn("Q7_1", answered("Q7_1[soju].amount", 1), answered("Q7_1[soju].unit", "bottle")),
        next_turn("Q7_2", answered("Q7_2[soju].amount", 2), answered("Q7_2[soju].unit", "bottle")),
        *_exerciser()[:-1],
        q10_reask,
        q10_reask,
        q10_reask,
    ]
    result = await walk(LOADED, script)

    _assert_walked(
        result,
        script,
        closed=ALL_ITEMS - {"Q4_1", "Q5_1", "Q6_1"},
        blank_reasons={"Q7.unit": REASK_LIMIT, "Q10.days": REASK_LIMIT},
    )
    assert result.asked[20:25] == ("Q7", "Q7", "Q7", "Q7_1", "Q7_2")
    assert result.asked[-3:] == ("Q10", "Q10", "Q10")
    assert result.final.saved["Q7.frequency"] == 2

    q7_skip = result.turns[22].record
    assert q7_skip is not None
    assert q7_skip.b_input is not None
    assert q7_skip.b_input["action"] == "SKIP"
    assert q7_skip.b_input["reason"] == "LIMIT_REACHED"
    assert q7_skip.b_input["next"] == {
        "question_id": "Q7_1",
        "text": DataPhraseBook(LOADED).question("Q7_1"),
        "type": "NEXT",
    }
    closing = result.turns[-1]
    assert closing.record is not None
    assert closing.record.b_input is None
    assert closing.reply == DataPhraseBook(LOADED).closing()
    assert result.final.last_reply == closing.reply


@pytest.mark.asyncio
async def test_hold_and_skip_reasons_copied_from_a() -> None:
    # Design 10.7: the blank reason is A's own reason code. A SKIP of Q6 leaves 6-1's
    # condition field without a value, so 6-1 is not asked and gets no blank reason (Q78).
    history = replacing(
        _history(False),
        blank_turn(
            "Q1.D03",
            Action.HOLD,
            "UNCERTAIN",
            "UNKNOWN",
            "Q1.D03.diagnosed",
            "Q1.D03.on_medication",
        ),
        blank_turn("Q2.D01", Action.SKIP, "REQUEST_SKIP", "REJECTED", "Q2.D01.family_history"),
    )
    script = [
        *history,
        _hepatitis("no"),
        next_turn("Q4", answered("Q4.answer", False)),
        next_turn("Q5", answered("Q5.answer", False)),
        blank_turn("Q6", Action.SKIP, "REFUSED", "REJECTED", "Q6.answer"),
        *_drinker(),
        *_exerciser(),
    ]
    result = await walk(LOADED, script)

    _assert_walked(
        result,
        script,
        closed=ALL_ITEMS - {"Q4_1", "Q5_1", "Q6_1"},
        blank_reasons={
            "Q1.D03.diagnosed": "UNCERTAIN",
            "Q1.D03.on_medication": "UNCERTAIN",
            "Q2.D01.family_history": "REQUEST_SKIP",
            "Q6.answer": "REFUSED",
        },
    )
    assert result.asked[2:4] == ("Q1.D03", "Q1.D04")
    assert result.asked[19:21] == ("Q6", "Q7")
