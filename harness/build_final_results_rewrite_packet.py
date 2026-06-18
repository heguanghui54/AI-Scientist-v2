#!/usr/bin/env python3
"""Build the final results-driven manuscript rewrite packet.

The packet turns the last manuscript-rewrite blocker into an executable
handoff. It does not rewrite the paper and does not claim the final rewrite is
complete; the rewrite can only close after the upstream evidence gates are
closed and the post-rewrite validation commands pass.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from datetime import date
from pathlib import Path
from typing import Any


DEFAULT_OUTPUT_DIR = Path("artifacts/final_results_rewrite_packet")
DEFAULT_REPORT = Path("paper/final_results_rewrite_packet_report.md")
DEFAULT_MANUSCRIPT = Path("paper/manuscript_results_draft.md")
DEFAULT_BLUEPRINT = Path("paper/manuscript_blueprint.md")
DEFAULT_SOURCE_CLAIMS = Path("paper/source_backed_claims.md")
DEFAULT_CLOSURE = Path("paper/results/submission_evidence_closure.json")
DEFAULT_CLAIM_AUDIT = Path("paper/results/manuscript_claim_boundary_audit.json")
DEFAULT_HUMAN_GATE = Path("artifacts/human_label_completion_gate/completion_gate.json")
DEFAULT_AGENT_GATE = Path("artifacts/external_baselines/gamecraft_generated_agent_completion_gate/completion_gate.json")
DEFAULT_ARCHIVE_SUMMARY = Path("artifacts/reproducibility_archive/archive_candidate_summary.json")
DEFAULT_METADATA_GATE = Path("paper/results/submission_metadata_completion_gate.json")
DEFAULT_FINAL_SOURCE_FREEZE_PACKET = Path("artifacts/final_source_refresh_freeze_packet/packet_summary.json")


REWRITE_SECTIONS = [
    {
        "section": "Abstract",
        "required_action": "Replace draft framing with final verified evidence only.",
        "allowed_evidence": "Closed human-label, generated-agent, archive, metadata, and source-refresh gates plus the existing 720-node and Unity product evidence.",
        "blocked_until": [
            "completed_human_label_calibration",
            "mature_external_generated_agent_baseline",
            "public_archive_url_or_doi",
            "author_confirmed_submission_metadata",
            "final_day_of_submission_source_refresh",
        ],
    },
    {
        "section": "5. Results",
        "required_action": "Integrate final human-label outcomes, external generated-agent baseline results, archive identifiers, and any final source-refresh changes.",
        "allowed_evidence": "Machine-readable result summaries and completion gates only; no manually inferred performance claims.",
        "blocked_until": [
            "completed_human_label_calibration",
            "mature_external_generated_agent_baseline",
            "public_archive_url_or_doi",
        ],
    },
    {
        "section": "6. Discussion",
        "required_action": "Interpret what the verified evidence shows and what it still does not show.",
        "allowed_evidence": "Claim-boundary-audited comparisons, failure taxonomy, cost/quality patterns, and explicit limitations.",
        "blocked_until": [
            "completed_human_label_calibration",
            "mature_external_generated_agent_baseline",
            "final_day_of_submission_source_refresh",
        ],
    },
    {
        "section": "7. Threats To Validity",
        "required_action": "Update threats around final human-label sampling, generated-agent baseline coverage, archive/publication constraints, and Unity product boundaries.",
        "allowed_evidence": "Completion-gate details and preserved artifacts.",
        "blocked_until": [
            "completed_human_label_calibration",
            "mature_external_generated_agent_baseline",
            "public_archive_url_or_doi",
        ],
    },
    {
        "section": "8. Reproducibility",
        "required_action": "Replace local-only availability language with the public archive URL/DOI once assigned.",
        "allowed_evidence": "Archive candidate summary, upload packet, deposition result, and author-approved metadata.",
        "blocked_until": [
            "public_archive_url_or_doi",
            "author_confirmed_submission_metadata",
        ],
    },
    {
        "section": "9. Declarations",
        "required_action": "Insert author-approved funding, competing-interest, AI-use, ethics, and availability statements.",
        "allowed_evidence": "Author-confirmed metadata packet and metadata completion gate.",
        "blocked_until": [
            "author_confirmed_submission_metadata",
        ],
    },
    {
        "section": "10. Current Submission Readiness",
        "required_action": "Either remove draft-readiness language for the final submitted manuscript or convert it into a concise limitations/reproducibility statement.",
        "allowed_evidence": "Final closure audit after all gates close.",
        "blocked_until": [
            "final_day_of_submission_source_refresh",
            "final_results_driven_rewrite",
        ],
    },
]


POST_REWRITE_COMMANDS = [
    {
        "step": "build_markdown_pdf",
        "command": "python3 paper/build_manuscript_pdf.py --input paper/manuscript_results_draft.md --output paper/manuscript_results_draft.pdf",
    },
    {
        "step": "rebuild_article_tex",
        "command": "python3 harness/build_latex_manuscript.py --template article --output-dir paper/latex",
    },
    {
        "step": "rebuild_ieee_tex",
        "command": "python3 harness/build_latex_manuscript.py --template ieee --output-dir paper/latex_ieee",
    },
    {
        "step": "rebuild_anonymous_ieee_tex",
        "command": "python3 harness/build_latex_manuscript.py --template ieee --anonymous --output-dir paper/latex_ieee_anonymous",
    },
    {
        "step": "rerun_citation_usage",
        "command": "python3 harness/build_citation_usage_audit.py",
    },
    {
        "step": "rerun_source_availability",
        "command": "python3 harness/build_citation_source_audit.py",
    },
    {
        "step": "rerun_semantic_citation_review",
        "command": "python3 harness/build_semantic_citation_review.py",
    },
    {
        "step": "rerun_claim_boundary_audit",
        "command": "python3 harness/audit_manuscript_claim_boundaries.py",
    },
    {
        "step": "rerun_anonymous_leakage_scan",
        "command": "python3 harness/scan_anonymous_submission.py",
    },
    {
        "step": "rerun_submission_metadata_gate",
        "command": "python3 harness/audit_submission_metadata_completion.py",
    },
    {
        "step": "rerun_final_source_packet",
        "command": "python3 harness/build_final_source_refresh_freeze_packet.py",
    },
    {
        "step": "rerun_rewrite_packet",
        "command": "python3 harness/build_final_results_rewrite_packet.py",
    },
    {
        "step": "rerun_closure_audit",
        "command": "python3 harness/audit_submission_evidence_closure.py",
    },
    {
        "step": "rerun_package_manifest",
        "command": "python3 harness/build_reproducibility_package_manifest.py",
    },
    {
        "step": "rebuild_archive_candidate",
        "command": "python3 harness/build_reproducibility_archive_candidate.py --build-archive",
    },
    {
        "step": "refresh_public_archive_upload_packet",
        "command": "python3 harness/build_public_archive_upload_packet.py",
    },
    {
        "step": "refresh_public_archive_deposition_packet",
        "command": "python3 harness/build_public_archive_deposition_launch_packet.py",
    },
]


def read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def sha256_file(path: Path) -> str | None:
    if not path.exists() or not path.is_file():
        return None
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def file_snapshot(path: Path) -> dict[str, Any]:
    return {
        "path": str(path),
        "exists": path.exists(),
        "bytes": path.stat().st_size if path.exists() and path.is_file() else 0,
        "sha256": sha256_file(path),
    }


def manuscript_headings(path: Path) -> list[str]:
    if not path.exists():
        return []
    headings = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if re.match(r"^#{1,4}\s+", line):
            headings.append(line.strip())
    return headings


def gate_statuses(args: argparse.Namespace) -> dict[str, dict[str, Any]]:
    human = read_json(args.human_gate)
    agent = read_json(args.agent_gate)
    archive = read_json(args.archive_summary)
    metadata = read_json(args.metadata_gate)
    source = read_json(args.final_source_freeze_packet)
    return {
        "completed_human_label_calibration": {
            "closed": bool(human.get("gate_passed")),
            "evidence": str(args.human_gate),
            "detail": {
                "valid_label_count": human.get("valid_label_count"),
                "target_label_rows": human.get("target_label_rows"),
                "paper_claim_allowed": human.get("paper_claim_allowed"),
            },
        },
        "mature_external_generated_agent_baseline": {
            "closed": bool(agent.get("gate_passed")),
            "evidence": str(args.agent_gate),
            "detail": {
                "missing": agent.get("missing", []),
                "paper_claim_allowed": agent.get("paper_claim_allowed"),
            },
        },
        "public_archive_url_or_doi": {
            "closed": bool(archive.get("archive_ready_for_submission")),
            "evidence": str(args.archive_summary),
            "detail": {
                "archive_built": archive.get("archive_built"),
                "public_archive_assigned": archive.get("public_archive_assigned"),
            },
        },
        "author_confirmed_submission_metadata": {
            "closed": bool(metadata.get("final_metadata_complete")),
            "evidence": str(args.metadata_gate),
            "detail": {
                "review_shell_metadata_ready": metadata.get("review_shell_metadata_ready"),
                "missing_final_fields": metadata.get("missing_final_fields", []),
            },
        },
        "final_day_of_submission_source_refresh": {
            "closed": bool(source.get("final_submission_freeze_complete")),
            "evidence": str(args.final_source_freeze_packet),
            "detail": {
                "packet_ready_for_final_refresh": source.get("packet_ready_for_final_refresh"),
                "current_snapshot_clean": source.get("current_snapshot_clean"),
                "same_day_rerun_required": source.get("same_day_rerun_required"),
            },
        },
    }


def write_shell_script(commands: list[dict[str, str]], path: Path) -> None:
    lines = [
        "#!/usr/bin/env bash",
        "set -euo pipefail",
        "",
        "# Run from the repository root after the final evidence gates close and",
        "# the manuscript has been rewritten from verified evidence only.",
        "",
    ]
    for command in commands:
        lines.append(f"# {command['step']}")
        lines.append(command["command"])
        lines.append("")
    path.write_text("\n".join(lines), encoding="utf-8")
    path.chmod(0o755)


def write_runbook(summary: dict[str, Any], path: Path) -> None:
    blockers = "\n".join(f"- `{item}`" for item in summary["blocked_by"]) or "- None."
    commands = "\n".join(f"{index}. `{item['command']}`" for index, item in enumerate(summary["post_rewrite_commands"], 1))
    text = f"""# Final Results-Driven Rewrite Runbook

