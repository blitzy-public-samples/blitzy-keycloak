"""Check reported allocation touches, charges and sizing against their owners.

Footprint and backlog ownership establish compatible touches, not every actual
edit. The frozen allocation check in checks/write_set.py guards completeness.
"""

import csv
import re
from collections import Counter, defaultdict
from pathlib import Path

from checks._inventory import members

TITLE = "Footprint allocation"
FOOTPRINT = "data/3-change-footprint.csv"
BACKLOG = "data/5-backlog.csv"
ALLOCATION = "data/5-footprint-allocation.csv"
SIZING = "data/5-sizing.csv"
EXCEPTION_ID = re.compile(r"(?<![\w-])EXC-[0-9]{2,}(?![\w-])")
EXCEPTION_REASON = re.compile(
    r"(?:^|[.;] )(?:(?:proposed|no edit): )?(?:exception[- ]only|"
    r"(?:(?:(?:(?:this|the) )?path(?: is)?|(?:(?:its|the|all) )?(?:footprint )?families(?: are)?) )?"
    r"(?:only )?(?:kept|retained|covered) (?:only )?(?:under|by) "
    r"(?:(?:an?|the) )?(?:(?:recorded|documented) )?(?:exceptions?|EXC-[0-9]{2,}))\b",
    re.IGNORECASE,
)
EDIT_DIRECTIVE = re.compile(
    r"proposed edit\b|"
    r"(?:add|change|create|delete|edit|implement|modify|patch|pin|remove|replace|rewrite|update)\s+"
    r"(?!(?:(?:an?|the|only)\s+)*(?:no|nothing|cbom|evidence|inventory|records?|results?)\b)\S"
    r"|stage\s+(?:(?:an?|the|new|separate|proposed|temporary|candidate)\s+)*"
    r"(?:edits?|patch(?:es)?|(?:code|fixture|source|test) (?:updates?|changes?))\b"
)
EDIT_TITLE = re.compile(r"(?:enable|enforce|migrate|resize|retire)\b", re.IGNORECASE)
NO_EDIT_SCOPE = re.compile(
    r"\b(?:no (?:file|fixture|path|source) (?:edits?|changes?)|(?:evidence|validation|verification) only|"
    r"(?:file|fixture|path|source) (?:remains?|stays?) unchanged)\b",
    re.IGNORECASE,
)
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


def proposes_file_edit(item):
    """Screen exception-only rows for planned edits, not verification or investigation alone."""
    evidence = "\n".join(re.sub(r"\[[^]]*\]", "", item[field]) for field in ("reason", "control"))
    clauses = re.split(r"[.;!?]\s+|\n|,?\s+but\s+", evidence, flags=re.IGNORECASE)
    # An explicit edit also counts when it prepares a test or qualification candidate.
    for clause in clauses:
        clause = " ".join(clause.lower().split()).removeprefix("proposed:").lstrip()
        if clause.startswith(("do not ", "never ")):
            continue
        actions = re.split(r",?\s+(?:and(?: then)?|then)\s+|,\s*", clause)
        if any(EDIT_DIRECTIVE.match(action) for action in actions):
            return True
    if NO_EDIT_SCOPE.search(" ".join(evidence.split())):
        return False
    return EDIT_TITLE.match(item["title"].lstrip()) is not None


def exception_reason_error(reason, families, exceptions):
    """Require an explicit exception-only reason backed by all affected families."""
    if not families:
        return "no footprint families to justify an exception-only allocation"
    if missing := families.difference(*exceptions.values()):
        return f"no backlog exception for footprint families {', '.join(sorted(missing))}"
    if not EXCEPTION_REASON.search(" ".join(reason.split())):
        return "reason must state exception-only retention (for example, 'Kept under exception EXC-01')"
    if cited := set(EXCEPTION_ID.findall(reason.upper())):
        unrelated = {item_id for item_id in cited if not families & exceptions.get(item_id, set())}
        if unrelated:
            return f"reason cites unrelated backlog exceptions: {', '.join(sorted(unrelated))}"
        if missing := families.difference(*(exceptions[item_id] for item_id in cited)):
            return f"cited exceptions do not cover footprint families {', '.join(sorted(missing))}"
    return None


def run(root: Path) -> list[str]:
    errors = []
    try:
        _check(root, errors)
    except (OSError, UnicodeError, csv.Error, ValueError) as exc:
        errors.append(str(exc))
    return errors


def _check(root, errors):
    footprint = {}
    for number, row in rows(root, FOOTPRINT, "path counted component family_ids"):
        if row["counted"] not in {"yes", "no"}:
            errors.append(f"{FOOTPRINT}:{number}: invalid counted flag")
        if row["counted"] == "yes":
            path = row["path"]
            if not path or path in footprint:
                errors.append(f"{FOOTPRINT}:{number}: empty or duplicate counted path {path!r}")
            footprint[path] = number, row["component"], set(members(row["family_ids"])) - {""}

    backlog = {}
    edit_families = defaultdict(set)
    exceptions = defaultdict(dict)
    required = "id row_type phase priority_band risk_score_sum component family_ids title reason control"
    for number, row in rows(root, BACKLOG, required):
        component, item_id = row["component"], row["id"]
        families = set(members(row["family_ids"])) - {""}
        if row["row_type"] == "exception" and EXCEPTION_ID.fullmatch(item_id) and row["reason"].strip():
            exceptions[component][item_id] = families
        if row["row_type"] != "work item":
            continue
        if proposes_file_edit(row):
            edit_families[component].update(families)
        try:
            order = rank(row)
        except ValueError as exc:
            errors.append(f"{BACKLOG}:{number}: {item_id}: {exc}")
            continue
        if not item_id or item_id in backlog:
            errors.append(f"{BACKLOG}:{number}: empty or duplicate work item ID {item_id!r}")
        backlog[item_id] = row, order, families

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
        _, component, families = footprint[path]
        if row["component"] != component:
            errors.append(f"{location}: component differs from the footprint")
        if row["charged"] not in {"yes", "no"}:
            errors.append(f"{location}: invalid charged flag")
        if not item_id:
            continue
        if item_id not in backlog:
            errors.append(f"{location}: {item_id} is not a work item with a valid rank")
        else:
            item, _, item_families = backlog[item_id]
            if row["phase"] != item["phase"]:
                errors.append(f"{location}: phase differs from {item_id} in the backlog")
            if item["component"] != component:
                errors.append(f"{location}: {item_id} in the backlog belongs to a different component than the footprint")
            if not families & item_families:
                errors.append(f"{location}: {item_id} shares no family with the footprint")

    accounted = Counter()
    for path, (footprint_line, component, families) in footprint.items():
        entries = grouped[path]
        if not entries:
            errors.append(f"{FOOTPRINT}:{footprint_line}: {path} has no allocation row")
            continue
        location = f"{ALLOCATION}:{entries[0][0]}: {path}"
        charged = [row["work_item_id"] for _, row in entries if row["charged"] == "yes"]
        work_ids = [row["work_item_id"] for _, row in entries if row["work_item_id"]]
        if not work_ids:
            row = entries[0][1]
            if len(entries) != 1 or row["charged"] != "no" or row["phase"]:
                errors.append(f"{location}: expected one uncharged row with no phase for a path without a work item")
            elif applicable := families & edit_families[component]:
                errors.append(f"{location}: file-edit work items apply to footprint families {', '.join(sorted(applicable))}")
            elif error := exception_reason_error(row["reason"], families, exceptions[component]):
                errors.append(f"{location}: {error}")
            else:
                accounted[component] += 1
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
