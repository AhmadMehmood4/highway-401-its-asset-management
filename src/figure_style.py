"""Shared look, fixed layout and automatic overlap checks for every generated figure.

Layout: each figure is a fixed-size canvas split into reserved bands, top to bottom:
title, subtitle, legend, plot, x-axis labels, source note. Nothing is placed by tight_layout, so the
same figure has the same geometry every time, whatever the data.

check(fig) renders the figure and reports text that overlaps other text, leaves the canvas, or (for
titles, legends and notes) intrudes into a plotting area. Tests fail on any problem; the refresh prints
a warning instead, so a font difference on another computer cannot stop data processing.
"""

from __future__ import annotations

import textwrap
from dataclasses import dataclass
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.transforms import Bbox  # noqa: E402

# Restrained engineering palette
NAVY = "#1F3864"
TEAL = "#1B7F79"
TEAL_LIGHT = "#8CC7C2"
GREY = "#7F7F7F"
GREY_LIGHT = "#BFBFBF"
GRID = "#E6E6E6"
INK = "#262626"
MUTED = "#595959"
AMBER = "#D08C2E"   # warning
RED = "#B22222"     # critical
GAP_FILL = "#F3E3E3"
UNOBSERVED_FILL = "#EFEFEF"
CRITICALITY = {"High": RED, "Medium": AMBER, "Low": TEAL}

from matplotlib import font_manager as _fm  # noqa: E402

_INSTALLED = {f.name for f in _fm.fontManager.ttflist}
FONT = [f for f in ("Arial", "Liberation Sans", "DejaVu Sans") if f in _INSTALLED] or ["DejaVu Sans"]
plt.rcParams.update({
    "font.family": "sans-serif", "font.sans-serif": FONT, "font.size": 8.5,
    "axes.edgecolor": GREY_LIGHT, "axes.labelcolor": INK, "axes.linewidth": 0.8,
    "axes.spines.top": False, "axes.spines.right": False,
    "xtick.color": MUTED, "ytick.color": MUTED, "xtick.labelsize": 8, "ytick.labelsize": 8,
    "axes.labelsize": 8.5, "legend.fontsize": 8, "svg.fonttype": "none",
})

WIDTH_IN = 7.5           # fits a portrait page or a portfolio column at full size
MARGIN_IN = 0.30         # left edge of title, subtitle, legend and note
TITLE_PT, SUB_PT, NOTE_PT = 12, 8.5, 7


@dataclass
class Frame:
    """Reserved bands, in inches. Plot position is computed, never estimated."""
    fig: plt.Figure
    plot: list[float]    # [left, bottom, width, height] in figure fractions
    legend_y: float      # figure fraction for the legend row's centre
    width: float
    height: float


def text_width_pt(text: str, size: float, weight: str = "normal") -> float:
    """Measured width of a string in points, with the font matplotlib will actually use."""
    from matplotlib.backends.backend_agg import RendererAgg
    from matplotlib.font_manager import FontProperties
    renderer = RendererAgg(10, 10, 72)
    width, _, _ = renderer.get_text_width_height_descent(text, FontProperties(family=FONT, size=size, weight=weight), ismath=False)
    return width


def note_lines(text: str, width_in: float = WIDTH_IN, size: float = NOTE_PT) -> list[str]:
    """Wrap a source note to the space between the margins, measuring each line."""
    limit = (width_in - 2 * MARGIN_IN) * 72
    lines, line = [], ""
    for word in " ".join(text.split()).split(" "):
        trial = f"{line} {word}".strip()
        if line and text_width_pt(trial, size) > limit:
            lines.append(line)
            line = word
        else:
            line = trial
    if line:
        lines.append(line)
    return lines


def frame(title: str, subtitle: str, note: str, plot_h: float = 2.6, left: float = 0.75, right: float = 0.25,
          legend: bool = True, xlabel_h: float = 0.55, width: float = WIDTH_IN) -> Frame:
    """Stack the bands top to bottom; every text is anchored at its top so multi-line text grows downward."""
    lines = note_lines(note, width)
    sub_lines = subtitle.count("\n") + 1 if subtitle else 0
    top_pad, title_h = 0.16, 0.30
    sub_h = 0.17 * sub_lines + 0.06
    legend_h = 0.30 if legend else 0.0
    gap = 0.10
    note_h = 0.125 * len(lines) + 0.16
    height = top_pad + title_h + sub_h + legend_h + gap + plot_h + xlabel_h + note_h
    fig = plt.figure(figsize=(width, height))
    x = MARGIN_IN / width
    y = height - top_pad
    fig.text(x, y / height, title, fontsize=TITLE_PT, fontweight="bold", color=NAVY, ha="left", va="top")
    y -= title_h
    if subtitle:
        fig.text(x, y / height, subtitle, fontsize=SUB_PT, color=MUTED, ha="left", va="top", linespacing=1.35)
    y -= sub_h
    legend_y = (y - legend_h / 2) / height
    y -= legend_h + gap
    bottom = y - plot_h
    plot = [left / width, bottom / height, (width - left - right) / width, plot_h / height]
    fig.text(x, (note_h - 0.08) / height, "\n".join(lines), fontsize=NOTE_PT, color=MUTED, ha="left", va="top", linespacing=1.35)
    return Frame(fig, plot, legend_y, width, height)


