#!/usr/bin/env python3
"""Validate that the Unity target consumes Stage 5/6 assets as Unity assets.

This catches the regression where rich generated sprite sheets existed on disk
but the Unity product collapsed each sheet to one static cropped frame.
"""

from __future__ import annotations

import argparse
import json
import struct
import zlib
from pathlib import Path


REQUIRED_PIPELINE_IMAGES = {
    "player_sheet.png": (1024, 32),
    "enemy_patrol_sheet.png": (640, 32),
    "enemy_flyer_sheet.png": (640, 32),
    "enemy_stalker_sheet.png": (640, 32),
    "tile_panel.png": (384, 64),
    "background_panel.png": (1280, 720),
    "parallax_far.png": (1280, 720),
    "parallax_mid.png": (1280, 720),
    "foreground_props.png": (1280, 720),
}


ACTOR_SHEET_SPECS = {
    "player_sheet.png": (32, 32, 32),
    "enemy_patrol_sheet.png": (32, 32, 20),
    "enemy_flyer_sheet.png": (32, 32, 20),
    "enemy_stalker_sheet.png": (32, 32, 20),
}


def png_size(path: Path) -> tuple[int, int] | None:
    data = path.read_bytes()[:24]
    if len(data) < 24 or data[:8] != b"\x89PNG\r\n\x1a\n":
        return None
    return struct.unpack(">II", data[16:24])


