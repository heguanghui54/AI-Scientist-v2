# AI Game Pipeline Snapshot, 2026-06-19

This branch snapshots the current metroidvania game-generation pipeline developed in the `cp4106` worktree.

## Included

- `harness/`: runnable game-node harness, scoring, manifest validation, benchmark runners, and report builders.
- `prompts/`: smoke prompts, hidden verifier specs, sample game briefs, and the Animal Well-inspired brief.
- `configs/`: smoke, rich-asset, visible-playtest, baseline, and pilot comparison configs.

Generated artifacts, paper drafts, Unity output, external repos, and Python caches are intentionally excluded.

## Current Stage 5/6 Behavior

- Compiles a `visual_style_bible.json` before art generation.
- Extracts reference-style features into `style_feature_report.json` when a reference-inspired brief is used.
- Uses the style bible in online-art prompts for backgrounds, sprites, gameplay objects, and shared style boards.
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
```

## Verification Summary

- Old prompt compatibility: `game_score = 0.9102`, all hard gates passed.
- Animal Well-inspired online-art run: `game_score = 0.9512`, all hard gates passed.
- Online art: `13/13` provider assets succeeded, no fallback.
- Style metrics for the generated Animal Well-inspired run:
  - dark pixel ratio: `0.9187`
  - accent pixel ratio: `0.1063`
  - edge density: `0.0789`
  - nearest reference average-hash distance: `16`
- A forced flat-background negative probe failed the expected style/density gates.
