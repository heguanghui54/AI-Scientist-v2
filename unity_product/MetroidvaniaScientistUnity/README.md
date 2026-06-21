# Metroidvania Scientist Unity Slice

This Unity project is the product branch for the Metroidvania Scientist paper package.
It is designed to run on the Ubuntu host `ubuntu-heshi` under:

```text
/data/software-old-297g/GameEngines/UnityProjects/MetroidvaniaScientistUnity
```

## Product Contents

- A playable 2D Metroidvania microgame with keyboard movement, jump, dash, ability pickups, gates, hazards, HUD text, restart flow, and win state.
- Generated pixel-art sprite assets for player, pickups, gates, hazards, tiles, exit, and background.
- Unity-native artifact contracts: progression graph, scene contract, critical-path trace, validation report, product manifest, screenshot, and optional Linux build report.

## Unity Entry Points

The Editor builder lives in:

```text
Assets/Editor/MetroidvaniaProductBuilder.cs
```

Useful methods:

- `MetroidvaniaProductBuilder.BuildScene`
- `MetroidvaniaProductBuilder.RunCriticalPathPlayModeTest`
- `MetroidvaniaProductBuilder.RenderProductScreenshot`
- `MetroidvaniaProductBuilder.BuildLinuxPlayer`
- `MetroidvaniaProductBuilder.BuildLinuxProceduralRuntimePlayer`

The main runtime code lives in:

```text
Assets/Scripts/MetroidvaniaProduct.cs
```

## Pipeline Art Bridge

Stage 5/6 PNG outputs can be copied into:

```text
Assets/PipelineArt/
```

`MetroidvaniaProductBuilder.BuildScene` now treats these files as a Unity-specific handoff package. It slices horizontal sprite sheets into `Sprite[]` frames, imports layered backgrounds, uses multiple tile variants, and wires runtime animation components:

- `PlayerSheetAnimator`
- `LoopingSpriteAnimator`
- `PatrolSpriteMover`

If a file is missing or unreadable, the previous Unity procedural sprite fallback is still used.

The main pipeline can target this branch directly with:

```bash
python3 harness/run_game_node.py \
  --prompt prompts/smoke_prompts.jsonl \
  --hidden-verifier prompts/hidden_verifier_specs.jsonl \
  --node-dir artifacts/example_unity_handoff_node \
  --prompt-id smoke_mv_001_haunted_library \
  --target-engine unity \
  --use-generated-assets \
  --use-rich-assets
```

That command writes a node-local Unity handoff package at:

```text
unity_handoff/Assets/PipelineArt/
```

The procedural standalone release path is also in `MetroidvaniaProduct.cs`. It uses `ProceduralRuntimeProductBootstrap` to generate the product objects at runtime from a minimal scene, avoiding the serialized-scene `level0` failure observed in the original product-scene standalone builds.

## Artifact Root

The remote artifact root is:

```text
/data/software-old-297g/GameEngines/UnityProjects/MetroidvaniaScientistUnity/Artifacts
```

Local copies should be stored under:

```text
artifacts/unity_product/
```
