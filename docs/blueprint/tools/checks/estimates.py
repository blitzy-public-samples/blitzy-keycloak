"""Verify estimate provenance and labels in the schedule's published artifacts."""

import csv
import json
import os
import re
import subprocess
import sys
from collections import Counter
from decimal import Decimal, InvalidOperation
from pathlib import Path
from xml.etree import ElementTree

TITLE = "Schedule estimate reproduction, traceability and labels"
BASIS = "data/5-schedule-basis.csv"
ASSUMPTIONS = "data/5-schedule-assumptions.csv"
DOC = "5-implementation-plan.md"
PDF = "5-implementation-plan.pdf"
SUMMARY = "5-run-summary.txt"
SUMMARY_SECTION = "Unresolved schedule values"
# Each summary entry quotes these basis rows, in this order and wording.
SUMMARY_ENTRIES = {
    "- Full codebase, without Blitzy:": {
        "SB-028": "{} elapsed hours", "SB-029": "{} person-hours", "SB-030": "peak staffing of {} full-time equivalents",
    },
    "- Full codebase, with Blitzy:": {
        "SB-043": "{} elapsed hours", "SB-044": "{} person-hours", "SB-045": "peak staffing of {} full-time equivalents",
    },
    "- First project, through M-03:": {"SB-053": "{} elapsed hours without Blitzy", "SB-054": "{} with Blitzy"},
    "- Net compression of elapsed time for the full codebase:": {"SB-162": "{}"},
}
SWING_HEADER = "| Assumption ID | Assumption | Approach | Change in total |"
SWING_UNITS = ("person-hours", "elapsed hours")
ESTIMATOR = "tools/estimate_schedule.py"
SECTIONS = {
    "Codebase boundary and benchmark", "Without Blitzy roadmap (traditional GSI delivery)",
    "Blitzy transformation roadmap", "First project scope",
}
CHARTS = ("5-phase-sequence.mmd", "5-milestone-sequence.vl.json", "5-milestone-finish.vl.json", "5-person-hours.vl.json")
# The basis items and approaches whose ranges each Vega-Lite figure prints.
CHART_VALUES = {
    "5-milestone-sequence.vl.json": ({"Milestone finish comparison"}, {"with"}),
    "5-milestone-finish.vl.json": ({"Milestone finish comparison"}, {"with", "without"}),
    "5-person-hours.vl.json": ({"Person-hours by phase and domain", "Smaller phases", "Technical governance"}, {"with", "without"}),
}
LEGEND = "planning estimate"
STATUS = "ESTIMATED"
STATUSES = {STATUS, "measured", "inferred", "proposed", "unknown"}
BOUNDS = ("low", "expected", "high")
NUMBER = r"[-+]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?%?"
RANGE = rf"({NUMBER})\s+\(({NUMBER})\s+to\s+({NUMBER})\)"
LABELED = re.compile(rf"\b{STATUS}\s+(?:{RANGE}|{NUMBER}(?![\d.,]))")
BARE_RANGE = re.compile(rf"(?<![\w.]){RANGE}")
UNIT_HEADER = re.compile(r"\b(?:person[- ]hours?|elapsed(?: time| hours?)?|staffing|full[- ]time equivalents?|FTEs?)\b", re.IGNORECASE)
QUANTITY = re.compile(
    rf"(?<![\w.-])(?:{NUMBER}|zero|one|two|three|four|five|six|seven|eight|nine|ten)"
    r"(?:\s+|[-–])(?:(?:person|engineer)[- ](?:hours?|days?|weeks?)|"
    r"(?:scheduled\s+)?(?:working\s+)?(?:elapsed\s+)?(?:h|hours?|hrs?|minutes?|days?|weeks?|months?|years?)|"
    r"full[- ]time equivalents?|FTEs?|staff(?: members?)?|engineers?)\b", re.IGNORECASE,
)
PLACEMENT = re.compile(rf"\b(?:{STATUS}\b|(?i:planning estimates?\b|to be verified\b|estimated\s+{NUMBER}))")
LABEL_TOKEN = re.compile(rf"\b{STATUS}\b")
PHASE_NODE = re.compile(r'^[ \t]*\w+\["([^"\n]+)"\]', re.MULTILINE)
MILESTONE = re.compile(r"\bM-\d{2}\b")
PDF_READER = """
import json
import sys
from pypdfium2 import PdfDocument

documents = {}
for path in sys.argv[1:]:
    pages = []
    doc = PdfDocument(path)
    try:
        for page in doc:
            try:
                text = page.get_textpage()
                try:
                    pages.append(text.get_text_bounded())
                finally:
                    text.close()
            finally:
                page.close()
    finally:
        doc.close()
    documents[path] = pages
print(json.dumps(documents))
"""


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


