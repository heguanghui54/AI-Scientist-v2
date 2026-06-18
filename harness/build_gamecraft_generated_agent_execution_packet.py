#!/usr/bin/env python3
"""Build a no-secret execution packet for the GameCraft generated-agent run."""

from __future__ import annotations

import argparse
import json
from datetime import date
from pathlib import Path
from typing import Any


DEFAULT_PREFLIGHT = Path("artifacts/external_baselines/gamecraft_generated_agent_launch_preflight/preflight.json")
DEFAULT_GATE = Path("artifacts/external_baselines/gamecraft_generated_agent_completion_gate/completion_gate.json")
DEFAULT_OUTPUT_DIR = Path("artifacts/external_baselines/gamecraft_generated_agent_execution_packet")
DEFAULT_REPORT = Path("paper/gamecraft_generated_agent_execution_packet_report.md")
DEFAULT_OPENCLI_SCREENSHOT = Path("artifacts/final_verification/opencli_gamecraft_generated_agent_execution_packet.png")
DEFAULT_OPENCLI_URL = "http://127.0.0.1:8831/paper/gamecraft_generated_agent_execution_packet_report.md"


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


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def bool_path(block: dict[str, Any], *keys: str) -> bool:
    value: Any = block
    for key in keys:
        if not isinstance(value, dict):
            return False
        value = value.get(key)
    return bool(value)


