#!/usr/bin/env python3
"""Generate a local HTML review packet for the Unity product artifacts."""

from __future__ import annotations

import html
import json
import struct
from pathlib import Path


ROOT = Path("artifacts/unity_product")


def load_json(path: Path) -> dict:
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def image_info(path: Path) -> dict:
    data = path.read_bytes()
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError(f"{path} is not a PNG file")
    width, height, bit_depth, color_type, _, _, _ = struct.unpack(">IIBBBBB", data[16:29])
    mode_by_color_type = {0: "L", 2: "RGB", 3: "P", 4: "LA", 6: "RGBA"}
    return {
        "path": str(path),
        "width": width,
        "height": height,
        "mode": mode_by_color_type.get(color_type, f"PNG-{color_type}-{bit_depth}"),
    }


def grep_log(path: Path, needles: list[str]) -> list[str]:
    if not path.exists():
        return []
    found: list[str] = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if any(needle in line for needle in needles):
            found.append(line.strip())
    return found[-40:]


def rel(path: Path) -> str:
    return path.relative_to(ROOT).as_posix()


def latest_refresh_dir() -> Path | None:
    refresh_root = ROOT / "verification_refresh"
    if not refresh_root.exists():
        return None
    candidates = [path for path in refresh_root.iterdir() if path.is_dir()]
    if not candidates:
        return None
    return max(candidates, key=lambda path: path.stat().st_mtime)


def runtime_refresh_summary(refresh_dir: Path) -> dict:
    summary = load_json(refresh_dir / "refresh_summary.json")
    if summary:
        return summary

    def summarize_run(name: str) -> dict:
        run_dir = refresh_dir / name
        trace = load_json(run_dir / "critical_path_trace.json")
        events = trace.get("events", [])
        log_text = (run_dir / "player.log").read_text(encoding="utf-8", errors="replace") if (run_dir / "player.log").exists() else ""
        return {
            "passed": trace.get("passed") is True,
            "message": trace.get("message"),
            "event_count": len(events),
            "last_event": events[-1] if events else None,
            "screenshot_exists": (run_dir / "standalone_runtime_screenshot.png").exists(),
            "log_contains_pass": "MVS_RUNTIME_PRODUCT_PASS" in log_text,
        }

    return {
        "remote_refresh_root": None,
        "headless": summarize_run("headless"),
        "display": summarize_run("display"),
    }