Run date: {summary['run_date']}.

This packet prepares the final manuscript rewrite after the missing evidence
gates close. It does not rewrite the manuscript and does not close the rewrite
blocker.

## Current Status

- Packet ready after evidence: `{summary['packet_ready_after_evidence']}`
- Evidence prerequisites closed: `{summary['evidence_prerequisites_closed']}`
- Final rewrite complete: `{summary['final_rewrite_complete']}`
- Current claim boundary clean: `{summary['current_claim_boundary_clean']}`

## Still Blocked By

{blockers}

## Rewrite Order

1. Confirm all prerequisite gates in `packet_summary.json` are closed.
2. Rewrite the Abstract, Results, Discussion, Threats to Validity,
   Reproducibility, Declarations, and submission-readiness language using
   only closed evidence.
3. Run the post-rewrite command script:

{commands}

4. Rebuild this packet and the closure audit. Only close the rewrite gate after
   the packet records `final_rewrite_complete: true` and the closure audit has
   no remaining manuscript-rewrite blocker.
"""
    path.write_text(text, encoding="utf-8")


def write_section_plan(summary: dict[str, Any], path: Path) -> None:
    rows = "\n".join(
        "| {section} | {required_action} | {allowed_evidence} | {blocked_until} |".format(
            section=item["section"],
            required_action=item["required_action"],
            allowed_evidence=item["allowed_evidence"],
            blocked_until=", ".join(f"`{gate}`" for gate in item["blocked_until"]),
        )
        for item in summary["rewrite_sections"]
    )
    text = f"""# Final Rewrite Section Plan

