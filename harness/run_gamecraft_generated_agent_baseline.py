#!/usr/bin/env python3
"""Preflight and optionally launch a GameCraft generated-agent baseline.

The default mode is preflight only. It records command, task, script, and
credential-presence evidence without capturing secret values. A generated-agent
run is launched only when --execute is passed and the remote execution
environment has the required provider credential names available.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shlex
import shutil
import subprocess
from datetime import datetime
from pathlib import Path


DEFAULT_REMOTE_HOST = "ubuntu-heshi"
DEFAULT_REMOTE_REPO = "/data/software-old-297g/GameEngines/GameCraftBenchRun/gamecraft-bench"
DEFAULT_REMOTE_JOBS_ROOT = "/data/software-old-297g/GameEngines/GameCraftBenchRun/gamecraft-harbor-jobs"
DEFAULT_REMOTE_PROOT = "/data/software-old-297g/GameEngines/GameCraftBenchDeps/proot"
DEFAULT_REMOTE_GODOT_DIR = "/data/software-old-297g/GameEngines/GameCraftBenchDeps/godot"
DEFAULT_TASK = "platformer-vessel-of-hallownest"
DEFAULT_OUTPUT = Path("artifacts/external_baselines/gamecraft_generated_agent_launch_preflight")
DEFAULT_REPORT = Path("paper/gamecraft_generated_agent_launch_preflight_report.md")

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

AGENTS = {
    "codex_gpt_5_5": {
        "script": "scripts/run_codex_gpt_5_5.sh",
        "required_any": ["OPENAI_API_KEY"],
        "cli": "codex",
        "args": ["--ak", "reasoning_effort=high"],
        "model": "gpt-5.5",
    },
    "claude_opus_4_7": {
        "script": "scripts/run_claude_code_opus_4_7.sh",
        "required_any": ["ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "CLAUDE_CODE_OAUTH_TOKEN"],
        "cli": "claude",
        "args": ["--ak", "reasoning_effort=high"],
        "model": "opus-4.7",
    },
    "kimi_code": {
        "script": "scripts/run_kimi_code.sh",
        "required_any": ["KIMI_API_KEY", "MOONSHOT_API_KEY"],
        "cli": "kimi",
        "args": [],
        "model": "kimi-code",
    },
}


def run(command: list[str], timeout: int = 30, text_limit: int | None = 4000) -> dict:
    try:
        completed = subprocess.run(command, capture_output=True, text=True, timeout=timeout)
        stdout = redact(completed.stdout.strip())
        stderr = redact(completed.stderr.strip())
        if text_limit is not None:
            stdout = stdout[:text_limit]
            stderr = stderr[:text_limit]
        return {"returncode": completed.returncode, "stdout": stdout, "stderr": stderr}
    except Exception as exc:  # noqa: BLE001
        return {"returncode": None, "stdout": "", "stderr": repr(exc)}


def redact(text: str) -> str:
    for marker in ("sk-", "sk-ant-", "xai-", "ms-"):
        if marker in text:
            text = text.replace(marker, marker + "[REDACTED_PREFIX]")
    for name in PROVIDER_VARS:
        text = text.replace(os.environ.get(name, ""), "[REDACTED]") if os.environ.get(name) else text
    return text


def sha256_file(path: Path) -> str | None:
    if not path.exists() or not path.is_file():
        return None
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def local_presence(local_repo: Path, agent: dict, task: str) -> dict:
    paths = {
        "repo": local_repo,
        "script": local_repo / agent["script"],
        "task_dir": local_repo / "tasks" / task,
        "task_toml": local_repo / "tasks" / task / "task.toml",
        "instruction": local_repo / "tasks" / task / "instruction.md",
    }
    return {
        "commands": {
            "opencli": shutil.which("opencli"),
            "codex": shutil.which("codex"),
            "claude": shutil.which("claude"),
            "kimi": shutil.which("kimi"),
        },
        "credential_env_present": {name: bool(os.environ.get(name)) for name in PROVIDER_VARS},
        "paths": {
            name: {
                "path": str(path),
                "exists": path.exists(),
                "sha256": sha256_file(path) if path.is_file() else None,
            }
            for name, path in paths.items()
        },
    }


def remote_preflight(host: str, remote_repo: str, agent: dict, task: str, proot: str, godot_dir: str, jobs_root: str) -> dict:
    remote_script = r'''
import hashlib, json, os, re, shutil, socket, subprocess
from datetime import datetime
from pathlib import Path

provider_vars = __PROVIDER_VARS__
remote_repo = Path(__REMOTE_REPO__)
agent_script = __AGENT_SCRIPT__
task = __TASK__
proot = Path(__PROOT__)
godot_dir = Path(__GODOT_DIR__)
jobs_root = Path(__JOBS_ROOT__)

def sha256(path):
    p = Path(path)
    if not p.exists() or not p.is_file():
        return None
    h = hashlib.sha256()
    with p.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()

def env_file_presence(path):
    result = {name: False for name in provider_vars}
    p = Path(os.path.expanduser(path))
    if not p.exists():
        return {"exists": False, "names_present": result}
    for line in p.read_text(errors="ignore").splitlines():
        m = re.match(r"\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=", line)
        if m and m.group(1) in result:
            result[m.group(1)] = True
    return {"exists": True, "names_present": result}

def command_output(args):
    try:
        completed = subprocess.run(args, cwd=remote_repo, capture_output=True, text=True, timeout=10)
        return {"returncode": completed.returncode, "stdout": completed.stdout.strip()[:1000], "stderr": completed.stderr.strip()[:1000]}
    except Exception as exc:
        return {"returncode": None, "stdout": "", "stderr": repr(exc)}

paths = {
    "repo": remote_repo,
    "script": remote_repo / agent_script,
    "task_dir": remote_repo / "tasks" / task,
    "task_toml": remote_repo / "tasks" / task / "task.toml",
    "instruction": remote_repo / "tasks" / task / "instruction.md",
    "proot": proot,
    "godot_dir": godot_dir,
    "jobs_root": jobs_root,
    "venv_python": remote_repo / ".venv" / "bin" / "python",
    "venv_harbor": remote_repo / ".venv" / "bin" / "harbor",
}
out = {
    "host": socket.gethostname(),
    "checked_at": datetime.now().isoformat(),
    "commands": {name: shutil.which(name) for name in ["codex", "claude", "kimi", "python3", "ffmpeg", "xdotool"]},
    "credential_env_present": {name: bool(os.environ.get(name)) for name in provider_vars},
    "credential_files": {
        "~/.codex/env": env_file_presence("~/.codex/env"),
        str(remote_repo / ".env"): env_file_presence(str(remote_repo / ".env")),
    },
    "paths": {
        name: {
            "path": str(path),
            "exists": path.exists(),
            "sha256": sha256(path) if path.is_file() else None,
        }
        for name, path in paths.items()
    },
    "git_head": command_output(["git", "rev-parse", "HEAD"]),
    "harbor_version": command_output([str(remote_repo / ".venv" / "bin" / "harbor"), "--version"]),
}
print(json.dumps(out))
'''
    remote_script = (
        remote_script.replace("__PROVIDER_VARS__", json.dumps(PROVIDER_VARS))
        .replace("__REMOTE_REPO__", json.dumps(remote_repo))
        .replace("__AGENT_SCRIPT__", json.dumps(agent["script"]))
        .replace("__TASK__", json.dumps(task))
        .replace("__PROOT__", json.dumps(proot))
        .replace("__GODOT_DIR__", json.dumps(godot_dir))
        .replace("__JOBS_ROOT__", json.dumps(jobs_root))
    )
    result = run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8", host, "python3 -c " + shlex.quote(remote_script)], timeout=25, text_limit=None)
    if result["returncode"] != 0:
        return {"reachable": False, "error": result["stderr"], "raw": result}
    try:
        payload = json.loads(result["stdout"])
    except json.JSONDecodeError:
        return {"reachable": False, "error": "remote JSON parse failed", "raw": result}
    payload["reachable"] = True
    return payload


def presence_from_files(block: dict, names: list[str]) -> bool:
    for file_info in block.get("credential_files", {}).values():
        present = file_info.get("names_present", {})
        if any(present.get(name) for name in names):
            return True
    return False


def credential_ready(block: dict, required_any: list[str]) -> bool:
    env = block.get("credential_env_present", {})
    return any(env.get(name) for name in required_any) or presence_from_files(block, required_any)


def build_command(agent: dict, task: str, jobs_root: str) -> list[str]:
    return [
        "./" + agent["script"],
        *agent["args"],
        "-p",
        f"tasks/{task}",
        "--no-delete",
    ]


def run_remote_launch(host: str, remote_repo: str, command: list[str], proot: str, godot_dir: str, jobs_root: str, timeout: int) -> dict:
    safe_command = " ".join(shlex.quote(arg) for arg in command)
    shell = (
        f"cd {shlex.quote(remote_repo)} && "
        f"export GAMECRAFT_BENCH_PROOT_BIN={shlex.quote(proot)} && "
        f"export PATH={shlex.quote(godot_dir)}:$PATH && "
        f"export GAMECRAFT_BENCH_JOBS_ROOT={shlex.quote(jobs_root)} && "
        f"timeout {timeout}s {safe_command}"
    )
    return run(["ssh", host, shell], timeout=timeout + 30, text_limit=12000)


def write_report(summary: dict, path: Path) -> None:
    lines = [
        "# GameCraft Generated-Agent Launch Preflight",
        "",
        f"Run date: {summary['run_date']}.",
        "",
        "This report prepares the first non-oracle GameCraft generated-agent baseline. It records presence-only credential checks and does not store secret values.",
        "",
        "## Status",
        "",
        f"- Status: `{summary['status']}`",
        f"- Agent: `{summary['agent_name']}`",
        f"- Task: `{summary['task']}`",
        f"- Remote host: `{summary['remote_host']}`",
        f"- Remote repo: `{summary['remote_repo']}`",
        f"- Can launch now: `{summary['can_launch_now']}`",
        f"- Missing items: `{', '.join(summary['missing']) or 'none'}`",
        f"- Execute requested: `{summary['execute_requested']}`",
        "",
        "## Command Preview",
        "",
        "```bash",
        " ".join(shlex.quote(arg) for arg in summary["command_preview"]),
        "```",
        "",
        "## Evidence",
        "",
        f"- Remote git head: `{summary['remote'].get('git_head', {}).get('stdout')}`",
        f"- Remote Harbor version: `{summary['remote'].get('harbor_version', {}).get('stdout')}`",
        f"- Remote script SHA-256: `{summary['remote'].get('paths', {}).get('script', {}).get('sha256')}`",
        f"- Remote task TOML SHA-256: `{summary['remote'].get('paths', {}).get('task_toml', {}).get('sha256')}`",
        f"- Remote instruction SHA-256: `{summary['remote'].get('paths', {}).get('instruction', {}).get('sha256')}`",
        "",
        "## Claim Boundary",
        "",
        "This preflight does not count as a mature external generated-agent baseline. A baseline requires a successful non-oracle Harbor job, a preserved generated project, verifier output, model/provider metadata, and failure logs or replay artifacts.",
        "",
    ]
    if summary.get("launch_result"):
        lines.extend(
            [
                "## Launch Result",
                "",
                f"- Return code: `{summary['launch_result'].get('returncode')}`",
                "",
                "Captured stdout/stderr are stored in the JSON summary with best-effort redaction.",
                "",
            ]
        )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--agent", choices=sorted(AGENTS), default="codex_gpt_5_5")
    parser.add_argument("--task", default=DEFAULT_TASK)
    parser.add_argument("--remote-host", default=DEFAULT_REMOTE_HOST)
    parser.add_argument("--remote-repo", default=DEFAULT_REMOTE_REPO)
    parser.add_argument("--remote-jobs-root", default=DEFAULT_REMOTE_JOBS_ROOT)
    parser.add_argument("--remote-proot", default=DEFAULT_REMOTE_PROOT)
    parser.add_argument("--remote-godot-dir", default=DEFAULT_REMOTE_GODOT_DIR)
    parser.add_argument("--local-repo", type=Path, default=Path("external_repos/gamecraft-bench"))
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT)
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--timeout", type=int, default=1800)
    args = parser.parse_args()

    agent = AGENTS[args.agent]
    args.output_dir.mkdir(parents=True, exist_ok=True)
    local = local_presence(args.local_repo, agent, args.task)
    remote = remote_preflight(
        args.remote_host,
        args.remote_repo,
        agent,
        args.task,
        args.remote_proot,
        args.remote_godot_dir,
        args.remote_jobs_root,
    )
    command = build_command(agent, args.task, args.remote_jobs_root)
    required_ready = credential_ready(remote, agent["required_any"]) if remote.get("reachable") else False
    remote_paths = remote.get("paths", {}) if remote.get("reachable") else {}
    core_ready = all(
        remote_paths.get(name, {}).get("exists")
        for name in ("repo", "script", "task_dir", "task_toml", "instruction", "proot", "godot_dir", "jobs_root", "venv_harbor")
    )
    cli_ready = bool(remote.get("commands", {}).get(agent["cli"])) if remote.get("reachable") else False
    missing = []
    if not remote.get("reachable"):
        missing.append("remote_unreachable")
    if not core_ready:
        missing.append("remote_core_paths")
    if not cli_ready:
        missing.append(f"remote_{agent['cli']}_cli")
    if not required_ready:
        missing.append("remote_provider_credentials")
    can_launch = not missing
    launch_result = None
    status = "ready_preflight_only" if can_launch else "blocked_missing_remote_credentials"
    if args.execute:
        if can_launch:
            launch_result = run_remote_launch(
                args.remote_host,
                args.remote_repo,
                command,
                args.remote_proot,
                args.remote_godot_dir,
                args.remote_jobs_root,
                args.timeout,
            )
            status = "launched" if launch_result.get("returncode") == 0 else "launch_failed"
        else:
            status = "execute_requested_but_blocked"

    summary = {
        "run_date": datetime.now().date().isoformat(),
        "agent_name": args.agent,
        "agent_model": agent["model"],
        "task": args.task,
        "remote_host": args.remote_host,
        "remote_repo": args.remote_repo,
        "remote_jobs_root": args.remote_jobs_root,
        "execute_requested": args.execute,
        "can_launch_now": can_launch,
        "status": status,
        "missing": missing,
        "command_preview": command,
        "local": local,
        "remote": remote,
        "launch_result": launch_result,
        "summary_json": str(args.output_dir / "preflight.json"),
        "report": str(args.report),
    }
    (args.output_dir / "preflight.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    write_report(summary, args.report)
    print(json.dumps({k: summary[k] for k in ("status", "can_launch_now", "missing", "summary_json", "report")}, indent=2))
    return 0 if status not in {"launch_failed"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
