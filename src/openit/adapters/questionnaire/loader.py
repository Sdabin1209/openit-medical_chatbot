"""Load the three questionnaire files, cross-check them, and hash the version."""

import hashlib
from dataclasses import dataclass
from pathlib import Path
from string import Formatter
from typing import Any

import yaml
from pydantic import BaseModel, ValidationError

from openit.adapters.questionnaire.body import parse_body
from openit.adapters.questionnaire.errors import ContractProblem, QuestionnaireContractError
from openit.adapters.questionnaire.phrase_models import (
    VALUE_SLOT,
    Phrases,
    PhraseTables,
    QuestionnaireRef,
    key_matches,
)
from openit.domain.types import Field, Questionnaire, ValueKind

BODY_FILE = "questionnaire.json"
PHRASES_FILE = "phrases.yaml"
TABLES_FILE = "phrase-tables.yaml"


@dataclass(frozen=True)
class QuestionnaireFiles:
    questionnaire_json: str
    phrases_yaml: str
    phrase_tables_yaml: str


@dataclass(frozen=True)
class LoadedQuestionnaire:
    questionnaire: Questionnaire
    phrases: Phrases
    tables: PhraseTables
    content_hash: str


def read_questionnaire_dir(path: Path) -> QuestionnaireFiles:
    return QuestionnaireFiles(
        questionnaire_json=(path / BODY_FILE).read_text(encoding="utf-8"),
        phrases_yaml=(path / PHRASES_FILE).read_text(encoding="utf-8"),
        phrase_tables_yaml=(path / TABLES_FILE).read_text(encoding="utf-8"),
    )


def _content_hash(files: QuestionnaireFiles) -> str:
    # Order is by file name: phrase-tables.yaml, phrases.yaml, questionnaire.json.
    parts = (files.phrase_tables_yaml, files.phrases_yaml, files.questionnaire_json)
    return hashlib.sha256(b"\0".join(part.encode("utf-8") for part in parts)).hexdigest()


def _parse_yaml[M: BaseModel](
    text: str, model: type[M], file: str, problems: list[ContractProblem]
) -> M | None:
    try:
        data: Any = yaml.safe_load(text)
    except yaml.YAMLError as error:
        problems.append(ContractProblem(file, "(root)", f"YAML을 읽을 수 없다: {error}"))
        return None
    try:
        return model.model_validate(data)
    except ValidationError as error:
        problems.extend(
            ContractProblem(
                file, ".".join(str(part) for part in detail["loc"]) or "(root)", detail["msg"]
            )
            for detail in error.errors()
        )
        return None


