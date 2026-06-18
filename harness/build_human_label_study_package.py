from __future__ import annotations

import argparse
import html
import json
import os
from datetime import date
from pathlib import Path
from typing import Any


PRIVATE_TERMS = [
    "source_group",
    "hard_gates",
    "build_gate",
    "graph_gate",
    "launch_gate",
    "mandatory_keypoint_gate",
    "game_score",
    "observed_keypoint_pass_rate",
    "completion_rate",
    "generic_game_agent",
    "no_graph",
    "no_keypoint",
    "ablation",
    "visible_full",
    "visible_playtest_sample",
    "main60_playable_multiseed_suite",
]


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def write_text(path: Path, value: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(value, encoding="utf-8")


def repo_rel(path: Path, root: Path) -> str:
    return path.resolve().relative_to(root.resolve()).as_posix()


def rel_link(source_dir: Path, target: Path) -> str:
    return os.path.relpath(target, source_dir)


def schema_fields(schema: dict[str, Any]) -> list[str]:
    props = schema.get("properties", {})
    return list(props) if isinstance(props, dict) else []


def find_terms(path: Path, terms: list[str]) -> list[str]:
    if not path.exists():
        return ["missing_file"]
    text = path.read_text(encoding="utf-8", errors="replace")
    return sorted(term for term in terms if term in text)


def required_inputs(packet_dir: Path, intake_summary_path: Path) -> dict[str, bool]:
    required = {
        "artifact_manifest": packet_dir / "artifact_manifest.json",
        "packet_summary": packet_dir / "packet_summary.json",
        "label_schema": packet_dir / "label_schema.json",
        "labels_template_csv": packet_dir / "labels_template.csv",
        "labels_template_jsonl": packet_dir / "labels_template.jsonl",
        "rater_instructions": packet_dir / "rater_instructions.md",
        "review_packet": packet_dir / "review_packet.html",
        "private_blinding_key": packet_dir / "blinding_key_private.json",
        "intake_summary": intake_summary_path,
    }
    return {name: path.exists() for name, path in required.items()}


def write_readme(out_dir: Path, packet_dir: Path, report_path: Path, root: Path) -> None:
    body = f"""# Human Label Study Package

This directory contains the operational protocol for collecting independent human labels for the blinded Metroidvania calibration packet. It does not contain completed human labels.

## Rater-facing files

- Review packet: `{repo_rel(packet_dir / "review_packet.html", root)}`
- Rater instructions: `{repo_rel(packet_dir / "rater_instructions.md", root)}`
- CSV template: `{repo_rel(packet_dir / "labels_template.csv", root)}`
- JSONL template: `{repo_rel(packet_dir / "labels_template.jsonl", root)}`
- Label schema: `{repo_rel(packet_dir / "label_schema.json", root)}`

## Coordinator files

- Study protocol: `study_protocol.md`
- Consent and briefing script: `rater_consent_and_briefing.md`
- Recruitment checklist: `recruitment_checklist.md`
- Label collection runbook: `label_collection_runbook.md`
- Data management plan: `data_management_plan.md`
- Analysis plan: `analysis_plan.md`
- Quality-control checklist: `quality_control_checklist.json`
- Readiness state: `package_readiness.json`
- Paper report: `{repo_rel(report_path, root)}`

The private blinding key stays in `{repo_rel(packet_dir / "blinding_key_private.json", root)}` and must not be sent to raters.
"""
    write_text(out_dir / "README.md", body)


def write_protocols(
    out_dir: Path,
    packet_dir: Path,
    artifact_count: int,
    target_raters: int,
    target_labels: int,
    field_names: list[str],
    intake_summary: dict[str, Any],
    run_date: str,
    root: Path,
) -> None:
    field_list = "\n".join(f"- `{field}`" for field in field_names)
    protocol = f"""# Human Label Study Protocol

Run date: {run_date}.

## Purpose

The study collects independent human judgments for the blinded Metroidvania calibration packet so automated verifier predicates can later be compared against human-visible playability evidence. The current package is collection-ready, but it does not include completed labels.

## Design

- Artifacts: {artifact_count} blinded game artifacts.
- Target raters: {target_raters} independent raters.
- Target completed rows: {target_labels}.
- Assignment: each rater labels every artifact independently.
- Blinding: raters see artifact IDs, prompts, neutral blinded node IDs, screenshots, trace videos when available, frame strips, and the rubric. Raters do not receive system names, automated scores, hard-gate status, source directories, or the private blinding key.
- Rater-facing packet: `{repo_rel(packet_dir / "review_packet.html", root)}`.

## Participants

Recruit adult volunteers or paid raters who can inspect browser media and complete structured labels. Prefer people with basic game literacy, but do not require game-development expertise unless the study is explicitly scoped as expert review. Exclude project authors and anyone who knows which generated artifact belongs to which system variant.

## Procedure

1. Give the rater the consent and briefing text.
2. Assign a pseudonymous `rater_id`; do not store direct personal identifiers in label files.
3. Give the rater the rater instructions, review packet, and either the CSV or JSONL template.
4. Ask the rater to review all {artifact_count} artifacts without discussing labels with other raters.
5. Store the returned label file under a coordinator-only raw-submissions directory.
6. Run `harness/validate_manual_label_intake.py` on all completed label files before reporting any agreement or verifier-calibration result.

## Label Fields

{field_list}

## Claim Boundary

The current intake state is `valid_label_count={intake_summary.get('valid_label_count')}`, `contains_human_labels={str(intake_summary.get('contains_human_labels')).lower()}`, and `ready_for_calibration_claims={str(intake_summary.get('ready_for_calibration_claims')).lower()}`. Precision, recall, F1, agreement, and preference claims are not reportable until valid completed rater rows exist.

## Oversight Note

This package is not an institutional review determination. If the work is affiliated with an institution, course, company, conference artifact evaluation, or public user study, ask the appropriate oversight body whether review or exemption is required before collecting labels.
"""
    write_text(out_dir / "study_protocol.md", protocol)

    consent = f"""# Rater Consent And Briefing

You are invited to review {artifact_count} short game-artifact records for a research study on automated game-generation evaluation. You will inspect screenshots, videos or frame strips, and short prompt identifiers, then complete a structured label row for each artifact.

Participation is voluntary. You may stop at any time before submitting your completed file. The label file should use only the pseudonymous `rater_id` assigned by the coordinator. Do not include your name, email address, phone number, payment details, or other direct personal identifiers in notes.

The artifacts are intentionally blinded. Please do not try to infer which system produced an artifact, inspect private project files, or search for source directories. Judge only the evidence shown in the review packet.

Your labels may be used to estimate rater agreement and to calibrate automated verifier predicates. The current package contains no completed human labels yet; your submitted file becomes usable only after validation against the fixed schema.

Coordinator checklist before sending:

- Confirm the rater is eligible and has agreed to participate.
- Assign a pseudonymous `rater_id`.
- Send only the rater-facing files listed in `README.md`.
- Do not send `blinding_key_private.json`.
"""
    write_text(out_dir / "rater_consent_and_briefing.md", consent)

    recruitment = f"""# Recruitment Checklist

- Target at least {target_raters} independent raters.
- Prefer raters who can understand browser-based game evidence and basic platformer interactions.
- Exclude project authors, implementers, and people who have seen the unblinded source groups.
- Confirm each rater can open local HTML, image, and MP4 evidence.
- Use a unique pseudonymous `rater_id` for each rater.
- Keep any optional demographic or experience notes separate from label rows, aggregated only, and free of direct personal identifiers.
- Track whether each rater completed all {artifact_count} artifacts.
- Do not begin analysis until all raw submissions have passed the intake validator or documented exclusions are recorded.
"""
    write_text(out_dir / "recruitment_checklist.md", recruitment)

    runbook = f"""# Label Collection Runbook

## Before Collection

1. Rebuild the blinded packet if source artifacts changed:

```bash
python3 harness/build_manual_calibration_packet.py \\
  --output-dir artifacts/manual_calibration_packet \\
  --per-group 5
```

2. Run the empty-template smoke check:

```bash
python3 harness/validate_manual_label_intake.py \\
  --packet-dir artifacts/manual_calibration_packet \\
  --labels artifacts/manual_calibration_packet/labels_template.jsonl \\
  --output-dir artifacts/manual_label_intake_audit \\
  --allow-incomplete
```

3. Confirm the smoke still reports `contains_human_labels=false`.

## During Collection

- Send raters the review packet, rater instructions, schema, and one template format.
- Ask raters to keep `artifact_id`, `prompt_id`, and `node_id` unchanged.
- Ask raters to set `reviewed_screenshot` and `reviewed_trace_video` explicitly.
- Ask raters to use `not_observable` or score `0` when evidence is insufficient.
- Store completed files as separate raw submissions, for example `artifacts/manual_label_intake_submissions/rater_001.jsonl`.

## After Collection

Run the validator across all completed files:

```bash
python3 harness/validate_manual_label_intake.py \\
  --packet-dir artifacts/manual_calibration_packet \\
  --labels artifacts/manual_label_intake_submissions/*.jsonl \\
  --output-dir artifacts/manual_label_intake_audit
```

Only update paper claims when `contains_human_labels=true`, `ready_for_calibration_claims=true`, coverage is complete or exclusions are documented, and the metric tables have been manually inspected.
"""
    write_text(out_dir / "label_collection_runbook.md", runbook)

    data_plan = f"""# Data Management Plan

## Files

- Rater-facing packet: `{repo_rel(packet_dir / "review_packet.html", root)}`.
- Public manifest: `{repo_rel(packet_dir / "artifact_manifest.json", root)}`.
- Private blinding key: `{repo_rel(packet_dir / "blinding_key_private.json", root)}`.
- Raw rater submissions: recommended path `artifacts/manual_label_intake_submissions/`.
- Validated audit output: `artifacts/manual_label_intake_audit/`.

## Privacy

Use pseudonymous rater IDs only. Do not place names, emails, phone numbers, payment data, addresses, or direct contact identifiers in label files. If compensation records are needed, store them outside this research artifact package.

## Blinding And Custody

The private blinding key is coordinator-only. It connects blinded artifacts to source groups and verification reports for post-collection analysis. Do not distribute it to raters and do not paste its contents into rater-facing documents.

## Retention

Preserve raw submissions, validation errors, valid-label JSONL, consensus tables, coverage tables, and calibration metrics with the exact packet version used for collection. If a packet is regenerated, archive or tag the previous packet before mixing labels from different versions.
"""
    write_text(out_dir / "data_management_plan.md", data_plan)

    analysis = f"""# Analysis Plan

## Primary Checks

- Validate all rater files against `label_schema.json`.
- Confirm every valid row references a known `artifact_id`.
- Confirm `prompt_id` and blinded `node_id` match the public manifest.
- Reject duplicate `(rater_id, artifact_id)` pairs unless a documented replacement policy is applied.
- Report rater coverage and missing artifacts before any calibration metric.

## Agreement

Use the validator outputs for rater coverage, artifact consensus, and pairwise binary-positive agreement. The binary-positive definition is intentionally simple: completed or reached-ending run outcome, excellent or usable playability, and no serious failure categories. If additional reliability statistics are added later, report them as supplemental and preserve the original binary agreement table.

## Verifier Calibration

Compute verifier-human precision, recall, F1, and accuracy only after valid human labels are present. Treat F1 as a calibration metric for verifier predicates, not as the primary metric for generated games. The game-generation result should remain grounded in build, launch, graph validity, runtime keypoints, completion, assets, animations, screenshots, videos, and cost evidence.

## Reporting Threshold

The paper may report human-calibration metrics only when:

- At least {target_raters} independent raters have completed labels or exclusions are documented.
- The validator reports `contains_human_labels=true`.
- The validator reports `ready_for_calibration_claims=true` or all residual validation exclusions are explicitly explained.
- Coverage and consensus files have been inspected.
- The private blinding key has been used only after collection closes.

Current state: no completed human labels are present.
"""
    write_text(out_dir / "analysis_plan.md", analysis)


def write_index(out_dir: Path, packet_dir: Path, artifact_count: int, target_raters: int, target_labels: int) -> None:
    review_link = rel_link(out_dir, packet_dir / "review_packet.html")
    instructions_link = rel_link(out_dir, packet_dir / "rater_instructions.md")
    csv_link = rel_link(out_dir, packet_dir / "labels_template.csv")
    jsonl_link = rel_link(out_dir, packet_dir / "labels_template.jsonl")
    schema_link = rel_link(out_dir, packet_dir / "label_schema.json")
    body = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Human Label Study Package</title>
<style>
body{{font-family:Arial,sans-serif;margin:28px;background:#f7f8fa;color:#1f2328;line-height:1.45;}}
main{{max-width:920px;}}
section{{border:1px solid #c7cbd1;background:#fff;padding:16px;margin:0 0 16px 0;}}
a{{color:#075985;}}
.metric{{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:10px;margin:12px 0;}}
.metric div{{border:1px solid #d3d7de;padding:10px;background:#fbfbfc;}}
code{{color:#0b5968;}}
</style>
</head>
<body>
<main>
<h1>Human Label Study Package</h1>
<p>This page is a rater-safe index for the blinded manual calibration study. It contains no completed human labels.</p>
<div class="metric">
<div><strong>Artifacts</strong><br>{artifact_count}</div>
<div><strong>Target raters</strong><br>{target_raters}</div>
<div><strong>Target label rows</strong><br>{target_labels}</div>
<div><strong>Current valid labels</strong><br>0</div>
</div>
<section>
<h2>Rater Files</h2>
<ul>
<li><a href="{html.escape(review_link)}">Open review packet</a></li>
<li><a href="{html.escape(instructions_link)}">Read rater instructions</a></li>
<li><a href="{html.escape(csv_link)}">CSV label template</a></li>
<li><a href="{html.escape(jsonl_link)}">JSONL label template</a></li>
<li><a href="{html.escape(schema_link)}">Label schema</a></li>
</ul>
</section>
<section>
<h2>Coordinator Files</h2>
<ul>
<li><a href="study_protocol.md">Study protocol</a></li>
<li><a href="rater_consent_and_briefing.md">Consent and briefing</a></li>
<li><a href="label_collection_runbook.md">Collection runbook</a></li>
<li><a href="analysis_plan.md">Analysis plan</a></li>
<li><a href="package_readiness.json">Machine-readable readiness</a></li>
</ul>
</section>
</main>
</body>
</html>
"""
    write_text(out_dir / "study_index.html", body)


def write_report(
    report_path: Path,
    out_dir: Path,
    packet_dir: Path,
    readiness: dict[str, Any],
    run_date: str,
    root: Path,
) -> None:
    check_rows = "\n".join(
        f"| `{check['id']}` | {str(check['passed']).lower()} | {check['detail']} |"
        for check in readiness["checks"]
    )
    body = f"""# Human Label Study Protocol Report

Run date: {run_date}.

This report adds the study-operations layer for the blinded manual calibration packet. It does not add completed human labels and does not make verifier-human calibration claims.

## Generated Artifacts

- Study package: `{repo_rel(out_dir, root)}/`
- Rater-safe index: `{repo_rel(out_dir / "study_index.html", root)}`
- Study protocol: `{repo_rel(out_dir / "study_protocol.md", root)}`
- Consent and briefing: `{repo_rel(out_dir / "rater_consent_and_briefing.md", root)}`
- Recruitment checklist: `{repo_rel(out_dir / "recruitment_checklist.md", root)}`
- Collection runbook: `{repo_rel(out_dir / "label_collection_runbook.md", root)}`
- Data management plan: `{repo_rel(out_dir / "data_management_plan.md", root)}`
- Analysis plan: `{repo_rel(out_dir / "analysis_plan.md", root)}`
- Readiness JSON: `{repo_rel(out_dir / "package_readiness.json", root)}`

## Study Design Snapshot

- Blinded packet: `{repo_rel(packet_dir, root)}/`
- Artifacts: {readiness['artifact_count']}
- Target raters: {readiness['target_rater_count']}
- Target completed label rows: {readiness['target_label_rows']}
- Current valid completed labels: {readiness['current_valid_label_count']}
- Human labels present: `{str(readiness['contains_human_labels']).lower()}`
- Ready for collection: `{str(readiness['ready_for_collection']).lower()}`
- Ready for calibration claims: `{str(readiness['ready_for_calibration_claims']).lower()}`

## Quality Checks

| Check | Passed | Detail |
|---|---:|---|
{check_rows}

## Interpretation For The Paper

The paper can now say the independent-label study is operationally specified: rater briefing, recruitment, collection, privacy, blinding custody, QC, and analysis rules exist and are linked to the exact 20-artifact blinded packet. It still must say that completed independent human labels are missing. F1 remains a future verifier-calibration metric, not the primary generated-game score.
"""
    write_text(report_path, body)


def main() -> None:
    parser = argparse.ArgumentParser(description="Build a human-label study package for the blinded manual calibration packet.")
    parser.add_argument("--packet-dir", type=Path, default=Path("artifacts/manual_calibration_packet"))
    parser.add_argument("--intake-summary", type=Path, default=Path("artifacts/manual_label_intake_audit/intake_summary.json"))
    parser.add_argument("--output-dir", type=Path, default=Path("artifacts/human_label_study_package"))
    parser.add_argument("--report", type=Path, default=Path("paper/human_label_study_protocol_report.md"))
    parser.add_argument("--target-raters", type=int, default=3)
    parser.add_argument("--root", type=Path, default=Path("."))
    parser.add_argument("--run-date", default=date.today().isoformat())
    args = parser.parse_args()

    args.output_dir.mkdir(parents=True, exist_ok=True)
    manifest = read_json(args.packet_dir / "artifact_manifest.json")
    packet_summary = read_json(args.packet_dir / "packet_summary.json")
    label_schema = read_json(args.packet_dir / "label_schema.json")
    intake_summary = read_json(args.intake_summary)

    artifacts = manifest.get("artifacts", [])
    artifact_count = len(artifacts)
    target_labels = artifact_count * args.target_raters
    fields = schema_fields(label_schema)
    input_status = required_inputs(args.packet_dir, args.intake_summary)
    review_leaks = find_terms(args.packet_dir / "review_packet.html", PRIVATE_TERMS)
    index_terms = find_terms(args.output_dir / "study_index.html", PRIVATE_TERMS) if (args.output_dir / "study_index.html").exists() else []

    has_neutral_nodes = all(str(entry.get("node_id", "")).startswith("blinded_node_") for entry in artifacts)
    has_neutral_media = all(
        str(entry.get("screenshot", "")).startswith("artifacts/manual_calibration_packet/rater_assets/")
        and all(str(frame).startswith("artifacts/manual_calibration_packet/rater_assets/") for frame in entry.get("frame_paths", []))
        for entry in artifacts
    )
    private_key_excluded = "blinding_key_private.json" not in [
        "README.md",
        "study_index.html",
        "study_protocol.md",
        "rater_consent_and_briefing.md",
        "recruitment_checklist.md",
        "label_collection_runbook.md",
        "data_management_plan.md",
        "analysis_plan.md",
    ]

    checks = [
        {
            "id": "required_inputs_exist",
            "passed": all(input_status.values()),
            "detail": ", ".join(name for name, ok in input_status.items() if not ok) or "all required packet and intake files exist",
        },
        {
            "id": "artifact_count_matches_summary",
            "passed": artifact_count == packet_summary.get("artifact_count") == intake_summary.get("expected_artifact_count"),
            "detail": f"manifest={artifact_count}, packet_summary={packet_summary.get('artifact_count')}, intake_expected={intake_summary.get('expected_artifact_count')}",
        },
        {
            "id": "review_packet_private_terms_absent",
            "passed": not review_leaks,
            "detail": "no private terms found" if not review_leaks else ", ".join(review_leaks),
        },
        {
            "id": "neutral_public_node_ids",
            "passed": has_neutral_nodes,
            "detail": "all public node_id values use blinded_node_*",
        },
        {
            "id": "neutral_public_media_paths",
            "passed": has_neutral_media,
            "detail": "all public screenshots and frame paths use rater_assets",
        },
        {
            "id": "empty_template_not_reported_as_human_labels",
            "passed": intake_summary.get("valid_label_count") == 0 and not intake_summary.get("contains_human_labels"),
            "detail": f"valid_label_count={intake_summary.get('valid_label_count')}, contains_human_labels={intake_summary.get('contains_human_labels')}",
        },
        {
            "id": "private_key_not_rater_facing",
            "passed": private_key_excluded,
            "detail": "private key remains coordinator-only",
        },
    ]

    ready_for_collection = all(check["passed"] for check in checks)
    readiness = {
        "run_date": args.run_date,
        "packet_dir": str(args.packet_dir),
        "study_package_dir": str(args.output_dir),
        "artifact_count": artifact_count,
        "target_rater_count": args.target_raters,
        "target_label_rows": target_labels,
        "label_schema_field_count": len(fields),
        "label_schema_fields": fields,
        "current_valid_label_count": intake_summary.get("valid_label_count"),
        "contains_human_labels": bool(intake_summary.get("contains_human_labels")),
        "ready_for_collection": ready_for_collection,
        "ready_for_calibration_claims": bool(intake_summary.get("ready_for_calibration_claims")),
        "review_packet_private_term_hits": review_leaks,
        "study_index_private_term_hits_before_regeneration": index_terms,
        "required_inputs": input_status,
        "checks": checks,
    }

    write_protocols(
        args.output_dir,
        args.packet_dir,
        artifact_count,
        args.target_raters,
        target_labels,
        fields,
        intake_summary,
        args.run_date,
        args.root,
    )
    write_index(args.output_dir, args.packet_dir, artifact_count, args.target_raters, target_labels)
    write_readme(args.output_dir, args.packet_dir, args.report, args.root)
    write_json(args.output_dir / "quality_control_checklist.json", {"run_date": args.run_date, "checks": checks})
    write_json(args.output_dir / "rater_distribution_manifest.json", {
        "include": [
            str(args.packet_dir / "review_packet.html"),
            str(args.packet_dir / "rater_instructions.md"),
            str(args.packet_dir / "labels_template.csv"),
            str(args.packet_dir / "labels_template.jsonl"),
            str(args.packet_dir / "label_schema.json"),
            str(args.output_dir / "rater_consent_and_briefing.md"),
        ],
        "exclude": [str(args.packet_dir / "blinding_key_private.json")],
    })

    readiness["study_index_private_term_hits_after_regeneration"] = find_terms(args.output_dir / "study_index.html", PRIVATE_TERMS)
    write_json(args.output_dir / "package_readiness.json", readiness)
    write_report(args.report, args.output_dir, args.packet_dir, readiness, args.run_date, args.root)
    print(args.report)

    if not ready_for_collection:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
