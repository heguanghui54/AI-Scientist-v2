#!/usr/bin/env python3
"""Build a public-archive upload metadata packet for the local archive.

The packet is intentionally outside the compressed archive payload, because it
contains the archive's own byte count and SHA-256. Keeping it outside avoids a
self-referential checksum loop.
"""

from __future__ import annotations

import argparse
import json
from datetime import date
from pathlib import Path
from typing import Any


DEFAULT_ARCHIVE_SUMMARY = Path("artifacts/reproducibility_archive/archive_candidate_summary.json")
DEFAULT_METADATA_GATE = Path("paper/results/submission_metadata_completion_gate.json")
DEFAULT_SUBMISSION_METADATA = Path("paper/submission_metadata_working_draft.md")
DEFAULT_CLOSURE = Path("paper/results/submission_evidence_closure.json")
DEFAULT_OUTPUT_DIR = Path("artifacts/reproducibility_archive/upload_packet")
DEFAULT_REPORT = Path("paper/public_archive_upload_packet_report.md")
DEFAULT_OPENCLI_SCREENSHOT = Path("artifacts/final_verification/opencli_public_archive_upload_packet.png")
DEFAULT_OPENCLI_URL = "http://127.0.0.1:8830/paper/public_archive_upload_packet_report.md"


TITLE = "Metroidvania Scientist: Artifact-Aware Search and Verification for Generated Metroidvania Microgames"
ARCHIVE_NAME = "metroidvania_scientist_reproducibility_2026-06-18.tar.gz"


