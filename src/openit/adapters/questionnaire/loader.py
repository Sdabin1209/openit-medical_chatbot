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
from openit.domain.questionnaire import Field, Questionnaire, ValueKind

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
        """The pattern's phrases have a value phrase for every value the field can take."""
        phrases = self.phrases.fields[pattern]
        where = f"fields['{pattern}']"
        match field.kind:
            case ValueKind.BOOLEAN:
                for name, text in (("true", phrases.true), ("false", phrases.false)):
                    if text is None:
                        self.problem(
                            f"{where}.{name} ({field.key})", f"boolean 칸에 {name} 문구가 없다"
                        )
            case ValueKind.CHOICE:
                missing = [c.code for c in field.choices if c.code not in phrases.choices]
                if missing:
                    self.problem(
                        f"{where}.choices ({field.key})",
                        f"선택지 문구가 없다: {', '.join(missing)}",
                    )
            case ValueKind.INTEGER | ValueKind.DECIMAL:
                if phrases.number is None:
                    self.problem(f"{where}.number ({field.key})", "숫자 칸에 number 문구가 없다")

    def check_placeholders(self) -> None:
        """Every phrase reads as a format string; only a number phrase has a slot, and
        it has exactly one `{value}`."""
        fixed: list[tuple[str, str, str]] = [
            (PHRASES_FILE, "join", self.phrases.join),
            (PHRASES_FILE, "approximate_marker", self.phrases.approximate_marker),
            *((PHRASES_FILE, f"questions.{k}", v) for k, v in self.phrases.questions.items()),
        ]
        for item_id, entry in self.tables.items.items():
            fixed.append((TABLES_FILE, f"items.{item_id}.topic", entry.topic))
            fixed.append((TABLES_FILE, f"items.{item_id}.label", entry.label))
        for pattern, phrases in self.phrases.fields.items():
            where = f"fields['{pattern}']"
            for name, text in (("true", phrases.true), ("false", phrases.false)):
                if text is not None:
                    fixed.append((PHRASES_FILE, f"{where}.{name}", text))
            fixed.extend(
                (PHRASES_FILE, f"{where}.choices.{k}", v) for k, v in phrases.choices.items()
            )
            fixed.append((PHRASES_FILE, f"{where}.ask", phrases.ask))
            fixed.extend(
                (PHRASES_FILE, f"{where}.ask_by_reason.{k}", v)
                for k, v in phrases.ask_by_reason.items()
            )
            if phrases.number is not None:
                self.check_slots(PHRASES_FILE, f"{where}.number", phrases.number, slots=1)
        for file, location, text in fixed:
            self.check_slots(file, location, text, slots=0)

    def check_slots(self, file: str, location: str, text: str, *, slots: int) -> None:
        try:
            parsed = list(Formatter().parse(text))
        except ValueError as error:
            self.problem(location, f"자리표를 읽을 수 없다: {error}", file)
            return
        found = 0
        for _literal, name, spec, conversion in parsed:
            if name is None:
                continue
            if name != VALUE_SLOT or spec or conversion is not None:
                written = "{" + name + (f"!{conversion}" if conversion else "")
                written += (f":{spec}" if spec else "") + "}"
                self.problem(location, f"자리표는 {{{VALUE_SLOT}}}만 쓸 수 있다: {written}", file)
                return
            found += 1
        if found != slots:
            if slots:
                message = f"number 문구에는 {{{VALUE_SLOT}}}가 하나 있어야 한다({found}개)"
            else:
                message = f"{{{VALUE_SLOT}}}는 number 문구에만 쓸 수 있다"
            self.problem(location, message, file)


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
