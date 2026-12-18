"""Node data validator for tool nodes."""

from __future__ import annotations

from typing import Any

from .models import Node
from .node_data_validator import (
    NodeDataError,
    _get_field,
    _VALID_TOOL_INPUT_TYPES,
    _VALID_TOOL_PROVIDER_TYPES,
)


def _validate_tool(node: Node) -> list[NodeDataError]:
    errors: list[NodeDataError] = []
    for field in ("provider_id", "tool_name"):
        if not _get_field(node, field):
            errors.append(NodeDataError("warning", f"Tool node missing '{field}'", node.id, field))

    # provider_type validation (graphon ToolProviderType enum)
    provider_type = node.data.provider_type
    if provider_type and provider_type not in _VALID_TOOL_PROVIDER_TYPES:
        errors.append(NodeDataError(
            "error",
            f"Tool node invalid provider_type: {provider_type!r} "
            f"(valid: {', '.join(sorted(_VALID_TOOL_PROVIDER_TYPES))})",
            node.id, "provider_type",
        ))

    errors.extend(_validate_configurations(node))
    for name, tool_input in (node.data.tool_parameters or {}).items():
        if isinstance(tool_input, dict):
            errors.extend(_validate_input(node, "parameter", name, f"tool_parameters.{name}", tool_input))
    return errors


def _validate_configurations(node: Node) -> list[NodeDataError]:
    """Settings are ``{type, value}`` since tool_node_version 2, and plain scalars before that."""
    configurations = _get_field(node, "tool_configurations")
    if configurations is None:
        return []
    if not isinstance(configurations, dict):
        return [NodeDataError(
            "error", "Tool node tool_configurations must be a dict", node.id, "tool_configurations",
        )]

    errors: list[NodeDataError] = []
    for name, setting in configurations.items():
        path = f"tool_configurations.{name}"
        if isinstance(setting, dict) and "type" in setting and "value" in setting:
            errors.extend(_validate_input(node, "configuration", name, path, setting))
        elif setting is not None and not isinstance(setting, (str, int, float, bool)):
            errors.append(NodeDataError(
                "error",
                f"Tool node tool_configurations['{name}'] must be a scalar (str/int/float/bool) "
                f"or {{type, value}}",
                node.id, path,
            ))
    return errors


def _validate_input(
    node: Node, kind: str, name: str, path: str, tool_input: dict[str, Any],
) -> list[NodeDataError]:
    """Cross-check type and value (graphon ToolNodeData.ToolInput)."""
    input_type, value = tool_input.get("type"), tool_input.get("value")
    if not input_type:
        return []
    label = f"Tool node {kind} '{name}'"
    if input_type not in _VALID_TOOL_INPUT_TYPES:
        return [NodeDataError(
            "error",
            f"{label} invalid type: {input_type!r} (must be 'mixed', 'variable', or 'constant')",
            node.id, f"{path}.type",
        )]
    if value is None:
        return []
    if input_type == "mixed" and not isinstance(value, str):
        return [NodeDataError("error", f"{label} value must be string for type 'mixed'", node.id, f"{path}.value")]
    if input_type == "variable" and not isinstance(value, list):
        return [NodeDataError(
            "error", f"{label} value must be list[str] for type 'variable'", node.id, f"{path}.value",
        )]
    return []
