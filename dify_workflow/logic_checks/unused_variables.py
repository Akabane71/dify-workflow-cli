"""Rule: warn about start inputs and node outputs that nothing uses."""

from __future__ import annotations

import json
import re

from ..models import Node, NodeType
from ..node_data_validator import NodeDataError
from .variable_references import node_references
from .workflow_graph import WorkflowGraph

# These nodes only compute a value. Tools, HTTP requests etc. may be used for their
# side effects, and branch nodes for their routing.
_PURE_NODE_TYPES = frozenset({
    NodeType.LLM,
    NodeType.CODE,
    NodeType.TEMPLATE_TRANSFORM,
    NodeType.KNOWLEDGE_RETRIEVAL,
    NodeType.PARAMETER_EXTRACTOR,
    NodeType.VARIABLE_AGGREGATOR,
    NodeType.DOCUMENT_EXTRACTOR,
    NodeType.LIST_OPERATOR,
})


def check_unused_variables(graph: WorkflowGraph) -> list[NodeDataError]:
    used = {
        reference.selector[:2]
        for node in graph.nodes.values()
        for reference in node_references(node, graph.nodes)
        if reference.source != node.id
    }
    used_sources = {source for source, _ in used}

    issues: list[NodeDataError] = []
    for node in graph.nodes.values():
        if node.data.type == NodeType.START:
            issues.extend(_check_start_inputs(graph, node, used))
        elif node.data.type in _PURE_NODE_TYPES and node.id not in used_sources:
            issues.append(NodeDataError(
                "warning",
                f"No node uses the output of this {node.data.type.value} node, so its result is lost. "
                f"Reference it in a later node (e.g. end / answer) or remove the node.",
                node.id, "outputs",
            ))
    return issues


def _check_start_inputs(
    graph: WorkflowGraph, node: Node, used: set[tuple[str, ...]],
) -> list[NodeDataError]:
    # The opening statement and suggested questions refer to inputs as {{name}}
    features = json.dumps(graph.dsl.workflow.features.model_dump(), ensure_ascii=False, default=str)
    issues: list[NodeDataError] = []
    for index, variable in enumerate(node.data.variables or []):
        if isinstance(variable, list) or (node.id, variable.variable) in used:
            continue
        if re.search(r"\{\{\s*" + re.escape(variable.variable) + r"\s*\}\}", features):
            continue
        issues.append(NodeDataError(
            "warning",
            f"Input '{variable.variable}' is never used. Reference it as "
            f"{{{{#{node.id}.{variable.variable}#}}}} or remove it.",
            node.id, f"variables[{index}]",
        ))
    return issues
