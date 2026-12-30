"""Verify estimate provenance and labels in the schedule's published artifacts."""

import csv
import json
import re
import subprocess
import sys
from collections import Counter
from decimal import Decimal, InvalidOperation
from pathlib import Path
from time import monotonic
from xml.etree import ElementTree

from _render_phase import HEADING, finish_row_start, finish_style_mask, ink_length
from _render_roster import pdf_inventory
from checks._pdf_extract import PDF_EXTRACTION_TIMEOUT, PdfExtractionTimeout, page_text
from checks._render_charts import (
    ORDINAL_FINISH_SEPARATOR,
    comparison_slot,
    effort_label,
    finish_labels,
    heading_columns,
    nearest,
)

TITLE = "Schedule estimate reproduction, traceability and labels"
BASIS = "data/5-schedule-basis.csv"
BASIS_IDENTITY = ("basis_id", "section", "item", "approach", "measure", "unit", "step_start", "step_end",
                  "conditional", "rollup_row", "milestone_id", "domain")
ASSUMPTIONS = "data/5-schedule-assumptions.csv"
DOC = "5-implementation-plan.md"
PDF = "5-implementation-plan.pdf"
ESTIMATOR = "tools/estimate_schedule.py"
ESTIMATOR_PATH = Path(__file__).resolve().parents[2] / ESTIMATOR
SECTIONS = {
    "Codebase boundary and benchmark", "Without Blitzy roadmap (traditional GSI delivery)",
    "Blitzy transformation roadmap", "First project scope",
}
CHARTS = ("5-phase-sequence.mmd", "5-milestone-sequence.vl.json", "5-milestone-finish.vl.json", "5-person-hours.vl.json")
FINISH_ITEM = "Milestone finish comparison"
EFFORT_PANELS = {
    "Person-hours by phase and domain": "Person-hours by phase and domain",
    "Smaller phases (separate scale)": "Smaller phases",
    "Technical governance": "Technical governance",
}
EFFORT_SUBTITLE_NOTES = ("Smaller phases repeat phase totals", "Technical governance is not sized work")
APPROACH_LABELS = {"without": "Without Blitzy", "with": "With Blitzy"}
UNRESOLVED_MARK = "to be verified"
SVG = "{http://www.w3.org/2000/svg}"
LEGEND = "planning estimate"
STATUS = "ESTIMATED"
BOUNDS = ("low", "expected", "high")
UNAVAILABLE_REASON = re.compile(
    r"Unavailable input: (?:without|with|both) / [a-z][a-z_]* / "
    r"[A-Za-z][A-Za-z0-9]*(?:[-.; ][A-Za-z0-9]+)*\."
)
UNDEFINED_REASON = re.compile(r"Undefined result: \S(?:[^\r\n]*\S)? is zero\.")
ESTIMATOR_NOTICE_PREFIX = "estimate_schedule: "
NUMBER = r"[-+]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?%?"
RANGE = rf"({NUMBER})\s+\(({NUMBER})\s+to\s+({NUMBER})\)"
BARE_RANGE = re.compile(rf"(?<![\w.]){RANGE}")
SEQUENCING = "Implementation sequencing"
PHASE_FIGURE = "5-phase-sequence.svg"
DISCLOSURE = ("All schedule estimates in this document are planning estimates from stated assumptions, "
              "not benchmarked figures, and are not a delivery commitment.")
DISCLOSURE_CLAIM = re.compile(
    r"\b(?:planning(?:\s+|-)estimates?|benchmarked|benchmark(?:\s+|-)based|"
    r"(?:based\s+on|derived\s+from|come\s+from|taken\s+from)\s+(?:(?:a|the)\s+)?benchmarks?|"
    r"delivery\s+(?:commitments?|guarantees?|promises?)|commitments?\s+to\s+deliver|commit(?:s|ted)?\s+to\s+deliver|"
    r"(?:binding|committed|guaranteed)\s+(?:dates?|delivery|schedule)|"
    r"(?:estimates?|figures|delivery\s+dates?|schedule)\s+(?:is|are|will\s+be)\s+"
    r"(?:binding|committed|guaranteed|measured)|"
    r"(?:guarantee|promise)(?:s|d)?\s+(?:(?:to|that\s+we\s+will)\s+(?:deliver|finish|complete)|"
    r"(?:that\s+)?(?:(?:the|this|our)\s+)?(?:delivery|completion|schedule|timeline))|"
    r"(?:delivery|delivering|completion|timeline|schedule)(?:\s+[\w'-]+){0,7}\s+"
    r"(?:is|are|will\s+be)\s+(?:guaranteed|promised)|"
    r"we\s+(?:will|shall)\s+meet\s+(?:the|this|our)\s+(?:delivery\s+)?(?:schedule|timeline|dates?))\b",
    re.IGNORECASE,
)
DISCLOSURE_REFERENCE = (
    "The schedule estimates are based on stated assumptions; see the "
    "[planning estimate statement in Implementation sequencing](#implementation-sequencing) for their limits."
)
IMAGE = re.compile(r"!\[([^\]]*)\]\(charts/(5-[\w-]+\.svg)\)")
CITATION = re.compile(r"\[(?:[^\[\]]+\.[\w-]+):[^\]]+\]")
LINK = re.compile(r"\[([^\[\]]+)\]\([^\s)]+\)")
LABEL_RANGE = re.compile(rf"\b{STATUS}\s+{RANGE}")
LABEL_SWING = re.compile(rf"{STATUS}\s+{NUMBER}\s+(?:person-hours|elapsed hours)")
STANDALONE_NUMBER = rf"(?<![\w.+-]){NUMBER}(?!\w|[.,]\d)"
UNIT_HEADER = re.compile(
    r"\b(?:person[- ]hours?|elapsed(?: time| hours?)?|staffing|full[- ]time equivalents?|"
    r"FTEs?|compression|change in total)\b", re.IGNORECASE,
)
WORD_NUMBER = (
    r"(?:zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|"
    r"thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|twenty|thirty|forty|fifty|"
    r"sixty|seventy|eighty|ninety|hundred|thousand|million|half|quarter)"
)
AMOUNT = rf"(?:{NUMBER}|{WORD_NUMBER}(?:(?:[-\s]+|\s+and\s+(?:a\s+)?){WORD_NUMBER})*)"
UNIT_SEPARATOR = r"(?:\s+|[-\u2010-\u2013]\s*)"
TIME_UNIT = (
    rf"(?:(?:(?:scheduled|working|elapsed|business|calendar|work){UNIT_SEPARATOR})*"
    r"(?:milliseconds?|ms|seconds?|secs?|minutes?|mins?|hours?|hrs?|h|days?|weeks?|wks?|months?|quarters?|years?))"
)
DURATION = re.compile(
    rf"(?<![\w.+-])(?:{RANGE}|{AMOUNT}(?:\s*(?:\bto\b|[-\u2010-\u2014])\s*{AMOUNT})?)"
    rf"{UNIT_SEPARATOR}{TIME_UNIT}\b", re.IGNORECASE,
)
QUANTITY = re.compile(
    rf"{DURATION.pattern}|(?<![\w.+-]){AMOUNT}{UNIT_SEPARATOR}(?:"
    rf"(?:person|engineer){UNIT_SEPARATOR}(?:hours?|days?|weeks?)|full{UNIT_SEPARATOR}time\s+equivalents?|"
    rf"FTEs?|staff(?:\s+members?)?|engineers?)\b|(?<![\w.+-]){AMOUNT}\s+(?:parallel\s+)?streams?\b", re.IGNORECASE,
)
# Permit only a duration directly attached to a retention period or regulatory deadline.
RETENTION = r"(?:(?:data|records?|(?:audit\s+)?logs?)\s+retention|retention\s+(?:period|window|limit))"
DEADLINE = r"(?:regulatory|statutory|legal)\s+(?:(?:reporting|notification|filing)\s+)?deadline"
PERMITTED_DURATION_PREFIX = re.compile(
    rf"\b(?:{RETENTION}(?:\s+(?:period|window|limit))?|{DEADLINE})"
    r"\s*(?:[:=]|(?:is|of|at|must\s+be|shall\s+be|is\s+set\s+(?:to|at)|cannot\s+exceed)\b)?\s*"
    r"(?:(?:at\s+least|up\s+to|no\s+more\s+than|within)\s+)?\Z|"
    r"\bretain\s+(?:(?:the|proposed|audit|access|event|user)\s+)*(?:data|records?|logs?)\s+for\s+\Z|"
    r"\b(?:regulations?|law|statute)\s+requires?\s+(?:a\s+)?"
    r"(?:notification|notice|filing|report|response|disclosure|submission)\s+within\s+\Z", re.IGNORECASE,
)
PERMITTED_DURATION_SUFFIX = re.compile(rf"^\s+(?:{RETENTION}|{DEADLINE})\b", re.IGNORECASE)
SCHEDULE_AMOUNT = re.compile(
    rf"{BARE_RANGE.pattern}|{QUANTITY.pattern}|"
    rf"\b(?:elapsed|staffing|(?:net )?compression|(?:parallel |concurrent )?streams?)\s*[:=]\s*{AMOUNT}\b",
    re.IGNORECASE,
)
BARE_AMOUNT = re.compile(
    rf"{SCHEDULE_AMOUNT.pattern}|(?<![\w.+-]){NUMBER}\s*(?:to\s+|[–—]|\s+-\s+){NUMBER}(?![\w.-])|"
    rf"(?<![\w.+-]){NUMBER.removesuffix('%?')}\s*%", re.IGNORECASE,
)
CONVENTIONAL_UNITS = re.compile(
    r"\bone elapsed hour is one scheduled working hour\b|\bone affected file in one stream\b", re.IGNORECASE,
)
WORKING_WEEK_KEY = ("both", "working_week", "all")
WORKING_WEEK_PREFIX = "For both approaches, one elapsed hour is one scheduled working hour, with "
WORKING_WEEK_UNIT = "elapsed hours per working week"
PDF_FOOTER = re.compile(r"(?m)^Keycloak post-quantum cryptography implementation plan \d+ / \d+[ \t]*$")
UNVERIFIED_DISPLAY = r"\bto\s+be\s+verified\b"
# PDF text extraction can join a value to the end of the preceding cell.
PDF_VALUE_TOKEN = re.compile(rf"{STATUS}\b|to\s+be\s+verified\b|(?i:{QUANTITY.pattern})|{NUMBER}")
PLACEMENT = re.compile(rf"\b(?:{STATUS}\b|(?i:planning estimates?\b|to be verified\b|estimated\s+{NUMBER}))")
LABEL_TOKEN = re.compile(rf"\b{STATUS}\b")
PHASE_NODE = re.compile(r'^[ \t]*([\w-]+)\["([^"\n]+)"\]', re.MULTILINE)
PHASE_FINISH = re.compile(rf"(?:(?P<status>{STATUS}) )?finish of (?P<mid>M-\d{{2}}), elapsed hours: (?P<labels>.+)")
PHASE_TINT = re.compile(
    r"\.phase\s+\.text-inner-tspan\.phase-finish\s*\{\s*fill:\s*([^;}!]+)\s*!important\s*;?\s*\}"
)


def csv_rows(root, filename, fields):
    with (root / filename).open(encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream, strict=True)
        header = reader.fieldnames or []
        if len(header) != len(set(header)) or set(fields.split()) - set(header):
            raise ValueError(f"{filename}:1: missing or duplicate required columns")
        for row in reader:
            if None in row or None in row.values():
                raise ValueError(f"{filename}:{reader.line_num}: wrong number of CSV cells")
            yield reader.line_num, row


def finite(text):
    value = Decimal(text)
    if not value.is_finite():
        raise InvalidOperation
    return value


def ordered(values, loc, errors, *, keyed=False):
    try:
        if keyed:
            bands = []
            for value in values:
                entries = [pair.split("=", 1) for pair in value.split(";")]
                parts = {name: finite(amount) for name, amount in entries if name.strip()}
                if not parts or len(entries) != len(parts):
                    raise ValueError
                bands.append(parts)
            if any(parts.keys() != bands[0].keys() for parts in bands[1:]):
                raise ValueError
        else:
            bands = [{"value": finite(value)} for value in values]
    except (InvalidOperation, ValueError):
        errors.append(f"{loc}: low, expected and high must contain matching finite numeric entries")
        return
    for key, low in bands[0].items():
        middle, high = (band[key] for band in bands[1:])
        if not low <= middle <= high:
            errors.append(f"{loc}: require low <= expected <= high for {key}; found {low}, {middle}, {high}")


