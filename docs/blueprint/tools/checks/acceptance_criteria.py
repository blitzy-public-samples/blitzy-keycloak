"""Validate the acceptance matrix in Document 4 (AAP §0.5.5.9)."""

import re
from collections import defaultdict
from pathlib import Path
from typing import NamedTuple

from checks._inventory import csv_rows

TITLE = "Acceptance criteria"
DOCUMENT = "4-requirements-and-acceptance.md"
TEST_ROSTER = "data/4-tests.csv"
HEADING = "Acceptance criteria you sign off on"
COLUMNS = ("ID", "Population", "Threshold", "Closing evidence")
LINK = re.compile(r"\[([^\[\]]+)\]\(([^()\s]+)\)")
CODE = re.compile(r"`([^`]+)`")
LINK_LABELS = {
    "data/3-external-interfaces.csv": "interface register",
    "data/3-limit-checks.csv": "limit-check register",
    "3-target-design.md#external-interfaces": "external interfaces",
    "#complete-message-checks": "complete-message checks",
    "2-business-rules-and-security.md#current-state-business-rules": "current-state business rules",
    "2-business-rules-and-security.md#inventory-and-risk": "inventory and risk",
    "#verification-boundaries-and-controls": "verification boundaries and controls",
}

ZERO = r"(?:zero|0)"
ONE = r"(?:at least )?(?:one|1)"
EXCEPTION = r"an (?:approved,? active|active,? approved) recorded exception"
VULNERABLE = r"Q-VULN-KX (?:and|or) Q-VULN-SIG assets"
ZERO_UNEXCEPTED = rf"(?:Require )?{ZERO} (?:final )?assets without {EXCEPTION}"
INVENTORY = r"T-48 release census, search coverage and baseline-to-final reconciliation"
TEST = r"T-[0-9]{2}"
TEST_RANGE = rf"{TEST}(?: through {TEST})?"
TESTS = rf"{TEST_RANGE}(?:, {TEST_RANGE})*(?:,? and {TEST_RANGE})?"
# T-55 has a separate per-grant clause; it does not replace the complete-message test list.
LIMIT_TEST_IDS = {f"T-{number:02d}" for number in (30, *range(33, 43), *range(44, 47), 51, 53, 54)}
LIMIT = r"LC-\d{3}"
EXCHANGE = r"EXT-\d{2,3}"
DESIGN = r"DE-\d{2}"
ROLLBACK_POPULATION = (
    rf"Every (?:DE|design element) that changes a wire format or (?:a )?stored key; "
    rf"T-32 names (?P<count>[0-9]{{1,2}}|ten) cases, (?P<first>{DESIGN}) through (?P<last>{DESIGN})"
)
PARITY_PAIR = r"\(PM-\d{2,3} and PM-\d{2,3}\)"
# Descriptions of parity variants may change; their separately observed outcomes are required.
VARIANT = r"(?:(?!(?:no|not|never|except|unless|without|optional|skipped)\b)[a-z-]+ ){1,12}"
CBOM_ROWS = "[data/2-cbom.csv:row_type, asset_id, locator_type, locator]"
CBOM_CLASSES = "[data/2-cbom.csv:scope_basis, value_status, basis, class]"
CBOM_LEVELS = "[data/2-cbom.csv:role, agility_level, class]"
BACKLOG_ITEMS = "[data/5-backlog.csv:row_type, id, asset_ids]"


class Contract(NamedTuple):
    population: str
    threshold: str
    evidence: str


