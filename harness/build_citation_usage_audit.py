#!/usr/bin/env python3
"""Audit Pandoc-style citation usage in the Markdown manuscript."""

from __future__ import annotations

import argparse
import json
import re
from collections import defaultdict
from pathlib import Path


DEFAULT_REQUIRED_FAMILIES = {
    "ai_scientist_research_automation": ["yamada2025aiscientistv2"],
    "tool_orchestration": ["gao2025tooluniverse"],
    "game_generation_benchmarks": [
        "jiang2026opengame",
        "luo2026gamecraft",
        "agarwal2026gamedai",
        "liu2026mage",
        "yin2026autoue",
        "yang2024playablegamegeneration",
        "chi2026gamedevbench",
    ],
    "runtime_verification_and_keypoints": [
        "jia2026gamegenverifier",
        "zhang2026webgamebench",
        "huang2026guiagentsgamegen",
    ],
    "search_and_iterative_game_generation": [
        "earle2025scriptdoctor",
        "todd2024gavel",
    ],
    "pcg_and_metroidvania_constraints": [
        "xu2023metroidvaniaasp",
        "withington2024pcgleveleval",
        "summerville2018expanding",
    ],
    "graphical_asset_metrics": ["fukaya2024graphicalassets"],
}


def parse_bib_keys(bib_path: Path) -> list[str]:
    text = bib_path.read_text(encoding="utf-8")
    return re.findall(r"@\w+\s*\{\s*([^,\s]+)", text)


def parse_markdown_citations(markdown_path: Path) -> dict[str, list[int]]:
    citations: dict[str, list[int]] = defaultdict(list)
    for line_number, line in enumerate(markdown_path.read_text(encoding="utf-8").splitlines(), 1):
        for bracket in re.findall(r"\[([^\]]*@[^]]*)\]", line):
            for key in re.findall(r"@([A-Za-z0-9_:-]+)", bracket):
                citations[key].append(line_number)
    return dict(sorted(citations.items()))


def build_report(summary: dict) -> str:
    lines = [
        "# Citation Usage Audit Report",
        "",
        "This report checks in-text citation markers in `paper/manuscript_results_draft.md` against `paper/references.bib`.",
        "It is a Markdown citation-key audit, not a semantic source-verification pass and not a venue-format bibliography check.",
        "",
        "## Summary",
        "",
        f"- BibTeX keys: {summary['bib_key_count']}",
        f"- Cited keys: {summary['cited_key_count']}",
        f"- Missing cited keys: {len(summary['missing_cited_keys'])}",
        f"- Unused BibTeX keys: {len(summary['unused_bib_keys'])}",
        f"- Required claim families covered: {summary['covered_family_count']}/{summary['required_family_count']}",
        "",
        "## Missing Cited Keys",
        "",
    ]
    if summary["missing_cited_keys"]:
        lines.extend(f"- `{key}`" for key in summary["missing_cited_keys"])
    else:
        lines.append("- None.")

    lines.extend(["", "## Unused BibTeX Keys", ""])
    if summary["unused_bib_keys"]:
        lines.extend(f"- `{key}`" for key in summary["unused_bib_keys"])
    else:
        lines.append("- None.")

    lines.extend(
        [
            "",
            "## Required Claim Families",
            "",
            "| Family | Required keys | Covered |",
            "|---|---|---:|",
        ]
    )
    for family in summary["required_families"]:
        required = ", ".join(f"`{key}`" for key in family["required_keys"])
        covered = "yes" if family["covered"] else "no"
        lines.append(f"| {family['family']} | {required} | {covered} |")

    lines.extend(
        [
            "",
            "## Citation Key Usage",
            "",
            "| Key | Lines |",
            "|---|---|",
        ]
    )
    for key, line_numbers in summary["citation_lines"].items():
        lines.append(f"| `{key}` | {', '.join(str(n) for n in line_numbers)} |")

    lines.extend(
        [
            "",
            "## Remaining Before Submission",
            "",
            "- Keep rerunning the LaTeX and IEEE-style CiteCheck reports after manuscript edits.",
            "- Rerun the source-availability audit after the final reference snapshot is frozen.",
            "- Manually verify source-to-claim alignment for the most important novelty and baseline claims.",
        ]
    )
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manuscript", default="paper/manuscript_results_draft.md")
    parser.add_argument("--bib", default="paper/references.bib")
    parser.add_argument("--json-output", default="paper/results/citation_usage_audit.json")
    parser.add_argument("--report-output", default="paper/citation_usage_audit_report.md")
    args = parser.parse_args()

    manuscript_path = Path(args.manuscript)
    bib_path = Path(args.bib)
    json_output = Path(args.json_output)
    report_output = Path(args.report_output)

    bib_keys = parse_bib_keys(bib_path)
    cited = parse_markdown_citations(manuscript_path)
    bib_key_set = set(bib_keys)
    cited_key_set = set(cited)

    required_families = []
    for family, keys in DEFAULT_REQUIRED_FAMILIES.items():
        required_families.append(
            {
                "family": family,
                "required_keys": keys,
                "covered": any(key in cited_key_set for key in keys),
            }
        )

    summary = {
        "manuscript": str(manuscript_path),
        "bib": str(bib_path),
        "bib_keys": bib_keys,
        "bib_key_count": len(bib_keys),
        "cited_keys": sorted(cited_key_set),
        "cited_key_count": len(cited_key_set),
        "citation_lines": cited,
        "missing_cited_keys": sorted(cited_key_set - bib_key_set),
        "unused_bib_keys": [key for key in bib_keys if key not in cited_key_set],
        "required_families": required_families,
        "required_family_count": len(required_families),
        "covered_family_count": sum(1 for family in required_families if family["covered"]),
    }
    summary["ok"] = (
        not summary["missing_cited_keys"]
        and not summary["unused_bib_keys"]
        and summary["covered_family_count"] == summary["required_family_count"]
    )

    json_output.parent.mkdir(parents=True, exist_ok=True)
    json_output.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    report_output.write_text(build_report(summary), encoding="utf-8")

    if not summary["ok"]:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