def check_data(root, errors):
    assumptions = {}
    for line, row in csv_rows(root, ASSUMPTIONS, "assumption_id approach name low expected high status basis evidence"):
        sid = row["assumption_id"]
        loc = f"{ASSUMPTIONS}:{line}: {sid}"
        if not re.fullmatch(r"SA-\d{2}", sid) or sid in assumptions:
            errors.append(f"{loc}: invalid or duplicate assumption ID")
        assumptions[sid] = line, row
        if row["status"] != STATUS or not row["basis"].strip() or not row["evidence"].strip():
            errors.append(f"{loc}: assumption requires ESTIMATED status, a basis and evidence")
        ordered([row[bound] for bound in BOUNDS], loc, errors)
    used = set()
    finishes = {}
    fields = "basis_id section item approach measure milestone_id value low expected high evidence_term assumption assumption_ids"
    for line, row in csv_rows(root, BASIS, fields):
        loc = f"{BASIS}:{line}: {row['basis_id']}"
        value, status = row["value"], row["evidence_term"]
        if not value.strip():
            errors.append(f"{loc}: schedule value is empty")
        if status not in STATUSES:
            errors.append(f"{loc}: invalid evidence status {status!r}")
        if row["section"] not in SECTIONS:
            errors.append(f"{loc}: basis row is outside the four schedule sections")
        if value == "to be verified":
            if row["assumption"].strip().rstrip(".").lower() in {"", "to be verified", "unknown"}:
                errors.append(f"{loc}: to be verified requires a reason in assumption")
            if status != "unknown":
                errors.append(f"{loc}: to be verified requires unknown evidence status")
        values = [row[bound] for bound in BOUNDS]
        refs = row["assumption_ids"]
        if status == STATUS:
            ordered(values, loc, errors, keyed=row["item"] in {"Effort split by role", "Parallel streams"})
            if value != row["expected"]:
                errors.append(f"{loc}: value must equal expected")
            if not refs.strip():
                errors.append(f"{loc}: ESTIMATED row requires at least one assumption ID")
            else:
                for sid in refs.split(";"):
                    if sid not in assumptions:
                        errors.append(f"{loc}: unknown assumption ID {sid!r}")
                    else:
                        used.add(sid)
        elif any(values) or refs:
            errors.append(f"{loc}: bounds and assumption IDs require ESTIMATED evidence status")
        if row["measure"] == "finish":
            finishes[row["milestone_id"], row["approach"]] = row
    for sid, (line, row) in assumptions.items():
        if sid not in used and (row["approach"], row["name"]) != ("both", "working_week"):
            errors.append(f"{ASSUMPTIONS}:{line}: {sid} is unreferenced and does not define the clock")
    return finishes


def check_reproduction(root, errors):
    try:
        result = subprocess.run([sys.executable, str(root.resolve() / ESTIMATOR), "--root", str(root.resolve()), "--check"],
                                capture_output=True, encoding="utf-8", check=False, timeout=30)
    except (OSError, subprocess.TimeoutExpired) as exc:
        errors.append(f"{ESTIMATOR}:1: cannot reproduce schedule: {exc}")
        return
    if result.returncode:
        for message in (result.stderr or result.stdout).splitlines() or [f"exit status {result.returncode}"]:
            errors.append(f"{BASIS}:1: estimator --check: {message}")