CONTRACTS = {
    "AC-01": Contract(
        population=rf"Reconciled final PROD {VULNERABLE}",
        threshold=ZERO_UNEXCEPTED,
        evidence=rf"{INVENTORY}, with migration or removal evidence and active exception IDs",
    ),
    "AC-02": Contract(
        population=rf"Reconciled final TEST, TOOLING,? and VENDORED {VULNERABLE}",
        threshold=ZERO_UNEXCEPTED,
        evidence=rf"{INVENTORY}, with fixture, tooling and vendor dispositions or active exception IDs",
    ),
    "AC-03": Contract(
        population=r"Reconciled final PROD CLASSICAL-WEAK (?:and|or) UNKNOWN assets, "
        r"plus every baseline or newly discovered PROD UNKNOWN for work-item coverage",
        threshold=rf"{ZERO_UNEXCEPTED} and a resolution work item for every PROD UNKNOWN "
        r"regardless of exception status",
        evidence=rf"{INVENTORY}, with evidence by asset ID of weak-use retirement or unknown-value disposition, "
        r"and separate resolution work-item and exception IDs",
    ),
    "AC-04": Contract(
        population=r"Every distinct counterparty_key on a counted row of (?:the )?(?-i:data/3-external-interfaces\.csv)"
        r"(?:, using the measured population in (?-i:3-target-design\.md#external-interfaces) "
        r"rather than a count of deployed partners)?",
        threshold=rf"{ONE} recorded pass per (?:counterparty )?key covering every applicable registered exchange; "
        rf"{ZERO} missing passes",
        evidence=r"T-55 ledger keyed by exchange and counterparty, with direction, capability and "
        r"(?:actual|observed) outcome per applicable test; excepted exchanges are (?:reported as )?not passed",
    ),
    "AC-05": Contract(
        population=r"Every row (?:in|of) (?:the )?(?-i:data/3-limit-checks\.csv)"
        r"(?:, reconciled to every applicable FAM-04 exchange and receiving consumer combination "
        r"and every applicable FAM-08 signed SOAP artifact exchange, leg and enforcing consumer, "
        rf"and each FAM-09, FAM-10 and FAM-29 encrypted SOAP response boundary on {EXCHANGE} and {EXCHANGE})?",
        threshold=rf"Every check (?:has the result )?fits; {ZERO} failed, {ZERO} unknown "
        rf"and {ZERO} omitted applicable carriers, SOAP legs or consumers",
        evidence=r"Record the complete encoded size, effective consumer limit with its source and unit, "
        rf"observed boundary outcome and separate end-to-end result per check ID using (?P<limit_tests>{TESTS})"
        r", including the independent T-34 and T-37 cases in #complete-message-checks"
        r"; for T-55, record evidence by grant and applicable boundary "
        rf"for the private-key assertion field \({LIMIT}\), "
        r"the full private-key POST body at the upstream token endpoint and each HTTP-inspecting intermediary "
        rf"\({EXCHANGE}: {LIMIT} and {LIMIT}; {EXCHANGE}: {LIMIT} and {LIMIT}\), "
        rf"and the separate client_secret_jwt field \({LIMIT}\) and full form \({LIMIT}\), "
        r"without copying sensitive values (?-i:\[data/4-tests\.csv:T-55\])",
    ),
    "AC-06": Contract(
        population=r"Every targeted component in (?-i:data/3-gap-analysis\.csv) and all final PROD assets "
        r"with role use, default or permitted, grouped by accountable component",
        threshold=rf"Each reached score (?:meets or exceeds|equals or exceeds) its target with {ZERO} "
        r"unexcepted PROD selection points at an unknown level"
        r"(?: and, for level 5, the per-point evidence below)?",
        evidence=r"T-48 ledger with the earned score and target, selection and level evidence by asset ID, "
        r"excluded asset and active exception IDs, and passing hybrid negotiation and rotation evidence keyed to each "
        r"remaining applicable hybrid point",
    ),
    "AC-07": Contract(
        population=r"Every final PROD selection point, including (?:single-choice|fixed) algorithms",
        threshold=rf"(?:Require )?{ZERO} selection points at agility level 1 without {EXCEPTION}",
        evidence=r"T-48 independent selection-level check by asset ID, with setting evidence "
        r"or a matching active exception ID",
    ),
    "AC-08": Contract(
        population=r"Every accountable component and family pair with (?:at least two|more than one) authorized "
        r"algorithms or TLS groups at the same final PROD selection point and effective policy scope",
        threshold=rf"(?:Require )?{ONE} settings-only (?:test )?pass per eligible pair, "
        rf"with {ZERO} unmapped applicable approvals and {ZERO} unsupported exclusions",
        evidence=r"T-02 reconciliation of independently derived pairs and policy approvals, with asset IDs, "
        r"supported exclusions and both arms observed on the same built artifact for every applicable variant"
        r"(?: (?-i:\[data/4-tests\.csv:T-02\]))?",
    ),
    "AC-09": Contract(
        population=r"(?:All rows|Every row) (?:in|of) (?-i:data/4-parity\.csv)",
        threshold=rf"{ZERO} (?:unlisted|unintended) differences, with every preserved behavior "
        r"and each declared intended difference verified",
        evidence=r"Use T-47 and each row's joined tests to record the input, enforced boundary "
        r"and observed outcome by PM ID"
        rf"(?:, verifying the {VARIANT}separately from the {VARIANT}{PARITY_PAIR}"
        rf"(?:, and each {VARIANT}separately from {VARIANT}{PARITY_PAIR})?)?",
    ),
    "AC-10": Contract(
        population=ROLLBACK_POPULATION,
        threshold=rf"{ONE} passed rollback test per affected (?:DE|design element); "
        rf"{ZERO} affected (?:DEs|design elements) without a pass",
        evidence=r"Record the T-32 checkpoint, retained artifact or key and observed recovery per (?:DE|design element)"
        r"(?:; after a schema change verify the paired restore order in BR-C-041 in "
        r"2-business-rules-and-security\.md#current-state-business-rules"
        r"(?:, and, where keys are retained, record key-policy and JWKS verification separately under "
        r"#verification-boundaries-and-controls)?)?"
        r" (?-i:\[data/4-tests\.csv:T-32\])"
        r"(?: \[docs/documentation/upgrading/topics/prep_migration\.adoc:L\d+-L\d+\])?",
    ),
}


