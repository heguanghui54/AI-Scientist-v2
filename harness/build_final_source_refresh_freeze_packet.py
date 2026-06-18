#!/usr/bin/env python3
"""Build a final source-refresh freeze packet for submission-day reruns.

The packet is intentionally a launch scaffold, not a completed final-source
evidence claim. It records the current clean source/citation/leakage snapshot
and writes the exact same-day rerun checklist that must be executed immediately
before any real venue submission.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import date
from pathlib import Path
from typing import Any


DEFAULT_OUTPUT_DIR = Path("artifacts/final_source_refresh_freeze_packet")
DEFAULT_REPORT = Path("paper/final_source_refresh_freeze_packet_report.md")
DEFAULT_SOURCE_REFRESH = Path("paper/results/source_venue_refresh_2026_06_18.json")
DEFAULT_CITATION_SOURCE_AUDIT = Path("paper/results/citation_source_audit.json")
DEFAULT_CITATION_USAGE_AUDIT = Path("paper/results/citation_usage_audit.json")
DEFAULT_SEMANTIC_REVIEW = Path("paper/results/semantic_citation_review.json")
DEFAULT_ANONYMOUS_LEAKAGE = Path("paper/results/anonymous_submission_leakage_scan.json")
DEFAULT_CLOSURE = Path("paper/results/submission_evidence_closure.json")
DEFAULT_CLAIM_AUDIT = Path("paper/results/manuscript_claim_boundary_audit.json")


FINAL_FREEZE_COMMANDS = [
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
        "step": "rerun_source_availability",
        "command": "python3 harness/build_citation_source_audit.py",
    },
    {
        "step": "rerun_citation_usage",
        "command": "python3 harness/build_citation_usage_audit.py",
    },
    {
        "step": "rerun_semantic_citation_review",
        "command": "python3 harness/build_semantic_citation_review.py",
    },
    {
        "step": "rerun_anonymous_leakage_scan",
        "command": "python3 harness/scan_anonymous_submission.py",
    },
    {
        "step": "rerun_claim_boundary_audit",
        "command": "python3 harness/audit_manuscript_claim_boundaries.py",
    },
    {
        "step": "rerun_metadata_gate",
        "command": "python3 harness/audit_submission_metadata_completion.py",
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
        "step": "refresh_upload_packet",
        "command": "python3 harness/build_public_archive_upload_packet.py",
    },
    {
        "step": "refresh_deposition_launch_packet",
        "command": "python3 harness/build_public_archive_deposition_launch_packet.py",
    },
    {
        "step": "rerun_submission_evidence_closure",
        "command": "python3 harness/audit_submission_evidence_closure.py",
    },
]


def read_json(path: Path) -> Any:
    if not path.exists():
        return {} if path.suffix == ".json" else None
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


def source_availability_failures(rows: Any) -> list[dict[str, Any]]:
    failures: list[dict[str, Any]] = []
    if not isinstance(rows, list):
        return [{"key": None, "check": "audit_shape", "detail": "citation source audit is not a list"}]
    for row in rows:
        if not isinstance(row, dict):
            failures.append({"key": None, "check": "row_shape", "detail": "row is not a JSON object"})
            continue
        for check_name, check in (row.get("checks") or {}).items():
            if not isinstance(check, dict) or not check.get("ok"):
                failures.append({"key": row.get("key"), "check": check_name, "detail": check})
    return failures


def closure_open_items(closure: Any) -> list[str]:
    if not isinstance(closure, dict):
        return []
    return [item.get("id", "") for item in closure.get("items", []) if not item.get("closed")]


def write_rerun_script(commands: list[dict[str, str]], path: Path) -> None:
    lines = [
        "#!/usr/bin/env bash",
        "set -euo pipefail",
        "",
        "# Run from the repository root immediately before a real submission.",
        "# This script refreshes source/citation/leakage evidence and then rebuilds",
        "# package sidecars that depend on those evidence files.",
        "",
    ]
    for command in commands:
        lines.append(f"# {command['step']}")
        lines.append(command["command"])
        lines.append("")
    path.write_text("\n".join(lines), encoding="utf-8")
    path.chmod(0o755)


def write_runbook(summary: dict[str, Any], path: Path) -> None:
    commands = "\n".join(f"{index}. `{item['command']}`" for index, item in enumerate(summary["rerun_commands"], 1))
    text = f"""# Final Source-Refresh Freeze Runbook

Run date: {summary['run_date']}.

This runbook is the final same-day source/citation/leakage refresh handoff for
the current paper package. It is not evidence that the final submission-day
freeze has been completed.

## Boundary

- Packet ready for final refresh: `{summary['packet_ready_for_final_refresh']}`
- Final submission freeze complete: `{summary['final_submission_freeze_complete']}`
- Same-day rerun required: `{summary['same_day_rerun_required']}`
- Current refresh date: `{summary['current_snapshot']['current_refresh_date']}`

## Required Same-Day Commands

Run these commands from the repository root after author metadata, public archive
URL/DOI, and final manuscript text are frozen.

{commands}

## Acceptance Criteria

