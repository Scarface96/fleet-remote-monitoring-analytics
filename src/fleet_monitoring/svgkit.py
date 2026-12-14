"""Small, dependency-free SVG chart kit for the project dashboard.

Every chart is drawn as plain SVG so the dashboard renders on GitHub, in any
browser and in print, with nothing to install. Colours follow one palette with
selected light and dark steps; every mark carries a <title> so its value shows
on hover, and docs/index.html adds a styled tooltip and data tables.
"""
from __future__ import annotations

import html
import math
from dataclasses import dataclass, field
from typing import Callable, Sequence

FONT = "system-ui, -apple-system, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif"
WIDTH = 1280
MARGIN = 40
GAP = 20

# Sequential blue ramp (light to dark) for heatmaps; the first three steps take dark text.
RAMP = ["#cce3fd", "#9dc8f7", "#6aabf1", "#338ced", "#2370cd", "#1757ac", "#0e3d7e"]

STYLE = f"""
text {{ font-family: {FONT}; }}
.page {{ fill: #f4f6f9; }}
.card {{ fill: #ffffff; stroke: rgba(11,11,11,0.08); }}
.t1 {{ fill: #191919; }}
.t2 {{ fill: #5f6368; }}
.grid {{ stroke: #e7e7e7; stroke-width: 1; }}
.axis {{ stroke: #c2c2c2; stroke-width: 1; }}
.ref {{ stroke: #666666; stroke-width: 1.5; stroke-dasharray: 6 4; fill: none; }}
.s1 {{ fill: #257de0; }} .s1l {{ stroke: #257de0; }}
.s2 {{ fill: #f47230; }} .s2l {{ stroke: #f47230; }}
.mu {{ fill: #c3c8cf; }} .mul {{ stroke: #aeb4bc; }}
.wash1 {{ fill: #257de0; fill-opacity: 0.10; }}
.wash2 {{ fill: #f47230; fill-opacity: 0.12; }}
.band {{ fill: #191919; fill-opacity: 0.045; }}
.ring {{ stroke: #ffffff; stroke-width: 2; }}
.empty {{ fill: #f0f1f3; }}
.accent {{ fill: #257de0; }}
.hdr {{ fill: url(#hdr); }}
.ht1 {{ fill: #ffffff; }}
.ht2 {{ fill: #cce3fd; }}
.chip {{ fill: #ffffff; fill-opacity: 0.14; }}
.line {{ fill: none; stroke-width: 2; stroke-linejoin: round; stroke-linecap: round; }}
.mark:hover {{ opacity: 0.8; }}
.halo {{ paint-order: stroke; stroke: #ffffff; stroke-width: 4px; stroke-linejoin: round; }}
@media (prefers-color-scheme: dark) {{
  .page {{ fill: #0b0b0b; }}
  .card {{ fill: #191919; stroke: rgba(255,255,255,0.10); }}
  .t1 {{ fill: #efefef; }}
  .t2 {{ fill: #a0a0a0; }}
  .grid {{ stroke: #303030; }}
  .axis {{ stroke: #474747; }}
  .ref {{ stroke: #9c9c9c; }}
  .s1 {{ fill: #338ced; }} .s1l {{ stroke: #338ced; }}
  .s2 {{ fill: #e76624; }} .s2l {{ stroke: #e76624; }}
  .mu {{ fill: #4a4f56; }} .mul {{ stroke: #5c626a; }}
  .wash1 {{ fill: #338ced; }}
  .wash2 {{ fill: #e76624; }}
  .band {{ fill: #ffffff; fill-opacity: 0.06; }}
  .ring {{ stroke: #191919; }}
  .empty {{ fill: #242424; }}
  .accent {{ fill: #338ced; }}
  .halo {{ stroke: #191919; }}
}}
"""


def esc(s) -> str:
    return html.escape(str(s), quote=True)


def text_width(s: str, size: float, weight: int = 400) -> float:
    """Rough width of a string, generous enough for the common sans faces."""
    return len(str(s)) * size * (0.60 if weight >= 600 else 0.56)


