"""Optional real Graphon 0.9.0 check for the two local scratch fixtures.

No console, server, or providers. The two *reviewed* Python code-node bodies
are executed locally in place of the Sandbox transport, never arbitrary DSL.
Run with Dify 1.21.0's pinned Graphon as described in docs/draft-run.md.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from unittest.mock import patch

import yaml

WRITE = 'def main() -> dict:\n    return {"text": "x" * 501}'
JUDGE = ('def main(text: str) -> dict:\n'
         '    return {"status": "stop" if len(text) > 500 else "continue"}')
APPROVED = {WRITE: WRITE, JUDGE: JUDGE}
ALLOWED_NODES = {"start", "loop", "loop-start", "code", "assigner", "end"}


def reviewed_code(_self: object, *, language: str, code: str, inputs: dict) -> dict:
    """Run only these two immutable, known functions (never compile external text)."""
    approved_literal = APPROVED.get(code.strip())
    if language != "python3" or approved_literal is None:
        raise ValueError("Unexpected code in scratch-only Graphon test")
    namespace = {"__builtins__": {"dict": dict, "str": str, "len": len}}
    exec(approved_literal, namespace)  # literal solely from this script, not from YAML
    return namespace["main"](**inputs)


def check(path: Path, expected_count: int) -> dict:
    from graphon.dsl import SandboxCodeExecutor, loads
    from graphon.engine_events.graph import GraphRunSucceededEvent
    from graphon.engine_events.loop import NodeRunLoopSucceededEvent
    from graphon.engine_events.node import NodeRunSucceededEvent

    source = path.read_text(encoding="utf-8")
    workflow = yaml.safe_load(source)
    nodes = workflow["workflow"]["graph"]["nodes"]
    if any(node["data"]["type"] not in ALLOWED_NODES for node in nodes):
        raise ValueError("Only the generated, no-model scratch workflows are allowed")
    with patch.object(SandboxCodeExecutor, "execute", reviewed_code):
        events = list(loads(source, start_inputs={"topic": "synthetic"}, workers=1).run())
    terminal = events[-1]
    if not isinstance(terminal, GraphRunSucceededEvent):
        raise ValueError(f"Engine did not succeed: {type(terminal).__name__}")
    judge_count = sum(isinstance(e, NodeRunSucceededEvent) and e.node_id == "judge" for e in events)
    loop_events = [e for e in events if isinstance(e, NodeRunLoopSucceededEvent) and e.node_id == "refine"]
    if len(loop_events) != 1:
        raise ValueError(f"Expected one successful loop invocation, got {len(loop_events)}")
    durations = loop_events[0].metadata["loop_duration_map"]
    if (judge_count, len(durations)) != (expected_count, expected_count):
        raise ValueError(f"Expected {expected_count} visits, got judge={judge_count}, loop={len(durations)}")
    if terminal.outputs != {"result": "x" * 501}:
        raise ValueError("Unexpected exact output")
    return {"fixture": path.name, "judge": judge_count, "loop": len(durations), "output_chars": 501}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("fixture_directory", type=Path)
    directory = parser.parse_args().fixture_directory
    report = [check(directory / name, count) for name, count in (("early.yml", 1), ("wrong-stop.yml", 5))]
    print(json.dumps(report))


if __name__ == "__main__":
    main()
