#!/usr/bin/env python3
"""Build a conservative semantic citation review for the paper package."""

from __future__ import annotations

import json
import re
from pathlib import Path


REPORT = Path("paper/semantic_citation_review.md")
JSON_OUT = Path("paper/results/semantic_citation_review.json")
BIB = Path("paper/references.bib")
TEX = Path("paper/latex/manuscript_results_draft.tex")
CITECHECK = Path("paper/latex/citecheck_online_report.md")


SOURCE_REVIEWS = {
    "yamada2025aiscientistv2": {
        "role": "AI-scientist-style research automation template",
        "manual_sources": ["https://arxiv.org/abs/2504.08066"],
        "support": "supports",
        "evidence": "Primary arXiv page describes an end-to-end AI scientist that formulates hypotheses, runs experiments, analyzes/visualizes data, writes manuscripts, and uses progressive agentic tree search.",
        "caveat": "Use as a research-automation template; do not imply the system is evaluated on generated-game artifacts.",
    },
    "gao2025tooluniverse": {
        "role": "tool ecosystem for AI scientists",
        "manual_sources": ["https://arxiv.org/abs/2509.23426"],
        "support": "supports",
        "evidence": "Primary arXiv page presents ToolUniverse as an ecosystem for AI scientists that standardizes identifying, calling, refining, generating, optimizing, and composing tools.",
        "caveat": "Use for tool-infrastructure motivation, not as a direct game-generation metric source.",
    },
    "jiang2026opengame": {
        "role": "runtime and multimodal evaluation precedent for generated games",
        "manual_sources": ["https://arxiv.org/abs/2604.18394"],
        "support": "supports",
        "evidence": "Primary arXiv page states OpenGame-Bench scores build health, visual usability, and intent alignment through headless browser execution and VLM judging.",
        "caveat": "Web-game scope; not a Godot/Metroidvania baseline unless reimplemented under comparable protocol.",
    },
    "luo2026gamecraft": {
        "role": "Godot end-to-end game-generation benchmark precedent",
        "manual_sources": ["https://arxiv.org/abs/2606.17861"],
        "support": "supports",
        "evidence": "Primary arXiv page frames complete game artifacts around engine grounding, artifact completeness, and interactive verification in Godot.",
        "caveat": "Use as a benchmark precedent; direct score comparison requires protocol alignment.",
    },
    "liu2026mage": {
        "role": "multi-axis executable-scene evaluation",
        "manual_sources": ["https://arxiv.org/abs/2605.07342"],
        "support": "supports",
        "evidence": "Primary arXiv page separates compile success, runtime success, structural fidelity, and mechanism adherence and warns compile-pass rate can mislead.",
        "caveat": "Unity executable-scene setting, not full Metroidvania game generation.",
    },
    "yin2026autoue": {
        "role": "engine-native automated playtesting precedent",
        "manual_sources": ["https://arxiv.org/abs/2603.07106"],
        "support": "supports",
        "evidence": "Primary arXiv page describes Unreal Engine multi-agent generation with runtime test commands and automated play-testing for dynamic behavior evaluation.",
        "caveat": "Unreal 3D setting; use for runtime evidence motivation only.",
    },
    "yang2024playablegamegeneration": {
        "role": "playability evaluation for game-like visual simulation",
        "manual_sources": ["https://arxiv.org/abs/2412.00887"],
        "support": "supports",
        "evidence": "Primary arXiv page describes PlayGen and emphasizes real-time interaction, visual quality, and accurate interactive mechanics simulation.",
        "caveat": "CiteCheck's Crossref match found an unrelated 2021 title; manual arXiv verification supports the 2024 BibTeX metadata.",
    },
    "chi2026gamedevbench": {
        "role": "multimodal game-development benchmark precedent",
        "manual_sources": ["https://arxiv.org/abs/2602.11103"],
        "support": "supports",
        "evidence": "Primary arXiv page frames game development as a multimodal testbed involving code, shaders, sprites, animations, and visual scenes.",
        "caveat": "Game-development task benchmark, not full generated-game product evaluation.",
    },
    "zhang2026webgamebench": {
        "role": "delivered application runtime and human-aligned label precedent",
        "manual_sources": ["https://arxiv.org/abs/2605.17637"],
        "support": "supports",
        "evidence": "Primary arXiv page describes browser-deployed games, runtime interaction labels, and human-reviewed alignment under a usable-rate criterion.",
        "caveat": "Browser-native scope; use as calibration precedent rather than engine-native baseline.",
    },
    "huang2026guiagentsgamegen": {
        "role": "GUI-agent playtesting and iterative repair precedent",
        "manual_sources": ["https://arxiv.org/abs/2605.28258"],
        "support": "supports",
        "evidence": "Primary arXiv page argues game generation needs a player, introduces PlaytestArena and Play2Code, and reports rubric pass-rate improvements from GUI playtester feedback.",
        "caveat": "Browser GUI-agent setting; not a Godot state-injection verifier.",
    },
    "jia2026gamegenverifier": {
        "role": "runtime keypoint verifier precedent",
        "manual_sources": ["https://arxiv.org/abs/2605.07442"],
        "support": "supports",
        "evidence": "Primary arXiv page states GameGen-Verifier decomposes specifications into keypoints, patches runtime state, executes bounded interactions, and evaluates against human judgments.",
        "caveat": "Do not compare verifier accuracy until this project has independent human labels.",
    },
    "earle2025scriptdoctor": {
        "role": "LLM game-generation search precedent",
        "manual_sources": ["https://arxiv.org/abs/2506.06524"],
        "support": "supports",
        "evidence": "Primary arXiv page describes an iterative LLM system that uses compiler feedback and search-based play-testing for PuzzleScript games.",
        "caveat": "PuzzleScript is constrained and turn-based; our claims must distinguish continuous engine-native Metroidvania artifacts.",
    },
    "todd2024gavel": {
        "role": "quality-diversity/evolutionary game-generation precedent",
        "manual_sources": ["https://arxiv.org/abs/2407.09388"],
        "support": "supports",
        "evidence": "Primary arXiv page describes generating novel games through language models and evolutionary computation in Ludii.",
        "caveat": "Board-game/rule-space setting; use for novelty/diversity motivation, not runtime platformer evaluation.",
    },
    "xu2023metroidvaniaasp": {
        "role": "Metroidvania softlock and traversability precedent",
        "manual_sources": [
            "https://aircconline.com/abstract/ijaia/v14n3/14323ijaia02.html",
            "https://aircconline.com/ijaia/V14N3/14323ijaia02.pdf",
        ],
        "support": "supports",
        "evidence": "Primary journal page identifies volume 14 number 3, authors John Xu and John Morris, and an abstract focused on preventing soft-locking and guaranteeing traversability with ASP.",
        "caveat": "Use for graph/traversability rationale; it is a PCG method, not an AI-scientist game-generation workflow.",
    },
    "withington2024pcgleveleval": {
        "role": "PCG level-evaluation taxonomy",
        "manual_sources": ["https://arxiv.org/abs/2404.18657"],
        "support": "supports",
        "evidence": "Primary arXiv page argues PCG level evaluation lacks robust consensus and presents a taxonomy of evaluation approaches.",
        "caveat": "Use for metric-contract motivation, not as a direct generated-game benchmark.",
    },
    "summerville2018expanding": {
        "role": "expressive range and non-cherry-picked PCG evaluation",
        "manual_sources": ["https://cdn.aaai.org/ojs/13012/13012-52-16529-1-2-20201228.pdf"],
        "support": "supports",
        "evidence": "AAAI PDF motivates expressive-range analysis, distributional comparison, and content selection methods that reduce cherry-picking.",
        "caveat": "Requires domain metrics; does not itself define Metroidvania keypoints.",
    },
    "fukaya2024graphicalassets": {
        "role": "graphical game asset metric framework",
        "manual_sources": [
            "https://bura.brunel.ac.uk/handle/2438/28019",
            "https://pubmed.ncbi.nlm.nih.gov/38722717/",
            "https://dl.acm.org/doi/10.1109/TPAMI.2024.3398998",
        ],
        "support": "supports",
        "evidence": "Brunel and PubMed pages confirm IEEE TPAMI 46(12):7998-8017, DOI 10.1109/TPAMI.2024.3398998, and a survey framework for validity, quality, and operational-capability metrics.",
        "caveat": "Use for asset-metric separation, not for claims about whole-game fun or playability.",
    },
}


