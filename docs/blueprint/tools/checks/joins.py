"""Resolve blueprint references against their owning CSV or Markdown definitions."""

import re
from dataclasses import dataclass
from pathlib import Path

from checks._inventory import (
    AREAS,
    CBOM,
    COMPONENTS,
    DEPENDENCIES,
    DOCUMENTS,
    csv_rows,
    markdown_tables,
    members,
)

TITLE = "Joins"
RULES = "data/2-business-rules.csv"
FINDINGS = "data/2-findings.csv"
FAMILIES = "data/3-replacement-map.csv"
LIMITS = "data/3-limit-checks.csv"
INTERFACES = "data/3-external-interfaces.csv"
FOOTPRINT = "data/3-change-footprint.csv"
GAP = "data/3-gap-analysis.csv"
TRACE = "data/4-traceability.csv"
PARITY = "data/4-parity.csv"
TESTS = "data/4-tests.csv"
SIZING = "data/5-sizing.csv"
BACKLOG = "data/5-backlog.csv"
ALLOCATION = "data/5-footprint-allocation.csv"
SCHEDULE = "data/5-schedule-basis.csv"
DESIGN, REQUIREMENTS, PLAN = DOCUMENTS[1:]


@dataclass(frozen=True)
class Ref:
    target: str
    required: bool = False
    many: bool = False


JOINS = {
    CBOM: {"family_id": Ref(FAMILIES, True), "interface_ids": Ref(INTERFACES, many=True),
           "dependency_ids": Ref(DEPENDENCIES, many=True)},
    RULES: {"family_ids": Ref(FAMILIES, many=True), "design_element_ids": Ref("design", many=True)},
    FINDINGS: {"asset_ids": Ref(CBOM, many=True)},
    DEPENDENCIES: {"family_ids": Ref(FAMILIES, many=True), "asset_ids": Ref(CBOM, many=True)},
    FAMILIES: {"design_element_ids": Ref("design", many=True)},
    LIMITS: {"family_id": Ref(FAMILIES, True), "interface_ids": Ref(INTERFACES, many=True)},
    INTERFACES: {"owner_components": Ref("component code", many=True), "family_ids": Ref(FAMILIES, many=True),
                 "risk_id": Ref("risk")},
    FOOTPRINT: {"component": Ref("component code", True), "asset_ids": Ref(CBOM, many=True),
                "family_ids": Ref(FAMILIES, many=True), "design_element_ids": Ref("design", many=True)},
    GAP: {"limiting_asset_ids": Ref(CBOM, many=True)},
    TRACE: {"family_ids": Ref(FAMILIES, many=True), "rule_ids": Ref(RULES, many=True),
            "design_element_ids": Ref("design", True, True), "test_ids": Ref(TESTS, True, True),
            "acceptance_ids": Ref("acceptance", many=True)},
    PARITY: {"requirement_ids": Ref(TRACE, many=True), "test_ids": Ref(TESTS, many=True)},
    TESTS: {"requirement_ids": Ref(TRACE, many=True), "interface_ids": Ref(INTERFACES, many=True)},
    BACKLOG: {"component": Ref("component code", True), "asset_ids": Ref(CBOM, True, True),
              "family_ids": Ref(FAMILIES, many=True), "work_package": Ref("work package", True),
              "phase": Ref("phase", True), "depends_on": Ref("work item", many=True)},
    ALLOCATION: {"path": Ref(FOOTPRINT, True), "work_item_id": Ref("work item"),
                 "component": Ref("component code", True), "phase": Ref("phase")},
    SCHEDULE: {"rollup_row": Ref("rollup", many=True), "milestone_id": Ref("milestone"), "domain": Ref("domain")},
}
# Pattern widths are minima; no row is required to reuse a retired number.
CSV_KEYS = {
    CBOM: ("asset_id", r"CB-[A-Z]{3}-[0-9]{4,}"), RULES: ("rule_id", r"BR-(?:C-[0-9]{3,}|F-[0-9]{2,})"),
    FINDINGS: ("finding_id", r"F-[0-9]{3,}"), DEPENDENCIES: ("dependency_id", r"DEP-[0-9]{3,}"),
    FAMILIES: ("family_id", r"FAM-[0-9]{2,}"), LIMITS: ("check_id", r"LC-[0-9]{3,}"),
    INTERFACES: ("interface_id", r"EXT-[0-9]{2,}"), FOOTPRINT: ("path", r".+"), GAP: ("unit", r".+"),
    TRACE: ("requirement_id", r"FR-[0-9]{2,}"), PARITY: ("parity_id", r"PM-[0-9]{2,}"),
    TESTS: ("test_id", r"T-[0-9]{2,}"), SIZING: ("component", r".+"),
    BACKLOG: ("id", r"(?:WI-[0-9]{3,}|EXC-[0-9]{2,})"), SCHEDULE: ("basis_id", r"SB-[0-9]{3,}"),
}
EXTRA_COLUMNS = {CBOM: ("row_type",), RULES: ("state",), FAMILIES: ("mode",),
                 INTERFACES: ("counted", "counterparty_key", "evidenced_support"), GAP: ("domain",),
                 BACKLOG: ("row_type",), ALLOCATION: ("charged",)}
