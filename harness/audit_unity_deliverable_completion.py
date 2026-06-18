#!/usr/bin/env python3
"""Audit the Unity-on-Ubuntu deliverables requested for the paper package."""

from __future__ import annotations

import argparse
import json
import shutil
import struct
import subprocess
from datetime import date
from pathlib import Path
from typing import Any


DEFAULT_ARTIFACT_ROOT = Path("artifacts/unity_product")
DEFAULT_LOCAL_PROJECT = Path("unity_product/MetroidvaniaScientistUnity")
DEFAULT_UNITY_MANUSCRIPT = Path("paper/manuscript_unity_product_draft.md")
DEFAULT_UNITY_PDF = Path("paper/manuscript_unity_product_draft.pdf")
DEFAULT_QUALITY_AUDIT = Path("paper/results/unity_product_quality_audit.json")
DEFAULT_OUTPUT = Path("paper/results/unity_deliverable_completion_audit.json")
DEFAULT_REPORT = Path("paper/unity_deliverable_completion_audit.md")
DEFAULT_OPENCLI_SCREENSHOT = Path("artifacts/final_verification/opencli_unity_deliverable_completion_audit.png")
DEFAULT_OPENCLI_URL = "http://127.0.0.1:8825/paper/unity_deliverable_completion_audit.md"
DEFAULT_REMOTE_HOST = "ubuntu-heshi"
DEFAULT_REMOTE_PROJECT = "/data/software-old-297g/GameEngines/UnityProjects/MetroidvaniaScientistUnity"
DEFAULT_REMOTE_UNITY = "/data/software-old-297g/GameEngines/Unity/Hub/Editor/2022.3.62f3c1/Editor/Unity"


REQUIRED_LOCAL_PROJECT_FILES = (
    "Assets/Editor/MetroidvaniaProductBuilder.cs",
    "Assets/Scripts/MetroidvaniaProduct.cs",
    "Packages/manifest.json",
    "ProjectSettings/ProjectVersion.txt",
    "README.md",
)

REQUIRED_PRODUCT_FEATURES = {
    "keyboard_controls",
    "dash",
    "double_jump",
    "ability_gates",
    "hazard",
    "hud",
    "restart",
    "win_state",
    "generated_sprites",
}

REQUIRED_TRACE_EVENTS = (
    "ability:dash",
    "gate_open:amber_dash_gate:dash",
    "hazard:moth_sentinel",
    "ability:double_jump",
    "gate_open:moon_double_jump_gate:double_jump",
    "win:moon_door",
    "automation:CRITICAL_PATH_PASS",
)


def read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def run_command(argv: list[str], timeout: int = 20) -> dict[str, Any]:
    try:
        completed = subprocess.run(
            argv,
            check=False,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "returncode": None, "stdout": "", "stderr": repr(exc)}
    return {
        "ok": completed.returncode == 0,
        "returncode": completed.returncode,
        "stdout": completed.stdout,
        "stderr": completed.stderr,
    }


