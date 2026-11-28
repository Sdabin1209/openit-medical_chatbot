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