def _load_schedule_model():
    from importlib.util import module_from_spec, spec_from_file_location

    spec = spec_from_file_location("_blueprint_schedule_model", ESTIMATOR_PATH)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load {ESTIMATOR_PATH.name}")
    model = module_from_spec(spec)
    sys.modules[spec.name] = model
    spec.loader.exec_module(model)
    return model


def _basis_contract():
    # Frozen fields from data/5-schedule-basis.csv at 3c6538b21b, with the Parallel streams rename applied.
    path = Path(__file__).resolve().with_name("_schedule_basis_contract.csv")
    fields = (*BASIS_IDENTITY, "value", "evidence_term", "source")
    return [row for _, row in csv_rows(path.parent, path.name, " ".join(fields))]


def _check_assumption_rows(root, fields, errors):
    units = {
        "effort_per_file": "person-hours per affected file",
        "elapsed_per_file": "elapsed hours per affected file in one stream",
        "streams": "streams",
        "productive_share": "person-hours per person per elapsed hour",
        "role_share": "share of person-hours",
        "governance_effort": "person-hours per technical-governance work item",
        "working_week": "elapsed hours per working week",
    }
    rows = []
    ids = set()
    for line, row in csv_rows(root, ASSUMPTIONS, " ".join(fields)):
        if tuple(row) != fields:
            raise ValueError(f"{ASSUMPTIONS}:1: unexpected columns or column order")
        rows.append(row)
        sid = row["assumption_id"]
        loc = f"{ASSUMPTIONS}:{line}: {sid}"
        if not re.fullmatch(r"SA-[0-9]{2}", sid) or sid in ids:
            errors.append(f"{loc}: invalid or duplicate assumption ID")
        ids.add(sid)
        if row["unit"] != units.get(row["name"]) or not all(row[key].strip() for key in ("basis", "evidence")):
            errors.append(f"{loc}: assumption requires its canonical unit, a basis and evidence")
        bounds = [row[bound] for bound in BOUNDS]
        if row["status"] == STATUS:
            ordered(bounds, loc, errors)
        elif row["status"] != "unknown" or any(bounds):
            errors.append(f"{loc}: require ESTIMATED bounds or unknown status with empty bounds")
    return rows


def _dependency_probe(model, work, rows):
    # If several inputs are missing, regeneration prints just one reason. Evaluate
    # the same formulas with neutral bands tagged by input key to check other causes.
    from fractions import Fraction

    lookup, inputs, reasons = {}, {}, {}

    def add(row, sid, scopes):
        approach, name, scope = (row[key] for key in ("approach", "name", "applies_to"))
        value = Fraction(1, len(model.ROLES)) if name == "role_share" else 1
        inputs[sid] = row | {"status": STATUS}, model.Band(value, value, value, frozenset({sid}))
        for key in scopes:
            lookup[approach, name, key] = sid
        if row["status"] == "unknown":
            reasons[f"Unavailable input: {approach} / {name} / {scope}."] = sid

    for row in rows:
        scope = row["applies_to"]
        add(row, row["assumption_id"], scope.split(";") if row["name"] == "streams" else (scope,))
    for approach in model.APPROACHES:
        keys = [(name, "all") for name in ("effort_per_file", "elapsed_per_file", "productive_share", "governance_effort")]
        keys += [("streams", phase) for phase in model.PHASES]
        keys += [("role_share", role) for role in model.ROLES]
        for name, scope in keys:
            if (approach, name, scope) not in lookup:
                add(dict(approach=approach, name=name, applies_to=scope, status="unknown"),
                    f"missing-{len(inputs)}", (scope,))
    return model.Schedule(work, lookup, inputs), reasons


def _is_formula_blocker(model, row, expected, probe):
    reason = row["assumption"]
    unavailable = UNAVAILABLE_REASON.fullmatch(reason)
    if reason == expected and (unavailable or UNDEFINED_REASON.fullmatch(reason)):
        return True
    if not unavailable:
        return False
    schedule, reasons = probe()
    if reason not in reasons:
        return False
    return reasons[reason] in model.estimate(row, schedule)["assumption_ids"].split(";")


def check_data(root, errors, alternate_reasons=None):
    start = len(errors)
    finishes = {}
    try:
        model = _load_schedule_model()
        contract = _basis_contract()
        rows = list(csv_rows(root, BASIS, " ".join(model.OUTPUT_FIELDS)))
        assumptions = _check_assumption_rows(root, model.ASSUMPTION_FIELDS, errors)
    except (OSError, csv.Error, UnicodeError, ValueError, ImportError) as exc:
        errors.append(f"{BASIS}:1: cannot load the schedule contract or data: {exc}")
        return finishes

    if rows and tuple(rows[0][1]) != model.OUTPUT_FIELDS:
        errors.append(f"{BASIS}:1: unexpected columns or column order")
    if len(rows) != len(contract):
        errors.append(f"{BASIS}:1: expected {len(contract)} canonical rows, found {len(rows)}")
        present = {row["basis_id"] for _, row in rows}
        for canonical in contract:
            sid = canonical["basis_id"]
            if sid not in present:
                errors.append(f"{BASIS}:1: missing canonical row; expected basis_id {sid!r}, found no row with that ID")
    for (line, row), canonical in zip(rows, contract):
        loc = f"{BASIS}:{line}: {row['basis_id']}"
        for field in BASIS_IDENTITY:
            if row[field] != canonical[field]:
                errors.append(f"{loc}: {field} must be {canonical[field]!r}, found {row[field]!r}")
        if canonical["value"] != "to be verified":
            for field in ("value", "evidence_term", *BOUNDS, "assumption_ids"):
                wanted = canonical.get(field, "")
                if row[field] != wanted:
                    errors.append(f"{loc}: fixed row {field} must be {wanted!r}, found {row[field]!r}")
        if canonical["item"] == "Technical governance":
            # Governance effort counts the pinned work items, not a new list submitted with the estimate.
            source = row["source"].removeprefix(f"{ASSUMPTIONS};")
            if source != canonical["source"]:
                errors.append(f"{loc}: governance source must name {canonical['source']!r}, found {source!r}")
    for _, row in rows:
        if row["measure"] == "finish":
            finishes[row["milestone_id"], row["approach"]] = row
    if len(errors) != start:
        return finishes

    try:
        work = model.Work(*model.charged_work(root))
        lookup, by_id = model.read_assumptions(root, work.phases)
        schedule = model.Schedule(work, lookup, by_id)
        expected = model.regenerate([row for _, row in rows], schedule)
    except (OSError, csv.Error, ValueError, ArithmeticError, KeyError) as exc:
        errors.append(f"{BASIS}:1: cannot regenerate schedule provenance: {exc}")
        return finishes

    probe = None

    def get_probe():
        nonlocal probe
        if probe is None:
            probe = _dependency_probe(model, work, assumptions)
        return probe

    verified_alternates = set()
    for (line, row), canonical, wanted in zip(rows, contract, expected, strict=True):
        if canonical["value"] != "to be verified":
            continue
        loc = f"{BASIS}:{line}: {row['basis_id']}"
        for field in ("value", "evidence_term", *BOUNDS, "assumption_ids", "derivation"):
            if row[field] != wanted[field]:
                errors.append(f"{loc}: {field} must be {wanted[field]!r} from the schedule formula, found {row[field]!r}")
        if wanted["value"] != "to be verified":
            ordered([row[bound] for bound in BOUNDS], loc, errors,
                    keyed=row["item"] in {"Effort split by role", "Parallel streams"})
            if row["evidence_term"] != STATUS or not row["assumption_ids"] or row["value"] != row["expected"]:
                errors.append(f"{loc}: computed row requires ESTIMATED status, assumption IDs and value equal to expected")
        else:
            if row["evidence_term"] != "unknown" or any(row[key] for key in (*BOUNDS, "assumption_ids")):
                errors.append(f"{loc}: unresolved row requires unknown status and empty bounds and assumption IDs")
            if not _is_formula_blocker(model, row, wanted["assumption"], get_probe):
                errors.append(f"{loc}: assumption must name an actual formula blocker; "
                              f"expected {wanted['assumption']!r} or another unavailable input this row uses")
            elif row["assumption"] != wanted["assumption"]:
                verified_alternates.add((row["basis_id"], row["assumption"], wanted["assumption"]))
    # Only authorize an alternate when all dependent rows have passed validation.
    if alternate_reasons is not None and len(errors) == start:
        alternate_reasons.update(verified_alternates)
    return finishes


def run_estimator(root: Path, mode: str) -> subprocess.CompletedProcess[str]:
    """Run the installed estimator in a read-only mode; --root selects data only."""
    if mode not in ("--check", "--sensitivity"):
        raise ValueError(f"unsupported read-only estimator mode: {mode!r}")
    # The estimator only needs the standard library; exclude startup hooks and local imports.
    return subprocess.run(
        [sys.executable, "-I", "-S", "-B", str(ESTIMATOR_PATH), "--root", str(root.resolve()), mode],
        stdin=subprocess.DEVNULL, capture_output=True, encoding="utf-8", check=False, timeout=30,
    )


def check_reproduction(root, errors, alternate_reasons=frozenset()):
    try:
        result = run_estimator(root, "--check")
    except (OSError, UnicodeError, subprocess.TimeoutExpired) as exc:
        errors.append(f"{ESTIMATOR}:1: cannot reproduce schedule: {exc}")
        return
    if result.returncode == 0:
        return

    stderr = result.stderr.splitlines()
    allowed_drift = set()
    if result.returncode == 1:
        # The writer reports unavailable inputs even when the only stale cell is a verified alternate.
        stderr = [line for line in stderr if not (
            line.startswith(ESTIMATOR_NOTICE_PREFIX)
            and UNAVAILABLE_REASON.fullmatch(line.removeprefix(ESTIMATOR_NOTICE_PREFIX))
        )]
        allowed_drift = {f"{key}.assumption: {actual!r} -> {preferred!r}"
                         for key, actual, preferred in alternate_reasons}

    diagnostics = [line for line in (*stderr, *result.stdout.splitlines()) if line.strip()]
    if not diagnostics:
        diagnostics.append(f"exit status {result.returncode} without an actionable diagnostic")
    errors.extend(f"{BASIS}:1: estimator --check: {line}" for line in diagnostics if line not in allowed_drift)


def markdown_visible(text):
    text = LINK.sub(r"\1", CITATION.sub(" ", text))
    text = re.sub(r"<br\s*/?>", " ", text, flags=re.IGNORECASE)
    return re.sub(r"\*\*|`|\\(?=\*)", "", text).strip()


def without_permitted_durations(text):
    spans = (match.span() for match in DURATION.finditer(text)
             if PERMITTED_DURATION_PREFIX.search(text, max(0, match.start() - 160), match.start())
             or PERMITTED_DURATION_SUFFIX.match(text[match.end():match.end() + 80]))
    return blank_spans(text, spans)


def working_week_assumption(root, errors):
    fields = "assumption_id approach name applies_to status low expected high"
    try:
        rows = [(line, row) for line, row in csv_rows(root, ASSUMPTIONS, fields)
                if (row["approach"], row["name"], row["applies_to"]) == WORKING_WEEK_KEY]
        if len(rows) > 1:
            errors.append(f"{ASSUMPTIONS}:{rows[1][0]}: duplicate working-week assumption")
        if rows and rows[0][1]["status"] == STATUS:
            _, row = rows[0]
            return row["assumption_id"], tuple(finite(row[bound]) for bound in ("expected", "low", "high"))
    except (OSError, UnicodeError, csv.Error, ValueError, InvalidOperation) as exc:
        errors.append(f"{ASSUMPTIONS}:1: cannot read the working-week assumption: {exc}")
    return None


def matches_working_week(text, assumption):
    sid, bounds = assumption
    prefix = re.escape(WORKING_WEEK_PREFIX)
    suffix = re.escape(f" {WORKING_WEEK_UNIT} [{ASSUMPTIONS}:{sid}].")
    match = re.fullmatch(rf"{prefix}{STATUS} {RANGE}{suffix}", text)
    return bool(match and "%" not in match[0] and
                tuple(finite(value.replace(",", "")) for value in match.groups()) == bounds)


