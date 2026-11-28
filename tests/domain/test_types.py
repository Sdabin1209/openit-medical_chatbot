import pytest
from pydantic import ValidationError

from openit.domain.types import (
    COUNTED_FAILURES,
    Action,
    AOutput,
    Choice,
    FailureKind,
    Field,
    Item,
    Questionnaire,
    SessionState,
    SessionStatus,
    TurnFailure,
    ValueKind,
)


def make_questionnaire() -> Questionnaire:
    return Questionnaire(
        url="https://example.test/q",
        version="0.0.1",
        title="Tiny",
        items=(
            Item(
                id="Q1",
                prefix="1.",
                text="First?",
                section="A",
                fields=(
                    Field(
                        key="Q1.a",
                        kind=ValueKind.CHOICE,
                        text="pick",
                        choices=(Choice(code="y", display="Yes"), Choice(code="n", display="No")),
                    ),
                ),
            ),
            Item(
                id="Q2",
                prefix="2.",
                text="Second?",
                section="A",
                fields=(
                    Field(key="Q2.x", kind=ValueKind.INTEGER, text="count"),
                    Field(key="Q2.y", kind=ValueKind.BOOLEAN, text="flag"),
                ),
            ),
        ),
    )


def test_lookups() -> None:
    q = make_questionnaire()
    assert q.item("Q2").id == "Q2"
    assert q.field("Q2.x").kind is ValueKind.INTEGER
    assert q.item_of("Q2.x").id == "Q2"
    assert q.index("Q2") == 1


def test_unknown_ids_raise_key_error() -> None:
    q = make_questionnaire()
    with pytest.raises(KeyError):
        q.item("nope")
    with pytest.raises(KeyError):
        q.field("nope")
    with pytest.raises(KeyError):
        q.item_of("nope")
    with pytest.raises(KeyError):
        q.index("nope")


def test_frozen() -> None:
    q = make_questionnaire()
    with pytest.raises(ValidationError):
        q.title = "other"


# --- turn and session types ---


def test_counted_failures_exclude_no_response() -> None:
    assert FailureKind.NO_RESPONSE not in COUNTED_FAILURES
    assert frozenset(FailureKind) - {FailureKind.NO_RESPONSE} == COUNTED_FAILURES
    assert len(COUNTED_FAILURES) == 5


@pytest.mark.parametrize("kind", list(FailureKind))
def test_turn_failure_counted_property(kind: FailureKind) -> None:
    assert TurnFailure(kind=kind).counted is (kind is not FailureKind.NO_RESPONSE)


def test_session_state_defaults() -> None:
    state = SessionState(questionnaire_url="u", questionnaire_version="1.2.0")
    assert state.saved == {}
    assert state.blank_reasons == {}
    assert state.closed == frozenset()
    assert state.current_item is None
    assert state.last_reply is None
    assert state.reask_item is None
    assert state.reask_count == 0
    assert state.pending is None
    assert state.failure_streak == 0
    assert state.status is SessionStatus.ACTIVE
    with pytest.raises(ValidationError):
        state.failure_streak = 1


def test_a_output_ignores_nothing_it_receives() -> None:
    out = AOutput.model_validate(
        {
            "values": [
                {"key": "q1.a", "value": 3, "precision": "exact", "status": "ok", "save": True}
            ],
            "action": "NEXT",
            "reason": None,
            "targets": None,
            "note": None,
            "next_item": "q2",
        }
    )
    assert out.next_item == "q2"
    assert out.action is Action.NEXT
    assert out.values[0].value == 3