def check_prose(root, errors):
    in_schedule = False
    first = None
    statement = []
    expected = []
    unit_columns = ()
    table_header = True
    for line, text in enumerate((root / DOC).read_text(encoding="utf-8").splitlines(), 1):
        if text.startswith("## "):
            in_schedule = text[3:].strip() in SECTIONS
        if not in_schedule:
            if PLACEMENT.search(text) or BARE_RANGE.search(text) or QUANTITY.search(text):
                errors.append(f"{DOC}:{line}: schedule estimate outside the four schedule sections")
            continue
        visible = re.sub(r"\[(?:[^\[\]]+\.[\w-]+):[^\]]+\]", "", text)
        visible = re.sub(r"\*\*|`", "", visible)
        if first is None:
            if LABEL_TOKEN.search(visible) and not visible.lstrip().startswith("!["):
                first = line
            else:
                statement.append(visible)
        if visible.lstrip().startswith("!["):
            continue
        expected.extend(normalized(match[0]) for match in LABELED.finditer(visible))
        for bare in BARE_RANGE.finditer(visible):
            if not re.search(rf"\b{STATUS}\s+$", visible[:bare.start()]):
                errors.append(f"{DOC}:{line}: range {bare[0]!r} is missing the ESTIMATED label")
        if visible.startswith("|") and visible.endswith("|"):
            cells = [cell.strip() for cell in re.split(r"(?<!\\)\|", visible[1:-1])]
            if table_header:
                unit_columns = tuple(i for i, cell in enumerate(cells) if UNIT_HEADER.search(cell))
                table_header = False
            else:
                for i in unit_columns:
                    if i < len(cells) and re.fullmatch(NUMBER, cells[i]):
                        errors.append(f"{DOC}:{line}: quantity {cells[i]!r} in schedule unit column {i + 1} is missing the ESTIMATED label")
            segments = [visible]
        else:
            table_header = True
            segments = re.split(r"(?<=[.!?])\s+(?=[A-Z])", visible)
        for segment in segments:
            if (match := QUANTITY.search(segment)) and not LABEL_TOKEN.search(segment):
                errors.append(f"{DOC}:{line}: quantity {match[0]!r} is missing the ESTIMATED label")
    intro = " ".join(statement)
    parts = {
        "planning estimates from stated assumptions": (
            r"\b(?:planning estimates?\b.{0,100}\b(?:stated|documented|explicit|listed) assumptions|"
            r"(?:stated|documented|explicit|listed) assumptions\b.{0,100}\bplanning estimates?)\b"
        ),
        "not benchmarked figures": (
            r"\b(?:(?:not|neither) benchmark(?:ed|[- ]based)|not (?:based on|derived from) (?:a |any )?benchmarks?|"
            r"no benchmarks? (?:were |was )?used)\b"
        ),
        "not a delivery commitment": (
            r"\b(?:(?:not|nor) (?:a )?(?:delivery commitment|commitment to deliver)|no delivery commitment|"
            r"do not commit to deliver)\b"
        ),
    }
    for meaning, pattern in parts.items():
        if not re.search(pattern, intro, re.IGNORECASE):
            errors.append(f"{DOC}:{first or 1}: the statement before the first estimate must say {meaning}")
    return expected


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


def display_number(value):
    n = finite(value.rstrip("%").replace(",", ""))
    return n / 100 if value.endswith("%") else n


def check_phase_nodes(text, finishes, path, errors):
    by_milestone = Counter()
    legend = False
    for node in PHASE_NODE.finditer(text):
        label = node[1]
        if normalized(label) == LEGEND:
            legend = True
        heading, *lines = re.split(r"<br\s*/?>", label)
        milestone = MILESTONE.search(heading)
        if not milestone:
            continue
        mid = milestone[0]
        by_milestone[mid] += 1
        loc = f"{path}:{text.count(chr(10), 0, node.start()) + 1}: {mid}"
        content = " ".join(lines)
        prefix = re.search(rf"\b{STATUS}\s+finish\s+of\s+({MILESTONE.pattern}),\s*elapsed hours\s*:", content)
        if not prefix or prefix[1] != mid:
            errors.append(f"{loc}: missing ESTIMATED elapsed-hours finish for this milestone")
            continue
        parts = re.findall(r"\b(without|with) Blitzy\s*:?[ \t]+([^;]+)", content[prefix.end():])
        approaches = dict(parts)
        if len(parts) != 2 or set(approaches) != {"without", "with"}:
            errors.append(f"{loc}: expected one finish per approach")
            continue
        for approach, display in approaches.items():
            row = finishes.get((mid, approach))
            if not row:
                errors.append(f"{loc}: no {approach} Blitzy finish row")
                continue
            if row["evidence_term"] == STATUS:
                expected = tuple(row[b] for b in ("expected", "low", "high"))
                match = re.fullmatch(RANGE, normalized(display))
                try:
                    agrees = bool(match) and "%" not in display and (
                        tuple(map(display_number, match.groups())) == tuple(map(finite, expected))
                    )
                except InvalidOperation:
                    agrees = False
                if not agrees:
                    errors.append(f"{loc}: {approach} Blitzy finish disagrees with {row['basis_id']}; "
                                  f"expected {expected[0]} ({expected[1]} to {expected[2]}), found {display.strip()!r}")
            elif display.strip() != row["value"]:
                errors.append(f"{loc}: {approach} Blitzy finish disagrees with {row['basis_id']}; expected {row['value']!r}")
    for mid in sorted({m for m, _ in finishes} | by_milestone.keys()):
        if by_milestone[mid] != 1 or (mid, "with") not in finishes or (mid, "without") not in finishes:
            errors.append(f"{path}:1: {mid} needs exactly one phase node and a finish in both approaches")
    if not legend:
        errors.append(f"{path}:1: missing visible legend entry 'planning estimate'")


