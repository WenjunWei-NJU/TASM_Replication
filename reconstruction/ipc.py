"""Recover publication-date IPC classes from the weekly application records."""

from contextlib import contextmanager
import csv
from datetime import date, timedelta
from pathlib import Path
import re
from xml.etree import ElementTree as ET
from zipfile import ZipFile


VERSIONS = {
    "2005": "v4.0 2004-12-02",
    "2011": "v4.2 2006-08-23",
    "2017": "v4.4 2014-04-03",
}
LATER_WEEKS = {"20110217", "20170803", "20170817"}
EARLY_WEEKS = {
    (date(2005, 1, 6) + timedelta(weeks=week)).strftime("%Y%m%d")
    for week in range(52)
}


@contextmanager
def xml_stream(path: Path, issue: str):
    if path.suffix.lower() == ".xml":
        with path.open("rb") as stream:
            yield stream
        return
    with ZipFile(path) as archive:
        members = [
            member for member in archive.infolist()
            if Path(member.filename).name.lower() == f"ipab{issue}.xml"
        ]
        if len(members) != 1:
            raise ValueError(f"{path.name} should contain one ipab{issue}.xml.")
        with archive.open(members[0]) as stream:
            yield stream


def documents(stream):
    lines = []
    for line in stream:
        if line.lstrip().startswith(b"<?xml ") and lines:
            yield b"".join(lines)
            lines.clear()
        lines.append(line)
    if lines:
        yield b"".join(lines)


def get_text(node, path):
    return (node.findtext(path) or "").strip()


def document_classes(biblio, issue):
    if issue.startswith("2005"):
        legacy = biblio.find("classification-ipc")
        if legacy is None:
            return []
        symbols = [get_text(legacy, "main-classification")]
        symbols.extend((node.text or "").strip() for node in legacy.findall("further-classification"))
        parsed = [re.fullmatch(r"([A-H][0-9]{2})[A-Z]\s*[0-9]{1,4}\s*/\s*[0-9]{1,6}", code) for code in symbols]
        return [item[1] for item in parsed] if all(parsed) else []

    classes = []
    for label in biblio.findall("classifications-ipcr/classification-ipcr"):
        section, number, subclass, main, group = [
            get_text(label, key) for key in ("section", "class", "subclass", "main-group", "subgroup")
        ]
        valid = (
            re.fullmatch("[A-H]", section)
            and re.fullmatch("[0-9]{1,2}", number)
            and re.fullmatch("[A-Z]", subclass)
            and main.isdecimal() and group.isdecimal()
        )
        if not valid:
            return []
        classes.append(section + number.zfill(2))
    return classes


def publication_rows(path, issue):
    with xml_stream(path, issue) as stream:
        for xml in documents(stream):
            try:
                root = ET.fromstring(xml)
            except ET.ParseError:
                continue
            biblio = root.find("us-bibliographic-data-application")
            if biblio is None:
                continue
            p = "publication-reference/document-id/"
            document = get_text(biblio, p + "doc-number")
            kind = get_text(biblio, p + "kind")
            published = get_text(biblio, p + "date")
            application = get_text(biblio, "application-reference/document-id/doc-number")
            file_id = re.fullmatch(r"US(\d{11})([A-Z]\d)-(\d{8})\.XML", root.get("file", ""), re.I)
            if (
                kind != "A1"
                or published != issue
                or published != root.get("date-publ")
                or root.get("dtd-version") != VERSIONS[issue[:4]]
                or get_text(biblio, p + "country") != "US"
                or file_id is None
                or file_id.groups() != (document, kind, issue)
                or not re.fullmatch(r"[0-9]{8}", application)
            ):
                continue
            for sequence, classification in enumerate(document_classes(biblio, issue), 1):
                yield (document, kind, issue, sequence, classification, application)


def make_patch(db, directory, authority, work):
    selected = {}
    required = EARLY_WEEKS | LATER_WEEKS
    for path in sorted(directory.iterdir()):
        matched = re.fullmatch(r"ipab(\d{8})(?:_wk\d{2})?\.(?:zip|xml)", path.name, re.I)
        if path.is_file() and matched and matched[1] in required:
            if matched[1] in selected:
                raise ValueError(f"Multiple weekly publication files for {matched[1]}.")
            selected[matched[1]] = path
    missing = required.difference(selected)
    if missing:
        raise ValueError("Missing weekly publication files for " + ", ".join(sorted(missing)) + ".")

    records = work / "weekly_ipc.csv"
    with records.open("w", encoding="utf-8", newline="") as target:
        writer = csv.writer(target)
        writer.writerow(("pgpub_id", "kind", "issue", "ipc_sequence", "ipc3", "application_id"))
        for issue, path in selected.items():
            writer.writerows(publication_rows(path, issue))
    db.execute(
        """
        CREATE TABLE ipc_patch AS
        SELECT x.pgpub_id, x.kind, strptime(x.issue, '%Y%m%d')::DATE issued,
            x.ipc_sequence::INTEGER ipc_sequence, x.ipc3, x.application_id
        FROM read_csv(?, header=true, all_varchar=true) x
        JOIN pg_published_application p ON x.pgpub_id = p.pgpub_id
            AND x.kind = p.wipo_kind AND strptime(x.issue,'%Y%m%d')::DATE = p.published_date::DATE
            AND x.application_id = p.application_id
        WHERE EXISTS (
            SELECT 1 FROM read_parquet(?) a
            WHERE substr(a.doc,3) = x.pgpub_id AND a.kind = x.kind
                AND a.issued::DATE = strptime(x.issue,'%Y%m%d')::DATE AND a.flag IS DISTINCT FROM 'W'
        )
        AND NOT EXISTS (SELECT 1 FROM pg_ipc_at_issue v WHERE v.pgpub_id = x.pgpub_id)
        """,
        [str(records), str(authority)],
    )