def text(x, y, s, size=13, cls="t1", anchor="start", weight=400, baseline=None) -> str:
    extra = f' dominant-baseline="{baseline}"' if baseline else ""
    w = f' font-weight="{weight}"' if weight != 400 else ""
    return (f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" class="{cls}" '
            f'text-anchor="{anchor}"{w}{extra}>{esc(s)}</text>')


def wrap(s: str, size: float, width: float, weight: int = 400) -> list[str]:
    words, lines, cur = str(s).split(), [], ""
    for w in words:
        trial = f"{cur} {w}".strip()
        if text_width(trial, size, weight) > width and cur:
            lines.append(cur)
            cur = w
        else:
            cur = trial
    if cur:
        lines.append(cur)
    return lines


def text_block(x, y, s, size, width, cls="t1", weight=400, leading=1.35) -> tuple[str, float]:
    lines = wrap(s, size, width, weight)
    out = [text(x, y + i * size * leading, line, size, cls, weight=weight) for i, line in enumerate(lines)]
    return "".join(out), len(lines) * size * leading


def tip(*parts) -> str:
    return "<title>" + esc(" · ".join(str(p) for p in parts if p not in (None, ""))) + "</title>"


def nice_ticks(lo: float, hi: float, n: int = 5) -> list[float]:
    if hi <= lo:
        hi = lo + 1
    raw = (hi - lo) / n
    mag = 10 ** math.floor(math.log10(raw))
    step = min((m * mag for m in (1, 2, 2.5, 5, 10) if m * mag >= raw), default=10 * mag)
    start = math.floor(lo / step) * step
    ticks, v = [], start
    while v <= hi + step * 1e-9:
        ticks.append(round(v, 10))
        v += step
    return ticks


def bar_h(x, y, w, h, cls, r=4) -> str:
    """Horizontal bar: square at the baseline, rounded data end."""
    if w <= 0:
        return ""
    r = min(r, w, h / 2)
    return (f'<path class="{cls}" d="M{x:.1f},{y:.1f} h{w - r:.1f} a{r},{r} 0 0 1 {r},{r} '
            f'v{h - 2 * r:.1f} a{r},{r} 0 0 1 {-r},{r} h{-(w - r):.1f} z"/>')


def bar_v(x, y_base, w, h, cls, r=4) -> str:
    """Column: square at the baseline, rounded top."""
    if h <= 0:
        return ""
    r = min(r, h, w / 2)
    top = y_base - h
    return (f'<path class="{cls}" d="M{x:.1f},{y_base:.1f} v{-(h - r):.1f} a{r},{r} 0 0 1 {r},{-r} '
            f'h{w - 2 * r:.1f} a{r},{r} 0 0 1 {r},{r} v{h - r:.1f} z" data-top="{top:.1f}"/>')


def legend(x, y, items: Sequence[tuple[str, str, str]]) -> str:
    """items: (label, class, kind) where kind is 'rect' or 'line'."""
    out, cx = [], x
    for label, cls, kind in items:
        if kind == "line":
            out.append(f'<line x1="{cx}" y1="{y - 4}" x2="{cx + 16}" y2="{y - 4}" class="line {cls}l"/>')
        elif kind == "dash":
            out.append(f'<line x1="{cx}" y1="{y - 4}" x2="{cx + 16}" y2="{y - 4}" class="ref"/>')
        else:
            out.append(f'<rect x="{cx}" y="{y - 10}" width="12" height="12" rx="3" class="{cls}"/>')
        out.append(text(cx + 22, y, label, 12, "t2"))
        cx += 22 + text_width(label, 12) + 22
    return "".join(out)


# ---------------------------------------------------------------- charts
# Each chart function takes the plot box (x, y, w, h) and returns SVG.