def chart_has_legend(obj):
    legend = obj.get("legend")
    scale = obj.get("scale")
    if not isinstance(legend, dict):
        return False
    if "values" in legend:
        return LEGEND in (legend["values"] or [])
    return isinstance(scale, dict) and LEGEND in (scale.get("domain") or [])


def svg_labels(path):
    tree = ElementTree.parse(path)
    return [normalized(" ".join(node.itertext())) for node in tree.iter()
            if node.tag.rsplit("}", 1)[-1] == "text"]


def check_chart_values(root, name, labels, path, errors):
    items, approaches = CHART_VALUES[name]
    wanted = Counter(
        tuple(finite(row[bound]) for bound in ("expected", "low", "high"))
        for _, row in csv_rows(root, BASIS, "item approach low expected high evidence_term")
        if row["item"] in items and row["approach"] in approaches and row["evidence_term"] == STATUS
    )
    matches = (re.fullmatch(rf"(?:{STATUS} finish )?{RANGE}", label) for label in labels)
    shown = Counter(tuple(map(display_number, match.groups())) for match in matches if match)
    for found, problem in ((wanted - shown, "missing"), (shown - wanted, "unexpected")):
        for (expected, low, high), count in sorted(found.items()):
            errors.append(f"{path}:1: {problem} {count} occurrence(s) of {expected} ({low} to {high}) from {BASIS}")


def check_charts(root, finishes, errors):
    for name in CHARTS:
        path = f"charts/{name}"
        try:
            source = (root / path).read_text(encoding="utf-8")
            if name.endswith(".mmd"):
                check_phase_nodes(source, finishes, path, errors)
            else:
                nodes = list(objects(json.loads(source)))
                has_label = any(LABEL_TOKEN.search(json.dumps(node.get(key, ""))) for node in nodes
                                for key in ("title", "subtitle", "labelExpr")) or any(
                    re.search(r"['\"]ESTIMATED\s+finish\b", str(node.get("calculate", ""))) for node in nodes
                )
                if not has_label:
                    errors.append(f"{path}:1: missing visible ESTIMATED label")
                if not any(chart_has_legend(node) for node in nodes):
                    errors.append(f"{path}:1: missing visible legend entry 'planning estimate'")
        except (OSError, UnicodeError, ValueError) as exc:
            errors.append(f"{path}:1: {exc}")
        path = f"charts/{name.split('.')[0]}.svg"
        try:
            labels = svg_labels(root / path)
            if not any(LABEL_TOKEN.search(label) for label in labels):
                errors.append(f"{path}:1: missing visible ESTIMATED label")
            if not any(re.sub(r"\s+", "", label) == LEGEND.replace(" ", "") for label in labels):
                errors.append(f"{path}:1: missing visible legend entry 'planning estimate'")
            if name in CHART_VALUES:
                check_chart_values(root, name, labels, path, errors)
        except (OSError, ElementTree.ParseError, InvalidOperation, ValueError) as exc:
            errors.append(f"{path}:1: {exc}")


def check_placement(root, errors):
    allowed = {BASIS, ASSUMPTIONS, DOC, SUMMARY}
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


