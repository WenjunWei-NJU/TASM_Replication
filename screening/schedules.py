"""Rank-ordered reviews, timing gain, and capacity boundaries."""

from itertools import product

import numpy as np
import pandas as pd

from .design import CAPACITIES, COMMON_SAMPLE, EARLY_AGES, GROWTH_YEARS, HORIZONS, LATE_AGE, MAIN_SAMPLE, THRESHOLDS


CAPACITY_TARGET_PAIRS = ((5, 10), (10, 5), (10, 10), (10, 20), (20, 10))
FLAGS = ('complete_equal', 'mature_equal', 'core_safe', 'nonnegative')


def strategy_name(age, early_slots, capacity):
    if early_slots == 0:
        return 'Q12_late'
    suffix = 'all' if early_slots == capacity else f'E{early_slots}'
    return f'Q{age}_{suffix}'


def review(early, late, age, early_slots, capacity):
    """Select up to the slot limit and let unused slots remain unfilled."""
    first = early[:early_slots]
    selected = dict.fromkeys(first, age)
    # Fully early schedules do not have a later stage.
    if early_slots < capacity:
        remaining = [field for field in late if field not in selected][:capacity - len(first)]
        selected.update(dict.fromkeys(remaining, LATE_AGE))
    return selected


def metrics(plan, deferred, truth, capacity):
    actual, reference = set(plan), set(deferred)
    early = {field for field, age in plan.items() if age < LATE_AGE}
    hits, deferred_hits = actual & truth, reference & truth
    added, displaced = hits - deferred_hits, deferred_hits - hits
    used = len(actual)
    target_size = len(truth)
    early_hits = len(hits & early)
    return dict(
        early_used=len(early), early_hits=early_hits, early_hit_rate=early_hits / len(early) if early else np.nan,
        early_recall=early_hits / target_size if truth else np.nan,
        E=sum(LATE_AGE - plan[field] for field in hits), hits=len(hits), reference_hits=len(deferred_hits),
        used=used, late_used=used - len(early), reference_used=len(reference), unused=capacity - used,
        utilization=used / capacity, actual_L=target_size, actual_ratio=capacity / target_size if truth else np.nan,
        ceiling=min(capacity, target_size) / target_size if truth else np.nan,
        recall=len(hits) / target_size if truth else np.nan, precision=len(hits) / used if used else np.nan,
        false_in=len(actual - truth), misses=len(truth - actual), added=len(added), displaced=len(displaced),
        hit_delta=len(added) - len(displaced), used_delta=used - len(reference), early_nested=early <= reference,
        complete_equal=actual == reference, mature_equal=hits == deferred_hits, core_safe=not displaced and used <= len(reference),
        nonnegative=len(hits) >= len(deferred_hits), count_equal=len(hits) == len(deferred_hits),
        selected=' '.join(sorted(actual)), delayed=' '.join(sorted(reference)), early_fields=' '.join(sorted(early)),
        added_fields=' '.join(sorted(added)), displaced_fields=' '.join(sorted(displaced)),
    )


def prefix(flags):
    """Largest initial run of feasible allocations, including zero slots."""
    flags = list(flags)
    return next((slots - 1 for slots, flag in enumerate(flags) if not flag), len(flags) - 1)


def schedule_rows(ranked, truth, sample, horizon, year, capacity, length, threshold):
    late = ranked[year, LATE_AGE, threshold]
    deferred = review([], late, LATE_AGE, 0, capacity)
    target = truth[sample, horizon, year, length, threshold]
    options = [(LATE_AGE, 0), *product(EARLY_AGES, range(1, capacity + 1))]
    for age, early_slots in options:
        plan = review(ranked[year, age, threshold], late, age, early_slots, capacity)
        entry = dict(sample=sample, h=horizon, cohort=year, C=capacity, L=length, threshold_pct=threshold,
                     strategy=strategy_name(age, early_slots, capacity), early_age=age, b=early_slots,
                     **metrics(plan, deferred, target, capacity))
        yield entry, plan, deferred, target


def nondominated(group):
    scores = group[['E', 'hits', 'used']].to_numpy() * [1, 1, -1]
    dominates = (scores[:, None] >= scores[None, :]).all(axis=2) & (scores[:, None] > scores[None, :]).any(axis=2)
    return ~dominates.any(axis=0)


