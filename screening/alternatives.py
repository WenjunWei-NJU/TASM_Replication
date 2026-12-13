"""Temporal validation and supplementary screening rules."""

from datetime import date

import numpy as np
import pandas as pd

from .design import GROWTH_YEARS, LATE_AGE, MAIN_SAMPLE
from .schedules import metrics, review


CAPACITY = 10
TRAINING_PAIRS = 3
MIN_EVALUATION_DATES = 5


def training_years(year, inclusive=False):
    """Use the later H7 date of each training pair when screening at Q8."""
    latest = year + 2 - 7 - (not inclusive)
    return [previous for previous in GROWTH_YEARS if previous < year and previous <= latest]


def target_for(truth, year):
    return truth[MAIN_SAMPLE, 7, year, 10, 10]


def historical_review(ranked, year, age, slots, preferred=None):
    field_order = ranked[year, age, 10] if preferred is None else preferred
    return review(field_order, ranked[year, LATE_AGE, 10], age, slots, CAPACITY)


def date_support(inclusive=False):
    rows = []
    for year in GROWTH_YEARS:
        training = training_years(year, inclusive)
        rows.append(dict(cohort=year, decision_date=date(year + 2, 12, 31), training_years=' '.join(map(str, training)),
                         training_n=len(training), eligible=len(training) >= TRAINING_PAIRS))
    return pd.DataFrame(rows)


def policy_summary(rows):
    return rows.groupby('rule').agg(
        n=('cohort', 'size'), early_hits=('early_hits', 'sum'), early_used=('early_used', 'sum'), E=('E', 'sum'),
        hits=('hits', 'sum'), used=('used', 'sum'), added=('added', 'sum'), displaced=('displaced', 'sum'),
        loss_cohorts=('hit_delta', lambda x: x.lt(0).sum()), displacement_cohorts=('displaced', lambda x: x.gt(0).sum()),
        overuse_cohorts=('used_delta', lambda x: x.gt(0).sum()),
    ).reset_index()


def rolling(ranked, truth, boundary_by_cohort):
    """Evaluate the primary rule at strict out-of-time decision dates."""
    support = date_support()
    available = support[support.eligible]
    if len(available) < MIN_EVALUATION_DATES:
        raise ValueError('Strict screening evaluation requires at least five eligible decision dates.')
    boundary = boundary_by_cohort.query('C == 10 and L == 10 and early_age == 8').set_index('cohort').core_safe
    scored = []
    paired = []
    for origin in available.itertuples():
        year = origin.cohort
        # The origin's outcomes are read only after the allocation is chosen.
        chosen = int(boundary.loc[training_years(year)].min())
        rules = dict(delay=0, fixed2=2, fixed5=5, rolling_boundary=chosen)
        plans = {rule: historical_review(ranked, year, 8, slots) for rule, slots in rules.items()}
        truth_set = target_for(truth, year)
        for rule, plan in plans.items():
            scored.append(dict(cohort=year, rule=rule, b=rules[rule], observed_boundary=boundary.loc[year],
                               b_minus_observed=rules[rule] - boundary.loc[year], training_n=origin.training_n,
                               training_years=origin.training_years, **metrics(plan, plans['delay'], truth_set, CAPACITY)))
            if rule != 'rolling_boundary':
                comparison = metrics(plans['rolling_boundary'], plan, truth_set, CAPACITY)
                reference = metrics(plan, plan, truth_set, CAPACITY)
                paired.append(dict(cohort=year, reference=rule, **comparison, reference_E=reference['E'],
                                   reference_early_hits=reference['early_hits'], E_diff=comparison['E'] - reference['E'],
                                   early_hits_diff=comparison['early_hits'] - reference['early_hits']))
    observations = pd.DataFrame(scored)
    summary = policy_summary(observations)
    for name in ('loss', 'displacement', 'overuse'):
        summary[f'{name}_share'] = summary[f'{name}_cohorts'] / summary.n
    return dict(rolling_training_origins=support, rolling_out_of_time_cohort=observations,
                rolling_registry=summary, rolling_paired=pd.DataFrame(paired))


