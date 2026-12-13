"""Main-text figures for the patent screening study."""

import matplotlib as mpl

mpl.use('Agg')

import matplotlib.pyplot as plt
from matplotlib.transforms import ScaledTranslation
import numpy as np
from . import draw_figure_4 as timing_plot, draw_figure_5 as boundary_plot


BLUE, GREEN, GRAY = '#344F5B', '#95AFA3', '#68747C'
INK = '#22292E'
STYLE = {
    'font.family': 'sans-serif', 'font.sans-serif': ['Arial', 'DejaVu Sans'],
    'font.size': 7, 'axes.labelsize': 7, 'axes.spines.top': False,
    'axes.spines.right': False, 'axes.edgecolor': GRAY, 'axes.linewidth': .55,
    'axes.labelcolor': INK, 'text.color': INK, 'xtick.color': INK,
    'ytick.color': INK, 'xtick.major.width': .55, 'ytick.major.width': .55,
    'xtick.major.size': 2.5, 'ytick.major.size': 2.5, 'legend.frameon': False,
    'pdf.fonttype': 42, 'svg.fonttype': 'none',
}


def _panel_label(ax, letter, fig):
    offset = ScaledTranslation(-32 / 72, 5.6 / 72, fig.dpi_scale_trans)
    ax.text(0, 1, f"({letter})", transform=ax.transAxes + offset, fontsize=9,
            fontweight='bold', va='baseline')


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _save(fig, output_dir, number):
    try:
        for extension in ('pdf', 'svg', 'png'):
            fig.savefig(output_dir / f'Figure_{number}.{extension}', dpi=600)
    finally:
        plt.close(fig)


