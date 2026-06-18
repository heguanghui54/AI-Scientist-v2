#!/usr/bin/env python3
"""Build a conservative external-baseline reproducibility audit.

The audit separates cited external systems from baselines that have actually
been reproduced under this repository's protocol. This is intentionally strict:
paper precedents are not counted as baselines until their artifacts can be run,
scored, and preserved under comparable prompts and gates.
"""

from __future__ import annotations

import json
from pathlib import Path


GAMECRAFT_SMOKE_SUMMARY = Path("artifacts/external_baselines/gamecraft_magnet_dash_oracle_smoke/summary.json")
GAMECRAFT_VERIFIER_SUMMARY = Path("artifacts/external_baselines/gamecraft_magnet_dash_verifier_stub_full/summary.json")
GAMECRAFT_HARBOR_SUMMARY = Path("artifacts/external_baselines/gamecraft_magnet_dash_harbor_oracle_stub/summary.json")
GAMECRAFT_NOP_ROOT = Path("artifacts/external_baselines/gamecraft_magnet_dash_harbor_nop_stub")
GAMECRAFT_NOP_CREDENTIAL_BOUNDARY = GAMECRAFT_NOP_ROOT / "credential_boundary.json"
GAMECRAFT_NOP_SUMMARY = GAMECRAFT_NOP_ROOT / "summary.json"
GAMECRAFT_GENERATED_AGENT_READINESS_SUMMARY = Path(
    "artifacts/external_baselines/gamecraft_generated_agent_readiness/readiness.json"
)


def gamecraft_smoke_status() -> dict:
    if not GAMECRAFT_SMOKE_SUMMARY.exists():
        return {"exists": False}
    data = json.loads(GAMECRAFT_SMOKE_SUMMARY.read_text(encoding="utf-8"))
    return {
        "exists": True,
        "task": data.get("task"),
        "commit": data.get("external_repo_commit"),
        "build_gate_passed": data.get("build_gate_passed"),
        "demo_trace_count": data.get("project_stats", {}).get("demo_trace_count"),
        "rubric_requirement_count": data.get("project_stats", {}).get("rubric_requirement_count"),
        "summary_json": str(GAMECRAFT_SMOKE_SUMMARY),
    }


def gamecraft_verifier_status() -> dict:
    if not GAMECRAFT_VERIFIER_SUMMARY.exists():
        return {"exists": False}
    data = json.loads(GAMECRAFT_VERIFIER_SUMMARY.read_text(encoding="utf-8"))
    demos = data.get("demos", [])
    return {
        "exists": True,
        "run_kind": data.get("run_kind"),
        "host": data.get("host"),
        "commit": data.get("gamecraft_commit"),
        "godot_version": data.get("godot_version"),
        "xdotool_version": data.get("xdotool_version"),
        "ffmpeg_version": data.get("ffmpeg_version"),
        "build_ok": data.get("build_ok"),
        "reward": data.get("reward"),
        "demo_count": data.get("demo_count"),
        "frame_count": sum(int(d.get("frame_count", 0)) for d in demos),
        "mp4_total_bytes": sum(int(d.get("mp4_bytes", 0)) for d in demos),
        "judge_name": data.get("judge_name"),
        "judge_model": data.get("judge_model"),
        "errors": data.get("errors", []),
        "summary_json": str(GAMECRAFT_VERIFIER_SUMMARY),
        "breakdown_json": "artifacts/external_baselines/gamecraft_magnet_dash_verifier_stub_full/output/breakdown.json",
        "judge_log_json": "artifacts/external_baselines/gamecraft_magnet_dash_verifier_stub_full/output/judge_log.json",
        "report": "paper/gamecraft_external_verifier_stub_report.md",
        "protocol_boundary": data.get("protocol_boundary"),
    }


def gamecraft_harbor_status() -> dict:
    if not GAMECRAFT_HARBOR_SUMMARY.exists():
        return {"exists": False}
    data = json.loads(GAMECRAFT_HARBOR_SUMMARY.read_text(encoding="utf-8"))
    return {
        "exists": True,
        "run_kind": data.get("run_kind"),
        "job_name": data.get("job_name"),
        "job_id": data.get("job_id"),
        "trial_name": data.get("trial_name"),
        "task_name": data.get("task_name"),
        "task_checksum": data.get("task_checksum"),
        "agent_name": data.get("agent_name"),
        "agent_version": data.get("agent_version"),
        "harbor_reward": data.get("harbor_reward"),
        "job_mean": data.get("job_mean"),
        "completed_trials": data.get("n_completed_trials"),
        "errored_trials": data.get("n_errored_trials"),
        "exception_stats": data.get("exception_stats"),
        "breakdown_reward": data.get("breakdown_reward"),
        "build_ok": data.get("build_ok"),
        "judge": data.get("judge"),
        "demo_count": data.get("demo_count"),
        "mp4_count": data.get("mp4_count"),
        "frame_count": data.get("frame_count"),
        "mp4_total_bytes": data.get("mp4_total_bytes"),
        "summary_json": str(GAMECRAFT_HARBOR_SUMMARY),
        "report": "paper/gamecraft_external_harbor_stub_report.md",
        "artifact_root": "artifacts/external_baselines/gamecraft_magnet_dash_harbor_oracle_stub",
        "protocol_boundary": data.get("protocol_boundary"),
    }


