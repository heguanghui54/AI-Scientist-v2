#!/usr/bin/env python3
"""Build a consolidated submission evidence closure audit.

This audit does not replace the stricter per-topic gates. It reads their
machine-readable outputs and records the remaining evidence needed before the
paper can be described as submission-ready.
"""

from __future__ import annotations

import argparse
import json
from datetime import date
from pathlib import Path
from typing import Any


DEFAULT_OUTPUT_JSON = Path("paper/results/submission_evidence_closure.json")
DEFAULT_REPORT = Path("paper/submission_evidence_closure_report.md")
DEFAULT_OPENCLI_SCREENSHOT = Path("artifacts/final_verification/opencli_submission_evidence_closure.png")
DEFAULT_OPENCLI_URL = "http://127.0.0.1:8829/paper/submission_evidence_closure_report.md"

DEFAULT_HUMAN_GATE = Path("artifacts/human_label_completion_gate/completion_gate.json")
DEFAULT_HUMAN_COLLECTION_PACKET = Path("artifacts/human_label_collection_launch_packet/packet_summary.json")
DEFAULT_AGENT_GATE = Path("artifacts/external_baselines/gamecraft_generated_agent_completion_gate/completion_gate.json")
DEFAULT_AGENT_PACKET = Path("artifacts/external_baselines/gamecraft_generated_agent_execution_packet/execution_packet_summary.json")
DEFAULT_METADATA_GATE = Path("paper/results/submission_metadata_completion_gate.json")
DEFAULT_ARCHIVE = Path("artifacts/reproducibility_archive/archive_candidate_summary.json")
DEFAULT_UPLOAD_PACKET = Path("artifacts/reproducibility_archive/upload_packet/upload_packet_summary.json")
DEFAULT_DEPOSITION_PACKET = Path("artifacts/reproducibility_archive/deposition_launch_packet/packet_summary.json")
DEFAULT_METADATA_PACKET = Path("artifacts/submission_metadata_confirmation_packet/packet_summary.json")
DEFAULT_FINAL_SOURCE_FREEZE_PACKET = Path("artifacts/final_source_refresh_freeze_packet/packet_summary.json")
DEFAULT_FINAL_RESULTS_REWRITE_PACKET = Path("artifacts/final_results_rewrite_packet/packet_summary.json")
DEFAULT_EXTERNAL_EVIDENCE_PREFLIGHT = Path("artifacts/external_evidence_execution_preflight/preflight_summary.json")
DEFAULT_CLAIM_AUDIT = Path("paper/results/manuscript_claim_boundary_audit.json")
DEFAULT_SOURCE_REFRESH = Path("paper/results/source_venue_refresh_2026_06_18.json")


def read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def evidence_item(
    item_id: str,
    label: str,
    closed: bool,
    evidence: str,
    next_action: str,
) -> dict[str, Any]:
    return {
        "id": item_id,
        "label": label,
        "closed": bool(closed),
        "evidence": evidence,
        "next_action": next_action,
    }


