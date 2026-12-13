"""Historical growth rankings, maturity lists, and staged review schedules."""

from itertools import product
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

from . import alternatives, schedules
from .design import CAPACITIES, COMMON_SAMPLE, GROWTH_YEARS, HORIZONS, LATE_AGE, MAIN_SAMPLE, THRESHOLDS, UNKNOWN


RANK_COLUMNS = [
    'field', 'score', 'visible_current', 'visible_prior', 'visible_current_total', 'visible_prior_total',
    'rank', 'tenth_score', 'tail_distance', 'cohort', 'age', 'threshold_pct',
]


def log_shares(counts):
    """The denominator includes applications of unknown IPC class."""
    with np.errstate(divide='ignore', invalid='ignore'):
        return np.log(counts / counts.sum())


def growth_scores(current, prior):
    with np.errstate(invalid='ignore'):
        return log_shares(current) - log_shares(prior)


def eligible_ranking(fields, scores, threshold):
    mask = (fields != UNKNOWN) & np.isfinite(scores) & (scores > np.log1p(threshold / 100))
    indices = np.flatnonzero(mask)
    # The field vector is alphabetical, so stable sorting also resolves ties.
    return indices[np.argsort(-scores[indices], kind='stable')]


def historical_rankings(counts):
    """Compare adjacent filing cohorts as observed on the same calendar date."""
    if counts.duplicated(['cohort', 'age', 'field']).any():
        raise ValueError('Historical panel has duplicate cohort–age–field observations.')
    panel = counts.pivot(index=['cohort', 'age'], columns='field', values='n').fillna(0).sort_index(axis=1)
    needed = {(y, age) for y in GROWTH_YEARS for age in range(LATE_AGE + 1)}
    needed.update((y - 1, age + 4) for y in GROWTH_YEARS for age in range(LATE_AGE + 1))
    missing = sorted(needed.difference(panel.index))
    if missing:
        raise ValueError(f'Historical panel lacks required S4/frozen cohort–age rows: {missing[:6]}')
    if (panel < 0).any().any():
        raise ValueError('Historical panel counts must be nonnegative.')
    panel = panel.astype('int64')
    fields = panel.columns.to_numpy()
    counts_by_age = {key: row for key, row in zip(panel.index, panel.to_numpy())}
    frames = []
    ranked = {}
    for year, age in product(GROWTH_YEARS, range(LATE_AGE + 1)):
        current = counts_by_age[year, age]
        prior = counts_by_age[year - 1, age + 4]
        scores = growth_scores(current, prior)
        for threshold in THRESHOLDS:
            ix = eligible_ranking(fields, scores, threshold)
            ranked[year, age, threshold] = fields[ix].tolist()
            tenth = scores[ix[9]] if len(ix) >= 10 else np.nan
            if len(ix):
                frames.append(pd.DataFrame(dict(
                    field=fields[ix], score=scores[ix], visible_current=current[ix], visible_prior=prior[ix],
                    visible_current_total=current.sum(), visible_prior_total=prior.sum(),
                    rank=np.arange(1, len(ix) + 1), tenth_score=tenth, tail_distance=scores[ix] - tenth,
                    cohort=year, age=age, threshold_pct=threshold,
                ), columns=RANK_COLUMNS))
    history = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame(columns=RANK_COLUMNS)
    return history, ranked


def mature_members(counts):
    """Define mature growth targets from each filing cohort's own horizon."""
    horizons = set(counts['h'])
    if not set(HORIZONS).issubset(horizons):
        raise ValueError(f'Formal application records lack maturity horizons {sorted(set(HORIZONS) - horizons)}.')
    panel = counts.pivot(index=['h', 'cohort'], columns='field', values='n').fillna(0).sort_index(axis=1)
    fields = panel.columns.to_numpy()
    counts_by_cohort = {key: row for key, row in zip(panel.index, panel.to_numpy())}
    rows = []
    truth = {}
    for horizon in HORIZONS:
        sample_specs = [(COMMON_SAMPLE, range(2006, 2016), (10,), (10,))]
        if horizon == 7:
            sample_specs.append((MAIN_SAMPLE, GROWTH_YEARS, CAPACITIES, THRESHOLDS))
        for sample, years, lengths, thresholds in sample_specs:
            for year in years:
                current, prior = (horizon, year), (horizon, year - 1)
                if current not in counts_by_cohort or prior not in counts_by_cohort:
                    raise ValueError(f'Formal application records lack the H{horizon} cohort pair ending in {year}.')
                scores = growth_scores(counts_by_cohort[current], counts_by_cohort[prior])
                for threshold in thresholds:
                    order = eligible_ranking(fields, scores, threshold)
                    for length in lengths:
                        target = set(fields[order[:length]])
                        truth[sample, horizon, year, length, threshold] = target
                        rows.extend((horizon, length, threshold, sample, year, field) for field in sorted(target))
    return pd.DataFrame(rows, columns=['h', 'k', 'threshold_pct', 'sample', 'cohort', 'field']), truth