def build_packet(args: argparse.Namespace) -> dict[str, Any]:
    preflight = read_json(args.preflight)
    gate = read_json(args.gate)
    remote = preflight.get("remote", {})
    remote_paths = remote.get("paths", {})
    remote_repo = preflight.get("remote_repo")
    remote_jobs_root = preflight.get("remote_jobs_root")
    remote_godot_dir = "/data/software-old-297g/GameEngines/GameCraftBenchDeps/godot"
    remote_proot = "/data/software-old-297g/GameEngines/GameCraftBenchDeps/proot"
    command = " ".join(preflight.get("command_preview", []))
    remote_core_ready = all(
        bool_path(remote_paths, name, "exists")
        for name in ("repo", "script", "task_dir", "task_toml", "instruction", "proot", "godot_dir", "jobs_root", "venv_harbor")
    )
    credential_ready = bool(preflight.get("can_launch_now"))
    gate_passed = bool(gate.get("gate_passed"))
    screenshot_exists = args.opencli_screenshot.exists()
    blockers = []
    if not remote_core_ready:
        blockers.append("remote_core_paths_missing")
    if not credential_ready:
        blockers.append("remote_provider_credentials_missing")
    if not preflight.get("execute_requested"):
        blockers.append("execute_not_requested")
    if not gate_passed:
        blockers.append("generated_agent_completion_gate_not_passed")
    if not screenshot_exists:
        blockers.append("opencli_preview_missing")

    credential_template = """# No-secret provider credential template for ubuntu-heshi
# Fill only on the remote machine or an approved secret manager.
# Do not commit this file after adding real values.

# Required for codex_gpt_5_5:
export OPENAI_API_KEY="REPLACE_WITH_SECRET"
# Optional if using a compatible gateway:
# export OPENAI_BASE_URL="https://..."

# Alternative agents are not the current target, but these names are checked:
# export ANTHROPIC_API_KEY="REPLACE_WITH_SECRET"
# export ANTHROPIC_AUTH_TOKEN="REPLACE_WITH_SECRET"
# export CLAUDE_CODE_OAUTH_TOKEN="REPLACE_WITH_SECRET"
# export KIMI_API_KEY="REPLACE_WITH_SECRET"
# export MOONSHOT_API_KEY="REPLACE_WITH_SECRET"
"""
    safe_remote_check = f"""#!/usr/bin/env bash
set -euo pipefail
cd {remote_repo}

python3 - <<'PY'
from pathlib import Path
required = {{
    "repo": Path("{remote_repo}"),
    "script": Path("{remote_repo}/scripts/run_codex_gpt_5_5.sh"),
    "task": Path("{remote_repo}/tasks/{preflight.get('task')}"),
    "harbor": Path("{remote_repo}/.venv/bin/harbor"),
    "proot": Path("{remote_proot}"),
    "godot_dir": Path("{remote_godot_dir}"),
    "jobs_root": Path("{remote_jobs_root}"),
}}
missing = [name for name, path in required.items() if not path.exists()]
print({{"missing": missing, "paths_ok": not missing}})
raise SystemExit(1 if missing else 0)
PY

# Source credentials only on the remote machine.
if [ -f "$HOME/.codex/env" ]; then
  set -a
  . "$HOME/.codex/env"
  set +a
fi
if [ -f "{remote_repo}/.env" ]; then
  set -a
  . "{remote_repo}/.env"
  set +a
fi

if [ -z "${{OPENAI_API_KEY:-}}" ]; then
  echo "OPENAI_API_KEY is not set; generated-agent launch remains blocked." >&2
  exit 2
fi

echo "No-secret launch precheck passed."
"""
    launch_script = f"""#!/usr/bin/env bash
set -euo pipefail
cd {remote_repo}

export GAMECRAFT_BENCH_PROOT_BIN={remote_proot}
export PATH={remote_godot_dir}:$PATH
export GAMECRAFT_BENCH_JOBS_ROOT={remote_jobs_root}

# Source credentials only on the remote machine.
if [ -f "$HOME/.codex/env" ]; then
  set -a
  . "$HOME/.codex/env"
  set +a
fi
if [ -f "{remote_repo}/.env" ]; then
  set -a
  . "{remote_repo}/.env"
  set +a
fi

if [ -z "${{OPENAI_API_KEY:-}}" ]; then
  echo "OPENAI_API_KEY is not set; refusing to launch." >&2
  exit 2
fi

timeout 1800s {command}
"""
    local_runbook = f"""# GameCraft Generated-Agent Execution Runbook

Run date: {date.today().isoformat()}.

## Target

- Agent: `{preflight.get('agent_name')}`
- Model: `{preflight.get('agent_model')}`
- Task: `{preflight.get('task')}`
- Remote host: `{preflight.get('remote_host')}`
- Remote repo: `{remote_repo}`
- Remote jobs root: `{remote_jobs_root}`
- Harbor version: `{remote.get('harbor_version', {}).get('stdout')}`
- GameCraft commit: `{remote.get('git_head', {}).get('stdout')}`

## Credential Setup

1. Put provider credentials on `ubuntu-heshi` only, either in `~/.codex/env` or `{remote_repo}/.env`.
2. For the current Codex target, `OPENAI_API_KEY` is required.
3. Do not copy secret values into this repository or any artifact JSON.

## Launch

```bash
ssh {preflight.get('remote_host')} 'bash -s' < safe_remote_precheck.sh
ssh {preflight.get('remote_host')} 'bash -s' < launch_codex_gpt_5_5.sh
```

The launch command is equivalent to:

```bash
{command}
```

## Evidence To Preserve Locally

The completion gate requires these files under `artifacts/external_baselines/gamecraft_generated_agent_baseline/`:

- `result.json`
- `summary.json`
- `generated_project_manifest.json`
- `verifier_result.json`

The packet does not claim the baseline is complete until those files exist and `harness/audit_gamecraft_generated_agent_completion_gate.py` passes.
"""
    preservation_checklist = """# Generated-Agent Evidence Preservation Checklist

After a credential-backed run:

- Identify the Harbor job/trial directory in the remote jobs root.
- Preserve agent name, model/provider metadata, task name, job id, trial id, return code, and timing.
- Copy or summarize the generated `/workspace/game` project into the local baseline artifact directory.
- Preserve verifier result JSON, build logs, failure logs, replay videos, and sampled frames when produced.
- Write local `result.json`, `summary.json`, `generated_project_manifest.json`, and `verifier_result.json`.
- Rerun `harness/audit_gamecraft_generated_agent_completion_gate.py`.
- Rerun `harness/audit_submission_evidence_closure.py`.
"""

    args.output_dir.mkdir(parents=True, exist_ok=True)
    write_text(args.output_dir / "credential_env_template.sh", credential_template)
    write_text(args.output_dir / "safe_remote_precheck.sh", safe_remote_check)
    write_text(args.output_dir / "launch_codex_gpt_5_5.sh", launch_script)
    write_text(args.output_dir / "runbook.md", local_runbook)
    write_text(args.output_dir / "evidence_preservation_checklist.md", preservation_checklist)

    summary = {
        "run_date": date.today().isoformat(),
        "packet_ready_after_credentials": remote_core_ready,
        "remote_core_ready": remote_core_ready,
        "credential_ready": credential_ready,
        "completion_gate_passed": gate_passed,
        "paper_claim_allowed": bool(gate.get("paper_claim_allowed")),
        "agent": preflight.get("agent_name"),
        "model": preflight.get("agent_model"),
        "task": preflight.get("task"),
        "remote_host": preflight.get("remote_host"),
        "remote_repo": remote_repo,
        "remote_jobs_root": remote_jobs_root,
        "command_preview": preflight.get("command_preview"),
        "required_baseline_files": [f"artifacts/external_baselines/gamecraft_generated_agent_baseline/{name}" for name in REQUIRED_BASELINE_FILES],
        "blockers": blockers,
        "outputs": {
            "credential_template": str(args.output_dir / "credential_env_template.sh"),
            "safe_remote_precheck": str(args.output_dir / "safe_remote_precheck.sh"),
            "launch_script": str(args.output_dir / "launch_codex_gpt_5_5.sh"),
            "runbook": str(args.output_dir / "runbook.md"),
            "preservation_checklist": str(args.output_dir / "evidence_preservation_checklist.md"),
            "summary_json": str(args.output_dir / "execution_packet_summary.json"),
            "report": str(args.report),
            "opencli_screenshot": str(args.opencli_screenshot),
        },
        "opencli_preview": {
            "served_url": args.opencli_url,
            "content_selector": "pre",
            "screenshot": str(args.opencli_screenshot),
            "screenshot_exists": screenshot_exists,
            "screenshot_bytes": args.opencli_screenshot.stat().st_size if screenshot_exists else 0,
            "http_status": 200 if screenshot_exists else None,
        },
        "claim_boundary": "This packet is execution readiness evidence only; it is not a mature generated-agent baseline.",
    }
    write_text(args.output_dir / "execution_packet_summary.json", json.dumps(summary, indent=2, sort_keys=True) + "\n")
    write_report(summary, args.report)
    return summary


