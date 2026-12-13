"""Compute size and growth rankings on calendar-aligned filing cohorts."""

from dataclasses import dataclass

import numpy as np
import pandas as pd

from .data import LAST_AGE


def divide(numerator, denominator):
    return np.divide(numerator, denominator,
                     out=np.full(np.broadcast_shapes(np.shape(numerator), np.shape(denominator)), np.nan),
                     where=denominator > 0)


def shares(counts):
    return divide(counts, counts.sum(axis=-1, keepdims=True))


def log_positive(values):
    return np.log(values, out=np.full(values.shape, np.nan), where=values > 0)


def growth(log_shares, ages):
    """Compare t at q to t-1 at q+4, retaining the same calendar cutoff."""
    return log_shares[1:, ages, :-1] - log_shares[:-1, ages + 4, :-1]


def ranks(values, eligible):
    """Rank in descending score order with ascending IPC as the tiebreaker."""
    scores = np.where(eligible & np.isfinite(values), values, -np.inf)
    order = np.argsort(-scores, axis=-1, kind="stable")
    result = np.empty_like(order)
    np.put_along_axis(result, order, np.arange(1, 1 + order.shape[-1]), axis=-1)
    return np.where(np.isfinite(scores), result, 0)


def top(rank, length):
    return (rank > 0) & (rank <= length)


def recall(observed, mature):
    return divide((observed & mature).sum(axis=-1), mature.sum(axis=-1))


def historical_recovery(counts, mature, years):
    """Compare each S4 historical snapshot with the two cohorts' H7 references."""
    ages = np.arange(LAST_AGE + 1)
    p = shares(counts)
    ref = shares(mature)[:, None, :]
    g = growth(log_positive(p), ages)
    rg = np.diff(log_positive(ref[..., :-1]), axis=0)
    valid = np.isfinite(g) & np.isfinite(rg)
    cut = np.log1p(0.10)
    size = recall(top(ranks(p[:, ages, :-1], p[:, ages, :-1] > 0), 10),
                  top(ranks(ref[..., :-1], ref[..., :-1] > 0), 10))
    grown = recall(top(ranks(g, g > cut), 10), top(ranks(rg, rg > cut), 10))
    mae = divide(np.where(valid, np.abs(g - rg), 0).sum(axis=-1), valid.sum(axis=-1))

    def all_years(pairs):
        return np.vstack([np.full((1, len(ages)), np.nan), pairs])

    by_cohort = pd.DataFrame({
        "cohort": np.repeat(years, len(ages)),
        "age": np.tile(ages, len(years)),
        "visible": counts[:, ages].sum(axis=-1).ravel(),
        "mature": np.repeat(mature.sum(axis=-1), len(ages)),
        "tv": (np.abs(p[:, ages] - ref).sum(axis=-1) / 2).ravel(),
        "growth_mae": all_years(mae).ravel(),
        "size_recall": size.ravel(),
        "growth_recall": all_years(grown).ravel(),
    })
    summary = by_cohort.groupby("age", as_index=False).agg(
        visible=("visible", "sum"), mature=("mature", "sum"),
        tv=("tv", "mean"), growth_mae=("growth_mae", "mean"),
        growth_recall=("growth_recall", "mean"),
    )
    size_same_pairs = by_cohort[by_cohort.cohort != years[0]].groupby("age").size_recall.mean()
    summary["size_recall"] = summary.age.map(size_same_pairs)
    summary["count_to_maturity"] = divide(summary.visible, summary.mature)
    return by_cohort, summary


@dataclass
class FixedReference:
    """Known-field ranks and scores from the fixed maturity population."""

    mature: np.ndarray
    ages: np.ndarray
    size: np.ndarray
    growth: np.ndarray
    size_rank: np.ndarray

    @classmethod
    def from_counts(cls, mature, ages):
        ref = shares(mature)
        size = ref[1:, None, :-1]
        return cls(mature, ages, size, np.diff(log_positive(ref[..., :-1]), axis=0)[:, None],
                   ranks(size, size > 0))

    def observed(self, counts, proportional=False):
        p = shares(counts)
        if proportional:
            p = np.broadcast_to(shares(self.mature)[:, None, :], counts.shape)
        size = p[1:, self.ages, :-1]
        g = growth(log_positive(p), self.ages)
        return ranks(size, (size > 0) & (self.size > 0)), g

    def compare(self, size_rank, g, k, threshold):
        truth_rank = ranks(self.growth, self.growth > threshold)
        growth_rank = ranks(g, (g > threshold) & np.isfinite(self.growth))
        truth, selected = top(truth_rank, k), top(growth_rank, k)
        size = recall(top(size_rank, k), top(self.size_rank, k))
        grown = recall(selected, truth)
        missed = truth & ~selected
        return {
            "size_recall": size, "growth_recall": grown, "D": size - grown,
            "undefined": (missed & ~np.isfinite(g)).sum(axis=-1),
            "threshold": (missed & (g <= threshold)).sum(axis=-1),
            "rank": (missed & (growth_rank > k)).sum(axis=-1),
            "mature_n": np.broadcast_to(truth.sum(axis=-1), g.shape[:-1]),
        }
