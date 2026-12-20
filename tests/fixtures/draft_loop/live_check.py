"""Opt-in check against a disposable loopback Dify 1.21.0 with two pre-imported M2 drafts."""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

from tests.fixtures.draft_loop.smoke import EXPECTED_TEXT, regression_errors


def verify(summary: dict, count: int) -> None:
    if (summary.get("ok") is not True or summary.get("status") != "succeeded"
            or summary.get("errors") != [] or summary.get("client_exit_code") != 0):
        raise ValueError("workflow/client did not complete successfully without errors")
    if summary.get("outputs") != {"result": EXPECTED_TEXT}:
        raise ValueError("result is not exactly 501 ASCII x characters")
    if (summary.get("completed", []).count("judge") != count
            or summary.get("loop_count", {}).get("refine") != count):
        raise ValueError(f"expected {count} successful judge visits and loop bodies")
    if bool(regression_errors(summary)) != (count != 1):
        raise ValueError("unexpected early-exit assertion verdict")


def scratch_target(server: str, early_id: str, wrong_id: str) -> None:
    url = urlsplit(server)
    if (url.scheme not in {"http", "https"} or url.hostname not in {"127.0.0.1", "::1"}
            or url.username is not None or url.password is not None or url.query or url.fragment):
        raise ValueError("set DIFY_SERVER explicitly to a disposable loopback Dify URL")
    if not early_id or not wrong_id or early_id == wrong_id:
        raise ValueError("two distinct scratch app IDs are required")


def call(command: list[str], step: str) -> dict:
    run = subprocess.run(command, capture_output=True, timeout=150, check=False)
    if run.returncode:
        raise ValueError(f"{step} failed (exit {run.returncode}); check the disposable instance/session")
    try:
        value = json.loads(run.stdout)
    except ValueError:
        raise ValueError(f"{step} did not return JSON") from None
    if not isinstance(value, dict):
        raise ValueError(f"{step} did not return an object")
    return value


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--early-id", required=True)
    parser.add_argument("--wrong-id", required=True)
    parser.add_argument("--difyctl", default="difyctl")
    args = parser.parse_args()
    scratch_target(os.environ.get("DIFY_SERVER", ""), args.early_id, args.wrong_id)
    version = call([args.difyctl, "version"], "version check")
    for role in ("client", "server"):
        if (version.get(role) or {}).get("version") != "1.21.0":
            raise ValueError(f"expected authenticated {role} version 1.21.0")
    cases = ((args.early_id, "early", 1), (args.wrong_id, "wrong-stop", 5))
    for app_id, label, _ in cases:
        info = call([args.difyctl, "describe", "console_app", "--app-id", app_id,
                     "--fields", "info"], f"{label} metadata").get("info") or {}
        if (info.get("id"), info.get("name"), info.get("mode")) != (
                app_id, f"M2 scratch loop ({label})", "workflow"):
            raise ValueError(f"{label} does not identify the expected scratch Workflow")
    with tempfile.TemporaryDirectory() as tmp:
        inputs = Path(tmp) / "inputs.json"
        inputs.write_text('{"topic":"synthetic"}', encoding="utf-8")
        for app_id, label, count in cases:
            result = call([sys.executable, "-m", "dify_workflow.cli", "draft", "run",
                           "--app-id", app_id, "--inputs", str(inputs),
                           "--difyctl", args.difyctl, "--timeout", "120"], f"{label} draft run")
            verify(result, count)
            print(f"{label}: succeeded; judge={count}, loop={count}, exact output OK")
    print("PASS: early exit accepted; wrong stop rejected for repeated loop bodies")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        raise SystemExit(1)