def persistence(history, ranked, truth):
    """Compare current-rank and persistent-candidate priority at Q6 and Q8."""
    scores = history.query('threshold_pct == 10').set_index(['cohort', 'age', 'field'])['score'].to_dict()
    rows = []
    cohorts = []
    changed_fields = []
    for age in (6, 8):
        for year in GROWTH_YEARS:
            preceding, current, late = (ranked[year, quarter, 10] for quarter in (age - 1, age, LATE_AGE))
            stable = set(preceding[:10]).intersection(current[:10])
            preferred = sorted(current, key=lambda field: field not in stable)
            truth_set = target_for(truth, year)
            rank_plan = historical_review(ranked, year, age, 5)
            stable_plan = historical_review(ranked, year, age, 5, preferred)
            for label, plan in [('rank_split', rank_plan), ('persistent_split', stable_plan)]:
                rows.append(dict(cohort=year, age=age, rule=label, **metrics(plan, rank_plan, truth_set, CAPACITY)))
            rank_early = {field for field in rank_plan if rank_plan[field] == age}
            stable_early = {field for field in stable_plan if stable_plan[field] == age}
            available = len(truth_set.intersection(current))
            rank_hits = len(rank_early & truth_set)
            stable_hits = len(stable_early & truth_set)
            ceiling = min(5, available)
            cohorts.append(dict(
                cohort=year, age=age, eligible=len(current), eligible_mature=available, ceiling=ceiling,
                rank_headroom=ceiling - rank_hits, rank_early_hits=rank_hits, persistent_early_hits=stable_hits,
                rank_E=(LATE_AGE - age) * rank_hits, persistent_E=(LATE_AGE - age) * stable_hits,
                rank_final_hits=len(rank_plan.keys() & truth_set), persistent_final_hits=len(stable_plan.keys() & truth_set),
                early_swapped_slots=len(stable_early - rank_early),
            ))
            positions = {field: rank for rank, field in enumerate(current, 1)}
            for field in sorted(rank_plan.keys() | stable_plan.keys()):
                before = rank_plan.get(field)
                after = stable_plan.get(field)
                if before != after:
                    changed_fields.append(dict(cohort=year, age=age, field=field, early_rank=positions.get(field),
                                               early_growth=scores.get((year, age, field)), persistent_flag=field in stable,
                                               mature_member=field in truth_set, rank_first_review=before,
                                               persistent_first_review=after))
    observations = pd.DataFrame(rows)
    summary = observations.groupby(['age', 'rule']).agg(
        early_hits=('early_hits', 'sum'), early_used=('early_used', 'sum'), E=('E', 'sum'),
        final_hits=('hits', 'sum'), final_used=('used', 'sum'),
    ).reset_index()
    columns = ['cohort', 'age', 'field', 'early_rank', 'early_growth', 'persistent_flag', 'mature_member',
               'rank_first_review', 'persistent_first_review']
    return dict(persistence_registry=summary, persistence_cohort=observations,
                cohort_results=pd.DataFrame(cohorts), review_changes=pd.DataFrame(changed_fields, columns=columns))


def feature_groups(frame, count_cut):
    return frame.assign(
        margin_group=np.select([frame.tail_distance.isna(), frame.tail_distance.lt(0), frame.tail_distance.lt(.05)],
                               ['no_tenth', 'negative', 'near'], default='above'),
        support_group=frame.visible_support.ge(count_cut),
    )