def check_pdf(root, expected, errors):
    location = os.environ.get("BLUEPRINT_TOOLCHAIN")
    tool = Path(location).expanduser().resolve() / "venv/bin/python" if location else None
    if not tool or not tool.is_file():
        errors.append(f"{PDF}:1: missing $BLUEPRINT_TOOLCHAIN/venv/bin/python for PDF text validation")
        return
    production = root / PDF
    siblings = sorted(root.glob("*.pdf"))
    paths = [str(production), *(str(p) for p in siblings if p != production)]
    try:
        result = subprocess.run([str(tool), "-c", PDF_READER, *paths],
                                capture_output=True, encoding="utf-8", check=True, timeout=30)
        documents = json.loads(result.stdout)
    except subprocess.CalledProcessError as exc:
        last = (exc.stderr or str(exc)).strip().splitlines()[-1]
        errors.append(f"{PDF}:1: unable to extract PDF text: {last}")
        return
    except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
        errors.append(f"{PDF}:1: unable to extract PDF text: {exc}")
        return
    for path in paths[1:]:
        for page, text in enumerate(documents[path], 1):
            if PLACEMENT.search(normalized(text)) or BARE_RANGE.search(normalized(text)):
                errors.append(f"{Path(path).name}:page {page}: schedule estimate outside permitted locations")
    limits = Counter(expected)
    displayed = Counter()
    sequence = []
    for page, text in enumerate(documents[str(production)], 1):
        # PDFium can concatenate adjacent table cells and encode a discretionary hyphen as U+0002.
        text = re.sub(r"(person[-\x02]hours?|full-time equivalents?|FTEs?)(?=ESTIMATED\b)",
                      r"\1 ", normalized(text), flags=re.IGNORECASE)
        for match in LABELED.finditer(text):
            sequence.append((page, match[0]))
            displayed[match[0]] += 1
            if displayed[match[0]] > limits[match[0]]:
                errors.append(f"{PDF}:page {page}: unexpected or extra labeled value {match[0]!r}")
    for label, count in sorted((limits - displayed).items()):
        errors.append(f"{PDF}:1: missing {count} occurrence(s) of {label!r} shown in Document 5")
    if displayed == limits:
        for (page, actual), wanted in zip(sequence, expected, strict=True):
            if actual != wanted:
                errors.append(f"{PDF}:page {page}: labeled values out of Document 5 order: expected {wanted!r}, found {actual!r}")
                break


def ranked_swings(root, errors):
    """Recompute the swings of each unit, largest first across both approaches."""
    estimator = Path(__file__).resolve().parents[1] / "estimate_schedule.py"
    try:
        result = subprocess.run([sys.executable, str(estimator), "--root", str(root.resolve()), "--sensitivity"],
                                capture_output=True, encoding="utf-8", check=False, timeout=30)
    except (OSError, subprocess.TimeoutExpired) as exc:
        errors.append(f"{ASSUMPTIONS}:1: cannot recompute the largest swings: {exc}")
        return None
    if result.returncode:
        errors.append(f"{ASSUMPTIONS}:1: cannot recompute the largest swings: {(result.stderr or result.stdout).strip()}")
        return None
    swings = {unit: [] for unit in SWING_UNITS}
    approach = unit = None
    for line in result.stdout.splitlines():
        if heading := re.match(rf"(without|with): swing in total ({'|'.join(SWING_UNITS)}),", line):
            approach, unit = heading.groups()
        elif swing := re.match(rf"  (SA-\d{{2}}): ({NUMBER}) ", line):
            swings[unit].append((swing[1], approach, finite(swing[2])))
    return {unit: sorted(rows, key=lambda row: (-row[2], row[0])) for unit, rows in swings.items()}


def check_swing_table(root, swings, errors):
    """Compare Document 5's table with the head of each ranking and return the IDs it lists."""
    lines = (root / DOC).read_text(encoding="utf-8").splitlines()
    starts = [i for i, text in enumerate(lines) if text == SWING_HEADER]
    if len(starts) != 1:
        errors.append(f"{DOC}:1: expected one table of largest swings, found {len(starts)}")
        return None
    listed = {unit: [] for unit in SWING_UNITS}
    for i in range(starts[0] + 2, len(lines)):
        if not lines[i].startswith("|"):
            break
        row = re.fullmatch(rf"\|\s*(SA-\d{{2}})\s*\|[^|]+\|\s*(Without|With) Blitzy\s*\|"
                           rf"\s*{STATUS} ({NUMBER}) ({'|'.join(SWING_UNITS)})\s*\|", lines[i])
        if not row:
            errors.append(f"{DOC}:{i + 1}: swing row needs an assumption ID, an approach and an {STATUS} change in total")
            continue
        sid, approach, amount, unit = row.groups()
        ranking, place = swings[unit], len(listed[unit])
        shown = (sid, approach.lower(), display_number(amount))
        if place >= len(ranking) or shown != ranking[place]:
            wanted = " ".join(map(str, ranking[place])) if place < len(ranking) else "no further row"
            errors.append(f"{DOC}:{i + 1}: {sid} disagrees with the recomputed ranking of {unit}; expected {wanted}")
        listed[unit].append(sid)
    for unit in SWING_UNITS:
        if not listed[unit]:
            errors.append(f"{DOC}:{starts[0] + 1}: the table of largest swings lists no change in total {unit}")
    return listed


def join_words(parts):
    return " and ".join(filter(None, (", ".join(parts[:-1]), parts[-1])))


