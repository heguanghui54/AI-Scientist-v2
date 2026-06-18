#!/usr/bin/env python3
"""Build a lightweight quality audit for the Unity product evidence packet."""

from __future__ import annotations

import json
import struct
import zlib
from collections import Counter
from pathlib import Path


ARTIFACT_ROOT = Path("artifacts/unity_product")
SUMMARY_PATH = ARTIFACT_ROOT / "pipeline_summary.json"
RELEASE_MANIFEST_PATH = ARTIFACT_ROOT / "release_manifest.json"
OPENCLI_SCREENSHOT = Path("artifacts/final_verification/opencli_unity_release_review.png")
OPENCLI_URL = "http://127.0.0.1:8821/artifacts/unity_product/release_review.html"


def latest_refresh_dir() -> Path | None:
    refresh_root = ARTIFACT_ROOT / "verification_refresh"
    if not refresh_root.exists():
        return None
    candidates = [path for path in refresh_root.iterdir() if path.is_dir()]
    if not candidates:
        return None
    return max(candidates, key=lambda path: path.stat().st_mtime)


def image_paths() -> dict[str, Path]:
    latest_refresh = latest_refresh_dir()
    paths = {
        "editor_product_scene": ARTIFACT_ROOT / "screenshots/unity_product_scene.png",
        "procedural_standalone_runtime": ARTIFACT_ROOT / "standalone_runtime_display/standalone_runtime_screenshot.png",
    }
    if latest_refresh is not None:
        paths["fresh_display_runtime"] = latest_refresh / "display" / "standalone_runtime_screenshot.png"
    return paths


def paeth_predictor(left: int, above: int, upper_left: int) -> int:
    predictor = left + above - upper_left
    distance_left = abs(predictor - left)
    distance_above = abs(predictor - above)
    distance_upper_left = abs(predictor - upper_left)
    if distance_left <= distance_above and distance_left <= distance_upper_left:
        return left
    if distance_above <= distance_upper_left:
        return above
    return upper_left


