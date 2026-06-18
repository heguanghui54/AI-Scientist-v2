#!/usr/bin/env python3
"""Build rater-specific launch materials for the human-label study.

The output packet is intentionally not a completed-label evidence source. It
contains blank, rater-prefilled forms and coordinator instructions so the human
calibration blocker can move from "protocol exists" to "ready to dispatch".
"""

from __future__ import annotations

import argparse
import csv
import json
from datetime import date
from pathlib import Path
from typing import Any


DEFAULT_PACKET_DIR = Path("artifacts/manual_calibration_packet")
DEFAULT_STUDY_READINESS = Path("artifacts/human_label_study_package/package_readiness.json")
DEFAULT_HUMAN_GATE = Path("artifacts/human_label_completion_gate/completion_gate.json")
DEFAULT_OUTPUT_DIR = Path("artifacts/human_label_collection_launch_packet")
DEFAULT_REPORT = Path("paper/human_label_collection_launch_packet_report.md")


def read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def load_template_headers(path: Path) -> list[str]:
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.reader(handle)
        return next(reader)


def blank_csv_row(headers: list[str], rater_id: str, artifact: dict[str, Any]) -> dict[str, str]:
    row = {field: "" for field in headers}
    row["rater_id"] = rater_id
    row["artifact_id"] = str(artifact.get("artifact_id", ""))
    row["prompt_id"] = str(artifact.get("prompt_id", ""))
    row["node_id"] = str(artifact.get("node_id", ""))
    return row


def blank_jsonl_row(rater_id: str, artifact: dict[str, Any]) -> dict[str, Any]:
    return {
        "rater_id": rater_id,
        "artifact_id": artifact.get("artifact_id", ""),
        "prompt_id": artifact.get("prompt_id", ""),
        "node_id": artifact.get("node_id", ""),
        "_completion_status": "blank_prefilled_form_not_a_label",
    }


def write_rater_csv(path: Path, headers: list[str], rater_id: str, artifacts: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=headers)
        writer.writeheader()
        for artifact in artifacts:
            writer.writerow(blank_csv_row(headers, rater_id, artifact))


def write_rater_jsonl(path: Path, rater_id: str, artifacts: list[dict[str, Any]]) -> None:
    lines = [json.dumps(blank_jsonl_row(rater_id, artifact), sort_keys=True) for artifact in artifacts]
    write_text(path, "\n".join(lines) + "\n")


def rater_briefing(rater_id: str, artifact_count: int, packet_dir: Path) -> str:
    return f"""# Rater Briefing: {rater_id}

You are reviewing {artifact_count} blinded Metroidvania microgame artifacts.

## What To Open

- Review page: `{packet_dir / 'review_packet.html'}`
- Artifact manifest: `{packet_dir / 'artifact_manifest.json'}`
- Schema: `{packet_dir / 'label_schema.json'}`
- Instructions: `{packet_dir / 'rater_instructions.md'}`

## What To Complete

Use either `labels_{rater_id}.jsonl` or `labels_{rater_id}.csv` from this folder.
Keep `rater_id`, `artifact_id`, `prompt_id`, and `node_id` unchanged.

For each artifact:

- Set `reviewed_screenshot` and `reviewed_trace_video`.
- Choose `run_outcome` and `playability_label`.
- Fill numeric scores on the 0-5 scale from the instructions.
- Set `confidence` from 1-5.
- Record short notes when evidence is ambiguous.

The prefilled file is blank by design. It must not be treated as completed
human-label evidence until every required field has been filled and the intake
validator passes.
"""


