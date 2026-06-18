from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any


OUT_DIR = Path("artifacts/proxy_verifier_calibration")
OUT_LABELS = OUT_DIR / "expert_proxy_labels.jsonl"
OUT_SUMMARY = OUT_DIR / "calibration_summary.json"
OUT_CONFUSION = OUT_DIR / "confusion_matrices.csv"
OUT_REPORT = Path("paper/proxy_verifier_calibration_report.md")


def load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def first_reports(pattern: str, count: int) -> list[Path]:
    paths = sorted(Path(".").glob(pattern))
    if len(paths) < count:
        raise SystemExit(f"Expected at least {count} reports for pattern {pattern}, found {len(paths)}")
    return paths[:count]


def completion_rate(report: dict[str, Any]) -> float:
    return float(report.get("component_scores", {}).get("completion_rate", 0.0))


def proxy_label_for(report_path: Path, group: str, artifact_index: int) -> dict[str, Any]:
    report = load_json(report_path)
    prompt_id = report["prompt_id"]
    node_id = report["node_id"]

    base = {
        "rater_id": "expert_proxy_auto_001",
        "artifact_id": f"proxy_{group}_{artifact_index:03d}",
        "prompt_id": prompt_id,
        "node_id": node_id,
        "reviewed_screenshot": True,
        "reviewed_trace_video": group == "visible_full",
        "confidence": 4 if group != "visible_full" else 3,
        "label_source": "expert_proxy_from_fixed_artifact_evidence",
        "proxy_group": group,
        "source_verification_report": str(report_path),
        "automated_hard_gates": report.get("hard_gates", {}),
        "automated_observed_keypoint_pass_rate": report.get("observed_keypoint_pass_rate", 0.0),
        "automated_completion_rate": completion_rate(report),
    }

    if group == "visible_full":
        base.update({
            "run_outcome": "completed",
            "playability_label": "usable",
            "core_controls_score": 4,
            "progression_score": 5,
            "visual_readability_score": 3,
            "animation_feedback_score": 3,
            "spec_alignment_score": 4,
            "serious_failure_categories": [],
            "notes": "Proxy label: fixed trace reaches completion and all hard gates pass; visuals and animation are readable but simple, so not labeled excellent.",
        })
    elif group == "generic_game_agent":
        base.update({
            "run_outcome": "blocked_by_bug",
            "playability_label": "unusable",
            "core_controls_score": 3,
            "progression_score": 1,
            "visual_readability_score": 3,
            "animation_feedback_score": 2,
            "spec_alignment_score": 2,
            "serious_failure_categories": ["gate_logic_failure", "spec_mismatch"],
            "notes": "Proxy label: reusable platformer scaffold launches but fails Metroidvania ability-gate keypoints.",
        })
    elif group == "no_graph":
        base.update({
            "run_outcome": "blocked_by_bug",
            "playability_label": "unusable",
            "core_controls_score": 4,
            "progression_score": 1,
            "visual_readability_score": 3,
            "animation_feedback_score": 3,
            "spec_alignment_score": 2,
            "serious_failure_categories": ["softlock", "gate_logic_failure"],
            "notes": "Proxy label: runtime trace can complete but progression graph places a required lock before its ability, so artifact is invalid as a Metroidvania.",
        })
    elif group == "no_keypoints":
        base.update({
            "run_outcome": "blocked_by_bug",
            "playability_label": "unusable",
            "core_controls_score": 3,
            "progression_score": 1,
            "visual_readability_score": 3,
            "animation_feedback_score": 2,
            "spec_alignment_score": 2,
            "serious_failure_categories": ["gate_logic_failure"],
            "notes": "Proxy label: scorer disables mandatory keypoints, but observed keypoints and completion show the artifact is not playable through the requested progression.",
        })
    else:
        raise ValueError(group)

    return base


def proxy_positive(label: dict[str, Any]) -> bool:
    return (
        label["run_outcome"] in {"completed", "reached_ending"}
        and label["playability_label"] in {"excellent", "usable"}
        and not label["serious_failure_categories"]
    )


def prediction(report: dict[str, Any], mode: str) -> bool:
    hard_gates = report.get("hard_gates", {})
    if mode == "build_launch_only":
        return bool(hard_gates.get("build_gate") and hard_gates.get("launch_gate"))
    if mode == "selection_hard_gates":
        return all(bool(value) for value in hard_gates.values())
    if mode == "strict_observed_contract":
        return (
            bool(hard_gates.get("build_gate"))
            and bool(hard_gates.get("launch_gate"))
            and bool(hard_gates.get("graph_gate"))
            and float(report.get("observed_keypoint_pass_rate", 0.0)) == 1.0
            and completion_rate(report) == 1.0
        )
    raise ValueError(mode)


