"""Summaries for matched arrival paths and attainment of list recall."""

import numpy as np
import pandas as pd

from .metrics import divide


COUNTS = ("undefined", "threshold", "rank")
METRICS = ("size_recall", "growth_recall", "D")


def path_frame(records, years, ages):
    layout = pd.MultiIndex.from_product([range(-1, len(records) - 1), years[1:], ages],
                                        names=["repeat", "cohort", "age"])
    return pd.DataFrame({name: np.stack([record[name] for record in records]).ravel()
                         for name in records[0]}, index=layout).reset_index()


def paired_summary(frame):
    """Average recall over filing-year pairs and describe each conditional path."""
    actual = frame[frame.repeat == -1].set_index(["cohort", "age"]).copy()
    random = frame[frame.repeat >= 0].copy()
    # Use the same evaluable pairs for both tasks, including on short demo panels.
    actual.loc[actual.D.isna(), list(METRICS)] = np.nan
    random.loc[random.D.isna(), list(METRICS)] = np.nan
    statistics = [*METRICS, *COUNTS]
    mean_random = random.groupby(["cohort", "age"])[statistics].mean()
    by_cohort = actual[[*statistics, "mature_n"]].add_prefix("actual_").join(
        mean_random.add_prefix("random_")
    ).reset_index().rename(columns={"actual_mature_n": "mature_n"})
    by_cohort["delta_d"] = by_cohort.actual_D - by_cohort.random_D
    by_cohort["extra_size_loss"] = by_cohort.random_size_recall - by_cohort.actual_size_recall
    by_cohort["extra_growth_loss"] = by_cohort.random_growth_recall - by_cohort.actual_growth_recall

    averages = ["delta_d", "extra_size_loss", "extra_growth_loss"]
    averages += [f"{series}_{metric}" for series in ("actual", "random") for metric in METRICS]
    counts = [f"{series}_{category}" for series in ("actual", "random") for category in COUNTS]
    age_groups = by_cohort.groupby("age")
    summary = age_groups[averages].mean().join(age_groups[[*counts, "mature_n"]].sum())
    summary["pairs"] = age_groups.delta_d.count()
    summary["positive_pairs"] = age_groups.delta_d.agg(lambda x: (x > 0).sum())
    by_path = random.groupby(["age", "repeat"]).D.mean().groupby(level=0)
    summary["p025"] = by_path.quantile(.025)
    summary["p975"] = by_path.quantile(.975)
    summary["mcse"] = by_path.sem()
    for name in COUNTS:
        summary[f"excess_{name}"] = summary[f"actual_{name}"] - summary[f"random_{name}"]
    return summary.reset_index(), by_cohort


def attainment(observed, years, visible, mature):
    """Pair the attainment ages and visibility fractions within filing years."""
    detail = []
    for i, year in enumerate(years[1:]):
        coverage = divide(visible[i + 1].sum(axis=-1), mature[i + 1].sum())
        for task in ("size", "growth"):
            qualifies = pd.Series(observed[f"{task}_recall"][i] >= .90)
            rules = {
                "first": qualifies,
                "four": qualifies.rolling(4).sum().eq(4),
                "sustained": qualifies.iloc[::-1].cummin().iloc[::-1],
            }
            for mode, eligible in rules.items():
                age = eligible[eligible].index.min()
                detail.append({"cohort": year, "task": task, "mode": mode, "age": age,
                               "coverage": coverage[age] if pd.notna(age) else np.nan})
    data = pd.DataFrame(detail)
    pair = data[data.task == "size"].drop(columns="task").merge(
        data[data.task == "growth"].drop(columns="task"), on=["cohort", "mode"],
        suffixes=("_size", "_growth"),
    )
    pair["gap_quarters"] = pair.age_growth - pair.age_size
    pair["gap_coverage"] = pair.coverage_growth - pair.coverage_size
    starts_at_q0 = pair.loc[(pair["mode"] == "first") & (pair.age_size == 0), "cohort"]
    pair["size_first_q0"] = pair.cohort.isin(starts_at_q0)
    summary = []
    for label, subset in [("complete", pair), ("exclude_size_Q0", pair[~pair.size_first_q0])]:
        by_mode = subset.groupby("mode").agg(
            n=("cohort", "size"), pairs=("gap_coverage", "count"),
            median_quarters=("gap_quarters", "median"), median_gap=("gap_coverage", "median"),
            q25=("gap_coverage", lambda s: s.quantile(.25)),
            q75=("gap_coverage", lambda s: s.quantile(.75)),
        )
        summary.append(by_mode.reset_index().assign(sample=label))
    return pair, pd.concat(summary, ignore_index=True)
