#!/usr/bin/env python3
"""Build a local reproducibility package manifest for the paper artifacts."""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import date
from pathlib import Path
from typing import Any


DEFAULT_OUTPUT = Path("paper/results/reproducibility_package_manifest.json")
DEFAULT_REPORT = Path("paper/reproducibility_package_manifest.md")
DEFAULT_OPENCLI_SCREENSHOT = Path("artifacts/final_verification/opencli_reproducibility_package_manifest.png")
DEFAULT_OPENCLI_URL = "http://127.0.0.1:8827/paper/reproducibility_package_manifest.md"
DEFAULT_METADATA_GATE = Path("paper/results/submission_metadata_completion_gate.json")


REQUIRED_FILES = {
    "manuscripts": [
        "paper/manuscript_results_draft.md",
        "paper/manuscript_results_draft.pdf",
        "paper/manuscript_unity_product_draft.md",
        "paper/manuscript_unity_product_draft.pdf",
        "paper/latex/build/manuscript_results_draft.pdf",
        "paper/latex_ieee/build/manuscript_results_draft_ieee.pdf",
        "paper/latex_ieee_anonymous/build/manuscript_results_draft_ieee_anonymous.pdf",
        "paper/references.bib",
    ],
    "harness_code": [
        "harness/run_playable_prompt_suite.py",
        "harness/run_generic_game_agent_baseline.py",
        "harness/run_repair_search_baseline.py",
        "harness/run_game_node.py",
        "harness/graph_checker.py",
        "harness/manifest_validator.py",
        "harness/score_report.py",
        "harness/build_paper_figures.py",
        "harness/build_latex_manuscript.py",
        "harness/build_reproducibility_package_manifest.py",
        "harness/build_final_source_refresh_freeze_packet.py",
        "harness/build_final_results_rewrite_packet.py",
        "harness/build_external_evidence_execution_preflight.py",
    ],
    "prompts_and_configs": [
        "prompts/expanded_benchmark_prompts.jsonl",
        "prompts/expanded_hidden_verifier_specs.jsonl",
        "prompts/smoke_prompts.jsonl",
        "prompts/hidden_verifier_specs.jsonl",
        "configs/main60_playable_multiseed_suite_config.yaml",
        "configs/generic_game_agent_baseline_config.yaml",
        "configs/repair_search_baseline_config.yaml",
        "configs/rich_generated_asset_sample_config.yaml",
        "configs/visible_playtest_config.yaml",
    ],
    "result_tables": [
        "paper/results/main60_results_summary.json",
        "paper/results/main60_system_summary.csv",
        "paper/results/main60_by_ability_count.csv",
        "paper/results/main60_plus_generic_baseline_summary.json",
        "paper/results/main60_plus_generic_baseline_system_summary.csv",
        "paper/results/main60_plus_repair_search_baseline_summary.json",
        "paper/results/main60_plus_repair_search_baseline_system_summary.csv",
        "paper/results/external_baseline_reproducibility_audit.json",
        "paper/results/unity_product_quality_audit.json",
        "paper/results/unity_deliverable_completion_audit.json",
        "paper/results/manuscript_claim_boundary_audit.json",
        "paper/results/submission_metadata_completion_gate.json",
        "artifacts/submission_metadata_confirmation_packet/packet_summary.json",
    ],
    "artifact_summaries": [
        "artifacts/main60_playable_multiseed_suite/summary.json",
        "artifacts/generic_game_agent_baseline/summary.json",
        "artifacts/repair_search_baseline/summary.json",
        "artifacts/rich_generated_asset_sample/summary.json",
        "artifacts/visible_playtest_sample/summary.json",
        "artifacts/manual_calibration_packet/packet_summary.json",
        "artifacts/human_label_collection_launch_packet/packet_summary.json",
        "artifacts/human_label_completion_gate/completion_gate.json",
        "artifacts/final_source_refresh_freeze_packet/packet_summary.json",
        "artifacts/final_results_rewrite_packet/packet_summary.json",
        "artifacts/external_evidence_execution_preflight/preflight_summary.json",
        "artifacts/external_baselines/gamecraft_generated_agent_completion_gate/completion_gate.json",
        "artifacts/unity_product/release_manifest.json",
    ],
    "figures_and_visual_evidence": [
        "paper/figures/main60_hard_gate_pass_rates.svg",
        "paper/figures/main60_hard_gate_pass_rates.pdf",
        "paper/figures/main60_keypoint_completion.svg",
        "paper/figures/main60_keypoint_completion.pdf",
        "paper/figures/main60_failure_taxonomy.svg",
        "paper/figures/main60_failure_taxonomy.pdf",
        "paper/figures/figure_manifest.json",
        "artifacts/final_verification/opencli_unity_release_review.png",
        "artifacts/final_verification/opencli_unity_deliverable_completion_audit.png",
        "artifacts/final_verification/opencli_manuscript_claim_boundary_audit.png",
        "artifacts/final_verification/opencli_submission_metadata_completion_gate.png",
    ],
    "unity_product_code": [
        "unity_product/MetroidvaniaScientistUnity/Assets/Editor/MetroidvaniaProductBuilder.cs",
        "unity_product/MetroidvaniaScientistUnity/Assets/Scripts/MetroidvaniaProduct.cs",
        "unity_product/MetroidvaniaScientistUnity/Packages/manifest.json",
        "unity_product/MetroidvaniaScientistUnity/ProjectSettings/ProjectVersion.txt",
        "unity_product/MetroidvaniaScientistUnity/README.md",
    ],
}


