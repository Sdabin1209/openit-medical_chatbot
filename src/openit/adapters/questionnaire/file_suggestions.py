"""The Suggester port over the optional `suggestions.yaml` of a questionnaire folder (Q102).

The file lists a few ready-made answers per item:

    questionnaire: {url: ..., version: ...}
    items:
      <item id>: [<text>, ...]

Without the file every item has none, which is how the feature is turned off. With it,
the file is checked once at load, and every problem is raised together, by name: a
questionnaire other than the folder's, an item the questionnaire does not have, an
empty list, or an empty text. A request for another questionnaire or version than the
file's gets none, so a session on an older version never sees another version's texts.
"""

from collections.abc import Mapping
from pathlib import Path
from typing import Final, Self

from pydantic import BaseModel, ConfigDict

from openit.adapters.questionnaire.errors import ContractProblem, QuestionnaireContractError
from openit.adapters.questionnaire.loader import parse_yaml
from openit.adapters.questionnaire.phrase_models import QuestionnaireRef
from openit.domain.ports import SuggestionInput
from openit.domain.types import Questionnaire

SUGGESTIONS_FILE: Final = "suggestions.yaml"


class _SuggestionsFile(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    questionnaire: QuestionnaireRef
    items: dict[str, tuple[str, ...]]


def _problems(data: _SuggestionsFile, questionnaire: Questionnaire) -> list[ContractProblem]:
    problems: list[ContractProblem] = []

    def problem(location: str, message: str) -> None:
        problems.append(ContractProblem(SUGGESTIONS_FILE, location, message))

    ref = data.questionnaire
    if (ref.url, ref.version) != (questionnaire.url, questionnaire.version):
        problem(
            "questionnaire",
            f"문진표와 다르다: {ref.url} {ref.version} != "
            f"{questionnaire.url} {questionnaire.version}",
        )
    known = {item.id for item in questionnaire.items}
    for item_id, texts in data.items.items():
        if item_id not in known:
            problem(f"items.{item_id}", "문진표에 없는 문항이다")
        if not texts:
            problem(f"items.{item_id}", "문구가 없다")
        for index, text in enumerate(texts):
            if not text.strip():
                problem(f"items.{item_id}[{index}]", "비어 있다")
    return problems


class FileSuggester:
    def __init__(self, url: str, version: str, items: Mapping[str, tuple[str, ...]]) -> None:
        self._questionnaire = (url, version)
        self._items = dict(items)

    @classmethod
    def load(cls, folder: Path, questionnaire: Questionnaire) -> Self:
        """The suggester of `folder`'s suggestions file, checked against `questionnaire`
        (the folder's own); raises QuestionnaireContractError naming every problem."""
        try:
            text = (folder / SUGGESTIONS_FILE).read_text(encoding="utf-8")
        except FileNotFoundError:
            return cls(questionnaire.url, questionnaire.version, {})
        problems: list[ContractProblem] = []
        data = parse_yaml(text, _SuggestionsFile, SUGGESTIONS_FILE, problems)
        if data is not None:
            problems.extend(_problems(data, questionnaire))
        if problems or data is None:
            raise QuestionnaireContractError(tuple(problems))
        return cls(questionnaire.url, questionnaire.version, data.items)

    async def suggest(self, request: SuggestionInput) -> tuple[str, ...]:
        if (request.questionnaire_url, request.questionnaire_version) != self._questionnaire:
            return ()
        return self._items.get(request.item_id, ())
