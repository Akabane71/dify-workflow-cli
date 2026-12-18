"""Rule: variables used in tool parameters must exist and be available."""

from __future__ import annotations

from typing import Any

from ..checklist_validator import _get_upstream_nodes
from ..models import Node, NodeType
from ..node_data_validator import NodeDataError, _get_field
from ..node_outputs import node_outputs
from .variable_references import SPECIAL_PREFIXES, VariableReference, template_references
from .variable_types import special_variable_names
from .workflow_graph import WorkflowGraph

# Dify also fills in {{#...#}} for "constant" values, but only in tool_parameters
_TEMPLATE_INPUT_TYPES = {
    "tool_parameters": frozenset({"mixed", "constant"}),
    "tool_configurations": frozenset({"mixed"}),
}


def check_tool_references(graph: WorkflowGraph) -> list[NodeDataError]:
    issues: list[NodeDataError] = []
    for node in graph.nodes.values():
        if node.data.type != NodeType.TOOL:
            continue
        references = [
            reference for group in _TEMPLATE_INPUT_TYPES
            for reference in _parameter_references(node, group)
        ]
        if not references:
            continue
        upstream = _get_upstream_nodes(node.id, list(graph.nodes.values()), graph.edges)
        issues.extend(
            issue for reference in references
            if (issue := _check_reference(graph, node, reference, upstream))
        )
    return issues


def _parameter_references(node: Node, group: str) -> list[VariableReference]:
    parameters = _get_field(node, group, {})
    if not isinstance(parameters, dict):
        return []
    references: list[VariableReference] = []
    for name, tool_input in parameters.items():
        if not isinstance(tool_input, dict):
            continue
        input_type = str(tool_input.get("type"))
        value: Any = tool_input.get("value")
        field = f"{group}.{name}.value"
        if input_type == "variable" and isinstance(value, list) and value:
            references.append(VariableReference(tuple(str(part) for part in value), field))
        elif input_type in _TEMPLATE_INPUT_TYPES[group] and isinstance(value, str):
            references.extend(template_references(value, field))
    return references


def _check_reference(
    graph: WorkflowGraph, node: Node, reference: VariableReference, upstream: set[str],
) -> NodeDataError | None:
    def issue(reason: str, level: str = "error") -> NodeDataError:
        return NodeDataError(
            level, f"Tool parameter uses invalid variable '{reference.name}': {reason}",
            node.id, reference.field,
        )

    source = reference.source
    if len(reference.selector) < 2:
        return issue("expected [<node id>, <output name>]")
    output_name = reference.selector[1]

    if source in SPECIAL_PREFIXES:
        known_names = special_variable_names(graph, source)
        if known_names is None or output_name in known_names:
            return None
        return issue(f"no {source} variable named '{output_name}'. {_describe_names(known_names)}")
    if source not in graph.nodes:
        return issue(f"node '{source}' does not exist")
    if source not in upstream:
        return issue(f"node '{source}' does not run before '{node.id}'")

    outputs = node_outputs(graph.nodes[source])
    if output_name in outputs.types or output_name == "sys":
        return None
    if outputs.is_open:
        if not outputs.types:
            return None
        return issue(
            f"node '{source}' has no standard output '{output_name}'. {_describe_names(outputs.types)} "
            f"Ignore this if the plugin declares it.", "warning",
        )
    return issue(f"node '{source}' has no output '{output_name}'. {_describe_names(outputs.types)}")


def _describe_names(names: dict[str, str]) -> str:
    return f"Available: {', '.join(names)}." if names else "None are defined."