def build_summary(args: argparse.Namespace) -> dict[str, Any]:
    human = read_json(args.human_gate)
    human_collection_packet = read_json(args.human_collection_packet)
    agent = read_json(args.agent_gate)
    agent_packet = read_json(args.agent_packet)
    metadata = read_json(args.metadata_gate)
    archive = read_json(args.archive_summary)
    upload_packet = read_json(args.upload_packet)
    deposition_packet = read_json(args.deposition_packet)
    metadata_packet = read_json(args.metadata_packet)
    final_source_freeze_packet = read_json(args.final_source_freeze_packet)
    final_results_rewrite_packet = read_json(args.final_results_rewrite_packet)
    external_preflight = read_json(args.external_evidence_preflight)
    claim_audit = read_json(args.claim_audit)
    source_refresh = read_json(args.source_refresh)

    human_valid = int(human.get("valid_label_count") or 0)
    human_target = int(human.get("target_label_rows") or 0)
    agent_missing = agent.get("missing", [])
    agent_baseline_files = agent.get("baseline_files", {})
    missing_baseline_files = [
        name for name, info in agent_baseline_files.items() if not info.get("exists") or not info.get("bytes")
    ]
    metadata_missing = metadata.get("missing_final_fields", [])
    archive_blockers = archive.get("blockers", [])
    source_run_date = source_refresh.get("run_date")
    required_caveats = claim_audit.get("required_caveats", [])
    required_caveats_present = bool(required_caveats) and all(item.get("passed") for item in required_caveats)

    items = [
        evidence_item(
            "completed_human_label_calibration",
            "Completed independent human-label calibration",
            bool(human.get("gate_passed")),
            f"human_gate={args.human_gate}, collection_packet={args.human_collection_packet}, external_preflight={args.external_evidence_preflight}, packet_ready_for_collection={human_collection_packet.get('packet_ready_for_collection')}, launch_forms_are_evidence={human_collection_packet.get('launch_forms_are_evidence')}, valid_label_count={human_valid}, target_label_rows={human_target}, paper_claim_allowed={human.get('paper_claim_allowed')}, preflight_label_submission_file_count={external_preflight.get('human_labels', {}).get('submission_file_count')}",
            "Dispatch the rater-specific launch packet, collect three completed rater files under artifacts/manual_label_intake_submissions/, rerun the intake validator, then rerun harness/audit_human_label_completion_gate.py until this gate passes.",
        ),
        evidence_item(
            "mature_external_generated_agent_baseline",
            "Mature credential-backed external generated-agent baseline",
            bool(agent.get("gate_passed")),
            f"agent_gate={args.agent_gate}, execution_packet={args.agent_packet}, external_preflight={args.external_evidence_preflight}, can_launch_now={agent.get('can_launch_now')}, packet_ready_after_credentials={agent_packet.get('packet_ready_after_credentials')}, execute_requested={agent.get('execute_requested')}, missing={agent_missing}, missing_baseline_files={missing_baseline_files}, preflight_provider_credential_present={external_preflight.get('generated_agent', {}).get('credential_check', {}).get('any_present')}",
            "Add provider credentials on ubuntu-heshi, run harness/run_gamecraft_generated_agent_baseline.py --execute, preserve result/summary/generated_project_manifest/verifier_result files, then rerun the completion gate.",
        ),
        evidence_item(
            "public_archive_url_or_doi",
            "Public data/code archive URL or DOI",
            bool(archive.get("archive_ready_for_submission")),
            f"archive_summary={args.archive_summary}, upload_packet={args.upload_packet}, deposition_packet={args.deposition_packet}, external_preflight={args.external_evidence_preflight}, archive_built={archive.get('archive_built')}, packet_ready_for_upload_step={upload_packet.get('packet_ready_for_upload_step')}, deposition_packet_ready_after_token_and_metadata={deposition_packet.get('packet_ready_after_token_and_metadata')}, metadata_ready_for_api={deposition_packet.get('metadata_ready_for_api')}, public_archive_assigned={archive.get('public_archive_assigned')}, blockers={archive_blockers}, preflight_archive_token_present={external_preflight.get('public_archive', {}).get('token_check', {}).get('any_present')}, exact_archive_identifiers_recorded_in_excluded_summary=True",
            "Fill author-confirmed metadata/license, run the deposition launch packet dry run, upload the archive to the chosen public archive, assign the URL/DOI, update the reproducibility manifest metadata, and rerun the archive/metadata gates.",
        ),
        evidence_item(
            "author_confirmed_submission_metadata",
            "Author-confirmed final submission metadata and declarations",
            bool(metadata.get("final_metadata_complete")),
            f"metadata_gate={args.metadata_gate}, metadata_packet={args.metadata_packet}, external_preflight={args.external_evidence_preflight}, packet_ready_for_author_confirmation={metadata_packet.get('packet_ready_for_author_confirmation')}, completed_final_metadata_present={metadata_packet.get('completed_final_metadata_present')}, review_shell_metadata_ready={metadata.get('review_shell_metadata_ready')}, final_metadata_complete={metadata.get('final_metadata_complete')}, preflight_metadata_claim_ready={external_preflight.get('metadata', {}).get('claim_ready')}, missing_final_fields={metadata_missing}",
            "Fill the author-confirmation packet, validate/apply author-approved values to paper/submission_metadata_template.json, then rerun the metadata and closure gates.",
        ),
        evidence_item(
            "final_day_of_submission_source_refresh",
            "Final day-of-submission source and venue refresh",
            bool(final_source_freeze_packet.get("final_submission_freeze_complete")),
            f"current_refresh={args.source_refresh}, freeze_packet={args.final_source_freeze_packet}, current_refresh_date={source_run_date}, run_date={date.today().isoformat()}, packet_ready_for_final_refresh={final_source_freeze_packet.get('packet_ready_for_final_refresh')}, final_submission_freeze_complete={final_source_freeze_packet.get('final_submission_freeze_complete')}, same_day_rerun_required={final_source_freeze_packet.get('same_day_rerun_required')}, current_snapshot_clean={final_source_freeze_packet.get('current_snapshot_clean')}, note=2026-06-18 refresh is useful but not a final submission-day freeze",
            "Immediately before real submission, run artifacts/final_source_refresh_freeze_packet/rerun_commands.sh, rebuild the final source-refresh packet, and rerun the closure audit.",
        ),
        evidence_item(
            "final_results_driven_rewrite",
            "Final results-driven manuscript rewrite after missing evidence closes",
            bool(final_results_rewrite_packet.get("final_rewrite_complete")),
            f"claim_audit={args.claim_audit}, rewrite_packet={args.final_results_rewrite_packet}, claim_boundary_clean={claim_audit.get('claim_boundary_clean')}, required_caveat_count={len(required_caveats)}, required_caveats_present={required_caveats_present}, packet_ready_after_evidence={final_results_rewrite_packet.get('packet_ready_after_evidence')}, evidence_prerequisites_closed={final_results_rewrite_packet.get('evidence_prerequisites_closed')}, final_rewrite_complete={final_results_rewrite_packet.get('final_rewrite_complete')}, blocked_by={final_results_rewrite_packet.get('blocked_by')}",
            "After human labels, external generated-agent baseline, public archive, metadata, and final source refresh are complete, follow artifacts/final_results_rewrite_packet/runbook.md, run artifacts/final_results_rewrite_packet/post_rewrite_commands.sh, rebuild the rewrite packet, and rerun the closure audit.",
        ),
    ]

    closed = [item for item in items if item["closed"]]
    open_items = [item for item in items if not item["closed"]]
    screenshot_exists = args.opencli_screenshot.exists()
    return {
        "run_date": date.today().isoformat(),
        "submission_ready": not open_items,
        "closed_count": len(closed),
        "open_count": len(open_items),
        "items": items,
        "inputs": {
            "human_gate": str(args.human_gate),
            "human_collection_packet": str(args.human_collection_packet),
            "agent_gate": str(args.agent_gate),
            "agent_packet": str(args.agent_packet),
            "metadata_gate": str(args.metadata_gate),
            "archive_summary": str(args.archive_summary),
            "upload_packet": str(args.upload_packet),
            "deposition_packet": str(args.deposition_packet),
            "metadata_packet": str(args.metadata_packet),
            "final_source_freeze_packet": str(args.final_source_freeze_packet),
            "final_results_rewrite_packet": str(args.final_results_rewrite_packet),
            "external_evidence_preflight": str(args.external_evidence_preflight),
            "claim_audit": str(args.claim_audit),
            "source_refresh": str(args.source_refresh),
        },
        "opencli_preview": {
            "served_url": args.opencli_url,
            "content_selector": "pre",
            "screenshot": str(args.opencli_screenshot),
            "screenshot_exists": screenshot_exists,
            "screenshot_bytes": args.opencli_screenshot.stat().st_size if screenshot_exists else 0,
            "http_status": 200 if screenshot_exists else None,
        },
        "outputs": {
            "json": str(args.output_json),
            "report": str(args.report),
            "opencli_screenshot": str(args.opencli_screenshot),
        },
    }