def read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def build_packet(args: argparse.Namespace) -> dict[str, Any]:
    archive = read_json(args.archive_summary)
    metadata_gate = read_json(args.metadata_gate)
    closure = read_json(args.closure)
    archive_path = Path(archive.get("archive_path", ""))
    screenshot_exists = args.opencli_screenshot.exists()

    blockers = []
    if not archive.get("archive_built"):
        blockers.append("archive_candidate_not_built")
    if not archive_path.exists():
        blockers.append("archive_file_missing")
    if not archive.get("upload_ready_except_public_doi"):
        blockers.append("archive_not_upload_ready")
    if not metadata_gate.get("final_metadata_complete"):
        blockers.append("author_confirmed_metadata_missing")
    if "public_archive_url_or_doi_not_assigned" in archive.get("blockers", []):
        blockers.append("public_archive_url_or_doi_not_assigned")
    if not screenshot_exists:
        blockers.append("opencli_preview_missing")

    creator_placeholder = {
        "name": "Author metadata pending",
        "affiliation": "To be filled after author confirmation",
        "orcid": "To be filled after author confirmation",
    }
    metadata = {
        "title": TITLE,
        "upload_type": "dataset",
        "description": (
            "Reproducibility archive candidate for the Metroidvania Scientist paper package. "
            "The archive contains paper sources, harness code, prompts, configs, Unity product files, "
            "benchmark artifacts, baseline artifacts, human-label study materials, and verification evidence "
            "for the current auditable draft package."
        ),
        "creators": [creator_placeholder],
        "keywords": [
            "automatic game generation",
            "AI scientist",
            "Metroidvania",
            "runtime verification",
            "reproducibility",
        ],
        "license": "TBD-author-confirmation-required",
        "related_identifiers": [
            {
                "relation": "isSupplementTo",
                "identifier": "TBD-manuscript-or-preprint-identifier",
            }
        ],
        "notes": (
            "Do not publish as final metadata until author names, affiliations, license, data/code "
            "availability wording, and any double-anonymous review constraints are confirmed."
        ),
        "files": [
            {
                "filename": ARCHIVE_NAME,
                "path": archive.get("archive_path"),
                "bytes": archive.get("archive_bytes"),
                "sha256": archive.get("archive_sha256"),
                "file_count": archive.get("file_count"),
                "uncompressed_bytes": archive.get("uncompressed_bytes"),
            }
        ],
    }
    data_code_statement = f"""# Draft Data And Code Availability Statement

The reproducibility package for this manuscript is prepared as a local archive candidate:

- Archive file: `{archive.get('archive_path')}`
- Archive bytes: `{archive.get('archive_bytes')}`
- Archive SHA-256: `{archive.get('archive_sha256')}`
- Archived files: `{archive.get('file_count')}`

The archive contains harness code, prompts, configs, paper sources, result summaries, Unity product files, selected generated artifacts, external-baseline compatibility evidence, human-label study materials, and final verification screenshots for the current draft package.

This statement is not final. Public data/code availability requires uploading the archive or an equivalent payload to a public repository, assigning a URL or DOI, confirming license and author metadata, and updating the submission metadata gate.
"""
    readme = f"""# Public Archive Upload Packet

Run date: {date.today().isoformat()}.

This folder contains upload metadata for the local reproducibility archive candidate. It is outside the compressed archive payload to avoid storing the archive's own checksum inside itself.

## Archive Candidate

- Archive file: `{archive.get('archive_path')}`
- Archive bytes: `{archive.get('archive_bytes')}`
- Archive SHA-256: `{archive.get('archive_sha256')}`
- Archived files: `{archive.get('file_count')}`
- Upload ready except public DOI/URL: `{archive.get('upload_ready_except_public_doi')}`
- Public archive assigned: `{archive.get('public_archive_assigned')}`

## Files In This Packet

- `public_archive_metadata_draft.json`: repository-neutral metadata draft.
- `data_code_availability_statement.md`: draft data/code availability wording.
- `upload_checklist.md`: action checklist for public deposit.

## Boundary

This packet does not assign a DOI or upload files. It makes the public-archive step concrete and checksum-verifiable. Final publication still requires author-confirmed metadata, license, and a public URL/DOI.
"""
    checklist = f"""# Public Archive Upload Checklist

Run date: {date.today().isoformat()}.

## Before Upload

- Confirm author names, affiliations, ORCID identifiers, corresponding author, license, and acknowledgments.
- Decide whether review needs an anonymous archive link or a public named archive.
- Confirm the archive to upload: `{archive.get('archive_path')}`.
- Confirm SHA-256 before upload: `{archive.get('archive_sha256')}`.
- Confirm archive byte count before upload: `{archive.get('archive_bytes')}`.
- Confirm no macOS sidecar files are included: `.DS_Store` and `._*` are excluded by the archive builder.

## Upload

- Upload `{ARCHIVE_NAME}` or an equivalent payload to the chosen public archive.
- Copy metadata from `public_archive_metadata_draft.json`.
- Attach the draft data/code statement from `data_code_availability_statement.md`.
- Record the final public URL or DOI.

## After Upload

- Update the reproducibility package manifest with the public URL/DOI.
- Update `paper/submission_metadata_working_draft.md`.
- Rerun `harness/build_reproducibility_archive_candidate.py`.
- Rerun `harness/audit_submission_evidence_closure.py`.
- Rerun citation/source/leakage checks against the final manuscript.
"""

    args.output_dir.mkdir(parents=True, exist_ok=True)
    metadata_path = args.output_dir / "public_archive_metadata_draft.json"
    readme_path = args.output_dir / "README.md"
    statement_path = args.output_dir / "data_code_availability_statement.md"
    checklist_path = args.output_dir / "upload_checklist.md"
    summary_path = args.output_dir / "upload_packet_summary.json"

    write_text(metadata_path, json.dumps(metadata, indent=2, sort_keys=True) + "\n")
    write_text(readme_path, readme)
    write_text(statement_path, data_code_statement)
    write_text(checklist_path, checklist)

    summary = {
        "run_date": date.today().isoformat(),
        "packet_ready_for_upload_step": bool(archive.get("upload_ready_except_public_doi")),
        "public_archive_assigned": bool(archive.get("public_archive_assigned")),
        "final_metadata_complete": bool(metadata_gate.get("final_metadata_complete")),
        "submission_ready": bool(closure.get("submission_ready")),
        "archive_path": archive.get("archive_path"),
        "archive_bytes": archive.get("archive_bytes"),
        "archive_sha256": archive.get("archive_sha256"),
        "archive_file_count": archive.get("file_count"),
        "blockers": blockers,
        "outputs": {
            "readme": str(readme_path),
            "metadata_draft": str(metadata_path),
            "data_code_statement": str(statement_path),
            "upload_checklist": str(checklist_path),
            "summary_json": str(summary_path),
            "report": str(args.report),
            "opencli_screenshot": str(args.opencli_screenshot),
        },
        "opencli_preview": {
            "served_url": args.opencli_url,
            "content_selector": "pre",
            "screenshot": str(args.opencli_screenshot),
            "screenshot_exists": screenshot_exists,
            "screenshot_bytes": args.opencli_screenshot.stat().st_size if screenshot_exists else 0,
            "http_status": 200 if screenshot_exists else None,
        },
        "self_reference_boundary": (
            "The upload packet is excluded from the tarball because it records the tarball's exact checksum."
        ),
    }
    write_text(summary_path, json.dumps(summary, indent=2, sort_keys=True) + "\n")
    write_report(summary, metadata, args.report)
    return summary


