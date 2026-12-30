"""Shared readers and vocabulary for blueprint inventory checks."""

import csv
import re
from io import StringIO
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
DEPENDENCY_COLUMNS = (
    "dependency_id", "registry", "package", "version", "provenance", "parent", "consuming_manifest",
    "version_source", "scope_tag", "purpose", "crypto_supplied", "crypto_used", "pqc_support",
    "pqc_source", "integration_constraint", "family_ids", "asset_ids",
)
_CSV_SCHEMAS = {
    "data/2-business-rules.csv": (
        "rule_id", "state", "area", "rule_text", "rationale", "path", "locator",
        "failure_outcome", "enforcement_point", "family_ids", "design_element_ids",
    ),
    CBOM: ASSET_COLUMNS,
    "data/2-coverage.csv": (
        "unit", "search_group", "hits_reviewed", "assets_recorded", "hits_set_aside", "reason",
    ),
    DEPENDENCIES: DEPENDENCY_COLUMNS,
    "data/2-findings.csv": (
        "finding_id", "cwe_id", "category", "description", "path", "locator", "scope_tag",
        "remedy", "asset_ids",
    ),
    "data/3-change-footprint.csv": (
        "path", "change_kind", "counted", "reason", "evidence", "component", "asset_ids",
        "family_ids", "design_element_ids",
    ),
    "data/3-external-interfaces.csv": (
        "interface_id", "category", "exchange", "protocol", "direction", "counted", "path",
        "locator", "required_capability", "evidenced_support", "counterparty_key",
        "owner_components", "family_ids", "risk_id",
    ),
    "data/3-gap-analysis.csv": (
        "unit", "unit_type", "domain", "verdict", "agility_current", "agility_scope",
        "agility_target", "unknown_levels", "evidence", "gap", "limiting_asset_ids",
    ),
    "data/3-limit-checks.csv": (
        "check_id", "consumer", "path", "locator", "limit", "unit", "message_example",
        "encoded_size", "fit", "reason", "family_id", "interface_ids",
    ),
    "data/3-replacement-map.csv": (
        "family_id", "family", "current_algorithms", "target_algorithm", "mode", "gate",
        "gate_status", "key_size_change", "ciphertext_size_change", "signature_size_change",
        "fit", "control", "control_limit", "design_element_ids",
    ),
    "data/4-parity.csv": (
        "parity_id", "behavior", "interface", "path", "locator", "outcome_today", "outcome_after",
        "verdict", "requirement_ids", "test_ids",
    ),
    "data/4-tests.csv": (
        "test_id", "type", "purpose", "setup", "expected_result", "enforcement_boundary",
        "existing_suite", "requirement_ids", "interface_ids",
    ),
    "data/4-traceability.csv": (
        "requirement_id", "requirement", "family_ids", "rule_ids", "design_element_ids",
        "test_ids", "acceptance_ids",
    ),
    "data/5-backlog.csv": (
        "row_type", "id", "title", "priority_band", "risk_score_sum", "unknown_scores",
        "size_class", "reason", "control", "control_limit", "approver_role", "review_condition",
        "component", "asset_ids", "family_ids", "work_package", "phase", "depends_on",
    ),
    "data/5-footprint-allocation.csv": (
        "charged", "reason", "path", "work_item_id", "component", "phase",
    ),
    "data/5-schedule-assumptions.csv": (
        "assumption_id", "approach", "name", "applies_to", "low", "expected", "high", "unit",
        "status", "basis", "evidence",
    ),
    "data/5-schedule-basis.csv": (
        "basis_id", "section", "item", "approach", "measure", "value", "low", "expected", "high",
        "unit", "evidence_term", "source", "assumption", "derivation", "step_start", "step_end",
        "conditional", "rollup_row", "milestone_id", "domain", "assumption_ids",
    ),
    "data/5-scope-census.csv": (
        "unit", "format_group", "format", "files", "lines", "symbolic_links",
    ),
    "data/5-sizing.csv": (
        "component", "prod_assets", "external_counterparties", "affected_files", "size_class",
        "deciding_count",
    ),
}


