#!/usr/bin/env python3
"""Build every diagram in this folder as SVG, and as PNG when cairosvg is installed.

    python docs/diagrams/build_diagrams.py

The SVG is deliberately plain so it looks the same in any viewer: no stylesheet, no
markers, no wrapped text. Every line of text is its own element at a fixed position, and
the script refuses to build if a line would not fit its box or its arrow.
"""

from __future__ import annotations

import math
from pathlib import Path
from xml.sax.saxutils import escape

OUT = Path(__file__).resolve().parent
FONT = "Arial, Helvetica, sans-serif"
INK, MUTED, LINE, RED = "#1f2937", "#64748b", "#475569", "#dc2626"
STYLES = {  # name: (fill, border)
    "plain": ("#ffffff", "#94a3b8"),
    "agent": ("#eef2ff", "#6366f1"),
    "personal": ("#fef3c7", "#d97706"),
    "service": ("#dcfce7", "#16a34a"),
    "open": ("#fee2e2", RED),
    "store": ("#dbeafe", "#2563eb"),
    "local": ("#f1f5f9", "#64748b"),
}


def text_width(text: str, size: float, bold: bool = False) -> float:
    """A generous estimate, so text still fits where the viewer's font is wider."""
    return len(text) * size * (0.60 if bold else 0.55)


class Diagram:
    def __init__(self, name: str, width: int, height: int):
        self.name, self.width, self.height = name, width, height
        self.parts = [f'<rect x="0" y="0" width="{width}" height="{height}" fill="#ffffff"/>']

    def _fit(self, text: str, size: float, bold: bool, room: float) -> None:
        needed = text_width(text, size, bold)
        if needed > room:
            raise ValueError(f"{self.name}: '{text}' needs {needed:.0f}px, has {room:.0f}px")

    def text(self, x, y, s, size=12.5, color=INK, bold=False, anchor="middle"):
        weight = ' font-weight="bold"' if bold else ""
        self.parts.append(f'<text x="{x:.1f}" y="{y:.1f}" font-family="{FONT}" font-size="{size}" '
                          f'fill="{color}" text-anchor="{anchor}"{weight}>{escape(s)}</text>')

    def badge(self, cx, cy, number, color=INK):
        self.parts.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="10" fill="{color}"/>')
        self.text(cx, cy + 4, str(number), size=11.5, color="#ffffff", bold=True)

    def panel(self, x, y, w, h, label):
        self._fit(label, 11, True, w - 36)
        self.parts.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="14" ry="14" '
                          f'fill="#f8fafc" stroke="#cbd5e1" stroke-width="1.5"/>')
        self.text(x + 18, y + 25, label, size=11, color=MUTED, bold=True, anchor="start")

    def box(self, x, y, w, h, title, *subs, style="plain", pill=False, badge=None, sub_color=MUTED):
        fill, border = STYLES[style]
        left = x + (40 if badge else 0)
        room = x + w - left - 24
        self._fit(title, 14, True, room)
        for sub in subs:
            self._fit(sub, 12, sub_color != MUTED, room)
        radius = h / 2 if pill else 10
        self.parts.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{radius}" ry="{radius}" '
                          f'fill="{fill}" stroke="{border}" stroke-width="1.5"/>')
        if badge:
            self.badge(x + 24, y + h / 2, badge)
        cx = (left + x + w) / 2
        top = y + (h - (18 + 16 * len(subs))) / 2
        self.text(cx, top + 14, title, size=14, bold=True)
        for i, sub in enumerate(subs):
            self.text(cx, top + 18 + 16 * i + 12, sub, size=12, color=sub_color, bold=sub_color != MUTED)

    def line(self, points, color=LINE, dashed=False, head=True):
        pts = [list(p) for p in points]
        (x1, y1), (x2, y2) = pts[-2], pts[-1]
        length = math.hypot(x2 - x1, y2 - y1)
        ux, uy = (x2 - x1) / length, (y2 - y1) / length
        if head:
            pts[-1] = [x2 - ux * 6, y2 - uy * 6]  # stop the stroke inside the arrowhead
        path = " ".join(f"{x:.1f},{y:.1f}" for x, y in pts)
        dash = ' stroke-dasharray="6 5"' if dashed else ""
        self.parts.append(f'<polyline points="{path}" fill="none" stroke="{color}" stroke-width="1.6" '
                          f'stroke-linejoin="round"{dash}/>')
        if head:
            bx, by = x2 - ux * 10, y2 - uy * 10
            tri = f"{x2:.1f},{y2:.1f} {bx - uy * 4.5:.1f},{by + ux * 4.5:.1f} {bx + uy * 4.5:.1f},{by - ux * 4.5:.1f}"
            self.parts.append(f'<polygon points="{tri}" fill="{color}"/>')

    def arrow(self, points, label=None, span=None, color=LINE, dashed=False, badge=None):
        """Draw an arrow. The label sits above the last (horizontal) segment, never on the line."""
        self.line(points, color=color, dashed=dashed)
        if label is None:
            return
        lines = [label] if isinstance(label, str) else list(label)
        x1, x2 = span or (points[-2][0], points[-1][0])
        y = points[-1][1]
        for i, s in enumerate(reversed(lines)):
            last_line = i == len(lines) - 1
            extra = 26 if (badge and last_line) else 0
            width = text_width(s, 12.5) + extra
            if width > abs(x2 - x1) - 8:
                raise ValueError(f"{self.name}: label '{s}' needs {width:.0f}px, has {abs(x2 - x1) - 8:.0f}px")
            start = (x1 + x2) / 2 - width / 2
            base = y - 9 - 16 * i
            if extra:
                self.badge(start + 10, base - 4, badge, color=RED if color == RED else INK)
            self.text(start + extra, base, s, color=RED if color == RED else INK, anchor="start")

    def legend(self, x, y, items):
        for style, label in items:
            fill, border = STYLES[style]
            self.parts.append(f'<rect x="{x}" y="{y - 11}" width="14" height="14" rx="3" ry="3" '
                              f'fill="{fill}" stroke="{border}" stroke-width="1.5"/>')
            self.text(x + 21, y, label, size=12, color=MUTED, anchor="start")
            x += 21 + text_width(label, 12) + 26

    def save(self):
        svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{self.width}" height="{self.height}" '
               f'viewBox="0 0 {self.width} {self.height}">\n' + "\n".join(self.parts) + "\n</svg>\n")
        (OUT / f"{self.name}.svg").write_text(svg)
        try:
            import cairosvg
        except ImportError:
            return "svg"
        cairosvg.svg2png(bytestring=svg.encode(), write_to=str(OUT / f"{self.name}.png"), scale=2)
        return "svg + png"