DOCUMENT_KEYS = {
    "design": (DESIGN, ("ID", "Element"), r"DE-[0-9]{2,}", False),
    "acceptance": (REQUIREMENTS, ("ID", "Population", "Threshold"), r"AC-[0-9]{2,}", False),
    "work package": (PLAN, ("Work package", "Direct prerequisites"), r"WP-[0-9]{2,}", True),
    "phase": (PLAN, ("Phase", "Entry gate"), r"PH-[0-9]+(?:\.[0-9]+)?", True),
    "milestone": (PLAN, ("ID", "Workstream", "Exit criterion"), r"M-[0-9]{2,}", False),
    "risk": (PLAN, ("ID", "Risk or open question"), r"RSK-[0-9]{2,}", False),
    "rollup": (PLAN, ("Phase", "Timeline with staffing"), r"P[1-4]|Total", True),
}


def definitions(root, failures):
    indexes = {}
    for target, (document, headers, pattern, has_suffix) in DOCUMENT_KEYS.items():
        ids = indexes.setdefault(target, {})
        matched = False
        for header_line, header, rows in markdown_tables(root, document):
            if not set(headers).issubset(header):
                continue
            candidate = {}
            for line, cells in rows:
                value = cells[0].strip("*`")
                key = value.split(maxsplit=1)[0] if has_suffix and value else value
                if not re.fullmatch(pattern, key) or key in candidate:
                    failures.append(f"{document}:{line}: invalid or duplicate {target} definition {key!r}")
                candidate[key] = line
            if not candidate or (matched and (target != "rollup" or ids.keys() != candidate.keys())):
                failures.append(f"{document}:{header_line}: missing or inconsistent {target} definitions")
            ids.update(candidate)
            matched = True
        if not matched:
            failures.append(f"{document}:1: missing {target} definition table")
    return indexes


def check_references(label, row, links, indexes, failures):
    for field, ref in links.items():
        values = members(row[field]) if ref.many else [row[field]] if row[field] else []
        if ref.required and not values:
            failures.append(f"{label}: {field} must name at least one {ref.target} record")
        if len(values) != len(set(values)):
            failures.append(f"{label}: duplicate entries in {field}")
        for value in values:
            if not value or value not in indexes[ref.target]:
                failures.append(f"{label}: {field} references {value!r}, not defined in {ref.target}")


def compare_pairs(left, right, name, failures, subset=False):
    for pair in sorted(left.keys() - right.keys()):
        failures.append(f"{left[pair]}: {name} pair {pair[0]} ↔ {pair[1]} is missing from the other side")
    if not subset:
        for pair in sorted(right.keys() - left.keys()):
            failures.append(f"{right[pair]}: {name} pair {pair[0]} ↔ {pair[1]} is missing from the other side")