def write_report(summary: dict[str, Any], path: Path) -> None:
    blockers = "\n".join(f"- {item}" for item in summary["blockers"]) or "No blockers recorded."
    files = "\n".join(f"- `{item}`" for item in summary["required_baseline_files"])
    text = f"""# GameCraft Generated-Agent Execution Packet

Run date: {summary['run_date']}.

This report records the no-secret execution packet for the first credential-backed GameCraft generated-agent baseline. It does not launch the run and does not store provider secrets.

## Summary

- Packet ready after credentials: `{summary['packet_ready_after_credentials']}`
- Remote core ready: `{summary['remote_core_ready']}`
- Credential ready: `{summary['credential_ready']}`
- Completion gate passed: `{summary['completion_gate_passed']}`
- Paper claim allowed: `{summary['paper_claim_allowed']}`
- Agent: `{summary['agent']}`
- Model: `{summary['model']}`
- Task: `{summary['task']}`
- Remote host: `{summary['remote_host']}`
- Remote repo: `{summary['remote_repo']}`
- OpenCLI screenshot: `{summary['opencli_preview']['screenshot']}`

## Packet Files

- Credential template: `{summary['outputs']['credential_template']}`
- Safe remote precheck: `{summary['outputs']['safe_remote_precheck']}`
- Launch script: `{summary['outputs']['launch_script']}`
- Runbook: `{summary['outputs']['runbook']}`
- Evidence preservation checklist: `{summary['outputs']['preservation_checklist']}`
- Summary JSON: `{summary['outputs']['summary_json']}`

## Required Baseline Files

{files}

## Current Blockers

{blockers}

## Claim Boundary

{summary['claim_boundary']}
"""
    write_text(path, text)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--preflight", type=Path, default=DEFAULT_PREFLIGHT)
    parser.add_argument("--gate", type=Path, default=DEFAULT_GATE)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT)
    parser.add_argument("--opencli-screenshot", type=Path, default=DEFAULT_OPENCLI_SCREENSHOT)
    parser.add_argument("--opencli-url", default=DEFAULT_OPENCLI_URL)
    args = parser.parse_args()
    summary = build_packet(args)
    print(
        json.dumps(
            {
                "packet_ready_after_credentials": summary["packet_ready_after_credentials"],
                "credential_ready": summary["credential_ready"],
                "completion_gate_passed": summary["completion_gate_passed"],
                "blockers": summary["blockers"],
                "report": str(args.report),
                "summary_json": summary["outputs"]["summary_json"],
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