def _first_trial_dir(root: Path) -> Path | None:
    if not root.exists():
        return None
    for path in sorted(root.iterdir()):
        if path.is_dir() and path.name.startswith("platformer-magnet-dash__"):
            return path
    return None


def _safe_load_json(path: Path) -> dict:
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def gamecraft_nop_status() -> dict:
    trial_dir = _first_trial_dir(GAMECRAFT_NOP_ROOT)
    if trial_dir is None:
        return {"exists": False}
    job = _safe_load_json(GAMECRAFT_NOP_ROOT / "result.json")
    trial = _safe_load_json(trial_dir / "result.json")
    breakdown = _safe_load_json(trial_dir / "verifier" / "breakdown.json")
    ctrf = _safe_load_json(trial_dir / "verifier" / "ctrf.json")
    credential_boundary = _safe_load_json(GAMECRAFT_NOP_CREDENTIAL_BOUNDARY)
    tests_summary = ((ctrf.get("results") or {}).get("summary") or {})
    evals = ((job.get("stats") or {}).get("evals") or {})
    first_eval = next(iter(evals.values()), {})
    metrics = first_eval.get("metrics") or []
    mean = metrics[0].get("mean") if metrics else None
    status = {
        "exists": True,
        "run_kind": "gamecraft_bench_harbor_nop_stub",
        "job_name": "mvs-gamecraft-nop-harbor-stub-proot-godotpath-20260618",
        "job_id": job.get("id"),
        "trial_name": trial.get("trial_name"),
        "task_name": trial.get("task_name"),
        "task_checksum": trial.get("task_checksum"),
        "agent_name": (trial.get("agent_info") or {}).get("name"),
        "agent_version": (trial.get("agent_info") or {}).get("version"),
        "harbor_reward": ((trial.get("verifier_result") or {}).get("rewards") or {}).get("reward"),
        "job_mean": mean,
        "completed_trials": (job.get("stats") or {}).get("n_completed_trials"),
        "errored_trials": (job.get("stats") or {}).get("n_errored_trials"),
        "exception_stats": first_eval.get("exception_stats") or {},
        "build_ok": breakdown.get("build_ok"),
        "breakdown_reward": breakdown.get("reward"),
        "judge": breakdown.get("judge"),
        "ctrf_tests": tests_summary.get("tests"),
        "ctrf_passed": tests_summary.get("passed"),
        "ctrf_failed": tests_summary.get("failed"),
        "credential_boundary": credential_boundary,
        "summary_json": str(GAMECRAFT_NOP_SUMMARY),
        "report": "paper/gamecraft_external_nop_stub_report.md",
        "artifact_root": str(GAMECRAFT_NOP_ROOT),
        "protocol_boundary": "Official GameCraft nop agent through Harbor local-subprocess/proot path with stub judge; diagnostic negative control, not a generated-agent baseline.",
    }
    GAMECRAFT_NOP_SUMMARY.write_text(json.dumps(status, indent=2) + "\n", encoding="utf-8")
    return status


def gamecraft_generated_agent_readiness_status() -> dict:
    if not GAMECRAFT_GENERATED_AGENT_READINESS_SUMMARY.exists():
        return {"exists": False}
    data = json.loads(GAMECRAFT_GENERATED_AGENT_READINESS_SUMMARY.read_text(encoding="utf-8"))
    return {
        "exists": True,
        "remote_host": data.get("remote_host"),
        "credentials_present": data.get("credentials_present"),
        "local_harbor_ready": data.get("local_harbor_ready"),
        "remote_core_ready": data.get("remote_core_ready"),
        "generated_agent_ready": data.get("generated_agent_ready"),
        "missing_for_generated_agent_run": data.get("missing_for_generated_agent_run"),
        "summary_json": str(GAMECRAFT_GENERATED_AGENT_READINESS_SUMMARY),
        "report": "paper/gamecraft_generated_agent_readiness_report.md",
        "task_candidates": data.get("task_candidates", []),
        "claim_boundary": data.get("claim_boundary"),
    }


