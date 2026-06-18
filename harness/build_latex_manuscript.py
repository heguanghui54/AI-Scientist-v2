#!/usr/bin/env python3
"""Build a journal-style LaTeX draft from the Markdown results manuscript."""

from __future__ import annotations

import argparse
import os
import re
import shutil
from datetime import date
from pathlib import Path


SPECIAL_CHARS = {
    "\\": r"\textbackslash{}",
    "&": r"\&",
    "%": r"\%",
    "$": r"\$",
    "#": r"\#",
    "_": r"\_",
    "{": r"\{",
    "}": r"\}",
    "~": r"\textasciitilde{}",
    "^": r"\textasciicircum{}",
}


def tex_escape(text: str) -> str:
    return "".join(SPECIAL_CHARS.get(char, char) for char in text)


def convert_inline(text: str, citation_command: str = "citep") -> str:
    placeholders: list[str] = []

    def stash(value: str) -> str:
        placeholders.append(value)
        return f"@@PLACEHOLDER{len(placeholders) - 1}@@"

    def citation_repl(match: re.Match[str]) -> str:
        keys = re.findall(r"@([A-Za-z0-9_:-]+)", match.group(1))
        if not keys:
            return match.group(0)
        return stash("\\" + citation_command + "{" + ",".join(keys) + "}")

    text = re.sub(r"\[([^\]]*@[^]]*)\]", citation_repl, text)
    def code_repl(match: re.Match[str]) -> str:
        code = match.group(1)
        if "/" in code and " " not in code and "}" not in code:
            return stash(r"\path{" + code + "}")
        return stash(r"\texttt{" + tex_escape(code) + "}")

    text = re.sub(r"`([^`]+)`", code_repl, text)
    text = tex_escape(text)
    text = re.sub(r"\*\*([^*]+)\*\*", lambda m: r"\textbf{" + m.group(1) + "}", text)
    text = re.sub(r"\*([^*]+)\*", lambda m: r"\emph{" + m.group(1) + "}", text)
    for index, value in enumerate(placeholders):
        text = text.replace(tex_escape(f"@@PLACEHOLDER{index}@@"), value)
    return text


def split_table_row(line: str) -> list[str]:
    return [part.strip() for part in line.strip().strip("|").split("|")]


def is_table_separator(line: str) -> bool:
    cells = split_table_row(line)
    return bool(cells) and all(re.fullmatch(r":?-{3,}:?", cell or "") for cell in cells)


def column_spec(column_count: int) -> str:
    if column_count <= 2:
        return "l" * column_count
    return "l" + "r" * (column_count - 1)


def table_to_tex(rows: list[list[str]], citation_command: str = "citep") -> list[str]:
    column_count = max(len(row) for row in rows)
    normalized = [row + [""] * (column_count - len(row)) for row in rows]
    lines = [
        r"\begin{center}",
        r"\scriptsize",
        r"\resizebox{\linewidth}{!}{%",
        rf"\begin{{tabular}}{{{column_spec(column_count)}}}",
        r"\toprule",
        " & ".join(convert_inline(cell, citation_command) for cell in normalized[0]) + r" \\",
        r"\midrule",
    ]
    for row in normalized[1:]:
        lines.append(" & ".join(convert_inline(cell, citation_command) for cell in row) + r" \\")
    lines.extend([r"\bottomrule", r"\end{tabular}%", r"}", r"\end{center}"])
    return lines


def extract_section(markdown: str, heading: str) -> str:
    pattern = re.compile(rf"^##\s+{re.escape(heading)}\s*$", re.MULTILINE)
    match = pattern.search(markdown)
    if not match:
        return ""
    start = match.end()
    next_match = re.search(r"^##\s+", markdown[start:], re.MULTILINE)
    end = start + next_match.start() if next_match else len(markdown)
    return markdown[start:end].strip()


def first_paragraph(section_text: str) -> str:
    paragraphs = [part.strip() for part in re.split(r"\n\s*\n", section_text) if part.strip()]
    return paragraphs[0] if paragraphs else ""