def timing_summary(rows):
    keys = ['sample', 'h', 'k', 'threshold_pct', 'strategy', 'early_age', 'early_limit']
    counts = ['E', 'hits', 'used', 'unused', 'mature_n', 'early_used', 'early_hits', 'early_empty', 'new_hits',
              'displaced_hits', 'hit_delta', 'used_delta', 'false_in', 'misses', 'early_nested', 'complete_equal',
              'mature_equal', 'count_equal']
    overview = rows.groupby(keys).agg(
        **{field: (field, 'sum') for field in counts}, cohorts=('cohort', 'nunique'),
        positive=('hit_delta', lambda x: x.gt(0).sum()), negative=('hit_delta', lambda x: x.lt(0).sum()),
        zero=('hit_delta', lambda x: x.eq(0).sum()), any_displacement=('displaced_hits', lambda x: x.gt(0).sum()),
        any_new=('new_hits', lambda x: x.gt(0).sum()),
    ).reset_index()
    overview['early_hit_rate'] = overview.early_hits / overview.early_used.replace(0, np.nan)
    overview['early_recall'] = overview.early_hits / overview.mature_n.replace(0, np.nan)
    overview['recall'] = overview.hits / overview.mature_n.replace(0, np.nan)
    overview['precision'] = overview.hits / overview.used.replace(0, np.nan)
    overview['utilization'] = overview.used / (overview.k * overview.cohorts)
    overview['non_dominated'] = False
    for index in overview.groupby(keys[:4]).groups.values():
        overview.loc[index, 'non_dominated'] = nondominated(overview.loc[index])
    return overview


def capacity_summary(rows):
    keys = ['C', 'L', 'strategy', 'early_age', 'b']
    counts = ['early_hits', 'early_used', 'E', 'hits', 'used', 'unused', 'actual_L', 'false_in', 'misses', 'added',
              'displaced', 'hit_delta', 'used_delta', 'reference_used', 'complete_equal', 'mature_equal']
    result = rows.groupby(keys).agg(
        **{field: (field, 'sum') for field in counts}, n=('cohort', 'size'),
        utilization=('utilization', 'mean'), ceiling=('ceiling', 'mean'), mean_actual_ratio=('actual_ratio', 'mean'),
        min_actual_L=('actual_L', 'min'), max_actual_L=('actual_L', 'max'),
        loss_cohorts=('hit_delta', lambda x: x.lt(0).sum()), gain_cohorts=('hit_delta', lambda x: x.gt(0).sum()),
        displaced_cohorts=('displaced', lambda x: x.gt(0).sum()), overuse_cohorts=('used_delta', lambda x: x.gt(0).sum()),
        worst_hit_loss=('hit_delta', lambda x: max(0, -x.min())), max_displaced=('displaced', 'max'),
        max_used_increase=('used_delta', lambda x: max(0, x.max())),
    ).reset_index()
    result['recall'] = result.hits / result.actual_L.replace(0, np.nan)
    result['early_recall'] = result.early_hits / result.actual_L.replace(0, np.nan)
    result['early_hit_rate'] = result.early_hits / result.early_used.replace(0, np.nan)
    result['precision'] = result.hits / result.used.replace(0, np.nan)
    result['loss_share'] = result.loss_cohorts / result.n
    result['displacement_share'] = result.displaced_cohorts / result.n
    result['overuse_share'] = result.overuse_cohorts / result.n
    result['frontier'] = False
    for index in result.groupby(['C', 'L']).groups.values():
        result.loc[index, 'frontier'] = nondominated(result.loc[index])
    return result


def boundaries(rows, label):
    by_cohort = []
    overall = []
    for (capacity, length), spec in rows.groupby(['C', 'L']):
        for age in EARLY_AGES:
            candidates = spec[spec.early_age.eq(age) | spec.b.eq(0)].sort_values('b')
            meta = dict(sample=label, C=capacity, L=length, early_age=age)
            local = [dict(**meta, cohort=year, **{name: prefix(group[name]) for name in FLAGS})
                     for year, group in candidates.groupby('cohort')]
            by_cohort.extend(local)
            slots = candidates.groupby('b')
            pooled = slots[list(FLAGS)].all()
            pooled['core_safe'] = slots.displaced.sum().eq(0) & slots.used_delta.sum().le(0)
            pooled['nonnegative'] = slots.hit_delta.sum().ge(0)
            for name in FLAGS:
                individual = [row[name] for row in local]
                common = min(individual)
                outcomes = candidates[candidates.b.eq(common)]
                failed = candidates[candidates.b.eq(common + 1) & ~candidates[name]].cohort
                overall.append(dict(
                    **meta, criterion=name, cohorts=len(local), common_boundary=common, pooled_boundary=prefix(pooled[name]),
                    median_cohort=np.median(individual), min_cohort=common, max_cohort=max(individual),
                    first_failed_years=' '.join(map(str, failed)), E_at_common=outcomes.E.sum(),
                    hits_at_common=outcomes.hits.sum(), used_at_common=outcomes.used.sum(),
                ))
    return pd.DataFrame(overall), pd.DataFrame(by_cohort)


