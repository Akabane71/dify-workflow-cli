"""Output variables of each node type, as far as the workflow file declares them."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .models import Node, NodeType, StartVariable
from .node_data_validator import _get_field

UNKNOWN = "unknown"

_TYPE_ALIASES = {
    "bool": "boolean", "select": "string", "secret": "string", "secret-input": "string",
    "integer": "number", "float": "number",
}
_START_INPUT_TYPES = {
    "number": "number", "checkbox": "boolean", "file": "file",
    "file-list": "array[file]", "json_object": "object",
}
_USAGE = {"usage": "object"}
_TOOL_OUTPUTS = {"text": "string", "files": "array[file]", "json": "array[object]"}
_FIXED_OUTPUTS: dict[NodeType, dict[str, str]] = {
    NodeType.LLM: {"text": "string", "reasoning_content": "string", **_USAGE},
    NodeType.KNOWLEDGE_RETRIEVAL: {"result": "array[object]"},
    NodeType.TEMPLATE_TRANSFORM: {"output": "string"},
    NodeType.QUESTION_CLASSIFIER: {"class_name": "string", **_USAGE},
    NodeType.HTTP_REQUEST: {
        "body": "string", "status_code": "number", "headers": "object", "files": "array[file]",
    },
    NodeType.TOOL: _TOOL_OUTPUTS,
    NodeType.AGENT: {**_TOOL_OUTPUTS, **_USAGE},
    NodeType.HUMAN_INPUT: {"__action_id": "string", "__rendered_content": "string"},
    NodeType.PARAMETER_EXTRACTOR: {"__is_success": "number", "__reason": "string", "__usage": "object"},
    NodeType.IF_ELSE: {},
    NodeType.VARIABLE_ASSIGNER: {"output": UNKNOWN},
    NodeType.END: {},
    NodeType.ANSWER: {},
}
# Plugins may add outputs that are only listed in the plugin itself
_OPEN_OUTPUT_TYPES = frozenset({NodeType.TOOL, NodeType.AGENT})


@dataclass
class NodeOutputs:
    types: dict[str, str] = field(default_factory=dict)
    is_open: bool = False  # True: the node may have outputs that are not listed


def normalize_type(type_name: Any) -> str:
    if not isinstance(type_name, str) or not type_name:
        return UNKNOWN
    lowered = type_name.lower()
    return _TYPE_ALIASES.get(lowered, lowered)


def node_outputs(node: Node) -> NodeOutputs:
    """Return the output variables of a node."""
    builder = _OUTPUT_BUILDERS.get(node.data.type)
    fixed = _FIXED_OUTPUTS.get(node.data.type)
    outputs = NodeOutputs(
        types={**(builder(node) if builder else {}), **(fixed or {})},
        is_open=node.data.type in _OPEN_OUTPUT_TYPES or (builder is None and fixed is None),
    )
    if _get_field(node, "error_strategy"):
        outputs.types.update({"error_message": "string", "error_type": "string"})
    return outputs


# ── Outputs that depend on the node configuration ───────────────────────

def _named_types(node: Node, field_name: str, name_key: str, type_key: str) -> dict[str, str]:
    items = _get_field(node, field_name, [])
    if not isinstance(items, list):
        return {}
    return {
        str(item[name_key]): normalize_type(item.get(type_key))
        for item in items if isinstance(item, dict) and item.get(name_key)
    }


def _start_outputs(node: Node) -> dict[str, str]:
    # Nodes built by the editor may hold plain dicts instead of StartVariable
    variables = [
        vars(variable) if isinstance(variable, StartVariable) else variable
        for variable in node.data.variables or []
    ]
    return {
        str(variable["variable"]): _START_INPUT_TYPES.get(variable.get("type"), "string")
        for variable in variables if isinstance(variable, dict) and variable.get("variable")
    }


def _llm_outputs(node: Node) -> dict[str, str]:
    return {"structured_output": "object"} if _get_field(node, "structured_output_enabled") else {}


def _code_outputs(node: Node) -> dict[str, str]:
    outputs = _get_field(node, "outputs")  # the editor stores them as an extra field
    if not isinstance(outputs, dict):
        return {}
    return {
        name: normalize_type(spec.get("type") if isinstance(spec, dict) else None)
        for name, spec in outputs.items()
    }


def _plugin_outputs(node: Node) -> dict[str, str]:
    """Outputs that the plugin declares, if the canvas stored its schema in the node."""
    schema = _get_field(node, "output_schema")
    properties = schema.get("properties") if isinstance(schema, dict) else None
    return dict.fromkeys(map(str, properties), UNKNOWN) if isinstance(properties, dict) else {}


def _aggregator_outputs(node: Node) -> dict[str, str]:
    settings = _get_field(node, "advanced_settings")
    if isinstance(settings, dict) and settings.get("group_enabled"):
        groups = settings.get("groups") or []
        return {str(g["group_name"]): "object" for g in groups if isinstance(g, dict) and g.get("group_name")}
    return {"output": normalize_type(_get_field(node, "output_type"))}


def _iteration_outputs(node: Node) -> dict[str, str]:
    return {
        "output": normalize_type(_get_field(node, "output_type")),
        "item": UNKNOWN,
        "index": "number",
    }


def _document_outputs(node: Node) -> dict[str, str]:
    return {"text": "array[string]" if _get_field(node, "is_array_file") else "string"}


def _list_operator_outputs(node: Node) -> dict[str, str]:
    item_type = normalize_type(_get_field(node, "item_var_type"))
    return {
        "result": normalize_type(_get_field(node, "var_type")),
        "first_record": item_type,
        "last_record": item_type,
    }


_OUTPUT_BUILDERS = {
    NodeType.START: _start_outputs,
    NodeType.LLM: _llm_outputs,
    NodeType.CODE: _code_outputs,
    NodeType.TOOL: _plugin_outputs,
    NodeType.AGENT: _plugin_outputs,
    NodeType.VARIABLE_AGGREGATOR: _aggregator_outputs,
    NodeType.ITERATION: _iteration_outputs,
    NodeType.DOCUMENT_EXTRACTOR: _document_outputs,
    NodeType.LIST_OPERATOR: _list_operator_outputs,
    NodeType.LOOP: lambda node: _named_types(node, "loop_variables", "label", "var_type"),
    NodeType.PARAMETER_EXTRACTOR: lambda node: _named_types(node, "parameters", "name", "type"),
    NodeType.HUMAN_INPUT: lambda node: dict.fromkeys(
        _named_types(node, "inputs", "output_variable_name", "type"), "string",
    ),
}
