"""Parse the FHIR questionnaire body into domain types and check the body contract."""

import re
from decimal import Decimal
from typing import Any

from fhir.resources.R4B.questionnaire import Questionnaire as FhirQuestionnaire
from fhir.resources.R4B.questionnaire import QuestionnaireItem
from pydantic import ValidationError

from openit.adapters.questionnaire.errors import ContractProblem, QuestionnaireContractError
from openit.domain.types import (
    Choice,
    EnableBehavior,
    EnableCondition,
    Field,
    Item,
    Operator,
    Questionnaire,
    Section,
    SectionEntry,
    ValueKind,
)

_SEMVER = re.compile(
    r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)"
    r"(?:-[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?(?:\+[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?$"
)
_FIELD_TYPES = frozenset(kind.value for kind in ValueKind)
_ALLOWED_TYPES = _FIELD_TYPES | {"group", "display"}
_SECTION_PREFIX = "section."
_CODE_SYSTEM_PREFIX = "https://openit.local/fhir/CodeSystem/"
_NOTE_PREFIX = "note."
_NAME = r"[^.\[\]]+"


class _Walker:
    def __init__(self, file: str) -> None:
        self.file = file
        self.problems: list[ContractProblem] = []
        self.items: list[Item] = []
        self.sections: list[Section] = []
        self._link_ids: set[str] = set()
        # Parallel to items: the answer[x] element of each kept condition, in order.
        self._answer_types: list[tuple[str, ...]] = []

    def problem(self, location: str, message: str) -> None:
        self.problems.append(ContractProblem(self.file, location, message))

    def _register(self, node: QuestionnaireItem) -> None:
        if _link(node) in self._link_ids:
            self.problem(_link(node), "linkId가 중복되었다")
        self._link_ids.add(_link(node))

    def walk(self, roots: list[QuestionnaireItem]) -> None:
        for node in roots:
            self._register(node)
            if _type(node) not in _ALLOWED_TYPES:
                self.problem(_link(node), f"허용되지 않는 type이다: {_type(node)}")
            elif _type(node) != "group" or not _link(node).startswith(_SECTION_PREFIX):
                self.problem(
                    _link(node),
                    f"깊이 1은 linkId가 '{_SECTION_PREFIX}'로 시작하는 group(구역)이어야 한다",
                )
            else:
                if node.enableWhen:
                    self.problem(_link(node), "구역에는 enableWhen을 둘 수 없다")
                self._section(node)

    def _section(self, section: QuestionnaireItem) -> None:
        entries: list[SectionEntry] = []
        self.sections.append(Section(id=_link(section), title=section.text or "", entries=()))
        for node in section.item or []:
            self._register(node)
            if _type(node) not in _ALLOWED_TYPES:
                self.problem(_link(node), f"허용되지 않는 type이다: {_type(node)}")
            elif _type(node) == "display":
                if not _link(node).startswith(_NOTE_PREFIX):
                    self.problem(
                        _link(node),
                        f"안내 문장(display)의 linkId는 '{_NOTE_PREFIX}'로 시작해야 한다",
                    )
                if node.enableWhen:
                    self.problem(_link(node), "안내 문장에는 enableWhen을 둘 수 없다")
                entries.append(SectionEntry(note=node.text or ""))
                for child in node.item or []:
                    self._register(child)
                    self.problem(_link(child), "안내 문장(display) 아래에는 하위 항목을 둘 수 없다")
            elif _type(node) == "group":
                self._item(node, _link(section))
                entries.append(SectionEntry(item_id=_link(node)))
            else:
                self.problem(
                    _link(node),
                    f"깊이 2에는 칸({_type(node)})을 둘 수 없다. group(문항)이나 display만 둔다",
                )
            if _type(node) != "display" and _type(node) != "group" and node.enableWhen:
                self.problem(_link(node), "칸에는 enableWhen을 둘 수 없다")
        self.sections[-1] = self.sections[-1].model_copy(update={"entries": tuple(entries)})

    def _item(self, node: QuestionnaireItem, section_id: str) -> None:
        item_id = _link(node)
        fields: list[Field] = []
        if not node.prefix:
            self.problem(item_id, "문항에 prefix(양식 번호)가 없다")
        if not node.text:
            self.problem(item_id, "문항에 text가 없다")
        for child in node.item or []:
            self._register(child)
            if _type(child) not in _ALLOWED_TYPES:
                self.problem(_link(child), f"허용되지 않는 type이다: {_type(child)}")
            elif _type(child) == "display":
                self.problem(_link(child), "문항 아래에는 안내 문장(display)을 둘 수 없다")
            elif _type(child) == "group":
                self._subgroup(child, item_id, fields)
            else:
                self._field(child, rf"{re.escape(item_id)}\.{_NAME}", fields)
        if not fields:
            self.problem(item_id, "문항에 칸이 없다")
        conditions, behavior, answer_types = self._conditions(node)
        self._answer_types.append(answer_types)
        self.items.append(
            Item(
                id=item_id,
                prefix=node.prefix or "",
                text=node.text or "",
                section=section_id,
                fields=tuple(fields),
                conditions=conditions,
                behavior=behavior,
            )
        )

    def _subgroup(self, group: QuestionnaireItem, item_id: str, fields: list[Field]) -> None:
        pattern = rf"{re.escape(item_id)}\[{_NAME}\]"
        if not re.fullmatch(pattern, _link(group)):
            self.problem(_link(group), f"하위 묶음의 linkId는 '{item_id}[이름]' 꼴이어야 한다")
        if group.enableWhen:
            self.problem(_link(group), "하위 묶음에는 enableWhen을 둘 수 없다")
        if not group.item:
            self.problem(_link(group), "하위 묶음에 칸이 없다")
        for child in group.item or []:
            self._register(child)
            if _type(child) not in _ALLOWED_TYPES:
                self.problem(_link(child), f"허용되지 않는 type이다: {_type(child)}")
            elif _type(child) in ("group", "display"):
                self.problem(_link(child), f"하위 묶음 안에는 칸만 둘 수 있다({_type(child)})")
            else:
                self._field(child, rf"{re.escape(_link(group))}\.{_NAME}", fields, group=group)

    def _field(
        self,
        node: QuestionnaireItem,
        key_pattern: str,
        fields: list[Field],
        group: QuestionnaireItem | None = None,
    ) -> None:
        key = _link(node)
        if not re.fullmatch(key_pattern, key):
            self.problem(key, "칸 키의 접두가 감싼 문항(또는 하위 묶음)과 다르다")
        if node.enableWhen:
            self.problem(key, "칸에는 enableWhen을 둘 수 없다")
        if node.item:
            self.problem(key, "칸 아래에는 하위 항목을 둘 수 없다")
        if not node.text:
            self.problem(key, "칸에 text가 없다")
        kind = ValueKind(_type(node))
        choices: list[Choice] = []
        if kind is not ValueKind.CHOICE and node.answerOption:
            self.problem(key, "choice가 아닌 칸에 answerOption이 있다")
        if kind is ValueKind.CHOICE:
            if not node.answerOption:
                self.problem(key, "choice 칸에 answerOption이 없다")
            for option in node.answerOption or []:
                coding = option.valueCoding
                if coding is None or not coding.code:
                    self.problem(key, "선택지의 code가 비어 있다")
                    continue
                if coding.system != _CODE_SYSTEM_PREFIX + key:
                    self.problem(
                        key,
                        f"선택지 '{coding.code}'의 system은 '{_CODE_SYSTEM_PREFIX}{key}'여야 한다",
                    )
                if not coding.display:
                    self.problem(key, f"선택지 '{coding.code}'의 display가 비어 있다")
                choices.append(Choice(code=coding.code, display=coding.display or ""))
        fields.append(
            Field(
                key=key,
                kind=kind,
                text=node.text or "",
                choices=tuple(choices),
                group_id=_link(group) if group is not None else None,
                group_text=(group.text or "") if group is not None else None,
            )
        )

    def _conditions(
        self, node: QuestionnaireItem
    ) -> tuple[tuple[EnableCondition, ...], EnableBehavior, tuple[str, ...]]:
        conditions: list[EnableCondition] = []
        answer_types: list[str] = []
        for when in node.enableWhen or []:
            operator = _OPERATORS.get(when.operator or "")
            if operator is None:
                self.problem(
                    _link(node),
                    f"허용되지 않는 연산자다: {when.operator} ({_OPERATOR_LIST}만 쓴다)",
                )
                continue
            answer = _answer_value(when)
            if answer is None:
                self.problem(_link(node), f"enableWhen '{when.question}'에 비교할 값이 없다")
                continue
            answer_type, value = answer
            answer_types.append(answer_type)
            conditions.append(
                EnableCondition(field_key=when.question or "", operator=operator, value=value)
            )
        if len(node.enableWhen or []) >= 2 and not node.enableBehavior:
            self.problem(_link(node), "조건이 둘 이상인데 enableBehavior가 없다")
        behavior = (
            EnableBehavior(node.enableBehavior) if node.enableBehavior else EnableBehavior.ALL
        )
        return tuple(conditions), behavior, tuple(answer_types)

    def check_conditions(self) -> None:
        owner = {field.key: item.id for item in self.items for field in item.fields}
        fields = {field.key: field for item in self.items for field in item.fields}
        position = {item.id: index for index, item in enumerate(self.items)}
        for item, answer_types in zip(self.items, self._answer_types, strict=True):
            for condition, answer_type in zip(item.conditions, answer_types, strict=True):
                target = condition.field_key
                if target == item.id or owner.get(target) == item.id:
                    self.problem(item.id, f"자기 참조다: '{target}'")
                elif target not in owner:
                    self.problem(item.id, f"enableWhen 대상 칸이 없다: '{target}'")
                elif position[owner[target]] > position[item.id]:
                    self.problem(item.id, f"enableWhen 대상 '{target}'이 뒤에 있다")
                else:
                    self._check_condition_value(item.id, condition, answer_type, fields[target])

    def _check_condition_value(
        self, item_id: str, condition: EnableCondition, answer_type: str, target: Field
    ) -> None:
        """The compared value must be of the target field's kind (design §6)."""
        where = f"enableWhen '{target.key}'"
        if condition.operator is Operator.GT and target.kind not in _NUMERIC_KINDS:
            self.problem(item_id, f"{where}: '>'는 integer나 decimal 칸에만 쓴다({target.kind})")
            return
        allowed = _ANSWER_TYPES[target.kind]
        if answer_type not in allowed:
            self.problem(
                item_id,
                f"{where}: {target.kind} 칸에는 {'나 '.join(allowed)}만 비교한다({answer_type})",
            )
        elif target.kind is ValueKind.CHOICE and condition.value not in {
            choice.code for choice in target.choices
        }:
            self.problem(item_id, f"{where}: 선택지에 없는 code다: '{condition.value}'")