def check_throughput_labels(root, cell, loc, errors):
    # schedule_format checks each named slot; this also catches an extra labeled
    # quantity appended between valid slots in the composite throughput cell.
    expected = Counter()
    try:
        for _, row in csv_rows(root, BASIS, "section approach evidence_term value"):
            if row["section"] == SWING_SECTION and row["evidence_term"] == STATUS:
                expected[row["approach"]] += len(row["value"].split(";"))
    except (OSError, UnicodeError, csv.Error, ValueError) as exc:
        errors.append(f"{BASIS}:1: cannot read throughput keys: {exc}")
        return
    parts = re.split(r"\b(Without|With) Blitzy\b", cell)
    if LABEL_RANGE.search(parts[0]):
        errors.append(f"{loc}: ESTIMATED throughput quantity has no approach key")
    for approach, part in zip(parts[1::2], parts[2::2], strict=True):
        if len(LABEL_RANGE.findall(part)) > expected[approach.lower()]:
            errors.append(f"{loc}: {approach} Blitzy throughput has an ESTIMATED quantity with no schedule key")


def check_estimate_cell(cell, loc, errors, *, keyed=False, swing=False, numeric=False, caption=False):
    # schedule_format and check_sensitivity bind the permitted table payloads to
    # their keys. Here an ESTIMATED label can exempt only its own range.
    if swing and LABEL_SWING.fullmatch(cell):
        return
    remainder, labeled = LABEL_RANGE.subn(" ", CONVENTIONAL_UNITS.sub(" ", without_permitted_durations(cell)))
    if labeled and not keyed:
        errors.append(f"{loc}: ESTIMATED quantity has no schedule key")
    if (not caption and LABEL_TOKEN.search(remainder)) or (
            caption and re.search(rf"\b{STATUS}\s*[:=]?\s+{AMOUNT}\b", remainder)):
        errors.append(f"{loc}: ESTIMATED must introduce its own complete value and range")
    bare = BARE_AMOUNT.search(remainder)
    if not bare and labeled:
        bare = re.search(STANDALONE_NUMBER, remainder)
    if not bare and numeric:
        bare = re.fullmatch(rf"{NUMBER}(?:\s*[.!?])?", remainder.strip())
    if bare:
        errors.append(f"{loc}: quantity {bare[0]!r} is missing its ESTIMATED label")


def check_prose(root, errors):
    lines = (root / DOC).read_text(encoding="utf-8").splitlines()
    sections, figures = {}, {}
    section = reference = ""
    columns = ()
    working_week = working_week_assumption(root, errors)
    working_week_lines = []
    disclosures = []
    first_estimate = benchmark_opening = None
    for line, text in enumerate(lines, 1):
        loc = f"{DOC}:{line}"
        if text.startswith("## "):
            section = text[3:].strip()
            sections.setdefault(section, [])
            if section == SWING_SECTION:
                benchmark_opening = next((index for index, candidate in enumerate(lines[line:], line + 1)
                                          if candidate.strip()), line)
        if text == DISCLOSURE:
            disclosures.append(line)
            following = next((candidate.strip() for candidate in lines[line:] if candidate.strip()), "")
            image = IMAGE.fullmatch(following)
            if section != SEQUENCING or not image or image[2] != PHASE_FIGURE:
                errors.append(f"{loc}: place the disclosure in {SEQUENCING} immediately before {PHASE_FIGURE}")
            continue
        if image := IMAGE.fullmatch(text.strip()):
            caption, name = image.groups()
            first_estimate = first_estimate or line
            if name in figures:
                errors.append(f"{loc}: repeated schedule figure {name}")
            figures[name] = markdown_visible(caption)
            if section not in SECTIONS and (section, name) != (SEQUENCING, PHASE_FIGURE):
                errors.append(f"{loc}: schedule figure outside permitted sections")
            if DISCLOSURE_CLAIM.search(figures[name]):
                errors.append(f"{loc}: altered, repeated or contradictory schedule disclosure in figure caption")
            check_estimate_cell(figures[name], loc, errors, caption=True)
            continue
        visible = markdown_visible(text)
        if text == DISCLOSURE_REFERENCE:
            if section == SWING_SECTION and line == benchmark_opening and not reference:
                reference = visible
                continue
            errors.append(f"{loc}: unexpected or repeated schedule disclosure cross-reference")
        elif DISCLOSURE_CLAIM.search(visible):
            errors.append(f"{loc}: altered, repeated or contradictory schedule disclosure")
        amount = BARE_AMOUNT if section in SECTIONS else SCHEDULE_AMOUNT
        unqualified = CONVENTIONAL_UNITS.sub(" ", without_permitted_durations(visible))
        if PLACEMENT.search(visible) or amount.search(unqualified):
            first_estimate = first_estimate or line
            if section not in SECTIONS:
                errors.append(f"{loc}: schedule estimate outside the four schedule sections")
        keyed_week = (section == SWING_SECTION and working_week and matches_working_week(text, working_week))
        if keyed_week:
            working_week_lines.append(line)
        if section in SECTIONS or section == SEQUENCING:
            if not text.startswith(("## ", ":::")):
                sections[section].append((line, text if keyed_week else visible))
        if section not in SECTIONS:
            continue
        if cells := swing_cells(text):
            if not columns:
                columns = cells
                for i, cell in enumerate(cells, 1):
                    check_estimate_cell(cell, f"{loc}:column {i}", errors)
            else:
                for i, cell in enumerate(cells):
                    header = columns[i] if i < len(columns) else ""
                    swing = (section == SWING_SECTION and columns == SWING_HEADER and i == 3
                             and re.fullmatch(r"SA-\d{2}", cells[0]) is not None)
                    throughput = (section == SWING_SECTION and i == 1 and cells[0] == "Throughput and velocity basis"
                                  and columns == ["Constraint or benchmark", "Specification and extrapolation implication"])
                    comparison = (i > 0 and columns[0] in {"Milestone", "Milestone and scope", "Metric", "ID"}
                                  and header in {"With", "Without", "With Blitzy", "Without Blitzy", "Net compression"})
                    table_value = (section != SWING_SECTION and
                                   (comparison or header in {"Timeline with staffing", "Full-time equivalents", "Person-hours"}))
                    cell_loc = f"{loc}:column {i + 1}"
                    if throughput:
                        check_throughput_labels(root, cell, cell_loc, errors)
                    check_estimate_cell(cell, cell_loc, errors, keyed=throughput or table_value, swing=swing,
                                        numeric=UNIT_HEADER.search(header) is not None)
        else:
            columns = ()
            if not keyed_week:
                check_estimate_cell(visible, loc, errors, numeric=True)
    if working_week and len(working_week_lines) != 1:
        sid, _ = working_week
        loc = working_week_lines[1] if len(working_week_lines) > 1 else 1
        errors.append(f"{DOC}:{loc}: expected one working-week estimate with the value, range and citation from {sid}, "
                      f"found {len(working_week_lines)}")
    if len(disclosures) != 1:
        errors.append(f"{DOC}:{disclosures[0] if disclosures else 1}: expected exactly one canonical schedule disclosure, "
                      f"found {len(disclosures)}")
    if not reference:
        errors.append(f"{DOC}:{benchmark_opening or 1}: open {SWING_SECTION} with the "
                      "assumption-based disclosure cross-reference")
    if PHASE_FIGURE not in figures:
        errors.append(f"{DOC}:1: missing {PHASE_FIGURE} after the schedule disclosure")
    if disclosures and first_estimate is not None and disclosures[0] >= first_estimate:
        errors.append(f"{DOC}:{first_estimate}: first schedule estimate or figure precedes its disclosure")
    return sections, figures, reference


def objects(value):
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from objects(child)
    elif isinstance(value, list):
        for child in value:
            yield from objects(child)


def normalized(text):
    return " ".join(text.replace("\u00ad", "").split())


def chart_value_agrees(label, row, *, unit_suffix=False):
    if row["evidence_term"] == "unknown":
        return row["value"] == label == UNRESOLVED_MARK
    if row["evidence_term"] != STATUS:
        return False
    suffix = ""
    if unit_suffix:
        if row["unit"] in {"elapsed hour", "elapsed hours"}:
            suffix = r"(?: (?:h|elapsed hours?))?"
        elif row["unit"] in {"elapsed day", "elapsed days"}:
            suffix = r"(?: (?:d|elapsed days?))?"
    match = re.fullmatch(RANGE + suffix, label)
    return bool(match and "%" not in match[0] and finite(row["value"]) == finite(row["expected"]) and
                tuple(finite(value.replace(",", "")) for value in match.groups()) ==
                tuple(finite(row[bound]) for bound in ("expected", "low", "high")))


def chart_value(row):
    if row["evidence_term"] == "unknown":
        return UNRESOLVED_MARK
    return f"{row['value']} ({row['low']} to {row['high']})"


def svg_elements(tree, class_name):
    return [node for node in tree.iter() if class_name in node.get("class", "").split()]


def svg_text(node):
    return normalized(" ".join(" ".join(text.itertext()) for text in node.iter(SVG + "text")))


def paint(value):
    value = value.strip().lower()
    if match := re.fullmatch(r"rgb\(\s*(\d+),\s*(\d+),\s*(\d+)\s*\)", value):
        return "#" + "".join(f"{int(channel):02x}" for channel in match.groups())
    if re.fullmatch(r"#[0-9a-f]{3}", value):
        return "#" + "".join(digit * 2 for digit in value[1:])
    return value


def svg_property(node, name):
    value = None
    for declaration in reversed(node.get("style", "").split(";")):
        key, _, candidate = declaration.partition(":")
        if key.strip().lower() != name or not candidate.strip():
            continue
        if important := re.search(r"\s*!\s*important\s*$", candidate, re.IGNORECASE):
            return candidate[:important.start()].strip()
        if value is None:
            value = candidate.strip()
    return node.get(name, "").strip() if value is None else value


def opacity_number(value):
    match = re.fullmatch(r"([+-]?(?:[0-9]+(?:\.[0-9]+)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?)(%)?", str(value).strip())
    if not match:
        return Decimal(0)
    number = finite(match[1])
    return number / 100 if match[2] else number


def has_paint(value):
    return paint(value) not in {"", "none", "transparent"}


class SvgVisibility:
    def __init__(self, tree):
        self.parents = {child: parent for parent in tree.iter() for child in parent}
        self.blocked = set()
        for node in tree.iter():
            # Group opacity and display apply to the subtree, unlike inherited paint properties.
            if (self.parents.get(node) in self.blocked or self.property(node, "display").lower() == "none"
                    or opacity_number(self.property(node, "opacity", "1")) <= 0):
                self.blocked.add(node)

    def property(self, node, name, default="", *, inherited=False):
        while node is not None:
            value = svg_property(node, name)
            keyword = value.lower()
            if keyword not in {"", "inherit", "initial", "unset", "revert", "revert-layer"}:
                return value
            if keyword != "inherit" and (not inherited or keyword not in {"", "unset"}):
                break
            node = self.parents.get(node)
        return default

    def shows(self, node, channel="fill"):
        return (node not in self.blocked and
                self.property(node, "visibility", "visible", inherited=True).lower() not in {"hidden", "collapse"} and
                has_paint(self.property(node, channel, "black" if channel == "fill" else "none", inherited=True)) and
                opacity_number(self.property(node, f"{channel}-opacity", "1", inherited=True)) > 0 and
                (channel != "stroke" or opacity_number(
                    self.property(node, "stroke-width", "1", inherited=True).removesuffix("px")) > 0))


def schedule_text(text):
    return bool(BARE_RANGE.search(text) or re.search(
        rf"\b(?:{STATUS}|{UNRESOLVED_MARK})\b|{NUMBER}\s+(?:elapsed hours?|person-hours?|hours?|days?)\b", text))


