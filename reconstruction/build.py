from collections.abc import Mapping
from pathlib import Path
from shutil import copyfileobj
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import duckdb

from .ipc import make_patch
from .panels import build_panels


TABLES = {
    "g_patent": "patent_id, patent_type, patent_date, wipo_kind, withdrawn, filename",
    "g_application": "patent_id, application_id, filing_date",
    "pg_published_application": (
        "pgpub_id, application_id, filing_date, published_date, wipo_kind, "
        "patent_type, filing_type, filename"
    ),
    "g_pct_data": "patent_id, pct_371_date, pct_doc_type, published_or_filed_date",
    "pg_pct_data": "pgpub_id, pct_371_date, pct_doc_type, published_or_filed_date",
    "pg_granted_pgpubs_crosswalk": "pgpub_id, patent_id, application_id",
    "pg_ipc_at_issue": "pgpub_id, ipc_sequence, section, ipc_class, ipc_version_indicator",
    "g_ipc_at_issue": "patent_id, ipc_sequence, section, ipc_class, ipc_version_indicator",
}

AUXILIARY = {
    "authority_grant": "grant_authority.parquet",
    "authority_pub": "pregrant_authority.parquet",
    "filing_witness": "historical_filing_witness.csv",
    "class_registry": "ipc_class_registry.csv",
}


def input_paths(directory: Path) -> dict[str, Path]:
    selected = {}
    missing = []
    for name in TABLES:
        candidates = [directory / f"{name}.{extension}" for extension in ("tsv", "tsv.zip")]
        present = [path for path in candidates if path.is_file()]
        if len(present) > 1:
            raise ValueError(f"Keep one copy of {name}, as .tsv or .tsv.zip.")
        if present:
            selected[name] = present[0]
        else:
            missing.append(f"{name}.tsv or {name}.tsv.zip")
    for name, filename in AUXILIARY.items():
        path = directory / filename
        if path.is_file():
            selected[name] = path
        else:
            missing.append(filename)
    patch = directory / "historical_ipc_full_patch.parquet"
    weekly = directory / "weekly_publications"
    if patch.is_file():
        selected["patch"] = patch
    elif weekly.is_dir() and any(path.is_file() for path in weekly.iterdir()):
        selected["weekly_publications"] = weekly
    else:
        missing.append("historical_ipc_full_patch.parquet or weekly_publications/")
    if missing:
        raise FileNotFoundError(f"Missing inputs in {directory}:\n  " + "\n  ".join(missing))
    return selected


def load_table(db, name, columns, path, work):
    def load(tsv):
        db.execute(
            f"CREATE TABLE {name} AS SELECT {columns} FROM "
            "read_csv(?, delim=chr(9), header=true, all_varchar=true, nullstr=['', 'NULL'])",
            [str(tsv)],
        )

    if path.suffix != ".zip":
        load(path)
        return
    temporary_file = work / f"{name}.tsv"
    with ZipFile(path) as archive:
        members = [
            item for item in archive.infolist()
            if not item.is_dir() and Path(item.filename).name == temporary_file.name
        ]
        if len(members) != 1:
            raise ValueError(f"{path.name} should contain one {temporary_file.name}.")
        with archive.open(members[0]) as source, temporary_file.open("wb") as target:
            copyfileobj(source, target, 8 << 20)
    load(temporary_file)
    temporary_file.unlink()


def assert_zero(db, query, message):
    if count := db.execute(query).fetchone()[0]:
        raise ValueError(f"{message} ({count:,} records)")