Run date: {summary['run_date']}.

| Section | Required action | Evidence allowed | Blocked until |
|---|---|---|---|
{rows}

## Claim Budget

- Do not add completed human-label agreement or F1 claims until the human-label
  completion gate passes.
- Do not compare against external generated-agent systems until the generated
  agent completion gate passes and preserved verifier artifacts exist.
- Do not describe the archive as public until a URL/DOI is assigned.
- Do not include author, funding, conflict, AI-use, ethics, or availability
  declarations until author-confirmed metadata is validated and applied.
- Keep Unity framed as research-demo/product-pipeline evidence, not commercial
  polish or general game quality.
"""
    path.write_text(text, encoding="utf-8")


def write_checklist(summary: dict[str, Any], path: Path) -> None:
    text = f"""# Final Results-Driven Rewrite Checklist

Run date: {summary['run_date']}.

- [ ] Human-label completion gate passes.
- [ ] Generated-agent completion gate passes or the manuscript explicitly keeps
      the missing-baseline limitation.
- [ ] Public archive URL/DOI is assigned and recorded.
- [ ] Author-confirmed metadata/declarations are validated and applied.
- [ ] Final source-refresh packet has been run on the submission date.
- [ ] Abstract, Results, Discussion, Threats, Reproducibility, Declarations,
      and submission-readiness language are rewritten from closed evidence only.