- Source availability has zero URL, DOI, and arXiv failures.
- Citation usage has zero missing cited keys and zero unused BibTeX keys.
- Semantic citation review covers every current BibTeX key.
- Anonymous leakage scan reports a clean submission-facing manuscript.
- Claim-boundary and metadata gates are rerun on the final manuscript.
- Archive, upload packet, deposition packet, and submission closure audit are
  regenerated after the final source files change.
"""
    path.write_text(text, encoding="utf-8")


def write_checklist(summary: dict[str, Any], path: Path) -> None:
    text = f"""# Final Source-Refresh Freeze Checklist

Run date: {summary['run_date']}.

Use this checklist immediately before real submission. Do not mark the final
source-refresh blocker closed until every item below is true on the submission
date.

- [ ] Final manuscript text and references are frozen.
- [ ] Public archive URL/DOI and author-approved metadata are filled.
- [ ] `artifacts/final_source_refresh_freeze_packet/rerun_commands.sh` was run
      from the repository root on the submission date.
- [ ] Source availability audit has zero failures.
- [ ] Citation usage audit reports zero missing cited keys and zero unused
      BibTeX keys.
- [ ] Semantic citation review covers all current BibTeX keys.
- [ ] Anonymous IEEE PDF was rebuilt and leakage-scanned cleanly.
- [ ] Claim-boundary audit still reports no errors or warnings.
- [ ] Submission evidence closure audit was regenerated after all above files.
- [ ] This packet summary was rebuilt after the rerun and records
      `final_submission_freeze_complete: true`.

Current packet status:

- Packet ready for final refresh: `{summary['packet_ready_for_final_refresh']}`
- Final submission freeze complete: `{summary['final_submission_freeze_complete']}`
- Current snapshot clean: `{summary['current_snapshot_clean']}`
"""
    path.write_text(text, encoding="utf-8")


def write_report(summary: dict[str, Any], path: Path) -> None:
    input_rows = "\n".join(
        f"| `{item['path']}` | `{item['exists']}` | `{item['bytes']}` | `{item['sha256'] or ''}` |"
        for item in summary["input_snapshots"]
    )
    command_rows = "\n".join(
        f"| `{item['step']}` | `{item['command']}` |" for item in summary["rerun_commands"]
    )
    open_items = "\n".join(f"- `{item}`" for item in summary["closure_open_items"]) or "No open closure items."
    text = f"""# Final Source-Refresh Freeze Packet

Run date: {summary['run_date']}.

This report records the executable packet for the final source, citation,
venue, and anonymous-leakage refresh that must be run immediately before a real
submission. It deliberately does not close the final source-refresh blocker.

## Summary

- Packet ready for final refresh: `{summary['packet_ready_for_final_refresh']}`
- Final submission freeze complete: `{summary['final_submission_freeze_complete']}`
- Same-day rerun required: `{summary['same_day_rerun_required']}`
- Current snapshot clean: `{summary['current_snapshot_clean']}`
- Source availability failures in current snapshot: `{summary['current_snapshot']['source_availability_failure_count']}`
- Citation usage OK in current snapshot: `{summary['current_snapshot']['citation_usage_ok']}`
- Semantic review OK in current snapshot: `{summary['current_snapshot']['semantic_review_ok']}`
- Anonymous leakage clean in current snapshot: `{summary['current_snapshot']['anonymous_leakage_clean']}`
- Submission ready in closure audit: `{summary['current_snapshot']['submission_ready']}`

## Current Open Closure Items

{open_items}

## Input Snapshots

| Input | Exists | Bytes | SHA256 |
|---|---:|---:|---|
{input_rows}

## Rerun Commands

| Step | Command |
|---|---|
{command_rows}

## Packet Outputs

- Summary JSON: `{summary['outputs']['summary_json']}`
- Runbook: `{summary['outputs']['runbook']}`
- Checklist: `{summary['outputs']['checklist']}`
- Rerun shell script: `{summary['outputs']['rerun_script']}`

## Boundary