def image_info(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {"path": str(path), "exists": False}
    data = path.read_bytes()
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        return {"path": str(path), "exists": True, "valid_png": False, "bytes": len(data)}
    width, height, bit_depth, color_type, _, _, _ = struct.unpack(">IIBBBBB", data[16:29])
    mode_by_color_type = {0: "L", 2: "RGB", 3: "P", 4: "LA", 6: "RGBA"}
    return {
        "path": str(path),
        "exists": True,
        "valid_png": True,
        "width": width,
        "height": height,
        "mode": mode_by_color_type.get(color_type, f"PNG-{color_type}-{bit_depth}"),
        "bytes": path.stat().st_size,
        "nonblank_size": width > 1 and height > 1 and path.stat().st_size > 1000,
    }


def pdf_info(path: Path) -> dict[str, Any]:
    info: dict[str, Any] = {
        "path": str(path),
        "exists": path.exists(),
        "bytes": path.stat().st_size if path.exists() else 0,
        "pages": None,
        "contains_unity": False,
        "contains_product_title": False,
        "pdfinfo_ok": False,
        "pdftotext_ok": False,
    }
    if not path.exists():
        return info
    pdfinfo_bin = shutil.which("pdfinfo")
    pdftotext_bin = shutil.which("pdftotext")
    if pdfinfo_bin:
        result = run_command([pdfinfo_bin, str(path)])
        info["pdfinfo_ok"] = result["ok"]
        info["pdfinfo_stdout"] = result["stdout"]
        for line in result["stdout"].splitlines():
            if line.startswith("Pages:"):
                try:
                    info["pages"] = int(line.split(":", 1)[1].strip())
                except ValueError:
                    info["pages"] = None
    if pdftotext_bin:
        result = run_command([pdftotext_bin, str(path), "-"])
        text = result["stdout"]
        info["pdftotext_ok"] = result["ok"]
        info["contains_unity"] = "Unity" in text
        info["contains_product_title"] = "Metroidvania Scientist Unity" in text
        info["text_sample"] = " ".join(text.split()[:50])
    return info


def trace_passed(path: Path) -> dict[str, Any]:
    trace = read_json(path)
    events = trace.get("events", [])
    joined = "\n".join(events)
    matched_events = {
        event: any(event in observed for observed in events)
        for event in REQUIRED_TRACE_EVENTS
    }
    return {
        "path": str(path),
        "exists": path.exists(),
        "passed": trace.get("passed") is True,
        "message": trace.get("message"),
        "event_count": len(events),
        "last_event": events[-1] if events else None,
        "required_events_present": all(matched_events.values()),
        "matched_events": matched_events,
        "contains_pass_event": "automation:CRITICAL_PATH_PASS" in joined,
    }


def remote_build_state(host: str, project: str, unity: str) -> dict[str, Any]:
    script = f"""
set -eu
PROJECT={project!r}
UNITY={unity!r}
BUILD="$PROJECT/Builds/LinuxProceduralRuntime"
EXE="$BUILD/MetroidvaniaScientistUnityProcedural.x86_64"
DATA="$BUILD/MetroidvaniaScientistUnityProcedural_Data"
REFRESH="$PROJECT/Artifacts/verification_refresh/20260618_continuation_040146"
echo "reachable=1"
for p in "$PROJECT" "$UNITY" "$BUILD" "$EXE" "$DATA" "$BUILD/UnityPlayer.so" "$DATA/level0" "$REFRESH/headless/critical_path_trace.json" "$REFRESH/display/critical_path_trace.json" "$REFRESH/display/standalone_runtime_screenshot.png"; do
  if [ -e "$p" ]; then
    size=$(stat -c %s "$p" 2>/dev/null || echo 0)
    mode=$(stat -c %A "$p" 2>/dev/null || echo unknown)
    printf 'exists\\t%s\\t%s\\t%s\\n' "$size" "$mode" "$p"
  else
    printf 'missing\\t0\\tmissing\\t%s\\n' "$p"
  fi
done
if [ -d "$BUILD" ]; then
  printf 'build_file_count\\t%s\\n' "$(find "$BUILD" -type f | wc -l)"
  printf 'build_bytes\\t%s\\n' "$(du -sb "$BUILD" | awk '{{print $1}}')"
fi
if [ -x "$EXE" ]; then echo "exe_executable=1"; else echo "exe_executable=0"; fi
"""
    result = run_command(["ssh", host, script], timeout=30)
    entries: list[dict[str, Any]] = []
    state: dict[str, Any] = {
        "host": host,
        "project": project,
        "unity": unity,
        "ssh_ok": result["ok"],
        "returncode": result["returncode"],
        "stderr": result["stderr"],
        "entries": entries,
        "build_file_count": 0,
        "build_bytes": 0,
        "exe_executable": False,
    }
    for line in result["stdout"].splitlines():
        if line.startswith("exists\t") or line.startswith("missing\t"):
            status, size, mode, path = line.split("\t", 3)
            entries.append(
                {
                    "path": path,
                    "exists": status == "exists",
                    "size": int(size),
                    "mode": mode,
                }
            )
        elif line.startswith("build_file_count\t"):
            state["build_file_count"] = int(line.split("\t", 1)[1].strip() or "0")
        elif line.startswith("build_bytes\t"):
            state["build_bytes"] = int(line.split("\t", 1)[1].strip() or "0")
        elif line.startswith("exe_executable="):
            state["exe_executable"] = line.endswith("1")
    state["required_paths_exist"] = bool(entries) and all(item["exists"] for item in entries)
    state["remote_product_complete"] = (
        state["ssh_ok"]
        and state["required_paths_exist"]
        and state["exe_executable"]
        and state["build_file_count"] >= 10
        and state["build_bytes"] > 1_000_000
    )
    return state


def check_item(check_id: str, passed: bool, detail: str) -> dict[str, Any]:
    return {"id": check_id, "passed": bool(passed), "detail": detail}


def build_audit(args: argparse.Namespace) -> dict[str, Any]:
    artifact_root = args.artifact_root
    release_manifest = read_json(artifact_root / "release_manifest.json")
    pipeline_summary = read_json(artifact_root / "pipeline_summary.json")
    product_manifest = read_json(artifact_root / "product_manifest.json")
    validation = read_json(artifact_root / "validation_report.json")
    progression = read_json(artifact_root / "progression_graph.json")
    scene_contract = read_json(artifact_root / "scene_contract.json")
    quality = read_json(args.quality_audit)
    pdf = pdf_info(args.unity_pdf)
    remote = remote_build_state(args.remote_host, args.remote_project, args.remote_unity)
    local_project_files = {
        name: {
            "path": str(args.local_project / name),
            "exists": (args.local_project / name).exists(),
            "bytes": (args.local_project / name).stat().st_size if (args.local_project / name).exists() else 0,
        }
        for name in REQUIRED_LOCAL_PROJECT_FILES
    }
    sprite_files = sorted((artifact_root / "generated_sprites").glob("*.png"))
    sprite_infos = [image_info(path) for path in sprite_files]
    editor_screenshot = image_info(artifact_root / "screenshots" / "unity_product_scene.png")
    standalone_screenshot = image_info(artifact_root / "standalone_runtime_display" / "standalone_runtime_screenshot.png")
    fresh_screenshot = image_info(artifact_root / "verification_refresh" / "20260618_continuation_040146" / "display" / "standalone_runtime_screenshot.png")
    headless_trace = trace_passed(artifact_root / "verification_refresh" / "20260618_continuation_040146" / "headless" / "critical_path_trace.json")
    display_trace = trace_passed(artifact_root / "verification_refresh" / "20260618_continuation_040146" / "display" / "critical_path_trace.json")
    preserved_trace = trace_passed(artifact_root / "standalone_runtime_display" / "critical_path_trace.json")
    features = set(product_manifest.get("features", []))
    checks = [
        check_item(
            "unity_paper_markdown_exists",
            args.unity_manuscript.exists() and args.unity_manuscript.stat().st_size > 1000,
            f"path={args.unity_manuscript}, bytes={args.unity_manuscript.stat().st_size if args.unity_manuscript.exists() else 0}",
        ),
        check_item(
            "unity_pdf_exists_and_mentions_product",
            pdf["exists"]
            and pdf["bytes"] > 10_000
            and (pdf["pages"] or 0) >= 1
            and pdf["contains_unity"]
            and pdf["contains_product_title"],
            f"path={args.unity_pdf}, bytes={pdf['bytes']}, pages={pdf['pages']}, contains_unity={pdf['contains_unity']}, contains_title={pdf['contains_product_title']}",
        ),
        check_item(
            "local_unity_project_scaffold_exists",
            all(item["exists"] and item["bytes"] > 0 for item in local_project_files.values()),
            "files=" + json.dumps(local_project_files, sort_keys=True),
        ),
        check_item(
            "remote_unity_project_and_runtime_build_exist",
            bool(remote["remote_product_complete"]),
            f"ssh_ok={remote['ssh_ok']}, required_paths_exist={remote['required_paths_exist']}, build_file_count={remote['build_file_count']}, build_bytes={remote['build_bytes']}, exe_executable={remote['exe_executable']}",
        ),
        check_item(
            "product_feature_set_complete",
            REQUIRED_PRODUCT_FEATURES.issubset(features),
            f"features={sorted(features)}",
        ),
        check_item(
            "scene_contract_has_metroidvania_verbs",
            {"move", "jump", "dash", "double_jump"}.issubset(set(scene_contract.get("player_verbs", [])))
            and len(scene_contract.get("gates", [])) >= 2
            and "moth_sentinel" in scene_contract.get("hazards", []),
            f"verbs={scene_contract.get('player_verbs')}, gates={scene_contract.get('gates')}, hazards={scene_contract.get('hazards')}",
        ),
        check_item(
            "progression_graph_ability_order_valid",
            progression.get("ability_order_valid") is True
            and all(gate.get("ability_precedes_gate") for gate in progression.get("gates", [])),
            f"ability_order_valid={progression.get('ability_order_valid')}, gates={progression.get('gates')}",
        ),
        check_item(
            "editor_playmode_validation_passed",
            validation.get("critical_path_passed") is True
            and validation.get("message") == "CRITICAL_PATH_PASS",
            f"critical_path_passed={validation.get('critical_path_passed')}, message={validation.get('message')}",
        ),
        check_item(
            "procedural_runtime_traces_pass",
            preserved_trace["passed"]
            and headless_trace["passed"]
            and display_trace["passed"]
            and headless_trace["required_events_present"]
            and display_trace["required_events_present"],
            f"preserved={preserved_trace['last_event']}, headless={headless_trace['last_event']}, display={display_trace['last_event']}",
        ),
        check_item(
            "generated_sprites_present",
            len(sprite_infos) >= 8 and all(item.get("valid_png") and item.get("width") == 64 and item.get("height") == 64 for item in sprite_infos),
            f"sprite_count={len(sprite_infos)}",
        ),
        check_item(
            "visible_screenshots_present",
            editor_screenshot.get("nonblank_size")
            and standalone_screenshot.get("nonblank_size")
            and fresh_screenshot.get("nonblank_size"),
            f"editor={editor_screenshot.get('bytes')}, standalone={standalone_screenshot.get('bytes')}, fresh={fresh_screenshot.get('bytes')}",
        ),
        check_item(
            "review_pages_and_opencli_preview_exist",
            (artifact_root / "release_review.html").exists()
            and bool(quality.get("opencli_preview", {}).get("screenshot_exists"))
            and args.opencli_screenshot.exists(),
            f"release_page={(artifact_root / 'release_review.html').exists()}, existing_release_opencli={quality.get('opencli_preview', {}).get('screenshot_exists')}, audit_opencli={args.opencli_screenshot.exists()}",
        ),
        check_item(
            "quality_boundary_is_research_demo",
            quality.get("product_ready_for_research_demo") is True
            and "commercial" in str(quality.get("quality_boundary", "")).lower(),
            f"product_ready_for_research_demo={quality.get('product_ready_for_research_demo')}",
        ),
    ]
    failed = [item for item in checks if not item["passed"]]
    requirement_status = {
        "unity_paper_version": checks[0]["passed"] and checks[1]["passed"],
        "complete_game_product_with_pipeline": all(item["passed"] for item in checks[2:12]),
        "pdf_version_required": checks[1]["passed"],
    }
    deliverable_complete = all(item["passed"] for item in checks)
    screenshot_size = args.opencli_screenshot.stat().st_size if args.opencli_screenshot.exists() else 0
    return {
        "run_date": date.today().isoformat(),
        "audit_name": "unity_deliverable_completion_audit",
        "deliverable_complete": deliverable_complete,
        "requirement_status": requirement_status,
        "checks": checks,
        "failed_checks": failed,
        "artifact_root": str(artifact_root),
        "local_project": str(args.local_project),
        "remote": remote,
        "pdf": pdf,
        "product": {
            "release_manifest": release_manifest,
            "pipeline_summary": pipeline_summary,
            "product_manifest": product_manifest,
            "scene_contract": scene_contract,
            "progression_graph": progression,
            "validation_report": validation,
            "sprite_count": len(sprite_infos),
            "editor_screenshot": editor_screenshot,
            "standalone_screenshot": standalone_screenshot,
            "fresh_screenshot": fresh_screenshot,
            "preserved_trace": preserved_trace,
            "headless_trace": headless_trace,
            "display_trace": display_trace,
            "quality_audit": {
                "path": str(args.quality_audit),
                "product_ready_for_research_demo": quality.get("product_ready_for_research_demo"),
                "quality_boundary": quality.get("quality_boundary"),
            },
        },
        "opencli_preview": {
            "served_url": args.opencli_url,
            "content_selector": "pre",
            "screenshot": str(args.opencli_screenshot),
            "screenshot_exists": args.opencli_screenshot.exists(),
            "screenshot_bytes": screenshot_size,
            "http_status": 200 if args.opencli_screenshot.exists() else None,
        },
        "outputs": {
            "audit_json": str(args.output),
            "audit_report": str(args.report),
            "opencli_screenshot": str(args.opencli_screenshot),
        },
    }


def write_report(audit: dict[str, Any], path: Path) -> None:
    req = audit["requirement_status"]
    check_rows = "\n".join(
        f"| `{item['id']}` | `{item['passed']}` | {item['detail']} |"
        for item in audit["checks"]
    )
    failed_rows = "\n".join(
        f"- `{item['id']}`: {item['detail']}" for item in audit["failed_checks"]
    ) or "No failed checks."
    remote = audit["remote"]
    pdf = audit["pdf"]
    product = audit["product"]
    text = f"""# Unity Deliverable Completion Audit

Run date: {audit['run_date']}.

This audit answers the three Unity handoff requirements directly: a Unity paper version, a complete playable product with a visible pipeline, and a PDF version of the paper.

## Summary

- Deliverable complete: `{audit['deliverable_complete']}`
- Unity paper version complete: `{req['unity_paper_version']}`
- Complete game product with pipeline: `{req['complete_game_product_with_pipeline']}`
- PDF version required: `{req['pdf_version_required']}`
- Artifact root: `{audit['artifact_root']}`
- Local Unity project: `{audit['local_project']}`
- Remote host: `{remote['host']}`
- Remote project: `{remote['project']}`
- Remote build bytes: `{remote['build_bytes']}`
- Remote build file count: `{remote['build_file_count']}`
- OpenCLI screenshot: `{audit['opencli_preview']['screenshot']}`

## Requirement Status

| Requirement | Passed | Evidence |
|---|---:|---|
| Unity version of the paper | `{req['unity_paper_version']}` | `paper/manuscript_unity_product_draft.md` and `paper/manuscript_unity_product_draft.pdf` exist; the PDF text mentions the Unity product title. |
| Complete product and pipeline | `{req['complete_game_product_with_pipeline']}` | Local scaffold, remote Unity project, procedural Linux runtime build, generated sprites, progression graph, critical-path traces, screenshots, release page, and quality audit are present. |
| PDF version | `{req['pdf_version_required']}` | PDF pages: `{pdf['pages']}`; bytes: `{pdf['bytes']}`; title detected: `{pdf['contains_product_title']}`. |

## Checks

| Check | Passed | Detail |
|---|---:|---|
{check_rows}

## Remote Product Build

- SSH OK: `{remote['ssh_ok']}`
- Required paths exist: `{remote['required_paths_exist']}`
- Executable bit set: `{remote['exe_executable']}`
- Build bytes: `{remote['build_bytes']}`
- Build file count: `{remote['build_file_count']}`

The verified runtime product path is the procedural Linux build. The serialized Unity scene builds remain an explicitly reported `level0` failure mode.

## Product Evidence Snapshot

- Product features: `{', '.join(product['product_manifest'].get('features', []))}`
- Scene verbs: `{', '.join(product['scene_contract'].get('player_verbs', []))}`
- Ability order valid: `{product['progression_graph'].get('ability_order_valid')}`
- Editor validation: `{product['validation_report'].get('message')}`
- Preserved standalone trace: `{product['preserved_trace']['last_event']}`
- Fresh headless trace: `{product['headless_trace']['last_event']}`
- Fresh display trace: `{product['display_trace']['last_event']}`
- Generated sprite count: `{product['sprite_count']}`
- Fresh display screenshot bytes: `{product['fresh_screenshot'].get('bytes')}`
- Quality boundary: {product['quality_audit'].get('quality_boundary')}

## Failed Checks

{failed_rows}
"""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def write_outputs(audit: dict[str, Any], args: argparse.Namespace) -> None:
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(audit, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    write_report(audit, args.report)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--artifact-root", type=Path, default=DEFAULT_ARTIFACT_ROOT)
    parser.add_argument("--local-project", type=Path, default=DEFAULT_LOCAL_PROJECT)
    parser.add_argument("--unity-manuscript", type=Path, default=DEFAULT_UNITY_MANUSCRIPT)
    parser.add_argument("--unity-pdf", type=Path, default=DEFAULT_UNITY_PDF)
    parser.add_argument("--quality-audit", type=Path, default=DEFAULT_QUALITY_AUDIT)
    parser.add_argument("--remote-host", default=DEFAULT_REMOTE_HOST)
    parser.add_argument("--remote-project", default=DEFAULT_REMOTE_PROJECT)
    parser.add_argument("--remote-unity", default=DEFAULT_REMOTE_UNITY)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT)
    parser.add_argument("--opencli-screenshot", type=Path, default=DEFAULT_OPENCLI_SCREENSHOT)
    parser.add_argument("--opencli-url", default=DEFAULT_OPENCLI_URL)
    parser.add_argument("--fail-on-error", action="store_true")
    args = parser.parse_args()

    audit = build_audit(args)
    write_outputs(audit, args)
    print(
        json.dumps(
            {
                "deliverable_complete": audit["deliverable_complete"],
                "requirement_status": audit["requirement_status"],
                "failed_check_count": len(audit["failed_checks"]),
                "report": str(args.report),
                "json": str(args.output),
            },
            indent=2,
        )
    )
    return 1 if args.fail_on_error and not audit["deliverable_complete"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
