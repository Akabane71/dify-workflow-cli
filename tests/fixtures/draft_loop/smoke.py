"""Prepare or check two no-model Dify loop drafts. Does not contact Dify."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import yaml

from dify_workflow.io import load_workflow, save_workflow
from dify_workflow.layout import auto_layout
from dify_workflow.validator import validate_workflow

HERE = Path(__file__).resolve().parent
EXPECTED_TEXT = "x" * 501


def prepare(directory: Path) -> None:
    source = HERE.parent / "workflow" / "handwritten_minimal_loop.yml"
    for label, expected_condition in (("early", "stop"), ("wrong-stop", "never-stop")):
        # Keep the original DSL version; do not claim a version-string bump migrates it.
        raw = yaml.safe_load(source.read_text(encoding="utf-8"))
        raw["app"]["name"] = f"M2 scratch loop ({label})"
        nodes = {node["id"]: node for node in raw["workflow"]["graph"]["nodes"]}
        nodes["write"]["data"] = {
            "title": "固定输出",
            "type": "code",
            "code_language": "python3",
            "code": 'def main() -> dict:\n    return {"text": "x" * 501}\n',
            "variables": [],
            "outputs": {"text": {"type": "string", "children": None}},
        }
        nodes["refine"]["data"]["break_conditions"][0]["value"] = expected_condition
        target = directory / f"{label}.yml"
        target.write_text(yaml.safe_dump(raw, allow_unicode=True), encoding="utf-8")
        dsl = load_workflow(target)
        auto_layout(dsl, strategy="tree")
        result = validate_workflow(dsl)
        if not result.valid:
            raise ValueError("; ".join(error.message for error in result.errors))
        save_workflow(dsl, target)
    (directory / "inputs.json").write_text('{"topic":"synthetic"}\n', encoding="utf-8")


def regression_errors(summary: dict) -> list[str]:
    errors = []
    if summary.get("ok") is not True:
        errors.append(f"expected a successful run, got {summary.get('status')!r}")
    visits = summary.get("completed", []).count("judge")
    if visits != 1:
        errors.append(f"judge: expected 1 successful visit, got {visits}")
    loops = summary.get("loop_count", {}).get("refine")
    if loops != 1:
        errors.append(f"refine: expected 1 completed loop body, got {loops}")
    if summary.get("outputs") != {"result": EXPECTED_TEXT}:
        errors.append("result: expected exactly 501 ASCII x characters")
    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("prepare").add_argument("new_directory", type=Path)
    commands.add_parser("check").add_argument("summary", type=Path)
    args = parser.parse_args()
    if args.command == "prepare":
        args.new_directory.mkdir()
        prepare(args.new_directory)
        return 0
    summary = json.loads(args.summary.read_text(encoding="utf-8-sig"))
    errors = regression_errors(summary)
    print("\n".join(errors) if errors else "PASS: one loop body, one judge visit, exact result")
    return int(bool(errors))


if __name__ == "__main__":
    raise SystemExit(main())