def check_phase_labels(nodes, finishes, tint, path, errors):
    seen = Counter()
    legends = []
    for loc, lines, styles, normal_color, styled in nodes:
        if "phase" not in styles and styled and any(styled):
            errors.append(f"{loc}: estimate style applied outside a phase finish")
        if lines == [LEGEND]:
            legends.append((loc, styles, normal_color))
            continue
        start = finish_row_start(lines)
        heading = HEADING.match(" ".join(lines[:start]))
        if not heading:
            if schedule_text(" ".join(lines)):
                errors.append(f"{loc}: unexpected unkeyed schedule finish")
            continue
        mid = heading[1]
        loc = f"{loc}: {mid}"
        seen[mid] += 1
        match = PHASE_FINISH.fullmatch(" ".join(lines[start:])) if start is not None else None
        if (not match or match["mid"] != mid or any(schedule_text(line) for line in lines[:start])):
            errors.append(f"{loc}: expected one keyed finish label with no additional quantities")
            continue
        rows = [finishes.get((mid, approach)) for approach in APPROACH_LABELS]
        estimated = [bool(row and row["evidence_term"] == STATUS) for row in rows]
        has_estimate = any(estimated)
        if bool(match["status"]) != has_estimate:
            errors.append(f"{loc}: finish label must identify its ESTIMATED values and not label unresolved values as estimates")
        if "phase" not in styles or (has_estimate and (not tint or not normal_color or tint == normal_color)):
            errors.append(f"{loc}: finish text does not use a distinct estimate style")
        labels = match["labels"].split("; ")
        if len(labels) != len(APPROACH_LABELS):
            errors.append(f"{loc}: expected one finish per approach")
            continue
        if styled is not None:
            heading_size = sum(ink_length(line) for line in lines[:start])
            expected = (False,) * heading_size + finish_style_mask(match[0][:match.start("labels")], labels, estimated)
            if styled != expected:
                errors.append(f"{loc}: estimate style must cover only the estimated milestone finish text")
        for approach, row, label in zip(APPROACH_LABELS.items(), rows, labels, strict=True):
            key, title = approach
            prefix = f"{key} Blitzy "
            if not row:
                errors.append(f"{loc}: missing basis row for {title}")
            elif not label.startswith(prefix) or not chart_value_agrees(label[len(prefix):], row):
                errors.append(f"{loc}: {row['basis_id']} {title}: expected {chart_value(row)!r}, found {label!r}")
    milestones = {f"M-{number:02}" for number in range(1, 11)}
    mark_counts(dict.fromkeys(milestones, 1), seen, path, "phase node", errors)
    if len(legends) != 1:
        errors.append(f"{path}:1: expected one visible {LEGEND!r} legend entry")
    elif not tint or "estimate" not in legends[0][1] or legends[0][2] != tint:
        errors.append(f"{legends[0][0]}: {LEGEND!r} legend must share the phase estimate text color")


def phase_tint(text, *, svg_id=None):
    selector = list(PHASE_TINT.finditer(text))
    if len(selector) != 1:
        return None
    match = selector[0]
    if svg_id is not None:
        scope = text[text.rfind("}", 0, match.start()) + 1:match.start()].strip()
        if scope not in {"", f"#{svg_id}"}:
            return None
    return paint(match[1])


def check_phase_source(source, finishes, path, errors):
    styles = {}
    for ids, name in re.findall(r"^\s*class\s+([\w,-]+)\s+(\w+)\s*$", source, re.MULTILINE):
        for node_id in ids.split(","):
            styles.setdefault(node_id, set()).add(name)
    colors = {name: paint(color) for name, color in re.findall(
        r"^\s*classDef\s+(\w+)\s+[^\n]*\bcolor:\s*([^,;\n]+)", source, re.MULTILINE)}
    nodes = []
    for node in PHASE_NODE.finditer(source):
        classes = styles.get(node[1], set())
        color = colors.get("estimate" if "estimate" in classes else "phase", "")
        lines = [normalized(line) for line in re.split(r"<br\s*/?>", node[2])]
        nodes.append((f"{path}:{source.count(chr(10), 0, node.start()) + 1}", lines, classes, color, None))
    check_phase_labels(nodes, finishes, phase_tint(source), path, errors)


def check_phase_svg(tree, finishes, path, errors):
    nodes = []
    visibility = SvgVisibility(tree)
    consumed = set()
    css = "\n".join(node.text or "" for node in tree.iter(SVG + "style"))
    text_colors = {name: paint(color) for name, color in re.findall(r"\.(phase|estimate)\s+tspan\s*\{\s*fill:\s*([^!;}]+)", css)}
    for node in svg_elements(tree, "node"):
        classes = node.get("class", "").split()
        for text in node.iter(SVG + "text"):
            if not visibility.shows(text):
                continue
            rows, styled = [], []
            for row in (list(text) or [text]):
                if visibility.shows(row) and (label := normalized("".join(row.itertext()))):
                    rows.append(label)
                    for span in (list(row) or [row]):
                        if visibility.shows(span):
                            role = span.get("class", "").split()
                            estimate_ink = "phase-finish" in role and "text-inner-tspan" in role
                            styled.extend([estimate_ink] * ink_length("".join(span.itertext())))
            if not rows:
                continue
            color = paint(visibility.property(text, "fill", "black", inherited=True))
            tint_class = "estimate" if "estimate" in classes else "phase"
            if tint_class in classes and text_colors.get(tint_class, color) != color:
                errors.append(f"{path}:1: {rows[0]}: rendered text and {tint_class} CSS disagree")
            nodes.append((f"{path}:1", rows, classes, color, tuple(styled)))
            consumed.add(text)
    for text in tree.iter(SVG + "text"):
        label = svg_text(text)
        if (text not in consumed and visibility.shows(text) and
                (schedule_text(label) or re.fullmatch(NUMBER, label) or label == LEGEND)):
            errors.append(f"{path}:1: unexpected schedule text outside a phase or legend node: {label!r}")
    check_phase_labels(nodes, finishes, phase_tint(css, svg_id=tree.get("id", "")), path, errors)


def vega_layers(spec, inherited=None):
    encoding = {**(inherited or {}), **spec.get("encoding", {})}
    if "mark" in spec:
        yield spec, encoding
    for layer in spec.get("layer", []):
        yield from vega_layers(layer, encoding)
    if "spec" in spec:
        yield from vega_layers(spec["spec"], encoding)


def scale_values(encoding):
    scale = encoding.get("scale", {})
    return dict(zip(scale.get("domain", []), scale.get("range", []), strict=True))


def source_legend(channel, styles):
    legend = channel.get("legend")
    if not isinstance(legend, dict) or LEGEND not in legend.get("values", styles):
        raise ValueError(f"missing {LEGEND!r} legend on the estimate mark encoding")
    return legend


def require_projection(calculations, expected):
    for field, expression in expected.items():
        if calculations.get(field) != expression:
            raise ValueError(f"{field}: must project the keyed basis value, bounds or evidence status")


def check_ordinal_source(transforms, calculations, layers):
    if [mark.get("type") for mark, _ in layers] != ["rule", "point", *(["text"] * 5)]:
        raise ValueError("expected the ordinal span, milestone and finish layers with no extra marks")
    require_projection(calculations, {
        "with_finish": "datum.item === 'Milestone finish comparison' && datum.measure === 'finish' && datum.approach === 'with'",
        "ordinal_step": "datum.item === 'Milestone sequence' && datum.measure === 'step' && datum.approach === 'both'",
        "finish_priority": "datum.with_finish ? 1 : 0",
        "finish_unresolved": "!datum.finish.with_finish || datum.finish.unit !== 'elapsed hours' || !datum.finish.value || datum.finish.value === 'to be verified'",
        "is_estimate": "!datum.finish_unresolved && datum.finish.evidence_term === 'ESTIMATED'",
        "finish_value": ("datum.finish_unresolved ? 'to be verified' : datum.is_estimate ? datum.finish.expected + "
                         "' (' + datum.finish.low + ' to ' + datum.finish.high + ')' : datum.finish.value"),
        "finish_label": ("datum.finish_unresolved ? datum.finish_value : "
                         "(datum.is_estimate ? 'ESTIMATED finish ' : 'Finish ') + datum.finish_value"),
        "finish_description": (f"datum.milestone_id + '{ORDINAL_FINISH_SEPARATOR}' + "
                               "(datum.finish_unresolved ? 'unknown, ' + datum.finish_value : "
                               "(datum.is_estimate ? 'ESTIMATED (planning estimate)' : datum.finish.evidence_term) + "
                               "', ' + datum.finish_value + ' elapsed hours')"),
        "estimate_key": "'planning estimate'",
    })
    if [step["filter"] for step in transforms if "filter" in step] != [
            "datum.section === 'Blitzy transformation roadmap'", "datum.with_finish || datum.ordinal_step", "datum.ordinal_step"] or {
                "joinaggregate": [{"op": "argmax", "field": "finish_priority", "as": "finish"}], "groupby": ["milestone_id"]
            } not in transforms:
        raise ValueError("assisted finish must join to its ordinal step by milestone_id")
    span, finish = layers[0][1], layers[4][1]
    gate_dash = span.get("strokeDash", {}).get("condition", {})
    if gate_dash.get("test") != "datum.conditional === 'yes'" or not gate_dash.get("value"):
        raise ValueError("ordinal phase spans must distinguish gates")
    finish_mark = layers[4][0]
    if finish_mark["transform"] is not None:
        raise ValueError("ordinal finish labels must use the milestone join without a layer override")
    if (finish.get("description") != {"field": "finish_description", "type": "nominal"} or
            finish_mark.get("aria") is False or "description" in finish_mark):
        raise ValueError("ordinal finish text must encode its milestone, evidence status and value in its accessible name")
    color = finish.get("color", {})
    condition = color.get("condition", {})
    styles = scale_values(condition)
    source_legend(condition, styles)
    tooltip = {(entry.get("field"), entry.get("title")) for entry in finish.get("tooltip", [])}
    if (finish.get("text", {}).get("field") != "finish_label" or
            not {("milestone_id", "Milestone"), ("finish_label", "Finish with Blitzy")} <= tooltip or
            condition.get("test") != "datum.is_estimate" or condition.get("field") != "estimate_key" or
            not styles.get(LEGEND) or paint(styles[LEGEND]) == paint(color.get("value", ""))):
        raise ValueError("assisted finish label and legend must be keyed and styled by ESTIMATED status")
    return {"fill": paint(styles[LEGEND]), "other": paint(color.get("value", ""))}


def source_stroke_opacity(mark, encoding, config):
    if binding := encoding.get("strokeOpacity"):
        if set(binding) != {"value"}:
            raise ValueError("schedule strokeOpacity encoding must use a visible constant")
        return binding["value"]
    styles = mark.get("style", [])
    styles = [styles] if isinstance(styles, str) else styles
    names = [mark["type"], *styles]
    style_config = config.get("style", {})
    sources = (mark, *(style_config.get(name, {}) for name in reversed(names)),
               config.get(mark["type"], {}), config.get("mark", {}))
    return next((source["strokeOpacity"] for source in sources if "strokeOpacity" in source), 1)


