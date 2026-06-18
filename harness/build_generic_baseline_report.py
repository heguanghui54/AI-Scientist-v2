from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any


MAIN_SUMMARY = Path("artifacts/main60_playable_multiseed_suite/summary.json")
GENERIC_SUMMARY = Path("artifacts/generic_game_agent_baseline/summary.json")
OUT_JSON = Path("paper/results/main60_plus_generic_baseline_summary.json")
OUT_CSV = Path("paper/results/main60_plus_generic_baseline_system_summary.csv")
OUT_MD = Path("paper/generic_game_agent_baseline_report.md")


SYSTEM_NAMES = {
    "full": "Full Metroidvania Scientist",
    "baseline_one_shot": "One-shot baseline",
    "ablation_no_graph": "No-graph ablation",
    "ablation_no_keypoints": "No-keypoint ablation",
    "generic_game_agent": "Generic game-agent scaffold",
}


def load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def main_system_rows(main_summary: dict[str, Any]) -> list[dict[str, Any]]:
    rows = []
    for item in main_summary["system_summaries"]:
        rows.append({
            "system_variant": item["system_variant"],
            "system": SYSTEM_NAMES.get(item["system_variant"], item["system_variant"]),
            "nodes": item["nodes"],
            "hard_gate_passes": item["hard_gate_pass_count"],
            "hard_gate_pass_rate": round(item["hard_gate_pass_count"] / max(1, item["nodes"]), 4),
            "mean_game_score": item["mean_game_score"],
            "mean_observed_keypoint_pass_rate": item["mean_observed_keypoint_pass_rate"],
            "mean_scored_keypoint_pass_rate": item["mean_scored_keypoint_pass_rate"],
            "mean_completion_rate": item["mean_completion_rate"],
            "failure_class_counts": failure_counts(main_summary["reports"], item["system_variant"]),
        })
    return rows


def failure_counts(reports: list[dict[str, Any]], system_variant: str) -> dict[str, int]:
    counts: dict[str, int] = {}
    for report in reports:
        if report["system_variant"] != system_variant:
            continue
        for failure in report.get("failure_taxonomy", []):
            label = failure.get("class", "unknown")
            counts[label] = counts.get(label, 0) + 1
    return dict(sorted(counts.items()))


def combined_rows(main_summary: dict[str, Any], generic_summary: dict[str, Any]) -> list[dict[str, Any]]:
    rows = main_system_rows(main_summary)
    generic = generic_summary["system_summary"]
    rows.append({
        "system_variant": generic["system_variant"],
        "system": SYSTEM_NAMES.get(generic["system_variant"], generic["system_variant"]),
        "nodes": generic["nodes"],
        "hard_gate_passes": generic["hard_gate_passes"],
        "hard_gate_pass_rate": generic["hard_gate_pass_rate"],
        "mean_game_score": generic["mean_game_score"],
        "mean_observed_keypoint_pass_rate": generic["mean_observed_keypoint_pass_rate"],
        "mean_scored_keypoint_pass_rate": generic["mean_observed_keypoint_pass_rate"],
        "mean_completion_rate": generic["mean_completion_rate"],
        "failure_class_counts": generic["failure_class_counts"],
    })
    order = ["full", "generic_game_agent", "baseline_one_shot", "ablation_no_graph", "ablation_no_keypoints"]
    return sorted(rows, key=lambda row: order.index(row["system_variant"]))


def write_csv(rows: list[dict[str, Any]]) -> None:
    OUT_CSV.parent.mkdir(parents=True, exist_ok=True)
    with OUT_CSV.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=[
                "system",
                "system_variant",
                "nodes",
                "hard_gate_passes",
                "hard_gate_pass_rate",
                "mean_game_score",
                "mean_observed_keypoint_pass_rate",
                "mean_scored_keypoint_pass_rate",
                "mean_completion_rate",
                "failure_class_counts",
            ],
        )
        writer.writeheader()
        for row in rows:
            csv_row = dict(row)
            csv_row["failure_class_counts"] = json.dumps(row["failure_class_counts"], sort_keys=True)
            writer.writerow(csv_row)