- [ ] Post-rewrite validation commands pass.
- [ ] Claim-boundary audit reports 0 errors and 0 warnings.
- [ ] Anonymous leakage scan remains clean.
- [ ] Final archive, upload packet, and deposition packet are regenerated after
      the rewritten manuscript is included.

Current status:

- Evidence prerequisites closed: `{summary['evidence_prerequisites_closed']}`
- Final rewrite complete: `{summary['final_rewrite_complete']}`
"""
    path.write_text(text, encoding="utf-8")


def write_report(summary: dict[str, Any], path: Path) -> None:
    status_rows = "\n".join(
        f"| `{gate}` | `{payload['closed']}` | `{payload['evidence']}` | `{json.dumps(payload['detail'], sort_keys=True)}` |"
        for gate, payload in summary["gate_statuses"].items()
    )
    input_rows = "\n".join(
        f"| `{item['path']}` | `{item['exists']}` | `{item['bytes']}` | `{item['sha256'] or ''}` |"
        for item in summary["input_snapshots"]
    )
    command_rows = "\n".join(
        f"| `{item['step']}` | `{item['command']}` |" for item in summary["post_rewrite_commands"]
    )
    blockers = "\n".join(f"- `{item}`" for item in summary["blocked_by"]) or "No blockers."
    text = f"""# Final Results-Driven Rewrite Packet

Run date: {summary['run_date']}.

This report records the executable handoff for the final manuscript rewrite.
It is intentionally conservative: the rewrite cannot be closed until upstream
evidence gates close and post-rewrite validation passes.

## Summary

- Packet ready after evidence: `{summary['packet_ready_after_evidence']}`
- Evidence prerequisites closed: `{summary['evidence_prerequisites_closed']}`
- Final rewrite complete: `{summary['final_rewrite_complete']}`
- Current claim boundary clean: `{summary['current_claim_boundary_clean']}`
- Manuscript heading count: `{summary['manuscript_heading_count']}`

## Blocking Gates

{blockers}

## Gate Statuses

| Gate | Closed | Evidence | Detail |
|---|---:|---|---|
{status_rows}

## Input Snapshots

| Input | Exists | Bytes | SHA256 |
|---|---:|---:|---|
{input_rows}

## Post-Rewrite Commands

| Step | Command |
|---|---|
{command_rows}

## Outputs

- Summary JSON: `{summary['outputs']['summary_json']}`
- Runbook: `{summary['outputs']['runbook']}`
- Section plan: `{summary['outputs']['section_plan']}`
- Checklist: `{summary['outputs']['checklist']}`
- Post-rewrite command script: `{summary['outputs']['post_rewrite_script']}`

## Boundary

