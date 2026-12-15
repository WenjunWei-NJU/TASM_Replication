"""Analyses for supplementary population, maturity and adjustment tables."""

import argparse
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd


FIRST_COHORT = 2005
LAST_COHORT = 2018
LAST_COMMON_COHORT = 2015
ARCHIVE_END_YEAR = 2025
GROWTH_LIMIT = np.log1p(0.10)
RATE_FLOOR = 0.05
MATURITY = 7


def require_files(directory, names):
    paths = tuple(Path(directory) / name for name in names)
    missing = [path.name for path in paths if not path.is_file()]
    if missing:
        raise FileNotFoundError(f"Missing inputs in {directory}: {', '.join(missing)}")
    return [str(path) for path in paths]


def ratio(numerator, denominator):
    x, y = np.broadcast_arrays(numerator, denominator)
    return np.divide(x, y, where=y > 0, out=np.full(x.shape, np.nan))


def log_growth(current, previous):
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.where((current > 0) & (previous > 0), np.log(current) - np.log(previous), np.nan)


def growth_direction(values):
    return np.sign(values) * (np.abs(values) > GROWTH_LIMIT)


def recall(estimate, truth, threshold):
    """Ignore the final UNKNOWN column; columns otherwise follow ascending IPC."""
    def top(values):
        eligible = np.flatnonzero(values[:-1] > threshold)
        order = np.argsort(-values[eligible], kind="stable")
        return set(eligible[order[:10]])

    target = top(truth)
    return len(top(estimate) & target) / len(target) if target else np.nan


def panel_cube(rows, years, ages, classes):
    frame = rows.pivot_table(index=["cohort", "age"], columns="field", values="n", aggfunc="sum")
    index = pd.MultiIndex.from_product([years, ages], names=["cohort", "age"])
    return frame.reindex(index=index, columns=classes).fillna(0).to_numpy().reshape(
        len(years), len(ages), len(classes)
    )


def maturity_tables(input_dir, output_dir):
    lifecycle, history = require_files(input_dir, ["maturity_lifecycle.parquet", "historical_panel.parquet"])
    with duckdb.connect() as db:
        counts = db.execute("""
            WITH eligible AS (
                SELECT cohort, h, frozen AS field, first_visible, first_pub, first_grant,
                       make_date(cohort + h, 12, 31) AS cutoff
                FROM read_parquet($path) CROSS JOIN range(5, 11) AS horizons(h)
                WHERE cohort BETWEEN $first AND $last AND cohort + h <= $end_year
            )
            SELECT cohort, h AS age, field,
                count(*) FILTER (WHERE first_visible <= cutoff) AS a,
                count(*) FILTER (WHERE first_grant <= cutoff) AS g,
                count(*) FILTER (WHERE first_pub <= cutoff) AS p,
                count(*) FILTER (WHERE first_pub <= cutoff AND
                    (first_grant IS NULL OR first_grant > cutoff)) AS publication_only,
                count(*) FILTER (WHERE first_grant <= cutoff AND
                    (first_pub IS NULL OR first_pub > cutoff)) AS grant_only
            FROM eligible GROUP BY ALL
        """, {
            "path": lifecycle, "first": FIRST_COHORT, "last": LAST_COHORT, "end_year": ARCHIVE_END_YEAR,
        }).df()
        q20 = db.execute("""
            SELECT cohort, sum(n) AS q20_historical,
                   coalesce(sum(n) FILTER (WHERE field = 'UNKNOWN'), 0) AS q20_unknown
            FROM read_parquet(?) WHERE layer = 'S4' AND policy = 'frozen' AND age = 20
            GROUP BY cohort ORDER BY cohort
        """, [history]).df()
    if counts.empty:
        raise ValueError("The lifecycle contains no application for filing years 2005–2018.")
    annual = counts[counts.age == MATURITY].groupby("cohort", as_index=False)[
        ["a", "g", "p", "publication_only", "grant_only"]
    ].sum()
    annual = annual.merge(q20, on="cohort", how="left", validate="one_to_one")
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    annual.to_csv(output_dir / "annual_h7_application_support.csv", index=False)

    years = np.arange(FIRST_COHORT, LAST_COMMON_COHORT + 1)
    horizons = np.arange(5, 11)
    classes = sorted(set(counts.field) - {"UNKNOWN"}) + ["UNKNOWN"]
    comparisons = []
    for population in ("A", "G"):
        stock = panel_cube(counts.rename(columns={population.lower(): "n"}), years, horizons, classes)
        totals = stock.sum(axis=2)
        shares = ratio(stock, totals[:, :, None])
        growth = log_growth(shares[1:], shares[:-1])
        for col, horizon in enumerate(horizons):
            size_recall = [recall(x, y, 0) for x, y in zip(shares[:, col], shares[:, -1])]
            growth_recall = [recall(x, y, GROWTH_LIMIT) for x, y in zip(growth[:, col], growth[:, -1])]
            comparisons.append({
                "population": population, "horizon": horizon,
                "n": int(totals[:, col].sum()), "h10_n": int(totals[:, -1].sum()),
                "coverage_pct": 100 * ratio(totals[:, col].sum(), totals[:, -1].sum()),
                "tv_vs_h10": pd.Series(np.abs(shares[:, col] - shares[:, -1]).sum(axis=1) / 2).mean(),
                "size_recall_pct": 100 * pd.Series(size_recall, dtype=float).mean(),
                "growth_recall_pct": 100 * pd.Series(growth_recall, dtype=float).mean(),
            })
    pd.DataFrame(comparisons).to_csv(output_dir / "maturity_horizon_comparison.csv", index=False)

    calendar = []
    for horizon in horizons:
        for origin in range(FIRST_COHORT + 1, min(LAST_COHORT, ARCHIVE_END_YEAR - horizon) + 1):
            # Both cohorts in a training pair must mature strictly before its Q8 decision.
            training = [year for year in range(FIRST_COHORT + 1, origin) if year + horizon < origin + 2]
            calendar.append((horizon, origin, origin + 2, len(training), len(training) >= 3))
    pd.DataFrame(calendar, columns=["horizon", "cohort", "q8_decision_year", "training_pairs", "eligible"]).to_csv(
        output_dir / "maturity_calendar.csv", index=False
    )


