"""Reproduce the historical, matched-volume and screening analyses in Section S8."""

from itertools import product
import hashlib

import numpy as np
import pandas as pd

from .diagnostics import CUT, describe_counts, load
from .tables import export_tables
from recovery.data import field_order
from recovery.metrics import shares, log_positive, growth, ranks, top, recall
from recovery.output import path_frame, paired_summary
from recovery.simulation import (
    calendar_draws,
    calendar_pool,
    stratified_cube,
    stratified_draw,
)
from screening.schedules import (
    CAPACITY_TARGET_PAIRS,
    schedule_rows,
    boundaries,
    capacity_summary,
    metrics,
)
from screening.alternatives import rolling
from screening.analysis import rank_reliability
from screening.design import MAIN_SAMPLE

SPECS = [("baseline", 0), *product(("mature_common", "visible_fixed"), (10, 25, 50))]
AGES = np.array([8, 12])
REPEATS = 500
STRATIFIED_SEED = 2026120402
BENCHMARKS = ("uniform", "filing_quarter_stratified")


def score(counts, ages):
    p = shares(counts)
    return p[1:, ages, :-1], growth(log_positive(p), ages)


def support(counts, ages, floor):
    current = counts[1:, ages, :-1] >= floor
    return current, current & (counts[:-1, ages + 4, :-1] >= floor)


def targets(mature, mode, floor):
    count = mature[1:, None, :-1]
    s = shares(mature)[1:, None, :-1]
    g = np.diff(log_positive(shares(mature)[:, :-1]), axis=0)[:, None]
    use = floor if mode == "mature_common" else 0
    sr = ranks(s, (s > 0) & (count >= use))
    gr = ranks(g, (g > CUT) & (count >= use) & (mature[:-1, None, :-1] >= use))
    return sr, gr, s, g


def evaluate(counts, mature, ages, mode, floor, fixed=False):
    s, g = score(counts, ages)
    sr, gr, ms, mg = targets(mature, mode, floor)
    size_gate, grow_gate = support(
        counts, ages, floor if mode == "visible_fixed" else 0
    )
    if mode == "mature_common":
        current = mature[1:, None, :-1] >= floor
        size_gate &= current
        grow_gate &= current & (mature[:-1, None, :-1] >= floor)
    eligible_s = (s > 0) & ((ms > 0) if fixed else True)
    eligible_g = (g > CUT) & (np.isfinite(mg) if fixed else True)
    initial = ranks(g, eligible_g)
    rg = ranks(g, eligible_g & grow_gate)
    rs = ranks(s, eligible_s & size_gate)
    gs, gt, st = top(rg, 10), top(gr, 10), top(sr, 10)
    missed = gt & ~gs
    undefined = (missed & ~np.isfinite(g)).sum(-1)
    threshold = (missed & (g <= CUT)).sum(-1)
    count = (missed & eligible_g & ~grow_gate).sum(-1)
    rank = (missed & (rg > 10)).sum(-1)
    assert np.array_equal(undefined + threshold + count + rank, missed.sum(-1))
    size, grown = recall(top(rs, 10), st), recall(gs, gt)

    def total(mask):
        return np.broadcast_to(mask.sum(-1), size.shape)

    base_sr, base_gr, _, _ = targets(mature, "baseline", 0)
    old_gt, old_st = top(base_gr, 10), top(base_sr, 10)
    initial_top = top(initial, 10)
    details = dict(
        size_recall=size,
        growth_recall=grown,
        D=size - grown,
        undefined=undefined,
        threshold=threshold,
        rank=rank,
        count_floor=count,
        mature_n=total(gt),
        mature_size_n=total(st),
        observed_growth_length=total(gs),
        observed_size_length=total(top(rs, 10)),
        growth_candidates=total(rg > 0),
        size_candidates=total(rs > 0),
        original_growth_target_out=total(old_gt & ~gt),
        original_growth_target_in=total(gt & ~old_gt),
        original_size_target_out=total(old_st & ~st),
        original_size_target_in=total(st & ~old_st),
        blocked_initial_hits=total(gt & initial_top & ~grow_gate),
        replacement_hits=total(gt & gs & ~initial_top),
    )
    return details, rg


