from __future__ import annotations

import argparse
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

try:
    from harness.run_game_node import run_node, write_json
except ModuleNotFoundError:
    from run_game_node import run_node, write_json


SYSTEMS = [
    ("full", "Metroidvania Scientist full pipeline"),
    ("baseline_one_shot", "One-shot baseline with missing second ability implementation"),
    ("ablation_no_graph", "Ablation with graph planner disabled and invalid ability ordering"),
    ("ablation_no_keypoints", "Ablation that disables mandatory keypoint scoring"),
]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--prompt", default="prompts/smoke_prompts.jsonl")
    parser.add_argument("--hidden-verifier", default="prompts/hidden_verifier_specs.jsonl")
    parser.add_argument("--prompt-id", default="smoke_mv_001_haunted_library")
    parser.add_argument("--output-dir", default="artifacts/pilot_comparison")
    parser.add_argument("--use-placeholder-art", action="store_true")
    args = parser.parse_args()

    out_dir = Path(args.output_dir)
    nodes_dir = out_dir / "nodes"
    nodes_dir.mkdir(parents=True, exist_ok=True)
    reports: list[dict[str, Any]] = []

    for index, (system_variant, description) in enumerate(SYSTEMS, start=1):
        node_dir = nodes_dir / f"node_{index:06d}_{system_variant}"
        node_args = SimpleNamespace(
            prompt=args.prompt,
            hidden_verifier=args.hidden_verifier,
            node_dir=str(node_dir),
            stage="pilot_comparison",
            seed=200 + index,
            prompt_id=args.prompt_id,
            use_placeholder_art=args.use_placeholder_art,
            system_variant=system_variant,
        )
        report = run_node(node_args)
        report["system_description"] = description
        reports.append(report)

    summary = {
        "prompt_id": args.prompt_id,
        "systems_completed": len(reports),
        "best_system": max(reports, key=lambda item: item["game_score"])["system_variant"],
        "reports": [
            {
                "node_id": report["node_id"],
                "system_variant": report["system_variant"],
                "system_description": report["system_description"],
                "game_score": report["game_score"],
                "hard_gates": report["hard_gates"],
                "keypoint_pass_rate": report["component_scores"]["keypoint_pass_rate"],
                "observed_keypoint_pass_rate": report["observed_keypoint_pass_rate"],
                "keypoint_verifier_enabled": report["keypoint_verifier_enabled"],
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
