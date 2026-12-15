# Sensitivity to minimum application counts

From the repository root with the [Python dependencies](../README.md#setup) installed:

```sh
python -m supplement count-sensitivity --input-dir outputs/reconstruction \
  --output-dir outputs/supplement/count_sensitivity
python -m figures.count_sensitivity --input-dir outputs/supplement/count_sensitivity \
  --output-dir outputs/redrawn_figures
```

Use the study's three reconstructed Parquet files from [the panel specification](../recovery/README.md). The expected filing cohorts are 2005–2018.

| Input | Fields used |
| --- | --- |
| `historical_panel.parquet` | `layer, policy, cohort, age, field, n`. Uses historical S4, frozen classification, with quarterly ages through Q28. |
| `formal_applications.parquet` | `app, h, cohort, first_age, grant_age, frozen`. Uses H7 membership, first visibility and grant bins. A missing grant age denotes no grant by H7. |
| `applications.parquet` | `app, filed`. Uses the resolved filing date to match observed arrival counts by filing quarter. |

## Specifications

The seven specifications are no floor, an H7 count floor of 10, 25 or 50, and a visible count floor of 10, 25 or 50. The count floors span single-record increments of approximately 10%, 4% and 2% at the minimum. Growth requires the minimum in each adjacent filing year at a common calendar cutoff. Size uses the count in the current cohort. Shares retain all applications, including those classified as `UNKNOWN`. The original growth cutoff is strictly greater than 10% share growth.

An H7 floor uses a common mature-count candidate range and re-ranks the mature target. This provides a retrospective diagnosis. A visible floor uses each comparison group's counts at the cutoff and retains the original mature target. Matched-volume estimates use the fixed pool of H7 applications and the study's 500 paths per benchmark. Uniform draws retain seed `20261201` and the original application/grant draw alternation. The filing-quarter-stratified benchmark uses seed `2026120402`. The uniform path digest uses the application pool's counts through Q24, stored as little-endian 32-bit integers in simulation, cohort, age and alphabetical IPC order, with `UNKNOWN` last.

The historical screening comparisons use Q4, Q6 and Q8 early decisions and Q12 deferral. Capacity and target length are varied independently in the detailed results. The common boundary retains all same-floor deferred mature hits for each cohort, with no extra slots used, at every allocation up to that boundary. Original-target comparisons also score against unfiltered H7 membership and unfiltered Q12 deferral. The strict rolling comparison uses the five Q8 decision origins ending in 2014–2018. Training uses at least three earlier pairs whose H7 dates strictly precede the decision. The retrospective H7 floor is excluded from the rolling evaluation.

## Output mapping

| Supplement item | Output |
| --- | --- |
| S8 count distribution and rank support | `COUNT_DISTRIBUTIONS.csv` and `IPC_PAIR_COUNT_DIAGNOSTICS.csv` |
| Table S24A | `Table_S24A.csv`. Historical recall at Q8 and Q12, changes in H7 membership and Q8 rank-band hits and denominators. See `RQ1*.csv` for all ages, rank-band summaries and field–cohort details. |
| Table S24B | `Table_S24B.csv`. Both benchmarks, both ages, all seven specifications and four signed omission categories. See `RQ2*.csv` for simulation intervals, actual list lengths, shortages, cohort heterogeneity, alternating-year comparisons and leave-one-filing-year-out results. |
| Table S24C | `Table_S24C_historical.csv` and `Table_S24C_rolling.csv`. Same-floor and no-floor deferral comparisons. See `RQ3*.csv` for all schedule and capacity combinations, boundaries, actual slots used, member changes, rolling allocations and paired comparisons. |
| Figure S10 | `Figure_S10a_counts.csv` and `Figure_S10b_recall.csv`. The bundled copies support [aggregate-only redrawing](../figures/README.md#supplementary-figure-s10). |

The publication tables use percentage or percentage-point units where specified. Detailed CSVs retain unrounded calculations, with recall and matched-volume gaps expressed as fractions. Excess omissions are differences between observed and mean random counts of mature growth-list slots. A count-floor omission passes the original growth cutoff but fails the added count requirement. Early gain is in field–year quarters.

The panel-based command uses the same applications for scoring and simulation as the study. It verifies matched application volumes on every draw. The three panel inputs and application-level data are supplied separately. The two bundled plot files reproduce the figure from aggregates without those panels.
