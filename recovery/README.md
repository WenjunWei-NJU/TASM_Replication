# Signal recovery and matched arrival

Run from the repository root after installing its Python requirements.

```sh
python -m recovery --input-dir outputs/reconstruction --output-dir outputs/recovery
```

The default uses 500 arrival paths per random batch. Use `--repeats 3` for a quick run with a synthetic reconstruction dataset. Use `--stratified-seed INTEGER` to include filing-quarter-stratified arrival at Q8 and Q12. Use `--stratified-seed 2026120402` for the batch specified by the Phase 2 certification protocol.

| Input Parquet | Required columns |
| --- | --- |
| `historical_panel.parquet` | `layer`, `policy`, `cohort`, `age`, `field`, `n`. Use rows with `layer = S4` and `policy = frozen`. |
| `formal_applications.parquet` | One row per application and maturity horizon. `h`, `cohort`, `first_age`, `grant_age`, `frozen`. The `app` identifier is also required for stratification. `grant_age` may be null. H7 is required, and H5/H8/H10 are used when provided. |
| `applications.parquet` | Only required for filing-quarter stratification. One row per `app`, with `filed` containing its maturity-cohort filing date. |

Both input panels use `UNKNOWN` for unclassified applications. These rows remain in the share denominators. Rankings use known IPC fields. Quarterly `age` is zero at the end of the filing year, and prior filing cohorts are compared four quarters later at the same calendar cutoff.

| Output CSV | Content |
| --- | --- |
| `signal_recovery.csv`, `signal_recovery_by_cohort.csv` | Historical S4 counts, total variation, growth error and size/growth recall. The summary aligns both recall tasks across the same growth filing-year pairs. |
| `matched_volume.csv`, `matched_volume_by_cohort.csv` | Observed and conditional random recall gaps, omission counts, and simulation precision. The primary analysis uses `horizon = 7`, `target = A`, `benchmark = uniform`, `k = 10` and `threshold_pct = 10`. The omission counts and `mature_n` in the age summary sum across cohorts. |
| `proportional_arrival_by_cohort.csv` | Recall under population-proportional arrival. |
| `matched_volume_subsets.csv`, `matched_maturity_horizons.csv`, `simulation_precision.csv` | Nonoverlapping and leave-one-year-out pairs, common-cohort maturity comparisons and independent Q8 simulation batches. |
| `attainment_by_cohort.csv`, `attainment_summary.csv` | First, four-quarter and sustained attainment of 90% recall in the fixed H7 application pool. Difference columns measure growth minus size. Fractions and differences are on the 0–1 scale. |
| `visibility_support.csv`, `relative_visibility_by_field.csv`, `growth_omission_diagnostics.csv` | Supports of the relative-visibility identities, fields' visibility measures and the diagnostic grouping of mature growth-list members. |
| `growth_errors_by_path.csv`, `growth_error_summary.csv` | Observed and uniform absolute growth errors on matched positive count support. |
| `illustrative_growth_case.csv`, `visibility_q8_quartiles.csv` | Relative-visibility results for the selected illustration and quartile-level omission rates. |

For Table S11, use the Q8 rows of `matched_volume_by_cohort.csv` for H7, target A, k = 10 and threshold = 10%. Run with the stratified seed above to obtain both benchmarks. The year identifies the later cohort. For the uniform deletion check, use the `omit_filing_year_*` rows of `matched_volume_subsets.csv`. For the stratified check, omit every pair containing the excluded year before averaging the cohort gaps. Multiply recall fractions and gaps by 100 for the reported percentages and percentage points.

For Table S12, see `visibility_support.csv`. For the main rows of Table S13, use the matched observed and uniform rows of `growth_error_summary.csv` at Q8 and Q12.

Historical rank bands and review schedules are produced by `python -m screening`. Run `python -m supplement adjustment` with the reconstructed inputs to obtain the M0–M3 comparison in Table S23.