SYSTEMS = [
    {
        "system": "OpenGame",
        "citation_key": "jiang2026opengame",
        "domain": "browser games generated by agentic coding",
        "closest_role": "metric precedent",
        "direct_baseline_status": "not_reproduced",
        "comparability_gap": "Targets web games and browser execution rather than Godot Metroidvania projects with ability-gated progression graphs.",
        "minimum_adapter": "Convert the 60 prompts into browser-game tasks, run the released pipeline if available, and map build, visual-usability, and intent-alignment outputs to the artifact-gate schema without mixing scores.",
    },
    {
        "system": "GameCraft-Bench",
        "citation_key": "luo2026gamecraft",
        "domain": "complete Godot game generation benchmark",
        "closest_role": "nearest benchmark neighbor",
        "direct_baseline_status": "oracle_harbor_stub_full",
        "comparability_gap": "Godot target is close, but a direct comparison needs the same prompts, agents, build environment, and verifier mapping.",
        "minimum_adapter": "Run a GameCraft-style generated agent on the 60 Metroidvania prompts, preserve its generated Godot projects, and score them with the same graph and keypoint gates. Current milestone: one official GameCraft oracle task passes build, replay, frame sampling, and stub-judge scoring through Harbor; generated-agent outputs are not yet reproduced.",
    },
    {
        "system": "GameGen-Verifier",
        "citation_key": "jia2026gamegenverifier",
        "domain": "runtime keypoint verification for generated games",
        "closest_role": "verifier precedent",
        "direct_baseline_status": "not_a_generator_baseline",
        "comparability_gap": "It verifies generated games rather than producing a competing generation pipeline.",
        "minimum_adapter": "Use it as a verifier-comparison baseline only after independent human labels exist for the same artifact set.",
    },
    {
        "system": "Mage",
        "citation_key": "liu2026mage",
        "domain": "multi-axis evaluation of executable Unity scenes",
        "closest_role": "evaluation-axis precedent",
        "direct_baseline_status": "not_reproduced",
        "comparability_gap": "Unity executable scenes differ from full Godot Metroidvania microgames and do not share the same progression graph contract.",
        "minimum_adapter": "Run a Unity-scene generator on equivalent Metroidvania slice prompts and score compile, runtime, structural fidelity, and mechanism adherence separately.",
    },
    {
        "system": "AutoUE",
        "citation_key": "yin2026autoue",
        "domain": "Unreal Engine 3D game generation",
        "closest_role": "engine-native playtesting precedent",
        "direct_baseline_status": "not_reproduced",
        "comparability_gap": "Unreal 3D artifacts are not protocol-compatible with 2D Godot Metroidvania graph/keypoint gates.",
        "minimum_adapter": "Treat as a separate engine-port comparison with its own runtime-command evidence; do not compare raw scores directly.",
    },
    {
        "system": "Playable Game Generation / PlayGen",
        "citation_key": "yang2024playablegamegeneration",
        "domain": "interactive visual simulation",
        "closest_role": "playability and visual-quality precedent",
        "direct_baseline_status": "not_reproduced",
        "comparability_gap": "Produces simulation-style outputs rather than editable engine projects with code, graph manifests, and assets.",
        "minimum_adapter": "Use only as visual/playability context unless the output can be converted into auditable engine artifacts.",
    },
    {
        "system": "GameDevBench",
        "citation_key": "chi2026gamedevbench",
        "domain": "Godot development tasks for agents",
        "closest_role": "agentic development benchmark precedent",
        "direct_baseline_status": "not_reproduced",
        "comparability_gap": "Tasks are localized development challenges rather than full prompt-to-game generation.",
        "minimum_adapter": "Use its tasks as supplementary engineering benchmarks or run a comparable agent on full Metroidvania generation prompts.",
    },
    {
        "system": "WebGameBench",
        "citation_key": "zhang2026webgamebench",
        "domain": "browser-native game application evaluation",
        "closest_role": "human-calibrated runtime-label precedent",
        "direct_baseline_status": "not_reproduced",
        "comparability_gap": "Browser-native output and human label scales do not directly match Godot graph/keypoint evidence.",
        "minimum_adapter": "Adopt its human-label discipline for manual playtest calibration rather than comparing raw benchmark scores.",
    },
    {
        "system": "GUI Agents for Continual Game Generation",
        "citation_key": "huang2026guiagentsgamegen",
        "domain": "browser game generation with GUI-agent playtest feedback",
        "closest_role": "iterative playtest-repair precedent",
        "direct_baseline_status": "not_reproduced",
        "comparability_gap": "Browser GUI-agent trajectories differ from Godot state/keypoint injection and Metroidvania graph checks.",
        "minimum_adapter": "Run a GUI-agent repair loop against exported playable artifacts and compare trajectory labels after human calibration.",
    },
    {
        "system": "ScriptDoctor",
        "citation_key": "earle2025scriptdoctor",
        "domain": "PuzzleScript game generation with LLM tree search",
        "closest_role": "search-based game-generation precedent",
        "direct_baseline_status": "not_reproduced",
        "comparability_gap": "PuzzleScript is constrained and turn-based; direct porting would remove continuous physics, sprites, and ability gates.",
        "minimum_adapter": "Use a ScriptDoctor-style search baseline only if it outputs the same Godot artifact schema or if a separate PuzzleScript benchmark is declared.",
    },
    {
        "system": "GAVEL",
        "citation_key": "todd2024gavel",
        "domain": "Ludii board-game rule generation via evolution and LLM mutation",
        "closest_role": "quality-diversity precedent",
        "direct_baseline_status": "not_reproduced",
        "comparability_gap": "Board-game rule spaces are not comparable to engine-native 2D action-platformer artifacts.",
        "minimum_adapter": "Use for novelty/diversity methodology; do not count as a direct Metroidvania generation baseline.",
    },
]