def coordinator_runbook(summary: dict[str, Any]) -> str:
    return f"""# Human-Label Collection Launch Runbook

Run date: {summary['run_date']}.

This launch packet prepares rater-specific blank forms for the blinded
20-artifact calibration packet. It does not contain completed human labels.

## Dispatch

1. Send each rater only their own folder under `{summary['output_dir']}` plus access to the rater-facing review packet.
2. Do not send `artifacts/manual_calibration_packet/blinding_key_private.json`.
3. Ask raters to complete one format only: JSONL is preferred, CSV is acceptable.
4. Store returned files under `artifacts/manual_label_intake_submissions/` with stable names such as `rater_01.jsonl`.

## Intake

After all returned files are saved, run:

```bash
python3 harness/validate_manual_label_intake.py \\
  --packet-dir artifacts/manual_calibration_packet \\
  --labels artifacts/manual_label_intake_submissions/*.jsonl \\
  --output-dir artifacts/manual_label_intake_audit
```

Then rerun:

```bash
python3 harness/audit_human_label_completion_gate.py
python3 harness/audit_submission_evidence_closure.py
```

## Boundary

- Packet ready for collection: `{summary['packet_ready_for_collection']}`
- Completed human labels present: `{summary['completed_human_labels_present']}`
- Valid label rows currently counted: `{summary['valid_label_count']}`
- Target label rows: `{summary['target_label_rows']}`
- Paper claim allowed: `{summary['paper_claim_allowed']}`

Blank launch forms are deliberately outside `artifacts/manual_label_intake_submissions/`
and must not be counted as evidence.
"""


def intake_instructions(summary: dict[str, Any]) -> str:
    return f"""# Intake Instructions

This file describes how completed rater submissions should enter the evidence
pipeline.

## Expected Completed Files

- `artifacts/manual_label_intake_submissions/rater_01.jsonl`
- `artifacts/manual_label_intake_submissions/rater_02.jsonl`
- `artifacts/manual_label_intake_submissions/rater_03.jsonl`

CSV submissions are acceptable if converted or passed directly to the validator.
Do not overwrite the launch-packet blanks.

## Evidence Gate

The current launch packet reports:

- `completed_human_labels_present`: `{summary['completed_human_labels_present']}`
- `valid_label_count`: `{summary['valid_label_count']}`
- `target_label_rows`: `{summary['target_label_rows']}`
- `paper_claim_allowed`: `{summary['paper_claim_allowed']}`

Only the validator and completion gate can promote returned files into
human-calibration evidence.
"""


def packet_readme(summary: dict[str, Any]) -> str:
    return f"""# Human-Label Collection Launch Packet

Run date: {summary['run_date']}.

This folder contains rater-specific blank label forms and coordinator handoff
materials for the blinded calibration study.

## Summary

- Packet ready for collection: `{summary['packet_ready_for_collection']}`
- Raters: `{summary['target_rater_count']}`
- Artifacts per rater: `{summary['artifact_count']}`
- Target label rows: `{summary['target_label_rows']}`
- Completed human labels present: `{summary['completed_human_labels_present']}`
- Paper claim allowed: `{summary['paper_claim_allowed']}`

## Files

- `coordinator_runbook.md`
- `intake_instructions.md`
- `rater_assignment_manifest.json`
- `manifest.csv`
- `packet_summary.json`
- `rater_01/`, `rater_02/`, `rater_03/`

## Boundary

The packet is a launch artifact, not a result artifact. It should help collect
the missing labels, but it does not close the human-label completion gate.
"""


