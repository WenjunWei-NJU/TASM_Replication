"""Command-line entry point for the main-text figures."""

import argparse
from pathlib import Path

import pandas as pd

from .plots import figure_2, figure_3, figure_4, figure_5


PLOT_INPUTS = {
    2: (
        ('Figure_2a_recovery.csv', 'age N M completeness size_recall growth_recall'),
        ('Figure_2b_rank.csv', 'age rank eligible hits hit_rate'),
        ('Figure_2c_bands.csv', 'age rank_bin eligible hits hit_rate'),
    ),
    3: (
        ('Figure_3a_equal_volume_trajectory.csv', 'age actual_D random_D p025 p975'),
        ('Figure_3_omissions.csv', 'category observed uniform stratified'),
    ),
    4: (('Figure_4_primary_strategies.csv', 'strategy early_age early_limit E hits used new_hits displaced_hits cohorts sample h k threshold_pct early_hits'),),
    5: (('Figure_5_risk_cells.csv', 'cohort b displaced used_delta core_safe C L early_age used reference_used annual_boundary'),),
}
PLOTS = {2: figure_2, 3: figure_3, 4: figure_4, 5: figure_5}
DEFAULT_PLOT_INPUTS = Path(__file__).resolve().parent / 'plot_inputs'


def read_table(directory, name, columns):
    path = directory / name
    table = pd.read_csv(path, float_precision='round_trip')
    missing = set(columns.split()) - set(table.columns)
    if missing:
        raise ValueError(f'{path} is missing columns: {", ".join(sorted(missing))}')
    return table


def recovery_result(directory, name, columns):
    if directory is None:
        raise ValueError(f'--recovery-dir is required to read {name}.')
    return read_table(directory, name, columns)


def screening_result(directory, stage, name, columns):
    if directory is None:
        raise ValueError(f'--screening-dir is required to read {stage}/{name}.')
    return read_table(directory / stage, name, columns)


def analysis_inputs(number, recovery_dir, screening_dir):
    if number == 2:
        signal = recovery_result(recovery_dir, 'signal_recovery.csv',
                                 'age visible mature count_to_maturity size_recall growth_recall')
        ranks = screening_result(screening_dir, 'timing', 'rank_reliability_matrix.csv',
                                 PLOT_INPUTS[2][1][1])
        bands = screening_result(screening_dir, 'timing', 'rank_band_summary.csv',
                                 PLOT_INPUTS[2][2][1])
        ratios = signal.rename(columns={'visible': 'N', 'mature': 'M', 'count_to_maturity': 'completeness'})
        return ratios, ranks.loc[ranks.age.eq(8)], bands.loc[bands.rank_bin.isin([1, 2])]
    if number == 3:
        primary = recovery_result(recovery_dir, 'matched_volume.csv',
                                  'age horizon target benchmark k threshold_pct actual_D random_D p025 p975 '
                                  'actual_undefined actual_threshold actual_rank random_undefined random_threshold '
                                  'random_rank mature_n')
        primary = primary.query('horizon == 7 and target == "A" and k == 10 and threshold_pct == 10')
        benchmarks = primary.loc[primary.age.eq(8)].set_index('benchmark')
        keys = ['uniform', 'filing_quarter_stratified']
        if any(key not in benchmarks.index for key in keys):
            raise ValueError('Figure 3 requires both the uniform and filing-quarter-stratified Q8 results. '
                             'Supply the study inputs to the recovery command or pass prepared Figure 3 CSVs.')
        uniform, stratified = (benchmarks.loc[key] for key in keys)
        if len(benchmarks.loc[keys]) != 2:
            raise ValueError('Figure 3 requires a unique result for each selected Q8 benchmark.')
        if (uniform.mature_n <= 0 or stratified.mature_n <= 0):
            raise ValueError('The mature support of each Q8 benchmark must be positive.')
        rows = []
        for category in ('undefined', 'threshold', 'rank'):
            observed = uniform[f'actual_{category}'] / uniform.mature_n
            observed_stratified = stratified[f'actual_{category}'] / stratified.mature_n
            if abs(observed - observed_stratified) > 1e-10:
                raise ValueError('The observed omission rates must agree across benchmarks.')
            rows.append((category, observed * 130,
                         uniform[f'random_{category}'] / uniform.mature_n * 130,
                         stratified[f'random_{category}'] / stratified.mature_n * 130))
        trajectory = primary.loc[primary.benchmark.eq('uniform')]
        return trajectory, pd.DataFrame(rows, columns=['category', 'observed', 'uniform', 'stratified'])
    if number == 4:
        strategies = screening_result(screening_dir, 'timing', 'strategy_registry.csv',
                                      PLOT_INPUTS[4][0][1])
        return (strategies.query('sample == "full_2006_2018" and h == 7 and k == 10 and threshold_pct == 10'),)
    cells = screening_result(screening_dir, 'capacity', 'strategy_cohort.csv',
                             PLOT_INPUTS[5][0][1].removesuffix(' annual_boundary'))
    cells = cells.query('C == 10 and L == 10 and early_age in [8, 12]').copy()
    boundaries = screening_result(screening_dir, 'capacity', 'boundary_by_cohort.csv',
                                 'cohort C L early_age core_safe')
    selected = boundaries.query('C == 10 and L == 10 and early_age == 8')
    if 'sample' in selected:
        selected = selected.loc[selected['sample'].eq('full')]
    return (cells.merge(selected[['cohort', 'core_safe']].rename(columns={'core_safe': 'annual_boundary'}),
                        on='cohort', validate='many_to_one'),)


def main():
    parser = argparse.ArgumentParser(prog='python -m figures',
                                     description='Redraw the manuscript’s empirical figures from data.')
    parser.add_argument('--input-dir', type=Path, help='Directory containing the prepared Figure_*.csv tables.')
    parser.add_argument('--recovery-dir', type=Path, help='Directory containing recovery analysis results.')
    parser.add_argument('--screening-dir', type=Path, help='Directory containing the timing and capacity results.')
    parser.add_argument('--output-dir', type=Path, required=True, help='Destination for rendered figures.')
    parser.add_argument('--figure', type=int, choices=PLOTS, action='append',
                        help='Select Figures 2–5. Repeat for more than one. The default is all four.')
    args = parser.parse_args()
    if args.input_dir and (args.recovery_dir or args.screening_dir):
        parser.error('--input-dir takes prepared tables. Use the analysis directory flags on a separate call.')

    try:
        inputs = {}
        input_dir = args.input_dir
        if not (args.recovery_dir or args.screening_dir):
            input_dir = input_dir or DEFAULT_PLOT_INPUTS
        args.output_dir.mkdir(parents=True, exist_ok=True)
        for n in dict.fromkeys(args.figure or PLOTS):
            if input_dir is not None:
                inputs[n] = tuple(read_table(input_dir, file, cols) for file, cols in PLOT_INPUTS[n])
            else:
                inputs[n] = analysis_inputs(n, args.recovery_dir, args.screening_dir)
        for n, tables in inputs.items():
            PLOTS[n](*tables, args.output_dir)
    except (OSError, ValueError) as error:
        parser.error(str(error))


if __name__ == '__main__':
    main()