ADMISSION_CHECKLIST = [
    "Accepts the same natural-language prompt set or a documented lossless translation.",
    "Produces executable artifacts rather than only screenshots, videos, or textual plans.",
    "Preserves source/project files, logs, assets, and build outputs for audit.",
    "Runs in a documented environment with cost, model, and seed metadata.",
    "Can be scored by build, launch, graph, mandatory keypoint, observed keypoint, completion, asset, and failure-taxonomy checks.",
    "Does not require hidden proprietary human intervention beyond the declared agent configuration.",
    "Reports failures, timeouts, and partial artifacts rather than only successful samples.",
]


def build_summary() -> dict:
    smoke_status = gamecraft_smoke_status()
    verifier_status = gamecraft_verifier_status()
    harbor_status = gamecraft_harbor_status()
    nop_status = gamecraft_nop_status()
    readiness_status = gamecraft_generated_agent_readiness_status()
    status_counts: dict[str, int] = {}
    for system in SYSTEMS:
        status_counts[system["direct_baseline_status"]] = status_counts.get(system["direct_baseline_status"], 0) + 1
    direct_reproduced = [system for system in SYSTEMS if system["direct_baseline_status"] == "reproduced"]
    return {
        "system_count": len(SYSTEMS),
        "status_counts": status_counts,
        "direct_reproduced_count": len(direct_reproduced),
        "oracle_smoke_count": 1 if smoke_status.get("exists") and smoke_status.get("build_gate_passed") else 0,
        "oracle_verifier_stub_count": 1 if verifier_status.get("exists") and verifier_status.get("build_ok") and not verifier_status.get("errors") else 0,
        "oracle_harbor_stub_count": 1 if harbor_status.get("exists") and harbor_status.get("build_ok") and harbor_status.get("harbor_reward") == 1.0 and not harbor_status.get("errored_trials") else 0,
        "nop_harbor_stub_count": 1 if nop_status.get("exists") and nop_status.get("completed_trials") == 1 and not nop_status.get("errored_trials") else 0,
        "gamecraft_oracle_smoke": smoke_status,
        "gamecraft_oracle_verifier_stub": verifier_status,
        "gamecraft_oracle_harbor_stub": harbor_status,
        "gamecraft_nop_harbor_stub": nop_status,
        "gamecraft_generated_agent_readiness": readiness_status,
        "admission_checklist": ADMISSION_CHECKLIST,
        "systems": SYSTEMS,
        "conclusion": "Current cited systems support positioning and protocol design. One GameCraft-Bench official-oracle task now passes build-gate, direct verifier replay/stub-judge checks, and full Harbor oracle/stub execution; one nop Harbor/stub diagnostic negative control also runs cleanly with reward 0.0. The generated-agent readiness audit finds the remote GameCraft core stack available but provider credentials absent. No mature external generated-agent baseline is yet reproduced under the full Metroidvania Scientist artifact protocol.",
    }


