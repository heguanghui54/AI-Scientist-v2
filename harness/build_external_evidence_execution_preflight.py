#!/usr/bin/env python3
"""Build a no-secret preflight for externally blocked submission evidence.

This packet records the current operator-facing state of the remaining blockers
that require external input: human labels, generated-agent credentials, author
metadata, and public archive deposition. It does not close any blocker and does
not expose tokens or personal metadata.
"""

from __future__ import annotations

import argparse
import json
import os
import re
from datetime import date
from pathlib import Path
from typing import Any


DEFAULT_OUTPUT_DIR = Path("artifacts/external_evidence_execution_preflight")
DEFAULT_REPORT = Path("paper/external_evidence_execution_preflight_report.md")
DEFAULT_HUMAN_GATE = Path("artifacts/human_label_completion_gate/completion_gate.json")
DEFAULT_HUMAN_COLLECTION_PACKET = Path("artifacts/human_label_collection_launch_packet/packet_summary.json")
DEFAULT_LABEL_SUBMISSIONS_DIR = Path("artifacts/manual_label_intake_submissions")
DEFAULT_AGENT_GATE = Path("artifacts/external_baselines/gamecraft_generated_agent_completion_gate/completion_gate.json")
DEFAULT_AGENT_PACKET = Path("artifacts/external_baselines/gamecraft_generated_agent_execution_packet/execution_packet_summary.json")
DEFAULT_AGENT_BASELINE_DIR = Path("artifacts/external_baselines/gamecraft_generated_agent_baseline")
DEFAULT_METADATA_GATE = Path("paper/results/submission_metadata_completion_gate.json")
DEFAULT_METADATA_PACKET = Path("artifacts/submission_metadata_confirmation_packet/packet_summary.json")
DEFAULT_METADATA_VALIDATION = Path("artifacts/submission_metadata_confirmation_packet/validation_result.json")
DEFAULT_ARCHIVE_SUMMARY = Path("artifacts/reproducibility_archive/archive_candidate_summary.json")
DEFAULT_UPLOAD_PACKET = Path("artifacts/reproducibility_archive/upload_packet/upload_packet_summary.json")
DEFAULT_DEPOSITION_PACKET = Path("artifacts/reproducibility_archive/deposition_launch_packet/packet_summary.json")
DEFAULT_SOURCE_PACKET = Path("artifacts/final_source_refresh_freeze_packet/packet_summary.json")
DEFAULT_REWRITE_PACKET = Path("artifacts/final_results_rewrite_packet/packet_summary.json")


PROVIDER_KEYS = [
    "OPENAI_API_KEY",
    "ANTHROPIC_API_KEY",
    "GOOGLE_API_KEY",
    "GEMINI_API_KEY",
]

ARCHIVE_TOKEN_KEYS = [
    "ZENODO_TOKEN",
    "ZENODO_ACCESS_TOKEN",
]

EXPECTED_AGENT_OUTPUTS = [
    "result.json",
    "summary.json",
    "generated_project_manifest.json",
    "verifier_result.json",
]


def read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def env_key_present(key: str, env_file: Path) -> bool:
    if os.environ.get(key):
        return True
    if not env_file.exists():
        return False
    text = env_file.read_text(encoding="utf-8", errors="ignore")
    return bool(re.search(rf"(^|\n)\s*(export\s+)?{re.escape(key)}\s*=", text))


def check_key_group(keys: list[str], env_file: Path) -> dict[str, Any]:
    present = {key: env_key_present(key, env_file) for key in keys}
    return {
        "any_present": any(present.values()),
        "present_keys": [key for key, value in present.items() if value],
        "missing_keys": [key for key, value in present.items() if not value],
        "secret_values_recorded": False,
    }


def list_files(path: Path) -> list[str]:
    if not path.exists():
        return []
    return sorted(str(item) for item in path.rglob("*") if item.is_file())


def expected_files(base: Path, names: list[str]) -> dict[str, dict[str, Any]]:
    entries: dict[str, dict[str, Any]] = {}
    for name in names:
        path = base / name
        entries[name] = {
            "path": str(path),
            "exists": path.exists(),
            "bytes": path.stat().st_size if path.exists() and path.is_file() else 0,
        }
    return entries


