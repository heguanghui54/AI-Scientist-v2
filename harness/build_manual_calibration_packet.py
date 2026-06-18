from __future__ import annotations

import argparse
import csv
import html
import json
import os
import shutil
from pathlib import Path
from typing import Any


LABEL_FIELDS = [
    "rater_id",
    "artifact_id",
    "prompt_id",
    "node_id",
    "reviewed_screenshot",
    "reviewed_trace_video",
    "run_outcome",
    "playability_label",
    "core_controls_score",
    "progression_score",
    "visual_readability_score",
    "animation_feedback_score",
    "spec_alignment_score",
    "serious_failure_categories",
    "confidence",
    "notes",
]


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, value: Any) -> None:
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def rel(path: Path, root: Path) -> str:
    return path.resolve().relative_to(root.resolve()).as_posix()


def as_path(value: str | Path, root: Path) -> Path:
    path = Path(value)
    if path.is_absolute():
        return path
    return root / path


def copy_asset(source: Path, dest: Path, root: Path) -> str:
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, dest)
    return rel(dest, root)


def first_reports(pattern: str, count: int) -> list[Path]:
    paths = sorted(Path(".").glob(pattern))
    if len(paths) < count:
        raise SystemExit(f"Expected at least {count} reports for pattern {pattern}, found {len(paths)}")
    return paths[:count]


def report_entry(report_path: Path, group: str, blind_index: int, root: Path, out_dir: Path) -> dict[str, Any]:
    report = read_json(report_path)
    node_dir = report_path.parent
    screenshot = node_dir / "screenshots" / "first_frame.png"
    trace_video = node_dir / "videos" / "keypoint_trace.mp4"
    frame_manifest = node_dir / "videos" / "frame_captures.json"
    artifact_id = f"calib_{blind_index:03d}"
    asset_dir = out_dir / "rater_assets" / artifact_id

    source_frame_paths = []
    frame_paths = []
    if frame_manifest.exists():
        frame_data = read_json(frame_manifest)
        if isinstance(frame_data, list):
            captures = frame_data
        elif isinstance(frame_data, dict):
            captures = frame_data.get("captures", [])
        else:
            captures = []
        for capture in captures[:8]:
            path = capture.get("path") if isinstance(capture, dict) else None
            if not path:
                continue
            candidate = as_path(path, root)
            if candidate.exists():
                source_frame_paths.append(rel(candidate, root))
    if not source_frame_paths:
        frames_dir = node_dir / "videos" / "frames"
        source_frame_paths = [rel(path, root) for path in sorted(frames_dir.glob("*.png"))[:8]]

    for frame_index, source_frame in enumerate(source_frame_paths[:8]):
        source = as_path(source_frame, root)
        if source.exists():
            frame_paths.append(copy_asset(source, asset_dir / "frames" / f"frame_{frame_index:02d}.png", root))

    screenshot_path = copy_asset(screenshot, asset_dir / "first_frame.png", root) if screenshot.exists() else ""
    trace_video_path = copy_asset(trace_video, asset_dir / "keypoint_trace.mp4", root) if trace_video.exists() else ""
    public = {
        "artifact_id": artifact_id,
        "prompt_id": report["prompt_id"],
        "node_id": f"blinded_node_{blind_index:03d}",
        "screenshot": screenshot_path,
        "trace_video": trace_video_path,
        "frame_paths": frame_paths,
        "has_trace_video": trace_video.exists(),
    }
    private = {
        **public,
        "source_group": group,
        "source_prompt_id": report["prompt_id"],
        "source_node_id": report["node_id"],
        "source_verification_report": rel(report_path, root),
        "source_screenshot": rel(screenshot, root) if screenshot.exists() else "",
        "source_trace_video": rel(trace_video, root) if trace_video.exists() else "",
        "source_frame_paths": source_frame_paths,
        "hard_gates": report.get("hard_gates", {}),
        "observed_keypoint_pass_rate": report.get("observed_keypoint_pass_rate"),
        "completion_rate": report.get("component_scores", {}).get("completion_rate"),
    }
    return {"public": public, "private": private}