def summarize(ranked, truth):
    timing = [row for capacity, pct, year in product(CAPACITIES, THRESHOLDS, GROWTH_YEARS)
              for row, *_ in schedule_rows(ranked, truth, MAIN_SAMPLE, 7, year, capacity, capacity, pct)]
    timing.extend(row for h, year in product(HORIZONS, range(2006, 2016))
                  for row, *_ in schedule_rows(ranked, truth, COMMON_SAMPLE, h, year, 10, 10, 10))
    timing_rows = pd.DataFrame(timing).rename(columns={'C': 'k', 'b': 'early_limit', 'actual_L': 'mature_n',
                                                       'added': 'new_hits', 'displaced': 'displaced_hits'})
    timing_rows['early_empty'] = timing_rows.early_limit - timing_rows.early_used
    timing_aggregate = timing_summary(timing_rows)
    timing_tables = dict(strategy_cohort=timing_rows, strategy_registry=timing_aggregate,
                         pareto_frontier=timing_aggregate[timing_aggregate.non_dominated])

    main = timing_rows.query('sample == @MAIN_SAMPLE and h == 7 and k == 10 and threshold_pct == 10')
    alternatives = [(f'omit_application_{year}', main[~main.cohort.isin([year, year + 1])]) for year in range(2005, 2019)]
    alternatives.append(('exclude_growth_2006', main[main.cohort.ne(2006)]))
    timing_tables['time_dependence'] = pd.concat([timing_summary(data).assign(subset=label) for label, data in alternatives],
                                                 ignore_index=True)
    sensitivity = timing_rows.query('sample == @MAIN_SAMPLE and h == 7').rename(columns={'k': 'C', 'early_limit': 'b'})
    threshold_boundaries = []
    for threshold, values in sensitivity.groupby('threshold_pct'):
        horizon_bounds, _ = boundaries(values.rename(columns={'displaced_hits': 'displaced'}), 'full')
        threshold_boundaries.append(horizon_bounds.assign(threshold_pct=threshold))
    timing_tables['threshold_boundaries'] = pd.concat(threshold_boundaries, ignore_index=True)

    rows = []
    changes = []
    for (capacity, length), year in product(CAPACITY_TARGET_PAIRS, GROWTH_YEARS):
        late = {field: rank for rank, field in enumerate(ranked[year, LATE_AGE, 10], 1)}
        for row, plan, deferred, target in schedule_rows(ranked, truth, MAIN_SAMPLE, 7, year, capacity, length, 10):
            rows.append(row)
            for change, fields in [('added', plan.keys() - deferred.keys()), ('displaced', deferred.keys() - plan.keys())]:
                for field in sorted(fields):
                    changes.append(dict(
                        cohort=year, C=capacity, L=length, strategy=row['strategy'], early_age=row['early_age'], b=row['b'],
                        field=field, change=change, mature=field in target, first_review=plan.get(field), q12_rank=late.get(field),
                    ))
    capacity_rows = pd.DataFrame(rows)
    capacity_overview = capacity_summary(capacity_rows)
    common, annual = boundaries(capacity_rows, 'full')
    variants = [(f'omit_application_{year}', capacity_rows[~capacity_rows.cohort.isin([year, year + 1])])
                for year in range(2005, 2019)]
    variants.append(('exclude_growth_2006', capacity_rows[capacity_rows.cohort.ne(2006)]))
    omit_bounds = pd.concat([boundaries(data, label)[0] for label, data in variants], ignore_index=True)
    columns = ['cohort', 'C', 'L', 'strategy', 'early_age', 'b', 'field', 'change', 'mature', 'first_review', 'q12_rank']
    capacity_tables = dict(strategy_cohort=capacity_rows, strategy_registry=capacity_overview,
                           pareto_frontier=capacity_overview[capacity_overview.frontier],
                           boundary_registry=common, boundary_by_cohort=annual,
                           time_dependence_boundaries=omit_bounds, candidate_migrations=pd.DataFrame(changes, columns=columns))
    return timing_tables, capacity_tables, annual