def build_report(summary: dict) -> str:
    lines = [
        "# External Baseline Reproducibility Audit",
        "",
        "This audit is a claim-boundary artifact. It records which cited game-generation or game-verification systems can be used as literature context and what would be required before any of them can be counted as a mature external baseline for Metroidvania Scientist.",
        "",
        "## Summary",
        "",
        f"- External systems audited: {summary['system_count']}",
        f"- Directly reproduced as mature protocol-compatible baselines: {summary['direct_reproduced_count']}",
        f"- External oracle/build-gate smokes passed: {summary['oracle_smoke_count']}",
        f"- External oracle verifier/stub smokes passed: {summary['oracle_verifier_stub_count']}",
        f"- External oracle Harbor/stub smokes passed: {summary['oracle_harbor_stub_count']}",
        f"- External nop Harbor/stub diagnostic controls completed: {summary['nop_harbor_stub_count']}",
        f"- Conclusion: {summary['conclusion']}",
        "",
        "## Baseline Admission Checklist",
        "",
    ]
    lines.extend(f"- {item}" for item in summary["admission_checklist"])
    lines.extend(
        [
            "",
            "## System Matrix",
            "",
            "| System | Citation | Closest role | Status | Comparability gap | Minimum adapter |",
            "|---|---|---|---|---|---|",
        ]
    )
    for system in summary["systems"]:
        lines.append(
            "| {system} | `@{citation}` | {role} | `{status}` | {gap} | {adapter} |".format(
                system=system["system"],
                citation=system["citation_key"],
                role=system["closest_role"],
                status=system["direct_baseline_status"],
                gap=system["comparability_gap"],
                adapter=system["minimum_adapter"],
            )
        )

    lines.extend(
        [
            "",
            "## External GameCraft Oracle Evidence",
            "",
        ]
    )
    smoke = summary["gamecraft_oracle_smoke"]
    verifier = summary["gamecraft_oracle_verifier_stub"]
    harbor = summary["gamecraft_oracle_harbor_stub"]
    nop = summary["gamecraft_nop_harbor_stub"]
    readiness = summary["gamecraft_generated_agent_readiness"]
    if smoke.get("exists"):
        lines.extend(
            [
                "GameCraft-Bench now has concrete official-oracle evidence under this package:",
                "",
                f"- Task: `{smoke.get('task')}`",
                f"- Commit: `{smoke.get('commit')}`",
                f"- Build gate passed: `{smoke.get('build_gate_passed')}`",
                f"- Demo traces generated: `{smoke.get('demo_trace_count')}`",
                f"- Rubric requirements: `{smoke.get('rubric_requirement_count')}`",
                f"- Summary JSON: `{smoke.get('summary_json')}`",
                f"- Report: `paper/gamecraft_external_baseline_smoke_report.md`",
            ]
        )
        if verifier.get("exists"):
            lines.extend(
                [
                    "",
                    "The oracle project also passes the direct GameCraft verifier replay path with the official stub judge:",
                    "",
                    f"- Host: `{verifier.get('host')}`",
                    f"- Godot: `{verifier.get('godot_version')}`",
                    f"- Build OK: `{verifier.get('build_ok')}`",
                    f"- Replayed demos: `{verifier.get('demo_count')}`",
                    f"- Sampled frames: `{verifier.get('frame_count')}`",
                    f"- MP4 total bytes: `{verifier.get('mp4_total_bytes')}`",
                    f"- Stub reward: `{verifier.get('reward')}`",
                    f"- Judge: `{verifier.get('judge_name')}` model `{verifier.get('judge_model')}`",
                    f"- Errors: `{verifier.get('errors')}`",
                    f"- Summary JSON: `{verifier.get('summary_json')}`",
                    f"- Report: `{verifier.get('report')}`",
                    "",
                    "This is still not counted as a mature external-agent baseline because it runs the official oracle reference solution for one GameCraft task, uses a deterministic stub judge, and does not produce generated-agent outputs. It is a stronger compatibility milestone than the build-only smoke, not evidence that Metroidvania Scientist outperforms GameCraft-Bench agents.",
                ]
            )
        if harbor.get("exists"):
            lines.extend(
                [
                    "",
                    "The same oracle task also passes the full Harbor job path with the stub judge:",
                    "",
                    f"- Job: `{harbor.get('job_name')}`",
                    f"- Trial: `{harbor.get('trial_name')}`",
                    f"- Agent: `{harbor.get('agent_name')}` version `{harbor.get('agent_version')}`",
                    f"- Completed trials: `{harbor.get('completed_trials')}`",
                    f"- Errored trials: `{harbor.get('errored_trials')}`",
                    f"- Harbor reward: `{harbor.get('harbor_reward')}`",
                    f"- Build OK: `{harbor.get('build_ok')}`",
                    f"- Replayed demos: `{harbor.get('demo_count')}`",
                    f"- Replay MP4s: `{harbor.get('mp4_count')}`",
                    f"- Sampled frames: `{harbor.get('frame_count')}`",
                    f"- Summary JSON: `{harbor.get('summary_json')}`",
                    f"- Report: `{harbor.get('report')}`",
                    "",
                    "This upgrades the GameCraft milestone from direct verifier compatibility to Harbor-orchestrated oracle compatibility. It still is not counted as a mature external generated-agent baseline because the agent is GameCraft's official oracle and the judge is deterministic stub scoring.",
                ]
            )
        if nop.get("exists"):
            lines.extend(
                [
                    "",
                    "A non-oracle `nop` diagnostic control also runs through the same Harbor/proot/stub path:",
                    "",
                    f"- Job: `{nop.get('job_name')}`",
                    f"- Trial: `{nop.get('trial_name')}`",
                    f"- Agent: `{nop.get('agent_name')}` version `{nop.get('agent_version')}`",
                    f"- Completed trials: `{nop.get('completed_trials')}`",
                    f"- Errored trials: `{nop.get('errored_trials')}`",
                    f"- Harbor reward: `{nop.get('harbor_reward')}`",
                    f"- Build OK: `{nop.get('build_ok')}`",
                    f"- CTRF tests passed/failed: `{nop.get('ctrf_passed')}` / `{nop.get('ctrf_failed')}`",
                    f"- Summary JSON: `{nop.get('summary_json')}`",
                    f"- Report: `{nop.get('report')}`",
                    "",
                    "This is a diagnostic negative control, not a generated-agent baseline. It proves the non-oracle Harbor path can complete and records the expected failure mode when no project is produced.",
                ]
            )
        if readiness.get("exists"):
            lines.extend(
                [
                    "",
                    "A generated-agent readiness audit records the current blocker for moving from oracle/nop evidence to a real coding-agent baseline:",
                    "",
                    f"- Remote host: `{readiness.get('remote_host')}`",
                    f"- Remote GameCraft core stack available: `{readiness.get('remote_core_ready')}`",
                    f"- Provider credentials present: `{readiness.get('credentials_present')}`",
                    f"- Ready to launch generated-agent run now: `{readiness.get('generated_agent_ready')}`",
                    f"- Missing items: `{readiness.get('missing_for_generated_agent_run')}`",
                    f"- Summary JSON: `{readiness.get('summary_json')}`",
                    f"- Report: `{readiness.get('report')}`",
                    "",
                    "The closest smoke target is `platformer-vessel-of-hallownest`, a GameCraft platformer/metroidvania-style task. The audit preserves no-secret command templates for Codex, Claude, and Kimi wrappers, but no wrapper can be counted until provider credentials are available and a non-oracle Harbor job produces a generated project plus verifier results.",
                ]
            )
        elif not verifier.get("exists"):
            lines.extend(
                [
                    "",
                    "This is not counted as a mature external-agent baseline because it runs the official oracle reference solution for one task and checks the build gate only. Full replay, Harbor job execution, multimodal/stub judging, and generated-agent outputs remain future reproduction work.",
                ]
            )
    else:
        lines.append("No external oracle smoke has been recorded yet.")

    lines.extend(
        [
            "",
            "## Manuscript Boundary",
            "",
            "The current manuscript may cite these systems as precedents for executable artifact evaluation, keypoint verification, human calibration, search, engine-native playtesting, or novelty/diversity. It must not state that Metroidvania Scientist outperforms these systems until a protocol-compatible reproduction exists.",
            "",
            "The existing executed comparisons remain internal or sidecar comparisons: one-shot, no-graph, no-keypoint, generic game-agent scaffold, and bounded verifier-repair search. These are useful controls, but they do not replace mature external baselines.",
            "",
            "## Next External-Baseline Work",
            "",
            "1. Add provider credentials to the checked environment, then run a credential-backed generated-agent GameCraft task using the stable oracle Harbor path and nop diagnostic path as environment controls.",
            "2. Convert the 60 Metroidvania prompts into the selected external system's input format and preserve the conversion map.",
            "3. Run at least a smoke subset before the full 60 x 3 seed protocol.",
            "4. Score generated artifacts with this repository's build, graph, keypoint, completion, asset, and failure-taxonomy checks where protocol-compatible.",
            "5. Report incompatibilities and credential/tooling gaps as explicit missing-data fields instead of assigning synthetic zeroes.",
            "",
        ]
    )
    return "\n".join(lines)


