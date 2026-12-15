# Empirical manuscript figures

Redraw Figures 2–5 from the included certified plot inputs:

```sh
python -m figures --output-dir outputs/redrawn_figures
```

Use `--input-dir` to supply an alternative directory of prepared tables. The redraws preserve the empirical values and are written as PDF, SVG and PNG. Figure 1 is a research framework diagram. The journal layout files and their editable slide sources are archived with the manuscript. The direct scripts for Figures 4 and 5 also export TIFF and require Arial available to Matplotlib.

| Figure | Certified aggregate input | Evidence |
| --- | --- | --- |
| 2 | `Figure_2a_recovery.csv`, `Figure_2b_rank.csv`, `Figure_2c_bands.csv` | Recovery curves, rank bands and individual Q8 ranks |
| 3 | `Figure_3a_equal_volume_trajectory.csv`, `Figure_3_omissions.csv` | Matched-volume gaps and observed, uniform and stratified omissions |
| 4 | `Figure_4_primary_strategies.csv` | 31 schedules, including one fully deferred baseline |
| 5 | `Figure_5_risk_cells.csv` | 143 cohort–allocation combinations, with 0–5 grouped only for display |

The aggregate CSV filenames follow the manuscript numbering. The Figure 5 file retains the cohort-level plotting and boundary fields.

For fresh analysis outputs, use the same command with the recovery and screening result directories:

```sh
python -m figures --recovery-dir outputs/recovery \
  --screening-dir outputs/screening --output-dir outputs/redrawn_figures
```

Figure 3 requires both random benchmarks. Run the recovery stage with `--stratified-seed 2026120402` to request the certified filing-quarter-stratified batch. Use `--figure NUMBER` to select a single figure or repeat it for a subset. The repository setup and raw-data requirements are described in the [main README](../README.md).


## Supplementary Figure S10

```sh
python -m figures.count_sensitivity --output-dir outputs/redrawn_figures
```

The default uses `Figure_S10a_counts.csv` and `Figure_S10b_recall.csv` in `plot_inputs/`. Panel (a) uses the smaller H7 count and log share growth for each defined class–pair observation, with mature-list membership. Panel (b) uses historical Q8 recall for all seven count-floor specifications. The files contain aggregate field counts or recall rates and no application-level records. The command writes PNG (600 dpi), PDF and SVG. Use `--input-dir outputs/supplement/count_sensitivity` to use CSVs regenerated from the study panels.