METADATA_FIXES = [
    {
        "key": "xu2023metroidvaniaasp",
        "status": "updated",
        "detail": "Added DOI 10.5121/ijaia.2023.14302 and removed the stale inferred-year note after primary page/PDF verification.",
    },
    {
        "key": "fukaya2024graphicalassets",
        "status": "confirmed",
        "detail": "DOI, pages, year, and TPAMI metadata confirmed via Brunel, PubMed, and ACM DOI pages.",
    },
    {
        "key": "yang2024playablegamegeneration",
        "status": "manual_override",
        "detail": "CiteCheck reported a fuzzy Crossref year mismatch, but the arXiv primary page confirms the 2024 Playable Game Generation preprint metadata.",
    },
]


def bib_keys() -> list[str]:
    return re.findall(r"@\w+\s*\{\s*([^,\s]+)", BIB.read_text(encoding="utf-8"))


def cited_keys() -> list[str]:
    text = TEX.read_text(encoding="utf-8")
    keys: set[str] = set()
    for match in re.findall(r"\\citep\{([^}]+)\}", text):
        keys.update(key.strip() for key in match.split(",") if key.strip())
    return sorted(keys)


def parse_citecheck_summary() -> dict[str, str]:
    text = CITECHECK.read_text(encoding="utf-8")
    summary: dict[str, str] = {}
    for row in re.findall(r"^\|\s*([^|]+?)\s*\|\s*([^|]+?)\s*\|$", text, flags=re.MULTILINE):
        metric, result = (part.strip() for part in row)
        if metric not in {"Metric", "--------"}:
            summary[metric] = result
    return summary