def build_verifier_report(summary: dict) -> str:
    smoke = summary["gamecraft_oracle_smoke"]
    verifier = summary["gamecraft_oracle_verifier_stub"]
    lines = [
        "# GameCraft-Bench External Verifier Stub Smoke",
        "",
        "This report records the stronger GameCraft-Bench reproduction milestone after the initial oracle build-gate smoke. It runs the official `platformer-magnet-dash` oracle project through GameCraft-Bench's direct `score_project` verifier path on the Ubuntu machine with user-space replay dependencies and the deterministic stub judge.",
        "",
        "## Summary",
        "",
        f"- External repo commit: `{verifier.get('commit')}`",
        f"- Task: `{smoke.get('task')}`",
        f"- Host: `{verifier.get('host')}`",
        f"- Godot version: `{verifier.get('godot_version')}`",
        f"- xdotool: `{verifier.get('xdotool_version')}`",
        f"- ffmpeg: `{verifier.get('ffmpeg_version')}`",
        f"- Build OK: `{verifier.get('build_ok')}`",
        f"- Replayed demos: `{verifier.get('demo_count')}`",
        f"- Sampled frames: `{verifier.get('frame_count')}`",
        f"- MP4 total bytes: `{verifier.get('mp4_total_bytes')}`",
        f"- Stub judge: `{verifier.get('judge_name')}` model `{verifier.get('judge_model')}`",
        f"- Stub reward: `{verifier.get('reward')}`",
        f"- Errors: `{verifier.get('errors')}`",
        "",
        "## Evidence Files",
        "",
        f"- Summary JSON: `{verifier.get('summary_json')}`",
        f"- Breakdown JSON: `{verifier.get('breakdown_json')}`",
        f"- Judge log JSON: `{verifier.get('judge_log_json')}`",
        "- Replay videos and sampled frames: `artifacts/external_baselines/gamecraft_magnet_dash_verifier_stub_full/output/demos/`",
        "- Build log: `artifacts/external_baselines/gamecraft_magnet_dash_verifier_stub_full/output/build.log`",
        "- Adapted remote rubric copy: `artifacts/external_baselines/gamecraft_magnet_dash_verifier_stub_full/rubric.remote.json`",
        "",
        "## Protocol Boundary",
        "",
        "This is stronger than the build-gate-only smoke because it launches Godot under Xvfb, records five replay MP4s with ffmpeg, samples frames, writes the verifier breakdown, and applies the GameCraft-Bench stub judge across all rubric requirements.",
        "",
        "It is still not a mature external generated-agent baseline. The project is the official oracle reference output, the judge is a deterministic stub, and this run calls the direct verifier rather than the full Harbor job orchestration. The result should be used as compatibility and reproducibility evidence, not as a comparative performance result. The Harbor-orchestrated oracle run is recorded in `paper/gamecraft_external_harbor_stub_report.md`.",
        "",
        "## Next Reproduction Step",
        "",
        "1. Add a generated-agent GameCraft task run using the stable oracle Harbor path as the environment template.",
        "2. Preserve the generated project, Harbor job folder, verifier outputs, replay videos, and agent logs.",
        "3. Only then map GameCraft outputs into the Metroidvania Scientist external-baseline admission checklist.",
        "",
    ]
    return "\n".join(lines)