def adjustment_data(input_dir):
    history, mature, events = require_files(input_dir, [
        "historical_states.parquet", "formal_applications.parquet", "label_events.parquet",
    ])
    with duckdb.connect() as db:
        arrivals = db.execute("""
            WITH anchors AS (
                SELECT DISTINCT app, cohort, anchor_issue, frozen AS field FROM read_parquet(?)
                WHERE cohort BETWEEN 2005 AND 2018
            ),
            first_grants AS (
                SELECT a.app, a.cohort, min(d.issued) AS first_grant
                FROM anchors a JOIN read_parquet(?) AS d USING (app)
                WHERE d.arrival_eligible AND d.channel = 'G' AND d.issued >= a.anchor_issue
                  AND d.issued <= make_date(a.cohort + 10, 12, 31)
                GROUP BY a.app, a.cohort
            ),
            arrivals AS (
                SELECT cohort, field, 'A' AS population,
                       greatest(0, date_diff('quarter', make_date(cohort, 12, 31), anchor_issue)) AS age
                FROM anchors
                UNION ALL
                SELECT a.cohort, a.field, 'G',
                       greatest(0, date_diff('quarter', make_date(a.cohort, 12, 31), g.first_grant))
                FROM anchors a JOIN first_grants g USING (app, cohort)
            )
            SELECT cohort, age, field, population, count(*) AS n
            FROM arrivals WHERE age <= 24 GROUP BY ALL
        """, [history, events]).df()
        benchmarks = db.execute("""
            SELECT cohort, frozen AS field, count(*) AS a,
                   count(*) FILTER (WHERE grant_age <= 28) AS g
            FROM read_parquet(?) WHERE h = 7 AND cohort BETWEEN 2005 AND 2018 GROUP BY ALL
        """, [mature]).df()
    return arrivals, benchmarks


def corrected_counts(visible, mature, index, age, training, classes):
    observed = visible[index, age]
    train_n = visible[training, age].sum(axis=0)
    train_m = mature[training].sum(axis=0)
    overall = ratio(train_n.sum(), train_m.sum()).item()
    prior = np.full(len(classes), overall)
    sections = np.array([field if field == "UNKNOWN" else field[0] for field in classes])
    for section in set(sections) - {"UNKNOWN"}:
        fields = sections == section
        rate = ratio(train_n[fields].sum(), train_m[fields].sum()).item()
        if np.isfinite(rate) and rate >= RATE_FLOOR:
            prior[fields] = rate

    def adjusted(rates):
        if not np.isfinite(overall) or overall < RATE_FLOOR:
            return np.full(len(classes), np.nan)
        valid = np.isfinite(rates) & (rates >= RATE_FLOOR)
        return observed / np.where(valid, rates, overall)

    return {
        "M0": observed, "B1": mature[training].mean(axis=0),
        "M1": adjusted(np.full(len(classes), overall)),
        "M2": adjusted(ratio(train_n, train_m)),
        "M3": adjusted(ratio(train_n + 200 * prior, train_m + 200)),
    }


