"""Relative-visibility identities and common-support growth diagnostics."""

import numpy as np
import pandas as pd

from .metrics import divide, growth, log_positive, ranks, shares, top


class VisibilityDiagnostics:
    def __init__(self, counts, reference, years, fields):
        self.reference = reference
        self.years = years
        self.fields = fields[:-1]
        self.ages = reference.ages
        self.check_ages = [age for age in (8, 12) if age in self.ages]
        self.check_indices = [list(self.ages).index(age) for age in self.check_ages]
        self.threshold = np.log1p(.10)
        self.observed_growth = growth(log_positive(shares(counts)), self.ages)
        self.error = self.observed_growth - reference.growth
        self.visibility = divide(counts, reference.mature[:, None, :])
        total = divide(counts.sum(axis=-1), reference.mature.sum(axis=-1)[:, None])
        self.relative = divide(self.visibility, total[:, :, None])
        self.relative_change = growth(log_positive(self.relative), self.ages)
        self.hit_counts = np.zeros_like(self.observed_growth, dtype=np.int64)
        self.repeats = 0
        self.records = []
        self.visible = counts

    def collect(self, repeat, random_growth):
        rank = ranks(random_growth, (random_growth > self.threshold) & np.isfinite(self.reference.growth))
        self.hit_counts += top(rank, 10)
        self.repeats += 1
        random_error = random_growth - self.reference.growth
        for age, idx in zip(self.check_ages, self.check_indices):
            actual, sampled = self.error[:, idx], random_error[:, idx]
            support = np.isfinite(actual) & np.isfinite(sampled)
            self._summarize(age, repeat, "observed_matched", actual[support])
            self._summarize(age, repeat, "uniform_matched", sampled[support])

    def _summarize(self, age, repeat, design, errors):
        stat = {"age": age, "repeat": repeat, "design": design, "n": len(errors)}
        if len(errors):
            percentiles = np.quantile(errors, [.05, .25, .50, .75, .95])
            stat.update(zip(["p05", "p25", "median", "p75", "p95"], percentiles))
            stat.update(mean=errors.mean(), median_abs=np.median(np.abs(errors)),
                        p90_abs=np.quantile(np.abs(errors), .90), negative_share=(errors < 0).mean())
        else:
            stat.update(dict.fromkeys(["p05", "p25", "median", "p75", "p95", "mean", "median_abs",
                                      "p90_abs", "negative_share"], np.nan))
        self.records.append(stat)

    def write(self, output, cohort_summary):
        level = np.isfinite(self.relative[:, self.ages, :-1])
        positive = np.isfinite(self.relative_change)
        support = pd.DataFrame([("Share identity", level.size, level.sum()),
                                ("Growth identity", positive.size, positive.sum())],
                               columns=["identity", "total", "supported"])
        support["unsupported"] = support.total - support.supported
        support.to_csv(output / "visibility_support.csv", index=False)

        age = self.ages
        pair = pd.MultiIndex.from_product([self.years[1:], age, self.fields],
                                          names=["cohort", "age", "field"]).to_frame(index=False)
        truth = ranks(self.reference.growth, self.reference.growth > self.threshold)
        actual = ranks(self.observed_growth, (self.observed_growth > self.threshold)
                       & np.isfinite(self.reference.growth))
        size = self.observed_growth.shape
        series = dict(actual_growth=self.observed_growth,
                      mature_growth=self.reference.growth, mature_rank=truth, actual_rank=actual,
                      growth_error=self.error, relative_log_change=self.relative_change,
                      random_in_top_freq=self.hit_counts / self.repeats,
                      observable_n=self.visible[1:, age, :-1], prior_observable_n=self.visible[:-1, age + 4, :-1],
                      relative_visibility=self.relative[1:, age, :-1],
                      prior_relative_visibility=self.relative[:-1, age + 4, :-1])
        for name, values in series.items():
            pair[name] = np.broadcast_to(values, size).ravel()
        pair["mature_in_top"] = top(pair.mature_rank, 10)
        pair["actual_in_top"] = top(pair.actual_rank, 10)
        pair["outcome"] = np.select(
            [~pair.mature_in_top, pair.actual_in_top, pair.actual_growth.isna(),
             pair.actual_growth <= self.threshold],
            ["nonmember", "hit", "undefined", "threshold"], default="rank",
        )
        pair.to_csv(output / "relative_visibility_by_field.csv", index=False)
        diagnostics = pair[pair.mature_in_top & pair.age.isin(self.check_ages)].copy()
        diagnostics["absolute_growth_error"] = diagnostics.growth_error.abs()
        diagnostics["rank_change"] = (diagnostics.actual_rank - diagnostics.mature_rank).where(
            diagnostics.actual_rank > 0
        )
        diagnostics.groupby(["age", "outcome"], as_index=False).agg(
            n=("field", "size"), defined=("growth_error", "count"),
            median_signed=("growth_error", "median"), median_absolute=("absolute_growth_error", "median"),
            median_rank_change=("rank_change", "median"),
        ).to_csv(output / "growth_omission_diagnostics.csv", index=False)

        for case_age, idx in zip(self.check_ages, self.check_indices):
            actual_error = self.error[:, idx]
            self._summarize(case_age, -1, "observed_all_positive", actual_error[np.isfinite(actual_error)])
        distributions = pd.DataFrame(self.records)
        distributions.to_csv(output / "growth_errors_by_path.csv", index=False)
        distributions.drop(columns="repeat").groupby(["age", "design"], as_index=False).median().to_csv(
            output / "growth_error_summary.csv", index=False
        )
        visibility_quartiles(pair).to_csv(output / "visibility_q8_quartiles.csv", index=False)
        select_case(pair, cohort_summary, output)


def visibility_quartiles(pair):
    observed = pair[(pair.age == 8) & pair.relative_log_change.notna()].copy()
    shift = observed.relative_log_change.abs()
    cuts = shift.quantile([.25, .5, .75]).to_numpy()
    observed["quartile"] = np.searchsorted(cuts, shift, side="left") + 1
    observed["actual_miss"] = np.where(observed.mature_in_top, ~observed.actual_in_top, np.nan)
    observed["uniform_miss"] = np.where(observed.mature_in_top, 1 - observed.random_in_top_freq, np.nan)
    return observed.groupby("quartile", as_index=False).agg(
        fields=("field", "size"), mature_members=("mature_in_top", "sum"),
        actual_miss=("actual_miss", "mean"), uniform_miss=("uniform_miss", "mean"),
    )


def select_case(pair, cohort_summary, output):
    q8 = cohort_summary[cohort_summary.age == 8]
    cases = pair[(pair.age == 8) & pair.mature_in_top & ~pair.actual_in_top
                 & pair.relative_log_change.notna()].copy()
    if cases.empty:
        pair.iloc[:0].to_csv(output / "illustrative_growth_case.csv", index=False)
        return
    name = "extra_growth_loss"
    cases = cases.merge(q8[["cohort", name]], on="cohort", validate="many_to_one")
    cases["cohort_distance"] = (cases[name] - q8[name].median()).abs()
    probabilities = cases.groupby("cohort").random_in_top_freq.transform("median")
    cases["field_distance"] = (cases.random_in_top_freq - probabilities).abs()
    chosen = cases.sort_values(["cohort_distance", "field_distance", "mature_rank", "field", "cohort"],
                              kind="stable").iloc[0]
    trace = pair[(pair.cohort == chosen.cohort) & (pair.field == chosen.field)]
    trace.to_csv(output / "illustrative_growth_case.csv", index=False)