def build_harbor_report(summary: dict) -> str:
    smoke = summary["gamecraft_oracle_smoke"]
    harbor = summary["gamecraft_oracle_harbor_stub"]
    lines = [
        "# GameCraft-Bench External Harbor Stub Smoke",
        "",
        "This report records the first full Harbor-orchestrated GameCraft-Bench reproduction milestone for Metroidvania Scientist. It runs the official `platformer-magnet-dash` oracle agent through GameCraft-Bench's `scripts/run.sh` wrapper, the Harbor `LocalSubprocessEnvironment`, a no-sudo proot path adapter, Godot 4.6.2, and the deterministic stub judge.",
        "",
        "## Summary",
        "",
        f"- Task: `{smoke.get('task')}`",
        f"- Harbor job: `{harbor.get('job_name')}`",
        f"- Job ID: `{harbor.get('job_id')}`",
        f"- Trial: `{harbor.get('trial_name')}`",
        f"- Task checksum: `{harbor.get('task_checksum')}`",
        f"- Agent: `{harbor.get('agent_name')}` version `{harbor.get('agent_version')}`",
        f"- Completed trials: `{harbor.get('completed_trials')}`",
        f"- Errored trials: `{harbor.get('errored_trials')}`",
        f"- Harbor reward: `{harbor.get('harbor_reward')}`",
        f"- Job mean: `{harbor.get('job_mean')}`",
        f"- Build OK: `{harbor.get('build_ok')}`",
        f"- Judge: `{harbor.get('judge')}`",
        f"- Replayed demos: `{harbor.get('demo_count')}`",
        f"- Replay MP4s: `{harbor.get('mp4_count')}`",
        f"- Sampled frames: `{harbor.get('frame_count')}`",
        f"- MP4 total bytes: `{harbor.get('mp4_total_bytes')}`",
        "",
        "## Evidence Files",
        "",
        f"- Summary JSON: `{harbor.get('summary_json')}`",
        f"- Artifact root: `{harbor.get('artifact_root')}`",
        "- Harbor job result: `artifacts/external_baselines/gamecraft_magnet_dash_harbor_oracle_stub/result.json`",
        "- Trial result: `artifacts/external_baselines/gamecraft_magnet_dash_harbor_oracle_stub/platformer-magnet-dash__JZEkKek/result.json`",
        "- Agent oracle log: `artifacts/external_baselines/gamecraft_magnet_dash_harbor_oracle_stub/platformer-magnet-dash__JZEkKek/agent/oracle.txt`",
        "- Verifier reward: `artifacts/external_baselines/gamecraft_magnet_dash_harbor_oracle_stub/platformer-magnet-dash__JZEkKek/verifier/reward.txt`",
        "- Verifier breakdown: `artifacts/external_baselines/gamecraft_magnet_dash_harbor_oracle_stub/platformer-magnet-dash__JZEkKek/verifier/breakdown.json`",
        "- Replay videos and sampled frames: `artifacts/external_baselines/gamecraft_magnet_dash_harbor_oracle_stub/platformer-magnet-dash__JZEkKek/verifier/demos/`",
        "",
        "## Environment Adapter",
        "",
        "The Ubuntu host does not permit creating root-level mount targets such as `/workspace` and `/logs` in a rootless user namespace. To preserve GameCraft-Bench's container-style path contract without sudo, the local environment now supports `GAMECRAFT_BENCH_PROOT_BIN`, which binds the sandbox directories with user-space proot. A `godot` symlink in the user-space replay-tools directory lets the official rubric command resolve `godot` by name.",
        "",
        "## Protocol Boundary",
        "",
        "This is stronger than the direct verifier smoke because Harbor executes the oracle agent, collects trial artifacts, runs the verifier, and reads `reward.txt` through its normal job/result machinery.",
        "",
        "It is still not a mature external generated-agent baseline. The agent is GameCraft-Bench's official oracle, and the judge is the deterministic stub. The result proves Harbor compatibility for one official task; it does not show comparative performance against GameCraft-Bench generated-agent runs.",
        "",
        "## Next Reproduction Step",
        "",
        "1. Run a generated-agent GameCraft task after deciding which local or API-backed agent is acceptable for cost and credential boundaries.",
        "2. Preserve the generated project, Harbor job folder, verifier output, and any agent logs.",
        "3. Only then evaluate whether the external generated output can be mapped to the Metroidvania Scientist admission checklist.",
        "",
    ]
    return "\n".join(lines)