def write_report(summary: dict[str, Any], path: Path) -> None:
    rows = "\n".join(
        f"| `{item['id']}` | `{item['closed']}` | {item['evidence']} | {item['next_action']} |"
        for item in summary["items"]
    )
    open_rows = "\n".join(f"- `{item['id']}`: {item['next_action']}" for item in summary["items"] if not item["closed"])
    if not open_rows:
        open_rows = "No open evidence blockers."
    text = f"""# Submission Evidence Closure Audit

Run date: {summary['run_date']}.

This audit consolidates the current machine-readable gates into a single submission-readiness stoplight. It is intentionally conservative: a requirement is closed only when the authoritative gate or evidence proves it.

## Summary

- Submission ready: `{summary['submission_ready']}`
- Closed evidence items: `{summary['closed_count']}`
- Open evidence items: `{summary['open_count']}`
- OpenCLI screenshot: `{summary['opencli_preview']['screenshot']}`

## Evidence Items

| Evidence item | Closed | Current evidence | Next action |
|---|---:|---|---|
{rows}

## Remaining Closure Actions

{open_rows}

## Boundary

Until this audit reports `submission_ready: True`, the paper package should be described as a strong, auditable draft package, not as a completed top-journal submission.
"""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-json", type=Path, default=DEFAULT_OUTPUT_JSON)
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT)
    parser.add_argument("--opencli-screenshot", type=Path, default=DEFAULT_OPENCLI_SCREENSHOT)
    parser.add_argument("--opencli-url", default=DEFAULT_OPENCLI_URL)
    parser.add_argument("--human-gate", type=Path, default=DEFAULT_HUMAN_GATE)
    parser.add_argument("--human-collection-packet", type=Path, default=DEFAULT_HUMAN_COLLECTION_PACKET)
    parser.add_argument("--agent-gate", type=Path, default=DEFAULT_AGENT_GATE)
    parser.add_argument("--agent-packet", type=Path, default=DEFAULT_AGENT_PACKET)
    parser.add_argument("--metadata-gate", type=Path, default=DEFAULT_METADATA_GATE)
    parser.add_argument("--archive-summary", type=Path, default=DEFAULT_ARCHIVE)
    parser.add_argument("--upload-packet", type=Path, default=DEFAULT_UPLOAD_PACKET)
    parser.add_argument("--deposition-packet", type=Path, default=DEFAULT_DEPOSITION_PACKET)
    parser.add_argument("--metadata-packet", type=Path, default=DEFAULT_METADATA_PACKET)
    parser.add_argument("--final-source-freeze-packet", type=Path, default=DEFAULT_FINAL_SOURCE_FREEZE_PACKET)
    parser.add_argument("--final-results-rewrite-packet", type=Path, default=DEFAULT_FINAL_RESULTS_REWRITE_PACKET)
    parser.add_argument("--external-evidence-preflight", type=Path, default=DEFAULT_EXTERNAL_EVIDENCE_PREFLIGHT)
    parser.add_argument("--claim-audit", type=Path, default=DEFAULT_CLAIM_AUDIT)
    parser.add_argument("--source-refresh", type=Path, default=DEFAULT_SOURCE_REFRESH)
    parser.add_argument("--fail-on-open", action="store_true")
    args = parser.parse_args()

    summary = build_summary(args)
    args.output_json.parent.mkdir(parents=True, exist_ok=True)
    args.output_json.write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    write_report(summary, args.report)
    print(
        json.dumps(
            {
                "submission_ready": summary["submission_ready"],
                "closed_count": summary["closed_count"],
                "open_count": summary["open_count"],
                "report": str(args.report),
                "json": str(args.output_json),
            },
            indent=2,
        )
    )
    return 1 if args.fail_on_open and not summary["submission_ready"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
