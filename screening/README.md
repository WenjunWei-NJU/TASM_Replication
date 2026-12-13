# Staged patent screening

Run the rank reliability, screening, and decision-date analyses from the reconstructed Parquet data.

```sh
python -m screening --input-dir outputs/reconstruction --output-dir outputs/screening
```

The analysis uses Python, DuckDB, NumPy, and pandas. The input directory needs two files.

| File | Required fields | Study population |
| --- | --- | --- |
| `historical_panel.parquet` | `cohort`, `age`, `field`, `n`, `layer`, `policy` | S4 snapshots and the `frozen` classification policy. Growth at age `q` compares the later cohort at `q` with the earlier cohort at `q + 4`. |
| `formal_applications.parquet` | `h`, `cohort`, `frozen` | Applications eligible at the H5, H7, H8, or H10 maturity horizon. Each row represents one application within its horizon. |

The application denominators include unknown IPC classes. Growth rankings exclude those classes and require a finite log share change above the specified threshold. Growth ties are ordered by IPC class. The primary analysis uses the 13 growth pairs ending in 2006–2018. The maturity-horizon comparisons use their common years, 2006–2015.

| Output directory | Contents |
| --- | --- |
| `timing/` | Historical rankings, mature targets, rank reliability, review schedules, Pareto frontiers, and sensitivity to thresholds, maturity horizons and omitted filing years. |
| `capacity/` | Outcomes by capacity and target length, candidate changes, continuous boundaries, and the strict out-of-time comparison. |
| `persistence/` | Q6 and Q8 comparisons of rank and persistence priority, including changes in the fields reviewed. |
| `adaptive/` | Supplementary adaptive screening with maturity on the decision date allowed. |

The strict out-of-time rule uses only growth pairs whose two filing cohorts reach H7 before the current Q8 decision. It takes the smallest continuous Q8 boundary across eligible training pairs. Final outcomes use the current growth pair's H7 target after the allocation is chosen.
