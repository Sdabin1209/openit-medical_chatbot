"""The engine's model inputs against every training pair: shape only, never strings (Q80).

Each training sample is one turn, so a session snapshot is made from A's input (design
10.3): `current_item` is `question_id`, `saved` the ANSWERED values, `pending` the
MISSING and UNCLEAR fields with their status, `closed` every item before `question_id`
and `reask_count` 0. A's output goes through the engine's functions, and the B input
they build is compared with the training B input by key set, the kind of content under
each key (into nested objects such as `next`), `action`, `reason` and `next.type`. A
differing row must fall in one of the two categories design 10.3 allows; anything else
fails with counts and examples. The
A input the engine builds from the same snapshot is compared with the training A input
by key set, state key set and state entry form (`status` code, `value` kind); the one
allowed difference is a state key missing because the sample lacks the branch parent.

Run one split per invocation (global constraints), for example:
    OPENIT_DATASET_DIR=NoneCommit/openit-dataset1118 uv run pytest -m dataset \
        "tests/questionnaires/test_model_input_shape.py::test_b_input_shape_matches_training[train]"
"""

import json
import re
from collections import Counter, defaultdict
from collections.abc import Iterable, Iterator, Mapping
from pathlib import Path
from typing import Any, Final

import pytest

from openit.adapters.questionnaire import DataPhraseBook
from openit.adapters.questionnaire.loader import LoadedQuestionnaire
from openit.domain.enablement import enablement
from openit.domain.ports import PhraseBook, PhraseRenderError
from openit.domain.progress import first_open_item, values_to_save
from openit.domain.turn.apply_values import apply_values
from openit.domain.turn.counselor_input import (
    LIMIT_REASON,
    REVISIT_REASON,
    START_ACTION,
    build_b_input,
    build_revisit_input,
    build_start_input,
)
from openit.domain.turn.count_reasks import REASK_LIMIT_COUNT, count_reasks
from openit.domain.turn.interpreter_input import ANSWERED, build_a_input
from openit.domain.turn.next_item import choose_next_item
from openit.domain.types import (
    END_ITEM,
    Action,
    AOutput,
    AValue,
    Enablement,
    PendingReask,
    Questionnaire,
    SavedValue,
    SessionState,
    ValueKind,
)
from tests.domain.turn.fakes import load_national

SPLITS: Final = ("train", "val", "test")
# The snapshot cannot know the ask the previous turn sent; only its kind is compared.
PREVIOUS_ASK: Final = "(the previous turn's ask)"
# The keys a REDIRECT carries from the previous turn's CONFIRM, which a one-turn sample
# cannot rebuild (design 10.3 (a)).
CARRIED_KEYS: Final = frozenset({"ask", "previous", "current"})
# The item a B-only limit-skip row skipped, from its scenario ID.
_LIMIT_ID = re.compile(r"^c_(?P<item>.+?)_P\d+_limit_skip_")
# The statuses A gives the targets of a re-ask; the sample shows them with no value.
REASKED_STATUSES: Final = frozenset({"MISSING", "UNCLEAR"})
_ASKING_AGAIN: Final = frozenset({Action.REASK, Action.CONFIRM, Action.REDIRECT})
_EXAMPLES: Final = 5
# The outcomes each sweep reports, in this order, zero counts included.
B_CATEGORIES: Final = (
    "pair, same shape",
    "pair, category (a)",
    "pair, category (b)",
    "B only, START",
    "B only, LIMIT",
)
A_CATEGORIES: Final = ("same shape", "category: branch parent not in the sample")
_OUTSIDE: Final = "outside the categories"

Json = dict[str, Any]


@pytest.fixture(scope="module")
def loaded() -> LoadedQuestionnaire:
    return load_national()


# --- reading the training data ------------------------------------------------------


def _contents(line: str) -> tuple[str, list[Json]]:
    row = json.loads(line)
    return row["scenario_id"], row["messages"]


