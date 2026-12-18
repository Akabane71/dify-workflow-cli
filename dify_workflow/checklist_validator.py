"""Pre-publish checklist validator — mirrors Dify frontend use-checklist.ts.

Two validation layers:
1. Node configuration completeness (per-node checkValid)
2. Cross-node variable reference validation (value_selector → upstream node output)
"""

from __future__ import annotations

import re
from typing import Any

from .models import DifyDSL, Node, NodeType
from .node_outputs import NodeOutputs, node_outputs

# ── Error type ──────────────────────────────────────────────────────────

class ChecklistError:
    __slots__ = ("level", "message", "node_id", "node_title", "field")

    def __init__(
        self,
        level: str,
        message: str,
        node_id: str = "",
        node_title: str = "",
        field: str = "",
    ):
        self.level = level
        self.message = message
        self.node_id = node_id
        self.node_title = node_title
        self.field = field

    def __repr__(self) -> str:
        return f"ChecklistError({self.level!r}, {self.message!r}, node={self.node_id!r})"


# ── Helpers ─────────────────────────────────────────────────────────────

def _extras(node: Node) -> dict[str, Any]:
    return getattr(node.data, "__pydantic_extra__", None) or {}


def _get(node: Node, field: str, default: Any = None) -> Any:
    if hasattr(node.data, field):
        val = getattr(node.data, field)
        if val is not None:
            return val
    return _extras(node).get(field, default)


_SPECIAL_PREFIXES = frozenset({"sys", "env", "conversation", "rag"})

_TEMPLATE_VAR_RE = re.compile(r"\{\{#([^#]+)#\}\}")


def _extract_template_vars(text: str) -> list[list[str]]:
    """Extract variable references from Dify template syntax {{#node_id.var#}}.

    Single-element refs like {{#context#}} are LLM-internal template
    placeholders, not cross-node references — they are skipped.
    """
    result = []
    for m in _TEMPLATE_VAR_RE.finditer(text):
        parts = m.group(1).split(".")
        if len(parts) >= 2 and parts[0] not in _SPECIAL_PREFIXES:
            result.append(parts)
    return result


def _is_selector_empty(sel: Any) -> bool:
    return not sel or not isinstance(sel, list) or len(sel) == 0


# ── Node configuration checks — imported from checklist_checks.py ───────
# These imports happen AFTER shared helpers/classes are defined,
# so the circular import (checklist_checks importing from this file) is safe.

from .checklist_checks import _NODE_CHECKERS  # noqa: E402


# ── Variable reference extraction ───────────────────────────────────────

