#!/usr/bin/env python3
"""Build author-confirmation materials for final submission metadata.

The packet turns the current metadata blocker into a fillable, validated handoff.
It does not fill author identity, declarations, license, or archive URL/DOI.
"""

from __future__ import annotations

import argparse
import csv
import json
from datetime import date
from pathlib import Path
from typing import Any


DEFAULT_TEMPLATE = Path("paper/submission_metadata_template.json")
DEFAULT_METADATA_GATE = Path("paper/results/submission_metadata_completion_gate.json")
DEFAULT_UPLOAD_PACKET = Path("artifacts/reproducibility_archive/upload_packet/upload_packet_summary.json")
DEFAULT_DEPOSITION_PACKET = Path("artifacts/reproducibility_archive/deposition_launch_packet/packet_summary.json")
DEFAULT_OUTPUT_DIR = Path("artifacts/submission_metadata_confirmation_packet")
DEFAULT_REPORT = Path("paper/submission_metadata_confirmation_packet_report.md")


REQUIRED_FIELDS = [
    "authors",
    "affiliations",
    "orcid_ids",
    "corresponding_author",
    "funding_statement",
    "competing_interests",
    "data_availability",
    "code_availability",
    "ethics_statement",
    "ai_use_disclosure",
    "cover_letter_notes",
]

AUTHOR_FIELDS = [
    "author_order",
    "full_name",
    "affiliation",
    "orcid",
    "email_or_contact_placeholder",
    "corresponding_author",
]

PLACEHOLDER_MARKERS = ("", "TBD", "TO BE FILLED", "PENDING", "UNKNOWN", "AUTHOR CONFIRMATION")


APPLY_SCRIPT = r'''#!/usr/bin/env python3
"""Validate and optionally apply completed author metadata to the template."""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
from typing import Any


REQUIRED_FIELDS = [
    "authors",
    "affiliations",
    "orcid_ids",
    "corresponding_author",
    "funding_statement",
    "competing_interests",
    "data_availability",
    "code_availability",
    "ethics_statement",
    "ai_use_disclosure",
    "cover_letter_notes",
]


PLACEHOLDER_MARKERS = ("", "TBD", "TO BE FILLED", "PENDING", "UNKNOWN", "AUTHOR CONFIRMATION")


def read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def contains_placeholder(value: Any) -> bool:
    if isinstance(value, dict):
        return any(contains_placeholder(item) for item in value.values())
    if isinstance(value, list):
        return not value or any(contains_placeholder(item) for item in value)
    if isinstance(value, str):
        stripped = value.strip()
        if not stripped:
            return True
        upper = stripped.upper()
        return any(marker and marker in upper for marker in PLACEHOLDER_MARKERS[1:])
    return value is None


def read_author_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open(newline="", encoding="utf-8") as handle:
        return [row for row in csv.DictReader(handle)]


def normalize_form(form: dict[str, Any], author_rows: list[dict[str, str]]) -> dict[str, Any]:
    final = dict(form.get("final_metadata_to_fill", form))
    if author_rows:
        sorted_rows = sorted(author_rows, key=lambda row: int(row.get("author_order") or 0))
        final["authors"] = [row.get("full_name", "").strip() for row in sorted_rows if row.get("full_name", "").strip()]
        final["affiliations"] = [row.get("affiliation", "").strip() for row in sorted_rows if row.get("affiliation", "").strip()]
        final["orcid_ids"] = [row.get("orcid", "").strip() for row in sorted_rows if row.get("orcid", "").strip()]
        corr = [row for row in sorted_rows if row.get("corresponding_author", "").strip().lower() in {"true", "yes", "1"}]
        if corr:
            final["corresponding_author"] = corr[0].get("full_name", "").strip()
    return final


def validate(final: dict[str, Any], allow_placeholders: bool) -> dict[str, Any]:
    missing = [field for field in REQUIRED_FIELDS if contains_placeholder(final.get(field))]
    checks = [
        {"id": "all_required_fields_present", "passed": not missing, "detail": f"missing={missing}"},
        {"id": "placeholder_free", "passed": allow_placeholders or not missing, "detail": f"allow_placeholders={allow_placeholders}"},
        {"id": "authors_match_affiliations", "passed": bool(final.get("authors")) and len(final.get("authors", [])) == len(final.get("affiliations", [])), "detail": f"authors={len(final.get('authors', []))}, affiliations={len(final.get('affiliations', []))}"},
        {"id": "orcid_count_compatible", "passed": len(final.get("orcid_ids", [])) in {0, len(final.get("authors", []))}, "detail": f"orcid_ids={len(final.get('orcid_ids', []))}, authors={len(final.get('authors', []))}"},
    ]
    return {
        "final_metadata_complete": all(item["passed"] for item in checks),
        "missing_final_fields": missing,
        "checks": checks,
        "final_metadata_to_fill": final,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--template", type=Path, default=Path("paper/submission_metadata_template.json"))
    parser.add_argument("--form", type=Path, default=Path("artifacts/submission_metadata_confirmation_packet/author_metadata_form_template.json"))
    parser.add_argument("--authors-csv", type=Path, default=Path("artifacts/submission_metadata_confirmation_packet/author_roster_template.csv"))
    parser.add_argument("--output", type=Path, default=Path("artifacts/submission_metadata_confirmation_packet/validation_result.json"))
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--allow-placeholders", action="store_true")
    args = parser.parse_args()

    template = read_json(args.template)
    form = read_json(args.form)
    author_rows = read_author_csv(args.authors_csv)
    final = normalize_form(form, author_rows)
    result = validate(final, args.allow_placeholders)
    result["template"] = str(args.template)
    result["form"] = str(args.form)
    result["authors_csv"] = str(args.authors_csv)
    result["applied"] = False

    if args.apply:
        if not result["final_metadata_complete"] and not args.allow_placeholders:
            raise SystemExit("Refusing to apply incomplete or placeholder metadata.")
        updated = dict(template)
        updated["final_metadata_to_fill"] = final
        args.template.write_text(json.dumps(updated, indent=2, sort_keys=False) + "\n", encoding="utf-8")
        result["applied"] = True

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"final_metadata_complete": result["final_metadata_complete"], "missing_final_fields": result["missing_final_fields"], "applied": result["applied"], "output": str(args.output)}, indent=2))
    return 0 if result["final_metadata_complete"] or not args.apply else 1


if __name__ == "__main__":
    raise SystemExit(main())
'''