def hbars(x, y, w, h, rows, xmax=None, fmt=lambda v: f"{v}", label_w=150, ref=None,
          thickness=20) -> str:
    """rows: dicts with label, value, cls (s1/s2/mu), optional note (shown in tooltip)."""
    n = len(rows)
    xmax = xmax or max(r["value"] for r in rows) * 1.15
    plot_w = w - label_w - 64
    slot = h / n
    t = min(thickness, slot * 0.7)
    out = [f'<line x1="{x + label_w:.1f}" y1="{y}" x2="{x + label_w:.1f}" y2="{y + h}" class="axis"/>']
    labels = []
    for i, r in enumerate(rows):
        cy = y + slot * i + slot / 2
        bw = plot_w * r["value"] / xmax
        out.append(text(x + label_w - 10, cy + 4.5, r["label"], 13, "t1", "end"))
        out.append(f'<g class="mark">{tip(r["label"], fmt(r["value"]), r.get("note"))}'
                   f'<rect x="{x + label_w}" y="{cy - slot / 2:.1f}" width="{plot_w + 60:.1f}" '
                   f'height="{slot:.1f}" fill="transparent"/>'
                   f'{bar_h(x + label_w, cy - t / 2, bw, t, r.get("cls", "s1"))}</g>')
        labels.append(text(x + label_w + bw + 8, cy + 4.5, fmt(r["value"]), 13, "t1 halo",
                           weight=600 if r.get("cls") == "s2" else 400))
    if ref:
        rx = x + label_w + plot_w * ref[0] / xmax
        out.append(f'<line x1="{rx:.1f}" y1="{y - 6}" x2="{rx:.1f}" y2="{y + h}" class="ref"/>')
        out.append(text(rx, y - 12, ref[1], 11.5, "t2", "middle"))
    return "".join(out + labels)


def grouped_hbars(x, y, w, h, cats, series, xmax, fmt, label_w=150, thickness=16) -> str:
    """series: list of (name, cls, values)."""
    n, k = len(cats), len(series)
    plot_w = w - label_w - 64
    slot = h / n
    t = min(thickness, slot * 0.8 / k - 2)
    out = [f'<line x1="{x + label_w:.1f}" y1="{y}" x2="{x + label_w:.1f}" y2="{y + h}" class="axis"/>']
    for i, cat in enumerate(cats):
        top = y + slot * i + (slot - (t * k + 2 * (k - 1))) / 2
        out.append(text(x + label_w - 10, top + (t * k + 2 * (k - 1)) / 2 + 4.5, cat, 13, "t1", "end"))
        for j, (name, cls, vals) in enumerate(series):
            by = top + j * (t + 2)
            bw = plot_w * vals[i] / xmax
            out.append(f'<g class="mark">{tip(cat, name, fmt(vals[i]))}'
                       f'{bar_h(x + label_w, by, bw, t, cls)}</g>')
            out.append(text(x + label_w + bw + 8, by + t / 2 + 4.5, fmt(vals[i]), 12.5, "t1 halo"))
    return "".join(out)


def stacked_hbars(x, y, w, h, rows, label_w=150, thickness=20, end_fmt=None) -> str:
    """rows: dicts with label and parts [(value, cls, name)]; bars fill to the row total."""
    n = len(rows)
    plot_w = w - label_w - 70
    slot = h / n
    t = min(thickness, slot * 0.7)
    tmax = max(sum(p[0] for p in r["parts"]) for r in rows)
    out = []
    for i, r in enumerate(rows):
        cy = y + slot * i + slot / 2
        out.append(text(x + label_w - 10, cy + 4.5, r["label"], 13, "t1", "end"))
        cx = x + label_w
        total = sum(p[0] for p in r["parts"])
        for v, cls, name in r["parts"]:
            pw = plot_w * v / tmax
            if pw <= 0:
                continue
            seg_w = max(pw - 2, 1)
            out.append(f'<g class="mark">{tip(r["label"], f"{name}: {v} of {total}")}'
                       f'<rect x="{cx:.1f}" y="{cy - t / 2:.1f}" width="{seg_w:.1f}" height="{t}" rx="4" '
                       f'class="{cls}"/></g>')
            cx += pw
        if end_fmt:
            out.append(text(cx + 6, cy + 4.5, end_fmt(r), 13, "t1"))
    return "".join(out)