def write_runbook(summary: dict[str, Any], path: Path) -> None:
    text = f"""# External Evidence Execution Preflight Runbook

Run date: {summary['run_date']}.

This runbook is for the remaining evidence gates that require external input.
It records no secrets and does not close any gate by itself.

## Current Stoplight

- Human labels ready to claim: `{summary['human_labels']['claim_ready']}`
- Generated-agent baseline ready to claim: `{summary['generated_agent']['claim_ready']}`
- Author metadata ready to claim: `{summary['metadata']['claim_ready']}`
- Public archive ready to claim: `{summary['public_archive']['claim_ready']}`
- Overall externally blocked gates closed: `{summary['externally_blocked_gates_closed']}`

## Operator Order

1. Dispatch `artifacts/human_label_collection_launch_packet/` and collect completed rater files under `artifacts/manual_label_intake_submissions/`.
2. Add provider credentials on the intended execution host and run the GameCraft generated-agent execution packet.
3. Fill the author metadata confirmation packet and run its validator without placeholders.
4. Add archive deposition token and author-approved archive metadata, then run the deposition packet dry run before any publish action.
5. Rerun source-freeze and final-rewrite packets after the evidence files change.
"""
    path.write_text(text, encoding="utf-8")


def write_checklist(summary: dict[str, Any], path: Path) -> None:
    text = f"""# External Evidence Missing Inputs Checklist

Run date: {summary['run_date']}.

- [ ] Three completed rater submissions are present under `artifacts/manual_label_intake_submissions/`.
- [ ] Human-label completion gate reports `gate_passed: true`.
- [ ] At least one provider credential is available on the execution host.
- [ ] GameCraft generated-agent baseline output files are preserved.
- [ ] Generated-agent completion gate reports `gate_passed: true`.
- [ ] Author metadata form and roster are filled with non-placeholder values.
- [ ] Metadata validator reports `final_metadata_complete: true`.
- [ ] Zenodo or chosen archive token is available to the deposition client.
- [ ] Public archive URL/DOI is assigned and recorded in metadata.
- [ ] Final source-freeze and final-rewrite packets are rerun after all above evidence changes.

Current missing provider keys checked locally: `{', '.join(summary['generated_agent']['credential_check']['missing_keys'])}`
Current missing archive token keys checked locally: `{', '.join(summary['public_archive']['token_check']['missing_keys'])}`
"""
    path.write_text(text, encoding="utf-8")


