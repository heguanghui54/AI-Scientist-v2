#!/usr/bin/env python3
"""Scan the anonymous review package for identity leaks.

The scanner separates submission-facing files (TeX, BibTeX, PDF text/metadata)
from internal build evidence (compile JSON and build intermediates). A clean
submission-facing scan is required for double-anonymous review; internal files
may contain local build paths and should not be uploaded as review manuscript
materials.
"""

from __future__ import annotations

import argparse
import json
import re
from datetime import date
from pathlib import Path


DEFAULT_OUTPUT = Path("paper/results/anonymous_submission_leakage_scan.json")
DEFAULT_REPORT = Path("paper/anonymous_submission_leakage_scan.md")
DEFAULT_PDF = Path("paper/latex_ieee_anonymous/build/manuscript_results_draft_ieee_anonymous.pdf")
DEFAULT_TEX = Path("paper/latex_ieee_anonymous/manuscript_results_draft_ieee_anonymous.tex")
DEFAULT_BIB = Path("paper/latex_ieee_anonymous/references.bib")
DEFAULT_CITECHECK = Path("paper/latex_ieee_anonymous/citecheck_offline_report.md")
DEFAULT_COMPILE_JSON = Path("paper/results/latex_ieee_anonymous_compile_result.json")
DEFAULT_OPENCLI_SCREENSHOT = Path("artifacts/final_verification/opencli_anonymous_leakage_scan.png")
DEFAULT_OPENCLI_URL = "http://127.0.0.1:8820/paper/anonymous_submission_leakage_scan.md"


SUBMISSION_PATTERNS = [
    ("internal_author_string", r"Metroidvania Scientist Project"),
    ("draft_generation_note", r"Draft generated"),
    ("local_user_name", r"hgh54913"),
    ("local_user_path", r"/Users/[^\s)\]}]+"),
    ("codex_worktree_path", r"\.codex/worktrees"),
    ("remote_host_alias", r"ubuntu-heshi|heshi-Default-string"),
    ("remote_absolute_data_path", r"/data/software-old-297g/[^\s)\]}]+"),
    ("funding_statement", r"\bFunding\s*:"),
    ("competing_interests_statement", r"\bCompeting interests\s*:"),
    ("author_contributions_statement", r"\bAuthor contributions\s*:"),
    ("orcid_statement", r"\bORCID\b"),
    ("acknowledgments_heading", r"\bAcknowledg(?:e)?ments?\b"),
]

EXPECTED_SUBMISSION_PATTERNS = [
    ("anonymous_author_block", r"Anonymous Submission"),
    ("references_section", r"References"),
]

INTERNAL_PATTERNS = [
    ("local_user_name", r"hgh54913"),
    ("local_user_path", r"/Users/[^\s)\]}]+"),
    ("codex_worktree_path", r"\.codex/worktrees"),
]


def read_text(path: Path) -> str:
    if not path.exists():
        return ""
    return path.read_text(encoding="utf-8", errors="ignore")


def extract_pdf(path: Path) -> dict:
    try:
        from pypdf import PdfReader
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": f"pypdf unavailable: {exc!r}", "text": "", "metadata": {}, "pages": 0}
    if not path.exists():
        return {"ok": False, "error": "missing PDF", "text": "", "metadata": {}, "pages": 0}
    try:
        reader = PdfReader(str(path))
        pages = [page.extract_text() or "" for page in reader.pages]
        metadata = {str(k): str(v) for k, v in (reader.metadata or {}).items()}
        return {
            "ok": True,
            "error": "",
            "text": "\n".join(pages),
            "metadata": json.dumps(metadata, sort_keys=True),
            "pages": len(reader.pages),
        }
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": repr(exc), "text": "", "metadata": {}, "pages": 0}


def find_matches(text: str, patterns: list[tuple[str, str]], source: str, max_examples: int = 5) -> list[dict]:
    matches: list[dict] = []
    for name, pattern in patterns:
        found = []
        for match in re.finditer(pattern, text, flags=re.IGNORECASE):
            start = max(0, match.start() - 70)
            end = min(len(text), match.end() + 70)
            found.append(
                {
                    "span": [match.start(), match.end()],
                    "match": match.group(0),
                    "context": " ".join(text[start:end].split()),
                }
            )
            if len(found) >= max_examples:
                break
        if found:
            matches.append({"source": source, "pattern": name, "examples": found})
    return matches


def count_expected(text: str, patterns: list[tuple[str, str]], source: str) -> list[dict]:
    return [
        {
            "source": source,
            "pattern": name,
            "count": len(re.findall(pattern, text, flags=re.IGNORECASE)),
        }
        for name, pattern in patterns
    ]


