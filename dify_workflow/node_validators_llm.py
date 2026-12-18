"""Node data validator for LLM nodes."""

from __future__ import annotations

from .llm_prompts import has_memory, has_prompt_content
from .models import Node
from .node_data_validator import NodeDataError


def _validate_llm(node: Node) -> list[NodeDataError]:
    errors: list[NodeDataError] = []
    model = node.data.model
    if model is None:
        errors.append(NodeDataError("error", "LLM node missing 'model' configuration", node.id, "model"))
    elif not model.provider:
        errors.append(NodeDataError("warning", "LLM node model missing 'provider'", node.id, "model.provider"))

    prompt = node.data.prompt_template
    if not has_memory(node) and not has_prompt_content(prompt):
        reason = "prompt template has no content" if prompt else "has empty prompt template"
        errors.append(NodeDataError("warning", f"LLM node {reason}", node.id, "prompt_template"))

    if node.data.context is None:
        errors.append(NodeDataError("warning", "LLM node missing 'context' configuration", node.id, "context"))
    return errors