def build_nop_report(summary: dict) -> str:
    nop = summary["gamecraft_nop_harbor_stub"]
    credential = nop.get("credential_boundary") or {}
    lines = [
        "# GameCraft-Bench External Nop Stub Diagnostic",
        "",
        "This report records the first non-oracle GameCraft-Bench Harbor run in the package. It uses GameCraft-Bench's built-in `nop` agent on the official `platformer-magnet-dash` task, with the same local-subprocess/proot environment and deterministic stub judge used by the successful oracle Harbor run.",
        "",
        "## Summary",
        "",
        f"- Harbor job: `{nop.get('job_name')}`",
        f"- Job ID: `{nop.get('job_id')}`",
        f"- Trial: `{nop.get('trial_name')}`",
        f"- Task: `{nop.get('task_name')}`",
        f"- Task checksum: `{nop.get('task_checksum')}`",
        f"- Agent: `{nop.get('agent_name')}` version `{nop.get('agent_version')}`",
        f"- Completed trials: `{nop.get('completed_trials')}`",
        f"- Errored trials: `{nop.get('errored_trials')}`",
        f"- Harbor reward: `{nop.get('harbor_reward')}`",
        f"- Job mean: `{nop.get('job_mean')}`",
        f"- Build OK: `{nop.get('build_ok')}`",
        f"- Breakdown reward: `{nop.get('breakdown_reward')}`",
        f"- Judge: `{nop.get('judge')}`",
        f"- CTRF tests: `{nop.get('ctrf_tests')}` total, `{nop.get('ctrf_passed')}` passed, `{nop.get('ctrf_failed')}` failed",
        "",
        "## Evidence Files",
        "",
        f"- Summary JSON: `{nop.get('summary_json')}`",
        f"- Artifact root: `{nop.get('artifact_root')}`",
        "- Harbor job result: `artifacts/external_baselines/gamecraft_magnet_dash_harbor_nop_stub/result.json`",
        "- Trial result: `artifacts/external_baselines/gamecraft_magnet_dash_harbor_nop_stub/platformer-magnet-dash__vhjwi6b/result.json`",
        "- Verifier reward: `artifacts/external_baselines/gamecraft_magnet_dash_harbor_nop_stub/platformer-magnet-dash__vhjwi6b/verifier/reward.txt`",
        "- Verifier breakdown: `artifacts/external_baselines/gamecraft_magnet_dash_harbor_nop_stub/platformer-magnet-dash__vhjwi6b/verifier/breakdown.json`",
        "- Build log: `artifacts/external_baselines/gamecraft_magnet_dash_harbor_nop_stub/platformer-magnet-dash__vhjwi6b/verifier/build.log`",
        "- Credential/tool boundary: `artifacts/external_baselines/gamecraft_magnet_dash_harbor_nop_stub/credential_boundary.json`",
        "",
        "## Observed Failure Mode",
        "",
        "The `nop` agent completed without Harbor exceptions but produced no `/workspace/game` project. The verifier therefore failed the build check, skipped demo scoring, and assigned reward 0.0. This is the expected behavior for a do-nothing control.",
        "",
        "## Credential And Tool Boundary",
        "",
        f"- Remote Codex CLI present: `{credential.get('codex_cli_present')}`",
        f"- Remote Claude CLI present: `{credential.get('claude_cli_present')}`",
        f"- Remote Kimi CLI present: `{credential.get('kimi_cli_present')}`",
        f"- OpenAI API key present: `{credential.get('openai_api_key_present')}`",
        f"- Anthropic API key/token present: `{credential.get('anthropic_key_or_token_present')}`",
        f"- Kimi/Moonshot API key present: `{credential.get('kimi_or_moonshot_key_present')}`",
        "",
        "The credential-backed coding-agent wrappers in GameCraft-Bench require API keys or provider tokens. Because those credentials are not present in the checked environment, this run is not a generated-agent baseline. It is a diagnostic control that proves the non-oracle Harbor path and negative scoring path are reproducible.",
        "",
        "## Protocol Boundary",
        "",
        "This report must not be cited as evidence that a generated model performs poorly. It only establishes that the benchmark harness, proot path, verifier, and stub-judge scoring can run a non-oracle control to completion and preserve the expected failing artifacts.",
        "",
    ]
    return "\n".join(lines)


def main() -> int:
    json_path = Path("paper/results/external_baseline_reproducibility_audit.json")
    report_path = Path("paper/external_baseline_reproducibility_audit.md")
    verifier_report_path = Path("paper/gamecraft_external_verifier_stub_report.md")
    harbor_report_path = Path("paper/gamecraft_external_harbor_stub_report.md")
    nop_report_path = Path("paper/gamecraft_external_nop_stub_report.md")
    summary = build_summary()
    json_path.parent.mkdir(parents=True, exist_ok=True)
    json_path.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    report_path.write_text(build_report(summary), encoding="utf-8")
    verifier_report_path.write_text(build_verifier_report(summary), encoding="utf-8")
    harbor_report_path.write_text(build_harbor_report(summary), encoding="utf-8")
    nop_report_path.write_text(build_nop_report(summary), encoding="utf-8")
    print(f"Wrote {report_path}, {verifier_report_path}, {harbor_report_path}, {nop_report_path}, and {json_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
