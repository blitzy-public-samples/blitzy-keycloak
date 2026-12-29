"""Compare the class-by-scope tables in all four documents to the CSV."""

import re
from collections import Counter
from pathlib import Path

from checks._inventory import CLASSES, DOCUMENTS, SCOPES, asset_rows, markdown_tables

TITLE = "Class counts"
TOTAL = "Total"


def run(root: Path) -> list[str]:
    counts = Counter()
    for _, row in asset_rows(root, "class", "scope_tag"):
        classification, scope = row["class"], row["scope_tag"]
        counts.update(((classification, scope), (classification, TOTAL), (TOTAL, scope), (TOTAL, TOTAL)))
    failures = []
    for document in DOCUMENTS:
        tables = [(line, header, rows) for line, header, rows in markdown_tables(root, document)
                  if header[0] in {"Class", "CBOM class"} and (set(header) & set(SCOPES))]
        if not tables:
            failures.append(f"{document}:1: missing class-by-scope table")
        for header_line, header, rows in tables:
            columns = [TOTAL if col == "All scopes" else col for col in header[1:]]
            if Counter(columns) != Counter((*SCOPES, TOTAL)):
                failures.append(f"{document}:{header_line}: expected one column per scope and one total")
                continue
            seen = set()
            for line, cells in rows:
                classification = cells[0].strip("*`")
                if classification not in (*CLASSES, TOTAL) or classification in seen:
                    failures.append(f"{document}:{line}: unknown or repeated class total {classification!r}")
                    continue
                seen.add(classification)
                if len(cells) != len(header):
                    failures.append(f"{document}:{line}: incomplete class row for {classification}")
                    continue
                for scope, cell in zip(columns, cells[1:]):
                    value = cell.strip("*`")
                    expected = counts[classification, scope]
                    if (not re.fullmatch(r"(?:[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+)", value)
                            or int(value.replace(",", "")) != expected):
                        failures.append(f"{document}:{line}: {classification} / {scope} is {value!r}; "
                                        f"expected {expected} from the CBOM")
            if missing := {*CLASSES, TOTAL} - seen:
                failures.append(f"{document}:{header_line}: missing class rows: {', '.join(sorted(missing))}")
    return failures
