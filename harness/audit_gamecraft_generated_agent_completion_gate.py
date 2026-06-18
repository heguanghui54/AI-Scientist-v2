#!/usr/bin/env python3
"""Audit whether the GameCraft generated-agent baseline is complete.

The launch preflight proves that the environment is mostly ready. This gate is
stricter: it allows external-baseline claims only after a non-oracle generated
agent was actually launched and its generated project/verifier evidence was
preserved. Secret values are never read or written.
"""

from __future__ import annotations

import argparse
import json
from datetime import date
from pathlib import Path
from typing import Any


DEFAULT_PREFLIGHT = Path("artifacts/external_baselines/gamecraft_generated_agent_launch_preflight/preflight.json")
DEFAULT_BASELINE_DIR = Path("artifacts/external_baselines/gamecraft_generated_agent_baseline")
DEFAULT_OUTPUT_DIR = Path("artifacts/external_baselines/gamecraft_generated_agent_completion_gate")
DEFAULT_PAPER_REPORT = Path("paper/gamecraft_generated_agent_completion_gate_report.md")
DEFAULT_OPENCLI_SCREENSHOT = Path("artifacts/final_verification/opencli_gamecraft_generated_agent_completion_gate.png")
DEFAULT_OPENCLI_URL = "http://127.0.0.1:8823/paper/gamecraft_generated_agent_completion_gate_report.md"


REQUIRED_REMOTE_PATHS = ("repo", "script", "task_dir", "task_toml", "instruction", "proot", "godot_dir", "jobs_root", "venv_harbor")
REQUIRED_BASELINE_FILES = (
    "result.json",
    "summary.json",
    "generated_project_manifest.json",
    "verifier_result.json",
)


def read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def check_item(check_id: str, passed: bool, detail: str) -> dict[str, Any]:
    return {"id": check_id, "passed": bool(passed), "detail": detail}


def safe_status(value: Any) -> str:
    return str(value) if value not in {None, ""} else "missing"


def build_gate(args: argparse.Namespace) -> dict[str, Any]:
    preflight = read_json(args.preflight)
    remote = preflight.get("remote", {})
    remote_paths = remote.get("paths", {})
    missing_remote_paths = [
        name for name in REQUIRED_REMOTE_PATHS if not remote_paths.get(name, {}).get("exists")
    ]
    agent_name = preflight.get("agent_name", "unknown_agent")
    agent_cli = {
        "codex_gpt_5_5": "codex",
        "claude_opus_4_7": "claude",
        "kimi_code": "kimi",
    }.get(agent_name, "")
    cli_present = bool(remote.get("commands", {}).get(agent_cli)) if agent_cli else False
    launch_result = preflight.get("launch_result")
    baseline_files = {
        name: {
            "path": str(args.baseline_dir / name),
            "exists": (args.baseline_dir / name).exists(),
            "bytes": (args.baseline_dir / name).stat().st_size if (args.baseline_dir / name).exists() else 0,
        }
        for name in REQUIRED_BASELINE_FILES
    }
    baseline_files_ready = all(item["exists"] and item["bytes"] > 0 for item in baseline_files.values())
    opencli_screenshot_exists = args.opencli_screenshot.exists()
    launch_returncode = launch_result.get("returncode") if isinstance(launch_result, dict) else None

    checks = [
        check_item(
            "preflight_json_exists",
            args.preflight.exists(),
            f"path={args.preflight}, bytes={args.preflight.stat().st_size if args.preflight.exists() else 0}",
        ),
        check_item(
            "remote_reachable",
            bool(remote.get("reachable")),
            f"reachable={remote.get('reachable')}, host={remote.get('host')}",
        ),
        check_item(
            "remote_core_paths_exist",
            not missing_remote_paths,
            f"missing_remote_paths={missing_remote_paths}",
        ),
        check_item(
            "remote_agent_cli_present",
            cli_present,
            f"agent={agent_name}, cli={agent_cli}, path={remote.get('commands', {}).get(agent_cli)}",
        ),
        check_item(
            "provider_credentials_present",
            bool(preflight.get("can_launch_now")),
            f"can_launch_now={preflight.get('can_launch_now')}, missing={preflight.get('missing')}",
        ),
        check_item(
            "execute_requested",
            bool(preflight.get("execute_requested")),
            f"execute_requested={preflight.get('execute_requested')}",
        ),
        check_item(
            "launch_returned_success",
            isinstance(launch_result, dict) and launch_returncode == 0,
            f"launch_result_present={isinstance(launch_result, dict)}, returncode={launch_returncode}, status={safe_status(preflight.get('status'))}",
        ),
        check_item(
            "baseline_files_preserved",
            baseline_files_ready,
            "files=" + json.dumps(baseline_files, sort_keys=True),
        ),
        check_item(
            "opencli_preview_available",
            opencli_screenshot_exists,
            f"screenshot={args.opencli_screenshot}, bytes={args.opencli_screenshot.stat().st_size if opencli_screenshot_exists else 0}",
        ),
    ]
    gate_passed = all(item["passed"] for item in checks)
    blockers = [item for item in checks if not item["passed"]]
    return {
        "run_date": date.today().isoformat(),
        "gate_name": "gamecraft_generated_agent_completion_gate",
        "gate_passed": gate_passed,
        "paper_claim_allowed": gate_passed,
        "claim_boundary": "A mature external generated-agent baseline requires a successful non-oracle launch plus preserved generated project and verifier evidence.",
        "preflight": str(args.preflight),
        "baseline_dir": str(args.baseline_dir),
        "agent_name": agent_name,
        "agent_model": preflight.get("agent_model"),
        "task": preflight.get("task"),
        "remote_host": preflight.get("remote_host"),
        "remote_repo": preflight.get("remote_repo"),
        "preflight_status": preflight.get("status"),
        "can_launch_now": bool(preflight.get("can_launch_now")),
        "execute_requested": bool(preflight.get("execute_requested")),
        "missing": preflight.get("missing", []),
        "launch_returncode": launch_returncode,
        "baseline_files": baseline_files,
        "checks": checks,
        "blockers": blockers,
        "outputs": {
            "gate_json": str(args.output_dir / "completion_gate.json"),
            "gate_report": str(args.output_dir / "completion_gate.md"),
            "paper_report": str(args.paper_report),
            "opencli_screenshot": str(args.opencli_screenshot),
        },
        "opencli_preview": {
            "served_url": args.opencli_url,
            "content_selector": "pre",
            "screenshot": str(args.opencli_screenshot),
            "screenshot_exists": opencli_screenshot_exists,
            "screenshot_bytes": args.opencli_screenshot.stat().st_size if opencli_screenshot_exists else 0,
            "http_status": 200 if opencli_screenshot_exists else None,
        },
    }


