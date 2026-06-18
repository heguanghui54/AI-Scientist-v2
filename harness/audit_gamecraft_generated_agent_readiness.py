#!/usr/bin/env python3
"""Audit readiness for a credential-backed GameCraft generated-agent baseline.

The audit is presence-only for credentials: it records whether expected
environment variable names are set or present in known env files, but never
captures values.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import shutil
import subprocess
from datetime import date
from pathlib import Path


DEFAULT_REPO = Path("external_repos/gamecraft-bench")
DEFAULT_OUTPUT = Path("artifacts/external_baselines/gamecraft_generated_agent_readiness")
DEFAULT_REPORT = Path("paper/gamecraft_generated_agent_readiness_report.md")
DEFAULT_REMOTE_HOST = "ubuntu-heshi"

PROVIDER_VARS = [
    "OPENAI_API_KEY",
    "OPENAI_BASE_URL",
    "ANTHROPIC_API_KEY",
    "ANTHROPIC_AUTH_TOKEN",
    "CLAUDE_CODE_OAUTH_TOKEN",
    "KIMI_API_KEY",
    "KIMI_BASE_URL",
    "MOONSHOT_API_KEY",
    "MOONSHOT_BASE_URL",
]

COMMANDS = [
    "harbor",
    "codex",
    "claude",
    "kimi",
    "kimi-code",
    "godot",
    "xvfb-run",
    "xdotool",
    "ffmpeg",
    "python3",
]

REMOTE_HINTS = {
    "gamecraft_repo": "/data/software-old-297g/GameEngines/GameCraftBenchRun/gamecraft-bench",
    "harbor_venv": "/data/software-old-297g/GameEngines/GameCraftBenchRun/gamecraft-bench/.venv/bin/harbor",
    "python_venv": "/data/software-old-297g/GameEngines/GameCraftBenchRun/gamecraft-bench/.venv/bin/python",
    "proot": "/data/software-old-297g/GameEngines/GameCraftBenchDeps/proot",
    "godot_dir": "/data/software-old-297g/GameEngines/GameCraftBenchDeps/godot",
    "godot_bin": "/data/software-old-297g/GameEngines/GameCraftBenchDeps/godot/Godot_v4.6.2-stable_linux.x86_64",
    "jobs_root": "/data/software-old-297g/GameEngines/GameCraftBenchRun/gamecraft-harbor-jobs",
}

TASK_CANDIDATES = [
    {
        "task": "platformer-vessel-of-hallownest",
        "role": "closest metroidvania-style generated-agent smoke target",
    },
    {
        "task": "platformer-magnet-dash",
        "role": "already validated oracle/nop environment target",
    },
    {
        "task": "platformer-echo-climb",
        "role": "platformer control target with distinct mechanics",
    },
]


def safe_run(command: list[str], timeout: int = 15, text_limit: int | None = 2000) -> dict:
    try:
        completed = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        stdout = completed.stdout.strip()
        stderr = completed.stderr.strip()
        if text_limit is not None:
            stdout = stdout[:text_limit]
            stderr = stderr[:text_limit]
        return {
            "returncode": completed.returncode,
            "stdout": stdout,
            "stderr": stderr,
        }
    except Exception as exc:  # noqa: BLE001 - preserve audit failure text
        return {"returncode": None, "stdout": "", "stderr": repr(exc)}


def read_env_file_presence(path: Path) -> dict[str, bool]:
    result = {name: False for name in PROVIDER_VARS}
    if not path.exists():
        return result
    for line in path.read_text(errors="ignore").splitlines():
        match = re.match(r"\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=", line)
        if match and match.group(1) in result:
            result[match.group(1)] = True
    return result


def local_presence(repo: Path) -> dict:
    env_files = [
        Path.home() / ".codex" / "env",
        Path(".env"),
        repo / ".env",
    ]
    return {
        "commands": {name: shutil.which(name) for name in COMMANDS},
        "credential_env": {name: bool(os.environ.get(name)) for name in PROVIDER_VARS},
        "credential_files": {
            str(path): {
                "exists": path.exists(),
                "names_present": read_env_file_presence(path),
            }
            for path in env_files
        },
    }


def remote_presence(host: str) -> dict:
    script = r'''
import json, os, re, shutil
from pathlib import Path

provider_vars = __PROVIDER_VARS__
commands = __COMMANDS__
hints = __HINTS__

def env_file_presence(path):
    result = {name: False for name in provider_vars}
    p = Path(path)
    if not p.exists():
        return {"exists": False, "names_present": result}
    for line in p.read_text(errors="ignore").splitlines():
        match = re.match(r"\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=", line)
        if match and match.group(1) in result:
            result[match.group(1)] = True
    return {"exists": True, "names_present": result}

env_files = [
    "~/.codex/env",
    "/data/software-old-297g/GameEngines/GameCraftBenchRun/gamecraft-bench/.env",
]
out = {
    "commands": {name: shutil.which(name) for name in commands},
    "credential_env": {name: bool(os.environ.get(name)) for name in provider_vars},
    "credential_files": {path: env_file_presence(os.path.expanduser(path)) for path in env_files},
    "hints": {name: {"path": path, "exists": Path(path).exists()} for name, path in hints.items()},
}
print(json.dumps(out))
'''
    script = (
        script.replace("__PROVIDER_VARS__", json.dumps(PROVIDER_VARS))
        .replace("__COMMANDS__", json.dumps(COMMANDS))
        .replace("__HINTS__", json.dumps(REMOTE_HINTS))
    )
    result = safe_run(
        [
            "ssh",
            "-o",
            "BatchMode=yes",
            "-o",
            "ConnectTimeout=8",
            host,
            "python3 -c " + shlex.quote(script),
        ],
        timeout=20,
        text_limit=None,
    )
    if result["returncode"] != 0:
        return {"reachable": False, "error": result["stderr"], "raw": result}
    try:
        payload = json.loads(result["stdout"])
    except json.JSONDecodeError:
        return {"reachable": False, "error": "remote JSON parse failed", "raw": result}
    payload["reachable"] = True
    return payload


def any_credential_present(*presence_blocks: dict) -> bool:
    for block in presence_blocks:
        if any(block.get("credential_env", {}).values()):
            return True
        for file_info in block.get("credential_files", {}).values():
            if any(file_info.get("names_present", {}).values()):
                return True
    return False


def load_json(path: Path) -> dict:
    if not path.exists():
        return {"exists": False}
    return {"exists": True, **json.loads(path.read_text(encoding="utf-8"))}


def task_info(repo: Path) -> list[dict]:
    items: list[dict] = []
    for candidate in TASK_CANDIDATES:
        task_dir = repo / "tasks" / candidate["task"]
        instruction = task_dir / "instruction.md"
        task_toml = task_dir / "task.toml"
        title = ""
        if instruction.exists():
            for line in instruction.read_text(encoding="utf-8").splitlines():
                if line.startswith("# "):
                    title = line[2:].strip()
                    break
        items.append(
            {
                **candidate,
                "exists": task_dir.exists(),
                "instruction": str(instruction),
                "task_toml": str(task_toml),
                "title": title,
            }
        )
    return items


def build_runbook(remote_host: str) -> dict:
    remote_repo = REMOTE_HINTS["gamecraft_repo"]
    setup = [
        f"ssh {remote_host} 'cd {remote_repo}",
        "source .venv/bin/activate",
        f"export GAMECRAFT_BENCH_PROOT_BIN={REMOTE_HINTS['proot']}",
        f"export PATH={REMOTE_HINTS['godot_dir']}:$PATH",
        "# put provider credentials in .env or export them in this shell",
        "# then run one command below",
        "'",
    ]
    commands = {
        "codex_vessel_smoke": (
            "./scripts/run_codex_gpt_5_5.sh --ak reasoning_effort=high "
            "-p tasks/platformer-vessel-of-hallownest --no-delete"
        ),
        "codex_magnet_dash_environment_control": (
            "./scripts/run_codex_gpt_5_5.sh --ak reasoning_effort=high "
            "-p tasks/platformer-magnet-dash --no-delete"
        ),
        "claude_vessel_smoke": (
            "./scripts/run_claude_code_opus_4_7.sh --ak reasoning_effort=high "
            "-p tasks/platformer-vessel-of-hallownest --no-delete"
        ),
        "kimi_vessel_smoke": (
            "./scripts/run_kimi_code.sh -p tasks/platformer-vessel-of-hallownest --no-delete"
        ),
    }
    return {"remote_setup_lines": setup, "commands": commands}


def build_summary(args: argparse.Namespace) -> dict:
    repo = args.repo
    local = local_presence(repo)
    remote = remote_presence(args.remote_host)
    credentials_present = any_credential_present(local, remote if remote.get("reachable") else {})
    remote_hints = remote.get("hints", {}) if remote.get("reachable") else {}
    remote_core_ready = all(
        remote_hints.get(name, {}).get("exists")
        for name in ("gamecraft_repo", "harbor_venv", "python_venv", "proot", "godot_bin")
    )
    local_harbor_ready = bool(local["commands"].get("harbor"))
    generated_agent_ready = credentials_present and (local_harbor_ready or remote_core_ready)
    existing = {
        "oracle_harbor": load_json(
            Path("artifacts/external_baselines/gamecraft_magnet_dash_harbor_oracle_stub/summary.json")
        ),
        "nop_harbor": load_json(
            Path("artifacts/external_baselines/gamecraft_magnet_dash_harbor_nop_stub/summary.json")
        ),
        "credential_boundary": load_json(
            Path("artifacts/external_baselines/gamecraft_magnet_dash_harbor_nop_stub/credential_boundary.json")
        ),
    }
    missing: list[str] = []
    if not credentials_present:
        missing.append("provider_credentials")
    if not local_harbor_ready and not remote_core_ready:
        missing.append("harbor_execution_stack")
    if not repo.exists():
        missing.append("local_gamecraft_repo")
    return {
        "run_date": date.today().isoformat(),
        "remote_host": args.remote_host,
        "repo": str(repo),
        "local": local,
        "remote": remote,
        "credentials_present": credentials_present,
        "local_harbor_ready": local_harbor_ready,
        "remote_core_ready": remote_core_ready,
        "generated_agent_ready": generated_agent_ready,
        "missing_for_generated_agent_run": missing,
        "task_candidates": task_info(repo),
        "existing_evidence": existing,
        "runbook": build_runbook(args.remote_host),
        "claim_boundary": (
            "No mature external generated-agent baseline is reproduced unless "
            "generated_agent_ready is true and a Harbor job with a non-oracle "
            "coding agent produces a preserved generated project and verifier result."
        ),
    }


def render_bool(value: object) -> str:
    return "`true`" if value else "`false`"


def write_report(summary: dict, report_path: Path) -> None:
    tasks = summary["task_candidates"]
    existing = summary["existing_evidence"]
    runbook = summary["runbook"]
    lines = [
        "# GameCraft Generated-Agent Readiness Audit",
        "",
        f"Run date: {summary['run_date']}.",
        "",
        "This audit records whether the package can run the next required mature external generated-agent GameCraft baseline. It is deliberately presence-only for credentials and does not capture secret values.",
        "",
        "## Readiness Summary",
        "",
        f"- Local GameCraft repo: `{summary['repo']}`",
        f"- Remote host: `{summary['remote_host']}`",
        f"- Provider credential present locally or remotely: {render_bool(summary['credentials_present'])}",
        f"- Local Harbor on PATH: {render_bool(summary['local_harbor_ready'])}",
        f"- Remote GameCraft core stack available through recorded paths: {render_bool(summary['remote_core_ready'])}",
        f"- Ready to launch generated-agent run now: {render_bool(summary['generated_agent_ready'])}",
        f"- Missing items: `{', '.join(summary['missing_for_generated_agent_run']) or 'none'}`",
        "",
        "## Existing External Evidence Boundary",
        "",
        f"- Oracle Harbor summary exists: {render_bool(existing['oracle_harbor'].get('exists'))}",
        f"- Oracle Harbor reward: `{existing['oracle_harbor'].get('harbor_reward')}`",
        f"- Nop Harbor summary exists: {render_bool(existing['nop_harbor'].get('exists'))}",
        f"- Nop Harbor reward: `{existing['nop_harbor'].get('harbor_reward')}`",
        f"- Nop build OK: `{existing['nop_harbor'].get('build_ok')}`",
        "",
        "The existing oracle and nop artifacts prove Harbor/stub compatibility and the expected negative-control failure path. They still do not count as a mature generated-agent baseline.",
        "",
        "## Candidate Smoke Tasks",
        "",
        "| Task | Role | Exists | Title |",
        "|---|---|---:|---|",
    ]
    for task in tasks:
        lines.append(
            f"| `{task['task']}` | {task['role']} | {render_bool(task['exists'])} | {task.get('title') or ''} |"
        )
    lines.extend(
        [
            "",
            "## No-Secret Runbook",
            "",
            "Remote setup skeleton:",
            "",
            "```bash",
            *runbook["remote_setup_lines"],
            "```",
            "",
            "Generated-agent command templates:",
            "",
        ]
    )
    for name, command in runbook["commands"].items():
        lines.extend(["```bash", f"# {name}", command, "```", ""])
    lines.extend(
        [
            "## Claim Boundary",
            "",
            summary["claim_boundary"],
            "",
            "The next successful evidence packet must contain a non-oracle agent name, job result JSON, trial result JSON, generated `/workspace/game` project, verifier breakdown, replay artifacts when available, provider/model metadata, and failure logs if the agent times out or produces partial files.",
            "",
        ]
    )
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text("\n".join(lines), encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=DEFAULT_REPO)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT)
    parser.add_argument("--remote-host", default=DEFAULT_REMOTE_HOST)
    args = parser.parse_args()

    args.output_dir.mkdir(parents=True, exist_ok=True)
    summary = build_summary(args)
    summary_path = args.output_dir / "readiness.json"
    summary["summary_json"] = str(summary_path)
    summary["report"] = str(args.report)
    summary_path.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    write_report(summary, args.report)
    print(json.dumps({
        "summary_json": str(summary_path),
        "report": str(args.report),
        "generated_agent_ready": summary["generated_agent_ready"],
        "missing_for_generated_agent_run": summary["missing_for_generated_agent_run"],
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