def _extract_used_vars(node: Node) -> list[list[str]]:
    """Extract all value_selector references used by a node."""
    t = node.data.type
    refs: list[list[str]] = []

    if t == NodeType.END:
        outputs = _get(node, "outputs", [])
        if isinstance(outputs, list):
            for out in outputs:
                vs = out.get("value_selector", []) if isinstance(out, dict) else getattr(out, "value_selector", [])
                if vs:
                    refs.append(list(vs))

    elif t == NodeType.ANSWER:
        answer = _get(node, "answer", "")
        if answer:
            refs.extend(_extract_template_vars(answer))

    elif t == NodeType.LLM:
        prompt = _get(node, "prompt_template")
        if isinstance(prompt, list):
            for p in prompt:
                text = p.get("text", "") if isinstance(p, dict) else getattr(p, "text", "")
                if text:
                    refs.extend(_extract_template_vars(text))
        elif isinstance(prompt, dict):
            text = prompt.get("text", "")
            if text:
                refs.extend(_extract_template_vars(text))
        ctx = _get(node, "context")
        if isinstance(ctx, dict) and ctx.get("variable_selector"):
            refs.append(list(ctx["variable_selector"]))

    elif t == NodeType.CODE:
        variables = _get(node, "variables", [])
        if isinstance(variables, list):
            for v in variables:
                vs = v.get("value_selector", []) if isinstance(v, dict) else getattr(v, "value_selector", [])
                if vs:
                    refs.append(list(vs))

    elif t == NodeType.TEMPLATE_TRANSFORM:
        variables = _get(node, "variables", [])
        if isinstance(variables, list):
            for v in variables:
                vs = v.get("value_selector", []) if isinstance(v, dict) else getattr(v, "value_selector", [])
                if vs:
                    refs.append(list(vs))

    elif t == NodeType.IF_ELSE:
        cases = node.data.cases or _get(node, "cases", [])
        if isinstance(cases, list):
            for case in cases:
                conditions = case.conditions if hasattr(case, "conditions") else (case.get("conditions", []) if isinstance(case, dict) else [])
                for cond in (conditions or []):
                    vs = cond.get("variable_selector", []) if isinstance(cond, dict) else getattr(cond, "variable_selector", [])
                    if vs:
                        refs.append(list(vs))

    elif t == NodeType.QUESTION_CLASSIFIER:
        qvs = _get(node, "query_variable_selector", [])
        if qvs:
            refs.append(list(qvs))
        instruction = _get(node, "instruction", "")
        if instruction:
            refs.extend(_extract_template_vars(instruction))

    elif t == NodeType.PARAMETER_EXTRACTOR:
        query = _get(node, "query", [])
        if query:
            refs.append(list(query))
        instruction = _get(node, "instruction", "")
        if instruction:
            refs.extend(_extract_template_vars(instruction))

    elif t == NodeType.KNOWLEDGE_RETRIEVAL:
        qvs = _get(node, "query_variable_selector", [])
        if qvs:
            refs.append(list(qvs))

    elif t == NodeType.HTTP_REQUEST:
        for field in ("url", "headers", "params"):
            text = _get(node, field, "")
            if text and isinstance(text, str):
                refs.extend(_extract_template_vars(text))
        body = _get(node, "body")
        if isinstance(body, dict):
            body_data = body.get("data", "")
            if isinstance(body_data, str) and body_data:
                refs.extend(_extract_template_vars(body_data))

    elif t == NodeType.ITERATION:
        it_sel = _get(node, "iterator_selector", [])
        if it_sel:
            refs.append(list(it_sel))

    elif t == NodeType.LOOP:
        conditions = _get(node, "break_conditions", [])
        if isinstance(conditions, list):
            for cond in conditions:
                vs = cond.get("variable_selector", []) if isinstance(cond, dict) else getattr(cond, "variable_selector", [])
                if vs:
                    refs.append(list(vs))

    elif t == NodeType.VARIABLE_ASSIGNER:
        refs.extend(_assigner_references(node))

    elif t == NodeType.LIST_OPERATOR:
        var = _get(node, "variable", [])
        if var:
            refs.append(list(var))

    elif t == NodeType.DOCUMENT_EXTRACTOR:
        vs = _get(node, "variable_selector", [])
        if vs:
            refs.append(list(vs))

    elif t == NodeType.HUMAN_INPUT:
        form = _get(node, "form_content", "")
        if form:
            refs.extend(_extract_template_vars(form))

    return [r for r in refs if r and len(r) >= 1]


def _assigner_references(node: Node) -> list[list[str]]:
    """Selectors written and read by a v1 (single variable) or v2 (``items``) assigner."""
    selectors = [_get(node, field) for field in ("assigned_variable_selector", "input_variable_selector")]
    variables = _get(node, "variables", [])
    if isinstance(variables, list):
        selectors.extend(variables)
    items = _get(node, "items", [])
    for item in items if isinstance(items, list) else []:
        if not isinstance(item, dict):
            continue
        selectors.append(item.get("variable_selector"))
        if item.get("input_type") == "variable":
            selectors.append(item.get("value"))
    return [selector for selector in selectors if isinstance(selector, list)]


# ── Variable reference validation ───────────────────────────────────────

def _check_references(nodes: list[Node], edges: list) -> list[ChecklistError]:
    """Referenced nodes must exist, run earlier, and provide the referenced output."""
    outputs = {node.id: node_outputs(node) for node in nodes}
    errors: list[ChecklistError] = []
    for node in nodes:
        references = [ref for ref in _extract_used_vars(node) if ref[0] not in _SPECIAL_PREFIXES]
        if not references:
            continue
        upstream = _get_upstream_nodes(node.id, nodes, edges)
        for reference in references:
            error = _check_reference(node, reference, outputs, upstream)
            if error:
                errors.append(error)
    return errors


def _check_reference(
    node: Node, reference: list[str], outputs: dict[str, NodeOutputs], upstream: set[str],
) -> ChecklistError | None:
    def issue(reason: str, level: str = "error") -> ChecklistError:
        return ChecklistError(level, f"Invalid variable: {reason}", node.id, node.data.title, "value_selector")

    source = reference[0]
    if source not in outputs:
        return issue(f"references non-existent node '{source}'")
    if source not in upstream:
        return issue(f"node '{source}' is not upstream of '{node.id}'")

    source_outputs = outputs[source]
    if len(reference) < 2 or reference[1] in source_outputs.types:
        return None
    if not source_outputs.is_open:
        return issue(f"node '{source}' has no output '{reference[1]}'")
    if not source_outputs.types:
        return None  # nothing is known about the outputs of this node
    return issue(
        f"node '{source}' has no standard output '{reference[1]}'. "
        f"Ignore this if the plugin declares it.", "warning",
    )


