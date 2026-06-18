from __future__ import annotations

import argparse
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

try:
    from harness.run_game_node import read_jsonl, run_node, write_json
except ModuleNotFoundError:
    from run_game_node import read_jsonl, run_node, write_json


SYSTEM_VARIANT = "generic_game_agent"
SYSTEM_DESCRIPTION = (
    "Reusable generic Godot platformer scaffold with movement, pickups, exit, "
    "and generated assets, but without Metroidvania-specific ability-gate semantics"
)


def summarize(reports: list[dict[str, Any]]) -> dict[str, Any]:
    hard_gate_passes = sum(1 for item in reports if all(item["hard_gates"].values()))
    build_passes = sum(1 for item in reports if item["hard_gates"].get("build_gate"))
    launch_passes = sum(1 for item in reports if item["hard_gates"].get("launch_gate"))
    graph_passes = sum(1 for item in reports if item["hard_gates"].get("graph_gate"))
    mandatory_keypoint_passes = sum(1 for item in reports if item["hard_gates"].get("mandatory_keypoint_gate"))
    return {
        "system_variant": SYSTEM_VARIANT,
        "system_description": SYSTEM_DESCRIPTION,
        "nodes": len(reports),
        "seeds": sorted({item["seed"] for item in reports}),
        "hard_gate_passes": hard_gate_passes,
        "hard_gate_pass_rate": round(hard_gate_passes / max(1, len(reports)), 4),
        "build_gate_passes": build_passes,
        "launch_gate_passes": launch_passes,
        "graph_gate_passes": graph_passes,
        "mandatory_keypoint_gate_passes": mandatory_keypoint_passes,
        "mean_game_score": round(sum(item["game_score"] for item in reports) / max(1, len(reports)), 4),
        "mean_observed_keypoint_pass_rate": round(
            sum(item["observed_keypoint_pass_rate"] for item in reports) / max(1, len(reports)), 4
        ),
        "mean_completion_rate": round(
            sum(item["component_scores"]["completion_rate"] for item in reports) / max(1, len(reports)), 4
        ),
        "failure_class_counts": failure_counts(reports),
    }


def failure_counts(reports: list[dict[str, Any]]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for report in reports:
        for failure in report.get("failure_taxonomy", []):
            label = failure.get("class", "unknown")
            counts[label] = counts.get(label, 0) + 1
    return dict(sorted(counts.items()))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--prompt", default="prompts/expanded_benchmark_prompts.jsonl")
    parser.add_argument("--hidden-verifier", default="prompts/expanded_hidden_verifier_specs.jsonl")
    parser.add_argument("--output-dir", default="artifacts/generic_game_agent_baseline")
    parser.add_argument("--seeds", type=int, default=3)
    parser.add_argument("--use-generated-assets", action="store_true")
    parser.add_argument("--unique-suite-seeds", action="store_true")
    args = parser.parse_args()

    prompts = read_jsonl(Path(args.prompt))
    out_dir = Path(args.output_dir)
    nodes_dir = out_dir / "nodes"
    nodes_dir.mkdir(parents=True, exist_ok=True)
    reports: list[dict[str, Any]] = []

    for seed_index in range(1, args.seeds + 1):
        for prompt_index, prompt in enumerate(prompts, start=1):
            seed = (
                200000 + seed_index * 10000 + prompt_index * 10 + 5
                if args.unique_suite_seeds
                else 2000 + seed_index * 100 + prompt_index
            )
            node_dir = (
                nodes_dir
                / prompt["prompt_id"]
                / f"seed_{seed_index:02d}"
                / f"node_{prompt_index:02d}_{seed_index:02d}_05_{SYSTEM_VARIANT}"
            )
            node_args = SimpleNamespace(
                prompt=args.prompt,
                hidden_verifier=args.hidden_verifier,
                node_dir=str(node_dir),
                stage="generic_game_agent_baseline",
                seed=seed,
                prompt_id=prompt["prompt_id"],
                use_placeholder_art=False,
                use_generated_assets=args.use_generated_assets,
                system_variant=SYSTEM_VARIANT,
            )
            report = run_node(node_args)
            report["system_description"] = SYSTEM_DESCRIPTION
            report["suite_seed_index"] = seed_index
            reports.append(report)

    summary = {
        "prompt_count": len(prompts),
        "seed_count": args.seeds,
        "system_variant": SYSTEM_VARIANT,
        "system_description": SYSTEM_DESCRIPTION,
        "nodes_completed": len(reports),
        "use_generated_assets": bool(args.use_generated_assets),
        "unique_suite_seeds": bool(args.unique_suite_seeds),
        "system_summary": summarize(reports),
        "reports": [
            {
                "node_id": report["node_id"],
                "prompt_id": report["prompt_id"],
                "system_variant": report["system_variant"],
                "seed": report["seed"],
                "suite_seed_index": report["suite_seed_index"],
                "game_score": report["game_score"],
                "hard_gates": report["hard_gates"],
                "observed_keypoint_pass_rate": report["observed_keypoint_pass_rate"],
                "completion_rate": report["component_scores"]["completion_rate"],
                "failure_taxonomy": report["failure_taxonomy"],
            }
            for report in reports
        ],
    }
    write_json(out_dir / "summary.json", summary)
    print(json.dumps(summary, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
