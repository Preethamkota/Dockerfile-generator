
"""
Render the LangGraph agent as an SVG diagram (docs/agent-graph.svg).

Nodes and edges are read from the compiled graph; the script fails if
the drawing does not contain exactly the graph's edges.

Usage:
    python scripts/render_agent_graph.py [--png]
"""

import argparse
import base64
import shutil
import subprocess
import sys
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.workflows import compile_pipeline  # noqa: E402


OUTPUT = ROOT / "docs" / "agent-graph.svg"
FONTS = ROOT / "frontend" / "node_modules"

WIDTH = 1240
NODE_W = 340
NODE_H = 66
MAIN_X = 380
CENTER = MAIN_X + NODE_W / 2
RAIL_X = 1030
STEP = 90
GROUP_GAP = 46

COLORS = {
    "frame": "#bfe2e1",
    "panel": "#dcf1f0",
    "ink": "#19202c",
    "muted": "#5f6977",
    "navy": "#19202c",
    "teal": "#8fd0cd",
    "teal_soft": "#dcf1f0",
    "sage": "#5c6e5a",
    "sand": "#ebe6e1",
    "ok": "#2c7655",
    "ok_bg": "#d9efe3",
    "err": "#a8433a",
    "err_bg": "#f6dcd8",
    "white": "#ffffff",
}

# name: (description, kind)
NODES = {
    "project_scanner": ("Walk the tree, filter irrelevant files", "tool"),
    "content_extractor": ("Read sources safely, size limits", "tool"),
    "language_detector": ("Languages from extensions + manifests", "tool"),
    "framework_detector": ("Parse dependencies, classify frameworks", "tool"),
    "static_analyzer": ("Entry points, build tools, start cmds", "tool"),
    "llm_analyzer": ("Groq LLM → validated ProjectAnalysis", "llm"),
    "runtime_analyzer": ("Version, commands, port, env vars", "tool"),
    "completeness_checker": ("Critical / non-critical gaps", "tool"),
    "strategy_planner": ("Images, stages, user, layer caching", "tool"),
    "dockerfile_generator": ("Attempt 1: template · 2–3: LLM repair", "llm"),
    "docker_build_validator": ("docker build · inspect · sandboxed run", "docker"),
    "build_evaluator": ("Classify failure (15 types) · decide", "decision"),
    "final_output": ("Verified Dockerfile + report", "ok"),
    "error_output": ("Reason + full attempt history", "err"),
}

GROUPS = [
    ("Analyze", "deterministic tools", [
        "project_scanner", "content_extractor", "language_detector",
        "framework_detector", "static_analyzer",
    ]),
    ("Understand", "LLM reasoning", ["llm_analyzer"]),
    ("Plan", "grounded in facts", [
        "runtime_analyzer", "completeness_checker", "strategy_planner",
    ]),
    ("Act & reflect", "self-correction loop", [
        "dockerfile_generator", "docker_build_validator", "build_evaluator",
    ]),
]


def font_face(family: str, relative: str) -> str:
    path = FONTS / relative

    if not path.is_file():
        return ""

    data = base64.b64encode(path.read_bytes()).decode()

    return (
        f"@font-face{{font-family:'{family}';"
        f"src:url(data:font/woff2;base64,{data}) format('woff2');}}"
    )


def layout() -> dict[str, tuple[float, float]]:
    """Top-left corner of every node."""

    positions = {}
    y = 210

    for _, _, members in GROUPS:
        for name in members:
            positions[name] = (MAIN_X, y)
            y += STEP
        y += GROUP_GAP

    positions["final_output"] = (MAIN_X, y + 14)
    positions["error_output"] = (RAIL_X - NODE_W / 2 + 10, y + 14)

    return positions


class Drawing:

    def __init__(self):
        self.parts: list[str] = []
        self.edges: set[tuple[str, str]] = set()

    def add(self, markup: str) -> None:
        self.parts.append(markup)

    def edge(self, source: str, target: str) -> None:
        self.edges.add((source, target))