def read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def field_is_missing(value: Any) -> bool:
    if isinstance(value, list):
        return not value
    if isinstance(value, str):
        stripped = value.strip()
        if not stripped:
            return True
        upper = stripped.upper()
        return any(marker and marker in upper for marker in PLACEHOLDER_MARKERS[1:])
    return value is None


def write_author_roster(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=AUTHOR_FIELDS)
        writer.writeheader()
        writer.writerow(
            {
                "author_order": "1",
                "full_name": "",
                "affiliation": "",
                "orcid": "",
                "email_or_contact_placeholder": "",
                "corresponding_author": "",
            }
        )


def form_markdown(form: dict[str, Any]) -> str:
    rows = "\n".join(
        f"| `{field}` | {form['field_status'][field]['prompt']} | `{form['field_status'][field]['current_status']}` |"
        for field in REQUIRED_FIELDS
    )
    return f"""# Author Metadata Confirmation Form

Run date: {form['run_date']}.

Fill this form from author-approved information only. Do not include these
identity-bearing fields in the double-anonymous review manuscript.

## Required Final Fields

| Field | What to provide | Current status |
|---|---|---|
{rows}

## Special-Issue Status

Current value: `{form['special_issue_status']}`

Confirm whether this is a regular issue submission or a special issue
submission. If special issue, record the exact issue name and any extra cover
letter wording.

## After Completion

Run:

```bash
python3 artifacts/submission_metadata_confirmation_packet/validate_and_apply_author_metadata.py \\
  --form artifacts/submission_metadata_confirmation_packet/author_metadata_form_template.json \\
  --authors-csv artifacts/submission_metadata_confirmation_packet/author_roster_template.csv \\
  --output artifacts/submission_metadata_confirmation_packet/validation_result.json
```

Only apply to `paper/submission_metadata_template.json` after the validation
reports complete metadata and the author approves the values.
"""


def runbook(summary: dict[str, Any]) -> str:
    return f"""# Submission Metadata Confirmation Runbook

Run date: {summary['run_date']}.

This packet is for closing the author-confirmed metadata/declaration blocker.
It does not currently close that blocker.

## Fill

1. Complete `author_roster_template.csv`.
2. Complete `author_metadata_form_template.json`.
3. Confirm special issue status.
4. Confirm public archive URL/DOI and license once the archive is deposited.

## Validate

```bash
python3 artifacts/submission_metadata_confirmation_packet/validate_and_apply_author_metadata.py \\
  --form artifacts/submission_metadata_confirmation_packet/author_metadata_form_template.json \\
  --authors-csv artifacts/submission_metadata_confirmation_packet/author_roster_template.csv \\
  --output artifacts/submission_metadata_confirmation_packet/validation_result.json
```

## Apply After Author Approval

```bash
python3 artifacts/submission_metadata_confirmation_packet/validate_and_apply_author_metadata.py \\
  --form artifacts/submission_metadata_confirmation_packet/author_metadata_form_template.json \\
  --authors-csv artifacts/submission_metadata_confirmation_packet/author_roster_template.csv \\
  --output artifacts/submission_metadata_confirmation_packet/validation_result.json \\
  --apply

python3 harness/audit_submission_metadata_completion.py
python3 harness/audit_submission_evidence_closure.py
```

## Boundary

- Packet ready for author confirmation: `{summary['packet_ready_for_author_confirmation']}`
- Completed final metadata present: `{summary['completed_final_metadata_present']}`
- Final metadata complete: `{summary['final_metadata_complete']}`
- Paper submission allowed by metadata: `{summary['paper_submission_allowed_by_metadata']}`
"""