def build_summary() -> dict:
    screenshot = ROOT / "screenshots" / "unity_product_scene.png"
    sprites = sorted((ROOT / "generated_sprites").glob("*.png"))
    validation = load_json(ROOT / "validation_report.json")
    trace = load_json(ROOT / "critical_path_trace.json")
    build = load_json(ROOT / "linux_build_report.json")
    product = load_json(ROOT / "product_manifest.json")
    build_reports = {
        "release_product": load_json(ROOT / "linux_build_report.json"),
        "development_product": load_json(ROOT / "linux_development_build_report.json"),
        "no_hud_product": load_json(ROOT / "linux_no_hud_build_report.json"),
        "runtime_safe_product": load_json(ROOT / "linux_runtime_safe_build_report.json"),
        "minimal_control": load_json(ROOT / "linux_minimal_control_build_report.json"),
        "procedural_runtime_product": load_json(ROOT / "linux_procedural_runtime_build_report.json"),
    }
    minimal_control = grep_log(ROOT / "logs" / "mvs-unity-minimal-player.log", ["MVS_CONTROL", "level0", "Caught fatal"])
    procedural_headless_trace = load_json(ROOT / "standalone_runtime" / "critical_path_trace.json")
    procedural_display_trace = load_json(ROOT / "standalone_runtime_display" / "critical_path_trace.json")
    procedural_headless = grep_log(
        ROOT / "logs" / "mvs-unity-procedural-runtime-player.log",
        ["MVS_RUNTIME_PRODUCT", "MVS_EVENT", "level0", "Caught fatal"],
    )
    procedural_display = grep_log(
        ROOT / "logs" / "mvs-unity-procedural-runtime-display.log",
        ["MVS_RUNTIME_PRODUCT", "MVS_EVENT", "MVS_STANDALONE_SCREENSHOT", "level0", "Caught fatal"],
    )
    procedural_runtime_passed = (
        procedural_headless_trace.get("passed") is True
        and procedural_display_trace.get("passed") is True
        and any("MVS_RUNTIME_PRODUCT_PASS" in line for line in procedural_headless)
        and any("MVS_RUNTIME_PRODUCT_PASS" in line for line in procedural_display)
    )
    runtime_screenshot = ROOT / "standalone_runtime_display" / "standalone_runtime_screenshot.png"
    refresh_dir = latest_refresh_dir()
    refresh_summary = runtime_refresh_summary(refresh_dir) if refresh_dir else {}
    refresh_display_screenshot = refresh_dir / "display" / "standalone_runtime_screenshot.png" if refresh_dir else None

    return {
        "title": "Metroidvania Scientist Unity Slice",
        "remote_project_path": "/data/software-old-297g/GameEngines/UnityProjects/MetroidvaniaScientistUnity",
        "local_artifact_root": str(ROOT),
        "editor_playmode_validated": validation.get("critical_path_passed") is True,
        "editor_validation_message": validation.get("message"),
        "critical_path_events": trace.get("events", []),
        "linux_build_succeeded": build.get("build_succeeded") is True,
        "linux_build_output": build.get("output"),
        "standalone_runtime_status": (
            "procedural runtime product passes; serialized product scene variants still fail"
            if procedural_runtime_passed
            else "serialized product variants fail; procedural runtime product not yet proven"
        ),
        "standalone_runtime_evidence": {
            "headless": grep_log(ROOT / "logs" / "standalone_headless.log", ["Caught fatal", "MVS_EVENT", "CRITICAL_PATH"]),
            "display": grep_log(ROOT / "logs" / "standalone_display.log", ["Caught fatal", "MVS_EVENT", "CRITICAL_PATH"]),
            "development_product": grep_log(ROOT / "logs" / "mvs-unity-player-dev.log", ["Caught fatal", "level0", "CRITICAL_PATH"]),
            "no_hud_product": grep_log(ROOT / "logs" / "mvs-unity-player-nohud.log", ["Caught fatal", "level0", "CRITICAL_PATH"]),
            "runtime_safe_product": grep_log(ROOT / "logs" / "mvs-unity-player-runtime-safe.log", ["Caught fatal", "level0", "CRITICAL_PATH"]),
            "minimal_control": minimal_control,
            "procedural_runtime_headless": procedural_headless,
            "procedural_runtime_display": procedural_display,
        },
        "standalone_control_passed": any("MVS_CONTROL_PASS" in line for line in minimal_control),
        "standalone_product_runtime_passed": procedural_runtime_passed,
        "standalone_product_runtime_traces": {
            "headless": procedural_headless_trace,
            "display": procedural_display_trace,
        },
        "latest_runtime_refresh": {
            "exists": refresh_dir is not None,
            "name": refresh_dir.name if refresh_dir else None,
            "path": rel(refresh_dir) if refresh_dir else None,
            "summary": refresh_summary,
            "headless_trace": load_json(refresh_dir / "headless" / "critical_path_trace.json") if refresh_dir else {},
            "display_trace": load_json(refresh_dir / "display" / "critical_path_trace.json") if refresh_dir else {},
            "display_screenshot": (
                image_info(refresh_display_screenshot)
                if refresh_display_screenshot is not None and refresh_display_screenshot.exists()
                else None
            ),
        },
        "build_reports": build_reports,
        "product_manifest": product,
        "screenshot": image_info(screenshot) if screenshot.exists() else None,
        "standalone_runtime_screenshot": image_info(runtime_screenshot) if runtime_screenshot.exists() else None,
        "generated_sprites": [image_info(sprite) for sprite in sprites],
        "logs": sorted(rel(path) for path in (ROOT / "logs").glob("*.log")),
    }