def write_report(summary: dict[str, Any], path: Path) -> None:
    rater_rows = "\n".join(
        f"| `{rater['rater_id']}` | `{rater['csv']}` | `{rater['jsonl']}` | `{rater['briefing']}` |"
        for rater in summary["rater_packets"]
    )
    check_rows = "\n".join(
        f"| `{item['id']}` | `{item['passed']}` | {item['detail']} |"
        for item in summary["checks"]
    )
    text = f"""# Human-Label Collection Launch Packet Report

Run date: {summary['run_date']}.

This report records a rater-specific collection launch packet for the blinded
20-artifact manual calibration study. It is an operational handoff, not
completed human-label evidence.

## Summary

- Packet directory: `{summary['output_dir']}`
- Source packet: `{summary['source_packet_dir']}`
- Packet ready for collection: `{summary['packet_ready_for_collection']}`
- Completed human labels present: `{summary['completed_human_labels_present']}`
- Valid label rows: `{summary['valid_label_count']}`
- Target label rows: `{summary['target_label_rows']}`
- Paper claim allowed: `{summary['paper_claim_allowed']}`

## Rater Packets

| Rater | CSV | JSONL | Briefing |
|---|---|---|---|
{rater_rows}

## Checks

| Check | Passed | Detail |
|---|---:|---|
{check_rows}

## Next Action

Dispatch the rater folders, collect completed submissions under
`artifacts/manual_label_intake_submissions/`, rerun the intake validator, and
rerun the human-label completion gate.

## Boundary

Generated blank launch forms must not be counted as completed labels. Human
calibration, verifier-human agreement, F1, and preference claims remain blocked
until the completion gate passes.
"""
    write_text(path, text)