def _link(node: QuestionnaireItem) -> str:
    return node.linkId or ""


def _type(node: QuestionnaireItem) -> str:
    return node.type or ""


_OPERATORS = {operator.value: operator for operator in Operator}
_OPERATOR_LIST = ", ".join(f"'{operator}'" for operator in _OPERATORS)


_NUMERIC_KINDS = (ValueKind.INTEGER, ValueKind.DECIMAL)
# The enableWhen answer[x] elements each target kind accepts.
_ANSWER_TYPES: dict[ValueKind, tuple[str, ...]] = {
    ValueKind.BOOLEAN: ("answerBoolean",),
    ValueKind.INTEGER: ("answerInteger", "answerDecimal"),
    ValueKind.DECIMAL: ("answerInteger", "answerDecimal"),
    ValueKind.CHOICE: ("answerCoding",),
}


def _answer_value(when: Any) -> tuple[str, bool | int | float | str] | None:
    """The answer[x] element name and its value, or None when there is none."""
    for attribute in ("answerBoolean", "answerInteger", "answerDecimal", "answerString"):
        value = getattr(when, attribute, None)
        if value is not None:
            return attribute, float(value) if isinstance(value, Decimal) else value
    coding = getattr(when, "answerCoding", None)
    if coding is not None and coding.code:
        return "answerCoding", str(coding.code)
    return None


def parse_body(text: str, *, file: str = "questionnaire.json") -> Questionnaire:
    try:
        fhir = FhirQuestionnaire.model_validate_json(text)
    except ValidationError as error:
        raise QuestionnaireContractError(
            tuple(
                ContractProblem(
                    file, ".".join(str(part) for part in detail["loc"]) or "(root)", detail["msg"]
                )
                for detail in error.errors()
            )
        ) from error

    walker = _Walker(file)
    if fhir.status != "active":
        walker.problem("status", f"status는 'active'여야 한다: {fhir.status}")
    if not fhir.url:
        walker.problem("url", "url이 없다")
    if not fhir.version:
        walker.problem("version", "version이 없다")
    elif not _SEMVER.fullmatch(fhir.version):
        walker.problem("version", f"version이 SemVer가 아니다: {fhir.version}")
    walker.walk(fhir.item or [])
    walker.check_conditions()
    if walker.problems:
        raise QuestionnaireContractError(tuple(walker.problems))
    return Questionnaire(
        url=fhir.url or "",
        version=fhir.version or "",
        title=fhir.title or "",
        items=tuple(walker.items),
        sections=tuple(walker.sections),
    )