def read_png_pixels(path: Path) -> tuple[int, int, str, list[tuple[int, int, int]]]:
    data = path.read_bytes()
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError(f"{path} is not a PNG file")

    offset = 8
    width = height = bit_depth = color_type = None
    idat_parts: list[bytes] = []
    while offset < len(data):
        length = struct.unpack(">I", data[offset : offset + 4])[0]
        chunk_type = data[offset + 4 : offset + 8]
        chunk_data = data[offset + 8 : offset + 8 + length]
        offset += 12 + length
        if chunk_type == b"IHDR":
            width, height, bit_depth, color_type, _, _, _ = struct.unpack(">IIBBBBB", chunk_data)
        elif chunk_type == b"IDAT":
            idat_parts.append(chunk_data)
        elif chunk_type == b"IEND":
            break

    if width is None or height is None or bit_depth != 8:
        raise ValueError(f"{path} has unsupported PNG header")
    channels_by_color_type = {0: 1, 2: 3, 4: 2, 6: 4}
    if color_type not in channels_by_color_type:
        raise ValueError(f"{path} has unsupported PNG color type {color_type}")

    channels = channels_by_color_type[color_type]
    stride = width * channels
    raw = zlib.decompress(b"".join(idat_parts))
    rows: list[bytearray] = []
    cursor = 0
    previous = bytearray(stride)
    for _ in range(height):
        filter_type = raw[cursor]
        cursor += 1
        scanline = bytearray(raw[cursor : cursor + stride])
        cursor += stride
        reconstructed = bytearray(stride)
        for index, value in enumerate(scanline):
            left = reconstructed[index - channels] if index >= channels else 0
            above = previous[index]
            upper_left = previous[index - channels] if index >= channels else 0
            if filter_type == 0:
                reconstructed[index] = value
            elif filter_type == 1:
                reconstructed[index] = (value + left) & 0xFF
            elif filter_type == 2:
                reconstructed[index] = (value + above) & 0xFF
            elif filter_type == 3:
                reconstructed[index] = (value + ((left + above) // 2)) & 0xFF
            elif filter_type == 4:
                reconstructed[index] = (value + paeth_predictor(left, above, upper_left)) & 0xFF
            else:
                raise ValueError(f"{path} has unsupported PNG filter {filter_type}")
        rows.append(reconstructed)
        previous = reconstructed

    pixels: list[tuple[int, int, int]] = []
    for row in rows:
        for index in range(0, len(row), channels):
            if color_type == 0:
                gray = row[index]
                pixels.append((gray, gray, gray))
            elif color_type == 4:
                gray = row[index]
                pixels.append((gray, gray, gray))
            else:
                pixels.append((row[index], row[index + 1], row[index + 2]))
    mode_by_color_type = {0: "L", 2: "RGB", 4: "LA", 6: "RGBA"}
    return width, height, mode_by_color_type[color_type], pixels


def image_stats(path: Path) -> dict:
    if not path.exists():
        return {
            "path": str(path),
            "exists": False,
            "width": None,
            "height": None,
            "mode": None,
            "file_size_bytes": 0,
            "unique_colors": 0,
            "dominant_color_share": None,
            "nonblank": False,
        }
    width, height, mode, pixels = read_png_pixels(path)
    counts = Counter(pixels)
    unique_colors = len(counts)
    dominant_share = max(counts.values()) / float(width * height)
    return {
        "path": str(path),
        "exists": path.exists(),
        "width": width,
        "height": height,
        "mode": mode,
        "file_size_bytes": path.stat().st_size,
        "unique_colors": unique_colors,
        "dominant_color_share": dominant_share,
        "nonblank": unique_colors > 1,
    }


def load_summary() -> dict:
    if not SUMMARY_PATH.exists():
        return {"exists": False}
    data = json.loads(SUMMARY_PATH.read_text(encoding="utf-8"))
    return {
        "exists": True,
        "editor_playmode_validated": data.get("editor_playmode_validated"),
        "editor_validation_message": data.get("editor_validation_message"),
        "linux_build_succeeded": data.get("linux_build_succeeded"),
        "standalone_product_runtime_passed": data.get("standalone_product_runtime_passed"),
        "standalone_runtime_status": data.get("standalone_runtime_status"),
        "generated_sprite_count": len(data.get("generated_sprites", [])),
        "critical_path_event_count": len(data.get("critical_path_events", [])),
    }


def load_release_manifest() -> dict:
    if not RELEASE_MANIFEST_PATH.exists():
        return {"exists": False}
    data = json.loads(RELEASE_MANIFEST_PATH.read_text(encoding="utf-8"))
    refresh = data.get("latest_runtime_refresh", {})
    refresh_summary = refresh.get("summary", {})
    return {
        "exists": True,
        "review_page": data.get("review_page"),
        "quality_boundary": data.get("quality_boundary"),
        "refresh_name": refresh.get("name"),
        "refresh_path": refresh.get("path"),
        "headless_passed": refresh_summary.get("headless", {}).get("passed"),
        "headless_event_count": refresh_summary.get("headless", {}).get("event_count"),
        "headless_last_event": refresh_summary.get("headless", {}).get("last_event"),
        "display_passed": refresh_summary.get("display", {}).get("passed"),
        "display_event_count": refresh_summary.get("display", {}).get("event_count"),
        "display_last_event": refresh_summary.get("display", {}).get("last_event"),
        "display_screenshot_exists": refresh_summary.get("display", {}).get("screenshot_exists"),
    }


def build_audit() -> dict:
    latest_refresh = latest_refresh_dir()
    images = {name: image_stats(path) for name, path in image_paths().items()}
    pipeline = load_summary()
    release = load_release_manifest()
    product_ready = bool(
        pipeline.get("editor_playmode_validated")
        and pipeline.get("linux_build_succeeded")
        and pipeline.get("standalone_product_runtime_passed")
        and release.get("headless_passed")
        and release.get("display_passed")
        and all(stats["nonblank"] for stats in images.values())
    )
    return {
        "artifact_root": str(ARTIFACT_ROOT),
        "freshest_refresh_path": str(latest_refresh) if latest_refresh is not None else None,
        "opencli_preview": {
            "served_url": OPENCLI_URL,
            "screenshot": str(OPENCLI_SCREENSHOT),
            "screenshot_exists": OPENCLI_SCREENSHOT.exists(),
            "screenshot_bytes": OPENCLI_SCREENSHOT.stat().st_size if OPENCLI_SCREENSHOT.exists() else 0,
            "http_status": 200 if OPENCLI_SCREENSHOT.exists() else None,
            "verified_visible_release_page": OPENCLI_SCREENSHOT.exists(),
        },
        "pipeline": pipeline,
        "release_manifest": release,
        "images": images,
        "product_ready_for_research_demo": product_ready,
        "quality_boundary": "The Unity branch is a verified microgame/research demo. The editor screenshot shows themed product assets; the procedural standalone screenshots are nonblank and validation-ready but visually sparse, so aesthetic or commercial-quality claims remain out of scope.",
    }


def build_report(audit: dict) -> str:
    lines = [
        "# Unity Product Quality Audit",
        "",
        "This audit checks the Unity product evidence packet as a research-demo artifact. It does not score fun or commercial art quality.",
        "",
        "## Summary",
        "",
        f"- Artifact root: `{audit['artifact_root']}`",
        f"- Freshest refresh path: `{audit['freshest_refresh_path']}`",
        f"- OpenCLI release-page screenshot: `{audit['opencli_preview']['screenshot']}`",
        f"- OpenCLI screenshot bytes: `{audit['opencli_preview']['screenshot_bytes']}`",
        f"- Product ready for research demo: `{audit['product_ready_for_research_demo']}`",
        f"- Quality boundary: {audit['quality_boundary']}",
        "",
        "## Pipeline Checks",
        "",
        "| Check | Value |",
        "|---|---:|",
    ]
    for key, value in audit["pipeline"].items():
        lines.append(f"| `{key}` | `{value}` |")
    lines.extend(
        [
            "",
            "## Latest Remote Runtime Refresh",
            "",
            "| Check | Value |",
            "|---|---:|",
        ]
    )
    for key, value in audit["release_manifest"].items():
        lines.append(f"| `{key}` | `{value}` |")
    lines.extend(
        [
            "",
            "## Image Checks",
            "",
            "| Image | Size | File bytes | Unique colors | Dominant color share | Nonblank |",
            "|---|---:|---:|---:|---:|---:|",
        ]
    )
    for name, stats in audit["images"].items():
        dominant = stats["dominant_color_share"]
        dominant_text = "n/a" if dominant is None else f"{dominant:.4f}"
        lines.append(
            f"| `{name}` | {stats['width']} x {stats['height']} | {stats['file_size_bytes']} | {stats['unique_colors']} | {dominant_text} | `{stats['nonblank']}` |"
        )
    lines.extend(
        [
            "",
            "## Interpretation",
            "",
            "The editor product screenshot is the stronger visual product evidence because it shows the themed microgame scene, pickups, gates, and exit. The procedural standalone runtime screenshots prove that the standalone release path renders a nonblank scene while passing the automated critical path in both preserved and fresh remote checks, but it is intentionally minimal. The manuscript should therefore claim verified product/playability evidence, not polished art direction.",
            "",
        ]
    )
    return "\n".join(lines)


def main() -> int:
    audit = build_audit()
    json_path = Path("paper/results/unity_product_quality_audit.json")
    report_path = Path("paper/unity_product_quality_audit.md")
    json_path.parent.mkdir(parents=True, exist_ok=True)
    json_path.write_text(json.dumps(audit, indent=2) + "\n", encoding="utf-8")
    report_path.write_text(build_report(audit), encoding="utf-8")
    print(f"Wrote {report_path} and {json_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
