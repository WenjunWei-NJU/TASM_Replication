"""Read the reconstructed application and count panels."""

from dataclasses import dataclass
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd


UNKNOWN = "UNKNOWN"
HORIZON = 7
LAST_AGE = 20


@dataclass
class Inputs:
    applications: pd.DataFrame
    historical: pd.DataFrame
    strata: pd.DataFrame | None


def load_inputs(input_dir: Path, use_strata: bool) -> Inputs:
    names = ["historical_panel.parquet", "formal_applications.parquet"]
    if use_strata:
        names.append("applications.parquet")
    missing = [name for name in names if not (input_dir / name).is_file()]
    if missing:
        raise ValueError(f"Missing reconstruction input files: {', '.join(missing)}. "
                         "See the recovery input schema in the repository README.")
    app_path = str(input_dir / "formal_applications.parquet")
    history_path = str(input_dir / "historical_panel.parquet")

    with duckdb.connect() as connection:
        try:
            applications = connection.execute(
                """SELECT h, cohort, first_age, coalesce(grant_age, 4*h+1) AS grant_age,
                          frozen AS field, count(*) AS n
                   FROM read_parquet(?) GROUP BY ALL ORDER BY ALL""",
                [app_path],
            ).df()
            historical = connection.execute(
                """SELECT cohort, age, field, n FROM read_parquet(?)
                   WHERE layer = 'S4' AND policy = 'frozen'""",
                [history_path],
            ).df()
        except duckdb.BinderException as error:
            raise ValueError(f"Unexpected reconstruction input columns. {error}") from error

        strata = None
        if use_strata:
            filing_path = str(input_dir / "applications.parquet")
            duplicates = connection.execute(
                "SELECT count(*) - count(DISTINCT app) FROM read_parquet(?)", [filing_path]
            ).fetchone()[0]
            if duplicates:
                raise ValueError("applications.parquet must have one row per application")
            strata = connection.execute(
                """SELECT a.cohort, a.first_age, a.frozen AS field,
                          quarter(CAST(i.filed AS DATE)) AS filing_quarter, count(*) AS n,
                          count(*) FILTER (WHERE i.filed IS NULL
                            OR year(CAST(i.filed AS DATE)) <> a.cohort) AS invalid
                   FROM read_parquet(?) a LEFT JOIN read_parquet(?) i USING (app)
                   WHERE a.h = 7 GROUP BY ALL ORDER BY ALL""",
                [app_path, filing_path],
            ).df()
            if strata.invalid.sum() or not strata.filing_quarter.between(1, 4).all():
                raise ValueError("Each H7 application requires a filing date in its mature cohort")
    if applications["field"].isna().any() or historical["field"].isna().any():
        raise ValueError("Use UNKNOWN for applications without a field assignment")
    if applications.empty or historical.empty:
        raise ValueError("Recovery requires mature application counts and the frozen S4 panel")
    return Inputs(applications, historical, strata)


def field_order(*values) -> list[str]:
    known = set().union(*values) - {UNKNOWN}
    if not known:
        raise ValueError("The analysis requires at least one known IPC field")
    return sorted(known) + [UNKNOWN]


def cohort_order(data: pd.DataFrame) -> np.ndarray:
    years = np.sort(data.cohort.unique())
    if len(years) < 2 or not (np.diff(years) == 1).all():
        raise ValueError("The analysis requires at least two consecutive filing years")
    return years


def count_cube(data: pd.DataFrame, dimensions: dict) -> np.ndarray:
    index = pd.MultiIndex.from_product(dimensions.values(), names=dimensions)
    counts = data.set_index(list(dimensions)).n
    if not counts.index.is_unique:
        raise ValueError(f"Input contains duplicate cells for {', '.join(dimensions)}")
    return counts.reindex(index, fill_value=0).to_numpy(dtype=np.int64).reshape(
        tuple(len(axis) for axis in dimensions.values())
    )


def mature_cube(applications: pd.DataFrame, years, fields, horizon: int) -> np.ndarray:
    counts = applications.groupby(["cohort", "first_age", "field"], as_index=False).n.sum()
    return count_cube(counts, {"cohort": years, "first_age": range(4 * horizon + 1),
                               "field": fields}).cumsum(axis=1)
