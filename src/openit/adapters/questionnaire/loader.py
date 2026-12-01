"""Load the three questionnaire files, cross-check them, and hash the version."""

import hashlib
from dataclasses import dataclass
from itertools import pairwise
from pathlib import Path
from string import Formatter
from typing import Any

import yaml
from pydantic import BaseModel, ValidationError

from openit.adapters.questionnaire.body import parse_body
from openit.adapters.questionnaire.errors import ContractProblem, QuestionnaireContractError
from openit.adapters.questionnaire.phrase_models import (
    LABEL_SLOT,
    VALUE_SLOT,
    Phrases,
    PhraseTables,
    QuestionnaireRef,
    key_matches,
)
from openit.domain.types import BLANK_MARK, REASK_LIMIT, Field, PageWords, Questionnaire, ValueKind

BODY_FILE = "questionnaire.json"
PHRASES_FILE = "phrases.yaml"
TABLES_FILE = "phrase-tables.yaml"
_NUMERIC = (ValueKind.INTEGER, ValueKind.DECIMAL)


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
    page: PageWords | None = None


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


def parse_yaml[M: BaseModel](
    text: str, model: type[M], file: str, problems: list[ContractProblem]
) -> M | None:
    """The YAML text as `model`; None, with the problems added under `file`, when it
    does not parse or fit."""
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
        template = self.phrases.revisit_utterance
        label_slot = "{" + LABEL_SLOT + "}"
        if template.count(label_slot) != 1:
            self.problem(
                "revisit_utterance",
                f"{label_slot}가 하나 있어야 한다({template.count(label_slot)}개): {template}",
            )
        elif slot in template:
            self.problem("revisit_utterance", f"{slot}는 number 문구에만 쓸 수 있다")
        for file, location, text in texts:
            if not text:
                self.problem(location, "비어 있다", file)
            elif slot in text:
                self.problem(location, f"{slot}는 number 문구에만 쓸 수 있다", file)

    def check_page(self) -> None:
        """The page section: every word present, REASK_LIMIT among the blank reasons,
        field keys that exist, and `split` only where the blanks and units fit."""
        page = self.phrases.page
        if page is None:
            return
        texts = [
            ("page.boolean.true", page.boolean.true),
            ("page.boolean.false", page.boolean.false),
            ("page.not_applicable", page.not_applicable),
            ("page.parent_unanswered", page.parent_unanswered),
            *(
                (f"page.blank_reasons.{reason}", text)
                for reason, text in page.blank_reasons.items()
            ),
        ]
        for location, text in texts:
            if not text:
                self.problem(location, "비어 있다")
        if REASK_LIMIT not in page.blank_reasons:
            self.problem("page.blank_reasons", "REASK_LIMIT의 낱말이 없다")
        by_key = {field.key: field for field in self.fields}
        for key, words in page.fields.items():
            where = f"page.fields['{key}']"
            field = by_key.get(key)
            if field is None:
                self.problem(where, "칸 키가 아니다")
            elif words.split is not None:
                self.check_split(where, field, words.split)
        for field in self.fields:
            layout = page.fields.get(field.key)
            if (
                field.kind in _NUMERIC
                and field.text.count(BLANK_MARK) >= 2
                and (layout is None or layout.split is None)
            ):
                self.problem(
                    f"page.fields['{field.key}']",
                    f"칸 문구에 {BLANK_MARK}가 둘 이상이면 split이 있어야 한다",
                )

    def check_split(self, where: str, field: Field, split: tuple[int, ...]) -> None:
        if field.kind not in _NUMERIC:
            self.problem(where, f"split은 integer나 decimal 칸에만 쓴다({field.kind})")
            return
        blanks = field.text.count(BLANK_MARK)
        if len(split) < 2 or len(split) != blanks:
            self.problem(
                where,
                f"split 수({len(split)})는 칸 문구의 {BLANK_MARK} 수({blanks})와 같고 "
                "2 이상이어야 한다",
            )
        if any(unit < 1 for unit in split) or any(a <= b for a, b in pairwise(split)):
            self.problem(where, "split은 1 이상의 정수를 내림차순으로 적어야 한다")
        elif split and split[-1] != 1:
            self.problem(where, "split은 1로 끝나야 한다")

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
    phrases = parse_yaml(files.phrases_yaml, Phrases, PHRASES_FILE, problems)
    tables = parse_yaml(files.phrase_tables_yaml, PhraseTables, TABLES_FILE, problems)
    if questionnaire is not None and phrases is not None and tables is not None:
        checker = _Checker(questionnaire, phrases, tables)
        checker.check_refs()
        checker.check_items()
        checker.check_field_patterns()
        checker.check_placeholders()
        checker.check_verbatim()
        checker.check_page()
        problems.extend(checker.problems)
    if problems or questionnaire is None or phrases is None or tables is None:
        raise QuestionnaireContractError(tuple(problems))
    return LoadedQuestionnaire(
        _with_references(questionnaire, phrases),
        phrases,
        tables,
        _content_hash(files),
        _page_words(phrases),
    )


def _page_words(phrases: Phrases) -> PageWords | None:
    page = phrases.page
    if page is None:
        return None
    return PageWords(
        boolean_true=page.boolean.true,
        boolean_false=page.boolean.false,
        blank_reasons=dict(page.blank_reasons),
        not_applicable=page.not_applicable,
        parent_unanswered=page.parent_unanswered,
        split={key: words.split for key, words in page.fields.items() if words.split is not None},
        hidden_when_empty=frozenset(
            key for key, words in page.fields.items() if words.hidden_when_empty
        ),
    )


def _with_references(questionnaire: Questionnaire, phrases: Phrases) -> Questionnaire:
    """The questionnaire with each item's reference items from phrases.yaml."""
    items = tuple(
        item.model_copy(update={"references": phrases.reference_items.get(item.id, ())})
        for item in questionnaire.items
    )
    return questionnaire.model_copy(update={"items": items})