def figure_2(recovery, ranks, bands, output_dir):
    recovery = recovery.set_index('age').sort_index()
    ranks = ranks.set_index('rank').sort_index()
    bands = bands.sort_values(['rank_bin', 'age'])
    _require(recovery.index.tolist() == list(range(21)), 'Figure 2 requires one recovery row for each age Q0–Q20.')
    _require(ranks.index.tolist() == list(range(1, 21)) and ranks.age.eq(8).all(),
             'Figure 2 requires the Q8 results for each growth rank from 1 to 20.')
    _require(bands.groupby('rank_bin').age.agg(list).to_dict() == {1: list(range(13)), 2: list(range(13))},
             'Figure 2 requires both rank bands for each age Q0–Q12.')
    _require(np.allclose(recovery.completeness, recovery.N / recovery.M),
             'The count-to-maturity ratio must equal N divided by M.')
    for frame in (ranks, bands):
        _require(frame.hits.between(0, frame.eligible).all() and
                 np.allclose(frame.hit_rate, frame.hits / frame.eligible, equal_nan=True),
                 'Rank hit rates must agree with hits and eligible counts.')
    with plt.rc_context(STYLE):
        fig = plt.figure(figsize=(180 / 25.4, 99 / 25.4))
        grid = fig.add_gridspec(2, 2, height_ratios=[1.10, 1], hspace=.53, wspace=.34)
        a, b, c = fig.add_subplot(grid[0, 0]), fig.add_subplot(grid[0, 1]), fig.add_subplot(grid[1, :])
        fig.subplots_adjust(left=.103, right=.973, bottom=.117, top=.918)

        for ax, letter in zip((a, b, c), 'abc'):
            _panel_label(ax, letter, fig)
            ax.set_yticks([0, 25, 50, 75, 100])

        for ax, end, step in ((a, 20, 4), (b, 12, 2)):
            quarters = range(0, end + 1, step)
            ax.set(xticks=quarters, xticklabels=[f'Q{i}' for i in quarters])
            ax.get_xticklabels()[8 // step].set_fontweight('bold')
            ax.axvline(8, color='#A0A9AF', linestyle=':', linewidth=.8, zorder=1)

        # a. The full recovery series, with the Q8 benchmark values alongside the keys.
        for col, label, color, style, marker in (
            ('size_recall', 'Size-list recall', BLUE, '-', 'o'),
            ('completeness', 'Historical count ratio', GRAY, ':', '^'),
            ('growth_recall', 'Growth-list recall', GREEN, '--', 's'),
        ):
            y = recovery[col] * 100
            a.plot(y.index, y, color=color, linestyle=style, linewidth=1.35,
                   marker=marker, markevery=[8], markersize=3.5,
                   label=label)
        a.set(xlim=(-.55, 20.75), ylim=(0, 110), ylabel='Count ratio / recall (%)', xlabel='Quarters after filing year-end')
        a.legend(loc='lower right', bbox_to_anchor=(.99, .04),
                 fontsize=7, handlelength=1.2, labelspacing=.33)

        # c. Keep all ranks and mark the boundary reversal with the original counts.
        for low, high, fill, edge in (
            (1, 5, BLUE, BLUE),
            (6, 10, GREEN, GREEN),
            (11, 20, '#D5DCE0', GRAY),
        ):
            group = ranks.loc[low:high]
            c.bar(group.index, group.hit_rate * 100, width=.66,
                  color=fill, edgecolor=edge, alpha=.94, linewidth=.42)
            for rank in group.index[group.hits.eq(0)]:
                c.plot(rank, 0, marker='_', color=edge, markersize=7, clip_on=False, zorder=4)
            if high <= 10:
                c.text((low + high) / 2, 108, f'Ranks {low}–{high} · {group.hits.sum()}/{group.eligible.sum()}',
                       ha='center', va='bottom', fontweight='bold', fontsize=7)
        for x in (5.5, 10.5):
            c.axvline(x, color='#B3BCC1', linewidth=.55, linestyle=':', zorder=1)
        for rank in (10, 11):
            row = ranks.loc[rank]
            c.annotate(f'{int(row.hits)}/{int(row.eligible)}', (rank, row.hit_rate * 100),
                       xytext=(0, 4), textcoords='offset points', ha='center', fontsize=7)
        c.set(xlim=(.45, 20.55), ylim=(0, 125), xticks=range(1, 21),
              xlabel='Q8 historical growth rank', ylabel='Mature-list hit rate (%)')

        # b. The two rank-group trajectories and their Q8 counts.
        for code, label, color, style, marker in (
            (1, 'Ranks 1–5', BLUE, '-', 'o'), (2, 'Ranks 6–10', GREEN, '--', 's'),
        ):
            group = bands[bands.rank_bin.eq(code)].set_index('age')
            y = group.hit_rate * 100
            b.plot(y.index, y, color=color, linestyle=style, marker=marker,
                   linewidth=1.3, markersize=2.8, label=label)
            q8 = group.loc[8]
            b.annotate(f'{int(q8.hits)}/{int(q8.eligible)}', (8, y.loc[8]),
                       xytext=(6, -11), textcoords='offset points', fontsize=7)
        b.set(xlim=(-.3, 12.45), ylim=(0, 110), ylabel='Mature-list hit rate (%)')
        b.legend(loc='lower right', bbox_to_anchor=(.99, .04),
                 fontsize=7, handlelength=1.7, labelspacing=.33)
        _save(fig, output_dir, 2)


def figure_3(trajectory, omissions, output_dir):
    trajectory = trajectory.sort_values('age')
    _require(trajectory.age.tolist() == list(range(21)), 'Figure 3 requires one random benchmark row for each age Q0–Q20.')
    _require(trajectory.random_D.between(trajectory.p025, trajectory.p975).all(),
             'The uniform benchmark must fall inside the plotted simulation band.')
    designs = ('observed', 'uniform', 'stratified')
    categories = ('Undefined growth', 'At or below threshold', 'Rank omission')
    keys = ('undefined', 'threshold', 'rank')
    _require(sorted(omissions.category.tolist()) == sorted(keys),
             'Figure 3 requires one row for each omission category.')
    omissions = omissions.set_index('category').loc[list(keys)].reset_index()
    for design in designs:
        omissions[f'{design}_pct'] = omissions[design] / 130 * 100
    for design in designs[1:]:
        omissions[f'{design}_excess_pp'] = omissions.observed_pct - omissions[f'{design}_pct']
    with plt.rc_context(STYLE):
        fig = plt.figure(figsize=(180 / 25.4, 101 / 25.4))
        grid = fig.add_gridspec(2, 2, height_ratios=[1.13, 1], hspace=.43, wspace=.48)
        a, b, c = fig.add_subplot(grid[0, :]), fig.add_subplot(grid[1, 0]), fig.add_subplot(grid[1, 1])
        fig.subplots_adjust(left=.103, right=.973, bottom=.144, top=.918)

        for ax, letter in zip((a, b, c), 'abc'):
            _panel_label(ax, letter, fig)

        # a. Show the observed gap and the full conditional band of the uniform benchmark.
        x = trajectory.age
        observed, uniform = 100 * trajectory.actual_D, 100 * trajectory.random_D
        band = a.fill_between(x.to_numpy(), 100 * trajectory.p025.to_numpy(), 100 * trajectory.p975.to_numpy(),
                              color='#D8E0E6', linewidth=0, label='95% simulation interval')
        observed_line, = a.plot(x, observed, color='#4F6B80', linewidth=1.35, marker='o',
                                markevery=[8], markersize=3.3, label='Observed arrival')
        uniform_line, = a.plot(x, uniform, color='#7F9F97', linestyle='--', linewidth=1.3, marker='s',
                               markevery=[8], markersize=3.1, label='Uniform benchmark')
        a.axvline(8, color='#A0A9AF', linestyle=':', linewidth=.8, zorder=1)
        a.set(xlim=(-.3, 20.35), ylim=(0, 53), yticks=range(0, 51, 10),
              xticks=range(0, 21, 2), xticklabels=[f'Q{i}' for i in range(0, 21, 2)],
              ylabel='Size–growth recall gap (pp)', xlabel='Quarters after filing year-end')
        a.annotate(f'{observed.iloc[8]:.2f}', (8, observed.iloc[8]), xytext=(3, 4),
                   textcoords='offset points', color='#4F6B80')
        a.annotate(f'{uniform.iloc[8]:.2f}', (8, uniform.iloc[8]), xytext=(3, -8),
                   textcoords='offset points', color='#68877D')
        gap_midpoint = (observed.iloc[8] + uniform.iloc[8]) / 2
        a.annotate(f'{observed.iloc[8] - uniform.iloc[8]:.2f} pp', (7.75, gap_midpoint),
                   xytext=(-3, 5), textcoords='offset points', ha='right',
                   va='center', fontweight='bold')
        a.get_xticklabels()[4].set_fontweight('bold')
        a.legend(handles=[observed_line, uniform_line, band], loc='upper right',
                 handlelength=1.8, labelspacing=.33, borderaxespad=.32)

        # b. Keep the original omission-category palette and show each design's total.
        positions = np.arange(3)
        base = np.zeros(3)
        for label, fill, edge, row in zip(
            categories, ('#4F6B80', '#738F84', '#D5DCE0'), ('white', 'white', 'white'),
            omissions.itertuples(index=False),
        ):
            values = np.array([row.observed_pct, row.uniform_pct, row.stratified_pct])
            b.bar(positions, values, bottom=base, width=.62, color=fill, label=label,
                  edgecolor=edge, linewidth=.55)
            base += values
        for i, total in enumerate(base):
            b.annotate(f'{total:.2f}%', (i, total), xytext=(0, 4), textcoords='offset points', ha='center')
        b.set(xlim=(-.5, 2.5), ylim=(0, 25), yticks=range(0, 26, 5), xticks=positions,
              xticklabels=['Observed', 'Uniform', 'Stratified'], ylabel='Q8 growth-list\nomissions (%)')
        b.legend(loc='upper right', borderaxespad=.2, handlelength=1.2, labelspacing=.3)

        # c. Contrast each omission category against the two equal-volume benchmarks.
        for offset, design, label, color in (
            (-.15, 'uniform', 'Uniform', '#7F9F97'),
            (.15, 'stratified', 'Stratified', '#AFC1D2'),
        ):
            y = positions + offset
            values = omissions[f'{design}_excess_pp']
            c.barh(y, values, height=.26, color=color, label=label)
            for row, value in zip(y, values):
                c.annotate(f'{value:.2f}', (value, row), xytext=(3, 0),
                           textcoords='offset points', va='center')
        c.set(xlim=(0, 6.2), ylim=(2.48, -.48), xticks=range(7), yticks=positions,
              yticklabels=['Undefined\ngrowth', 'At or below\nthreshold', 'Rank\nomission'],
              xlabel='Q8 excess omissions (pp)')
        c.tick_params(axis='y', length=0, pad=3)
        c.legend(loc='lower right', handlelength=1, handletextpad=.4, labelspacing=.33)
        _save(fig, output_dir, 3)


def figure_4(strategies, output_dir):
    with mpl.rc_context():
        timing_plot.set_style()
        fig, _ = timing_plot.draw_figure(timing_plot.validate_strategies(strategies))
        _save(fig, output_dir, 4)


def figure_5(cells, output_dir):
    with mpl.rc_context():
        boundary_plot.set_style()
        fig = boundary_plot.draw_figure(*boundary_plot.validate_risk_cells(cells))
        _save(fig, output_dir, 5)
