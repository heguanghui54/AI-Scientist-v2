#!/usr/bin/env python3
"""Audit whether the manuscript respects current evidence boundaries.

This is a manuscript-level guardrail. It does not decide whether the underlying
paper is complete; it checks whether the current draft overclaims evidence that
other gates say is still missing.
"""

from __future__ import annotations

import argparse
import json
import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any


DEFAULT_MANUSCRIPT = Path("paper/manuscript_results_draft.md")
DEFAULT_HUMAN_GATE = Path("artifacts/human_label_completion_gate/completion_gate.json")
DEFAULT_AGENT_GATE = Path("artifacts/external_baselines/gamecraft_generated_agent_completion_gate/completion_gate.json")
DEFAULT_ANONYMOUS_SCAN = Path("paper/results/anonymous_submission_leakage_scan.json")
DEFAULT_UNITY_AUDIT = Path("paper/results/unity_product_quality_audit.json")
DEFAULT_OUTPUT = Path("paper/results/manuscript_claim_boundary_audit.json")
DEFAULT_REPORT = Path("paper/manuscript_claim_boundary_audit.md")
DEFAULT_OPENCLI_SCREENSHOT = Path("artifacts/final_verification/opencli_manuscript_claim_boundary_audit.png")
DEFAULT_OPENCLI_URL = "http://127.0.0.1:8824/paper/manuscript_claim_boundary_audit.md"


LIMITATION_TERMS = (
    "not",
    "no ",
    "missing",
    "not yet",
    "future",
    "proxy",
    "blocked",
    "blocker",
    "must not",
    "does not",
    "do not",
    "without",
    "remaining",
    "still",
    "readiness",
    "preflight",
    "collection-ready",
    "zero completed",
    "0 valid",
    "out of scope",
    "not counted",
    "not interpreted",
    "not used",
    "not evidence",
    "not a claim",
    "should not be interpreted",
)

EXTERNAL_REFERENCE_TERMS = (
    "related work",
    "prior",
    "precedent",
    "cited systems",
    "literature",
    "webgamebench",
    "gui-agent",
    "gamegen-verifier",
    "opengame",
    "gamecraft-bench",
    "mage",
    "autoue",
)


@dataclass(frozen=True)
class PatternRule:
    rule_id: str
    severity: str
    pattern: str
    message: str


HUMAN_OVERCLAIM_RULES = (
    PatternRule(
        "human_completed_labels_claim",
        "error",
        r"\bcompleted\s+(?:independent\s+)?(?:human|rater).*labels?\b|\b(?:human|rater)\s+labels?\s+(?:were\s+)?(?:collected|completed)\b",
        "The human-label completion gate is closed, so completed human-label claims require an explicit missing/not-yet caveat.",
    ),
    PatternRule(
        "human_agreement_claim",
        "error",
        r"\b(?:verifier[- ]human|human|rater)\s+(?:agreement|precision|recall|f1|preference|false[- ]pass)\b",
        "Verifier-human agreement or preference metrics are not claimable until independent labels are complete.",
    ),
    PatternRule(
        "human_calibrated_claim",
        "warning",
        r"\bhuman[- ]calibrated\b|\bindependent\s+(?:human|rater)\s+calibration\b",
        "Human-calibrated language should be limited to prior work or clearly marked as future/missing.",
    ),
)

AGENT_OVERCLAIM_RULES = (
    PatternRule(
        "mature_external_agent_claim",
        "error",
        r"\bmature\s+external(?:[- ]agent)?\s+(?:generated[- ]agent\s+)?baseline",
        "A mature external generated-agent baseline is not claimable while the generated-agent completion gate is closed.",
    ),
    PatternRule(
        "credential_backed_agent_claim",
        "error",
        r"\bcredential[- ]backed\b|\bprovider\s+credentials?\s+(?:present|available|configured)\b",
        "Credential-backed external-agent claims require the generated-agent completion gate to pass.",
    ),
    PatternRule(
        "gamecraft_generated_agent_claim",
        "error",
        r"\bGameCraft\b.*\bgenerated[- ]agent\b|\bgenerated[- ]agent\b.*\bGameCraft\b",
        "GameCraft generated-agent evidence must be described as readiness/preflight unless the completion gate passes.",
    ),
    PatternRule(
        "external_outperformance_claim",
        "error",
        r"\boutperform(?:s|ed|ing)?\b.*\b(?:GameCraft|OpenGame|Mage|AutoUE|GameDevBench|WebGameBench|GAVEL|ScriptDoctor)\b|\b(?:GameCraft|OpenGame|Mage|AutoUE|GameDevBench|WebGameBench|GAVEL|ScriptDoctor)\b.*\boutperform(?:s|ed|ing)?\b",
        "The current results must not claim outperformance over unreproduced external systems.",
    ),
)

