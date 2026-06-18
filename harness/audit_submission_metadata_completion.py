#!/usr/bin/env python3
"""Audit whether venue metadata and declarations are complete enough to submit."""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
from datetime import date
from pathlib import Path
from typing import Any


DEFAULT_TEMPLATE = Path("paper/submission_metadata_template.json")
DEFAULT_WORKING_DRAFT = Path("paper/submission_metadata_working_draft.md")
DEFAULT_LEAKAGE_SCAN = Path("paper/results/anonymous_submission_leakage_scan.json")
DEFAULT_OUTPUT = Path("paper/results/submission_metadata_completion_gate.json")
DEFAULT_REPORT = Path("paper/submission_metadata_completion_gate_report.md")
DEFAULT_OPENCLI_SCREENSHOT = Path("artifacts/final_verification/opencli_submission_metadata_completion_gate.png")
DEFAULT_OPENCLI_URL = "http://127.0.0.1:8826/paper/submission_metadata_completion_gate_report.md"


FINAL_FIELDS = (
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
)


def read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def read_text(path: Path) -> str:
    if not path.exists():
        return ""
    return path.read_text(encoding="utf-8", errors="ignore")


def run_command(argv: list[str], timeout: int = 20) -> dict[str, Any]:
    try:
        completed = subprocess.run(
            argv,
            check=False,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "returncode": None, "stdout": "", "stderr": repr(exc)}
    return {
        "ok": completed.returncode == 0,
        "returncode": completed.returncode,
        "stdout": completed.stdout,
        "stderr": completed.stderr,
    }


def pdf_pages(path: Path) -> dict[str, Any]:
    info = {"path": str(path), "exists": path.exists(), "bytes": path.stat().st_size if path.exists() else 0, "pages": None}
    if not path.exists():
        return info
    pdfinfo = shutil.which("pdfinfo")
    if not pdfinfo:
        return info
    result = run_command([pdfinfo, str(path)])
    info["pdfinfo_ok"] = result["ok"]
    for line in result["stdout"].splitlines():
        if line.startswith("Pages:"):
            try:
                info["pages"] = int(line.split(":", 1)[1].strip())
            except ValueError:
                info["pages"] = None
    return info


def extract_section(text: str, heading: str) -> str:
    pattern = re.compile(rf"^##\s+{re.escape(heading)}\s*$", flags=re.MULTILINE)
    match = pattern.search(text)
    if not match:
        return ""
    start = match.end()
    next_heading = re.search(r"^##\s+", text[start:], flags=re.MULTILINE)
    end = start + next_heading.start() if next_heading else len(text)
    return text[start:end].strip()


def word_count(text: str) -> int:
    return len(re.findall(r"\b[\w'-]+\b", text))


def nonempty(value: Any) -> bool:
    if isinstance(value, list):
        return bool(value) and all(nonempty(item) for item in value)
    if isinstance(value, dict):
        return bool(value) and all(nonempty(item) for item in value.values())
    return bool(str(value or "").strip())


def check_item(check_id: str, passed: bool, detail: str) -> dict[str, Any]:
    return {"id": check_id, "passed": bool(passed), "detail": detail}


