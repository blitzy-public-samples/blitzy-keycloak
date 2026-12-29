"""Reconcile coverage sentinels and the owner/search-group matrix with the inventory."""

import re
from collections import Counter
from itertools import product
from pathlib import Path

from checks._inventory import CBOM, OWNERS, csv_rows

TITLE = "Coverage rows"
COVERAGE = "data/2-coverage.csv"
GROUPS = (
    "Java crypto calls", "Keycloak wrappers", "Provider registration", "Policy and overrides",
    "Algorithm identifiers", "TLS and trust configuration", "Stored values", "Key material",
    "Browser and Node", "Kubernetes and containers", "Dependencies", "Build and release", "Opaque inputs",
)
EMPTY_FIELDS = ("class", "scope_tag", "scope_basis", "data_longevity", "exposure", "score_basis",
                "risk_score", "risk_band")
DISPOSITIONS = ("Canonical credit events", "Evidence for a canonical asset", "Reference only")
SUPPLEMENT = re.compile(r"(?:^|; )Canonical asset evidence: (CB-[A-Z]{3}-[0-9]{4,}) \[([^\[\]]+)\]")


def run(root: Path) -> list[str]:
    failures = []
    assets = {}
    inventory = Counter()
    sentinels = {}
    for line, row in csv_rows(root, CBOM, "row_type", "asset_id", "component", "path", "basis", *EMPTY_FIELDS):
        owner = row["component"]
        if row["row_type"] == "asset":
            assets[row["asset_id"]] = row
            inventory[owner] += 1
        elif row["row_type"] == "coverage":
            label = f"{CBOM}:{line} (coverage for {owner})"
            if owner not in OWNERS:
                failures.append(f"{label}: unknown owner")
            if owner in sentinels:
                failures.append(f"{label}: duplicate coverage row (first at line {sentinels[owner][0]})")
            sentinels.setdefault(owner, (line, row["basis"]))
            if bad_fields := [field for field in EMPTY_FIELDS if row[field]]:
                failures.append(f"{label}: coverage values must be empty in {', '.join(bad_fields)}")
    for owner in sorted(OWNERS):
        if not inventory[owner] and owner not in sentinels:
            failures.append(f"{CBOM}:1: missing coverage row for {owner}, which has no assets")
        elif inventory[owner] and owner in sentinels:
            failures.append(f"{CBOM}:{sentinels[owner][0]}: {owner} has assets and cannot have a coverage row")

    expected_cells = set(product(OWNERS, GROUPS))
    seen_cells = set()
    credits_by_owner = Counter()
    supplements_seen = set()
    for line, row in csv_rows(root, COVERAGE, "unit", "search_group", "hits_reviewed", "assets_recorded",
                              "hits_set_aside", "reason"):
        owner, group = cell = row["unit"], row["search_group"]
        label = f"{COVERAGE}:{line} ({owner} / {group})"
        if cell not in expected_cells:
            failures.append(f"{label}: unknown owner or search group")
        if cell in seen_cells:
            failures.append(f"{label}: duplicate coverage cell")
        seen_cells.add(cell)
        counts = [row[key] for key in ("hits_reviewed", "assets_recorded", "hits_set_aside")]
        if not all(re.fullmatch(r"[0-9]+", count) for count in counts):
            failures.append(f"{label}: reviewed, recorded and set-aside counts must be nonnegative integers")
            continue
        reviewed, recorded, aside = map(int, counts)
        reason = row["reason"]
        if not reason.strip():
            failures.append(f"{label}: missing evidence or reason")
        if owner in sentinels:
            sentinel_line, basis = sentinels[owner]
            prefix = "no cryptographic assets measured"
            if not basis.lower().startswith(prefix) or not re.search(
                rf"{re.escape(group)}[^0-9;\n]*\b{reviewed}\b", basis[len(prefix):], re.IGNORECASE,
            ):
                failures.append(f"{CBOM}:{sentinel_line}: coverage basis must state {group} and its {reviewed} hits")
        totals = []
        for disposition in DISPOSITIONS:
            match = re.search(rf"(?:^|; ){re.escape(disposition)}: ([0-9]+)\b", reason)
            totals.append(int(match[1]) if match else 0)
        credit_events, supporting_events, references = totals
        supplements = SUPPLEMENT.findall(reason)
        for asset_id, location in supplements:
            asset = assets.get(asset_id)
            if (asset is None or asset["component"] != owner
                    or not location.startswith(asset["path"] + ":")):
                failures.append(f"{label}: supplemental credit {asset_id} does not resolve to an asset at {location}")
            if asset_id in supplements_seen:
                failures.append(f"{label}: duplicate supplemental credit for {asset_id}")
            supplements_seen.add(asset_id)
        credit_events += len(supplements)
        # A reviewed event can credit several canonical tuples, so asset credits are not event counts.
        if reviewed != credit_events + supporting_events + references or aside != supporting_events + references:
            failures.append(f"{label}: hit counts do not reconcile to the recorded dispositions")
        if recorded < credit_events or bool(recorded) != bool(credit_events):
            failures.append(f"{label}: assets_recorded does not reconcile to credit events")
        credits_by_owner[owner] += recorded
    for owner, group in sorted(expected_cells - seen_cells):
        failures.append(f"{COVERAGE}:1: missing coverage cell for {owner} / {group}")
    for owner in sorted(OWNERS):
        if credits_by_owner[owner] != inventory[owner]:
            failures.append(f"{COVERAGE}:1 ({owner}): credits sum to {credits_by_owner[owner]}, "
                            f"but {CBOM} has {inventory[owner]} asset rows for this owner")
    return failures
