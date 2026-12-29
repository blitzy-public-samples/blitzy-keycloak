"""Check that each counted file contributes exactly one sizing unit."""

import csv
import re
from collections import Counter, defaultdict
from pathlib import Path

TITLE = "Footprint allocation"
FOOTPRINT = "data/3-change-footprint.csv"
BACKLOG = "data/5-backlog.csv"
ALLOCATION = "data/5-footprint-allocation.csv"
SIZING = "data/5-sizing.csv"
COMPONENTS = {
    "Quarkus runtime": "RUN",
    "Realm IAM services": "IAM",
    "Persistence and cluster coordination": "PER",
    "External identity adapters": "IDA",
    "Admin and Account Consoles": "CON",
    "Kubernetes Operator": "OPR",
}


def rows(root, name, required):
    with (root / name).open(encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream, strict=True)
        if missing := set(required.split()) - set(reader.fieldnames or ()):
            raise ValueError(f"{name}:1: missing columns {', '.join(sorted(missing))}")
        for row in reader:
            if None in row or None in row.values():
                raise ValueError(f"{name}:{reader.line_num}: wrong number of CSV cells")
            yield reader.line_num, row


def rank(item):
    phase = re.fullmatch(r"PH-([1-6])(?:\.(\d+))?", item["phase"])
    if not phase or (phase[1] == "4") != (phase[2] is not None):
        raise ValueError("invalid run phase")
    band = 4 if item["priority_band"] == "UNKNOWN" else int(item["priority_band"])
    if band not in (1, 2, 3, 4) or (band == 4 and item["priority_band"] != "UNKNOWN"):
        raise ValueError("invalid priority band")
    score = int(item["risk_score_sum"])
    if score < 0:
        raise ValueError("negative risk score sum")
    return int(phase[1]), int(phase[2] or 0), band, -score, item["id"]


def run(root: Path) -> list[str]:
    errors = []
    try:
        _check(root, errors)
    except (OSError, UnicodeError, csv.Error, ValueError) as exc:
        errors.append(str(exc))
    return errors


def _check(root, errors):
    footprint = {}
    for number, row in rows(root, FOOTPRINT, "path counted component"):
        if row["counted"] not in {"yes", "no"}:
            errors.append(f"{FOOTPRINT}:{number}: invalid counted flag")
        if row["counted"] == "yes":
            path = row["path"]
            if not path or path in footprint:
                errors.append(f"{FOOTPRINT}:{number}: empty or duplicate counted path {path!r}")
            footprint[path] = number, row["component"]

    backlog = {}
    for number, row in rows(root, BACKLOG, "id row_type phase priority_band risk_score_sum component"):
        if row["row_type"] != "work item":
            continue
        try:
            order = rank(row)
        except ValueError as exc:
            errors.append(f"{BACKLOG}:{number}: {row['id']}: {exc}")
            continue
        if not row["id"] or row["id"] in backlog:
            errors.append(f"{BACKLOG}:{number}: empty or duplicate work item ID {row['id']!r}")
        backlog[row["id"]] = row, order

    grouped = defaultdict(list)
    pairs = set()
    for number, row in rows(root, ALLOCATION, "path work_item_id phase charged component reason"):
        path, item_id = row["path"], row["work_item_id"]
        location = f"{ALLOCATION}:{number}: {path}"
        if path not in footprint:
            errors.append(f"{location}: path is not in the counted footprint")
            continue
        if (path, item_id) in pairs:
            errors.append(f"{location}: duplicate path/work-item pair {item_id!r}")
        pairs.add((path, item_id))
        grouped[path].append((number, row))
        if row["component"] != footprint[path][1]:
            errors.append(f"{location}: component differs from the footprint")
        if row["charged"] not in {"yes", "no"}:
            errors.append(f"{location}: invalid charged flag")
        if not item_id:
            if row["charged"] != "no" or row["phase"] or not row["reason"].strip():
                errors.append(f"{location}: path without a work item must be uncharged with no phase and a reason")
        elif item_id not in backlog:
            errors.append(f"{location}: {item_id} is not a work item with a valid rank")
        else:
            item, _ = backlog[item_id]
            if (row["phase"], row["component"]) != (item["phase"], item["component"]):
                errors.append(f"{location}: phase or component differs from {item_id} in the backlog")

    accounted = Counter()
    for path, (footprint_line, component) in footprint.items():
        entries = grouped[path]
        if not entries:
            errors.append(f"{FOOTPRINT}:{footprint_line}: {path} has no allocation row")
            continue
        location = f"{ALLOCATION}:{entries[0][0]}: {path}"
        charged = [row["work_item_id"] for _, row in entries if row["charged"] == "yes"]
        work_ids = [row["work_item_id"] for _, row in entries if row["work_item_id"]]
        if not work_ids:
            if len(entries) == 1 and entries[0][1]["charged"] == "no":
                accounted[component] += 1
            else:
                errors.append(f"{location}: expected one uncharged row for a path without a work item")
            continue
        if len(work_ids) != len(entries):
            errors.append(f"{location}: mixes work items with a no-work-item row")
        if len(charged) != 1:
            errors.append(f"{location}: charged {len(charged)} times; expected exactly once")
        else:
            accounted[component] += 1
        if all(item_id in backlog for item_id in work_ids):
            expected = min(work_ids, key=lambda item_id: backlog[item_id][1])
            if charged != [expected]:
                errors.append(f"{location}: expected charge on earliest, highest-ranked item {expected}")

    sizes = {}
    for number, row in rows(root, SIZING, "component affected_files"):
        name = row["component"]
        component = COMPONENTS.get(name)
        if not component or component in sizes:
            errors.append(f"{SIZING}:{number}: unknown or duplicate component {name!r}")
            continue
        if not row["affected_files"].isdecimal():
            errors.append(f"{SIZING}:{number}: affected_files must be a nonnegative integer")
            continue
        sizes[component] = int(row["affected_files"])
        if accounted[component] != sizes[component]:
            errors.append(f"{SIZING}:{number}: {name}: {accounted[component]} accounted paths, expected {sizes[component]}")
    for component in sorted(set(COMPONENTS.values()) - sizes.keys()):
        errors.append(f"{SIZING}: component {component} has no sizing row")
    if accounted.total() != sum(sizes.values()):
        errors.append(f"{SIZING}: total {accounted.total()} accounted paths, expected {sum(sizes.values())}")