def adaptive_estimates(training, current):
    """Estimate mature-list membership using only available training outcomes."""
    if training.empty:
        return [np.nan] * len(current)
    count_cut = training.visible_support.median()
    overall_rate = training.hit.mean()
    strength = 10
    training = feature_groups(training, count_cut)
    estimates = []
    for field in feature_groups(current, count_cut).itertuples():
        rank_group = training[training.rank_group.eq(field.rank_group)]
        if rank_group.cohort.nunique() < TRAINING_PAIRS:
            estimates.append(np.nan)
            continue
        rate = (rank_group.hit.sum() + strength * overall_rate) / (len(rank_group) + strength)
        cell = rank_group[rank_group.margin_group.eq(field.margin_group) & rank_group.support_group.eq(field.support_group)]
        if cell.cohort.nunique() >= TRAINING_PAIRS:
            rate = (cell.hit.sum() + strength * rate) / (len(cell) + strength)
        estimates.append(rate)
    return estimates


def adaptive(history, ranked, truth, timing_overview):
    """Evaluate the supplementary adaptive rule with its inclusive calendar."""
    candidates = history.query('threshold_pct == 10 and age == 8').copy()
    candidates['rank_group'] = ((candidates['rank'] - 1) // 5).clip(upper=4) + 1
    candidates['visible_support'] = candidates[['visible_current', 'visible_prior']].min(axis=1)
    support = date_support(inclusive=True)
    core = timing_overview.query('sample == @MAIN_SAMPLE and k == 10 and threshold_pct == 10 and 0 < early_limit < 10')
    tradeoff = core.hit_delta.ne(0).any() or core.used_delta.ne(0).any() or core.displaced_hits.gt(0).any()
    admitted = tradeoff and support.eligible.sum() >= MIN_EVALUATION_DATES
    scored = []
    paired = []
    for year in support.loc[support.eligible & admitted, 'cohort']:
        training = candidates[candidates.cohort.isin(training_years(year, inclusive=True))].copy()
        training['hit'] = [field in target_for(truth, previous) for previous, field in zip(training.cohort, training.field)]
        current = candidates[candidates.cohort.eq(year)].copy()
        current['probability'] = adaptive_estimates(training, current)
        nominated = current[current.probability.ge(.90)].sort_values(['probability', 'rank', 'field'], ascending=[False, True, True])
        preferred = nominated.head(CAPACITY).field.tolist()
        slots = len(preferred)
        plans = dict(adaptive=historical_review(ranked, year, 8, slots, preferred),
                     same_size_rank=historical_review(ranked, year, 8, slots), fixed5=historical_review(ranked, year, 8, 5))
        truth_set = target_for(truth, year)
        for rule, plan in plans.items():
            scored.append(dict(cohort=year, rule=rule, **metrics(plan, plan, truth_set, CAPACITY)))
            if rule != 'adaptive':
                delta = metrics(plans['adaptive'], plan, truth_set, CAPACITY)
                reference = metrics(plan, plan, truth_set, CAPACITY)
                paired.append(dict(cohort=year, reference=rule, early_used_delta=delta['early_used'] - reference['early_used'],
                                   early_hit_delta=delta['early_hits'] - reference['early_hits'], hit_delta=delta['hit_delta'],
                                   used_delta=delta['used_delta'], added_hits=delta['added_fields'], displaced_hits=delta['displaced_fields'],
                                   same_early=delta['early_fields'] == reference['early_fields'], same_final=delta['complete_equal']))
    observations = pd.DataFrame(scored)
    summary = policy_summary(observations) if not observations.empty else pd.DataFrame(
        columns=['rule', 'n', 'early_hits', 'early_used', 'E', 'hits', 'used', 'added', 'displaced', 'loss_cohorts',
                 'displacement_cohorts', 'overuse_cohorts'])
    if observations.empty:
        observations = pd.DataFrame(columns=['cohort', 'rule', 'early_hits', 'early_used', 'E', 'hits', 'used'])
    pair_columns = ['cohort', 'reference', 'early_used_delta', 'early_hit_delta', 'hit_delta', 'used_delta', 'added_hits',
                    'displaced_hits', 'same_early', 'same_final']
    return dict(adaptive_registry=summary, adaptive_origins=support.assign(admitted=admitted),
                adaptive_out_of_time_scores=observations, adaptive_paired=pd.DataFrame(paired, columns=pair_columns))
