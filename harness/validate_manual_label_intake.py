from __future__ import annotations

import argparse
import csv
import json
from collections import Counter, defaultdict
from itertools import combinations
from pathlib import Path
from typing import Any


REQUIRED_FIELDS = [
    "rater_id",
    "artifact_id",
    "prompt_id",
    "node_id",
    "run_outcome",
    "playability_label",
    "confidence",
]

SCORE_FIELDS = [
    "core_controls_score",
    "progression_score",
    "visual_readability_score",
    "animation_feedback_score",
    "spec_alignment_score",
]

BOOL_FIELDS = ["reviewed_screenshot", "reviewed_trace_video"]

RUN_OUTCOMES = {"completed", "reached_ending", "blocked_by_bug", "could_not_start", "not_observable"}
PLAYABILITY_LABELS = {"excellent", "usable", "unusable", "not_observable"}
FAILURE_CATEGORIES = {
    "startup_failure",
    "input_failure",
    "softlock",
    "gate_logic_failure",
    "missing_object",
    "invisible_or_unreadable_state",
    "animation_or_feedback_failure",
    "spec_mismatch",
    "other",
}


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, value: Any) -> None:
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def parse_bool(value: Any) -> bool | None:
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        return value
    text = str(value).strip().lower()
    if text in {"1", "true", "yes", "y"}:
        return True
    if text in {"0", "false", "no", "n"}:
        return False
    return None


def parse_int(value: Any) -> int | None:
    if value is None or value == "":
        return None
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    try:
        return int(str(value).strip())
    except ValueError:
        return None


def parse_categories(value: Any) -> list[str]:
    if value is None or value == "":
        return []
    if isinstance(value, list):
        return [str(item).strip() for item in value if str(item).strip()]
    text = str(value).strip()
    if not text:
        return []
    if text.startswith("["):
        try:
            parsed = json.loads(text)
            if isinstance(parsed, list):
                return [str(item).strip() for item in parsed if str(item).strip()]
        except json.JSONDecodeError:
            pass
    return [part.strip() for part in text.replace(";", ",").split(",") if part.strip()]


def load_manifest(packet_dir: Path) -> dict[str, dict[str, Any]]:
    manifest = read_json(packet_dir / "artifact_manifest.json")
    artifacts = manifest.get("artifacts", [])
    by_id = {entry["artifact_id"]: entry for entry in artifacts}
    private_key = packet_dir / "blinding_key_private.json"
    if private_key.exists():
        private = read_json(private_key).get("artifacts", [])
        for private_entry in private:
            artifact_id = private_entry["artifact_id"]
            if artifact_id in by_id:
                by_id[artifact_id] = {**by_id[artifact_id], **private_entry}
    return by_id


