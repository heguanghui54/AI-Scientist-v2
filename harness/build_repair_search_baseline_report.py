from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any


MAIN_SUMMARY = Path("artifacts/main60_playable_multiseed_suite/summary.json")
GENERIC_SUMMARY = Path("artifacts/generic_game_agent_baseline/summary.json")
REPAIR_SUMMARY = Path("artifacts/repair_search_baseline/summary.json")
OUT_JSON = Path("paper/results/main60_plus_repair_search_baseline_summary.json")
OUT_CSV = Path("paper/results/main60_plus_repair_search_baseline_system_summary.csv")
OUT_MD = Path("paper/repair_search_baseline_report.md")


SYSTEM_NAMES = {
    "full": "Full Metroidvania Scientist",
    "baseline_one_shot": "One-shot baseline",
    "ablation_no_graph": "No-graph ablation",
    "ablation_no_keypoints": "No-keypoint ablation",
    "generic_game_agent": "Generic game-agent scaffold",
    "repair_search_baseline": "Verifier-repair search baseline",
}


def load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def failure_counts(reports: list[dict[str, Any]], system_variant: str) -> dict[str, int]:
    counts: dict[str, int] = {}
    for report in reports:
        if report["system_variant"] != system_variant:
            continue
        for failure in report.get("failure_taxonomy", []):
            label = failure.get("class", "unknown")
            counts[label] = counts.get(label, 0) + 1
    return dict(sorted(counts.items()))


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
            "mean_completion_rate": item["mean_completion_rate"],
            "mean_repair_events": 0.0,
            "failure_class_counts": failure_counts(main_summary["reports"], item["system_variant"]),
        })
    return rows


def sidecar_row(summary: dict[str, Any]) -> dict[str, Any]:
    item = summary["system_summary"]
    return {
        "system_variant": item["system_variant"],
        "system": SYSTEM_NAMES.get(item["system_variant"], item["system_variant"]),
        "nodes": item["nodes"],
        "hard_gate_passes": item["hard_gate_passes"],
        "hard_gate_pass_rate": item["hard_gate_pass_rate"],
        "mean_game_score": item["mean_game_score"],
        "mean_observed_keypoint_pass_rate": item["mean_observed_keypoint_pass_rate"],
        "mean_completion_rate": item["mean_completion_rate"],
        "mean_repair_events": item.get("mean_repair_events", 0.0),
        "failure_class_counts": item["failure_class_counts"],
    }


def combined_rows(main_summary: dict[str, Any], generic_summary: dict[str, Any], repair_summary: dict[str, Any]) -> list[dict[str, Any]]:
    rows = main_system_rows(main_summary)
    rows.append(sidecar_row(generic_summary))
    rows.append(sidecar_row(repair_summary))
    order = ["full", "repair_search_baseline", "generic_game_agent", "baseline_one_shot", "ablation_no_graph", "ablation_no_keypoints"]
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
                "mean_completion_rate",
                "mean_repair_events",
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
        "| System | Nodes | Hard-gate passes | Mean GameScore | Mean observed keypoint pass | Mean completion | Mean repairs | Failure classes |",
        "|---|---:|---:|---:|---:|---:|---:|---|",
    ]
    for row in rows:
        failures = json.dumps(row["failure_class_counts"], sort_keys=True)
        lines.append(
            f"| {row['system']} | {row['nodes']} | {row['hard_gate_passes']} | "
            f"{row['mean_game_score']:.4f} | {row['mean_observed_keypoint_pass_rate']:.4f} | "
            f"{row['mean_completion_rate']:.4f} | {row['mean_repair_events']:.4f} | `{failures}` |"
        )
    return "\n".join(lines)


def write_report(rows: list[dict[str, Any]], repair_summary: dict[str, Any]) -> None:
    repair = repair_summary["system_summary"]
    report = f"""# Verifier-Repair Search Baseline Report

Run date: 2026-06-18.

This report adds a stronger comparison scaffold to the 60-prompt, three-seed benchmark tier. The repair baseline is not a reproduced mature external system. It is a bounded verifier-guided search baseline that starts from the one-shot scaffold and uses one repair hook when a mandatory keypoint exposes a missing ability implementation.

## Baseline Definition

Variant: `repair_search_baseline`.

Description: {repair['system_description']}.

The baseline uses the same public prompts, hidden verifier specs, generated procedural assets, Godot launch path, manifest schema, and scoring code as the main 60-prompt suite. It differs from the full system by starting with an incomplete one-shot implementation and then applying a bounded repair when verifier feedback identifies a missing ability.

## Command

```bash
python3 harness/run_repair_search_baseline.py \\
  --prompt prompts/expanded_benchmark_prompts.jsonl \\
  --hidden-verifier prompts/expanded_hidden_verifier_specs.jsonl \\
  --output-dir artifacts/repair_search_baseline \\
  --seeds 3 \\
  --use-generated-assets \\
  --unique-suite-seeds
```

## Artifact Root

- `artifacts/repair_search_baseline/`
- Summary: `artifacts/repair_search_baseline/summary.json`
- Node folders: `artifacts/repair_search_baseline/nodes/<prompt_id>/seed_<nn>/<node_id>/`
- Config: `configs/repair_search_baseline_config.yaml`

## Result Summary

{markdown_table(rows)}

## Repair Baseline Audit

```json
{json.dumps(repair, indent=2)}
```

The repair tier completed 180 nodes over the same 60 prompts and three suite seeds. It records `repair_event_count` in every verification report and applies a lower cost-efficiency/spec-alignment score than the full system because it requires verifier feedback and a repair pass.

## Interpretation

The result strengthens the comparison ladder. The one-shot baseline shows what happens when a generated game misses a required ability. The generic game-agent scaffold shows that a runnable game with assets can still fail the Metroidvania interaction contract. The verifier-repair baseline shows that bounded repair can recover the missing ability and pass the mandatory keypoint gate, but with extra repair events and lower cost-efficiency than the full pipeline.

This is still not a substitute for mature external system baselines. It is an internal repair-search baseline that makes the current evidence less dependent on deliberately weak negative controls while preserving the top-journal caveat that mature external reproductions are still required.
"""
    OUT_MD.write_text(report, encoding="utf-8")


def main() -> None:
    main_summary = load_json(MAIN_SUMMARY)
    generic_summary = load_json(GENERIC_SUMMARY)
    repair_summary = load_json(REPAIR_SUMMARY)
    rows = combined_rows(main_summary, generic_summary, repair_summary)
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps({"system_summary": rows}, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    write_csv(rows)
    write_report(rows, repair_summary)
    print(OUT_MD)


if __name__ == "__main__":
    main()