def columns(x, y, w, h, cats, values, classes, fmt, ymax=None, yfmt=None, sub=None,
            thickness=56) -> str:
    n = len(cats)
    ymax = ymax or max(values) * 1.18
    left = 44
    plot_w = w - left
    base = y + h - (40 if sub else 24)
    plot_h = base - y
    ticks = nice_ticks(0, ymax, 4)
    out = []
    for tv in ticks:
        if tv > ymax:
            continue
        ty = base - plot_h * tv / ymax
        out.append(f'<line x1="{x + left}" y1="{ty:.1f}" x2="{x + w}" y2="{ty:.1f}" class="grid"/>')
        out.append(text(x + left - 8, ty + 4, (yfmt or fmt)(tv), 11.5, "t2", "end"))
    slot = plot_w / n
    bw = min(thickness, slot * 0.6)
    for i, (c, v) in enumerate(zip(cats, values)):
        cx = x + left + slot * i + slot / 2
        bh = plot_h * v / ymax
        out.append(f'<g class="mark">{tip(c, fmt(v), sub[i] if sub else None)}'
                   f'<rect x="{cx - slot / 2:.1f}" y="{y}" width="{slot:.1f}" height="{plot_h:.1f}" fill="transparent"/>'
                   f'{bar_v(cx - bw / 2, base, bw, bh, classes[i])}</g>')
        out.append(text(cx, base - bh - 8, fmt(v), 13, "t1 halo", "middle",
                        weight=600 if classes[i] == "s2" else 400))
        out.append(text(cx, base + 17, c, 12.5, "t1", "middle"))
        if sub:
            out.append(text(cx, base + 33, sub[i], 11.5, "t2", "middle"))
    out.append(f'<line x1="{x + left}" y1="{base}" x2="{x + w}" y2="{base}" class="axis"/>')
    return "".join(out)


@dataclass
class Series:
    name: str
    values: list  # None for a gap
    cls: str = "s1"
    area: bool = False
    end_label: str | None = None


def lines(x, y, w, h, xlabels, series: Sequence[Series], ymin, ymax, yfmt, tip_fmt,
          refs=(), vmarks=(), bands=(), xtick_every=1, left=52, right=96, ref_labels="end") -> str:
    """Line chart on one y-axis. refs: (value, label); vmarks: (index, label[, side, dy]);
    bands: (i0, i1, label)."""
    n = len(xlabels)
    plot_w = w - left - right
    base = y + h - 24
    plot_h = base - y
    px = lambda i: x + left + (plot_w * i / (n - 1) if n > 1 else plot_w / 2)  # noqa: E731
    py = lambda v: base - plot_h * (v - ymin) / (ymax - ymin)  # noqa: E731
    out = []
    for i0, i1, label in bands:
        out.append(f'<rect x="{px(i0):.1f}" y="{y}" width="{px(i1) - px(i0):.1f}" height="{plot_h}" class="band"/>')
        out.append(text((px(i0) + px(i1)) / 2, y + 14, label, 11.5, "t2", "middle"))
    for tv in nice_ticks(ymin, ymax, 4):
        if tv < ymin - 1e-9 or tv > ymax + 1e-9:
            continue
        out.append(f'<line x1="{x + left}" y1="{py(tv):.1f}" x2="{x + left + plot_w}" y2="{py(tv):.1f}" class="grid"/>')
        out.append(text(x + left - 8, py(tv) + 4, yfmt(tv), 11.5, "t2", "end"))
    out.append(f'<line x1="{x + left}" y1="{base}" x2="{x + left + plot_w}" y2="{base}" class="axis"/>')
    for i, lab in enumerate(xlabels):
        if lab and i % xtick_every == 0:
            out.append(text(px(i), base + 17, lab, 11.5, "t2", "middle"))
    for s in series:
        pts = [(px(i), py(v)) for i, v in enumerate(s.values) if v is not None]
        if s.area and pts:
            d = f"M{pts[0][0]:.1f},{base} " + " ".join(f"L{a:.1f},{b:.1f}" for a, b in pts) + f" L{pts[-1][0]:.1f},{base} Z"
            out.append(f'<path d="{d}" class="wash{s.cls[-1]}"/>')
    for v, label in refs:
        out.append(f'<line x1="{x + left}" y1="{py(v):.1f}" x2="{x + left + plot_w}" y2="{py(v):.1f}" class="ref"/>')
        if ref_labels == "end":
            out.append(text(x + left + plot_w + 8, py(v) + 4, label, 11.5, "t2"))
        else:
            out.append(text(x + left + 6, py(v) - 6, label, 11.5, "t2 halo"))
    for vm in vmarks:
        i, label = vm[0], vm[1]
        side = vm[2] if len(vm) > 2 else "right"
        dy = vm[3] if len(vm) > 3 else 12
        out.append(f'<line x1="{px(i):.1f}" y1="{y}" x2="{px(i):.1f}" y2="{base}" class="ref"/>')
        if side == "right":
            out.append(text(px(i) + 6, y + dy, label, 11.5, "t2 halo"))
        else:
            out.append(text(px(i) - 6, y + dy, label, 11.5, "t2 halo", "end"))
    for s in series:
        pts = [(px(i), py(v)) for i, v in enumerate(s.values) if v is not None]
        d = "M" + " L".join(f"{a:.1f},{b:.1f}" for a, b in pts)
        out.append(f'<path d="{d}" class="line {s.cls}l"/>')
        ex, ey = pts[-1]
        out.append(f'<circle cx="{ex:.1f}" cy="{ey:.1f}" r="4.5" class="{s.cls} ring"/>')
        if s.end_label:
            out.append(text(ex + 10, ey + 4.5, s.end_label, 12.5, "t1", weight=600))
    # hover columns: one hit target per x, listing every series
    step = plot_w / max(n - 1, 1)
    for i, lab in enumerate(xlabels):
        vals = [f"{s.name} {tip_fmt(s.values[i])}" for s in series if s.values[i] is not None]
        out.append(f'<rect class="hit" x="{px(i) - step / 2:.1f}" y="{y}" width="{step:.1f}" '
                   f'height="{plot_h}" fill="transparent">{tip(lab or f"#{i}", *vals)}</rect>')
    return "".join(out)