def legend_row(fr: Frame, handles: list, labels: list, ncol: int | None = None) -> None:
    """A legend in its own band under the subtitle, never inside the plot."""
    fr.fig.legend(handles, labels, loc="center left", bbox_to_anchor=(MARGIN_IN / fr.width - 0.004, fr.legend_y),
                  ncol=ncol or len(labels), frameon=False, handlelength=1.6, columnspacing=1.6, borderaxespad=0)


def style_axes(ax, grid_axis: str = "y") -> None:
    ax.set_axisbelow(True)
    if grid_axis:
        ax.grid(axis=grid_axis, color=GRID, linewidth=0.7)
    ax.tick_params(length=3, width=0.6)


def save(fig, path: Path, svg: bool = True) -> list[Path]:
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=300)  # fixed canvas: no bbox_inches, so geometry is identical in every export
    out = [path]
    if svg:
        fig.savefig(path.with_suffix(".svg"))
        out.append(path.with_suffix(".svg"))
    plt.close(fig)
    return out


# ---------------------------------------------------------------- overlap checks
def _texts(fig):
    """Every visible, non-empty text artist with a role: 'figure' (titles, notes, legend) or 'axes'."""
    found = []
    for t in fig.texts:
        found.append((t, "figure"))
    for leg in fig.legends:
        found += [(t, "figure") for t in leg.get_texts()]
    for ax in fig.axes:
        items = [ax.title, ax._left_title, ax._right_title, ax.xaxis.label, ax.yaxis.label] + list(ax.texts)
        for axis in (ax.xaxis, ax.yaxis):  # only ticks inside the visible range are drawn
            lo, hi = sorted(axis.get_view_interval())
            span = (hi - lo) or 1
            for tick in axis.get_major_ticks():
                if lo - 1e-9 * span <= tick.get_loc() <= hi + 1e-9 * span:
                    items += [lab for lab in (tick.label1, tick.label2) if lab.get_visible()]
        if ax.get_legend():
            found += [(t, "figure" if ax.get_legend().get_bbox_to_anchor() else "axes") for t in ax.get_legend().get_texts()]
        found += [(t, "axes") for t in items]
    return [(t, role) for t, role in found if t.get_visible() and t.get_text().strip()]


def check(fig, allow_inside: tuple = ()) -> list[str]:
    """Return problems: overlapping text, text off the canvas, figure-level text inside a plot area."""
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    canvas = Bbox.from_bounds(0, 0, *fig.canvas.get_width_height())
    boxes = []
    for t, role in _texts(fig):
        bb = t.get_window_extent(renderer)
        if bb.width > 0 and bb.height > 0:
            boxes.append((t.get_text()[:40].replace("\n", " "), role, bb.padded(-0.5), getattr(t, "qa_group", None)))
    problems = []
    for name, _, bb, _ in boxes:
        if bb.x0 < canvas.x0 - 0.5 or bb.y0 < canvas.y0 - 0.5 or bb.x1 > canvas.x1 + 0.5 or bb.y1 > canvas.y1 + 0.5:
            problems.append(f"off canvas: '{name}'")
    for i in range(len(boxes)):
        for j in range(i + 1, len(boxes)):
            a, b = boxes[i], boxes[j]
            if a[3] is not None and a[3] == b[3]:
                continue
            if a[2].overlaps(b[2]):
                problems.append(f"overlap: '{a[0]}' / '{b[0]}'")
    plots = [ax.get_window_extent(renderer) for ax in fig.axes if ax.get_visible() and ax.axison and getattr(ax, "qa_plot", True)]
    for name, role, bb, _ in boxes:
        if role == "figure" and name not in allow_inside:
            for p in plots:
                if bb.overlaps(p):
                    problems.append(f"in plot area: '{name}'")
    return problems
