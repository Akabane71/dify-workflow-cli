"""Find every place where a node reads a variable."""

from __future__ import annotations

import re
from collections.abc import Collection, Iterator
from dataclasses import dataclass
from typing import Any

from ..models import Node, NodeType

# Prefixes that are not node IDs
SPECIAL_PREFIXES = frozenset({"sys", "env", "conversation", "rag"})

_TEMPLATE_REFERENCE = re.compile(r"\{\{#([^#{}]+)#\}\}")
_WRITE_TARGET_FIELDS = frozenset({"variable_selector", "assigned_variable_selector"})


@dataclass(frozen=True)
class VariableReference:
    """A variable read by a node, and the field (path) that reads it."""
    selector: tuple[str, ...]
    field: str

    @property
    def source(self) -> str:
        return self.selector[0]

    @property
    def name(self) -> str:
        return ".".join(self.selector)


def template_references(text: str, field: str) -> list[VariableReference]:
    """Extract ``{{#node.variable#}}`` references from a text."""
    selectors = (tuple(match.split(".")) for match in _TEMPLATE_REFERENCE.findall(text))
    return [VariableReference(selector, field) for selector in selectors if len(selector) >= 2]


def node_references(node: Node, node_ids: Collection[str]) -> list[VariableReference]:
    """Return all references from ``node`` to outputs of other nodes.

    Walks the whole node data instead of listing the fields of each node type, so
    a field that is unknown to this tool still counts as a use.
    """
    references: list[VariableReference] = []
    for field, value in _walk(node.data.model_dump()):
        if node.data.type == NodeType.VARIABLE_ASSIGNER and field.rsplit(".", 1)[-1] in _WRITE_TARGET_FIELDS:
            continue
        if isinstance(value, str):
            references.extend(r for r in template_references(value, field) if r.source in node_ids)
        elif _is_selector(value) and value[0] in node_ids:
            references.append(VariableReference(tuple(value), field))
    return references


def _is_selector(value: Any) -> bool:
    return isinstance(value, list) and len(value) >= 2 and all(isinstance(v, str) for v in value)


def _walk(value: Any, path: str = "") -> Iterator[tuple[str, Any]]:
    """Yield every string and list of strings with its path, e.g. ``items[0].value``."""
    if isinstance(value, str):
        yield path, value
    elif isinstance(value, dict):
        for key, item in value.items():
            if not str(key).startswith("_"):  # runtime-only state of the Dify canvas
                yield from _walk(item, f"{path}.{key}" if path else str(key))
    elif isinstance(value, list):
        if _is_selector(value):
            yield path, value
        for index, item in enumerate(value):
            yield from _walk(item, f"{path}[{index}]")
