"""Export publication tables and compact figure inputs from Section S8 results."""

import pandas as pd


SPEC = ["mode", "floor"]
DESIGNS = {"baseline": "No floor", "mature_common": "H7", "visible_fixed": "Visible"}


def count_floor(mode, floor):
    return f"{DESIGNS[mode]}, {floor}" if floor else DESIGNS[mode]


def recovery_table(results):
    recall = results["RQ1"].set_index([*SPEC, "age"])
    bands = results["RQ1_RANK"].set_index([*SPEC, "age", "rank_bin"])
    replaced = (
        results["RQ1_COHORT"]
        .query("age == 8")
        .groupby(SPEC)
        .original_growth_target_out.sum()
    )
    rows = []
    for mode, floor in recall.index.droplevel("age").drop_duplicates():
        rows.append(
            {
                "count_floor": count_floor(mode, floor),
                "h7_members_replaced": int(replaced.loc[mode, floor]),
                **{
                    f"q{q}_{task}_recall_pct": recall.loc[mode, floor, q][
                        f"{task}_recall"
                    ]
                    * 100
                    for q in (8, 12)
                    for task in ("size", "growth")
                },
                **{
                    f"q8_ranks_{band}": f"{int(r.hits)}/{int(r.eligible)}"
                    for band, r in (
                        (band, bands.loc[mode, floor, 8, band]) for band in (1, 2)
                    )
                },
            }
        )
    return pd.DataFrame(rows)


def matched_table(results):
    data = results["RQ2"].copy()
    data["count_floor"] = [count_floor(x.mode, x.floor) for x in data.itertuples()]
    data["benchmark"] = data.benchmark.map(
        {"uniform": "Uniform", "filing_quarter_stratified": "Stratified"}
    )
    data["age"] = "Q" + data.age.astype(str)
    data["positive_pairs"] = (
        data.positive_pairs.astype(str) + "/" + data.pairs.astype(str)
    )
    fields = {
        "actual_D": "observed_gap_pp",
        "random_D": "random_gap_pp",
        "delta_d": "excess_gap_pp",
    }
    data[list(fields)] *= 100
    data = data.rename(columns=fields)
    return (
        data.loc[
            :,
            [
                *SPEC,
                "count_floor",
                "age",
                "benchmark",
                *fields.values(),
                "positive_pairs",
                "excess_undefined",
                "excess_threshold",
                "excess_count_floor",
                "excess_rank",
            ],
        ]
        .sort_values(
            ["mode", "floor", "age", "benchmark"],
            key=lambda x: (
                x.map({"Q8": 0, "Q12": 1, "Uniform": 0, "Stratified": 1})
                if x.name in ("age", "benchmark")
                else x
            ),
        )
        .drop(columns=SPEC)
    )


def screening_tables(results):
    bounds = results["RQ3_BOUNDARY"].query(
        'C == 10 and L == 10 and criterion == "core_safe"'
    )
    slots = bounds.pivot(index=SPEC, columns="early_age", values="common_boundary")
    schedules = (
        results["RQ3_SCHEDULE"]
        .query("C == 10 and L == 10")
        .set_index([*SPEC, "early_age", "b"])
    )
    historical = []
    for (mode, floor), q in slots.iterrows():
        q8 = schedules.loc[mode, floor, 8, q[8]]
        delay = schedules.loc[mode, floor, 12, 0]
        historical.append(
            {
                "count_floor": count_floor(mode, floor),
                "boundary_q4_q6_q8": f"{q[4]} / {q[6]} / {q[8]}",
                "q8_gain": int(q8.E),
                "slots_used": int(q8.used),
                "same_floor_deferred_hits": int(delay.hits),
                "same_floor_hits": int(q8.hits),
                "same_floor_added": int(q8.added),
                "same_floor_displaced": int(q8.displaced),
                "original_h7_hits": int(q8.original_hits),
                "original_h7_added": int(q8.original_added),
                "original_h7_displaced": int(q8.original_displaced),
            }
        )

    availability = results["RQ3_ROLLING_COHORT"]
    rolling = results["RQ3_ROLLING"].set_index([*SPEC, "rule"])
    out_of_time = []
    for (mode, floor), cohort in availability.query(
        'rule == "rolling_boundary"'
    ).groupby(SPEC):
        delay = rolling.loc[mode, floor, "delay"]
        q8 = rolling.loc[mode, floor, "rolling_boundary"]
        out_of_time.append(
            {
                "count_floor": count_floor(mode, floor),
                "early_slots": " / ".join(map(str, cohort.b.unique())),
                "q8_gain": int(q8.E),
                "slots_used": int(q8.used),
                "same_floor_deferred_hits": int(delay.hits),
                "same_floor_hits": int(q8.hits),
                "same_floor_added": int(q8.added),
                "same_floor_displaced": int(q8.displaced),
                "original_h7_added": int(q8.original_deferred_added),
                "original_h7_displaced": int(q8.original_deferred_displaced),
            }
        )
    return pd.DataFrame(historical), pd.DataFrame(out_of_time)


def export_tables(results, diagnostics, output_dir):
    historical, rolling = screening_tables(results)
    tables = {
        "Table_S24A": recovery_table(results),
        "Table_S24B": matched_table(results),
        "Table_S24C_historical": historical,
        "Table_S24C_rolling": rolling,
    }
    for name, table in tables.items():
        table.to_csv(output_dir / f"{name}.csv", index=False, float_format="%.2f")
    figure_counts = diagnostics.loc[diagnostics.mature_log_growth.notna()]
    figure_counts = figure_counts.assign(
        minimum_h7_count=figure_counts[["mature_prior", "mature_current"]].min(axis=1)
    )[["minimum_h7_count", "mature_log_growth", "mature_top10"]]
    figure_counts.to_csv(output_dir / "Figure_S10a_counts.csv", index=False)
    results["RQ1"].query("age == 8")[[*SPEC, "size_recall", "growth_recall"]].to_csv(
        output_dir / "Figure_S10b_recall.csv", index=False
    )