def arrow(x1, y1, x2, y2, color, dashed=False, marker="arrow"):
    dash = ' stroke-dasharray="6 5"' if dashed else ""
    return (
        f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{color}" '
        f'stroke-width="2"{dash} marker-end="url(#{marker})"/>'
    )


def node_box(name: str, x: float, y: float) -> str:

    description, kind = NODES[name]

    styles = {
        "tool": (COLORS["white"], COLORS["ink"], COLORS["ink"], COLORS["muted"]),
        "llm": (COLORS["teal"], COLORS["ink"], COLORS["ink"], COLORS["ink"]),
        "docker": (COLORS["sage"], COLORS["sage"], COLORS["white"], "#e8efe6"),
        "decision": (COLORS["navy"], COLORS["navy"], COLORS["white"], "#b9c4cf"),
        "ok": (COLORS["ok_bg"], COLORS["ok"], COLORS["ok"], COLORS["ink"]),
        "err": (COLORS["err_bg"], COLORS["err"], COLORS["err"], COLORS["ink"]),
    }

    fill, stroke, title_color, text_color = styles[kind]
    badge = {"llm": "LLM", "docker": "DOCKER", "decision": "ROUTER"}.get(kind)

    markup = [
        f'<rect x="{x}" y="{y}" width="{NODE_W}" height="{NODE_H}" rx="18" '
        f'fill="{fill}" stroke="{stroke}" stroke-width="2"/>',
        f'<text x="{x + 22}" y="{y + 28}" class="mono" fill="{title_color}">{escape(name)}</text>',
        f'<text x="{x + 22}" y="{y + 50}" class="desc" fill="{text_color}">{escape(description)}</text>',
    ]

    if badge:
        badge_fill = COLORS["navy"] if kind == "llm" else "rgba(255,255,255,0.18)"
        width = 14 + len(badge) * 7.4
        bx = x + NODE_W - width - 14
        markup += [
            f'<rect x="{bx}" y="{y + 14}" width="{width}" height="20" rx="10" fill="{badge_fill}"/>',
            f'<text x="{bx + width / 2}" y="{y + 28}" class="badge" text-anchor="middle" '
            f'fill="{COLORS["white"]}">{badge}</text>',
        ]

    return "\n".join(markup)


def pill(label: str, cx: float, y: float) -> str:
    width = 96
    return (
        f'<rect x="{cx - width / 2}" y="{y}" width="{width}" height="34" rx="17" fill="{COLORS["navy"]}"/>'
        f'<text x="{cx}" y="{y + 22}" class="badge" text-anchor="middle" fill="{COLORS["white"]}">{label}</text>'
    )