def check_comparison_source(spec, transforms, calculations, layers, effort):
    if [mark.get("type") for mark, _ in layers] != ["text", "rule", "rule", "text", "text"]:
        raise ValueError("expected row keys, range rules, comparison bars, value labels and approach headings")
    number, display = ("label_value", "display_label") if effort else ("display_value", "number_label")
    valid, amount = ("isValid(datum.plottable_hours)", "datum.plottable_hours") if effort else ("datum.has_finish", "datum.finish")
    numeric_field = "person_hours" if effort else "finish"
    require_projection(calculations, {
        "approach_label": "datum.approach === 'without' ? 'Without Blitzy' : 'With Blitzy'",
        number: "datum.evidence_term === 'ESTIMATED' && datum.value !== 'to be verified' ? datum.expected : datum.value",
        numeric_field: (f"datum.value !== 'to be verified' && isString(datum.{number}) && trim(datum.{number}) !== '' "
                        f"? toNumber(datum.{number}) : null"),
        "has_range": (f"{valid} && isValid(datum.range_low) && isFinite(datum.range_high) && datum.range_low >= 0 "
                      f"&& datum.range_low <= {amount} && {amount} <= datum.range_high"),
        **{f"range_{bound}": f"datum.evidence_term === 'ESTIMATED' && isString(datum.{bound}) && trim(datum.{bound}) !== '' ? toNumber(datum.{bound}) : null"
           for bound in ("low", "high")},
        display: f"datum.has_range ? datum.{number} + ' (' + datum.low + ' to ' + datum.high + ')' : datum.{number}",
        "bar_style": "datum.evidence_term === 'ESTIMATED' ? 'planning estimate' : datum.evidence_term",
        "mark_description": ("datum.basis_id + ', ' + datum.item + ', ' + " +
                             ("datum.row_label" if effort else "datum.milestone_label") +
                             f" + ', ' + datum.approach_label + ': ' + datum.{display} + ' ' + datum.unit + ', ' + datum.evidence_term"),
        **({"row_label": "datum.milestone_id + (datum.conditional === 'yes' ? '*' : '') + (datum.domain ? ' / ' + datum.domain : '')",
            "panel_title": "datum.item === 'Smaller phases' ? 'Smaller phases (separate scale)' : datum.item",
            "plottable_hours": "indexof(['measured', 'inferred', 'proposed', 'ESTIMATED'], datum.evidence_term) >= 0 && isNumber(datum.person_hours) && isFinite(datum.person_hours) && datum.person_hours >= 0 ? datum.person_hours : null"}
           if effort else {"milestone_label": "datum.milestone_id + datum.milestone_suffix"}),
    })
    filters = [step["filter"] for step in transforms if "filter" in step]
    roadmap = "Blitzy transformation roadmap"
    expected_filters = [
        f"datum.section === '{roadmap}' && datum.measure === 'effort' && datum.unit === 'person-hours' && (datum.approach === 'without' || datum.approach === 'with')",
        "indexof(['P1', 'P2', 'P3', 'P4'], datum.rollup_row) >= 0 && indexof(['Person-hours by phase and domain', 'Smaller phases', 'Technical governance'], datum.item) >= 0 && isValid(datum.milestone_id) && datum.milestone_id !== ''",
    ] if effort else [
        {"field": "section", "equal": roadmap}, {"field": "item", "equal": FINISH_ITEM},
        {"field": "measure", "equal": "finish"}, {"field": "approach", "oneOf": list(APPROACH_LABELS)},
    ]
    if filters != expected_filters or (effort and spec.get("facet", {}).get("row", {}).get("field") != "panel_title"):
        raise ValueError("comparison data must select the basis rows for both approaches and the correct panel")
    row_layer, (range_mark, range_encoding), (bar_mark, bar), (label_mark, label_encoding), (heading_mark, heading) = layers

    def x(field):
        return {"value": {"expr": f"datum.{field}"}}

    bar_end, low, high = ("bar_end", "range_start", "range_end") if effort else ("column_finish", "column_low", "column_high")
    coordinates = ((range_encoding, "x", x(low)), (range_encoding, "x2", x(high)),
                   (bar, "x", x("column_start")), (bar, "x2", x(bar_end)),
                   (label_encoding, "x", x("column_start")), (heading, "x", x("column_start")))
    require_projection(calculations, {bar_end: f"datum.column_start + {amount} * datum.span_scale",
                                      low: "datum.column_start + datum.range_low * datum.span_scale",
                                      high: "datum.column_start + datum.range_high * datum.span_scale"})
    if any(encoding.get(channel) != binding for encoding, channel, binding in coordinates):
        raise ValueError("comparison bars and range rules must plot the keyed value and both bounds")
    expected_bar_filter = f"{amount} > 0" if effort else f"{valid} && {amount} > 0"
    for mark, encoding, filter_ in (
        (range_mark, range_encoding, "datum.has_range && datum.range_high > datum.range_low"),
        (bar_mark, bar, expected_bar_filter),
        (label_mark, label_encoding, f"{valid} || datum.value === 'to be verified'"),
    ):
        filters = ([{"filter": "datum.layout_step === 0"}] if effort else []) + [{"filter": filter_}]
        if mark.get("transform") != filters:
            raise ValueError("range, bar and value marks must select the correct zero, resolved and unresolved rows")
    if (label_encoding.get("text", {}).get("field") != "fitted_label" or
            label_encoding.get("description", {}).get("field") != "mark_description" or label_mark.get("aria") is False or
            any(mark.get("aria") is not False or "description" in encoding
                for mark, encoding in ((bar_mark, bar), (range_mark, range_encoding)))):
        raise ValueError("only the value text may expose a basis row's accessible description")
    if (heading_mark.get("transform") != [{"aggregate": [], "groupby": ["approach_label", "column_start"]}] or
            heading.get("text", {}).get("field") != "approach_label" or
            any(channel.get("axis") is not None for _, encoding in layers for channel in encoding.values()
                if isinstance(channel, dict) and "axis" in channel) or
            any("field" in encoding.get("x", {}) for _, encoding in layers)):
        raise ValueError("comparison headings must be explicit text, not a layout axis")
    if row_layer[1].get("text", {}).get("field") != ("fitted_key" if effort else "milestone_display"):
        raise ValueError("visible row keys must carry their gate asterisk")
    title = spec.get("title", {})
    subtitle = " ".join(title.get("subtitle", []))
    if not LABEL_TOKEN.search(subtitle) or "* marks a gate" not in subtitle:
        raise ValueError("comparison subtitle must identify ESTIMATED values and explain the gate asterisk")
    if effort:
        if not all(note in subtitle for note in EFFORT_SUBTITLE_NOTES):
            raise ValueError("person-hours subtitle must explain which panels repeat or sit outside sized work")
        tooltips = [(field.get("field"), field.get("title")) for field in label_encoding.get("tooltip", [])]
        if ("label_value", "Expected") not in tooltips or ("unit", "Unit") not in tooltips:
            raise ValueError("person-hours value tooltip must show Expected and the basis Unit")
    opacity = bar.get("opacity", {})
    opacity_scale = opacity.get("scale", {})
    styles = opacity_scale.get("range", [])
    legend = opacity.get("legend", {})
    if (opacity_scale.get("domain") != {"unionWith": [LEGEND]} or opacity_scale.get("type") != "ordinal" or
            opacity.get("sort", "ascending") is not None or "values" in legend or "description" in legend):
        raise ValueError("legend must key planning estimates and only other statuses actually plotted")
    config = spec.get("config", {})
    for name, mark, encoding in (("bar", bar_mark, bar), ("range", range_mark, range_encoding)):
        if opacity_number(source_stroke_opacity(mark, encoding, config)) <= 0:
            raise ValueError(f"estimate {name} strokeOpacity must leave a visible stroke")
    legend_opacity = legend.get("symbolStrokeOpacity", config.get("legend", {}).get("symbolStrokeOpacity", 1))
    if opacity_number(legend_opacity) <= 0:
        raise ValueError(f"{LEGEND!r} legend symbolStrokeOpacity must leave a visible swatch")
    width = bar.get("strokeWidth", {})
    estimate_width = width.get("condition", {}).get("value", 0)
    other_width = width.get("value", 0)
    if (opacity.get("field") != "bar_style" or width.get("condition", {}).get("test") != "datum.evidence_term === 'ESTIMATED'" or
            len(styles) != 4 or not 0 < styles[0] < styles[1] <= 1 or len(set(styles[1:])) != 1 or
            not 0 < estimate_width < other_width or legend.get("symbolStrokeWidth") !=
            {"expr": f"datum.value === '{LEGEND}' ? {estimate_width} : {other_width}"}):
        raise ValueError("estimate bar and legend must use the same visibly distinct ESTIMATED opacity and stroke width")
    channel = "approach_label" if effort else "approach"
    stroke = bar.get("stroke" if effort else "color", {})
    dash_encoding = bar.get("strokeDash", {})
    colors, dashes = scale_values(stroke), scale_values(dash_encoding)
    by_approach = {}
    for approach, title in APPROACH_LABELS.items():
        key = title if effort else approach
        amber, blue = ("#8a4b08", "#175b9e") if effort else ("#8a5000", "#1d4e89")
        expected_dash = [1, 1] if approach == "without" else []
        expected_color = amber if approach == "without" else blue
        if (stroke.get("field") != channel or dash_encoding.get("field") != channel or
                paint(colors.get(key, "")) != expected_color or dashes.get(key) != expected_dash):
            raise ValueError(f"{title}: expected short dashed amber or solid blue by approach, independent of gate")
        by_approach[title] = expected_color, tuple(expected_dash)
    return {"opacity": str(styles[0]), "stroke-width": str(estimate_width),
            "other": {"opacity": str(styles[1]), "stroke-width": str(other_width)},
            "legend_stroke": paint(legend.get("symbolStrokeColor", "")), "approaches": by_approach}


def check_vega_source(spec, ordinal, effort):
    transforms = spec.get("transform", [])
    data = spec.get("data", {})
    if (data.get("url") != f"../{BASIS}" or data.get("format", {}).get("type") != "csv" or "values" in data or
            any("data" in node or ("transform" in node and "mark" not in node)
                for node in objects(spec) if node is not spec)):
        raise ValueError("schedule marks must read the shared basis CSV without local data or group overrides")
    calculations = {step["as"]: step["calculate"] for step in transforms if "calculate" in step}
    basis_fields = {"basis_id", "item", "section", "measure", "milestone_id", "domain", "unit", "approach", "conditional",
                    "rollup_row", "evidence_term", "value", "step_start", "step_end", *BOUNDS}
    if len(calculations) != sum("calculate" in step for step in transforms) or basis_fields & calculations.keys():
        raise ValueError("schedule calculations must not overwrite basis fields or earlier projections")
    layers = [(layer["mark"] | {"transform": layer.get("transform")}, encoding) for layer, encoding in vega_layers(spec)]
    if ordinal:
        return check_ordinal_source(transforms, calculations, layers)
    layout, *layers = layers
    if (layout[0].get("type") != "point" or layout[0].get("opacity") != 0 or
            layout[0].get("aria") is not False or layout[1].get("y", {}).get("axis") is not None):
        raise ValueError("comparison row spacing must not add visible or accessible marks or a layout axis")
    return check_comparison_source(spec, transforms, calculations, layers, effort)


def estimate_stroke_agrees(mark, style, visibility):
    return (visibility.property(mark, "stroke-width", "1", inherited=True) == style["stroke-width"] and
            opacity_number(visibility.property(mark, "opacity", "1")) == opacity_number(style["opacity"]))


def check_vega_legend(tree, style, visibility, ordinal, path, errors):
    entries = [group for group in svg_elements(tree, "role-legend-entry") if svg_text(group) == LEGEND]
    symbols = [symbol for entry in entries for group in svg_elements(entry, "role-legend-symbol") for symbol in group]
    texts = [text for entry in entries for text in entry.iter(SVG + "text") if svg_text(text) == LEGEND]
    channel = "fill" if ordinal else "stroke"
    if (len(entries) != 1 or len(symbols) != 1 or len(texts) != 1 or
            not visibility.shows(symbols[0], channel) or not visibility.shows(texts[0])):
        errors.append(f"{path}:1: expected one visible {LEGEND!r} legend text and swatch")
        return
    if style:
        swatch = symbols[0]
        color = paint(visibility.property(swatch, channel, inherited=True))
        agrees = color == style["fill" if ordinal else "legend_stroke"]
        if not swatch.get("d") or not agrees or (not ordinal and not estimate_stroke_agrees(swatch, style, visibility)):
            errors.append(f"{path}:1: {LEGEND!r} swatch does not match the estimate mark style")


def chart_xy(node):
    match = re.fullmatch(r"translate\(([^,]+),\s*([^)]+)\)", node.get("transform", ""))
    if not match:
        raise ValueError("missing SVG mark position")
    return tuple(map(finite, match.groups()))


def mark_counts(wanted, seen, path, kind, errors):
    for key in sorted(wanted.keys() | seen.keys()):
        if seen[key] != wanted.get(key, 0):
            errors.append(f"{path}:1: {key}: expected {wanted.get(key, 0)} {kind} mark(s), found {seen[key]}")


def check_ordinal_svg(tree, finishes, style, visibility, path, errors):
    groups = svg_elements(tree, "role-mark")
    if [group.get("class", "").split()[0] for group in groups] != ["mark-rule", "mark-symbol", *(["mark-text"] * 5)]:
        errors.append(f"{path}:1: unexpected ordinal mark layers")
        return
    anchors = {svg_text(node): chart_xy(node)[1] for node in groups[2] if visibility.shows(node)}
    seen = Counter()
    for index, group in enumerate(groups):
        for mark in group:
            text = svg_text(mark)
            aria = mark.get("aria-label", "")
            if index != 4:
                if (schedule_text(text) or re.fullmatch(NUMBER, text) or "finish with blitzy:" in aria.lower() or
                        (mark.tag == SVG + "text" and not aria.strip())):
                    errors.append(f"{path}:1: unexpected unkeyed ordinal schedule mark: {text!r}")
                continue
            if mark.tag != SVG + "text" or not visibility.shows(mark):
                errors.append(f"{path}:1: missing visible, milestone-keyed assisted finish for {text!r}")
                continue
            milestone = nearest(anchors, chart_xy(mark)[1], 14)
            row = finishes.get((milestone, "with"))
            seen[milestone] += 1
            loc = f"{path}:1: {milestone} with Blitzy"
            if not row:
                errors.append(f"{loc}: unexpected finish")
                continue
            unresolved = row["value"] == UNRESOLVED_MARK
            estimate = not unresolved and row["evidence_term"] == STATUS
            value = chart_value(row) if estimate else row["value"]
            if unresolved:
                label, detail = UNRESOLVED_MARK, f"unknown, {UNRESOLVED_MARK}"
            else:
                label = ("ESTIMATED finish " if estimate else "Finish ") + value
                status = f"{STATUS} ({LEGEND})" if estimate else row["evidence_term"]
                detail = f"{status}, {value} elapsed hours"
            name = f"{milestone}{ORDINAL_FINISH_SEPARATOR}{detail}"
            if text != label or not comparison_value_agrees(value, row):
                errors.append(f"{loc}: {row['basis_id']}: expected visible finish {label!r}, found {text!r}")
            if (aria != name or "aria-labelledby" in mark.attrib or mark.get("role") != "graphics-symbol" or
                    any(node.get("aria-hidden") == "true" for node in (mark, group))):
                errors.append(f"{loc}: {row['basis_id']}: expected accessible finish name {name!r}, found {aria!r}")
            style_key = "fill" if estimate else "other"
            if style and paint(visibility.property(mark, "fill", "black", inherited=True)) != style[style_key]:
                errors.append(f"{loc}: {row['basis_id']}: finish text does not use its evidence status style")
    mark_counts({mid: 1 for mid, approach in finishes if approach == "with"}, seen, path, "assisted finish label", errors)


