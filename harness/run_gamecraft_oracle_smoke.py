#!/usr/bin/env python3
"""Run a first external GameCraft-Bench oracle smoke.

This is not a full Harbor reproduction. It is the smallest protocol-compatible
step that produces an external Godot task artifact from GameCraft-Bench's own
oracle solution, then checks the official build gate. The result is preserved
as evidence for the first external-baseline reproduction milestone.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
from pathlib import Path


DEFAULT_REPO = Path("external_repos/gamecraft-bench")
DEFAULT_TASK = "platformer-magnet-dash"
DEFAULT_OUTPUT = Path("artifacts/external_baselines/gamecraft_magnet_dash_oracle_smoke")
DEFAULT_REPORT = Path("paper/gamecraft_external_baseline_smoke_report.md")


def run(command: list[str], *, cwd: Path | None = None, env: dict[str, str] | None = None, timeout: int = 60) -> dict:
    completed = subprocess.run(
        command,
        cwd=cwd,
        env=env,
        text=True,
        capture_output=True,
        timeout=timeout,
    )
    return {
        "command": command,
        "cwd": str(cwd) if cwd else None,
        "returncode": completed.returncode,
        "stdout": completed.stdout,
        "stderr": completed.stderr,
    }


def git_head(repo: Path) -> str | None:
    result = run(["git", "rev-parse", "HEAD"], cwd=repo)
    if result["returncode"] != 0:
        return None
    return result["stdout"].strip()


def copy_task_metadata(task_dir: Path, output_dir: Path) -> None:
    metadata_dir = output_dir / "task_metadata"
    metadata_dir.mkdir(parents=True, exist_ok=True)
    for name in ("instruction.md", "task.toml"):
        source = task_dir / name
        if source.exists():
            shutil.copy2(source, metadata_dir / name)
    tests_dir = metadata_dir / "tests"
    tests_dir.mkdir(exist_ok=True)
    for source in (task_dir / "tests").glob("*"):
        if source.is_file():
            shutil.copy2(source, tests_dir / source.name)


def run_oracle(task_dir: Path, output_dir: Path) -> dict:
    workspace_dir = output_dir / "workspace"
    game_dir = workspace_dir / "game"
    workspace_dir.mkdir(parents=True, exist_ok=True)

    solve_source = task_dir / "solution" / "solve.sh"
    patched_solve = output_dir / "gamecraft_oracle_solve_patched.sh"
    solve_text = solve_source.read_text(encoding="utf-8")
    patched_solve.write_text(
        solve_text.replace("/workspace", str(workspace_dir.resolve())),
        encoding="utf-8",
    )
    patched_solve.chmod(0o755)

    result = run(["bash", str(patched_solve.resolve())], cwd=output_dir, timeout=60)
    result["patched_solve"] = str(patched_solve)
    result["game_dir"] = str(game_dir)
    return result


def run_build_gate(task_dir: Path, game_dir: Path, output_dir: Path, godot_bin: str) -> dict:
    rubric = json.loads((task_dir / "tests" / "rubric.json").read_text(encoding="utf-8"))
    raw_command = rubric["build_check"]["cmd"]
    command = raw_command.replace("/workspace/game", str(game_dir.resolve()))
    env = {**os.environ, "GODOT_SILENCE_ROOT_WARNING": "1"}
    result = run(command.split(), cwd=output_dir, env=env, timeout=45)
    result["rubric_command"] = raw_command
    result["adapted_command"] = command
    result["description"] = rubric["build_check"].get("description", "")
    return result


def collect_project_stats(game_dir: Path, task_dir: Path) -> dict:
    rubric = json.loads((task_dir / "tests" / "rubric.json").read_text(encoding="utf-8"))
    demo_outputs = sorted((game_dir / "demo_outputs").glob("*.json"))
    script_files = sorted((game_dir / "scripts").glob("*.gd"))
    return {
        "project_godot_exists": (game_dir / "project.godot").exists(),
        "main_scene_exists": (game_dir / "Main.tscn").exists(),
        "gdscript_files": [str(path.relative_to(game_dir)) for path in script_files],
        "demo_trace_count": len(demo_outputs),
        "demo_traces": [str(path.relative_to(game_dir)) for path in demo_outputs],
        "rubric_requirement_count": len(rubric.get("requirements", [])),
        "rubric_categories": [
            {"name": category.get("name"), "items": category.get("items", [])}
            for category in rubric.get("categories", [])
        ],
    }


def write_report(summary: dict, report_path: Path) -> None:
    lines = [
        "# GameCraft-Bench External Oracle Smoke",
        "",
        "This report records the first concrete external-baseline reproduction step for Metroidvania Scientist. It uses GameCraft-Bench as the closest Godot-native external target and runs one official oracle solution into a local artifact sandbox.",
        "",
        "## Summary",
        "",
        f"- External repo: `{summary['external_repo']}`",
        f"- Git commit: `{summary['external_repo_commit']}`",
        f"- Task: `{summary['task']}`",
        f"- Output root: `{summary['output_root']}`",
        f"- Godot version: `{summary['godot_version']}`",
        f"- Oracle generation exit code: `{summary['oracle_result']['returncode']}`",
        f"- Build gate exit code: `{summary['build_gate_result']['returncode']}`",
        f"- Build gate passed: `{summary['build_gate_passed']}`",
        f"- Demo traces generated: `{summary['project_stats']['demo_trace_count']}`",
        f"- Rubric requirements: `{summary['project_stats']['rubric_requirement_count']}`",
        "",
        "## Evidence Files",
        "",
        f"- Summary JSON: `{summary['summary_json']}`",
        f"- Generated GameCraft project: `{summary['generated_game_dir']}`",
        f"- Task metadata copy: `{summary['output_root']}/task_metadata/`",
        f"- Oracle stdout: `{summary['output_root']}/oracle_stdout.txt`",
        f"- Oracle stderr: `{summary['output_root']}/oracle_stderr.txt`",
        f"- Build stdout: `{summary['output_root']}/build_gate_stdout.txt`",
        f"- Build stderr: `{summary['output_root']}/build_gate_stderr.txt`",
        "",
        "## Protocol Boundary",
        "",
        "This is a real external artifact smoke, but it is not yet a full mature external-agent baseline. It runs GameCraft-Bench's official oracle reference solution for one task and confirms the official build gate on the generated Godot project. The full GameCraft verifier also replays demo traces and applies a multimodal judge through Harbor; that remains a later reproduction step because Harbor is not installed in this workspace and the replay stack requires Xvfb, xdotool, and ffmpeg infrastructure.",
        "",
        "The result upgrades the external-baseline status from audit-only to first external oracle smoke. It should be reported as an acquisition and compatibility milestone, not as evidence that Metroidvania Scientist beats GameCraft-Bench agents.",
        "",
        "## Next Reproduction Step",
        "",
        "1. Install Harbor and the GameCraft replay dependencies in a Linux environment.",
        "2. Run `./scripts/run.sh -p tasks/platformer-magnet-dash --agent oracle` with `GAMECRAFT_BENCH_JUDGE=stub` to exercise the full replay/verifier path without paid API calls.",
        "3. Add a no-op or Codex-agent GameCraft run only after the oracle path is fully reproducible.",
        "4. Map the resulting GameCraft artifacts into the Metroidvania Scientist artifact schema without pretending the rubrics are identical.",
        "",
    ]
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text("\n".join(lines), encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=DEFAULT_REPO)
    parser.add_argument("--task", default=DEFAULT_TASK)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT)
    parser.add_argument("--godot-bin", default=shutil.which("godot") or "godot")
    args = parser.parse_args()

    repo = args.repo
    task_dir = repo / "tasks" / args.task
    output_dir = args.output_dir
    if output_dir.exists():
        shutil.rmtree(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    copy_task_metadata(task_dir, output_dir)

    godot_version = run([args.godot_bin, "--version"], timeout=15)
    oracle_result = run_oracle(task_dir, output_dir)
    game_dir = output_dir / "workspace" / "game"
    build_gate_result = run_build_gate(task_dir, game_dir, output_dir, args.godot_bin)

    (output_dir / "oracle_stdout.txt").write_text(oracle_result["stdout"], encoding="utf-8")
    (output_dir / "oracle_stderr.txt").write_text(oracle_result["stderr"], encoding="utf-8")
    (output_dir / "build_gate_stdout.txt").write_text(build_gate_result["stdout"], encoding="utf-8")
    (output_dir / "build_gate_stderr.txt").write_text(build_gate_result["stderr"], encoding="utf-8")

    summary_json = output_dir / "summary.json"
    summary = {
        "external_repo": str(repo),
        "external_repo_commit": git_head(repo),
        "task": args.task,
        "output_root": str(output_dir),
        "summary_json": str(summary_json),
        "generated_game_dir": str(game_dir),
        "godot_bin": args.godot_bin,
        "godot_version": godot_version["stdout"].strip() or godot_version["stderr"].strip(),
        "oracle_result": {
            key: oracle_result[key]
            for key in ("command", "returncode", "patched_solve", "game_dir")
        },
        "build_gate_result": {
            key: build_gate_result[key]
            for key in ("command", "returncode", "rubric_command", "adapted_command", "description")
        },
        "build_gate_passed": build_gate_result["returncode"] == 0,
        "project_stats": collect_project_stats(game_dir, task_dir),
        "limitations": [
            "Runs the official oracle solution for one GameCraft task, not a generated agent output.",
            "Checks the official build gate only; full replay and multimodal judging require Harbor plus Xvfb/xdotool/ffmpeg infrastructure.",
            "Uses local Godot 4.6.3, while GameCraft-Bench documents Godot 4.6.2 for pinned reproduction.",
        ],
    }
    summary_json.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    write_report(summary, args.report)

    print(json.dumps({
        "summary": str(summary_json),
        "report": str(args.report),
        "build_gate_passed": summary["build_gate_passed"],
        "oracle_exit": oracle_result["returncode"],
        "build_gate_exit": build_gate_result["returncode"],
    }, indent=2))
    return 0 if summary["build_gate_passed"] and oracle_result["returncode"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
