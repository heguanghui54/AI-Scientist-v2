from __future__ import annotations

import argparse
import json
from collections import defaultdict
from pathlib import Path
from types import SimpleNamespace
from typing import Any

try:
    from harness.run_game_node import read_jsonl, run_node, write_json
    from harness.run_pilot_comparison import SYSTEMS
except ModuleNotFoundError:
    from run_game_node import read_jsonl, run_node, write_json
    from run_pilot_comparison import SYSTEMS


def summarize_systems(reports: list[dict[str, Any]]) -> list[dict[str, Any]]:
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    descriptions = dict(SYSTEMS)
    for report in reports:
        grouped[report["system_variant"]].append(report)

    summaries: list[dict[str, Any]] = []
    for system_variant, items in grouped.items():
        gate_passes = sum(1 for item in items if all(item["hard_gates"].values()))
        summaries.append({
            "system_variant": system_variant,
            "system_description": descriptions.get(system_variant, system_variant),
            "nodes": len(items),
            "seeds": sorted({item["seed"] for item in items}),
            "hard_gate_pass_count": gate_passes,
            "mean_game_score": round(sum(item["game_score"] for item in items) / max(1, len(items)), 4),
            "mean_observed_keypoint_pass_rate": round(sum(item["observed_keypoint_pass_rate"] for item in items) / max(1, len(items)), 4),
            "mean_scored_keypoint_pass_rate": round(sum(item["component_scores"]["keypoint_pass_rate"] for item in items) / max(1, len(items)), 4),
            "mean_completion_rate": round(sum(item["component_scores"]["completion_rate"] for item in items) / max(1, len(items)), 4),
        })
    return sorted(summaries, key=lambda item: item["system_variant"])


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--prompt", default="prompts/smoke_prompts.jsonl")
    parser.add_argument("--hidden-verifier", default="prompts/hidden_verifier_specs.jsonl")
    parser.add_argument("--output-dir", default="artifacts/playable_prompt_suite")
    parser.add_argument("--seeds", type=int, default=1)
    parser.add_argument("--use-placeholder-art", action="store_true")
    parser.add_argument("--use-generated-assets", action="store_true")
    parser.add_argument(
        "--unique-suite-seeds",
        action="store_true",
        help="Use globally unique generation seeds across prompt, suite seed, and system indices.",
    )
    args = parser.parse_args()
    if args.seeds < 1:
        raise SystemExit("--seeds must be >= 1")

    prompts = read_jsonl(Path(args.prompt))
    out_dir = Path(args.output_dir)
    nodes_dir = out_dir / "nodes"
    nodes_dir.mkdir(parents=True, exist_ok=True)
    reports: list[dict[str, Any]] = []

    for seed_index in range(1, args.seeds + 1):
        for prompt_index, prompt in enumerate(prompts, start=1):
            prompt_dir = nodes_dir / prompt["prompt_id"]
            if args.seeds > 1:
                prompt_dir = prompt_dir / f"seed_{seed_index:02d}"
            prompt_dir.mkdir(parents=True, exist_ok=True)
            for system_index, (system_variant, description) in enumerate(SYSTEMS, start=1):
                if args.unique_suite_seeds:
                    seed = 100000 + seed_index * 10000 + prompt_index * 10 + system_index
                else:
                    seed = 1000 + seed_index * 100 + prompt_index * 10 + system_index
                if args.seeds == 1:
                    node_dir = prompt_dir / f"node_{prompt_index:02d}_{system_index:02d}_{system_variant}"
                else:
                    node_dir = prompt_dir / f"node_{prompt_index:02d}_{seed_index:02d}_{system_index:02d}_{system_variant}"
                node_args = SimpleNamespace(
                    prompt=args.prompt,
                    hidden_verifier=args.hidden_verifier,
                    node_dir=str(node_dir),
                    stage="playable_prompt_suite",
                    seed=seed,
                    prompt_id=prompt["prompt_id"],
                    use_placeholder_art=args.use_placeholder_art,
                    use_generated_assets=args.use_generated_assets,
                    system_variant=system_variant,
                )
                report = run_node(node_args)
                report["system_description"] = description
                report["suite_seed_index"] = seed_index
                reports.append(report)

    best = max(reports, key=lambda item: item["game_score"]) if reports else None
    summary = {
        "prompt_count": len(prompts),
        "systems_per_prompt": len(SYSTEMS),
        "seed_count": args.seeds,
        "use_generated_assets": args.use_generated_assets,
        "use_placeholder_art": args.use_placeholder_art,
        "nodes_completed": len(reports),
        "best_node": None if best is None else {
            "node_id": best["node_id"],
            "prompt_id": best["prompt_id"],
            "system_variant": best["system_variant"],
            "game_score": best["game_score"],
        },
        "system_summaries": summarize_systems(reports),
        "reports": [
            {
                "node_id": report["node_id"],
                "prompt_id": report["prompt_id"],
                "system_variant": report["system_variant"],
                "system_description": report["system_description"],
                "seed": report["seed"],
                "suite_seed_index": report["suite_seed_index"],
                "game_score": report["game_score"],
                "hard_gates": report["hard_gates"],
                "keypoint_verifier_enabled": report["keypoint_verifier_enabled"],
                "observed_keypoint_pass_rate": report["observed_keypoint_pass_rate"],
                "scored_keypoint_pass_rate": report["component_scores"]["keypoint_pass_rate"],
                "completion_rate": report["component_scores"]["completion_rate"],
                "failure_taxonomy": report["failure_taxonomy"],
                "audit_notes": report["audit_notes"],
            }
            for report in reports
        ],
    }
    write_json(out_dir / "summary.json", summary)
    print(json.dumps(summary, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
