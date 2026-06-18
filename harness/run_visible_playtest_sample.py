from __future__ import annotations

import argparse
import json
import struct
from pathlib import Path
from types import SimpleNamespace
from typing import Any

try:
    from harness.run_game_node import read_jsonl, run_node, write_json
except ModuleNotFoundError:
    from run_game_node import read_jsonl, run_node, write_json


def png_size(path: Path) -> dict[str, int | None]:
    try:
        with path.open("rb") as handle:
            header = handle.read(24)
        if header.startswith(b"\x89PNG\r\n\x1a\n"):
            width, height = struct.unpack(">II", header[16:24])
            return {"width": width, "height": height}
    except OSError:
        pass
    return {"width": None, "height": None}


def write_gallery(out_dir: Path, entries: list[dict[str, Any]]) -> None:
    rows = []
    for entry in entries:
        rel_image = Path(entry["screenshot"]).relative_to(out_dir)
        video_html = ""
        if entry.get("video_capture", {}).get("saved"):
            rel_video = Path(entry["video_capture"]["path"]).relative_to(out_dir)
            video_html = f"<video controls muted src=\"{rel_video.as_posix()}\"></video>"
        scene_contract = entry.get("scene_contract", {})
        rows.append(
            "<article>"
            f"<h2>{entry['prompt_id']}</h2>"
            f"<p>Node: <code>{entry['node_id']}</code> | Score: <code>{entry['game_score']}</code> | "
            f"Capture: <code>{entry['screenshot_capture'].get('saved')}</code> | "
            f"Video: <code>{entry.get('video_capture', {}).get('saved')}</code> | "
            f"Assets: <code>{entry.get('asset_count')}</code> | "
            f"Rich visuals: <code>{scene_contract.get('rich_asset_visual_count', 0)}</code></p>"
            f"<img src=\"{rel_image.as_posix()}\" alt=\"{entry['prompt_id']} first frame\">"
            f"{video_html}"
            "</article>"
        )
    html = (
        "<!doctype html>\n"
        "<html lang=\"en\">\n"
        "<head>\n"
        "<meta charset=\"utf-8\">\n"
        "<title>Visible Playtest Sample</title>\n"
        "<style>\n"
        "body{font-family:Arial,sans-serif;margin:24px;background:#111;color:#eee;}\n"
        "main{display:grid;grid-template-columns:repeat(auto-fit,minmax(320px,1fr));gap:18px;}\n"
        "article{border:1px solid #444;padding:12px;background:#1a1a1a;}\n"
        "img,video{width:100%;height:auto;border:1px solid #333;image-rendering:pixelated;background:#000;margin-top:8px;}\n"
        "code{color:#aee;}\n"
        "</style>\n"
        "</head>\n"
        "<body>\n"
        "<h1>Visible Playtest Sample</h1>\n"
        "<p>Godot macOS display-driver screenshots for one full-system node per smoke prompt.</p>\n"
        "<main>\n"
        + "\n".join(rows)
        + "\n</main>\n</body>\n</html>\n"
    )
    (out_dir / "gallery.html").write_text(html, encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--prompt", default="prompts/smoke_prompts.jsonl")
    parser.add_argument("--hidden-verifier", default="prompts/hidden_verifier_specs.jsonl")
    parser.add_argument("--output-dir", default="artifacts/visible_playtest_sample")
    parser.add_argument("--use-placeholder-art", action="store_true")
    parser.add_argument("--use-generated-assets", action="store_true")
    parser.add_argument("--use-rich-assets", action="store_true")
    args = parser.parse_args()

    prompts = read_jsonl(Path(args.prompt))
    out_dir = Path(args.output_dir)
    nodes_dir = out_dir / "nodes"
    nodes_dir.mkdir(parents=True, exist_ok=True)

    reports: list[dict[str, Any]] = []
    entries: list[dict[str, Any]] = []
    for index, prompt in enumerate(prompts, start=1):
        seed = 2000 + index
        node_dir = nodes_dir / f"visible_{index:02d}_{prompt['prompt_id']}"
        node_args = SimpleNamespace(
            prompt=args.prompt,
            hidden_verifier=args.hidden_verifier,
            node_dir=str(node_dir),
            stage="visible_playtest_sample",
            seed=seed,
            prompt_id=prompt["prompt_id"],
            use_placeholder_art=args.use_placeholder_art,
            use_generated_assets=args.use_generated_assets,
            use_rich_assets=args.use_rich_assets,
            system_variant="full",
            visible_capture=True,
        )
        report = run_node(node_args)
        reports.append(report)
        screenshot = node_dir / "screenshots" / "first_frame.png"
        capture = report.get("screenshot_capture", {})
        video_capture = report.get("video_capture", {})
        asset_count = 0
        asset_manifest_path = node_dir / "asset_manifest.json"
        if asset_manifest_path.exists():
            asset_count = len(json.loads(asset_manifest_path.read_text(encoding="utf-8")).get("assets", []))
        entries.append({
            "node_id": report["node_id"],
            "prompt_id": report["prompt_id"],
            "seed": seed,
            "game_score": report["game_score"],
            "hard_gates": report["hard_gates"],
            "asset_count": asset_count,
            "rich_asset_tier": report.get("rich_asset_tier", False),
            "screenshot": str(screenshot),
            "screenshot_size": png_size(screenshot),
            "screenshot_capture": capture,
            "video_capture": video_capture,
            "scene_contract": report["launch_result"].get("runner_result", {}).get("scene_contract", {}),
        })

    write_gallery(out_dir, entries)
    summary = {
        "nodes_completed": len(reports),
        "system_variant": "full",
        "visible_capture_requested": True,
        "rich_asset_tier": bool(args.use_rich_assets),
        "visible_capture_pass_count": sum(1 for entry in entries if entry["screenshot_capture"].get("saved") is True),
        "video_capture_pass_count": sum(1 for entry in entries if entry["video_capture"].get("saved") is True),
        "hard_gate_pass_count": sum(1 for report in reports if all(report["hard_gates"].values())),
        "min_assets_per_node": min((entry["asset_count"] for entry in entries), default=0),
        "max_assets_per_node": max((entry["asset_count"] for entry in entries), default=0),
        "rich_asset_visual_pass_count": sum(1 for entry in entries if entry.get("scene_contract", {}).get("rich_asset_visual_count", 0) >= 6),
        "gallery": "gallery.html",
        "entries": entries,
    }
    write_json(out_dir / "summary.json", summary)
    print(json.dumps(summary, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
