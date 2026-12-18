"""Types of variables, as far as they are known without running Dify."""

from __future__ import annotations

from dataclasses import dataclass

from ..models import NodeType
from ..node_outputs import UNKNOWN, node_outputs, normalize_type
from .workflow_graph import WorkflowGraph

_SYSTEM_TYPES = {"query": "string", "files": "array[file]", "dialogue_count": "number"}
_FILE_ATTRIBUTE_TYPES = {
    "name": "string", "size": "number", "type": "string", "extension": "string",
    "mime_type": "string", "transfer_method": "string", "url": "string",
}
# Declared types of these nodes are display hints that Dify does not enforce
_UNENFORCED_TYPES = frozenset({
    NodeType.VARIABLE_AGGREGATOR, NodeType.ITERATION, NodeType.LIST_OPERATOR, NodeType.AGENT,
})


@dataclass(frozen=True)
class VariableType:
    name: str
    is_enforced: bool = True  # False: the declared type may differ from the real value


def special_variable_names(graph: WorkflowGraph, prefix: str) -> dict[str, str] | None:
    """Return name -> type for ``env`` / ``conversation`` variables, None for other prefixes."""
    workflow = graph.dsl.workflow
    if prefix == "env":
        return {v.name: normalize_type(v.value_type) for v in workflow.environment_variables}
    if prefix == "conversation":
        return {
            str(v.get("name")): normalize_type(v.get("value_type"))
            for v in workflow.conversation_variables
        }
    return None


def resolve_type(graph: WorkflowGraph, selector: tuple[str, ...]) -> VariableType | None:
    """Return the type a selector points to, or None if it is not known."""
    if len(selector) < 2 or not all(isinstance(part, str) for part in selector):
        return None
    prefix, name, *attributes = selector
    node = graph.nodes.get(prefix)
    if node is not None:
        type_name = node_outputs(node).types.get(name, UNKNOWN)
    elif prefix == "sys":
        type_name = _SYSTEM_TYPES.get(name, UNKNOWN)
    else:
        type_name = (special_variable_names(graph, prefix) or {}).get(name, UNKNOWN)

    if attributes:
        is_file_attribute = type_name == "file" and len(attributes) == 1
        type_name = _FILE_ATTRIBUTE_TYPES.get(attributes[0], UNKNOWN) if is_file_attribute else UNKNOWN
    if type_name in (UNKNOWN, "any"):
        return None
    return VariableType(type_name, node is None or node.data.type not in _UNENFORCED_TYPES)
