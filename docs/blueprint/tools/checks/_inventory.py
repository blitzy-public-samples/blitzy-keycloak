"""Shared readers and vocabulary for blueprint inventory checks."""

import csv
import re
from pathlib import Path

CBOM = "data/2-cbom.csv"
DEPENDENCIES = "data/2-dependency-crypto.csv"
DOCUMENTS = (
    "2-business-rules-and-security.md",
    "3-target-design.md",
    "4-requirements-and-acceptance.md",
    "5-implementation-plan.md",
)
COMPONENTS = {
    "RUN": ("Quarkus runtime", "Server platform"),
    "IAM": ("Realm IAM services", "Protocols and identity"),
    "PER": ("Persistence and cluster coordination", "Server platform"),
    "IDA": ("External identity adapters", "Identity integration"),
    "CON": ("Admin and Account Consoles", "User interfaces"),
    "OPR": ("Kubernetes Operator", "Cluster operations"),
}
AREAS = {
    "TSA": "Test suites and frameworks",
    "DOC": "Documentation",
    "GOV": "Build, distribution and governance",
}
OWNERS = COMPONENTS.keys() | AREAS.keys()
SCOPES = ("PROD", "TEST", "TOOLING", "VENDORED")
CLASSES = (
    "CLASSICAL-WEAK", "Q-VULN-KX", "Q-VULN-SIG", "Q-RESIZE", "PQC-PRESENT", "Q-SAFE", "UNKNOWN",
)
ROLES = ("use", "implementation", "default", "permitted", "key-material")
ASSET_COLUMNS = (
    "row_type", "asset_id", "component", "accountable_component", "domain", "algorithm",
    "parameter_size", "purpose", "role", "path", "locator_type", "locator", "scope_tag",
    "scope_basis", "data_longevity", "exposure", "score_basis", "risk_score", "risk_band",
    "class", "value_status", "basis", "protected_data", "agility_level", "agility_basis",
    "family_id", "interface_ids", "dependency_ids",
)


def csv_rows(root: Path, filename: str, *required: str) -> list[tuple[int, dict[str, str]]]:
    """Read named fields, reporting the physical line where each CSV record starts."""
    with (root / filename).open(encoding="utf-8", newline="") as source:
        reader = csv.reader(source, strict=True)
        line = 1
        try:
            header = next(reader, [])
            if not header or "" in header or len(set(header)) != len(header):
                raise ValueError(f"{filename}:1: missing, blank or duplicate CSV header")
            missing = sorted(set(required) - set(header))
            if missing:
                raise ValueError(f"{filename}:1: missing columns: {', '.join(missing)}")
            rows = []
            while True:
                line = reader.line_num + 1
                fields = next(reader, None)
                if fields is None:
                    return rows
                if len(fields) != len(header):
                    raise ValueError(f"{filename}:{line}: expected {len(header)} columns, got {len(fields)}")
                rows.append((line, dict(zip(header, fields))))
        except csv.Error as exc:
            raise ValueError(f"{filename}:{line}: {exc}") from exc


def asset_rows(root: Path, *required: str) -> list[tuple[int, dict[str, str]]]:
    return [(line, row) for line, row in csv_rows(root, CBOM, "row_type", *required)
            if row["row_type"] == "asset"]


def members(cell: str) -> list[str]:
    return [value.strip() for value in cell.split(";")] if cell.strip() else []


def markdown_tables(root: Path, filename: str):
    """Yield tables with their header line and numbered cells, retaining escaped pipes."""
    lines = (root / filename).read_text(encoding="utf-8").splitlines()

    def cells(line):
        text = line.strip()
        if text.startswith("|") and text.endswith("|"):
            return [cell.strip() for cell in re.split(r"(?<!\\)\|", text[1:-1])]
        return []

    index = 0
    while index + 1 < len(lines):
        header, separator = cells(lines[index]), cells(lines[index + 1])
        if not header or not separator or not all(re.fullmatch(r":?-+:?", s) for s in separator):
            index += 1
            continue
        line = index + 1
        index += 2
        rows = []
        while index < len(lines) and (row := cells(lines[index])):
            rows.append((index + 1, row))
            index += 1
        yield line, header, rows