def write_report(summary: dict[str, Any], path: Path) -> None:
    missing_rows = "\n".join(f"- `{field}`" for field in summary["missing_final_fields"]) or "No missing fields."
    check_rows = "\n".join(
        f"| `{item['id']}` | `{item['passed']}` | {item['detail']} |"
        for item in summary["checks"]
    )
    text = f"""# Submission Metadata Confirmation Packet Report

Run date: {summary['run_date']}.

This report records the author-confirmation packet for final venue metadata,
declarations, archive/license text, and cover-letter notes. It is a fillable
handoff, not completed metadata.

## Summary

- Packet directory: `{summary['output_dir']}`
- Packet ready for author confirmation: `{summary['packet_ready_for_author_confirmation']}`
- Completed final metadata present: `{summary['completed_final_metadata_present']}`
- Final metadata complete: `{summary['final_metadata_complete']}`
- Missing final fields: `{len(summary['missing_final_fields'])}`
- Paper submission allowed by metadata: `{summary['paper_submission_allowed_by_metadata']}`

## Missing Fields

{missing_rows}

## Checks

| Check | Passed | Detail |
|---|---:|---|
{check_rows}

## Packet Files

- Author form JSON: `{summary['outputs']['author_metadata_form_json']}`
- Author roster CSV: `{summary['outputs']['author_roster_csv']}`
- Confirmation form Markdown: `{summary['outputs']['author_metadata_form_md']}`
- Validator/apply helper: `{summary['outputs']['validator_script']}`
- Runbook: `{summary['outputs']['runbook']}`
- Summary JSON: `{summary['outputs']['summary_json']}`

## Boundary

The packet makes missing metadata actionable. It does not add author-confirmed
values to `paper/submission_metadata_template.json`, does not close the metadata
completion gate, and does not make the paper submission-ready.
"""
    write_text(path, text)