# ── Connectivity check (mirrors getValidTreeNodes) ──────────────────────

_START_NODE_TYPES = frozenset({
    NodeType.START,
    NodeType.TRIGGER_WEBHOOK,
    NodeType.TRIGGER_SCHEDULE,
    NodeType.TRIGGER_PLUGIN,
    NodeType.DATASOURCE,
})


def _get_reachable_nodes(nodes: list[Node], edges: list) -> set[str]:
    """BFS from all start-type nodes to find reachable node IDs.

    Mirrors the frontend ``getValidTreeNodes()`` in ``workflow.ts``.
    """
    node_by_id = {n.id: n for n in nodes}
    children_by_parent: dict[str, list[str]] = {}
    for node in nodes:
        parent_id = getattr(node, "parentId", None)
        if parent_id:
            children_by_parent.setdefault(parent_id, []).append(node.id)

    adjacency: dict[str, list[str]] = {n.id: [] for n in nodes}
    for edge in edges:
        src = edge.source
        if src in adjacency:
            adjacency[src].append(edge.target)

    start_ids = {n.id for n in nodes if n.data.type in _START_NODE_TYPES}
    visited: set[str] = set()
    queue = list(start_ids)

    while queue:
        current = queue.pop(0)
        if current in visited:
            continue
        visited.add(current)

        current_node = node_by_id.get(current)
        if current_node and current_node.data.type in {NodeType.ITERATION, NodeType.LOOP}:
            for child_id in children_by_parent.get(current, []):
                if child_id not in visited:
                    queue.append(child_id)

        for neighbor in adjacency.get(current, []):
            if neighbor not in visited:
                queue.append(neighbor)

    return visited


def _get_upstream_nodes(node_id: str, nodes: list[Node], edges: list) -> set[str]:
    """BFS backward from node_id to find all node IDs it may reference.

    Container children also see the container and everything upstream of it;
    a loop's break conditions see the loop's own variables and its children.
    """
    reverse_adj: dict[str, list[str]] = {n.id: [] for n in nodes}
    for edge in edges:
        tgt = edge.target
        if tgt in reverse_adj:
            reverse_adj[tgt].append(edge.source)
    for node in nodes:
        if node.parentId:
            reverse_adj[node.id].append(node.parentId)

    visited: set[str] = set()
    queue = list(reverse_adj.get(node_id, []))
    if any(n.id == node_id and n.data.type == NodeType.LOOP for n in nodes):
        queue += [node_id, *(n.id for n in nodes if n.parentId == node_id)]

    while queue:
        current = queue.pop(0)
        if current in visited:
            continue
        visited.add(current)
        for neighbor in reverse_adj.get(current, []):
            if neighbor not in visited:
                queue.append(neighbor)

    return visited


# ── Public API ──────────────────────────────────────────────────────────

def validate_checklist(dsl: DifyDSL) -> list[ChecklistError]:
    """Run pre-publish checklist validation on a workflow DSL.

    Returns a list of ChecklistError items mirroring Dify's frontend
    checklist validation panel. Three layers:
    1. Node configuration completeness (checkValid)
    2. Variable reference validity (upstream node + output exists)
    3. Connectivity (reachable from start node)
    """
    errors: list[ChecklistError] = []
    nodes = dsl.workflow.graph.nodes
    edges = dsl.workflow.graph.edges

    if not nodes:
        return errors

    # 1. Node configuration completeness
    for node in nodes:
        checker = _NODE_CHECKERS.get(node.data.type)
        if checker:
            errors.extend(checker(node))

    # 2. Variable reference validation
    errors.extend(_check_references(nodes, edges))

    # 3. Connectivity check — unconnected nodes
    reachable = _get_reachable_nodes(nodes, edges)
    for node in nodes:
        if node.data.type in _START_NODE_TYPES:
            continue  # Start nodes skip connectivity check
        if node.id not in reachable:
            errors.append(ChecklistError(
                "error",
                f"Node not connected: '{node.data.title}' is not reachable from start node",
                node.id, node.data.title, "",
            ))

    return errors