def summary_entry(basis, wording):
    """Word the quoted rows as the summary does: one ESTIMATED label before an entry's first estimate."""
    parts = []
    labeled = False
    for sid, words in wording.items():
        row = basis[sid]
        if row["evidence_term"] == STATUS:
            label = "" if labeled else f"{STATUS} "
            labeled = True
            parts.append(f"{label}{words.format(row['value'])} ({row['low']} to {row['high']})")
        else:
            parts.append(words.format(f"`{row['value']}`"))
    return join_words(parts) + "."


def check_summary(root, listed, errors):
    """Compare the summary's current schedule section with the basis; its historical notes are out of scope."""
    lines = (root / SUMMARY).read_text(encoding="utf-8").splitlines()
    headings = [i for i in range(len(lines) - 1) if lines[i] and re.fullmatch(r"=+", lines[i + 1])]
    start = next((i for i in headings if lines[i] == SUMMARY_SECTION), None)
    if start is None:
        errors.append(f"{SUMMARY}:1: missing section {SUMMARY_SECTION!r}")
        return
    end = next((i for i in headings if i > start), len(lines))
    section = {i + 1: lines[i] for i in range(start + 2, end)}

    basis = {row["basis_id"]: row for _, row in csv_rows(root, BASIS, "basis_id approach value low high evidence_term assumption")}
    estimated = Counter(row["approach"] for row in basis.values() if row["evidence_term"] == STATUS)
    unresolved = {sid: row for sid, row in basis.items() if row["value"] == "to be verified"}
    counts = [f"Of the {len(basis)} rows", f"{estimated.total()} are `{STATUS}`", f"{estimated['without']} without Blitzy",
              f"{estimated['with']} with Blitzy", f"{estimated['both']} for net compression",
              f"The other {len(basis) - estimated.total() - len(unresolved)} rows",
              f"{len(unresolved) or 'No'} row{'s' if len(unresolved) > 1 else ''} still read{'' if len(unresolved) > 1 else 's'} `to be verified`"]
    for count in counts:
        if not re.search(rf"(?<![\w.,]){re.escape(count)}", section.get(start + 3, "")):
            errors.append(f"{SUMMARY}:{start + 3}: schedule counts disagree with {BASIS}; expected {count!r}")
    for sid, row in unresolved.items():
        if not any(re.search(rf"\b{sid}\b", text) and row["assumption"] in text for text in section.values()):
            errors.append(f"{SUMMARY}:{start + 1}: {sid} is unresolved; state its ID with the reason {row['assumption']!r}")

    entries = {prefix: summary_entry(basis, wording) for prefix, wording in SUMMARY_ENTRIES.items()}
    if listed and all(listed.values()):
        entries["- Assumptions that move the totals most, largest swing first within each unit:"] = "; ".join(
            f"{join_words(listed[unit])} for {unit}" for unit in SWING_UNITS) + "."
    for prefix, wanted in entries.items():
        found = [(line, text) for line, text in section.items() if text.startswith(prefix)]
        if len(found) != 1:
            errors.append(f"{SUMMARY}:{start + 1}: expected one entry {prefix!r}, found {len(found)}")
            continue
        line, text = found[0]
        shown = re.sub(r"(?<=\d),(?=\d{3})", "", text.removeprefix(prefix)).strip()
        if shown != wanted and not shown.startswith(wanted + " "):
            errors.append(f"{SUMMARY}:{line}: {prefix.strip('- :')} disagrees with the schedule data; expected {wanted!r}")


def run(root: Path) -> list[str]:
    errors = []
    check_reproduction(root, errors)
    try:
        finishes = check_data(root, errors)
    except (OSError, UnicodeError, csv.Error, ValueError) as exc:
        errors.append(f"{BASIS}:1: cannot read schedule data: {exc}")
    else:
        check_charts(root, finishes, errors)
    try:
        expected = check_prose(root, errors)
    except (OSError, UnicodeError) as exc:
        errors.append(f"{DOC}:1: {exc}")
    else:
        check_pdf(root, expected, errors)
    try:
        swings = ranked_swings(root, errors)
        check_summary(root, check_swing_table(root, swings, errors) if swings else None, errors)
    except (OSError, UnicodeError, csv.Error, ValueError, KeyError, InvalidOperation) as exc:
        errors.append(f"{SUMMARY}:1: cannot reconcile the published schedule: {type(exc).__name__}: {exc}")
    check_placement(root, errors)
    return errors