def construct_events(db, inputs: Mapping[str, Path], work: Path):
    for name, columns in TABLES.items():
        load_table(db, name, columns, inputs[name], work)

    for name in ("authority_grant", "authority_pub"):
        db.execute(
            f"CREATE TABLE {name} AS SELECT doc, CAST(issued AS DATE) issued, flag "
            "FROM read_parquet(?)",
            [str(inputs[name])],
        )
    for table, key in (
        ("pg_published_application", "pgpub_id"),
        ("g_patent", "patent_id"),
        ("g_application", "patent_id"),
    ):
        assert_zero(db, f"SELECT count(*) - count(DISTINCT {key}) FROM {table}", f"Missing or duplicate key in {table}")

    db.execute(Path(__file__).with_name("identity.sql").read_text(encoding="utf-8"))
    assert_zero(
        db,
        "SELECT count(*) FROM (SELECT channel, doc FROM events GROUP BY ALL HAVING count(*)>1)",
        "Duplicate publication or grant records",
    )
    assert_zero(
        db,
        "SELECT count(*) FROM applications WHERE first_visible<filed OR first_visible>DATE '2025-12-31'",
        "Publication or grant outside the filing-to-visibility period",
    )

    if "patch" in inputs:
        db.execute(
            """
            CREATE TABLE ipc_patch AS
            SELECT pgpub_id, kind, strptime(CAST(issue_date AS VARCHAR), '%Y%m%d')::DATE issued,
                   CAST(ipc_sequence AS INTEGER) ipc_sequence, ipc3, application_id
            FROM read_parquet(?)
            """,
            [str(inputs["patch"])],
        )
    else:
        make_patch(db, inputs["weekly_publications"], inputs["authority_pub"], work)

    assert_zero(
        db,
        """
        SELECT count(*) FROM ipc_patch p LEFT JOIN pg_published_application d USING(pgpub_id)
        WHERE d.pgpub_id IS NULL OR p.kind IS DISTINCT FROM d.wipo_kind
            OR p.issued IS DISTINCT FROM try_cast(d.published_date AS DATE)
            OR p.application_id IS DISTINCT FROM d.application_id
            OR NOT coalesce(regexp_full_match(p.ipc3, '[A-H][0-9]{2}'),false)
        """,
        "Historical IPC records whose identifiers, publication dates or classifications are invalid",
    )
    assert_zero(
        db,
        "SELECT count(*) - count(DISTINCT (pgpub_id,kind,issued,ipc_sequence)) FROM ipc_patch",
        "Duplicate classification in the historical IPC supplement",
    )
    assert_zero(
        db,
        "SELECT count(*) FROM pg_ipc_at_issue SEMI JOIN ipc_patch USING(pgpub_id)",
        "Historical IPC supplement overlaps records already classified by PatentsView",
    )

    for channel, source, key in (
        ("P", "pg_ipc_at_issue", "pgpub_id"),
        ("G", "g_ipc_at_issue", "patent_id"),
    ):
        db.execute(
            f"""
            CREATE TABLE ipc_{channel} AS
            WITH typed AS (
                SELECT {key} doc, try_cast(ipc_sequence AS INTEGER) seq,
                    CASE WHEN regexp_full_match(trim(section)||trim(ipc_class),'[A-H][0-9]{{1,2}}')
                         THEN trim(section)||lpad(trim(ipc_class),2,'0') END field
                FROM {source} WHERE try_cast(ipc_sequence AS INTEGER) IS NOT NULL
            )
            SELECT doc, CASE WHEN count(*)=1 THEN coalesce(min(field),'UNKNOWN') ELSE 'UNKNOWN' END field
            FROM (SELECT * FROM typed QUALIFY seq=min(seq) OVER (PARTITION BY doc)) GROUP BY doc
            """
        )

    db.execute(
        """
        CREATE TABLE label_events AS
        SELECT e.* REPLACE (
            coalesce(e.candidate_filed,w.original_filed::DATE) AS candidate_filed,
            CASE WHEN w.doc IS NOT NULL THEN 'dated_original_frontpage' ELSE e.date_source END AS date_source
        ),
        coalesce(i.field,'UNKNOWN') original_field,
        coalesce(p.ipc3,i.field,'UNKNOWN') field
        FROM events e
        LEFT JOIN (SELECT 'P' channel,* FROM ipc_P UNION ALL SELECT 'G',* FROM ipc_G) i USING(channel,doc)
        LEFT JOIN (SELECT * FROM ipc_patch WHERE ipc_sequence=1) p
            ON e.channel='P' AND e.doc=p.pgpub_id AND e.issued=p.issued
        LEFT JOIN read_csv(?, all_varchar=true) w
            ON e.channel=w.channel AND e.doc=w.doc AND e.app=w.app
            AND e.issued=w.issued::DATE AND e.raw_filed IS NULL AND e.candidate_filed IS NULL
        WHERE regexp_full_match(e.app,'[0-9]{8}')
        """,
        [str(inputs["filing_witness"])],
    )
    assert_zero(
        db,
        """
        SELECT count(*) FROM ipc_patch p
        LEFT JOIN label_events e ON e.channel='P' AND e.doc=p.pgpub_id AND e.issued=p.issued
        WHERE p.ipc_sequence=1 AND (
            e.doc IS NULL OR NOT coalesce(e.arrival_eligible,false) OR e.original_field<>'UNKNOWN'
        )
        """,
        "Historical IPC classes without a matching eligible publication",
    )


def reconstruct(source: Path, output: Path, threads: int, memory_limit: str):
    inputs = input_paths(source.resolve())
    output = output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output) as temporary:
        work = Path(temporary)
        with duckdb.connect(str(work / "reconstruction.duckdb")) as db:
            db.execute("SET threads=?", [threads])
            db.execute("SET memory_limit=?", [memory_limit])
            db.execute("SET preserve_insertion_order=false")
            db.execute("SET temp_directory=?", [str(work / "spill")])
            construct_events(db, inputs, work)
            build_panels(db, inputs["class_registry"], work)
            for name in ("applications", "label_events"):
                db.table(name).write_parquet(str(work / f"{name}.parquet"), compression="zstd")
        for path in work.glob("*.parquet"):
            path.replace(output / path.name)
    print(f"Reconstructed patent application panels in {output}.")