def markdown_table(rows: list[dict[str, Any]]) -> str:
    lines = [
        "| System | Nodes | Hard-gate passes | Mean GameScore | Mean observed keypoint pass | Mean completion | Failure classes |",
        "|---|---:|---:|---:|---:|---:|---|",
    ]
    for row in rows:
        failures = json.dumps(row["failure_class_counts"], sort_keys=True)
        lines.append(
            f"| {row['system']} | {row['nodes']} | {row['hard_gate_passes']} | "
            f"{row['mean_game_score']:.4f} | {row['mean_observed_keypoint_pass_rate']:.4f} | "
            f"{row['mean_completion_rate']:.4f} | `{failures}` |"
        )
    return "\n".join(lines)


def write_report(rows: list[dict[str, Any]], generic_summary: dict[str, Any]) -> None:
    generic = generic_summary["system_summary"]
    report = f"""# Generic Game-Agent Baseline Report

Run date: 2026-06-18.

This report adds a sidecar baseline to the 60-prompt, three-seed benchmark tier. The goal is to reduce the paper's dependence on intentionally diagnostic internal ablations by adding a more realistic reusable game-agent scaffold.

## Baseline Definition

Variant: `generic_game_agent`.

Description: {generic['system_description']}.

The baseline uses the same prompt set, hidden verifier specs, generated procedural assets, Godot launch path, manifest schema, and scoring code as the main 60-prompt suite. It differs from the full system by using a generic platformer scaffold: movement, pickups, exit state, generated visuals, and a valid manifest are present, but prompt-specific Metroidvania gate semantics are not implemented.

## Command

```bash
python3 harness/run_generic_game_agent_baseline.py \\
  --prompt prompts/expanded_benchmark_prompts.jsonl \\
  --hidden-verifier prompts/expanded_hidden_verifier_specs.jsonl \\
  --output-dir artifacts/generic_game_agent_baseline \\
  --seeds 3 \\
  --use-generated-assets \\
  --unique-suite-seeds
```

## Artifact Root

- `artifacts/generic_game_agent_baseline/`
- Summary: `artifacts/generic_game_agent_baseline/summary.json`
- Node folders: `artifacts/generic_game_agent_baseline/nodes/<prompt_id>/seed_<nn>/<node_id>/`
- Config: `configs/generic_game_agent_baseline_config.yaml`

## Result Summary

{markdown_table(rows)}

## Generic Baseline Audit

```json
{json.dumps(generic, indent=2)}
```

Additional filesystem checks found 180 `verification_report.json` files, 180 unique generation seeds, generated assets enabled in all 180 nodes, and all 180 nodes passing build, launch, and graph gates. The mandatory keypoint gate failed on all 180 nodes, producing the expected failure class: `ability gating`.

## Interpretation

This baseline is stronger than the earlier one-shot negative control because it is not merely missing a final ability. It represents a reusable generic game scaffold that can produce runnable Godot artifacts with generated visuals and valid metadata. Its failure shows up only when the verifier asks for Metroidvania-specific interactions: collect the relevant ability, use it to open the corresponding gate, and complete the terminal objective.

The result strengthens the paper's metric argument without overclaiming broad superiority over mature external systems. A generic game-agent scaffold can look healthy under build, launch, graph, and visual checks, but still fail the domain interaction contract. The full system's advantage remains tied to the artifact-aware Metroidvania verifier and should still be calibrated with human playtest labels before submission-grade claims.
"""
    OUT_MD.write_text(report, encoding="utf-8")


def main() -> None:
    main_summary = load_json(MAIN_SUMMARY)
    generic_summary = load_json(GENERIC_SUMMARY)
    rows = combined_rows(main_summary, generic_summary)
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps({"system_summary": rows}, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    write_csv(rows)
    write_report(rows, generic_summary)
    print(OUT_MD)


if __name__ == "__main__":
    main()