def png_rgba(path: Path) -> tuple[int, int, list[tuple[int, int, int, int]]] | None:
    data = path.read_bytes()
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        return None
    offset = 8
    width = height = bit_depth = color_type = 0
    compressed = bytearray()
    while offset + 8 <= len(data):
        length = struct.unpack(">I", data[offset:offset + 4])[0]
        chunk_type = data[offset + 4:offset + 8]
        chunk = data[offset + 8:offset + 8 + length]
        offset += 12 + length
        if chunk_type == b"IHDR":
            width, height, bit_depth, color_type, _, _, _ = struct.unpack(">IIBBBBB", chunk)
        elif chunk_type == b"IDAT":
            compressed.extend(chunk)
        elif chunk_type == b"IEND":
            break
    if width <= 0 or height <= 0 or bit_depth != 8 or color_type != 6:
        return None
    channels = 4
    row_bytes = width * channels
    raw = zlib.decompress(bytes(compressed))
    rows: list[bytearray] = []
    position = 0

    def paeth(left: int, up: int, upper_left: int) -> int:
        estimate = left + up - upper_left
        distances = (abs(estimate - left), abs(estimate - up), abs(estimate - upper_left))
        if distances[0] <= distances[1] and distances[0] <= distances[2]:
            return left
        return up if distances[1] <= distances[2] else upper_left

    for _ in range(height):
        filter_type = raw[position]
        position += 1
        scanline = bytearray(raw[position:position + row_bytes])
        position += row_bytes
        previous = rows[-1] if rows else bytearray(row_bytes)
        reconstructed = bytearray(row_bytes)
        for index, value in enumerate(scanline):
            left = reconstructed[index - channels] if index >= channels else 0
            up = previous[index] if index < len(previous) else 0
            upper_left = previous[index - channels] if index >= channels and index - channels < len(previous) else 0
            if filter_type == 0:
                reconstructed[index] = value
            elif filter_type == 1:
                reconstructed[index] = (value + left) & 0xFF
            elif filter_type == 2:
                reconstructed[index] = (value + up) & 0xFF
            elif filter_type == 3:
                reconstructed[index] = (value + ((left + up) // 2)) & 0xFF
            elif filter_type == 4:
                reconstructed[index] = (value + paeth(left, up, upper_left)) & 0xFF
            else:
                return None
        rows.append(reconstructed)
    pixels = []
    for row in rows:
        for x in range(width):
            base = x * channels
            pixels.append((row[base], row[base + 1], row[base + 2], row[base + 3]))
    return width, height, pixels


def actor_alpha_metrics(path: Path, frame_width: int, frame_height: int, frame_count: int) -> dict[str, object]:
    decoded = png_rgba(path)
    if not decoded:
        return {"valid_png": False, "passed": False}
    width, height, pixels = decoded
    frame_reports = []
    for frame in range(frame_count):
        nontransparent = 0
        border = 0
        row_opaque_counts = [0] * frame_height
        min_x = frame_width
        min_y = frame_height
        max_x = -1
        max_y = -1
        for y in range(frame_height):
            for local_x in range(frame_width):
                alpha = pixels[y * width + frame * frame_width + local_x][3]
                if alpha <= 16:
                    continue
                nontransparent += 1
                row_opaque_counts[y] += 1
                if local_x == 0 or local_x == frame_width - 1 or y == 0 or y == frame_height - 1:
                    border += 1
                min_x = min(min_x, local_x)
                min_y = min(min_y, y)
                max_x = max(max_x, local_x)
                max_y = max(max_y, y)
        bbox_area = (max_x - min_x + 1) * (max_y - min_y + 1) if nontransparent else 0
        bbox_width = max_x - min_x + 1 if nontransparent else 0
        bbox_height = max_y - min_y + 1 if nontransparent else 0
        edge_rows = max(3, min(7, frame_height // 4))
        top_edge_row_ratio = max(row_opaque_counts[:edge_rows], default=0) / max(1, frame_width)
        bottom_edge_row_ratio = max(row_opaque_counts[-edge_rows:], default=0) / max(1, frame_width)
        frame_reports.append({
            "frame": frame,
            "nontransparent_ratio": round(nontransparent / max(1, frame_width * frame_height), 4),
            "border_opaque_ratio": round(border / max(1, frame_width * 2 + frame_height * 2 - 4), 4),
            "bbox_area_ratio": round(bbox_area / max(1, frame_width * frame_height), 4) if nontransparent else 0,
            "bbox_width_ratio": round(bbox_width / max(1, frame_width), 4) if nontransparent else 0,
            "bbox_height_ratio": round(bbox_height / max(1, frame_height), 4) if nontransparent else 0,
            "bbox_fill_ratio": round(nontransparent / max(1, bbox_area), 4) if nontransparent else 0,
            "top_edge_row_opaque_ratio": round(top_edge_row_ratio, 4),
            "bottom_edge_row_opaque_ratio": round(bottom_edge_row_ratio, 4),
            "edge_horizontal_strip": top_edge_row_ratio >= 0.90 or bottom_edge_row_ratio >= 0.90,
        })
    max_nontransparent = max(float(item["nontransparent_ratio"]) for item in frame_reports)
    max_border = max(float(item["border_opaque_ratio"]) for item in frame_reports)
    max_bbox_area = max(float(item["bbox_area_ratio"]) for item in frame_reports)
    max_bbox_width = max(float(item["bbox_width_ratio"]) for item in frame_reports)
    max_bbox_height = max(float(item["bbox_height_ratio"]) for item in frame_reports)
    max_bbox_fill = max(float(item["bbox_fill_ratio"]) for item in frame_reports)
    max_top_edge_row = max(float(item["top_edge_row_opaque_ratio"]) for item in frame_reports)
    max_bottom_edge_row = max(float(item["bottom_edge_row_opaque_ratio"]) for item in frame_reports)
    bbox_gate = max_bbox_area <= 0.86 and not (max_bbox_fill > 0.92 and max_nontransparent > 0.78)
    scenery_fragment_gate = max(max_top_edge_row, max_bottom_edge_row) < 0.90
    return {
        "valid_png": True,
        "max_nontransparent_ratio": round(max_nontransparent, 4),
        "max_border_opaque_ratio": round(max_border, 4),
        "max_bbox_area_ratio": round(max_bbox_area, 4),
        "max_bbox_width_ratio": round(max_bbox_width, 4),
        "max_bbox_height_ratio": round(max_bbox_height, 4),
        "max_bbox_fill_ratio": round(max_bbox_fill, 4),
        "max_top_edge_row_opaque_ratio": round(max_top_edge_row, 4),
        "max_bottom_edge_row_opaque_ratio": round(max_bottom_edge_row, 4),
        "actor_transparency_gate": max_nontransparent <= 0.70,
        "actor_border_alpha_gate": max_border <= 0.08,
        "actor_bbox_gate": bbox_gate,
        "actor_scenery_fragment_gate": scenery_fragment_gate,
        "moving_square_regression_gate": max_nontransparent <= 0.70 and max_border <= 0.08 and bbox_gate and scenery_fragment_gate,
        "frames": frame_reports,
        "passed": max_nontransparent <= 0.70 and max_border <= 0.08 and bbox_gate and scenery_fragment_gate,
    }


def contains(path: Path, needle: str) -> bool:
    return needle in path.read_text(encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--project", default="unity_product/MetroidvaniaScientistUnity")
    parser.add_argument("--output", default="artifacts/unity_asset_handoff_validation.json")
    args = parser.parse_args()

    project = Path(args.project)
    pipeline_art = project / "Assets" / "PipelineArt"
    builder = project / "Assets" / "Editor" / "MetroidvaniaProductBuilder.cs"
    runtime = project / "Assets" / "Scripts" / "MetroidvaniaProduct.cs"

    checks: list[dict[str, object]] = []

    for name, expected in REQUIRED_PIPELINE_IMAGES.items():
        path = pipeline_art / name
        actual = png_size(path) if path.exists() else None
        checks.append({
            "check": f"pipeline_art:{name}",
            "passed": actual == expected,
            "expected": expected,
            "actual": actual,
        })

    for name, (frame_width, frame_height, frame_count) in ACTOR_SHEET_SPECS.items():
        path = pipeline_art / name
        metrics = actor_alpha_metrics(path, frame_width, frame_height, frame_count) if path.exists() else {"passed": False, "reason": "missing"}
        checks.append({
            "check": f"actor_alpha_gates:{name}",
            "passed": bool(metrics.get("passed")),
            "metrics": {
                "actor_transparency_gate": metrics.get("actor_transparency_gate"),
                "actor_border_alpha_gate": metrics.get("actor_border_alpha_gate"),
                "actor_bbox_gate": metrics.get("actor_bbox_gate"),
                "actor_scenery_fragment_gate": metrics.get("actor_scenery_fragment_gate"),
                "moving_square_regression_gate": metrics.get("moving_square_regression_gate"),
                "max_nontransparent_ratio": metrics.get("max_nontransparent_ratio"),
                "max_border_opaque_ratio": metrics.get("max_border_opaque_ratio"),
                "max_bbox_area_ratio": metrics.get("max_bbox_area_ratio"),
                "max_bbox_width_ratio": metrics.get("max_bbox_width_ratio"),
                "max_bbox_height_ratio": metrics.get("max_bbox_height_ratio"),
                "max_bbox_fill_ratio": metrics.get("max_bbox_fill_ratio"),
                "max_top_edge_row_opaque_ratio": metrics.get("max_top_edge_row_opaque_ratio"),
                "max_bottom_edge_row_opaque_ratio": metrics.get("max_bottom_edge_row_opaque_ratio"),
            },
        })

    static_checks = {
        "unity_imports_full_sprite_sheets": builder.exists() and contains(builder, "LoadPipelineFrames("),
        "unity_no_single_frame_scene_handoff": builder.exists() and contains(builder, "playerFrames") and contains(builder, "enemyPatrolFrames"),
        "unity_uses_extra_enemy_sheets": builder.exists() and contains(builder, "enemyFlyerFrames") and contains(builder, "enemyStalkerFrames"),
        "unity_uses_layered_backgrounds": builder.exists() and contains(builder, "parallaxFar") and contains(builder, "foregroundProps"),
        "unity_skips_opaque_background_overlays": builder.exists() and contains(builder, "CreateBackgroundOverlayIfClean") and contains(builder, "MVS_BACKGROUND_LAYER_SKIPPED"),
        "unity_scales_backgrounds_by_sprite_bounds": builder.exists() and contains(builder, "sprite.bounds.size") and contains(builder, "scale.x / spriteSize.x"),
        "unity_uses_tile_variants": builder.exists() and contains(builder, "tileVariants"),
        "unity_runtime_player_state_animation": runtime.exists() and contains(runtime, "class PlayerSheetAnimator") and contains(runtime, "AnimationState"),
        "unity_runtime_manual_input_latch": runtime.exists() and contains(runtime, "horizontalInput") and contains(runtime, "ReadHorizontalInput"),
        "unity_runtime_safe_input_wrapper": runtime.exists() and contains(runtime, "class MvsInput") and contains(runtime, "KeyDown"),
        "unity_runtime_looping_world_animation": runtime.exists() and contains(runtime, "class LoopingSpriteAnimator"),
        "unity_runtime_camera_follow": runtime.exists() and contains(runtime, "class CameraFollow") and contains(runtime, "EnsureCameraFollowRuntime") and contains(runtime, "camera_dx"),
        "unity_scene_camera_follow_binding": builder.exists() and contains(builder, "AddComponent<CameraFollow>") and contains(builder, "follow.target = player.transform"),
        "unity_runtime_actor_facing_controller": runtime.exists() and contains(runtime, "class ActorFacingVisual") and contains(runtime, "SetFacingSign"),
        "unity_runtime_player_turnback": runtime.exists() and contains(runtime, "class PlayerSheetAnimator") and contains(runtime, "FacingSign") and contains(runtime, "MVS_ACTOR_FACING_CHANGE"),
        "unity_runtime_enemy_turnback": runtime.exists() and contains(runtime, "class PatrolSpriteMover") and contains(runtime, "SetFacingSign(delta > 0f ? 1 : -1)"),
        "unity_runtime_all_actor_head_direction": runtime.exists() and contains(runtime, "EnsureActorFacingVisual") and contains(runtime, "Facing Cue"),
        "unity_editor_manual_movement_smoke_test": builder.exists() and contains(builder, "RunManualMovementSmokeTest") and contains(builder, "manual_input_report.json"),
        "unity_actor_alpha_import_guard": builder.exists() and contains(builder, "ValidateActorAlphaSheetOrFail") and contains(builder, "ACTOR_ALPHA_GATE_FAIL"),
    }
    for check, passed in static_checks.items():
        checks.append({"check": check, "passed": bool(passed)})

    passed = all(bool(item["passed"]) for item in checks)
    report = {
        "passed": passed,
        "project": str(project),
        "checks": checks,
        "engine_branch": "unity",
        "validated_contract": [
            "sprite sheets stay multi-frame in Unity",
            "player/enemy/world animations have runtime components",
            "background/parallax/foreground layers are used",
            "opaque full-scene background layers are skipped instead of stacked",
            "actor sheets have transparent frame backgrounds and Unity rejects moving square regressions",
            "player and enemies have explicit directional facing/head-turn runtime behavior",
            "camera follows the player and exposes camera_dx runtime evidence",
            "tile sheet is treated as variants rather than one stretched crop",
        ],
    }
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2, sort_keys=True), encoding="utf-8")
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0 if passed else 2


if __name__ == "__main__":
    raise SystemExit(main())