def resolve_image_target(target: str, manuscript_dir: Path, output_dir: Path) -> str | None:
    if re.match(r"^[a-z]+://", target):
        return None
    source = (manuscript_dir / target).resolve()
    candidates = []
    if source.suffix.lower() == ".svg":
        candidates.append(source.with_suffix(".pdf"))
        candidates.append(source.with_suffix(".png"))
    candidates.append(source)
    for candidate in candidates:
        if candidate.exists() and candidate.suffix.lower() in {".pdf", ".png", ".jpg", ".jpeg"}:
            return Path(os.path.relpath(candidate, output_dir.resolve())).as_posix()
    return None


def markdown_body_to_tex(markdown: str, citation_command: str = "citep", manuscript_dir: Path | None = None, output_dir: Path | None = None) -> list[str]:
    lines = markdown.splitlines()
    tex_lines: list[str] = []
    paragraph: list[str] = []
    bullet_items: list[str] = []
    numbered_items: list[str] = []
    code_lines: list[str] = []
    in_code = False
    i = 0

    def flush_paragraph() -> None:
        if paragraph:
            tex_lines.append(convert_inline(" ".join(part.strip() for part in paragraph), citation_command))
            tex_lines.append("")
            paragraph.clear()

    def flush_items() -> None:
        if bullet_items:
            tex_lines.append(r"\begin{itemize}")
            for item in bullet_items:
                tex_lines.append(r"\item " + convert_inline(item, citation_command))
            tex_lines.append(r"\end{itemize}")
            tex_lines.append("")
            bullet_items.clear()
        if numbered_items:
            tex_lines.append(r"\begin{enumerate}")
            for item in numbered_items:
                tex_lines.append(r"\item " + convert_inline(item, citation_command))
            tex_lines.append(r"\end{enumerate}")
            tex_lines.append("")
            numbered_items.clear()

    while i < len(lines):
        line = lines[i]
        stripped = line.strip()

        if stripped.startswith("```"):
            flush_paragraph()
            flush_items()
            if in_code:
                tex_lines.append(r"\begin{CodeBlock}")
                tex_lines.extend(code_lines)
                tex_lines.append(r"\end{CodeBlock}")
                tex_lines.append("")
                code_lines.clear()
                in_code = False
            else:
                in_code = True
            i += 1
            continue

        if in_code:
            code_lines.append(line)
            i += 1
            continue

        if stripped.startswith("|") and i + 1 < len(lines) and is_table_separator(lines[i + 1].strip()):
            flush_paragraph()
            flush_items()
            table_rows = [split_table_row(stripped)]
            i += 2
            while i < len(lines) and lines[i].strip().startswith("|"):
                table_rows.append(split_table_row(lines[i]))
                i += 1
            tex_lines.extend(table_to_tex(table_rows, citation_command))
            tex_lines.append("")
            continue

        heading = re.match(r"^(#{2,4})\s+(.*)$", stripped)
        if heading:
            flush_paragraph()
            flush_items()
            title = convert_inline(heading.group(2).strip(), citation_command)
            level = len(heading.group(1))
            if level == 2:
                tex_lines.append(r"\section{" + title + "}")
            elif level == 3:
                tex_lines.append(r"\subsection{" + title + "}")
            else:
                tex_lines.append(r"\subsubsection{" + title + "}")
            tex_lines.append("")
            i += 1
            continue

        image = re.match(r"^!\[(.*?)\]\((.*?)\)$", stripped)
        if image:
            flush_paragraph()
            flush_items()
            alt, target = image.groups()
            resolved = resolve_image_target(target, manuscript_dir or Path("."), output_dir or Path("."))
            figure_lines = [r"\begin{figure}[htbp]", r"\centering"]
            if resolved:
                figure_lines.append(r"\includegraphics[width=0.95\linewidth]{" + resolved + "}")
            else:
                figure_lines.append(
                    r"\fbox{\parbox{0.82\linewidth}{\centering "
                    + convert_inline(f"Figure unavailable: {alt} ({target})", citation_command)
                    + r"}}"
                )
            figure_lines.extend([r"\caption{" + convert_inline(alt, citation_command) + "}", r"\end{figure}", ""])
            tex_lines.extend(figure_lines)
            i += 1
            continue

        bullet = re.match(r"^[-*]\s+(.*)$", stripped)
        numbered = re.match(r"^\d+\.\s+(.*)$", stripped)
        if bullet:
            flush_paragraph()
            numbered_items.clear()
            bullet_items.append(bullet.group(1).strip())
            i += 1
            continue
        if numbered:
            flush_paragraph()
            bullet_items.clear()
            numbered_items.append(numbered.group(1).strip())
            i += 1
            continue

        if not stripped:
            flush_paragraph()
            flush_items()
            i += 1
            continue

        paragraph.append(line)
        i += 1

    flush_paragraph()
    flush_items()
    if in_code and code_lines:
        tex_lines.append(r"\begin{CodeBlock}")
        tex_lines.extend(code_lines)
        tex_lines.append(r"\end{CodeBlock}")
        tex_lines.append("")
    return tex_lines


