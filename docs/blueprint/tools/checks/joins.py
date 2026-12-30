"""Resolve blueprint references against their owning CSV or Markdown definitions."""

import re
from dataclasses import dataclass
from graphlib import CycleError, TopologicalSorter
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
            "acceptance_ids": Ref("acceptance", required=True, many=True)},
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
WORK_ITEM_ID = r"WI-[0-9]{3,}"
CSV_KEYS = {
    CBOM: ("asset_id", r"CB-[A-Z]{3}-[0-9]{4,}"), RULES: ("rule_id", r"BR-(?:C-[0-9]{3,}|F-[0-9]{2,})"),
    FINDINGS: ("finding_id", r"F-[0-9]{3,}"), DEPENDENCIES: ("dependency_id", r"DEP-[0-9]{3,}"),
    FAMILIES: ("family_id", r"FAM-[0-9]{2,}"), LIMITS: ("check_id", r"LC-[0-9]{3,}"),
    INTERFACES: ("interface_id", r"EXT-[0-9]{2,}"), FOOTPRINT: ("path", r".+"), GAP: ("unit", r".+"),
    TRACE: ("requirement_id", r"FR-[0-9]{2,}"), PARITY: ("parity_id", r"PM-[0-9]{2,}"),
    TESTS: ("test_id", r"T-[0-9]{2,}"), SIZING: ("component", r".+"),
    BACKLOG: ("id", rf"(?:{WORK_ITEM_ID}|EXC-[0-9]{{2,}})"), SCHEDULE: ("basis_id", r"SB-[0-9]{3,}"),
}
EXTRA_COLUMNS = {CBOM: ("row_type",), RULES: ("state", "path", "locator", "enforcement_point"), FAMILIES: ("mode",),
                 INTERFACES: ("counted", "counterparty_key", "evidenced_support"), GAP: ("domain",),
                 FOOTPRINT: ("counted",), BACKLOG: ("row_type", "reason"), ALLOCATION: ("charged", "reason"),
                 SCHEDULE: ("item", "step_start", "step_end")}
PHASE_ID = r"PH-(?:[12356]|4\.[1-9][0-9]*)"
DOCUMENT_KEYS = {
    "design": (DESIGN, ("ID", "Element"), r"DE-[0-9]{2,}", False),
    "acceptance": (REQUIREMENTS, ("ID", "Population", "Threshold"), r"AC-[0-9]{2,}", False),
    "work package": (PLAN, ("Work package", "Direct prerequisites"), r"WP-[0-9]{2,}", True),
    "phase": (PLAN, ("Phase", "Entry gate"), PHASE_ID, True),
    "milestone": (PLAN, ("ID", "Workstream", "Exit criterion"), r"M-[0-9]{2,}", False),
    "risk": (PLAN, ("ID", "Risk or open question"), r"RSK-[0-9]{2,}", False),
    "rollup": (PLAN, ("Phase", "Timeline with staffing"), r"P[1-4]|Total", True),
}


def definitions(root, failures):
    indexes = {}
    package_prerequisites = {}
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
                if target == "work package":
                    column = header.index("Direct prerequisites")
                    package_prerequisites[key] = cells[column] if column < len(cells) else ""
            if not candidate or (matched and (target != "rollup" or ids.keys() != candidate.keys())):
                failures.append(f"{document}:{header_line}: missing or inconsistent {target} definitions")
            ids.update(candidate)
            matched = True
        if not matched:
            failures.append(f"{document}:1: missing {target} definition table")
    return indexes, package_prerequisites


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


def check_choice(label, row, field, choices, failures):
    if row[field] not in choices:
        failures.append(f"{label}: invalid {field} {row[field]!r}; expected one of {', '.join(choices)}")


def check_rule(label, key, row, failures):
    check_choice(label, row, "state", ("current", "future"), failures)
    if key.startswith("BR-C-"):
        expected = "current"
        required = ("family_ids", "path", "locator")
    elif key.startswith("BR-F-"):
        expected = "future"
        required = ("design_element_ids", "enforcement_point")
    else:
        return
    if row["state"] != expected:
        failures.append(f"{label}: state must be {expected!r} for this rule ID")
    for field in required:
        if not row[field].strip():
            failures.append(f"{label}: {field} is required for a {expected}-state rule")


