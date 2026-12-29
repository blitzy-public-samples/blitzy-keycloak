"""Verify all required baseline assets have the applicable backlog disposition."""

from pathlib import Path

from checks._inventory import CBOM, asset_rows, csv_rows, members

TITLE = "Backlog coverage"
BACKLOG = "data/5-backlog.csv"
QUANTUM_VULNERABLE = {"Q-VULN-KX", "Q-VULN-SIG"}


def run(root: Path) -> list[str]:
    work_items = set()
    exceptions = set()
    for _, row in csv_rows(root, BACKLOG, "row_type", "asset_ids"):
        if row["row_type"] == "work item":
            work_items.update(members(row["asset_ids"]))
        elif row["row_type"] == "exception":
            exceptions.update(members(row["asset_ids"]))
    covered = work_items | exceptions
    failures = []
    for line, row in asset_rows(root, "asset_id", "class", "scope_tag"):
        asset_id, classification, scope = row["asset_id"], row["class"], row["scope_tag"]
        label = f"{CBOM}:{line} ({asset_id}): {scope} {classification}"
        if scope == "PROD" and classification == "UNKNOWN" and asset_id not in work_items:
            failures.append(f"{label} has no work item in {BACKLOG}")
        elif asset_id not in covered and (classification in QUANTUM_VULNERABLE
                                          or (scope == "PROD" and classification == "CLASSICAL-WEAK")):
            failures.append(f"{label} has no work item or exception in {BACKLOG}")
    return failures