def rank_reliability(ranked, truth):
    rows = []
    for year, age in product(GROWTH_YEARS, range(LATE_AGE + 1)):
        target = truth[MAIN_SAMPLE, 7, year, 10, 10]
        following = {field: rank for rank, field in enumerate(ranked.get((year, age + 1, 10), []), 1)}
        deferred = {field: rank for rank, field in enumerate(ranked[year, LATE_AGE, 10], 1)}
        for i, field in enumerate(ranked[year, age, 10][:20], 1):
            next_rank = following.get(field, np.nan)
            q12_rank = deferred.get(field, np.nan)
            rank_band = (i - 1) // 5 + 1
            rows.append((year, age, field, i, field in target, next_rank, q12_rank, rank_band,
                         next_rank == i, np.isfinite(next_rank) and (next_rank - 1) // 5 + 1 == rank_band,
                         i <= 10 and (not np.isfinite(next_rank) or next_rank > 10),
                         i <= 10 and (not np.isfinite(q12_rank) or q12_rank > 10)))
    detail = pd.DataFrame(rows, columns=['cohort', 'age', 'field', 'rank', 'hit', 'next_rank', 'q12_rank', 'rank_bin',
                                        'next_same_rank', 'next_same_bin', 'next_top10_exit', 'q12_top10_exit'])
    detail = detail.astype(dict(hit='bool', age='int64', rank='int64', rank_bin='int64', next_rank='float64', q12_rank='float64',
                                next_same_rank='bool', next_same_bin='bool', next_top10_exit='bool', q12_top10_exit='bool'))
    augmented = detail.assign(next_observable=detail.age < LATE_AGE, next_eligible=detail.next_rank.notna(),
                              next_shift=(detail.next_rank - detail['rank']).abs(), q12_eligible=detail.q12_rank.notna())

    def summarize(rank_kind):
        stats = augmented.groupby(['age', rank_kind]).agg(
            eligible=('hit', 'size'), hits=('hit', 'sum'), next_eligible=('next_eligible', 'sum'),
            next_observable=('next_observable', 'sum'), next_same_rank=('next_same_rank', 'sum'),
            next_same_bin=('next_same_bin', 'sum'), median_abs_rank_change_if_eligible=('next_shift', 'median'),
            next_top10_exit=('next_top10_exit', 'sum'), q12_eligible=('q12_eligible', 'sum'), q12_top10_exit=('q12_top10_exit', 'sum'),
        ).reset_index()
        stats['hit_rate'] = stats.hits / stats.eligible
        stats['next_rank_retention'] = stats.next_same_rank / stats.next_observable.replace(0, np.nan)
        stats['next_bin_retention'] = stats.next_same_bin / stats.next_observable.replace(0, np.nan)
        stats.loc[stats.age.eq(LATE_AGE), 'next_top10_exit'] = np.nan
        return stats

    index = pd.MultiIndex.from_product([range(LATE_AGE + 1), range(1, 21)], names=['age', 'rank'])
    matrix = summarize('rank').set_index(['age', 'rank']).reindex(index).reset_index()
    counts = ['eligible', 'hits', 'next_eligible', 'next_observable', 'next_same_rank', 'next_same_bin',
              'q12_eligible', 'q12_top10_exit']
    matrix[counts] = matrix[counts].fillna(0).astype(int)
    by_cohort = detail.groupby(['cohort', 'age', 'rank_bin']).agg(eligible=('hit', 'size'), hits=('hit', 'sum')).reset_index()
    return dict(rank_reliability_cohort=detail, rank_reliability_matrix=matrix,
                rank_band_summary=summarize('rank_bin'), rank_band_cohort=by_cohort)


def write_tables(tables, directory):
    directory.mkdir(parents=True, exist_ok=True)
    for name, frame in tables.items():
        frame.to_csv(directory / f'{name}.csv', index=False)


def run_frames(historical_counts, mature_counts, output_dir):
    """Run the analyses from the counts extracted by :func:`run`."""
    historical, ranked = historical_rankings(historical_counts)
    members, truth = mature_members(mature_counts)
    timing, capacity, boundaries = schedules.summarize(ranked, truth)
    timing.update(rank_reliability(ranked, truth))
    write_tables(dict(historical_rankings=historical, mature_members=members, **timing), output_dir / 'timing')
    write_tables(dict(**capacity, **alternatives.rolling(ranked, truth, boundaries)), output_dir / 'capacity')
    write_tables(alternatives.persistence(historical, ranked, truth), output_dir / 'persistence')
    write_tables(alternatives.adaptive(historical, ranked, truth, timing['strategy_registry']), output_dir / 'adaptive')


def run(historical_panel: Path, formal_applications: Path, output_dir: Path):
    """Run the screening analyses from the reconstructed Parquet inputs."""
    for path in (historical_panel, formal_applications):
        if not Path(path).is_file():
            raise FileNotFoundError(f'Missing reconstructed data: {path}')
    with duckdb.connect() as db:
        historical_counts = db.execute('''
            SELECT cohort, age, field, n FROM read_parquet(?)
            WHERE layer = 'S4' AND policy = 'frozen' AND age BETWEEN 0 AND 16
        ''', [str(historical_panel)]).df()
        mature_counts = db.execute('''
            SELECT h, cohort, frozen AS field, count(*) AS n
            FROM read_parquet(?) WHERE h IN (5, 7, 8, 10)
            GROUP BY h, cohort, frozen
        ''', [str(formal_applications)]).df()
    run_frames(historical_counts, mature_counts, Path(output_dir))
