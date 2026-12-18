"""Static logic check: code nodes return exactly the outputs they declare."""

from __future__ import annotations

import pytest

from dify_workflow.logic_checks.code_outputs import check_code_outputs

from .logic_helpers import build_graph, node, start


def _check(code: str, *outputs: str, language: str = "python3"):
    declared = {name: {"type": "string", "children": None} for name in outputs}
    code_node = node("code", "code", code=code, code_language=language, outputs=declared)
    return check_code_outputs(build_graph([start(), code_node], ["start > code"]))


@pytest.mark.parametrize("code", [
    "def main():\n    return {'a': 1, 'b': 2}",
    "def main(x):\n    if x:\n        return {'a': 1, 'b': 2}\n    return {'b': 1, 'a': 2}",
    "def main():\n    result = {'a': 1}\n    result['b'] = result['a']\n    return result",
    # An inner function may return anything
    "def main():\n    def helper():\n        return 1\n    return {'a': helper(), 'b': 2}",
    # Not certain, so not reported
    "def main(x):\n    return build(x)",
    "def main(x):\n    return {**x, 'a': 1}",
    "def main(x):\n    result = {}\n    result.update(x)\n    return result",
    "def main(x):\n    result = {'a': 1}\n    fill(result)\n    return result",
    "def main(x):\n    result = {}\n    if x:\n        result['a'] = result['b'] = 1\n    return result",
    "def main(x):\n    return {key: 1 for key in x}",
])
def test_python_without_findings(code):
    assert _check(code, "a", "b") == []


def test_missing_output_names_the_line_and_field():
    [issue] = _check("def main():\n    return {'a': 1}", "a", "b")
    assert (issue.level, issue.node_id, issue.field) == ("error", "code", "code")
    assert "line 2" in issue.message and "'b'" in issue.message


def test_undeclared_field():
    [issue] = _check("def main():\n    return {'a': 1, 'extra': 2}", "a")
    assert (issue.level, issue.field) == ("error", "outputs")
    assert "'extra'" in issue.message


def test_each_return_is_checked():
    code = "def main(x):\n    if x:\n        return {'a': 1}\n    return {'error': 1}"
    assert len(_check(code, "a")) == 2


def test_missing_field_in_a_returned_variable():
    [issue] = _check("def main():\n    result = {'a': 1}\n    return result", "a", "b")
    assert "'b'" in issue.message


@pytest.mark.parametrize("code, expected", [
    ("def main():\n    return 'text'", "must return a dict"),
    ("def main(x):\n    if x:\n        return\n    return {'a': 1}", "returns nothing"),
    ("def main():\n    print('hi')", "never returns"),
    ("def main(:\n    return {'a': 1}", "syntax error"),
])
def test_invalid_python_results(code, expected):
    [issue] = _check(code, "a")
    assert issue.level == "error" and expected in issue.message


@pytest.mark.parametrize("code", [
    "function main({x}) {\n  const b = x // return {c: 1}\n  return { a: f(x, {c: 1}), 'b': \"}\", }\n}",
    "function main() { const a = 1, b = 2; return {a, b} }",
    # Not certain, so not reported
    "function main(x) { return {...x} }",
    "function main(x) { if (x) { return {a: 1} } return {b: 1} }",
    "function main(x) { return build(x) }",
])
def test_javascript_without_findings(code):
    assert _check(code, "a", "b", language="javascript") == []


def test_javascript_findings_are_warnings():
    issues = _check("function main() {\n  return { a: 1, extra: 2 }\n}", "a", "b", language="javascript")
    assert [i.level for i in issues] == ["warning", "warning"]
    assert "line 2" in issues[0].message
