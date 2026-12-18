"""Rule: the type of a variable must fit the way it is used."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

from ..models import Node, NodeType
from ..node_data_validator import NodeDataError, _get_field
from .variable_types import resolve_type
from .workflow_graph import WorkflowGraph

_ARRAYS = frozenset({
    "array", "array[string]", "array[number]", "array[boolean]", "array[object]", "array[file]", "array[any]",
})
_NUMBER_OR_BOOLEAN = frozenset({"number", "boolean"})
# Operators that fail at runtime for other types (graphon/utils/condition/processor.py)
_OPERATOR_TYPES: dict[str, frozenset[str]] = {
    "contains": _ARRAYS | {"string"},
    "not contains": _ARRAYS | {"string"},
    "start with": frozenset({"string"}),
    "end with": frozenset({"string"}),
    "is": frozenset({"string", "boolean"}),
    "is not": frozenset({"string", "boolean"}),
    "=": _NUMBER_OR_BOOLEAN,
    "≠": _NUMBER_OR_BOOLEAN,
    **dict.fromkeys((">", "<", "≥", "≤"), _NUMBER_OR_BOOLEAN),
}
_ANY_TYPE_OPERATORS = frozenset({
    "empty", "not empty", "in", "not in", "all of", "null", "not null", "exists", "not exists",
})
_OPERATOR_TYPOS = {">=": "≥", "<=": "≤", "!=": "≠", "<>": "≠", "==": "="}

_ASSIGNER_OPERATION_TYPES: dict[str, frozenset[str]] = {
    "set": frozenset({"string", "number", "boolean", "object"}),
    **dict.fromkeys(("+=", "-=", "*=", "/="), frozenset({"number"})),
    **dict.fromkeys(("append", "extend", "remove-first", "remove-last"), _ARRAYS),
}
# node type -> (selector field, accepted types)
_INPUT_TYPES: dict[NodeType, tuple[str, frozenset[str]]] = {
    NodeType.ITERATION: ("iterator_selector", _ARRAYS),
    NodeType.LIST_OPERATOR: ("variable", _ARRAYS - {"array[object]"}),
    NodeType.DOCUMENT_EXTRACTOR: ("variable_selector", frozenset({"file", "array[file]"})),
}


def check_variable_usage(graph: WorkflowGraph) -> list[NodeDataError]:
    issues: list[NodeDataError] = []
    for node in graph.nodes.values():
        for path, condition in _conditions(node):
            issues.extend(_check_condition(graph, node, path, condition))
        issues.extend(_check_node_input(graph, node))
        issues.extend(_check_assigner(graph, node))
    return issues


def _conditions(node: Node) -> Iterator[tuple[str, dict[str, Any]]]:
    """Yield (path, condition) for if-else cases and loop break conditions."""
    if node.data.type == NodeType.IF_ELSE:
        for case_index, case in enumerate(node.data.cases or []):
            for index, condition in enumerate(case.conditions):
                yield f"cases[{case_index}].conditions[{index}]", condition.model_dump()
    elif node.data.type == NodeType.LOOP:
        break_conditions = _get_field(node, "break_conditions", [])
        for index, condition in enumerate(break_conditions if isinstance(break_conditions, list) else []):
            if isinstance(condition, dict):
                yield f"break_conditions[{index}]", condition


def _check_condition(
    graph: WorkflowGraph, node: Node, path: str, condition: dict[str, Any],
) -> list[NodeDataError]:
    operator = condition.get("comparison_operator") or ""
    if not operator or not isinstance(operator, str):
        return []  # reported by the checklist
    if operator not in _OPERATOR_TYPES and operator not in _ANY_TYPE_OPERATORS:
        supported = ", ".join([*_OPERATOR_TYPES, *sorted(_ANY_TYPE_OPERATORS)])
        hint = f"Use '{_OPERATOR_TYPOS[operator]}'." if operator in _OPERATOR_TYPOS else f"Supported: {supported}."
        return [NodeDataError(
            "error", f"Dify does not support comparison operator '{operator}'. {hint}",
            node.id, f"{path}.comparison_operator",
        )]

    selector = condition.get("variable_selector")
    variable_type = resolve_type(graph, tuple(selector)) if isinstance(selector, list) else None
    if variable_type is None:
        return []
    if variable_type.name not in _OPERATOR_TYPES.get(operator, {variable_type.name}):
        usable = ", ".join(op for op, types in _OPERATOR_TYPES.items() if variable_type.name in types)
        return [NodeDataError(
            "error" if variable_type.is_enforced else "warning",
            f"Operator '{operator}' does not work on '{'.'.join(selector)}' of type {variable_type.name}. "
            f"Use one of: {f'{usable}, ' if usable else ''}empty, not empty.",
            node.id, f"{path}.comparison_operator",
        )]
    if variable_type.name == "number" and variable_type.is_enforced and operator in _OPERATOR_TYPES:
        return _check_number_value(node, path, condition.get("value"))
    return []


def _check_number_value(node: Node, path: str, value: Any) -> list[NodeDataError]:
    if not isinstance(value, str) or not value or "{{#" in value:
        return []
    try:
        float(value)
    except ValueError:
        return [NodeDataError(
            "error", f"Number is compared with '{value}', which is not a number.", node.id, f"{path}.value",
        )]
    return []


def _check_node_input(graph: WorkflowGraph, node: Node) -> list[NodeDataError]:
    if node.data.type not in _INPUT_TYPES:
        return []
    field, accepted = _INPUT_TYPES[node.data.type]
    return _check_accepted_type(
        graph, node, _get_field(node, field, []), accepted, field, f"{node.data.type.value} node input",
    )


def _check_assigner(graph: WorkflowGraph, node: Node) -> list[NodeDataError]:
    items = _get_field(node, "items", []) if node.data.type == NodeType.VARIABLE_ASSIGNER else []
    issues: list[NodeDataError] = []
    for index, item in enumerate(items if isinstance(items, list) else []):
        operation = item.get("operation") if isinstance(item, dict) else None
        if isinstance(operation, str) and operation in _ASSIGNER_OPERATION_TYPES:
            issues.extend(_check_accepted_type(
                graph, node, item.get("variable_selector"), _ASSIGNER_OPERATION_TYPES[operation],
                f"items[{index}].operation", f"operation '{operation}'",
            ))
    return issues


def _check_accepted_type(
    graph: WorkflowGraph, node: Node, selector: Any, accepted: frozenset[str], field: str, usage: str,
) -> list[NodeDataError]:
    variable_type = resolve_type(graph, tuple(selector)) if isinstance(selector, list) else None
    if variable_type is None or variable_type.name in accepted:
        return []
    return [NodeDataError(
        "error" if variable_type.is_enforced else "warning",
        f"'{'.'.join(selector)}' is of type {variable_type.name}, but {usage} needs "
        f"{' or '.join(sorted(accepted))}.",
        node.id, field,
    )]