This packet is a rewrite scaffold. It is not a rewritten manuscript and it does
not permit submission-ready claims while the closure audit remains open.
"""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def build_summary(args: argparse.Namespace) -> dict[str, Any]:
    claim_audit = read_json(args.claim_audit)
    closure = read_json(args.closure)
    statuses = gate_statuses(args)
    blocked_by = [gate for gate, payload in statuses.items() if not payload["closed"]]
    input_paths = [
        args.manuscript,
        args.blueprint,
        args.source_claims,
        args.claim_audit,
    ]
    input_snapshots = [file_snapshot(path) for path in input_paths]
    evidence_prerequisites_closed = not blocked_by
    current_claim_boundary_clean = bool(claim_audit.get("claim_boundary_clean")) and int(claim_audit.get("error_count") or 0) == 0
    output_dir = args.output_dir
    outputs = {
        "summary_json": str(output_dir / "packet_summary.json"),
        "runbook": str(output_dir / "runbook.md"),
        "section_plan": str(output_dir / "section_rewrite_plan.md"),
        "checklist": str(output_dir / "rewrite_checklist.md"),
        "post_rewrite_script": str(output_dir / "post_rewrite_commands.sh"),
        "report": str(args.report),
    }
    return {
        "run_date": date.today().isoformat(),
        "packet_name": "final_results_rewrite_packet",
        "packet_ready_after_evidence": all(item["exists"] and item["bytes"] > 0 for item in input_snapshots)
        and bool(POST_REWRITE_COMMANDS)
        and current_claim_boundary_clean,
        "evidence_prerequisites_closed": evidence_prerequisites_closed,
        "final_rewrite_complete": False,
        "paper_claim_allowed": False,
        "current_claim_boundary_clean": current_claim_boundary_clean,
        "claim_audit": {
            "path": str(args.claim_audit),
            "claim_boundary_clean": claim_audit.get("claim_boundary_clean"),
            "error_count": claim_audit.get("error_count"),
            "warning_count": claim_audit.get("warning_count"),
        },
        "closure": {
            "path": str(args.closure),
            "submission_ready": closure.get("submission_ready"),
            "open_count": closure.get("open_count"),
        },
        "gate_statuses": statuses,
        "blocked_by": blocked_by,
        "rewrite_sections": REWRITE_SECTIONS,
        "post_rewrite_commands": POST_REWRITE_COMMANDS,
        "manuscript": str(args.manuscript),
        "manuscript_headings": manuscript_headings(args.manuscript),
        "manuscript_heading_count": len(manuscript_headings(args.manuscript)),
        "input_snapshots": input_snapshots,
        "claim_boundary": "This packet prepares the final rewrite but is not final rewritten evidence.",
        "outputs": outputs,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT)
    parser.add_argument("--manuscript", type=Path, default=DEFAULT_MANUSCRIPT)
    parser.add_argument("--blueprint", type=Path, default=DEFAULT_BLUEPRINT)
    parser.add_argument("--source-claims", type=Path, default=DEFAULT_SOURCE_CLAIMS)
    parser.add_argument("--closure", type=Path, default=DEFAULT_CLOSURE)
    parser.add_argument("--claim-audit", type=Path, default=DEFAULT_CLAIM_AUDIT)
    parser.add_argument("--human-gate", type=Path, default=DEFAULT_HUMAN_GATE)
    parser.add_argument("--agent-gate", type=Path, default=DEFAULT_AGENT_GATE)
    parser.add_argument("--archive-summary", type=Path, default=DEFAULT_ARCHIVE_SUMMARY)
    parser.add_argument("--metadata-gate", type=Path, default=DEFAULT_METADATA_GATE)
    parser.add_argument("--final-source-freeze-packet", type=Path, default=DEFAULT_FINAL_SOURCE_FREEZE_PACKET)
    parser.add_argument("--fail-if-not-ready", action="store_true")
    args = parser.parse_args()

    args.output_dir.mkdir(parents=True, exist_ok=True)
    summary = build_summary(args)
    summary_path = args.output_dir / "packet_summary.json"
    summary_path.write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    write_runbook(summary, args.output_dir / "runbook.md")
    write_section_plan(summary, args.output_dir / "section_rewrite_plan.md")
    write_checklist(summary, args.output_dir / "rewrite_checklist.md")
    write_shell_script(summary["post_rewrite_commands"], args.output_dir / "post_rewrite_commands.sh")
    write_report(summary, args.report)
    print(
        json.dumps(
            {
                "packet_ready_after_evidence": summary["packet_ready_after_evidence"],
                "evidence_prerequisites_closed": summary["evidence_prerequisites_closed"],
                "final_rewrite_complete": summary["final_rewrite_complete"],
                "blocked_by": summary["blocked_by"],
                "summary_json": str(summary_path),
                "report": str(args.report),
            },
            indent=2,
        )
    )
    return 1 if args.fail_if_not_ready and not summary["packet_ready_after_evidence"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