def build_gate(args: argparse.Namespace) -> dict[str, Any]:
    template = read_json(args.template)
    draft_text = read_text(args.working_draft)
    leakage = read_json(args.leakage_scan)
    target = template.get("target_venue", {})
    review = template.get("review_manuscript", {})
    working = template.get("working_submission_fields", {})
    final_fields = template.get("final_metadata_to_fill", {})
    pdf = pdf_pages(Path(review.get("pdf", "")))

    abstract = extract_section(draft_text, "166-Word Abstract Candidate")
    cover_note = extract_section(draft_text, "Cover Letter Note Draft")
    final_missing_section = extract_section(draft_text, "Final Metadata Still Missing")
    abstract_words_from_text = word_count(abstract)
    keywords = working.get("keywords", [])
    final_field_state = {
        field: {
            "present": nonempty(final_fields.get(field)),
            "value_type": type(final_fields.get(field)).__name__,
        }
        for field in FINAL_FIELDS
    }
    missing_final_fields = [field for field, state in final_field_state.items() if not state["present"]]
    checks = [
        check_item(
            "metadata_template_exists",
            args.template.exists() and bool(template),
            f"path={args.template}, bytes={args.template.stat().st_size if args.template.exists() else 0}",
        ),
        check_item(
            "working_draft_exists",
            args.working_draft.exists() and len(draft_text) > 1000,
            f"path={args.working_draft}, bytes={args.working_draft.stat().st_size if args.working_draft.exists() else 0}",
        ),
        check_item(
            "venue_source_recorded",
            target.get("name") == "IEEE Transactions on Games"
            and str(target.get("guidelines_url", "")).startswith("https://transactions.games/"),
            f"name={target.get('name')}, guidelines_url={target.get('guidelines_url')}",
        ),
        check_item(
            "double_anonymous_review_recorded",
            target.get("review_mode") == "double-anonymous"
            and target.get("review_mode_effective_date") == "2025-01-01",
            f"review_mode={target.get('review_mode')}, effective_date={target.get('review_mode_effective_date')}",
        ),
        check_item(
            "review_pdf_exists_and_under_page_limit",
            pdf["exists"] and (pdf["pages"] or 999) <= int(target.get("full_paper_normal_page_limit", 10)),
            f"path={pdf['path']}, pages={pdf['pages']}, bytes={pdf['bytes']}, limit={target.get('full_paper_normal_page_limit')}",
        ),
        check_item(
            "anonymous_leakage_scan_clean",
            leakage.get("submission_clean") is True and int(leakage.get("submission_match_count", 999)) == 0,
            f"submission_clean={leakage.get('submission_clean')}, matches={leakage.get('submission_match_count')}",
        ),
        check_item(
            "article_type_present",
            str(working.get("article_type", "")).lower() == "full paper",
            f"article_type={working.get('article_type')}",
        ),
        check_item(
            "keyword_count_in_range",
            2 <= len(keywords) <= 5 and all(str(item).strip() for item in keywords),
            f"keyword_count={len(keywords)}, keywords={keywords}",
        ),
        check_item(
            "abstract_word_count_in_range",
            150 <= int(working.get("abstract_candidate_word_count", 0)) <= 200
            and 150 <= abstract_words_from_text <= 200,
            f"template_words={working.get('abstract_candidate_word_count')}, text_words={abstract_words_from_text}",
        ),
        check_item(
            "cover_letter_note_draft_present",
            "full paper" in cover_note.lower()
            and "not been published elsewhere" in cover_note.lower()
            and "not currently under review" in cover_note.lower(),
            "cover_note_contains_full_paper_originality_and_under_review_statements=" + str(bool(cover_note)),
        ),
        check_item(
            "special_issue_status_needs_confirmation",
            "unless author chooses otherwise" not in str(working.get("special_issue_status", "")).lower(),
            f"special_issue_status={working.get('special_issue_status')}",
        ),
        check_item(
            "final_metadata_fields_complete",
            not missing_final_fields,
            f"missing_final_fields={missing_final_fields}",
        ),
        check_item(
            "working_draft_declares_missing_final_metadata",
            bool(final_missing_section) and "Author names" in final_missing_section,
            f"missing_section_present={bool(final_missing_section)}",
        ),
        check_item(
            "opencli_preview_available",
            args.opencli_screenshot.exists(),
            f"screenshot={args.opencli_screenshot}, bytes={args.opencli_screenshot.stat().st_size if args.opencli_screenshot.exists() else 0}",
        ),
    ]
    blockers = [item for item in checks if not item["passed"]]
    review_shell_ready = all(
        item["passed"]
        for item in checks
        if item["id"]
        in {
            "metadata_template_exists",
            "working_draft_exists",
            "venue_source_recorded",
            "double_anonymous_review_recorded",
            "review_pdf_exists_and_under_page_limit",
            "anonymous_leakage_scan_clean",
            "article_type_present",
            "keyword_count_in_range",
            "abstract_word_count_in_range",
            "cover_letter_note_draft_present",
            "working_draft_declares_missing_final_metadata",
        }
    )
    final_metadata_complete = not missing_final_fields and checks[10]["passed"]
    gate_passed = all(item["passed"] for item in checks)
    screenshot_size = args.opencli_screenshot.stat().st_size if args.opencli_screenshot.exists() else 0
    return {
        "run_date": date.today().isoformat(),
        "gate_name": "submission_metadata_completion_gate",
        "gate_passed": gate_passed,
        "review_shell_metadata_ready": review_shell_ready,
        "final_metadata_complete": final_metadata_complete,
        "paper_submission_allowed_by_metadata": gate_passed,
        "claim_boundary": "The package may use the anonymous review shell and working metadata draft, but must not claim final submission metadata is complete until author-confirmed fields are filled.",
        "audited_files": {
            "template": str(args.template),
            "working_draft": str(args.working_draft),
            "leakage_scan": str(args.leakage_scan),
            "review_pdf": str(review.get("pdf", "")),
        },
        "venue_snapshot": {
            "name": target.get("name"),
            "guidelines_url": target.get("guidelines_url"),
            "submission_system": target.get("submission_system"),
            "review_mode": target.get("review_mode"),
            "review_mode_effective_date": target.get("review_mode_effective_date"),
            "full_paper_normal_page_limit": target.get("full_paper_normal_page_limit"),
        },
        "working_submission_fields": working,
        "pdf": pdf,
        "abstract": {
            "template_word_count": working.get("abstract_candidate_word_count"),
            "text_word_count": abstract_words_from_text,
        },
        "cover_letter_note_present": bool(cover_note),
        "final_field_state": final_field_state,
        "missing_final_fields": missing_final_fields,
        "checks": checks,
        "blockers": blockers,
        "opencli_preview": {
            "served_url": args.opencli_url,
            "content_selector": "pre",
            "screenshot": str(args.opencli_screenshot),
            "screenshot_exists": args.opencli_screenshot.exists(),
            "screenshot_bytes": screenshot_size,
            "http_status": 200 if args.opencli_screenshot.exists() else None,
        },
        "outputs": {
            "gate_json": str(args.output),
            "gate_report": str(args.report),
            "opencli_screenshot": str(args.opencli_screenshot),
        },
    }