def comparison_value_agrees(label, row):
    if row["evidence_term"] in {STATUS, "unknown"}:
        return chart_value_agrees(label, row, unit_suffix=row["item"] == FINISH_ITEM)
    return (row["evidence_term"] in {"measured", "inferred", "proposed"} and
            re.fullmatch(NUMBER, label) and "%" not in label and finite(label.replace(",", "")) == finite(row["value"]))


def comparison_spans(row):
    if row["value"] == UNRESOLVED_MARK:
        return False, False
    return (finite(row["value"]) > 0,
            row["evidence_term"] == STATUS and finite(row["high"]) > finite(row["low"]))


def check_plot_lengths(geometry, rows, path, errors):
    # One linear scale per panel, including across approaches and evidence terms.
    scale = None
    for key, (origin, marks) in geometry.items():
        row = rows[key]
        segments = []
        if "bar" in marks:
            x, width = marks["bar"]
            segments.extend((("bar start", x - origin, 0), ("bar length", width, finite(row["value"]))))
        if "range" in marks:
            low, high = finite(row["low"]), finite(row["high"])
            x, width = marks["range"]
            segments.extend((("range start", x - origin, low), ("range end", x + width - origin, high)))
        for part, distance, value in segments:
            if scale is None and value > 0 and distance > 0:
                scale = distance / value
            if abs(distance - value * (scale or 0)) > Decimal("0.00001") or (value > 0 and distance <= 0):
                errors.append(f"{path}:1: {key} {part} does not plot its keyed basis value or bounds")


def check_comparison_legend(tree, rows, style, visibility, path, errors):
    expected = {LEGEND, *(row["evidence_term"] for row in rows
                          if row["evidence_term"] != STATUS and comparison_spans(row)[0])}
    legends = svg_elements(tree, "role-legend")
    entries = [entry for group in svg_elements(tree, "role-legend-entry")
               for scope in svg_elements(group, "role-scope") for entry in scope]
    labels = [svg_text(entry) for entry in entries]
    if Counter(expected) != Counter(labels):
        errors.append(f"{path}:1: expected visible evidence keys {sorted(expected)}, found {labels}")
    if (len(legends) != 1 or legends[0].get("aria-hidden") == "true" or
            legends[0].get("aria-label", "").partition(": ")[2].split(", ") != labels):
        errors.append(f"{path}:1: accessible legend must announce exactly the visible evidence keys")
    for key, entry in zip(labels, entries, strict=True):
        symbols = [symbol for group in svg_elements(entry, "role-legend-symbol") for symbol in group]
        texts = list(entry.iter(SVG + "text"))
        if (len(symbols) != 1 or len(texts) != 1 or not symbols[0].get("d") or
                not visibility.shows(symbols[0], "stroke") or not visibility.shows(texts[0])):
            errors.append(f"{path}:1: expected one visible {key!r} legend text and swatch")
        elif style and (paint(visibility.property(symbols[0], "stroke", inherited=True)) != style["legend_stroke"] or
                        not estimate_stroke_agrees(symbols[0], style if key == LEGEND else style["other"], visibility)):
            errors.append(f"{path}:1: {key!r} swatch does not match its mark style")


def check_comparison_panel(groups, rows, style, visibility, effort, path, errors):
    expected_layers = ("layout", "keys", "ranges", "bars", "values", "headings")
    if len(groups) != len(expected_layers) or any(
            f"comparison_{name}_marks" not in group.get("class", "").split()
            for name, group in zip(expected_layers, groups, strict=True)):
        errors.append(f"{path}:1: unexpected comparison mark layers")
        return
    layout, *groups = groups
    if layout.get("aria-hidden") != "true" or any(visibility.shows(mark, "stroke") or visibility.shows(mark)
                                                  for mark in layout):
        errors.append(f"{path}:1: comparison row spacers must not be visible or accessible")
    columns = heading_columns([mark for mark in groups[4] if visibility.shows(mark)], errors)
    visible_keys = [mark for mark in groups[0] if visibility.shows(mark)]
    positions = {svg_text(mark): float(chart_xy(mark)[1]) for mark in visible_keys}
    row_labels = ({key: effort_label(row) for key, row in rows.items()} if effort else finish_labels(list(rows.values())))
    expected_keys = set(row_labels.values())
    if Counter(map(svg_text, visible_keys)) != Counter(expected_keys) or len(set(positions.values())) != len(positions):
        errors.append(f"{path}:1: missing, duplicate or unexpected comparison row keys")
    slots = {(row_labels[key], APPROACH_LABELS[row["approach"]]): key for key, row in rows.items()}
    geometry = {key: (Decimal(str(columns[approach])), {}) for (_, approach), key in slots.items() if approach in columns}
    for kind, group in zip(("range", "bar", "value label"), groups[1:4], strict=True):
        wanted = {key: 1 for key, row in rows.items() if kind == "value label" or comparison_spans(row)[kind == "range"]}
        seen = Counter()
        if kind != "value label" and group.get("aria-hidden") != "true":
            errors.append(f"{path}:1: decorative {kind} layer must be hidden from accessibility")
        for mark in group:
            slot = comparison_slot(mark, positions, columns, range_start=kind == "range")
            if (key := slots.get(slot)) is None:
                errors.append(f"{path}:1: unexpected unkeyed {kind} at {slot}")
                continue
            row = rows[key]
            loc = f"{path}:1: {key} {slot[1]} {kind}"
            seen[key] += 1
            if kind == "value label":
                text = svg_text(mark)
                scope = slot[0] if effort else slot[0].replace("*", "", 1)
                description = f"{key}, {row['item']}, {scope}, {slot[1]}: {text} {row['unit']}, {row['evidence_term']}"
                if (mark.tag != SVG + "text" or not visibility.shows(mark) or not comparison_value_agrees(text, row) or
                        mark.get("aria-label") != description or any(
                            node.get("aria-hidden") == "true" for node in (mark, group))):
                    errors.append(f"{loc}: expected a visible, complete keyed value and accessible name; found {text!r}")
                continue
            if mark.get("aria-label") is not None:
                errors.append(f"{loc}: decorative mark must not repeat a value's accessible name")
            length = finite(mark.get("x2", "0"))
            geometry[key][1][kind] = (chart_xy(mark)[0], length)
            if (mark.tag != SVG + "line" or length <= 0 or any(finite(mark.get(attr, "0")) != 0 for attr in ("x1", "y1", "y2")) or
                    not visibility.shows(mark, "stroke")):
                errors.append(f"{loc}: must render a positive horizontal line with a visible stroke")
            stroke = paint(visibility.property(mark, "stroke", inherited=True))
            if kind == "bar" and style:
                raw_dash = visibility.property(mark, "stroke-dasharray", "none", inherited=True)
                dash = () if raw_dash.lower() == "none" else tuple(map(finite, re.split(r"[\s,]+", raw_dash)))
                if ((stroke, dash) != style["approaches"].get(slot[1]) or not estimate_stroke_agrees(
                        mark, style if row["evidence_term"] == STATUS else style["other"], visibility)):
                    errors.append(f"{loc}: rendered style does not match evidence status and approach encoding")
            if kind == "range" and (stroke != "#46556a" or not estimate_stroke_agrees(
                    mark, {"opacity": "1", "stroke-width": "1"}, visibility)):
                errors.append(f"{loc}: expected a distinct, thin range stroke")
        mark_counts(wanted, seen, path, kind, errors)
    check_plot_lengths(geometry, rows, path, errors)


def check_vega_svg(tree, finishes, effort_rows, style, ordinal, effort, path, errors):
    visibility = SvgVisibility(tree)
    if ordinal:
        check_vega_legend(tree, style, visibility, ordinal, path, errors)
    else:
        check_comparison_legend(tree, effort_rows if effort else finishes.values(), style, visibility, path, errors)
        if svg_elements(tree, "role-axis"):
            errors.append(f"{path}:1: comparison chart must not expose a layout axis")
        width = finite(tree.get("width", "0"))
        view_box = tuple(map(finite, tree.get("viewBox", "").split()))
        if (not 0 < width <= 375 or view_box != (0, 0, width, finite(tree.get("height", "0"))) or
                any(opacity_number(visibility.property(text, "font-size", inherited=True).removesuffix("px")) < 11
                    for text in tree.iter(SVG + "text"))):
            errors.append(f"{path}:1: comparison chart must fit 375px at native size and use text of at least 11px")
    groups = svg_elements(tree, "role-mark")
    panels = [cell for group in svg_elements(tree, "cell") for cell in group] if effort else [tree]
    mark_text = {text for group in groups for text in group.iter(SVG + "text")}
    title_text = {text for group in svg_elements(tree, "role-title-subtitle") for text in group.iter(SVG + "text")}
    axis = {text for group in svg_elements(tree, "role-axis-label") for text in group.iter(SVG + "text")}
    if not ordinal:
        subtitle = normalized(" ".join(run.text for mark in title_text for run in mark.iter()
                                       if run.text and visibility.shows(run)))
        if not LABEL_TOKEN.search(subtitle) or "* marks a gate" not in subtitle:
            errors.append(f"{path}:1: missing visible ESTIMATED or gate annotation in the comparison subtitle")
        if effort and not all(note in subtitle for note in EFFORT_SUBTITLE_NOTES):
            errors.append(f"{path}:1: missing visible person-hours explanations for the detail panels")
    for text in tree.iter(SVG + "text"):
        if not visibility.shows(text) or text in mark_text:
            continue
        label = svg_text(text)
        # The comparison heading may describe the style, but must not supply unkeyed values.
        content = LABEL_TOKEN.sub("", label, count=1) if text in title_text else label
        if (schedule_text(content) or re.search(rf"\b{STATUS}\s*:?\s*{NUMBER}", label) or
                (text not in axis and re.fullmatch(NUMBER, content.strip()))):
            errors.append(f"{path}:1: unexpected unkeyed schedule text: {label!r}")
    if ordinal:
        check_ordinal_svg(tree, finishes, style, visibility, path, errors)
        return
    panel_count = Counter()
    panel_groups = set()
    for panel in panels:
        if effort:
            title = next((svg_text(group) for group in svg_elements(panel, "role-title-text")), "")
            item = EFFORT_PANELS.get(title)
            if not item:
                errors.append(f"{path}:1: unknown effort panel {title!r}")
                continue
            rows = [row for row in effort_rows if row["item"] == item]
            panel_count[title] += 1
        else:
            rows = finishes.values()
        local_groups = svg_elements(panel, "role-mark")
        panel_groups.update(local_groups)
        check_comparison_panel(local_groups, {row["basis_id"]: row for row in rows}, style, visibility, effort, path, errors)
    if effort:
        mark_counts(dict.fromkeys(EFFORT_PANELS, 1), panel_count, path, "effort panel", errors)
    if set(groups) != panel_groups:
        errors.append(f"{path}:1: unexpected comparison marks outside the keyed panels")


def check_charts(root, finishes, errors):
    try:
        fields = "basis_id item approach milestone_id domain conditional unit value low expected high evidence_term"
        effort_rows = [row for _, row in csv_rows(root, BASIS, fields)
                       if row["item"] in EFFORT_PANELS.values() and row["approach"] in APPROACH_LABELS]
    except (OSError, UnicodeError, csv.Error, ValueError) as exc:
        errors.append(f"{BASIS}:1: cannot read chart rows: {exc}")
        return
    for name in CHARTS:
        path = f"charts/{name}"
        mermaid = name.endswith(".mmd")
        ordinal = name.startswith("5-milestone-sequence.")
        effort = name.startswith("5-person-hours.")
        style = None
        try:
            source = (root / path).read_text(encoding="utf-8")
            if mermaid:
                check_phase_source(source, finishes, path, errors)
            else:
                style = check_vega_source(json.loads(source), ordinal, effort)
        except (OSError, ValueError, InvalidOperation, KeyError, TypeError, AttributeError) as exc:
            errors.append(f"{path}:1: {exc}")
        path = f"charts/{name.split('.')[0]}.svg"
        try:
            tree = ElementTree.parse(root / path).getroot()
            if mermaid:
                check_phase_svg(tree, finishes, path, errors)
            else:
                check_vega_svg(tree, finishes, effort_rows, style, ordinal, effort, path, errors)
        except (OSError, ElementTree.ParseError, InvalidOperation, ValueError, KeyError) as exc:
            errors.append(f"{path}:1: {exc}")