def report_markdown(gate: dict[str, Any]) -> str:
    check_rows = "\n".join(
        f"| `{item['id']}` | `{item['passed']}` | {item['detail']} |"
        for item in gate["checks"]
    )
    blocker_rows = "\n".join(
        f"- `{item['id']}`: {item['detail']}"
        for item in gate["blockers"]
    ) or "No blockers; the generated-agent completion gate passed."
    baseline_rows = "\n".join(
        f"| `{name}` | `{info['exists']}` | `{info['bytes']}` | `{info['path']}` |"
        for name, info in gate["baseline_files"].items()
    )
    return f"""# GameCraft Generated-Agent Completion Gate

Run date: {gate['run_date']}.

This gate determines whether the paper may count the GameCraft generated-agent run as a mature external baseline. The launch preflight is useful setup evidence, but it is not enough. The gate requires credentials, an executed non-oracle agent run, a successful launch result, and preserved generated-project/verifier artifacts.

## Summary

- Gate passed: `{gate['gate_passed']}`
- Paper claim allowed: `{gate['paper_claim_allowed']}`
- Agent: `{gate['agent_name']}`
- Model: `{gate['agent_model']}`
- Task: `{gate['task']}`
- Remote host: `{gate['remote_host']}`
- Preflight status: `{gate['preflight_status']}`
- Can launch now: `{gate['can_launch_now']}`
- Execute requested: `{gate['execute_requested']}`
- Missing: `{', '.join(gate['missing']) or 'none'}`
- Launch return code: `{gate['launch_returncode']}`
- OpenCLI screenshot: `{gate['opencli_preview']['screenshot']}`

## Checks

| Check | Passed | Detail |
|---|---:|---|
{check_rows}

## Required Baseline Files

| File | Exists | Bytes | Path |
|---|---:|---:|---|
{baseline_rows}

## Current Blockers

{blocker_rows}

## Claim Boundary

{gate['claim_boundary']}

Until this gate passes, the paper may report GameCraft oracle, stub, `nop`, readiness, and generated-agent preflight evidence, but it must not claim a mature credential-backed external generated-agent baseline.
"""


def write_outputs(gate: dict[str, Any], args: argparse.Namespace) -> None:
    args.output_dir.mkdir(parents=True, exist_ok=True)
    gate_json = args.output_dir / "completion_gate.json"
    gate_report = args.output_dir / "completion_gate.md"
    text = report_markdown(gate)
    gate_json.write_text(json.dumps(gate, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    gate_report.write_text(text, encoding="utf-8")
    args.paper_report.parent.mkdir(parents=True, exist_ok=True)
    args.paper_report.write_text(text, encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--preflight", type=Path, default=DEFAULT_PREFLIGHT)
    parser.add_argument("--baseline-dir", type=Path, default=DEFAULT_BASELINE_DIR)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--paper-report", type=Path, default=DEFAULT_PAPER_REPORT)
    parser.add_argument("--opencli-screenshot", type=Path, default=DEFAULT_OPENCLI_SCREENSHOT)
    parser.add_argument("--opencli-url", default=DEFAULT_OPENCLI_URL)
    parser.add_argument("--fail-on-block", action="store_true")
    args = parser.parse_args()

    gate = build_gate(args)
    write_outputs(gate, args)
    print(json.dumps({
        "gate_passed": gate["gate_passed"],
        "paper_claim_allowed": gate["paper_claim_allowed"],
        "can_launch_now": gate["can_launch_now"],
        "execute_requested": gate["execute_requested"],
        "missing": gate["missing"],
        "blocker_count": len(gate["blockers"]),
        "report": str(args.paper_report),
        "json": str(args.output_dir / "completion_gate.json"),
    }, indent=2))
    return 1 if args.fail_on_block and not gate["gate_passed"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