def fan_out(d, x, cy, trunk, targets, right):
    """Three exit points on one box, routed with right angles to three targets."""
    for offset, (target_y, kwargs) in zip((-18, 0, 18), targets):
        y = cy + offset
        points = [(x, y), (right, y)] if target_y == y else [(x, y), (trunk, y), (trunk, target_y), (right, target_y)]
        d.arrow(points, span=(trunk, right), **kwargs)


def blockers_today():
    d = Diagram("blockers-today", 1000, 380)
    d.panel(40, 40, 360, 280, "ENGINEER'S LAPTOP, ON THE CORPORATE NETWORK")
    d.box(90, 150, 260, 80, "Triage agent", "runs on the engineer's own machine", style="agent")
    d.box(740, 48, 220, 64, "ServiceNow", style="personal")
    d.box(740, 158, 220, 64, "Dynatrace", style="personal")
    d.box(740, 268, 220, 64, "AWS Bedrock", "the AI model", style="personal")
    fan_out(d, 350, 190, 470, [(80, {"label": "engineer's browser SSO session"}),
                               (190, {"label": "engineer's personal token"}),
                               (300, {"label": "engineer's personal AWS keys"})], 740)
    d.legend(40, 356, [("personal", "uses the engineer's own login")])
    return d


def blockers_hosted():
    d = Diagram("blockers-hosted", 1290, 400)
    d.box(30, 165, 190, 50, "Engineer's browser", pill=True)
    d.panel(430, 60, 300, 260, "HOSTED IN AWS")
    d.box(460, 150, 240, 80, "Hosted triage agent", "no person signed in, no browser", style="agent")
    d.arrow([(220, 190), (460, 190)], label="corporate SSO sign-in", span=(220, 430), badge=4)
    d.box(1030, 48, 220, 64, "ServiceNow", "BLOCKER", style="open", sub_color=RED)
    d.box(1030, 158, 220, 64, "Dynatrace", style="service")
    d.box(1030, 268, 220, 64, "AWS Bedrock", "the AI model", style="service")
    fan_out(d, 700, 190, 800, [
        (80, {"label": "no approved method yet", "badge": 1, "color": RED, "dashed": True}),
        (190, {"label": "service token", "badge": 2}),
        (300, {"label": "service role", "badge": 3})], 1030)
    d.badge(810, 368, 5)
    d.text(828, 372, "ServiceNow and Dynatrace must accept the service's network address",
           size=12, color=MUTED, anchor="start")
    d.legend(30, 372, [("service", "service-owned login"), ("open", "no agreed path yet")])
    return d


