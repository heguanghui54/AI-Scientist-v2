#!/usr/bin/env python3
"""Build a local reproducibility archive candidate for future public upload."""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import tarfile
from datetime import date
from pathlib import Path
from typing import Any


DEFAULT_OUTPUT_DIR = Path("artifacts/reproducibility_archive")
DEFAULT_REPORT = Path("paper/reproducibility_archive_candidate_report.md")
DEFAULT_MANIFEST = Path("paper/results/reproducibility_package_manifest.json")
DEFAULT_OPENCLI_SCREENSHOT = Path("artifacts/final_verification/opencli_reproducibility_archive_candidate.png")
DEFAULT_OPENCLI_URL = "http://127.0.0.1:8828/paper/reproducibility_archive_candidate_report.md"
ARCHIVE_NAME = "metroidvania_scientist_reproducibility_2026-06-18.tar.gz"


INCLUDE_PATHS = (
    "paper",
    "harness",
    "prompts",
    "configs",
    "unity_product/MetroidvaniaScientistUnity",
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
    "artifacts/final_verification",
)


EXCLUDE_PARTS = {
    "__pycache__",
    ".git",
    ".pytest_cache",
    "download_cache",
    "reproducibility_archive",
}

EXCLUDE_PATHS = {
    "paper/public_archive_deposition_launch_packet_report.md",
    "paper/public_archive_upload_packet_report.md",
    "paper/reproducibility_archive_candidate_report.md",
    "paper/results/source_venue_refresh_2026_06_18.json",
    "artifacts/final_verification/opencli_public_archive_upload_packet.png",
    "artifacts/final_verification/opencli_reproducibility_archive_candidate.png",
}


def read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def should_exclude(path: Path) -> bool:
    if path.as_posix() in EXCLUDE_PATHS:
        return True
    if any(part in EXCLUDE_PARTS for part in path.parts):
        return True
    name = path.name
    return name == ".DS_Store" or name.startswith("._") or name.endswith(".pyc")


def iter_files() -> list[Path]:
    files: list[Path] = []
    for root_text in INCLUDE_PATHS:
        root = Path(root_text)
        if not root.exists():
            continue
        if root.is_file():
            if not should_exclude(root):
                files.append(root)
            continue
        for path in root.rglob("*"):
            if path.is_file() and not should_exclude(path):
                files.append(path)
    return sorted(set(files), key=lambda path: path.as_posix())


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_tar_gz(files: list[Path], archive_path: Path) -> None:
    archive_path.parent.mkdir(parents=True, exist_ok=True)
    with archive_path.open("wb") as raw:
        with gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0) as gz:
            with tarfile.open(fileobj=gz, mode="w", format=tarfile.PAX_FORMAT) as tar:
                for path in files:
                    info = tar.gettarinfo(str(path), arcname=path.as_posix())
                    info.uid = 0
                    info.gid = 0
                    info.uname = ""
                    info.gname = ""
                    info.mtime = 0
                    with path.open("rb") as handle:
                        tar.addfile(info, handle)


def archive_file_list(files: list[Path]) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    for path in files:
        entries.append(
            {
                "path": path.as_posix(),
                "bytes": path.stat().st_size,
                "sha256": sha256_file(path),
            }
        )
    return entries


