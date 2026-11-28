import pytest
from pydantic import ValidationError

from openit.domain.questionnaire import (
    Choice,
    Field,
    Item,
    Questionnaire,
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
