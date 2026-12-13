"""Matched-volume arrival draws that reuse each cohort across adjacent pairs."""

from collections.abc import Iterator
from dataclasses import dataclass

import numpy as np

from .data import count_cube


PRIMARY_SEED = 20261201
INDEPENDENT_SEEDS = (2026120301, 2026120302)
HORIZON_SEEDS = {5: 2026120355, 8: 2026120358, 10: 2026120360}


@dataclass
class CalendarPool:
    groups: list[np.ndarray]
    mature: np.ndarray
    counts: np.ndarray
    channel: int


def calendar_pool(data, years, fields, target):
    """Build two-channel H7 arrival bins in the order of the original draws."""
    mature = []
    counts = []
    groups = []
    channel = int(target == "G")
    for year in years:
        cohort = data[data.cohort == year]
        if channel:
            cohort = cohort[cohort.grant_age <= 28]
        recent = count_cube(cohort.groupby(["first_age", "field"], as_index=False).n.sum(),
                            {"first_age": range(29), "field": fields})
        grants = count_cube(cohort.groupby(["grant_age", "field"], as_index=False).n.sum(),
                            {"grant_age": range(29), "field": fields})
        mature.append(recent.sum(axis=0))
        counts.append((recent, grants)[channel].cumsum(axis=0))
        groups.append(cohort.groupby(["first_age", "grant_age"], as_index=False, sort=True)
                      .n.sum().to_numpy(dtype=np.int64))
    return CalendarPool(groups, np.stack(mature), np.stack(counts), channel)


def calendar_draw(rng, pool):
    counts = np.zeros_like(pool.counts)
    for year_index, (mature, groups) in enumerate(zip(pool.mature, pool.groups)):
        remaining = mature.copy()
        for j, (first_age, grant_age, n) in enumerate(groups):
            last = j == len(groups) - 1
            draw = remaining if last else rng.multivariate_hypergeometric(remaining, n)
            if pool.channel == 0:
                counts[year_index, first_age] += draw
            elif grant_age < 29:
                counts[year_index, grant_age] += draw
            if not last:
                remaining -= draw
    return counts.cumsum(axis=1)


def calendar_draws(pools, repeats) -> Iterator[tuple[int, str, np.ndarray]]:
    # The original generator draws A and then G for each repeat, sharing RNG state.
    rng = np.random.default_rng(PRIMARY_SEED)
    for repeat in range(repeats):
        for target in ("A", "G"):
            yield repeat, target, calendar_draw(rng, pools[target])


def volume_draw(rng, mature, slots, *, skip_empty=False):
    """Draw successive increments conditional on observed cumulative counts."""
    simulated = np.empty((*slots.shape, mature.shape[-1]), dtype=np.int64)
    for i, total in enumerate(mature):
        remaining = total.copy()
        for j, increment in enumerate(np.diff(slots[i], prepend=0)):
            if increment or not skip_empty:
                remaining -= rng.multivariate_hypergeometric(remaining, increment)
            simulated[i, j] = total - remaining
    return simulated


def stratified_cube(strata, years, fields):
    return count_cube(strata, {"cohort": years, "filing_quarter": range(1, 5),
                               "first_age": range(29), "field": fields}).cumsum(axis=2)


def stratified_draw(rng, counts):
    n_years, n_strata, _, n_fields = counts.shape
    mature = counts[:, :, -1].reshape(-1, n_fields)
    # The published stratified paths draw through Q16, the final aligned cutoff.
    slots = counts[:, :, :17].sum(axis=-1).reshape(-1, 17)
    simulated = volume_draw(rng, mature, slots, skip_empty=True)
    return simulated.reshape(n_years, n_strata, 17, n_fields).sum(axis=1)
