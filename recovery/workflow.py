"""Portable signal-recovery and matched-volume analysis workflow."""

from itertools import product
from pathlib import Path

import numpy as np
import pandas as pd

from .data import (HORIZON, LAST_AGE, cohort_order, count_cube, field_order, load_inputs,
                   mature_cube)
from .metrics import FixedReference, historical_recovery
from .output import attainment, paired_summary, path_frame
from .simulation import (HORIZON_SEEDS, INDEPENDENT_SEEDS, calendar_draws, calendar_pool,
                         stratified_cube, stratified_draw, volume_draw)
from .visibility import VisibilityDiagnostics


BASE = (10, 10)
SENSITIVITY = list(product([5, 10, 20], [5, 10, 20]))
SHORT_AGES = np.array([4, 8, 12])


class Comparison:
    def __init__(self, mature, ages, specs, years):
        self.reference = FixedReference.from_counts(mature, ages)
        self.records = {spec: [] for spec in specs}
        self.years = years

    def add(self, counts, proportional=False):
        size_ranks, growth = self.reference.observed(counts, proportional)
        for (k, percent), records in self.records.items():
            records.append(self.reference.compare(size_ranks, growth, k, np.log1p(percent / 100)))
        return growth

    def tables(self, specs=None):
        for spec in self.records if specs is None else specs:
            frame = path_frame(self.records[spec], self.years, self.reference.ages)
            if spec != BASE:
                frame = frame[frame.age.isin(SHORT_AGES)]
            yield spec, frame


def compact_paths(actual, mature, ages, seed, repeats, years):
    """Independent draws match Q4, Q8, Q12 and Q16 counts only."""
    comparison = Comparison(mature, ages, [BASE], years)
    checkpoints = np.arange(4, 17, 4)
    cutoffs = actual[:, checkpoints].sum(axis=-1)
    comparison.add(actual)
    rng = np.random.default_rng(seed)
    empty = np.zeros_like(actual[:, :17])
    for _ in range(repeats):
        empty[:, checkpoints] = volume_draw(rng, mature, cutoffs)
        comparison.add(empty)
    return next(comparison.tables())[1]


def subset_results(frame, years):
    rows = []
    masks = {
        "nonoverlapping_group_I": (frame.cohort - years[1]) % 2 == 0,
        "nonoverlapping_group_II": (frame.cohort - years[1]) % 2 == 1,
        "nonoverlapping_group_I_omit_first_pair": ((frame.cohort - years[1]) % 2 == 0) &
                                                (frame.cohort != years[1]),
    }
    for year in years:
        masks[f"omit_filing_year_{year}"] = ~frame.cohort.isin([year, year + 1])
    for label, mask in masks.items():
        if mask.any():
            summary, _ = paired_summary(frame[mask])
            rows.append(summary.assign(sample=label))
    return pd.concat(rows, ignore_index=True)


def precision_rows(actual, main, additional):
    estimates = {"main": main}
    estimates.update({f"independent_{i}": values for i, values in enumerate(additional, 1)})
    estimates["combined"] = pd.concat(list(estimates.values()), ignore_index=True)
    return pd.DataFrame([{"batch": name, "repeats": len(values), "actual_D": actual,
                          "random_D": values.mean(), "delta_d": actual - values.mean(),
                          "mcse": values.sem()}
                         for name, values in estimates.items()])


def matched_horizons(frames):
    common_years = set.intersection(*(set(frame.cohort) for frame in frames.values()))
    return pd.concat([paired_summary(frame[frame.cohort.isin(common_years)])[0].assign(horizon=h)
                      for h, frame in frames.items()], ignore_index=True)