def _read_utf8(root: Path, filename: str) -> str:
    """Decode without newline translation or buffer-relative byte offsets."""
    try:
        return (root / filename).read_bytes().decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError(
            f"{filename}: invalid UTF-8 at byte offset {exc.start}: {exc.reason}"
        ) from exc


def csv_rows(root: Path, filename: str, *required: str) -> list[tuple[int, dict[str, str]]]:
    """Read a populated CSV with its exact schema, reporting each record's starting line."""
    expected = _CSV_SCHEMAS.get(filename)
    if expected is None:
        raise ValueError(f"{filename}: no CSV schema registered")
    text = _read_utf8(root, filename)
    carriage_return = text.find("\r")
    if carriage_return != -1:
        line = text.count("\n", 0, carriage_return) + 1
        raise ValueError(f"{filename}:{line}: expected LF line endings (found carriage return)")
    with StringIO(text, newline="") as source:
        reader = csv.reader(source, strict=True)
        line = 1
        try:
            header = tuple(next(reader, []))
            if header != expected:
                raise ValueError(f"{filename}:1: expected CSV header {expected}, got {header}")
            missing = sorted(set(required) - set(header))
            if missing:
                raise ValueError(f"{filename}:1: missing columns: {', '.join(missing)}")
            rows = []
            line = reader.line_num + 1
            for fields in reader:
                if len(fields) != len(header):
                    raise ValueError(
                        f"{filename}:{line}: expected {len(header)} columns, got {len(fields)}"
                    )
                rows.append((line, dict(zip(header, fields))))
                line = reader.line_num + 1
            if not rows:
                raise ValueError(f"{filename}:{line}: expected at least one CSV data row")
            return rows
        except csv.Error as exc:
            raise ValueError(f"{filename}:{line}: {exc}") from exc


def asset_rows(root: Path, *required: str) -> list[tuple[int, dict[str, str]]]:
    return [(line, row) for line, row in csv_rows(root, CBOM, "row_type", *required)
            if row["row_type"] == "asset"]


def members(cell: str) -> list[str]:
    return [value.strip() for value in cell.split(";")] if cell.strip() else []


def markdown_tables(root: Path, filename: str):
    """Yield numbered pipe tables outside fenced code, retaining escaped pipes."""
    def cells(line):
        text = line.strip()
        # Consume escapes without changing cell text; only unescaped pipes are delimiters.
        pipes = [match.start() for match in re.finditer(r"\\.|(\|)", text) if match[1]]
        if not pipes:
            return []
        if pipes[0] != 0:
            pipes.insert(0, -1)
        if len(pipes) == 1 or pipes[-1] != len(text) - 1:
            pipes.append(len(text))
        return [text[left + 1:right].strip() for left, right in zip(pipes, pipes[1:])]

    cells_by_line = []
    fence = ""
    for line in _read_utf8(root, filename).splitlines():
        marker = re.fullmatch(r" {0,3}(`{3,}|~{3,})(.*)", line)
        if fence:
            if marker and marker[1].startswith(fence) and not marker[2].strip(" \t"):
                fence = ""
        elif marker and (marker[1][0] == "~" or "`" not in marker[2]):
            fence = marker[1]
        else:
            cells_by_line.append(cells(line))
            continue
        # Keep line numbers and stop tables at the boundary of a fenced block.
        cells_by_line.append([])

    index = 0
    while index + 1 < len(cells_by_line):
        header, separator = cells_by_line[index:index + 2]
        if not header or not separator or not all(re.fullmatch(r":?-+:?", s) for s in separator):
            index += 1
            continue
        line = index + 1
        width = len(header)
        if len(separator) != width:
            raise ValueError(
                f"{filename}:{line + 1}: expected {width} table separator cells, "
                f"got {len(separator)}"
            )
        index += 2
        rows = []
        while index < len(cells_by_line) and (row := cells_by_line[index]):
            if len(row) != width:
                raise ValueError(
                    f"{filename}:{index + 1}: expected {width} table row cells, got {len(row)}"
                )
            rows.append((index + 1, row))
            index += 1
        yield line, header, rows
