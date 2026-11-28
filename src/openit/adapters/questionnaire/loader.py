"""Load the three questionnaire files, cross-check them, and hash the version."""

import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml
from jinja2 import TemplateError
from pydantic import BaseModel, ValidationError

from openit.adapters.questionnaire.body import parse_body
from openit.adapters.questionnaire.errors import ContractProblem, QuestionnaireContractError
from openit.adapters.questionnaire.phrase_models import (
    Phrases,
    PhraseTables,
    QuestionnaireRef,
    key_matches,
)
from openit.adapters.questionnaire.rendering import make_environment, sample_context
from openit.domain.questionnaire import Field, Item, Questionnaire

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
        self.environment = make_environment()
        self.problems: list[ContractProblem] = []
        self.fields = [(item, field) for item in questionnaire.items for field in item.fields]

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
                self.problem(
                    f"items.{item.id}", "문항의 topic, question, label이 없다", TABLES_FILE
                )
        for item_id in self.tables.items:
            if item_id not in known:
                self.problem(f"items.{item_id}", "본체에 없는 문항이다", TABLES_FILE)
        for source, targets in self.phrases.reference_items.items():
            for item_id in (source, *targets):
                if item_id not in known:
                    self.problem(f"reference_items.{source}", f"본체에 없는 문항: {item_id}")
        for pattern in self.phrases.item_vars:
            if not any(key_matches(pattern, item_id) for item_id in known):
                self.problem(f"item_vars['{pattern}']", "맞는 문항이 없다")
        for item_id in self.phrases.hold_overrides:
            if item_id not in known:
                self.problem(f"hold_overrides.{item_id}", "본체에 없는 문항이다")

    def matching_fields(self, pattern: str) -> list[tuple[Item, Field]]:
        return [(item, field) for item, field in self.fields if key_matches(pattern, field.key)]

    def check_field_patterns(self) -> None:
        for _item, field in self.fields:
            hits = [p for p in self.phrases.fields if key_matches(p, field.key)]
            if not hits:
                self.problem(f"fields[{field.key}]", "칸에 맞는 무늬가 없다")
            elif len(hits) > 1:
                self.problem(f"fields[{field.key}]", f"맞는 무늬가 둘 이상이다: {hits}")
        for pattern in self.phrases.fields:
            if not self.matching_fields(pattern):
                self.problem(f"fields['{pattern}']", "맞는 칸이 없다")

    def check_template(self, location: str, text: str, item: Item, field: Field) -> None:
        try:
            template = self.environment.from_string(text)
        except TemplateError as error:
            self.problem(location, f"틀을 컴파일할 수 없다: {error}")
            return
        # A paired field's template must also render when the partner is missing,
        # and both ways of `approximate` must render.
        for with_pair in (True, False):
            for approximate in (False, True):
                context = sample_context(
                    field,
                    item,
                    self.questionnaire,
                    self.phrases,
                    self.tables,
                    with_pair=with_pair,
                    approximate=approximate,
                )
                try:
                    template.render(context)
                except Exception as error:
                    suffix = "" if with_pair else " (짝 없이)"
                    suffix += " (approximate)" if approximate else ""
                    self.problem(
                        location,
                        f"견본 값으로 그릴 수 없다{suffix}: {type(error).__name__}: {error}",
                    )
                    return

    def check_templates(self) -> None:
        for pattern, rule in self.phrases.fields.items():
            hits = self.matching_fields(pattern)
            if not hits:
                continue
            for item, field in hits:
                base = f"fields['{pattern}']"
                texts = {f"{base}.render": rule.render, f"{base}.display": rule.display}
                texts.update({f"{base}.ask['{k}']": v for k, v in rule.ask.items()})
                for location, text in texts.items():
                    self.check_template(f"{location} ({field.key})", text, item, field)
        self.check_globals()
        for index, ask_set in enumerate(self.phrases.ask_sets):
            where = f"ask_sets[{index}]"
            hits = self.check_patterns(f"{where}.fields", ask_set.fields)
            if hits:
                self.check_template(f"{where}.text", ask_set.text, *hits[0])
        for item_id, overrides in self.phrases.hold_overrides.items():
            for index, override in enumerate(overrides):
                where = f"hold_overrides.{item_id}[{index}]"
                hits = self.check_patterns(f"{where}.fields", override.fields)
                if hits:
                    self.check_template(f"{where}.text", override.text, *hits[0])
        for index, previous in enumerate(self.phrases.confirm_previous):
            for source, target in previous.source.items():
                if source.count("*") != target.count("*"):
                    self.problem(
                        f"confirm_previous[{index}]",
                        f"두 무늬의 '*' 개수가 다르다: {source} -> {target}",
                    )
                for pattern in (source, target):
                    if not self.matching_fields(pattern):
                        self.problem(f"confirm_previous[{index}]", f"맞는 칸이 없다: {pattern}")
            if self.fields:
                self.check_template(
                    f"confirm_previous[{index}].prefix", previous.prefix, *self.fields[0]
                )

    def check_patterns(self, location: str, patterns: tuple[str, ...]) -> list[tuple[Item, Field]]:
        hits: list[tuple[Item, Field]] = []
        for pattern in patterns:
            found = self.matching_fields(pattern)
            if not found:
                self.problem(location, f"맞는 칸이 없다: {pattern}")
            hits.extend(found)
        return [hits[0]] if hits else []

    def check_globals(self) -> None:
        if not self.fields:
            return
        item, field = self.fields[0]
        for name in ("join", "item_prefix", "approximate_suffix"):
            self.check_template(name, getattr(self.phrases, name), item, field)


def load_questionnaire(files: QuestionnaireFiles) -> LoadedQuestionnaire:
    questionnaire = parse_body(files.questionnaire_json, file=BODY_FILE)

    problems: list[ContractProblem] = []
    phrases = _parse_yaml(files.phrases_yaml, Phrases, PHRASES_FILE, problems)
    tables = _parse_yaml(files.phrase_tables_yaml, PhraseTables, TABLES_FILE, problems)
    if phrases is not None and tables is not None:
        checker = _Checker(questionnaire, phrases, tables)
        checker.check_refs()
        checker.check_items()
        checker.check_field_patterns()
        checker.check_templates()
        problems.extend(checker.problems)
    if problems or phrases is None or tables is None:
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