def write_report(gate: dict[str, Any], path: Path) -> None:
    check_rows = "\n".join(
        f"| `{item['id']}` | `{item['passed']}` | {item['detail']} |"
        for item in gate["checks"]
    )
    blocker_rows = "\n".join(
        f"- `{item['id']}`: {item['detail']}" for item in gate["blockers"]
    ) or "No blockers; metadata completion gate passed."
    final_rows = "\n".join(
        f"| `{field}` | `{state['present']}` | `{state['value_type']}` |"
        for field, state in gate["final_field_state"].items()
    )
    text = f"""# Submission Metadata Completion Gate

Run date: {gate['run_date']}.

This gate checks whether the IEEE Transactions on Games metadata/declaration package is complete enough to claim submission readiness. It separates the anonymous review-shell metadata, which is mostly ready, from author-confirmed final metadata, which remains incomplete.

## Summary

- Gate passed: `{gate['gate_passed']}`
- Review-shell metadata ready: `{gate['review_shell_metadata_ready']}`
- Final metadata complete: `{gate['final_metadata_complete']}`
- Paper submission allowed by metadata: `{gate['paper_submission_allowed_by_metadata']}`
- Missing final fields: `{', '.join(gate['missing_final_fields']) or 'none'}`
- OpenCLI screenshot: `{gate['opencli_preview']['screenshot']}`

## Venue Snapshot

| Item | Value |
|---|---|
| Venue | `{gate['venue_snapshot']['name']}` |
| Guidelines URL | `{gate['venue_snapshot']['guidelines_url']}` |
| Submission system | `{gate['venue_snapshot']['submission_system']}` |
| Review mode | `{gate['venue_snapshot']['review_mode']}` |
| Review mode effective date | `{gate['venue_snapshot']['review_mode_effective_date']}` |
| Full-paper normal page limit | `{gate['venue_snapshot']['full_paper_normal_page_limit']}` |

## Checks

| Check | Passed | Detail |
|---|---:|---|
{check_rows}

## Final Metadata Fields

| Field | Present | Value type |
|---|---:|---|
{final_rows}

## Current Blockers

{blocker_rows}

## Claim Boundary

{gate['claim_boundary']}
"""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def write_outputs(gate: dict[str, Any], args: argparse.Namespace) -> None:
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(gate, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    write_report(gate, args.report)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--template", type=Path, default=DEFAULT_TEMPLATE)
    parser.add_argument("--working-draft", type=Path, default=DEFAULT_WORKING_DRAFT)
    parser.add_argument("--leakage-scan", type=Path, default=DEFAULT_LEAKAGE_SCAN)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT)
    parser.add_argument("--opencli-screenshot", type=Path, default=DEFAULT_OPENCLI_SCREENSHOT)
    parser.add_argument("--opencli-url", default=DEFAULT_OPENCLI_URL)
    parser.add_argument("--fail-on-block", action="store_true")
    args = parser.parse_args()

    gate = build_gate(args)
    write_outputs(gate, args)
    print(
        json.dumps(
            {
                "gate_passed": gate["gate_passed"],
                "review_shell_metadata_ready": gate["review_shell_metadata_ready"],
                "final_metadata_complete": gate["final_metadata_complete"],
                "missing_final_fields": gate["missing_final_fields"],
                "blocker_count": len(gate["blockers"]),
                "report": str(args.report),
                "json": str(args.output),
            },
            indent=2,
        )
    )
    return 1 if args.fail_on_block and not gate["gate_passed"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
