# When to act on early technology signals

Replication code for *When to act on early technology signals: Staged screening with incomplete patent records*. The study reconstructs quarterly snapshots of US nonprovisional utility applications filed in 2005–2018 and compares early IPC rankings and staged review schedules with a seven-year benchmark.

## Setup

Run these commands from the repository root using Python 3.12.

```sh
python -m venv .venv
```

Activate the environment (`source .venv/bin/activate` on macOS or Linux, `.venv\Scripts\Activate.ps1` in PowerShell), then install the dependencies.

```sh
python -m pip install -r requirements.txt
```

## Inputs

The repository contains code and aggregate plotting inputs. The underlying patent files and reconstructed empirical panels must be supplied separately. Use the same filing, publication, grant and IPC snapshots as the study to reproduce its figures and tables. The PatentsView data cover records through 31 December 2025. The reconstruction also requires historical filing evidence, an IPC class registry, and issue-time IPC evidence for the weeks with missing classifications. See [the reconstruction input specification](reconstruction/README.md) for expected filenames and columns.

- [PatentsView data and data dictionaries](https://www.uspto.gov/ip-policy/economic-research/patentsview/data)
- [USPTO Q4 2025 coverage announcement](https://www.uspto.gov/subscription-center/2026/patentsview-releases-q4-2025-data-update)
- [USPTO patent document authority files](https://www.uspto.gov/patents/search/patent-document-authority-files)
- [USPTO weekly patent application bibliographic data](https://data.uspto.gov/bulkdata/datasets/appblxml)

If you have the study's raw inputs, reconstruct the panels first. If you already have the required Parquet tables, supply their directory directly to the analysis commands.

```sh
python -m reconstruction --input-dir data/raw --output-dir outputs/reconstruction
```

## Analysis and figures

```sh
python -m recovery --input-dir outputs/reconstruction --output-dir outputs/recovery \
  --stratified-seed 2026120402
python -m screening --input-dir outputs/reconstruction --output-dir outputs/screening
python -m supplement maturity --input-dir outputs/reconstruction --output-dir outputs/supplement
python -m supplement adjustment --input-dir outputs/reconstruction --output-dir outputs/supplement
python -m supplement channels --input-dir outputs/reconstruction --output-dir outputs/supplement
python -m figures --recovery-dir outputs/recovery --screening-dir outputs/screening \
  --output-dir outputs/redrawn_figures
```

| Entry point | Analysis and output |
| --- | --- |
| [`reconstruction`](reconstruction/README.md) | Application identities, observed quarterly counts and mature application records as Parquet |
| [`recovery`](recovery/README.md) | Ranking recovery, 90% attainment, and matched-volume arrival benchmarks as CSV |
| [`screening`](screening/README.md) | Rank reliability, staged review schedules, capacity boundaries and out-of-time evaluation as CSV |
| `supplement maturity` | Annual H7 support, common-cohort comparisons against H10 and the evaluation calendar |
| `supplement adjustment` | Historical adjustment and growth classification changes for Table S27 |
| `supplement channels` | Publication and grant visibility comparison for Table S15 |
| [`figures`](figures/README.md) | Data-driven redraws of Figures 2–5 |

The stratified seed comes from the Phase 2 certification protocol. Figure 3 uses this benchmark at Q8. See [the figure guide](figures/README.md) for redrawing the empirical charts from the included aggregates without raw patent data.

The package covers the analyses and figures listed above. The IPC identification-bound comparison in Table S3 and the supplementary artwork use separate research inputs and are outside these entry points. See each module for its input contract and the level of detail in its output.