def check_interface(label, row, failures):
    counted, counterparty = row["counted"], row["counterparty_key"]
    check_choice(label, row, "counted", ("yes", "no"), failures)
    if counted == "no" and counterparty:
        failures.append(f"{label}: only counted exchanges have a counterparty_key")
    elif counted == "yes":
        if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", counterparty):
            failures.append(f"{label}: counted exchange requires a valid counterparty_key")
        if not members(row["owner_components"]):
            failures.append(f"{label}: counted exchange requires owner_components")
    support = row["evidenced_support"].strip()
    if not support:
        failures.append(f"{label}: evidenced_support must state the evidence or be unknown")
    elif support.casefold() == "unknown" and not row["risk_id"]:
        failures.append(f"{label}: unknown interface support requires a risk_id")


def check_schedule_references(label, row, failures):
    if row["step_start"] or row["step_end"]:
        for field in ("rollup_row", "milestone_id"):
            if not row[field].strip():
                failures.append(f"{label}: {field} is required for a schedule row with sequence steps")
    if row["item"] in {"Charged files by phase and domain", "Person-hours by phase and domain"} and not row["domain"]:
        failures.append(f"{label}: domain is required for a phase-by-domain schedule row")


def phase_order(phase):
    return tuple(map(int, phase.removeprefix("PH-").split(".")))


def check_cycle(graph, labels, name, failures):
    try:
        TopologicalSorter(graph).prepare()
    except CycleError as error:
        # graphlib returns the cycle from prerequisite to dependent; report it as depends_on.
        cycle = error.args[1][::-1]
        failures.append(f"{labels[cycle[0]]}: {name} dependency cycle: {' -> '.join(cycle)}")


def reason_prerequisites(reason: str) -> set[str]:
    """Read named inputs from proposed Use actions, not general prose references."""
    reason = re.sub(r"\[[^\[\]]*\]", " ", reason).strip()
    if not reason.startswith("Proposed:"):
        return set()
    required = set()
    for sentence in re.split(r"(?<=[.!?])\s+", reason.removeprefix("Proposed:").strip()):
        # The input precedes the purpose ('to') or a constraint on its use ('without').
        match = re.match(r"Use\s+(.+?)\s+(?:to|without)\s+", sentence, flags=re.DOTALL)
        if match:
            inputs = re.split(r"\s+(?:after|before|once|then|when|while)\s+", match[1], maxsplit=1)[0]
            required.update(re.findall(rf"\b{WORK_ITEM_ID}\b", inputs))
    return required


def check_dependencies(indexes, work_labels, package_prerequisites, failures):
    work = indexes["work item"]
    phases = {phase: phase_order(phase) for phase in indexes["phase"] if re.fullmatch(PHASE_ID, phase)}
    packages = {key: f"{PLAN}:{line} ({key})" for key, line in indexes["work package"].items()}
    work_graph = {}
    for key, row in work.items():
        prerequisites = members(row["depends_on"])
        for dep in sorted(reason_prerequisites(row["reason"]).difference(prerequisites)):
            failures.append(f"{work_labels[key]}: depends_on is missing explicit prerequisite {dep} named in reason")
        work_graph[key] = [dep for dep in prerequisites if dep in work]
    check_cycle(work_graph, work_labels, "work item", failures)
    projected = {}
    for key, prerequisites in work_graph.items():
        phase, package = work[key]["phase"], work[key]["work_package"]
        for dep in prerequisites:
            dep_phase, dep_package = work[dep]["phase"], work[dep]["work_package"]
            if phase in phases and dep_phase in phases and phases[dep_phase] > phases[phase]:
                failures.append(f"{work_labels[key]}: {phase} depends on later phase {dep_phase} ({dep})")
            # Package edges are backed by concrete work endpoints, not by whole package spans.
            if package != dep_package and package in packages and dep_package in packages:
                projected.setdefault((package, dep_package), work_labels[key])

    package_graph = {key: [] for key in packages}
    for key, cell in package_prerequisites.items():
        label = packages[key]
        if cell == "None":
            continue
        if not cell:
            failures.append(f"{label}: Direct prerequisites must list work packages or state None")
            continue
        for dep in (value.strip().strip("*`") for value in cell.split(",")):
            if dep not in packages:
                failures.append(f"{label}: Direct prerequisites references {dep!r}, not defined in work package")
            elif dep in package_graph[key]:
                failures.append(f"{label}: duplicate direct prerequisite {dep}")
            else:
                package_graph[key].append(dep)

    check_cycle(package_graph, packages, "work package", failures)
    declared = {(key, dep): packages[key] for key, deps in package_graph.items() for dep in deps}
    for key, dep in sorted(projected.keys() - declared.keys()):
        failures.append(f"{projected[key, dep]}: work package edge {key} -> {dep} is missing from {PLAN}")
    for key, dep in sorted(declared.keys() - projected.keys()):
        failures.append(f"{declared[key, dep]}: work package edge {key} -> {dep} has no cross-package work dependency")


