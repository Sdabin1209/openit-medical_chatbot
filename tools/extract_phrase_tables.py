"""Build phrase-tables.yaml (per-item topic, question and label) from the training data.

Reads only the train split, streaming both files. The dataset directory comes from
OPENIT_DATASET_DIR. Output is deterministic: sorted keys, UTF-8, same input -> same bytes.
"""

import argparse
import json
import os
import re
import sys
from collections import Counter, defaultdict
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

# Run as a script, sys.path starts at tools/; the repo root is needed for `tests.support`.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from tests.support.dataset import DATASET_ENV, resolve_dataset_dir

from openit.adapters.questionnaire.phrase_models import (
    ItemPhrases,
    PhraseTables,
    QuestionnaireRef,
)

END_ITEM = "END"
STATUS_FIELD = "status"
_BRACKETS = re.compile(r"\[[^\]]*\]")


@dataclass(frozen=True)
class Pair:
    """An A row and the B row that share a scenario_id."""

    a_input: Mapping[str, Any]
    a_output: Mapping[str, Any]
    b_input: Mapping[str, Any]


def _segments(key: str) -> list[str]:
    return _BRACKETS.sub("", key).split(".")


def _key_item(key: str) -> str:
    """Item of a field key: `item.field` or `item[kind].field`; Q1/Q2 items have two segments
    (`Q1.D01.field`)."""
    parts = _segments(key)
    return ".".join(parts[:2]) if len(parts) >= 3 else parts[0]


def topic_item(a_input: Mapping[str, Any], a_output: Mapping[str, Any]) -> str:
    """Item whose topic B speaks about: targets[0], else values[0], else question_id."""
    targets = a_output.get("targets") or []
    if targets:
        return _key_item(targets[0])
    values = a_output.get("values") or []
    if values:
        return _key_item(values[0]["key"])
    return str(a_input["question_id"])


def _only(item: str, what: str, found: set[str]) -> str:
    if len(found) != 1:
        raise ValueError(f"item {item}: expected exactly one {what}, found {sorted(found)}")
    return next(iter(found))


def extract(pairs: Iterable[Pair], b_only: Iterable[Mapping[str, Any]]) -> dict[str, ItemPhrases]:
    """Build the per-item phrases. `pairs` is consumed before `b_only` is iterated."""
    topics: defaultdict[str, set[str]] = defaultdict(set)
    questions: defaultdict[str, Counter[str]] = defaultdict(Counter)
    labels: defaultdict[str, set[str]] = defaultdict(set)
    limit_labels: defaultdict[str, set[str]] = defaultdict(set)
    topic_to_item: dict[str, str] = {}

    def count_question(b_input: Mapping[str, Any]) -> None:
        nxt = b_input["next"]
        question_id = nxt.get("question_id")  # END rows carry only {"type": "END"}
        if question_id is not None and question_id != END_ITEM:
            questions[question_id][nxt["text"]] += 1

    for pair in pairs:
        item = topic_item(pair.a_input, pair.a_output)
        topic = pair.b_input["topic"]
        topics[item].add(topic)
        topic_to_item[topic] = item
        count_question(pair.b_input)
        if pair.b_input["action"] in ("HOLD", "SKIP") and "hold" in pair.b_input:
            targets = [t for t in pair.a_output.get("targets") or [] if _key_item(t) == item]
            fields = {_segments(t)[-1] for t in targets}
            if len(targets) >= 2 or fields - {STATUS_FIELD}:
                labels[item].add(pair.b_input["hold"])

    for row in b_only:
        count_question(row)
        if row.get("reason") == "LIMIT_REACHED":
            topic = row["topic"]
            if topic not in topic_to_item:
                raise ValueError(f"LIMIT_REACHED row has a topic no paired row uses: {topic!r}")
            limit_labels[topic_to_item[topic]].add(row["hold"])

    result: dict[str, ItemPhrases] = {}
    for item in sorted(topics):
        if item not in questions:
            raise ValueError(f"item {item}: no next.text found")
        result[item] = ItemPhrases(
            topic=_only(item, "topic", topics[item]),
            question=min(questions[item].items(), key=lambda kv: (-kv[1], kv[0]))[0],
            label=_only(item, "label", limit_labels.get(item) or labels[item]),
        )
    return result


def write_tables(path: Path, url: str, version: str, items: Mapping[str, ItemPhrases]) -> None:
    tables = PhraseTables(
        questionnaire=QuestionnaireRef(url=url, version=version), items=dict(items)
    )
    text = yaml.safe_dump(
        tables.model_dump(), sort_keys=True, allow_unicode=True, default_flow_style=False
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))


def _read_rows(path: Path) -> Iterator[dict[str, Any]]:
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                row: dict[str, Any] = json.loads(line)
                yield row


def _load_a_rows(path: Path) -> dict[str, tuple[Mapping[str, Any], Mapping[str, Any]]]:
    """scenario_id -> (input, output), keeping only what pairing needs."""
    slim: dict[str, tuple[Mapping[str, Any], Mapping[str, Any]]] = {}
    for row in _read_rows(path):
        a_in = json.loads(row["messages"][1]["content"])
        a_out = json.loads(row["messages"][2]["content"])
        slim[row["scenario_id"]] = (
            {"question_id": a_in["question_id"]},
            {
                "action": a_out["action"],
                "targets": a_out.get("targets") or [],
                "values": [{"key": v["key"]} for v in a_out.get("values") or []],
            },
        )
    return slim


def build_from_dataset(root: Path) -> dict[str, ItemPhrases]:
    a_rows = _load_a_rows(root / "lora_a_train.jsonl")
    b_only: list[Mapping[str, Any]] = []

    def pairs() -> Iterator[Pair]:
        for row in _read_rows(root / "lora_b_train.jsonl"):
            b_input = json.loads(row["messages"][1]["content"])
            a_row = a_rows.get(row["scenario_id"])
            if a_row is None:
                b_only.append(b_input)
            else:
                yield Pair(a_input=a_row[0], a_output=a_row[1], b_input=b_input)

    return extract(pairs(), b_only)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--url", required=True)
    parser.add_argument("--version", required=True)
    args = parser.parse_args(argv)
    root = resolve_dataset_dir(os.environ)
    if root is None:
        print(f"{DATASET_ENV} is not set", file=sys.stderr)
        return 2
    items = build_from_dataset(root)
    write_tables(args.out, args.url, args.version, items)
    print(f"wrote {len(items)} items to {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
