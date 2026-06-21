# AI Game Pipeline Snapshot, 2026-06-19

This branch snapshots the current metroidvania game-generation pipeline developed in the `cp4106` worktree.

## Included

- `harness/`: runnable game-node harness, scoring, manifest validation, benchmark runners, and report builders.
- `prompts/`: smoke prompts, hidden verifier specs, sample game briefs, and the Animal Well-inspired brief.
- `configs/`: smoke, rich-asset, visible-playtest, baseline, and pilot comparison configs.

Generated run artifacts, paper drafts, external repos, and Python caches are intentionally excluded. The lightweight Unity product template and Stage 5/6 handoff code are included so the style-aligned product path can be rebuilt.

## Stage 1/2 Engine Targeting

- Stage 1 accepts an optional engine decision through `game_brief.json`, for example `locked.target_engine: "unity"` or `locked.target_engine: "godot"`.
- The CLI also accepts `--target-engine auto|godot|unity`; explicit CLI values are locked and override brief/prompt inference.
- Stage 2 writes `engine_selection.json` and embeds `target_engine`, `engine_selection`, and `engine_contract` in `game_design_contract.json`.
- `auto` currently defaults to Godot for fast 2D node generation and verifier replay unless the prompt/brief strongly indicates Unity/product/C# constraints.
- Later stages branch by target:
  - `godot`: writes a normal Godot project, `project.godot`, GDScript runtime, and Godot keypoint runner.
  - `unity`: writes a Unity handoff package at `unity_handoff/Assets/PipelineArt`, plus `unity_handoff_manifest.json`, and does not emit a Godot project.

## Current Stage 5/6 Behavior

- Compiles a `visual_style_bible.json` before art generation.
- Extracts reference-style features into `style_feature_report.json` when a reference-inspired brief is used.
- Uses the style bible in online-art prompts for backgrounds, sprites, gameplay objects, and shared style boards.
- Supports `--art-provider instantstyle_hf` for reference-conditioned actor sprite sheets via the Hugging Face Space `InstantX/InstantStyle`.
- Supports `--art-provider style_aligned_auto`, which tries InstantStyle first for player/enemy sprite sheets and then falls back to Monica/OpenCLI providers when the HF Space is unavailable, quota-limited, or the asset is non-actor art.
- Compiles `animation_style_plan.json` before sprite-sheet repair/generation.
- Verifies reference-style alignment, background density, sprite/environment coherence, animation identity, enemy turnback, and no-copy safety.

## Verified Commands

```bash
python3 -m py_compile harness/run_game_node.py harness/score_report.py

python3 harness/run_game_node.py \
  --prompt prompts/smoke_prompts.jsonl \
  --hidden-verifier prompts/hidden_verifier_specs.jsonl \
  --node-dir artifacts/style_bible_pipeline_check_oldprompt \
  --stage style_bible_check_oldprompt \
  --seed 554 \
  --prompt-id smoke_mv_001_haunted_library \
  --use-generated-assets \
  --use-rich-assets

python3 harness/run_game_node.py \
  --prompt prompts/smoke_prompts.jsonl \
  --hidden-verifier prompts/hidden_verifier_specs.jsonl \
  --node-dir artifacts/full_ai_art_pipeline_20260619_stylebible \
  --stage full_ai_art_pipeline_stylebible \
  --seed 552 \
  --prompt-id smoke_mv_003_sky_ruins \
  --game-brief prompts/animal_well_inspired_brief.json \
  --use-generated-assets \
  --use-rich-assets \
  --online-art \
  --art-provider monica_flux \
  --online-art-max-assets 13 \
  --asset-candidates 1 \
  --online-art-timeout 180 \
  --visible-capture

python3 harness/run_game_node.py \
  --prompt prompts/smoke_prompts.jsonl \
  --hidden-verifier prompts/hidden_verifier_specs.jsonl \
  --node-dir artifacts/style_aligned_auto_pipeline_20260620 \
  --stage style_aligned_auto_pipeline \
  --seed 557 \
  --prompt-id smoke_mv_003_sky_ruins \
  --game-brief prompts/animal_well_inspired_brief.json \
  --use-generated-assets \
  --use-rich-assets \
  --online-art \
  --art-provider style_aligned_auto \
  --online-art-max-assets 13 \
  --asset-candidates 1 \
  --online-art-timeout 180 \
  --visible-capture

python3 harness/run_game_node.py \
  --prompt prompts/smoke_prompts.jsonl \
  --hidden-verifier prompts/hidden_verifier_specs.jsonl \
  --node-dir /tmp/mvs_engine_branch_unity \
  --stage engine_branch_smoke \
  --seed 303 \
  --prompt-id smoke_mv_001_haunted_library \
  --target-engine unity \
  --use-generated-assets \
  --use-rich-assets
```

## Verification Summary

- Old prompt compatibility: `game_score = 0.9102`, all hard gates passed.
- Animal Well-inspired online-art run: `game_score = 0.9512`, all hard gates passed.
- Online art: `13/13` provider assets succeeded, no fallback.
- Style-aligned auto run: `game_score = 0.9512`, all hard gates passed.
- Style-aligned auto provider sequence: `InstantX/InstantStyle` for reference-conditioned actor sheets, then `monica_flux` fallback for non-actor assets or quota-limited actor calls.
- InstantStyle probe: generated direct runtime sprite sheets with `player_sheet.png = 1024x32` (`32` frames) and `enemy_patrol_sheet.png = 640x32` (`20` frames), both marked `direct_reference_conditioned_runtime_sheet`.
- Unity branch smoke: `--target-engine unity` writes `unity_handoff_manifest.json`, emits no `project.godot`, and validates a Unity handoff containing 16 pipeline-art files including player, three enemy sheets, tile variants, parallax layers, and foreground props.
- Style metrics for the generated Animal Well-inspired run:
  - dark pixel ratio: `0.9187`
  - accent pixel ratio: `0.1063`
  - edge density: `0.0789`
  - nearest reference average-hash distance: `16`
- A forced flat-background negative probe failed the expected style/density gates.
