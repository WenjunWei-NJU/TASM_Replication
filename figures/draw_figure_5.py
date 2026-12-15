"""Draw manuscript Figure 5 from the cohort-level risk and boundary table.

Run `python draw_figure_5.py` with Arial installed and matplotlib, pandas,
and Pillow available. The input CSV contains the certified plotting columns.
"""

import argparse
from pathlib import Path

import matplotlib as mpl
import pandas as pd
from matplotlib import font_manager

mpl.use("Agg")
from matplotlib import pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.patches import Patch, Rectangle


HERE = Path(__file__).resolve().parent
FILLS = ("#F0F3F5", "#C9BDD6", "#8F7AAE")
INK, COMMON = "#26343B", "#4E6A80"
COUNT_INK = "#12191D"
FIGURE_WIDTH, FIGURE_HEIGHT = 4.35, 3.63  # Inches at final scale.
SLOTS = range(11)
DISPLAY_SLOTS = [0, 6, 7, 8, 9, 10]  # Column 0 displays the verified 0–5 span.


def load_risk_cells(path):
    return validate_risk_cells(pd.read_csv(path))


def validate_risk_cells(table):
    cells = table.set_index(["cohort", "b"]).sort_index()
    years = list(range(2006, 2019))
    assert cells.index.equals(pd.MultiIndex.from_product([years, SLOTS], names=cells.index.names))
    assert cells["C"].eq(10).all() and cells["L"].eq(10).all()
    assert cells["early_age"].eq(cells.index.get_level_values("b").map(
        lambda slots: 12 if slots == 0 else 8)).all()
    assert set(cells["displaced"]) == {0, 1, 2}
    assert cells["used_delta"].eq(cells["used"] - cells["reference_used"]).all()
    assert cells["used_delta"].eq(0).all()

    displaced = cells["displaced"].unstack("b")
    assert displaced.loc[:, 0:5].eq(0).all().all()
    eligible = cells["displaced"].eq(0) & cells["used_delta"].le(0)
    assert eligible.eq(cells["core_safe"]).all()
    # A later return to zero does not extend the continuous safe prefix.
    cohort_boundaries = eligible.unstack("b").cummin(axis=1).sum(axis=1).sub(1)
    assert cohort_boundaries.reindex(cells.index.get_level_values("cohort")).tolist() == (
        cells["annual_boundary"].tolist()
    )
    common_boundary = int(cohort_boundaries.min())
    assert common_boundary == 6
    assert cohort_boundaries[cohort_boundaries.eq(common_boundary)].index.tolist() == [2006, 2009]
    assert displaced.loc[2016, [8, 9]].tolist() == [1, 0]
    assert cohort_boundaries.loc[2016] == 7
    return displaced[DISPLAY_SLOTS], cohort_boundaries, common_boundary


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
        "axes.labelsize": 8.5,
        "axes.labelcolor": INK,
        "text.color": INK,
        "xtick.color": INK,
        "ytick.color": INK,
        "legend.frameon": False,
        "figure.facecolor": "white",
        "axes.facecolor": "white",
        "savefig.facecolor": "white",
        "pdf.fonttype": 42,
        "svg.fonttype": "none",
    })


def draw_figure(displaced, cohort_boundaries, common_boundary):
    fig, ax = plt.subplots(figsize=(FIGURE_WIDTH, FIGURE_HEIGHT))
    fig.subplots_adjust(left=0.167, right=0.982, bottom=0.161, top=0.910)
    for row, counts in enumerate(displaced.itertuples(index=False, name=None)):
        for column, count in enumerate(counts):
            ax.add_patch(Rectangle((column - 0.489, row - 0.475), 0.978, 0.950,
                                   facecolor=FILLS[count], linewidth=0))
            if count:
                ax.text(column, row, str(count), ha="center", va="center",
                        color=COUNT_INK, fontsize=8.5, zorder=4)

    column_by_slots = {slots: column for column, slots in enumerate(DISPLAY_SLOTS)}
    x_diamonds = cohort_boundaries.map(column_by_slots)
    assert x_diamonds.notna().all()
    rows = range(len(displaced))
    ax.scatter(x_diamonds, rows, marker="D", s=11.5, color=INK, linewidths=0, zorder=4)

    divider = column_by_slots[common_boundary] + 0.5
    ax.vlines(divider, -0.475, len(displaced) - 0.525, color=COMMON,
              linewidth=0.65, linestyle=(0, (3.4, 2.1)), zorder=3)
    ax.annotate(f"Common boundary = {common_boundary}", (divider, -0.5),
                xytext=(0, 5), textcoords="offset points", ha="center", va="bottom",
                color=COMMON, fontweight="bold", annotation_clip=False)
    ax.set(xlim=(-0.5, len(DISPLAY_SLOTS) - 0.5), ylim=(len(displaced) - 0.5, -0.5),
           xticks=range(len(DISPLAY_SLOTS)), xticklabels=["0–5", "6", "7", "8", "9", "10"],
           yticks=rows, yticklabels=displaced.index,
           xlabel="Q8 early review slots per cohort", ylabel="Later filing year")
    ax.tick_params(axis="both", length=0, pad=4)
    ax.xaxis.labelpad = 4
    ax.yaxis.labelpad = 9
    common_label = ax.get_xticklabels()[column_by_slots[common_boundary]]
    common_label.set_fontweight("bold")
    common_label.set_color(COMMON)
    for spine in ax.spines.values():
        spine.set_visible(False)

    handles = [
        Patch(facecolor=FILLS[0], edgecolor="none", label="No displacement"),
        Line2D([], [], color=INK, marker="D", ms=3.4,
               markeredgewidth=0, ls="none", label="Cohort-specific boundary"),
    ]
    center = (fig.subplotpars.left + fig.subplotpars.right) / 2
    fig.legend(handles=handles, loc="lower center", bbox_to_anchor=(center, 0.016),
               ncols=2, borderaxespad=0, handlelength=1.25,
               handletextpad=0.40, columnspacing=1.3)
    return fig


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=HERE / "plot_inputs/Figure_5_risk_cells.csv")
    parser.add_argument("--output", type=Path, default=HERE)
    args = parser.parse_args()
    data = load_risk_cells(args.data)
    set_style()
    fig = draw_figure(*data)
    args.output.mkdir(parents=True, exist_ok=True)
    fig.savefig(args.output / "Figure_5.svg")
    fig.savefig(args.output / "Figure_5.pdf")
    fig.savefig(args.output / "Figure_5.png", dpi=600)
    fig.savefig(args.output / "Figure_5.tiff", dpi=1200, pil_kwargs={"compression": "tiff_lzw"})
    plt.close(fig)


if __name__ == "__main__":
    main()