def _a_rows(root: Path, split: str) -> Iterator[tuple[str, Json, Json]]:
    """(scenario ID, input, output) of each A row, read one line at a time."""
    with (root / f"lora_a_{split}.jsonl").open(encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                scenario_id, messages = _contents(line)
                yield (
                    scenario_id,
                    json.loads(messages[1]["content"]),
                    json.loads(messages[2]["content"]),
                )


def _b_rows(root: Path, split: str) -> Iterator[tuple[str, Json]]:
    """(scenario ID, input) of each B row, read one line at a time."""
    with (root / f"lora_b_{split}.jsonl").open(encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                scenario_id, messages = _contents(line)
                yield scenario_id, json.loads(messages[1]["content"])


def _a_pairs(rows: Iterable[tuple[str, Json, Json]]) -> dict[str, tuple[Json, Json]]:
    """A's (input, output) by scenario ID; a scenario ID seen twice fails the test."""
    pairs: dict[str, tuple[Json, Json]] = {}
    for scenario_id, a_input, a_output in rows:
        assert scenario_id not in pairs, f"duplicate A scenario_id {scenario_id!r}"
        pairs[scenario_id] = (a_input, a_output)
    return pairs


# --- the engine on one training turn ------------------------------------------------


def _snapshot(a_input: Mapping[str, Any], questionnaire: Questionnaire) -> SessionState:
    """The session a one-turn sample stands for (design 10.3)."""
    item_id: str = a_input["question_id"]
    state: Mapping[str, Json] = a_input["state"]
    saved: dict[str, SavedValue] = {
        key: entry["value"] for key, entry in state.items() if entry["status"] == ANSWERED
    }
    reasked = {
        key: entry["status"] for key, entry in state.items() if entry["status"] in REASKED_STATUSES
    }
    pending = PendingReask(item_id=item_id, fields=reasked, ask=PREVIOUS_ASK) if reasked else None
    return SessionState(
        questionnaire_url=questionnaire.url,
        questionnaire_version=questionnaire.version,
        saved=saved,
        closed=frozenset(item.id for item in questionnaire.items[: questionnaire.index(item_id)]),
        current_item=item_id,
        last_reply=a_input["current_question"],
        reask_count=0,
        pending=pending,
    )


def _engine_turn(
    snapshot: SessionState,
    output: AOutput,
    utterance: str,
    book: PhraseBook,
    questionnaire: Questionnaire,
) -> tuple[dict[str, object] | None, str]:
    """B's input the engine builds for `output` on `snapshot`, and the next item (Q79).

    The B input is None when a limit skip reaches END and B is not called.
    """
    applied = apply_values(snapshot, output, questionnaire)
    counted, reask_item, limit_skip = count_reasks(applied, output, questionnaire)
    next_id = choose_next_item(counted, output, reask_item, limit_skip, questionnaire)
    if limit_skip and next_id == END_ITEM:
        return None, next_id
    b_input, _ = build_b_input(
        snapshot,
        output,
        values_to_save(output),
        next_id,
        limit_skip,
        reask_item if limit_skip else None,
        utterance,
        book,
        questionnaire,
    )
    return b_input, next_id


def _next_type(action: str, next_item: str) -> str:
    """`next.type` for an action that goes to `next_item` (design 6.6)."""
    if next_item == END_ITEM:
        return "END"
    return "SAME" if action in _ASKING_AGAIN else "NEXT"


# --- comparing shapes ---------------------------------------------------------------


def _kind(content: object) -> str:
    if isinstance(content, dict):
        return "object"
    if isinstance(content, str):
        return "empty string" if content == "" else "string"
    return type(content).__name__


def _shape_differences(
    ours: Mapping[str, object], training: Mapping[str, Any], path: str = ""
) -> set[str]:
    """Key set and content kinds, into nested objects (`next`); never string content."""
    found: set[str] = set()
    found.update(f"missing {path}{key}" for key in training.keys() - ours.keys())
    found.update(f"extra {path}{key}" for key in ours.keys() - training.keys())
    for key in ours.keys() & training.keys():
        mine, theirs = ours[key], training[key]
        if _kind(mine) != _kind(theirs):
            found.add(f"{path}{key}: {_kind(mine)} for {_kind(theirs)}")
        elif isinstance(mine, dict):
            found |= _shape_differences(mine, theirs, f"{path}{key}.")
    return found


def _differences(ours: Mapping[str, object], training: Mapping[str, Any]) -> frozenset[str]:
    """What differs between two B inputs: key sets and content kinds (nested objects
    included), and the values of action, reason and next.type."""
    found = _shape_differences(ours, training)
    for key in ("action", "reason"):
        if ours.get(key) != training.get(key):
            found.add(f"{key}: {ours.get(key)} for {training.get(key)}")
    ours_next, training_next = ours.get("next"), training.get("next")
    ours_type = ours_next.get("type") if isinstance(ours_next, dict) else None
    training_type = training_next.get("type") if isinstance(training_next, dict) else None
    if ours_type != training_type:
        found.add(f"next.type: {ours_type} for {training_type}")
    return frozenset(found)


def _category(
    differences: frozenset[str],
    training: Mapping[str, Any],
    a_output: Mapping[str, Any],
    snapshot: SessionState,
    engine_next: str,
) -> str | None:
    """The design 10.3 category that explains `differences`, or None.

    (a) A REDIRECT after a CONFIRM: the training B input has all of `ask`, `previous`
        and `current`, the snapshot has no pending re-ask for the item, and those three
        missing keys are the only differences. (b) Only `next.type` differs, the
        training type follows the training next_item and ours follows the Q79 rule (Q75).
    """
    action = training["action"]
    if (
        action == Action.REDIRECT
        and training.keys() >= CARRIED_KEYS
        and (snapshot.pending is None or snapshot.pending.item_id != engine_next)
        and differences == {f"missing {key}" for key in CARRIED_KEYS}
    ):
        return "a"
    by_training = _next_type(action, a_output["next_item"])
    by_q79 = _next_type(action, engine_next)
    # END's `next` is {"type": "END"} alone, so a split that reaches END on one side only
    # also differs in the keys of `next`: exactly question_id and text, which the other
    # side has beyond `type`, and in nothing else of it.
    form = {d for d in differences if d.startswith(("missing next.", "extra next."))}
    other_side_keys = {"question_id", "text"}
    if by_training == "END" and by_q79 != "END":
        expected_form = {f"extra next.{key}" for key in other_side_keys}
    elif by_q79 == "END" and by_training != "END":
        expected_form = {f"missing next.{key}" for key in other_side_keys}
    else:
        expected_form = set()
    if (
        differences - form == {f"next.type: {by_q79} for {by_training}"}
        and training["next"]["type"] == by_training
        and form == expected_form
    ):
        return "b"
    return None


class _Tally:
    """Row counts by outcome, and up to five examples of each kind of unexplained row."""

    def __init__(self, title: str, categories: Iterable[str]) -> None:
        self.title = title
        # Every category is reported, a zero count included.
        self.counts: Counter[str] = Counter({name: 0 for name in categories})
        self.outside: Counter[str] = Counter()
        self.examples: defaultdict[str, list[str]] = defaultdict(list)

    def add(self, outcome: str) -> None:
        self.counts[outcome] += 1

    def add_outside(self, kind: str, scenario_id: str) -> None:
        self.counts[_OUTSIDE] += 1
        self.outside[kind] += 1
        if len(self.examples[kind]) < _EXAMPLES:
            self.examples[kind].append(scenario_id)

    def report(self) -> str:
        counts = [(name, n) for name, n in self.counts.items() if name != _OUTSIDE]
        counts.append((_OUTSIDE, self.counts[_OUTSIDE]))
        lines = [self.title, *(f"  {name}: {n}" for name, n in counts)]
        for kind, count in sorted(self.outside.items()):
            lines.append(f"  outside the categories [{count}] {kind}")
            lines.extend(f"    {scenario_id}" for scenario_id in self.examples[kind])
        return "\n".join(lines)


def _show(capsys: pytest.CaptureFixture[str], tally: _Tally) -> None:
    with capsys.disabled():
        print("\n" + tally.report())


# --- the tests ----------------------------------------------------------------------


def _empty(questionnaire: Questionnaire) -> SessionState:
    return SessionState(
        questionnaire_url=questionnaire.url, questionnaire_version=questionnaire.version
    )


def _limit_skip(
    scenario_id: str, training: Mapping[str, Any], book: PhraseBook, questionnaire: Questionnaire
) -> tuple[dict[str, object] | None, str]:
    """The engine's limit-skip B input for the item a B-only LIMIT row skipped."""
    match = _LIMIT_ID.match(scenario_id)
    if match is None:
        raise ValueError(f"no skipped item in {scenario_id!r}")
    item = questionnaire.item(match["item"])
    snapshot = SessionState(
        questionnaire_url=questionnaire.url,
        questionnaire_version=questionnaire.version,
        closed=frozenset(entry.id for entry in questionnaire.items[: questionnaire.index(item.id)]),
        current_item=item.id,
        last_reply="(the previous turn's reply)",
        reask_item=item.id,
        reask_count=REASK_LIMIT_COUNT - 1,
    )
    key = item.fields[0].key
    output = AOutput(
        values=(AValue(key=key, value=None, precision="exact", status="MISSING", save=False),),
        action=Action.REASK,
        reason="MISSING",
        targets=(key,),
        next_item=item.id,
    )
    return _engine_turn(snapshot, output, training["user_utterance"], book, questionnaire)


@pytest.mark.dataset
@pytest.mark.parametrize("split", SPLITS)
def test_b_input_shape_matches_training(
    dataset_dir: Path,
    loaded: LoadedQuestionnaire,
    split: str,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Every B input the engine builds from a training A pair has the training B input's
    shape, except rows in design 10.3's categories (a) and (b). B-only rows (START and
    the limit skip) are checked against the engine's own form of them."""
    questionnaire = loaded.questionnaire
    book = DataPhraseBook(loaded)
    a_pairs = _a_pairs(_a_rows(dataset_dir, split))
    tally = _Tally(f"B input shape, {split}", B_CATEGORIES)

    for scenario_id, training in _b_rows(dataset_dir, split):
        action = training["action"]
        if scenario_id in a_pairs:
            a_input, a_output = a_pairs[scenario_id]
            snapshot = _snapshot(a_input, questionnaire)
            try:
                ours, engine_next = _engine_turn(
                    snapshot,
                    AOutput.model_validate(a_output),
                    a_input["user_utterance"],
                    book,
                    questionnaire,
                )
            except (PhraseRenderError, KeyError, ValueError) as error:
                tally.add_outside(f"{action}: {type(error).__name__} {error}", scenario_id)
                continue
            if ours is None:
                tally.add_outside(f"{action}: no B input", scenario_id)
                continue
            differences = _differences(ours, training)
            if not differences:
                tally.add("pair, same shape")
                continue
            category = _category(differences, training, a_output, snapshot, engine_next)
            if category is None:
                tally.add_outside(f"{action}: {'; '.join(sorted(differences))}", scenario_id)
            else:
                tally.add(f"pair, category ({category})")
        elif action == START_ACTION:
            start = build_start_input(first_open_item(_empty(questionnaire), questionnaire), book)
            differences = _differences(start, training)
            if differences:
                tally.add_outside(f"START: {'; '.join(sorted(differences))}", scenario_id)
            else:
                tally.add("B only, START")
        elif training.get("reason") == LIMIT_REASON:
            ours, _ = _limit_skip(scenario_id, training, book, questionnaire)
            differences = (
                _differences(ours, training) if ours is not None else frozenset({"no B input"})
            )
            if differences:
                tally.add_outside(f"LIMIT: {'; '.join(sorted(differences))}", scenario_id)
            else:
                tally.add("B only, LIMIT")
        else:
            tally.add_outside(f"{action}: B row without an A pair", scenario_id)

    _show(capsys, tally)
    assert tally.counts["pair, same shape"], tally.report()
    assert not tally.outside, tally.report()


def _a_shape(a_input: Mapping[str, Any]) -> tuple[frozenset[str], dict[str, tuple[Any, ...]]]:
    """A input's key set, and each state entry's key set, status code and value kind."""
    state: Mapping[str, Json] = a_input["state"]
    return frozenset(a_input), {
        key: (frozenset(entry), entry.get("status"), _kind(entry.get("value")))
        for key, entry in state.items()
    }


def _missing_state(
    keys: Iterable[str],
    training_state: Mapping[str, object],
    snapshot: SessionState,
    questionnaire: Questionnaire,
) -> tuple[list[str], list[str]]:
    """The training state keys ours lacks, by item, split into those of design 10.3's
    A-side category and the rest.

    The category: the key's item is PARENT_UNANSWERED in the snapshot and none of its
    enable-condition fields is in the training state. The sample does not show the
    branch parent, so the snapshot cannot apply the branch child (one-turn samples).
    """
    by_item: defaultdict[str, list[str]] = defaultdict(list)
    for key in keys:
        by_item[questionnaire.item_of(key).id].append(key)
    lacking_parent: list[str] = []
    other: list[str] = []
    for item_id, item_keys in sorted(by_item.items()):
        item = questionnaire.item(item_id)
        state = enablement(item, questionnaire, snapshot.saved)
        description = f"missing state of {item_id} ({state} in the snapshot): " + ", ".join(
            sorted(item_keys)
        )
        if state is Enablement.PARENT_UNANSWERED and not any(
            condition.field_key in training_state for condition in item.conditions
        ):
            lacking_parent.append(description)
        else:
            other.append(description)
    return lacking_parent, other


@pytest.mark.dataset
@pytest.mark.parametrize("split", SPLITS)
def test_a_input_shape_matches_training(
    dataset_dir: Path,
    loaded: LoadedQuestionnaire,
    split: str,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The A input the engine builds from each training row's snapshot has the training
    A input's key set, state key set and state entry forms (`status` code, `value`
    kind), except state keys missing because the sample lacks the branch parent."""
    questionnaire = loaded.questionnaire
    tally = _Tally(f"A input shape, {split}", A_CATEGORIES)

    for scenario_id, training, _ in _a_rows(dataset_dir, split):
        snapshot = _snapshot(training, questionnaire)
        ours = build_a_input(snapshot, training["user_utterance"], questionnaire)
        ours_keys, ours_state = _a_shape(ours.model_dump(mode="json"))
        training_keys, training_state = _a_shape(training)
        found: list[str] = []
        if ours_keys != training_keys:
            found.append(f"keys {sorted(ours_keys)} for {sorted(training_keys)}")
        lacking_parent, other_missing = _missing_state(
            training_state.keys() - ours_state.keys(), training_state, snapshot, questionnaire
        )
        found.extend(other_missing)
        found.extend(f"extra state {k}" for k in sorted(ours_state.keys() - training_state.keys()))
        found.extend(
            f"state {k}: {ours_state[k]} for {training_state[k]}"
            for k in sorted(ours_state.keys() & training_state.keys())
            if ours_state[k] != training_state[k]
        )
        if found:
            explained = "; ".join([*found, *lacking_parent])
            tally.add_outside(f"{training['question_id']}: {explained}", scenario_id)
        elif lacking_parent:
            tally.add("category: branch parent not in the sample")
        else:
            tally.add("same shape")

    _show(capsys, tally)
    assert tally.counts["same shape"], tally.report()
    assert not tally.outside, tally.report()


def _forms(rows: Iterable[Json]) -> list[Json]:
    """One row of each shape among `rows`: shapes compare by `_differences` alone."""
    forms: list[Json] = []
    for row in rows:
        if all(_differences(row, form) for form in forms):
            forms.append(row)
    return forms


def _any_value(kind: ValueKind, choices: tuple[str, ...]) -> SavedValue:
    """A saved value of the field's kind; its content does not matter for the shape."""
    values: dict[ValueKind, SavedValue] = {
        ValueKind.BOOLEAN: True,
        ValueKind.INTEGER: 2,
        ValueKind.DECIMAL: 2.0,
        ValueKind.CHOICE: choices[0] if choices else "",
    }
    return values[kind]


@pytest.mark.dataset
@pytest.mark.parametrize("split", SPLITS)
def test_revisit_input_shape_matches_training(
    dataset_dir: Path, loaded: LoadedQuestionnaire, split: str
) -> None:
    """Q97: the revisit input of every item, with all its fields saved and with none
    saved (a held or skipped item), has the shape of a trained REASK MISSING input,
    `next.type` SAME included (revisit spec item 1)."""
    questionnaire = loaded.questionnaire
    book = DataPhraseBook(loaded)
    trained = _forms(
        training
        for _, training in _b_rows(dataset_dir, split)
        if training["action"] == Action.REASK and training.get("reason") == REVISIT_REASON
    )
    assert trained

    unmatched: list[str] = []
    for item in questionnaire.items:
        all_saved = {
            field.key: _any_value(field.kind, tuple(choice.code for choice in field.choices))
            for field in item.fields
        }
        for saved in (all_saved, {}):
            ours = build_revisit_input(item.id, saved, book, questionnaire)
            if all(_differences(ours, form) for form in trained):
                unmatched.append(f"{item.id} ({len(saved)} saved): {ours}")
    assert not unmatched, "\n".join(unmatched)


# --- the comparison helpers themselves (model-free) ----------------------------------


def test_a_pairs_rejects_a_duplicate_scenario_id() -> None:
    rows: list[tuple[str, Json, Json]] = [("s1", {"n": 1}, {}), ("s2", {}, {}), ("s1", {}, {})]
    with pytest.raises(AssertionError, match="s1"):
        _a_pairs(rows)


def test_differences_compare_nested_keys_and_kinds_not_strings() -> None:
    training = {"action": "NEXT", "next": {"question_id": "Q1", "text": "words", "type": "NEXT"}}
    same_kinds = {"action": "NEXT", "next": {"question_id": "Q9", "text": "other", "type": "NEXT"}}
    assert _differences(same_kinds, training) == frozenset()

    other_shape = {"action": "NEXT", "next": {"question_id": "Q1", "text": "", "extra": 1}}
    assert _differences(other_shape, training) == {
        "missing next.type",
        "extra next.extra",
        "next.text: empty string for string",
        "next.type: None for NEXT",
    }


def test_tally_reports_every_category_with_zero_rows() -> None:
    tally = _Tally("title", ("first", "second"))
    tally.add("first")
    assert tally.report().splitlines() == [
        "title",
        "  first: 1",
        "  second: 0",
        "  outside the categories: 0",
    ]


def test_category_b_allows_the_end_form_of_next_only() -> None:
    """Training next_item END against a Q79 next item: `next` differs in type and in the
    keys END's form lacks, and in nothing else."""
    snapshot = SessionState(questionnaire_url="u", questionnaire_version="v")
    training = {"action": "NEXT", "next": {"type": "END"}}
    ours: dict[str, object] = {
        "action": "NEXT",
        "next": {"question_id": "Q5", "text": "words", "type": "NEXT"},
    }
    a_output = {"next_item": "END"}
    differences = _differences(ours, training)
    assert _category(differences, training, a_output, snapshot, "Q5") == "b"

    ours["known"] = "words"
    differences = _differences(ours, training)
    assert _category(differences, training, a_output, snapshot, "Q5") is None


def test_category_b_end_form_requires_exact_next_on_other_side() -> None:
    """The non-END side's `next` is exactly question_id, text and type: a stranger key
    there is not the END form, so the row is outside category (b)."""
    snapshot = SessionState(questionnaire_url="u", questionnaire_version="v")
    training = {"action": "NEXT", "next": {"type": "END"}}
    a_output = {"next_item": "END"}
    ours: dict[str, object] = {
        "action": "NEXT",
        "next": {"question_id": "Q5", "stranger": "words", "text": "words", "type": "NEXT"},
    }
    differences = _differences(ours, training)
    assert _category(differences, training, a_output, snapshot, "Q5") is None
