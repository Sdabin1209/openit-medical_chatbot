"""Pure functions several turn modules share about the questionnaire's progress.

Like `enablement`, this is a shared pure-function module, not a node (correction
design §9.4; requirements §11): node modules never import each other.
"""

from openit.domain.enablement import enablement
from openit.domain.types import END_ITEM, AOutput, AValue, Enablement, Questionnaire, SessionState


def values_to_save(output: AOutput) -> tuple[AValue, ...]:
    """A's values marked `save` that hold a value; a null has nothing to save (design 10.6)."""
    return tuple(value for value in output.values if value.save and value.value is not None)


def first_open_item(state: SessionState, questionnaire: Questionnaire) -> str:
    """The first item in questionnaire order that applies (ENABLED) and is not closed, or END."""
    for item in questionnaire.items:
        if (
            item.id not in state.closed
            and enablement(item, questionnaire, state.saved) is Enablement.ENABLED
        ):
            return item.id
    return END_ITEM


def close_filled_items(state: SessionState, questionnaire: Questionnaire) -> SessionState:
    """`state` with every applicable (ENABLED) item whose fields are all saved closed (Q82).

    Items already closed stay closed; nothing is ever reopened here.
    """
    filled = frozenset(
        item.id
        for item in questionnaire.items
        if all(field.key in state.saved for field in item.fields)
        and enablement(item, questionnaire, state.saved) is Enablement.ENABLED
    )
    return state.model_copy(update={"closed": state.closed | filled})


def progress_counts(state: SessionState, questionnaire: Questionnaire) -> tuple[int, int]:
    """`(done, total)` for the progress bar: the items that apply now (ENABLED) and, of those,
    the closed ones. An item turned off leaves both counts, even if it was closed earlier."""
    applicable = [
        item.id
        for item in questionnaire.items
        if enablement(item, questionnaire, state.saved) is Enablement.ENABLED
    ]
    return sum(1 for item_id in applicable if item_id in state.closed), len(applicable)