SUMMARY = "5-run-summary.txt"
SWING_SECTION = "Codebase boundary and benchmark"
SWING_HEADER = ["Assumption ID", "Assumption", "Approach", "Change in total"]
SWING_UNITS = ("person-hours", "elapsed hours")
SWING_UNIT = "|".join(SWING_UNITS)
SWING_TOTALS = {
    ("without", "person-hours"): "SB-029",
    ("without", "elapsed hours"): "SB-028",
    ("with", "person-hours"): "SB-044",
    ("with", "elapsed hours"): "SB-043",
}
SUMMARY_NUMBER = NUMBER.removesuffix("%?")
UNRESOLVED_REASON = re.compile(
    r"(?:Unavailable input: (?:without|with|both) / [a-z_]+ / .+\.|Undefined result: .+ is zero\.)"
)


def report_section(root, name, title, errors, *, underlined=False):
    try:
        lines = (root / name).read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeError) as exc:
        errors.append(f"{name}:1: {exc}")
        return None
    if underlined:
        headings = ((i, text) for i, text in enumerate(lines[:-1])
                    if text.strip() and re.fullmatch(r"=+", lines[i + 1]))
    else:
        headings = ((i, text[3:]) for i, text in enumerate(lines) if text.startswith("## "))
    for index, heading in headings:
        if heading == title:
            stop, _ = next(headings, (len(lines), ""))
            start = index + (2 if underlined else 1)
            return index + 1, list(enumerate(lines[start:stop], start + 1))
    errors.append(f"{name}:1: missing {title!r} section")
    return None


def join_names(names):
    if not names:
        return "none"
    if len(names) == 1:
        return names[0]
    return f"{', '.join(names[:-1])} and {names[-1]}"


def summary_intro(basis, unresolved):
    counts = Counter(row["approach"] for row in basis.values() if row["evidence_term"] == STATUS)
    count = len(unresolved)
    if count:
        subject = "row still reads" if count == 1 else "rows still read"
        resolution = f"{count} {subject} `{UNRESOLVED_MARK}`."
    else:
        resolution = f"No row still reads `{UNRESOLVED_MARK}`."
    fixed = len(basis) - counts.total() - count
    return (f"{'' if count else 'None. '}Of the {len(basis)} rows in `{BASIS}`, {counts.total()} are `{STATUS}`: "
            f"{counts['without']} without Blitzy, {counts['with']} with Blitzy and {counts['both']} for net compression. "
            f"{resolution} The other {fixed} rows hold unchanged counts and sequence steps.")


def summary_value(row, *, unit=True, approach=""):
    suffix = f" {approach} Blitzy" if approach else ""
    if row["value"] == UNRESOLVED_MARK:
        return UNRESOLVED_MARK + suffix
    return f"{row['value']}{' ' + row['unit'] if unit else ''}{suffix} ({row['low']} to {row['high']})"


def label_summary_values(*values):
    displayed = list(values)
    for index, text in enumerate(displayed):
        if not text.startswith(UNRESOLVED_MARK):
            displayed[index] = f"{STATUS} {text}"
            break
    return displayed


def comparable_summary(text):
    # Compare numbers by value without treating the suffix of a milestone ID as a number.
    parts = re.split(rf"(?<![\w.-])({SUMMARY_NUMBER})(?!\w|\.\d)", text)
    return [finite(part.replace(",", "")) if i % 2 else part for i, part in enumerate(parts)]


def check_summary(root, basis, assumptions, ranked, errors, *, unavailable=frozenset()):
    section = report_section(root, SUMMARY, "Unresolved schedule values", errors, underlined=True)
    if section is None:
        return
    heading, lines = section
    unresolved = {sid: row["assumption"] for sid, row in basis.items() if row["value"] == UNRESOLVED_MARK}
    read = set()
    intro_line, intro = next(((line, text) for line, text in lines if text.strip()), (heading, ""))
    read.add(intro_line)
    expected = summary_intro(basis, unresolved)
    if intro != expected:
        errors.append(f"{SUMMARY}:{intro_line}: schedule counts disagree with {BASIS}; expected {expected!r}")

    def check_entry(prefix, expected, source, *, numbers=False):
        matches = [(line, text) for line, text in lines if text.startswith(prefix)]
        if not matches:
            errors.append(f"{SUMMARY}:{heading}: missing {prefix.removeprefix('- ').rstrip(':')!r} entry")
            return
        for i, (line, text) in enumerate(matches):
            read.add(line)
            if i:
                errors.append(f"{SUMMARY}:{line}: duplicate {prefix.removeprefix('- ').rstrip(':')!r} entry")
            if (comparable_summary(text) != comparable_summary(expected) if numbers else text != expected):
                errors.append(f"{SUMMARY}:{line}: entry disagrees with {source}; expected {expected!r}")

    ids = sorted(assumptions)
    id_range = f"{ids[0]} to {ids[-1]}" if len(ids) > 1 else join_names(ids)
    assumption_entry = f"- Assumptions: `{ASSUMPTIONS}` holds {id_range}"
    if ids:
        bounds = "a range or unknown status" if any(row["status"] == "unknown" for row in assumptions.values()) else "a range"
        assumption_entry += f", each with {bounds}, a unit, a basis and its evidence."
    else:
        assumption_entry = f"- Assumptions: `{ASSUMPTIONS}` holds no assumption rows."
    assumption_entry += (f" The bases are counts from this package and stated engineering judgment. "
                         f"`{ESTIMATOR}` computes every estimated row from that table.")
    check_entry("- Assumptions:", assumption_entry, ASSUMPTIONS)

    for approach, ids in (("without", ("SB-028", "SB-029", "SB-030")),
                          ("with", ("SB-043", "SB-044", "SB-045"))):
        elapsed, effort, staffing = label_summary_values(*(summary_value(basis[sid]) for sid in ids))
        prefix = f"- Full codebase, {approach} Blitzy:"
        expected = f"{prefix} {elapsed}, {effort} and peak staffing of {staffing}."
        check_entry(prefix, expected, ", ".join(ids), numbers=True)

    first_without, first_with = basis["SB-157"], basis["SB-158"]
    # State the shared elapsed-hours unit and label at the first available number.
    without, assisted = label_summary_values(
        summary_value(first_without, approach="without"),
        summary_value(first_with, approach="with", unit=first_without["value"] == UNRESOLVED_MARK),
    )
    prefix = "- First project, through M-03:"
    check_entry(prefix, f"{prefix} {without} and {assisted}.", "SB-157 and SB-158", numbers=True)

    compression, = label_summary_values(summary_value(basis["SB-162"], unit=False))
    prefix = "- Net compression of elapsed time for the full codebase:"
    expected = (f"{prefix} {compression}. "
                "Low and high set each input to the end that lowers or raises the result, so the ranges are wide "
                "and compression can be negative.")
    check_entry(prefix, expected, "SB-162", numbers=True)

    if ranked is not None:
        person, elapsed = (
            UNRESOLVED_MARK if all((approach, unit) in unavailable for approach in APPROACH_LABELS)
            else join_names([sid for sid, *_ in ranked[unit]])
            for unit in SWING_UNITS
        )
        prefix = "- Assumptions that move the totals most, largest swing first within each unit:"
        expected = (f"{prefix} {person} for person-hours; {elapsed} for elapsed hours. "
                    f"{SWING_SECTION} in Document 5 gives each swing.")
        check_entry(prefix, expected, f"{ESTIMATOR} --sensitivity")

    seen = set()
    for line, text in lines:
        if match := re.fullmatch(r"- (SB-\d+): (.+)", text):
            sid, reason = match.groups()
            if sid in seen or reason != unresolved.get(sid) or not UNRESOLVED_REASON.fullmatch(reason):
                errors.append(f"{SUMMARY}:{line}: {sid}: unexpected, duplicate or stale unresolved reason; "
                              f"expected {unresolved.get(sid)!r} from {BASIS}")
            seen.add(sid)
        elif line not in read:
            if text.startswith("- Status:"):
                text = text.replace(f"evidence term `{STATUS}`", "evidence term", 1)
            for chart in CHARTS:
                text = text.replace(f"`{chart.split('.')[0]}`", "")
            if LABEL_TOKEN.search(text) or BARE_AMOUNT.search(text) or UNRESOLVED_MARK in text:
                errors.append(f"{SUMMARY}:{line}: unexpected estimate or unresolved value outside the keyed entries")
    for sid in sorted(unresolved.keys() - seen):
        errors.append(f"{SUMMARY}:{intro_line}: missing unresolved reason '- {sid}: {unresolved[sid]}' from {BASIS}")


def sensitivity_swings(root, assumptions, basis, loc, errors):
    try:
        result = run_estimator(root, "--sensitivity")
    except (OSError, UnicodeError, subprocess.TimeoutExpired) as exc:
        errors.append(f"{loc}: cannot recompute assumption swings: {exc}")
        return None
    if result.returncode:
        detail = (result.stderr or result.stdout).strip() or f"exit status {result.returncode}"
        errors.append(f"{loc}: estimator --sensitivity: {detail}")
        return None

    groups, unavailable, with_swings = set(), set(), set()
    ranked = {unit: [] for unit in SWING_UNITS}
    ids = set()
    approach = unit = ""
    for line, text in enumerate(result.stdout.splitlines(), 1):
        header = re.fullmatch(
            rf"(without|with): swing in total ({SWING_UNIT}), low to high with other assumptions at expected", text,
        )
        if header and header.groups() not in groups:
            approach, unit = header.groups()
            groups.add((approach, unit))
            continue
        group = approach, unit
        unavailable_prefix = f"  {UNRESOLVED_MARK}: "
        if (group in groups and group not in unavailable and group not in with_swings
                and text.startswith(unavailable_prefix)
                and UNRESOLVED_REASON.fullmatch(text.removeprefix(unavailable_prefix))):
            unavailable.add(group)
            continue
        if match := re.fullmatch(rf"  (SA-\d{{2}}): ({SUMMARY_NUMBER}) ({SWING_UNIT}) \(([a-z_]+): (.+)\)", text):
            sid, amount, observed_unit, name, scope = match.groups()
            row = assumptions.get(sid)
            if (group not in unavailable and unit == observed_unit and row and row["status"] == STATUS
                    and (sid, unit) not in ids
                    and (row["approach"], row["name"], row["applies_to"]) == (approach, name, scope)):
                ranked[unit].append((sid, approach, finite(amount.replace(",", ""))))
                ids.add((sid, unit))
                with_swings.add(group)
                continue
        errors.append(f"{loc}: unexpected estimator --sensitivity output on line {line}: {text!r}")
        return None
    if groups != SWING_TOTALS.keys():
        errors.append(f"{loc}: estimator --sensitivity did not report both approaches for both units")
        return None
    for group, sid in SWING_TOTALS.items():
        if sid not in basis or (basis[sid]["value"] == UNRESOLVED_MARK) != (group in unavailable):
            errors.append(f"{loc}: estimator --sensitivity availability for {' / '.join(group)} disagrees with {sid}")
            return None
    return {unit: sorted(rows, key=lambda row: (row[2].copy_negate(), row[0])) for unit, rows in ranked.items()}, unavailable


def swing_description(row):
    if row["name"] == "streams":
        return f"Parallel streams for {join_names(row['applies_to'].split(';'))}"
    return {"effort_per_file": "Effort per affected file",
            "elapsed_per_file": "One-stream elapsed time per affected file"}.get(row["name"], "")


def swing_cells(text):
    text = text.strip()
    if text.startswith("|") and text.endswith("|"):
        return [markdown_visible(cell) for cell in re.split(r"(?<!\\)\|", text[1:-1])]
    return []