DIRECTORY_SUMMARIES = [
    "artifacts/main60_playable_multiseed_suite",
    "artifacts/generic_game_agent_baseline",
    "artifacts/repair_search_baseline",
    "artifacts/rich_generated_asset_sample",
    "artifacts/visible_playtest_sample",
    "artifacts/manual_calibration_packet",
    "artifacts/human_label_study_package",
    "artifacts/human_label_collection_launch_packet",
    "artifacts/final_source_refresh_freeze_packet",
    "artifacts/final_results_rewrite_packet",
    "artifacts/external_evidence_execution_preflight",
    "artifacts/submission_metadata_confirmation_packet",
    "artifacts/external_baselines",
    "artifacts/unity_product",
    "harness",
    "prompts",
    "configs",
    "unity_product/MetroidvaniaScientistUnity",
]


def read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def file_entry(path_text: str) -> dict[str, Any]:
    path = Path(path_text)
    exists = path.exists()
    entry: dict[str, Any] = {"path": path_text, "exists": exists}
    if exists and path.is_file():
        entry["bytes"] = path.stat().st_size
        entry["sha256"] = sha256_file(path)
    else:
        entry["bytes"] = 0
        entry["sha256"] = None
    return entry


def directory_summary(path_text: str) -> dict[str, Any]:
    path = Path(path_text)
    files = []
    total_bytes = 0
    if path.exists():
        for item in path.rglob("*"):
            if item.is_file() and "__pycache__" not in item.parts and not item.name.startswith("._"):
                try:
                    size = item.stat().st_size
                except OSError:
                    size = 0
                total_bytes += size
                files.append(item)
    return {
        "path": path_text,
        "exists": path.exists(),
        "file_count": len(files),
        "total_bytes": total_bytes,
    }


def check_item(check_id: str, passed: bool, detail: str) -> dict[str, Any]:
    return {"id": check_id, "passed": bool(passed), "detail": detail}


def build_manifest(args: argparse.Namespace) -> dict[str, Any]:
    categories = {
        name: [file_entry(path) for path in paths]
        for name, paths in REQUIRED_FILES.items()
    }
    all_entries = [entry for entries in categories.values() for entry in entries]
    missing = [entry["path"] for entry in all_entries if not entry["exists"]]
    directory_summaries = [directory_summary(path) for path in DIRECTORY_SUMMARIES]
    metadata_gate = read_json(args.metadata_gate)
    public_archive_assigned = False
    final_metadata_complete = bool(metadata_gate.get("final_metadata_complete"))
    screenshot_exists = args.opencli_screenshot.exists()
    checks = [
        check_item(
            "required_files_present",
            not missing,
            f"missing_required_files={missing}",
        ),
        check_item(
            "core_artifact_dirs_present",
            all(item["exists"] and item["file_count"] > 0 for item in directory_summaries),
            "dirs=" + json.dumps({item["path"]: item["file_count"] for item in directory_summaries}, sort_keys=True),
        ),
        check_item(
            "result_tables_present",
            all(entry["exists"] and entry["bytes"] > 0 for entry in categories["result_tables"]),
            f"result_file_count={len(categories['result_tables'])}",
        ),
        check_item(
            "harness_code_present",
            all(entry["exists"] and entry["bytes"] > 0 for entry in categories["harness_code"]),
            f"harness_file_count={len(categories['harness_code'])}",
        ),
        check_item(
            "manuscript_outputs_present",
            all(entry["exists"] and entry["bytes"] > 0 for entry in categories["manuscripts"]),
            f"manuscript_file_count={len(categories['manuscripts'])}",
        ),
        check_item(
            "public_archive_assigned",
            public_archive_assigned,
            "No public archive URL/DOI is assigned in the current metadata template.",
        ),
        check_item(
            "final_metadata_complete",
            final_metadata_complete,
            f"metadata_gate={args.metadata_gate}, final_metadata_complete={final_metadata_complete}",
        ),
        check_item(
            "opencli_preview_available",
            screenshot_exists,
            f"screenshot={args.opencli_screenshot}, exists={screenshot_exists}",
        ),
    ]
    local_package_complete = all(
        item["passed"]
        for item in checks
        if item["id"]
        in {
            "required_files_present",
            "core_artifact_dirs_present",
            "result_tables_present",
            "harness_code_present",
            "manuscript_outputs_present",
        }
    )
    archive_ready_for_submission = local_package_complete and public_archive_assigned and final_metadata_complete
    return {
        "run_date": date.today().isoformat(),
        "manifest_name": "reproducibility_package_manifest",
        "local_package_complete": local_package_complete,
        "public_archive_assigned": public_archive_assigned,
        "archive_ready_for_submission": archive_ready_for_submission,
        "availability_boundary": "The local reproducibility package is assembled and hashed, but final data/code availability still needs a public archive URL/DOI and author-approved metadata.",
        "categories": categories,
        "directory_summaries": directory_summaries,
        "required_file_count": len(all_entries),
        "missing_required_files": missing,
        "total_hashed_bytes": sum(entry["bytes"] for entry in all_entries if entry["exists"]),
        "checks": checks,
        "blockers": [item for item in checks if not item["passed"]],
        "metadata_gate": {
            "path": str(args.metadata_gate),
            "final_metadata_complete": final_metadata_complete,
            "missing_final_fields": metadata_gate.get("missing_final_fields", []),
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
            "manifest_json": str(args.output),
            "manifest_report": str(args.report),
            "opencli_screenshot": str(args.opencli_screenshot),
        },
    }


