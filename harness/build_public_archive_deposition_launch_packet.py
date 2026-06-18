#!/usr/bin/env python3
"""Build a safe launch packet for depositing the archive candidate.

The packet is a no-secret handoff for the public-archive blocker. It prepares
Zenodo-compatible metadata, a dry-run/default deposition client, and an upload
checklist, but it does not upload files, publish records, mint a DOI, or make
the paper submission-ready.
"""

from __future__ import annotations

import argparse
import json
import textwrap
from datetime import date
from pathlib import Path
from typing import Any


DEFAULT_ARCHIVE_SUMMARY = Path("artifacts/reproducibility_archive/archive_candidate_summary.json")
DEFAULT_UPLOAD_METADATA = Path("artifacts/reproducibility_archive/upload_packet/public_archive_metadata_draft.json")
DEFAULT_UPLOAD_SUMMARY = Path("artifacts/reproducibility_archive/upload_packet/upload_packet_summary.json")
DEFAULT_METADATA_GATE = Path("paper/results/submission_metadata_completion_gate.json")
DEFAULT_CLOSURE = Path("paper/results/submission_evidence_closure.json")
DEFAULT_OUTPUT_DIR = Path("artifacts/reproducibility_archive/deposition_launch_packet")
DEFAULT_REPORT = Path("paper/public_archive_deposition_launch_packet_report.md")

ZENODO_DEVELOPERS_URL = "https://developers.zenodo.org/"
ZENODO_API_BASE = "https://zenodo.org/api"
ZENODO_SANDBOX_API_BASE = "https://sandbox.zenodo.org/api"
ARCHIVE_NAME = "metroidvania_scientist_reproducibility_2026-06-18.tar.gz"