class _Checker:
    def __init__(self, questionnaire: Questionnaire, phrases: Phrases, tables: PhraseTables):
        self.questionnaire = questionnaire
        self.phrases = phrases
        self.tables = tables
        self.problems: list[ContractProblem] = []
        self.fields = [field for item in questionnaire.items for field in item.fields]

    def problem(self, location: str, message: str, file: str = PHRASES_FILE) -> None:
        self.problems.append(ContractProblem(file, location, message))

    def check_refs(self) -> None:
        body = QuestionnaireRef(url=self.questionnaire.url, version=self.questionnaire.version)
        for file, ref in (
            (PHRASES_FILE, self.phrases.questionnaire),
            (TABLES_FILE, self.tables.questionnaire),
        ):
            if ref != body:
                self.problem(
                    "questionnaire",
                    f"본체와 다르다: {ref.url} {ref.version} != {body.url} {body.version}",
                    file,
                )

    def check_items(self) -> None:
        known = {item.id for item in self.questionnaire.items}
        for item in self.questionnaire.items:
            if item.id not in self.tables.items:
                self.problem(f"items.{item.id}", "문항의 topic, label이 없다", TABLES_FILE)
            if item.id not in self.phrases.questions:
                self.problem(f"questions.{item.id}", "문항의 question이 없다")
        for item_id in self.tables.items:
            if item_id not in known:
                self.problem(f"items.{item_id}", "본체에 없는 문항이다", TABLES_FILE)
        for item_id in self.phrases.questions:
            if item_id not in known:
                self.problem(f"questions.{item_id}", "본체에 없는 문항이다")
        for source, targets in self.phrases.reference_items.items():
            for item_id in (source, *targets):
                if item_id not in known:
                    self.problem(f"reference_items.{source}", f"본체에 없는 문항: {item_id}")
        for reason, pairs in self.phrases.compare_items.items():
            for target, compared in pairs.items():
                self.check_compare_pair(f"compare_items.{reason}", target, compared, known)

    def check_compare_pair(
        self, location: str, target: str, compared: str, known: set[str]
    ) -> None:
        """Both items exist, and the compared item has each of the target's fields
        under the same name (the key with the item part replaced)."""
        missing = [item_id for item_id in (target, compared) if item_id not in known]
        if missing:
            self.problem(location, f"본체에 없는 문항: {', '.join(missing)}")
            return
        compared_keys = {field.key for field in self.questionnaire.item(compared).fields}
        for field in self.questionnaire.item(target).fields:
            key = compared + field.key.removeprefix(target)
            if key not in compared_keys:
                self.problem(location, f"{field.key}와 견줄 칸 {key}이 {compared} 문항에 없다")

    def check_field_patterns(self) -> None:
        for field in self.fields:
            hits = [p for p in self.phrases.fields if key_matches(p, field.key)]
            if not hits:
                self.problem(f"fields[{field.key}]", "칸에 맞는 무늬가 없다")
            elif len(hits) > 1:
                self.problem(f"fields[{field.key}]", f"맞는 무늬가 둘 이상이다: {hits}")
            else:
                self.check_value_phrases(hits[0], field)
        for pattern in self.phrases.fields:
            if not any(key_matches(pattern, field.key) for field in self.fields):
                self.problem(f"fields['{pattern}']", "맞는 칸이 없다")

    def check_value_phrases(self, pattern: str, field: Field) -> None:
        """The pattern's phrases have a value phrase for every value the field can take,
        and none meant for another kind of field or for a code the field does not offer."""
        phrases = self.phrases.fields[pattern]
        where = f"fields['{pattern}']"
        numeric = field.kind in (ValueKind.INTEGER, ValueKind.DECIMAL)
        given = {
            "true": phrases.true is not None,
            "false": phrases.false is not None,
            "choices": bool(phrases.choices),
            "number": phrases.number is not None,
        }
        allowed = {
            "true": field.kind is ValueKind.BOOLEAN,
            "false": field.kind is ValueKind.BOOLEAN,
            "choices": field.kind is ValueKind.CHOICE,
            "number": numeric,
        }
        for name in given:
            if given[name] and not allowed[name]:
                self.problem(
                    f"{where}.{name} ({field.key})",
                    f"{field.kind} 칸에는 {name} 문구를 쓰지 않는다",
                )
            elif allowed[name] and name != "choices" and not given[name]:
                self.problem(
                    f"{where}.{name} ({field.key})", f"{field.kind} 칸에 {name} 문구가 없다"
                )
        if field.kind is ValueKind.CHOICE:
            offered = {c.code for c in field.choices}
            missing = [c.code for c in field.choices if c.code not in phrases.choices]
            if missing:
                self.problem(
                    f"{where}.choices ({field.key})", f"선택지 문구가 없다: {', '.join(missing)}"
                )
            unknown = [code for code in phrases.choices if code not in offered]
            if unknown:
                self.problem(
                    f"{where}.choices ({field.key})",
                    f"칸에 없는 선택지의 문구다: {', '.join(unknown)}",
                )

    def check_placeholders(self) -> None:
        """Value phrases read as format strings: a number phrase has exactly one
        `{value}`, a boolean or choice phrase none. Other text is used verbatim."""
        for pattern, phrases in self.phrases.fields.items():
            where = f"fields['{pattern}']"
            for name, text in (("true", phrases.true), ("false", phrases.false)):
                if text is not None:
                    self.check_slots(f"{where}.{name}", text, slots=0)
            for code, text in phrases.choices.items():
                self.check_slots(f"{where}.choices.{code}", text, slots=0)
            if phrases.number is not None:
                self.check_slots(f"{where}.number", phrases.number, slots=1)

    def check_verbatim(self) -> None:
        """Verbatim texts (topic, label, question, ask, ask_by_reason, join, marker, closing)
        are never formatted, so a `{value}` in one would reach the model unreplaced.
        Other braces are plain text. None may be empty."""
        texts: list[tuple[str, str, str]] = [
            (TABLES_FILE, f"items.{item_id}.{name}", text)
            for item_id, item in self.tables.items.items()
            for name, text in (("topic", item.topic), ("label", item.label))
        ]
        texts += [
            (PHRASES_FILE, "join", self.phrases.join),
            (PHRASES_FILE, "approximate_marker", self.phrases.approximate_marker),
            (PHRASES_FILE, "closing", self.phrases.closing),
        ]
        texts += [
            (PHRASES_FILE, f"questions.{item_id}", text)
            for item_id, text in self.phrases.questions.items()
        ]
        for pattern, phrases in self.phrases.fields.items():
            where = f"fields['{pattern}']"
            texts.append((PHRASES_FILE, f"{where}.ask", phrases.ask))
            texts += [
                (PHRASES_FILE, f"{where}.ask_by_reason.{reason}", text)
                for reason, text in phrases.ask_by_reason.items()
            ]
        slot = "{" + VALUE_SLOT + "}"
        for file, location, text in texts:
            if not text:
                self.problem(location, "비어 있다", file)
            elif slot in text:
                self.problem(location, f"{slot}는 number 문구에만 쓸 수 있다", file)

    def check_slots(self, location: str, text: str, *, slots: int) -> None:
        try:
            parsed = list(Formatter().parse(text))
        except ValueError as error:
            self.problem(location, f"자리표를 읽을 수 없다: {error}")
            return
        found = 0
        for _literal, name, spec, conversion in parsed:
            if name is None:
                continue
            if name != VALUE_SLOT or spec or conversion is not None:
                written = "{" + name + (f"!{conversion}" if conversion else "")
                written += (f":{spec}" if spec else "") + "}"
                self.problem(location, f"자리표는 {{{VALUE_SLOT}}}만 쓸 수 있다: {written}")
                return
            found += 1
        if found != slots:
            if slots:
                message = f"number 문구에는 {{{VALUE_SLOT}}}가 하나 있어야 한다({found}개)"
            else:
                message = f"{{{VALUE_SLOT}}}는 number 문구에만 쓸 수 있다"
            self.problem(location, message)