def matched(h7, data, years):
    fields = field_order(h7.field)
    pools = {target: calendar_pool(h7, years, fields, target) for target in ("A", "G")}
    pool = pools["A"]
    strat = stratified_cube(data.strata, years, fields)
    np.testing.assert_array_equal(strat.sum(axis=1), pool.counts)
    rng = np.random.default_rng(STRATIFIED_SEED)
    digest = hashlib.sha256()

    def evaluate_all(counts):
        np.testing.assert_array_equal(
            counts.sum(-1), pool.counts[:, : counts.shape[1]].sum(-1)
        )
        return {
            spec: evaluate(counts, pool.mature, AGES, *spec, fixed=True)[0]
            for spec in SPECS
        }

    actual = evaluate_all(pool.counts)
    draws = {name: {spec: [actual[spec]] for spec in SPECS} for name in BENCHMARKS}
    # Keep the original A/G alternation, although Section S8 scores only pool A.
    for _, target, path in calendar_draws(pools, REPEATS):
        if target != "A":
            continue
        digest.update(path[:, :25].astype("<i4").tobytes())
        for name, counts in [
            ("uniform", path),
            ("filing_quarter_stratified", stratified_draw(rng, strat)),
        ]:
            for spec, result in evaluate_all(counts).items():
                draws[name][spec].append(result)
    summary, detail, subset = [], [], []
    for bench, specs in draws.items():
        for (mode, floor), records in specs.items():
            frame = path_frame(records, years, AGES)
            ref, by = paired_summary(frame)
            extras = [
                key
                for key in records[0]
                if key
                not in {
                    "size_recall",
                    "growth_recall",
                    "D",
                    "undefined",
                    "threshold",
                    "rank",
                    "mature_n",
                }
            ]
            for name, group in [
                ("actual", frame[frame.repeat.eq(-1)]),
                ("random", frame[frame.repeat.ge(0)]),
            ]:
                cohort = (
                    group.groupby(["age", "cohort"])[extras]
                    .mean()
                    .add_prefix(name + "_")
                )
                by = by.merge(cohort.reset_index(), on=["age", "cohort"])
                for key in extras:
                    ref[name + "_" + key] = ref.age.map(
                        cohort[name + "_" + key].groupby("age").sum()
                    )
                for key in ("observed_growth_length", "observed_size_length"):
                    short = (
                        group.assign(short=group[key].lt(10))
                        .groupby("age")
                        .short.mean()
                    )
                    ref[f"{name}_{key}_short_share"] = ref.age.map(short)
            for key in ["count_floor", "blocked_initial_hits", "replacement_hits"]:
                for table in (by, ref):
                    table["excess_" + key] = (
                        table["actual_" + key] - table["random_" + key]
                    )
            meta = dict(mode=mode, floor=floor, benchmark=bench)
            summary.append(ref.assign(**meta))
            detail.append(by.assign(**meta))
            subsets = [
                ("alternate_I", by.cohort.mod(2).eq(0)),
                ("alternate_II", by.cohort.mod(2).eq(1)),
            ]
            subsets += [
                (f"omit_filing_{year}", ~by.cohort.isin([year, year + 1]))
                for year in years
            ]
            for label, keep in subsets:
                grouped = (
                    by[keep]
                    .groupby("age")
                    .delta_d.agg(["mean", "min", "max", "count"])
                    .reset_index()
                )
                subset.append(grouped.assign(subset=label, **meta))
    return pd.concat(summary), pd.concat(detail), pd.concat(subset), digest.hexdigest()