def build_html(summary: dict) -> str:
    sprite_cards = []
    for sprite in summary["generated_sprites"]:
        path = html.escape(Path(sprite["path"]).relative_to(ROOT).as_posix())
        name = html.escape(Path(sprite["path"]).stem.replace("_", " "))
        sprite_cards.append(
            f"<figure><img src='{path}' alt='{name}'><figcaption>{name}<br>{sprite['width']}x{sprite['height']}</figcaption></figure>"
        )

    event_items = "\n".join(f"<li>{html.escape(event)}</li>" for event in summary["critical_path_events"])
    evidence_blocks = []
    for name, lines in summary["standalone_runtime_evidence"].items():
        body = "<br>".join(html.escape(line) for line in lines) or "no matching lines"
        evidence_blocks.append(f"{html.escape(name)}:\n{body}")
    standalone_evidence = "\n\n".join(evidence_blocks)
    runtime_screenshot_html = ""
    if summary.get("standalone_runtime_screenshot"):
        runtime_screenshot_html = (
            "<h2>Standalone Runtime Product View</h2>"
            "<img class=\"hero\" src=\"standalone_runtime_display/standalone_runtime_screenshot.png\" "
            "alt=\"Unity standalone procedural runtime screenshot\">"
        )
    refresh = summary.get("latest_runtime_refresh", {})
    refresh_summary = refresh.get("summary", {}) if refresh.get("exists") else {}
    refresh_cards = ""
    refresh_section = ""
    if refresh.get("exists"):
        headless = refresh_summary.get("headless", {})
        display = refresh_summary.get("display", {})
        refresh_cards = (
            "<div class=\"status\"><strong>Fresh Headless Runtime</strong>"
            f"<span class=\"good\">{html.escape(str(headless.get('message')))} / {html.escape(str(headless.get('event_count')))} events</span></div>"
            "<div class=\"status\"><strong>Fresh Display Runtime</strong>"
            f"<span class=\"good\">{html.escape(str(display.get('message')))} / {html.escape(str(display.get('event_count')))} events</span></div>"
        )
        refresh_shot = ""
        if refresh.get("display_screenshot"):
            refresh_shot = (
                "<img class=\"hero\" src=\""
                + html.escape(Path(refresh["display_screenshot"]["path"]).relative_to(ROOT).as_posix())
                + "\" alt=\"Fresh display-attached Unity standalone runtime screenshot\">"
            )
        refresh_section = (
            "<h2>Fresh Remote Runtime Verification</h2>"
            "<p class=\"meta\">Latest Ubuntu refresh: <code>"
            + html.escape(str(refresh.get("path")))
            + "</code></p>"
            "<div class=\"mini-grid\">"
            f"<div><strong>Headless</strong><br>{html.escape(str(headless.get('last_event')))}</div>"
            f"<div><strong>Display</strong><br>{html.escape(str(display.get('last_event')))}</div>"
            "</div>"
            + refresh_shot
        )

    build_rows = []
    for name, report in summary["build_reports"].items():
        build_rows.append(
            "<tr>"
            f"<td>{html.escape(name)}</td>"
            f"<td>{html.escape(str(report.get('build_succeeded')))}</td>"
            f"<td>{html.escape(str(report.get('total_size')))}</td>"
            f"<td><code>{html.escape(str(report.get('output')))}</code></td>"
            "</tr>"
        )

    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{html.escape(summary["title"])}</title>
  <style>
    :root {{
      color-scheme: dark;
      --bg: #0a0b10;
      --panel: #14181f;
      --panel-2: #1b1711;
      --line: #343a40;
      --text: #f2f4f7;
      --muted: #adb8c5;
      --accent: #68d391;
      --gold: #f4c95d;
      --good: #8ee6a8;
      --warn: #f4c95d;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      background:
        linear-gradient(180deg, rgba(244, 201, 93, 0.10), rgba(10, 11, 16, 0) 260px),
        var(--bg);
      color: var(--text);
      font-family: Arial, Helvetica, sans-serif;
      line-height: 1.45;
    }}
    header, main {{ max-width: 1180px; margin: 0 auto; padding: 24px; }}
    header {{ padding-bottom: 8px; }}
    h1 {{ margin: 0 0 8px; font-size: 28px; }}
    h2 {{ margin: 28px 0 12px; font-size: 18px; }}
    .meta {{ color: var(--muted); }}
    .status-grid {{
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
      gap: 12px;
      margin-top: 18px;
    }}
    .status {{
      border: 1px solid var(--line);
      background: linear-gradient(180deg, var(--panel), #101319);
      border-radius: 8px;
      padding: 14px;
    }}
    .status strong {{ display: block; font-size: 14px; color: var(--muted); }}
    .status span {{ display: block; margin-top: 6px; font-size: 18px; }}
    .good {{ color: var(--good); }}
    .warn {{ color: var(--warn); }}
    .hero {{
      width: 100%;
      border: 1px solid var(--line);
      border-radius: 8px;
      background: #000;
      image-rendering: pixelated;
    }}
    .mini-grid {{
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(240px, 1fr));
      gap: 12px;
      margin: 12px 0;
    }}
    .mini-grid > div {{
      border: 1px solid var(--line);
      background: var(--panel-2);
      border-radius: 8px;
      padding: 12px;
      color: var(--muted);
    }}
    .sprites {{
      display: grid;
      grid-template-columns: repeat(auto-fill, minmax(130px, 1fr));
      gap: 12px;
    }}
    figure {{
      margin: 0;
      border: 1px solid var(--line);
      background: var(--panel);
      border-radius: 8px;
      padding: 12px;
      text-align: center;
    }}
    figure img {{
      width: 72px;
      height: 72px;
      image-rendering: pixelated;
      object-fit: contain;
      background: #05070b;
      border-radius: 4px;
    }}
    figcaption {{ color: var(--muted); font-size: 12px; margin-top: 8px; }}
    code, pre {{
      font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
      background: #05070b;
      color: #dbeafe;
    }}
    pre {{
      border: 1px solid var(--line);
      border-radius: 8px;
      padding: 12px;
      overflow: auto;
      white-space: pre-wrap;
    }}
    table {{
      width: 100%;
      border-collapse: collapse;
      border: 1px solid var(--line);
      background: var(--panel);
      border-radius: 8px;
      overflow: hidden;
    }}
    th, td {{
      border-bottom: 1px solid var(--line);
      padding: 8px;
      text-align: left;
      vertical-align: top;
      font-size: 13px;
    }}
    th {{ color: var(--muted); }}
    ol {{ padding-left: 22px; }}
  </style>