def render() -> tuple[str, set[tuple[str, str]]]:

    positions = layout()
    drawing = Drawing()
    navy, err = COLORS["navy"], COLORS["err"]

    final_x, final_y = positions["final_output"]
    error_x, error_y = positions["error_output"]
    height = final_y + NODE_H + 190

    # ---- Phase brackets -------------------------------------------------
    for label, subtitle, members in GROUPS:
        top = positions[members[0]][1]
        bottom = positions[members[-1]][1] + NODE_H
        drawing.add(
            f'<path d="M262 {top + 6} h-14 v{bottom - top - 12} h14" fill="none" '
            f'stroke="{COLORS["muted"]}" stroke-width="1.6" opacity="0.6"/>'
        )
        middle = (top + bottom) / 2
        drawing.add(f'<text x="232" y="{middle - 2}" class="phase" text-anchor="end">{escape(label)}</text>')
        drawing.add(f'<text x="232" y="{middle + 20}" class="phaseSub" text-anchor="end">{escape(subtitle)}</text>')

    # ---- START ------------------------------------------------------------
    drawing.add(pill("START", CENTER, 140))
    drawing.add(arrow(CENTER, 174, CENTER, positions["project_scanner"][1] - 4, navy))
    drawing.edge("__start__", "project_scanner")

    # ---- Linear conditional edges (continue / fail) -----------------------
    linear = [name for _, _, members in GROUPS for name in members]

    for source, target in zip(linear, linear[1:]):
        sx, sy = positions[source]
        tx, ty = positions[target]
        drawing.add(arrow(CENTER, sy + NODE_H, CENTER, ty - 4, navy))
        drawing.edge(source, target)

    # status = failed -> error_output, drawn as branches onto one rail
    failing = [name for name in linear if name != "docker_build_validator"]

    rail_top = positions[failing[0]][1] + NODE_H / 2

    for name in failing:
        x, y = positions[name]
        cy = y + NODE_H / 2
        drawing.add(
            f'<line x1="{x + NODE_W}" y1="{cy}" x2="{RAIL_X}" y2="{cy}" stroke="{err}" '
            f'stroke-width="1.6" stroke-dasharray="6 5" opacity="0.75"/>'
        )
        drawing.add(f'<circle cx="{RAIL_X}" cy="{cy}" r="4" fill="{err}"/>')
        drawing.edge(name, "error_output")

    drawing.add(
        f'<line x1="{RAIL_X}" y1="{rail_top}" x2="{RAIL_X}" y2="{error_y - 4}" stroke="{err}" '
        f'stroke-width="2.4" stroke-dasharray="6 5" marker-end="url(#arrowErr)"/>'
    )
    drawing.add(
        f'<text x="{RAIL_X + 14}" y="{rail_top + 4}" class="edgeLabel" fill="{err}">status = failed</text>'
    )
    drawing.add(
        f'<text x="{RAIL_X + 14}" y="{rail_top + 22}" class="edgeSub">(fatal error in any stage)</text>'
    )

    # LLM analyzer failure is non-fatal: annotate
    llm_y = positions["llm_analyzer"][1]
    drawing.add(
        f'<text x="{MAIN_X + NODE_W + 18}" y="{llm_y + NODE_H / 2 - 8}" class="edgeSub">LLM errors degrade,</text>'
        f'<text x="{MAIN_X + NODE_W + 18}" y="{llm_y + NODE_H / 2 + 26}" class="edgeSub">pipeline continues</text>'
    )

    # ---- Build loop ---------------------------------------------------------
    gen_y = positions["dockerfile_generator"][1]
    build_y = positions["docker_build_validator"][1]
    eval_y = positions["build_evaluator"][1]
    drawing.edge("docker_build_validator", "build_evaluator")

    # retry: evaluator -> generator (left loop)
    loop_x = MAIN_X - 52
    drawing.add(
        f'<path d="M{MAIN_X} {eval_y + NODE_H / 2} H{loop_x} V{gen_y + NODE_H / 2} H{MAIN_X - 4}" '
        f'fill="none" stroke="{COLORS["sage"]}" stroke-width="2.4" marker-end="url(#arrowSage)"/>'
    )
    drawing.add(
        f'<rect x="{loop_x - 54}" y="{build_y + 8}" width="108" height="50" rx="12" fill="{COLORS["sand"]}"/>'
        f'<text x="{loop_x}" y="{build_y + 29}" class="edgeLabel" text-anchor="middle" fill="{COLORS["sage"]}">retry</text>'
        f'<text x="{loop_x}" y="{build_y + 47}" class="edgeSub" text-anchor="middle">attempt &lt; 3</text>'
    )
    drawing.edge("build_evaluator", "dockerfile_generator")

    # success: evaluator -> final_output
    drawing.add(arrow(CENTER, eval_y + NODE_H, CENTER, final_y - 4, COLORS["ok"], marker="arrowOk"))
    drawing.add(
        f'<text x="{CENTER + 12}" y="{(eval_y + NODE_H + final_y) / 2 + 5}" class="edgeLabel" '
        f'fill="{COLORS["ok"]}">success</text>'
    )
    drawing.edge("build_evaluator", "final_output")

    # give up label on evaluator branch (edge already on rail)
    drawing.add(
        f'<text x="{MAIN_X + NODE_W + 18}" y="{eval_y + NODE_H / 2 - 8}" class="edgeSub">give up: 3 attempts</text>'
        f'<text x="{MAIN_X + NODE_W + 18}" y="{eval_y + NODE_H / 2 + 26}" class="edgeSub">or non-retryable</text>'
    )

    # ---- Outputs and END ----------------------------------------------------
    end_y = final_y + NODE_H + 60
    join_y = end_y - 26
    end_cx = (CENTER + error_x + NODE_W / 2) / 2

    # Both outputs merge, then a single arrow flows into END.
    for name, (x, y) in (("final_output", (final_x, final_y)), ("error_output", (error_x, error_y))):
        cx = x + NODE_W / 2
        drawing.add(
            f'<path d="M{cx} {y + NODE_H} V{join_y} H{end_cx}" '
            f'fill="none" stroke="{navy}" stroke-width="2"/>'
        )
        drawing.edge(name, "__end__")

    drawing.add(arrow(end_cx, join_y, end_cx, end_y - 3, navy))
    drawing.add(pill("END", end_cx, end_y))

    # ---- Nodes on top ---------------------------------------------------------
    for name, (x, y) in positions.items():
        drawing.add(node_box(name, x, y))

    # ---- Header, legend, persistence note -------------------------------------
    header = f"""
<text x="60" y="70" class="title">Self-correcting Dockerfile agent</text>
<text x="60" y="102" class="subtitle">LangGraph · 14 nodes · 27 edges · generated from the compiled graph</text>
"""

    legend_items = [
        ("tool", "Deterministic tool"),
        ("llm", "LLM node (Groq)"),
        ("docker", "Executes Docker"),
        ("decision", "Router / evaluator"),
    ]

    legend = []
    lx, ly = 800, 34

    for index, (kind, label) in enumerate(legend_items):
        fill, stroke = {
            "tool": (COLORS["white"], COLORS["ink"]),
            "llm": (COLORS["teal"], COLORS["ink"]),
            "docker": (COLORS["sage"], COLORS["sage"]),
            "decision": (COLORS["navy"], COLORS["navy"]),
        }[kind]
        x = lx + (index % 2) * 200
        y = ly + (index // 2) * 30
        legend.append(
            f'<rect x="{x}" y="{y}" width="22" height="16" rx="5" fill="{fill}" stroke="{stroke}" stroke-width="1.6"/>'
            f'<text x="{x + 32}" y="{y + 13}" class="legend">{escape(label)}</text>'
        )

    legend.append(
        f'<line x1="{lx}" y1="{ly + 74}" x2="{lx + 22}" y2="{ly + 74}" stroke="{navy}" stroke-width="2"/>'
        f'<text x="{lx + 32}" y="{ly + 79}" class="legend">continue</text>'
        f'<line x1="{lx + 200}" y1="{ly + 74}" x2="{lx + 222}" y2="{ly + 74}" stroke="{err}" '
        f'stroke-width="2" stroke-dasharray="5 4"/>'
        f'<text x="{lx + 232}" y="{ly + 79}" class="legend">conditional: failed</text>'
    )

    note = (
        f'<rect x="60" y="{height - 64}" width="{WIDTH - 120}" height="40" rx="20" fill="{COLORS["panel"]}"/>'
        f'<text x="{WIDTH / 2}" y="{height - 38}" class="note" text-anchor="middle">'
        "PostgreSQL checkpoint after every node  ·  unique thread_id per run  ·  "
        "interrupted runs resume from the last checkpoint</text>"
    )

    fonts = font_face("Manrope", "@fontsource-variable/manrope/files/manrope-latin-wght-normal.woff2")
    fonts += font_face("Instrument Serif", "@fontsource/instrument-serif/files/instrument-serif-latin-400-normal.woff2")

    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH}" height="{height}" viewBox="0 0 {WIDTH} {height}" role="img" aria-labelledby="title desc">