def prose(value: str) -> str:
    """Normalize established references without discarding unrelated link text."""
    def owner_link(match: re.Match[str]) -> str:
        label, target = match.groups()
        if label == target or label.casefold() == LINK_LABELS.get(target):
            return target
        return match[0]

    return " ".join(LINK.sub(owner_link, CODE.sub(r"\1", value)).split())


def cells(line: str) -> tuple[str, ...]:
    value = line.rstrip()
    if not re.match(r" {0,3}\|", value) or not value.endswith("|"):
        return ()
    return tuple(cell.strip() for cell in re.split(r"(?<!\\)\|", value.lstrip()[1:-1]))


def visible_lines(text: str) -> list[str]:
    """Do not treat examples in fenced code blocks as sign-off prose or rows."""
    lines = []
    fence = ""
    for line in text.splitlines():
        if fence:
            if re.fullmatch(rf" {{0,3}}{fence[0]}{{{len(fence)},}}[ \t]*", line):
                fence = ""
            lines.append("")
        elif match := re.match(r" {0,3}(`{3,}|~{3,})", line):
            fence = match[1]
            lines.append("")
        else:
            lines.append(line)
    return lines


def population_sources(before: list[str], after: list[str]) -> list[str]:
    """Require the sign-off actions that use owners not named in the matrix cells."""
    errors = []
    release = next((i for i, line in enumerate(before)
                    if line.startswith("**Release inventory for AC-01 through AC-03:**")), len(before))
    inventory = [prose(line) for line in before[release:]]
    after = [prose(line) for line in after]

    def contains(lines: list[str], clause: str) -> bool:
        return any(re.fullmatch(clause, line, re.IGNORECASE) for line in lines)

    cbom = (
        (
            r"Use the counting unit in (?-i:2-business-rules-and-security\.md#inventory-and-risk) to verify "
            r"each asset has its own source locator and only asset rows enter the sign-off counts "
            rf"(?-i:{re.escape(CBOM_ROWS)})\."
        ),
        (
            r"Treat AES-128 and AES-192 as Q-RESIZE under the 256-bit target, SHA-256 only for collision-dependent "
            r"uses with data longevity 4 or 5, and SHA-1 outside signatures where policy sets a larger target "
            rf"(?-i:{re.escape(CBOM_CLASSES)} \[2-business-rules-and-security\.md:Inventory and risk\])\."
        ),
        (
            r"In T-48, reconcile every baseline asset ID to its closing entry, a closing replacement entry with "
            r"migration evidence, or evidenced removal, and match each newly introduced or discovered asset "
            r"to a closing entry\."
        ),
        (
            r"Check the coverage and class evidence against the release census before counting; missing records, "
            r"unexplained omissions or unsupported scope or class assignments block all three criteria, "
            r"even if a zero count would otherwise pass\."
        ),
    )
    if not all(contains(inventory, clause) for clause in cbom):
        errors.append(
            f"{DOCUMENT}: AC-01 to AC-03: sign-off must count reconciled final CBOM asset rows and check classes",
        )

    backlog = (
        (
            r"Reconcile baseline and newly discovered PROD UNKNOWN assets by ID to a resolution work item, "
            r"evidence of the operation, algorithm and parameters when resolved, and a final disposition, "
            r"including mode-none families\."
        ),
        (
            r"Report a missing resolution work item independently, even when an active scoped exception "
            r"permits release with the value unresolved (?-i:\[data/4-tests\.csv:T-48\] "
            r"\[data/4-traceability\.csv:FR-24\] "
            rf"{re.escape(BACKLOG_ITEMS)})\."
        ),
    )
    if not all(contains(inventory, clause) for clause in backlog):
        errors.append(
            f"{DOCUMENT}: AC-03: reconcile PROD UNKNOWN assets to backlog work items and report missing items",
        )

    selection_source = (
        r"An unknown selection level under AC-06 is not the same population as unknown algorithm or parameter evidence "
        r"under AC-03; use the role and agility fields, not the class, to determine the selection-point denominator "
        rf"(?-i:{re.escape(CBOM_LEVELS)})\."
    )
    if not contains(after, selection_source):
        errors.append(
            f"{DOCUMENT}: AC-06–AC-07: use the CBOM role and agility fields for the selection-point population",
        )
    pair_source = (
        r"For AC-08, derive eligible pairs (?:independently of the T-02 roster )?"
        r"by joining (?:reconciled )?final PROD CBOM use, default,? and permitted points "
        r"to approved release policy(?: for the operation at each enforcing scope)?\."
    )
    if not contains(after, pair_source):
        errors.append(f"{DOCUMENT}: AC-08: eligible pairs must come from final CBOM points and approved release policy")
    return errors


