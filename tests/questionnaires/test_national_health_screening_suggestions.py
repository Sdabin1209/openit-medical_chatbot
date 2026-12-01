"""The ready answers of the national health screening questionnaire (Q102).

The file is optional: deleting it turns the chips off, so these tests skip, naming
the reason, when it is absent. When present, it loads against the real questionnaire,
every item a patient answers has two or three texts, and no text is a vague answer or
a refusal (the policy of the 4.03 mockup). The form's own "모름" for Q3 is a normal
answer and stays.
"""

import json
from collections.abc import Iterator
from pathlib import Path

import pytest

from openit.adapters.questionnaire import load_questionnaire, read_questionnaire_dir
from openit.adapters.questionnaire.file_suggestions import SUGGESTIONS_FILE, FileSuggester
from openit.domain.ports import SuggestionInput
from openit.domain.types import Questionnaire, SessionState
from tests.support.dataset import DATASET_FILES

DIRECTORY = Path(__file__).resolve().parents[2] / "questionnaires" / "national-health-screening"
QUESTIONNAIRE: Questionnaire = load_questionnaire(read_questionnaire_dir(DIRECTORY)).questionnaire
NOT_NORMAL = ("말하고 싶지 않", "대답하기 싫", "글쎄", "가끔", "그때그때", "모르겠")

pytestmark = pytest.mark.skipif(
    not (DIRECTORY / SUGGESTIONS_FILE).exists(),
    reason=f"{SUGGESTIONS_FILE} is absent, so the questionnaire has no suggestions (Q102)",
)


def answered_items() -> list[str]:
    return [item.id for item in QUESTIONNAIRE.items if item.fields]


async def texts_of(item_id: str) -> tuple[str, ...]:
    suggester = FileSuggester.load(DIRECTORY, QUESTIONNAIRE)
    url, version = QUESTIONNAIRE.url, QUESTIONNAIRE.version
    return await suggester.suggest(
        SuggestionInput(
            questionnaire_url=url,
            questionnaire_version=version,
            item_id=item_id,
            state=SessionState(questionnaire_url=url, questionnaire_version=version),
        )
    )


def test_loads_against_the_real_questionnaire() -> None:
    FileSuggester.load(DIRECTORY, QUESTIONNAIRE)


def test_the_form_has_items_a_patient_answers() -> None:
    assert len(answered_items()) == 31


@pytest.mark.asyncio
@pytest.mark.parametrize("item_id", answered_items())
async def test_every_answered_item_has_two_or_three_texts(item_id: str) -> None:
    texts = await texts_of(item_id)
    assert 2 <= len(texts) <= 3, texts
    assert len(set(texts)) == len(texts), texts


@pytest.mark.asyncio
@pytest.mark.parametrize("item_id", answered_items())
async def test_no_vague_answer_or_refusal(item_id: str) -> None:
    for text in await texts_of(item_id):
        assert not [word for word in NOT_NORMAL if word in text], text


@pytest.mark.asyncio
async def test_the_forms_unknown_for_hepatitis_b_is_a_normal_answer() -> None:
    assert "확인한 적이 없어요" in await texts_of("Q3")


def _bare(text: str) -> str:
    """The text without spaces and punctuation, for comparing sentences."""
    return "".join(char for char in text if char.isalnum())


def _training_utterances(root: Path) -> Iterator[str]:
    """Every patient utterance in the training files, read one line at a time."""
    for name in DATASET_FILES:
        with (root / name).open(encoding="utf-8") as handle:
            for line in handle:
                if not line.strip():
                    continue
                for message in json.loads(line)["messages"]:
                    if message["role"] == "user":
                        utterance = json.loads(message["content"]).get("user_utterance")
                        if isinstance(utterance, str):
                            yield utterance


@pytest.mark.dataset
@pytest.mark.asyncio
async def test_no_text_is_a_training_sentence(dataset_dir: Path) -> None:
    """The texts are written for the service, not copied from the training data (Q80)."""
    texts = {_bare(text): text for item_id in answered_items() for text in await texts_of(item_id)}
    utterances = map(_bare, _training_utterances(dataset_dir))
    copied = {texts[bare] for bare in utterances if bare in texts}
    assert not copied, sorted(copied)


@pytest.mark.asyncio
@pytest.mark.parametrize("item_id", ["Q8_1", "Q9_1"])
async def test_the_activity_day_items_offer_no_zero_day_answer(item_id: str) -> None:
    # On the real model (2026-12-01), any "0 days" answer to Q8_1 also saved Q9_1 and Q10
    # as 0, which the patient never said. Those two items keep only answers with days.
    for text in await texts_of(item_id):
        assert not any(word in text for word in ("안 해요", "0일", "한 번도")), text