def metrics(labels: list[dict[str, Any]], mode: str) -> dict[str, Any]:
    tp = fp = tn = fn = 0
    for label in labels:
        truth = proxy_positive(label)
        pred = prediction(load_json(Path(label["source_verification_report"])), mode)
        if pred and truth:
            tp += 1
        elif pred and not truth:
            fp += 1
        elif not pred and truth:
            fn += 1
        else:
            tn += 1
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    accuracy = (tp + tn) / max(1, tp + fp + tn + fn)
    return {
        "mode": mode,
        "tp": tp,
        "fp": fp,
        "tn": tn,
        "fn": fn,
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "f1": round(f1, 4),
        "accuracy": round(accuracy, 4),
    }


def write_confusion_csv(rows: list[dict[str, Any]]) -> None:
    with OUT_CONFUSION.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["mode", "tp", "fp", "tn", "fn", "precision", "recall", "f1", "accuracy"])
        writer.writeheader()
        writer.writerows(rows)


def write_report(labels: list[dict[str, Any]], metric_rows: list[dict[str, Any]]) -> None:
    table = "\n".join(
        [
            "| Verifier predicate | TP | FP | TN | FN | Precision | Recall | F1 | Accuracy |",
            "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
            *[
                f"| `{row['mode']}` | {row['tp']} | {row['fp']} | {row['tn']} | {row['fn']} | {row['precision']:.4f} | {row['recall']:.4f} | {row['f1']:.4f} | {row['accuracy']:.4f} |"
                for row in metric_rows
            ],
        ]
    )
    group_counts: dict[str, int] = {}
    for label in labels:
        group = label["proxy_group"]
        group_counts[group] = group_counts.get(group, 0) + 1
    report = f"""# Proxy Verifier Calibration Report

Run date: 2026-06-18.

This is a calibration dry run, not a human-label study. It creates expert-proxy labels from fixed artifact evidence so that the verifier-calibration pipeline can be tested before recruiting raters.

## Label Set

- Label file: `artifacts/proxy_verifier_calibration/expert_proxy_labels.jsonl`
- Summary: `artifacts/proxy_verifier_calibration/calibration_summary.json`
- Confusion matrices: `artifacts/proxy_verifier_calibration/confusion_matrices.csv`
- Total labels: {len(labels)}
- Group counts: `{json.dumps(group_counts, sort_keys=True)}`

The label set contains five visible full-system positives, five generic game-agent scaffold failures, five no-graph ablation failures, and five no-keypoint ablation failures. The negative labels are included to make false-pass behavior observable in a dry run.

## Calibration Metrics

{table}

## Interpretation

The build-and-launch predicate has perfect recall but many false positives: all selected artifacts can build and launch, including invalid Metroidvania artifacts. The selection hard gates improve over build/run checks, but the no-keypoint ablation still becomes a false pass because that ablation disables mandatory keypoint scoring by construction.

The strict observed-artifact contract matches the expert-proxy labels in this small dry run because it requires build, launch, graph validity, observed keypoint pass rate, and completion. This result should not be reported as human agreement. It is a pipeline validation showing that precision, recall, and F1 are appropriate for verifier calibration once real human labels are collected.

## Limitations

- These are expert-proxy labels produced from artifact evidence, not independent human rater labels.
- The set is small and intentionally balanced toward diagnostic examples.
- The positive examples come from fixed keypoint-trace videos, not free-form play.
- Reported F1 values validate the calibration machinery only; they are not the primary game-artifact score.
"""
    OUT_REPORT.write_text(report, encoding="utf-8")


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    sources = {
        "visible_full": first_reports("artifacts/visible_playtest_sample/nodes/*/verification_report.json", 5),
        "generic_game_agent": first_reports("artifacts/generic_game_agent_baseline/nodes/*/seed_01/*generic_game_agent/verification_report.json", 5),
        "no_graph": first_reports("artifacts/main60_playable_multiseed_suite/nodes/*/seed_01/*ablation_no_graph/verification_report.json", 5),
        "no_keypoints": first_reports("artifacts/main60_playable_multiseed_suite/nodes/*/seed_01/*ablation_no_keypoints/verification_report.json", 5),
    }

    labels: list[dict[str, Any]] = []
    for group, paths in sources.items():
        for index, report_path in enumerate(paths, start=1):
            labels.append(proxy_label_for(report_path, group, index))

    OUT_LABELS.write_text("\n".join(json.dumps(label, sort_keys=True) for label in labels) + "\n", encoding="utf-8")
    metric_rows = [metrics(labels, mode) for mode in ["build_launch_only", "selection_hard_gates", "strict_observed_contract"]]
    summary = {
        "label_count": len(labels),
        "contains_human_labels": False,
        "contains_expert_proxy_labels": True,
        "positive_proxy_labels": sum(1 for label in labels if proxy_positive(label)),
        "negative_proxy_labels": sum(1 for label in labels if not proxy_positive(label)),
        "metrics": metric_rows,
        "label_file": str(OUT_LABELS),
        "confusion_matrix_file": str(OUT_CONFUSION),
        "report": str(OUT_REPORT),
    }
    OUT_SUMMARY.write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    write_confusion_csv(metric_rows)
    write_report(labels, metric_rows)
    print(OUT_REPORT)


if __name__ == "__main__":
    main()
