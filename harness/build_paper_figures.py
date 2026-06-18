from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape as xml_escape


COLORS = {
    "Full Metroidvania Scientist": "#2f7d55",
    "Verifier-repair search baseline": "#4f6f9f",
    "Generic game-agent scaffold": "#7a5c99",
    "One-shot baseline": "#b34d4d",
    "No-graph ablation": "#5a6aa6",
    "No-keypoint ablation": "#c58b2d",
    "ability gating": "#b34d4d",
    "graph": "#5a6aa6",
    "completion": "#5c8f7b",
    "keypoints": "#8c6bb1",
}

SYSTEM_ORDER = [
    "Full Metroidvania Scientist",
    "Verifier-repair search baseline",
    "Generic game-agent scaffold",
    "One-shot baseline",
    "No-graph ablation",
    "No-keypoint ablation",
]


def pdf_escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


class SimplePdf:
    def __init__(self, width: int, height: int) -> None:
        self.width = width
        self.height = height
        self.commands: list[str] = []

    def _y(self, y: float) -> float:
        return self.height - y

    def fill_rect(self, x: float, y: float, w: float, h: float, color: str) -> None:
        r, g, b = rgb(color)
        self.commands.append(f"{r:.4f} {g:.4f} {b:.4f} rg {x:.2f} {self.height - y - h:.2f} {w:.2f} {h:.2f} re f")

    def stroke_line(self, x1: float, y1: float, x2: float, y2: float, color: str = "#000000", width: float = 1.0) -> None:
        r, g, b = rgb(color)
        self.commands.append(f"{r:.4f} {g:.4f} {b:.4f} RG {width:.2f} w {x1:.2f} {self._y(y1):.2f} m {x2:.2f} {self._y(y2):.2f} l S")

    def text(self, x: float, y: float, text: str, size: int = 12, color: str = "#000000", bold: bool = False, anchor: str = "start") -> None:
        r, g, b = rgb(color)
        font = "F2" if bold else "F1"
        estimated_width = len(text) * size * 0.52
        if anchor == "end":
            x -= estimated_width
        elif anchor == "middle":
            x -= estimated_width / 2
        self.commands.append(f"BT {r:.4f} {g:.4f} {b:.4f} rg /{font} {size} Tf {x:.2f} {self._y(y):.2f} Td ({pdf_escape(text)}) Tj ET")

    def write(self, path: Path) -> None:
        content = "\n".join(self.commands).encode("utf-8")
        objects = [
            b"<< /Type /Catalog /Pages 2 0 R >>",
            b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {self.width} {self.height}] /Resources << /Font << /F1 4 0 R /F2 5 0 R >> >> /Contents 6 0 R >>".encode("utf-8"),
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >>",
            b"<< /Length " + str(len(content)).encode("ascii") + b" >>\nstream\n" + content + b"\nendstream",
        ]
        chunks = [b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n"]
        offsets = [0]
        for index, obj in enumerate(objects, start=1):
            offsets.append(sum(len(chunk) for chunk in chunks))
            chunks.append(f"{index} 0 obj\n".encode("ascii") + obj + b"\nendobj\n")
        xref = sum(len(chunk) for chunk in chunks)
        chunks.append(f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode("ascii"))
        for offset in offsets[1:]:
            chunks.append(f"{offset:010d} 00000 n \n".encode("ascii"))
        chunks.append(f"trailer << /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode("ascii"))
        path.write_bytes(b"".join(chunks))


def rgb(color: str) -> tuple[float, float, float]:
    color = color.lstrip("#")
    return tuple(int(color[i : i + 2], 16) / 255 for i in (0, 2, 4))  # type: ignore[return-value]


def load_system_rows(path: Path) -> list[dict[str, Any]]:
    with path.open("r", encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    by_name = {row["system"]: row for row in rows}
    return [by_name[name] for name in SYSTEM_ORDER if name in by_name]


def fmt(value: float) -> str:
    return f"{value:.4f}"


def draw_bar_chart(path_base: Path, title: str, subtitle: str, rows: list[dict[str, Any]], axis_label: str = "Rate") -> None:
    width = 980
    height = max(420, 138 + len(rows) * 56)
    left = 280
    right = 930
    top = 88
    bar_h = 34
    gap = 22
    chart_bottom = top + len(rows) * (bar_h + gap)
    svg: list[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
        '<rect width="100%" height="100%" fill="#ffffff"/>',
    ]
    pdf = SimplePdf(width, height)
    pdf.fill_rect(0, 0, width, height, "#ffffff")

    def line(text: str) -> None:
        svg.append(text)

    add_text(svg, pdf, left, 36, title, 24, "#1f2933", True)
    add_text(svg, pdf, left, 62, subtitle, 14, "#52606d")

    for tick in [0, 0.25, 0.5, 0.75, 1.0]:
        x = left + (right - left) * tick
        line(f'<line x1="{x:.1f}" y1="{top}" x2="{x:.1f}" y2="{chart_bottom}" stroke="#e4e7eb" stroke-width="1"/>')
        pdf.stroke_line(x, top, x, chart_bottom, "#e4e7eb")
        add_text(svg, pdf, x, chart_bottom + 24, f"{tick:.2f}", 12, "#616e7c", anchor="middle")
    add_text(svg, pdf, (left + right) / 2, height - 26, axis_label, 13, "#3e4c59", anchor="middle")

    for index, row in enumerate(rows):
        y = top + index * (bar_h + gap) + 12
        label = row["label"]
        value = float(row["value"])
        color = row.get("color", "#5676a5")
        add_text(svg, pdf, left - 14, y + 23, label, 13, "#1f2933", anchor="end")
        bar_w = (right - left) * max(0.0, min(1.0, value))
        line(f'<rect x="{left}" y="{y}" width="{bar_w:.1f}" height="{bar_h}" fill="{color}" rx="3"/>')
        pdf.fill_rect(left, y, bar_w, bar_h, color)
        text_x = left + bar_w - 8 if bar_w > 82 else left + bar_w + 8
        anchor = "end" if bar_w > 82 else "start"
        add_text(svg, pdf, text_x, y + 23, fmt(value), 13, "#1f2933", anchor=anchor)

    svg.append("</svg>\n")
    path_base.with_suffix(".svg").write_text("\n".join(svg), encoding="utf-8")
    pdf.write(path_base.with_suffix(".pdf"))


def add_text(svg: list[str], pdf: SimplePdf, x: float, y: float, text: str, size: int, color: str, bold: bool = False, anchor: str = "start") -> None:
    weight = ' font-weight="700"' if bold else ""
    svg.append(
        f'<text x="{x:.1f}" y="{y:.1f}" font-family="Arial, sans-serif" font-size="{size}"{weight} fill="{color}" text-anchor="{anchor}">{xml_escape(text)}</text>'
    )
    pdf.text(x, y, text, size, color, bold, anchor)


def build_figures(results_csv: Path, output_dir: Path) -> dict[str, Any]:
    output_dir.mkdir(parents=True, exist_ok=True)
    rows = load_system_rows(results_csv)

    hard_gate_rows = [
        {
            "label": row["system"],
            "value": float(row["hard_gate_pass_rate"]),
            "color": COLORS[row["system"]],
        }
        for row in rows
    ]
    draw_bar_chart(
        output_dir / "main60_hard_gate_pass_rates",
        "Hard-Gate Pass Rate By System",
        "Current benchmark plus sidecar baselines; 180 nodes per system",
        hard_gate_rows,
    )

    keypoint_rows = []
    for row in rows:
        system = row["system"]
        keypoint_rows.append({
            "label": f"{system} keypoints",
            "value": float(row["mean_observed_keypoint_pass_rate"]),
            "color": COLORS.get(system, COLORS["keypoints"]),
        })
        keypoint_rows.append({
            "label": f"{system} completion",
            "value": float(row["mean_completion_rate"]),
            "color": COLORS["completion"],
        })
    draw_bar_chart(
        output_dir / "main60_keypoint_completion",
        "Observed Keypoint And Completion Rates",
        "Runtime evidence separates graph-invalid and verifier-disabled artifacts",
        keypoint_rows,
    )

    failure_rows = []
    for row in rows:
        counts = json.loads(row["failure_class_counts"] or "{}")
        nodes = max(1, int(row["nodes"]))
        for failure_type in ["ability gating", "graph"]:
            count = int(counts.get(failure_type, 0))
            if count:
                failure_rows.append({
                    "label": f"{row['system']} {failure_type}",
                    "value": count / nodes,
                    "color": COLORS[failure_type],
                })
    draw_bar_chart(
        output_dir / "main60_failure_taxonomy",
        "Failure Taxonomy By System",
        "Nonzero failure rates normalized by 180 nodes per system",
        failure_rows,
        "Failure rate",
    )

    manifest = {
        "source_csv": str(results_csv),
        "output_dir": str(output_dir),
        "figures": [
            "main60_hard_gate_pass_rates.svg",
            "main60_hard_gate_pass_rates.pdf",
            "main60_keypoint_completion.svg",
            "main60_keypoint_completion.pdf",
            "main60_failure_taxonomy.svg",
            "main60_failure_taxonomy.pdf",
        ],
        "system_count": len(rows),
        "systems": [row["system"] for row in rows],
    }
    (output_dir / "figure_manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description="Build paper figures from current benchmark result tables.")
    parser.add_argument("--results-csv", type=Path, default=Path("paper/results/main60_plus_repair_search_baseline_system_summary.csv"))
    parser.add_argument("--output-dir", type=Path, default=Path("paper/figures"))
    args = parser.parse_args()
    manifest = build_figures(args.results_csv, args.output_dir)
    print(args.output_dir / "figure_manifest.json")
    print(json.dumps(manifest, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
