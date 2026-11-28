"""Script helpers for whole-questionnaire scenarios.

A scenario is a list of patient turns. Each turn names the item the engine should be
asking and what the scripted A makes of the answer; B always says one fixed sentence.
`walk` runs the first turn and then every scripted turn through `run_turn`, and keeps the
items the engine actually asked, so a scenario can compare them with its script.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final, cast

from openit.adapters.questionnaire.loader import LoadedQuestionnaire
from openit.domain.turn_graph import run_turn
from openit.domain.types import (
    Action,
    AOutput,
    AValue,
    Questionnaire,
    SavedValue,
    SessionState,
    SessionStatus,
    TurnResult,
)
from tests.domain.turn.fakes import FakeCounselor, FakeInterpreter, a_output, a_value, make_ports

# B's fixed reply, streamed as two tokens, and the patient's utterance on every turn.
REPLY_TOKENS: Final = ("상담원이 ", "말합니다.")
REPLY: Final = "".join(REPLY_TOKENS)
UTTERANCE: Final = "환자가 말합니다."


@dataclass(frozen=True)
class Turn:
    """One patient turn: the item the engine should be asking, and A's output for the answer."""

    asked: str
    output: AOutput


# --- A's values ---------------------------------------------------------------------------


def answered(key: str, value: SavedValue) -> AValue:
    return a_value(key, value)


def corrected(key: str, value: SavedValue) -> AValue:
    return a_value(key, value, status="CORRECTION")


def conflicting(key: str, value: SavedValue) -> AValue:
    """A value that differs from the saved one; A does not save it until it is confirmed."""
    return a_value(key, value, save=False, status="CONFLICT")


def unsaved(key: str, status: str) -> AValue:
    """A field A found no value for (MISSING, UNKNOWN, REJECTED, ...)."""
    return a_value(key, None, save=False, status=status)


# --- A's outputs as turns -----------------------------------------------------------------


def next_turn(asked: str, *values: AValue) -> Turn:
    return Turn(asked, a_output(Action.NEXT, *values))


def correct_turn(asked: str, *values: AValue) -> Turn:
    return Turn(asked, a_output(Action.CORRECT, *values))


def targeted_turn(
    asked: str, action: Action, reason: str, targets: tuple[str, ...], *values: AValue
) -> Turn:
    """A REASK or CONFIRM: `targets` are the fields it asks about, `values` all A read."""
    return Turn(asked, a_output(action, *values, targets=targets, reason=reason))


def blank_turn(asked: str, action: Action, reason: str, status: str, *targets: str) -> Turn:
    """A HOLD or SKIP of `targets`, each with no value and `status`."""
    values = tuple(unsaved(key, status) for key in targets)
    return Turn(asked, a_output(action, *values, targets=targets, reason=reason))


def replacing(turns: Sequence[Turn], *replacements: Turn) -> list[Turn]:
    """`turns` with the turn asking each replacement's item swapped for the replacement.

    Raises ValueError when a replacement's item is asked by no turn, so a wrong ID is
    not dropped silently.
    """
    by_item = {turn.asked: turn for turn in replacements}
    unmatched = by_item.keys() - {turn.asked for turn in turns}
    if unmatched:
        raise ValueError(f"no turn asks {sorted(unmatched)}")
    return [by_item.get(turn.asked, turn) for turn in turns]


def scripted_saves(turns: Sequence[Turn]) -> dict[str, SavedValue]:
    """What the script asks to save: every value A marked `save`, a later one replacing an
    earlier one of the same field."""
    saved: dict[str, SavedValue] = {}
    for turn in turns:
        for value in turn.output.values:
            if value.save and value.value is not None:
                saved[value.key] = value.value
    return saved


# --- Sections of a plain walk of the national questionnaire -------------------------------


def history(questionnaire: Questionnaire, value: bool) -> list[Turn]:
    """Q1 and Q2: every disease item, each of its fields (from the data) answered `value`."""
    return [
        next_turn(item.id, *(answered(field.key, value) for field in item.fields))
        for item in questionnaire.items
        if item.id.startswith(("Q1.", "Q2."))
    ]


def hepatitis(code: str) -> Turn:
    return next_turn("Q3", answered("Q3.answer", code))


def smoker() -> list[Turn]:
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


def non_smoker() -> list[Turn]:
    return [
        next_turn("Q4", answered("Q4.answer", False)),
        next_turn("Q5", answered("Q5.answer", False)),
        next_turn("Q6", answered("Q6.answer", False)),
    ]


def drinker() -> list[Turn]:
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


def exerciser() -> list[Turn]:
    return [
        next_turn("Q8_1", answered("Q8_1.days", 3)),
        next_turn("Q8_2", answered("Q8_2.duration_minutes", 60)),
        next_turn("Q9_1", answered("Q9_1.days", 2)),
        next_turn("Q9_2", answered("Q9_2.duration_minutes", 30)),
        next_turn("Q10", answered("Q10.days", 2)),
    ]


def all_yes(questionnaire: Questionnaire) -> list[Turn]:
    """Every item applies and is answered with one NEXT: a smoker, drinker and exerciser
    with every disease, so the walk is the questionnaire order itself."""
    return [*history(questionnaire, True), hepatitis("yes"), *smoker(), *drinker(), *exerciser()]


# --- Walking a script ---------------------------------------------------------------------


@dataclass(frozen=True)
class Walk:
    """`asked` holds the item the engine asked before each turn it ran, then the item it
    asked after the script ran out if the session was still active. `turns` lines up with
    the script's turns; `start` is the first turn's result."""

    asked: tuple[str, ...]
    start: TurnResult
    turns: tuple[TurnResult, ...]

    @property
    def final(self) -> SessionState:
        return self.turns[-1].state if self.turns else self.start.state


async def walk(loaded: LoadedQuestionnaire, script: Sequence[Turn]) -> Walk:
    """Run the first turn and then the script through `run_turn`, until the script runs out
    or the session stops being active. A failed turn fails the walk: these fakes never fail."""
    questionnaire = loaded.questionnaire
    for turn in script:
        _check_keys(turn.output, questionnaire)
    interpreter = FakeInterpreter(
        *((turn.output, turn.output.model_dump_json()) for turn in script)
    )
    counselor = FakeCounselor(*[REPLY_TOKENS] * (len(script) + 1))
    ports = make_ports(loaded, interpreter, counselor)

    start = await run_turn(
        SessionState(
            questionnaire_url=questionnaire.url, questionnaire_version=questionnaire.version
        ),
        None,
        ports,
    )
    _check_succeeded(start, "the first turn")
    asked: list[str] = []
    results: list[TurnResult] = []
    state = start.state
    for position in range(len(script)):
        if state.status is not SessionStatus.ACTIVE:
            break
        asked.append(cast(str, state.current_item))
        result = await run_turn(state, UTTERANCE, ports)
        _check_succeeded(result, f"turn {position} (asked {asked[-1]})")
        results.append(result)
        state = result.state
    if state.status is SessionStatus.ACTIVE:
        asked.append(cast(str, state.current_item))
    return Walk(asked=tuple(asked), start=start, turns=tuple(results))


def _check_keys(output: AOutput, questionnaire: Questionnaire) -> None:
    """A's keys must be the questionnaire's own: a typo would test nothing."""
    for key in [value.key for value in output.values] + list(output.targets or ()):
        questionnaire.field(key)  # KeyError names the unknown key


def _check_succeeded(result: TurnResult, which: str) -> None:
    if result.failure is not None:
        raise AssertionError(f"{which} failed: {result.failure.kind}")
