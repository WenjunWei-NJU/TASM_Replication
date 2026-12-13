"""Redraw manuscript Figure 4 from the certified primary strategy table.

Run `python draw_figure_4.py` with Arial installed and matplotlib, pandas,
and Pillow available. The input CSV is the unchanged Stage 7A export
of the primary Phase 3 registry. The final artwork includes later PowerPoint edits.
"""

import argparse
from pathlib import Path

import matplotlib as mpl
import pandas as pd
from matplotlib import font_manager

mpl.use("Agg")
from matplotlib import pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.patches import Patch
from matplotlib.transforms import offset_copy


HERE = Path(__file__).resolve().parent
AGES = (4, 6, 8)
GAIN, ADDED, DISPLACED = "#4E6A80", "#8FA79B", "#A69AB3"
AUX, INK = "#A5AEB4", "#22292E"
EVEN_SLOTS = (0, 2, 4, 6, 8, 10)
FIGURE_WIDTH = 5695315 / 914400  # Original manuscript placement width in inches.
DOT_SIZE = 3.6
DOT_OFFSET = 4.0  # Points above the zero line, independent of the bar scale.
DOT_STEP = 5.2   # Points between the centers of vertically stacked dots.


def load_strategies(path):
    return validate_strategies(pd.read_csv(path))


def validate_strategies(table):
    frame = table.set_index("strategy")
    assert frame.index.is_unique
    baseline = frame.loc[["Q12_late"]]
    assert len(frame) == 31
    assert frame["sample"].eq("full_2006_2018").all()
    assert frame[["h", "k", "threshold_pct"]].eq([7, 10, 10]).all().all()
    assert frame[["cohorts", "used", "mature_n"]].eq([13, 130, 130]).all().all()
    assert frame.index[frame["early_limit"].eq(0)].tolist() == ["Q12_late"]
    assert baseline[["early_age", "E", "hits", "new_hits", "displaced_hits"]].values.tolist() == [
        [12, 0, 118, 0, 0],
    ]
    assert frame["E"].eq((12 - frame["early_age"]) * frame["early_hits"]).all()
    assert frame["hits"].eq(baseline["hits"].item() + frame["new_hits"] - frame["displaced_hits"]).all()

    # The same registry row is drawn at the origin in all three columns.
    series = {}
    for age in AGES:
        staged = frame.loc[frame["early_age"].eq(age)].sort_values("early_limit")
        assert staged["early_limit"].tolist() == list(range(1, 11))
        series[age] = pd.concat([baseline, staged])
    assert series[8].loc[["Q8_E6", "Q8_E7"], ["E", "displaced_hits"]].values.tolist() == [
        [296, 0], [332, 2],
    ]
    return series


def set_style():
    mac_fonts = Path("/System/Library/Fonts/Supplemental")
    for name in ("Arial.ttf", "Arial Bold.ttf"):
        path = mac_fonts / name
        if path.is_file():
            font_manager.fontManager.addfont(path)
    for weight in ("normal", "bold"):
        font_manager.findfont(font_manager.FontProperties(family="Arial", weight=weight),
                              fallback_to_default=False)

    mpl.rcParams.update({
        "font.family": "Arial",
        "font.size": 8,
        "axes.labelsize": 8,
        "axes.labelcolor": INK,
        "axes.edgecolor": "#78838A",
        "axes.linewidth": 0.55,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "xtick.color": INK,
        "ytick.color": INK,
        "xtick.major.width": 0.55,
        "ytick.major.width": 0.55,
        "xtick.major.size": 2.5,
        "ytick.major.size": 2.5,
        "xtick.major.pad": 3,
        "ytick.major.pad": 3,
        "text.color": INK,
        "legend.frameon": False,
        "figure.facecolor": "white",
        "axes.facecolor": "white",
        "savefig.facecolor": "white",
        "pdf.fonttype": 42,
        "svg.fonttype": "none",
    })


