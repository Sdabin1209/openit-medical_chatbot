"""The questionnaire reader port over the file loader and the data-backed phrase book."""

from openit.adapters.questionnaire.errors import QuestionnaireContractError
from openit.adapters.questionnaire.loader import QuestionnaireFiles, load_questionnaire
from openit.adapters.questionnaire.phrase_book import DataPhraseBook
from openit.domain.ports import QuestionnaireUnreadable, ReadQuestionnaire
from openit.domain.types import QuestionnaireContent


class DataQuestionnaireReader:
    def read(self, content: QuestionnaireContent) -> ReadQuestionnaire:
        files = QuestionnaireFiles(
            questionnaire_json=content.questionnaire_json,
            phrases_yaml=content.phrases_yaml,
            phrase_tables_yaml=content.phrase_tables_yaml,
        )
        try:
            loaded = load_questionnaire(files)
        except QuestionnaireContractError as error:
            raise QuestionnaireUnreadable(str(error)) from error
        return ReadQuestionnaire(
            questionnaire=loaded.questionnaire,
            phrase_book=DataPhraseBook(loaded),
            content_hash=loaded.content_hash,
            page=loaded.page,
        )