def write_label_schema(out_dir: Path) -> None:
    schema = {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "title": "Blinded Metroidvania calibration label",
        "type": "object",
        "required": ["rater_id", "artifact_id", "prompt_id", "node_id", "run_outcome", "playability_label", "confidence"],
        "properties": {
            "rater_id": {"type": "string"},
            "artifact_id": {"type": "string"},
            "prompt_id": {"type": "string"},
            "node_id": {"type": "string"},
            "reviewed_screenshot": {"type": "boolean"},
            "reviewed_trace_video": {"type": "boolean"},
            "run_outcome": {"type": "string", "enum": ["completed", "reached_ending", "blocked_by_bug", "could_not_start", "not_observable"]},
            "playability_label": {"type": "string", "enum": ["excellent", "usable", "unusable", "not_observable"]},
            "core_controls_score": {"type": "integer", "minimum": 0, "maximum": 5},
            "progression_score": {"type": "integer", "minimum": 0, "maximum": 5},
            "visual_readability_score": {"type": "integer", "minimum": 0, "maximum": 5},
            "animation_feedback_score": {"type": "integer", "minimum": 0, "maximum": 5},
            "spec_alignment_score": {"type": "integer", "minimum": 0, "maximum": 5},
            "serious_failure_categories": {
                "type": "array",
                "items": {
                    "type": "string",
                    "enum": [
                        "startup_failure",
                        "input_failure",
                        "softlock",
                        "gate_logic_failure",
                        "missing_object",
                        "invisible_or_unreadable_state",
                        "animation_or_feedback_failure",
                        "spec_mismatch",
                        "other",
                    ],
                },
            },
            "confidence": {"type": "integer", "minimum": 1, "maximum": 5},
            "notes": {"type": "string"},
        },
    }
    write_json(out_dir / "label_schema.json", schema)