def historical_adjustment(input_dir, output_dir):
    arrivals, benchmarks = adjustment_data(input_dir)
    if arrivals.empty or benchmarks.empty:
        raise ValueError("Historical adjustment requires historical records and H7 benchmarks.")
    years = np.arange(FIRST_COHORT, LAST_COHORT + 1)
    classes = sorted((set(arrivals.field) | set(benchmarks.field)) - {"UNKNOWN"}) + ["UNKNOWN"]
    results, comparison = [], []
    for population in ("A", "G"):
        group = arrivals[arrivals.population == population]
        stock = panel_cube(group, years, np.arange(25), classes).cumsum(axis=1)
        mature = panel_cube(benchmarks.assign(age=0).rename(columns={population.lower(): "n"}), years, [0], classes)[:, 0]
        shares = ratio(mature, mature.sum(axis=1, keepdims=True))
        for index, cohort in enumerate(years):
            for age in range(21):
                cutoff_year = cohort + age // 4
                training = np.flatnonzero((years < cohort) & (years + MATURITY <= cutoff_year))[-5:]
                if len(training) < 3:
                    continue
                current = corrected_counts(stock, mature, index, age, training, classes)
                previous = corrected_counts(stock, mature, index - 1, age + 4, training, classes)
                if cohort - 1 + MATURITY <= cutoff_year:
                    previous = dict.fromkeys(current, mature[index - 1])
                truth_growth = log_growth(shares[index], shares[index - 1])
                result = []
                base_growth = None
                for model, estimate in current.items():
                    estimate_shares = ratio(estimate, estimate.sum())
                    prior_shares = ratio(previous[model], previous[model].sum())
                    growth = log_growth(estimate_shares, prior_shares)
                    if model == "M0":
                        base_growth = growth
                    known = np.isfinite(growth[:-1]) & np.isfinite(base_growth[:-1]) & np.isfinite(truth_growth[:-1])
                    if model == "M3" and population == "A":
                        truth_direction = growth_direction(truth_growth[:-1][known])
                        correct_base = growth_direction(base_growth[:-1][known]) == truth_direction
                        correct_model = growth_direction(growth[:-1][known]) == truth_direction
                        comparison.append((sum(~correct_base & correct_model), sum(correct_base & ~correct_model), known.sum()))
                    result.append({
                        "target": population, "model": model, "cohort": cohort, "age": age,
                        "predicted": estimate.sum(), "tv": np.abs(estimate_shares - shares[index]).sum() / 2,
                        "growth_mae": np.abs(growth[:-1][known] - truth_growth[:-1][known]).mean() if known.any() else np.nan,
                        "size_recall": recall(estimate_shares, shares[index], 0) if np.isfinite(estimate.sum()) else np.nan,
                        "growth_recall": recall(growth, truth_growth, GROWTH_LIMIT) if np.isfinite(estimate.sum()) else np.nan,
                    })
                results.extend(result)
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    by_origin = pd.DataFrame(results)
    by_origin.to_csv(output_dir / "adjustment_by_origin.csv", index=False)
    common = by_origin.groupby(["target", "cohort", "age"]).predicted.count().rename("models").reset_index()
    summary = by_origin.merge(common.query("models == 5"), on=["target", "cohort", "age"])
    summary.groupby(["target", "model"], as_index=False).agg(
        origins=("cohort", "size"), tv=("tv", "mean"), growth_mae=("growth_mae", "mean"),
        size_recall=("size_recall", "mean"), growth_recall=("growth_recall", "mean"),
    ).to_csv(output_dir / "historical_adjustment.csv", index=False)
    repaired, added, common_defined = np.asarray(comparison, dtype=np.int64).reshape(-1, 3).sum(axis=0)
    pd.DataFrame([{"repaired": repaired, "added": added, "common_defined": common_defined}]).to_csv(
        output_dir / "growth_classification_changes.csv", index=False
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("analysis", choices=("maturity", "adjustment", "channels", "count-sensitivity"))
    parser.add_argument("--input-dir", type=Path, default=Path("outputs/reconstruction"))
    parser.add_argument("--output-dir", type=Path, default=Path("outputs/supplement"))
    args = parser.parse_args()
    if args.analysis == "channels":
        from channels import run as analyze
    elif args.analysis == "count-sensitivity":
        from count_sensitivity.analysis import run as analyze
    else:
        analyze = {"maturity": maturity_tables, "adjustment": historical_adjustment}[args.analysis]
    try:
        analyze(args.input_dir, args.output_dir)
    except (OSError, ValueError, duckdb.Error) as error:
        parser.exit(1, f"{args.analysis}: {error}\n")


if __name__ == "__main__":
    main()
