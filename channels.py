"""Compare grant and publication-or-grant visibility for Supplementary Table S15."""

from pathlib import Path

import duckdb
import numpy as np
import pandas as pd


def shares(counts):
    total = counts.sum(axis=1)
    return counts.div(total.where(total > 0), axis=0)


def average_recall(observed, mature, threshold):
    def shortlist(scores):
        eligible = scores[scores > threshold]
        return set(eligible.sort_values(ascending=False, kind="stable").head(10).index)

    recall = []
    for cohort in mature.index:
        reference = shortlist(mature.loc[cohort])
        if reference:
            recall.append(len(shortlist(observed.loc[cohort]) & reference) / len(reference))
    return np.mean(recall) if recall else np.nan


def run(input_dir, output_dir):
    lifecycle = Path(input_dir) / "formal_applications.parquet"
    if not lifecycle.is_file():
        raise FileNotFoundError(lifecycle)

    ages = [4, 8, 12]
    aligned_ages = sorted(set(ages) | {age + 4 for age in ages})
    with duckdb.connect() as db:
        # Both channels use G and the same last IPC label through H7.
        counts = db.execute("""
            SELECT cohort, age, coalesce(fixed, 'UNKNOWN') AS field,
                count(*) FILTER (WHERE grant_age <= age) AS S1_fixed,
                count(*) FILTER (WHERE first_age <= age) AS S2_fixed,
                count(*) AS mature
            FROM read_parquet(?) CROSS JOIN unnest(?) AS ages(age)
            WHERE h = 7 AND grant_age <= 28 AND cohort BETWEEN 2005 AND 2018
            GROUP BY ALL
        """, [str(lifecycle), aligned_ages]).df()
    if counts.empty:
        raise ValueError("The lifecycle contains no H7 grants for filing years 2005–2018.")

    years = range(2005, 2019)
    known = sorted(set(counts.field) - {"UNKNOWN"})
    counts = counts.set_index(["cohort", "age", "field"])

    def panel(column, age):
        rows = counts.xs(age, level="age")[column]
        return rows.unstack(fill_value=0).reindex(index=years, fill_value=0)

    mature = shares(panel("mature", ages[0]))
    mature_known = mature[known]
    mature_growth = np.log(mature_known.where(mature_known > 0)).diff()
    rows = []
    for spec in ("S1_fixed", "S2_fixed"):
        stock = {age: panel(spec, age) for age in aligned_ages}
        visible = {age: shares(values) for age, values in stock.items()}
        log_known = {age: np.log(values[known].where(values[known] > 0)) for age, values in visible.items()}
        for age in ages:
            # The preceding cohort has aged four extra quarters on the same calendar date.
            growth = log_known[age] - log_known[age + 4].shift(1)
            rows.append({
                "spec": spec,
                "age": age,
                "visible_n": stock[age].to_numpy().sum(),
                "tv": (visible[age] - mature).abs().sum(axis=1, min_count=1).mean() / 2,
                "growth_mae": (growth - mature_growth).abs().mean(axis=1).mean(),
                "size_recall": average_recall(visible[age][known], mature_known, 0),
                "growth_recall": average_recall(growth, mature_growth, np.log1p(0.10)),
            })
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows).to_csv(output_dir / "channel_comparison.csv", index=False)