def build_markdown(payload: dict) -> str:
    lines = [
        "# Semantic Citation Review",
        "",
        "Run date: 2026-06-18.",
        "",
        "This report combines the online CiteCheck pass with manual primary-source review for the citation contexts in `paper/latex/manuscript_results_draft.tex`.",
        "It is stronger than the earlier offline format pass, but it is still not a final venue copy-edit.",
        "",
        "## Automated CiteCheck Summary",
        "",
        "| Metric | Result |",
        "|---|---:|",
    ]
    for metric in ["Total References", "Format Issues", "Online Verified", "Avg Thematic Relevance", "Avg Semantic Accuracy"]:
        lines.append(f"| {metric} | {payload['citecheck_summary'].get(metric, 'n/a')} |")

    lines.extend(
        [
            "",
            "## Metadata Fixes And Overrides",
            "",
            "| Key | Status | Detail |",
            "|---|---|---|",
        ]
    )
    for item in payload["metadata_fixes"]:
        lines.append(f"| `{item['key']}` | {item['status']} | {item['detail']} |")

    lines.extend(
        [
            "",
            "## Manual Source-To-Claim Review",
            "",
            "| Key | Role in manuscript | Verdict | Caveat |",
            "|---|---|---|---|",
        ]
    )
    for key in payload["bib_keys"]:
        review = payload["reviews"][key]
        lines.append(f"| `{key}` | {review['role']} | {review['support']} | {review['caveat']} |")

    lines.extend(
        [
            "",
            "## Primary Source Evidence",
            "",
        ]
    )
    for key in payload["bib_keys"]:
        review = payload["reviews"][key]
        source_links = ", ".join(review["manual_sources"])
        lines.extend(
            [
                f"### `{key}`",
                "",
                f"- Sources: {source_links}",
                f"- Evidence: {review['evidence']}",
                f"- Caveat: {review['caveat']}",
                "",
            ]
        )

    lines.extend(
        [
            "## Remaining Before Submission",
            "",
            "- Rerun this review after the final venue template and bibliography style are selected.",
            "- Preserve the manual overrides for fuzzy Crossref matches; do not treat weak Crossref title matches as source truth.",
            "- Add human-label calibration and mature external baselines before strengthening claims about general game quality.",
        ]
    )
    return "\n".join(lines) + "\n"


def main() -> int:
    keys = bib_keys()
    cited = cited_keys()
    missing_reviews = sorted((set(keys) | set(cited)) - set(SOURCE_REVIEWS))
    uncited = sorted(set(keys) - set(cited))
    unknown_cites = sorted(set(cited) - set(keys))
    payload = {
        "ok": not missing_reviews and not uncited and not unknown_cites,
        "bib_keys": keys,
        "cited_keys": cited,
        "missing_reviews": missing_reviews,
        "uncited_bib_keys": uncited,
        "unknown_cited_keys": unknown_cites,
        "citecheck_report": str(CITECHECK),
        "citecheck_summary": parse_citecheck_summary(),
        "metadata_fixes": METADATA_FIXES,
        "reviews": SOURCE_REVIEWS,
    }
    JSON_OUT.parent.mkdir(parents=True, exist_ok=True)
    JSON_OUT.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    REPORT.write_text(build_markdown(payload), encoding="utf-8")
    return 0 if payload["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
