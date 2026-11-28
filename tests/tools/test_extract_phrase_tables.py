import ast
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pytest
import yaml
from tools.extract_phrase_tables import Pair, extract, main, topic_item, write_tables

from openit.adapters.questionnaire.phrase_models import PhraseTables


def _a_in(question_id: str) -> dict[str, Any]:
    return {"question_id": question_id}


def _a_out(*targets: str, values: tuple[str, ...] = (), action: str = "NEXT") -> dict[str, Any]:
    return {
        "action": action,
        "targets": list(targets),
        "values": [{"key": key} for key in values],
    }


def _b_in(
    topic: str,
    next_id: str = "Q2",
    text: str = "next?",
    action: str = "NEXT",
    hold: str | None = None,
) -> dict[str, Any]:
    row: dict[str, Any] = {
        "action": action,
        "topic": topic,
        "next": {"question_id": next_id, "text": text, "type": "NEXT"},
    }
    if hold is not None:
        row["hold"] = hold
    return row


def _pair(
    question_id: str,
    topic: str,
    *,
    targets: tuple[str, ...] = (),
    action: str = "NEXT",
    hold: str | None = None,
    next_id: str = "Q2",
    text: str = "next?",
) -> Pair:
    return Pair(
        a_input=_a_in(question_id),
        a_output=_a_out(*targets, action=action),
        b_input=_b_in(topic, next_id, text, action, hold),
    )


@pytest.mark.parametrize(
    ("a_input", "a_output", "expected"),
    [
        (_a_in("Q3"), _a_out("Q4_1.status", values=("Q9.x",)), "Q4_1"),
        (_a_in("Q3"), _a_out(values=("Q7_1[soju].amount", "Q4.a")), "Q7_1"),
        (_a_in("Q3"), _a_out(), "Q3"),
        (_a_in("Q4"), _a_out("Q1.D03.diagnosed"), "Q1.D03"),
        (_a_in("Q4"), _a_out(values=("Q2.D05.family",)), "Q2.D05"),
        (_a_in("Q4"), _a_out("Q7_2[beer].amount"), "Q7_2"),
    ],
)
def test_topic_item_rule(
    a_input: Mapping[str, Any], a_output: Mapping[str, Any], expected: str
) -> None:
    assert topic_item(a_input, a_output) == expected


def _complete(item: str, topic: str, label: str, text: str = "ask") -> list[Pair]:
    """Rows that give `item` a topic, a question (via a self-pointing next) and a label."""
    fields = (f"{item}.a", f"{item}.b")
    return [
        _pair(item, topic, next_id=item, text=text),
        _pair(item, topic, targets=fields, action="HOLD", hold=label, next_id=item, text=text),
    ]


def test_topic_and_label_per_item() -> None:
    pairs = [
        _pair("Q3", "topic3", next_id="Q3", text="q3"),
        _pair("Q4_1", "topic4_1", next_id="Q4_1", text="q41"),
        # status-only target: not a label for the whole item
        _pair("Q4_1", "topic4_1", targets=("Q4_1.status",), action="HOLD", hold="partial"),
        _pair(
            "Q4_1",
            "topic4_1",
            targets=("Q4_1.status", "Q4_1.days"),
            action="HOLD",
            hold="whole 4_1",
        ),
        # a non-status single field also labels the whole item, but LIMIT wins
        _pair("Q3", "topic3", targets=("Q3.a",), action="SKIP", hold="from pair"),
    ]
    limit = {
        **_b_in("topic3", "Q4_1", "x", action="SKIP", hold="from limit"),
        "reason": "LIMIT_REACHED",
    }
    tables = extract(pairs, [limit])
    assert tables["Q3"].topic == "topic3"
    assert tables["Q3"].label == "from limit"
    assert tables["Q4_1"].topic == "topic4_1"
    assert tables["Q4_1"].label == "whole 4_1"


def test_conflicting_topic_raises() -> None:
    pairs = [*_complete("Q3", "one", "l"), _pair("Q3", "two")]
    with pytest.raises(ValueError, match="Q3"):
        extract(pairs, [])


def test_conflicting_label_raises() -> None:
    pairs = [
        *_complete("Q3", "t", "x"),
        _pair("Q3", "t", targets=("Q3.a", "Q3.b"), action="HOLD", hold="y"),
    ]
    with pytest.raises(ValueError, match="Q3"):
        extract(pairs, [])


def test_item_without_label_raises() -> None:
    with pytest.raises(ValueError, match="Q3"):
        extract([_pair("Q3", "t", next_id="Q3")], [])


def test_output_is_deterministic(tmp_path: Path) -> None:
    pairs = [*_complete("Q3", "한글 주제", "라벨"), *_complete("Q1.D01", "t1", "h1")]
    tables = extract(pairs, [])
    first, second = tmp_path / "a.yaml", tmp_path / "b.yaml"
    url, version = "https://example.test/Q", "1.0.0"
    write_tables(first, url, version, tables)
    write_tables(second, url, version, extract(pairs, []))
    assert first.read_bytes() == second.read_bytes()
    loaded = PhraseTables.model_validate(yaml.safe_load(first.read_text(encoding="utf-8")))
    assert loaded.questionnaire.url == url
    assert loaded.items["Q3"].label == "라벨"
    assert "한글 주제" in first.read_text(encoding="utf-8")


def test_tool_emits_topic_and_label_only(tmp_path: Path) -> None:
    # Correction design §9.3: the question is the form's sentence, written by hand
    # in phrases.yaml; the tool takes only topic and label from the training data.
    tables = extract(_complete("Q3", "t3", "l3"), [])
    out = tmp_path / "tables.yaml"
    write_tables(out, "https://example.test/Q", "1.0.0", tables)
    data = yaml.safe_load(out.read_text(encoding="utf-8"))
    assert data["items"] == {"Q3": {"label": "l3", "topic": "t3"}}


def test_tool_does_not_import_the_tests_package() -> None:
    source = Path(__file__).resolve().parents[2] / "tools" / "extract_phrase_tables.py"
    tree = ast.parse(source.read_text(encoding="utf-8"))
    imported = [
        name
        for node in ast.walk(tree)
        if isinstance(node, ast.Import | ast.ImportFrom)
        for name in (
            [alias.name for alias in node.names]
            if isinstance(node, ast.Import)
            else [node.module or ""]
        )
    ]
    assert not [name for name in imported if name.split(".")[0] == "tests"], imported
    assert "sys.path" not in source.read_text(encoding="utf-8")


@pytest.mark.parametrize("value", [None, ""])
def test_tool_needs_the_dataset_variable(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, value: str | None
) -> None:
    if value is None:
        monkeypatch.delenv("OPENIT_DATASET_DIR", raising=False)
    else:
        monkeypatch.setenv("OPENIT_DATASET_DIR", value)
    args = ["--out", str(tmp_path / "t.yaml"), "--url", "u", "--version", "1.0.0"]
    assert main(args) == 2
    assert not (tmp_path / "t.yaml").exists()


def test_tool_rejects_a_dataset_variable_that_is_not_a_directory(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("OPENIT_DATASET_DIR", str(tmp_path / "missing"))
    args = ["--out", str(tmp_path / "t.yaml"), "--url", "u", "--version", "1.0.0"]
    assert main(args) == 2