def run(input_dir: Path, output: Path, repeats: int = 500, stratified_seed: int | None = None):
    if repeats < 1:
        raise ValueError("--repeats must be at least 1")
    inputs = load_inputs(input_dir, use_strata=stratified_seed is not None)
    h7 = inputs.applications[inputs.applications.h == HORIZON]
    years = cohort_order(h7)
    fields = field_order(h7.field)
    historical_fields = field_order(h7.field, inputs.historical.field)
    historical = count_cube(inputs.historical, {"cohort": years, "age": range(29),
                                                "field": historical_fields})
    reference = mature_cube(h7, years, historical_fields, HORIZON)[:, -1]
    output.mkdir(parents=True, exist_ok=True)
    by_cohort, summary = historical_recovery(historical, reference, years)
    by_cohort.to_csv(output / "signal_recovery_by_cohort.csv", index=False)
    summary.to_csv(output / "signal_recovery.csv", index=False)

    ages = np.arange(LAST_AGE + 1)
    pools = {target: calendar_pool(h7, years, fields, target) for target in ("A", "G")}
    benchmark = {target: Comparison(pools[target].mature, ages, specs, years)
                 for target, specs in [("A", SENSITIVITY), ("G", [BASE])]}
    for target, comparison in benchmark.items():
        comparison.add(pools[target].counts)
    pool = pools["A"]
    diagnostics = VisibilityDiagnostics(pool.counts, benchmark["A"].reference, years, fields)
    ideal = Comparison(pool.mature, ages, [BASE], years)
    ideal.add(pool.counts, proportional=True)
    proportional = path_frame(ideal.records[BASE], years, ages).drop(columns="repeat")
    proportional.to_csv(output / "proportional_arrival_by_cohort.csv", index=False)
    if inputs.strata is not None:
        stratified = stratified_cube(inputs.strata, years, fields)
        if not np.array_equal(stratified.sum(axis=1), pool.counts):
            raise ValueError("Filing-quarter strata do not reproduce H7 counts")
        stratum_comparison = Comparison(pool.mature, np.array([8, 12]), [BASE], years)
        stratum_comparison.add(pool.counts)
        stratum_rng = np.random.default_rng(stratified_seed)

    for repeat, target, simulated in calendar_draws(pools, repeats):
        growth = benchmark[target].add(simulated)
        if target == "A":
            diagnostics.collect(repeat, growth)
            if inputs.strata is not None:
                stratum_comparison.add(stratified_draw(stratum_rng, stratified))

    pairs, attain = attainment(benchmark["A"].records[BASE][0], years, pool.counts, pool.mature)
    pairs.to_csv(output / "attainment_by_cohort.csv", index=False)
    attain.to_csv(output / "attainment_summary.csv", index=False)

    rows = []
    paired = []
    primary = {}
    for target, comparison in benchmark.items():
        for (k, threshold_pct), frame in comparison.tables():
            summary, by_cohort = paired_summary(frame)
            labels = dict(horizon=HORIZON, target=target, benchmark="uniform", k=k, threshold_pct=threshold_pct)
            rows.append(summary.assign(**labels))
            paired.append(by_cohort.assign(**labels))
            if target == "A" and (k, threshold_pct) == BASE:
                primary["frame"] = frame
                primary["cohorts"] = by_cohort

    if inputs.strata is not None:
        _, frame = next(stratum_comparison.tables())
        summary, by_cohort = paired_summary(frame)
        labels = dict(horizon=HORIZON, target="A", benchmark="filing_quarter_stratified", k=10, threshold_pct=10)
        rows.append(summary.assign(**labels))
        paired.append(by_cohort.assign(**labels))

    pd.concat(rows, ignore_index=True).to_csv(output / "matched_volume.csv", index=False)
    pd.concat(paired, ignore_index=True).to_csv(output / "matched_volume_by_cohort.csv", index=False)
    phases = primary["frame"]
    subset_results(phases, years).to_csv(output / "matched_volume_subsets.csv", index=False)
    diagnostics.write(output, primary["cohorts"])

    q8 = phases[phases.age == 8].groupby("repeat").D.mean()
    independent = []
    all_fields = field_order(inputs.applications.field)
    uniform_cube = mature_cube(h7, years, all_fields, HORIZON)
    for seed in INDEPENDENT_SEEDS:
        frame = compact_paths(uniform_cube, uniform_cube[:, -1], np.array([8]), seed, repeats, years)
        independent.append(frame[frame.repeat >= 0].groupby("repeat").D.mean())
    precision_rows(q8.loc[-1], q8.iloc[1:], independent).to_csv(output / "simulation_precision.csv", index=False)
    horizons = {HORIZON: phases[phases.age.isin(SHORT_AGES)]}
    for h, seed in HORIZON_SEEDS.items():
        data = inputs.applications[inputs.applications.h == h]
        if data.empty:
            continue
        horizon_years = cohort_order(data)
        cube = mature_cube(data, horizon_years, all_fields, h)
        horizons[h] = compact_paths(cube, cube[:, -1], SHORT_AGES, seed, repeats, horizon_years)
    matched_horizons(horizons).to_csv(output / "matched_maturity_horizons.csv", index=False)
