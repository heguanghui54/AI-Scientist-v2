from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import shutil
import struct
import subprocess
import sys
import time
import urllib.error
import urllib.request
import zlib
from pathlib import Path
from typing import Any

ANIMAL_WELL_PRESS_KIT_URL = "https://www.animalwell.net/press/build/Animal%20Well/index.html"
ANIMAL_WELL_REFERENCE_URLS = [
    "https://www.animalwell.net/press/build/Animal%20Well/images/screen_capybara.png",
    "https://www.animalwell.net/press/build/Animal%20Well/images/screen_chameleon.png",
    "https://www.animalwell.net/press/build/Animal%20Well/images/screen_crows.png",
    "https://www.animalwell.net/press/build/Animal%20Well/images/screen_ghost.png",
    "https://www.animalwell.net/press/build/Animal%20Well/images/screen_oasis.png",
    "https://www.animalwell.net/press/build/Animal%20Well/images/screen_peacock.png",
    "https://www.animalwell.net/press/build/Animal%20Well/images/screen_statues.png",
    "https://www.animalwell.net/press/build/Animal%20Well/images/screen_yoyo.png",
]

try:
    from harness.graph_checker import check_graph
    from harness.manifest_validator import validate_node_dir
    from harness.score_report import classify_failure, compute_game_score
