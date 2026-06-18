from __future__ import annotations

import argparse
import csv
import html
import json
import os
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


def write_label_schema(out_dir: Path) -> None:
    schema = {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "title": "Metroidvania visible playtest label",
        "type": "object",
        "required": [
            "rater_id",
            "artifact_id",
            "prompt_id",
            "node_id",
            "run_outcome",
            "playability_label",
            "confidence",
        ],
        "properties": {
            "rater_id": {"type": "string"},
            "artifact_id": {"type": "string"},
            "prompt_id": {"type": "string"},
            "node_id": {"type": "string"},
            "reviewed_screenshot": {"type": "boolean"},
            "reviewed_trace_video": {"type": "boolean"},
            "run_outcome": {
                "type": "string",
                "enum": [
                    "completed",
                    "reached_ending",
                    "blocked_by_bug",
                    "could_not_start",
                    "not_observable",
                ],
            },
            "playability_label": {
                "type": "string",
                "enum": ["excellent", "usable", "unusable", "not_observable"],
            },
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


def write_rater_instructions(out_dir: Path) -> None:
    body = """# Manual Playtest Rater Instructions

This packet is a label-collection scaffold. It does not contain human labels yet.

Review each artifact using the screenshot, keypoint-trace video, prompt metadata, hard gates, and scene contract. The trace video shows sampled verifier keypoints, not free-form human gameplay. If a property cannot be judged from the trace, use `not_observable` or score `0`.

## Outcome Labels

- `excellent`: the artifact appears playable, coherent, readable, and aligned with the prompt from the available evidence.
- `usable`: the artifact appears basically playable but has clear quality, visual, feedback, or specification weaknesses.
- `unusable`: the artifact appears broken, seriously misleading, unreadable, or not meaningfully playable.
- `not_observable`: the evidence is insufficient to judge.

## Run Outcomes

- `completed`: the observed trace reaches the stated win/exit condition.
- `reached_ending`: the trace reaches an ending-like state, but completion evidence is incomplete.
- `blocked_by_bug`: execution starts but a bug blocks progress.
- `could_not_start`: the artifact cannot launch or render.
- `not_observable`: the trace is too limited to classify a run outcome.

## Numeric Scores

Use 0-5: 0 cannot judge, 1 fail, 2 weak, 3 adequate, 4 good, 5 excellent.

The required fields are defined in `label_schema.json`; empty row templates are in `labels_template.csv` and `labels_template.jsonl`.
"""
    (out_dir / "rater_instructions.md").write_text(body, encoding="utf-8")


def build_artifact_entries(visible_dir: Path) -> list[dict[str, Any]]:
    summary = read_json(visible_dir / "summary.json")
    entries: list[dict[str, Any]] = []
    root = visible_dir.parent.parent
    for index, entry in enumerate(summary["entries"], start=1):
        node_dir = visible_dir / "nodes" / entry["node_id"]
        screenshot = Path(entry["screenshot"])
        video = Path(entry["video_capture"]["path"])
        verification = node_dir / "verification_report.json"
        frame_captures = node_dir / "videos" / "frame_captures.json"
        entries.append({
            "artifact_id": f"manual_visible_{index:03d}",
            "node_id": entry["node_id"],
            "prompt_id": entry["prompt_id"],
            "seed": entry["seed"],
            "game_score": entry["game_score"],
            "hard_gates": entry["hard_gates"],
            "screenshot": rel(screenshot, root),
            "trace_video": rel(video, root),
            "verification_report": rel(verification, root),
            "frame_captures": rel(frame_captures, root),
            "scene_contract": entry["scene_contract"],
            "screenshot_size": entry["screenshot_size"],
            "video_frame_count": entry["video_capture"].get("frame_count"),
            "video_bytes": entry["video_capture"].get("bytes"),
        })
    return entries


def write_templates(out_dir: Path, entries: list[dict[str, Any]]) -> None:
    csv_path = out_dir / "labels_template.csv"
    with csv_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=LABEL_FIELDS)
        writer.writeheader()
        for entry in entries:
            row = {field: "" for field in LABEL_FIELDS}
            row.update({
                "artifact_id": entry["artifact_id"],
                "prompt_id": entry["prompt_id"],
                "node_id": entry["node_id"],
                "reviewed_screenshot": "",
                "reviewed_trace_video": "",
            })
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


def write_review_html(out_dir: Path, entries: list[dict[str, Any]], root: Path) -> None:
    cards = []
    options = rating_options()
    for entry in entries:
        screenshot = Path(os.path.relpath(root / entry["screenshot"], out_dir))
        video = Path(os.path.relpath(root / entry["trace_video"], out_dir))
        gates = ", ".join(f"{key}={value}" for key, value in entry["hard_gates"].items())
        pickups = ", ".join(entry["scene_contract"].get("pickups", []))
        gates_seen = ", ".join(entry["scene_contract"].get("gates", []))
        artifact_id = html.escape(entry["artifact_id"])
        cards.append(
            "<article class=\"artifact\">"
            f"<h2>{artifact_id}</h2>"
            f"<p><strong>Prompt:</strong> <code>{html.escape(entry['prompt_id'])}</code> | "
            f"<strong>Node:</strong> <code>{html.escape(entry['node_id'])}</code> | "
            f"<strong>Score:</strong> <code>{entry['game_score']}</code></p>"
            f"<p><strong>Hard gates:</strong> {html.escape(gates)}</p>"
            f"<p><strong>Scene contract:</strong> pickups={html.escape(pickups)}; gates={html.escape(gates_seen)}; "
            f"exit_exists={entry['scene_contract'].get('exit_exists')}</p>"
            f"<img src=\"{screenshot.as_posix()}\" alt=\"{artifact_id} first frame\">"
            f"<video controls muted src=\"{video.as_posix()}\"></video>"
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
        "<title>Manual Playtest Review Packet</title>\n"
        "<style>\n"
        "body{font-family:Arial,sans-serif;margin:24px;background:#f7f7f4;color:#1f2328;}\n"
        "header{max-width:980px;margin-bottom:24px;}\n"
        ".artifact{border:1px solid #c9c9c2;background:#fff;padding:16px;margin:0 0 20px 0;max-width:980px;}\n"
        "img,video{display:block;width:100%;height:auto;border:1px solid #444;background:#000;margin:10px 0;}\n"
        ".rubric{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:10px;margin-top:12px;}\n"
        "label{display:flex;flex-direction:column;font-weight:700;font-size:13px;gap:4px;}\n"
        "select,textarea{font:inherit;border:1px solid #aaa;padding:6px;background:#fff;}\n"
        "textarea{grid-column:1/-1;}\n"
        "code{color:#0b5968;}\n"
        "</style>\n"
        "</head>\n"
        "<body>\n"
        "<header>\n"
        "<h1>Manual Playtest Review Packet</h1>\n"
        "<p>This page is a static review aid for human raters. It does not save form input. Record labels in "
        "<code>labels_template.csv</code> or <code>labels_template.jsonl</code>.</p>\n"
        "<p>The videos are keypoint traces sampled from Godot runtime states. They are evidence for rendered verifier states, not free-form gameplay videos.</p>\n"
        "</header>\n"
        + "\n".join(cards)
        + "\n</body>\n</html>\n"
    )
    (out_dir / "review_packet.html").write_text(html_text, encoding="utf-8")


def write_readme(out_dir: Path, entries: list[dict[str, Any]]) -> None:
    body = f"""# Manual Playtest Packet

This directory contains a human-rater packet derived from `artifacts/visible_playtest_sample`.

It contains {len(entries)} artifacts. No human labels have been collected yet.

Files:

- `artifact_manifest.json`: reviewed artifacts and evidence paths.
- `label_schema.json`: JSON schema for one rater label.
- `labels_template.csv`: spreadsheet-friendly empty label template.
- `labels_template.jsonl`: JSONL empty label template.
- `rater_instructions.md`: rubric and scoring instructions.
- `review_packet.html`: static page with screenshots, trace videos, metadata, and visible rubric controls.
- `packet_summary.json`: generation and validation summary.

Use this packet to collect manual labels for verifier calibration. Do not report it as human evidence until raters fill the template and the completed labels are audited.
"""
    (out_dir / "README.md").write_text(body, encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--visible-dir", default="artifacts/visible_playtest_sample")
    parser.add_argument("--output-dir", default="artifacts/manual_playtest_packet")
    args = parser.parse_args()

    visible_dir = Path(args.visible_dir)
    out_dir = Path(args.output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    entries = build_artifact_entries(visible_dir)
    write_json(out_dir / "artifact_manifest.json", {"source": str(visible_dir), "artifacts": entries})
    write_label_schema(out_dir)
    write_rater_instructions(out_dir)
    write_templates(out_dir, entries)
    write_review_html(out_dir.resolve(), entries, visible_dir.resolve().parent.parent)
    write_readme(out_dir, entries)

    summary = {
        "artifact_count": len(entries),
        "source": str(visible_dir),
        "review_packet": str(out_dir / "review_packet.html"),
        "label_templates": ["labels_template.csv", "labels_template.jsonl"],
        "contains_human_labels": False,
        "ready_for_manual_raters": len(entries) > 0,
    }
    write_json(out_dir / "packet_summary.json", summary)
    print(json.dumps(summary, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
