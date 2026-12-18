"""What Dify accepts as the prompt of an LLM node."""

from __future__ import annotations

from typing import Any

from .models import Node


def has_prompt_content(prompt: Any) -> bool:
    """Chat models use a list of messages, completion models a single one."""
    for message in prompt if isinstance(prompt, list) else [prompt]:
        fields = message if isinstance(message, dict) else getattr(message, "__dict__", {})
        extras = getattr(message, "__pydantic_extra__", None) or {}
        if any(fields.get(name) or extras.get(name) for name in ("text", "jinja2_text")):
            return True
    return False


def has_memory(node: Node) -> bool:
    """Dify turns memory on when ``memory`` exists; ``enabled: false`` is this tool's own notation."""
    memory = node.data.memory
    return memory is not None and memory.enabled is not False
