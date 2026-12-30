"""Verify all required baseline assets have the applicable backlog disposition."""

import re
from pathlib import Path

from checks._inventory import CBOM, asset_rows, csv_rows, members

TITLE = "Backlog coverage"
BACKLOG = "data/5-backlog.csv"
QUANTUM_VULNERABLE = {"Q-VULN-KX", "Q-VULN-SIG"}
EXCEPTION_FIELDS = ("reason", "control", "control_limit", "approver_role", "review_condition")

# The title identifies the candidate role, not proof that the item owns it.
# Qualification and component-wide WP-10 reconciliation are not asset dispositions.
MIGRATION_ACTIONS = {
    "Activate qualified realm token signing and issue",
    "Enable hybrid policy",
    "Enable ML-DSA-65 for outbound OAuth private-key client assertions",
    "Enforce server-owned WebAuthn enrollment policy for controlled qualification",
    "Migrate",
    "Migrate OID4VP verifier request signing",
    "Resize",
    "Resize and qualify positive HMAC test fixtures",
    "Retire weak choices",
    "Retire weak defaults",
    "Retire weak defaults and offers",
}
RESOLUTION_ACTIONS = {
    "Resolve OID4VP verifier request signing",
    "Resolve opaque key and certificate metadata",
    "Resolve operation",
    "Resolve parameters",
    "Resolve random source",
}

# Match affirmative instructions, not mentions of an action in evidence or citations.
MIGRATION_DETAIL = re.compile(
    r"^(?:(?:activate|add|adopt|change|enable|enforce|generate|migrate|move|offer|register|"
    r"remove|replace|resize|retire|update)\s+"
    r"(?!(?:(?:a|an|the|existing|current)\s+)*(?:documentation|evidence|notes?|reports?|results?)\b)\w"
    r"|apply (?:the family target[^:]*:\s*\w|the .+\b(?:policy|target)\b|[a-z][a-z0-9-]*-\d+\b)"
    r"|issue [a-z][a-z0-9-]*-\d+\b|publish (?:only )?(?:public |verification )*keys\b"
    r"|restrict accepted .+\b(?:algorithms|signatures)\b|sign request objects through\b)"
)
RESOLUTION_DETAIL = re.compile(
    r"^(?:confirm|determine|establish|identify|inspect|obtain|record|resolve|trace)\s+"
    r"(?:.*\b(?:actual|effective|owner-provided|server-supplied)\b.*"
    r"\b(?:algorithm|integrity|length|operation|parameters?|protocol|provider|selection|size|source|suites?)\b"
    r"|the fixture input size\b)"
)
EVIDENCE_ONLY_DETAIL = re.compile(
    r"^(?:(?:this (?:work item |work |item )?is|the work item is)\s+)?"
    r"(?:evidence(?: collection)?|documentation|reporting|validation|verification)[ -]only\b"
    r"|^(?:collect|record|report) (?:the )?(?:existing )?(?:evidence|results?) only\b"
)
DENIED_ROLES = re.compile(
    r"\bno ((?:migration|resolution)(?: (?:or|and) (?:migration|resolution))?) "
    r"(?:(?:is|will be) )?(?:planned|performed|owned)\b"
)


def has_owned_action(row: dict[str, str], role: str, action: re.Pattern[str]) -> bool:
    """Require an instruction and reject an explicit denial even if the other field has an action."""
    owned = False
    for field in ("reason", "control"):
        text = re.sub(r"\[[^\]]*\]", " ", row[field]).casefold()
        text = " ".join(text.split())
        for clause in re.split(r"(?<=[.!?])\s+", text):
            detail = re.sub(r"^proposed(?: edit[^:]*)?:\s*", "", clause)
            # Path-local validation and compatibility notes do not set the item's role.
            if re.match(r"^(?:compatibility|(?:validation|verification)[ -]only), no path edit\b", detail):
                continue
            denied = any(role in roles.split() for roles in DENIED_ROLES.findall(detail))
            if denied or EVIDENCE_ONLY_DETAIL.match(detail):
                return False
            instruction = re.sub(r"^(?:after|before|for|in|on|under)\b[^,]*,\s*", "", detail)
            if action.match(instruction):
                owned = True
    return owned


def run(root: Path) -> list[str]:
    assets = asset_rows(root, "asset_id", "class", "scope_tag", "accountable_component", "family_id")
    by_id = {asset["asset_id"]: asset for _, asset in assets}
    migration = set()
    resolution = set()
    exceptions = set()
    failures = []
    for line, row in csv_rows(
        root, BACKLOG, "row_type", "id", "title", "component", "asset_ids", "family_ids", *EXCEPTION_FIELDS,
    ):
        asset_ids = set(members(row["asset_ids"])) - {""}
        if row["row_type"] == "exception":
            missing = [field for field in EXCEPTION_FIELDS if not row[field].strip()]
            if not asset_ids:
                missing.insert(0, "asset_ids")
            if missing:
                failures.append(f"{BACKLOG}:{line} ({row['id']}): incomplete exception; missing {', '.join(missing)}")
                continue
            disposition = exceptions
        elif row["row_type"] == "work item":
            action = row["title"].partition(":")[0].strip()
            if action in MIGRATION_ACTIONS and has_owned_action(row, "migration", MIGRATION_DETAIL):
                disposition = migration
            elif action in RESOLUTION_ACTIONS and has_owned_action(row, "resolution", RESOLUTION_DETAIL):
                disposition = resolution
            else:
                continue
        else:
            continue

        # Other work can reference assets for evidence, but credit is specific to the asset owner and family.
        component = row["component"]
        families = set(members(row["family_ids"])) - {""}
        for asset_id in asset_ids:
            asset = by_id.get(asset_id)
            if (asset is not None and component and component == asset["accountable_component"]
                    and asset["family_id"] in families):
                disposition.add(asset_id)

    covered = migration | exceptions
    for line, row in assets:
        asset_id, classification, scope = row["asset_id"], row["class"], row["scope_tag"]
        label = f"{CBOM}:{line} ({asset_id}): {scope} {classification}"
        if scope == "PROD" and classification == "UNKNOWN" and asset_id not in resolution:
            failures.append(f"{label} has no applicable parameter-resolution work item in {BACKLOG}")
        requires_migration = classification in QUANTUM_VULNERABLE or (
            scope == "PROD" and classification == "CLASSICAL-WEAK"
        )
        if requires_migration and asset_id not in covered:
            failures.append(f"{label} has no applicable migration work item or complete exception in {BACKLOG}")
    return failures