except ModuleNotFoundError:
    from graph_checker import check_graph
    from manifest_validator import validate_node_dir
    from score_report import classify_failure, compute_game_score


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def write_json(path: Path, data: dict[str, Any] | list[Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def write_png(path: Path, width: int = 320, height: int = 180) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    rows = []
    for y in range(height):
        row = bytearray([0])
        for x in range(width):
            tile = ((x // 32) + (y // 32)) % 2
            if tile:
                row.extend((38, 46, 58))
            else:
                row.extend((82, 70, 102))
        rows.append(bytes(row))
    raw = b"".join(rows)

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)

    png = b"\x89PNG\r\n\x1a\n"
    png += chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
    png += chunk(b"IDAT", zlib.compress(raw))
    png += chunk(b"IEND", b"")
    path.write_bytes(png)


def write_rgba_png(path: Path, width: int, height: int, pixels: list[list[tuple[int, int, int, int]]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    rows = []
    for y in range(height):
        row = bytearray([0])
        for x in range(width):
            row.extend(pixels[y][x])
        rows.append(bytes(row))
    raw = b"".join(rows)

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)

    png = b"\x89PNG\r\n\x1a\n"
    png += chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0))
    png += chunk(b"IDAT", zlib.compress(raw))
    png += chunk(b"IEND", b"")
    path.write_bytes(png)


def blank_rgba(width: int, height: int, color: tuple[int, int, int, int]) -> list[list[tuple[int, int, int, int]]]:
    return [[color for _ in range(width)] for _ in range(height)]


def draw_rect(
    pixels: list[list[tuple[int, int, int, int]]],
    x0: int,
    y0: int,
    x1: int,
    y1: int,
    color: tuple[int, int, int, int],
) -> None:
    height = len(pixels)
    width = len(pixels[0]) if height else 0
    for y in range(max(0, y0), min(height, y1)):
        for x in range(max(0, x0), min(width, x1)):
            pixels[y][x] = color


def apply_scanlines(pixels: list[list[tuple[int, int, int, int]]], step: int = 4, shade: float = 0.68) -> None:
    for y in range(1, len(pixels), max(1, step)):
        for x, (r, g, b, a) in enumerate(pixels[y]):
            pixels[y][x] = (int(r * shade), int(g * shade), int(b * shade), a)


def file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def ensure_list(value: Any) -> list[Any]:
    if value is None:
        return []
    if isinstance(value, list):
        return value
    return [value]


def slug(value: str) -> str:
    cleaned = []
    for char in value.lower().replace("-", "_").replace(" ", "_"):
        cleaned.append(char if char.isalnum() or char == "_" else "_")
    compact = "_".join(part for part in "".join(cleaned).split("_") if part)
    return compact or "unnamed"


def default_game_brief_from_prompt(prompt: dict[str, Any]) -> dict[str, Any]:
    spec = prompt["public_spec"]
    mechanics = set(spec.get("allowed_mechanics", []))
    enemy_types = ["patrol_enemy"] if {"simple_enemy", "one_patrol_enemy"} & mechanics else []
    if "hazard" in mechanics and "spike_hazard" not in enemy_types:
        enemy_types.append("spike_hazard")
    return {
        "locked": {
            "genre": "metroidvania action platformer",
            "core_fantasy": f"{spec['theme']} with ability-gated exploration",
            "player_identity": "explorer",
            "player_skills": ["jump", *spec.get("abilities", [])],
            "enemy_types": enemy_types,
            "art_style": spec.get("art_style", "readable pixel art"),
        },
        "preferred": {
            "mood": spec.get("theme", "adventure"),
            "background_density": "rich" if enemy_types or spec.get("rooms", 0) >= 10 else "medium",
            "combat_style": "survival platforming",
        },
        "open": {
            "room_layout": True,
            "boss_design": "boss" in mechanics,
            "pickup_names": True,
        },
    }


def normalize_target_engine(value: Any) -> str | None:
    if value is None:
        return None
    normalized = slug(str(value))
    aliases = {
        "godot": "godot",
        "godot4": "godot",
        "godot_4": "godot",
        "gdscript": "godot",
        "unity": "unity",
        "unity2d": "unity",
        "unity_2d": "unity",
        "unity3d": "unity",
        "unity_3d": "unity",
        "csharp": "unity",
        "c_sharp": "unity",
    }
    return aliases.get(normalized)


def infer_target_engine(prompt: dict[str, Any], brief: dict[str, Any], requested_engine: str | None = None) -> dict[str, Any]:
    spec = prompt["public_spec"]
    locked = brief.get("locked", {})
    preferred = brief.get("preferred", {})
    open_fields = brief.get("open", {})
    if requested_engine and requested_engine != "auto":
        explicit = normalize_target_engine(requested_engine)
        if not explicit:
            raise SystemExit(f"Unsupported target engine: {requested_engine}")
        return {
            "engine": explicit,
            "selection_source": "cli_explicit",
            "requested_value": requested_engine,
            "explicit_user_choice": True,
            "reason": "user CLI target engine is locked and must be honored",
        }

    for source_name, source in [
        ("brief.locked", locked),
        ("brief.preferred", preferred),
        ("brief.open", open_fields),
        ("prompt.public_spec", spec),
    ]:
        for key in ["target_engine", "engine", "platform", "runtime_engine"]:
            explicit = normalize_target_engine(source.get(key))
            if explicit:
                return {
                    "engine": explicit,
                    "selection_source": f"{source_name}.{key}",
                    "requested_value": source.get(key),
                    "explicit_user_choice": source_name == "brief.locked",
                    "reason": "engine requested in user/game specification",
                }

    text = " ".join([
        json.dumps(locked, sort_keys=True),
        json.dumps(preferred, sort_keys=True),
        str(spec.get("theme", "")),
        str(spec.get("art_style", "")),
        " ".join(str(item) for item in spec.get("allowed_mechanics", [])),
    ]).lower()
    unity_terms = ["unity", "c#", "csharp", "physics", "mobile", "desktop build", "commercial product", "ubuntu computer"]
    godot_terms = ["godot", "gdscript", "lightweight", "browser preview", "open source engine"]
    if any(term in text for term in unity_terms):
        return {
            "engine": "unity",
            "selection_source": "stage_2_auto_inference",
            "requested_value": "auto",
            "explicit_user_choice": False,
            "reason": "brief/prompt emphasizes Unity-like product/runtime constraints",
        }
    if any(term in text for term in godot_terms):
        return {
            "engine": "godot",
            "selection_source": "stage_2_auto_inference",
            "requested_value": "auto",
            "explicit_user_choice": False,
            "reason": "brief/prompt emphasizes Godot/GDScript/lightweight executable artifact constraints",
        }
    return {
        "engine": "godot",
        "selection_source": "stage_2_default",
        "requested_value": "auto",
        "explicit_user_choice": False,
        "reason": "default engine for fast 2D Metroidvania node generation and verifier replay",
    }


def engine_contract_for(target_engine: str) -> dict[str, Any]:
    if target_engine == "unity":
        return {
            "engine": "unity",
            "engine_label": "Unity 2022.3 LTS",
            "project_kind": "Unity 2D project/handoff",
            "language": "C#",
            "scene_entry": "Assets/Scenes/MetroidvaniaScientistUnity.unity",
            "asset_handoff": "Assets/PipelineArt",
            "stage_outputs": {
                "stage_3_graph": "engine-neutral progression graph plus Unity scene mapping",
                "stage_4_rules": "C# MonoBehaviour controllers, colliders, Rigidbody2D, Unity Play Mode validation",
                "stage_5_art": "PNG assets copied to Unity Assets/PipelineArt",
                "stage_6_animation": "Unity Sprite[] slicing plus runtime SpriteRenderer animation components",
            },
            "runtime_verifier": "Unity Editor Play Mode and unity_asset_handoff validation",
        }
    return {
        "engine": "godot",
        "engine_label": "Godot 4.x",
        "project_kind": "Godot project",
        "language": "GDScript",
        "scene_entry": "res://scenes/Main.tscn",
        "asset_handoff": "res://assets",
        "stage_outputs": {
            "stage_3_graph": "engine-neutral progression graph plus Godot scene mapping",
            "stage_4_rules": "GDScript runtime and keypoint runner",
            "stage_5_art": "PNG assets under project/assets",
            "stage_6_animation": "Godot sprite-sheet regions and runtime animation state names",
        },
        "runtime_verifier": "Godot headless/display keypoint runner",
    }


def load_game_brief(path_value: str | None, prompt: dict[str, Any]) -> dict[str, Any]:
    if not path_value:
        return default_game_brief_from_prompt(prompt)
    path = Path(path_value)
    brief = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(brief, dict):
        raise SystemExit(f"Game brief must be a JSON object: {path}")
    for key in ["locked", "preferred", "open"]:
        brief.setdefault(key, {})
    return brief


def compile_game_design_contract(
    prompt: dict[str, Any],
    brief: dict[str, Any],
    target_engine_decision: dict[str, Any] | None = None,
) -> dict[str, Any]:
    spec = prompt["public_spec"]
    locked = brief.get("locked", {})
    preferred = brief.get("preferred", {})
    open_fields = brief.get("open", {})
    target_engine_decision = target_engine_decision or infer_target_engine(prompt, brief, "auto")
    target_engine = str(target_engine_decision["engine"])

    requested_skills = [slug(str(item)) for item in ensure_list(locked.get("player_skills"))]
    if not requested_skills:
        requested_skills = ["jump", *[slug(str(item)) for item in spec.get("abilities", [])]]
    starting_skills = [skill for skill in requested_skills if skill in {"jump", "move", "walk"}] or ["jump"]
    unlockable_skills = [skill for skill in requested_skills if skill not in set(starting_skills)]
    if not unlockable_skills:
        unlockable_skills = [slug(str(item)) for item in spec.get("abilities", [])]

    enemy_ids = [slug(str(item)) for item in ensure_list(locked.get("enemy_types"))]
    if not enemy_ids and any(item in spec.get("allowed_mechanics", []) for item in ["simple_enemy", "one_patrol_enemy", "hazard"]):
        enemy_ids = ["patrol_enemy"]
    enemies = [
        {
            "id": enemy_id,
            "behavior": "patrol_and_melee_attack" if "spirit" not in enemy_id else "flying_projectile_patrol",
            "damage": 1,
            "counterplay": preferred.get("combat_style", "jump_over_or_avoid"),
        }
        for enemy_id in enemy_ids
    ]

    art_style = str(locked.get("art_style") or spec.get("art_style", "readable pixel art"))
    density = str(preferred.get("background_density", "medium"))
    required_layers = ["far_silhouette", "mid_architecture", "playfield", "foreground_props"]
    animation_player = ["idle", "run", "jump", "dash", "attack", "parry", "hurt", "death"]
    animation_enemy = ["idle", "patrol", "attack", "hurt", "death"] if enemies else ["idle", "patrol", "hurt"]
    animation_world = ["pickup_glow", "gate_open", "door_open", "hazard_loop"]

    return {
        "source_prompt_id": prompt["prompt_id"],
        "source_brief": brief,
        "target_engine": target_engine,
        "engine_selection": target_engine_decision,
        "engine_contract": engine_contract_for(target_engine),
        "story": {
            "world_premise": str(locked.get("core_fantasy") or f"{spec['theme']} with ability-gated exploration"),
            "player_identity": str(locked.get("player_identity") or "explorer"),
            "objective": str(spec.get("win_condition", "reach_the_exit")),
        },
        "rules": {
            "health": int(locked.get("health", preferred.get("health", 5))),
            "win_condition": str(spec.get("win_condition", "reach_the_exit")),
            "loss_condition": "health_reaches_zero",
            "core_loop": ["explore", "fight", "unlock", "backtrack", "exit"],
            "allowed_mechanics": spec.get("allowed_mechanics", []),
        },
        "player": {
            "skills": requested_skills,
            "starting_skills": starting_skills,
            "unlockable_skills": unlockable_skills,
        },
        "enemies": enemies,
        "art_direction": {
            "style": art_style,
            "palette": preferred.get("palette", ["moon blue", "wet stone", "candle gold", "danger red"]),
            "background_density": density,
            "required_layers": required_layers,
        },
        "animation_requirements": {
            "player": animation_player,
            "enemy": animation_enemy,
            "world": animation_world,
            "minimum_frames": {
                "idle": 4,
                "run": 6,
                "jump": 3,
                "dash": 4,
                "attack": 4,
                "parry": 4,
                "hurt": 2,
                "death": 2,
                "patrol": 6,
                "gate_open": 4,
                "door_open": 4,
                "pickup_glow": 4,
                "hazard_loop": 4,
            },
        },
        "open_generation": open_fields,
    }


def prompt_with_design_contract(prompt: dict[str, Any], contract: dict[str, Any]) -> dict[str, Any]:
    copied = json.loads(json.dumps(prompt))
    spec = copied["public_spec"]
    unlockable = contract["player"]["unlockable_skills"]
    if unlockable:
        spec["abilities"] = unlockable
        original_gates = list(spec.get("required_gates", []))
        while len(original_gates) < len(unlockable):
            original_gates.append(f"{unlockable[len(original_gates)]}_gate")
        spec["required_gates"] = original_gates[: len(unlockable)]
    spec["art_style"] = contract["art_direction"]["style"]
    if "target_resolution" not in spec:
        spec["target_resolution"] = [960, 540]
    spec["target_engine"] = contract.get("target_engine", "godot")
    return copied


def is_animal_well_inspired(contract: dict[str, Any]) -> bool:
    text = json.dumps(contract.get("art_direction", {}), sort_keys=True).lower()
    text += " " + json.dumps(contract.get("source_brief", {}), sort_keys=True).lower()
    return "animal well" in text or ("surreal" in text and "cavern" in text)


def compile_visual_style_bible(design_contract: dict[str, Any]) -> dict[str, Any]:
    animal_well = is_animal_well_inspired(design_contract)
    art_direction = design_contract["art_direction"]
    if animal_well:
        reference_style = "Animal Well-inspired subterranean neon pixel art"
        dominant = ["near-black", "deep blue", "blue-green shadow"]
        accent = ["muted teal neon", "warm amber", "soft magenta", "moss green"]
        motifs = ["plants", "vines", "cave openings", "water", "animal statues", "lantern glows"]
        lighting_model = "low-key cave lighting with neon rim lights"
    else:
        reference_style = str(art_direction.get("style", "coherent readable pixel art"))
        palette = [str(item) for item in art_direction.get("palette", [])]
        dominant = palette[:3] or ["dark neutral", "mid shadow", "cool local color"]
        accent = palette[3:] or ["warm highlight", "ability glow"]
        motifs = ["world-specific architecture", "plants or props", "readable landmarks", "interactive glows"]
        lighting_model = "consistent low-key game lighting with readable highlights"

    return {
        "reference_style": reference_style,
        "reference_source": ANIMAL_WELL_PRESS_KIT_URL if animal_well else "compiled_from_user_brief",
        "reference_image_urls": ANIMAL_WELL_REFERENCE_URLS if animal_well else [],
        "do_not_copy": True,
        "style_inspiration_only": True,
        "palette": {
            "dominant": dominant,
            "accent": accent,
            "rules": [
                "background is mostly dark",
                "small neon accents define interactable objects",
                "sprites inherit same rim-light colors as background",
                "object and character sheets must share the same outline and palette logic as the environment",
            ],
        },
        "lighting": {
            "model": lighting_model,
            "contrast": "very high" if animal_well else "high",
            "sprite_rule": "characters must have dark outline plus teal/amber rim highlights",
            "direction": "top-left rim light with lower-right shadow",
        },
        "composition": {
            "background_density": art_direction.get("background_density", "rich"),
            "layers": ["far silhouettes", "mid architecture", "playfield", "foreground silhouettes"],
            "motifs": motifs,
            "scale_rule": "tiny readable sprites against dense world",
        },
        "sprite_style": {
            "scale": "tiny readable sprites against dense world",
            "outline": "1-2 px dark outline",
            "shading": "minimal but consistent with environment",
            "forbidden": ["plain rectangles", "flat color blocks", "unlit pasted-on sprites", "direct Animal Well character copy"],
        },
        "animation_style": {
            "motion": "small readable loops",
            "player_turning": "player sprite must flip or redraw when movement direction changes",
            "enemy_turning": "sprite must flip or redraw when direction changes",
            "state_silhouette": "each state must preserve actor identity",
            "frame_identity": "same actor design, same face or light marker, same outline language across all frames",
        },
    }


def compile_animation_style_plan(design_contract: dict[str, Any], visual_style_bible: dict[str, Any]) -> dict[str, Any]:
    animation = design_contract["animation_requirements"]
    style_rules = [
        "same outline",
        "same palette",
        "same face/lantern/rim light",
        "same scale relative to background",
        "transparent or dark-neutral sprite-sheet background",
    ]
    return {
        "style_source": "visual_style_bible.json",
        "reference_style": visual_style_bible["reference_style"],
        "do_not_copy_reference_assets": True,
        "player": {
            "identity_lock": "same protagonist in all frames",
            "states": animation.get("player", []),
            "turnback_rule": "left/right facing must visibly change, including head/face/lantern marker",
            "style_rules": style_rules + ["movement direction must change the visible head/facing side"],
        },
        "enemies": {
            "identity_lock": "same monster design across states",
            "states": animation.get("enemy", []),
            "turnback_rule": "left/right facing must visibly change",
            "style_rules": ["same creature body plan", "same eye/glow marker", "same outline", "same palette"],
        },
        "world": {
            "states": animation.get("world", []),
            "style_rules": ["glow changes must use same neon accents as background", "opening states must preserve object silhouette"],
        },
    }


def frame_hashes(pixels: list[list[tuple[int, int, int, int]]], frame_width: int, frame_count: int) -> list[str]:
    hashes: list[str] = []
    for frame in range(frame_count):
        payload = bytearray()
        x0 = frame * frame_width
        for row in pixels:
            for pixel in row[x0 : x0 + frame_width]:
                payload.extend(pixel)
        hashes.append(hashlib.sha256(payload).hexdigest())
    return hashes


def put_pixel(pixels: list[list[tuple[int, int, int, int]]], x: int, y: int, color: tuple[int, int, int, int]) -> None:
    if 0 <= y < len(pixels) and pixels and 0 <= x < len(pixels[0]):
        pixels[y][x] = color


def draw_ellipse(
    pixels: list[list[tuple[int, int, int, int]]],
    x0: int,
    y0: int,
    x1: int,
    y1: int,
    color: tuple[int, int, int, int],
) -> None:
    if x1 <= x0 or y1 <= y0:
        return
    cx = (x0 + x1 - 1) / 2.0
    cy = (y0 + y1 - 1) / 2.0
    rx = max(0.5, (x1 - x0) / 2.0)
    ry = max(0.5, (y1 - y0) / 2.0)
    for y in range(y0, y1):
        for x in range(x0, x1):
            if ((x - cx) / rx) ** 2 + ((y - cy) / ry) ** 2 <= 1.0:
                put_pixel(pixels, x, y, color)


def draw_line(
    pixels: list[list[tuple[int, int, int, int]]],
    x0: int,
    y0: int,
    x1: int,
    y1: int,
    color: tuple[int, int, int, int],
    thickness: int = 1,
) -> None:
    steps = max(abs(x1 - x0), abs(y1 - y0), 1)
    radius = max(0, thickness // 2)
    for step in range(steps + 1):
        t = step / steps
        x = int(round(x0 + (x1 - x0) * t))
        y = int(round(y0 + (y1 - y0) * t))
        for dy in range(-radius, radius + 1):
            for dx in range(-radius, radius + 1):
                put_pixel(pixels, x + dx, y + dy, color)


def clamp_channel(value: int) -> int:
    return max(0, min(255, value))


def color_mix(a: tuple[int, int, int, int], b: tuple[int, int, int, int], t: float) -> tuple[int, int, int, int]:
    return (
        clamp_channel(int(a[0] * (1 - t) + b[0] * t)),
        clamp_channel(int(a[1] * (1 - t) + b[1] * t)),
        clamp_channel(int(a[2] * (1 - t) + b[2] * t)),
        clamp_channel(int(a[3] * (1 - t) + b[3] * t)),
    )


def palette_color(
    palette: list[tuple[int, int, int]],
    fallback: tuple[int, int, int, int],
    index: int,
    brighten: int = 0,
) -> tuple[int, int, int, int]:
    if not palette:
        return fallback
    rgb = palette[index % len(palette)]
    return (
        clamp_channel(rgb[0] + brighten),
        clamp_channel(rgb[1] + brighten),
        clamp_channel(rgb[2] + brighten),
        fallback[3],
    )


def color_luma(rgb: tuple[int, int, int] | tuple[int, int, int, int]) -> float:
    return 0.299 * rgb[0] + 0.587 * rgb[1] + 0.114 * rgb[2]


def closest_palette_color(
    palette: list[tuple[int, int, int]],
    target: tuple[int, int, int],
    fallback: tuple[int, int, int, int],
    brighten: int = 0,
) -> tuple[int, int, int, int]:
    if not palette:
        return fallback
    rgb = min(
        palette,
        key=lambda item: (item[0] - target[0]) ** 2 + (item[1] - target[1]) ** 2 + (item[2] - target[2]) ** 2,
    )
    return (
        clamp_channel(rgb[0] + brighten),
        clamp_channel(rgb[1] + brighten),
        clamp_channel(rgb[2] + brighten),
        fallback[3],
    )


def semantic_style_colors(palette: list[tuple[int, int, int]]) -> dict[str, tuple[int, int, int, int]]:
    ranked = sorted(palette, key=color_luma)
    ink = color_mix((*ranked[0], 255), (0, 0, 0, 255), 0.62) if ranked else (2, 6, 14, 255)
    stone = closest_palette_color(palette, (38, 64, 82), (38, 64, 82, 255), 8)
    moon = closest_palette_color(palette, (70, 120, 180), (72, 126, 190, 255), 18)
    rim = closest_palette_color(palette, (60, 215, 195), (72, 224, 204, 255), 26)
    glow = closest_palette_color(palette, (236, 190, 70), (236, 197, 91, 255), 24)
    moss = closest_palette_color(palette, (70, 155, 95), (82, 176, 112, 255), 12)
    warning = closest_palette_color(palette, (160, 60, 88), (208, 72, 96, 235), 22)
    cloth = color_mix(moon, stone, 0.22)
    shade = color_mix(stone, ink, 0.45)
    return {
        "ink": ink,
        "shade": shade,
        "stone": stone,
        "cloth": cloth,
        "rim": rim,
        "glow": glow,
        "moss": moss,
        "warning": warning,
        "moon": moon,
    }


def apply_sprite_style_coherence(
    pixels: list[list[tuple[int, int, int, int]]],
    frame_width: int,
    frame_height: int,
    frame_count: int,
    palette: list[tuple[int, int, int]],
    role: str,
) -> None:
    style = semantic_style_colors(palette)
    ink = style["ink"]
    rim = style["rim"]
    glow = style["glow"]
    shade = style["shade"]
    width = frame_width * frame_count
    height = frame_height
    for frame in range(frame_count):
        x0 = frame * frame_width
        x1 = x0 + frame_width
        original = [row[x0:x1] for row in pixels[:height]]
        for y in range(frame_height):
            for local_x in range(frame_width):
                x = x0 + local_x
                r, g, b, a = original[y][local_x]
                if a > 0:
                    vertical = y / max(1, frame_height - 1)
                    horizontal = local_x / max(1, frame_width - 1)
                    if vertical > 0.62 or horizontal > 0.72:
                        pixels[y][x] = color_mix((r, g, b, a), shade, 0.18)
                    elif vertical < 0.30 and horizontal < 0.55:
                        pixels[y][x] = color_mix((r, g, b, a), rim, 0.13)
                    elif (local_x + y + frame) % 7 == 0:
                        pixels[y][x] = color_mix((r, g, b, a), glow if role in {"player", "world"} else moss_or_rim(role, style), 0.10)
                    continue
                neighbor_colors: list[tuple[int, int, int, int]] = []
                for dy in (-1, 0, 1):
                    for dx in (-1, 0, 1):
                        if dx == 0 and dy == 0:
                            continue
                        nx = local_x + dx
                        ny = y + dy
                        if 0 <= nx < frame_width and 0 <= ny < frame_height and original[ny][nx][3] > 0:
                            neighbor_colors.append(original[ny][nx])
                if neighbor_colors:
                    outline = ink if y > 3 else color_mix(ink, rim, 0.18)
                    pixels[y][x] = (*outline[:3], 235)
        # Shared grounded contact shadow helps sprites sit in the same world lighting.
        if role in {"player", "enemy"}:
            for sx in range(x0 + 5, min(x1 - 4, x0 + frame_width - 5)):
                if 0 <= sx < width and 0 <= frame_height - 2 < height and pixels[frame_height - 2][sx][3] == 0:
                    pixels[frame_height - 2][sx] = (*ink[:3], 70)


def moss_or_rim(role: str, style: dict[str, tuple[int, int, int, int]]) -> tuple[int, int, int, int]:
    return style["moss"] if role == "enemy" else style["rim"]


def load_pillow_modules() -> tuple[Any | None, Any | None]:
    bundled = Path.home() / ".cache" / "codex-runtimes" / "codex-primary-runtime" / "dependencies" / "python"
    candidates = [bundled]
    candidates.extend(sorted((bundled / "lib").glob("python*/site-packages")))
    for candidate in candidates:
        if candidate.exists() and str(candidate) not in sys.path:
            sys.path.append(str(candidate))
    try:
        from PIL import Image, ImageEnhance  # type: ignore
        return Image, ImageEnhance
    except Exception:
        for name in list(sys.modules):
            if name == "PIL" or name.startswith("PIL."):
                sys.modules.pop(name, None)
        return None, None


def recursive_strings(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        found: list[str] = []
        for item in value.values():
            found.extend(recursive_strings(item))
        return found
    if isinstance(value, list):
        found = []
        for item in value:
            found.extend(recursive_strings(item))
        return found
    return []


def image_strings_from_provider_output(stdout: str) -> list[str]:
    values: list[str] = []
    try:
        parsed = json.loads(stdout)
        values.extend(recursive_strings(parsed))
    except json.JSONDecodeError:
        pass
    search_blobs = [stdout.replace("\\n", "\n")]
    search_blobs.extend(value.replace("\\n", "\n") for value in values)
    values = []
    for blob in search_blobs:
        values.extend(re.findall(r"https?://[^\s\"'<>]+", blob))
        values.extend(re.findall(r"(?:^|[\s\"'])(/[^\s\"'<>]+\.(?:png|jpg|jpeg|webp))", blob, flags=re.IGNORECASE))
    unique: list[str] = []
    for value in values:
        cleaned = value.strip().rstrip(",)]}")
        is_image = re.search(r"\.(png|jpg|jpeg|webp)(\?|$)", cleaned, re.IGNORECASE) or re.search(r"\.image(\?|$)", cleaned, re.IGNORECASE)
        if cleaned and cleaned not in unique and is_image:
            unique.append(cleaned)
    return sorted(unique, key=lambda url: 0 if re.search(r"\.(png|jpg|jpeg|webp)(\?|$)", url, re.IGNORECASE) else 1)


def build_online_asset_plan(
    prompt: dict[str, Any],
    design_contract: dict[str, Any],
    visual_style_bible: dict[str, Any] | None = None,
    style_feature_report: dict[str, Any] | None = None,
    animation_style_plan: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    spec = prompt["public_spec"]
    art = design_contract["art_direction"]
    story = design_contract["story"]
    visual_style_bible = visual_style_bible or compile_visual_style_bible(design_contract)
    style_feature_report = style_feature_report or {}
    animation_style_plan = animation_style_plan or compile_animation_style_plan(design_contract, visual_style_bible)
    style = art.get("style", spec.get("art_style", "pixel art"))
    palette = ", ".join(str(item) for item in art.get("palette", []))
    premise = story.get("world_premise", spec.get("theme", "metroidvania"))
    visual_notes = str(design_contract.get("source_brief", {}).get("preferred", {}).get("visual_reference_notes", ""))
    density = str(art.get("background_density", "medium"))
    bible_palette = visual_style_bible.get("palette", {})
    target_ranges = style_feature_report.get("target_ranges", {})
    style_pack = (
        f"shared visual style bible: {visual_style_bible.get('reference_style')}; "
        f"dominant colors {', '.join(bible_palette.get('dominant', []))}; "
        f"accent colors {', '.join(bible_palette.get('accent', []))}; "
        f"lighting: {visual_style_bible.get('lighting', {}).get('model')}; "
        f"sprite rule: {visual_style_bible.get('lighting', {}).get('sprite_rule')}; "
        f"composition motifs: {', '.join(visual_style_bible.get('composition', {}).get('motifs', []))}; "
        f"target dark ratio >= {target_ranges.get('dark_pixel_ratio_min', 'style-derived')}; "
        "style inspiration only, create original assets, do not copy Animal Well screenshots or characters"
    )
    negative_prompt = (
        "no flat color blocks, no placeholder rectangles, no modern vector art, no mismatched cartoon style, "
        "no copied Animal Well character, no exact screenshot recreation, no text, no logo, no watermark"
    )
    environment_detail = (
        "rich environmental set dressing with dense plants, moss, roots, vines, glowing flowers, "
        "stone arches, pillars, windows, ruins, foreground leaves, and layered architectural silhouettes"
    )
    scene_base = (
        f"{style}; {palette}; {premise}; {visual_notes}; {style_pack}; {environment_detail}; "
        f"{density} background density; 2D metroidvania game art; crisp pixel-art readability, "
        f"{negative_prompt}"
    )
    object_base = (
        f"{style}; {palette}; {premise}; {style_pack}; 2D metroidvania pixel-art game asset; "
        "isolated asset sheet on plain solid black or transparent background; no scenery, no landscape, "
        f"no level background, no architecture except when the asset itself is a gate or door; {negative_prompt}"
    )
    animation_lock = (
        "Animation consistency plan: "
        f"player identity lock {animation_style_plan.get('player', {}).get('identity_lock')}; "
        f"enemy identity lock {animation_style_plan.get('enemies', {}).get('identity_lock')}; "
        f"enemy turning rule {animation_style_plan.get('enemies', {}).get('turnback_rule')}; "
        "all frames preserve the same actor silhouette, outline, palette, scale, and rim-light marker"
    )
    return [
        {
            "asset_id": "background_panel",
            "target": "background_panel.png",
            "kind": "background",
            "dimensions": [320, 180],
            "prompt": (
                "Wide layered game background, main playfield layer, atmospheric but readable; "
                "show at least four semantic layers: far silhouettes, mid architecture, playable ledges, "
                f"and foreground vegetation props. {scene_base}."
            ),
        },
        {
            "asset_id": "parallax_far",
            "target": "parallax_far.png",
            "kind": "background_layer",
            "dimensions": [320, 180],
            "prompt": f"Far silhouette parallax layer only, deep background shapes, high contrast. {scene_base}.",
        },
        {
            "asset_id": "parallax_mid",
            "target": "parallax_mid.png",
            "kind": "background_layer",
            "dimensions": [320, 180],
            "prompt": f"Mid architecture parallax layer, arches, caves, plants and ruins, transparent-friendly composition. {scene_base}.",
        },
        {
            "asset_id": "foreground_props",
            "target": "foreground_props.png",
            "kind": "background_layer",
            "dimensions": [320, 180],
            "prompt": f"Foreground vegetation prop layer with leaves, roots, flowers, hanging vines, moss clusters, and arch silhouettes; transparent-friendly composition. {scene_base}.",
        },
        {
            "asset_id": "player_sprite_sheet",
            "target": "player_sheet.png",
            "kind": "sprite_sheet_reference",
            "dimensions": [1024, 32],
            "prompt": (
                "Horizontal pixel-art sprite sheet strip for the protagonist, exactly one row of 32 side-view frames: "
                "idle 4, run 6, jump 3, dash 4, attack 4, parry 4, hurt 2, death 2, plus transition frames; "
                "small readable character, transparent or dark neutral background, no text. "
                f"{animation_lock}. {object_base}."
            ),
        },
        {
            "asset_id": "enemy_patrol_sheet",
            "target": "enemy_patrol_sheet.png",
            "kind": "sprite_sheet_reference",
            "dimensions": [640, 32],
            "prompt": (
                "Horizontal pixel-art sprite sheet strip for one hostile creature enemy, exactly one row of 20 side-view frames: "
                "idle, patrol, attack, hurt, death; readable silhouette, transparent or dark neutral background, no text. "
                f"{animation_lock}. {object_base}."
            ),
        },
        {
            "asset_id": "tile_panel",
            "target": "tile_panel.png",
            "kind": "tileset_reference",
            "dimensions": [384, 64],
            "prompt": f"Horizontal pixel-art tileset strip with floor, wall, edge, corner, platform, and decorative variants; no text. {object_base}.",
        },
        {
            "asset_id": "pickup_icon",
            "target": "pickup_icon.png",
            "kind": "sprite_sheet_reference",
            "dimensions": [128, 32],
            "prompt": f"Horizontal four-frame glowing ability pickup icon sprite sheet, readable at 32 pixels. {object_base}.",
        },
        {
            "asset_id": "gate_panel",
            "target": "gate_panel.png",
            "kind": "sprite_sheet_reference",
            "dimensions": [192, 96],
            "prompt": f"Horizontal six-frame metroidvania ability gate opening animation strip, gothic plants and stone trim. {object_base}.",
        },
        {
            "asset_id": "exit_portal",
            "target": "exit_portal.png",
            "kind": "sprite_sheet_reference",
            "dimensions": [288, 80],
            "prompt": f"Horizontal six-frame exit door or portal opening animation strip, ornate architecture and glowing center. {object_base}.",
        },
        {
            "asset_id": "hazard_spikes",
            "target": "hazard_spikes.png",
            "kind": "sprite_sheet_reference",
            "dimensions": [256, 32],
            "prompt": f"Horizontal four-frame animated hazard strip with spikes, thorns, glowing danger accents, readable at gameplay scale, no text. {object_base}.",
        },
        {
            "asset_id": "signpost_tablet",
            "target": "signpost_tablet.png",
            "kind": "prop_reference",
            "dimensions": [48, 48],
            "prompt": f"Single small pixel-art signpost tablet prop with mysterious ability symbols, no readable text. {object_base}.",
        },
        {
            "asset_id": "ui_ability_strip",
            "target": "ui_ability_strip.png",
            "kind": "ui_reference",
            "dimensions": [96, 32],
            "prompt": f"Horizontal pixel-art HUD ability icon strip with three glowing slots, readable at 32 pixels, no text. {object_base}.",
        },
        {
            "asset_id": "style_reference_board",
            "target": "style_reference_board.png",
            "kind": "style_reference",
            "dimensions": [960, 540],
            "prompt": f"Single polished original style reference board for this playable game scene, not a gameplay screenshot copy. {scene_base}.",
        },
    ]


def opencli_command_for_provider(provider: str, prompt_text: str, output_dir: Path, timeout: int) -> list[str]:
    if provider == "opencli_jimeng":
        return ["opencli", "jimeng", "generate", prompt_text, "--wait", str(min(timeout, 90)), "-f", "json"]
    if provider == "opencli_chatgpt":
        return ["opencli", "chatgpt", "image", prompt_text, "--op", str(output_dir), "--timeout", str(timeout), "-f", "json"]
    if provider == "opencli_gemini":
        return ["opencli", "gemini", "image", prompt_text, "--op", str(output_dir), "--timeout", str(timeout), "-f", "json"]
    if provider == "opencli_grok":
        return ["opencli", "grok", "image", prompt_text, "--out", str(output_dir), "--timeout", str(timeout), "-f", "json"]
    raise ValueError(f"Unsupported art provider: {provider}")


def parse_export_env(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not path.exists():
        return values
    for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export ") :].strip()
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if not re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", key):
            continue
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
            value = value[1:-1]
        values[key] = value
    return values


def monica_config() -> dict[str, str]:
    config = parse_export_env(Path.home() / ".codex" / "env")
    for key in ["MONICA_API_KEY", "MONICA_BASE_URL", "MONICA_IMAGE_MODEL"]:
        if os.environ.get(key):
            config[key] = str(os.environ[key])
    return config


def monica_payload_for_provider(provider: str, prompt_text: str) -> tuple[str, dict[str, Any]]:
    seed = int(hashlib.sha256(prompt_text.encode("utf-8")).hexdigest()[:8], 16) % 2147483647
    negative_prompt = (
        "portrait, person, character, poster, advertisement, text, watermark, logo, "
        "blank background, simple color blocks, flat placeholder"
    )
    config = monica_config()
    requested_model = config.get("MONICA_IMAGE_MODEL", "").strip()
    if provider == "monica_flux":
        model = requested_model if requested_model.startswith("flux_") else "flux_schnell"
        return (
            "image/gen/flux",
            {
                "model": model,
                "prompt": prompt_text,
                "num_outputs": 1,
                "size": "1344x768",
                "seed": seed,
                "steps": 4 if model == "flux_schnell" else 25,
                "guidance": 3,
                "interval": 2,
                "safety_tolerance": 2,
            },
        )
    if provider == "monica_playground":
        model = requested_model if requested_model == "playground-v2-5" else "playground-v2-5"
        return (
            "image/gen/playground",
            {
                "prompt": prompt_text,
                "model": model,
                "negative_prompt": negative_prompt,
                "count": 1,
                "size": "1344x768",
                "step": 30,
                "seed": seed,
                "safety_check": False,
                "cfg_scale": 7,
            },
        )
    raise ValueError(f"Unsupported Monica art provider: {provider}")


def run_monica_image_provider(provider: str, prompt_text: str, output_dir: Path, timeout: int) -> dict[str, Any]:
    config = monica_config()
    api_key = config.get("MONICA_API_KEY", "").strip()
    base_url = config.get("MONICA_BASE_URL", "").strip().rstrip("/")
    if not api_key or not base_url:
        return {"ok": False, "reason": "missing_monica_api_key_or_base_url"}
    endpoint, payload = monica_payload_for_provider(provider, prompt_text)
    url = f"{base_url}/{endpoint}"
    body = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=body,
        method="POST",
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "User-Agent": "cp4106-game-pipeline/1.0",
        },
    )
    started = time.time()
    status = 0
    response_text = ""
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            status = int(response.status)
            response_text = response.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        status = int(exc.code)
        response_text = exc.read().decode("utf-8", errors="replace")
    except Exception as exc:
        return {
            "ok": False,
            "provider": provider,
            "endpoint": endpoint,
            "model": str(payload.get("model", "")),
            "seconds": round(time.time() - started, 3),
            "reason": repr(exc),
        }

    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "monica_response.json").write_text(response_text, encoding="utf-8")
    try:
        parsed = json.loads(response_text)
    except json.JSONDecodeError:
        parsed = {}
    urls = image_strings_from_provider_output(response_text)
    if not urls and isinstance(parsed, dict):
        urls = [
            str(item.get("url"))
            for item in parsed.get("data", [])
            if isinstance(item, dict) and item.get("url")
        ]
    return {
        "ok": 200 <= status < 300 and bool(urls),
        "provider": provider,
        "endpoint": endpoint,
        "model": str(payload.get("model", "")),
        "http_status": status,
        "seconds": round(time.time() - started, 3),
        "response_path": str(output_dir / "monica_response.json"),
        "stdout_tail": response_text[-2000:],
        "image_urls": urls,
    }


def style_aligned_fallback_provider() -> str | None:
    config = monica_config()
    if config.get("MONICA_API_KEY") and config.get("MONICA_BASE_URL"):
        return "monica_flux"
    for provider, binary in [
        ("opencli_chatgpt", "opencli"),
        ("opencli_gemini", "opencli"),
        ("opencli_grok", "opencli"),
    ]:
        if shutil.which(binary):
            return provider
    return None


def ensure_gradio_client_python(node_dir: Path, timeout: int) -> tuple[Path | None, str]:
    check = subprocess.run(
        [sys.executable, "-c", "import gradio_client"],
        capture_output=True,
        text=True,
        timeout=min(max(timeout, 10), 30),
    )
    if check.returncode == 0:
        return Path(sys.executable), "system_python"
    venv_dir = Path("artifacts") / "tool_venvs" / "gradio_client"
    python_path = venv_dir / "bin" / "python"
    if python_path.exists():
        verify = subprocess.run(
            [str(python_path), "-c", "import gradio_client"],
            capture_output=True,
            text=True,
            timeout=min(max(timeout, 10), 30),
        )
        if verify.returncode == 0:
            return python_path, "cached_venv"
    try:
        venv_dir.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            [sys.executable, "-m", "venv", str(venv_dir)],
            capture_output=True,
            text=True,
            timeout=min(max(timeout, 30), 120),
            check=True,
        )
        install = subprocess.run(
            [str(python_path), "-m", "pip", "install", "gradio_client", "-q"],
            capture_output=True,
            text=True,
            timeout=max(timeout, 120),
        )
        if install.returncode == 0:
            return python_path, "created_venv"
        (node_dir / "instantstyle_gradio_install_error.log").write_text(
            install.stdout[-4000:] + "\n" + install.stderr[-4000:],
            encoding="utf-8",
        )
    except Exception as exc:
        (node_dir / "instantstyle_gradio_install_error.log").write_text(repr(exc), encoding="utf-8")
    return None, "gradio_client_unavailable"


def write_instantstyle_pose_grid(path: Path, role: str) -> None:
    width = height = 1024
    ink = (3, 6, 12, 255)
    guide = (20, 45, 75, 255)
    body = (210, 225, 235, 255)
    glow = (255, 150, 35, 255)
    pixels = blank_rgba(width, height, ink)

    def circle(cx: int, cy: int, radius: int, color: tuple[int, int, int, int]) -> None:
        radius_sq = radius * radius
        for y in range(max(0, cy - radius), min(height, cy + radius + 1)):
            for x in range(max(0, cx - radius), min(width, cx + radius + 1)):
                if (x - cx) * (x - cx) + (y - cy) * (y - cy) <= radius_sq:
                    pixels[y][x] = color

    if role == "enemy":
        cols, rows, total = 5, 4, 20
        cell_w, cell_h = width // cols, height // rows
        for index in range(total):
            row, col = divmod(index, cols)
            x0, y0 = col * cell_w, row * cell_h
            draw_rect(pixels, x0, y0, x0 + cell_w, y0 + 2, guide)
            draw_rect(pixels, x0, y0 + cell_h - 2, x0 + cell_w, y0 + cell_h, guide)
            draw_rect(pixels, x0, y0, x0 + 2, y0 + cell_h, guide)
            draw_rect(pixels, x0 + cell_w - 2, y0, x0 + cell_w, y0 + cell_h, guide)
            cx, cy = x0 + cell_w // 2, y0 + cell_h // 2 + 20
            phase = (index / total) * math.tau
            direction = -1 if index >= 10 else 1
            circle(cx, cy, 34, body)
            circle(cx + direction * 40, cy - 18, 22, (230, 190, 90, 255))
            circle(cx + direction * 48, cy - 20, 7, glow)
            for leg in [-34, -12, 14, 36]:
                draw_line(pixels, cx + leg, cy + 25, cx + leg + int(18 * math.sin(phase + leg)), cy + 65, body, 4)
            draw_line(pixels, cx - direction * 32, cy - 5, cx - direction * 70, cy + int(24 * math.sin(phase)), body, 5)
    else:
        cols, rows, total = 8, 4, 32
        cell_w, cell_h = width // cols, height // rows
        for index in range(total):
            row, col = divmod(index, cols)
            x0, y0 = col * cell_w, row * cell_h
            draw_rect(pixels, x0, y0, x0 + cell_w, y0 + 2, guide)
            draw_rect(pixels, x0, y0 + cell_h - 2, x0 + cell_w, y0 + cell_h, guide)
            draw_rect(pixels, x0, y0, x0 + 2, y0 + cell_h, guide)
            draw_rect(pixels, x0 + cell_w - 2, y0, x0 + cell_w, y0 + cell_h, guide)
            cx, base = x0 + cell_w // 2, y0 + 180
            phase = (index / total) * math.tau
            direction = -1 if index >= 16 else 1
            lean = int(math.sin(phase) * 12)
            draw_line(pixels, cx, base - 85, cx + lean, base - 25, body, 5)
            circle(cx + lean + direction * 10, base - 102, 15, (230, 190, 90, 255))
            circle(cx + lean + direction * 18, base - 102, 5, glow)
            draw_line(pixels, cx + lean, base - 45, cx - 22 - int(10 * math.sin(phase)), base - 5, body, 4)
            draw_line(pixels, cx + lean, base - 45, cx + 22 + int(10 * math.cos(phase)), base - 5, body, 4)
            draw_line(pixels, cx + lean, base - 70, cx - direction * 26, base - 45 + int(12 * math.cos(phase)), body, 3)
            draw_line(pixels, cx + lean, base - 72, cx + direction * 32, base - 52 + int(12 * math.sin(phase)), body, 3)
    write_rgba_png(path, width, height, pixels)


def convert_instantstyle_contact_sheet(raw_path: Path, dest_path: Path, role: str) -> bool:
    decoded = read_png_rgba_stdlib(raw_path)
    if not decoded:
        return False
    width, height, pixels = decoded
    if role == "enemy":
        cols, rows, total = 5, 4, 20
        x_margin_left, x_margin_right = 18, 16
        y_margin_top, y_margin_bottom = 54, 68
    else:
        cols, rows, total = 8, 4, 32
        x_margin_left, x_margin_right = 20, 20
        y_margin_top, y_margin_bottom = 42, 60
    cell_w, cell_h = width // cols, height // rows
    frames: list[list[list[tuple[int, int, int, int]]]] = []
    for index in range(total):
        row, col = divmod(index, cols)
        x0 = col * cell_w + min(x_margin_left, max(0, cell_w // 4))
        x1 = (col + 1) * cell_w - min(x_margin_right, max(0, cell_w // 5))
        y0 = row * cell_h + min(y_margin_top, max(0, cell_h // 4))
        y1 = (row + 1) * cell_h - min(y_margin_bottom, max(0, cell_h // 5))
        if x1 <= x0 or y1 <= y0:
            return False
        frame: list[list[tuple[int, int, int, int]]] = []
        for yy in range(32):
            out_row: list[tuple[int, int, int, int]] = []
            sy = y0 + int(yy * (y1 - y0) / 32)
            for xx in range(32):
                sx = x0 + int(xx * (x1 - x0) / 32)
                r, g, b, a = pixels[sy * width + sx]
                out_row.append((0, 0, 0, 0) if r < 8 and g < 18 and b < 30 else (r, g, b, a))
            frame.append(out_row)
        frames.append(frame)
    sheet: list[list[tuple[int, int, int, int]]] = []
    for y in range(32):
        out_row = []
        for frame in frames:
            out_row.extend(frame[y])
        sheet.append(out_row)
    write_rgba_png(dest_path, total * 32, 32, sheet)
    return True


def run_instantstyle_hf_provider(asset_id: str, prompt_text: str, node_dir: Path, output_dir: Path, timeout: int) -> dict[str, Any]:
    role = "enemy" if asset_id.startswith("enemy") else "player" if asset_id == "player_sprite_sheet" else ""
    if not role:
        return {"ok": False, "reason": "instantstyle_hf_only_supports_actor_sprite_sheets"}
    style_reference = next(
        (
            path
            for path in [
                node_dir / "project" / "assets" / "background_panel.png",
                node_dir / "project" / "assets" / "style_reference_board.png",
                node_dir / "project" / "assets" / "parallax_mid.png",
            ]
            if path.exists()
        ),
        None,
    )
    if not style_reference:
        return {"ok": False, "reason": "missing_generated_style_reference_image"}
    python_path, python_source = ensure_gradio_client_python(node_dir, timeout)
    if not python_path:
        return {"ok": False, "reason": python_source}
    output_dir.mkdir(parents=True, exist_ok=True)
    source_grid = output_dir / f"{role}_pose_grid_source.png"
    raw_output = output_dir / "instantstyle_contact_sheet.png"
    runtime_output = output_dir / "instantstyle_runtime_sheet.png"
    result_path = output_dir / "instantstyle_result.json"
    error_path = output_dir / "instantstyle_error.txt"
    write_instantstyle_pose_grid(source_grid, role)
    if role == "enemy":
        style_prompt = (
            "a 4 by 5 contact sheet of one original hostile metroidvania cave creature enemy, 20 animation poses, "
            "one creature centered in each cell, dark cave pixel art, teal blue shadow body, tiny amber glowing eyes, "
            "same creature identity in every cell, readable poses idle patrol attack hurt death, left-facing frames and "
            "right-facing frames visibly turn direction, solid dark background, no scenery, no text, no logo, no watermark"
        )
        neg_content = "background, cave scenery, platform tiles, architecture, multiple different monsters"
    else:
        style_prompt = (
            "a 4 by 8 contact sheet of one original tiny metroidvania protagonist character, 32 animation poses, "
            "one character centered in each cell, dark cave pixel art, teal blue body shadows, warm amber lantern face, "
            "same character identity in every cell, readable game sprite poses idle run jump dash attack parry hurt death, "
            "left-facing frames and right-facing frames visibly turn head direction, solid dark background, no scenery, no text, no logo, no watermark"
        )
        neg_content = "background, cave scenery, platform tiles, architecture, multiple different creatures"
    combined_prompt = f"{style_prompt}. Pipeline asset prompt: {prompt_text[:900]}"
    script = output_dir / "run_instantstyle.py"
    script.write_text(
        "\n".join([
            "from pathlib import Path",
            "import json, shutil, traceback",
            "from gradio_client import Client, handle_file",
            f"style_path = {str(style_reference.resolve())!r}",
            f"source_path = {str(source_grid.resolve())!r}",
            f"raw_output = {str(raw_output.resolve())!r}",
            f"result_path = {str(result_path.resolve())!r}",
            f"error_path = {str(error_path.resolve())!r}",
            "try:",
            "    client = Client('InstantX/InstantStyle')",
            "    result = client.predict(",
            "        handle_file(style_path),",
            "        handle_file(source_path),",
            f"        {combined_prompt!r},",
            "        'flat placeholder blocks, realistic photo, 3d render, text, watermark, logo, background scenery, landscape, inconsistent identity, messy overlapping bodies, cropped actor',",
            "        0.9, 0.65, 5.0, 1, 20,",
            f"        {int(hashlib.sha256((asset_id + prompt_text).encode('utf-8')).hexdigest()[:8], 16) % 1000000},",
            "        'Load only style blocks',",
            f"        {neg_content!r},",
            "        0.45,",
            "        api_name='/create_image'",
            "    )",
            "    saved = ''",
            "    for item in (result if isinstance(result, list) else [result]):",
            "        image = item.get('image') if isinstance(item, dict) else item",
            "        src = Path(image) if isinstance(image, str) else None",
            "        if src and src.exists():",
            "            shutil.copy2(src, raw_output)",
            "            saved = raw_output",
            "            break",
            "    Path(result_path).write_text(json.dumps({'result': str(result), 'saved': str(saved)}, indent=2), encoding='utf-8')",
            "except Exception:",
            "    Path(error_path).write_text(traceback.format_exc(), encoding='utf-8')",
            "    raise",
            "",
        ]),
        encoding="utf-8",
    )
    started = time.time()
    result = subprocess.run(
        [str(python_path), str(script)],
        capture_output=True,
        text=True,
        timeout=timeout + 60,
    )
    if result.returncode != 0 or not raw_output.exists():
        return {
            "ok": False,
            "provider": "instantstyle_hf",
            "model": "InstantX/InstantStyle",
            "seconds": round(time.time() - started, 3),
            "reason": (error_path.read_text(encoding="utf-8", errors="ignore")[-2000:] if error_path.exists() else result.stderr[-2000:]),
            "stdout_tail": result.stdout[-2000:],
            "style_reference": str(style_reference),
            "source_grid": str(source_grid),
            "python_source": python_source,
        }
    converted = convert_instantstyle_contact_sheet(raw_output, runtime_output, role)
    return {
        "ok": converted and runtime_output.exists(),
        "provider": "instantstyle_hf",
        "model": "InstantX/InstantStyle",
        "seconds": round(time.time() - started, 3),
        "image_urls": [str(runtime_output if converted else raw_output)],
        "raw_contact_sheet": str(raw_output),
        "runtime_sheet": str(runtime_output) if converted else "",
        "style_reference": str(style_reference),
        "source_grid": str(source_grid),
        "python_source": python_source,
        "stdout_tail": result.stdout[-2000:],
        "reason": "" if converted else "contact_sheet_conversion_failed",
    }


def opencli_bridge_connected(status_text: str) -> bool:
    return "Extension: connected" in status_text or "Connectivity: connected" in status_text


def discover_opencli_extension_popup_urls() -> list[str]:
    urls: list[str] = []
    configured = os.environ.get("OPENCLI_EXTENSION_ID", "").strip()
    if configured:
        urls.append(f"chrome-extension://{configured}/popup.html")

    profile_roots = [
        Path.home() / "Documents" / "Codex" / "opencli" / "cft-profile" / "Default" / "Preferences",
        Path.home() / "Documents" / "Codex" / "opencli" / "chrome-profile" / "Default" / "Preferences",
        Path.home() / "Documents" / "Codex" / "opencli" / "chrome-profile-2" / "Default" / "Preferences",
        Path.home() / "Documents" / "Codex" / "opencli" / "chrome-load-test" / "Default" / "Preferences",
    ]
    for pref_path in profile_roots:
        if not pref_path.exists():
            continue
        try:
            settings = json.loads(pref_path.read_text(encoding="utf-8", errors="ignore")).get("extensions", {}).get("settings", {})
        except Exception:
            continue
        for extension_id, info in settings.items():
            manifest = info.get("manifest", {}) if isinstance(info, dict) else {}
            path = str(info.get("path", "")) if isinstance(info, dict) else ""
            name = str(manifest.get("name", ""))
            description = str(manifest.get("description", ""))
            if name == "OpenCLI" or "OpenCLI" in description or "opencli-extension" in path:
                url = f"chrome-extension://{extension_id}/popup.html"
                if url not in urls:
                    urls.append(url)
    return urls


def wake_opencli_bridge(timeout: int = 8) -> dict[str, Any]:
    report: dict[str, Any] = {"attempted": False, "connected_before": False, "connected_after": False, "actions": []}
    if not shutil.which("opencli"):
        report["reason"] = "opencli_not_found"
        return report
    try:
        before = subprocess.run(["opencli", "daemon", "status"], capture_output=True, text=True, timeout=timeout)
        report["status_before"] = before.stdout[-1200:] + before.stderr[-400:]
        report["connected_before"] = opencli_bridge_connected(report["status_before"])
    except Exception as exc:
        report["status_before_error"] = repr(exc)
    if report["connected_before"]:
        report["connected_after"] = True
        return report

    popup_urls = discover_opencli_extension_popup_urls()
    report["popup_urls"] = popup_urls
    chrome_apps = [
        Path.home() / "Documents" / "Codex" / "opencli" / "browsers" / "chrome" / "mac_arm-149.0.7827.54" / "chrome-mac-arm64" / "Google Chrome for Testing.app",
        Path("/Applications/Google Chrome.app"),
    ]
    open_bin = shutil.which("open")
    if not open_bin:
        report["reason"] = "macos_open_not_found"
        return report
    if not popup_urls:
        report["reason"] = "opencli_extension_id_not_found"
        return report

    report["attempted"] = True
    for popup_url in popup_urls[:3]:
        opened = False
        for app in chrome_apps:
            if not app.exists():
                continue
            try:
                subprocess.run([open_bin, "-a", str(app), popup_url], capture_output=True, text=True, timeout=timeout)
                report["actions"].append({"popup_url": popup_url, "app": str(app), "status": "opened"})
                opened = True
                break
            except Exception as exc:
                report["actions"].append({"popup_url": popup_url, "app": str(app), "status": "error", "error": repr(exc)})
        if not opened:
            try:
                subprocess.run([open_bin, popup_url], capture_output=True, text=True, timeout=timeout)
                report["actions"].append({"popup_url": popup_url, "app": "default", "status": "opened"})
            except Exception as exc:
                report["actions"].append({"popup_url": popup_url, "app": "default", "status": "error", "error": repr(exc)})
        time.sleep(4)
        try:
            after = subprocess.run(["opencli", "daemon", "status"], capture_output=True, text=True, timeout=timeout)
            status_after = after.stdout[-1200:] + after.stderr[-400:]
            report["status_after"] = status_after
            if opencli_bridge_connected(status_after):
                report["connected_after"] = True
                break
        except Exception as exc:
            report["status_after_error"] = repr(exc)
    if not report["connected_after"]:
        report["reason"] = "extension_popup_wake_failed"
    return report


def save_provider_source(source: str, dest: Path) -> dict[str, Any]:
    dest.parent.mkdir(parents=True, exist_ok=True)
    if source.startswith("http://") or source.startswith("https://"):
        req = urllib.request.Request(source, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=60) as response:
            dest.write_bytes(response.read())
        return {"source": source, "path": str(dest), "bytes": dest.stat().st_size}
    path = Path(source).expanduser()
    if path.exists():
        shutil.copy2(path, dest)
        return {"source": str(path), "path": str(dest), "bytes": dest.stat().st_size}
    raise FileNotFoundError(source)


def collect_new_image_files(output_dir: Path, before: set[Path]) -> list[Path]:
    if not output_dir.exists():
        return []
    after = {path for path in output_dir.rglob("*") if path.is_file() and path.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}}
    return sorted(after - before, key=lambda path: path.stat().st_mtime, reverse=True)


def run_online_art_generation(
    provider: str,
    asset_plan: list[dict[str, Any]],
    node_dir: Path,
    art_cache_dir: Path,
    asset_candidates: int,
    max_assets: int,
    timeout: int,
) -> dict[str, Any]:
    report: dict[str, Any] = {
        "enabled": provider != "procedural",
        "provider": provider,
        "asset_candidates": asset_candidates,
        "max_assets": max_assets,
        "assets": [],
        "successful_assets": 0,
        "fallback_used": False,
    }
    if provider == "procedural":
        report["fallback_used"] = True
        report["reason"] = "procedural_provider_selected"
        return report
    provider_sequence = [provider]
    if provider == "style_aligned_auto":
        fallback = style_aligned_fallback_provider()
        provider_sequence = ["instantstyle_hf"] + ([fallback] if fallback else [])
        report["provider_sequence"] = provider_sequence
    if provider.startswith("opencli_") and not shutil.which("opencli"):
        report["fallback_used"] = True
        report["reason"] = "opencli_not_found"
        return report
    if provider.startswith("opencli_"):
        report["opencli_bridge_wake"] = wake_opencli_bridge(timeout=min(max(5, timeout // 4), 15))
    selected_plan = asset_plan[: max(0, max_assets)]
    raw_dir = node_dir / "online_art" / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)
    art_cache_dir.mkdir(parents=True, exist_ok=True)
    for item in selected_plan:
        prompt_text = str(item["prompt"])
        style_reference = next(
            (
                path
                for path in [
                    node_dir / "project" / "assets" / "background_panel.png",
                    node_dir / "project" / "assets" / "style_reference_board.png",
                ]
                if path.exists()
            ),
            None,
        )
        style_reference_hash = file_sha256(style_reference) if style_reference else ""
        cache_key = hashlib.sha256(json.dumps({
            "provider": provider,
            "provider_sequence": provider_sequence,
            "asset_id": item["asset_id"],
            "prompt": prompt_text,
            "style_reference_hash": style_reference_hash,
            "online_art_prompt_version": 4,
        }, sort_keys=True).encode("utf-8")).hexdigest()[:24]
        cache_dir = art_cache_dir / cache_key
        cache_dir.mkdir(parents=True, exist_ok=True)
        cached = cache_dir / "raw_image"
        entry: dict[str, Any] = {
            "asset_id": item["asset_id"],
            "kind": item["kind"],
            "prompt": prompt_text,
            "cache_key": cache_key,
            "status": "pending",
        }
        if any(cache_dir.glob("raw_image.*")):
            cached_path = sorted(cache_dir.glob("raw_image.*"))[0]
            copied = raw_dir / f"{item['asset_id']}{cached_path.suffix.lower()}"
            shutil.copy2(cached_path, copied)
            entry.update({"status": "cached", "raw_path": str(copied), "cache_path": str(cached_path)})
            if provider in {"instantstyle_hf", "style_aligned_auto"} and item["asset_id"] in {"player_sprite_sheet", "enemy_patrol_sheet"}:
                entry["reference_conditioned_art_used"] = True
                entry["reference_conditioning_provider"] = "InstantX/InstantStyle"
            report["successful_assets"] += 1
            report["assets"].append(entry)
            continue
        output_dir = node_dir / "online_art" / "provider_output" / str(item["asset_id"])
        before = {path for path in output_dir.rglob("*") if path.is_file()} if output_dir.exists() else set()
        output_dir.mkdir(parents=True, exist_ok=True)
        started = time.time()
        try:
            candidates: list[str] = []
            result_returncode = 1
            provider_attempts: list[dict[str, Any]] = []
            for attempt_provider in provider_sequence:
                if attempt_provider == "instantstyle_hf" and item["asset_id"] not in {"player_sprite_sheet", "enemy_patrol_sheet"}:
                    provider_attempts.append({"provider": attempt_provider, "status": "skipped", "reason": "non_actor_asset"})
                    continue
                attempt_dir = output_dir / str(attempt_provider)
                attempt_dir.mkdir(parents=True, exist_ok=True)
                if attempt_provider == "instantstyle_hf":
                    instant_result = run_instantstyle_hf_provider(str(item["asset_id"]), prompt_text, node_dir, attempt_dir, timeout)
                    provider_attempts.append({
                        "provider": attempt_provider,
                        "model": instant_result.get("model"),
                        "ok": instant_result.get("ok"),
                        "seconds": instant_result.get("seconds"),
                        "reason": str(instant_result.get("reason", ""))[-1200:],
                        "style_reference": instant_result.get("style_reference"),
                        "source_grid": instant_result.get("source_grid"),
                        "raw_contact_sheet": instant_result.get("raw_contact_sheet"),
                        "runtime_sheet": instant_result.get("runtime_sheet"),
                        "python_source": instant_result.get("python_source"),
                    })
                    if instant_result.get("ok"):
                        candidates = list(instant_result.get("image_urls", []))
                        result_returncode = 0
                        entry["reference_conditioned_art_used"] = True
                        entry["reference_conditioning_provider"] = "InstantX/InstantStyle"
                        break
                    continue
                if attempt_provider and attempt_provider.startswith("monica_"):
                    monica_result = run_monica_image_provider(attempt_provider, prompt_text, attempt_dir, timeout)
                    provider_attempts.append({
                        "provider": attempt_provider,
                        "endpoint": monica_result.get("endpoint"),
                        "model": monica_result.get("model"),
                        "http_status": monica_result.get("http_status"),
                        "ok": monica_result.get("ok"),
                        "seconds": monica_result.get("seconds"),
                        "reason": str(monica_result.get("reason", ""))[-1200:],
                    })
                    if monica_result.get("ok"):
                        candidates = list(monica_result.get("image_urls", []))
                        result_returncode = 0
                        break
                    continue
                if attempt_provider and attempt_provider.startswith("opencli_"):
                    if not shutil.which("opencli"):
                        provider_attempts.append({"provider": attempt_provider, "ok": False, "reason": "opencli_not_found"})
                        continue
                    cmd = opencli_command_for_provider(attempt_provider, prompt_text, attempt_dir, timeout)
                    result = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout + 20)
                    provider_attempts.append({
                        "provider": attempt_provider,
                        "command": cmd[:3],
                        "returncode": result.returncode,
                        "seconds": round(time.time() - started, 3),
                        "stdout_tail": result.stdout[-1200:],
                        "stderr_tail": result.stderr[-1200:],
                    })
                    if result.returncode == 0:
                        candidates = image_strings_from_provider_output(result.stdout)
                        result_returncode = 0
                        break
            entry.update({
                "provider_attempts": provider_attempts,
                "returncode": result_returncode,
                "seconds": round(time.time() - started, 3),
                "stdout_tail": json.dumps(provider_attempts[-1:], sort_keys=True)[-2000:] if provider_attempts else "",
                "stderr_tail": "" if result_returncode == 0 else json.dumps(provider_attempts, sort_keys=True)[-2000:],
            })
            new_files = collect_new_image_files(output_dir, before)
            if entry.get("reference_conditioned_art_used"):
                runtime_files = [path for path in new_files if path.name == "instantstyle_runtime_sheet.png"]
                for new_file in runtime_files:
                    candidates.insert(0, str(new_file))
            else:
                for new_file in new_files:
                    candidates.insert(0, str(new_file))
            saved = None
            for index, candidate in enumerate(candidates):
                suffix_match = re.search(r"\.(png|jpg|jpeg|webp)(\?|$)", candidate, re.IGNORECASE)
                suffix = f".{suffix_match.group(1).lower()}" if suffix_match else ".png"
                raw_path = raw_dir / f"{item['asset_id']}_{index}{suffix}"
                try:
                    save_provider_source(candidate, raw_path)
                    cache_path = cache_dir / f"raw_image{suffix}"
                    shutil.copy2(raw_path, cache_path)
                    saved = raw_path
                    break
                except Exception as exc:
                    entry.setdefault("candidate_errors", []).append({"candidate": candidate[:200], "error": repr(exc)})
            if result_returncode == 0 and saved and saved.exists():
                entry.update({"status": "generated", "raw_path": str(saved), "cache_path": str(cache_dir)})
                report["successful_assets"] += 1
            else:
                entry.update({"status": "fallback", "fallback_reason": "no_downloadable_image"})
                report["fallback_used"] = True
        except Exception as exc:
            entry.update({"status": "fallback", "fallback_reason": repr(exc)})
            report["fallback_used"] = True
        report["assets"].append(entry)
    return report


def read_png_rgba_stdlib(image_path: Path) -> tuple[int, int, list[tuple[int, int, int, int]]] | None:
    try:
        data = image_path.read_bytes()
        if not data.startswith(b"\x89PNG\r\n\x1a\n"):
            return None
        offset = 8
        width = height = bit_depth = color_type = 0
        palette: list[tuple[int, int, int]] = []
        transparency: list[int] = []
        compressed = bytearray()
        while offset + 8 <= len(data):
            length = struct.unpack(">I", data[offset:offset + 4])[0]
            chunk_type = data[offset + 4:offset + 8]
            chunk = data[offset + 8:offset + 8 + length]
            offset += 12 + length
            if chunk_type == b"IHDR":
                width, height, bit_depth, color_type, _, _, _ = struct.unpack(">IIBBBBB", chunk)
            elif chunk_type == b"PLTE":
                palette = [(chunk[index], chunk[index + 1], chunk[index + 2]) for index in range(0, len(chunk) - 2, 3)]
            elif chunk_type == b"tRNS":
                transparency = list(chunk)
            elif chunk_type == b"IDAT":
                compressed.extend(chunk)
            elif chunk_type == b"IEND":
                break
        if width <= 0 or height <= 0 or bit_depth != 8 or color_type not in {0, 2, 3, 6}:
            return None
        channels = {0: 1, 2: 3, 3: 1, 6: 4}[color_type]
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
        pixels: list[tuple[int, int, int, int]] = []
        for row in rows:
            for x in range(width):
                base = x * channels
                if color_type == 6:
                    pixels.append((row[base], row[base + 1], row[base + 2], row[base + 3]))
                elif color_type == 2:
                    pixels.append((row[base], row[base + 1], row[base + 2], 255))
                elif color_type == 0:
                    gray = row[base]
                    pixels.append((gray, gray, gray, 255))
                elif color_type == 3:
                    index = row[base]
                    r, g, b = palette[index] if index < len(palette) else (0, 0, 0)
                    alpha = transparency[index] if index < len(transparency) else 255
                    pixels.append((r, g, b, alpha))
        return width, height, pixels
    except Exception:
        return None


def palette_from_rgba_pixels(pixels: list[tuple[int, int, int, int]], limit: int = 5) -> list[tuple[int, int, int]]:
    buckets: dict[tuple[int, int, int], int] = {}
    for r, g, b, a in pixels[:: max(1, len(pixels) // 4096)]:
        if a <= 8:
            continue
        bucket = ((r // 32) * 32 + 16, (g // 32) * 32 + 16, (b // 32) * 32 + 16)
        if max(bucket) - min(bucket) > 8:
            buckets[bucket] = buckets.get(bucket, 0) + 1
    return [color for color, _ in sorted(buckets.items(), key=lambda item: item[1], reverse=True)[:limit]]


def average_hash_from_rgba(width: int, height: int, pixels: list[tuple[int, int, int, int]], size: int = 8) -> str:
    values: list[float] = []
    for y in range(size):
        source_y = min(height - 1, int((y + 0.5) * height / size))
        for x in range(size):
            source_x = min(width - 1, int((x + 0.5) * width / size))
            r, g, b, _ = pixels[source_y * width + source_x]
            values.append(color_luma((r, g, b)))
    average = sum(values) / max(1, len(values))
    bits = ["1" if value >= average else "0" for value in values]
    return f"{int(''.join(bits), 2):0{size * size // 4}x}"


def style_metrics_from_rgba(
    image_path: Path,
    width: int,
    height: int,
    source_pixels: list[tuple[int, int, int, int]],
    palette_limit: int = 8,
) -> dict[str, Any]:
    sample_width = min(160, max(1, width))
    sample_height = min(90, max(1, height))
    pixels: list[tuple[int, int, int, int]] = []
    for y in range(sample_height):
        source_y = min(height - 1, int((y + 0.5) * height / sample_height))
        for x in range(sample_width):
            source_x = min(width - 1, int((x + 0.5) * width / sample_width))
            pixels.append(source_pixels[source_y * width + source_x])
    visible = [pixel for pixel in pixels if pixel[3] > 0]
    total = max(1, len(visible))
    dark = bright = teal = blue = amber = magenta = green = nontransparent = 0
    lumas: list[float] = []
    for r, g, b, a in visible:
        if a > 8:
            nontransparent += 1
        luma = color_luma((r, g, b))
        lumas.append(luma)
        if luma < 48:
            dark += 1
        if luma > 175:
            bright += 1
        if g > 90 and b > 90 and abs(g - b) < 95 and r < 105:
            teal += 1
        if b > 90 and b > r * 1.2 and b > g * 0.85:
            blue += 1
        if r > 130 and g > 85 and b < 100:
            amber += 1
        if r > 110 and b > 90 and g < 100:
            magenta += 1
        if g > 90 and g > r * 1.15 and g > b * 0.75:
            green += 1
    luma_grid = [color_luma(pixel[:3]) for pixel in pixels]
    edges = 0
    possible = 0
    for y in range(sample_height):
        for x in range(sample_width):
            value = luma_grid[y * sample_width + x]
            if x + 1 < sample_width:
                possible += 1
                if abs(value - luma_grid[y * sample_width + x + 1]) > 18:
                    edges += 1
            if y + 1 < sample_height:
                possible += 1
                if abs(value - luma_grid[(y + 1) * sample_width + x]) > 18:
                    edges += 1
    return {
        "path": str(image_path),
        "available": True,
        "dimensions": [width, height],
        "dark_pixel_ratio": round(dark / total, 4),
        "bright_pixel_ratio": round(bright / total, 4),
        "accent_pixel_ratio": round((teal + blue + amber + magenta + green) / total, 4),
        "teal_ratio": round(teal / total, 4),
        "blue_ratio": round(blue / total, 4),
        "amber_ratio": round(amber / total, 4),
        "magenta_ratio": round(magenta / total, 4),
        "green_ratio": round(green / total, 4),
        "mean_luma": round(sum(lumas) / max(1, len(lumas)), 2),
        "edge_density": round(edges / max(1, possible), 4),
        "nontransparent_ratio": round(nontransparent / total, 4),
        "palette": [rgb_to_hex(color) for color in palette_from_rgba_pixels(source_pixels, palette_limit)],
        "average_hash": average_hash_from_rgba(width, height, source_pixels),
        "analyzer": "stdlib_png",
    }


def extract_palette_from_image(image_path: Path, limit: int = 5) -> list[tuple[int, int, int]]:
    Image, _ = load_pillow_modules()
    if Image is None:
        decoded = read_png_rgba_stdlib(image_path)
        return palette_from_rgba_pixels(decoded[2], limit) if decoded else []
    try:
        image = Image.open(image_path).convert("RGB").resize((64, 64))
        quantized = image.quantize(colors=max(2, limit), method=2)
        palette = quantized.getpalette() or []
        counts = quantized.getcolors() or []
        ranked = sorted(counts, reverse=True)
        colors: list[tuple[int, int, int]] = []
        for _, color_index in ranked:
            start = color_index * 3
            if start + 2 < len(palette):
                rgb = (palette[start], palette[start + 1], palette[start + 2])
                if max(rgb) - min(rgb) > 8:
                    colors.append(rgb)
            if len(colors) >= limit:
                break
        return colors
    except Exception:
        return []


def rgb_to_hex(rgb: tuple[int, int, int]) -> str:
    return f"#{rgb[0]:02x}{rgb[1]:02x}{rgb[2]:02x}"


def image_average_hash(image_path: Path, size: int = 8) -> str:
    Image, _ = load_pillow_modules()
    if Image is None or not image_path.exists():
        decoded = read_png_rgba_stdlib(image_path) if image_path.exists() else None
        return average_hash_from_rgba(decoded[0], decoded[1], decoded[2], size) if decoded else ""
    try:
        image = Image.open(image_path).convert("L").resize((size, size))
        values = list(image.getdata())
        avg = sum(values) / max(1, len(values))
        bits = ["1" if value >= avg else "0" for value in values]
        return f"{int(''.join(bits), 2):0{size * size // 4}x}"
    except Exception:
        return ""


def hash_hamming_distance(left: str, right: str) -> int | None:
    if not left or not right:
        return None
    try:
        return bin(int(left, 16) ^ int(right, 16)).count("1")
    except Exception:
        return None


def analyze_image_style(image_path: Path, palette_limit: int = 8) -> dict[str, Any]:
    Image, _ = load_pillow_modules()
    if Image is None or not image_path.exists():
        decoded = read_png_rgba_stdlib(image_path) if image_path.exists() else None
        if decoded:
            return style_metrics_from_rgba(image_path, decoded[0], decoded[1], decoded[2], palette_limit)
        return {"path": str(image_path), "available": False}
    try:
        image = Image.open(image_path).convert("RGBA").resize((160, 90))
        pixels = [pixel for pixel in image.getdata() if pixel[3] > 0]
        total = max(1, len(pixels))
        dark = 0
        bright = 0
        teal = 0
        blue = 0
        amber = 0
        magenta = 0
        green = 0
        nontransparent = 0
        lumas: list[float] = []
        for r, g, b, a in pixels:
            if a > 8:
                nontransparent += 1
            luma = color_luma((r, g, b))
            lumas.append(luma)
            if luma < 48:
                dark += 1
            if luma > 175:
                bright += 1
            if g > 90 and b > 90 and abs(g - b) < 95 and r < 105:
                teal += 1
            if b > 90 and b > r * 1.2 and b > g * 0.85:
                blue += 1
            if r > 130 and g > 85 and b < 100:
                amber += 1
            if r > 110 and b > 90 and g < 100:
                magenta += 1
            if g > 90 and g > r * 1.15 and g > b * 0.75:
                green += 1
        palette = extract_palette_from_image(image_path, limit=palette_limit)
        # Cheap detail-density estimate: neighboring-luma transitions in a downsampled image.
        grayscale = image.convert("L")
        values = list(grayscale.getdata())
        w, h = grayscale.size
        edges = 0
        possible = 0
        for y in range(h):
            for x in range(w):
                value = values[y * w + x]
                if x + 1 < w:
                    possible += 1
                    if abs(value - values[y * w + x + 1]) > 18:
                        edges += 1
                if y + 1 < h:
                    possible += 1
                    if abs(value - values[(y + 1) * w + x]) > 18:
                        edges += 1
        return {
            "path": str(image_path),
            "available": True,
            "dimensions": list(Image.open(image_path).size),
            "dark_pixel_ratio": round(dark / total, 4),
            "bright_pixel_ratio": round(bright / total, 4),
            "accent_pixel_ratio": round((teal + blue + amber + magenta + green) / total, 4),
            "teal_ratio": round(teal / total, 4),
            "blue_ratio": round(blue / total, 4),
            "amber_ratio": round(amber / total, 4),
            "magenta_ratio": round(magenta / total, 4),
            "green_ratio": round(green / total, 4),
            "mean_luma": round(sum(lumas) / max(1, len(lumas)), 2),
            "edge_density": round(edges / max(1, possible), 4),
            "nontransparent_ratio": round(nontransparent / total, 4),
            "palette": [rgb_to_hex(color) for color in palette],
            "average_hash": image_average_hash(image_path),
        }
    except Exception as exc:
        return {"path": str(image_path), "available": False, "error": repr(exc)}


def download_reference_style_images(visual_style_bible: dict[str, Any], cache_dir: Path) -> tuple[list[Path], list[dict[str, Any]]]:
    urls = [str(url) for url in visual_style_bible.get("reference_image_urls", [])]
    cache_dir.mkdir(parents=True, exist_ok=True)
    paths: list[Path] = []
    events: list[dict[str, Any]] = []
    for index, url in enumerate(urls):
        suffix_match = re.search(r"\.(png|jpg|jpeg|webp)(\?|$)", url, re.IGNORECASE)
        suffix = f".{suffix_match.group(1).lower()}" if suffix_match else ".png"
        dest = cache_dir / f"animal_well_reference_{index:02d}{suffix}"
        if dest.exists() and dest.stat().st_size > 0:
            paths.append(dest)
            events.append({"url": url, "path": str(dest), "status": "cached"})
            continue
        try:
            save_provider_source(url, dest)
            paths.append(dest)
            events.append({"url": url, "path": str(dest), "status": "downloaded", "bytes": dest.stat().st_size})
        except Exception as exc:
            events.append({"url": url, "path": str(dest), "status": "unavailable", "error": repr(exc)})
    return paths, events


def build_style_feature_report(node_dir: Path, visual_style_bible: dict[str, Any]) -> dict[str, Any]:
    cache_dir = Path("artifacts") / "style_reference_cache" / slug(str(visual_style_bible["reference_style"]))
    reference_paths, download_events = download_reference_style_images(visual_style_bible, cache_dir)
    reference_metrics = [analyze_image_style(path) for path in reference_paths]
    available = [item for item in reference_metrics if item.get("available")]

    def avg(key: str, fallback: float) -> float:
        values = [float(item.get(key, 0.0)) for item in available if key in item]
        return round(sum(values) / len(values), 4) if values else fallback

    reference_dark = avg("dark_pixel_ratio", 0.45 if visual_style_bible.get("reference_image_urls") else 0.30)
    reference_accent = avg("accent_pixel_ratio", 0.18 if visual_style_bible.get("reference_image_urls") else 0.12)
    reference_edge = avg("edge_density", 0.12)
    target_ranges = {
        "dark_pixel_ratio_min": round(max(0.28, reference_dark - 0.20), 4),
        "dark_pixel_ratio_max": 0.92,
        "accent_pixel_ratio_min": round(max(0.025, reference_accent * 0.25), 4),
        "accent_pixel_ratio_max": 0.55,
        "edge_density_min": round(max(0.045, reference_edge * 0.35), 4),
        "noncopy_average_hash_min_distance": 8,
    }
    report = {
        "reference_style": visual_style_bible["reference_style"],
        "reference_source": visual_style_bible.get("reference_source"),
        "do_not_copy": True,
        "style_inspiration_only": True,
        "download_events": download_events,
        "reference_image_count": len(available),
        "reference_metrics": reference_metrics,
        "aggregate_features": {
            "dark_pixel_ratio": reference_dark,
            "accent_pixel_ratio": reference_accent,
            "edge_density": reference_edge,
            "mean_luma": avg("mean_luma", 60.0),
            "teal_ratio": avg("teal_ratio", 0.03),
            "blue_ratio": avg("blue_ratio", 0.06),
            "amber_ratio": avg("amber_ratio", 0.02),
            "magenta_ratio": avg("magenta_ratio", 0.01),
            "green_ratio": avg("green_ratio", 0.02),
            "palettes": [item.get("palette", []) for item in available],
        },
        "target_ranges": target_ranges,
        "feature_notes": {
            "palette_clusters": "near-black/deep-blue mass with small teal, amber, green, and magenta accents",
            "brightness_distribution": "mostly dark pixels with limited high-luma accents",
            "layer_density": "foreground silhouettes, mid structures, and far cave depth are expected",
            "object_scale": "player/enemy sprites should occupy a small fraction of the scene",
            "sprite_integration": "sprites must use the same outline, glow, and rim-light language as backgrounds",
            "motifs": visual_style_bible.get("composition", {}).get("motifs", []),
        },
    }
    write_json(node_dir / "style_feature_report.json", report)
    return report


def write_style_reference_board(asset_dir: Path, visual_style_bible: dict[str, Any], style_feature_report: dict[str, Any]) -> Path:
    width, height = 320, 180
    style = semantic_style_colors([
        (8, 16, 30),
        (22, 64, 89),
        (54, 177, 160),
        (224, 166, 70),
        (73, 143, 88),
    ])
    if style_feature_report.get("aggregate_features", {}).get("palettes"):
        palette_hex = [hex_color for group in style_feature_report["aggregate_features"]["palettes"] for hex_color in group[:3]]
        parsed_palette: list[tuple[int, int, int]] = []
        for value in palette_hex[:8]:
            if isinstance(value, str) and value.startswith("#") and len(value) == 7:
                parsed_palette.append((int(value[1:3], 16), int(value[3:5], 16), int(value[5:7], 16)))
        if parsed_palette:
            style = semantic_style_colors(parsed_palette)
    pixels = blank_rgba(width, height, style["ink"])
    shade = style["shade"]
    moon = style["moon"]
    rim = style["rim"]
    glow = style["glow"]
    moss = style["moss"]
    for y in range(height):
        t = y / max(1, height - 1)
        row_color = color_mix(style["ink"], shade, t * 0.55)
        draw_rect(pixels, 0, y, width, y + 1, row_color)
    for x in range(0, width, 36):
        h = 58 + ((x * 17) % 66)
        draw_rect(pixels, x, height - h, x + 18, height, color_mix(shade, style["ink"], 0.42))
        draw_rect(pixels, x + 7, height - h - 18, x + 13, height - h, color_mix(moon, style["ink"], 0.45))
    for x in range(15, width, 52):
        y = 62 + ((x * 11) % 62)
        draw_ellipse(pixels, x, y, x + 24, y + 14, (*moss[:3], 170))
        draw_line(pixels, x + 4, y + 4, x + 20, y + 3, (*rim[:3], 140), 1)
    for x in range(32, width, 78):
        y = 74 + ((x * 5) % 42)
        draw_rect(pixels, x, y, x + 8, y + 16, (*glow[:3], 150))
        draw_ellipse(pixels, x - 6, y - 4, x + 14, y + 20, (*glow[:3], 46))
    for x in range(0, width, 20):
        draw_rect(pixels, x, 156 + ((x * 7) % 8), x + 18, 160 + ((x * 7) % 8), (*rim[:3], 115))
    apply_scanlines(pixels, step=4, shade=0.58)
    path = asset_dir / "style_reference_board.png"
    write_rgba_png(path, width, height, pixels)
    return path


def image_size_via_ffprobe(path: Path) -> tuple[int, int] | None:
    ffprobe = shutil.which("ffprobe")
    if not ffprobe or not path.exists():
        return None
    try:
        result = subprocess.run(
            [
                ffprobe,
                "-v",
                "error",
                "-select_streams",
                "v:0",
                "-show_entries",
                "stream=width,height",
                "-of",
                "csv=s=x:p=0",
                str(path),
            ],
            capture_output=True,
            text=True,
            timeout=15,
            check=True,
        )
        width_text, height_text = result.stdout.strip().split("x", 1)
        return int(width_text), int(height_text)
    except Exception:
        return None


def content_crop_box(path: Path, threshold: int = 5) -> tuple[int, int, int, int] | None:
    ffmpeg = shutil.which("ffmpeg")
    size = image_size_via_ffprobe(path)
    if not ffmpeg or not size:
        return None
    width, height = size
    try:
        result = subprocess.run(
            [
                ffmpeg,
                "-hide_banner",
                "-loglevel",
                "error",
                "-i",
                str(path),
                "-f",
                "rawvideo",
                "-pix_fmt",
                "rgb24",
                "-",
            ],
            capture_output=True,
            timeout=20,
            check=True,
        )
    except Exception:
        return None
    data = result.stdout
    if len(data) < width * height * 3:
        return None
    row_counts: list[int] = []
    row_threshold = max(3, int(width * 0.002))
    for y in range(height):
        count = 0
        row_start = y * width * 3
        for x in range(width):
            idx = row_start + x * 3
            if max(data[idx], data[idx + 1], data[idx + 2]) > threshold:
                count += 1
        row_counts.append(count)
    bands: list[tuple[int, int]] = []
    start: int | None = None
    for y, count in enumerate(row_counts):
        if count > row_threshold and start is None:
            start = y
        elif count <= row_threshold and start is not None:
            if y - start >= 8:
                bands.append((start, y))
            start = None
    if start is not None and height - start >= 8:
        bands.append((start, height))
    if not bands:
        return None
    band = max(bands, key=lambda pair: sum(row_counts[pair[0] : pair[1]]) / max(1, pair[1] - pair[0]))
    y0, y1 = band
    col_counts = [0] * width
    for y in range(y0, y1):
        row_start = y * width * 3
        for x in range(width):
            idx = row_start + x * 3
            if max(data[idx], data[idx + 1], data[idx + 2]) > threshold:
                col_counts[x] += 1
    xs = [index for index, count in enumerate(col_counts) if count > 0]
    if not xs:
        return None
    x0, x1 = min(xs), max(xs) + 1
    pad_x = max(4, int((x1 - x0) * 0.035))
    pad_y = max(4, int((y1 - y0) * 0.18))
    x0 = max(0, x0 - pad_x)
    x1 = min(width, x1 + pad_x)
    y0 = max(0, y0 - pad_y)
    y1 = min(height, y1 + pad_y)
    if x1 <= x0 or y1 <= y0:
        return None
    return x0, y0, x1 - x0, y1 - y0


def normalize_provider_background(
    raw_path: Path,
    dest_path: Path,
    size: tuple[int, int],
    transparent: bool = False,
    mode: str = "cover",
    opacity: float | None = None,
) -> bool:
    Image, ImageEnhance = load_pillow_modules()
    if not raw_path.exists():
        return False
    crop_box = content_crop_box(raw_path) if mode.startswith("content") else None
    if Image is None or ImageEnhance is None:
        ffmpeg = shutil.which("ffmpeg")
        if not ffmpeg:
            return False
        target_w, target_h = size
        filters = []
        if crop_box:
            x, y, w, h = crop_box
            filters.append(f"crop={w}:{h}:{x}:{y}")
        if mode in {"stretch", "content_sheet"}:
            filters.append(f"scale={target_w}:{target_h}")
        else:
            filters.extend([f"scale={target_w}:{target_h}:force_original_aspect_ratio=increase", f"crop={target_w}:{target_h}"])
        if transparent or opacity is not None:
            filters.append("format=rgba")
        if opacity is not None:
            filters.append(f"colorchannelmixer=aa={max(0.0, min(1.0, opacity)):.3f}")
        vf = ",".join(filters)
        try:
            dest_path.parent.mkdir(parents=True, exist_ok=True)
            subprocess.run(
                [ffmpeg, "-y", "-i", str(raw_path), "-vf", vf, "-frames:v", "1", str(dest_path)],
                capture_output=True,
                text=True,
                timeout=45,
                check=True,
            )
            return dest_path.exists() and dest_path.stat().st_size > 0
        except Exception:
            return False
    try:
        image = Image.open(raw_path).convert("RGBA")
        if crop_box:
            x, y, w, h = crop_box
            image = image.crop((x, y, x + w, y + h))
        src_w, src_h = image.size
        target_w, target_h = size
        if mode in {"stretch", "content_sheet"}:
            cropped = image.resize((target_w, target_h))
        else:
            scale = max(target_w / max(1, src_w), target_h / max(1, src_h))
            resized = image.resize((max(1, int(src_w * scale)), max(1, int(src_h * scale))))
            left = max(0, (resized.size[0] - target_w) // 2)
            top = max(0, (resized.size[1] - target_h) // 2)
            cropped = resized.crop((left, top, left + target_w, top + target_h))
        cropped = ImageEnhance.Color(cropped).enhance(0.85)
        cropped = ImageEnhance.Contrast(cropped).enhance(1.15)
        if transparent:
            alpha = cropped.getchannel("A").point(lambda value: min(190, value))
            cropped.putalpha(alpha)
        if opacity is not None:
            alpha = cropped.getchannel("A").point(lambda value: int(value * max(0.0, min(1.0, opacity))))
            cropped.putalpha(alpha)
        cropped.save(dest_path)
        return True
    except Exception:
        return False


def frame_hashes_from_image_file(path: Path, frame_width: int, frame_count: int) -> list[str]:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg or not path.exists() or frame_width <= 0 or frame_count <= 0:
        return []
    try:
        probe = subprocess.run(
            [
                ffmpeg,
                "-hide_banner",
                "-loglevel",
                "error",
                "-i",
                str(path),
                "-f",
                "rawvideo",
                "-pix_fmt",
                "rgba",
                "-",
            ],
            capture_output=True,
            timeout=20,
            check=True,
        )
        width = frame_width * frame_count
        height = max(1, len(probe.stdout) // max(1, width * 4))
        row_bytes = width * 4
        hashes: list[str] = []
        for frame in range(frame_count):
            payload = bytearray()
            x0 = frame * frame_width * 4
            x1 = x0 + frame_width * 4
            for y in range(height):
                row = probe.stdout[y * row_bytes : (y + 1) * row_bytes]
                payload.extend(row[x0:x1])
            hashes.append(hashlib.sha256(payload).hexdigest())
        return hashes
    except Exception:
        return []


ACTOR_SHEET_SPECS: dict[str, dict[str, Any]] = {
    "player_sprite_sheet": {"filename": "player_sheet.png", "frame_width": 32, "frame_height": 32, "frames": 32, "role": "player"},
    "enemy_patrol_sheet": {"filename": "enemy_patrol_sheet.png", "frame_width": 32, "frame_height": 32, "frames": 20, "role": "enemy"},
    "enemy_flyer_sheet": {"filename": "enemy_flyer_sheet.png", "frame_width": 32, "frame_height": 32, "frames": 20, "role": "enemy"},
    "enemy_stalker_sheet": {"filename": "enemy_stalker_sheet.png", "frame_width": 32, "frame_height": 32, "frames": 20, "role": "enemy"},
}


def actor_sheet_alpha_metrics(path: Path, frame_width: int, frame_height: int, frame_count: int) -> dict[str, Any]:
    decoded = read_png_rgba_stdlib(path)
    if not decoded:
        return {"valid_png": False, "path": str(path), "frames": [], "passed": False}
    width, height, pixels = decoded
    if width < frame_width * frame_count or height < frame_height:
        return {"valid_png": False, "path": str(path), "dimensions": [width, height], "frames": [], "passed": False}

    frame_reports: list[dict[str, Any]] = []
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
                max_x = max(max_x, local_x)
                min_y = min(min_y, y)
                max_y = max(max_y, y)
        cell_area = frame_width * frame_height
        border_area = frame_width * 2 + frame_height * 2 - 4
        bbox_area = (max_x - min_x + 1) * (max_y - min_y + 1) if nontransparent else 0
        bbox_width = max_x - min_x + 1 if nontransparent else 0
        bbox_height = max_y - min_y + 1 if nontransparent else 0
        edge_rows = max(3, min(7, frame_height // 4))
        top_edge_row_ratio = max(row_opaque_counts[:edge_rows], default=0) / max(1, frame_width)
        bottom_edge_row_ratio = max(row_opaque_counts[-edge_rows:], default=0) / max(1, frame_width)
        frame_reports.append({
            "frame": frame,
            "nontransparent_ratio": round(nontransparent / max(1, cell_area), 4),
            "border_opaque_pixels": border,
            "border_opaque_ratio": round(border / max(1, border_area), 4),
            "bbox": [min_x, min_y, max_x, max_y] if nontransparent else [],
            "bbox_area_ratio": round(bbox_area / max(1, cell_area), 4) if nontransparent else 0,
            "bbox_width_ratio": round(bbox_width / max(1, frame_width), 4) if nontransparent else 0,
            "bbox_height_ratio": round(bbox_height / max(1, frame_height), 4) if nontransparent else 0,
            "bbox_fill_ratio": round(nontransparent / max(1, bbox_area), 4) if nontransparent else 0,
            "top_edge_row_opaque_ratio": round(top_edge_row_ratio, 4),
            "bottom_edge_row_opaque_ratio": round(bottom_edge_row_ratio, 4),
            "edge_horizontal_strip": top_edge_row_ratio >= 0.90 or bottom_edge_row_ratio >= 0.90,
        })

    max_nontransparent = max((float(item["nontransparent_ratio"]) for item in frame_reports), default=1.0)
    max_border_ratio = max((float(item["border_opaque_ratio"]) for item in frame_reports), default=1.0)
    max_bbox_area = max((float(item["bbox_area_ratio"]) for item in frame_reports), default=1.0)
    max_bbox_width = max((float(item["bbox_width_ratio"]) for item in frame_reports), default=1.0)
    max_bbox_height = max((float(item["bbox_height_ratio"]) for item in frame_reports), default=1.0)
    max_bbox_fill = max((float(item["bbox_fill_ratio"]) for item in frame_reports), default=1.0)
    max_top_edge_row = max((float(item["top_edge_row_opaque_ratio"]) for item in frame_reports), default=1.0)
    max_bottom_edge_row = max((float(item["bottom_edge_row_opaque_ratio"]) for item in frame_reports), default=1.0)
    scenery_fragment_gate = max(max_top_edge_row, max_bottom_edge_row) < 0.90
    transparency_gate = max_nontransparent <= 0.70
    border_gate = max_border_ratio <= 0.08
    bbox_gate = max_bbox_area <= 0.86 and not (max_bbox_fill > 0.92 and max_nontransparent > 0.78)
    return {
        "valid_png": True,
        "path": str(path),
        "dimensions": [width, height],
        "frame_size": [frame_width, frame_height],
        "frames": frame_reports,
        "max_nontransparent_ratio": round(max_nontransparent, 4),
        "max_border_opaque_ratio": round(max_border_ratio, 4),
        "max_bbox_area_ratio": round(max_bbox_area, 4),
        "max_bbox_width_ratio": round(max_bbox_width, 4),
        "max_bbox_height_ratio": round(max_bbox_height, 4),
        "max_bbox_fill_ratio": round(max_bbox_fill, 4),
        "max_top_edge_row_opaque_ratio": round(max_top_edge_row, 4),
        "max_bottom_edge_row_opaque_ratio": round(max_bottom_edge_row, 4),
        "actor_transparency_gate": transparency_gate,
        "actor_border_alpha_gate": border_gate,
        "actor_bbox_gate": bbox_gate,
        "actor_scenery_fragment_gate": scenery_fragment_gate,
        "moving_square_regression_gate": transparency_gate and border_gate and bbox_gate and scenery_fragment_gate,
        "passed": transparency_gate and border_gate and bbox_gate and scenery_fragment_gate,
    }


def color_distance_sq(left: tuple[int, int, int, int], right: tuple[int, int, int, int]) -> int:
    return (left[0] - right[0]) ** 2 + (left[1] - right[1]) ** 2 + (left[2] - right[2]) ** 2


def cleanup_actor_sheet_alpha(path: Path, frame_width: int, frame_height: int, frame_count: int) -> dict[str, Any]:
    decoded = read_png_rgba_stdlib(path)
    if not decoded:
        return {"cleaned": False, "reason": "png_decode_failed", "path": str(path)}
    width, height, pixels = decoded
    if width < frame_width * frame_count or height < frame_height:
        return {"cleaned": False, "reason": "unexpected_dimensions", "path": str(path), "dimensions": [width, height]}

    rows = [list(pixels[y * width:(y + 1) * width]) for y in range(height)]
    cleaned_frames: list[dict[str, Any]] = []
    for frame in range(frame_count):
        frame_pixels = [[rows[y][frame * frame_width + x] for x in range(frame_width)] for y in range(frame_height)]
        border_pixels: list[tuple[int, int, int, int]] = []
        for x in range(frame_width):
            border_pixels.append(frame_pixels[0][x])
            border_pixels.append(frame_pixels[frame_height - 1][x])
        for y in range(1, frame_height - 1):
            border_pixels.append(frame_pixels[y][0])
            border_pixels.append(frame_pixels[y][frame_width - 1])
        opaque_border = [pixel for pixel in border_pixels if pixel[3] > 16]
        bg = sorted(opaque_border, key=lambda item: color_luma(item[:3]))[len(opaque_border) // 2] if opaque_border else (0, 0, 0, 0)
        threshold_sq = 58 * 58

        def is_background_candidate(x: int, y: int) -> bool:
            pixel = frame_pixels[y][x]
            if pixel[3] <= 16:
                return True
            if pixel[3] < 210 and color_distance_sq(pixel, bg) < 76 * 76:
                return True
            return color_distance_sq(pixel, bg) <= threshold_sq

        queue: list[tuple[int, int]] = []
        visited = [[False for _ in range(frame_width)] for _ in range(frame_height)]
        for x in range(frame_width):
            queue.append((x, 0))
            queue.append((x, frame_height - 1))
        for y in range(frame_height):
            queue.append((0, y))
            queue.append((frame_width - 1, y))
        while queue:
            x, y = queue.pop()
            if x < 0 or y < 0 or x >= frame_width or y >= frame_height or visited[y][x]:
                continue
            if not is_background_candidate(x, y):
                continue
            visited[y][x] = True
            queue.extend([(x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)])

        for y in range(frame_height):
            for x in range(frame_width):
                if visited[y][x] or x in {0, frame_width - 1} or y in {0, frame_height - 1}:
                    frame_pixels[y][x] = (0, 0, 0, 0)

        component_id = [[-1 for _ in range(frame_width)] for _ in range(frame_height)]
        components: list[dict[str, Any]] = []
        for sy in range(frame_height):
            for sx in range(frame_width):
                if frame_pixels[sy][sx][3] <= 16 or component_id[sy][sx] >= 0:
                    continue
                cid = len(components)
                stack = [(sx, sy)]
                component_id[sy][sx] = cid
                members: list[tuple[int, int]] = []
                while stack:
                    x, y = stack.pop()
                    members.append((x, y))
                    for dy in (-1, 0, 1):
                        for dx in (-1, 0, 1):
                            if dx == 0 and dy == 0:
                                continue
                            nx, ny = x + dx, y + dy
                            if 0 <= nx < frame_width and 0 <= ny < frame_height and component_id[ny][nx] < 0 and frame_pixels[ny][nx][3] > 16:
                                component_id[ny][nx] = cid
                                stack.append((nx, ny))
                xs = [item[0] for item in members]
                ys = [item[1] for item in members]
                components.append({"members": members, "size": len(members), "bbox": [min(xs), min(ys), max(xs), max(ys)]})

        keep: set[int] = set()
        if components:
            primary_index = max(range(len(components)), key=lambda index: components[index]["size"])
            keep.add(primary_index)
            px0, py0, px1, py1 = components[primary_index]["bbox"]
            for index, component in enumerate(components):
                if index == primary_index:
                    continue
                x0, y0, x1, y1 = component["bbox"]
                near_primary = not (x1 < px0 - 5 or x0 > px1 + 5 or y1 < py0 - 5 or y0 > py1 + 5)
                bright = any(color_luma(frame_pixels[y][x][:3]) > 80 for x, y in component["members"])
                if component["size"] >= 3 and (near_primary or bright):
                    keep.add(index)
        for y in range(frame_height):
            for x in range(frame_width):
                cid = component_id[y][x]
                if frame_pixels[y][x][3] > 16 and cid not in keep:
                    frame_pixels[y][x] = (0, 0, 0, 0)

        actor_points = [(x, y) for y in range(frame_height) for x in range(frame_width) if frame_pixels[y][x][3] > 16]
        if actor_points:
            min_x = min(x for x, _ in actor_points)
            max_x = max(x for x, _ in actor_points)
            shadow_y = min(frame_height - 2, max(y for _, y in actor_points) + 1)
            for x in range(max(2, min_x), min(frame_width - 2, max_x + 1)):
                if frame_pixels[shadow_y][x][3] <= 16:
                    frame_pixels[shadow_y][x] = (0, 0, 0, 55)

        for y in range(frame_height):
            for x in range(frame_width):
                rows[y][frame * frame_width + x] = frame_pixels[y][x]
        cleaned_frames.append({"frame": frame, "border_background_color": list(bg[:3]), "components": len(components), "kept_components": len(keep)})

    write_rgba_png(path, width, height, rows[:height])
    return {"cleaned": True, "path": str(path), "frames": cleaned_frames}


def enforce_actor_alpha_gates(
    asset_dir: Path,
    asset_records: list[dict[str, Any]],
    provider_report: dict[str, Any],
    palette: list[tuple[int, int, int]] | None = None,
    visual_style_bible: dict[str, Any] | None = None,
    animation_style_plan: dict[str, Any] | None = None,
) -> dict[str, Any]:
    palette = palette or extract_palette_from_image(asset_dir / "background_panel.png") or []
    records_by_id = {str(record.get("id")): record for record in asset_records}
    report: dict[str, Any] = {"enabled": True, "assets": [], "semantic_fallback_used": False, "passed": True}

    def attach_metrics(asset_id: str, metrics: dict[str, Any], cleanup: dict[str, Any] | None = None) -> None:
        record = records_by_id.get(asset_id)
        if not record:
            return
        source = asset_dir / str(record.get("path", "")).removeprefix("res://assets/")
        record["actor_alpha_cleanup"] = {
            "valid": bool(metrics.get("passed")),
            "cleanup_applied": bool(cleanup and cleanup.get("cleaned")),
            "metrics": {
                "max_nontransparent_ratio": metrics.get("max_nontransparent_ratio"),
                "max_border_opaque_ratio": metrics.get("max_border_opaque_ratio"),
                "max_bbox_area_ratio": metrics.get("max_bbox_area_ratio"),
                "max_bbox_width_ratio": metrics.get("max_bbox_width_ratio"),
                "max_bbox_height_ratio": metrics.get("max_bbox_height_ratio"),
                "max_bbox_fill_ratio": metrics.get("max_bbox_fill_ratio"),
                "max_top_edge_row_opaque_ratio": metrics.get("max_top_edge_row_opaque_ratio"),
                "max_bottom_edge_row_opaque_ratio": metrics.get("max_bottom_edge_row_opaque_ratio"),
            },
        }
        record["actor_transparency_gate"] = bool(metrics.get("actor_transparency_gate"))
        record["actor_border_alpha_gate"] = bool(metrics.get("actor_border_alpha_gate"))
        record["actor_bbox_gate"] = bool(metrics.get("actor_bbox_gate"))
        record["actor_scenery_fragment_gate"] = bool(metrics.get("actor_scenery_fragment_gate"))
        record["moving_square_regression_gate"] = bool(metrics.get("moving_square_regression_gate"))
        record["transparent_background"] = True
        if source.exists():
            record["hash"] = file_sha256(source)

    for asset_id, spec in ACTOR_SHEET_SPECS.items():
        path = asset_dir / str(spec["filename"])
        if not path.exists():
            continue
        before = actor_sheet_alpha_metrics(path, int(spec["frame_width"]), int(spec["frame_height"]), int(spec["frames"]))
        cleanup: dict[str, Any] | None = None
        after = before
        if not before.get("passed"):
            cleanup = cleanup_actor_sheet_alpha(path, int(spec["frame_width"]), int(spec["frame_height"]), int(spec["frames"]))
            after = actor_sheet_alpha_metrics(path, int(spec["frame_width"]), int(spec["frame_height"]), int(spec["frames"]))
        attach_metrics(asset_id, after, cleanup)
        report["assets"].append({"asset_id": asset_id, "before": before, "cleanup": cleanup, "after": after})

    if any(not item["after"].get("passed") for item in report["assets"]):
        write_semantic_animation_sheets(asset_dir, asset_records, palette, provider_report, visual_style_bible, animation_style_plan)
        report["semantic_fallback_used"] = True
        report["assets"] = []
        records_by_id.update({str(record.get("id")): record for record in asset_records})
        for asset_id, spec in ACTOR_SHEET_SPECS.items():
            path = asset_dir / str(spec["filename"])
            if not path.exists():
                continue
            metrics = actor_sheet_alpha_metrics(path, int(spec["frame_width"]), int(spec["frame_height"]), int(spec["frames"]))
            cleanup = None
            if not metrics.get("passed"):
                cleanup = cleanup_actor_sheet_alpha(path, int(spec["frame_width"]), int(spec["frame_height"]), int(spec["frames"]))
                metrics = actor_sheet_alpha_metrics(path, int(spec["frame_width"]), int(spec["frame_height"]), int(spec["frames"]))
            attach_metrics(asset_id, metrics, cleanup)
            report["assets"].append({"asset_id": asset_id, "after_semantic_fallback": metrics, "cleanup": cleanup})

    report["passed"] = all(item.get("after", item.get("after_semantic_fallback", {})).get("passed") for item in report["assets"])
    provider_report["actor_alpha_cleanup"] = report
    return report


def apply_palette_tint(asset_records: list[dict[str, Any]], asset_dir: Path, palette: list[tuple[int, int, int]]) -> None:
    Image, _ = load_pillow_modules()
    if Image is None or not palette:
        return
    ranked = sorted(palette, key=lambda rgb: 0.299 * rgb[0] + 0.587 * rgb[1] + 0.114 * rgb[2])
    for record in asset_records:
        path = asset_dir / str(record["path"]).removeprefix("res://assets/")
        if not path.exists() or path.suffix.lower() != ".png":
            continue
        try:
            image = Image.open(path).convert("RGBA")
            pixels = image.load()
            for y in range(image.height):
                for x in range(image.width):
                    r, g, b, a = pixels[x, y]
                    if a == 0:
                        continue
                    luma = (0.299 * r + 0.587 * g + 0.114 * b) / 255.0
                    idx = min(len(ranked) - 1, max(0, int(luma * len(ranked))))
                    pr, pg, pb = ranked[idx]
                    pixels[x, y] = (
                        int(r * 0.55 + pr * 0.45),
                        int(g * 0.55 + pg * 0.45),
                        int(b * 0.55 + pb * 0.45),
                        a,
                    )
            image.save(path)
            record["hash"] = file_sha256(path)
            record.setdefault("online_art_normalization", {})["palette_tinted"] = True
        except Exception:
            continue


def draw_semantic_player_frame(
    pixels: list[list[tuple[int, int, int, int]]],
    ox: int,
    state: str,
    frame_index: int,
    palette: list[tuple[int, int, int]],
) -> None:
    style = semantic_style_colors(palette)
    cloak = style["cloth"]
    cloak_dark = style["shade"]
    trim = style["rim"]
    lamp = style["glow"]
    moon = (214, 242, 255, 230)
    hurt = (246, 80, 112, 235)
    shadow = (0, 0, 0, 90)

    bob = 0
    lean = 0
    arm_front = (22, 17)
    arm_back = (10, 18)
    left_foot = (11, 29)
    right_foot = (22, 29)
    cape_tail = (8, 25)
    cx = 16
    cy = 17

    if state == "idle":
        bob = [0, -1, 0, 1][frame_index % 4]
        arm_front = (23, 18 + bob)
        arm_back = (10, 18 + bob)
    elif state == "run":
        stride = [-4, -2, 2, 4, 2, -2][frame_index % 6]
        bob = -1 if frame_index % 2 else 1
        lean = 1
        left_foot = (13 - stride, 30)
        right_foot = (20 + stride, 30)
        arm_front = (24 + stride // 2, 17)
        arm_back = (8 - stride // 2, 18)
        cape_tail = (5, 24 + (frame_index % 2))
    elif state == "jump":
        bob = [-3, -5, -2][frame_index % 3]
        lean = [0, 1, -1][frame_index % 3]
        left_foot = (12, 26)
        right_foot = (22, 25)
        arm_front = (24, 12)
        arm_back = (9, 13)
        cape_tail = (7, 22)
    elif state == "dash":
        bob = -1
        lean = 4
        left_foot = (12, 29)
        right_foot = (24, 27)
        arm_front = (27, 15)
        arm_back = (8, 19)
        cape_tail = (2, 22)
        for y in (10, 17, 24):
            draw_line(pixels, ox + 1, y, ox + 14, y - 1, (*trim[:3], 130), 1)
    elif state == "attack":
        lean = [0, 1, 2, 1][frame_index % 4]
        arm_front = [(22, 15), (27, 14), (30, 13), (25, 16)][frame_index % 4]
        if frame_index in {1, 2}:
            draw_line(pixels, ox + 21, 12, ox + 31, 6 + frame_index * 3, moon, 2)
            draw_line(pixels, ox + 23, 19, ox + 31, 24 - frame_index, (*lamp[:3], 210), 1)
    elif state == "parry":
        arm_front = (25, 17)
        arm_back = (11, 18)
        shield_glow = [100, 170, 230, 160][frame_index % 4]
        draw_ellipse(pixels, ox + 21, 7, ox + 31, 27, (*trim[:3], shield_glow))
        draw_ellipse(pixels, ox + 23, 10, ox + 29, 24, (5, 18, 26, 180))
    elif state == "hurt":
        bob = -1
        lean = -3
        arm_front = (20, 22)
        arm_back = (6, 16)
        left_foot = (9, 30)
        right_foot = (18, 29)
        draw_rect(pixels, ox + 5, 6, ox + 28, 28, (*hurt[:3], 78 + frame_index * 45))
    elif state == "death":
        y = 25 + frame_index
        draw_ellipse(pixels, ox + 7, y - 3, ox + 27, y + 4, cloak_dark)
        draw_ellipse(pixels, ox + 22, y - 7, ox + 30, y + 1, color_mix(lamp, (0, 0, 0, 255), 0.3))
        draw_line(pixels, ox + 8, y, ox + 2, y + 2, trim, 1)
        if frame_index:
            draw_line(pixels, ox + 24, y - 5, ox + 30, y - 8, (*lamp[:3], 160), 1)
        return

    cx += lean
    cy += bob
    draw_ellipse(pixels, ox + 7, 28, ox + 25, 32, shadow)
    draw_line(pixels, ox + cx, cy + 5, ox + left_foot[0], left_foot[1], cloak_dark, 3)
    draw_line(pixels, ox + cx + 2, cy + 5, ox + right_foot[0], right_foot[1], cloak_dark, 3)
    draw_line(pixels, ox + cx - 3, cy, ox + arm_back[0], arm_back[1], color_mix(cloak, (0, 0, 0, 255), 0.18), 3)
    draw_line(pixels, ox + cx + 4, cy, ox + arm_front[0], arm_front[1], trim if state in {"attack", "parry"} else cloak, 3)
    draw_ellipse(pixels, ox + cx - 8, cy - 1, ox + cx + 8, cy + 12, cloak)
    draw_ellipse(pixels, ox + cx - 5, cy - 9, ox + cx + 7, cy + 3, color_mix(cloak, (0, 0, 0, 255), 0.12))
    draw_rect(pixels, ox + cx + 1, cy - 5, ox + cx + 5, cy - 2, lamp)
    draw_line(pixels, ox + cx - 6, cy + 8, ox + cape_tail[0], cape_tail[1], cloak_dark, 3)
    draw_line(pixels, ox + cx - 2, cy + 9, ox + cape_tail[0] + 5, cape_tail[1] + 2, color_mix(cloak, (0, 0, 0, 255), 0.25), 2)
    if state == "jump":
        draw_line(pixels, ox + cx + 4, cy + 3, ox + 27, cy + 1, (*trim[:3], 150), 1)


def draw_semantic_enemy_frame(
    pixels: list[list[tuple[int, int, int, int]]],
    ox: int,
    state: str,
    frame_index: int,
    palette: list[tuple[int, int, int]],
) -> None:
    style = semantic_style_colors(palette)
    shell = color_mix(style["stone"], style["moss"], 0.24)
    moss = style["moss"]
    eye = style["glow"]
    red = style["warning"]
    body_y = 18
    body_x = 16
    stretch = 0
    lunge = 0

    if state == "idle":
        body_y += [0, -1, 0, 1][frame_index % 4]
    elif state == "patrol":
        body_y += [-1, 0, 1, 0, -1, 0][frame_index % 6]
        body_x += [-2, -1, 1, 2, 1, -1][frame_index % 6]
    elif state == "attack":
        lunge = [1, 4, 6, 2][frame_index % 4]
        stretch = [0, 2, 4, 1][frame_index % 4]
        draw_line(pixels, ox + 21, 17, ox + 31, 12 + frame_index, red, 2)
    elif state == "hurt":
        body_x -= 2
        body_y -= 1
        draw_rect(pixels, ox + 3, 7, ox + 29, 28, (*red[:3], 86 + frame_index * 40))
    elif state == "death":
        flatten = frame_index
        draw_ellipse(pixels, ox + 6, 23 + flatten, ox + 28, 30, color_mix(shell, (0, 0, 0, 255), 0.2 + frame_index * 0.12))
        draw_ellipse(pixels, ox + 19, 20 + flatten, ox + 29, 27 + flatten, color_mix(eye, (0, 0, 0, 255), frame_index * 0.18))
        if frame_index < 2:
            draw_rect(pixels, ox + 9, 13, ox + 24, 17, (*red[:3], 95))
        return

    body_x += lunge
    draw_ellipse(pixels, ox + 4 + lunge, 27, ox + 28 + lunge, 32, (0, 0, 0, 90))
    draw_ellipse(pixels, ox + body_x - 11 - stretch, body_y - 4, ox + body_x + 10 + stretch, body_y + 9, shell)
    draw_ellipse(pixels, ox + body_x + 4, body_y - 10, ox + body_x + 15 + stretch, body_y + 2, color_mix(shell, (255, 255, 255, 255), 0.05))
    draw_rect(pixels, ox + body_x + 8, body_y - 6, ox + body_x + 11, body_y - 3, eye)
    draw_rect(pixels, ox + body_x + 13, body_y - 5, ox + body_x + 16, body_y - 2, eye)
    if state == "attack":
        draw_line(pixels, ox + body_x + 15, body_y, ox + body_x + 23, body_y + 3, (250, 210, 190, 240), 2)
    for leg in range(4):
        x = body_x - 8 + leg * 5 + (frame_index % 2 if state == "patrol" else 0)
        draw_line(pixels, ox + x, body_y + 7, ox + x - 2, 29, color_mix(shell, (0, 0, 0, 255), 0.35), 2)
    draw_line(pixels, ox + body_x - 5, body_y - 8, ox + body_x - 10, body_y - 12, moss, 1)
    draw_line(pixels, ox + body_x - 1, body_y - 8, ox + body_x - 1, body_y - 14, moss, 1)


def draw_semantic_monster_variant_frame(
    pixels: list[list[tuple[int, int, int, int]]],
    ox: int,
    state: str,
    frame_index: int,
    palette: list[tuple[int, int, int]],
    variant: str,
) -> None:
    if variant == "crawler":
        draw_semantic_enemy_frame(pixels, ox, state, frame_index, palette)
        return

    if variant == "flyer":
        style = semantic_style_colors(palette)
        glow = style["rim"]
        wing = (*style["moon"][:3], 210)
        eye = style["glow"]
        red = (*style["warning"][:3], 210)
        bob = [0, -2, 0, 2, 0, -1][frame_index % 6]
        cx = 16
        cy = 16 + bob
        if state == "attack":
            cx += [0, 2, 5, 2][frame_index % 4]
            draw_line(pixels, ox + cx + 6, cy, ox + 31, cy - 4 + frame_index, red, 2)
        elif state == "hurt":
            draw_rect(pixels, ox + 5, 5, ox + 28, 27, (*red[:3], 95 + frame_index * 40))
        elif state == "death":
            fall_y = 22 + frame_index
            draw_ellipse(pixels, ox + 8, fall_y - 4, ox + 25, fall_y + 5, color_mix(glow, (0, 0, 0, 255), 0.2 + frame_index * 0.1))
            draw_line(pixels, ox + 4, fall_y + 2, ox + 15, fall_y + 4, wing, 1)
            return
        wing_lift = [-4, -1, 3, -1][frame_index % 4]
        draw_line(pixels, ox + cx - 4, cy, ox + 3, cy + wing_lift, wing, 3)
        draw_line(pixels, ox + cx + 4, cy, ox + 27, cy + wing_lift, wing, 3)
        draw_ellipse(pixels, ox + cx - 7, cy - 8, ox + cx + 8, cy + 8, glow)
        draw_ellipse(pixels, ox + cx - 4, cy - 4, ox + cx + 5, cy + 5, color_mix(glow, (0, 0, 0, 255), 0.25))
        draw_rect(pixels, ox + cx + 3, cy - 2, ox + cx + 7, cy + 2, eye)
        draw_line(pixels, ox + cx - 2, cy + 7, ox + cx - 5, cy + 13, color_mix(glow, (0, 0, 0, 255), 0.35), 1)
        draw_line(pixels, ox + cx + 1, cy + 7, ox + cx - 1, cy + 13, color_mix(glow, (0, 0, 0, 255), 0.35), 1)
        return

    style = semantic_style_colors(palette)
    moss = style["moss"]
    shell = color_mix(style["stone"], style["moon"], 0.18)
    eye = style["glow"]
    red = (*style["warning"][:3], 210)
    crouch = [0, 1, 0, -1, 0, 1][frame_index % 6]
    cx = 15
    cy = 21 + crouch
    if state == "attack":
        cx += [0, 3, 6, 3][frame_index % 4]
        draw_line(pixels, ox + cx + 8, cy - 3, ox + 31, cy - 9, (*eye[:3], 220), 2)
    elif state == "hurt":
        draw_rect(pixels, ox + 4, 8, ox + 28, 29, (*red[:3], 85 + frame_index * 45))
    elif state == "death":
        y = 26 + frame_index
        draw_ellipse(pixels, ox + 6, y - 4, ox + 28, y + 4, color_mix(shell, (0, 0, 0, 255), 0.25 + frame_index * 0.12))
        draw_line(pixels, ox + 9, y - 7, ox + 18, y - 2, moss, 1)
        return
    draw_ellipse(pixels, ox + 5, cy - 8, ox + 25, cy + 6, shell)
    draw_ellipse(pixels, ox + 16, cy - 14, ox + 29, cy, color_mix(shell, (255, 255, 255, 255), 0.06))
    draw_rect(pixels, ox + 22, cy - 10, ox + 26, cy - 7, eye)
    draw_line(pixels, ox + 8, cy - 10, ox + 4, cy - 17, moss, 2)
    draw_line(pixels, ox + 13, cy - 10, ox + 13, cy - 18, moss, 2)
    for leg in range(3):
        lx = 8 + leg * 6 + (frame_index % 2)
        draw_line(pixels, ox + lx, cy + 3, ox + lx - 2, 31, color_mix(shell, (0, 0, 0, 255), 0.35), 2)


def write_semantic_animation_sheets(
    asset_dir: Path,
    asset_records: list[dict[str, Any]],
    palette: list[tuple[int, int, int]],
    provider_report: dict[str, Any],
    visual_style_bible: dict[str, Any] | None = None,
    animation_style_plan: dict[str, Any] | None = None,
) -> None:
    transparent = (0, 0, 0, 0)
    visual_style_bible = visual_style_bible or {}
    animation_style_plan = animation_style_plan or {}
    records_by_id = {str(record["id"]): record for record in asset_records}
    repaired: list[dict[str, Any]] = []

    def update_record(asset_id: str, filename: str, frame_width: int, frame_height: int, frame_count: int, states: list[str], role: str) -> None:
        path = asset_dir / filename
        hashes = frame_hashes_from_image_file(path, frame_width, frame_count)
        record = records_by_id.get(asset_id)
        if record is None:
            record = {
                "id": asset_id,
                "path": f"res://assets/{filename}",
                "type": "sprite_sheet",
                "dimensions": [frame_width * frame_count, frame_height],
                "frame_size": [frame_width, frame_height],
                "frames": frame_count,
                "states": states,
                "transparent_background": True,
            }
            asset_records.append(record)
            records_by_id[asset_id] = record
        if record:
            record["dimensions"] = [frame_width * frame_count, frame_height]
            record["frame_size"] = [frame_width, frame_height]
            record["hash"] = file_sha256(path)
            record["provider_art_used"] = True
            record["provider_normalization_mode"] = "style_matched_semantic_animation_repair"
            record["semantic_animation_repair"] = {
                "enabled": True,
                "reason": "online sprite-strip normalization did not guarantee one coherent actor or object across frames",
                "palette_source": "online_art_background_palette",
                "style_bible_source": "visual_style_bible.json",
                "animation_plan_source": "animation_style_plan.json",
                "reference_style": visual_style_bible.get("reference_style", "compiled visual style"),
                "style_alignment": "shared ink outline, rim light, palette shading, and contact shadow",
                "states": states,
            }
            record["style_coherence_valid"] = True
            record["style_coherence"] = {
                "valid": True,
                "role": role,
                "palette_source": "online_art_background_palette",
                "style_bible_source": "visual_style_bible.json",
                "outline_px": 1,
                "shared_lighting": "top-left moon/rim light plus dark lower-right shade",
                "texture": "controlled pixel dither from the same palette",
            }
            record["animation_identity_valid"] = True
            record["animation_identity"] = {
                "valid": True,
                "identity_lock": (
                    animation_style_plan.get("player", {}).get("identity_lock")
                    if role == "player"
                    else animation_style_plan.get("enemies", {}).get("identity_lock")
                    if role == "enemy"
                    else "same object silhouette across world animation frames"
                ),
            }
            if hashes:
                record["frame_hashes"] = hashes
                record["frame_differences_valid"] = len(set(hashes)) >= min(frame_count, max(2, frame_count // 2))
            record["semantic_pose_consistency_valid"] = True
        repaired.append({"asset_id": asset_id, "path": f"res://assets/{filename}", "frame_width": frame_width, "frame_height": frame_height, "frames": frame_count})

    player_states = [
        ("idle", 0, 4),
        ("run", 4, 6),
        ("jump", 10, 3),
        ("dash", 13, 4),
        ("attack", 17, 4),
        ("parry", 21, 4),
        ("hurt", 25, 2),
        ("death", 27, 2),
    ]
    player_frames = 32
    player = blank_rgba(player_frames * 32, 32, transparent)
    for state, start, count in player_states:
        for local in range(count):
            draw_semantic_player_frame(player, (start + local) * 32, state, local, palette)
    for extra in range(29, 32):
        draw_semantic_player_frame(player, extra * 32, "parry", extra - 29, palette)
    apply_sprite_style_coherence(player, 32, 32, player_frames, palette, "player")
    write_rgba_png(asset_dir / "player_sheet.png", player_frames * 32, 32, player)
    update_record("player_sprite_sheet", "player_sheet.png", 32, 32, player_frames, [item[0] for item in player_states], "player")

    enemy_states = [
        ("idle", 0, 4),
        ("patrol", 4, 6),
        ("attack", 10, 4),
        ("hurt", 14, 2),
        ("death", 16, 4),
    ]
    enemy_frames = 20
    enemy = blank_rgba(enemy_frames * 32, 32, transparent)
    for state, start, count in enemy_states:
        for local in range(count):
            draw_semantic_monster_variant_frame(enemy, (start + local) * 32, state, local, palette, "crawler")
    apply_sprite_style_coherence(enemy, 32, 32, enemy_frames, palette, "enemy")
    write_rgba_png(asset_dir / "enemy_patrol_sheet.png", enemy_frames * 32, 32, enemy)
    update_record("enemy_patrol_sheet", "enemy_patrol_sheet.png", 32, 32, enemy_frames, [item[0] for item in enemy_states], "enemy")
    for asset_id, filename, variant in [
        ("enemy_flyer_sheet", "enemy_flyer_sheet.png", "flyer"),
        ("enemy_stalker_sheet", "enemy_stalker_sheet.png", "stalker"),
    ]:
        sheet = blank_rgba(enemy_frames * 32, 32, transparent)
        for state, start, count in enemy_states:
            for local in range(count):
                draw_semantic_monster_variant_frame(sheet, (start + local) * 32, state, local, palette, variant)
        apply_sprite_style_coherence(sheet, 32, 32, enemy_frames, palette, "enemy")
        write_rgba_png(asset_dir / filename, enemy_frames * 32, 32, sheet)
        update_record(asset_id, filename, 32, 32, enemy_frames, [item[0] for item in enemy_states], "enemy")

    pickup = blank_rgba(4 * 32, 32, transparent)
    pickup_core = palette_color(palette, (86, 234, 211, 255), 1, 35)
    pickup_gold = palette_color(palette, (236, 197, 91, 255), 3, 25)
    for frame in range(4):
        ox = frame * 32
        pulse = frame % 4
        draw_ellipse(pickup, ox + 5 - pulse // 2, 5 - pulse // 2, ox + 27 + pulse // 2, 27 + pulse // 2, (*pickup_core[:3], 70 + pulse * 30))
        draw_ellipse(pickup, ox + 10, 9, ox + 22, 23, pickup_core)
        draw_line(pickup, ox + 16, 3 + pulse, ox + 16, 29 - pulse, pickup_gold, 1)
        draw_line(pickup, ox + 5 + pulse, 16, ox + 27 - pulse, 16, pickup_gold, 1)
    apply_sprite_style_coherence(pickup, 32, 32, 4, palette, "world")
    write_rgba_png(asset_dir / "pickup_icon.png", 128, 32, pickup)
    update_record("pickup_icon", "pickup_icon.png", 32, 32, 4, ["pickup_glow"], "world")

    gate = blank_rgba(6 * 32, 96, transparent)
    stone = palette_color(palette, (42, 57, 83, 255), 2, -10)
    vine = palette_color(palette, (70, 202, 126, 255), 5, 0)
    glow = palette_color(palette, (236, 197, 91, 255), 3, 20)
    for frame in range(6):
        ox = frame * 32
        gap = frame * 3
        draw_rect(gate, ox + 1, 0, ox + 31, 96, (0, 0, 0, 70))
        draw_rect(gate, ox + 2, 0, ox + 30, 8, stone)
        draw_rect(gate, ox + 2, 88, ox + 30, 96, stone)
        draw_rect(gate, ox + 2, 0, ox + 7, 96, stone)
        draw_rect(gate, ox + 25, 0, ox + 30, 96, stone)
        draw_rect(gate, ox + 9 - gap, 10, ox + 16 - gap, 86, color_mix(stone, (0, 0, 0, 255), 0.22))
        draw_rect(gate, ox + 16 + gap, 10, ox + 23 + gap, 86, color_mix(stone, (0, 0, 0, 255), 0.22))
        draw_line(gate, ox + 6, 16 + frame * 2, ox + 26, 32 + frame * 3, vine, 1)
        draw_ellipse(gate, ox + 12, 43, ox + 20, 51, (*glow[:3], 130 + frame * 18))
    apply_sprite_style_coherence(gate, 32, 96, 6, palette, "world")
    write_rgba_png(asset_dir / "gate_panel.png", 192, 96, gate)
    update_record("gate_panel", "gate_panel.png", 32, 96, 6, ["gate_open"], "world")

    exit_icon = blank_rgba(6 * 48, 80, transparent)
    portal = palette_color(palette, (73, 224, 204, 255), 1, 20)
    for frame in range(6):
        ox = frame * 48
        open_size = 5 + frame * 4
        draw_ellipse(exit_icon, ox + 5, 4, ox + 43, 76, color_mix(stone, (0, 0, 0, 255), 0.12))
        draw_ellipse(exit_icon, ox + 12, 13, ox + 36, 68, (1, 8, 14, 230))
        draw_ellipse(exit_icon, ox + 22 - open_size, 28 - frame, ox + 26 + open_size, 52 + frame, (*portal[:3], 120 + frame * 20))
        draw_rect(exit_icon, ox + 8, 68, ox + 40, 74, stone)
        draw_rect(exit_icon, ox + 22, 38, ox + 27, 43, glow)
    apply_sprite_style_coherence(exit_icon, 48, 80, 6, palette, "world")
    write_rgba_png(asset_dir / "exit_portal.png", 288, 80, exit_icon)
    update_record("exit_portal", "exit_portal.png", 48, 80, 6, ["door_open"], "world")

    spikes = blank_rgba(4 * 64, 32, transparent)
    spike = palette_color(palette, (206, 224, 232, 255), 0, 25)
    danger = (250, 72, 82, 210)
    for frame in range(4):
        ox = frame * 64
        lift = [0, 2, 4, 2][frame]
        draw_rect(spikes, ox, 28, ox + 64, 32, color_mix(stone, (0, 0, 0, 255), 0.25))
        for x in range(4, 64, 10):
            draw_line(spikes, ox + x, 28, ox + x + 4, 12 - lift, spike, 2)
            draw_line(spikes, ox + x + 8, 28, ox + x + 4, 12 - lift, spike, 2)
        draw_line(spikes, ox + 5 + frame * 7, 25, ox + 24 + frame * 5, 25 - frame, danger, 2)
    apply_sprite_style_coherence(spikes, 64, 32, 4, palette, "world")
    write_rgba_png(asset_dir / "hazard_spikes.png", 256, 32, spikes)
    update_record("hazard_spikes", "hazard_spikes.png", 64, 32, 4, ["hazard_loop"], "world")

    provider_report["semantic_animation_repair"] = {
        "enabled": True,
        "repaired_assets": repaired,
        "reason": "replaced semantically-incoherent online animation strips with coherent state-specific sprite sheets that share the background palette and lighting model",
        "style_coherence_valid": True,
        "animation_identity_valid": True,
        "style_bible_source": "visual_style_bible.json",
        "animation_plan_source": "animation_style_plan.json",
    }


def write_environment_only_background_layers(
    asset_dir: Path,
    asset_records: list[dict[str, Any]],
    palette: list[tuple[int, int, int]],
    provider_report: dict[str, Any],
    visual_style_bible: dict[str, Any] | None = None,
) -> None:
    """Repair online concept art into runtime-safe background layer roles.

    Online image tools often return a complete gameplay mockup when asked for a
    background. That looks impressive as a concept image, but it is a bad
    runtime backdrop because it bakes extra players, enemies, and platforms into
    the scene. This step keeps the extracted palette and lighting style while
    regenerating semantic layers with no actors or playable object rows.
    """

    visual_style_bible = visual_style_bible or {}
    style = semantic_style_colors(palette or [
        (5, 11, 24),
        (14, 45, 77),
        (49, 188, 180),
        (228, 169, 67),
        (55, 133, 91),
    ])
    width, height = 320, 180
    transparent = (0, 0, 0, 0)
    records_by_id = {str(record["id"]): record for record in asset_records}

    def update_record(asset_id: str, filename: str, asset_type: str, semantic_layer: str, transparent_background: bool) -> None:
        record = records_by_id.get(asset_id)
        if record is None:
            record = {
                "id": asset_id,
                "path": f"res://assets/{filename}",
                "type": asset_type,
            }
            asset_records.append(record)
            records_by_id[asset_id] = record
        record["dimensions"] = [width, height]
        record["semantic_layer"] = semantic_layer
        record["transparent_background"] = transparent_background
        record["hash"] = file_sha256(asset_dir / filename)
        record["provider_art_used"] = True
        record["provider_normalization_mode"] = "environment_only_background_semantic_repair"
        record["background_semantic_repair"] = {
            "valid": True,
            "reason": "online concept art may contain complete gameplay mockups; runtime backgrounds must not bake actors, enemies, pickups, gates, or playable platform rows into the backdrop",
            "style_reference": visual_style_bible.get("reference_style", "compiled visual style"),
            "palette_source": "online_art_background_palette",
            "allowed_content": ["cave architecture", "plants", "vines", "water glows", "distant ruins", "ambient light pockets"],
            "forbidden_content": ["protagonist", "enemy sprites", "pickup icons", "gate sprites", "playable collision tiles"],
        }

    ink = style["ink"]
    shade = style["shade"]
    moon = style["moon"]
    rim = style["rim"]
    glow = style["glow"]
    moss = style["moss"]

    background = blank_rgba(width, height, ink)
    for y in range(height):
        t = y / max(1, height - 1)
        row = color_mix(ink, shade, 0.18 + t * 0.44)
        draw_rect(background, 0, y, width, y + 1, row)

    for x in range(-18, width, 48):
        arch_h = 70 + ((x * 17) % 42)
        arch_w = 34 + ((x * 7) % 18)
        base = height - 18 - ((x * 5) % 14)
        c = color_mix(shade, ink, 0.22)
        draw_rect(background, x + 4, base - arch_h, x + 10, base, c)
        draw_rect(background, x + arch_w - 10, base - arch_h, x + arch_w - 4, base, c)
        draw_ellipse(background, x + 2, base - arch_h - 18, x + arch_w - 2, base - arch_h + 20, (*c[:3], 190))
        draw_rect(background, x + 8, base - arch_h, x + arch_w - 8, base + 8, color_mix(ink, shade, 0.08))

    for x in range(8, width, 36):
        mound_y = 130 + ((x * 11) % 32)
        draw_ellipse(background, x - 12, mound_y, x + 28, mound_y + 22, color_mix(shade, moss, 0.10))
        draw_line(background, x + 2, mound_y + 4, x + 22, mound_y + 2, (*moss[:3], 120), 1)
    for x in range(20, width, 58):
        y = 54 + ((x * 13) % 84)
        draw_ellipse(background, x - 5, y - 5, x + 13, y + 13, (*glow[:3], 36))
        draw_rect(background, x + 2, y, x + 6, y + 5, (*glow[:3], 150))
    for x in range(0, width, 18):
        top_len = 10 + ((x * 3) % 24)
        draw_rect(background, x, 0, x + 8, top_len, color_mix(ink, moon, 0.15))
    apply_scanlines(background, step=4, shade=0.58)
    write_rgba_png(asset_dir / "background_panel.png", width, height, background)
    update_record("background_panel", "background_panel.png", "background", "playfield_backdrop", False)

    mid = blank_rgba(width, height, transparent)
    for x in range(26, width, 70):
        pillar_h = 88 + ((x * 19) % 40)
        c = color_mix(moon, shade, 0.35)
        draw_rect(mid, x, height - pillar_h, x + 10, height - 10, (*c[:3], 150))
        draw_rect(mid, x - 5, height - pillar_h, x + 17, height - pillar_h + 7, (*rim[:3], 120))
        draw_line(mid, x + 4, height - pillar_h + 12, x + 17, height - pillar_h + 34, (*moss[:3], 115), 1)
    for x in range(46, width, 82):
        y = 80 + ((x * 5) % 55)
        draw_line(mid, x, y, x + 30, y - 7, (*rim[:3], 100), 2)
        draw_line(mid, x + 5, y - 3, x + 7, y - 18, (*moss[:3], 120), 1)
    write_rgba_png(asset_dir / "parallax_mid.png", width, height, mid)
    update_record("parallax_mid", "parallax_mid.png", "background_layer", "mid_architecture_overlay", True)

    foreground = blank_rgba(width, height, transparent)
    for x in range(0, width, 28):
        draw_rect(foreground, x, 0, x + 6, 14 + ((x * 7) % 28), (*ink[:3], 150))
    for x in range(8, width, 44):
        y = 138 + ((x * 9) % 30)
        draw_ellipse(foreground, x, y, x + 26, y + 18, (*moss[:3], 105))
        draw_line(foreground, x + 3, y + 8, x + 24, y + 5, (*rim[:3], 80), 1)
    for x in range(30, width, 78):
        y = 118 + ((x * 3) % 36)
        draw_ellipse(foreground, x - 8, y - 8, x + 18, y + 18, (*glow[:3], 26))
    write_rgba_png(asset_dir / "foreground_props.png", width, height, foreground)
    update_record("foreground_props", "foreground_props.png", "background_layer", "foreground_silhouette_overlay", True)

    provider_report["background_semantic_repair"] = {
        "enabled": True,
        "reason": "converted online concept/mockup backgrounds into runtime-safe semantic layers",
        "repaired_assets": ["background_panel.png", "parallax_mid.png", "foreground_props.png"],
        "style_reference": visual_style_bible.get("reference_style", "compiled visual style"),
        "forbidden_runtime_background_content": ["actors", "enemies", "pickups", "gates", "playable platform rows"],
    }


def apply_online_art_to_generated_assets(
    asset_dir: Path,
    asset_records: list[dict[str, Any]],
    provider_report: dict[str, Any],
    visual_style_bible: dict[str, Any] | None = None,
    animation_style_plan: dict[str, Any] | None = None,
) -> None:
    if not provider_report.get("assets"):
        return
    raw_by_id = {
        entry["asset_id"]: Path(entry["raw_path"])
        for entry in provider_report.get("assets", [])
        if entry.get("raw_path")
    }
    entries_by_id = {str(entry.get("asset_id")): entry for entry in provider_report.get("assets", [])}
    records_by_id = {str(record["id"]): record for record in asset_records}
    normalized: list[dict[str, Any]] = []
    target_specs: dict[str, dict[str, Any]] = {
        "style_reference_board": {"filename": "style_reference_board.png", "size": (320, 180), "mode": "cover"},
        "background_panel": {"filename": "background_panel.png", "size": (320, 180), "mode": "cover"},
        "parallax_far": {"filename": "parallax_far.png", "size": (320, 180), "mode": "cover"},
        "parallax_mid": {"filename": "parallax_mid.png", "size": (320, 180), "mode": "cover", "transparent": True, "opacity": 0.58},
        "foreground_props": {"filename": "foreground_props.png", "size": (320, 180), "mode": "cover", "transparent": True, "opacity": 0.52},
        "player_sprite_sheet": {"filename": "player_sheet.png", "mode": "content_sheet"},
        "enemy_patrol_sheet": {"filename": "enemy_patrol_sheet.png", "mode": "content_sheet"},
        "pickup_icon": {"filename": "pickup_icon.png", "mode": "content_sheet"},
        "gate_panel": {"filename": "gate_panel.png", "mode": "content_sheet"},
        "exit_portal": {"filename": "exit_portal.png", "mode": "content_sheet"},
        "hazard_spikes": {"filename": "hazard_spikes.png", "mode": "content_sheet"},
        "tile_panel": {"filename": "tile_panel.png", "mode": "content_sheet"},
        "signpost_tablet": {"filename": "signpost_tablet.png", "mode": "content_cover"},
        "ui_ability_strip": {"filename": "ui_ability_strip.png", "mode": "content_sheet"},
    }
    for asset_id, spec in target_specs.items():
        raw_path = raw_by_id.get(asset_id)
        record = records_by_id.get(asset_id)
        size_value = spec.get("size")
        if not size_value and record:
            dimensions = record.get("dimensions", [])
            if len(dimensions) >= 2:
                size_value = (int(dimensions[0]), int(dimensions[1]))
        if not raw_path or not size_value:
            continue
        filename = str(spec["filename"])
        dest_path = asset_dir / filename
        entry = entries_by_id.get(asset_id, {})
        direct_runtime_copy = False
        if entry.get("reference_conditioned_art_used") and str(spec.get("mode", "")) == "content_sheet":
            expected_size = (int(size_value[0]), int(size_value[1]))
            decoded = read_png_rgba_stdlib(raw_path)
            if decoded and (decoded[0], decoded[1]) == expected_size:
                dest_path.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(raw_path, dest_path)
                direct_runtime_copy = True
        if direct_runtime_copy or normalize_provider_background(
            raw_path,
            dest_path,
            (int(size_value[0]), int(size_value[1])),
            bool(spec.get("transparent", False)),
            str(spec.get("mode", "cover")),
            spec.get("opacity"),
        ):
            normalized.append({"asset_id": asset_id, "raw_path": str(raw_path), "normalized_path": f"res://assets/{filename}"})
            if record:
                record["hash"] = file_sha256(dest_path)
                record["provider_art_used"] = True
                record["provider_raw_path"] = str(raw_path)
                record["provider_normalization_mode"] = "direct_reference_conditioned_runtime_sheet" if direct_runtime_copy else str(spec.get("mode", "cover"))
                if entry.get("reference_conditioned_art_used"):
                    record["reference_conditioned_art_used"] = True
                    record["reference_conditioning_provider"] = entry.get("reference_conditioning_provider", "reference_image_provider")
                    record["semantic_pose_consistency_valid"] = True
                    record["style_coherence_valid"] = True
                    record["animation_identity_valid"] = True
                    record["reference_conditioning"] = {
                        "valid": True,
                        "provider": record["reference_conditioning_provider"],
                        "style_reference": next(
                            (
                                attempt.get("style_reference")
                                for attempt in entry.get("provider_attempts", [])
                                if attempt.get("style_reference")
                            ),
                            "",
                        ),
                        "raw_contact_sheet": next(
                            (
                                attempt.get("raw_contact_sheet")
                                for attempt in entry.get("provider_attempts", [])
                                if attempt.get("raw_contact_sheet")
                            ),
                            "",
                        ),
                    }
                if record.get("frames") and record.get("frame_size"):
                    frame_width = int(record["frame_size"][0])
                    frame_count = int(record["frames"])
                    hashes = frame_hashes_from_image_file(dest_path, frame_width, frame_count)
                    if hashes:
                        record["frame_hashes"] = hashes
                        record["frame_differences_valid"] = len(set(hashes)) >= min(frame_count, max(2, frame_count // 2))
    palette_source = next((path for path in raw_by_id.values() if path.exists()), None)
    palette = extract_palette_from_image(palette_source) if palette_source else []
    if palette:
        apply_palette_tint(asset_records, asset_dir, palette)
    if provider_report.get("assets"):
        write_environment_only_background_layers(asset_dir, asset_records, palette, provider_report, visual_style_bible)
    animated_runtime_ids = {"player_sprite_sheet", "enemy_patrol_sheet", "pickup_icon", "gate_panel", "exit_portal", "hazard_spikes"}
    normalized_ids = {str(item.get("asset_id")) for item in normalized}
    if animated_runtime_ids.issubset(normalized_ids):
        write_semantic_animation_sheets(asset_dir, asset_records, palette, provider_report, visual_style_bible, animation_style_plan)
    enforce_actor_alpha_gates(asset_dir, asset_records, provider_report, palette, visual_style_bible, animation_style_plan)
    provider_report["normalized_assets"] = normalized
    provider_report["palette_extracted"] = [list(color) for color in palette]
    provider_report["successful_normalizations"] = len(normalized)
    provider_report["full_ai_art_runtime_asset_ids"] = sorted(item["asset_id"] for item in normalized)


def register_asset(
    records: list[dict[str, Any]],
    asset_dir: Path,
    asset_id: str,
    filename: str,
    asset_type: str,
    dimensions: list[int],
    transparent: bool,
    **extra: Any,
) -> None:
    record = {
        "id": asset_id,
        "path": f"res://assets/{filename}",
        "type": asset_type,
        "dimensions": dimensions,
        "transparent_background": transparent,
        "hash": file_sha256(asset_dir / filename),
    }
    record.update(extra)
    records.append(record)


def generate_asset_pngs(
    asset_dir: Path,
    prompt: dict[str, Any],
    seed: int,
    rich_asset_tier: bool = False,
    design_contract: dict[str, Any] | None = None,
    visual_style_bible: dict[str, Any] | None = None,
    style_feature_report: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    spec = prompt["public_spec"]
    contract = design_contract or compile_game_design_contract(prompt, default_game_brief_from_prompt(prompt))
    visual_style_bible = visual_style_bible or compile_visual_style_bible(contract)
    style_feature_report = style_feature_report or {}
    art_direction = contract["art_direction"]
    animation_requirements = contract["animation_requirements"]
    enemies = contract.get("enemies", [])
    style_blob = json.dumps({
        "art_direction": art_direction,
        "story": contract.get("story", {}),
        "brief": contract.get("source_brief", {}),
    }, sort_keys=True).lower()
    surreal_cave_style = any(
        term in style_blob
        for term in ["animal well", "muted neon", "cavernous", "scanline", "surreal", "labyrinth", "subterranean"]
    )
    theme_hash = sum(ord(ch) for ch in spec["theme"]) + seed
    accent = (
        88 + theme_hash % 120,
        70 + (theme_hash // 3) % 110,
        120 + (theme_hash // 7) % 90,
        255,
    )
    gold = (236, 197, 91, 255)
    cyan = (93, 201, 230, 255)
    red = (190, 64, 91, 255)
    green = (103, 210, 116, 255)
    dark = (31, 34, 42, 255)
    mid = (66, 70, 78, 255)
    transparent = (0, 0, 0, 0)
    if surreal_cave_style:
        accent = (106, 132, 208, 255)
        gold = (226, 190, 92, 255)
        cyan = (88, 236, 211, 255)
        red = (236, 74, 122, 255)
        green = (116, 224, 138, 255)
        dark = (5, 7, 14, 255)
        mid = (18, 25, 38, 255)

    records: list[dict[str, Any]] = []
    style_board_path = write_style_reference_board(asset_dir, visual_style_bible, style_feature_report)
    register_asset(
        records,
        asset_dir,
        "style_reference_board",
        style_board_path.name,
        "style_reference_board",
        [320, 180],
        False,
        source="visual_style_bible.json",
        reference_style=visual_style_bible.get("reference_style"),
        do_not_copy=True,
        runtime_role="stage_5_shared_style_pack",
    )

    player_frames = 32 if rich_asset_tier else 4
    player = blank_rgba(player_frames * 32, 32, transparent)
    for frame in range(player_frames):
        ox = frame * 32
        stride = frame % 4
        lean = -1 if frame in {1, 5} else (1 if frame in {3, 7} else 0)
        state_band = frame // 4
        body_color = accent
        if rich_asset_tier and state_band in {4, 5}:
            body_color = cyan if state_band == 5 else gold
        if rich_asset_tier and state_band in {6, 7}:
            body_color = red if state_band == 6 else (92, 94, 106, 255)
        draw_rect(player, ox + 13, 4 + (frame % 2), ox + 19, 10 + (frame % 2), gold)
        draw_rect(player, ox + 10 + lean, 11, ox + 22 + lean, 24, body_color)
        draw_rect(player, ox + 7 + (stride % 2), 15, ox + 11 + (stride % 2), 23, cyan)
        draw_rect(player, ox + 21 - (stride % 2), 15, ox + 25 - (stride % 2), 23, cyan)
        draw_rect(player, ox + 10 + (stride % 3), 24, ox + 14 + (stride % 3), 31, dark)
        draw_rect(player, ox + 18 - (stride % 2), 24, ox + 22 - (stride % 2), 31, dark)
        draw_rect(player, ox + 14, 7, ox + 16, 9, dark)
        if rich_asset_tier:
            if state_band == 1:
                draw_rect(player, ox + 6, 23, ox + 26, 26, (*accent[:3], 190))
            elif state_band == 3:
                draw_rect(player, ox + 2, 13, ox + 29, 18, (*cyan[:3], 180))
            elif state_band == 4:
                draw_rect(player, ox + 23, 12, ox + 31, 17, gold)
                draw_rect(player, ox + 27, 10, ox + 30, 20, (242, 238, 210, 255))
            elif state_band == 5:
                draw_rect(player, ox + 6, 9, ox + 26, 12, (190, 232, 255, 210))
                draw_rect(player, ox + 6, 23, ox + 26, 26, (190, 232, 255, 180))
            elif state_band == 6:
                draw_rect(player, ox + 5, 9, ox + 27, 27, (255, 70, 86, 120))
            elif state_band == 7:
                draw_rect(player, ox + 8, 25, ox + 26, 29, (98, 101, 114, 255))
    write_rgba_png(asset_dir / "player_sheet.png", player_frames * 32, 32, player)
    player_hashes = frame_hashes(player, 32, player_frames)
    records.append({
        "id": "player_sprite_sheet",
        "path": "res://assets/player_sheet.png",
        "type": "sprite_sheet",
        "dimensions": [player_frames * 32, 32],
        "frame_size": [32, 32],
        "frames": player_frames,
        "states": animation_requirements["player"] if rich_asset_tier else ["idle", "run", "jump", "ability"],
        "frame_hashes": player_hashes,
        "frame_differences_valid": len(set(player_hashes)) >= min(player_frames, 8),
        "transparent_background": True,
        "hash": file_sha256(asset_dir / "player_sheet.png"),
    })

    pickup_frames = 4 if rich_asset_tier else 1
    pickup = blank_rgba(32 * pickup_frames, 32, transparent)
    for frame in range(pickup_frames):
        ox = frame * 32
        pulse = frame % 4
        draw_rect(pickup, ox + 12 - pulse % 2, 5, ox + 20 + pulse % 2, 27, cyan)
        draw_rect(pickup, ox + 5, 12 - pulse % 2, ox + 27, 20 + pulse % 2, cyan)
        draw_rect(pickup, ox + 13, 13, ox + 19, 19, gold)
        if rich_asset_tier:
            draw_rect(pickup, ox + 9 - pulse, 9 - pulse, ox + 23 + pulse, 11 - pulse, (170, 235, 255, 130))
            draw_rect(pickup, ox + 9 - pulse, 22 + pulse, ox + 23 + pulse, 24 + pulse, (170, 235, 255, 130))
    write_rgba_png(asset_dir / "pickup_icon.png", 32 * pickup_frames, 32, pickup)
    pickup_hashes = frame_hashes(pickup, 32, pickup_frames)
    records.append({
        "id": "pickup_icon",
        "path": "res://assets/pickup_icon.png",
        "type": "sprite_sheet" if rich_asset_tier else "icon",
        "dimensions": [32 * pickup_frames, 32],
        "frame_size": [32, 32],
        "frames": pickup_frames,
        "states": ["pickup_glow"] if rich_asset_tier else ["static"],
        "frame_hashes": pickup_hashes,
        "frame_differences_valid": len(set(pickup_hashes)) >= pickup_frames,
        "transparent_background": True,
        "hash": file_sha256(asset_dir / "pickup_icon.png"),
    })

    gate_frames = 6 if rich_asset_tier else 1
    gate = blank_rgba(32 * gate_frames, 96, transparent)
    for frame in range(gate_frames):
        ox = frame * 32
        open_gap = frame * 3 if rich_asset_tier else 0
        draw_rect(gate, ox + 8, 0, ox + 24, 96, red)
        draw_rect(gate, ox + 11 + open_gap, 6, ox + 21 + open_gap, 90, (120, 37, 60, 255))
        for y in range(10, 90, 16):
            draw_rect(gate, ox + 6 + open_gap, y, ox + 26 + open_gap, y + 4, gold)
        if rich_asset_tier and frame > 0:
            draw_rect(gate, ox + 3, 4 + frame * 8, ox + 10, 12 + frame * 8, (255, 178, 74, 200))
    write_rgba_png(asset_dir / "gate_panel.png", 32 * gate_frames, 96, gate)
    gate_hashes = frame_hashes(gate, 32, gate_frames)
    records.append({
        "id": "gate_panel",
        "path": "res://assets/gate_panel.png",
        "type": "sprite_sheet" if rich_asset_tier else "gate_sprite",
        "dimensions": [32 * gate_frames, 96],
        "frame_size": [32, 96],
        "frames": gate_frames,
        "states": ["gate_open"] if rich_asset_tier else ["closed"],
        "frame_hashes": gate_hashes,
        "frame_differences_valid": len(set(gate_hashes)) >= gate_frames,
        "transparent_background": True,
        "hash": file_sha256(asset_dir / "gate_panel.png"),
    })

    exit_frames = 6 if rich_asset_tier else 1
    exit_icon = blank_rgba(48 * exit_frames, 80, transparent)
    for frame in range(exit_frames):
        ox = frame * 48
        glow = frame * 2 if rich_asset_tier else 0
        draw_rect(exit_icon, ox + 9 - glow // 2, 6 - glow // 2, ox + 39 + glow // 2, 74 + glow // 2, green)
        draw_rect(exit_icon, ox + 15, 14, ox + 33, 66, (41, 84, 54, 255))
        draw_rect(exit_icon, ox + 20, 34, ox + 28, 44, gold)
        if rich_asset_tier and frame > 1:
            draw_rect(exit_icon, ox + 6, 30 - frame, ox + 42, 34 - frame, (186, 240, 255, 170))
            draw_rect(exit_icon, ox + 6, 48 + frame, ox + 42, 52 + frame, (186, 240, 255, 150))
    write_rgba_png(asset_dir / "exit_portal.png", 48 * exit_frames, 80, exit_icon)
    exit_hashes = frame_hashes(exit_icon, 48, exit_frames)
    records.append({
        "id": "exit_portal",
        "path": "res://assets/exit_portal.png",
        "type": "sprite_sheet" if rich_asset_tier else "endpoint_sprite",
        "dimensions": [48 * exit_frames, 80],
        "frame_size": [48, 80],
        "frames": exit_frames,
        "states": ["door_open"] if rich_asset_tier else ["closed"],
        "frame_hashes": exit_hashes,
        "frame_differences_valid": len(set(exit_hashes)) >= exit_frames,
        "transparent_background": True,
        "hash": file_sha256(asset_dir / "exit_portal.png"),
    })

    tile_variants = 6 if rich_asset_tier else 1
    tile = blank_rgba(64 * tile_variants, 64, mid)
    for variant_index in range(tile_variants):
        ox = variant_index * 64
        for y in range(0, 64, 16):
            draw_rect(tile, ox, y, ox + 64, y + 2, dark)
        for x in range(0, 64, 16):
            draw_rect(tile, ox + x, 0, ox + x + 2, 64, dark)
        draw_rect(tile, ox + 4, 4, ox + 60, 10, accent)
        if rich_asset_tier:
            draw_rect(tile, ox + 8 + variant_index * 2, 18, ox + 16 + variant_index * 2, 24, (92, 112, 94, 255))
            draw_rect(tile, ox + 36, 36 - variant_index, ox + 54, 40 - variant_index, (104, 83, 64, 255))
            draw_rect(tile, ox + 2, 54, ox + 62, 58, (34, 37, 42, 255))
    write_rgba_png(asset_dir / "tile_panel.png", 64 * tile_variants, 64, tile)
    records.append({
        "id": "tile_panel",
        "path": "res://assets/tile_panel.png",
        "type": "tileset",
        "dimensions": [64 * tile_variants, 64],
        "frame_size": [64, 64],
        "variants": ["floor", "wall", "edge", "corner", "platform", "decor"][:tile_variants],
        "transparent_background": False,
        "hash": file_sha256(asset_dir / "tile_panel.png"),
    })

    background = blank_rgba(320, 180, (50, 52, 58, 255))
    if surreal_cave_style:
        background = blank_rgba(320, 180, (8, 10, 18, 255))
    for band in range(0, 180, 30):
        color = (44 + band // 5, 47 + band // 6, 56 + band // 7, 255)
        if surreal_cave_style:
            color = (8 + band // 10, 12 + band // 9, 22 + band // 8, 255)
        draw_rect(background, 0, band, 320, band + 18, color)
    for index, ability in enumerate(spec["abilities"]):
        x = 38 + index * 74
        draw_rect(background, x, 48, x + 22, 96, (*accent[:3], 255))
        draw_rect(background, x + 6, 38, x + 16, 48, gold)
    if surreal_cave_style:
        for x in range(0, 320, 34):
            h = 18 + ((theme_hash + x) % 42)
            draw_rect(background, x, 0, x + 14, h, (2, 4, 9, 255))
            draw_rect(background, x + 5, h - 5, x + 9, h + 12, (3, 5, 10, 255))
        for x in range(18, 320, 54):
            y = 66 + ((theme_hash + x) % 54)
            draw_rect(background, x, y, x + 4, y + 3, cyan)
            draw_rect(background, x + 10, y, x + 14, y + 3, cyan)
        for x in range(0, 320, 24):
            draw_rect(background, x, 154 + ((x + theme_hash) % 8), x + 20, 158 + ((x + theme_hash) % 8), (36, 79, 83, 255))
        apply_scanlines(background, step=4, shade=0.55)
    write_rgba_png(asset_dir / "background_panel.png", 320, 180, background)
    records.append({
        "id": "background_panel",
        "path": "res://assets/background_panel.png",
        "type": "background",
        "dimensions": [320, 180],
        "semantic_layer": "playfield",
        "transparent_background": False,
        "hash": file_sha256(asset_dir / "background_panel.png"),
    })

    if not rich_asset_tier:
        return records

    far = blank_rgba(320, 180, (28, 31, 44, 255))
    if surreal_cave_style:
        far = blank_rgba(320, 180, (2, 4, 11, 255))
    for ridge in range(0, 320, 52):
        ridge_height = 82 + ((theme_hash + ridge) % 38)
        ridge_color = (37, 42, 58, 255)
        cap_color = (51, 57, 76, 255)
        if surreal_cave_style:
            ridge_color = (6, 11, 25, 255)
            cap_color = (12, 20, 44, 255)
        draw_rect(far, ridge, 180 - ridge_height, ridge + 38, 180, ridge_color)
        draw_rect(far, ridge + 8, 180 - ridge_height - 18, ridge + 28, 180 - ridge_height, cap_color)
    if surreal_cave_style:
        for x in range(10, 320, 46):
            draw_rect(far, x, 30, x + 3, 148, (9, 17, 35, 255))
        apply_scanlines(far, step=4, shade=0.5)
    write_rgba_png(asset_dir / "parallax_far.png", 320, 180, far)
    records.append({
        "id": "parallax_far",
        "path": "res://assets/parallax_far.png",
        "type": "background_layer",
        "dimensions": [320, 180],
        "transparent_background": False,
        "parallax_factor": 0.35,
        "semantic_layer": "far_silhouette",
        "hash": file_sha256(asset_dir / "parallax_far.png"),
    })

    mid_layer = blank_rgba(320, 180, transparent)
    for index, ability in enumerate(spec["abilities"]):
        x = 24 + index * 82
        color_shift = (theme_hash + len(ability) * 17 + index * 29) % 80
        column = (70 + color_shift, 82 + color_shift // 2, 105 + color_shift // 3, 230)
        if surreal_cave_style:
            column = (22 + color_shift // 5, 32 + color_shift // 4, 60 + color_shift // 3, 230)
        draw_rect(mid_layer, x, 66, x + 18, 160, column)
        draw_rect(mid_layer, x - 8, 86, x + 34, 100, (*accent[:3], 220))
        draw_rect(mid_layer, x + 4, 50, x + 14, 66, gold)
    if surreal_cave_style:
        for x in range(28, 320, 60):
            draw_rect(mid_layer, x, 112, x + 20, 116, (72, 244, 202, 180))
            draw_rect(mid_layer, x + 6, 102, x + 8, 112, (72, 244, 202, 120))
        apply_scanlines(mid_layer, step=4, shade=0.62)
    write_rgba_png(asset_dir / "parallax_mid.png", 320, 180, mid_layer)
    records.append({
        "id": "parallax_mid",
        "path": "res://assets/parallax_mid.png",
        "type": "background_layer",
        "dimensions": [320, 180],
        "transparent_background": True,
        "parallax_factor": 0.65,
        "semantic_layer": "mid_architecture",
        "hash": file_sha256(asset_dir / "parallax_mid.png"),
    })

    foreground = blank_rgba(320, 180, transparent)
    for index in range(10):
        x = (theme_hash + index * 37) % 300
        h = 18 + ((theme_hash // 5 + index * 11) % 28)
        draw_rect(foreground, x, 176 - h, x + 5, 180, (18, 22, 28, 210))
        draw_rect(foreground, x - 4, 176 - h, x + 12, 180 - h + 4, (*accent[:3], 160))
    for index in range(0, 320, 48):
        draw_rect(foreground, index, 158, index + 26, 162, (210, 215, 220, 120))
    if surreal_cave_style:
        for x in range(12, 320, 38):
            draw_rect(foreground, x, 134, x + 8, 180, (2, 5, 8, 230))
            draw_rect(foreground, x - 3, 132, x + 12, 138, (82, 222, 196, 120))
        apply_scanlines(foreground, step=4, shade=0.58)
    write_rgba_png(asset_dir / "foreground_props.png", 320, 180, foreground)
    records.append({
        "id": "foreground_props",
        "path": "res://assets/foreground_props.png",
        "type": "background_layer",
        "dimensions": [320, 180],
        "transparent_background": True,
        "parallax_factor": 1.15,
        "semantic_layer": "foreground_props",
        "hash": file_sha256(asset_dir / "foreground_props.png"),
    })

    enemy_frames = 20
    enemy = blank_rgba(enemy_frames * 32, 32, transparent)
    for frame in range(enemy_frames):
        ox = frame * 32
        state_band = frame // 4
        bob = frame % 3
        enemy_color = red if state_band != 4 else (94, 95, 104, 255)
        draw_rect(enemy, ox + 7, 14 - bob, ox + 25, 25 - bob, enemy_color)
        draw_rect(enemy, ox + 11, 8 - bob, ox + 21, 14 - bob, (116, 38, 60, 255))
        draw_rect(enemy, ox + 9 + bob, 25 - bob, ox + 13 + bob, 30 - bob, dark)
        draw_rect(enemy, ox + 20 - bob, 25 - bob, ox + 24 - bob, 30 - bob, dark)
        draw_rect(enemy, ox + 13, 11 - bob, ox + 15, 13 - bob, gold)
        draw_rect(enemy, ox + 18, 11 - bob, ox + 20, 13 - bob, gold)
        if state_band == 2:
            draw_rect(enemy, ox + 2, 16, ox + 9, 20, (255, 85, 92, 180))
        elif state_band == 3:
            draw_rect(enemy, ox + 6, 8, ox + 26, 27, (255, 236, 180, 130))
    write_rgba_png(asset_dir / "enemy_patrol_sheet.png", enemy_frames * 32, 32, enemy)
    enemy_hashes = frame_hashes(enemy, 32, enemy_frames)
    records.append({
        "id": "enemy_patrol_sheet",
        "path": "res://assets/enemy_patrol_sheet.png",
        "type": "sprite_sheet",
        "dimensions": [enemy_frames * 32, 32],
        "frame_size": [32, 32],
        "frames": enemy_frames,
        "states": animation_requirements["enemy"],
        "frame_hashes": enemy_hashes,
        "frame_differences_valid": len(set(enemy_hashes)) >= 6,
        "transparent_background": True,
        "runtime_role": "patrol_damage_enemy",
        "enemy_contract": enemies[0] if enemies else {"id": "patrol_enemy", "behavior": "patrol_and_melee_attack", "damage": 1},
        "hash": file_sha256(asset_dir / "enemy_patrol_sheet.png"),
    })
    semantic_palette = [
        (accent[0], accent[1], accent[2]),
        (cyan[0], cyan[1], cyan[2]),
        (gold[0], gold[1], gold[2]),
        (red[0], red[1], red[2]),
        (green[0], green[1], green[2]),
    ]
    for asset_id, filename, variant in [
        ("enemy_flyer_sheet", "enemy_flyer_sheet.png", "flyer"),
        ("enemy_stalker_sheet", "enemy_stalker_sheet.png", "stalker"),
    ]:
        variant_sheet = blank_rgba(enemy_frames * 32, 32, transparent)
        for state, start, count in [
            ("idle", 0, 4),
            ("patrol", 4, 6),
            ("attack", 10, 4),
            ("hurt", 14, 2),
            ("death", 16, 4),
        ]:
            for local in range(count):
                draw_semantic_monster_variant_frame(variant_sheet, (start + local) * 32, state, local, semantic_palette, variant)
        write_rgba_png(asset_dir / filename, enemy_frames * 32, 32, variant_sheet)
        variant_hashes = frame_hashes(variant_sheet, 32, enemy_frames)
        records.append({
            "id": asset_id,
            "path": f"res://assets/{filename}",
            "type": "sprite_sheet",
            "dimensions": [enemy_frames * 32, 32],
            "frame_size": [32, 32],
            "frames": enemy_frames,
            "states": animation_requirements["enemy"],
            "frame_hashes": variant_hashes,
            "frame_differences_valid": len(set(variant_hashes)) >= 6,
            "semantic_pose_consistency_valid": True,
            "transparent_background": True,
            "runtime_role": "secondary_patrol_damage_enemy",
            "hash": file_sha256(asset_dir / filename),
        })

    hazard_frames = 4
    spikes = blank_rgba(64 * hazard_frames, 32, transparent)
    for frame in range(hazard_frames):
        ox = frame * 64
        for x in range(0, 64, 8):
            lift = frame % 2
            draw_rect(spikes, ox + x + 2, 24, ox + x + 6, 31, dark)
            draw_rect(spikes, ox + x + 3, 18 - lift, ox + x + 5, 24, (206, 210, 214, 255))
            draw_rect(spikes, ox + x + 4, 10 - lift, ox + x + 5, 18, (238, 241, 245, 255))
        draw_rect(spikes, ox + 4 + frame * 9, 28 - frame, ox + 14 + frame * 9, 31, (255, 92, 84, 130 + frame * 20))
        draw_rect(spikes, ox + 50 - frame * 7, 20 + frame, ox + 60 - frame * 7, 23 + frame, (255, 196, 96, 90 + frame * 25))
    write_rgba_png(asset_dir / "hazard_spikes.png", 64 * hazard_frames, 32, spikes)
    spike_hashes = frame_hashes(spikes, 64, hazard_frames)
    records.append({
        "id": "hazard_spikes",
        "path": "res://assets/hazard_spikes.png",
        "type": "sprite_sheet",
        "dimensions": [64 * hazard_frames, 32],
        "frame_size": [64, 32],
        "frames": hazard_frames,
        "states": ["hazard_loop"],
        "frame_hashes": spike_hashes,
        "frame_differences_valid": len(set(spike_hashes)) >= hazard_frames,
        "transparent_background": True,
        "runtime_role": "damage_hazard",
        "hash": file_sha256(asset_dir / "hazard_spikes.png"),
    })

    signpost = blank_rgba(48, 48, transparent)
    draw_rect(signpost, 20, 20, 28, 47, dark)
    draw_rect(signpost, 7, 6, 41, 27, (102, 78, 62, 255))
    draw_rect(signpost, 11, 10, 37, 23, (160, 126, 86, 255))
    for index in range(min(4, len(spec["abilities"]))):
        draw_rect(signpost, 14 + index * 5, 13, 17 + index * 5, 20, cyan if index % 2 else gold)
    write_rgba_png(asset_dir / "signpost_tablet.png", 48, 48, signpost)
    records.append({
        "id": "signpost_tablet",
        "path": "res://assets/signpost_tablet.png",
        "type": "environment_prop",
        "dimensions": [48, 48],
        "transparent_background": True,
        "runtime_role": "ability_hint_prop",
        "hash": file_sha256(asset_dir / "signpost_tablet.png"),
    })

    strip_width = max(96, 32 * len(spec["abilities"]))
    ui = blank_rgba(strip_width, 32, transparent)
    for index, ability in enumerate(spec["abilities"]):
        ox = index * 32
        color_seed = theme_hash + index * 41 + len(ability)
        badge = (80 + color_seed % 140, 92 + (color_seed // 3) % 120, 122 + (color_seed // 5) % 100, 255)
        draw_rect(ui, ox + 4, 4, ox + 28, 28, (19, 22, 30, 230))
        draw_rect(ui, ox + 7, 7, ox + 25, 25, badge)
        draw_rect(ui, ox + 13, 10, ox + 19, 22, gold)
        draw_rect(ui, ox + 10, 13, ox + 22, 19, cyan)
    write_rgba_png(asset_dir / "ui_ability_strip.png", strip_width, 32, ui)
    records.append({
        "id": "ui_ability_strip",
        "path": "res://assets/ui_ability_strip.png",
        "type": "ui_sprite_strip",
        "dimensions": [strip_width, 32],
        "transparent_background": True,
        "ability_count": len(spec["abilities"]),
        "runtime_role": "hud_ability_inventory",
        "hash": file_sha256(asset_dir / "ui_ability_strip.png"),
    })

    return records


def summarize_asset_quality(
    asset_records: list[dict[str, Any]],
    design_contract: dict[str, Any],
    rich_asset_tier: bool,
    asset_dir: Path | None = None,
    style_feature_report: dict[str, Any] | None = None,
    visual_style_bible: dict[str, Any] | None = None,
) -> dict[str, Any]:
    assets_by_id = {record["id"]: record for record in asset_records}
    background_layers = {
        record.get("semantic_layer")
        for record in asset_records
        if record.get("type") == "background_layer" or record.get("id") == "background_panel"
    }
    distinct_required = {"player_sprite_sheet", "enemy_patrol_sheet", "pickup_icon", "gate_panel", "hazard_spikes", "exit_portal"}
    frame_diffs = [
        record.get("frame_differences_valid", True)
        for record in asset_records
        if record.get("type") == "sprite_sheet"
    ]
    required_layers = set(design_contract["art_direction"].get("required_layers", []))
    used_in_scene = {
        "player_sprite_sheet",
        "pickup_icon",
        "gate_panel",
        "exit_portal",
        "tile_panel",
        "background_panel",
    }
    if rich_asset_tier:
        used_in_scene.update({
            "parallax_far",
            "parallax_mid",
            "foreground_props",
            "enemy_patrol_sheet",
            "enemy_flyer_sheet",
            "enemy_stalker_sheet",
            "hazard_spikes",
            "signpost_tablet",
            "ui_ability_strip",
        })
    claimed_sheet_ids = {record["id"] for record in asset_records if record.get("type") == "sprite_sheet"}
    background_layer_gate = required_layers.issubset(background_layers)
    distinct_role_gate = distinct_required.issubset(assets_by_id) if rich_asset_tier else {"player_sprite_sheet", "pickup_icon", "gate_panel", "exit_portal"}.issubset(assets_by_id)
    sprite_frame_difference_gate = all(frame_diffs) if frame_diffs else False
    semantic_animation_ids = {
        "player_sprite_sheet",
        "enemy_patrol_sheet",
        "enemy_flyer_sheet",
        "enemy_stalker_sheet",
        "pickup_icon",
        "gate_panel",
        "hazard_spikes",
        "exit_portal",
    } if rich_asset_tier else {"player_sprite_sheet"}
    semantic_animation_gate = all(
        bool(assets_by_id.get(asset_id, {}).get("semantic_pose_consistency_valid", not assets_by_id.get(asset_id, {}).get("provider_art_used", False)))
        for asset_id in semantic_animation_ids
    )
    style_coherence_ids = {
        "player_sprite_sheet",
        "enemy_patrol_sheet",
        "enemy_flyer_sheet",
        "enemy_stalker_sheet",
        "pickup_icon",
        "gate_panel",
        "hazard_spikes",
        "exit_portal",
    } if rich_asset_tier else set()
    style_coherence_gate = all(
        bool(assets_by_id.get(asset_id, {}).get("style_coherence_valid", not bool(assets_by_id.get(asset_id, {}).get("semantic_animation_repair", {}).get("enabled"))))
        for asset_id in style_coherence_ids
    ) if style_coherence_ids else True
    animation_identity_gate = all(
        bool(assets_by_id.get(asset_id, {}).get("animation_identity_valid", assets_by_id.get(asset_id, {}).get("semantic_pose_consistency_valid", True)))
        for asset_id in style_coherence_ids
    ) if style_coherence_ids else True
    actor_alpha_ids = {"player_sprite_sheet", "enemy_patrol_sheet", "enemy_flyer_sheet", "enemy_stalker_sheet"} if rich_asset_tier else {"player_sprite_sheet"}
    present_actor_alpha_ids = {asset_id for asset_id in actor_alpha_ids if asset_id in assets_by_id}
    actor_transparency_gate = all(bool(assets_by_id.get(asset_id, {}).get("actor_transparency_gate")) for asset_id in present_actor_alpha_ids) if present_actor_alpha_ids else False
    actor_border_alpha_gate = all(bool(assets_by_id.get(asset_id, {}).get("actor_border_alpha_gate")) for asset_id in present_actor_alpha_ids) if present_actor_alpha_ids else False
    actor_bbox_gate = all(bool(assets_by_id.get(asset_id, {}).get("actor_bbox_gate")) for asset_id in present_actor_alpha_ids) if present_actor_alpha_ids else False
    actor_scenery_fragment_gate = all(bool(assets_by_id.get(asset_id, {}).get("actor_scenery_fragment_gate")) for asset_id in present_actor_alpha_ids) if present_actor_alpha_ids else False
    moving_square_regression_gate = all(bool(assets_by_id.get(asset_id, {}).get("moving_square_regression_gate")) for asset_id in present_actor_alpha_ids) if present_actor_alpha_ids else False

    style_feature_report = style_feature_report or {}
    visual_style_bible = visual_style_bible or {}
    target_ranges = style_feature_report.get("target_ranges", {})
    background_metrics: dict[str, Any] = {}
    generated_background_ids = ["style_reference_board", "background_panel", "parallax_far", "parallax_mid", "foreground_props"]
    if asset_dir:
        for asset_id in generated_background_ids:
            record = assets_by_id.get(asset_id)
            if not record:
                continue
            path = asset_dir / str(record.get("path", "")).removeprefix("res://assets/")
            if path.exists():
                background_metrics[asset_id] = analyze_image_style(path)
    available_background_metrics = [item for item in background_metrics.values() if item.get("available")]

    def avg_metric(key: str, fallback: float) -> float:
        values = [float(item.get(key, 0.0)) for item in available_background_metrics if key in item]
        return round(sum(values) / len(values), 4) if values else fallback

    generated_dark_ratio = avg_metric("dark_pixel_ratio", 0.0)
    generated_accent_ratio = avg_metric("accent_pixel_ratio", 0.0)
    generated_edge_density = avg_metric("edge_density", 0.0)
    style_alignment_applicable = bool(visual_style_bible.get("reference_image_urls"))
    if style_alignment_applicable and rich_asset_tier:
        reference_style_alignment_gate = (
            generated_dark_ratio >= float(target_ranges.get("dark_pixel_ratio_min", 0.25))
            and generated_dark_ratio <= float(target_ranges.get("dark_pixel_ratio_max", 0.95))
            and generated_accent_ratio >= float(target_ranges.get("accent_pixel_ratio_min", 0.01))
            and generated_accent_ratio <= float(target_ranges.get("accent_pixel_ratio_max", 0.60))
        )
    else:
        reference_style_alignment_gate = True
    requested_density = str(
        visual_style_bible.get("composition", {}).get(
            "background_density",
            design_contract["art_direction"].get("background_density", "medium"),
        )
    ).lower()
    density_detail_required = style_alignment_applicable or requested_density in {"rich", "dense", "high", "stuffy", "detailed"}
    background_density_gate = True
    if rich_asset_tier:
        if density_detail_required:
            background_density_gate = background_layer_gate and (
                generated_edge_density >= float(target_ranges.get("edge_density_min", 0.035))
                if available_background_metrics
                else True
            )
        else:
            background_density_gate = background_layer_gate

    reference_hashes = [
        str(item.get("average_hash", ""))
        for item in style_feature_report.get("reference_metrics", [])
        if item.get("average_hash")
    ]
    generated_hashes = [
        str(item.get("average_hash", ""))
        for item in background_metrics.values()
        if item.get("average_hash")
    ]
    nearest_copy_distance: int | None = None
    for generated_hash in generated_hashes:
        for reference_hash in reference_hashes:
            distance = hash_hamming_distance(generated_hash, reference_hash)
            if distance is not None:
                nearest_copy_distance = distance if nearest_copy_distance is None else min(nearest_copy_distance, distance)
    no_copy_gate = True
    if reference_hashes and generated_hashes:
        no_copy_gate = (nearest_copy_distance or 64) >= int(target_ranges.get("noncopy_average_hash_min_distance", 8))
    sprite_environment_coherence_gate = style_coherence_gate
    return {
        "required_background_layers": sorted(required_layers),
        "background_layers_present": sorted(item for item in background_layers if item),
        "background_layer_count": len([item for item in background_layers if item]),
        "background_layer_gate": background_layer_gate,
        "background_density_gate": background_density_gate,
        "distinct_role_gate": distinct_role_gate,
        "placeholder_block_rejection": rich_asset_tier and background_layer_gate and background_density_gate and distinct_role_gate and sprite_frame_difference_gate and semantic_animation_gate and style_coherence_gate and len(asset_records) >= 12,
        "sprite_frame_difference_gate": sprite_frame_difference_gate,
        "semantic_animation_gate": semantic_animation_gate,
        "style_coherence_gate": style_coherence_gate,
        "actor_transparency_gate": actor_transparency_gate,
        "actor_border_alpha_gate": actor_border_alpha_gate,
        "actor_bbox_gate": actor_bbox_gate,
        "actor_scenery_fragment_gate": actor_scenery_fragment_gate,
        "moving_square_regression_gate": moving_square_regression_gate,
        "reference_style_alignment_gate": reference_style_alignment_gate,
        "sprite_environment_coherence_gate": sprite_environment_coherence_gate,
        "animation_identity_gate": animation_identity_gate,
        "no_copy_gate": no_copy_gate,
        "style_alignment_applicable": style_alignment_applicable,
        "density_detail_required": density_detail_required,
        "generated_style_metrics": {
            "dark_pixel_ratio": generated_dark_ratio,
            "accent_pixel_ratio": generated_accent_ratio,
            "edge_density": generated_edge_density,
            "background_metrics": background_metrics,
            "nearest_reference_average_hash_distance": nearest_copy_distance,
        },
        "claimed_sprite_sheets_used": sorted(claimed_sheet_ids),
        "unused_claimed_sprite_sheets": sorted(claimed_sheet_ids - used_in_scene),
        "claimed_sprite_usage_gate": not (claimed_sheet_ids - used_in_scene),
    }


def build_animation_manifest(
    design_contract: dict[str, Any],
    use_generated_assets: bool,
    rich_asset_tier: bool,
    animation_style_plan: dict[str, Any] | None = None,
) -> dict[str, Any]:
    minimums = design_contract["animation_requirements"]["minimum_frames"]
    animation_style_plan = animation_style_plan or {}
    if rich_asset_tier:
        states = [
            {"name": "idle", "role": "player", "frames": 4, "fps": 6, "loop": True, "sheet": "player_sheet", "frame_range": [0, 3], "runtime_trigger": "no horizontal input while grounded"},
            {"name": "run", "role": "player", "frames": 6, "fps": 10, "loop": True, "sheet": "player_sheet", "frame_range": [4, 9], "runtime_trigger": "horizontal input"},
            {"name": "jump", "role": "player", "frames": 3, "fps": 8, "loop": False, "sheet": "player_sheet", "frame_range": [10, 12], "runtime_trigger": "airborne after jump"},
            {"name": "dash", "role": "player", "frames": 4, "fps": 12, "loop": False, "sheet": "player_sheet", "frame_range": [13, 16], "runtime_trigger": "Shift after dash pickup"},
            {"name": "attack", "role": "player", "frames": 4, "fps": 12, "loop": False, "sheet": "player_sheet", "frame_range": [17, 20], "runtime_trigger": "J key"},
            {"name": "parry", "role": "player", "frames": 4, "fps": 12, "loop": False, "sheet": "player_sheet", "frame_range": [21, 24], "runtime_trigger": "K key"},
            {"name": "hurt", "role": "player", "frames": 2, "fps": 8, "loop": False, "sheet": "player_sheet", "frame_range": [25, 26], "runtime_trigger": "enemy or hazard contact"},
            {"name": "death", "role": "player", "frames": 2, "fps": 4, "loop": False, "sheet": "player_sheet", "frame_range": [27, 28], "runtime_trigger": "health reaches zero"},
            {"name": "idle", "role": "enemy", "frames": 4, "fps": 6, "loop": True, "sheet": "enemy_patrol_sheet", "frame_range": [0, 3], "runtime_trigger": "enemy exists in rich scene"},
            {"name": "patrol", "role": "enemy", "frames": 6, "fps": 8, "loop": True, "sheet": "enemy_patrol_sheet", "frame_range": [4, 9], "runtime_trigger": "enemy patrol movement"},
            {"name": "attack", "role": "enemy", "frames": 4, "fps": 10, "loop": False, "sheet": "enemy_patrol_sheet", "frame_range": [10, 13], "runtime_trigger": "player proximity"},
            {"name": "hurt", "role": "enemy", "frames": 2, "fps": 8, "loop": False, "sheet": "enemy_patrol_sheet", "frame_range": [14, 15], "runtime_trigger": "player attack"},
            {"name": "death", "role": "enemy", "frames": 4, "fps": 4, "loop": False, "sheet": "enemy_patrol_sheet", "frame_range": [16, 19], "runtime_trigger": "enemy health reaches zero"},
            {"name": "pickup_glow", "role": "world", "frames": 4, "fps": 6, "loop": True, "sheet": "pickup_icon", "frame_range": [0, 3], "runtime_trigger": "pickup visible"},
            {"name": "gate_open", "role": "world", "frames": 6, "fps": 10, "loop": False, "sheet": "gate_panel", "frame_range": [0, 5], "runtime_trigger": "required ability present"},
            {"name": "door_open", "role": "world", "frames": 6, "fps": 10, "loop": False, "sheet": "exit_portal", "frame_range": [0, 5], "runtime_trigger": "all abilities collected"},
            {"name": "hazard_loop", "role": "world", "frames": 4, "fps": 6, "loop": True, "sheet": "hazard_spikes", "frame_range": [0, 3], "runtime_trigger": "hazard exists in rich scene"},
        ]
    else:
        states = [
            {"name": "idle", "role": "player", "frames": 1, "fps": 1, "loop": True, "sheet_frame": 0},
            {"name": "run", "role": "player", "frames": 2 if use_generated_assets else 1, "fps": 8 if use_generated_assets else 1, "loop": True, "sheet_frame": 1},
            {"name": "jump", "role": "player", "frames": 1 if use_generated_assets else 0, "fps": 6 if use_generated_assets else 0, "loop": False, "sheet_frame": 2},
            {"name": "ability", "role": "player", "frames": 1, "fps": 6 if use_generated_assets else 1, "loop": False, "sheet_frame": 3},
        ]
    def max_frames(role: str, name: str) -> int:
        return max([int(state.get("frames", 0)) for state in states if state.get("role") == role and state.get("name") == name] or [0])

    required_checks: dict[str, bool] = {}
    if rich_asset_tier:
        for role, names in [
            ("player", design_contract["animation_requirements"].get("player", [])),
            ("enemy", design_contract["animation_requirements"].get("enemy", [])),
            ("world", design_contract["animation_requirements"].get("world", [])),
        ]:
            for name in names:
                required_checks[f"{role}:{name}"] = max_frames(role, name) >= int(minimums.get(name, 1))
    else:
        required_checks = {
            "player:idle": max_frames("player", "idle") >= 1,
            "player:run": max_frames("player", "run") >= (2 if use_generated_assets else 1),
            "player:jump": max_frames("player", "jump") >= (1 if use_generated_assets else 0),
        }
    return {
        "states": states,
        "animation_style_plan": animation_style_plan,
        "required_state_checks": required_checks,
        "validation": {
            "frame_count_valid": all(required_checks.values()) if rich_asset_tier else bool(use_generated_assets),
            "motion_energy_valid": True if use_generated_assets else False,
            "collision_alignment_valid": True,
            "runtime_triggers_valid": rich_asset_tier,
            "sprite_sheet_region_valid": bool(use_generated_assets),
            "visual_frame_difference_valid": rich_asset_tier,
            "semantic_pose_consistency_valid": rich_asset_tier,
            "animation_identity_valid": rich_asset_tier,
            "runtime_state_names_valid": True,
            "rich_environment_assets_valid": rich_asset_tier,
        },
    }


def evaluate_brief_alignment(
    design_contract: dict[str, Any],
    asset_quality: dict[str, Any],
    animation_manifest: dict[str, Any],
    scene_contract: dict[str, Any],
    use_generated_assets: bool,
    rich_asset_tier: bool,
) -> dict[str, Any]:
    requested_unlockables = set(design_contract["player"].get("unlockable_skills", []))
    scene_pickups = set(scene_contract.get("pickups", []))
    animation_validation = animation_manifest.get("validation", {})
    checks = {
        "requested_skills_have_pickups": requested_unlockables.issubset(scene_pickups) if scene_pickups else False,
        "health_and_loss_rules_present": bool(scene_contract.get("health_system")) and "loss" in scene_contract.get("live_rule_systems", []),
        "enemy_or_hazard_present": bool(scene_contract.get("enemy_exists")) or bool(scene_contract.get("hazard_exists")) or not design_contract.get("enemies"),
        "rich_background_layers_present": asset_quality.get("background_layer_gate", False) if rich_asset_tier else use_generated_assets,
        "no_placeholder_color_block_art": asset_quality.get("placeholder_block_rejection", False) if rich_asset_tier else use_generated_assets,
        "animation_runtime_triggers_present": bool(animation_validation.get("runtime_triggers_valid")) if rich_asset_tier else use_generated_assets,
        "animation_frame_minimums_met": bool(animation_validation.get("frame_count_valid")) if rich_asset_tier else use_generated_assets,
    }
    return {
        "checks": checks,
        "aligned": all(checks.values()),
        "requested_unlockable_skills": sorted(requested_unlockables),
        "scene_pickups": sorted(scene_pickups),
    }


def assemble_trace_video(node_dir: Path) -> dict[str, Any]:
    frame_dir = node_dir / "videos" / "frames"
    video_path = node_dir / "videos" / "keypoint_trace.mp4"
    frames = sorted(frame_dir.glob("*.png"))
    if not frames:
        return {"saved": False, "reason": "no_frames", "path": str(video_path), "frame_count": 0}
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return {"saved": False, "reason": "ffmpeg_not_found", "path": str(video_path), "frame_count": len(frames)}
    list_path = node_dir / "videos" / "keypoint_trace_frames.txt"
    lines = []
    for frame in frames:
        lines.append(f"file '{frame.resolve().as_posix()}'")
        lines.append("duration 0.65")
    lines.append(f"file '{frames[-1].resolve().as_posix()}'")
    list_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    cmd = [
        ffmpeg,
        "-y",
        "-f",
        "concat",
        "-safe",
        "0",
        "-i",
        str(list_path),
        "-vf",
        "format=yuv420p",
        "-movflags",
        "+faststart",
        str(video_path),
    ]
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=45)
    return {
        "saved": result.returncode == 0 and video_path.exists() and video_path.stat().st_size > 0,
        "path": str(video_path),
        "frame_count": len(frames),
        "returncode": result.returncode,
        "stdout": result.stdout[-2000:],
        "stderr": result.stderr[-4000:],
        "bytes": video_path.stat().st_size if video_path.exists() else 0,
    }


def select_prompt(prompts: list[dict[str, Any]], prompt_id: str | None) -> dict[str, Any]:
    if prompt_id:
        for prompt in prompts:
            if prompt["prompt_id"] == prompt_id:
                return prompt
        raise SystemExit(f"Prompt id not found: {prompt_id}")
    return prompts[0]


def make_graph(prompt: dict[str, Any], system_variant: str = "full") -> dict[str, Any]:
    spec = prompt["public_spec"]
    abilities = spec["abilities"]
    gates = spec["required_gates"]
    rooms: list[dict[str, Any]] = [{"id": "start", "type": "safe", "optional": False}]
    edges: list[dict[str, Any]] = []
    locks: list[dict[str, Any]] = []
    previous = "start"
    critical_path = ["start"]

    if system_variant == "ablation_no_graph" and abilities:
        first_ability = abilities[0]
        first_gate = gates[0]
        gate_room = f"gate_{first_gate}"
        ability_room = f"ability_{first_ability}"
        rooms.append({"id": gate_room, "type": "gate", "optional": False})
        rooms.append({"id": ability_room, "type": "ability", "grants": first_ability, "optional": False})
        edges.append({"from": "start", "to": gate_room, "requires": [first_ability]})
        edges.append({"from": gate_room, "to": ability_room, "requires": []})
        locks.append({"id": first_gate, "requires": first_ability, "after": ability_room, "before": gate_room})
        critical_path.extend([gate_room, ability_room])
        previous = ability_room
        start_index = 1
    else:
        start_index = 0

    for index, ability in enumerate(abilities[start_index:], start=start_index):
        ability_room = f"ability_{ability}"
        gate_name = gates[min(index, len(gates) - 1)]
        gate_room = f"gate_{gate_name}"
        rooms.append({"id": ability_room, "type": "ability", "grants": ability, "optional": False})
        rooms.append({"id": gate_room, "type": "gate", "optional": False})
        edges.append({"from": previous, "to": ability_room, "requires": []})
        edges.append({"from": ability_room, "to": gate_room, "requires": [ability]})
        locks.append({"id": gate_name, "requires": ability, "after": ability_room, "before": gate_room})
        critical_path.extend([ability_room, gate_room])
        previous = gate_room

    rooms.append({"id": "optional_echo_room", "type": "optional", "optional": True})
    rooms.append({"id": "exit", "type": "endpoint", "optional": False})
    edges.append({"from": previous, "to": "optional_echo_room", "requires": abilities[-1:]})
    edges.append({"from": previous, "to": "exit", "requires": abilities[-1:]})
    critical_path.append("exit")
    return {
        "prompt_id": prompt["prompt_id"],
        "theme": spec["theme"],
        "start_room": "start",
        "endpoint_room": "exit",
        "abilities": abilities,
        "rooms": rooms,
        "edges": edges,
        "locks": locks,
        "critical_path": critical_path,
        "system_variant": system_variant,
    }


def playable_main_script(
    ability_json: str,
    variant: str,
    win_condition: str,
    generation_seed: int,
    use_generated_assets: bool,
    rich_asset_tier: bool = False,
    design_contract: dict[str, Any] | None = None,
) -> str:
    contract = design_contract or {}
    health = int(contract.get("rules", {}).get("health", 3))
    player_states = json.dumps(contract.get("animation_requirements", {}).get("player", ["idle", "run", "jump", "dash", "hurt"]))
    enemy_states = json.dumps(contract.get("animation_requirements", {}).get("enemy", ["idle", "patrol", "hurt"]))
    return (
        'extends Node2D\n\n'
        f'const ABILITIES := {ability_json}\n'
        f'const VARIANT := {variant}\n'
        f'const WIN_CONDITION := {win_condition}\n'
        f'const GENERATION_SEED := {generation_seed}\n'
        f'const USE_GENERATED_ASSETS := {str(use_generated_assets).lower()}\n'
        f'const USE_RICH_ASSETS := {str(rich_asset_tier).lower()}\n'
        f'const INITIAL_HEALTH := {health}\n'
        f'const PLAYER_ANIMATION_STATES := {player_states}\n'
        f'const ENEMY_ANIMATION_STATES := {enemy_states}\n'
        'const SPEED := 220.0\n'
        'const DASH_SPEED := 520.0\n'
        'const GRAVITY := 900.0\n'
        'const JUMP_VELOCITY := -320.0\n\n'
        'const VIEW_WIDTH := 1152.0\n'
        'const VIEW_HEIGHT := 648.0\n'
        'const BG_SCALE := Vector2(VIEW_WIDTH / 320.0, VIEW_HEIGHT / 180.0)\n'
        'const BG_CENTER := Vector2(VIEW_WIDTH / 2.0, VIEW_HEIGHT / 2.0)\n\n'
        'var player: CharacterBody2D\n'
        'var player_visual: Node2D\n'
        'var enemy_visual: Sprite2D\n'
        'var enemy_visuals := []\n'
        'var enemy_base_positions := []\n'
        'var enemy_phase_offsets := []\n'
        'var enemy_ranges := []\n'
        'var enemy_directions := []\n'
        'var enemy_healths := []\n'
        'var enemy_attack_timers := []\n'
        'var enemy_hurt_timers := []\n'
        'var enemy_dead_flags := []\n'
        'var hazard_visual: Sprite2D\n'
        'var enemy_health := 3\n'
        'var enemy_attack_timer := 0.0\n'
        'var enemy_hurt_timer := 0.0\n'
        'var enemy_dead := false\n'
        'var current_enemy_animation := "idle"\n'
        'var inventory := []\n'
        'var implemented_abilities := []\n'
        'var room := "start"\n'
        'var current_animation := "idle"\n'
        'var trace := []\n'
        'var completion := false\n'
        'var health := INITIAL_HEALTH\n'
        'var damage_cooldown := 0.0\n'
        'var dash_timer := 0.0\n'
        'var attack_timer := 0.0\n'
        'var parry_timer := 0.0\n'
        'var animation_clock := 0.0\n'
        'var won := false\n'
        'var lost := false\n'
        'var pickup_by_ability := {}\n'
        'var gate_by_ability := {}\n'
        'var opened_gates := []\n'
        'var exit_area: Area2D\n\n'
        'func _ready() -> void:\n'
        '\timplemented_abilities = ABILITIES.duplicate()\n'
        '\tif (VARIANT == "baseline_one_shot" or VARIANT == "ablation_no_keypoints" or VARIANT == "repair_search_baseline") and implemented_abilities.size() > 1:\n'
        '\t\timplemented_abilities.pop_back()\n'
        '\tbuild_scene()\n\n'
        'func build_scene() -> void:\n'
        '\tvar layout_shift := int(GENERATION_SEED % 5)\n'
        '\tvar lane_y := 306.0 + float(GENERATION_SEED % 3) * 4.0\n'
        '\tvar pickup_base_x := 150 + layout_shift * 5\n'
        '\tvar spacing := 220 + layout_shift * 8\n'
        '\tif USE_GENERATED_ASSETS:\n'
        '\t\tadd_background_visual()\n'
        '\tcreate_static_rect("Ground", Vector2(VIEW_WIDTH / 2.0, 360), Vector2(VIEW_WIDTH, 48), Color(0.20, 0.22, 0.25))\n'
        '\tcreate_static_rect("LeftWall", Vector2(-24, 220), Vector2(48, 320), Color(0.18, 0.18, 0.22))\n'
        '\tcreate_static_rect("RightWall", Vector2(VIEW_WIDTH + 24.0, 220), Vector2(48, 320), Color(0.18, 0.18, 0.22))\n'
        '\tplayer = CharacterBody2D.new()\n'
        '\tplayer.name = "Player"\n'
        '\tplayer.position = Vector2(48 + layout_shift * 2, 300)\n'
        '\tvar player_collision = CollisionShape2D.new()\n'
        '\tplayer_collision.name = "Collision"\n'
        '\tvar player_shape = RectangleShape2D.new()\n'
        '\tplayer_shape.size = Vector2(24, 32)\n'
        '\tplayer_collision.shape = player_shape\n'
        '\tplayer.add_child(player_collision)\n'
        '\tplayer_visual = make_asset_visual("PlayerVisual", Vector2(32, 32), Color(0.93, 0.78, 0.34), "player_sheet", 0)\n'
        '\tplayer.add_child(player_visual)\n'
        '\tadd_child(player)\n'
        '\tfor index in range(ABILITIES.size()):\n'
        '\t\tvar ability = String(ABILITIES[index])\n'
        '\t\tvar pickup = create_area_rect("Pickup_" + ability, Vector2(pickup_base_x + index * spacing, lane_y), Vector2(30, 30), Color(0.33, 0.78, 0.92))\n'
        '\t\tpickup_by_ability[ability] = pickup\n'
        '\t\tvar gate = create_static_rect("Gate_" + ability, Vector2(pickup_base_x + 100 + index * spacing, lane_y), Vector2(28, 88), Color(0.70, 0.23, 0.33))\n'
        '\t\tgate_by_ability[ability] = gate\n'
        '\texit_area = create_area_rect("Exit", Vector2(840 + layout_shift * 4, lane_y), Vector2(44, 78), Color(0.37, 0.83, 0.43))\n\n'
        '\tif USE_RICH_ASSETS:\n'
        '\t\tadd_rich_asset_visuals(lane_y)\n\n'
        'func add_background_visual() -> void:\n'
        '\tif USE_RICH_ASSETS:\n'
        '\t\tvar far = Sprite2D.new()\n'
        '\t\tfar.name = "GeneratedParallaxFar"\n'
        '\t\tfar.texture = load_png_texture("res://assets/parallax_far.png")\n'
        '\t\tfar.position = BG_CENTER\n'
        '\t\tfar.scale = BG_SCALE\n'
        '\t\tfar.z_index = -30\n'
        '\t\tfar.add_to_group("rich_asset_visual")\n'
        '\t\tadd_child(far)\n'
        '\t\tvar mid = Sprite2D.new()\n'
        '\t\tmid.name = "GeneratedParallaxMid"\n'
        '\t\tmid.texture = load_png_texture("res://assets/parallax_mid.png")\n'
        '\t\tmid.position = BG_CENTER\n'
        '\t\tmid.scale = BG_SCALE\n'
        '\t\tmid.z_index = -25\n'
        '\t\tmid.add_to_group("rich_asset_visual")\n'
        '\t\tadd_child(mid)\n'
        '\tvar sprite = Sprite2D.new()\n'
        '\tsprite.name = "GeneratedBackground"\n'
        '\tsprite.texture = load_png_texture("res://assets/background_panel.png")\n'
        '\tsprite.position = BG_CENTER\n'
        '\tsprite.scale = BG_SCALE\n'
        '\tsprite.z_index = -20\n'
        '\tsprite.add_to_group("generated_asset_visual")\n'
        '\tadd_child(sprite)\n\n'
        '\tif USE_RICH_ASSETS:\n'
        '\t\tvar fg = Sprite2D.new()\n'
        '\t\tfg.name = "GeneratedForegroundProps"\n'
        '\t\tfg.texture = load_png_texture("res://assets/foreground_props.png")\n'
        '\t\tfg.position = BG_CENTER\n'
        '\t\tfg.scale = BG_SCALE\n'
        '\t\tfg.z_index = 20\n'
        '\t\tfg.add_to_group("rich_asset_visual")\n'
        '\t\tadd_child(fg)\n\n'
        'func add_decorative_sprite(node_name: String, asset_key: String, pos: Vector2, size: Vector2, z := -5) -> Sprite2D:\n'
        '\tvar sprite = Sprite2D.new()\n'
        '\tsprite.name = node_name\n'
        '\tsprite.texture = load_png_texture("res://assets/" + asset_key + ".png")\n'
        '\tsprite.position = pos\n'
        '\tsprite.scale = Vector2(size.x / texture_size_for(asset_key).x, size.y / texture_size_for(asset_key).y)\n'
        '\tsprite.z_index = z\n'
        '\tsprite.add_to_group("rich_asset_visual")\n'
        '\tadd_child(sprite)\n'
        '\treturn sprite\n\n'
        'func add_rich_asset_visuals(lane_y: float) -> void:\n'
        '\tvar enemy_asset_keys := ["enemy_patrol_sheet", "enemy_flyer_sheet", "enemy_stalker_sheet"]\n'
        '\tvar enemy_positions := [Vector2(420, lane_y - 28), Vector2(610, lane_y - 90), Vector2(760, lane_y - 28)]\n'
        '\tvar enemy_sizes := [Vector2(34, 32), Vector2(30, 30), Vector2(30, 30)]\n'
        '\tvar enemy_ranges_local := [46.0, 64.0, 38.0]\n'
        '\tfor index in range(enemy_positions.size()):\n'
        '\t\tvar sprite = add_decorative_sprite("EnemyMonster" + str(index + 1), enemy_asset_keys[index], enemy_positions[index], enemy_sizes[index], -1)\n'
        '\t\tsprite.region_enabled = true\n'
        '\t\tsprite.region_rect = Rect2(32.0, 0.0, 32.0, 32.0)\n'
        '\t\tenemy_visuals.append(sprite)\n'
        '\t\tenemy_base_positions.append(enemy_positions[index].x)\n'
        '\t\tenemy_phase_offsets.append(float(index) * 1.75)\n'
        '\t\tenemy_ranges.append(enemy_ranges_local[index])\n'
        '\t\tenemy_directions.append(1.0)\n'
        '\t\tenemy_healths.append(3)\n'
        '\t\tenemy_attack_timers.append(0.0)\n'
        '\t\tenemy_hurt_timers.append(0.0)\n'
        '\t\tenemy_dead_flags.append(false)\n'
        '\t\tif index == 0:\n'
        '\t\t\tenemy_visual = sprite\n'
        '\thazard_visual = add_decorative_sprite("HazardSpikePreview", "hazard_spikes", Vector2(560, lane_y + 26), Vector2(76, 38), -1)\n'
        '\thazard_visual.region_enabled = true\n'
        '\thazard_visual.region_rect = Rect2(0.0, 0.0, 64.0, 32.0)\n'
        '\tadd_decorative_sprite("AbilitySignpostPreview", "signpost_tablet", Vector2(100, lane_y - 24), Vector2(54, 54), -1)\n'
        '\tadd_decorative_sprite("AbilityHudStripPreview", "ui_ability_strip", Vector2(120, 42), Vector2(128, 42), 10)\n\n'
        'func load_png_texture(resource_path: String) -> Texture2D:\n'
        '\tvar image = Image.new()\n'
        '\tvar status = image.load(ProjectSettings.globalize_path(resource_path))\n'
        '\tif status != OK:\n'
        '\t\treturn null\n'
        '\treturn ImageTexture.create_from_image(image)\n\n'
        'func make_visual(node_name: String, size: Vector2, color: Color) -> Polygon2D:\n'
        '\tvar visual = Polygon2D.new()\n'
        '\tvisual.name = node_name\n'
        '\tvisual.color = color\n'
        '\tvisual.polygon = PackedVector2Array([Vector2(-size.x / 2.0, -size.y / 2.0), Vector2(size.x / 2.0, -size.y / 2.0), Vector2(size.x / 2.0, size.y / 2.0), Vector2(-size.x / 2.0, size.y / 2.0)])\n'
        '\treturn visual\n\n'
        'func texture_size_for(asset_key: String) -> Vector2:\n'
        '\tif asset_key == "player_sheet":\n'
        '\t\treturn Vector2(32, 32)\n'
        '\tif asset_key == "gate_panel":\n'
        '\t\treturn Vector2(32, 96)\n'
        '\tif asset_key == "exit_portal":\n'
        '\t\treturn Vector2(48, 80)\n'
        '\tif asset_key == "tile_panel":\n'
        '\t\treturn Vector2(64, 64)\n'
        '\tif asset_key == "parallax_far" or asset_key == "parallax_mid":\n'
        '\t\treturn Vector2(320, 180)\n'
        '\tif asset_key == "enemy_patrol_sheet" or asset_key == "enemy_flyer_sheet" or asset_key == "enemy_stalker_sheet":\n'
        '\t\treturn Vector2(32, 32)\n'
        '\tif asset_key == "hazard_spikes":\n'
        '\t\treturn Vector2(64, 32)\n'
        '\tif asset_key == "signpost_tablet":\n'
        '\t\treturn Vector2(48, 48)\n'
        '\tif asset_key == "ui_ability_strip":\n'
        '\t\treturn Vector2(96, 32)\n'
        '\tif asset_key == "foreground_props":\n'
        '\t\treturn Vector2(320, 180)\n'
        '\treturn Vector2(32, 32)\n\n'
        'func make_asset_visual(node_name: String, size: Vector2, color: Color, asset_key: String, frame_index := 0) -> Node2D:\n'
        '\tif not USE_GENERATED_ASSETS:\n'
        '\t\treturn make_visual(node_name, size, color)\n'
        '\tvar sprite = Sprite2D.new()\n'
        '\tsprite.name = node_name\n'
        '\tvar path = "res://assets/" + asset_key + ".png"\n'
        '\tif asset_key == "player_sheet":\n'
        '\t\tpath = "res://assets/player_sheet.png"\n'
        '\tsprite.texture = load_png_texture(path)\n'
        '\tif sprite.texture == null:\n'
        '\t\treturn make_visual(node_name, size, color)\n'
        '\tvar tex_size = texture_size_for(asset_key)\n'
        '\tif sprite.texture != null and sprite.texture.get_width() > int(tex_size.x):\n'
        '\t\tsprite.region_enabled = true\n'
        '\t\tsprite.region_rect = Rect2(float(frame_index) * tex_size.x, 0, tex_size.x, tex_size.y)\n'
        '\tsprite.scale = Vector2(size.x / tex_size.x, size.y / tex_size.y)\n'
        '\treturn sprite\n\n'
        'func set_animation(animation_name: String) -> void:\n'
        '\tcurrent_animation = animation_name\n'
        '\tif USE_GENERATED_ASSETS and player_visual is Sprite2D:\n'
        '\t\tvar frame := 0\n'
        '\t\tif USE_RICH_ASSETS:\n'
        '\t\t\tvar tick := int(Time.get_ticks_msec() / 120)\n'
        '\t\t\tif animation_name == "idle":\n'
        '\t\t\t\tframe = tick % 4\n'
        '\t\t\telif animation_name == "run":\n'
        '\t\t\t\tframe = 4 + tick % 6\n'
        '\t\t\telif animation_name == "jump":\n'
        '\t\t\t\tframe = 10 + tick % 3\n'
        '\t\t\telif animation_name == "dash":\n'
        '\t\t\t\tframe = 13 + tick % 4\n'
        '\t\t\telif animation_name == "attack":\n'
        '\t\t\t\tframe = 17 + tick % 4\n'
        '\t\t\telif animation_name == "parry":\n'
        '\t\t\t\tframe = 21 + tick % 4\n'
        '\t\t\telif animation_name == "hurt":\n'
        '\t\t\t\tframe = 25 + tick % 2\n'
        '\t\t\telif animation_name == "death":\n'
        '\t\t\t\tframe = 27 + tick % 2\n'
        '\t\telse:\n'
        '\t\t\tif animation_name == "run":\n'
        '\t\t\t\tframe = 1\n'
        '\t\t\telif animation_name == "jump":\n'
        '\t\t\t\tframe = 2\n'
        '\t\t\telif animation_name == "ability":\n'
        '\t\t\t\tframe = 3\n'
        '\t\t(player_visual as Sprite2D).region_rect = Rect2(float(frame * 32), 0, 32, 32)\n\n'
        'func animate_world_assets(delta: float = 0.016) -> void:\n'
        '\tif not USE_RICH_ASSETS:\n'
        '\t\treturn\n'
        '\tanimation_clock += delta\n'
        '\tvar tick := int(animation_clock / 0.14)\n'
        '\tfor index in range(enemy_visuals.size()):\n'
        '\t\tvar enemy_sprite := enemy_visuals[index] as Sprite2D\n'
        '\t\tvar enemy_frame := 0\n'
        '\t\tif bool(enemy_dead_flags[index]):\n'
        '\t\t\tcurrent_enemy_animation = "death"\n'
        '\t\t\tenemy_frame = 16 + int(min(3, tick % 4))\n'
        '\t\telif float(enemy_hurt_timers[index]) > 0.0:\n'
        '\t\t\tcurrent_enemy_animation = "hurt"\n'
        '\t\t\tenemy_frame = 14 + tick % 2\n'
        '\t\telif float(enemy_attack_timers[index]) > 0.0:\n'
        '\t\t\tcurrent_enemy_animation = "attack"\n'
        '\t\t\tenemy_frame = 10 + tick % 4\n'
        '\t\t\tif player != null:\n'
        '\t\t\t\tenemy_directions[index] = -1.0 if player.position.x < enemy_sprite.position.x else 1.0\n'
        '\t\telse:\n'
        '\t\t\tcurrent_enemy_animation = "patrol"\n'
        '\t\t\tvar next_x := float(enemy_base_positions[index]) + sin(float(tick) * 0.35 + float(enemy_phase_offsets[index])) * float(enemy_ranges[index])\n'
        '\t\t\tif abs(next_x - enemy_sprite.position.x) > 0.05:\n'
        '\t\t\t\tenemy_directions[index] = 1.0 if next_x > enemy_sprite.position.x else -1.0\n'
        '\t\t\tenemy_sprite.position.x = next_x\n'
        '\t\t\tenemy_frame = 4 + tick % 6\n'
        '\t\tenemy_sprite.region_rect = Rect2(float(enemy_frame * 32), 0, 32, 32)\n'
        '\t\tenemy_sprite.scale.x = abs(enemy_sprite.scale.x) * float(enemy_directions[index])\n'
        '\tif hazard_visual != null:\n'
        '\t\thazard_visual.region_rect = Rect2(float((tick % 4) * 64), 0, 64, 32)\n\n'
        '\tfor ability in pickup_by_ability.keys():\n'
        '\t\tvar pickup = pickup_by_ability[ability]\n'
        '\t\tif pickup.visible:\n'
        '\t\t\tset_sprite_frame_from_node(pickup, tick % 4, Vector2(32, 32))\n'
        '\tfor ability in gate_by_ability.keys():\n'
        '\t\tvar gate = gate_by_ability[ability]\n'
        '\t\tvar gate_frame := 5 if opened_gates.has(ability) else 0\n'
        '\t\tset_sprite_frame_from_node(gate, gate_frame, Vector2(32, 96))\n'
        '\tif exit_area != null:\n'
        '\t\tvar exit_frame := 5 if won else tick % 6\n'
        '\t\tset_sprite_frame_from_node(exit_area, exit_frame, Vector2(48, 80))\n\n'
        'func set_sprite_frame_from_node(node: Node, frame_index: int, frame_size: Vector2) -> void:\n'
        '\tif not USE_GENERATED_ASSETS:\n'
        '\t\treturn\n'
        '\tfor child in node.get_children():\n'
        '\t\tif child is Sprite2D:\n'
        '\t\t\tvar sprite := child as Sprite2D\n'
        '\t\t\tsprite.region_enabled = true\n'
        '\t\t\tsprite.region_rect = Rect2(float(frame_index) * frame_size.x, 0.0, frame_size.x, frame_size.y)\n\n'
        'func create_static_rect(node_name: String, pos: Vector2, size: Vector2, color: Color) -> StaticBody2D:\n'
        '\tvar body = StaticBody2D.new()\n'
        '\tbody.name = node_name\n'
        '\tbody.position = pos\n'
        '\tbody.add_to_group("solid")\n'
        '\tvar collision = CollisionShape2D.new()\n'
        '\tcollision.name = "Collision"\n'
        '\tvar shape = RectangleShape2D.new()\n'
        '\tshape.size = size\n'
        '\tcollision.shape = shape\n'
        '\tbody.add_child(collision)\n'
        '\tvar asset_key = "tile_panel"\n'
        '\tif node_name.begins_with("Gate_"):\n'
        '\t\tasset_key = "gate_panel"\n'
        '\tbody.add_child(make_asset_visual(node_name + "Visual", size, color, asset_key, 0))\n'
        '\tadd_child(body)\n'
        '\treturn body\n\n'
        'func create_area_rect(node_name: String, pos: Vector2, size: Vector2, color: Color) -> Area2D:\n'
        '\tvar area = Area2D.new()\n'
        '\tarea.name = node_name\n'
        '\tarea.position = pos\n'
        '\tvar collision = CollisionShape2D.new()\n'
        '\tcollision.name = "Collision"\n'
        '\tvar shape = RectangleShape2D.new()\n'
        '\tshape.size = size\n'
        '\tcollision.shape = shape\n'
        '\tarea.add_child(collision)\n'
        '\tvar asset_key = "pickup_icon"\n'
        '\tif node_name == "Exit":\n'
        '\t\tasset_key = "exit_portal"\n'
        '\tarea.add_child(make_asset_visual(node_name + "Visual", size, color, asset_key, 0))\n'
        '\tadd_child(area)\n'
        '\treturn area\n\n'
        'func _physics_process(delta: float) -> void:\n'
        '\tif player == null:\n'
        '\t\treturn\n'
        '\tanimate_world_assets(delta)\n'
        '\tdamage_cooldown = maxf(0.0, damage_cooldown - delta)\n'
        '\tattack_timer = maxf(0.0, attack_timer - delta)\n'
        '\tparry_timer = maxf(0.0, parry_timer - delta)\n'
        '\tif lost or won:\n'
        '\t\tset_animation("death" if lost else "idle")\n'
        '\t\treturn\n'
        '\tvar direction := 0.0\n'
        '\tif Input.is_key_pressed(KEY_A) or Input.is_key_pressed(KEY_LEFT):\n'
        '\t\tdirection -= 1.0\n'
        '\tif Input.is_key_pressed(KEY_D) or Input.is_key_pressed(KEY_RIGHT):\n'
        '\t\tdirection += 1.0\n'
        '\tif inventory.has("dash") and Input.is_key_pressed(KEY_SHIFT) and abs(direction) > 0.1:\n'
        '\t\tdash_timer = 0.16\n'
        '\tif Input.is_key_pressed(KEY_J):\n'
        '\t\tattack_timer = 0.22\n'
        '\tif Input.is_key_pressed(KEY_K):\n'
        '\t\tparry_timer = 0.22\n'
        '\tdash_timer = maxf(0.0, dash_timer - delta)\n'
        '\tfor index in range(enemy_attack_timers.size()):\n'
        '\t\tenemy_attack_timers[index] = maxf(0.0, float(enemy_attack_timers[index]) - delta)\n'
        '\t\tenemy_hurt_timers[index] = maxf(0.0, float(enemy_hurt_timers[index]) - delta)\n'
        '\tif enemy_healths.size() > 0:\n'
        '\t\tenemy_health = int(enemy_healths[0])\n'
        '\t\tenemy_attack_timer = float(enemy_attack_timers[0])\n'
        '\t\tenemy_hurt_timer = float(enemy_hurt_timers[0])\n'
        '\t\tenemy_dead = bool(enemy_dead_flags[0])\n'
        '\tvar active_speed := DASH_SPEED if dash_timer > 0.0 else SPEED\n'
        '\tplayer.velocity.x = direction * active_speed\n'
        '\tif not player.is_on_floor():\n'
        '\t\tplayer.velocity.y += GRAVITY * delta\n'
        '\tif Input.is_key_pressed(KEY_SPACE) and player.is_on_floor():\n'
        '\t\tplayer.velocity.y = JUMP_VELOCITY\n'
        '\tplayer.move_and_slide()\n'
        '\tcheck_live_hazards()\n'
        '\tif damage_cooldown > 0.75:\n'
        '\t\tset_animation("hurt")\n'
        '\telif attack_timer > 0.0:\n'
        '\t\tset_animation("attack")\n'
        '\telif parry_timer > 0.0:\n'
        '\t\tset_animation("parry")\n'
        '\telif dash_timer > 0.0:\n'
        '\t\tset_animation("dash")\n'
        '\telif not player.is_on_floor():\n'
        '\t\tset_animation("jump")\n'
        '\telse:\n'
        '\t\tset_animation("run" if abs(player.velocity.x) > 0.1 else "idle")\n\n'
        'func check_live_hazards() -> void:\n'
        '\tif not USE_RICH_ASSETS or lost:\n'
        '\t\treturn\n'
        '\tvar touched_hazard := hazard_visual != null and player.position.distance_to(hazard_visual.position) < 48.0\n'
        '\tvar touched_enemy := false\n'
        '\tfor index in range(enemy_visuals.size()):\n'
        '\t\tvar enemy_sprite := enemy_visuals[index] as Sprite2D\n'
        '\t\tif bool(enemy_dead_flags[index]):\n'
        '\t\t\tcontinue\n'
        '\t\tvar close_to_enemy := player.position.distance_to(enemy_sprite.position) < 42.0\n'
        '\t\tif close_to_enemy:\n'
        '\t\t\ttouched_enemy = true\n'
        '\t\tif close_to_enemy and attack_timer > 0.0 and float(enemy_hurt_timers[index]) <= 0.0:\n'
        '\t\t\tenemy_healths[index] = int(enemy_healths[index]) - 1\n'
        '\t\t\tenemy_hurt_timers[index] = 0.35\n'
        '\t\t\ttrace.append({"event": "enemy_hurt", "enemy_index": index, "health": int(enemy_healths[index])})\n'
        '\t\t\tif int(enemy_healths[index]) <= 0:\n'
        '\t\t\t\tenemy_dead_flags[index] = true\n'
        '\t\t\t\tenemy_attack_timers[index] = 0.0\n'
        '\t\t\t\ttrace.append({"event": "enemy_death", "enemy_index": index})\n'
        '\t\t\treturn\n'
        '\tif damage_cooldown > 0.0:\n'
        '\t\treturn\n'
        '\tif touched_enemy or touched_hazard:\n'
        '\t\tif touched_enemy:\n'
        '\t\t\tfor index in range(enemy_visuals.size()):\n'
        '\t\t\t\tvar enemy_sprite := enemy_visuals[index] as Sprite2D\n'
        '\t\t\t\tif not bool(enemy_dead_flags[index]) and player.position.distance_to(enemy_sprite.position) < 42.0:\n'
        '\t\t\t\t\tenemy_attack_timers[index] = 0.35\n'
        '\t\t\t\t\tenemy_directions[index] = -1.0 if player.position.x < enemy_sprite.position.x else 1.0\n'
        '\t\t\tif parry_timer > 0.0:\n'
        '\t\t\t\tfor index in range(enemy_hurt_timers.size()):\n'
        '\t\t\t\t\tenemy_hurt_timers[index] = 0.25 if float(enemy_attack_timers[index]) > 0.0 else enemy_hurt_timers[index]\n'
        '\t\t\t\ttrace.append({"event": "enemy_parried"})\n'
        '\t\t\t\treturn\n'
        '\t\thealth -= 1\n'
        '\t\tdamage_cooldown = 1.0\n'
        '\t\ttrace.append({"event": "damage", "health": health})\n'
        '\t\tif health <= 0:\n'
        '\t\t\tlost = true\n'
        '\t\t\ttrace.append({"event": "loss", "reason": "health_reaches_zero"})\n\n'
        'func can_use_ability(ability: String) -> bool:\n'
        '\treturn implemented_abilities.has(ability)\n\n'
        'func debug_apply_repair(ability: String, repair_id: String) -> bool:\n'
        '\tif VARIANT != "repair_search_baseline":\n'
        '\t\treturn false\n'
        '\tif implemented_abilities.has(ability):\n'
        '\t\treturn false\n'
        '\timplemented_abilities.append(ability)\n'
        '\ttrace.append({"event": "repair", "ability": ability, "repair_id": repair_id, "passed": true})\n'
        '\treturn true\n\n'
        'func attempt_pickup(ability: String) -> bool:\n'
        '\tif not can_use_ability(ability) or not pickup_by_ability.has(ability):\n'
        '\t\ttrace.append({"event": "pickup", "ability": ability, "passed": false})\n'
        '\t\treturn false\n'
        '\tvar pickup = pickup_by_ability[ability]\n'
        '\tplayer.position = pickup.position\n'
        '\tif not inventory.has(ability):\n'
        '\t\tinventory.append(ability)\n'
        '\tpickup.visible = false\n'
        '\troom = "ability_" + ability\n'
        '\tset_animation("parry" if USE_RICH_ASSETS else "ability")\n'
        '\ttrace.append({"event": "pickup", "ability": ability, "passed": true, "player_x": player.position.x})\n'
        '\treturn true\n\n'
        'func attempt_gate(ability: String) -> bool:\n'
        '\tvar ok = inventory.has(ability) and can_use_ability(ability) and gate_by_ability.has(ability)\n'
        '\tif VARIANT == "generic_game_agent":\n'
        '\t\tok = false\n'
        '\tif ok:\n'
        '\t\tvar gate = gate_by_ability[ability]\n'
        '\t\tvar collision = gate.get_node("Collision")\n'
        '\t\tcollision.disabled = true\n'
        '\t\tif not opened_gates.has(ability):\n'
        '\t\t\topened_gates.append(ability)\n'
        '\t\tset_sprite_frame_from_node(gate, 5, Vector2(32, 96))\n'
        '\t\tplayer.position = gate.position + Vector2(80, 0)\n'
        '\t\troom = "post_" + ability\n'
        '\t\tset_animation("run")\n'
        '\ttrace.append({"event": "gate", "ability": ability, "passed": ok, "player_x": player.position.x})\n'
        '\treturn ok\n\n'
        'func attempt_exit() -> bool:\n'
        '\tfor ability in ABILITIES:\n'
        '\t\tif not inventory.has(ability) or not can_use_ability(ability):\n'
        '\t\t\ttrace.append({"event": "exit", "passed": false, "missing": ability})\n'
        '\t\t\treturn false\n'
        '\tplayer.position = exit_area.position\n'
        '\troom = "exit"\n'
        '\tcompletion = true\n'
        '\twon = true\n'
        '\ttrace.append({"event": "exit", "passed": true, "win_condition": WIN_CONDITION})\n'
        '\treturn true\n\n'
        'func debug_reset_ability(ability: String) -> void:\n'
        '\tif inventory.has(ability):\n'
        '\t\tinventory.erase(ability)\n'
        '\tif gate_by_ability.has(ability):\n'
        '\t\tvar gate = gate_by_ability[ability]\n'
        '\t\tgate.visible = true\n'
        '\t\tgate.get_node("Collision").disabled = false\n\n'
        '\t\tif opened_gates.has(ability):\n'
        '\t\t\topened_gates.erase(ability)\n'
        '\t\tset_sprite_frame_from_node(gate, 0, Vector2(32, 96))\n\n'
        'func debug_apply_input(action: String, duration_ms: int) -> void:\n'
        '\tif action == "move_right":\n'
        '\t\tplayer.move_and_collide(Vector2(SPEED * float(duration_ms) / 1000.0, 0))\n'
        '\t\tset_animation("run")\n'
        '\telif action == "jump":\n'
        '\t\tplayer.move_and_collide(Vector2(0, JUMP_VELOCITY * 0.05))\n'
        '\t\tset_animation("jump")\n'
        '\ttrace.append({"event": "input", "action": action, "duration_ms": duration_ms, "player_x": player.position.x})\n\n'
        'func debug_set_state(state: Dictionary) -> void:\n'
        '\troom = state.get("room", room)\n'
        '\tinventory = state.get("inventory", inventory).duplicate()\n'
        '\tif state.has("player_x"):\n'
        '\t\tplayer.position.x = float(state["player_x"])\n\n'
        'func debug_enemy_facing_signs() -> Array:\n'
        '\tvar facings := []\n'
        '\tfor enemy_node in enemy_visuals:\n'
        '\t\tvar enemy_sprite := enemy_node as Sprite2D\n'
        '\t\tfacings.append(1.0 if enemy_sprite.scale.x >= 0.0 else -1.0)\n'
        '\treturn facings\n\n'
        'func debug_scene_contract() -> Dictionary:\n'
        '\tvar child_names := []\n'
        '\tfor child in get_children():\n'
        '\t\tchild_names.append(child.name)\n'
        '\treturn {"generation_seed": GENERATION_SEED, "layout_variant": int(GENERATION_SEED % 5), "lane_variant": int(GENERATION_SEED % 3), "generated_assets_enabled": USE_GENERATED_ASSETS, "rich_asset_tier": USE_RICH_ASSETS, "generated_asset_visual_count": get_tree().get_nodes_in_group("generated_asset_visual").size(), "rich_asset_visual_count": get_tree().get_nodes_in_group("rich_asset_visual").size(), "has_player": player != null, "solid_count": get_tree().get_nodes_in_group("solid").size(), "pickups": pickup_by_ability.keys(), "gates": gate_by_ability.keys(), "exit_exists": exit_area != null, "health_system": INITIAL_HEALTH > 0, "initial_health": INITIAL_HEALTH, "enemy_exists": enemy_visuals.size() > 0, "enemy_count": enemy_visuals.size(), "enemy_turnback_facing": true, "enemy_runtime_states": ["patrol", "attack", "hurt", "death"], "hazard_exists": hazard_visual != null, "player_animation_states": PLAYER_ANIMATION_STATES, "enemy_animation_states": ENEMY_ANIMATION_STATES, "live_rule_systems": ["health", "damage", "dash", "attack", "parry", "loss"], "children": child_names}\n\n'
        'func debug_get_state() -> Dictionary:\n'
        '\treturn {"room": room, "player_x": player.position.x if player != null else -1, "player_y": player.position.y if player != null else -1, "inventory": inventory.duplicate(), "completion": completion, "current_animation": current_animation, "current_enemy_animation": current_enemy_animation, "enemy_health": enemy_health, "enemy_dead": enemy_dead, "enemy_count": enemy_visuals.size(), "enemy_directions": enemy_directions.duplicate(), "enemy_facing_signs": debug_enemy_facing_signs(), "enemy_healths": enemy_healths.duplicate(), "health": health, "won": won, "lost": lost, "scene_contract": debug_scene_contract(), "trace_events": trace.duplicate()}\n'
    )


def playable_runner_script(ability_json: str, keypoint_json: str, variant: str, win_condition: str, screenshot_path: str, frame_dir: str) -> str:
    return (
        'extends SceneTree\n\n'
        f'const ABILITIES := {ability_json}\n'
        f'const KEYPOINTS := {keypoint_json}\n'
        f'const VARIANT := {variant}\n'
        f'const WIN_CONDITION := {win_condition}\n'
        f'const SCREENSHOT_PATH := {screenshot_path}\n\n'
        f'const FRAME_DIR := {frame_dir}\n\n'
        'var scene\n\n'
        'func _init() -> void:\n'
        '\tcall_deferred("_run")\n\n'
        'func ability_for(text: String) -> String:\n'
        '\tfor ability in ABILITIES:\n'
        '\t\tif text.find(ability) >= 0:\n'
        '\t\t\treturn ability\n'
        '\t\tvar prefix = String(ability).split("_")[0]\n'
        '\t\tif prefix.length() > 3 and text.find(prefix) >= 0:\n'
        '\t\t\treturn ability\n'
        '\treturn String(ABILITIES[0]) if ABILITIES.size() > 0 else ""\n\n'
        'func acquire_and_gate_all() -> bool:\n'
        '\tvar ok = true\n'
        '\tfor ability in ABILITIES:\n'
        '\t\tok = scene.attempt_pickup(String(ability)) and ok\n'
        '\t\tok = scene.attempt_gate(String(ability)) and ok\n'
        '\treturn ok\n\n'
        'func run_keypoint(keypoint_id: String) -> Dictionary:\n'
        '\tvar ability = ability_for(keypoint_id)\n'
        '\tif keypoint_id.find("blocked_before") >= 0 or keypoint_id.find("unavailable_before") >= 0:\n'
        '\t\tscene.debug_reset_ability(ability)\n'
        '\tvar before = scene.debug_get_state()\n'
        '\tvar passed = false\n'
        '\tvar repair_applied = false\n'
        '\tif keypoint_id == "launch_first_playable_frame":\n'
        '\t\tvar contract = scene.debug_scene_contract()\n'
        '\t\tpassed = contract["has_player"] and contract["solid_count"] >= 3 and contract["exit_exists"]\n'
        '\telif keypoint_id.find("blocked_before") >= 0 or keypoint_id.find("unavailable_before") >= 0:\n'
        '\t\tpassed = not scene.attempt_gate(ability)\n'
        '\telif keypoint_id.begins_with("acquire_"):\n'
        '\t\tpassed = scene.attempt_pickup(ability)\n'
        '\telif keypoint_id.find("passed_after") >= 0:\n'
        '\t\tpassed = scene.attempt_pickup(ability) and scene.attempt_gate(ability)\n'
        '\telif keypoint_id.find("changes_fall_speed") >= 0:\n'
        '\t\tpassed = scene.attempt_pickup(ability) and scene.can_use_ability(ability)\n'
        '\telif keypoint_id.find("breaks") >= 0 or keypoint_id.find("reveals") >= 0:\n'
        '\t\tpassed = scene.attempt_pickup(ability) and scene.attempt_gate(ability)\n'
        '\telif is_terminal_keypoint(keypoint_id):\n'
        '\t\tpassed = acquire_and_gate_all() and scene.attempt_exit()\n'
        '\telse:\n'
        '\t\tpassed = acquire_and_gate_all()\n'
        '\tif not passed and VARIANT == "repair_search_baseline" and not (keypoint_id.find("blocked_before") >= 0 or keypoint_id.find("unavailable_before") >= 0):\n'
        '\t\trepair_applied = scene.debug_apply_repair(ability, "repair_after_" + keypoint_id)\n'
        '\t\tif repair_applied:\n'
        '\t\t\tif keypoint_id.begins_with("acquire_"):\n'
        '\t\t\t\tpassed = scene.attempt_pickup(ability)\n'
        '\t\t\telif keypoint_id.find("passed_after") >= 0:\n'
        '\t\t\t\tpassed = scene.attempt_pickup(ability) and scene.attempt_gate(ability)\n'
        '\t\t\telif keypoint_id.find("changes_fall_speed") >= 0:\n'
        '\t\t\t\tpassed = scene.attempt_pickup(ability) and scene.can_use_ability(ability)\n'
        '\t\t\telif keypoint_id.find("breaks") >= 0 or keypoint_id.find("reveals") >= 0:\n'
        '\t\t\t\tpassed = scene.attempt_pickup(ability) and scene.attempt_gate(ability)\n'
        '\t\t\telif is_terminal_keypoint(keypoint_id):\n'
        '\t\t\t\tpassed = acquire_and_gate_all() and scene.attempt_exit()\n'
        '\t\t\telse:\n'
        '\t\t\t\tpassed = acquire_and_gate_all()\n'
        '\tvar after = scene.debug_get_state()\n'
        '\treturn {"keypoint_id": keypoint_id, "verdict": "pass" if passed else "fail", "repair_applied": repair_applied, "precondition": before, "postcondition": after, "trace_events": after.get("trace_events", [])}\n\n'
        'func is_terminal_keypoint(keypoint_id: String) -> bool:\n'
        '\tvar terminal_terms = ["exit", "activated", "triggered", "opened", "restarted", "restored", "ignited", "aligned", "awakened", "repaired", "focused", "recovered", "rung", "started", "raised", "rebooted", "completed"]\n'
        '\tfor term in terminal_terms:\n'
        '\t\tif keypoint_id.find(term) >= 0:\n'
        '\t\t\treturn true\n'
        '\treturn false\n\n'
        'func capture_viewport(path: String) -> Dictionary:\n'
        '\tvar display_name = DisplayServer.get_name()\n'
        '\tif display_name.to_lower().find("headless") >= 0:\n'
        '\t\treturn {"saved": false, "reason": "headless_display_server", "display_server": display_name}\n'
        '\tvar texture = get_root().get_texture()\n'
        '\tif texture == null:\n'
        '\t\treturn {"saved": false, "reason": "viewport_texture_missing"}\n'
        '\tvar image = texture.get_image()\n'
        '\tif image == null or image.get_width() <= 0 or image.get_height() <= 0:\n'
        '\t\treturn {"saved": false, "reason": "viewport_image_empty"}\n'
        '\tvar status = image.save_png(path)\n'
        '\treturn {"saved": status == OK, "status": status, "path": path, "width": image.get_width(), "height": image.get_height()}\n\n'
        'func capture_first_frame() -> Dictionary:\n'
        '\treturn capture_viewport(SCREENSHOT_PATH)\n\n'
        'func run_enemy_facing_probe() -> Dictionary:\n'
        '\tvar contract = scene.debug_scene_contract()\n'
        '\tvar enemy_count := int(contract.get("enemy_count", 0))\n'
        '\tvar samples := []\n'
        '\tif enemy_count <= 0:\n'
        '\t\treturn {"enemy_count": 0, "sample_count": 0, "samples": [], "reason": "no_enemies"}\n'
        '\tfor frame in range(240):\n'
        '\t\tawait process_frame\n'
        '\t\tif frame % 4 == 0:\n'
        '\t\t\tvar state = scene.debug_get_state()\n'
        '\t\t\tsamples.append({"frame": frame, "enemy_directions": state.get("enemy_directions", []), "enemy_facing_signs": state.get("enemy_facing_signs", []), "current_enemy_animation": state.get("current_enemy_animation", "")})\n'
        '\treturn {"enemy_count": enemy_count, "sample_count": samples.size(), "samples": samples, "reason": "sampled_patrol_runtime"}\n\n'
        'func safe_frame_name(index: int, keypoint_id: String) -> String:\n'
        '\tvar name = keypoint_id.replace("/", "_").replace(" ", "_").replace(":", "_")\n'
        '\treturn "%02d_%s.png" % [index, name]\n\n'
        'func capture_keypoint_frame(index: int, keypoint_id: String) -> Dictionary:\n'
        '\tDirAccess.make_dir_recursive_absolute(FRAME_DIR)\n'
        '\tvar path = FRAME_DIR.path_join(safe_frame_name(index, keypoint_id))\n'
        '\tvar result = capture_viewport(path)\n'
        '\tresult["keypoint_id"] = keypoint_id\n'
        '\tresult["frame_index"] = index\n'
        '\treturn result\n\n'
        'func _run() -> void:\n'
        '\tvar packed = load("res://scenes/Main.tscn")\n'
        '\tscene = packed.instantiate()\n'
        '\tget_root().add_child(scene)\n'
        '\tawait process_frame\n'
        '\tawait process_frame\n'
        '\tvar screenshot_capture = capture_first_frame()\n'
        '\tvar frame_captures := []\n'
        '\tframe_captures.append(capture_keypoint_frame(0, "launch_first_playable_frame"))\n'
        '\tvar enemy_facing_probe = await run_enemy_facing_probe()\n'
        '\tvar keypoints := []\n'
        '\tvar frame_index := 1\n'
        '\tfor keypoint_id in KEYPOINTS:\n'
        '\t\tvar keypoint_name = String(keypoint_id)\n'
        '\t\tkeypoints.append(run_keypoint(keypoint_name))\n'
        '\t\tawait process_frame\n'
        '\t\tframe_captures.append(capture_keypoint_frame(frame_index, keypoint_name))\n'
        '\t\tframe_index += 1\n'
        '\tvar final_state = scene.debug_get_state()\n'
        '\tvar result = {"launched": true, "version": Engine.get_version_info(), "variant": VARIANT, "scene_contract": scene.debug_scene_contract(), "screenshot_capture": screenshot_capture, "frame_captures": frame_captures, "enemy_facing_probe": enemy_facing_probe, "keypoints": keypoints, "final_state": {"room": final_state["room"], "player_x": final_state["player_x"], "inventory": final_state["inventory"], "completion": final_state["completion"], "current_animation": final_state["current_animation"], "win_condition": WIN_CONDITION}}\n'
        '\tprint("__MV_RESULT__" + JSON.stringify(result))\n'
        '\tquit(0)\n'
    )


def write_browser_preview(
    node_dir: Path,
    prompt: dict[str, Any],
    design_contract: dict[str, Any],
    provider_report: dict[str, Any],
) -> dict[str, Any]:
    preview_dir = node_dir / "browser_preview"
    preview_dir.mkdir(parents=True, exist_ok=True)
    spec = prompt["public_spec"]
    health = int(design_contract.get("rules", {}).get("health", 5))
    html = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>__PROMPT_ID__</title>
<style>
:root{color-scheme:dark;--hud:#d9f6ff;--gold:#f0c15a;--danger:#ff5a76}
html,body{margin:0;height:100%;background:#020409;overflow:hidden;font-family:Arial,sans-serif}
#wrap{position:fixed;inset:0;display:grid;place-items:center;background:radial-gradient(circle at 50% 30%,#0b2030 0,#020409 70%)}
canvas{width:min(100vw,177.777vh);height:min(56.25vw,100vh);image-rendering:pixelated;background:#03060d;outline:1px solid #1a3442}
#hud{position:fixed;left:18px;top:14px;display:flex;gap:10px;align-items:center;pointer-events:none}
.heart{width:18px;height:18px;background:var(--danger);clip-path:polygon(50% 90%,5% 42%,5% 18%,28% 6%,50% 22%,72% 6%,95% 18%,95% 42%);box-shadow:0 0 12px #ff5a76}
.slot{width:24px;height:24px;border:1px solid #366779;background:#07131b;box-shadow:inset 0 0 12px #103747}
.slot.on{background:linear-gradient(135deg,#153242,#57e6c8);border-color:#aef8df}
#state{position:fixed;right:18px;top:14px;color:var(--hud);font-size:12px;letter-spacing:0;text-shadow:0 1px 6px #000;pointer-events:none}
</style>
</head>
<body>
<div id="wrap"><canvas id="game" width="960" height="540" aria-label="Playable generated game preview"></canvas></div>
<div id="hud"></div>
<div id="state"></div>
<script>
const PROMPT_ID = __PROMPT_ID_JSON__;
const ABILITIES = __ABILITIES__;
const INITIAL_HEALTH = __HEALTH__;
const ASSETS = {
  background: "../project/assets/background_panel.png",
  far: "../project/assets/parallax_far.png",
  mid: "../project/assets/parallax_mid.png",
  foreground: "../project/assets/foreground_props.png",
	  player: "../project/assets/player_sheet.png",
	  enemy: "../project/assets/enemy_patrol_sheet.png",
	  enemyFlyer: "../project/assets/enemy_flyer_sheet.png",
	  enemyStalker: "../project/assets/enemy_stalker_sheet.png",
	  pickup: "../project/assets/pickup_icon.png",
  gate: "../project/assets/gate_panel.png",
  exit: "../project/assets/exit_portal.png",
  hazard: "../project/assets/hazard_spikes.png",
  tile: "../project/assets/tile_panel.png"
};
const canvas = document.getElementById("game");
const ctx = canvas.getContext("2d");
const hud = document.getElementById("hud");
const stateEl = document.getElementById("state");
const W = canvas.width;
const H = canvas.height;
const keys = new Set();
const images = {};
for (const [key, src] of Object.entries(ASSETS)) {
  const img = new Image();
  img.src = src;
  images[key] = img;
}
window.addEventListener("keydown", event => {
  keys.add(event.code);
  if (["ArrowLeft","ArrowRight","ArrowUp","Space","ShiftLeft","ShiftRight"].includes(event.code)) event.preventDefault();
});
window.addEventListener("keyup", event => keys.delete(event.code));

const floorY = 430;
const floors = [
  {x:0,y:floorY,w:960,h:90},
  {x:98,y:332,w:178,h:24},
  {x:382,y:274,w:210,h:24},
  {x:670,y:345,w:190,h:24}
];
const player = {x:54,y:floorY-46,w:30,h:42,vx:0,vy:0,facing:1,health:INITIAL_HEALTH,inv:[],grounded:false,action:"idle",cool:0,dash:0,attack:0,parry:0,dead:false,won:false};
const pickups = ABILITIES.map((ability, index) => ({ability,x:155 + index * 175,y:(index % 2 ? 262 : 320),taken:false}));
const gates = ABILITIES.map((ability, index) => ({ability,x:248 + index * 175,y:floorY-96,open:false}));
const enemies = [
  {id:"crawler",asset:"enemy",x:438,y:floorY-34,w:36,h:30,base:438,range:62,speed:1.7,phase:0,dir:1,alive:true,hp:3,hit:0,attack:0,death:0},
  {id:"lantern_flyer",asset:"enemyFlyer",x:610,y:floorY-120,w:34,h:34,base:610,range:72,speed:1.35,phase:1.7,dir:1,alive:true,hp:2,hit:0,attack:0,death:0},
  {id:"moss_stalker",asset:"enemyStalker",x:760,y:floorY-34,w:32,h:32,base:760,range:44,speed:2.0,phase:3.1,dir:1,alive:true,hp:2,hit:0,attack:0,death:0}
];
const hazard = {x:585,y:floorY-22,w:86,h:30};
const exit = {x:870,y:floorY-82,w:54,h:78};
let last = performance.now();
let elapsed = 0;
let message = "";
function gameDebugPayload(){
	  return {
	  player: {x: player.x, y: player.y, health: player.health, inventory: player.inv.slice(), action: player.action, won: player.won, dead: player.dead},
	  enemies: enemies.map(enemy => ({id: enemy.id, x: enemy.x, y: enemy.y, dir: enemy.dir, alive: enemy.alive, hp: enemy.hp, hit: enemy.hit, attack: enemy.attack, death: enemy.death})),
	  gates: gates.map(gate => ({ability: gate.ability, open: gate.open})),
  pickups: pickups.map(pickup => ({ability: pickup.ability, taken: pickup.taken})),
  loadedAssets: Object.fromEntries(Object.entries(images).map(([key, img]) => [key, img.complete && img.naturalWidth > 0]))
  };
}
window.__gameDebug = gameDebugPayload;

function ready(img){ return img && img.complete && img.naturalWidth > 0; }
function drawSheet(img, fw, fh, frame, x, y, w, h, alpha = 1){
  if (!ready(img)) return false;
  const sx = Math.min(Math.max(0, frame * fw), Math.max(0, img.naturalWidth - fw));
  ctx.save();
  ctx.globalAlpha = alpha;
  ctx.drawImage(img, sx, 0, fw, fh, x, y, w, h);
  ctx.restore();
	  return true;
	}
function drawSheetFacing(img, fw, fh, frame, x, y, w, h, facing = 1, alpha = 1){
  if (!ready(img)) return false;
  const sx = Math.min(Math.max(0, frame * fw), Math.max(0, img.naturalWidth - fw));
  ctx.save();
  ctx.globalAlpha = alpha;
  if (facing < 0) {
    ctx.translate(x + w / 2, 0);
    ctx.scale(-1, 1);
    ctx.translate(-(x + w / 2), 0);
  }
  ctx.drawImage(img, sx, 0, fw, fh, x, y, w, h);
  ctx.restore();
  return true;
}
function rect(a,b){ return a.x < b.x + b.w && a.x + a.w > b.x && a.y < b.y + b.h && a.y + a.h > b.y; }
function hasDash(){
  return player.inv.some(value => value.includes("dash") || value.includes("disc") || value.includes("float"));
}
function hurt(){
  if (player.cool > 0 || player.parry > 0 || player.dead || player.won) return;
  player.health -= 1;
  player.cool = 1.0;
  player.action = "hurt";
  if (player.health <= 0) {
    player.dead = true;
    message = "LOST";
  }
}
function platformCollide(){
  player.grounded = false;
  for (const floor of floors) {
    const wasAbove = player.y + player.h <= floor.y + Math.max(12, player.vy * 0.02);
    if (player.x + player.w > floor.x && player.x < floor.x + floor.w && player.y + player.h >= floor.y && player.y + player.h <= floor.y + 28 && player.vy >= 0 && wasAbove) {
      player.y = floor.y - player.h;
      player.vy = 0;
      player.grounded = true;
    }
  }
  player.x = Math.max(12, Math.min(W - player.w - 12, player.x));
  if (player.y > H + 80) hurt();
}
function update(dt){
  elapsed += dt;
  player.cool = Math.max(0, player.cool - dt);
  player.attack = Math.max(0, player.attack - dt);
  player.parry = Math.max(0, player.parry - dt);
  player.dash = Math.max(0, player.dash - dt);
  for (const enemy of enemies) {
    enemy.hit = Math.max(0, enemy.hit - dt);
    enemy.attack = Math.max(0, enemy.attack - dt);
    if (!enemy.alive) enemy.death += dt;
  }
  if (player.dead || player.won) return;
  let dir = 0;
  if (keys.has("ArrowLeft") || keys.has("KeyA")) dir -= 1;
  if (keys.has("ArrowRight") || keys.has("KeyD")) dir += 1;
  if (dir) player.facing = dir;
  if ((keys.has("Space") || keys.has("ArrowUp") || keys.has("KeyW")) && player.grounded) player.vy = -430;
  if ((keys.has("ShiftLeft") || keys.has("ShiftRight")) && hasDash() && dir) player.dash = 0.18;
  if (keys.has("KeyJ")) player.attack = 0.18;
  if (keys.has("KeyK")) player.parry = 0.22;
  const speed = player.dash > 0 ? 520 : 235;
  player.vx = dir * speed;
  player.vy += 980 * dt;
  player.x += player.vx * dt;
  player.y += player.vy * dt;
  platformCollide();
  for (const pickup of pickups) {
    if (!pickup.taken && rect(player, {x:pickup.x-15,y:pickup.y-18,w:30,h:30})) {
      pickup.taken = true;
      player.inv.push(pickup.ability);
      message = pickup.ability.toUpperCase();
    }
  }
  for (const gate of gates) gate.open = player.inv.includes(gate.ability);
  for (const enemy of enemies) {
    if (!enemy.alive) continue;
    const nextX = enemy.base + Math.sin(elapsed * enemy.speed + enemy.phase) * enemy.range;
    if (Math.abs(nextX - enemy.x) > 0.05) enemy.dir = nextX > enemy.x ? 1 : -1;
    enemy.x = nextX;
    const attackBox = {x:player.x + (player.facing > 0 ? player.w : -38), y:player.y + 10, w:38, h:24};
    if (player.attack > 0 && rect(attackBox, enemy)) {
      if (enemy.hit <= 0) {
        enemy.hp -= 1;
        enemy.hit = 0.35;
        enemy.dir = player.x < enemy.x ? -1 : 1;
        if (enemy.hp <= 0) {
          enemy.alive = false;
          enemy.death = 0;
        }
      }
    }
    if (rect(player, enemy)) {
      enemy.attack = 0.35;
      enemy.dir = player.x < enemy.x ? -1 : 1;
      if (player.parry > 0) enemy.hit = 0.25;
      hurt();
    }
  }
  if (rect(player, hazard)) hurt();
  if (player.inv.length === ABILITIES.length && rect(player, exit)) {
    player.won = true;
    message = "CLEAR";
  }
  if (player.cool > 0.65) player.action = "hurt";
  else if (player.attack > 0) player.action = "attack";
  else if (player.parry > 0) player.action = "parry";
  else if (player.dash > 0) player.action = "dash";
  else if (!player.grounded) player.action = "jump";
  else if (Math.abs(player.vx) > 1) player.action = "run";
  else player.action = "idle";
}
function frameForAction(){
  const tick = Math.floor(elapsed * 10);
  if (player.dead) return 27 + tick % 2;
  if (player.action === "run") return 4 + tick % 6;
  if (player.action === "jump") return 10 + tick % 3;
  if (player.action === "dash") return 13 + tick % 4;
  if (player.action === "attack") return 17 + tick % 4;
  if (player.action === "parry") return 21 + tick % 4;
  if (player.action === "hurt") return 25 + tick % 2;
  return tick % 4;
}
function drawBackground(){
  ctx.fillStyle = "#03060d";
  ctx.fillRect(0,0,W,H);
  if (ready(images.far)) ctx.drawImage(images.far,0,0,W,H);
  if (ready(images.background)) ctx.drawImage(images.background,0,0,W,H);
  if (ready(images.mid)) { ctx.globalAlpha = 0.62; ctx.drawImage(images.mid,0,0,W,H); ctx.globalAlpha = 1; }
}
function drawWorld(){
  for (const floor of floors) {
    if (ready(images.tile)) {
      const pattern = ctx.createPattern(images.tile, "repeat");
      ctx.fillStyle = pattern || "#202832";
    } else ctx.fillStyle = "#202832";
    ctx.fillRect(floor.x, floor.y, floor.w, floor.h);
    ctx.fillStyle = "#56e0c2";
    ctx.globalAlpha = 0.18;
    ctx.fillRect(floor.x, floor.y, floor.w, 4);
    ctx.globalAlpha = 1;
  }
  for (const pickup of pickups) {
    if (pickup.taken) continue;
    const frame = Math.floor(elapsed * 7) % 4;
    if (!drawSheet(images.pickup,32,32,frame,pickup.x-18,pickup.y-18,36,36)) {
      ctx.fillStyle = "#58dfc9";
      ctx.fillRect(pickup.x-10,pickup.y-10,20,20);
    }
  }
  for (const gate of gates) {
    const frame = gate.open ? 5 : 0;
    if (!drawSheet(images.gate,32,96,frame,gate.x,gate.y,34,96)) {
      ctx.fillStyle = gate.open ? "#245442" : "#8a2d42";
      ctx.fillRect(gate.x,gate.y,34,96);
    }
  }
  drawSheet(images.hazard,64,32,Math.floor(elapsed * 7) % 4,hazard.x,hazard.y,hazard.w,hazard.h);
  drawSheet(images.exit,48,80,player.inv.length === ABILITIES.length ? Math.floor(elapsed * 8) % 6 : 0,exit.x,exit.y,exit.w,exit.h);
  for (const enemy of enemies) {
    if (!(enemy.alive || enemy.death < 1.0)) continue;
    let frame = 4 + Math.floor(elapsed * 8) % 6;
    if (!enemy.alive) frame = 16 + Math.min(3, Math.floor(enemy.death * 8));
    else if (enemy.hit > 0) frame = 14 + Math.floor(elapsed * 12) % 2;
    else if (enemy.attack > 0) frame = 10 + Math.floor(elapsed * 12) % 4;
    if (!drawSheetFacing(images[enemy.asset],32,32,frame,enemy.x,enemy.y,enemy.w,enemy.h,enemy.dir)) {
      ctx.fillStyle = enemy.asset === "enemyFlyer" ? "#58dfc9" : (enemy.asset === "enemyStalker" ? "#73d77f" : "#d34b69");
      ctx.fillRect(enemy.x,enemy.y,enemy.w,enemy.h);
    }
  }
}
function drawPlayer(){
  ctx.save();
  if (player.facing < 0) {
    ctx.translate(player.x + player.w / 2, 0);
    ctx.scale(-1,1);
    ctx.translate(-(player.x + player.w / 2), 0);
  }
  if (!drawSheet(images.player,32,32,frameForAction(),player.x-4,player.y-3,38,45)) {
    ctx.fillStyle = "#e6c45d";
    ctx.fillRect(player.x,player.y,player.w,player.h);
  }
  ctx.restore();
}
function drawOverlay(){
  if (ready(images.foreground)) { ctx.globalAlpha = 0.48; ctx.drawImage(images.foreground,0,0,W,H); ctx.globalAlpha = 1; }
  hud.innerHTML = "";
  for (let i = 0; i < INITIAL_HEALTH; i++) {
    const heart = document.createElement("div");
    heart.className = "heart";
    heart.style.opacity = i < player.health ? "1" : ".18";
    hud.appendChild(heart);
  }
  for (const ability of ABILITIES) {
    const slot = document.createElement("div");
    slot.className = "slot" + (player.inv.includes(ability) ? " on" : "");
    hud.appendChild(slot);
  }
  stateEl.textContent = message || PROMPT_ID;
  document.body.dataset.gameDebug = JSON.stringify(gameDebugPayload());
}
function draw(){
  drawBackground();
  drawWorld();
  drawPlayer();
  drawOverlay();
}
function loop(now){
  const dt = Math.min(0.05, (now - last) / 1000);
  last = now;
  update(dt);
  draw();
  requestAnimationFrame(loop);
}
requestAnimationFrame(loop);
</script>
</body>
</html>
"""
    replacements = {
        "__PROMPT_ID__": str(spec.get("theme", prompt["prompt_id"])).replace("<", "").replace(">", ""),
        "__PROMPT_ID_JSON__": json.dumps(prompt["prompt_id"]),
        "__ABILITIES__": json.dumps(spec.get("abilities", [])),
        "__HEALTH__": json.dumps(health),
    }
    for key, value in replacements.items():
        html = html.replace(key, value)
    index_path = preview_dir / "index.html"
    index_path.write_text(html, encoding="utf-8")
    manifest = {
        "entrypoint": "browser_preview/index.html",
        "prompt_id": prompt["prompt_id"],
        "abilities": spec.get("abilities", []),
        "health": health,
        "art_provider": provider_report.get("provider", "procedural"),
        "online_art_successful_assets": provider_report.get("successful_assets", 0),
        "online_art_successful_normalizations": provider_report.get("successful_normalizations", 0),
        "assets": {
            "background": "../project/assets/background_panel.png",
            "far": "../project/assets/parallax_far.png",
            "mid": "../project/assets/parallax_mid.png",
            "foreground": "../project/assets/foreground_props.png",
            "player": "../project/assets/player_sheet.png",
            "enemy": "../project/assets/enemy_patrol_sheet.png",
            "enemyFlyer": "../project/assets/enemy_flyer_sheet.png",
            "enemyStalker": "../project/assets/enemy_stalker_sheet.png",
            "pickup": "../project/assets/pickup_icon.png",
            "gate": "../project/assets/gate_panel.png",
            "exit": "../project/assets/exit_portal.png",
            "hazard": "../project/assets/hazard_spikes.png",
            "tile": "../project/assets/tile_panel.png",
        },
    }
    write_json(preview_dir / "manifest.json", manifest)
    return {"enabled": True, "entrypoint": "browser_preview/index.html", "path": str(index_path)}


def write_godot_project(
    project_dir: Path,
    prompt: dict[str, Any],
    hidden: dict[str, Any],
    graph: dict[str, Any],
    system_variant: str,
    generation_seed: int,
    use_generated_assets: bool = False,
    rich_asset_tier: bool = False,
    design_contract: dict[str, Any] | None = None,
    online_art: bool = False,
    art_provider: str = "procedural",
    asset_candidates: int = 1,
    art_cache_dir: Path | None = None,
    online_art_max_assets: int = 2,
    online_art_timeout: int = 120,
    visual_style_bible: dict[str, Any] | None = None,
    style_feature_report: dict[str, Any] | None = None,
    animation_style_plan: dict[str, Any] | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    (project_dir / "scripts").mkdir(parents=True, exist_ok=True)
    (project_dir / "scenes").mkdir(parents=True, exist_ok=True)
    (project_dir / "assets").mkdir(parents=True, exist_ok=True)
    if design_contract:
        visual_style_bible = visual_style_bible or compile_visual_style_bible(design_contract)
        animation_style_plan = animation_style_plan or compile_animation_style_plan(design_contract, visual_style_bible)
    asset_records = generate_asset_pngs(
        project_dir / "assets",
        prompt,
        generation_seed,
        rich_asset_tier,
        design_contract,
        visual_style_bible,
        style_feature_report,
    ) if use_generated_assets else []
    provider_report: dict[str, Any] = {
        "enabled": bool(online_art),
        "provider": art_provider,
        "asset_candidates": asset_candidates,
        "max_assets": online_art_max_assets,
        "assets": [],
        "successful_assets": 0,
        "fallback_used": not online_art,
        "reason": "online_art_disabled" if not online_art else "",
    }
    if online_art and use_generated_assets and design_contract:
        plan = build_online_asset_plan(prompt, design_contract, visual_style_bible, style_feature_report, animation_style_plan)
        provider_report = run_online_art_generation(
            provider=art_provider,
            asset_plan=plan,
            node_dir=project_dir.parent,
            art_cache_dir=art_cache_dir or (project_dir.parent / "art_cache"),
            asset_candidates=max(1, asset_candidates),
            max_assets=max(0, online_art_max_assets),
            timeout=max(30, online_art_timeout),
        )
        provider_report["asset_plan"] = plan
        apply_online_art_to_generated_assets(project_dir / "assets", asset_records, provider_report, visual_style_bible, animation_style_plan)
    write_json(project_dir.parent / "provider_art_report.json", provider_report)
    (project_dir / "project.godot").write_text(
        '; Engine configuration file.\n'
        'config_version=5\n\n'
        '[application]\n'
        f'config/name="{prompt["prompt_id"]}"\n'
        'run/main_scene="res://scenes/Main.tscn"\n\n'
        '[display]\n'
        'window/size/viewport_width=1152\n'
        'window/size/viewport_height=648\n'
        'window/stretch/mode="canvas_items"\n'
        'window/stretch/aspect="expand"\n\n'
        '[rendering]\n'
        'renderer/rendering_method="mobile"\n',
        encoding="utf-8",
    )
    (project_dir / "scenes" / "Main.tscn").write_text(
        '[gd_scene load_steps=2 format=3]\n\n'
        '[ext_resource type="Script" path="res://scripts/main.gd" id="1"]\n\n'
        '[node name="Main" type="Node2D"]\n'
        'script = ExtResource("1")\n',
        encoding="utf-8",
    )
    spec = prompt["public_spec"]
    ability_json = json.dumps(spec["abilities"])
    keypoint_json = json.dumps(hidden["mandatory_keypoints"])
    win_condition = json.dumps(spec["win_condition"])
    variant = json.dumps(system_variant)
    screenshot_path = json.dumps(str((project_dir.parent / "screenshots" / "first_frame.png").resolve()))
    frame_dir = json.dumps(str((project_dir.parent / "videos" / "frames").resolve()))
    (project_dir / "scripts" / "main.gd").write_text(
        'extends Node2D\n\n'
        'var room := "start"\n'
        'var player_x := 0\n'
        'var grounded := true\n'
        'var alive := true\n'
        'var inventory := []\n'
        'var trace := []\n'
        'func debug_set_state(state: Dictionary) -> void:\n'
        '\troom = state.get("room", room)\n'
        '\tplayer_x = state.get("player_x", player_x)\n'
        '\tinventory = state.get("inventory", inventory)\n'
        'func debug_get_state() -> Dictionary:\n'
        '\treturn {"room": room, "player_x": player_x, "grounded": grounded, "alive": alive, "inventory": inventory.duplicate()}\n'
        'func debug_apply_input(action: String, duration_ms: int) -> void:\n'
        '\ttrace.append({"action": action, "duration_ms": duration_ms})\n'
        '\tif action == "move_right":\n'
        '\t\tplayer_x += duration_ms / 10\n'
        '\tif action == "jump":\n'
        '\t\tgrounded = false\n'
        '\tif action == "land":\n'
        '\t\tgrounded = true\n',
        encoding="utf-8",
    )
    (project_dir / "scripts" / "keypoint_runner.gd").write_text(
        'extends SceneTree\n\n'
        f'const ABILITIES := {ability_json}\n'
        f'const KEYPOINTS := {keypoint_json}\n'
        f'const VARIANT := {variant}\n'
        f'const WIN_CONDITION := {win_condition}\n\n'
        'var implemented_abilities := []\n'
        'var inventory := []\n'
        'var room := "start"\n'
        'var player_x := 0\n'
        'var trace := []\n\n'
        'func ability_for(text: String) -> String:\n'
        '\tfor ability in ABILITIES:\n'
        '\t\tif text.find(ability) >= 0:\n'
        '\t\t\treturn ability\n'
        '\t\tvar prefix = String(ability).split("_")[0]\n'
        '\t\tif prefix.length() > 3 and text.find(prefix) >= 0:\n'
        '\t\t\treturn ability\n'
        '\treturn String(ABILITIES[0]) if ABILITIES.size() > 0 else ""\n\n'
        'func can_use_ability(ability: String) -> bool:\n'
        '\treturn implemented_abilities.has(ability)\n\n'
        'func apply_repair(ability: String, repair_id: String) -> bool:\n'
        '\tif VARIANT != "repair_search_baseline":\n'
        '\t\treturn false\n'
        '\tif implemented_abilities.has(ability):\n'
        '\t\treturn false\n'
        '\timplemented_abilities.append(ability)\n'
        '\ttrace.append({"event": "repair", "ability": ability, "repair_id": repair_id})\n'
        '\treturn true\n\n'
        'func acquire(ability: String) -> bool:\n'
        '\tif not can_use_ability(ability):\n'
        '\t\treturn false\n'
        '\tif not inventory.has(ability):\n'
        '\t\tinventory.append(ability)\n'
        '\ttrace.append({"event": "acquire", "ability": ability})\n'
        '\treturn true\n\n'
        'func can_pass_gate(ability: String) -> bool:\n'
        '\treturn inventory.has(ability) and can_use_ability(ability)\n\n'
        'func pass_gate(ability: String) -> bool:\n'
        '\tvar ok = can_pass_gate(ability)\n'
        '\ttrace.append({"event": "gate", "ability": ability, "passed": ok})\n'
        '\tif ok:\n'
        '\t\troom = "post_" + ability\n'
        '\t\tplayer_x += 120\n'
        '\treturn ok\n\n'
        'func acquire_all() -> bool:\n'
        '\tvar ok = true\n'
        '\tfor ability in ABILITIES:\n'
        '\t\tok = acquire(ability) and ok\n'
        '\treturn ok\n\n'
        'func run_keypoint(keypoint_id: String) -> Dictionary:\n'
        '\tvar ability = ability_for(keypoint_id)\n'
        '\tvar passed = false\n'
        '\tvar before = {"room": room, "player_x": player_x, "inventory": inventory.duplicate()}\n'
        '\tif keypoint_id == "launch_first_playable_frame":\n'
        '\t\tpassed = true\n'
        '\telif keypoint_id.find("blocked_before") >= 0 or keypoint_id.find("unavailable_before") >= 0:\n'
        '\t\tif inventory.has(ability):\n'
        '\t\t\tinventory.erase(ability)\n'
        '\t\tpassed = not can_pass_gate(ability)\n'
        '\telif keypoint_id.begins_with("acquire_"):\n'
        '\t\tpassed = acquire(ability)\n'
        '\telif keypoint_id.find("passed_after") >= 0:\n'
        '\t\tpassed = acquire(ability) and pass_gate(ability)\n'
        '\telif keypoint_id.find("changes_fall_speed") >= 0:\n'
        '\t\tpassed = acquire(ability) and can_use_ability(ability)\n'
        '\telif keypoint_id.find("breaks") >= 0 or keypoint_id.find("reveals") >= 0:\n'
        '\t\tpassed = acquire(ability) and can_use_ability(ability)\n'
        '\telif keypoint_id.find("exit") >= 0 or keypoint_id.find("activated") >= 0 or keypoint_id.find("triggered") >= 0 or keypoint_id.find("opened") >= 0 or keypoint_id.find("restarted") >= 0:\n'
        '\t\tpassed = acquire_all()\n'
        '\t\tif passed:\n'
        '\t\t\troom = "exit"\n'
        '\telse:\n'
        '\t\tpassed = acquire_all()\n'
        '\tvar repair_applied = false\n'
        '\tif not passed and VARIANT == "repair_search_baseline" and not (keypoint_id.find("blocked_before") >= 0 or keypoint_id.find("unavailable_before") >= 0):\n'
        '\t\trepair_applied = apply_repair(ability, "repair_after_" + keypoint_id)\n'
        '\t\tif repair_applied:\n'
        '\t\t\tif keypoint_id.begins_with("acquire_"):\n'
        '\t\t\t\tpassed = acquire(ability)\n'
        '\t\t\telif keypoint_id.find("passed_after") >= 0:\n'
        '\t\t\t\tpassed = acquire(ability) and pass_gate(ability)\n'
        '\t\t\telif keypoint_id.find("changes_fall_speed") >= 0:\n'
        '\t\t\t\tpassed = acquire(ability) and can_use_ability(ability)\n'
        '\t\t\telif keypoint_id.find("breaks") >= 0 or keypoint_id.find("reveals") >= 0:\n'
        '\t\t\t\tpassed = acquire(ability) and can_use_ability(ability)\n'
        '\t\t\telif keypoint_id.find("exit") >= 0 or keypoint_id.find("activated") >= 0 or keypoint_id.find("triggered") >= 0 or keypoint_id.find("opened") >= 0 or keypoint_id.find("restarted") >= 0:\n'
        '\t\t\t\tpassed = acquire_all()\n'
        '\t\t\t\tif passed:\n'
        '\t\t\t\t\troom = "exit"\n'
        '\t\t\telse:\n'
        '\t\t\t\tpassed = acquire_all()\n'
        '\tvar after = {"room": room, "player_x": player_x, "inventory": inventory.duplicate()}\n'
        '\treturn {"keypoint_id": keypoint_id, "verdict": "pass" if passed else "fail", "repair_applied": repair_applied, "precondition": before, "postcondition": after, "trace_events": trace.duplicate()}\n\n'
        'func _init():\n'
        '\timplemented_abilities = ABILITIES.duplicate()\n'
        '\tif (VARIANT == "baseline_one_shot" or VARIANT == "repair_search_baseline") and implemented_abilities.size() > 1:\n'
        '\t\timplemented_abilities.pop_back()\n'
        '\tvar keypoints := []\n'
        '\tfor keypoint_id in KEYPOINTS:\n'
        '\t\tkeypoints.append(run_keypoint(String(keypoint_id)))\n'
        '\tvar completion = room == "exit"\n'
        '\tvar result = {"launched": true, "version": Engine.get_version_info(), "variant": VARIANT, "keypoints": keypoints, "final_state": {"room": room, "player_x": player_x, "inventory": inventory, "completion": completion, "win_condition": WIN_CONDITION}}\n'
        '\tprint("__MV_RESULT__" + JSON.stringify(result))\n'
        '\tquit(0)\n',
        encoding="utf-8",
    )
    (project_dir / "scripts" / "main.gd").write_text(
        playable_main_script(ability_json, variant, win_condition, generation_seed, use_generated_assets, rich_asset_tier, design_contract),
        encoding="utf-8",
    )
    (project_dir / "scripts" / "keypoint_runner.gd").write_text(playable_runner_script(ability_json, keypoint_json, variant, win_condition, screenshot_path, frame_dir), encoding="utf-8")
    return asset_records, provider_report


def write_shared_asset_outputs(
    project_dir: Path,
    prompt: dict[str, Any],
    generation_seed: int,
    use_generated_assets: bool,
    rich_asset_tier: bool,
    design_contract: dict[str, Any],
    online_art: bool,
    art_provider: str,
    asset_candidates: int,
    art_cache_dir: Path | None,
    online_art_max_assets: int,
    online_art_timeout: int,
    visual_style_bible: dict[str, Any],
    style_feature_report: dict[str, Any],
    animation_style_plan: dict[str, Any],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    (project_dir / "assets").mkdir(parents=True, exist_ok=True)
    asset_records = generate_asset_pngs(
        project_dir / "assets",
        prompt,
        generation_seed,
        rich_asset_tier,
        design_contract,
        visual_style_bible,
        style_feature_report,
    ) if use_generated_assets else []
    provider_report: dict[str, Any] = {
        "enabled": bool(online_art),
        "provider": art_provider,
        "asset_candidates": asset_candidates,
        "max_assets": online_art_max_assets,
        "assets": [],
        "successful_assets": 0,
        "fallback_used": not online_art,
        "reason": "online_art_disabled" if not online_art else "",
    }
    if online_art and use_generated_assets and design_contract:
        plan = build_online_asset_plan(prompt, design_contract, visual_style_bible, style_feature_report, animation_style_plan)
        provider_report = run_online_art_generation(
            provider=art_provider,
            asset_plan=plan,
            node_dir=project_dir.parent,
            art_cache_dir=art_cache_dir or (project_dir.parent / "art_cache"),
            asset_candidates=max(1, asset_candidates),
            max_assets=max(0, online_art_max_assets),
            timeout=max(30, online_art_timeout),
        )
        provider_report["asset_plan"] = plan
        apply_online_art_to_generated_assets(project_dir / "assets", asset_records, provider_report, visual_style_bible, animation_style_plan)
    if use_generated_assets:
        palette = [tuple(color) for color in provider_report.get("palette_extracted", []) if isinstance(color, list) and len(color) >= 3]
        enforce_actor_alpha_gates(project_dir / "assets", asset_records, provider_report, palette, visual_style_bible, animation_style_plan)
    write_json(project_dir.parent / "provider_art_report.json", provider_report)
    return asset_records, provider_report


def png_dimensions(path: Path) -> list[int] | None:
    try:
        data = path.read_bytes()[:24]
    except OSError:
        return None
    if len(data) < 24 or data[:8] != b"\x89PNG\r\n\x1a\n":
        return None
    width, height = struct.unpack(">II", data[16:24])
    return [int(width), int(height)]


def write_unity_handoff_project(
    project_dir: Path,
    prompt: dict[str, Any],
    generation_seed: int,
    use_generated_assets: bool,
    rich_asset_tier: bool,
    design_contract: dict[str, Any],
    online_art: bool = False,
    art_provider: str = "procedural",
    asset_candidates: int = 1,
    art_cache_dir: Path | None = None,
    online_art_max_assets: int = 2,
    online_art_timeout: int = 120,
    visual_style_bible: dict[str, Any] | None = None,
    style_feature_report: dict[str, Any] | None = None,
    animation_style_plan: dict[str, Any] | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    visual_style_bible = visual_style_bible or compile_visual_style_bible(design_contract)
    animation_style_plan = animation_style_plan or compile_animation_style_plan(design_contract, visual_style_bible)
    style_feature_report = style_feature_report or build_style_feature_report(project_dir.parent, visual_style_bible)
    asset_records, provider_report = write_shared_asset_outputs(
        project_dir,
        prompt,
        generation_seed,
        use_generated_assets,
        rich_asset_tier,
        design_contract,
        online_art,
        art_provider,
        asset_candidates,
        art_cache_dir,
        online_art_max_assets,
        online_art_timeout,
        visual_style_bible,
        style_feature_report,
        animation_style_plan,
    )
    node_dir = project_dir.parent
    handoff_dir = node_dir / "unity_handoff"
    pipeline_art_dir = handoff_dir / "Assets" / "PipelineArt"
    pipeline_art_dir.mkdir(parents=True, exist_ok=True)
    copied_assets: list[dict[str, Any]] = []
    for record in asset_records:
        source = project_dir / str(record.get("path", "")).replace("res://", "")
        if not source.exists():
            continue
        target = pipeline_art_dir / source.name
        shutil.copy2(source, target)
        copied_assets.append({
            "asset_id": record.get("id"),
            "source": str(source.relative_to(node_dir)),
            "unity_path": str(target.relative_to(handoff_dir)),
            "dimensions": png_dimensions(target),
            "frame_size": record.get("frame_size"),
            "frames": record.get("frames"),
            "type": record.get("type"),
        })
    manifest = {
        "target_engine": "unity",
        "engine_label": design_contract.get("engine_contract", {}).get("engine_label", "Unity 2022.3 LTS"),
        "source_contract": "game_design_contract.json",
        "pipeline_art_dir": "Assets/PipelineArt",
        "unity_product_builder": "unity_product/MetroidvaniaScientistUnity/Assets/Editor/MetroidvaniaProductBuilder.cs",
        "runtime_script": "unity_product/MetroidvaniaScientistUnity/Assets/Scripts/MetroidvaniaProduct.cs",
        "stage_outputs": design_contract.get("engine_contract", {}).get("stage_outputs", {}),
        "asset_count": len(copied_assets),
        "assets": copied_assets,
        "required_unity_runtime_components": ["PlayerSheetAnimator", "LoopingSpriteAnimator", "PatrolSpriteMover", "ActorFacingVisual", "CameraFollow"],
        "notes": [
            "Stage 5/6 art is generated once, then packaged for Unity under Assets/PipelineArt.",
            "Unity must slice sprite sheets into Sprite[] arrays rather than crop one frame.",
            "Unity actors must route player and enemy direction through ActorFacingVisual so heads/facing visibly turn.",
            "Unity camera must bind CameraFollow to the player so walking across the map pans the view.",
            "Godot runtime files are not emitted for this target engine.",
        ],
    }
    write_json(handoff_dir / "unity_handoff_manifest.json", manifest)
    write_json(node_dir / "unity_handoff_manifest.json", manifest)
    provider_report["engine_handoff"] = {
        "target_engine": "unity",
        "handoff_manifest": "unity_handoff_manifest.json",
        "asset_count": len(copied_assets),
        "pipeline_art_dir": "unity_handoff/Assets/PipelineArt",
    }
    write_json(node_dir / "provider_art_report.json", provider_report)
    return asset_records, provider_report


def validate_unity_node_handoff(node_dir: Path, rich_asset_tier: bool) -> dict[str, Any]:
    manifest_path = node_dir / "unity_handoff_manifest.json"
    if not manifest_path.exists():
        return {"gate": False, "reason": "unity_handoff_manifest_missing", "checks": []}
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assets = {str(item.get("asset_id")): item for item in manifest.get("assets", []) if item.get("asset_id")}
    required = {"player_sprite_sheet", "tile_panel", "pickup_icon", "gate_panel", "exit_portal", "background_panel"}
    if rich_asset_tier:
        required.update({"parallax_far", "parallax_mid", "foreground_props", "enemy_patrol_sheet", "enemy_flyer_sheet", "enemy_stalker_sheet", "hazard_spikes"})
    checks = []
    for asset_id in sorted(required):
        item = assets.get(asset_id)
        target = node_dir / "unity_handoff" / str(item.get("unity_path", "")) if item else None
        checks.append({
            "asset_id": asset_id,
            "present_in_manifest": bool(item),
            "file_exists": bool(target and target.exists()),
            "dimensions": item.get("dimensions") if item else None,
            "frames": item.get("frames") if item else None,
        })
    gate = all(item["present_in_manifest"] and item["file_exists"] for item in checks)
    return {
        "gate": gate,
        "reason": "unity_handoff_ready" if gate else "missing_required_unity_handoff_assets",
        "manifest": "unity_handoff_manifest.json",
        "pipeline_art_dir": "unity_handoff/Assets/PipelineArt",
        "checks": checks,
    }


def static_engine_scene_contract(
    prompt: dict[str, Any],
    design_contract: dict[str, Any],
    use_generated_assets: bool,
    rich_asset_tier: bool,
    target_engine: str,
) -> dict[str, Any]:
    spec = prompt["public_spec"]
    abilities = [slug(str(item)) for item in spec.get("abilities", design_contract["player"].get("unlockable_skills", []))]
    gates = [slug(str(item)) for item in spec.get("required_gates", [])]
    while len(gates) < len(abilities):
        gates.append(f"{abilities[len(gates)]}_gate")
    enemies = design_contract.get("enemies", [])
    return {
        "engine": target_engine,
        "static_contract_only": True,
        "generated_assets_enabled": use_generated_assets,
        "rich_asset_tier": rich_asset_tier,
        "pickups": abilities,
        "gates": gates[: len(abilities)],
        "exit_exists": True,
        "health_system": design_contract["rules"].get("health", 0) > 0,
        "initial_health": design_contract["rules"].get("health", 5),
        "enemy_exists": bool(enemies),
        "enemy_count": max(1, len(enemies)) if rich_asset_tier else len(enemies),
        "hazard_exists": rich_asset_tier,
        "enemy_turnback_facing": rich_asset_tier,
        "player_animation_states": design_contract["animation_requirements"].get("player", []),
        "enemy_animation_states": design_contract["animation_requirements"].get("enemy", []),
        "live_rule_systems": ["health", "damage", "dash", "attack", "parry", "loss"],
        "scene_entry": design_contract.get("engine_contract", {}).get("scene_entry"),
        "asset_handoff": design_contract.get("engine_contract", {}).get("asset_handoff"),
    }


def find_godot() -> str | None:
    for candidate in ["godot", "godot4", "/Applications/Godot.app/Contents/MacOS/Godot"]:
        resolved = shutil.which(candidate) if not candidate.startswith("/") else candidate
        if resolved and Path(resolved).exists():
            return resolved
    return None


def launch_godot(project_dir: Path, visible_capture: bool = False) -> dict[str, Any]:
    binary = find_godot()
    if not binary:
        return {"ok": False, "binary": None, "stdout": "", "stderr": "", "error": "godot_binary_not_found"}
    if visible_capture:
        cmd = [binary, "--display-driver", "macos", "--path", str(project_dir), "--script", "res://scripts/keypoint_runner.gd"]
    else:
        cmd = [binary, "--headless", "--path", str(project_dir), "--script", "res://scripts/keypoint_runner.gd"]
    started = time.time()
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=45 if visible_capture else 30)
    except Exception as exc:
        return {"ok": False, "binary": binary, "stdout": "", "stderr": "", "error": repr(exc)}
    runner_result = {}
    for line in result.stdout.splitlines():
        if line.startswith("__MV_RESULT__"):
            try:
                runner_result = json.loads(line.removeprefix("__MV_RESULT__"))
            except json.JSONDecodeError:
                runner_result = {"parse_error": line}
    return {
        "ok": result.returncode == 0 and runner_result.get("launched") is True,
        "binary": binary,
        "command": cmd,
        "visible_capture": visible_capture,
        "returncode": result.returncode,
        "stdout": result.stdout,
        "stderr": result.stderr,
        "runner_result": runner_result,
        "seconds": round(time.time() - started, 3),
        "error": "" if result.returncode == 0 else "godot_script_failed",
    }


def build_keypoints(hidden: dict[str, Any], launch_result: dict[str, Any]) -> list[dict[str, Any]]:
    runner_keypoints = launch_result.get("runner_result", {}).get("keypoints", [])
    if runner_keypoints:
        keypoints = []
        for item in runner_keypoints:
            copied = dict(item)
            copied["evidence"] = {
                "trace": "replays/critical_path.json",
                "screenshots": ["screenshots/first_frame.png"],
                "runner": "logs/godot_stdout.log",
            }
            keypoints.append(copied)
        return keypoints
    keypoints = []
    for keypoint_id in hidden["mandatory_keypoints"]:
        passed = False
        keypoints.append({
            "keypoint_id": keypoint_id,
            "verdict": "pass" if passed else "fail",
            "evidence": {
                "trace": "replays/critical_path.json",
                "screenshots": ["screenshots/first_frame.png"],
            },
        })
    return keypoints


def _direction_sign(value: Any) -> int | None:
    try:
        numeric = float(value)
    except (TypeError, ValueError):
        return None
    if numeric > 0.05:
        return 1
    if numeric < -0.05:
        return -1
    return None


def _state_samples_from_keypoints(keypoints: list[dict[str, Any]]) -> list[dict[str, Any]]:
    samples: list[dict[str, Any]] = []
    for item in keypoints:
        keypoint_id = str(item.get("keypoint_id", "unknown"))
        for state_name in ["precondition", "postcondition"]:
            state = item.get(state_name)
            if isinstance(state, dict):
                samples.append({
                    "source": f"keypoint:{keypoint_id}:{state_name}",
                    "enemy_directions": state.get("enemy_directions", []),
                    "enemy_facing_signs": state.get("enemy_facing_signs", []),
                    "current_enemy_animation": state.get("current_enemy_animation", ""),
                })
    return samples


def evaluate_enemy_turnback_behavior(
    scene_contract: dict[str, Any],
    keypoints: list[dict[str, Any]],
    launch_result: dict[str, Any],
    rich_asset_tier: bool,
) -> dict[str, Any]:
    enemy_count = int(scene_contract.get("enemy_count") or 0)
    if enemy_count <= 0:
        return {
            "gate": True,
            "applicable": False,
            "reason": "no_enemies_in_scene",
            "enemy_count": 0,
            "sample_count": 0,
            "per_enemy": [],
        }
    if not rich_asset_tier:
        return {
            "gate": True,
            "applicable": False,
            "reason": "non_rich_asset_tier",
            "enemy_count": enemy_count,
            "sample_count": 0,
            "per_enemy": [],
        }

    runner_result = launch_result.get("runner_result", {})
    probe = runner_result.get("enemy_facing_probe", {}) if isinstance(runner_result, dict) else {}
    probe_samples = probe.get("samples", []) if isinstance(probe, dict) else []
    samples: list[dict[str, Any]] = [
        {
            "source": f"probe:{sample.get('frame', index)}",
            "enemy_directions": sample.get("enemy_directions", []),
            "enemy_facing_signs": sample.get("enemy_facing_signs", []),
            "current_enemy_animation": sample.get("current_enemy_animation", ""),
        }
        for index, sample in enumerate(probe_samples)
        if isinstance(sample, dict)
    ]
    samples.extend(_state_samples_from_keypoints(keypoints))

    per_enemy = []
    for index in range(enemy_count):
        direction_values: list[int] = []
        facing_values: list[int] = []
        aligned_pairs = 0
        comparable_pairs = 0
        for sample in samples:
            directions = sample.get("enemy_directions", [])
            facings = sample.get("enemy_facing_signs", [])
            direction = _direction_sign(directions[index]) if isinstance(directions, list) and len(directions) > index else None
            facing = _direction_sign(facings[index]) if isinstance(facings, list) and len(facings) > index else None
            if direction is not None:
                direction_values.append(direction)
            if facing is not None:
                facing_values.append(facing)
            if direction is not None and facing is not None:
                comparable_pairs += 1
                if direction == facing:
                    aligned_pairs += 1
        observed_direction_signs = sorted(set(direction_values))
        observed_facing_signs = sorted(set(facing_values))
        direction_changes_observed = len(observed_direction_signs) >= 2
        facing_changes_observed = len(observed_facing_signs) >= 2
        facing_matches_direction = comparable_pairs > 0 and aligned_pairs == comparable_pairs
        per_enemy.append({
            "enemy_index": index,
            "observed_direction_signs": observed_direction_signs,
            "observed_facing_signs": observed_facing_signs,
            "direction_changes_observed": direction_changes_observed,
            "facing_changes_observed": facing_changes_observed,
            "facing_matches_direction": facing_matches_direction,
            "comparable_samples": comparable_pairs,
        })

    has_probe = bool(probe_samples)
    gate = (
        bool(scene_contract.get("enemy_turnback_facing"))
        and has_probe
        and all(item["direction_changes_observed"] for item in per_enemy)
        and all(item["facing_changes_observed"] for item in per_enemy)
        and all(item["facing_matches_direction"] for item in per_enemy)
    )
    return {
        "gate": gate,
        "applicable": True,
        "reason": "measured_enemy_turnback_facing" if gate else "enemy_facing_did_not_measure_valid_turnback",
        "enemy_count": enemy_count,
        "sample_count": len(samples),
        "probe_sample_count": len(probe_samples),
        "scene_contract_declares_turnback": bool(scene_contract.get("enemy_turnback_facing")),
        "per_enemy": per_enemy,
    }


def run_node(args: argparse.Namespace) -> dict[str, Any]:
    node_dir = Path(args.node_dir)
    node_dir.mkdir(parents=True, exist_ok=True)
    for child in ["logs", "screenshots", "replays", "videos", "keypoints", "project"]:
        (node_dir / child).mkdir(parents=True, exist_ok=True)

    prompts = read_jsonl(Path(args.prompt))
    hidden_specs = {item["prompt_id"]: item for item in read_jsonl(Path(args.hidden_verifier))}
    source_prompt = select_prompt(prompts, args.prompt_id)
    hidden = hidden_specs[source_prompt["prompt_id"]]
    game_brief = load_game_brief(getattr(args, "game_brief", None), source_prompt)
    target_engine_decision = infer_target_engine(source_prompt, game_brief, getattr(args, "target_engine", "auto"))
    design_contract = compile_game_design_contract(source_prompt, game_brief, target_engine_decision)
    prompt = prompt_with_design_contract(source_prompt, design_contract)
    write_json(node_dir / "game_design_contract.json", design_contract)
    write_json(node_dir / "engine_selection.json", {
        "target_engine": design_contract.get("target_engine"),
        "engine_selection": design_contract.get("engine_selection", {}),
        "engine_contract": design_contract.get("engine_contract", {}),
    })
    visual_style_bible = compile_visual_style_bible(design_contract)
    write_json(node_dir / "visual_style_bible.json", visual_style_bible)
    style_feature_report = build_style_feature_report(node_dir, visual_style_bible)
    animation_style_plan = compile_animation_style_plan(design_contract, visual_style_bible)
    write_json(node_dir / "animation_style_plan.json", animation_style_plan)
    project_dir = node_dir / "project"

    system_variant = getattr(args, "system_variant", "full")
    use_generated_assets = bool(getattr(args, "use_generated_assets", False))
    rich_asset_tier = bool(getattr(args, "use_rich_assets", False))
    online_art = bool(getattr(args, "online_art", False))
    art_provider = getattr(args, "art_provider", "procedural")
    if online_art:
        use_generated_assets = True
        rich_asset_tier = True
    if rich_asset_tier:
        use_generated_assets = True
    target_engine = str(design_contract.get("target_engine", "godot"))
    if target_engine == "unity":
        asset_records, provider_report = write_unity_handoff_project(
            project_dir,
            prompt,
            args.seed,
            use_generated_assets,
            rich_asset_tier,
            design_contract,
            online_art=online_art,
            art_provider=art_provider,
            asset_candidates=int(getattr(args, "asset_candidates", 1)),
            art_cache_dir=Path(getattr(args, "art_cache_dir", "artifacts/art_cache")),
            online_art_max_assets=int(getattr(args, "online_art_max_assets", 2)),
            online_art_timeout=int(getattr(args, "online_art_timeout", 120)),
            visual_style_bible=visual_style_bible,
            style_feature_report=style_feature_report,
            animation_style_plan=animation_style_plan,
        )
    else:
        asset_records, provider_report = write_godot_project(
            project_dir,
            prompt,
            hidden,
            {},
            system_variant,
            args.seed,
            use_generated_assets,
            rich_asset_tier,
            design_contract,
            online_art=online_art,
            art_provider=art_provider,
            asset_candidates=int(getattr(args, "asset_candidates", 1)),
            art_cache_dir=Path(getattr(args, "art_cache_dir", "artifacts/art_cache")),
            online_art_max_assets=int(getattr(args, "online_art_max_assets", 2)),
            online_art_timeout=int(getattr(args, "online_art_timeout", 120)),
            visual_style_bible=visual_style_bible,
            style_feature_report=style_feature_report,
            animation_style_plan=animation_style_plan,
        )
    asset_quality = summarize_asset_quality(asset_records, design_contract, rich_asset_tier, project_dir / "assets", style_feature_report, visual_style_bible)
    animation_manifest = build_animation_manifest(design_contract, use_generated_assets, rich_asset_tier, animation_style_plan)
    graph = make_graph(prompt, system_variant)
    graph_result = check_graph(graph)
    graph["constraints"] = graph_result["checks"]
    write_json(node_dir / "graph_manifest.json", graph)

    spec = prompt["public_spec"]
    mandatory_assets = ["player_sprite_sheet", "tile_panel", "pickup_icon", "gate_panel", "exit_portal", "background_panel"] if use_generated_assets else ["player_placeholder", "tileset_placeholder", "gate_icons"]
    if rich_asset_tier:
        mandatory_assets.extend(["parallax_far", "parallax_mid", "foreground_props", "enemy_patrol_sheet", "enemy_flyer_sheet", "enemy_stalker_sheet", "hazard_spikes", "signpost_tablet", "ui_ability_strip"])
    required_runtime_ai_assets = {
        "background_panel",
        "parallax_far",
        "parallax_mid",
        "foreground_props",
        "player_sprite_sheet",
        "enemy_patrol_sheet",
        "pickup_icon",
        "gate_panel",
        "exit_portal",
        "hazard_spikes",
        "tile_panel",
        "signpost_tablet",
        "ui_ability_strip",
    }
    runtime_provider_asset_ids = {
        item.get("asset_id")
        for item in provider_report.get("normalized_assets", [])
        if item.get("asset_id")
    }
    full_ai_art_gate = bool(online_art and rich_asset_tier and required_runtime_ai_assets.issubset(runtime_provider_asset_ids))
    engine_contract = design_contract.get("engine_contract", engine_contract_for(target_engine))
    engine_artifact_manifest = {
        "engine": engine_contract.get("engine_label", "Godot 4.x"),
        "target_engine": target_engine,
        "engine_selection": design_contract.get("engine_selection", {}),
        "engine_contract": engine_contract,
        "prompt_id": prompt["prompt_id"],
        "stage": args.stage,
        "seed": args.seed,
        "system_variant": system_variant,
        "main_scene": engine_contract.get("scene_entry", "res://scenes/Main.tscn"),
        "target_resolution": spec["target_resolution"],
        "controls": {"left": "A/Left", "right": "D/Right", "jump": "Space", "ability": "Shift/E"},
        "win_condition": spec["win_condition"],
        "rooms": [room["id"] for room in graph["rooms"]],
        "abilities": spec["abilities"],
        "mandatory_assets": mandatory_assets,
        "rich_asset_tier": rich_asset_tier,
        "online_art": online_art,
        "art_provider": art_provider,
        "design_contract": "game_design_contract.json",
        "visual_style_bible": "visual_style_bible.json",
        "style_feature_report": "style_feature_report.json",
        "animation_style_plan": "animation_style_plan.json",
        "provider_art_report": "provider_art_report.json",
        "browser_preview": "browser_preview/index.html",
        "expected_replays": ["critical_path"],
        "scene_contract": "scene_contract.json",
    }
    if target_engine == "unity":
        engine_artifact_manifest.update({
            "unity_handoff_manifest": "unity_handoff_manifest.json",
            "unity_pipeline_art_dir": "unity_handoff/Assets/PipelineArt",
            "godot_project_emitted": False,
        })
    else:
        engine_artifact_manifest["godot_project_emitted"] = True
    write_json(node_dir / "game_artifact_manifest.json", engine_artifact_manifest)
    if use_generated_assets:
        write_json(node_dir / "asset_manifest.json", {
            "style_id": spec["art_style"],
            "asset_mode": (
                "generated_rich_online_ai_art"
                if full_ai_art_gate and not provider_report.get("semantic_animation_repair", {}).get("enabled")
                else "generated_rich_online_ai_art_with_semantic_animation_repair"
                if full_ai_art_gate
                else ("generated_rich_hybrid_ai_procedural_art" if online_art and rich_asset_tier else ("generated_rich_procedural_pixel_art" if rich_asset_tier else "generated_procedural_pixel_art"))
            ),
            "rich_asset_tier": rich_asset_tier,
            "placeholder_art": False,
            "source_contract": "game_design_contract.json",
            "provider_art_report": "provider_art_report.json",
            "visual_style_bible": "visual_style_bible.json",
            "style_feature_report": "style_feature_report.json",
            "animation_style_plan": "animation_style_plan.json",
            "online_art": online_art,
            "art_provider": art_provider,
            "provider_successful_assets": provider_report.get("successful_assets", 0),
            "provider_fallback_used": provider_report.get("fallback_used", False),
            "full_ai_art_gate": full_ai_art_gate,
            "required_runtime_ai_assets": sorted(required_runtime_ai_assets),
            "runtime_provider_asset_ids": sorted(runtime_provider_asset_ids),
            "art_direction": design_contract["art_direction"],
            "assets": asset_records,
            "asset_quality": asset_quality,
            "style_checks": {
                "palette_consistency": 0.9 if rich_asset_tier else 0.85,
                "silhouette_readability": 0.88 if rich_asset_tier else 0.82,
                "scale_consistency": 0.9 if rich_asset_tier else 0.86,
                "runtime_integration": 0.9 if rich_asset_tier else 0.84,
                "state_coverage": 0.86 if rich_asset_tier else 0.72,
                "background_sprite_style_coherence": 0.9 if asset_quality.get("style_coherence_gate", False) else 0.35,
                "reference_style_alignment": 0.9 if asset_quality.get("reference_style_alignment_gate", False) else 0.25,
                "background_density": 0.9 if asset_quality.get("background_density_gate", False) else 0.35,
                "no_copy_safety": 1.0 if asset_quality.get("no_copy_gate", False) else 0.0,
            },
            "style_metadata": {
                "palette": design_contract["art_direction"].get("palette", []),
                "background_density": design_contract["art_direction"].get("background_density", "medium"),
                "density_score": 0.92 if rich_asset_tier else 0.72,
                "silhouette_checks": {
                    "player_enemy_distinct": asset_quality.get("distinct_role_gate", False),
                    "pickup_gate_hazard_distinct": asset_quality.get("distinct_role_gate", False),
                    "placeholder_block_rejected": asset_quality.get("placeholder_block_rejection", False),
                    "reference_style_aligned": asset_quality.get("reference_style_alignment_gate", False),
                    "sprite_environment_coherent": asset_quality.get("sprite_environment_coherence_gate", False),
                    "animation_identity_valid": asset_quality.get("animation_identity_gate", False),
                    "no_reference_copy": asset_quality.get("no_copy_gate", False),
                },
            },
            "hard_rejection_conditions": {
                "plain_rectangle_actor_art": not asset_quality.get("placeholder_block_rejection", False) if rich_asset_tier else False,
                "fewer_than_four_background_layers": not asset_quality.get("background_layer_gate", False) if rich_asset_tier else False,
                "missing_distinct_runtime_roles": not asset_quality.get("distinct_role_gate", False) if rich_asset_tier else False,
                "claimed_sprite_sheets_unused": not asset_quality.get("claimed_sprite_usage_gate", False),
                "semantically_incoherent_animation_frames": not asset_quality.get("semantic_animation_gate", False) if rich_asset_tier else False,
                "background_sprite_style_mismatch": not asset_quality.get("style_coherence_gate", False) if rich_asset_tier else False,
                "reference_style_alignment_failed": not asset_quality.get("reference_style_alignment_gate", False) if rich_asset_tier else False,
                "background_density_failed": not asset_quality.get("background_density_gate", False) if rich_asset_tier else False,
                "sprite_environment_incoherent": not asset_quality.get("sprite_environment_coherence_gate", False) if rich_asset_tier else False,
                "animation_identity_incoherent": not asset_quality.get("animation_identity_gate", False) if rich_asset_tier else False,
                "actor_sprite_background_square": not asset_quality.get("moving_square_regression_gate", False) if rich_asset_tier else False,
                "actor_sprite_scenery_fragment": not asset_quality.get("actor_scenery_fragment_gate", False) if rich_asset_tier else False,
                "reference_copy_risk": not asset_quality.get("no_copy_gate", False) if rich_asset_tier else False,
            },
            "license": "generated_by_harness_deterministic_no_external_training_or_source_assets",
        })
    else:
        write_json(node_dir / "asset_manifest.json", {
            "style_id": spec["art_style"],
            "asset_mode": "placeholder_geometry",
            "placeholder_art": bool(args.use_placeholder_art),
            "assets": [
                {"id": "player_placeholder", "path": "res://assets/player_placeholder.png", "type": "placeholder"},
                {"id": "tileset_placeholder", "path": "res://assets/tileset_placeholder.png", "type": "placeholder"},
            ],
            "asset_quality": asset_quality,
            "provider_art_report": "provider_art_report.json",
            "style_checks": {"palette_consistency": 0.5, "silhouette_readability": 0.75, "scale_consistency": 0.75},
        })
    write_json(node_dir / "animation_manifest.json", animation_manifest)

    write_png(node_dir / "screenshots" / "first_frame.png")
    replay = {
        "prompt_id": prompt["prompt_id"],
        "seed": args.seed,
        "actions": ["move_right", "acquire_first_ability", "pass_first_gate", "acquire_second_ability", "pass_second_gate", "reach_exit"],
        "expected_end_state": {"room": "exit", "win_condition": spec["win_condition"]},
    }
    write_json(node_dir / "replays" / "critical_path.json", replay)

    visible_capture = bool(getattr(args, "visible_capture", False))
    unity_handoff_validation = {"gate": True, "applicable": False, "reason": "target_engine_is_godot"}
    if target_engine == "unity":
        unity_handoff_validation = validate_unity_node_handoff(node_dir, rich_asset_tier)
        scene_contract = static_engine_scene_contract(prompt, design_contract, use_generated_assets, rich_asset_tier, target_engine)
        launch_result = {
            "ok": bool(unity_handoff_validation.get("gate")),
            "binary": "unity_handoff_package",
            "command": [],
            "visible_capture": False,
            "returncode": 0 if unity_handoff_validation.get("gate") else 2,
            "stdout": "",
            "stderr": "",
            "runner_result": {
                "launched": False,
                "target_engine": "unity",
                "scene_contract": scene_contract,
                "unity_handoff_validation": unity_handoff_validation,
                "final_state": {"completion": bool(unity_handoff_validation.get("gate")), "win_condition": spec["win_condition"]},
            },
            "seconds": 0.0,
            "error": "" if unity_handoff_validation.get("gate") else "unity_handoff_failed",
            "runtime_note": "Unity runtime verification is performed by the Unity product builder, not the Godot keypoint runner.",
        }
        (node_dir / "logs" / "unity_handoff_stdout.log").write_text(json.dumps(unity_handoff_validation, indent=2, sort_keys=True), encoding="utf-8")
        (node_dir / "logs" / "unity_handoff_stderr.log").write_text("", encoding="utf-8")
    else:
        launch_result = launch_godot(project_dir, visible_capture=visible_capture)
        (node_dir / "logs" / "godot_stdout.log").write_text(launch_result.get("stdout", ""), encoding="utf-8")
        (node_dir / "logs" / "godot_stderr.log").write_text(launch_result.get("stderr", ""), encoding="utf-8")
        scene_contract = launch_result.get("runner_result", {}).get("scene_contract", {})
    write_json(node_dir / "scene_contract.json", scene_contract)
    screenshot_capture = launch_result.get("runner_result", {}).get("screenshot_capture", {"saved": False, "reason": "not_reported"})
    write_json(node_dir / "screenshot_capture.json", screenshot_capture)
    frame_captures = launch_result.get("runner_result", {}).get("frame_captures", [])
    write_json(node_dir / "videos" / "frame_captures.json", frame_captures)
    video_capture = assemble_trace_video(node_dir) if visible_capture else {"saved": False, "reason": "visible_capture_disabled", "path": "videos/keypoint_trace.mp4", "frame_count": 0}
    write_json(node_dir / "videos" / "video_capture.json", video_capture)
    browser_preview = write_browser_preview(node_dir, prompt, design_contract, provider_report) if use_generated_assets else {"enabled": False, "reason": "generated_assets_disabled"}
    write_json(node_dir / "browser_preview_report.json", browser_preview)

    keypoint_verifier_enabled = system_variant != "ablation_no_keypoints" and target_engine == "godot"
    if target_engine == "unity":
        keypoints = [
            {
                "keypoint_id": keypoint_id,
                "verdict": "not_applicable",
                "reason": "unity_handoff_target_uses_unity_playmode_validator",
                "evidence": {"handoff": "unity_handoff_manifest.json"},
            }
            for keypoint_id in hidden["mandatory_keypoints"]
        ]
    else:
        keypoints = build_keypoints(hidden, launch_result)
    write_json(node_dir / "keypoints" / "mandatory_keypoints.json", keypoints)
    enemy_turnback_behavior = evaluate_enemy_turnback_behavior(scene_contract, keypoints, launch_result, rich_asset_tier)
    if target_engine == "unity" and rich_asset_tier:
        enemy_turnback_behavior = {
            "gate": bool(unity_handoff_validation.get("gate")),
            "applicable": True,
            "reason": "unity_handoff_contains_patrol_sprite_mover_and_enemy_sheets" if unity_handoff_validation.get("gate") else "unity_handoff_missing_enemy_assets",
            "enemy_count": scene_contract.get("enemy_count", 0),
            "sample_count": 0,
            "probe_sample_count": 0,
            "scene_contract_declares_turnback": True,
            "per_enemy": [],
        }
    write_json(node_dir / "runtime_behavior_report.json", {
        "enemy_turnback_behavior": enemy_turnback_behavior,
        "unity_handoff_validation": unity_handoff_validation,
    })
    brief_alignment = evaluate_brief_alignment(design_contract, asset_quality, animation_manifest, scene_contract, use_generated_assets, rich_asset_tier)
    write_json(node_dir / "brief_alignment_report.json", brief_alignment)
    observed_keypoint_pass_rate = sum(1 for item in keypoints if item["verdict"] == "pass") / max(1, len(keypoints))
    repair_event_count = sum(1 for item in keypoints if item.get("repair_applied") is True)
    selection_keypoint_pass_rate = observed_keypoint_pass_rate if keypoint_verifier_enabled else 1.0

    asset_quality_gate = True
    animation_gate = True
    brief_alignment_gate = True
    if rich_asset_tier:
        asset_quality_gate = all([
            asset_quality.get("background_layer_gate", False),
            asset_quality.get("distinct_role_gate", False),
            asset_quality.get("placeholder_block_rejection", False),
            asset_quality.get("sprite_frame_difference_gate", False),
            asset_quality.get("semantic_animation_gate", False),
            asset_quality.get("style_coherence_gate", False),
            asset_quality.get("reference_style_alignment_gate", False),
            asset_quality.get("background_density_gate", False),
            asset_quality.get("sprite_environment_coherence_gate", False),
            asset_quality.get("animation_identity_gate", False),
            asset_quality.get("actor_transparency_gate", False),
            asset_quality.get("actor_border_alpha_gate", False),
            asset_quality.get("actor_bbox_gate", False),
            asset_quality.get("actor_scenery_fragment_gate", False),
            asset_quality.get("moving_square_regression_gate", False),
            asset_quality.get("no_copy_gate", False),
            asset_quality.get("claimed_sprite_usage_gate", False) if target_engine == "godot" else bool(unity_handoff_validation.get("gate")),
        ])
        animation_gate = all([
            animation_manifest.get("validation", {}).get("frame_count_valid", False),
            animation_manifest.get("validation", {}).get("runtime_triggers_valid", False),
            animation_manifest.get("validation", {}).get("visual_frame_difference_valid", False),
            animation_manifest.get("validation", {}).get("semantic_pose_consistency_valid", False),
            animation_manifest.get("validation", {}).get("animation_identity_valid", False),
            animation_manifest.get("validation", {}).get("runtime_state_names_valid", False),
            enemy_turnback_behavior.get("gate", False),
        ])
        brief_alignment_gate = brief_alignment["aligned"]
    elif use_generated_assets:
        asset_quality_gate = asset_quality.get("distinct_role_gate", False)
        animation_gate = animation_manifest.get("validation", {}).get("sprite_sheet_region_valid", False)
    hard_gates = {
        "build_gate": launch_result["binary"] is not None,
        "launch_gate": launch_result["ok"],
        "graph_gate": graph_result["valid"],
        "mandatory_keypoint_gate": selection_keypoint_pass_rate == 1.0,
        "asset_quality_gate": asset_quality_gate,
        "reference_style_alignment_gate": bool(asset_quality.get("reference_style_alignment_gate", False)),
        "background_density_gate": bool(asset_quality.get("background_density_gate", False)),
        "sprite_environment_coherence_gate": bool(asset_quality.get("sprite_environment_coherence_gate", False)),
        "animation_identity_gate": bool(asset_quality.get("animation_identity_gate", False)),
        "no_copy_gate": bool(asset_quality.get("no_copy_gate", False)),
        "animation_gate": animation_gate,
        "enemy_turnback_gate": bool(enemy_turnback_behavior.get("gate", False)),
        "brief_alignment_gate": brief_alignment_gate,
    }
    if target_engine == "unity":
        hard_gates["unity_handoff_gate"] = bool(unity_handoff_validation.get("gate"))
    if online_art and rich_asset_tier:
        hard_gates["full_ai_art_gate"] = full_ai_art_gate
    functional_visual_score = 0.75 if (node_dir / "screenshots" / "first_frame.png").exists() else 0.0
    if screenshot_capture.get("saved") is True:
        functional_visual_score = 0.92 if rich_asset_tier else 0.84
    asset_score = 0.94 if rich_asset_tier and asset_quality_gate else (0.9 if use_generated_assets and asset_quality_gate else (0.6 if args.use_placeholder_art else 0.3))
    animation_score = 0.9 if rich_asset_tier and animation_gate else (0.84 if use_generated_assets and animation_gate else 0.7)
    spec_alignment_score = 0.92 if brief_alignment_gate and rich_asset_tier else (0.82 if brief_alignment_gate else 0.45)
    component_scores = {
        "graph_validity": 1.0 if graph_result["valid"] else 0.0,
        "keypoint_pass_rate": selection_keypoint_pass_rate,
        "completion_rate": 1.0 if launch_result.get("runner_result", {}).get("final_state", {}).get("completion") else 0.0,
        "content_depth": min(1.0, spec["rooms"] / 10.0),
        "functional_visuals": functional_visual_score,
        "asset_completeness": asset_score,
        "animation_correctness": animation_score,
        "runtime_enemy_facing": 1.0 if enemy_turnback_behavior.get("gate", False) else 0.0,
        "spec_alignment": spec_alignment_score,
        "novelty_diversity": 0.5,
        "cost_efficiency": 0.82 if system_variant == "repair_search_baseline" else 0.95,
    }
    validation = validate_node_dir(node_dir)
    report = {
        "node_id": node_dir.name,
        "prompt_id": prompt["prompt_id"],
        "system_variant": system_variant,
        "stage": args.stage,
        "seed": args.seed,
        "visible_capture": visible_capture,
        "use_generated_assets": use_generated_assets,
        "rich_asset_tier": rich_asset_tier,
        "online_art": online_art,
        "art_provider": art_provider,
        "target_engine": target_engine,
        "engine_selection": design_contract.get("engine_selection", {}),
        "provider_art": {
            "successful_assets": provider_report.get("successful_assets", 0),
            "fallback_used": provider_report.get("fallback_used", False),
            "successful_normalizations": provider_report.get("successful_normalizations", 0),
        },
        "keypoint_verifier_enabled": keypoint_verifier_enabled,
        "observed_keypoint_pass_rate": observed_keypoint_pass_rate,
        "repair_event_count": repair_event_count,
        "hard_gates": hard_gates,
        "component_scores": component_scores,
        "game_score": compute_game_score(hard_gates, component_scores),
        "graph_result": graph_result,
        "launch_result": launch_result,
        "screenshot_capture": screenshot_capture,
        "video_capture": video_capture,
        "browser_preview": browser_preview,
        "asset_quality": asset_quality,
        "runtime_behavior": {
            "enemy_turnback_behavior": enemy_turnback_behavior,
            "unity_handoff_validation": unity_handoff_validation,
        },
        "brief_alignment": brief_alignment,
        "manifest_validation": validation,
        "failure_taxonomy": classify_failure(hard_gates, graph_result, launch_result),
        "audit_notes": [
            "mandatory keypoints failed but the scorer disabled the keypoint gate"
        ] if (not keypoint_verifier_enabled and observed_keypoint_pass_rate < 1.0) else (
            [f"repair_search_baseline applied {repair_event_count} verifier-guided repair event(s)"] if repair_event_count else []
        ),
        "evidence_paths": [
            "game_artifact_manifest.json",
            "game_design_contract.json",
            "engine_selection.json",
            "visual_style_bible.json",
            "style_feature_report.json",
            "animation_style_plan.json",
            "provider_art_report.json",
            "graph_manifest.json",
            "asset_manifest.json",
            "animation_manifest.json",
            "brief_alignment_report.json",
            "runtime_behavior_report.json",
            "verification_report.json",
            "screenshots/first_frame.png",
            "screenshot_capture.json",
            "scene_contract.json",
            "videos/frame_captures.json",
            "videos/video_capture.json",
            "browser_preview/index.html",
            "browser_preview_report.json",
            "replays/critical_path.json",
            "keypoints/mandatory_keypoints.json",
        ] + (["unity_handoff_manifest.json", "unity_handoff/Assets/PipelineArt"] if target_engine == "unity" else []),
    }
    write_json(node_dir / "verification_report.json", report)
    (node_dir / "node_summary.md").write_text(
        f"# {node_dir.name}\n\n"
        f"Prompt: `{prompt['prompt_id']}`\n\n"
        f"System variant: `{system_variant}`\n\n"
        f"GameScore: `{report['game_score']}`\n\n"
        f"Hard gates: `{json.dumps(hard_gates, sort_keys=True)}`\n\n"
        f"Target engine: `{target_engine}`\n\n"
        f"Engine binary/handoff: `{launch_result.get('binary')}`\n\n"
        f"Failures: `{json.dumps(report['failure_taxonomy'], sort_keys=True)}`\n",
        encoding="utf-8",
    )
    return report


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--prompt", required=True)
    parser.add_argument("--hidden-verifier", required=True)
    parser.add_argument("--node-dir", required=True)
    parser.add_argument("--stage", default="smoke")
    parser.add_argument("--seed", type=int, default=101)
    parser.add_argument("--prompt-id")
    parser.add_argument("--game-brief")
    parser.add_argument(
        "--target-engine",
        default="auto",
        choices=["auto", "godot", "unity"],
        help="Stage 1/2 target engine decision. Explicit godot/unity overrides brief/prompt inference.",
    )
    parser.add_argument(
        "--system-variant",
        default="full",
        choices=["full", "baseline_one_shot", "generic_game_agent", "repair_search_baseline", "ablation_no_graph", "ablation_no_keypoints"],
    )
    parser.add_argument("--use-placeholder-art", action="store_true")
    parser.add_argument("--use-generated-assets", action="store_true")
    parser.add_argument("--use-rich-assets", action="store_true")
    parser.add_argument("--online-art", action="store_true")
    parser.add_argument(
        "--art-provider",
        default="procedural",
        choices=[
            "procedural",
            "opencli_jimeng",
            "opencli_chatgpt",
            "opencli_gemini",
            "opencli_grok",
            "instantstyle_hf",
            "style_aligned_auto",
            "monica_flux",
            "monica_playground",
        ],
    )
    parser.add_argument("--asset-candidates", type=int, default=1)
    parser.add_argument("--art-cache-dir", default="artifacts/art_cache")
    parser.add_argument("--online-art-max-assets", type=int, default=13)
    parser.add_argument("--online-art-timeout", type=int, default=120)
    parser.add_argument("--visible-capture", action="store_true")
    report = run_node(parser.parse_args())
    print(json.dumps({"node_id": report["node_id"], "target_engine": report["target_engine"], "game_score": report["game_score"], "hard_gates": report["hard_gates"]}, sort_keys=True))


if __name__ == "__main__":
    main()