def load_labels(paths: list[Path]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for path in paths:
        suffix = path.suffix.lower()
        if suffix == ".jsonl":
            with path.open("r", encoding="utf-8") as handle:
                for line_number, line in enumerate(handle, start=1):
                    if not line.strip():
                        continue
                    row = json.loads(line)
                    row["_source_file"] = str(path)
                    row["_source_line"] = line_number
                    rows.append(row)
        elif suffix == ".csv":
            with path.open("r", encoding="utf-8", newline="") as handle:
                for line_number, row in enumerate(csv.DictReader(handle), start=2):
                    row["_source_file"] = str(path)
                    row["_source_line"] = line_number
                    rows.append(dict(row))
        else:
            raise SystemExit(f"Unsupported label file extension: {path}")
    return rows


def normalize_label(row: dict[str, Any]) -> dict[str, Any]:
    out = dict(row)
    for field in REQUIRED_FIELDS:
        if isinstance(out.get(field), str):
            out[field] = out[field].strip()
    for field in BOOL_FIELDS:
        out[field] = parse_bool(out.get(field))
    for field in SCORE_FIELDS + ["confidence"]:
        out[field] = parse_int(out.get(field))
    out["serious_failure_categories"] = parse_categories(out.get("serious_failure_categories"))
    if out.get("notes") is None:
        out["notes"] = ""
    return out


def validate_label(row: dict[str, Any], manifest: dict[str, dict[str, Any]]) -> list[str]:
    errors: list[str] = []
    for field in REQUIRED_FIELDS:
        if row.get(field) in {None, ""}:
            errors.append(f"missing_required:{field}")

    artifact_id = row.get("artifact_id")
    manifest_entry = manifest.get(artifact_id)
    if artifact_id and not manifest_entry:
        errors.append("unknown_artifact_id")
    elif manifest_entry:
        if row.get("prompt_id") != manifest_entry.get("prompt_id"):
            errors.append("prompt_id_mismatch")
        if row.get("node_id") != manifest_entry.get("node_id"):
            errors.append("node_id_mismatch")

    if row.get("run_outcome") not in RUN_OUTCOMES and row.get("run_outcome") not in {None, ""}:
        errors.append("invalid_run_outcome")
    if row.get("playability_label") not in PLAYABILITY_LABELS and row.get("playability_label") not in {None, ""}:
        errors.append("invalid_playability_label")

    confidence = row.get("confidence")
    if confidence is not None and not (1 <= confidence <= 5):
        errors.append("confidence_out_of_range")
    for field in SCORE_FIELDS:
        value = row.get(field)
        if value is not None and not (0 <= value <= 5):
            errors.append(f"{field}_out_of_range")
    for field in BOOL_FIELDS:
        if row.get(field) is None:
            errors.append(f"missing_or_invalid_bool:{field}")
    for category in row.get("serious_failure_categories", []):
        if category not in FAILURE_CATEGORIES:
            errors.append(f"invalid_failure_category:{category}")
    return errors


def load_verification_report(entry: dict[str, Any], root: Path) -> dict[str, Any] | None:
    report_path = entry.get("verification_report") or entry.get("source_verification_report")
    if not report_path:
        return None
    path = root / report_path
    if not path.exists():
        return None
    return read_json(path)


def completion_rate(report: dict[str, Any]) -> float:
    return float(report.get("component_scores", {}).get("completion_rate", 0.0))


def human_positive(label: dict[str, Any]) -> bool:
    return (
        label.get("run_outcome") in {"completed", "reached_ending"}
        and label.get("playability_label") in {"excellent", "usable"}
        and not label.get("serious_failure_categories", [])
    )


def verifier_prediction(report: dict[str, Any] | None, mode: str) -> bool | None:
    if report is None:
        return None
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


def metric_row(labels: list[dict[str, Any]], manifest: dict[str, dict[str, Any]], root: Path, mode: str) -> dict[str, Any]:
    tp = fp = tn = fn = skipped = 0
    for label in labels:
        report = load_verification_report(manifest[label["artifact_id"]], root)
        pred = verifier_prediction(report, mode)
        if pred is None:
            skipped += 1
            continue
        truth = human_positive(label)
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
        "skipped_no_verification": skipped,
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "f1": round(f1, 4),
        "accuracy": round(accuracy, 4),
    }


