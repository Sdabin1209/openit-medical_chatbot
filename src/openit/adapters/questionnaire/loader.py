"""Load the three questionnaire files, cross-check them, and hash the version."""

import hashlib
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml
from jinja2 import Template, TemplateError, meta, nodes
from pydantic import BaseModel, ValidationError

from openit.adapters.questionnaire.body import parse_body
from openit.adapters.questionnaire.errors import ContractProblem, QuestionnaireContractError
from openit.adapters.questionnaire.phrase_models import (
    Phrases,
    PhraseTables,
    QuestionnaireRef,
    key_matches,
)
from openit.adapters.questionnaire.rendering import (
    TEMPLATE_ITEM_ATTRIBUTES,
    UNBUILDABLE_ERRORS,
    TemplateRole,
    field_rule,
    make_environment,
    sample_points,
)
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
        self._compiled: dict[str, tuple[nodes.Template, Template] | TemplateError] = {}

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

    def compiled(self, text: str) -> tuple[nodes.Template, Template] | TemplateError:
        if text not in self._compiled:
            try:
                self._compiled[text] = (
                    self.environment.parse(text),
                    self.environment.from_string(text),
                )
            except TemplateError as error:
                self._compiled[text] = error
        return self._compiled[text]

    def check_template(
        self,
        location: str,
        text: str,
        item: Item,
        field: Field,
        role: TemplateRole,
        *,
        ask_text: bool = False,
    ) -> bool:
        """Check one template in the contexts `field` gives it in `role`; False and a
        problem if it fails.

        A static pass rejects names the contexts never offer and attribute names the
        sandbox or the context cannot serve, wherever they sit in the template, taken
        branch or not. Then the template renders over the role's sample grid.
        `ask_text` marks an ask phrase, which the runtime renders through its
        unbuildable-means-None path.
        """
        location = f"{location} ({field.key})"
        compiled = self.compiled(text)
        if isinstance(compiled, TemplateError):
            self.problem(location, f"틀을 컴파일할 수 없다: {compiled}")
            return False
        tree, template = compiled
        points = sample_points(field, item, self.questionnaire, self.phrases, self.tables, role)
        if not points:
            return True
        offered = set(self.environment.globals).union(*(point.context for point in points))
        unknown = meta.find_undeclared_variables(tree) - offered
        if unknown:
            self.problem(location, f"틀 문맥에 없는 이름을 쓴다: {', '.join(sorted(unknown))}")
            return False
        static = self.static_problems(tree, points[0].context)
        if static:
            self.problem(location, "; ".join(dict.fromkeys(static)))
            return False
        for point in points:
            try:
                template.render(point.context)
            except Exception as error:
                # An ask missing another field's value this turn is unbuildable at
                # runtime (None, Q64), not broken.
                if ask_text and not point.complete and isinstance(error, UNBUILDABLE_ERRORS):
                    continue
                self.problem(
                    location,
                    f"견본 값으로 그릴 수 없다({point.description}): "
                    f"{type(error).__name__}: {error}",
                )
                return False
        return True

    def static_problems(self, tree: nodes.Template, context: Mapping[str, Any]) -> list[str]:
        """Attribute, key, filter and test names the template cannot use."""
        problems: list[str] = []
        for node in tree.find_all((nodes.Getattr, nodes.Getitem)):
            assert isinstance(node, nodes.Getattr | nodes.Getitem)
            key = _constant_key(node)
            if key is None:
                continue
            base: nodes.Node = node.node
            if key.startswith("_"):
                problems.append(f"샌드박스가 막는 속성이다(보안): '{key}'")
            elif _is_name(base, "item") and key not in TEMPLATE_ITEM_ATTRIBUTES:
                names = ", ".join(sorted(TEMPLATE_ITEM_ATTRIBUTES))
                problems.append(f"item에는 {names}만 있다: '{key}'")
            elif (
                isinstance(base, nodes.Getattr | nodes.Getitem)
                and _is_name(base.node, "item")
                and _constant_key(base) == "vars"
                and key not in context["item"].vars
            ):
                problems.append(f"이 문항의 item.vars에 없는 이름이다: '{key}'")
            elif _is_name(base, "values") and key not in context["values"]:
                problems.append(f"이 문항의 values에 없는 칸이다: '{key}'")
        for node in tree.find_all(nodes.Filter):
            assert isinstance(node, nodes.Filter)
            if node.name not in self.environment.filters:
                problems.append(f"없는 필터다: '{node.name}'")
            elif node.name == "attr" and node.args:
                argument = node.args[0]
                if isinstance(argument, nodes.Const) and str(argument.value).startswith("_"):
                    problems.append(f"샌드박스가 막는 속성이다(보안): '{argument.value}'")
        for node in tree.find_all(nodes.Test):
            assert isinstance(node, nodes.Test)
            if node.name not in self.environment.tests:
                problems.append(f"없는 test다: '{node.name}'")
        return problems

    def check_templates(self) -> None:
        for pattern, rule in self.phrases.fields.items():
            base = f"fields['{pattern}']"
            texts = [
                (f"{base}.render", rule.render, TemplateRole.RENDER),
                (f"{base}.display", rule.display, TemplateRole.DISPLAY),
                *((f"{base}.ask['{k}']", v, TemplateRole.ASK) for k, v in rule.ask.items()),
            ]
            for item, field in self.matching_fields(pattern):
                for location, text, role in texts:
                    self.check_template(
                        location, text, item, field, role, ask_text=role is TemplateRole.ASK
                    )
        self.check_globals()
        for index, ask_set in enumerate(self.phrases.ask_sets):
            where = f"ask_sets[{index}]"
            for item, field in self.check_patterns(f"{where}.fields", ask_set.fields):
                self.check_template(
                    f"{where}.text", ask_set.text, item, field, TemplateRole.ASK, ask_text=True
                )
        for item_id, overrides in self.phrases.hold_overrides.items():
            for index, override in enumerate(overrides):
                where = f"hold_overrides.{item_id}[{index}]"
                hits = self.check_patterns(f"{where}.fields", override.fields)
                for item, field in hits:
                    if item.id != item_id:
                        self.problem(
                            f"{where}.fields",
                            f"칸 '{field.key}'은 {item_id} 문항에 속하지 않는다",
                        )
                    else:
                        self.check_template(
                            f"{where}.text", override.text, item, field, TemplateRole.HOLD
                        )
        for index, previous in enumerate(self.phrases.confirm_previous):
            compared: list[tuple[Item, Field]] = []
            for source, target in previous.source.items():
                if source.count("*") != target.count("*"):
                    self.problem(
                        f"confirm_previous[{index}]",
                        f"두 무늬의 '*' 개수가 다르다: {source} -> {target}",
                    )
                for pattern in (source, target):
                    if not self.matching_fields(pattern):
                        self.problem(f"confirm_previous[{index}]", f"맞는 칸이 없다: {pattern}")
                compared.extend(self.matching_fields(target))
            # The prefix goes before the phrase of a compared (target-pattern) field.
            self.check_each(
                f"confirm_previous[{index}].prefix", previous.prefix, compared, TemplateRole.RENDER
            )

    def check_patterns(self, location: str, patterns: tuple[str, ...]) -> list[tuple[Item, Field]]:
        hits: list[tuple[Item, Field]] = []
        for pattern in patterns:
            found = self.matching_fields(pattern)
            if not found:
                self.problem(location, f"맞는 칸이 없다: {pattern}")
            hits.extend(hit for hit in found if hit not in hits)
        return hits

    def check_each(
        self, location: str, text: str, hits: list[tuple[Item, Field]], *roles: TemplateRole
    ) -> None:
        """Check a template shared by many fields; report only the first failing one."""
        for item, field in hits:
            for role in roles:
                if not self.check_template(location, text, item, field, role):
                    return

    def check_globals(self) -> None:
        # join goes between any two phrases, ask phrases included; item_prefix before
        # any known phrase; approximate_suffix after a flagged field's phrase.
        flagged = [
            (item, field)
            for item, field in self.fields
            if (rule := field_rule(self.phrases, field.key)) is not None and rule.approximate_suffix
        ]
        self.check_each(
            "join", self.phrases.join, self.fields, TemplateRole.RENDER, TemplateRole.ASK
        )
        self.check_each("item_prefix", self.phrases.item_prefix, self.fields, TemplateRole.RENDER)
        self.check_each(
            "approximate_suffix", self.phrases.approximate_suffix, flagged, TemplateRole.RENDER
        )


def _constant_key(node: nodes.Getattr | nodes.Getitem) -> str | None:
    """The attribute name, or the constant string key, `node` reads; else None."""
    if isinstance(node, nodes.Getattr):
        return node.attr
    if isinstance(node.arg, nodes.Const) and isinstance(node.arg.value, str):
        return node.arg.value
    return None


def _is_name(node: nodes.Node, name: str) -> bool:
    return isinstance(node, nodes.Name) and node.name == name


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
        checker.check_templates()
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