def build(args: argparse.Namespace) -> dict[str, Any]:
    artifact_manifest = read_json(args.packet_dir / "artifact_manifest.json")
    schema = read_json(args.packet_dir / "label_schema.json")
    study = read_json(args.study_readiness)
    gate = read_json(args.human_gate)
    template_headers = load_template_headers(args.packet_dir / "labels_template.csv")
    artifacts = artifact_manifest.get("artifacts", [])
    target_rater_count = int(study.get("target_rater_count") or 3)
    rater_ids = [f"rater_{idx:02d}" for idx in range(1, target_rater_count + 1)]
    target_label_rows = len(artifacts) * len(rater_ids)

    args.output_dir.mkdir(parents=True, exist_ok=True)
    rater_packets: list[dict[str, str]] = []
    assignment_rows: list[dict[str, str]] = []
    for rater_id in rater_ids:
        rater_dir = args.output_dir / rater_id
        csv_path = rater_dir / f"labels_{rater_id}.csv"
        jsonl_path = rater_dir / f"labels_{rater_id}.jsonl"
        briefing_path = rater_dir / "rater_briefing.md"
        write_rater_csv(csv_path, template_headers, rater_id, artifacts)
        write_rater_jsonl(jsonl_path, rater_id, artifacts)
        write_text(briefing_path, rater_briefing(rater_id, len(artifacts), args.packet_dir))
        rater_packets.append(
            {
                "rater_id": rater_id,
                "csv": str(csv_path),
                "jsonl": str(jsonl_path),
                "briefing": str(briefing_path),
            }
        )
        for artifact in artifacts:
            assignment_rows.append(
                {
                    "rater_id": rater_id,
                    "artifact_id": str(artifact.get("artifact_id", "")),
                    "prompt_id": str(artifact.get("prompt_id", "")),
                    "node_id": str(artifact.get("node_id", "")),
                    "screenshot": str(artifact.get("screenshot", "")),
                    "trace_video": str(artifact.get("trace_video", "")),
                    "has_trace_video": str(bool(artifact.get("has_trace_video"))).lower(),
                }
            )

    manifest_csv = args.output_dir / "manifest.csv"
    with manifest_csv.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=[
                "rater_id",
                "artifact_id",
                "prompt_id",
                "node_id",
                "screenshot",
                "trace_video",
                "has_trace_video",
            ],
        )
        writer.writeheader()
        writer.writerows(assignment_rows)

    completed_labels_present = bool(gate.get("valid_label_count") or 0)
    valid_label_count = int(gate.get("valid_label_count") or 0)
    paper_claim_allowed = bool(gate.get("paper_claim_allowed"))
    required_fields = set(schema.get("required", []))
    checks = [
        {
            "id": "source_packet_artifacts_present",
            "passed": len(artifacts) > 0,
            "detail": f"artifact_count={len(artifacts)}",
        },
        {
            "id": "study_package_ready_for_collection",
            "passed": bool(study.get("ready_for_collection")),
            "detail": f"study_readiness={args.study_readiness}",
        },
        {
            "id": "target_rows_match_gate",
            "passed": target_label_rows == int(gate.get("target_label_rows") or target_label_rows),
            "detail": f"launch_target={target_label_rows}, gate_target={gate.get('target_label_rows')}",
        },
        {
            "id": "required_schema_fields_available",
            "passed": {"rater_id", "artifact_id", "prompt_id", "node_id", "run_outcome", "playability_label", "confidence"}.issubset(required_fields),
            "detail": "required_fields=" + ",".join(sorted(required_fields)),
        },
        {
            "id": "blank_forms_not_human_labels",
            "passed": not completed_labels_present and valid_label_count == 0 and not paper_claim_allowed,
            "detail": f"valid_label_count={valid_label_count}, paper_claim_allowed={paper_claim_allowed}",
        },
    ]
    packet_ready = all(item["passed"] for item in checks[:4])
    summary = {
        "run_date": date.today().isoformat(),
        "packet_name": "human_label_collection_launch_packet",
        "source_packet_dir": str(args.packet_dir),
        "study_readiness": str(args.study_readiness),
        "human_gate": str(args.human_gate),
        "output_dir": str(args.output_dir),
        "artifact_count": len(artifacts),
        "target_rater_count": len(rater_ids),
        "rater_ids": rater_ids,
        "target_label_rows": target_label_rows,
        "packet_ready_for_collection": packet_ready,
        "completed_human_labels_present": completed_labels_present,
        "valid_label_count": valid_label_count,
        "paper_claim_allowed": paper_claim_allowed,
        "launch_forms_are_evidence": False,
        "claim_boundary": "Collection launch materials do not support verifier-human agreement, F1, preference, or final human-calibration claims.",
        "checks": checks,
        "rater_packets": rater_packets,
        "outputs": {
            "readme": str(args.output_dir / "README.md"),
            "coordinator_runbook": str(args.output_dir / "coordinator_runbook.md"),
            "intake_instructions": str(args.output_dir / "intake_instructions.md"),
            "assignment_manifest_json": str(args.output_dir / "rater_assignment_manifest.json"),
            "assignment_manifest_csv": str(manifest_csv),
            "summary_json": str(args.output_dir / "packet_summary.json"),
            "report": str(args.report),
        },
    }
    write_text(args.output_dir / "README.md", packet_readme(summary))
    write_text(args.output_dir / "coordinator_runbook.md", coordinator_runbook(summary))
    write_text(args.output_dir / "intake_instructions.md", intake_instructions(summary))
    write_text(
        args.output_dir / "rater_assignment_manifest.json",
        json.dumps({"assignments": assignment_rows}, indent=2, sort_keys=True) + "\n",
    )
    write_text(args.output_dir / "packet_summary.json", json.dumps(summary, indent=2, sort_keys=True) + "\n")
    write_report(summary, args.report)
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--packet-dir", type=Path, default=DEFAULT_PACKET_DIR)
    parser.add_argument("--study-readiness", type=Path, default=DEFAULT_STUDY_READINESS)
    parser.add_argument("--human-gate", type=Path, default=DEFAULT_HUMAN_GATE)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT)
    parser.add_argument("--fail-if-not-ready", action="store_true")
    args = parser.parse_args()
    summary = build(args)
    print(
        json.dumps(
            {
                "packet_ready_for_collection": summary["packet_ready_for_collection"],
                "completed_human_labels_present": summary["completed_human_labels_present"],
                "valid_label_count": summary["valid_label_count"],
                "target_label_rows": summary["target_label_rows"],
                "report": summary["outputs"]["report"],
                "summary_json": summary["outputs"]["summary_json"],
            },
            indent=2,
        )
    )
    return 1 if args.fail_if_not_ready and not summary["packet_ready_for_collection"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