def run(root: Path) -> list[str]:
    failures = []
    indexes = definitions(root, failures)
    labels = {}
    data = {}
    allocation = {}
    for filename in (*CSV_KEYS, ALLOCATION):
        fields = (*JOINS.get(filename, {}), *EXTRA_COLUMNS.get(filename, ()))
        if filename == ALLOCATION:
            for line, row in csv_rows(root, filename, *fields):
                key = row["path"], row["work_item_id"]
                if key in allocation:
                    failures.append(f"{filename}:{line}: duplicate path and work-item pair {key}")
                allocation[key] = (f"{filename}:{line} ({key[0]}, {key[1]})", row)
            continue
        column, pattern = CSV_KEYS[filename]
        data[filename] = {}
        labels[filename] = {}
        for line, row in csv_rows(root, filename, column, *fields):
            if filename == CBOM and row["row_type"] == "coverage":
                continue
            key = row[column]
            label = f"{filename}:{line} ({key})"
            if not re.fullmatch(pattern, key) or key in data[filename]:
                failures.append(f"{label}: invalid or duplicate key in {column}")
            data[filename][key] = row
            labels[filename][key] = label
        indexes[filename] = data[filename]
    indexes["work item"] = {key: row for key, row in data[BACKLOG].items() if row["row_type"] == "work item"}
    indexes["component code"] = {code: name for code, (name, _) in COMPONENTS.items() if name in data[SIZING]}
    indexes["domain"] = {row["domain"] for row in data[GAP].values() if row["domain"]}

    for filename, rows in data.items():
        for key, row in rows.items():
            label = labels[filename][key]
            check_references(label, row, JOINS.get(filename, {}), indexes, failures)
            if filename == TRACE and not (members(row["family_ids"]) or members(row["rule_ids"])):
                failures.append(f"{label}: requirement must name at least one family or rule")
            elif filename == INTERFACES:
                counted, counterparty = row["counted"], row["counterparty_key"]
                if (counted not in {"yes", "no"} or (counted == "no" and counterparty)
                        or (counted == "yes" and (not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", counterparty)
                                                  or not members(row["owner_components"])))):
                    failures.append(f"{label}: only counted exchanges have a counterparty_key and need an owner")
                if row["evidenced_support"] == "unknown" and not row["risk_id"]:
                    failures.append(f"{label}: unknown interface support requires a risk_id")
            elif filename == BACKLOG:
                expected_type = "work item" if key.startswith("WI-") else "exception"
                if row["row_type"] != expected_type:
                    failures.append(f"{label}: row_type must be {expected_type!r}")
            elif filename == GAP and key not in {*data[SIZING], *AREAS.values()}:
                failures.append(f"{label}: unit is not a sizing component or census area")
            elif filename == SIZING and key not in {name for name, _ in COMPONENTS.values()}:
                failures.append(f"{label}: unknown sizing component")
    for (path, work_id), (label, row) in allocation.items():
        check_references(label, row, JOINS[ALLOCATION], indexes, failures)
        if path in data[FOOTPRINT] and row["component"] != data[FOOTPRINT][path]["component"]:
            failures.append(f"{label}: component disagrees with the footprint row")
        if work_id in indexes["work item"]:
            work = indexes["work item"][work_id]
            for field in ("component", "phase"):
                if row[field] != work[field]:
                    failures.append(f"{label}: {field} disagrees with work item {work_id}")
        elif not work_id and row["charged"] == "yes":
            failures.append(f"{label}: a charged allocation must reference a work item")

    def pairs(filename, field, *, reverse=False, key_field=None):
        result = {}
        for key, row in data[filename].items():
            left = row[key_field] if key_field else key
            for right in members(row[field]):
                result[(right, left) if reverse else (left, right)] = labels[filename][key]
        return result

    compare_pairs(pairs(CBOM, "dependency_ids"), pairs(DEPENDENCIES, "asset_ids", reverse=True),
                  "asset/dependency", failures)
    registered = pairs(INTERFACES, "family_ids", reverse=True)
    compare_pairs(pairs(CBOM, "interface_ids", key_field="family_id"), registered, "family/exchange", failures)
    compare_pairs(pairs(LIMITS, "interface_ids", key_field="family_id"), registered,
                  "limit-check family/exchange", failures, subset=True)
    compare_pairs(pairs(TRACE, "test_ids"), pairs(TESTS, "requirement_ids", reverse=True),
                  "requirement/test", failures)
    for filename, field, condition, value in ((FAMILIES, "family_ids", "mode", "none"),
                                              (RULES, "rule_ids", "state", "future")):
        traced = {target for _, target in pairs(TRACE, field)}
        for key, row in data[filename].items():
            required = row[condition] != value if filename == FAMILIES else row[condition] == value
            if required and key not in traced:
                failures.append(f"{labels[filename][key]}: not covered by a requirement in {TRACE}")
    return failures