def test_reference_errors(ids: set[str], setups: dict[str, list[str]], location: str) -> list[str]:
    errors = []
    for test_id in sorted(ids):
        count = len(setups.get(test_id, []))
        if count != 1:
            errors.append(f"{location}: {test_id} must resolve once in {TEST_ROSTER}, found {count} definitions")
    return errors


def evidence_tests(
    evidence: str, match: re.Match[str], setups: dict[str, list[str]], location: str,
) -> list[str]:
    """Resolve explicit evidence tests and every member of a capacity test range."""
    ids = set(re.findall(rf"\b{TEST}\b", evidence, re.IGNORECASE))
    errors = []
    if listed := match.groupdict().get("limit_tests"):
        limit_ids = set()
        for first, last in re.findall(rf"({TEST})(?: through ({TEST}))?", listed, re.IGNORECASE):
            if not last:
                limit_ids.add(first)
                continue
            start, stop = int(first[2:]), int(last[2:])
            if start > stop:
                errors.append(f"{location}: reversed evidence test range {first} through {last}")
            limit_ids.update(f"T-{n:02d}" for n in range(start, stop + 1))
        if missing := sorted(LIMIT_TEST_IDS - limit_ids):
            errors.append(f"{location}: missing complete-message evidence tests: {', '.join(missing)}")
        if unexpected := sorted(limit_ids - LIMIT_TEST_IDS):
            errors.append(f"{location}: unexpected complete-message evidence tests: {', '.join(unexpected)}")
        ids.update(limit_ids)
    errors.extend(test_reference_errors(ids, setups, location))
    return errors