def historical(years, fields, panel, mature):
    output = {
        key: []
        for key in (
            "RQ1",
            "RQ1_COHORT",
            "RQ1_RANK",
            "RQ1_RANK_DETAIL",
            "RQ3_SCHEDULE",
            "RQ3_COHORT",
            "RQ3_BOUNDARY",
            "RQ3_BOUNDARY_COHORT",
            "RQ3_ROLLING",
            "RQ3_ROLLING_COHORT",
            "RQ3_ROLLING_PAIRED",
        )
    }

    def save(key, frame):
        output[key].append(frame.assign(**meta))

    _, og, _, _ = targets(mature, "baseline", 0)
    _, original_ranks = evaluate(panel, mature, np.arange(21), "baseline", 0)

    def ranked_fields(rank):
        indices = np.flatnonzero(rank)
        return [fields[j] for j in indices[np.argsort(rank[indices])]]

    original_deferred = {
        year: set(ranked_fields(original_ranks[i, 12])[:10])
        for i, year in enumerate(years[1:])
    }
    for mode, floor in SPECS:
        meta = dict(mode=mode, floor=floor)
        result, g = evaluate(panel, mature, np.arange(21), mode, floor)
        pair_frame = path_frame([result], years, np.arange(21)).drop(columns="repeat")
        save("RQ1_COHORT", pair_frame)
        output_means = (
            pair_frame.groupby("age").mean(numeric_only=True).drop(columns="cohort")
        )
        for key in ("observed_growth_length", "observed_size_length"):
            output_means[key + "_short_pairs"] = (
                pair_frame[key].lt(10).groupby(pair_frame.age).sum()
            )
        save("RQ1", output_means.reset_index())
        _, gt, _, _ = targets(mature, mode, floor)
        ranked = {
            (year, age, 10): ranked_fields(g[i, age])
            for i, year in enumerate(years[1:])
            for age in range(13)
        }
        truth = {
            (MAIN_SAMPLE, 7, year, length, 10): set(ranked_fields(gt[i, 0])[:length])
            for i, year in enumerate(years[1:])
            for length in (5, 10, 20)
        }
        reliability = rank_reliability(ranked, truth)
        save("RQ1_RANK", reliability["rank_band_summary"])
        save("RQ1_RANK_DETAIL", reliability["rank_reliability_cohort"])
        schedules = []
        for (capacity, length), (i, year) in product(
            CAPACITY_TARGET_PAIRS, enumerate(years[1:])
        ):
            reference = dict.fromkeys(
                ranked_fields(original_ranks[i, 12])[:capacity], 12
            )
            original = set(ranked_fields(og[i, 0])[:length])
            for row, plan, _, target in schedule_rows(
                ranked, truth, MAIN_SAMPLE, 7, year, capacity, length, 10
            ):
                cross = metrics(plan, reference, original, capacity)
                row.update(
                    {
                        f"original_{k}": cross[k]
                        for k in (
                            "hits",
                            "E",
                            "added",
                            "displaced",
                            "actual_L",
                            "reference_hits",
                            "reference_used",
                            "added_fields",
                            "displaced_fields",
                        )
                    }
                )
                row.update(
                    target_out=len(original - target),
                    target_in=len(target - original),
                    target_out_fields=" ".join(sorted(original - target)),
                    target_in_fields=" ".join(sorted(target - original)),
                    early_candidates=len(ranked[year, row["early_age"], 10]),
                    late_candidates=len(ranked[year, 12, 10]),
                )
                schedules.append(row)
        annual = pd.DataFrame(schedules)
        summary = capacity_summary(annual)
        sums = [
            "original_hits",
            "original_E",
            "original_added",
            "original_displaced",
            "original_actual_L",
            "original_reference_hits",
            "target_in",
            "target_out",
        ]
        fill = annual.assign(
            short_early=annual.early_used.lt(annual.b),
            short_capacity=annual.used.lt(annual.C),
        )
        summary = summary.merge(
            fill.groupby(["C", "L", "early_age", "b"])[
                sums + ["short_early", "short_capacity"]
            ]
            .sum()
            .reset_index()
        )
        bounds, cohort_bounds = boundaries(annual, "full")
        save("RQ3_SCHEDULE", summary)
        save("RQ3_COHORT", annual)
        save("RQ3_BOUNDARY", bounds)
        save("RQ3_BOUNDARY_COHORT", cohort_bounds)
        if mode != "mature_common":
            checks = rolling(ranked, truth, cohort_bounds)
            evaluation = checks["rolling_out_of_time_cohort"].copy()
            for idx, row in evaluation.iterrows():
                ref = original_deferred[row.cohort]
                orig = truth[MAIN_SAMPLE, 7, row.cohort, 10, 10]
                hits = set(row.selected.split()) & orig
                evaluation.loc[idx, "original_deferred_displaced"] = len(
                    (ref & orig) - hits
                )
                evaluation.loc[idx, "original_deferred_added"] = len(
                    hits - (ref & orig)
                )
            totals = (
                evaluation.groupby("rule")[
                    ["original_deferred_displaced", "original_deferred_added"]
                ]
                .sum()
                .reset_index()
            )
            save("RQ3_ROLLING", checks["rolling_registry"].merge(totals, on="rule"))
            save("RQ3_ROLLING_COHORT", evaluation)
            save("RQ3_ROLLING_PAIRED", checks["rolling_paired"])
    return {
        name: pd.concat(frames, ignore_index=True) for name, frames in output.items()
    }


def run(input_dir, output_dir):
    data, h7, years, fields, panel, mature = load(input_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    diagnostics = describe_counts(years, fields, panel, mature, output_dir)
    results = historical(years, fields, panel, mature)
    matched_summary, matched_cohort, matched_subsets, uniform_sha256 = matched(
        h7, data, years
    )
    results.update(
        RQ2=matched_summary, RQ2_COHORT=matched_cohort, RQ2_SUBSETS=matched_subsets
    )
    for name, frame in results.items():
        frame.to_csv(output_dir / f"{name}.csv", index=False)
    (output_dir / "uniform_paths.sha256").write_text(
        uniform_sha256 + "\n", encoding="utf-8"
    )
    export_tables(results, diagnostics, output_dir)
