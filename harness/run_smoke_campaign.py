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


STAGE_PLAN = (
    ["root_concept"] * 3
    + ["spec_graph"] * 3
    + ["engine_scaffold"] * 4
    + ["art_animation_stub"] * 3
    + ["verifier_debug"] * 5
    + ["evidence_summary"] * 2
)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--prompt", default="prompts/smoke_prompts.jsonl")
    parser.add_argument("--hidden-verifier", default="prompts/hidden_verifier_specs.jsonl")
    parser.add_argument("--output-dir", default="artifacts/smoke_run")
    parser.add_argument("--nodes", type=int, default=20)
    parser.add_argument("--use-placeholder-art", action="store_true")
    parser.add_argument("--system-variant", default="full", choices=["full", "baseline_one_shot", "ablation_no_graph", "ablation_no_keypoints"])
    args = parser.parse_args()

    prompts = read_jsonl(Path(args.prompt))
    out_dir = Path(args.output_dir)
    nodes_dir = out_dir / "nodes"
    nodes_dir.mkdir(parents=True, exist_ok=True)
    reports: list[dict[str, Any]] = []

    for index in range(args.nodes):
        prompt = prompts[index % len(prompts)]
        stage = STAGE_PLAN[index] if index < len(STAGE_PLAN) else "extra_smoke"
        node_dir = nodes_dir / f"node_{index + 1:06d}"
        node_args = SimpleNamespace(
            prompt=args.prompt,
            hidden_verifier=args.hidden_verifier,
            node_dir=str(node_dir),
            stage=stage,
            seed=101 + index,
            prompt_id=prompt["prompt_id"],
            use_placeholder_art=args.use_placeholder_art,
            system_variant=args.system_variant,
        )
        reports.append(run_node(node_args))

    pass_count = sum(1 for report in reports if all(report["hard_gates"].values()))
    summary = {
        "nodes_requested": args.nodes,
        "nodes_completed": len(reports),
        "hard_gate_pass_count": pass_count,
        "first_passing_node": next((report["node_id"] for report in reports if all(report["hard_gates"].values())), None),
        "mean_game_score": round(sum(report["game_score"] for report in reports) / max(1, len(reports)), 4),
        "reports": [
            {
                "node_id": report["node_id"],
                "prompt_id": report["prompt_id"],
                "stage": report["stage"],
                "system_variant": report["system_variant"],
                "game_score": report["game_score"],
                "hard_gates": report["hard_gates"],
                "failure_taxonomy": report["failure_taxonomy"],
            }
            for report in reports
        ],
    }
    write_json(out_dir / "summary.json", summary)
    print(json.dumps(summary, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