<title id="title">Self-correcting Dockerfile agent (LangGraph)</title>
<desc id="desc">14 nodes and 27 edges: analysis tools, LLM analyzer, planning, and a generate-build-evaluate loop with up to three attempts.</desc>
<defs>
<style>{fonts}
text{{font-family:Manrope,'Segoe UI',Helvetica,Arial,sans-serif}}
.title{{font-family:'Instrument Serif',Georgia,serif;font-size:44px;fill:{COLORS["ink"]}}}
.subtitle{{font-size:16px;fill:{COLORS["muted"]};font-weight:600}}
.mono{{font-family:'JetBrains Mono',Menlo,Consolas,monospace;font-size:16px;font-weight:700}}
.desc{{font-size:13.5px;font-weight:500}}
.badge{{font-size:11px;font-weight:800;letter-spacing:0.08em}}
.phase{{font-family:'Instrument Serif',Georgia,serif;font-size:27px;fill:{COLORS["ink"]}}}
.phaseSub{{font-size:12.5px;font-weight:700;letter-spacing:0.08em;text-transform:uppercase;fill:{COLORS["muted"]}}}
.edgeLabel{{font-size:14px;font-weight:800}}
.edgeSub{{font-size:12.5px;font-weight:600;fill:{COLORS["muted"]}}}
.legend{{font-size:13.5px;font-weight:600;fill:{COLORS["ink"]}}}
.note{{font-size:14px;font-weight:700;fill:{COLORS["ink"]}}}
</style>
<marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="8" markerHeight="8" orient="auto-start-reverse"><path d="M0 0 10 5 0 10z" fill="{navy}"/></marker>
<marker id="arrowErr" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="8" markerHeight="8" orient="auto-start-reverse"><path d="M0 0 10 5 0 10z" fill="{err}"/></marker>
<marker id="arrowOk" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="8" markerHeight="8" orient="auto-start-reverse"><path d="M0 0 10 5 0 10z" fill="{COLORS["ok"]}"/></marker>
<marker id="arrowSage" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="8" markerHeight="8" orient="auto-start-reverse"><path d="M0 0 10 5 0 10z" fill="{COLORS["sage"]}"/></marker>
</defs>
<rect width="{WIDTH}" height="{height}" rx="36" fill="#f6fbfb"/>
<rect x="20" y="128" width="{WIDTH - 40}" height="{height - 212}" rx="30" fill="{COLORS["frame"]}" opacity="0.35"/>
{header}
{''.join(legend)}
{chr(10).join(drawing.parts)}
{note}
</svg>
"""

    return svg, drawing.edges


def main() -> int:

    parser = argparse.ArgumentParser()
    parser.add_argument("--png", action="store_true", help="Also write a PNG (needs Chrome)")
    args = parser.parse_args()

    graph = compile_pipeline().get_graph()
    graph_edges = {(edge.source, edge.target) for edge in graph.edges}
    graph_nodes = {name for name in graph.nodes if not name.startswith("__")}

    if graph_nodes != set(NODES):
        raise SystemExit(f"Node mismatch: {sorted(graph_nodes ^ set(NODES))}")

    svg, drawn_edges = render()

    if drawn_edges != graph_edges:
        raise SystemExit(
            f"Edge mismatch. Missing: {sorted(graph_edges - drawn_edges)} "
            f"Extra: {sorted(drawn_edges - graph_edges)}"
        )

    # Fail on malformed markup instead of producing a broken image.
    import xml.etree.ElementTree as ET
    ET.fromstring(svg)

    OUTPUT.write_text(svg, encoding="utf-8")
    print(f"{OUTPUT.relative_to(ROOT)}: {len(graph_nodes)} nodes, {len(graph_edges)} edges")

    if args.png:
        chrome = shutil.which("google-chrome") or shutil.which("chromium")
        if chrome is None:
            raise SystemExit("Chrome not found for PNG export")

        width, height = (int(value) for value in svg.split('viewBox="0 0 ')[1].split('"')[0].split())
        png = OUTPUT.with_suffix(".png")
        subprocess.run(
            [
                chrome, "--headless=new", "--disable-gpu", "--hide-scrollbars",
                "--force-device-scale-factor=2", f"--window-size={width},{height}",
                f"--screenshot={png}", OUTPUT.as_uri(),
            ],
            check=True,
            capture_output=True,
        )
        print(f"{png.relative_to(ROOT)} written")

    return 0


if __name__ == "__main__":
    sys.exit(main())