def write_report(summary: dict[str, Any], path: Path) -> None:
    category_rows = "\n".join(
        f"| `{name}` | `{count}` | `{bytes_}` |"
        for name, data in summary["category_summary"].items()
        for count, bytes_ in [(data["file_count"], data["total_bytes"])]
    )
    blocker_rows = "\n".join(f"- {item}" for item in summary["blockers"]) or "No blockers; archive candidate is ready for upload."
    text = f"""# Reproducibility Archive Candidate

Run date: {summary['run_date']}.

This report records a local compressed archive candidate for future public upload. It does not mint a DOI or upload the archive; it makes the upload payload concrete and checksum-verifiable.

## Summary

- Archive candidate built: `{summary['archive_built']}`
- Archive path: `{summary['archive_path']}`
- Archive bytes: `{summary['archive_bytes']}`
- Archive SHA256: `{summary['archive_sha256']}`
- File count: `{summary['file_count']}`
- Uncompressed bytes: `{summary['uncompressed_bytes']}`
- Local package complete: `{summary['local_package_complete']}`
- Public archive assigned: `{summary['public_archive_assigned']}`
- Upload ready except DOI/metadata: `{summary['upload_ready_except_public_doi']}`
- OpenCLI screenshot: `{summary['opencli_preview']['screenshot']}`

## Category Summary

| Included root | File count | Total bytes |
|---|---:|---:|
{category_rows}

## Exclusions

Excluded generated/cache paths: `__pycache__`, `.git`, `.pytest_cache`, `download_cache`, `reproducibility_archive`, `.DS_Store`, `._*`, and `*.pyc`.

Excluded self-referential report/index files: `paper/public_archive_deposition_launch_packet_report.md`, `paper/public_archive_upload_packet_report.md`, `paper/reproducibility_archive_candidate_report.md`, `paper/results/source_venue_refresh_2026_06_18.json`, `artifacts/final_verification/opencli_public_archive_upload_packet.png`, and `artifacts/final_verification/opencli_reproducibility_archive_candidate.png`.

## Current Blockers

{blocker_rows}

## Upload Boundary

The archive candidate is local. Final public data/code availability still requires choosing a public archive service, uploading this archive or an equivalent payload, assigning a URL/DOI, and updating the author-approved submission metadata.
"""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def build(args: argparse.Namespace) -> dict[str, Any]:
    package_manifest = read_json(args.package_manifest)
    files = iter_files()
    file_entries = archive_file_list(files)
    archive_path = args.output_dir / ARCHIVE_NAME
    if args.build_archive:
        write_tar_gz(files, archive_path)
    archive_exists = archive_path.exists()
    archive_sha = sha256_file(archive_path) if archive_exists else None
    category_summary: dict[str, dict[str, int]] = {}
    for root_text in INCLUDE_PATHS:
        root = Path(root_text)
        selected = [entry for entry in file_entries if entry["path"] == root_text or entry["path"].startswith(root_text.rstrip("/") + "/")]
        category_summary[root_text] = {
            "file_count": len(selected),
            "total_bytes": sum(int(entry["bytes"]) for entry in selected),
        }
    local_package_complete = bool(package_manifest.get("local_package_complete"))
    public_archive_assigned = bool(package_manifest.get("public_archive_assigned"))
    screenshot_exists = args.opencli_screenshot.exists()
    blockers = []
    if not archive_exists:
        blockers.append("archive_candidate_not_built")
    if not local_package_complete:
        blockers.append("local_reproducibility_package_not_complete")
    if not public_archive_assigned:
        blockers.append("public_archive_url_or_doi_not_assigned")
    if not screenshot_exists:
        blockers.append("opencli_preview_missing")
    summary = {
        "run_date": date.today().isoformat(),
        "archive_built": archive_exists,
        "archive_path": str(archive_path),
        "archive_bytes": archive_path.stat().st_size if archive_exists else 0,
        "archive_sha256": archive_sha,
        "file_count": len(file_entries),
        "uncompressed_bytes": sum(int(entry["bytes"]) for entry in file_entries),
        "file_list_path": str(args.output_dir / "archive_file_manifest.json"),
        "included_roots": list(INCLUDE_PATHS),
        "excluded_patterns": sorted(EXCLUDE_PARTS | {".DS_Store", "._*", "*.pyc"}),
        "excluded_self_reference_paths": sorted(EXCLUDE_PATHS),
        "category_summary": category_summary,
        "local_package_complete": local_package_complete,
        "public_archive_assigned": public_archive_assigned,
        "upload_ready_except_public_doi": archive_exists and local_package_complete,
        "archive_ready_for_submission": archive_exists and local_package_complete and public_archive_assigned,
        "blockers": blockers,
        "opencli_preview": {
            "served_url": args.opencli_url,
            "content_selector": "pre",
            "screenshot": str(args.opencli_screenshot),
            "screenshot_exists": screenshot_exists,
            "screenshot_bytes": args.opencli_screenshot.stat().st_size if screenshot_exists else 0,
            "http_status": 200 if screenshot_exists else None,
        },
        "outputs": {
            "summary_json": str(args.output_dir / "archive_candidate_summary.json"),
            "file_manifest_json": str(args.output_dir / "archive_file_manifest.json"),
            "report": str(args.report),
            "archive": str(archive_path),
        },
    }
    args.output_dir.mkdir(parents=True, exist_ok=True)
    (args.output_dir / "archive_file_manifest.json").write_text(
        json.dumps({"files": file_entries}, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    (args.output_dir / "archive_candidate_summary.json").write_text(
        json.dumps(summary, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    write_report(summary, args.report)
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT)
    parser.add_argument("--package-manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--opencli-screenshot", type=Path, default=DEFAULT_OPENCLI_SCREENSHOT)
    parser.add_argument("--opencli-url", default=DEFAULT_OPENCLI_URL)
    parser.add_argument("--build-archive", action="store_true")
    parser.add_argument("--fail-on-missing-archive", action="store_true")
    args = parser.parse_args()

    summary = build(args)
    print(
        json.dumps(
            {
                "archive_built": summary["archive_built"],
                "archive_path": summary["archive_path"],
                "archive_bytes": summary["archive_bytes"],
                "file_count": summary["file_count"],
                "upload_ready_except_public_doi": summary["upload_ready_except_public_doi"],
                "archive_ready_for_submission": summary["archive_ready_for_submission"],
                "blockers": summary["blockers"],
                "report": str(args.report),
            },
            indent=2,
        )
    )
    return 1 if args.fail_on_missing_archive and not summary["archive_built"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