def build(args: argparse.Namespace) -> dict[str, Any]:
    template = read_json(args.template)
    gate = read_json(args.metadata_gate)
    upload = read_json(args.upload_packet)
    deposit = read_json(args.deposition_packet)
    final_fields = template.get("final_metadata_to_fill", {})
    missing = [field for field in REQUIRED_FIELDS if field_is_missing(final_fields.get(field))]
    output_dir = args.output_dir
    output_dir.mkdir(parents=True, exist_ok=True)

    form = {
        "run_date": date.today().isoformat(),
        "source_template": str(args.template),
        "target_venue": template.get("target_venue", {}),
        "working_submission_fields": template.get("working_submission_fields", {}),
        "special_issue_status": template.get("working_submission_fields", {}).get("special_issue_status", ""),
        "final_metadata_to_fill": {field: final_fields.get(field, [] if field in {"authors", "affiliations", "orcid_ids"} else "") for field in REQUIRED_FIELDS},
        "field_status": {
            "authors": {"current_status": "missing", "prompt": "Ordered author names exactly as they should appear after review."},
            "affiliations": {"current_status": "missing", "prompt": "Affiliation for each author, same order as authors."},
            "orcid_ids": {"current_status": "missing", "prompt": "ORCID for each author, or explicit blank if unavailable."},
            "corresponding_author": {"current_status": "missing", "prompt": "Corresponding author name and contact route for final submission system."},
            "funding_statement": {"current_status": "missing", "prompt": "Funding/acknowledgment wording for non-anonymous final materials."},
            "competing_interests": {"current_status": "missing", "prompt": "Competing interests declaration."},
            "data_availability": {"current_status": "missing", "prompt": "Final public archive URL/DOI and data availability wording."},
            "code_availability": {"current_status": "missing", "prompt": "Final code archive URL/DOI, license, and access wording."},
            "ethics_statement": {"current_status": "missing", "prompt": "Human-label/rater ethics and consent statement, or explicit not-applicable wording."},
            "ai_use_disclosure": {"current_status": "missing", "prompt": "Venue-approved AI assistance disclosure."},
            "cover_letter_notes": {"current_status": "missing", "prompt": "Article type, special issue status, originality, and not-under-review wording."},
        },
        "public_archive_inputs": {
            "upload_packet_ready": upload.get("packet_ready_for_upload_step"),
            "deposition_packet_ready_after_token_and_metadata": deposit.get("packet_ready_after_token_and_metadata"),
            "public_archive_assigned": upload.get("public_archive_assigned"),
        },
        "boundary": "Identity-bearing fields must stay out of the double-anonymous review manuscript.",
    }

    checks = [
        {"id": "template_exists", "passed": args.template.exists(), "detail": str(args.template)},
        {"id": "metadata_gate_exists", "passed": args.metadata_gate.exists(), "detail": str(args.metadata_gate)},
        {"id": "review_shell_ready", "passed": bool(gate.get("review_shell_metadata_ready")), "detail": f"review_shell_metadata_ready={gate.get('review_shell_metadata_ready')}"},
        {"id": "missing_fields_enumerated", "passed": missing == gate.get("missing_final_fields", missing), "detail": f"missing={missing}"},
        {"id": "blank_forms_not_final_metadata", "passed": bool(missing) and not gate.get("final_metadata_complete"), "detail": f"missing_count={len(missing)}, final_metadata_complete={gate.get('final_metadata_complete')}"},
        {"id": "archive_inputs_not_final", "passed": not upload.get("public_archive_assigned") and not deposit.get("metadata_ready_for_api"), "detail": f"public_archive_assigned={upload.get('public_archive_assigned')}, deposition_metadata_ready={deposit.get('metadata_ready_for_api')}"},
    ]
    summary = {
        "run_date": date.today().isoformat(),
        "packet_name": "submission_metadata_confirmation_packet",
        "output_dir": str(output_dir),
        "source_template": str(args.template),
        "metadata_gate": str(args.metadata_gate),
        "packet_ready_for_author_confirmation": all(item["passed"] for item in checks[:4]),
        "completed_final_metadata_present": False,
        "final_metadata_complete": bool(gate.get("final_metadata_complete")),
        "paper_submission_allowed_by_metadata": bool(gate.get("paper_submission_allowed_by_metadata")),
        "missing_final_fields": missing,
        "field_count": len(REQUIRED_FIELDS),
        "public_archive_context": form["public_archive_inputs"],
        "checks": checks,
        "claim_boundary": "This packet supports author confirmation only; it is not completed metadata evidence.",
        "outputs": {
            "author_metadata_form_json": str(output_dir / "author_metadata_form_template.json"),
            "author_metadata_form_md": str(output_dir / "author_metadata_form.md"),
            "author_roster_csv": str(output_dir / "author_roster_template.csv"),
            "validator_script": str(output_dir / "validate_and_apply_author_metadata.py"),
            "runbook": str(output_dir / "runbook.md"),
            "summary_json": str(output_dir / "packet_summary.json"),
            "report": str(args.report),
        },
    }

    write_text(output_dir / "author_metadata_form_template.json", json.dumps(form, indent=2, sort_keys=True) + "\n")
    write_text(output_dir / "author_metadata_form.md", form_markdown(form))
    write_author_roster(output_dir / "author_roster_template.csv")
    write_text(output_dir / "validate_and_apply_author_metadata.py", APPLY_SCRIPT)
    (output_dir / "validate_and_apply_author_metadata.py").chmod(0o755)
    write_text(output_dir / "runbook.md", runbook(summary))
    write_text(output_dir / "packet_summary.json", json.dumps(summary, indent=2, sort_keys=True) + "\n")
    write_report(summary, args.report)
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--template", type=Path, default=DEFAULT_TEMPLATE)
    parser.add_argument("--metadata-gate", type=Path, default=DEFAULT_METADATA_GATE)
    parser.add_argument("--upload-packet", type=Path, default=DEFAULT_UPLOAD_PACKET)
    parser.add_argument("--deposition-packet", type=Path, default=DEFAULT_DEPOSITION_PACKET)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT)
    parser.add_argument("--fail-if-not-ready", action="store_true")
    args = parser.parse_args()
    summary = build(args)
    print(
        json.dumps(
            {
                "packet_ready_for_author_confirmation": summary["packet_ready_for_author_confirmation"],
                "completed_final_metadata_present": summary["completed_final_metadata_present"],
                "final_metadata_complete": summary["final_metadata_complete"],
                "missing_final_fields": summary["missing_final_fields"],
                "report": summary["outputs"]["report"],
                "summary_json": summary["outputs"]["summary_json"],
            },
            indent=2,
        )
    )
    return 1 if args.fail_if_not_ready and not summary["packet_ready_for_author_confirmation"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