def write_templates(out_dir: Path, entries: list[dict[str, Any]]) -> None:
    with (out_dir / "labels_template.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=LABEL_FIELDS)
        writer.writeheader()
        for entry in entries:
            row = {field: "" for field in LABEL_FIELDS}
            row.update({"artifact_id": entry["artifact_id"], "prompt_id": entry["prompt_id"], "node_id": entry["node_id"]})
            writer.writerow(row)

    with (out_dir / "labels_template.jsonl").open("w", encoding="utf-8") as handle:
        for entry in entries:
            row = {field: None for field in LABEL_FIELDS}
            row.update({
                "artifact_id": entry["artifact_id"],
                "prompt_id": entry["prompt_id"],
                "node_id": entry["node_id"],
                "serious_failure_categories": [],
            })
            handle.write(json.dumps(row, sort_keys=True) + "\n")


def write_instructions(out_dir: Path) -> None:
    body = """# Blinded Manual Calibration Instructions

This packet is for independent verifier calibration. It intentionally hides system names, hard-gate results, and automated scores from raters.

For each artifact, review the first-frame screenshot and any provided keypoint trace video or frame strip. Mark `reviewed_trace_video=false` if no video is available and use the frame strip plus screenshot. If evidence is insufficient, choose `not_observable` or score `0`.

Use 0-5 numeric scores: 0 cannot judge, 1 fail, 2 weak, 3 adequate, 4 good, 5 excellent. Record labels in `labels_template.csv` or `labels_template.jsonl`; do not edit `blinding_key_private.json`.
"""
    (out_dir / "rater_instructions.md").write_text(body, encoding="utf-8")


def rating_options() -> str:
    return (
        "<option value=\"\"></option>"
        "<option value=\"0\">0 - cannot judge</option>"
        "<option value=\"1\">1 - fail</option>"
        "<option value=\"2\">2 - weak</option>"
        "<option value=\"3\">3 - adequate</option>"
        "<option value=\"4\">4 - good</option>"
        "<option value=\"5\">5 - excellent</option>"
    )


def write_review_html(out_dir: Path, entries: list[dict[str, Any]], root: Path) -> None:
    cards = []
    options = rating_options()
    for entry in entries:
        artifact_id = html.escape(entry["artifact_id"])
        screenshot = os.path.relpath(root / entry["screenshot"], out_dir) if entry.get("screenshot") else ""
        video = os.path.relpath(root / entry["trace_video"], out_dir) if entry.get("trace_video") else ""
        frames = []
        for frame in entry.get("frame_paths", [])[:6]:
            frame_src = os.path.relpath(root / frame, out_dir)
            frames.append(f"<img src=\"{html.escape(frame_src)}\" alt=\"{artifact_id} evidence frame\">")
        media = ""
        if screenshot:
            media += f"<img class=\"hero\" src=\"{html.escape(screenshot)}\" alt=\"{artifact_id} first frame\">"
        if video:
            media += f"<video controls muted src=\"{html.escape(video)}\"></video>"
        if frames:
            media += f"<div class=\"frames\">{''.join(frames)}</div>"
        cards.append(
            "<article class=\"artifact\">"
            f"<h2>{artifact_id}</h2>"
            f"<p><strong>Prompt:</strong> <code>{html.escape(entry['prompt_id'])}</code> | "
            f"<strong>Node:</strong> <code>{html.escape(entry['node_id'])}</code></p>"
            f"{media}"
            "<section class=\"rubric\">"
            "<label>Run outcome <select><option></option><option>completed</option><option>reached_ending</option><option>blocked_by_bug</option><option>could_not_start</option><option>not_observable</option></select></label>"
            "<label>Playability <select><option></option><option>excellent</option><option>usable</option><option>unusable</option><option>not_observable</option></select></label>"
            f"<label>Core controls <select>{options}</select></label>"
            f"<label>Progression <select>{options}</select></label>"
            f"<label>Visual readability <select>{options}</select></label>"
            f"<label>Animation feedback <select>{options}</select></label>"
            f"<label>Spec alignment <select>{options}</select></label>"
            "<label>Notes <textarea rows=\"4\"></textarea></label>"
            "</section>"
            "</article>"
        )

    html_text = (
        "<!doctype html>\n"
        "<html lang=\"en\">\n"
        "<head>\n"
        "<meta charset=\"utf-8\">\n"
        "<title>Blinded Manual Calibration Packet</title>\n"
        "<style>\n"
        "body{font-family:Arial,sans-serif;margin:24px;background:#f6f7f8;color:#1f2328;}\n"
        "header{max-width:1040px;margin-bottom:24px;}\n"
        ".artifact{border:1px solid #c7cbd1;background:#fff;padding:16px;margin:0 0 20px 0;max-width:1040px;}\n"
        ".hero,video{display:block;width:100%;height:auto;border:1px solid #444;background:#000;margin:10px 0;}\n"
        ".frames{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:8px;margin:10px 0;}\n"
        ".frames img{width:100%;height:auto;border:1px solid #555;background:#000;}\n"
        ".rubric{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:10px;margin-top:12px;}\n"
        "label{display:flex;flex-direction:column;font-weight:700;font-size:13px;gap:4px;}\n"
        "select,textarea{font:inherit;border:1px solid #aaa;padding:6px;background:#fff;}\n"
        "textarea{grid-column:1/-1;}\n"
        "code{color:#0b5968;}\n"
        "</style>\n"
        "</head>\n"
        "<body>\n"
        "<header>\n"
        "<h1>Blinded Manual Calibration Packet</h1>\n"
        "<p>System names, automated scores, and hard-gate statuses are hidden from raters. Record completed labels in the CSV or JSONL template.</p>\n"
        "</header>\n"
        f"{''.join(cards)}\n"
        "</body>\n"
        "</html>\n"
    )
    (out_dir / "review_packet.html").write_text(html_text, encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Build a blinded calibration packet from positives and diagnostic failures.")
    parser.add_argument("--output-dir", type=Path, default=Path("artifacts/manual_calibration_packet"))
    parser.add_argument("--per-group", type=int, default=5)
    parser.add_argument("--root", type=Path, default=Path("."))
    args = parser.parse_args()

    args.output_dir.mkdir(parents=True, exist_ok=True)
    sources = {
        "visible_full": first_reports("artifacts/visible_playtest_sample/nodes/*/verification_report.json", args.per_group),
        "generic_game_agent": first_reports("artifacts/generic_game_agent_baseline/nodes/*/seed_01/*generic_game_agent/verification_report.json", args.per_group),
        "no_graph": first_reports("artifacts/main60_playable_multiseed_suite/nodes/*/seed_01/*ablation_no_graph/verification_report.json", args.per_group),
        "no_keypoints": first_reports("artifacts/main60_playable_multiseed_suite/nodes/*/seed_01/*ablation_no_keypoints/verification_report.json", args.per_group),
    }
    public_entries: list[dict[str, Any]] = []
    private_entries: list[dict[str, Any]] = []
    blind_index = 1
    shutil.rmtree(args.output_dir / "rater_assets", ignore_errors=True)
    for group in ["visible_full", "generic_game_agent", "no_graph", "no_keypoints"]:
        for report_path in sources[group]:
            entry = report_entry(report_path, group, blind_index, args.root, args.output_dir)
            public_entries.append(entry["public"])
            private_entries.append(entry["private"])
            blind_index += 1

    write_json(args.output_dir / "artifact_manifest.json", {"source": "blinded_mixed_calibration_packet", "artifacts": public_entries})
    write_json(args.output_dir / "blinding_key_private.json", {"source": "blinded_mixed_calibration_packet", "artifacts": private_entries})
    write_json(args.output_dir / "packet_summary.json", {
        "artifact_count": len(public_entries),
        "contains_human_labels": False,
        "ready_for_manual_raters": True,
        "blinded": True,
        "groups_hidden_from_raters": sorted(sources),
        "review_packet": str(args.output_dir / "review_packet.html"),
        "label_templates": ["labels_template.csv", "labels_template.jsonl"],
    })
    write_label_schema(args.output_dir)
    write_templates(args.output_dir, public_entries)
    write_instructions(args.output_dir)
    write_review_html(args.output_dir, public_entries, args.root)
    (args.output_dir / "README.md").write_text(
        "# Blinded Manual Calibration Packet\n\n"
        "This packet contains mixed positive and diagnostic failure artifacts with system identity hidden from raters. "
        "No human labels are included yet. Use the templates and validate completed labels with "
        "`harness/validate_manual_label_intake.py`.\n",
        encoding="utf-8",
    )
    print(args.output_dir / "review_packet.html")


if __name__ == "__main__":
    main()
