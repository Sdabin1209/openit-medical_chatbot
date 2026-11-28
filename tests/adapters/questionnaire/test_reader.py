"""The questionnaire reader reads stored content through the loader."""

from pathlib import Path

import pytest

from openit.adapters.questionnaire import load_questionnaire, read_questionnaire_dir
from openit.adapters.questionnaire.errors import QuestionnaireContractError
from openit.adapters.questionnaire.reader import DataQuestionnaireReader
from openit.domain.ports import QuestionnaireUnreadable
from openit.domain.types import QuestionnaireContent

DIRECTORY = Path(__file__).resolve().parents[3] / "questionnaires" / "national-health-screening"


def _content() -> QuestionnaireContent:
    files = read_questionnaire_dir(DIRECTORY)
    return QuestionnaireContent(
        questionnaire_json=files.questionnaire_json,
        phrases_yaml=files.phrases_yaml,
        phrase_tables_yaml=files.phrase_tables_yaml,
    )


def test_reader_reads_national_questionnaire() -> None:
    loaded = load_questionnaire(read_questionnaire_dir(DIRECTORY))

    read = DataQuestionnaireReader().read(_content())

    assert read.questionnaire == loaded.questionnaire
    assert read.content_hash == loaded.content_hash
    assert read.phrase_book.closing() == "문진이 모두 끝났습니다. 협조해 주셔서 감사합니다."


def test_reader_wraps_contract_errors() -> None:
    broken = _content().model_copy(update={"phrases_yaml": "questionnaire: ["})

    with pytest.raises(QuestionnaireUnreadable) as caught:
        DataQuestionnaireReader().read(broken)

    cause = caught.value.__cause__
    assert isinstance(cause, QuestionnaireContractError)
    assert str(caught.value) == str(cause)
    assert "phrases.yaml" in str(caught.value)