def blockers_unlocks():
    d = Diagram("blockers-unlocks", 1500, 300)
    for y, number, title in ((40, 2, "Dynatrace service token"), (118, 3, "AWS account and role"),
                             (196, 5, "Network check")):
        d.box(30, y, 270, 54, title, badge=number)
    d.line([(300, 67), (350, 67), (350, 145)], head=False)
    d.line([(300, 223), (350, 223), (350, 145)], head=False)
    d.line([(300, 145), (410, 145)])
    d.box(410, 105, 230, 80, "Hosted agent", "without ServiceNow", style="service")
    d.arrow([(640, 145), (850, 145)], label="SSO sign-in", badge=4)
    d.box(850, 105, 210, 80, "Shared by the team", style="service")
    d.arrow([(1060, 145), (1270, 145)], label="ServiceNow decision", badge=1, color=RED)
    d.box(1270, 105, 200, 80, "Full feature set", "same as the laptop version", style="service")
    d.text(30, 282, "The numbers match the table of requests.", size=12, color=MUTED, anchor="start")
    return d


def framework_today():
    d = Diagram("framework-today", 1240, 480)
    d.panel(30, 30, 710, 400, "ENGINEER'S WINDOWS LAPTOP, ON THE CORPORATE NETWORK")
    d.box(60, 180, 120, 48, "Browser", pill=True)
    d.box(220, 164, 220, 80, "Flask web app", "127.0.0.1:5057")
    d.box(490, 154, 220, 100, "Triage agent", "Bedrock Converse tool loop", "about 34 read-only tools", style="agent")
    d.line([(180, 204), (220, 204)])
    d.line([(440, 204), (490, 204)])
    d.box(220, 320, 220, 70, "Chat history, settings", "SQLite file", style="local")
    d.box(490, 320, 220, 70, "Graph + DuckDB index", "built from CSV snapshots", style="local")
    d.line([(330, 244), (330, 320)], head=False)
    d.line([(600, 254), (600, 320)], head=False)
    d.box(1000, 58, 210, 64, "ServiceNow", style="personal")
    d.box(1000, 172, 210, 64, "Dynatrace", style="personal")
    d.box(1000, 286, 210, 64, "Amazon Bedrock", "model + guardrail", style="personal")
    fan_out(d, 710, 204, 800, [(90, {"label": "engineer's browser session"}),
                               (204, {"label": "engineer's personal token"}),
                               (318, {"label": "engineer's AWS keys"})], 1000)
    d.legend(30, 458, [("personal", "uses the engineer's own login"), ("local", "file on the laptop")])
    return d


def framework_target():
    d = Diagram("framework-target", 1560, 540)
    d.box(30, 205, 180, 50, "Engineer's browser", pill=True)
    d.panel(310, 90, 740, 400, "AWS ACCOUNT")
    d.box(340, 190, 230, 80, "UI tier", "Flask on Fargate or App Runner")
    d.arrow([(210, 230), (340, 230)], label="corporate SSO", span=(210, 310))
    d.box(720, 180, 250, 100, "AgentCore Runtime", "agentcore_entrypoint.py", "runs the same agent loop",
          style="agent")
    d.arrow([(570, 230), (720, 230)], label=["InvokeAgentRuntime", "streamed events"])
    d.box(340, 370, 230, 80, "DynamoDB", "chat history and settings", "per user", style="store")
    d.box(640, 370, 190, 80, "S3", "graph + DuckDB", "snapshot", style="store")
    d.box(850, 370, 180, 80, "Secrets Manager", "Dynatrace token", style="service")
    d.line([(455, 270), (455, 370)], head=False)
    d.line([(740, 280), (740, 370)], head=False)
    d.line([(940, 280), (940, 370)], head=False)
    d.box(1310, 78, 220, 64, "Amazon Bedrock", "model + guardrail", style="service")
    d.box(1310, 198, 220, 64, "Dynatrace", style="service")
    d.box(1310, 318, 220, 64, "ServiceNow", "open decision", style="open", sub_color=RED)
    fan_out(d, 970, 230, 1100, [(110, {"label": "service role"}),
                                (230, {"label": "service token"}),
                                (350, {"label": "as the user", "color": RED, "dashed": True})], 1310)
    d.legend(30, 518, [("service", "service-owned login"), ("store", "data store"), ("open", "no agreed path yet")])
    return d


def adapter_flow():
    d = Diagram("adapter-flow", 1320, 130)
    d.box(30, 25, 190, 80, "POST /invocations")
    d.box(290, 25, 260, 80, "agentcore_entrypoint.py", "checks limits, prepares data", style="agent")
    d.box(620, 25, 240, 80, "agent_triage.run_stream()", "unchanged")
    d.box(1050, 25, 240, 80, "SSE stream to the caller")
    d.line([(220, 65), (290, 65)])
    d.line([(550, 65), (620, 65)])
    d.arrow([(860, 65), (1050, 65)], label="events, passed through")
    return d


if __name__ == "__main__":
    for build in (blockers_today, blockers_hosted, blockers_unlocks, framework_today, framework_target, adapter_flow):
        diagram = build()
        print(f"{diagram.name}: {diagram.save()}")