def heatmap(x, y, w, h, rows, cols, matrix, fmt, vmin, vmax, row_w=140, col_h=34,
            col_sub=None, tip_fmt=None) -> str:
    """matrix[r][c] may be None (shown empty). Darker means larger."""
    nr, nc = len(rows), len(cols)
    cw = (w - row_w) / nc
    ch = (h - col_h) / nr
    out = []
    for j, c in enumerate(cols):
        cx = x + row_w + cw * j + cw / 2
        out.append(text(cx, y + (14 if col_sub else 20), c, 12.5, "t1", "middle"))
        if col_sub:
            out.append(text(cx, y + 29, col_sub[j], 11, "t2", "middle"))
    for i, r in enumerate(rows):
        ry = y + col_h + ch * i
        out.append(text(x + row_w - 10, ry + ch / 2 + 4.5, r, 12.5, "t1", "end"))
        for j, c in enumerate(cols):
            v = matrix[i][j]
            cx = x + row_w + cw * j
            if v is None:
                out.append(f'<rect x="{cx + 1:.1f}" y="{ry + 1:.1f}" width="{cw - 2:.1f}" height="{ch - 2:.1f}" rx="4" class="empty"/>')
                continue
            k = 0 if vmax == vmin else (v - vmin) / (vmax - vmin)
            step = min(len(RAMP) - 1, max(0, int(round(k * (len(RAMP) - 1)))))
            ink = "#0b0b0b" if step <= 2 else "#ffffff"
            out.append(f'<g class="mark">{tip(r, c, (tip_fmt or fmt)(v))}'
                       f'<rect x="{cx + 1:.1f}" y="{ry + 1:.1f}" width="{cw - 2:.1f}" height="{ch - 2:.1f}" rx="4" fill="{RAMP[step]}"/>'
                       f'<text x="{cx + cw / 2:.1f}" y="{ry + ch / 2 + 4.5:.1f}" font-size="12.5" text-anchor="middle" '
                       f'fill="{ink}">{esc(fmt(v))}</text></g>')
    return "".join(out)