def check_sensitivity(root, assumptions, basis, errors):
    section = report_section(root, DOC, SWING_SECTION, errors)
    if section is None:
        return None
    heading, lines = section
    headers = [i for i, (_, text) in enumerate(lines) if swing_cells(text) == SWING_HEADER]
    if len(headers) != 1:
        loc = lines[headers[1]][0] if headers else heading
        errors.append(f"{DOC}:{loc}: expected one ranked assumption table in {SWING_SECTION}")
        return None
    start = headers[0]
    loc = f"{DOC}:{lines[start][0]}"
    table = []
    for line, text in lines[start + 1:]:
        cells = swing_cells(text)
        if not cells:
            break
        if line == lines[start][0] + 1:
            if len(cells) != len(SWING_HEADER) or not all(re.fullmatch(r":?-+:?", cell) for cell in cells):
                errors.append(f"{DOC}:{line}: missing ranked assumption table separator")
            else:
                continue
        table.append((line, cells))
    swings = sensitivity_swings(root, assumptions, basis, loc, errors)
    if swings is None:
        return None
    ranked, unavailable = swings
    minimum = min(3, sum(map(len, ranked.values())))
    if not minimum <= len(table) <= 6:
        errors.append(f"{loc}: expected {minimum} to six ranked assumptions, found {len(table)}")
    # At most two inputs affect total effort. List those, then fill the remaining slots with the largest elapsed swings.
    ranked["elapsed hours"] = ranked["elapsed hours"][:max(0, len(table) - len(ranked["person-hours"]))]
    expected = [(sid, approach, amount, unit) for unit in SWING_UNITS for sid, approach, amount in ranked[unit]]
    if len(expected) != len(table):
        errors.append(f"{loc}: expected {len(expected)} ranked rows from {ESTIMATOR} --sensitivity, found {len(table)}")
    for (line, cells), (sid, approach, amount, unit) in zip(table, expected):
        rounded = f"{amount:.2f}"
        description = swing_description(assumptions[sid])
        label = APPROACH_LABELS[approach]
        match = re.fullmatch(rf"{STATUS} ({SUMMARY_NUMBER}) ({SWING_UNIT})", cells[3]) if len(cells) == 4 else None
        if (not match or not description or cells[:3] != [sid, description, label]
                or (finite(match[1].replace(",", "")), match[2]) != (finite(rounded), unit)):
            errors.append(f"{DOC}:{line}: expected ranked swing {sid} | {description} | {label} | {STATUS} {rounded} {unit}")
    return ranked, unavailable


def check_summary_and_sensitivity(root, errors):
    data = {}
    for name, key, fields in (
        (BASIS, "basis_id", "basis_id approach assumption value low high unit evidence_term"),
        (ASSUMPTIONS, "assumption_id", "assumption_id approach name applies_to status"),
    ):
        try:
            rows = {}
            for line, row in csv_rows(root, name, fields):
                if row[key] in rows:
                    errors.append(f"{name}:{line}: duplicate {key} {row[key]!r}")
                    return
                rows[row[key]] = row
        except (OSError, UnicodeError, csv.Error, ValueError) as exc:
            errors.append(f"{name}:1: cannot validate schedule summaries: {exc}")
            return
        data[name] = rows
    swings = check_sensitivity(root, data[ASSUMPTIONS], data[BASIS], errors)
    ranked, unavailable = swings if swings is not None else (None, frozenset())
    try:
        check_summary(root, data[BASIS], data[ASSUMPTIONS], ranked, errors, unavailable=unavailable)
    except KeyError as exc:
        errors.append(f"{BASIS}:1: missing schedule summary basis row {exc}")


def check_placement(root, errors):
    allowed = {BASIS, ASSUMPTIONS, DOC, "5-run-summary.txt"}
    allowed.update(f"charts/{name}" for name in CHARTS)
    allowed.update(f"charts/{name.split('.')[0]}.svg" for name in CHARTS)
    inputs = sorted({*root.glob("*.md"), *root.glob("*.txt"), *root.glob("data/*"), *root.glob("charts/*")})
    for path in inputs:
        name = path.relative_to(root).as_posix()
        if name in allowed or path.suffix not in {".md", ".txt", ".csv", ".json", ".mmd", ".svg"} or not path.is_file():
            continue
        try:
            for line, text in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                if PLACEMENT.search(text) or (path.suffix in {".md", ".txt", ".mmd"} and BARE_RANGE.search(text)):
                    errors.append(f"{name}:{line}: schedule estimate outside permitted locations")
        except (OSError, UnicodeError) as exc:
            errors.append(f"{name}:1: {exc}")


def compact_pdf_text(text):
    return re.sub(r"\s+", "", text)


def blank_spans(text, spans):
    # Retain line and page offsets for diagnostics without fusing surrounding text.
    for start, end in sorted(spans, reverse=True):
        text = text[:start] + re.sub(r"[^\n\f]", " ", text[start:end]) + text[end:]
    return text


def pdf_location(text, offset):
    return f"{PDF}:page {text.count(chr(12), 0, offset) + 1}"


def pdf_figure_spans(root, text, figures, errors):
    offsets = [i for i, char in enumerate(text) if not char.isspace()]
    compact = "".join(text[i] for i in offsets)
    spans = []
    captions = {}
    for name, caption in figures.items():
        caption_text = compact_pdf_text(caption)
        start = compact.find(caption_text)
        if start < 0 or not caption_text:
            errors.append(f"{PDF}:1: missing caption for charts/{name}")
            continue
        caption_start, caption_end = offsets[start], offsets[start + len(caption_text) - 1] + 1
        captions[name] = caption_start
        spans.append((caption_start, caption_end))
        try:
            tree = ElementTree.parse(root / "charts" / name)
        except (OSError, ElementTree.ParseError) as exc:
            errors.append(f"charts/{name}:1: cannot reconcile figure in {PDF}: {exc}")
            continue
        labels = [normalized(" ".join(element.itertext()))
                  for element in tree.iter("{http://www.w3.org/2000/svg}text")]
        edges = []
        if name == PHASE_FIGURE:
            # Mermaid's edge counts may extract in a different order than its SVG elements.
            edges = [label for label in labels if re.fullmatch(r"\d+ pairs?", label)]
            labels = [label for label in labels if label not in edges]
        figure = compact_pdf_text(" ".join(labels))
        position = compact.find(figure, start + len(caption_text))
        if not figure or position < 0:
            errors.append(f"{pdf_location(text, caption_start)}: charts/{name} text or keyed values differ from the SVG")
            continue
        figure_start, figure_end = offsets[position], offsets[position + len(figure) - 1] + 1
        spans.append((figure_start, figure_end))
        if edges:
            counts = re.search(r"(?:\b\d+\s+pairs?\s*)+\Z", text[caption_end:figure_start])
            if not counts or Counter(map(normalized, re.findall(r"\b\d+\s+pairs?", counts[0]))) != Counter(edges):
                errors.append(f"{pdf_location(text, figure_start)}: charts/{name} work-item pair counts differ from the SVG")
            else:
                spans.append((caption_end + counts.start(), figure_start))
    return spans, captions


def check_pdf_section(text, start, end, section, lines, errors):
    body = text[start:end]
    visible = blank_spans(body, (match.span() for match in CITATION.finditer(body)))
    compact = compact_pdf_text(visible)
    cursor = 0
    for line, source in lines:
        if not (LABEL_TOKEN.search(source) or re.search(UNVERIFIED_DISPLAY, source)):
            continue
        # Compare the complete visible row or sentence to retain its approach,
        # milestone or role, and require the working-week assumption citation.
        display = compact_pdf_text(CITATION.sub(" ", source).replace("|", ""))
        position = compact.find(display, cursor)
        if position < 0 or (source.startswith(WORKING_WEEK_PREFIX) and
                            compact_pdf_text(source) not in compact_pdf_text(body)):
            errors.append(f"{pdf_location(text, start)}: {section}: estimate or its context differs from {DOC}:{line}")
            break
        cursor = position + len(display)

    expected = [match[0] for _, source in lines
                for match in PDF_VALUE_TOKEN.finditer(without_permitted_durations(CITATION.sub(" ", source)))]
    displayed = list(PDF_VALUE_TOKEN.finditer(without_permitted_durations(visible)))
    for i in range(max(len(expected), len(displayed))):
        wanted = normalized(expected[i]) if i < len(expected) else "end of section"
        if i < len(displayed):
            found = normalized(displayed[i][0])
            location = pdf_location(text, start + displayed[i].start())
        else:
            found = "end of section"
            location = pdf_location(text, start)
        if found != wanted:
            errors.append(f"{location}: {section}: unexpected, missing or unlabeled quantity; "
                          f"expected {wanted!r}, found {found!r}")
            break


def check_pdf(root, publication, errors):
    paths, failures = pdf_inventory(root)
    errors.extend(failures)
    deadline = monotonic() + PDF_EXTRACTION_TIMEOUT
    pages = None
    for path in sorted(paths, key=lambda path: (path.name != PDF, path.name)):
        try:
            extracted = page_text(path, deadline=deadline)
        except PdfExtractionTimeout as exc:
            errors.append(str(exc))
            return
        except ValueError as exc:
            errors.append(str(exc))
            continue
        if path.name == PDF:
            pages = extracted
            continue
        for page, text in enumerate(extracted, 1):
            if PLACEMENT.search(normalized(text)) or BARE_RANGE.search(normalized(text)):
                errors.append(f"{path.name}:page {page}: schedule estimate outside permitted locations")
    if pages is None:
        return
    sections, figures, reference = publication
    # PDFium extracts discretionary hyphens and may join adjacent table cells.
    text = "\n\f\n".join("\n".join(page.splitlines()) for page in pages)
    text = PDF_FOOTER.sub("", text).translate(str.maketrans({"\u00ad": "", "\x02": "-", "’": "'", "“": '"', "”": '"'}))
    figure_spans, captions = pdf_figure_spans(root, text, figures, errors)
    disclosure = re.compile(r"\s+".join(map(re.escape, DISCLOSURE.split())))
    statements = list(disclosure.finditer(text))
    label = LABEL_TOKEN.search(text)
    first_estimate = min([*captions.values(), label.start() if label else len(text)])
    if len(statements) != 1:
        errors.append(f"{PDF}:1: expected exactly one canonical schedule disclosure, found {len(statements)}")
    if statements and statements[0].end() > first_estimate:
        errors.append(f"{pdf_location(text, first_estimate)}: first schedule figure or estimate precedes its disclosure")
    spans = figure_spans + [statement.span() for statement in statements]
    if reference:
        references = list(re.finditer(r"\s+".join(map(re.escape, reference.split())), text))
        if len(references) != 1:
            errors.append(f"{PDF}:1: expected one schedule disclosure cross-reference")
        spans.extend(match.span() for match in references)
    body = blank_spans(text, spans)
    if match := DISCLOSURE_CLAIM.search(body):
        errors.append(f"{pdf_location(text, match.start())}: altered, repeated or contradictory schedule disclosure")

    headings = re.compile(r"(?m)^(" + "|".join(map(re.escape, sections)) + r")[ \t]*$") if sections else None
    boundaries = list(headings.finditer(body)) if headings else []
    audited = []
    for i, heading in enumerate(boundaries):
        section = heading[1]
        if section in SECTIONS or section == SEQUENCING:
            end = boundaries[i + 1].start() if i + 1 < len(boundaries) else len(body)
            if (section == SEQUENCING and statements and
                    not heading.end() <= statements[0].start() < captions.get(PHASE_FIGURE, end) < end):
                errors.append(f"{pdf_location(text, statements[0].start())}: schedule disclosure must precede "
                              f"the phase-sequence figure in {SEQUENCING}")
            check_pdf_section(body, heading.end(), end, section, sections[section], errors)
            audited.append((heading.end(), end))
    missing = ((SECTIONS | {SEQUENCING}) & sections.keys()) - {match[1] for match in boundaries}
    for section in sorted(missing):
        errors.append(f"{PDF}:1: missing section {section}")

    # The section audit accounts for every number there, including fixed counts and
    # ordinal steps. Outside those sections only schedule-shaped quantities are relevant.
    rest = blank_spans(body, audited)
    rest = blank_spans(rest, (match.span() for match in CITATION.finditer(rest)))
    rest = without_permitted_durations(rest)
    if match := SCHEDULE_AMOUNT.search(rest) or PLACEMENT.search(rest):
        errors.append(f"{pdf_location(text, match.start())}: unexpected or unlabeled schedule quantity {match[0]!r}")


def run(root: Path) -> list[str]:
    errors = []
    alternate_reasons = set()
    try:
        finishes = check_data(root, errors, alternate_reasons)
    except (OSError, UnicodeError, csv.Error, ValueError) as exc:
        errors.append(f"{BASIS}:1: cannot read schedule data: {exc}")
    else:
        check_charts(root, finishes, errors)
    check_reproduction(root, errors, alternate_reasons)
    try:
        expected = check_prose(root, errors)
    except (OSError, UnicodeError) as exc:
        errors.append(f"{DOC}:1: {exc}")
    else:
        check_pdf(root, expected, errors)
    check_summary_and_sensitivity(root, errors)
    check_placement(root, errors)
    return errors