CLIENT_SOURCE = r'''#!/usr/bin/env python3
"""Dry-run-first Zenodo deposition client for the archive candidate.

Default behavior is a local dry run. To create a draft deposition, set a token
environment variable and pass --execute. Publishing is a separate explicit
action requiring --publish --confirm-publish PUBLISH.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
from typing import Any
from urllib import error, request


PLACEHOLDER_MARKERS = ("TBD", "pending", "To be filled", "author confirmation")


def read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def find_placeholders(value: Any, prefix: str = "") -> list[str]:
    hits: list[str] = []
    if isinstance(value, dict):
        for key, nested in value.items():
            hits.extend(find_placeholders(nested, f"{prefix}.{key}" if prefix else str(key)))
    elif isinstance(value, list):
        for idx, nested in enumerate(value):
            hits.extend(find_placeholders(nested, f"{prefix}[{idx}]"))
    elif isinstance(value, str):
        if any(marker.lower() in value.lower() for marker in PLACEHOLDER_MARKERS):
            hits.append(prefix or "<root>")
    return hits


def http_json(method: str, url: str, token: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    req = request.Request(url, data=data, headers=headers, method=method)
    try:
        with request.urlopen(req, timeout=120) as response:
            body = response.read().decode("utf-8")
            return json.loads(body) if body else {}
    except error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"{method} {url} failed with HTTP {exc.code}: {body[:1000]}") from exc


def http_upload_file(url: str, token: str, path: Path) -> dict[str, Any]:
    headers = {"Authorization": f"Bearer {token}"}
    req = request.Request(url, data=path.read_bytes(), headers=headers, method="PUT")
    try:
        with request.urlopen(req, timeout=900) as response:
            body = response.read().decode("utf-8")
            return json.loads(body) if body else {}
    except error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"PUT {url} failed with HTTP {exc.code}: {body[:1000]}") from exc


def build_plan(args: argparse.Namespace) -> dict[str, Any]:
    metadata_payload = read_json(args.metadata)
    metadata = metadata_payload.get("metadata", metadata_payload)
    archive = args.archive
    archive_exists = archive.exists()
    archive_sha256 = sha256_file(archive) if archive_exists else None
    placeholders = find_placeholders(metadata)
    token_present = bool(os.environ.get(args.token_env))
    filename = args.filename or archive.name
    return {
        "mode": "execute" if args.execute else "dry_run",
        "api_base": args.api_base.rstrip("/"),
        "sandbox_default": "sandbox.zenodo.org" in args.api_base,
        "archive": str(archive),
        "archive_exists": archive_exists,
        "archive_bytes": archive.stat().st_size if archive_exists else 0,
        "archive_sha256": archive_sha256,
        "filename": filename,
        "metadata": metadata,
        "metadata_placeholder_fields": placeholders,
        "metadata_ready_for_api": not placeholders,
        "token_env": args.token_env,
        "token_present": token_present,
        "will_publish": bool(args.publish and args.confirm_publish == "PUBLISH"),
        "requests": [
            {"step": "create_draft_deposition", "method": "POST", "url": f"{args.api_base.rstrip('/')}/deposit/depositions"},
            {"step": "upload_archive_to_bucket", "method": "PUT", "url": "<deposition.links.bucket>/" + filename},
            {"step": "update_metadata", "method": "PUT", "url": f"{args.api_base.rstrip('/')}/deposit/depositions/<deposition.id>"},
            {"step": "publish", "method": "POST", "url": "<deposition.links.publish>", "enabled": bool(args.publish)},
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--metadata", type=Path, required=True)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--api-base", default="https://sandbox.zenodo.org/api")
    parser.add_argument("--token-env", default="ZENODO_TOKEN")
    parser.add_argument("--filename")
    parser.add_argument("--output", type=Path, default=Path("zenodo_deposition_result.json"))
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--allow-placeholder-metadata", action="store_true")
    parser.add_argument("--publish", action="store_true")
    parser.add_argument("--confirm-publish", default="")
    args = parser.parse_args()

    plan = build_plan(args)
    if not args.execute:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(plan, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        print(json.dumps({"dry_run": True, "output": str(args.output), "metadata_ready_for_api": plan["metadata_ready_for_api"]}, indent=2))
        return 0

    if not plan["archive_exists"]:
        raise SystemExit("Archive file is missing.")
    if plan["metadata_placeholder_fields"] and not args.allow_placeholder_metadata:
        raise SystemExit("Metadata contains placeholders; fill author/license fields or pass --allow-placeholder-metadata for sandbox-only testing.")
    token = os.environ.get(args.token_env)
    if not token:
        raise SystemExit(f"Missing token environment variable: {args.token_env}")
    if args.publish and args.confirm_publish != "PUBLISH":
        raise SystemExit("Publishing requires --confirm-publish PUBLISH.")

    api_base = args.api_base.rstrip("/")
    metadata_payload = read_json(args.metadata)
    metadata = metadata_payload.get("metadata", metadata_payload)
    filename = args.filename or args.archive.name
    result: dict[str, Any] = {"plan": plan, "responses": {}}
    deposition = http_json("POST", f"{api_base}/deposit/depositions", token, {})
    result["responses"]["create_draft_deposition"] = deposition
    bucket = deposition.get("links", {}).get("bucket")
    if not bucket:
        raise SystemExit("Zenodo response did not include links.bucket; refusing upload.")
    result["responses"]["upload_archive_to_bucket"] = http_upload_file(f"{bucket.rstrip('/')}/{filename}", token, args.archive)
    deposition_id = deposition.get("id")
    if deposition_id is None:
        raise SystemExit("Zenodo response did not include id; refusing metadata update.")
    result["responses"]["update_metadata"] = http_json("PUT", f"{api_base}/deposit/depositions/{deposition_id}", token, {"metadata": metadata})
    if args.publish:
        publish_url = deposition.get("links", {}).get("publish")
        if not publish_url:
            raise SystemExit("Zenodo response did not include links.publish; refusing publish.")
        result["responses"]["publish"] = http_json("POST", publish_url, token, None)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"dry_run": False, "output": str(args.output), "published": bool(args.publish)}, indent=2))
    return 0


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


def has_placeholder(value: Any) -> bool:
    if isinstance(value, dict):
        return any(has_placeholder(item) for item in value.values())
    if isinstance(value, list):
        return any(has_placeholder(item) for item in value)
    if isinstance(value, str):
        lowered = value.lower()
        return any(marker in lowered for marker in ("tbd", "pending", "to be filled", "author confirmation"))
    return False


def build_zenodo_payload(metadata_draft: dict[str, Any]) -> dict[str, Any]:
    metadata = {
        "upload_type": metadata_draft.get("upload_type", "dataset"),
        "publication_date": date.today().isoformat(),
        "title": metadata_draft.get("title", ""),
        "creators": metadata_draft.get("creators", []),
        "description": metadata_draft.get("description", ""),
        "access_right": "open",
        "license": metadata_draft.get("license", "TBD-author-confirmation-required"),
        "keywords": metadata_draft.get("keywords", []),
        "notes": metadata_draft.get("notes", ""),
        "related_identifiers": metadata_draft.get("related_identifiers", []),
    }
    return {
        "metadata": metadata,
        "_status": {
            "metadata_ready_for_api": not has_placeholder(metadata),
            "placeholder_metadata_present": has_placeholder(metadata),
            "source": "artifacts/reproducibility_archive/upload_packet/public_archive_metadata_draft.json",
            "zenodo_developers_url": ZENODO_DEVELOPERS_URL,
        },
    }


def checksum_script(archive_path: str, expected_sha: str, expected_bytes: int) -> str:
    return f"""#!/usr/bin/env bash
set -euo pipefail

ARCHIVE={archive_path!r}
EXPECTED_SHA256={expected_sha!r}
EXPECTED_BYTES={str(expected_bytes)!r}

actual_bytes=$(wc -c < "$ARCHIVE" | tr -d ' ')
actual_sha=$(shasum -a 256 "$ARCHIVE" | awk '{{print $1}}')

if [[ "$actual_bytes" != "$EXPECTED_BYTES" ]]; then
  echo "byte-count mismatch: expected $EXPECTED_BYTES got $actual_bytes" >&2
  exit 1
fi

if [[ "$actual_sha" != "$EXPECTED_SHA256" ]]; then
  echo "sha256 mismatch: expected $EXPECTED_SHA256 got $actual_sha" >&2
  exit 1
fi

echo "archive checksum ok: $ARCHIVE"
"""


def readme(summary: dict[str, Any]) -> str:
    return f"""# Public Archive Deposition Launch Packet

Run date: {summary['run_date']}.

This packet turns the local archive candidate into an executable deposition
handoff. It does not upload the archive, mint a DOI, or publish a record.

## Current State

- Archive file exists: `{summary['archive_file_exists']}`
- Upload packet ready: `{summary['upload_packet_ready']}`
- Metadata ready for API execution: `{summary['metadata_ready_for_api']}`
- Token present: `{summary['token_present_at_build_time']}`
- Default API target: `{summary['default_api_base']}`
- Public archive assigned: `{summary['public_archive_assigned']}`
- Paper claim allowed: `{summary['paper_claim_allowed']}`

## Files

- `zenodo_metadata_payload_template.json`
- `zenodo_deposition_client.py`
- `zenodo_dry_run_plan.json`
- `checksum_verification.sh`
- `deposition_runbook.md`
- `packet_summary.json`

## Boundary

Use the sandbox endpoint first. Do not publish a production record until author
metadata, license, anonymity constraints, and final data/code wording are
confirmed.
"""


def runbook(summary: dict[str, Any]) -> str:
    archive = summary["archive_path"]
    metadata = summary["outputs"]["zenodo_metadata_payload"]
    client = summary["outputs"]["zenodo_client"]
    dry_run = summary["outputs"]["dry_run_plan"]
    return f"""# Zenodo Deposition Runbook

Run date: {summary['run_date']}.

This runbook follows the official Zenodo REST workflow: create a draft
deposition, upload the archive to the draft bucket, update metadata, and only
publish through a separate explicit action.

Official API reference checked: {ZENODO_DEVELOPERS_URL}

## 1. Verify Archive

```bash
bash {summary['outputs']['checksum_script']}
```

## 2. Dry Run

```bash
python3 {client} \\
  --metadata {metadata} \\
  --archive {archive} \\
  --output {dry_run}
```

## 3. Sandbox Draft Upload

Fill author/license placeholders first, then set a sandbox token:

```bash
export ZENODO_TOKEN=...  # do not store this in the repo
python3 {client} \\
  --metadata {metadata} \\
  --archive {archive} \\
  --api-base {ZENODO_SANDBOX_API_BASE} \\
  --output artifacts/reproducibility_archive/deposition_launch_packet/sandbox_deposition_result.json \\
  --execute
```

## 4. Production Draft Upload

Only after the sandbox upload is inspected:

```bash
export ZENODO_TOKEN=...  # production Zenodo token
python3 {client} \\
  --metadata {metadata} \\
  --archive {archive} \\
  --api-base {ZENODO_API_BASE} \\
  --output artifacts/reproducibility_archive/deposition_launch_packet/production_deposition_result.json \\
  --execute
```

## 5. Publish Boundary

Publishing is intentionally not part of the default command. If a final
production record should be published, use `--publish --confirm-publish PUBLISH`
only after author metadata, license, anonymity, and venue constraints are
approved.
"""


def write_report(summary: dict[str, Any], path: Path) -> None:
    blocker_rows = "\n".join(f"- {item}" for item in summary["blockers"]) or "No blockers recorded."
    text = f"""# Public Archive Deposition Launch Packet Report

Run date: {summary['run_date']}.

This report records a no-secret Zenodo deposition launch packet for the local
archive candidate. It is a handoff for creating a draft deposition; it does not
upload files, publish a record, mint a DOI, or close the public archive gate.

## Summary

- Packet directory: `{summary['output_dir']}`
- Archive file exists: `{summary['archive_file_exists']}`
- Upload packet ready: `{summary['upload_packet_ready']}`
- Metadata ready for API execution: `{summary['metadata_ready_for_api']}`
- Sandbox is default: `{summary['sandbox_default']}`
- Dry run is default: `{summary['dry_run_default']}`
- Publish is default: `{summary['publish_default']}`
- Public archive assigned: `{summary['public_archive_assigned']}`
- Paper claim allowed: `{summary['paper_claim_allowed']}`

## Packet Files

- Zenodo metadata payload: `{summary['outputs']['zenodo_metadata_payload']}`
- Zenodo client: `{summary['outputs']['zenodo_client']}`
- Dry-run plan: `{summary['outputs']['dry_run_plan']}`
- Checksum script: `{summary['outputs']['checksum_script']}`
- Runbook: `{summary['outputs']['runbook']}`
- Summary JSON: `{summary['outputs']['summary_json']}`

## Current Blockers

{blocker_rows}

## Boundary

The packet makes the deposition workflow executable after metadata/token
completion. It is not a public archive URL/DOI and must not be cited as one.
"""
    write_text(path, text)


def build(args: argparse.Namespace) -> dict[str, Any]:
    archive = read_json(args.archive_summary)
    metadata_draft = read_json(args.upload_metadata)
    upload_summary = read_json(args.upload_summary)
    metadata_gate = read_json(args.metadata_gate)
    closure = read_json(args.closure)
    archive_path = Path(archive.get("archive_path", ""))
    zenodo_payload = build_zenodo_payload(metadata_draft)
    token_present = False
    output_dir = args.output_dir
    output_dir.mkdir(parents=True, exist_ok=True)

    payload_path = output_dir / "zenodo_metadata_payload_template.json"
    client_path = output_dir / "zenodo_deposition_client.py"
    dry_run_path = output_dir / "zenodo_dry_run_plan.json"
    checksum_path = output_dir / "checksum_verification.sh"
    runbook_path = output_dir / "deposition_runbook.md"
    summary_path = output_dir / "packet_summary.json"

    dry_run_plan = {
        "mode": "dry_run",
        "api_base": ZENODO_SANDBOX_API_BASE,
        "official_docs": ZENODO_DEVELOPERS_URL,
        "requests": [
            {"step": "create_draft_deposition", "method": "POST", "url": f"{ZENODO_SANDBOX_API_BASE}/deposit/depositions"},
            {"step": "upload_archive_to_bucket", "method": "PUT", "url": "<deposition.links.bucket>/" + ARCHIVE_NAME},
            {"step": "update_metadata", "method": "PUT", "url": f"{ZENODO_SANDBOX_API_BASE}/deposit/depositions/<deposition.id>"},
            {"step": "publish", "method": "POST", "url": "<deposition.links.publish>", "enabled_by_default": False},
        ],
        "archive": {
            "path": archive.get("archive_path"),
            "bytes": archive.get("archive_bytes"),
            "sha256": archive.get("archive_sha256"),
            "file_count": archive.get("file_count"),
        },
        "metadata_ready_for_api": zenodo_payload["_status"]["metadata_ready_for_api"],
        "execution_requires": [
            "ZENODO_TOKEN environment variable",
            "author-confirmed creators",
            "author-confirmed license",
            "author-confirmed data/code availability wording",
            "explicit --execute flag",
        ],
    }

    blockers = []
    if not archive.get("archive_built") or not archive_path.exists():
        blockers.append("archive_candidate_missing")
    if not upload_summary.get("packet_ready_for_upload_step"):
        blockers.append("upload_packet_not_ready")
    if not zenodo_payload["_status"]["metadata_ready_for_api"]:
        blockers.append("author_confirmed_metadata_or_license_missing")
    if not metadata_gate.get("final_metadata_complete"):
        blockers.append("submission_metadata_incomplete")
    if not token_present:
        blockers.append("zenodo_token_not_present_at_build_time")
    if not archive.get("public_archive_assigned"):
        blockers.append("public_archive_url_or_doi_not_assigned")

    summary = {
        "run_date": date.today().isoformat(),
        "packet_name": "public_archive_deposition_launch_packet",
        "output_dir": str(output_dir),
        "official_docs": {
            "zenodo_developers": ZENODO_DEVELOPERS_URL,
            "api_base": ZENODO_API_BASE,
            "sandbox_api_base": ZENODO_SANDBOX_API_BASE,
        },
        "archive_path": archive.get("archive_path"),
        "archive_file_exists": archive_path.exists(),
        "archive_bytes": archive.get("archive_bytes"),
        "archive_sha256": archive.get("archive_sha256"),
        "archive_file_count": archive.get("file_count"),
        "upload_packet_ready": bool(upload_summary.get("packet_ready_for_upload_step")),
        "metadata_ready_for_api": bool(zenodo_payload["_status"]["metadata_ready_for_api"]),
        "token_present_at_build_time": token_present,
        "default_api_base": ZENODO_SANDBOX_API_BASE,
        "sandbox_default": True,
        "dry_run_default": True,
        "publish_default": False,
        "packet_ready_after_token_and_metadata": bool(
            archive.get("archive_built")
            and archive_path.exists()
            and upload_summary.get("packet_ready_for_upload_step")
        ),
        "public_archive_assigned": bool(archive.get("public_archive_assigned")),
        "submission_ready": bool(closure.get("submission_ready")),
        "paper_claim_allowed": False,
        "blockers": blockers,
        "self_reference_boundary": "The deposition launch packet and report are excluded from the tarball because they record the tarball checksum and upload actions.",
        "outputs": {
            "zenodo_metadata_payload": str(payload_path),
            "zenodo_client": str(client_path),
            "dry_run_plan": str(dry_run_path),
            "checksum_script": str(checksum_path),
            "runbook": str(runbook_path),
            "readme": str(output_dir / "README.md"),
            "summary_json": str(summary_path),
            "report": str(args.report),
        },
    }

    write_text(payload_path, json.dumps(zenodo_payload, indent=2, sort_keys=True) + "\n")
    write_text(client_path, CLIENT_SOURCE)
    client_path.chmod(0o755)
    write_text(dry_run_path, json.dumps(dry_run_plan, indent=2, sort_keys=True) + "\n")
    write_text(
        checksum_path,
        checksum_script(
            str(archive_path),
            str(archive.get("archive_sha256")),
            int(archive.get("archive_bytes") or 0),
        ),
    )
    checksum_path.chmod(0o755)
    write_text(output_dir / "README.md", readme(summary))
    write_text(runbook_path, runbook(summary))
    write_text(summary_path, json.dumps(summary, indent=2, sort_keys=True) + "\n")
    write_report(summary, args.report)
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive-summary", type=Path, default=DEFAULT_ARCHIVE_SUMMARY)
    parser.add_argument("--upload-metadata", type=Path, default=DEFAULT_UPLOAD_METADATA)
    parser.add_argument("--upload-summary", type=Path, default=DEFAULT_UPLOAD_SUMMARY)
    parser.add_argument("--metadata-gate", type=Path, default=DEFAULT_METADATA_GATE)
    parser.add_argument("--closure", type=Path, default=DEFAULT_CLOSURE)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT)
    parser.add_argument("--fail-if-not-ready-after-token-and-metadata", action="store_true")
    args = parser.parse_args()
    summary = build(args)
    print(
        json.dumps(
            {
                "packet_ready_after_token_and_metadata": summary["packet_ready_after_token_and_metadata"],
                "metadata_ready_for_api": summary["metadata_ready_for_api"],
                "public_archive_assigned": summary["public_archive_assigned"],
                "paper_claim_allowed": summary["paper_claim_allowed"],
                "blockers": summary["blockers"],
                "report": summary["outputs"]["report"],
                "summary_json": summary["outputs"]["summary_json"],
            },
            indent=2,
        )
    )
    return (
        1
        if args.fail_if_not_ready_after_token_and_metadata
        and not summary["packet_ready_after_token_and_metadata"]
        else 0
    )


if __name__ == "__main__":
    raise SystemExit(main())