def ramp_key(x, y, lo_label, hi_label, w=140) -> str:
    seg = w / len(RAMP)
    out = [text(x - 8, y + 9, lo_label, 11, "t2", "end")]
    for i, c in enumerate(RAMP):
        out.append(f'<rect x="{x + i * seg:.1f}" y="{y}" width="{seg - 2:.1f}" height="12" rx="2" fill="{c}"/>')
    out.append(text(x + w + 6, y + 9, hi_label, 11, "t2"))
    return "".join(out)


def table(x, y, w, h, headers, rows, aligns, widths) -> str:
    out = []
    row_h = min(30, (h - 26) / max(len(rows), 1))
    cx = x
    pos = []
    for hd, al, cw in zip(headers, aligns, widths):
        tx = cx if al == "start" else cx + cw
        pos.append(tx)
        out.append(text(tx, y + 12, hd, 11.5, "t2", al, weight=600))
        cx += cw
    out.append(f'<line x1="{x}" y1="{y + 22}" x2="{x + sum(widths)}" y2="{y + 22}" class="axis"/>')
    for i, row in enumerate(rows):
        ry = y + 26 + row_h * i + row_h / 2 + 4.5
        for v, al, tx in zip(row, aligns, pos):
            out.append(text(tx, ry, v, 12.5, "t1", al))
        out.append(f'<line x1="{x}" y1="{y + 26 + row_h * (i + 1):.1f}" x2="{x + sum(widths)}" '
                   f'y2="{y + 26 + row_h * (i + 1):.1f}" class="grid"/>')
    return "".join(out)


# ---------------------------------------------------------------- page

@dataclass
class Card:
    title: str
    subtitle: str
    draw: Callable[[float, float, float, float], str]
    height: float = 260
    span: int = 1
    legend: Sequence[tuple[str, str, str]] = ()
    data: tuple | None = None  # (headers, rows) for the HTML data table


