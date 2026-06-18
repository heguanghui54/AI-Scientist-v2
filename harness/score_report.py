from __future__ import annotations

from typing import Any


WEIGHTS = {
    "graph_validity": 0.16,
    "keypoint_pass_rate": 0.16,
    "completion_rate": 0.14,
    "content_depth": 0.12,
    "functional_visuals": 0.10,
    "asset_completeness": 0.10,
    "animation_correctness": 0.08,
    "spec_alignment": 0.06,
    "novelty_diversity": 0.04,
    "cost_efficiency": 0.04,
}


def compute_game_score(hard_gates: dict[str, bool], component_scores: dict[str, float]) -> float:
    required = ["build_gate", "launch_gate", "graph_gate", "mandatory_keypoint_gate"]
    required.extend(key for key in ["asset_quality_gate", "animation_gate", "brief_alignment_gate"] if key in hard_gates)
    gate = all(hard_gates.get(key, False) for key in required)
    if not gate:
        return 0.0
    return round(sum(WEIGHTS[name] * component_scores.get(name, 0.0) for name in WEIGHTS), 4)


def classify_failure(hard_gates: dict[str, bool], graph_result: dict[str, Any], launch_result: dict[str, Any]) -> list[dict[str, str]]:
    failures: list[dict[str, str]] = []
    if not hard_gates.get("build_gate", False):
        failures.append({"class": "build/import", "reason": launch_result.get("error", "project did not build")})
    if not hard_gates.get("launch_gate", False):
        failures.append({"class": "launch/runtime", "reason": launch_result.get("error", "project did not launch")})
    if not hard_gates.get("graph_gate", False):
        failures.append({"class": "graph", "reason": "; ".join(graph_result.get("missing_required_rooms", [])) or "graph constraints failed"})
    if not hard_gates.get("mandatory_keypoint_gate", False):
        failures.append({"class": "ability gating", "reason": "one or more mandatory keypoints failed"})
    if "asset_quality_gate" in hard_gates and not hard_gates.get("asset_quality_gate", False):
        failures.append({"class": "asset quality", "reason": "rich asset/background quality checks failed"})
    if "reference_style_alignment_gate" in hard_gates and not hard_gates.get("reference_style_alignment_gate", False):
        failures.append({"class": "asset quality", "reason": "generated art did not match compiled reference style features"})
    if "background_density_gate" in hard_gates and not hard_gates.get("background_density_gate", False):
        failures.append({"class": "asset quality", "reason": "background lacks required density/detail for the visual style bible"})
    if "sprite_environment_coherence_gate" in hard_gates and not hard_gates.get("sprite_environment_coherence_gate", False):
        failures.append({"class": "asset quality", "reason": "sprites do not visually cohere with the environment style"})
    if "enemy_turnback_gate" in hard_gates and not hard_gates.get("enemy_turnback_gate", False):
        failures.append({"class": "animation", "reason": "enemy patrol sprites did not visibly face both directions during runtime probe"})
    if "animation_identity_gate" in hard_gates and not hard_gates.get("animation_identity_gate", False):
        failures.append({"class": "animation", "reason": "animation frames do not preserve actor/object identity"})
    if "no_copy_gate" in hard_gates and not hard_gates.get("no_copy_gate", False):
        failures.append({"class": "asset safety", "reason": "generated art is too similar to protected reference imagery"})
    if "animation_gate" in hard_gates and not hard_gates.get("animation_gate", False):
        failures.append({"class": "animation", "reason": "required animation states, frame counts, or runtime triggers failed"})
    if "brief_alignment_gate" in hard_gates and not hard_gates.get("brief_alignment_gate", False):
        failures.append({"class": "spec alignment", "reason": "generated game did not satisfy the compiled user brief contract"})
    return failures
