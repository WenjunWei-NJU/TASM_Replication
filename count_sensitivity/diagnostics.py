"""Read the reconstructed panels and describe application-count support."""

import numpy as np
import pandas as pd

from recovery.data import (
    cohort_order,
    count_cube,
    field_order,
    load_inputs,
    mature_cube,
)
from recovery.metrics import growth, log_positive, ranks, shares, top

CUT = np.log1p(0.10)


def load(input_dir):
    data = load_inputs(input_dir, use_strata=True)
    h7 = data.applications.query("h == 7")
    years = cohort_order(h7)
    if not np.array_equal(years, np.arange(2005, 2019)):
        raise ValueError("Section S8 requires the H7 filing cohorts 2005–2018.")
    fields = field_order(h7.field, data.historical.field)
    panel = count_cube(
        data.historical, {"cohort": years, "age": range(29), "field": fields}
    )
    mature = mature_cube(h7, years, fields, 7)[:, -1]
    return data, h7, years, fields, panel, mature


def describe_counts(years, fields, panel, mature, output_dir):
    g = np.diff(log_positive(shares(mature)[:, :-1]), axis=0)
    rank = ranks(g, g > CUT)
    pair_index = pd.MultiIndex.from_product(
        [years[1:], fields[:-1]], names=["cohort", "field"]
    )
    frame = pd.DataFrame(index=pair_index).reset_index()
    frame["mature_prior"] = mature[:-1, :-1].ravel()
    frame["mature_current"] = mature[1:, :-1].ravel()
    frame["mature_log_growth"] = g.ravel()
    frame["mature_growth_rank"] = rank.ravel()
    frame["mature_top10"] = top(rank, 10).ravel()
    for age in [4, 6, 8, 9, 12]:
        frame[f"historical_q{age}_prior"] = panel[:-1, age + 4, :-1].ravel()
        frame[f"historical_q{age}_current"] = panel[1:, age, :-1].ravel()
        gh = growth(log_positive(shares(panel)), np.array([age]))[:, 0]
        frame[f"historical_q{age}_log_growth"] = gh.ravel()
        frame[f"historical_q{age}_rank"] = ranks(gh, gh > CUT).ravel()
    frame.to_csv(output_dir / "IPC_PAIR_COUNT_DIAGNOSTICS.csv", index=False)
    summary = []
    for window in [
        "mature",
        "historical_q4",
        "historical_q6",
        "historical_q8",
        "historical_q9",
        "historical_q12",
    ]:
        for subset, df in [
            ("all", frame),
            ("mature_top10", frame[frame.mature_top10]),
            (
                "window_top10",
                frame[
                    frame[
                        f"{window}_" + ("growth_rank" if window == "mature" else "rank")
                    ].between(1, 10)
                ],
            ),
        ]:
            for side in ["prior", "current", "min"]:
                vals = (
                    df[[f"{window}_prior", f"{window}_current"]].min(axis=1)
                    if side == "min"
                    else df[f"{window}_{side}"]
                )
                summary.append(
                    dict(
                        window=window,
                        subset=subset,
                        side=side,
                        n=len(df),
                        zero=vals.eq(0).sum(),
                        lt10=vals.lt(10).sum(),
                        lt25=vals.lt(25).sum(),
                        lt50=vals.lt(50).sum(),
                        **{
                            f"p{int(q*100)}": vals.quantile(q)
                            for q in (0, 0.05, 0.25, 0.5, 0.75, 0.95, 1)
                        },
                    )
                )
    pd.DataFrame(summary).to_csv(output_dir / "COUNT_DISTRIBUTIONS.csv", index=False)
    return frame