def draw_figure(series):
    fig, axes = plt.subplots(
        2, 3, sharex="col", sharey="row", figsize=(FIGURE_WIDTH, 3.69),
        gridspec_kw={"height_ratios": [1.12, 1]},
    )
    fig.subplots_adjust(left=0.131, right=0.987, bottom=0.177, top=0.897,
                        hspace=0.22, wspace=0.15)
    top, bottom = axes
    # Add 6 pt of row separation while holding both the upper axes and the
    # bottom tick-label baseline fixed.
    row_clearance = 6 / (72 * fig.get_figheight())
    for ax in bottom:
        bounds = ax.get_position()
        ax.set_position([bounds.x0, bounds.y0, bounds.width, bounds.height - row_clearance])

    tags = [
        ax.annotate(f"({letter})", (0, 1), xycoords="axes fraction",
                    xytext=(0, 5), textcoords="offset points",
                    va="bottom", fontsize=9.5, fontweight="bold")
        for ax, letter in zip(axes.flat, "abcdef")
    ]

    for age, gain_ax, members_ax in zip(AGES, top, bottom):
        rows = series[age]
        slots = rows["early_limit"]
        gain_ax.set_title(f"Q{age}", pad=5, fontsize=9.5, fontweight="bold")
        gain_ax.plot(slots, rows["E"], color=GAIN, lw=1.25, marker="o",
                     ms=2.8, markeredgewidth=0, zorder=3)
        gain_ax.set(ylim=(-12, 512), yticks=range(0, 501, 100))
        gain_ax.tick_params(axis="x", labelbottom=False)

        members_ax.axhline(0, color=AUX, lw=0.65, zorder=2)
        members_ax.bar(slots, -rows["displaced_hits"], color=DISPLACED, width=0.67,
                       linewidth=0, zorder=3)
        members_ax.set(xlim=(-0.55, 10.55), ylim=(-69, 13),
                       yticks=[-60, -40, -20, 0], xticks=EVEN_SLOTS)
        members_ax.spines["left"].set_bounds(-69, 0)
        # Use the slot coordinate and displace each dot by a physical offset
        # from zero. The count band has no numerical y scale.
        for level in range(int(rows["new_hits"].max())):
            added_at_slots = slots[rows["new_hits"].gt(level)]
            dot_row = offset_copy(members_ax.transData, fig=fig,
                                  y=DOT_OFFSET + level * DOT_STEP, units="points")
            members_ax.plot(added_at_slots, [0] * len(added_at_slots),
                            transform=dot_row, ls="none", marker="o",
                            color=ADDED, ms=DOT_SIZE, markeredgewidth=0, zorder=4)

    top[0].set_ylabel("Early-review gain\n(field–year quarters)")
    bottom[0].set_ylabel("Displaced members\nrelative to Q12")
    # Center both y titles on the same vertical line.
    fig.align_ylabels(axes[:, 0])

    gain_ax, members_ax = top[-1], bottom[-1]
    for slots, strategy, x_offset, gain_offset, align in (
        (6, "Q8_E6", -3.5, 5.5, "right"),
        (7, "Q8_E7", 3.5, 12, "left"),
    ):
        row = series[8].loc[strategy]
        for ax in (gain_ax, members_ax):
            ax.axvline(slots, color=AUX, lw=0.55, linestyle=(0, (3, 2.5)), zorder=1)
        gain_ax.plot(slots, row.E, color=GAIN, marker="o", ms=4.5,
                     markerfacecolor="white", markeredgewidth=0.95, zorder=4)
        gain_ax.annotate(f"{row.E:d}", (slots, row.E), xytext=(x_offset, gain_offset),
                         textcoords="offset points", ha=align, va="bottom",
                         fontweight="bold", color=GAIN, zorder=5)
        displaced = row.displaced_hits
        label = f"−{displaced:d}" if displaced else "0"
        members_ax.annotate(label, (slots, 0), xytext=(x_offset, 2.8),
                            textcoords="offset points", ha=align, va="bottom",
                            fontweight="bold", zorder=5)
    members_ax.set_xticks([0, 2, 4, 6, 7, 8, 10])
    for label in members_ax.get_xticklabels():
        if label.get_text() in {"6", "7"}:
            label.set_fontweight("bold")

    center = (fig.subplotpars.left + fig.subplotpars.right) / 2
    fig.supxlabel("Early review slots per cohort", x=center, y=0.079, fontsize=8)
    handles = [
        Line2D([], [], label="Early-review gain", color=GAIN, lw=1.25,
               marker="o", ms=2.8, markeredgewidth=0),
        Line2D([], [], label="One added member", color=ADDED, ls="none",
               marker="o", ms=DOT_SIZE, markeredgewidth=0),
        Patch(label="Displaced members", facecolor=DISPLACED, edgecolor="none"),
    ]
    fig.legend(handles=handles, loc="lower center", bbox_to_anchor=(center, 0.015),
               ncols=3, borderaxespad=0, handlelength=1.65, columnspacing=2.0)
    return fig, tags


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=HERE)
    parser.add_argument("--data", type=Path, default=HERE / "plot_inputs/Figure_4_primary_strategies.csv")
    args = parser.parse_args()
    data = load_strategies(args.data)
    set_style()
    fig, _ = draw_figure(data)

    args.output.mkdir(parents=True, exist_ok=True)
    fig.savefig(args.output / "Figure_4.svg")
    fig.savefig(args.output / "Figure_4.pdf")
    fig.savefig(args.output / "Figure_4.png", dpi=600)
    fig.savefig(args.output / "Figure_4.tiff", dpi=1200, pil_kwargs={"compression": "tiff_lzw"})
    plt.close(fig)


if __name__ == "__main__":
    main()