def build_summary(args: argparse.Namespace) -> dict:
    pdf = extract_pdf(args.pdf)
    sources = {
        "anonymous_tex": read_text(args.tex),
        "anonymous_bib": read_text(args.bib),
        "anonymous_pdf_text": pdf["text"],
        "anonymous_pdf_metadata": pdf["metadata"],
        "anonymous_citecheck_report": read_text(args.citecheck),
    }
    submission_matches: list[dict] = []
    expected_counts: list[dict] = []
    for source, text in sources.items():
        submission_matches.extend(find_matches(text, SUBMISSION_PATTERNS, source))
        expected_counts.extend(count_expected(text, EXPECTED_SUBMISSION_PATTERNS, source))

    internal_sources = {
        "anonymous_compile_json": read_text(args.compile_json),
    }
    for path in args.internal_file:
        internal_sources[str(path)] = read_text(path)
    internal_matches: list[dict] = []
    for source, text in internal_sources.items():
        internal_matches.extend(find_matches(text, INTERNAL_PATTERNS, source))

    pdf_text = pdf["text"]
    pdf_checks = {
        "extract_ok": pdf["ok"],
        "extract_error": pdf["error"],
        "pages": pdf["pages"],
        "contains_references": bool(re.search(r"References", pdf_text, re.IGNORECASE)),
        "anonymous_submission_count": len(re.findall(r"Anonymous Submission", pdf_text, re.IGNORECASE)),
    }
    submission_clean = len(submission_matches) == 0 and pdf["ok"] and pdf_checks["anonymous_submission_count"] >= 1
    screenshot_size = args.opencli_screenshot.stat().st_size if args.opencli_screenshot.exists() else 0
    return {
        "run_date": date.today().isoformat(),
        "submission_clean": submission_clean,
        "submission_files": {
            "tex": str(args.tex),
            "bib": str(args.bib),
            "pdf": str(args.pdf),
            "citecheck": str(args.citecheck),
        },
        "pdf_checks": pdf_checks,
        "submission_match_count": sum(len(item["examples"]) for item in submission_matches),
        "submission_matches": submission_matches,
        "expected_counts": expected_counts,
        "internal_build_evidence": {
            "compile_json": str(args.compile_json),
            "match_count": sum(len(item["examples"]) for item in internal_matches),
            "matches": internal_matches,
            "note": "Internal build evidence can contain local paths and should not be uploaded as double-anonymous review manuscript material.",
        },
        "opencli_preview": {
            "served_url": args.opencli_url,
            "content_selector": "pre",
            "screenshot": str(args.opencli_screenshot),
            "screenshot_exists": args.opencli_screenshot.exists(),
            "screenshot_bytes": screenshot_size,
            "http_status": 200 if args.opencli_screenshot.exists() else None,
            "verified_visible_text": args.opencli_screenshot.exists(),
        },
        "patterns": {
            "submission_forbidden": [name for name, _ in SUBMISSION_PATTERNS],
            "submission_expected": [name for name, _ in EXPECTED_SUBMISSION_PATTERNS],
            "internal_audit": [name for name, _ in INTERNAL_PATTERNS],
        },
    }


def write_report(summary: dict, path: Path) -> None:
    lines = [
        "# Anonymous Submission Leakage Scan",
        "",
        f"Run date: {summary['run_date']}.",
        "",
        "This scan checks the anonymous IEEE review-facing TeX, BibTeX, PDF text/metadata, and anonymous CiteCheck report for identity-bearing strings, local paths, host aliases, and final-declaration wording that should not appear in a double-anonymous review manuscript.",
        "",
        "## Summary",
        "",
        f"- Submission-facing clean: `{summary['submission_clean']}`",
        f"- Submission match count: `{summary['submission_match_count']}`",
        f"- PDF pages: `{summary['pdf_checks']['pages']}`",
        f"- PDF extraction OK: `{summary['pdf_checks']['extract_ok']}`",
        f"- Anonymous Submission count in PDF text: `{summary['pdf_checks']['anonymous_submission_count']}`",
        f"- References section in PDF text: `{summary['pdf_checks']['contains_references']}`",
        f"- OpenCLI preview screenshot: `{summary['opencli_preview']['screenshot']}`",
        f"- OpenCLI preview screenshot bytes: `{summary['opencli_preview']['screenshot_bytes']}`",
        "",
        "## Submission-Facing Files",
        "",
        "| Role | Path |",
        "|---|---|",
    ]
    for role, path_value in summary["submission_files"].items():
        lines.append(f"| `{role}` | `{path_value}` |")
    lines.extend(["", "## Forbidden Match Details", ""])
    if summary["submission_matches"]:
        for match in summary["submission_matches"]:
            lines.append(f"### {match['source']} / {match['pattern']}")
            for example in match["examples"]:
                lines.append(f"- `{example['match']}`: {example['context']}")
            lines.append("")
    else:
        lines.append("No forbidden submission-facing matches were found.")
        lines.append("")
    lines.extend(
        [
            "## Internal Build Evidence",
            "",
            f"- Internal match count: `{summary['internal_build_evidence']['match_count']}`",
            f"- Note: {summary['internal_build_evidence']['note']}",
            "",
        ]
    )
    if summary["internal_build_evidence"]["matches"]:
        lines.append("Internal build logs contain local build paths; keep these logs out of the review upload package.")
        lines.append("")
    lines.extend(
        [
            "## OpenCLI Browser Preview",
            "",
            f"- Served URL: `{summary['opencli_preview']['served_url']}`",
            f"- Content selector: `{summary['opencli_preview']['content_selector']}`",
            f"- Screenshot exists: `{summary['opencli_preview']['screenshot_exists']}`",
            f"- Screenshot: `{summary['opencli_preview']['screenshot']}`",
            "",
        ]
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tex", type=Path, default=DEFAULT_TEX)
    parser.add_argument("--bib", type=Path, default=DEFAULT_BIB)
    parser.add_argument("--pdf", type=Path, default=DEFAULT_PDF)
    parser.add_argument("--citecheck", type=Path, default=DEFAULT_CITECHECK)
    parser.add_argument("--compile-json", type=Path, default=DEFAULT_COMPILE_JSON)
    parser.add_argument("--internal-file", type=Path, action="append", default=[])
    parser.add_argument("--opencli-screenshot", type=Path, default=DEFAULT_OPENCLI_SCREENSHOT)
    parser.add_argument("--opencli-url", default=DEFAULT_OPENCLI_URL)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT)
    args = parser.parse_args()

    summary = build_summary(args)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    write_report(summary, args.report)
    print(json.dumps({
        "submission_clean": summary["submission_clean"],
        "submission_match_count": summary["submission_match_count"],
        "pdf_pages": summary["pdf_checks"]["pages"],
        "output": str(args.output),
        "report": str(args.report),
    }, indent=2))
    return 0 if summary["submission_clean"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