def manuscript_core(markdown: str) -> str:
    start_match = re.search(r"^##\s+1\.\s+Introduction\s*$", markdown, re.MULTILINE)
    if not start_match:
        raise ValueError("Could not find '## 1. Introduction' in manuscript.")
    return markdown[start_match.start() :].strip()


def anonymize_review_markdown(markdown: str) -> str:
    """Remove or neutralize content that should not enter review-facing builds."""
    # Final declarations can contain funding, author contribution, AI-use, or
    # conflict wording. Keep them in internal builds, but leave them outside
    # the double-anonymous review manuscript.
    markdown = re.sub(
        r"^##\s+9\.\s+Declarations\s*$.*?(?=^##\s+10\.\s+Current Submission Readiness\s*$)",
        "",
        markdown,
        flags=re.MULTILINE | re.DOTALL,
    )
    replacements = {
        "`ubuntu-heshi`": "the anonymized Ubuntu validation host",
        "ubuntu-heshi": "the anonymized Ubuntu validation host",
        "/data/software-old-297g/GameEngines/UnityProjects/MetroidvaniaScientistUnity": "the remote Unity project directory",
        "/data/software-old-297g/GameEngines/GameCraftBenchRun/gamecraft-bench": "the remote GameCraft repository",
        "/data/software-old-297g/GameEngines/GameCraftBenchRun/gamecraft-harbor-jobs": "the remote Harbor jobs directory",
    }
    for old, new in replacements.items():
        markdown = markdown.replace(old, new)
    return markdown


def build_article_tex(markdown: str, manuscript_dir: Path, output_dir: Path, anonymous: bool = False) -> str:
    if anonymous:
        markdown = anonymize_review_markdown(markdown)
    title = first_paragraph(extract_section(markdown, "Title")) or "Metroidvania Scientist"
    abstract = first_paragraph(extract_section(markdown, "Abstract"))
    keywords = first_paragraph(extract_section(markdown, "Keywords"))
    body = "\n".join(markdown_body_to_tex(manuscript_core(markdown), "citep", manuscript_dir, output_dir))
    author = "Anonymous Submission" if anonymous else "Metroidvania Scientist Project"
    date_line = "For double-anonymous review" if anonymous else "Draft generated " + date.today().isoformat()
    return "\n".join(
        [
            r"\documentclass[11pt]{article}",
            r"\usepackage[margin=1in]{geometry}",
            r"\usepackage{booktabs}",
            r"\usepackage{array}",
            r"\usepackage{graphicx}",
            r"\usepackage{hyperref}",
            r"\usepackage[round,authoryear]{natbib}",
            r"\usepackage{url}",
            r"\usepackage{fvextra}",
            r"\hypersetup{hidelinks}",
            r"\DefineVerbatimEnvironment{CodeBlock}{Verbatim}{breaklines=true,breakanywhere=true,fontsize=\scriptsize}",
            r"\emergencystretch=3em",
            r"\bibliographystyle{plainnat}",
            "",
            r"\title{" + convert_inline(title, "citep") + "}",
            r"\author{" + author + "}",
            r"\date{" + date_line + "}",
            "",
            r"\begin{document}",
            r"\sloppy",
            r"\maketitle",
            "",
            r"\begin{abstract}",
            convert_inline(abstract, "citep"),
            r"\end{abstract}",
            "",
            r"\noindent\textbf{Keywords:} " + convert_inline(keywords, "citep"),
            "",
            body,
            r"\bibliography{references}",
            r"\end{document}",
            "",
        ]
    )


