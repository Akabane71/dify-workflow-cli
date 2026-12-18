"""The static logic rules must not report false positives on real workflows."""

from __future__ import annotations

from pathlib import Path

import pytest

from dify_workflow.io import load_workflow
from dify_workflow.logic_checks import validate_logic
from dify_workflow.validator import validate_workflow

from .logic_helpers import build_dsl, if_else, node, start, template

ROOT = Path(__file__).parents[1]
DIFY_FIXTURES = "dify-test/api/tests/fixtures/workflow"

# Real mistakes in the example: file name -> (node ID, field)
KNOWN_FINDINGS = {
    # The second search after the follow-up question is never used in the reply
    "enterprise_customer_service_ticket_workflow_http_only.yaml": [("consult_kb_retry_node", "outputs")],
}


def example_files() -> list[Path]:
    files = [*ROOT.glob("docs/examples/*.yaml"), *ROOT.glob("tests/fixtures/workflow/*.yml")]
    # The Dify checkout is optional and ignored by git; a worktree finds it in the main checkout
    for parent in (ROOT, *ROOT.parents):
        if (parent / DIFY_FIXTURES).is_dir():
            return [*files, *(parent / DIFY_FIXTURES).glob("*.yml")]
    return files

# Examples that Dify itself would refuse to publish or run: file name -> fields with errors
INVALID_EXAMPLES = {
    "basic_chatflow.yml": {"model.provider"},  # the provider is empty in Dify's own file
    "broken_loop_workflow.yml": {f"items[{i}].{name}" for i in range(6) for name in ("variable_selector", "operation")},
    "handwritten_minimal_loop.yml": {"start_node_id"},
}


@pytest.mark.parametrize("path", example_files(), ids=lambda path: f"{path.parent.parent.name}-{path.stem}")
def test_only_invalid_examples_have_errors(path: Path):
    errors = {error.field for error in validate_workflow(load_workflow(path)).errors if error.level == "error"}
    assert errors == INVALID_EXAMPLES.get(path.name, set())


@pytest.mark.parametrize("path", example_files(), ids=lambda path: f"{path.parent.parent.name}-{path.stem}")
def test_examples_have_no_unexpected_findings(path: Path):
    findings = [(issue.node_id, issue.field) for issue in validate_logic(load_workflow(path))]
    assert findings == KNOWN_FINDINGS.get(path.name, [])


def test_validate_reports_logic_findings():
    dsl = build_dsl([start(), if_else("check"), template("a")], ["start > check", "check:yes > a"])
    result = validate_workflow(dsl)
    assert not result.valid
    assert any(e.node_id == "check" and e.field == "sourceHandle" for e in result.errors)


@pytest.mark.parametrize("bad_value", [None, 1, "text", [], {}, [["a"], "b"], [{"a": 1}, None]])
def test_malformed_data_does_not_crash(bad_value):
    """Wrong data types are reported by the node checks; the logic rules must survive them."""
    condition = {"variable_selector": bad_value, "comparison_operator": bad_value, "value": bad_value}
    tool_input = {"type": bad_value, "value": bad_value}
    item = {"variable_selector": bad_value, "operation": bad_value, "value": bad_value}
    validate_logic(build_dsl([
        start(),
        node("loop", "loop", break_conditions=[condition, bad_value], loop_variables=bad_value),
        node("tool", "tool", tool_parameters={"a": tool_input, "b": bad_value}, tool_configurations=bad_value),
        node("assign", "assigner", items=[item, bad_value], parent="loop"),
        node("merge", "variable-aggregator", advanced_settings={"group_enabled": True, "groups": bad_value}),
        node("route", "question-classifier", classes=bad_value, error_strategy=bad_value),
        node("filter", "list-operator", variable=bad_value, var_type=bad_value),
    ], ["start > loop", "loop > tool", "tool > route"]))