def write_report(summary: dict[str, Any], path: Path) -> None:
    rows = "\n".join(
        f"| `{name}` | `{payload['claim_ready']}` | {payload['evidence']} | {payload['next_action']} |"
        for name, payload in summary["gate_summaries"].items()
    )
    text = f"""# External Evidence Execution Preflight

Run date: {summary['run_date']}.

This report records no-secret preflight checks for the externally blocked
evidence gates. It is an operator handoff, not completed evidence.

## Summary

- Externally blocked gates closed: `{summary['externally_blocked_gates_closed']}`
- Safe to proceed after external inputs: `{summary['safe_to_proceed_after_external_inputs']}`
- Secret values recorded: `{summary['secret_values_recorded']}`
- Label submission files found: `{summary['human_labels']['submission_file_count']}`
- Provider credential present locally: `{summary['generated_agent']['credential_check']['any_present']}`
- Archive token present locally: `{summary['public_archive']['token_check']['any_present']}`
- Metadata complete: `{summary['metadata']['claim_ready']}`

## Gate Summaries

| Gate | Claim ready | Evidence | Next action |
|---|---:|---|---|
{rows}

## Outputs

- Summary JSON: `{summary['outputs']['summary_json']}`
- Runbook: `{summary['outputs']['runbook']}`
- Checklist: `{summary['outputs']['checklist']}`

## Boundary

This preflight should be rerun after external files, credentials, metadata, or
archive identifiers are added. Until the per-gate completion audits pass, the
paper must keep the externally blocked claims out of the final manuscript.
"""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def build_summary(args: argparse.Namespace) -> dict[str, Any]:
    human_gate = read_json(args.human_gate)
    human_packet = read_json(args.human_collection_packet)
    agent_gate = read_json(args.agent_gate)
    agent_packet = read_json(args.agent_packet)
    metadata_gate = read_json(args.metadata_gate)
    metadata_packet = read_json(args.metadata_packet)
    metadata_validation = read_json(args.metadata_validation)
    archive = read_json(args.archive_summary)
    upload = read_json(args.upload_packet)
    deposition = read_json(args.deposition_packet)
    source_packet = read_json(args.source_packet)
    rewrite_packet = read_json(args.rewrite_packet)

    label_files = list_files(args.label_submissions_dir)
    agent_outputs = expected_files(args.agent_baseline_dir, EXPECTED_AGENT_OUTPUTS)
    provider_check = check_key_group(PROVIDER_KEYS, args.env_file)
    archive_token_check = check_key_group(ARCHIVE_TOKEN_KEYS, args.env_file)

    human_ready = bool(human_gate.get("gate_passed"))
    agent_ready = bool(agent_gate.get("gate_passed"))
    metadata_ready = bool(metadata_gate.get("final_metadata_complete")) and bool(metadata_validation.get("final_metadata_complete"))
    archive_ready = bool(archive.get("archive_ready_for_submission"))

    gate_summaries = {
        "completed_human_label_calibration": {
            "claim_ready": human_ready,
            "evidence": f"{args.human_gate}; submissions={args.label_submissions_dir}",
            "next_action": "Collect completed rater submissions and rerun the human-label intake/completion gates.",
        },
        "mature_external_generated_agent_baseline": {
            "claim_ready": agent_ready,
            "evidence": f"{args.agent_gate}; execution_packet={args.agent_packet}",
            "next_action": "Add provider credentials, run the GameCraft generated-agent execution packet, preserve expected output files, then rerun the completion gate.",
        },
        "author_confirmed_submission_metadata": {
            "claim_ready": metadata_ready,
            "evidence": f"{args.metadata_gate}; validation={args.metadata_validation}",
            "next_action": "Fill author metadata form/roster, validate without placeholders, apply metadata, then rerun metadata and closure gates.",
        },
        "public_archive_url_or_doi": {
            "claim_ready": archive_ready,
            "evidence": f"{args.archive_summary}; upload_packet={args.upload_packet}; deposition_packet={args.deposition_packet}",
            "next_action": "Provide archive token and author-approved metadata, run deposition workflow, record URL/DOI, then rerun archive and metadata gates.",
        },
    }

    externally_blocked_gates_closed = all(item["claim_ready"] for item in gate_summaries.values())
    outputs = {
        "summary_json": str(args.output_dir / "preflight_summary.json"),
        "runbook": str(args.output_dir / "runbook.md"),
        "checklist": str(args.output_dir / "missing_inputs_checklist.md"),
        "report": str(args.report),
    }

    return {
        "run_date": date.today().isoformat(),
        "packet_name": "external_evidence_execution_preflight",
        "externally_blocked_gates_closed": externally_blocked_gates_closed,
        "safe_to_proceed_after_external_inputs": True,
        "secret_values_recorded": False,
        "human_labels": {
            "claim_ready": human_ready,
            "gate_passed": human_gate.get("gate_passed"),
            "valid_label_count": human_gate.get("valid_label_count"),
            "target_label_rows": human_gate.get("target_label_rows"),
            "collection_packet_ready": human_packet.get("packet_ready_for_collection"),
            "launch_forms_are_evidence": human_packet.get("launch_forms_are_evidence"),
            "submission_dir": str(args.label_submissions_dir),
            "submission_file_count": len(label_files),
            "submission_files": label_files,
        },
        "generated_agent": {
            "claim_ready": agent_ready,
            "gate_passed": agent_gate.get("gate_passed"),
            "can_launch_now": agent_gate.get("can_launch_now"),
            "missing": agent_gate.get("missing", []),
            "credential_check": provider_check,
            "packet_ready_after_credentials": agent_packet.get("packet_ready_after_credentials"),
            "baseline_dir": str(args.agent_baseline_dir),
            "expected_outputs": agent_outputs,
        },
        "metadata": {
            "claim_ready": metadata_ready,
            "review_shell_metadata_ready": metadata_gate.get("review_shell_metadata_ready"),
            "final_metadata_complete": metadata_gate.get("final_metadata_complete"),
            "validation_complete": metadata_validation.get("final_metadata_complete"),
            "validation_applied": metadata_validation.get("applied"),
            "missing_final_fields": metadata_gate.get("missing_final_fields", []),
            "packet_ready_for_author_confirmation": metadata_packet.get("packet_ready_for_author_confirmation"),
        },
        "public_archive": {
            "claim_ready": archive_ready,
            "archive_built": archive.get("archive_built"),
            "archive_ready_for_submission": archive.get("archive_ready_for_submission"),
            "public_archive_assigned": archive.get("public_archive_assigned"),
            "packet_ready_for_upload_step": upload.get("packet_ready_for_upload_step"),
            "deposition_packet_ready_after_token_and_metadata": deposition.get("packet_ready_after_token_and_metadata"),
            "metadata_ready_for_api": deposition.get("metadata_ready_for_api"),
            "token_check": archive_token_check,
        },
        "downstream_packets": {
            "final_source_freeze_complete": source_packet.get("final_submission_freeze_complete"),
            "final_source_packet_ready": source_packet.get("packet_ready_for_final_refresh"),
            "final_rewrite_complete": rewrite_packet.get("final_rewrite_complete"),
            "final_rewrite_packet_ready": rewrite_packet.get("packet_ready_after_evidence"),
        },
        "gate_summaries": gate_summaries,
        "outputs": outputs,
        "claim_boundary": "Preflight records operational readiness and missing inputs only; it does not close any evidence gate.",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT)
    parser.add_argument("--human-gate", type=Path, default=DEFAULT_HUMAN_GATE)
    parser.add_argument("--human-collection-packet", type=Path, default=DEFAULT_HUMAN_COLLECTION_PACKET)
    parser.add_argument("--label-submissions-dir", type=Path, default=DEFAULT_LABEL_SUBMISSIONS_DIR)
    parser.add_argument("--agent-gate", type=Path, default=DEFAULT_AGENT_GATE)
    parser.add_argument("--agent-packet", type=Path, default=DEFAULT_AGENT_PACKET)
    parser.add_argument("--agent-baseline-dir", type=Path, default=DEFAULT_AGENT_BASELINE_DIR)
    parser.add_argument("--metadata-gate", type=Path, default=DEFAULT_METADATA_GATE)
    parser.add_argument("--metadata-packet", type=Path, default=DEFAULT_METADATA_PACKET)
    parser.add_argument("--metadata-validation", type=Path, default=DEFAULT_METADATA_VALIDATION)
    parser.add_argument("--archive-summary", type=Path, default=DEFAULT_ARCHIVE_SUMMARY)
    parser.add_argument("--upload-packet", type=Path, default=DEFAULT_UPLOAD_PACKET)
    parser.add_argument("--deposition-packet", type=Path, default=DEFAULT_DEPOSITION_PACKET)
    parser.add_argument("--source-packet", type=Path, default=DEFAULT_SOURCE_PACKET)
    parser.add_argument("--rewrite-packet", type=Path, default=DEFAULT_REWRITE_PACKET)
    parser.add_argument("--env-file", type=Path, default=Path.home() / ".codex" / "env")
    parser.add_argument("--fail-if-all-closed", action="store_true")
    args = parser.parse_args()

    args.output_dir.mkdir(parents=True, exist_ok=True)
    summary = build_summary(args)
    summary_path = args.output_dir / "preflight_summary.json"
    summary_path.write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    write_runbook(summary, args.output_dir / "runbook.md")
    write_checklist(summary, args.output_dir / "missing_inputs_checklist.md")
    write_report(summary, args.report)
    print(
        json.dumps(
            {
                "externally_blocked_gates_closed": summary["externally_blocked_gates_closed"],
                "label_submission_file_count": summary["human_labels"]["submission_file_count"],
                "provider_credential_present": summary["generated_agent"]["credential_check"]["any_present"],
                "archive_token_present": summary["public_archive"]["token_check"]["any_present"],
                "metadata_complete": summary["metadata"]["claim_ready"],
                "summary_json": str(summary_path),
                "report": str(args.report),
            },
            indent=2,
        )
    )
    return 1 if args.fail_if_all_closed and summary["externally_blocked_gates_closed"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