def build_ieee_tex(markdown: str, manuscript_dir: Path, output_dir: Path, anonymous: bool = False) -> str:
    if anonymous:
        markdown = anonymize_review_markdown(markdown)
    title = first_paragraph(extract_section(markdown, "Title")) or "Metroidvania Scientist"
    abstract = first_paragraph(extract_section(markdown, "Abstract"))
    keywords = first_paragraph(extract_section(markdown, "Keywords"))
    body = "\n".join(markdown_body_to_tex(manuscript_core(markdown), "cite", manuscript_dir, output_dir))
    if anonymous:
        author_lines = [
            r"\author{Anonymous Submission}",
            r"\markboth{IEEE Transactions on Games Anonymous Submission}{Anonymous Submission}",
        ]
    else:
        author_lines = [
            r"\author{Metroidvania Scientist Project%",
            r"\thanks{Draft generated "
            + date.today().isoformat()
            + ". This is an IEEE-style venue-template draft for internal review, not a submitted manuscript.}}",
            r"\markboth{IEEE Transactions on Games Style Draft}{Metroidvania Scientist}",
        ]
    return "\n".join(
        [
            r"\documentclass[journal]{IEEEtran}",
            r"\usepackage{booktabs}",
            r"\usepackage{array}",
            r"\usepackage{graphicx}",
            r"\usepackage{url}",
            r"\usepackage{fvextra}",
            r"\usepackage{cite}",
            r"\usepackage[hidelinks]{hyperref}",
            r"\DefineVerbatimEnvironment{CodeBlock}{Verbatim}{breaklines=true,breakanywhere=true,fontsize=\scriptsize}",
            r"\emergencystretch=3em",
            r"\bibliographystyle{IEEEtran}",
            "",
            r"\title{" + convert_inline(title, "cite") + "}",
            *author_lines,
            "",
            r"\begin{document}",
            r"\sloppy",
            r"\maketitle",
            "",
            r"\begin{abstract}",
            convert_inline(abstract, "cite"),
            r"\end{abstract}",
            "",
            r"\begin{IEEEkeywords}",
            convert_inline(keywords, "cite"),
            r"\end{IEEEkeywords}",
            "",
            body,
            r"\bibliography{references}",
            r"\end{document}",
            "",
        ]
    )


def build_tex(markdown: str, template: str, manuscript_dir: Path, output_dir: Path, anonymous: bool = False) -> str:
    if template == "article":
        return build_article_tex(markdown, manuscript_dir, output_dir, anonymous)
    if template == "ieee":
        return build_ieee_tex(markdown, manuscript_dir, output_dir, anonymous)
    raise ValueError(f"Unsupported template: {template}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manuscript", default="paper/manuscript_results_draft.md")
    parser.add_argument("--bib", default="paper/references.bib")
    parser.add_argument("--output-dir", default="paper/latex")
    parser.add_argument("--template", choices=["article", "ieee"], default="article")
    parser.add_argument(
        "--anonymous",
        action="store_true",
        help="Remove project author metadata for double-anonymous review builds.",
    )
    args = parser.parse_args()

    manuscript = Path(args.manuscript)
    bib = Path(args.bib)
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    markdown = manuscript.read_text(encoding="utf-8")
    tex = build_tex(markdown, args.template, manuscript.parent.resolve(), output_dir.resolve(), args.anonymous)
    suffix_parts = [] if args.template == "article" else [args.template]
    if args.anonymous:
        suffix_parts.append("anonymous")
    suffix = "" if not suffix_parts else "_" + "_".join(suffix_parts)
    tex_path = output_dir / f"manuscript_results_draft{suffix}.tex"
    bib_path = output_dir / "references.bib"
    tex_path.write_text(tex, encoding="utf-8")
    shutil.copyfile(bib, bib_path)

    print(tex_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