def run(root: Path) -> list[str]:
    failures = []
    indexes, package_prerequisites = definitions(root, failures)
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
            elif filename == CBOM:
                check_choice(label, row, "row_type", ("asset", "coverage"), failures)
            elif filename == RULES:
                check_rule(label, key, row, failures)
            elif filename == FAMILIES:
                check_choice(label, row, "mode", ("hybrid", "replace", "resize", "none"), failures)
            elif filename == INTERFACES:
                check_interface(label, row, failures)
            elif filename == FOOTPRINT:
                check_choice(label, row, "counted", ("yes", "no"), failures)
            elif filename == SCHEDULE:
                check_schedule_references(label, row, failures)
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
        check_choice(label, row, "charged", ("yes", "no"), failures)
        if footprint := data[FOOTPRINT].get(path):
            if row["component"] != footprint["component"]:
                failures.append(f"{label}: component disagrees with the footprint row")
            if footprint["counted"] != "yes":
                failures.append(f"{label}: path is not counted in the footprint")
        if work_id:
            if not row["phase"].strip():
                failures.append(f"{label}: phase is required when a work item is named")
            if work_id in indexes["work item"]:
                work = indexes["work item"][work_id]
                for field in ("component", "phase"):
                    if row[field] != work[field]:
                        failures.append(f"{label}: {field} disagrees with work item {work_id}")
        else:
            if row["charged"] == "yes":
                failures.append(f"{label}: a charged allocation must reference a work item")
            if row["phase"] or not row["reason"].strip():
                failures.append(f"{label}: allocation without a work item needs a reason and no phase")

    def pairs(filename, field, *, reverse=False, key_field=None):
        result = {}
        for key, row in data[filename].items():
            left = row[key_field] if key_field else key
            for right in members(row[field]):
                result[(right, left) if reverse else (left, right)] = labels[filename][key]
        return result

    compare_pairs(pairs(CBOM, "dependency_ids"), pairs(DEPENDENCIES, "asset_ids", reverse=True),
                  "asset/dependency", failures)
    compare_pairs(pairs(CBOM, "dependency_ids", reverse=True, key_field="family_id"),
                  pairs(DEPENDENCIES, "family_ids"), "dependency/family", failures)
    for filename in (BACKLOG, FOOTPRINT):
        for key, row in data[filename].items():
            declared = set(members(row["family_ids"]))
            joined = {data[CBOM][asset]["family_id"] for asset in members(row["asset_ids"]) if asset in data[CBOM]}
            label = labels[filename][key]
            if missing := joined - declared:
                failures.append(f"{label}: family_ids omits joined asset families: {', '.join(sorted(missing))}")
            if extra := declared - joined:
                failures.append(f"{label}: family_ids has no joined asset for: {', '.join(sorted(extra))}")
    registered = pairs(INTERFACES, "family_ids", reverse=True)
    compare_pairs(pairs(CBOM, "interface_ids", key_field="family_id"), registered, "family/exchange", failures)
    compare_pairs(pairs(LIMITS, "interface_ids", key_field="family_id"), registered,
                  "limit-check family/exchange", failures, subset=True)
    compare_pairs(pairs(TRACE, "test_ids"), pairs(TESTS, "requirement_ids", reverse=True),
                  "requirement/test", failures)
    required_families = {key for key, row in data[FAMILIES].items() if row["mode"] != "none"}
    # The owner ID encodes future state independently of the editable state cell.
    required_rules = {key for key in data[RULES] if key.startswith("BR-F-")}
    for filename, field, required in ((FAMILIES, "family_ids", required_families),
                                      (RULES, "rule_ids", required_rules)):
        traced = {target for _, target in pairs(TRACE, field)}
        for key in sorted(required - traced):
            failures.append(f"{labels[filename][key]}: not covered by a requirement in {TRACE}")
    check_dependencies(indexes, labels[BACKLOG], package_prerequisites, failures)
    return failures
