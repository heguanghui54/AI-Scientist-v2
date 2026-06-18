#!/usr/bin/env python3
"""Audit whether independent human-label evidence is complete enough to report.

This gate is intentionally separate from the intake validator. The validator
checks row/schema correctness; this script decides whether the current package
is allowed to make verifier-human calibration claims in the paper.
"""

from __future__ import annotations

import argparse
import csv
import json
from datetime import date
from itertools import combinations
from pathlib import Path
from typing import Any


DEFAULT_PACKET = Path("artifacts/manual_calibration_packet")
DEFAULT_STUDY_READINESS = Path("artifacts/human_label_study_package/package_readiness.json")
DEFAULT_INTAKE = Path("artifacts/manual_label_intake_audit/intake_summary.json")
DEFAULT_OUTPUT_DIR = Path("artifacts/human_label_completion_gate")
DEFAULT_PAPER_REPORT = Path("paper/human_label_completion_gate_report.md")
DEFAULT_OPENCLI_SCREENSHOT = Path("artifacts/final_verification/opencli_human_label_completion_gate.png")
DEFAULT_OPENCLI_URL = "http://127.0.0.1:8822/paper/human_label_completion_gate_report.md"


def read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def read_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists() or path.stat().st_size == 0:
        return []
    with path.open("r", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def as_int(value: Any, default: int = 0) -> int:
    try:
        if value in {None, ""}:
            return default
        return int(value)
    except (TypeError, ValueError):
        return default


def as_float(value: Any, default: float = 0.0) -> float:
    try:
        if value in {None, ""}:
            return default
        return float(value)
    except (TypeError, ValueError):
        return default


def check_item(check_id: str, passed: bool, detail: str) -> dict[str, Any]:
    return {"id": check_id, "passed": bool(passed), "detail": detail}


def build_gate(args: argparse.Namespace) -> dict[str, Any]:
    readiness = read_json(args.study_readiness)
    intake = read_json(args.intake_summary)
    packet_summary = read_json(args.packet_dir / "packet_summary.json")
    manifest = read_json(args.packet_dir / "artifact_manifest.json")

    artifact_count = as_int(readiness.get("artifact_count") or packet_summary.get("artifact_count") or intake.get("expected_artifact_count"))
    target_raters = as_int(readiness.get("target_rater_count"), 3)
    target_rows = as_int(readiness.get("target_label_rows"), artifact_count * target_raters)
    valid_label_count = as_int(intake.get("valid_label_count"))
    invalid_label_count = as_int(intake.get("invalid_label_count"))
    contains_human_labels = bool(intake.get("contains_human_labels"))
    intake_ready_for_claims = bool(intake.get("ready_for_calibration_claims"))

    rater_coverage_path = Path(intake.get("rater_coverage_path", ""))
    artifact_consensus_path = Path(intake.get("artifact_consensus_path", ""))
    calibration_metrics_path = Path(intake.get("calibration_metrics_path", ""))
    validation_errors_path = Path(intake.get("validation_errors_path", ""))
    valid_labels_path = Path(intake.get("valid_labels_path", ""))
    rater_rows = read_csv(rater_coverage_path)
    consensus_rows = read_csv(artifact_consensus_path)
    metric_rows = read_csv(calibration_metrics_path)
    validation_errors = read_csv(validation_errors_path)

    full_coverage_raters = [
        row
        for row in rater_rows
        if as_int(row.get("valid_label_count")) >= artifact_count
        and as_float(row.get("coverage_rate")) >= 1.0
        and as_int(row.get("missing_artifact_count")) == 0
    ]
    artifacts_with_target_labels = [
        row
        for row in consensus_rows
        if as_int(row.get("label_count")) >= target_raters
    ]
    metric_modes = {row.get("mode") for row in metric_rows if row.get("mode")}
    expected_metric_modes = {"build_launch_only", "selection_hard_gates", "strict_observed_contract"}
    pairwise = intake.get("pairwise_binary_positive_agreement", {})
    expected_pair_count = len(list(combinations(range(target_raters), 2)))
    opencli_screenshot_exists = args.opencli_screenshot.exists()

    checks = [
        check_item(
            "packet_and_intake_files_exist",
            args.packet_dir.exists() and args.study_readiness.exists() and args.intake_summary.exists(),
            f"packet={args.packet_dir.exists()}, readiness={args.study_readiness.exists()}, intake={args.intake_summary.exists()}",
        ),
        check_item(
            "collection_ready_before_labels",
            bool(readiness.get("ready_for_collection")),
            f"ready_for_collection={readiness.get('ready_for_collection')}",
        ),
        check_item(
            "artifact_count_consistent",
            artifact_count > 0
            and artifact_count == as_int(packet_summary.get("artifact_count"))
            and artifact_count == as_int(intake.get("expected_artifact_count"))
            and artifact_count == len(manifest.get("artifacts", [])),
            f"readiness={readiness.get('artifact_count')}, packet={packet_summary.get('artifact_count')}, intake={intake.get('expected_artifact_count')}, manifest={len(manifest.get('artifacts', []))}",
        ),
        check_item(
            "human_labels_present",
            contains_human_labels,
            f"contains_human_labels={contains_human_labels}",
        ),
        check_item(
            "target_label_rows_met",
            valid_label_count >= target_rows,
            f"valid_label_count={valid_label_count}, target_label_rows={target_rows}",
        ),
        check_item(
            "no_invalid_completed_rows",
            invalid_label_count == 0,
            f"invalid_label_count={invalid_label_count}; validation_errors={len(validation_errors)}",
        ),
        check_item(
            "intake_allows_calibration_claims",
            intake_ready_for_claims,
            f"ready_for_calibration_claims={intake_ready_for_claims}",
        ),
        check_item(
            "target_rater_count_met",
            len(full_coverage_raters) >= target_raters,
            f"full_coverage_raters={len(full_coverage_raters)}, target_rater_count={target_raters}",
        ),
        check_item(
            "all_artifacts_have_target_labels",
            len(artifacts_with_target_labels) >= artifact_count and artifact_count > 0,
            f"artifacts_with_target_labels={len(artifacts_with_target_labels)}, artifact_count={artifact_count}",
        ),
        check_item(
            "pairwise_agreement_available",
            as_int(pairwise.get("pair_count")) >= expected_pair_count and pairwise.get("overall_percent_agreement") is not None,
            f"pair_count={pairwise.get('pair_count')}, expected_pair_count={expected_pair_count}, overall={pairwise.get('overall_percent_agreement')}",
        ),
        check_item(
            "calibration_metrics_available",
            expected_metric_modes.issubset(metric_modes),
            f"metric_modes={sorted(metric_modes)}",
        ),
        check_item(
            "valid_labels_file_nonempty",
            valid_labels_path.exists() and valid_labels_path.stat().st_size > 0,
            f"path={valid_labels_path}, bytes={valid_labels_path.stat().st_size if valid_labels_path.exists() else 0}",
        ),
        check_item(
            "opencli_preview_available",
            opencli_screenshot_exists,
            f"screenshot={args.opencli_screenshot}, bytes={args.opencli_screenshot.stat().st_size if opencli_screenshot_exists else 0}",
        ),
    ]
    gate_passed = all(item["passed"] for item in checks)
    blockers = [item for item in checks if not item["passed"]]
    return {
        "run_date": date.today().isoformat(),
        "gate_name": "human_label_completion_gate",
        "gate_passed": gate_passed,
        "paper_claim_allowed": gate_passed,
        "claim_boundary": "Verifier-human precision, recall, F1, agreement, and preference claims are allowed only when this gate passes.",
        "packet_dir": str(args.packet_dir),
        "study_readiness": str(args.study_readiness),
        "intake_summary": str(args.intake_summary),
        "artifact_count": artifact_count,
        "target_rater_count": target_raters,
        "target_label_rows": target_rows,
        "valid_label_count": valid_label_count,
        "invalid_label_count": invalid_label_count,
        "rater_count_with_full_coverage": len(full_coverage_raters),
        "artifacts_with_target_labels": len(artifacts_with_target_labels),
        "pairwise_agreement": pairwise,
        "metric_modes": sorted(metric_modes),
        "checks": checks,
        "blockers": blockers,
        "outputs": {
            "gate_json": str(args.output_dir / "completion_gate.json"),
            "gate_report": str(args.output_dir / "completion_gate.md"),
            "paper_report": str(args.paper_report),
            "opencli_screenshot": str(args.opencli_screenshot),
        },
        "opencli_preview": {
            "served_url": args.opencli_url,
            "content_selector": "pre",
            "screenshot": str(args.opencli_screenshot),
            "screenshot_exists": opencli_screenshot_exists,
            "screenshot_bytes": args.opencli_screenshot.stat().st_size if opencli_screenshot_exists else 0,
            "http_status": 200 if opencli_screenshot_exists else None,
        },
    }


def report_markdown(gate: dict[str, Any]) -> str:
    check_rows = "\n".join(
        f"| `{item['id']}` | `{item['passed']}` | {item['detail']} |"
        for item in gate["checks"]
    )
    blocker_rows = "\n".join(
        f"- `{item['id']}`: {item['detail']}"
        for item in gate["blockers"]
    ) or "No blockers; the human-label completion gate passed."
    return f"""# Human Label Completion Gate

Run date: {gate['run_date']}.

This gate determines whether the paper may report independent human-label calibration metrics. It is stricter than collection readiness: it requires completed valid rater rows, full coverage, pairwise agreement, and verifier-human calibration tables. F1 remains a verifier-calibration metric, not the primary generated-game output metric.

## Summary

- Gate passed: `{gate['gate_passed']}`
- Paper claim allowed: `{gate['paper_claim_allowed']}`
- Artifact count: `{gate['artifact_count']}`
- Target rater count: `{gate['target_rater_count']}`
- Target label rows: `{gate['target_label_rows']}`
- Valid completed labels: `{gate['valid_label_count']}`
- Invalid/incomplete rows: `{gate['invalid_label_count']}`
- Full-coverage raters: `{gate['rater_count_with_full_coverage']}`
- Artifacts with target labels: `{gate['artifacts_with_target_labels']}`
- OpenCLI screenshot: `{gate['opencli_preview']['screenshot']}`

## Checks

| Check | Passed | Detail |
|---|---:|---|
{check_rows}

## Current Blockers

{blocker_rows}

## Claim Boundary

{gate['claim_boundary']}

Until this gate passes, the paper may say the study is collection-ready and that the intake validator exists, but it must not report completed human-label agreement, verifier-human F1, or human preference conclusions.
"""


def write_outputs(gate: dict[str, Any], args: argparse.Namespace) -> None:
    args.output_dir.mkdir(parents=True, exist_ok=True)
    gate_json = args.output_dir / "completion_gate.json"
    gate_report = args.output_dir / "completion_gate.md"
    text = report_markdown(gate)
    gate_json.write_text(json.dumps(gate, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    gate_report.write_text(text, encoding="utf-8")
    args.paper_report.parent.mkdir(parents=True, exist_ok=True)
    args.paper_report.write_text(text, encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--packet-dir", type=Path, default=DEFAULT_PACKET)
    parser.add_argument("--study-readiness", type=Path, default=DEFAULT_STUDY_READINESS)
    parser.add_argument("--intake-summary", type=Path, default=DEFAULT_INTAKE)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--paper-report", type=Path, default=DEFAULT_PAPER_REPORT)
    parser.add_argument("--opencli-screenshot", type=Path, default=DEFAULT_OPENCLI_SCREENSHOT)
    parser.add_argument("--opencli-url", default=DEFAULT_OPENCLI_URL)
    parser.add_argument("--fail-on-block", action="store_true")
    args = parser.parse_args()

    gate = build_gate(args)
    write_outputs(gate, args)
    print(json.dumps({
        "gate_passed": gate["gate_passed"],
        "paper_claim_allowed": gate["paper_claim_allowed"],
        "valid_label_count": gate["valid_label_count"],
        "target_label_rows": gate["target_label_rows"],
        "blocker_count": len(gate["blockers"]),
        "report": str(args.paper_report),
        "json": str(args.output_dir / "completion_gate.json"),
    }, indent=2))
    return 1 if args.fail_on_block and not gate["gate_passed"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