def rollback_population(root: Path, population: str, setups: list[str], location: str) -> list[str]:
    """Bind the declared count and range to T-32's separately enumerated cases."""
    match = re.fullmatch(rf"{ROLLBACK_POPULATION}\.?", population, re.IGNORECASE)
    if not match:
        return []  # The row contract reports malformed population text.
    if len(setups) != 1 or not setups[0]:
        return [f"{location}: {TEST_ROSTER} must define one T-32 case roster"]
    design = "3-target-design.md"
    try:
        design_text = (root / design).read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        return [f"{location}: cannot read rollback population sources: {exc}"]
    cases = re.findall(rf"\b({DESIGN}) \(T-\d{{2}}(?:/T-\d{{2}})*\):", setups[0])
    count = 10 if match["count"].casefold() == "ten" else int(match["count"])
    first, last = int(match["first"][3:]), int(match["last"][3:])
    if not cases or len(cases) != count or sorted(cases) != [f"DE-{n:02}" for n in range(first, last + 1)]:
        return [f"{location}: declared rollback count and range do not match T-32 in {TEST_ROSTER}"]
    section = re.search(r"(?ms)^### Design elements[ \t]*\n(.*?)(?=^#{1,3} |\Z)", design_text)
    defined = set(re.findall(rf"(?m)^\|\s*({DESIGN})\s*\|", section[1])) if section else set()
    if missing := sorted(set(cases) - defined):
        return [f"{location}: T-32 references undefined design elements in {design}: {', '.join(missing)}"]
    return []


def run(root: Path) -> list[str]:
    try:
        lines = visible_lines((root / DOCUMENT).read_text(encoding="utf-8"))
    except (OSError, UnicodeError) as exc:
        return [f"{DOCUMENT}: cannot read acceptance matrix: {exc}"]

    headings = [i for i, line in enumerate(lines)
                if re.fullmatch(rf" {{0,3}}##[ \t]+{HEADING}(?:[ \t]+#+)?[ \t]*", line)]
    if len(headings) != 1:
        return [f"{DOCUMENT}: expected one '{HEADING}' heading, found {len(headings)}"]
    start = headings[0] + 1
    stop = next((i for i in range(start, len(lines)) if re.match(r" {0,3}#{1,6}(?:[ \t]|$)", lines[i])), len(lines))
    headers = [i for i in range(start, stop) if cells(lines[i]) == COLUMNS]
    if len(headers) != 1:
        return [f"{DOCUMENT}:{start}: expected one sign-off matrix with columns {', '.join(COLUMNS)}"]
    header = headers[0]
    separator = cells(lines[header + 1]) if header + 1 < stop else ()
    if len(separator) != len(COLUMNS) or not all(re.fullmatch(r":?-{3,}:?", cell) for cell in separator):
        return [f"{DOCUMENT}:{header + 2}: invalid sign-off matrix separator"]

    setups: dict[str, list[str]] = defaultdict(list)
    try:
        for _, row in csv_rows(root, TEST_ROSTER, "test_id", "setup"):
            setups[row["test_id"]].append(row["setup"])
    except (OSError, ValueError) as exc:
        return [f"{DOCUMENT}: cannot read evidence test roster {TEST_ROSTER}: {exc}"]

    errors = []
    seen = set()
    end = header + 2
    while end < stop and (row := cells(lines[end])):
        criterion = CODE.sub(r"\1", row[0])
        location = f"{DOCUMENT}:{end + 1}: {criterion}"
        end += 1
        if criterion not in CONTRACTS:
            errors.append(f"{location}: unexpected criterion ID")
            continue
        if criterion in seen:
            errors.append(f"{location}: duplicate criterion")
        seen.add(criterion)
        if len(row) != len(COLUMNS):
            errors.append(f"{location}: expected {len(COLUMNS)} cells, found {len(row)}")
            continue
        values = tuple(prose(value) for value in row[1:])
        for label, value, clause in zip(COLUMNS[1:], values, CONTRACTS[criterion], strict=True):
            match = re.fullmatch(rf"(?:{clause})\.?", value, re.IGNORECASE)
            if not match:
                errors.append(f"{location}: {label} does not satisfy the sign-off contract")
            elif label == "Closing evidence":
                errors.extend(evidence_tests(value, match, setups, location))
        if criterion == "AC-10":
            errors.extend(rollback_population(root, values[0], setups.get("T-32", []), location))

    for criterion in sorted(CONTRACTS.keys() - seen):
        errors.append(f"{DOCUMENT}:{header + 1}: missing criterion {criterion}")
    errors.extend(population_sources(lines[start:header], lines[end:stop]))
    for number in (*range(start, header), *range(end, stop)):
        ids = set(re.findall(rf"\b{TEST}\b", lines[number], re.IGNORECASE))
        errors.extend(test_reference_errors(ids, setups, f"{DOCUMENT}:{number + 1}: sign-off prose"))
    return errors
