from __future__ import annotations

from pathlib import Path
from typing import Any


REQUIRED_NODE_FILES = [
    "game_artifact_manifest.json",
    "game_design_contract.json",
    "provider_art_report.json",
    "graph_manifest.json",
    "asset_manifest.json",
    "animation_manifest.json",
    "brief_alignment_report.json",
]


def validate_node_dir(node_dir: Path, include_report: bool = False) -> dict[str, Any]:
    required = list(REQUIRED_NODE_FILES)
    if include_report:
        required.append("verification_report.json")
    missing = [name for name in required if not (node_dir / name).exists()]
    evidence_missing = []
    for rel in [
        "screenshots/first_frame.png",
        "screenshot_capture.json",
        "scene_contract.json",
        "videos/frame_captures.json",
        "videos/video_capture.json",
        "replays/critical_path.json",
        "keypoints/mandatory_keypoints.json",
    ]:
        if not (node_dir / rel).exists():
            evidence_missing.append(rel)
    return {
        "valid": not missing and not evidence_missing,
        "missing_files": missing,
        "missing_evidence": evidence_missing,
    }