def load_questionnaire(files: QuestionnaireFiles) -> LoadedQuestionnaire:
    """Parse and check the three files; every problem found is raised together.

    The cross-checks between the files need a valid body and valid YAML, so they are
    skipped when any of those fails; the files' own problems are still all reported.
    """
    problems: list[ContractProblem] = []
    questionnaire: Questionnaire | None = None
    try:
        questionnaire = parse_body(files.questionnaire_json, file=BODY_FILE)
    except QuestionnaireContractError as error:
        problems.extend(error.problems)
    phrases = _parse_yaml(files.phrases_yaml, Phrases, PHRASES_FILE, problems)
    tables = _parse_yaml(files.phrase_tables_yaml, PhraseTables, TABLES_FILE, problems)
    if questionnaire is not None and phrases is not None and tables is not None:
        checker = _Checker(questionnaire, phrases, tables)
        checker.check_refs()
        checker.check_items()
        checker.check_field_patterns()
        checker.check_placeholders()
        checker.check_verbatim()
        problems.extend(checker.problems)
    if problems or questionnaire is None or phrases is None or tables is None:
        raise QuestionnaireContractError(tuple(problems))
    return LoadedQuestionnaire(
        _with_references(questionnaire, phrases), phrases, tables, _content_hash(files)
    )


def _with_references(questionnaire: Questionnaire, phrases: Phrases) -> Questionnaire:
    """The questionnaire with each item's reference items from phrases.yaml."""
    items = tuple(
        item.model_copy(update={"references": phrases.reference_items.get(item.id, ())})
        for item in questionnaire.items
    )
    return questionnaire.model_copy(update={"items": items})