@dataclass
class Dashboard:
    title: str
    subtitle: str
    chips: Sequence[str]
    kpis: Sequence[tuple[str, str, str]]  # label, value, note
    hero_value: str
    hero_text: str
    cards: Sequence[Card]
    actions: Sequence[str]
    footer: str
    rows: list = field(default_factory=list)

    def svg(self) -> str:
        W, M = WIDTH, MARGIN
        body: list[str] = []
        y = 0
        # header band
        body.append(f'<rect x="0" y="0" width="{W}" height="150" class="hdr"/>')
        body.append(text(M, 58, self.title, 30, "ht1", weight=700))
        body.append(text(M, 88, self.subtitle, 15, "ht2"))
        cx = M
        for chip in self.chips:
            cw = text_width(chip, 12) + 22
            body.append(f'<rect x="{cx}" y="106" width="{cw:.1f}" height="24" rx="12" class="chip"/>')
            body.append(text(cx + cw / 2, 122, chip, 12, "ht1", "middle"))
            cx += cw + 8
        y = 150 + 28
        # KPI tiles
        n = len(self.kpis)
        tw = (W - 2 * M - (n - 1) * GAP) / n
        for i, (label, value, note) in enumerate(self.kpis):
            tx = M + i * (tw + GAP)
            body.append(f'<rect x="{tx:.1f}" y="{y}" width="{tw:.1f}" height="112" rx="12" class="card"/>')
            body.append(text(tx + 20, y + 30, label, 13, "t2"))
            body.append(text(tx + 20, y + 72, value, 34, "t1", weight=650))
            body.append(text(tx + 20, y + 96, note, 12, "t2"))
        y += 112 + GAP
        # hero finding
        hero_h = 124
        body.append(f'<rect x="{M}" y="{y}" width="{W - 2 * M}" height="{hero_h}" rx="12" class="card"/>')
        body.append(f'<rect x="{M}" y="{y}" width="6" height="{hero_h}" rx="3" class="accent"/>')
        body.append(text(M + 32, y + 30, "Key finding", 12.5, "t2", weight=600))
        body.append(text(M + 32, y + 92, self.hero_value, 60, "t1", weight=700))
        hx = M + 32 + text_width(self.hero_value, 60, 700) + 28
        block, bh = text_block(hx, 0, self.hero_text, 19, W - M - 28 - hx)
        body.append(f'<g transform="translate(0,{y + hero_h / 2 + 6 - bh / 2 + 10:.1f})">{block}</g>')
        y += hero_h + GAP
        # cards, laid out in rows of two (span 2 takes a whole row)
        cw2 = (W - 2 * M - GAP) / 2
        i = 0
        cards = list(self.cards)
        while i < len(cards):
            row = [cards[i]] if cards[i].span == 2 or i + 1 >= len(cards) else [cards[i], cards[i + 1]]
            if len(row) == 2 and row[1].span == 2:
                row = [cards[i]]
            has_leg = any(c.legend for c in row)
            rh = max(c.height for c in row) + 84 + (26 if has_leg else 0)
            cx = M
            for c in row:
                cw = W - 2 * M if c.span == 2 or len(row) == 1 else cw2
                body.append(f'<rect x="{cx:.1f}" y="{y}" width="{cw:.1f}" height="{rh}" rx="12" class="card"/>')
                body.append(text(cx + 24, y + 34, c.title, 17, "t1", weight=650))
                body.append(text(cx + 24, y + 56, c.subtitle, 13, "t2"))
                top = y + 76
                if c.legend:
                    body.append(legend(cx + 24, y + 84, c.legend))
                if has_leg:
                    top += 26
                body.append(c.draw(cx + 24, top, cw - 48, c.height - 4))
                cx += cw + GAP
            y += rh + GAP
            i += len(row)
        # actions
        if self.actions:
            col_w = (W - 2 * M - 48 - (len(self.actions) - 1) * 24) / len(self.actions)
            blocks, max_h = [], 0
            for a in self.actions:
                b, bh = text_block(0, 0, a, 13.5, col_w - 34)
                blocks.append(b)
                max_h = max(max_h, bh)
            ah = 70 + max_h + 12
            body.append(f'<rect x="{M}" y="{y}" width="{W - 2 * M}" height="{ah:.1f}" rx="12" class="card"/>')
            body.append(text(M + 24, y + 34, "What I would do next", 17, "t1", weight=650))
            for k, b in enumerate(blocks):
                ax = M + 24 + k * (col_w + 24)
                body.append(f'<circle cx="{ax + 11}" cy="{y + 63}" r="11" class="accent"/>')
                body.append(text(ax + 11, y + 67.5, str(k + 1), 12, "ht1", "middle", weight=700))
                body.append(f'<g transform="translate({ax + 34},{y + 68})">{b}</g>')
            y += ah + GAP
        body.append(text(M, y + 14, self.footer, 12, "t2"))
        H = y + 40
        defs = ('<defs><linearGradient id="hdr" x1="0" y1="0" x2="1" y2="1">'
                '<stop offset="0" stop-color="#0e3d7e"/><stop offset="1" stop-color="#1b64be"/>'
                '</linearGradient></defs>')
        return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H:.0f}" '
                f'viewBox="0 0 {W} {H:.0f}" role="img" aria-label="{esc(self.title)} dashboard">'
                f'<title>{esc(self.title)}</title><style>{STYLE}</style>{defs}'
                f'<rect x="0" y="0" width="{W}" height="{H:.0f}" class="page"/>'
                + "".join(body) + "</svg>")

    def html(self, repo_url: str) -> str:
        svg = self.svg()
        tables = []
        for c in self.cards:
            if not c.data:
                continue
            headers, rows = c.data
            th = "".join(f"<th>{esc(h)}</th>" for h in headers)
            trs = "".join("<tr>" + "".join(f"<td>{esc(v)}</td>" for v in r) + "</tr>" for r in rows)
            tables.append(f"<details><summary>{esc(c.title)}</summary>"
                          f"<table><thead><tr>{th}</tr></thead><tbody>{trs}</tbody></table></details>")
        return PAGE.format(title=esc(self.title), svg=svg, tables="".join(tables),
                           repo=esc(repo_url), desc=esc(self.subtitle))


PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title} dashboard</title>
<meta name="description" content="{desc}">
<style>
  :root {{ color-scheme: light dark; }}
  body {{ margin: 0; background: #f4f6f9; color: #191919;
         font-family: system-ui, -apple-system, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif; }}
  .wrap {{ max-width: 1280px; margin: 0 auto; }}
  svg {{ display: block; width: 100%; height: auto; }}
  .extra {{ padding: 0 40px 40px; font-size: 14px; }}
  .extra h2 {{ font-size: 17px; margin: 0 0 8px; }}
  .extra p {{ color: #5f6368; margin: 0 0 16px; }}
  details {{ background: #fff; border: 1px solid rgba(11,11,11,.08); border-radius: 12px;
            margin: 0 0 10px; padding: 12px 18px; }}
  summary {{ cursor: pointer; font-weight: 600; }}
  table {{ border-collapse: collapse; margin-top: 10px; font-variant-numeric: tabular-nums; }}
  th, td {{ padding: 5px 14px 5px 0; text-align: left; border-bottom: 1px solid #e7e7e7; }}
  th {{ color: #5f6368; font-weight: 600; }}
  a {{ color: #2370cd; }}
  #tip {{ position: fixed; pointer-events: none; display: none; max-width: 280px; z-index: 9;
         background: #191919; color: #efefef; font-size: 13px; line-height: 1.45;
         padding: 8px 11px; border-radius: 8px; box-shadow: 0 6px 18px rgba(0,0,0,.18); }}
  #tip b {{ display: block; font-size: 14px; }}
  @media (prefers-color-scheme: dark) {{
    body {{ background: #0b0b0b; color: #efefef; }}
    details {{ background: #191919; border-color: rgba(255,255,255,.10); }}
    th {{ color: #a0a0a0; }} th, td {{ border-color: #303030; }}
    .extra p {{ color: #a0a0a0; }}
    a {{ color: #6aabf1; }}
    #tip {{ background: #efefef; color: #191919; }}
  }}
</style>
</head>
<body>
<div class="wrap">
{svg}
<div class="extra">
  <h2>Data behind each chart</h2>
  <p>Every value in the charts, as a table. Source code, SQL and tests: <a href="{repo}">{repo}</a></p>
  {tables}
</div>
</div>
<div id="tip" role="tooltip"></div>
<script>
(function () {{
  var tipEl = document.getElementById('tip');
  function show(e, t) {{
    var parts = t.textContent.split(' \\u00b7 ');
    tipEl.textContent = '';
    var head = document.createElement('b');
    head.textContent = parts.shift();
    tipEl.appendChild(head);
    parts.forEach(function (p) {{
      var d = document.createElement('div'); d.textContent = p; tipEl.appendChild(d);
    }});
    tipEl.style.display = 'block';
    move(e);
  }}
  function move(e) {{
    var x = e.clientX + 14, y = e.clientY + 14;
    var r = tipEl.getBoundingClientRect();
    if (x + r.width > window.innerWidth - 8) x = e.clientX - r.width - 14;
    if (y + r.height > window.innerHeight - 8) y = e.clientY - r.height - 14;
    tipEl.style.left = x + 'px'; tipEl.style.top = y + 'px';
  }}
  document.querySelectorAll('svg .mark, svg .hit').forEach(function (el) {{
    var t = el.querySelector(':scope > title');
    if (!t) return;
    t = {{ textContent: t.textContent }};
    el.querySelector(':scope > title').remove();
    el.setAttribute('tabindex', '0');
    el.addEventListener('pointerenter', function (e) {{ show(e, t); }});
    el.addEventListener('pointermove', move);
    el.addEventListener('pointerleave', function () {{ tipEl.style.display = 'none'; }});
    el.addEventListener('focus', function () {{
      var b = el.getBoundingClientRect();
      show({{ clientX: b.left + b.width / 2, clientY: b.top }}, t);
    }});
    el.addEventListener('blur', function () {{ tipEl.style.display = 'none'; }});
  }});
}})();
</script>
</body>
</html>
"""
