"""Redraw Figure S10 from bundled or regenerated aggregate data."""

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from .plots import BLUE, GRAY, STYLE, _panel_label, _save, mpl, plt


def draw(counts, recall, output_dir):
    with mpl.rc_context(STYLE):
        fig, (a, b) = plt.subplots(
            1, 2, figsize=(6.95, 2.55), gridspec_kw={"width_ratios": [1.16, 1]}
        )
        fig.subplots_adjust(left=0.115, right=0.986, bottom=0.22, top=0.84, wspace=0.34)
        for selected, color, size, alpha, label in (
            (False, "#A0A9AF", 4, 0.40, "Other defined growth"),
            (True, BLUE, 9, 0.8, "Mature growth list"),
        ):
            members = counts.loc[counts.mature_top10.eq(selected)]
            a.scatter(
                members.minimum_h7_count,
                members.mature_log_growth,
                s=size,
                color=color,
                alpha=alpha,
                linewidths=0,
                label=label,
            )
        for floor in (10, 25, 50):
            a.axvline(floor, color=GRAY, linewidth=0.55, linestyle=":")
        a.set_xscale("log")
        a.set_xlabel("Smaller H7 application count\n(log scale)")
        a.set_ylabel("H7 growth (log points)")
        a.legend(loc="lower right", fontsize=6)

        series = recall.set_index(["mode", "floor"], verify_integrity=True)
        base = series.loc["baseline", 0]
        for mode, label, color, marker, line in (
            ("mature_common", "H7 count floor (re-ranked target)", BLUE, "s", "--"),
            (
                "visible_fixed",
                "Visible count floor (fixed target)",
                "#56766B",
                "o",
                "-",
            ),
        ):
            growth = series.loc[mode].loc[[10, 25, 50], "growth_recall"]
            b.plot(
                range(4),
                np.r_[base.growth_recall, growth] * 100,
                marker=marker,
                linestyle=line,
                color=color,
                label=label,
                markersize=3.8,
                linewidth=1.15,
            )
        b.axhline(
            base.size_recall * 100,
            color=GRAY,
            linestyle=":",
            linewidth=0.9,
            label="Size recall",
        )
        b.set_xticks(range(4), ["None", "10", "25", "50"])
        b.set_xlabel("Minimum application count")
        b.set_ylabel("Q8 recall (%)")
        b.set_ylim(50, 101)
        b.legend(loc="lower left", fontsize=6)
        for axis, letter in ((a, "a"), (b, "b")):
            _panel_label(axis, letter, fig)
        _save(fig, output_dir, "S10")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--input-dir",
        type=Path,
        default=Path(__file__).parent / "plot_inputs",
        help="Directory containing Figure_S10a_counts.csv and Figure_S10b_recall.csv.",
    )
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    counts = pd.read_csv(
        args.input_dir / "Figure_S10a_counts.csv", float_precision="round_trip"
    )
    recall = pd.read_csv(
        args.input_dir / "Figure_S10b_recall.csv", float_precision="round_trip"
    )
    args.output_dir.mkdir(parents=True, exist_ok=True)
    draw(counts, recall, args.output_dir)


if __name__ == "__main__":
    main()