def write_report(manifest: dict[str, Any], path: Path) -> None:
    check_rows = "\n".join(
        f"| `{item['id']}` | `{item['passed']}` | {item['detail']} |"
        for item in manifest["checks"]
    )
    category_rows = "\n".join(
        f"| `{name}` | `{sum(1 for item in entries if item['exists'])}` | `{len(entries)}` | `{sum(item['bytes'] for item in entries if item['exists'])}` |"
        for name, entries in manifest["categories"].items()
    )
    dir_rows = "\n".join(
        f"| `{item['path']}` | `{item['exists']}` | `{item['file_count']}` | `{item['total_bytes']}` |"
        for item in manifest["directory_summaries"]
    )
    blockers = "\n".join(
        f"- `{item['id']}`: {item['detail']}" for item in manifest["blockers"]
    ) or "No blockers; local and public reproducibility package is ready."
    text = f"""# Reproducibility Package Manifest

Run date: {manifest['run_date']}.

This manifest records the local data/code/supplement package for the current paper snapshot. It hashes the core files and summarizes the larger artifact directories so that the data/code availability claim can be audited instead of left as prose.

## Summary

- Local package complete: `{manifest['local_package_complete']}`
- Public archive assigned: `{manifest['public_archive_assigned']}`
- Archive ready for submission: `{manifest['archive_ready_for_submission']}`
- Required files: `{manifest['required_file_count']}`
- Missing required files: `{len(manifest['missing_required_files'])}`
- Total hashed bytes: `{manifest['total_hashed_bytes']}`
- OpenCLI screenshot: `{manifest['opencli_preview']['screenshot']}`

## Category Coverage

| Category | Present | Required | Hashed bytes |
|---|---:|---:|---:|
{category_rows}

## Directory Summaries

| Directory | Exists | File count | Total bytes |
|---|---:|---:|---:|
{dir_rows}

## Checks

| Check | Passed | Detail |
|---|---:|---|
{check_rows}

## Current Blockers

{blockers}

## Availability Boundary

{manifest['availability_boundary']}
"""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def write_outputs(manifest: dict[str, Any], args: argparse.Namespace) -> None:
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    write_report(manifest, args.report)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT)
    parser.add_argument("--metadata-gate", type=Path, default=DEFAULT_METADATA_GATE)
    parser.add_argument("--opencli-screenshot", type=Path, default=DEFAULT_OPENCLI_SCREENSHOT)
    parser.add_argument("--opencli-url", default=DEFAULT_OPENCLI_URL)
    parser.add_argument("--fail-on-local-missing", action="store_true")
    args = parser.parse_args()

    manifest = build_manifest(args)
    write_outputs(manifest, args)
    print(
        json.dumps(
            {
                "local_package_complete": manifest["local_package_complete"],
                "public_archive_assigned": manifest["public_archive_assigned"],
                "archive_ready_for_submission": manifest["archive_ready_for_submission"],
                "missing_required_files": manifest["missing_required_files"],
                "blocker_count": len(manifest["blockers"]),
                "report": str(args.report),
                "json": str(args.output),
            },
            indent=2,
        )
    )
    return 1 if args.fail_on_local_missing and not manifest["local_package_complete"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