def write_csv(path: Path, rows: list[dict[str, Any]], fieldnames: list[str]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def consensus_rows(labels: list[dict[str, Any]], manifest: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    by_artifact: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for label in labels:
        by_artifact[label["artifact_id"]].append(label)
    rows: list[dict[str, Any]] = []
    for artifact_id in sorted(manifest):
        artifact_labels = by_artifact.get(artifact_id, [])
        positives = sum(1 for label in artifact_labels if human_positive(label))
        playability = Counter(label["playability_label"] for label in artifact_labels)
        outcome = Counter(label["run_outcome"] for label in artifact_labels)
        row: dict[str, Any] = {
            "artifact_id": artifact_id,
            "label_count": len(artifact_labels),
            "positive_count": positives,
            "positive_rate": round(positives / len(artifact_labels), 4) if artifact_labels else "",
            "majority_positive": positives > len(artifact_labels) / 2 if artifact_labels else "",
            "modal_playability": playability.most_common(1)[0][0] if playability else "",
            "modal_run_outcome": outcome.most_common(1)[0][0] if outcome else "",
        }
        for field in SCORE_FIELDS:
            values = [label[field] for label in artifact_labels if label.get(field) is not None]
            row[f"mean_{field}"] = round(sum(values) / len(values), 4) if values else ""
        rows.append(row)
    return rows


def coverage_rows(labels: list[dict[str, Any]], expected_artifact_ids: set[str]) -> list[dict[str, Any]]:
    by_rater: dict[str, set[str]] = defaultdict(set)
    for label in labels:
        by_rater[label["rater_id"]].add(label["artifact_id"])
    rows = []
    for rater_id in sorted(by_rater):
        covered = by_rater[rater_id]
        rows.append({
            "rater_id": rater_id,
            "valid_label_count": len(covered),
            "expected_artifact_count": len(expected_artifact_ids),
            "coverage_rate": round(len(covered) / max(1, len(expected_artifact_ids)), 4),
            "missing_artifact_count": len(expected_artifact_ids - covered),
        })
    return rows


def pairwise_agreement(labels: list[dict[str, Any]]) -> dict[str, Any]:
    by_rater_artifact = {(label["rater_id"], label["artifact_id"]): human_positive(label) for label in labels}
    raters = sorted({label["rater_id"] for label in labels})
    pair_rows = []
    agreements = 0
    comparisons = 0
    for left, right in combinations(raters, 2):
        shared = sorted(
            artifact_id
            for artifact_id in {label["artifact_id"] for label in labels}
            if (left, artifact_id) in by_rater_artifact and (right, artifact_id) in by_rater_artifact
        )
        if not shared:
            continue
        agree = sum(1 for artifact_id in shared if by_rater_artifact[(left, artifact_id)] == by_rater_artifact[(right, artifact_id)])
        agreements += agree
        comparisons += len(shared)
        pair_rows.append({
            "rater_a": left,
            "rater_b": right,
            "shared_artifact_count": len(shared),
            "binary_positive_agreements": agree,
            "percent_agreement": round(agree / len(shared), 4),
        })
    return {
        "pair_count": len(pair_rows),
        "comparison_count": comparisons,
        "overall_percent_agreement": round(agreements / comparisons, 4) if comparisons else None,
        "pairs": pair_rows,
    }


def write_report(path: Path, summary: dict[str, Any], metric_rows: list[dict[str, Any]]) -> None:
    if metric_rows:
        metric_table = "\n".join(
            [
                "| Verifier predicate | TP | FP | TN | FN | Precision | Recall | F1 | Accuracy | Skipped |",
                "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
                *[
                    f"| `{row['mode']}` | {row['tp']} | {row['fp']} | {row['tn']} | {row['fn']} | {row['precision']:.4f} | {row['recall']:.4f} | {row['f1']:.4f} | {row['accuracy']:.4f} | {row['skipped_no_verification']} |"
                    for row in metric_rows
                ],
            ]
        )
    else:
        metric_table = "No verifier-human calibration metrics were computed because there are no valid completed human labels."

    body = f"""# Manual Label Intake Audit

Run date: 2026-06-18.

This audit validates completed rater label files against the fixed manual packet schema and artifact manifest. It is intentionally strict: empty templates and partial rows are rejected as completed labels, and calibration metrics are computed only from valid human-label rows.

## Inputs

- Packet directory: `{summary['packet_dir']}`
- Label files: `{json.dumps(summary['label_files'])}`
- Expected artifacts: {summary['expected_artifact_count']}

## Validation Result

- Raw rows: {summary['raw_label_rows']}
- Valid completed labels: {summary['valid_label_count']}
- Invalid or incomplete rows: {summary['invalid_label_count']}
- Human labels present: `{summary['contains_human_labels']}`
- Ready for calibration claims: `{summary['ready_for_calibration_claims']}`

## Calibration Metrics

{metric_table}

## Output Files

- Summary: `{summary['summary_path']}`
- Validation errors: `{summary['validation_errors_path']}`
- Valid labels: `{summary['valid_labels_path']}`
- Rater coverage: `{summary['rater_coverage_path']}`
- Artifact consensus: `{summary['artifact_consensus_path']}`
- Calibration metrics: `{summary['calibration_metrics_path']}`

## Interpretation

This report supports the paper's current claim boundary. The project now has a reproducible intake path for independent labels, but the checked files do not yet contain completed human-rater evidence unless `Human labels present` is true above.
"""
    path.write_text(body, encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Validate completed manual label files and compute verifier calibration metrics.")
    parser.add_argument("--packet-dir", type=Path, required=True)
    parser.add_argument("--labels", type=Path, nargs="+", required=True)
    parser.add_argument("--output-dir", type=Path, default=Path("artifacts/manual_label_intake_audit"))
    parser.add_argument("--root", type=Path, default=Path("."))
    parser.add_argument("--allow-incomplete", action="store_true", help="Exit 0 even when rows are incomplete; useful for template smoke tests.")
    args = parser.parse_args()

    args.output_dir.mkdir(parents=True, exist_ok=True)
    manifest = load_manifest(args.packet_dir)
    raw_rows = load_labels(args.labels)

    errors = []
    valid_labels = []
    seen_pairs: Counter[tuple[str, str]] = Counter()
    for index, raw in enumerate(raw_rows, start=1):
        row = normalize_label(raw)
        row_errors = validate_label(row, manifest)
        if row.get("rater_id") and row.get("artifact_id"):
            seen_pairs[(row["rater_id"], row["artifact_id"])] += 1
        if row_errors:
            errors.append({
                "row_index": index,
                "source_file": raw.get("_source_file", ""),
                "source_line": raw.get("_source_line", ""),
                "artifact_id": row.get("artifact_id", ""),
                "rater_id": row.get("rater_id", ""),
                "errors": ";".join(row_errors),
            })
        else:
            valid_labels.append(row)

    for (rater_id, artifact_id), count in seen_pairs.items():
        if count > 1:
            errors.append({
                "row_index": "",
                "source_file": "",
                "source_line": "",
                "artifact_id": artifact_id,
                "rater_id": rater_id,
                "errors": f"duplicate_rater_artifact_pair:{count}",
            })

    expected_artifact_ids = set(manifest)
    metric_rows = [
        metric_row(valid_labels, manifest, args.root, mode)
        for mode in ["build_launch_only", "selection_hard_gates", "strict_observed_contract"]
    ] if valid_labels else []
    coverage = coverage_rows(valid_labels, expected_artifact_ids)
    consensus = consensus_rows(valid_labels, manifest)
    agreement = pairwise_agreement(valid_labels)

    valid_labels_path = args.output_dir / "valid_labels.jsonl"
    valid_labels_path.write_text("\n".join(json.dumps(label, sort_keys=True) for label in valid_labels) + ("\n" if valid_labels else ""), encoding="utf-8")

    validation_errors_path = args.output_dir / "validation_errors.csv"
    write_csv(validation_errors_path, errors, ["row_index", "source_file", "source_line", "artifact_id", "rater_id", "errors"])
    rater_coverage_path = args.output_dir / "rater_coverage.csv"
    write_csv(rater_coverage_path, coverage, ["rater_id", "valid_label_count", "expected_artifact_count", "coverage_rate", "missing_artifact_count"])
    artifact_consensus_path = args.output_dir / "artifact_consensus.csv"
    write_csv(
        artifact_consensus_path,
        consensus,
        ["artifact_id", "label_count", "positive_count", "positive_rate", "majority_positive", "modal_playability", "modal_run_outcome", *[f"mean_{field}" for field in SCORE_FIELDS]],
    )
    calibration_metrics_path = args.output_dir / "calibration_metrics.csv"
    write_csv(
        calibration_metrics_path,
        metric_rows,
        ["mode", "tp", "fp", "tn", "fn", "skipped_no_verification", "precision", "recall", "f1", "accuracy"],
    )

    summary_path = args.output_dir / "intake_summary.json"
    report_path = args.output_dir / "manual_label_intake_audit.md"
    summary = {
        "packet_dir": str(args.packet_dir),
        "label_files": [str(path) for path in args.labels],
        "expected_artifact_count": len(manifest),
        "raw_label_rows": len(raw_rows),
        "valid_label_count": len(valid_labels),
        "invalid_label_count": len(errors),
        "contains_human_labels": bool(valid_labels),
        "ready_for_calibration_claims": bool(valid_labels) and not errors,
        "pairwise_binary_positive_agreement": agreement,
        "metrics": metric_rows,
        "summary_path": str(summary_path),
        "validation_errors_path": str(validation_errors_path),
        "valid_labels_path": str(valid_labels_path),
        "rater_coverage_path": str(rater_coverage_path),
        "artifact_consensus_path": str(artifact_consensus_path),
        "calibration_metrics_path": str(calibration_metrics_path),
        "report_path": str(report_path),
    }
    write_json(summary_path, summary)
    write_report(report_path, summary, metric_rows)
    print(report_path)

    if errors and not args.allow_incomplete:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
