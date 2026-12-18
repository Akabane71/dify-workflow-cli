"""Loading and saving a file must not drop any field."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
import yaml
from pydantic import BaseModel

from dify_workflow import models
from dify_workflow.io import load_workflow, load_workflow_from_string, workflow_to_string

from .logic_helpers import node, start
from .test_logic_examples import example_files


def _lost(before: Any, after: Any, path: str = "") -> Iterator[str]:
    """Yield the path of every value that is missing or changed. Empty (null) fields may be dropped."""
    if isinstance(before, dict) and isinstance(after, dict):
        for key, value in before.items():
            if key in after:
                yield from _lost(value, after[key], f"{path}.{key}")
            elif value is not None:
                yield f"{path}.{key}"
    elif isinstance(before, list) and isinstance(after, list) and len(before) == len(after):
        for index, (old, new) in enumerate(zip(before, after)):
            yield from _lost(old, new, f"{path}[{index}]")
    elif before != after:
        yield path


@pytest.mark.parametrize("path", example_files(), ids=lambda path: f"{path.parent.parent.name}-{path.stem}")
def test_examples_survive_saving(path: Path):
    before = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert list(_lost(before, yaml.safe_load(workflow_to_string(load_workflow(path))))) == []


def test_fields_of_sub_models_survive_saving():
    nodes = [
        start(variables=[{
            "variable": "doc", "label": "Doc", "type": "file", "hide": True, "default": "x",
            "allowed_file_types": ["image"], "allowed_file_upload_methods": ["local_file"],
        }]),
        node("llm", "llm",
             prompt_template=[{"role": "user", "text": "", "edition_type": "jinja2", "jinja2_text": "{{ x }}"}],
             memory={"role_prefix": {"user": "", "assistant": ""}, "query_prompt_template": "{{#sys.query#}}"},
             retry_config={"retry_enabled": True, "max_retries": 3, "retry_interval": 1000}),
        node("completion", "llm", prompt_template={"text": "hi", "edition_type": "basic"}),
        node("check", "if-else", cases=[{"case_id": "true", "logical_operator": "and", "conditions": [
            {"variable_selector": ["start", "doc"], "comparison_operator": "is", "value": False},
            {"variable_selector": ["start", "doc"], "comparison_operator": "exists", "numberVarType": "constant",
             "sub_variable_condition": {"conditions": [{"key": "type", "value": ["image"]}]}},
        ]}]),
        node("end", "end", outputs=[{"variable": "a", "value_selector": ["llm", "text"], "label": "A"}]),
    ]
    before = {"app": {"name": "test", "mode": "workflow"}, "workflow": {
        "graph": {"nodes": nodes, "edges": []},
        "environment_variables": [{"name": "limit", "value_type": "number", "value": 5}],
    }}
    saved = workflow_to_string(load_workflow_from_string(yaml.safe_dump(before)))
    after = yaml.safe_load(saved)
    assert list(_lost(before, after)) == []
    # ``enabled`` is not a Dify field: inventing it would turn memory off when the file is loaded again
    assert "enabled" not in after["workflow"]["graph"]["nodes"][1]["data"]["memory"]


def test_every_model_keeps_unknown_fields():
    declared = [m for m in vars(models).values() if isinstance(m, type) and issubclass(m, BaseModel)]
    assert [m.__name__ for m in declared if m is not BaseModel and m.model_config.get("extra") != "allow"] == []