This packet is a reproducible launch scaffold. The final source-refresh evidence
item remains open until the same-day rerun is executed on the actual submission
date, the packet is rebuilt with `final_submission_freeze_complete: true`, and
the consolidated closure audit is rerun.
"""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def build_summary(args: argparse.Namespace) -> dict[str, Any]:
    source_refresh = read_json(args.source_refresh)
    source_audit = read_json(args.citation_source_audit)
    usage_audit = read_json(args.citation_usage_audit)
    semantic_review = read_json(args.semantic_review)
    leakage = read_json(args.anonymous_leakage)
    closure = read_json(args.closure)

    input_paths = [
        args.citation_source_audit,
        args.citation_usage_audit,
        args.semantic_review,
        args.anonymous_leakage,
        args.claim_audit,
    ]
    input_snapshots = [file_snapshot(path) for path in input_paths]
    context_inputs = {
        "source_refresh": {"path": str(args.source_refresh), "exists": args.source_refresh.exists()},
        "closure": {"path": str(args.closure), "exists": args.closure.exists()},
    }
    source_failures = source_availability_failures(source_audit)
    closure_items = closure_open_items(closure)
    current_snapshot = {
        "current_refresh": str(args.source_refresh),
        "current_refresh_date": source_refresh.get("run_date") if isinstance(source_refresh, dict) else None,
        "current_refresh_is_today": bool(isinstance(source_refresh, dict) and source_refresh.get("run_date") == date.today().isoformat()),
        "current_refresh_is_final_submission_freeze": False,
        "source_entry_count": len(source_audit) if isinstance(source_audit, list) else 0,
        "source_availability_failure_count": len(source_failures),
        "source_availability_failures": source_failures,
        "citation_usage_ok": bool(isinstance(usage_audit, dict) and usage_audit.get("ok")),
        "missing_cited_keys": usage_audit.get("missing_cited_keys", []) if isinstance(usage_audit, dict) else [],
        "unused_bib_keys": usage_audit.get("unused_bib_keys", []) if isinstance(usage_audit, dict) else [],
        "semantic_review_ok": bool(isinstance(semantic_review, dict) and semantic_review.get("ok")),
        "semantic_review_bib_key_count": semantic_review.get("bib_key_count") if isinstance(semantic_review, dict) else None,
        "anonymous_leakage_clean": bool(isinstance(leakage, dict) and leakage.get("submission_clean") and int(leakage.get("submission_match_count") or 0) == 0),
        "anonymous_pdf_pages": leakage.get("pdf_checks", {}).get("pages") if isinstance(leakage, dict) else None,
        "submission_ready": bool(isinstance(closure, dict) and closure.get("submission_ready")),
        "closure_open_count": len(closure_items),
    }
    evidence_inputs_ready = (
        all(item["exists"] and item["bytes"] > 0 for item in input_snapshots)
        and args.source_refresh.exists()
        and args.closure.exists()
    )
    current_snapshot_clean = (
        evidence_inputs_ready
        and current_snapshot["source_availability_failure_count"] == 0
        and current_snapshot["citation_usage_ok"]
        and not current_snapshot["missing_cited_keys"]
        and not current_snapshot["unused_bib_keys"]
        and current_snapshot["semantic_review_ok"]
        and current_snapshot["anonymous_leakage_clean"]
    )
    outputs = {
        "summary_json": str(args.output_dir / "packet_summary.json"),
        "runbook": str(args.output_dir / "runbook.md"),
        "checklist": str(args.output_dir / "source_freeze_checklist.md"),
        "rerun_script": str(args.output_dir / "rerun_commands.sh"),
        "report": str(args.report),
    }
    summary = {
        "run_date": date.today().isoformat(),
        "packet_name": "final_source_refresh_freeze_packet",
        "packet_ready_for_final_refresh": evidence_inputs_ready and bool(FINAL_FREEZE_COMMANDS),
        "final_submission_freeze_complete": False,
        "same_day_rerun_required": True,
        "paper_claim_allowed": False,
        "current_snapshot_clean": current_snapshot_clean,
        "current_snapshot": current_snapshot,
        "input_snapshots": input_snapshots,
        "context_inputs": context_inputs,
        "rerun_commands": FINAL_FREEZE_COMMANDS,
        "closure_open_items": closure_items,
        "claim_boundary": "This packet prepares the final source refresh but is not the final same-day refresh evidence.",
        "outputs": outputs,
    }
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT)
    parser.add_argument("--source-refresh", type=Path, default=DEFAULT_SOURCE_REFRESH)
    parser.add_argument("--citation-source-audit", type=Path, default=DEFAULT_CITATION_SOURCE_AUDIT)
    parser.add_argument("--citation-usage-audit", type=Path, default=DEFAULT_CITATION_USAGE_AUDIT)
    parser.add_argument("--semantic-review", type=Path, default=DEFAULT_SEMANTIC_REVIEW)
    parser.add_argument("--anonymous-leakage", type=Path, default=DEFAULT_ANONYMOUS_LEAKAGE)
    parser.add_argument("--closure", type=Path, default=DEFAULT_CLOSURE)
    parser.add_argument("--claim-audit", type=Path, default=DEFAULT_CLAIM_AUDIT)
    parser.add_argument("--fail-if-not-ready", action="store_true")
    args = parser.parse_args()

    args.output_dir.mkdir(parents=True, exist_ok=True)
    summary = build_summary(args)
    summary_path = args.output_dir / "packet_summary.json"
    summary_path.write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    write_rerun_script(summary["rerun_commands"], args.output_dir / "rerun_commands.sh")
    write_runbook(summary, args.output_dir / "runbook.md")
    write_checklist(summary, args.output_dir / "source_freeze_checklist.md")
    write_report(summary, args.report)
    print(
        json.dumps(
            {
                "packet_ready_for_final_refresh": summary["packet_ready_for_final_refresh"],
                "final_submission_freeze_complete": summary["final_submission_freeze_complete"],
                "current_snapshot_clean": summary["current_snapshot_clean"],
                "summary_json": str(summary_path),
                "report": str(args.report),
            },
            indent=2,
        )
    )
    return 1 if args.fail_if_not_ready and not summary["packet_ready_for_final_refresh"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