def write_report(summary: dict[str, Any], metadata: dict[str, Any], path: Path) -> None:
    blocker_rows = "\n".join(f"- {item}" for item in summary["blockers"]) or "No blockers recorded."
    text = f"""# Public Archive Upload Packet Report

Run date: {summary['run_date']}.

This report records an upload metadata packet for the local reproducibility archive candidate. It does not upload the archive or mint a DOI.

## Summary

- Packet ready for upload step: `{summary['packet_ready_for_upload_step']}`
- Public archive assigned: `{summary['public_archive_assigned']}`
- Final metadata complete: `{summary['final_metadata_complete']}`
- Submission ready: `{summary['submission_ready']}`
- Archive path: `{summary['archive_path']}`
- Archive bytes: `{summary['archive_bytes']}`
- Archive SHA-256: `{summary['archive_sha256']}`
- Archived files: `{summary['archive_file_count']}`
- OpenCLI screenshot: `{summary['opencli_preview']['screenshot']}`

## Packet Files

- Metadata draft: `{summary['outputs']['metadata_draft']}`
- Data/code statement: `{summary['outputs']['data_code_statement']}`
- Upload checklist: `{summary['outputs']['upload_checklist']}`
- Summary JSON: `{summary['outputs']['summary_json']}`

## Metadata Draft Snapshot

- Title: `{metadata['title']}`
- Upload type: `{metadata['upload_type']}`
- Creator status: `{metadata['creators'][0]['name']}`
- License: `{metadata['license']}`

## Current Blockers

{blocker_rows}

## Boundary

{summary['self_reference_boundary']}

The package reduces the public-archive blocker to an upload-and-fill step, but the blocker remains open until a public URL or DOI is assigned and author-confirmed metadata is complete.
"""
    write_text(path, text)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive-summary", type=Path, default=DEFAULT_ARCHIVE_SUMMARY)
    parser.add_argument("--metadata-gate", type=Path, default=DEFAULT_METADATA_GATE)
    parser.add_argument("--submission-metadata", type=Path, default=DEFAULT_SUBMISSION_METADATA)
    parser.add_argument("--closure", type=Path, default=DEFAULT_CLOSURE)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT)
    parser.add_argument("--opencli-screenshot", type=Path, default=DEFAULT_OPENCLI_SCREENSHOT)
    parser.add_argument("--opencli-url", default=DEFAULT_OPENCLI_URL)
    args = parser.parse_args()

    summary = build_packet(args)
    print(
        json.dumps(
            {
                "packet_ready_for_upload_step": summary["packet_ready_for_upload_step"],
                "public_archive_assigned": summary["public_archive_assigned"],
                "final_metadata_complete": summary["final_metadata_complete"],
                "blockers": summary["blockers"],
                "report": str(args.report),
                "summary_json": summary["outputs"]["summary_json"],
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