</head>
<body>
  <header>
    <h1>{html.escape(summary["title"])}</h1>
    <div class="meta">Remote project: <code>{html.escape(summary["remote_project_path"])}</code></div>
    <div class="status-grid">
      <div class="status"><strong>Editor Play Mode</strong><span class="good">{html.escape(str(summary["editor_validation_message"]))}</span></div>
      <div class="status"><strong>Linux Build</strong><span class="good">{html.escape(str(summary["linux_build_succeeded"]))}</span></div>
      <div class="status"><strong>Standalone Runtime</strong><span class="good">{html.escape(str(summary["standalone_runtime_status"]))}</span></div>
      {refresh_cards}
    </div>
  </header>
  <main>
    <h2>Playable Product View</h2>
    <img class="hero" src="screenshots/unity_product_scene.png" alt="Unity Metroidvania product screenshot">

    {runtime_screenshot_html}

    {refresh_section}

    <h2>Generated Sprite Assets</h2>
    <div class="sprites">{''.join(sprite_cards)}</div>

    <h2>Validated Critical Path</h2>
    <ol>{event_items}</ol>

    <h2>Standalone Build Matrix</h2>
    <table>
      <thead><tr><th>Variant</th><th>Build</th><th>Size</th><th>Output</th></tr></thead>
      <tbody>{''.join(build_rows)}</tbody>
    </table>

    <h2>Standalone Runtime Caveat</h2>
    <pre>{standalone_evidence}</pre>
  </main>
</body>
</html>
"""


def main() -> None:
    ROOT.mkdir(parents=True, exist_ok=True)
    summary = build_summary()
    (ROOT / "pipeline_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    html_text = build_html(summary)
    (ROOT / "review_packet.html").write_text(html_text, encoding="utf-8")
    (ROOT / "release_review.html").write_text(html_text, encoding="utf-8")
    release_manifest = {
        "title": summary["title"],
        "remote_project_path": summary["remote_project_path"],
        "local_artifact_root": summary["local_artifact_root"],
        "editor_playmode_validated": summary["editor_playmode_validated"],
        "linux_build_succeeded": summary["linux_build_succeeded"],
        "standalone_product_runtime_passed": summary["standalone_product_runtime_passed"],
        "standalone_runtime_status": summary["standalone_runtime_status"],
        "latest_runtime_refresh": summary["latest_runtime_refresh"],
        "review_page": str(ROOT / "release_review.html"),
        "quality_boundary": "Verified research-demo microgame; visual polish and commercial quality remain out of scope.",
    }
    (ROOT / "release_manifest.json").write_text(json.dumps(release_manifest, indent=2), encoding="utf-8")
    print(ROOT / "release_review.html")


if __name__ == "__main__":
    main()
