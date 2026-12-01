"""FileSuggester: the optional suggestions.yaml beside a questionnaire, checked at load."""

import shutil
from pathlib import Path

import pytest

from openit.adapters.questionnaire.errors import QuestionnaireContractError
from openit.adapters.questionnaire.file_suggestions import SUGGESTIONS_FILE, FileSuggester
from openit.adapters.questionnaire.loader import load_questionnaire, read_questionnaire_dir
from openit.domain.ports import Suggester, SuggestionInput
from openit.domain.types import Questionnaire, SessionState

MINI = Path(__file__).parent / "fixtures" / "mini"
QUESTIONNAIRE: Questionnaire = load_questionnaire(read_questionnaire_dir(MINI)).questionnaire
URL, VERSION = QUESTIONNAIRE.url, QUESTIONNAIRE.version


def ask(item_id: str, url: str = URL, version: str = VERSION) -> SuggestionInput:
    return SuggestionInput(
        questionnaire_url=url,
        questionnaire_version=version,
        item_id=item_id,
        state=SessionState(questionnaire_url=url, questionnaire_version=version),
    )


def folder_with(tmp_path: Path, text: str | None) -> Path:
    """A copy of the mini questionnaire folder whose suggestions file holds `text`,
    or has none when `text` is None."""
    folder = tmp_path / "mini"
    shutil.copytree(MINI, folder)
    if text is None:
        (folder / SUGGESTIONS_FILE).unlink()
    else:
        (folder / SUGGESTIONS_FILE).write_text(text, encoding="utf-8")
    return folder


def mini_text() -> str:
    return (MINI / SUGGESTIONS_FILE).read_text(encoding="utf-8")


def changed(old: str, new: str) -> str:
    text = mini_text()
    assert text.count(old) == 1, old
    return text.replace(old, new)


def reject(tmp_path: Path, text: str) -> str:
    with pytest.raises(QuestionnaireContractError) as caught:
        FileSuggester.load(folder_with(tmp_path, text), QUESTIONNAIRE)
    message = str(caught.value)
    assert message.startswith(f"{SUGGESTIONS_FILE}: "), message
    return message


@pytest.mark.asyncio
async def test_is_a_suggester() -> None:
    suggester: Suggester = FileSuggester.load(MINI, QUESTIONNAIRE)
    assert await suggester.suggest(ask("Q4")) == ("네, 피우고 있어요", "아니요, 안 피워요")


@pytest.mark.asyncio
async def test_without_the_file_every_item_has_none(tmp_path: Path) -> None:
    suggester = FileSuggester.load(folder_with(tmp_path, None), QUESTIONNAIRE)
    for item in QUESTIONNAIRE.items:
        assert await suggester.suggest(ask(item.id)) == ()


@pytest.mark.asyncio
async def test_the_matching_item_gets_its_texts_in_order() -> None:
    suggester = FileSuggester.load(MINI, QUESTIONNAIRE)
    assert await suggester.suggest(ask("Q4_1")) == ("10년쯤 피웠어요", "3년 피웠어요")


@pytest.mark.asyncio
async def test_an_item_the_file_does_not_list_gets_none() -> None:
    suggester = FileSuggester.load(MINI, QUESTIONNAIRE)
    assert await suggester.suggest(ask("Q7_1")) == ()


@pytest.mark.parametrize(
    ("url", "version"),
    [(URL, "0.9.0"), ("https://openit.local/fhir/Questionnaire/other", VERSION)],
)
@pytest.mark.asyncio
async def test_another_questionnaire_or_version_gets_none(url: str, version: str) -> None:
    suggester = FileSuggester.load(MINI, QUESTIONNAIRE)
    assert await suggester.suggest(ask("Q4", url=url, version=version)) == ()


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("version: 1.0.0", "version: 2.0.0"),
        (
            "url: https://openit.local/fhir/Questionnaire/mini",
            "url: https://openit.local/fhir/Questionnaire/other",
        ),
    ],
)
def test_refuses_another_questionnaire(tmp_path: Path, old: str, new: str) -> None:
    message = reject(tmp_path, changed(old, new))
    assert "questionnaire" in message
    assert "문진표와 다르다" in message


def test_refuses_an_item_the_questionnaire_does_not_have(tmp_path: Path) -> None:
    message = reject(tmp_path, changed("  Q4_1:", "  Q9_9:"))
    assert "items.Q9_9" in message
    assert "문진표에 없는 문항이다" in message


def test_refuses_an_empty_list(tmp_path: Path) -> None:
    text = changed("  Q4_1:\n    - 10년쯤 피웠어요\n    - 3년 피웠어요\n", "  Q4_1: []\n")
    message = reject(tmp_path, text)
    assert "items.Q4_1" in message
    assert "문구가 없다" in message


@pytest.mark.parametrize("blank", ['""', '"   "'])
def test_refuses_an_empty_text(tmp_path: Path, blank: str) -> None:
    message = reject(tmp_path, changed("    - 3년 피웠어요", f"    - {blank}"))
    assert "items.Q4_1[1]" in message
    assert "비어 있다" in message


def test_refuses_unreadable_yaml(tmp_path: Path) -> None:
    message = reject(tmp_path, "items: [\n")
    assert "YAML을 읽을 수 없다" in message


def test_refuses_a_missing_or_unknown_key(tmp_path: Path) -> None:
    message = reject(tmp_path, changed("items:", "texts:"))
    assert "items" in message
    assert "texts" in message


def test_reports_every_problem_at_once(tmp_path: Path) -> None:
    text = changed("version: 1.0.0", "version: 2.0.0").replace("  Q4_1:", "  Q9_9:")
    message = reject(tmp_path, text)
    assert "문진표와 다르다" in message
    assert "items.Q9_9" in message