SUBMISSION_OVERCLAIM_RULES = (
    PatternRule(
        "submission_ready_claim",
        "error",
        r"\bsubmission[- ]ready\b|\bsubmitted\b|\baccepted\b|\bcamera[- ]ready\b",
        "Submission status claims require an explicit not-yet/blocker caveat in the current draft.",
    ),
)

TOOLUNIVERSE_RULES = (
    PatternRule(
        "tooluniverse_baseline_claim",
        "warning",
        r"\bToolUniverse\b.*\b(?:baseline|generated[- ]game|game[- ]generation|result|run)\b",
        "ToolUniverse should be framed as tool-orchestration motivation, not as a generated-game baseline result.",
    ),
)


def read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def read_lines(path: Path) -> list[str]:
    if not path.exists():
        return []
    return path.read_text(encoding="utf-8", errors="ignore").splitlines()


def lower_window(lines: list[str], index: int, radius: int = 1) -> str:
    start = max(0, index - radius)
    end = min(len(lines), index + radius + 1)
    return " ".join(lines[start:end]).lower()


def has_any(text: str, terms: tuple[str, ...]) -> bool:
    return any(term in text for term in terms)


def is_limited(lines: list[str], index: int) -> bool:
    return has_any(lower_window(lines, index), LIMITATION_TERMS)


def is_external_reference(lines: list[str], index: int) -> bool:
    return has_any(lower_window(lines, index, radius=2), EXTERNAL_REFERENCE_TERMS)


def section_name(lines: list[str], index: int) -> str:
    for cursor in range(index, -1, -1):
        line = lines[cursor].strip()
        if line.startswith("#"):
            return line.lstrip("#").strip()
    return ""


def add_violation(
    violations: list[dict[str, Any]],
    rule: PatternRule,
    line_number: int,
    line: str,
    *,
    downgraded: bool = False,
) -> None:
    severity = "warning" if downgraded and rule.severity == "error" else rule.severity
    violations.append(
        {
            "rule_id": rule.rule_id,
            "severity": severity,
            "line": line_number,
            "section": "",
            "excerpt": line.strip(),
            "message": rule.message,
            "downgraded": downgraded,
        }
    )


def scan_rules(
    lines: list[str],
    rules: tuple[PatternRule, ...],
    *,
    active: bool,
    allow_external_references: bool = False,
) -> list[dict[str, Any]]:
    violations: list[dict[str, Any]] = []
    if not active:
        return violations
    for index, line in enumerate(lines):
        for rule in rules:
            if not re.search(rule.pattern, line, flags=re.IGNORECASE):
                continue
            if is_limited(lines, index):
                continue
            external = allow_external_references and is_external_reference(lines, index)
            add_violation(violations, rule, index + 1, line, downgraded=external)
    for violation in violations:
        violation["section"] = section_name(lines, violation["line"] - 1)
    return violations


def check_caveat(caveat_id: str, passed: bool, detail: str) -> dict[str, Any]:
    return {"id": caveat_id, "passed": bool(passed), "detail": detail}


def build_audit(args: argparse.Namespace) -> dict[str, Any]:
    lines = read_lines(args.manuscript)
    text = "\n".join(lines)
    text_lower = text.lower()
    human_gate = read_json(args.human_gate)
    agent_gate = read_json(args.agent_gate)
    anonymous_scan = read_json(args.anonymous_scan)
    unity_audit = read_json(args.unity_audit)

    human_claim_allowed = bool(human_gate.get("paper_claim_allowed"))
    agent_claim_allowed = bool(agent_gate.get("paper_claim_allowed"))
    anonymous_clean = bool(anonymous_scan.get("submission_clean"))
    unity_research_demo_ready = bool(unity_audit.get("product_ready_for_research_demo"))

    violations: list[dict[str, Any]] = []
    violations.extend(
        scan_rules(
            lines,
            HUMAN_OVERCLAIM_RULES,
            active=not human_claim_allowed,
            allow_external_references=True,
        )
    )
    violations.extend(
        scan_rules(
            lines,
            AGENT_OVERCLAIM_RULES,
            active=not agent_claim_allowed,
            allow_external_references=True,
        )
    )
    violations.extend(scan_rules(lines, SUBMISSION_OVERCLAIM_RULES, active=True))
    violations.extend(scan_rules(lines, TOOLUNIVERSE_RULES, active=True, allow_external_references=True))

    required_caveats = [
        check_caveat(
            "human_label_missing_boundary",
            "human labels are still missing" in text_lower
            or "independent rater labels are not yet collected" in text_lower
            or "completed independent rater labels are not yet collected" in text_lower,
            "The manuscript should explicitly say completed independent human/rater labels are still missing.",
        ),
        check_caveat(
            "human_f1_is_calibration_not_primary_score",
            "f1 is useful" in text_lower and "not the primary score" in text_lower,
            "The manuscript should separate verifier-human F1 from the primary generated-game metric.",
        ),
        check_caveat(
            "generated_agent_credential_boundary",
            "provider credential" in text_lower
            and ("missing" in text_lower or "credential-gated" in text_lower or "no remote openai" in text_lower),
            "The manuscript should say the external generated-agent run is credential-gated.",
        ),
        check_caveat(
            "external_systems_not_outperformed",
            "not be interpreted as outperforming" in text_lower
            or "not interpreted as outperforming" in text_lower,
            "The manuscript should explicitly avoid external-system outperformance claims.",
        ),
        check_caveat(
            "unity_quality_boundary",
            (not unity_research_demo_ready)
            or ("research-demo" in text_lower and "commercial" in text_lower and "not evidence" in text_lower),
            "The Unity branch should be framed as research-demo/product-pipeline evidence, not commercial polish.",
        ),
        check_caveat(
            "source_refresh_boundary",
            "final day-of-submission" in text_lower
            or "day-of-submission citation/source refresh" in text_lower
            or "final source refresh" in text_lower,
            "The manuscript should retain a day-of-submission source-refresh blocker.",
        ),
        check_caveat(
            "submission_not_ready_boundary",
            "still not submission-ready" in text_lower or "paper is still not submission-ready" in text_lower,
            "The manuscript should state that it is not submission-ready yet.",
        ),
        check_caveat(
            "anonymous_shell_clean_if_reported",
            (not anonymous_clean)
            or ("clean text-leakage scan" in text_lower and "anonymous" in text_lower),
            "If the anonymous scan is clean, the manuscript may report it as shell hygiene evidence.",
        ),
    ]

    error_count = sum(1 for item in violations if item["severity"] == "error")
    warning_count = sum(1 for item in violations if item["severity"] == "warning")
    caveat_failures = [item for item in required_caveats if not item["passed"]]
    screenshot_size = args.opencli_screenshot.stat().st_size if args.opencli_screenshot.exists() else 0
    claim_boundary_clean = error_count == 0 and not caveat_failures
    return {
        "run_date": date.today().isoformat(),
        "audit_name": "manuscript_claim_boundary_audit",
        "claim_boundary_clean": claim_boundary_clean,
        "audited_files": {
            "manuscript": str(args.manuscript),
            "human_gate": str(args.human_gate),
            "generated_agent_gate": str(args.agent_gate),
            "anonymous_scan": str(args.anonymous_scan),
            "unity_quality_audit": str(args.unity_audit),
        },
        "gate_state": {
            "human_label_completion": {
                "paper_claim_allowed": human_claim_allowed,
                "gate_passed": bool(human_gate.get("gate_passed")),
                "valid_label_count": human_gate.get("valid_label_count"),
                "target_label_rows": human_gate.get("target_label_rows"),
            },
            "gamecraft_generated_agent_completion": {
                "paper_claim_allowed": agent_claim_allowed,
                "gate_passed": bool(agent_gate.get("gate_passed")),
                "can_launch_now": bool(agent_gate.get("can_launch_now")),
                "execute_requested": bool(agent_gate.get("execute_requested")),
                "missing": agent_gate.get("missing", []),
            },
            "anonymous_submission_scan": {
                "submission_clean": anonymous_clean,
                "submission_match_count": anonymous_scan.get("submission_match_count"),
            },
            "unity_product_quality": {
                "product_ready_for_research_demo": unity_research_demo_ready,
            },
        },
        "violations": violations,
        "required_caveats": required_caveats,
        "caveat_failures": caveat_failures,
        "error_count": error_count,
        "warning_count": warning_count,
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


def markdown_bool(value: Any) -> str:
    return f"`{bool(value)}`"


def write_report(audit: dict[str, Any], path: Path) -> None:
    gates = audit["gate_state"]
    caveat_rows = "\n".join(
        f"| `{item['id']}` | `{item['passed']}` | {item['detail']} |"
        for item in audit["required_caveats"]
    )
    if audit["violations"]:
        violation_lines = []
        for item in audit["violations"]:
            violation_lines.append(
                f"| `{item['severity']}` | `{item['rule_id']}` | {item['line']} | {item['section']} | {item['excerpt']} |"
            )
        violation_rows = "\n".join(violation_lines)
    else:
        violation_rows = "| `none` | `none` | 0 | n/a | No claim-boundary violations detected. |"

    failure_rows = "\n".join(
        f"- `{item['id']}`: {item['detail']}" for item in audit["caveat_failures"]
    ) or "No required caveats are missing."
    text = f"""# Manuscript Claim Boundary Audit

Run date: {audit['run_date']}.

This audit checks whether the current manuscript overstates evidence that the human-label and generated-agent completion gates still withhold. It is meant to keep the paper honest while the evidence packet keeps growing.

## Summary

- Claim boundary clean: {markdown_bool(audit['claim_boundary_clean'])}
- Error count: `{audit['error_count']}`
- Warning count: `{audit['warning_count']}`
- OpenCLI screenshot: `{audit['opencli_preview']['screenshot']}`
- OpenCLI screenshot bytes: `{audit['opencli_preview']['screenshot_bytes']}`

## Gate State

| Gate | Key state |
|---|---|
| Human label completion | `paper_claim_allowed={gates['human_label_completion']['paper_claim_allowed']}`, `valid_label_count={gates['human_label_completion']['valid_label_count']}`, `target_label_rows={gates['human_label_completion']['target_label_rows']}` |
| GameCraft generated-agent completion | `paper_claim_allowed={gates['gamecraft_generated_agent_completion']['paper_claim_allowed']}`, `can_launch_now={gates['gamecraft_generated_agent_completion']['can_launch_now']}`, `execute_requested={gates['gamecraft_generated_agent_completion']['execute_requested']}`, `missing={gates['gamecraft_generated_agent_completion']['missing']}` |
| Anonymous submission scan | `submission_clean={gates['anonymous_submission_scan']['submission_clean']}`, `submission_match_count={gates['anonymous_submission_scan']['submission_match_count']}` |
| Unity product quality | `product_ready_for_research_demo={gates['unity_product_quality']['product_ready_for_research_demo']}` |

## Violations

| Severity | Rule | Line | Section | Excerpt |
|---|---|---:|---|---|
{violation_rows}

## Required Caveats

| Caveat | Passed | Detail |
|---|---:|---|
{caveat_rows}

## Missing Required Caveats

{failure_rows}

## Claim Boundary

The manuscript may report benchmark hard-gate results, internal generic and repair-search baselines, GameCraft oracle/stub/readiness evidence, proxy calibration, human-label study readiness, and Unity research-demo evidence. Until the relevant gates pass, it must not claim completed independent human-label calibration, human preference/fun results, verifier-human F1 from real raters, a credential-backed external generated-agent baseline, or outperformance over unreproduced external systems.
"""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def write_outputs(audit: dict[str, Any], args: argparse.Namespace) -> None:
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(audit, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    write_report(audit, args.report)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manuscript", type=Path, default=DEFAULT_MANUSCRIPT)
    parser.add_argument("--human-gate", type=Path, default=DEFAULT_HUMAN_GATE)
    parser.add_argument("--agent-gate", type=Path, default=DEFAULT_AGENT_GATE)
    parser.add_argument("--anonymous-scan", type=Path, default=DEFAULT_ANONYMOUS_SCAN)
    parser.add_argument("--unity-audit", type=Path, default=DEFAULT_UNITY_AUDIT)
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
                "claim_boundary_clean": audit["claim_boundary_clean"],
                "error_count": audit["error_count"],
                "warning_count": audit["warning_count"],
                "caveat_failure_count": len(audit["caveat_failures"]),
                "report": str(args.report),
                "json": str(args.output),
            },
            indent=2,
        )
    )
    return 1 if args.fail_on_error and not audit["claim_boundary_clean"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
