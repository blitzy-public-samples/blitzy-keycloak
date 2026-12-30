"""Reconcile the schedule with its basis and check required blocks and evidence anchors.

Editorial review still judges clarity and the completeness and technical correctness
of paraphrases, deliverables, contract/ADR prose, and the adequacy of closing evidence.
"""

import csv
import re
from collections import Counter
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from fractions import Fraction
from itertools import zip_longest
from math import ceil, floor
from pathlib import Path

TITLE = "Schedule format and basis reconciliation"
DOC = "5-implementation-plan.md"
BASIS = "data/5-schedule-basis.csv"
ASSUMPTIONS = "data/5-schedule-assumptions.csv"
ALLOCATION = "data/5-footprint-allocation.csv"
SIZING = "data/5-sizing.csv"
BOUNDARY = "Codebase boundary and benchmark"
WITHOUT = "Without Blitzy roadmap (traditional GSI delivery)"
WITH = "Blitzy transformation roadmap"
FIRST = "First project scope"
SECTIONS = (BOUNDARY, WITHOUT, WITH, FIRST)
APPROACHES = ("without", "with")
ROADMAPS = dict(zip(APPROACHES, (WITHOUT, WITH)))
BOUNDS = ("low", "expected", "high")
PHASES = ("PH-1", "PH-2", "PH-3", "PH-4.1", "PH-4.2", "PH-4.3", "PH-4.4", "PH-4.5", "PH-5", "PH-6")
MILESTONES = tuple(f"M-{i:02}" for i in range(1, len(PHASES) + 1))
GROUPS = ("P1 Proof slice", "P2 Representative component", "P3 Domain waves", "P4 Cross-cutting and completion", "Total")
SPANS = dict(zip(GROUPS, ((1, 1), (2, 3), (4, 8), (9, 10), (1, 10))))
COMPONENTS = {
    "RUN": ("Quarkus runtime", "Server platform"),
    "PER": ("Persistence and cluster coordination", "Server platform"),
    "IAM": ("Realm IAM services", "Protocols and identity"),
    "CON": ("Admin and Account Consoles", "User interfaces"),
    "IDA": ("External identity adapters", "Identity integration"),
    "OPR": ("Kubernetes Operator", "Cluster operations"),
}
WORKSTREAMS = ("Proof slice", "Sample first pass", "Sample remainder", "Protocols and identity", "Server platform",
               "User interfaces", "Identity integration", "Cluster operations", "Cross-cutting", "Completion")
DOMAINS = ("Server platform",) * 3 + WORKSTREAMS[3:8] + ("", "")
ROLES = ("Security architecture", "Persistence and cluster engineering", "IAM and provider engineering",
         "Verification engineering", "Verification pod total")
SEQUENCE = "Milestone sequence"
FINISH = "Milestone finish comparison"
DOMAIN_EFFORT = "Person-hours by phase and domain"
DOMAIN_COUNT = "Charged files by phase and domain"
DETAIL = "Smaller phases"
GOVERNANCE = "Technical governance"
PRODUCTIVE = "Productive hours per person per elapsed hour"
MILESTONE_ITEMS = {SEQUENCE, FINISH, DOMAIN_EFFORT, DOMAIN_COUNT, DETAIL, GOVERNANCE}
COMPARISON_START = 154
COMPARISON = {"Benchmark slice": "elapsed", "First project": "elapsed", "Full codebase": "elapsed",
              "Total sized engineering hours": "effort", "Peak engineering staffing": "staffing"}
NUMBER = r"[-+]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?%?"
ESTIMATE = re.compile(rf"ESTIMATED ({NUMBER}) \(({NUMBER}) to ({NUMBER})\)(?: (.+))?")
DISPLAY_UNITS = {
    "elapsed hours": {"h", "elapsed hours"}, "person-hours": {"person-hours"},
    "full-time equivalents": {"FTE", "full-time equivalents"},
}
SPLIT_CELLS = re.compile(r"(?<!\\)\|")
# An unavailable stream group can name several phases inside the parenthesized reason.
THROUGHPUT_SEPARATOR = r";(?![^()]*\))\s*"
BACKLOG = "data/5-backlog.csv"
SEQUENCING = "Implementation sequencing"
SMALLER_COUNT = 8
BASIS_IDENTITY = ("basis_id", "section", "item", "approach", "measure", "milestone_id", "domain",
                  "unit", "step_start", "step_end", "conditional", "rollup_row")
MEASURE_UNITS = {
    "count": "affected files", "elapsed": "elapsed hours", "finish": "elapsed hours", "effort": "person-hours",
    "staffing": "full-time equivalents", "step": "ordinal step", "compression": "proportion",
}


def rows(root, filename, columns):
    with (root / filename).open(encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream, strict=True)
        fields = reader.fieldnames or []
        if len(fields) != len(set(fields)) or set(columns.split()) - set(fields):
            raise ValueError(f"{filename}:1: missing or duplicate required columns")
        for row in reader:
            if None in row or None in row.values():
                raise ValueError(f"{filename}:{reader.line_num}: wrong number of cells")
            yield reader.line_num, row


def number(value):
    n = Decimal(value.rstrip("%").replace(",", ""))
    if not n.is_finite():
        raise InvalidOperation
    return n / 100 if value.endswith("%") else n


def shown(row):
    if row["evidence_term"] == "ESTIMATED":
        return f"ESTIMATED {row['expected']} ({row['low']} to {row['high']})"
    return row["value"]


def markdown_lines(document):
    """Preserve line numbers without treating fenced code examples as Markdown structure."""
    lines = document.splitlines()
    fence = ""
    for i, line in enumerate(lines):
        match = re.fullmatch(r" {0,3}(`{3,}|~{3,})(.*)", line)
        if fence:
            lines[i] = ""
            if match and match[1].startswith(fence) and not match[2].strip():
                fence = ""
        elif match:
            fence = match[1]
            lines[i] = ""
    return lines


def owned_table(document, filename, section, columns):
    """Read one table from its owning level-two section, not from a schedule display."""
    lines = markdown_lines(document)
    starts = [i for i, line in enumerate(lines) if line.rstrip() == f"## {section}"]
    if len(starts) != 1:
        raise ValueError(f"{filename}: expected one {section} section")
    start = starts[0]
    end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith("## ")), len(lines))
    expected = tuple(columns.split("|"))
    headers = [i for i in range(start + 1, end)
               if lines[i].startswith("|") and lines[i].endswith("|") and cells(lines[i]) == expected]
    if len(headers) != 1:
        raise ValueError(f"{filename}:{start + 1}: {section} must own one {columns} table")
    header = headers[0]
    rule = lines[header + 1] if header + 1 < end else ""
    if not (rule.startswith("|") and rule.endswith("|") and len(cells(rule)) == len(expected)
            and all(re.fullmatch(r":?-{3,}:?", cell) for cell in cells(rule))):
        raise ValueError(f"{filename}:{header + 2}: invalid {section} table separator")
    result = []
    for i in range(header + 2, end):
        if not lines[i].startswith("|"):
            break
        row = cells(lines[i]) if lines[i].endswith("|") else ()
        if len(row) != len(expected) or not all(row):
            raise ValueError(f"{filename}:{i + 1}: expected {len(expected)} nonempty {section} cells")
        result.append((i + 1, row))
    return result


@dataclass(frozen=True)
class PhaseContract:
    line: int
    entry: str
    exit: str
    conditional: bool


ENTRY_TOPICS = (
    (r"published", r"TLS", r"authentication profile", r"runtime", r"peer"),
    (r"proof.slice", r"M-01"), (r"first.pass", r"dispositions?"), (r"sample", r"parity", r"rollback"),
    (r"protocols and identity", r"wave evidence"), (r"runtime", r"wave evidence"),
    (r"user interfaces", r"wave evidence"), (r"identity integration", r"wave evidence"),
    (r"wave evidence", r"family gates", r"version chains"),
    (r"classical defaults?", r"replacement", r"capacity", r"parity", r"rollback"),
)


def phase_contract(root):
    # PH-6 has internal retirement and sign-off checks, not a pending family gate.
    gates = {row["phase"] for _, row in rows(root, BACKLOG, "row_type phase title")
             if row["row_type"] == "work item" and row["title"].startswith("Verify gate:")}
    if gates != set(PHASES[:-1]):
        raise ValueError(f"{BACKLOG}: expected family-gate work in {', '.join(PHASES[:-1])}; found {', '.join(sorted(gates))}")
    document = (root / DOC).read_text(encoding="utf-8")
    table = owned_table(document, DOC, SEQUENCING, "Phase|Entry gate|Milestone, exit gate and closing evidence")
    if len(table) != len(PHASES):
        raise ValueError(f"{DOC}: {SEQUENCING} must define all {len(PHASES)} ordered phases")
    contract = {}
    for (line, (label, entry, exit_text)), phase, stream, milestone, topics in zip(
        table, PHASES, WORKSTREAMS, MILESTONES, ENTRY_TOPICS
    ):
        gate = f"G{phase.removeprefix('PH-')}"
        close = f"{milestone} / G7" if phase == "PH-6" else milestone
        gate_id, _, entry = entry.partition(": ")
        close_id, _, exit_text = exit_text.partition(": ")
        if (label, gate_id, close_id) != (f"{phase} {stream}", gate, close) or not exit_text:
            raise ValueError(f"{DOC}:{line}: {SEQUENCING} must define {phase} {stream}, {gate}, and {close} in order")
        if not covers(entry, topics):
            raise ValueError(f"{DOC}:{line}: {SEQUENCING} {gate} is missing its {phase} entry prerequisites")
        contract[milestone] = PhaseContract(line, entry, exit_text, phase in gates)
    return contract


def basis_contract(phases, smaller):
    def identity(n, section, item, approach, measure, *, span=None, rollup="", domain="", unit=None):
        start, end = map(str, span) if span else ("", "")
        milestone = MILESTONES[span[1] - 1] if span else ""
        conditional = "" if span is None else (
            "yes" if any(phases[m].conditional for m in MILESTONES[span[0] - 1:span[1]]) else "no"
        )
        return (f"SB-{n:03}", section, item, approach, measure, milestone, domain, unit or MEASURE_UNITS[measure],
                start, end, conditional, rollup)

    rates = (
        ("Person-hours per affected file", "effort", "person-hours per affected file"),
        ("One-stream elapsed time per affected file", "elapsed", "elapsed hours per affected file"),
        ("Parallel streams", "count", "streams"), (PRODUCTIVE, "staffing", "person-hours per person per elapsed hour"),
        ("Effort split by role", "effort", "share of person-hours by role"),
    )
    for offset, approach in enumerate(APPROACHES):
        for n, (item, measure, unit) in enumerate(rates, 1 + offset * len(rates)):
            yield identity(n, BOUNDARY, item, approach, measure, unit=unit)
    for n, (group, span) in enumerate(SPANS.items(), 11):
        yield identity(n, BOUNDARY, f"{group} charged files", "both", "count", span=span, rollup=group.split()[0])
    n = 16
    for approach, section in ROADMAPS.items():
        for group, span in SPANS.items():
            for measure in ("elapsed", "effort", "staffing"):
                yield identity(n, section, group, approach, measure, span=span, rollup=group.split()[0])
                n += 1

    def phase_row(n, step, item, approach, measure, domain=""):
        rollup = next(group.split()[0] for group in GROUPS[:-1] if SPANS[group][0] <= step <= SPANS[group][1])
        return identity(n, WITH, item, approach, measure, span=(step, step), rollup=rollup, domain=domain)

    # The added IDs occupy fixed positions without renumbering existing rows.
    for step, (n, domain) in enumerate(zip((46, 49, 52, 55, 58, 180, 61, 64, 67, 70), DOMAINS), 1):
        yield phase_row(n, step, SEQUENCE, "both", "step", domain)
        for offset, approach in enumerate(APPROACHES, 1):
            yield phase_row(n + offset, step, FINISH, approach, "finish", domain)
    all_domains = sorted({domain for _, domain in COMPONENTS.values()})
    count_starts = ((73,), (79,), (82,), (85,), (88,), (183,), (91,), (94,),
                    (97, 100, 103, 106, 190), (109, 112, 115, 118, 121))
    for step, (starts, phase_domain) in enumerate(zip(count_starts, DOMAINS, strict=True), 1):
        for n, domain in zip(starts, (phase_domain,) if phase_domain else all_domains, strict=True):
            yield phase_row(n, step, DOMAIN_COUNT, "both", "count", domain)
            for offset, approach in enumerate(APPROACHES, 1):
                yield phase_row(n + offset, step, DOMAIN_EFFORT, approach, "effort", domain)

    # Detail slots follow the charge-based selection in phase order; the slots and IDs themselves are protected.
    detail_steps = iter(MILESTONES.index(m) + 1 for m in smaller)
    detail_slots = ((124, 193), (126, 128), (130, 132), (None, 134), (136, 138), (186, 188),
                    (140, 142), (144, 146), (None, 148), (150, 152))
    for step, (detail, governance) in enumerate(detail_slots, 1):
        if detail is not None:
            detail_step = next(detail_steps)
            for offset, approach in enumerate(APPROACHES):
                yield phase_row(detail + offset, detail_step, DETAIL, approach, "effort")
        for offset, approach in enumerate(APPROACHES):
            yield phase_row(governance + offset, step, GOVERNANCE, approach, "effort")
    first_span = (1, SPANS[GROUPS[1]][1])
    n = COMPARISON_START
    for item, measure in COMPARISON.items():
        span, rollup = (None, "") if item == "Benchmark slice" else (
            (first_span, "P1;P2") if item == "First project" else (SPANS["Total"], "Total")
        )
        for approach in (*APPROACHES, "both"):
            yield identity(n, WITH, item, approach, "compression" if approach == "both" else measure,
                           span=span, rollup=rollup)
            n += 1
    yield identity(169, FIRST, "First project charged files", "both", "count", span=first_span, rollup="P1;P2")
    for n, role in enumerate(ROLES):
        yield identity(170 + n * 2, FIRST, role, "with", "effort", span=first_span, rollup="P1;P2")
        yield identity(171 + n * 2, FIRST, role, "with", "staffing", span=first_span, rollup="P1;P2")


class Schedule:
    def __init__(self, root, errors, *, smaller):
        self.root = root
        self.errors = errors
        self.index = {}
        self.used = set()
        self.phases = phase_contract(root)
        smaller = tuple(smaller)
        if len(smaller) != SMALLER_COUNT or smaller != tuple(m for m in MILESTONES if m in smaller):
            errors.append(f"{BASIS}:1: expected {SMALLER_COUNT} distinct smaller-phase milestones in phase order")
            return
        columns = " ".join((*BASIS_IDENTITY, "value evidence_term low expected high assumption assumption_ids"))
        entries = rows(root, BASIS, columns)
        for entry, expected in zip_longest(entries, basis_contract(self.phases, smaller)):
            if entry is None:
                errors.append(f"{BASIS}:1: missing protected schedule row {expected[0]}")
                continue
            line, row = entry
            if expected is None:
                errors.append(f"{BASIS}:{line}: unexpected schedule row {row['basis_id']}")
                continue
            differences = [f"{field}: expected {wanted!r}, found {row[field]!r}"
                           for field, wanted in zip(BASIS_IDENTITY, expected) if row[field] != wanted]
            if differences:
                errors.append(f"{BASIS}:{line}: {expected[0]}: {'; '.join(differences)}")
                continue
            _, section, item, approach, measure, milestone, domain, *_ = expected
            key = section, item, approach, measure, milestone if item in MILESTONE_ITEMS else "", domain
            self.index[key] = line, row

    def get(self, section, item, approach, measure, milestone="", domain=""):
        key = section, item, approach, measure, milestone, domain
        return self.index.get(key, (1, None))[1]

    def compare(self, line, text, section, item, approach, measure, milestone="", domain="", *, part=""):
        key = section, item, approach, measure, milestone, domain
        row = self.get(*key)
        if row is None:
            self.errors.append(f"{DOC}:{line}: no basis row for {' / '.join(k for k in key if k)}")
            return
        self.used.add(key)
        if part and row["evidence_term"] == "ESTIMATED":
            try:
                row = row | {bound: dict(pair.split("=", 1) for pair in row[bound].split(";"))[part]
                             for bound in BOUNDS}
            except (ValueError, KeyError):
                self.errors.append(f"{BASIS}:{self.index[key][0]}: {row['basis_id']} is missing {part!r}")
                return
        match = ESTIMATE.fullmatch(text)
        try:
            if row["evidence_term"] == "ESTIMATED":
                valid = bool(match) and (measure == "compression" or "%" not in text) and (
                    match[4] is None or match[4] in DISPLAY_UNITS.get(row["unit"], {row["unit"]})
                ) and tuple(map(number, match.group(1, 2, 3))) == tuple(number(row[b]) for b in ("expected", "low", "high"))
            elif row["value"] == "to be verified":
                valid = text.startswith("to be verified") and bool(row["assumption"].strip()) and (
                    row["assumption"].rstrip(".") in text
                )
            else:
                valid = text == row["value"] or (
                    measure in {"step", "count"} and re.fullmatch(NUMBER, text) and "%" not in text
                    and number(text) == number(row["value"])
                )
        except InvalidOperation:
            valid = False
        if not valid:
            expected = shown(row)
            if row["value"] == "to be verified":
                expected += f" ({row['assumption']})"
            suffix = f" / {part}" if part else ""
            self.errors.append(f"{DOC}:{line}: {row['basis_id']} {approach}{suffix}: expected {expected!r}; found {text!r}")

    def check_coverage(self):
        for key, (line, row) in self.index.items():
            if key not in self.used:
                self.errors.append(f"{BASIS}:{line}: {row['basis_id']} is not shown in its Document 5 schedule table or count sentence")


def cells(line):
    return tuple(cell.strip() for cell in SPLIT_CELLS.split(line.strip()[1:-1]))


def visible_prose(text):
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"\[[^\]]+\]", "", text)
    return re.sub(r"[*`_]", "", text)


def covers(text, topics):
    text = visible_prose(text)
    return not re.search(r"\b(?:TBD|TODO)\b", text, re.IGNORECASE) and all(
        re.search(rf"\b(?:{topic})\b", text, re.IGNORECASE) for topic in topics
    )


DISCLAIMER = ("planning estimates", "stated assumptions", "not benchmarked", "not a delivery commitment")
BOTTLENECKS = (
    (r"TLS", r"JVM-wide|per listener|separate processes", r"classical|connector"),
    (r"SAML", r"Santuario", r"binding|message.size|size limits"),
    (r"realm signing|JWKS", r"key ID|key caches", r"prior signer|reader recovery|prior signing"),
)
EXTRAPOLATION = (
    (r"independently|independent", r"isolated routes|fixtures", r"reader recovery|key refresh"),
    (r"phase exits", r"sign.off", r"capacity", r"rollback"),
    (r"productivity", r"parallel.stream", r"charged.file"),
)
DIV_FENCE = re.compile(r" {0,3}:{3,}(?:[ \t]+(\{.+\}))?[ \t]*")


BORDER_SIDES = ("top", "right", "bottom", "left")
BORDER_PROPERTY = re.compile(r"border(?:-(top|right|bottom|left))?(?:-(width|style|color))?")
BORDER_STYLES = {"solid", "dashed", "dotted", "double", "groove", "ridge", "inset", "outset"}
BORDER_WIDTHS = {"thin", "medium", "thick"}
CSS_NUMBER = r"[+-]?(?:\d*\.\d+|\d+)"
BORDER_LENGTH = re.compile(rf"({CSS_NUMBER})(pt|px|em|rem|mm|cm|in|pc|q)?")
BORDER_DEFAULTS = {"width": "medium", "style": "none", "color": "currentcolor"}


def border_shorthand(tokens):
    fields = {}
    for token in tokens:
        if token in BORDER_WIDTHS or BORDER_LENGTH.fullmatch(token):
            part = "width"
        elif token in BORDER_STYLES or token in {"none", "hidden"}:
            part = "style"
        else:
            part = "color"
        if part in fields:
            return BORDER_DEFAULTS
        fields[part] = token
    return BORDER_DEFAULTS | fields


def visible_border_color(color):
    if re.fullmatch(r"#[\da-f]{3}(?:[\da-f])?|#[\da-f]{6}(?:[\da-f]{2})?", color):
        return not ((len(color) == 5 and color[-1] == "0") or (len(color) == 9 and color[-2:] == "00"))
    if match := re.fullmatch(r"(rgba?|hsla?|hwb|lab|lch|oklab|oklch|color)\((.+)\)", color):
        name, channels = match.groups()
        _, sep, alpha = channels.partition("/")
        if not sep and name in {"rgb", "rgba", "hsl", "hsla"} and channels.count(",") == 3:
            _, sep, alpha = channels.rpartition(",")
        return not sep or bool(re.fullmatch(rf"{CSS_NUMBER}%?", alpha.strip()) and float(alpha.strip().rstrip("%")) > 0)
    return bool(re.fullmatch(r"[a-z]+", color) and color not in {"transparent", "inherit", "unset", "revert"})


def has_visible_border(attributes):
    """Require width, style and color on each side after the inline border declarations cascade."""
    properties = {key: double or single or plain for key, double, single, plain in
                  re.findall(r"(?:^|[\s{])([\w-]+)\s*=\s*(?:\"([^\"]*)\"|'([^']*)'|([^\s}]+))", attributes)}
    css = re.sub(r"/\*.*?\*/", "", properties.get("style", ""), flags=re.DOTALL).lower()
    sides = {side: {part: (False, value) for part, value in BORDER_DEFAULTS.items()} for side in BORDER_SIDES}
    for declaration in css.split(";"):
        key, _, value = declaration.partition(":")
        key = key.strip()
        if key.startswith(("border-block", "border-inline")):
            return False  # This box uses explicit physical sides, not writing-mode-dependent overrides.
        if not (match := BORDER_PROPERTY.fullmatch(key)):
            continue
        side, part = match.groups()
        value, important = re.subn(r"!\s*important\s*$", "", value)
        tokens = re.findall(r"[a-z-]+\([^()]*\)|\S+", value)
        if part and not side and 1 <= len(tokens) <= 4:
            top = tokens[0]
            right = tokens[1] if len(tokens) > 1 else top
            bottom = tokens[2] if len(tokens) > 2 else top
            left = tokens[3] if len(tokens) > 3 else right
            updates = [{part: val} for val in (top, right, bottom, left)]
        else:
            fields = {part: value.strip()} if part else border_shorthand(tokens)
            updates = [fields] * (1 if side else 4)
        for edge, fields in zip((side,) if side else BORDER_SIDES, updates, strict=True):
            for field, val in fields.items():
                if important or not sides[edge][field][0]:
                    sides[edge][field] = (bool(important), val)
    for fields in sides.values():
        width, style, color = (fields[part][1] for part in BORDER_DEFAULTS)
        length = BORDER_LENGTH.fullmatch(width)
        if (width not in BORDER_WIDTHS and not (length and length[2] and float(length[1]) > 0)
                or style not in BORDER_STYLES or not visible_border_color(color)):
            return False
    return True


class Layout:
    def __init__(self, document, errors):
        self.errors = errors
        self.sections = []
        self.headings = []
        self.tables = []
        self.figures = []
        self.used = []
        self.lines = []
        section = heading = ""
        lines = markdown_lines(document)
        self.document = "\n".join(lines)
        for i, line in enumerate(lines):
            n = i + 1
            if line.startswith("## "):
                section, heading = line[3:].strip(), ""
                self.sections.append((n, section))
            elif line.startswith(("### ", "#### ")) and section in SECTIONS:
                heading = line.split(" ", 1)[1].strip()
                self.headings.append((n, section, heading))
            if section not in SECTIONS:
                continue
            self.lines.append((n, section, line))
            if image := re.match(r"!\[[^\]]*\]\(charts/(5-[\w-]+\.svg)\)", line):
                self.figures.append((n, section, heading, image[1]))
            if line.startswith("|") and line.endswith("|") and i + 1 < len(lines):
                rule_line = lines[i + 1].strip()
                if not (rule_line.startswith("|") and rule_line.endswith("|")):
                    continue
                rule = cells(rule_line)
                if rule and all(re.fullmatch(r":?-{3,}:?", cell) for cell in rule):
                    columns = cells(line)
                    if len(rule) != len(columns):
                        self.errors.append(f"{DOC}:{n + 1}: table separator has the wrong number of columns")
                    body = []
                    for j, data in enumerate(lines[i + 2:], n + 2):
                        if not (data.startswith("|") and data.endswith("|")):
                            break
                        row = cells(data)
                        if len(row) != len(columns) or not all(row):
                            self.errors.append(f"{DOC}:{j}: expected {len(columns)} nonempty table cells")
                        else:
                            body.append((j, row))
                    self.tables.append((n, section, heading, columns, body))

    def table(self, section, heading, columns, labels, *, key=lambda text: text):
        names = tuple(columns.split("|"))
        matches = [table for table in self.tables if table[1:4] == (section, heading, names)]
        if len(matches) != 1:
            line = next((n for n, name in self.sections if name == section), 1)
            self.errors.append(f"{DOC}:{line}: expected one {heading or section} table with columns {' | '.join(names)}")
            return {}
        line, _, _, _, body = matches[0]
        self.used.append(line)
        keys = [key(row[0]) for _, row in body]
        if keys != list(labels):
            self.errors.append(f"{DOC}:{line}: {heading or section}: expected ordered rows {', '.join(labels)}; found {', '.join(keys)}")
        return {key(row[0]): (n, row) for n, row in body}

    def opening(self, section):
        line = next((n for n, s in self.sections if s == section), 1)
        paragraphs, bullets = [], []
        continuation = None
        for n, s, text in self.lines:
            if s != section or n <= line:
                continue
            if re.match(r"\s*(?:#{2,}\s|\||:{3,}|!\[|>|`{3,}|~{3,}|\d+[.)]\s|<)", text):
                break
            if not text.strip():
                continuation = None
                continue
            if match := re.fullmatch(r" {0,3}[-+*]\s+(.+)", text):
                bullets.append([match[1]])
                continuation = bullets[-1]
            elif not bullets:
                if continuation is None:
                    paragraphs.append([])
                    continuation = paragraphs[-1]
                continuation.append(text.strip())
            elif text.startswith(("  ", "\t")):
                bullets[-1].append(text.strip())
            else:
                self.errors.append(f"{DOC}:{n}: {section} has unexpected prose in its opening bullet list")
        return line, [" ".join(p) for p in paragraphs], [" ".join(b) for b in bullets]

    def check_disclosure(self):
        prose = "\n".join(map(visible_prose, self.document.splitlines()))
        sentences = re.finditer(r"\S.*?(?:[.!?](?=\s|\Z)|(?=\n[ \t]*\n|\Z))", prose, re.DOTALL)
        disclosures = [sentence for sentence in sentences if covers(sentence[0], DISCLAIMER)]
        if len(disclosures) != 1:
            line = prose.count("\n", 0, disclosures[1].start()) + 1 if disclosures else 1
            self.errors.append(f"{DOC}:{line}: expected exactly one complete planning-estimate disclosure; found {len(disclosures)}")
            return None
        disclosure = disclosures[0]
        first_estimate = re.search(rf"\bESTIMATED\s+{NUMBER}", prose)
        if first_estimate and first_estimate.start() < disclosure.end():
            line = prose.count("\n", 0, first_estimate.start()) + 1
            self.errors.append(f"{DOC}:{line}: the planning-estimate disclosure must appear before the first estimate")
        return prose.count("\n", 0, disclosure.start()) + 1

    def check_openings(self):
        disclosure = self.check_disclosure()
        line, opening, _ = self.opening(BOUNDARY)
        direct = bool(opening and covers(opening[0], DISCLAIMER))
        disclosure_section = next((name for n, name in reversed(self.sections) if disclosure and n < disclosure), None)
        linked = bool(opening and "](#implementation-sequencing)" in opening[0] and disclosure_section == SEQUENCING)
        if not (direct or linked):
            self.errors.append(f"{DOC}:{line}: {BOUNDARY} must open with the planning-estimate statement or link to it in {SEQUENCING}")

        line, paragraphs, bullets = self.opening(WITHOUT)
        if len(paragraphs) != 2 or not (
            covers(paragraphs[0], (r"global systems integrator|traditional GSI", r"verification|verify"))
            and covers(paragraphs[1], (r"proof", r"domain waves?", r"completion|cross.cutting"))
        ):
            self.errors.append(f"{DOC}:{line}: {WITHOUT} must open with two paragraphs on delivery and sequencing")
        self.check_bullets(line, WITHOUT, bullets, BOTTLENECKS, "engineering bottlenecks")
        line, _, bullets = self.opening(WITH)
        self.check_bullets(line, WITH, bullets, EXTRAPOLATION, "extrapolation bullets")

        line, opening, _ = self.opening(FIRST)
        if not opening or not covers(opening[0], ("first project", "P1", "P2", "M-03")):
            self.errors.append(f"{DOC}:{line}: {FIRST} must open with the P1 and P2 scope and its M-03 finish")

    def check_bullets(self, line, section, bullets, topics, label):
        matches = [tuple(i for i, topic in enumerate(topics) if covers(bullet, topic)) for bullet in bullets]
        if len(matches) != len(topics) or set(matches) != {(i,) for i in range(len(topics))}:
            self.errors.append(f"{DOC}:{line}: {section} must open with exactly {len(topics)} distinct, substantive {label}")

    def check_slice_box(self):
        table = next((t for t in self.tables if t[1:4] == (FIRST, "", ("Proposed step", "Work and evidence"))), None)
        if table is None:
            return  # The required-table check reports a missing slice table.
        start, _, _, _, body = table
        end = body[-1][0] if body else start + 1
        next_heading = next((n for n, section, _ in self.headings if section == FIRST and n > start), None)
        stack = []
        enclosing = False
        for line, section, text in self.lines:
            if section != FIRST or (next_heading is not None and line >= next_heading):
                continue
            if match := DIV_FENCE.fullmatch(text):
                if match[1]:
                    stack.append((line, has_visible_border(match[1])))
                elif stack:
                    opened, bordered = stack.pop()
                    enclosing |= bordered and opened < start and end < line
        if stack or not enclosing:
            self.errors.append(f"{DOC}:{start}: all three slice steps must be enclosed in a closed Markdown Div with four visible border sides")

    def check_order(self):
        self.check_openings()
        headings = [(n, section) for n, section in self.sections if section in SECTIONS]
        if tuple(section for _, section in headings) != SECTIONS:
            self.errors.append(f"{DOC}:{headings[0][0] if headings else 1}: missing, duplicate or misordered schedule sections")
        if self.used != sorted(self.used):
            self.errors.append(f"{DOC}:{min(self.used)}: schedule tables are out of order")
        subsections = (
            (WITHOUT, "Phased codebase schedule and sizing"), (WITH, "Phased codebase schedule and sizing"),
            (WITH, "Program milestones by sequence step"), (WITH, "Milestone catalog"), (WITH, FINISH),
            (WITH, "Person-hours for sized codebase work"), (WITH, DOMAIN_EFFORT), (WITH, DETAIL),
            (WITH, GOVERNANCE), (WITH, "Quantitative comparison summary"), (FIRST, "Building block view"),
            (FIRST, "Provided and required interface contracts"), (FIRST, "Verification pod sizing"),
            (FIRST, "Architecture decision records"),
        )
        actual = [(s, h) for _, s, h in self.headings if s != BOUNDARY]
        if actual != list(subsections):
            line = next((n for n, s, _ in self.headings if s != BOUNDARY), 1)
            self.errors.append(f"{DOC}:{line}: missing, duplicate or misordered schedule subheadings")
        for line, section, _, _, _ in self.tables:
            if section != BOUNDARY and line not in self.used:
                self.errors.append(f"{DOC}:{line}: unexpected schedule table in {section}")
        for heading, figure in (("Program milestones by sequence step", "5-milestone-sequence.svg"),
                                (FINISH, "5-milestone-finish.svg"),
                                ("Person-hours for sized codebase work", "5-person-hours.svg")):
            if sum(entry[1:] == (WITH, heading, figure) for entry in self.figures) != 1:
                line = next((n for n, s, h in self.headings if (s, h) == (WITH, heading)), 1)
                self.errors.append(f"{DOC}:{line}: {heading} must embed charts/{figure} once")
        sized = next((n for n, s, h in self.headings if (s, h) == (WITH, "Person-hours for sized codebase work")), None)
        if sized is not None:
            end = next((n for n, s, _ in self.headings if s == WITH and n > sized), float("inf"))
            note = " ".join(text for n, section, text in self.lines if section == WITH and sized < n < end
                            and not text.startswith(("![", "|", ":::")))
            if not covers(note, (r"smaller phases", r"repeat\w*", r"phase totals", r"no new file")):
                self.errors.append(f"{DOC}:{sized}: explain smaller-phase totals and what zero sized effort means")



def read_stream_groups(root, errors):
    groups = {approach: [] for approach in APPROACHES}
    for line, row in rows(root, ASSUMPTIONS, "name approach applies_to"):
        if row["name"] != "streams":
            continue
        approach = row["approach"]
        if approach not in groups:
            errors.append(f"{ASSUMPTIONS}:{line}: invalid stream assumption approach {approach!r}")
            continue
        groups[approach].append(tuple(row["applies_to"].split(";")))

    valid = {}
    for approach, scopes in groups.items():
        starts = {scope[0]: scope for scope in scopes}
        complete = []
        i = 0
        while i < len(PHASES):
            # A removed group does not identify its former members; use uncovered singletons.
            scope = starts.get(PHASES[i], (PHASES[i],))
            if scope != PHASES[i:i + len(scope)]:
                break
            complete.append(scope)
            i += len(scope)
        if i != len(PHASES) or [scope for scope in complete if scope[0] in starts] != scopes:
            errors.append(f"{ASSUMPTIONS}:1: {approach}: stream groups must be contiguous, distinct and ordered; "
                          f"found {scopes!r}")
        else:
            valid[approach] = complete
    return valid


def check_boundary(layout, basis, stream_groups):
    labels = ("Codebase and data estate", "Benchmark", "Target technical stack", "Codebase scope boundary",
              "Throughput and velocity basis")
    table = layout.table(BOUNDARY, "", "Constraint or benchmark|Specification and extrapolation implication", labels)
    if labels[0] in table:
        line, (_, text) = table[labels[0]]
        if "(#defined-scope-of-delivery)" not in text:
            layout.errors.append(f"{DOC}:{line}: codebase and data estate must point to Defined scope of delivery")
    if labels[3] in table:
        line, (_, text) = table[labels[3]]
        for group in GROUPS:
            match = re.search(rf"\b{group.split()[0]}:\s*({NUMBER})", text, re.IGNORECASE)
            basis.compare(line, match[1] if match else "", BOUNDARY, f"{group} charged files", "both", "count")
    if labels[4] not in table:
        return
    line, (_, text) = table[labels[4]]
    blocks = re.split(r"\*\*(Without|With) Blitzy\*\*", text)
    if blocks[1::2] != ["Without", "With"]:
        layout.errors.append(f"{DOC}:{line}: expected throughput blocks Without Blitzy then With Blitzy")
    rates = (
        ("Person-hours per affected file", "Person-hours per affected file", "effort"),
        ("One-stream elapsed hours per affected file", "One-stream elapsed time per affected file", "elapsed"),
        ("Productive person-hours per person per elapsed hour", PRODUCTIVE, "staffing"),
    )
    for tag, block in zip(blocks[1::2], blocks[2::2]):
        approach = tag.lower()
        block = re.sub(r"\s*\[data/[^\]]+\]", "", block)
        values = re.split(rf"<br\s*/?>|{THROUGHPUT_SEPARATOR}", block)
        for label, item, measure in rates:
            prefix = f"{label}:"
            found = [cell.strip()[len(prefix):].strip() for cell in values if cell.strip().casefold().startswith(prefix.casefold())]
            basis.compare(line, found[0] if len(found) == 1 else "", BOUNDARY, item, approach, measure)
        for role in ROLES[:-1]:
            matches = [suffix.strip().removesuffix(".") for cell in values
                       if (suffix := cell.partition(f"{role}:")[2])]
            basis.compare(line, matches[0] if len(matches) == 1 else "", BOUNDARY, "Effort split by role",
                          approach, "effort", part=role)

        if approach not in stream_groups:
            continue
        scopes = stream_groups[approach]
        keys = tuple("+".join(scope) for scope in scopes)
        stream_labels = tuple(scope[0] if len(scope) == 1 else f"{scope[0]} to {scope[-1]}" for scope in scopes)
        stream_item = "Parallel streams"
        prefix = f"{stream_item}:"
        segments = [segment.strip() for segment in re.split(r"<br\s*/?>", block)]
        stream_lists = [segment.removeprefix(prefix) for segment in segments if segment.startswith(prefix)]
        misplaced = any(re.match(r"\s*(?:PH-|Parallel streams\s*:)", cell, re.IGNORECASE)
                        for segment in segments if not segment.startswith(prefix) for cell in segment.split(";"))
        entries = ([cell.partition(":") for cell in re.split(THROUGHPUT_SEPARATOR, stream_lists[0])]
                   if len(stream_lists) == 1 else [])
        key = (BOUNDARY, stream_item, approach, "count", "", "")
        if (misplaced or tuple(label.strip() for label, _, _ in entries) != stream_labels
                or not all(sep and text.strip() for _, sep, text in entries)):
            layout.errors.append(f"{DOC}:{line}: {tag} Blitzy {stream_item} must list these groups once in order: "
                                 f"{'; '.join(stream_labels)}")
            # A stale group list is a Document 5 error, not a missing basis publication.
            basis.used.add(key)
            continue

        row = basis.get(*key)
        if row and row["evidence_term"] == "ESTIMATED":
            for field in ("value", *BOUNDS):
                parts = [cell.partition("=") for cell in row[field].split(";")]
                if (tuple(part for part, _, _ in parts) != keys
                        or not all(sep and amount.strip() and "=" not in amount for _, sep, amount in parts)):
                    layout.errors.append(f"{BASIS}:{basis.index[key][0]}: {row['basis_id']} {field} must list "
                                         f"these stream keys once in order: {'; '.join(keys)}")
        for part, (_, _, text) in zip(keys, entries, strict=True):
            basis.compare(line, text.strip().removesuffix("."), *key, part=part)


ACCEPTANCE_DOC = "4-requirements-and-acceptance.md"
ACCEPTANCE_SECTION = "Acceptance criteria you sign off on"
ACCEPTANCE_TOPICS = {
    "AC-01": (r"T-48", r"census", r"reconciliation"), "AC-02": (r"census", r"fixture|vendor"),
    "AC-03": (r"census", r"unknown.value disposition", r"resolution work.item"),
    "AC-04": (r"counterparty", r"outcome", r"not passed"),
    "AC-05": (r"complete encoded size", r"consumer limit", r"boundary outcome"),
    "AC-06": (r"score", r"hybrid negotiation", r"rotation"), "AC-07": (r"selection.level", r"setting evidence"),
    "AC-08": (r"policy approvals", r"same built artifact"), "AC-09": (r"T-47", r"observed outcome"),
    "AC-10": (r"T-32", r"observed recovery"),
}
# These are shared concepts, not duplicate prose: the catalog summarizes the full phase evidence.
EXIT_TOPICS = (
    ((r"fresh mutual TLS", r"both roles", r"validated (?:new )?chains?", r"membership", r"cache",
      r"trust refusal", r"capacity", r"rollback"), ("AC-05", "AC-10")),
    ((r"PER", r"Band 1", r"parameter.resolution", r"dispositions?", r"gated items|gates"), ("AC-03",)),
    ((r"PER parity", r"complete.message capacity", r"rollback", r"partner", r"passes"), ("AC-04", "AC-05", "AC-09", "AC-10")),
    ((r"protocol and credential treatments", r"complete.message|complete encoded message", r"PH-5", r"prerequisites"),
     ("AC-05", "AC-08")),
    ((r"Quarkus runtime", r"connector", r"release prerequisites", r"rollback"), ("AC-10",)),
    ((r"console hardening", r"supported policy", r"user.visible parity"), ("AC-08", "AC-09")),
    ((r"directory", r"broker", r"partner gate|peer prerequisites", r"treatments|dispositions"), ("AC-04",)),
    ((r"Operator", r"prerequisites", r"treatments|dispositions"), ("AC-04", "AC-10")),
    ((r"profile", r"provider", r"certificate", r"custody", r"capacity", r"per.peer", r"open gates"), ("AC-04", "AC-05")),
    ((r"T-48", r"census", r"search coverage", r"reconcil\w*", r"exceptions?", r"retirement", r"unmet"), tuple(ACCEPTANCE_TOPICS)),
)
DELIVERABLE_TOPICS = (
    (r"cluster certificate SPI|TLS (?:ML-DSA )?authentication profile", r"membership", r"cache"),
    (r"PER", r"capacity", r"parity", r"rollback"),
    (r"component treatments|domain work|treatments", r"partner gates|prerequisites"),
    (r"defaults?", r"reconcil\w*"),
    (r"full codebase",),
)


def acceptance_references(text):
    ids = set()
    for match in re.finditer(r"\bAC-(\d{2})(?: to AC-(\d{2}))?\b", text):
        start, end = int(match[1]), int(match[2] or match[1])
        ids.update(f"AC-{n:02}" for n in range(start, end + 1))
    return ids


TEST_REFERENCE = r"\bT-\d+\b"
# Bind named catalog tests to the adjacent evidence, not to all criteria mentioned by the phase.
CATALOG_TEST_CONTEXTS = (
    ("AC-09", "parity", rf"\bparity(?: evidence)?\s*\(\s*({TEST_REFERENCE})\s*\)"),
    ("AC-10", "rollback", rf"\brollback(?: evidence)?\s*\(\s*({TEST_REFERENCE})\s*\)"),
    ("AC-01", "release census reconciliation", rf"({TEST_REFERENCE})\s+to reconcile the (?:pinned )?release census\b"),
)


def check_evidence_owners(layout, basis):
    document = (basis.root / ACCEPTANCE_DOC).read_text(encoding="utf-8")
    table = owned_table(document, ACCEPTANCE_DOC, ACCEPTANCE_SECTION, "ID|Population|Threshold|Closing evidence")
    if tuple(row[0] for _, row in table) != tuple(ACCEPTANCE_TOPICS):
        layout.errors.append(f"{ACCEPTANCE_DOC}:1: expected one ordered acceptance row AC-01 through AC-10")
    closing_tests = {}
    for line, (criterion, _, _, evidence) in table:
        if criterion in ACCEPTANCE_TOPICS and not covers(evidence, ACCEPTANCE_TOPICS[criterion]):
            layout.errors.append(f"{ACCEPTANCE_DOC}:{line}: {criterion} lacks its required closing-evidence anchors")
        closing_tests[criterion] = set(re.findall(TEST_REFERENCE, visible_prose(evidence)))
    for milestone, (topics, criteria) in zip(MILESTONES, EXIT_TOPICS):
        phase = basis.phases[milestone]
        references = acceptance_references(phase.exit)
        if not covers(phase.exit, topics) or not set(criteria) <= references <= ACCEPTANCE_TOPICS.keys():
            layout.errors.append(f"{DOC}:{phase.line}: {SEQUENCING} {milestone} must identify its closing evidence and acceptance criteria")
    return closing_tests


def check_catalog_tests(layout, line, milestone, exit_text, phase_criteria, closing_tests):
    text = visible_prose(exit_text)
    contexts = {match.span(1): (criterion, topic) for criterion, topic, pattern in CATALOG_TEST_CONTEXTS
                for match in re.finditer(pattern, text, re.IGNORECASE)}
    for test in re.finditer(TEST_REFERENCE, text):
        criterion, topic = contexts.get(test.span(), (None, None))
        if criterion is None:
            layout.errors.append(f"{DOC}:{line}: {milestone} {test[0]} must be attached to its named closing evidence")
        elif criterion not in phase_criteria or test[0] not in closing_tests.get(criterion, ()):
            layout.errors.append(f"{DOC}:{line}: {milestone} {test[0]} does not own {topic} evidence; "
                                 f"use the closing test for {criterion} in {ACCEPTANCE_DOC}")


def check_deliverable(layout, basis, line, group, deliverable):
    start, end = SPANS[group]
    milestone = MILESTONES[end - 1]
    phases = PHASES[start - 1:end]
    phase_refs = tuple(re.findall(r"\bPH-\d+(?:\.\d+)?\b", deliverable))
    spans = (phases, (phases[0], phases[-1])) if len(phases) > 1 else (phases,)
    if group == "Total":
        spans += ((),)
    topics = DELIVERABLE_TOPICS[GROUPS.index(group)]
    owned = " ".join(f"{basis.phases[m].entry} {basis.phases[m].exit}" for m in MILESTONES[start - 1:end])
    if (phase_refs not in spans or tuple(re.findall(r"\bM-\d{2}\b", deliverable)) != (milestone,)
            or not covers(deliverable, topics) or (group != "Total" and not covers(owned, topics))):
        layout.errors.append(f"{DOC}:{line}: {group} deliverable must identify its phase span and {milestone} sequencing evidence")


def check_roadmaps(layout, basis):
    closing_tests = check_evidence_owners(layout, basis)
    for approach, section in ROADMAPS.items():
        last = "Engineering deliverable" if approach == "without" else "Execution and verification"
        table = layout.table(section, "Phased codebase schedule and sizing", f"Phase|Timeline with staffing|Person-hours|{last}", GROUPS)
        for group in GROUPS:
            if group not in table:
                continue
            line, (_, timeline, effort, deliverable) = table[group]
            check_deliverable(layout, basis, line, group, deliverable)
            prefix = "peak staffing" if group == "Total" else "staffing"
            m = re.fullmatch(rf"Elapsed:\s*(.+?);\s*{prefix}:\s*(.+)", timeline)
            for measure, text in (("elapsed", m[1] if m else ""), ("staffing", m[2] if m else ""), ("effort", effort)):
                basis.compare(line, text, section, group, approach, measure)
    seq = layout.table(WITH, "Program milestones by sequence step", "Milestone|Step start|Step end|Rollup|Domain|Conditional span", MILESTONES)
    catalog = layout.table(WITH, "Milestone catalog", "ID|Step|Workstream|With Blitzy|Without Blitzy|Exit criterion", MILESTONES)
    finish = layout.table(WITH, FINISH, "Milestone|Without Blitzy|With Blitzy", MILESTONES)
    for i, milestone in enumerate(MILESTONES):
        domain = DOMAINS[i]
        if milestone in seq:
            line, (_, start, end, rollup, shown_domain, conditional) = seq[milestone]
            basis.compare(line, start, WITH, SEQUENCE, "both", "step", milestone, domain)
            step = i + 1
            group = next(g.split()[0] for g, (low, high) in SPANS.items() if low <= step <= high)
            gated = "yes" if basis.phases[milestone].conditional else "no"
            if (start, end, rollup, shown_domain, conditional.lower()) != (str(step), str(step), group, domain or "None", gated):
                layout.errors.append(f"{DOC}:{line}: {milestone} must be step {step} in {group}, domain {domain or 'None'}, "
                                     f"conditional {gated} per {SEQUENCING} and {BACKLOG}")
        if milestone in catalog:
            line, (_, step, stream, with_blitzy, without, exit_text) = catalog[milestone]
            basis.compare(line, step, WITH, SEQUENCE, "both", "step", milestone, domain)
            if stream != WORKSTREAMS[i]:
                layout.errors.append(f"{DOC}:{line}: {milestone} workstream must be {WORKSTREAMS[i]}")
            topics, _ = EXIT_TOPICS[i]
            phase_criteria = acceptance_references(basis.phases[milestone].exit)
            if not covers(exit_text, topics) or not acceptance_references(exit_text) <= phase_criteria:
                layout.errors.append(f"{DOC}:{line}: {milestone} exit must reflect its {SEQUENCING} evidence and acceptance criteria")
            check_catalog_tests(layout, line, milestone, exit_text, phase_criteria, closing_tests)
            basis.compare(line, with_blitzy, WITH, FINISH, "with", "finish", milestone, domain)
            basis.compare(line, without, WITH, FINISH, "without", "finish", milestone, domain)
        if milestone in finish:
            line, (_, without, with_blitzy) = finish[milestone]
            basis.compare(line, without, WITH, FINISH, "without", "finish", milestone, domain)
            basis.compare(line, with_blitzy, WITH, FINISH, "with", "finish", milestone, domain)


def check_details(layout, basis, smaller_labels):
    domain_labels = tuple(f"{m} / {d}" for m, domain in zip(MILESTONES, DOMAINS)
                          for d in ([domain] if domain else sorted({d for _, d in COMPONENTS.values()})))
    columns = "Milestone and scope|Without Blitzy|With Blitzy"
    domain_table = layout.table(WITH, DOMAIN_EFFORT, columns.replace("|Without", "|Charged files|Without"), domain_labels,
                                key=lambda label: label.replace(r"\*", "").replace("*", ""))
    smaller = layout.table(WITH, DETAIL, columns, smaller_labels, key=lambda label: label.rstrip("\\*"))
    governance = layout.table(WITH, GOVERNANCE, columns, MILESTONES,
                              key=lambda label: label.split(" / ")[0].rstrip("\\*"))
    for item, table in ((DOMAIN_EFFORT, domain_table), (DETAIL, smaller), (GOVERNANCE, governance)):
        for label, (line, row) in table.items():
            milestone, _, domain = label.partition(" / ")
            if item == DOMAIN_EFFORT:
                basis.compare(line, row[1], WITH, DOMAIN_COUNT, "both", "count", milestone, domain)
            phase = basis.phases.get(milestone)
            if phase and ("*" in row[0]) != phase.conditional:
                layout.errors.append(f"{DOC}:{line}: {milestone} conditional marker differs from {SEQUENCING} and {BACKLOG}")
            for approach, text in zip(APPROACHES, row[-2:]):
                basis.compare(line, text, WITH, item, approach, "effort", milestone, domain)
    comparison = layout.table(WITH, "Quantitative comparison summary", "Metric|Without|With|Net compression", COMPARISON)
    for item, (line, (_, without, with_blitzy, compression)) in comparison.items():
        if item in COMPARISON:
            basis.compare(line, without, WITH, item, "without", COMPARISON[item])
            basis.compare(line, with_blitzy, WITH, item, "with", COMPARISON[item])
            basis.compare(line, compression, WITH, item, "both", "compression")


def check_first_project(layout, basis):
    step_topics = {
        "**Analyze**": (r"WI-166", r"WI-154", r"cluster", r"profile", r"credential backends"),
        "**Build**": (r"G1", r"WI-153", r"cluster certificates", r"SPI", r"trust"),
        "**Close parity**": (r"M-01", r"M-03", r"trust", r"parity", r"capacity", r"rollback"),
    }
    steps = layout.table(FIRST, "", "Proposed step|Work and evidence", step_topics)
    layout.check_slice_box()
    for step, (line, (_, evidence)) in steps.items():
        if step in step_topics and not covers(evidence, step_topics[step]):
            layout.errors.append(f"{DOC}:{line}: {step} must identify the first-project work and evidence")
    layout.table(FIRST, "Building block view", "Block|Responsibility|Dependencies", (
        "Certificate SPI and provider factory", "Database-backed credentials", "File-backed credentials", "JGroups channel and verification",
    ))
    layout.table(FIRST, "Provided and required interface contracts", "Interface|Contract|Provided by|Required by", (
        "Certificate SPI", "Database credential read and write", "File key and trust stores", "EXT-41 outbound and EXT-84 inbound", "Readiness and rollback record",
    ))
    pod = layout.table(FIRST, "Verification pod sizing", "Role|Full-time equivalents|Person-hours|Responsibility", ROLES)
    for role, (line, (_, staff, effort, _)) in pod.items():
        basis.compare(line, staff, FIRST, role, "with", "staffing")
        basis.compare(line, effort, FIRST, role, "with", "effort")
    layout.table(FIRST, "Architecture decision records", "ADR identifier and title|Decision|Considered alternatives|Technical consequence",
                 ("ADR-01", "ADR-02", "ADR-03"), key=lambda label: label.split()[0])
    for line, section, text in layout.lines:
        if section == FIRST and "First project charged files" in text:
            match = re.search(rf"\b({NUMBER}|[a-z]+) of the ({NUMBER}) distinct charged paths", text)
            words = ("zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten",
                     "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen",
                     "nineteen", "twenty")
            if match:
                value = match[1]
                basis.compare(line, str(words.index(value)) if value in words else value, FIRST, "First project charged files", "both", "count")
                basis.compare(line, match[2], BOUNDARY, "Total charged files", "both", "count")
            else:
                layout.errors.append(f"{DOC}:{line}: expected first-project and total distinct charged path counts")
            if not re.search(r"\bcloses at M-03\b", text):
                layout.errors.append(f"{DOC}:{line}: the first project must close at M-03")
            break
    else:
        layout.errors.append(f"{DOC}:1: missing first-project charged-file count sentence")


def read_allocation(root, errors):
    seen, charged, deferred, phases, domains = {}, {}, {}, Counter(), Counter()
    for line, row in rows(root, ALLOCATION, "charged path work_item_id component phase"):
        path, phase, component, flag = (row[k] for k in ("path", "phase", "component", "charged"))
        if not path or component not in COMPONENTS or flag not in {"yes", "no"}:
            errors.append(f"{ALLOCATION}:{line}: invalid path, component or charge flag")
            continue
        if row["work_item_id"]:
            seen.setdefault(path, line)
        elif flag == "no":
            deferred[path] = COMPONENTS[component][0]
        if flag != "yes":
            continue
        if path in charged:
            first, prev_phase, _ = charged[path]
            errors.append(f"{ALLOCATION}:{line}: {path} charged twice ({prev_phase} at row {first}; {phase} at row {line})")
            continue
        if phase not in PHASES or not row["work_item_id"]:
            errors.append(f"{ALLOCATION}:{line}: a charged path requires a schedule phase and work item")
            continue
        name, domain = COMPONENTS[component]
        charged[path] = line, phase, name
        phases[phase] += 1
        domains[phase, domain] += 1
    for path in seen.keys() - charged.keys():
        errors.append(f"{ALLOCATION}:{seen[path]}: {path} is touched but never charged")
    accounted = Counter(name for _, _, name in charged.values()) + Counter(deferred.values())
    size_names = set()
    for line, row in rows(root, SIZING, "component affected_files"):
        name = row["component"]
        if name in size_names or row["affected_files"] != str(accounted[name]):
            errors.append(f"{SIZING}:{line}: {name}: expected one sizing row with {accounted[name]} distinct affected files")
        size_names.add(name)
    if size_names != {name for name, _ in COMPONENTS.values()}:
        errors.append(f"{SIZING}:1: sizing must account for each component once")
    return phases, domains


def check_charge_rows(basis, phases, domains):
    for (section, item, _, measure, milestone, domain), (line, row) in basis.index.items():
        if measure != "count" or row["approach"] != "both":
            continue
        try:
            start, end = int(row["step_start"]), int(row["step_end"])
            if item == DOMAIN_COUNT:
                expected_span = (MILESTONES.index(milestone) + 1,) * 2
            elif section == FIRST:
                expected_span = (1, 3)
            else:
                expected_span = SPANS[item.removesuffix(" charged files")]
            if (start, end) != expected_span:
                raise ValueError
        except (ValueError, KeyError):
            basis.errors.append(f"{BASIS}:{line}: {row['basis_id']} has an invalid charge-count phase span")
            continue
        wanted = sum(domains[phase, domain] if domain else phases[phase] for phase in PHASES[start - 1:end])
        if row["value"] != str(wanted):
            basis.errors.append(f"{BASIS}:{line}: {row['basis_id']} should count {wanted} distinct charged files")


def smaller_milestones(charged):
    """Select the eight least-charged phases without breaking ties at the cutoff."""
    ranked = sorted(range(len(PHASES)), key=lambda i: charged.get(PHASES[i], 0))
    last, first_excluded = (PHASES[i] for i in ranked[SMALLER_COUNT - 1:SMALLER_COUNT + 1])
    count = charged.get(last, 0)
    if count == charged.get(first_excluded, 0):
        raise ValueError(f"{ALLOCATION}: smaller-phase cutoff is ambiguous: {last} and {first_excluded} each charge {count} files")
    return tuple(MILESTONES[i] for i in sorted(ranked[:SMALLER_COUNT]))


@dataclass(frozen=True)
class Unresolved:
    reason: str


def unavailable(approach, name, scope):
    return Unresolved(f"Unavailable input: {approach} / {name} / {scope}.")


def arithmetic_rates(root):
    rates = {}
    for line, row in rows(root, ASSUMPTIONS, "approach name applies_to status low expected high"):
        approach, name, applies_to = (row[field] for field in ("approach", "name", "applies_to"))
        if row["status"] == "unknown" and not any(row[b] for b in BOUNDS):
            bounds = unavailable(approach, name, applies_to)
        elif row["status"] == "ESTIMATED":
            try:
                bounds = tuple(Fraction(Decimal(row[b])) for b in BOUNDS)
                if not 0 <= bounds[0] <= bounds[1] <= bounds[2]:
                    raise ValueError
            except (InvalidOperation, OverflowError, ValueError) as exc:
                raise ValueError(f"{ASSUMPTIONS}:{line}: {name} requires finite, nonnegative, ordered endpoints") from exc
        else:
            raise ValueError(f"{ASSUMPTIONS}:{line}: {name} requires ESTIMATED bounds or unknown with three empty bounds")
        scopes = applies_to.split(";") if name == "streams" else (applies_to,)
        for scope in scopes:
            key = approach, name, scope
            if key in rates:
                raise ValueError(f"{ASSUMPTIONS}:{line}: duplicate arithmetic input {' / '.join(key)}")
            rates[key] = bounds
    return rates


def first_unresolved(bands):
    return next((band for band in bands if isinstance(band, Unresolved)), None)


def combine(bands, operation=sum):
    return first_unresolved(bands) or tuple(operation(values) for values in zip(*bands, strict=True))


def product(left, right):
    return first_unresolved((left, right)) or tuple(x * y for x, y in zip(left, right, strict=True))


def quotient(numerator, denominator, operand):
    if missing := first_unresolved((numerator, denominator)):
        return missing
    if denominator[0] == 0:
        return Unresolved(f"Undefined result: {operand} is zero.")
    return tuple(Fraction(n) / d for n, d in zip(numerator, reversed(denominator), strict=True))


def zero_with_known_inputs(*bands):
    return (0, 0, 0) if any(not isinstance(band, Unresolved) for band in bands) else bands[0]


def publication(bounds, places):
    scale = 10 ** places
    return tuple(Fraction(fn(v * scale), scale) for fn, v in zip((floor, round, ceil), bounds, strict=True))


def check_availability(basis, key, result, rule, *, compression_missing=None):
    """Return the location and row only when a computed value is available for comparison."""

    def describes_compression_cause(text):
        # Preserve the descriptive wording accepted for older publications, but never
        # interpret an incorrect machine-readable reason as that looser wording.
        if text.casefold().startswith(("unavailable input:", "undefined result:")):
            return False
        reason = " ".join(visible_prose(text).casefold().split())
        names = (r"(?:without[ -]blitzy|baseline|(?:traditional )?gsi)", r"(?:with[ -]blitzy|assisted)")
        detail = (r"(?:approach|comparison|inputs?|data|values?|estimates?|low|lower|expected|high|upper"
                  r"|bounds?|endpoints?|denominator)")
        details = rf"(?:['’]s)?(?: {detail})*"
        subjects = tuple(name + details for name in names)
        copula = r"(?:is|are|was|were|remains?) "
        missing = (r"(?:unresolved|missing|unavailable|unknown|to be verified|not (?:yet )?(?:available|resolved|known)"
                   r"|(?:cannot|could not) be (?:computed|estimated|resolved))")

        def reports_missing(subject):
            return re.search(rf"\b(?:{subject}) (?:{copula}{missing}\b|{missing}(?=$|[.,;:]))"
                             rf"|(?<!not )\b{missing} (?:(?:{detail} )*(?:for|from) )?(?:the )?(?:{subject})\b",
                             reason)

        baseline, assisted = names
        both = rf"(?:both{details}|(?:{baseline} and {assisted}|{assisted} and {baseline}){details})"
        reported = APPROACHES if reports_missing(both) else tuple(
            approach for approach, subject in zip(APPROACHES, subjects, strict=True) if reports_missing(subject)
        )
        if compression_missing:
            return reported == compression_missing

        zero = r"(?:zero|0(?:\.0+)?)(?![\w-]|\.\d)"

        def reports_zero(subject):
            return re.search(rf"\b(?:{subject}) (?:{copula}{zero}"
                             rf"|(?:has|includes|contains) (?:a )?{zero} (?:denominator|bounds?|endpoints?)\b)", reason)

        if reported:
            return False
        if reports_zero(subjects[1]):
            return False
        if reports_zero(subjects[0]):
            return True
        # In 1 - with / without, an unqualified denominator is the baseline.
        return bool(reports_zero("denominator" + details)
                    or re.search(rf"(?:^|\b(?:because of|due to) )(?:a |the )?{zero} (?:{baseline} )?denominator\b", reason)
                    or re.search(rf"(?:^|\b(?:because of|due to|would cause) )division by {zero}", reason))

    line, row = basis.index.get(key, (1, None))
    if row is None:
        basis.errors.append(f"{BASIS}:1: missing arithmetic row for {' / '.join(filter(None, key))}")
        return None
    loc = f"{BASIS}:{line}: {row['basis_id']} {row['approach']}"
    if isinstance(result, Unresolved):
        if (row["value"] != "to be verified" or row["evidence_term"] != "unknown"
                or any(row[field] for field in (*BOUNDS, "assumption_ids"))):
            basis.errors.append(f"{loc}: {rule}; expected to be verified with a stated reason: {result.reason}")
        elif row["assumption"] != result.reason and not (
            compression_missing is not None and describes_compression_cause(row["assumption"])
        ):
            basis.errors.append(f"{loc}: {rule}; stated reason must identify that cause; "
                                f"expected {result.reason!r}; found {row['assumption']!r}")
        return None
    if row["evidence_term"] != "ESTIMATED" or row["value"] == "to be verified":
        basis.errors.append(f"{loc}: {rule}; expected an ESTIMATED value, not {row['value']!r}")
        return None
    return loc, row


def check_published(basis, key, exact, rule, *, expected=None, compression_missing=None):
    checked = check_availability(basis, key, exact, rule, compression_missing=compression_missing)
    if checked is None:
        return None
    loc, row = checked
    try:
        value = Fraction(Decimal(row["value"]))
        actual = tuple(Fraction(Decimal(row[b])) for b in BOUNDS)
    except (InvalidOperation, OverflowError, ValueError):
        basis.errors.append(f"{loc}: {rule}; published estimates must contain finite decimal values")
        return None
    places = 4 if key[3] == "compression" else 2
    wanted = publication(exact, places)
    if expected is not None:
        wanted = wanted[0], expected, wanted[2]
    if actual != wanted or value != wanted[1]:
        display = " / ".join(f"{v:.{places}f}" for v in wanted)
        basis.errors.append(f"{loc}: {rule}; expected low/expected/high {display}")
    return actual


def check_pod(basis, rate, pool, window):
    def check(role, measure, exact, rule, **kwargs):
        return check_published(basis, (FIRST, role, "with", measure, "", ""), exact, rule, **kwargs)

    operand = "M-03 elapsed hours times productive share"
    total = check(ROLES[-1], "effort", pool, "pod person-hours must equal P1 plus P2")
    check(ROLES[-1], "staffing", quotient(pool, window, operand),
          "pod staffing must use the P1 plus P2 pool over the M-03 productive window")
    roles = ROLES[:-1]
    hours = [product(pool, rate("with", "role_share", role)) for role in roles]
    missing = first_unresolved(hours)
    centers = [None] * len(roles)
    if missing is None:
        raw_cents = [band[1] * 100 for band in hours]
        cents = list(map(floor, raw_cents))
        # Allocate expected display cents; marginal endpoints are not simultaneous allocations.
        remainder = round(pool[1] * 100) - sum(cents)
        if sum(raw_cents) == pool[1] * 100:
            order = sorted(range(len(roles)), key=lambda i: raw_cents[i] - cents[i], reverse=True)
            for i in order[:remainder]:
                cents[i] += 1
            centers = [Fraction(c, 100) for c in cents]
        else:
            basis.errors.append(f"{BASIS}:1: expected assisted role shares must split the P1 plus P2 pool")
    parts = []
    for role, effort, center in zip(roles, hours, centers, strict=True):
        # The published role hours reconcile across all roles; each FTE uses only its own share.
        parts.append(check(role, "effort", missing or effort,
                           "role effort must use its share of the pod pool", expected=center))
        check(role, "staffing", quotient(effort, window, operand),
              "role staffing must use exact role effort over the M-03 productive window")
    if total is not None and all(part is not None for part in parts) and sum(part[1] for part in parts) != total[1]:
        basis.errors.append(f"{BASIS}:1: expected role person-hours must add up to the expected pod total")


def check_rollups(basis, charged, domain_counts, smaller, rates, stream_groups):
    """Recompute from raw inputs and round only when checking published rows."""
    def rate(approach, name, scope="all"):
        key = approach, name, scope
        return rates[key] if key in rates else unavailable(*key)

    def rollup(series, measure, start, end):
        values = series[measure][start:end]
        if measure != "staffing":
            return combine(values)
        staffed = [value for phase, value in zip(PHASES[start:end], values, strict=True) if charged[phase]]
        return combine(staffed, max) if staffed else zero_with_known_inputs(*values)

    domains = sorted({domain for _, domain in COMPONENTS.values()})
    paired = {}
    for approach, section in ROADMAPS.items():
        effort_rate = rate(approach, "effort_per_file")
        elapsed_rate = rate(approach, "elapsed_per_file")
        productive = rate(approach, "productive_share")
        governance = rate(approach, "governance_effort")
        for item, measure, scalar in (("Person-hours per affected file", "effort", effort_rate),
                                      ("One-stream elapsed time per affected file", "elapsed", elapsed_rate),
                                      (PRODUCTIVE, "staffing", productive)):
            check_published(basis, (BOUNDARY, item, approach, measure, "", ""), scalar,
                            f"{item} must use the approach's input")
        for item, measure, bands in (
            ("Parallel streams", "count", [rate(approach, "streams", scope[0])
                                           for scope in stream_groups.get(approach, ())]),
            ("Effort split by role", "effort", [rate(approach, "role_share", role) for role in ROLES[:-1]]),
        ):
            if bands:
                check_availability(basis, (BOUNDARY, item, approach, measure, "", ""), first_unresolved(bands) or bands[0],
                                   f"{item} requires all of its approach's inputs")

        series = {measure: [] for measure in ("effort", "elapsed", "staffing")}
        for phase, m, domain in zip(PHASES, MILESTONES, DOMAINS, strict=True):
            n = charged[phase]
            streams = rate(approach, "streams", phase)
            hours = product(effort_rate, (n,) * 3)
            if n:
                duration = quotient(product(elapsed_rate, (n,) * 3), streams, f"parallel streams in {phase}")
                staff = quotient(hours, product(duration, productive), f"productive elapsed hours in {phase}")
            else:
                duration = zero_with_known_inputs(elapsed_rate, streams)
                staff = zero_with_known_inputs(hours, duration, productive)
            for measure, bounds in zip(series, (hours, duration, staff), strict=True):
                series[measure].append(bounds)
            finish = combine(series["elapsed"])
            check_published(basis, (WITH, FINISH, approach, "finish", m, domain), finish,
                            f"{m} finish must accumulate exact phase durations")
            by_domain = (domain,) if domain else domains
            domain_total = sum(domain_counts[phase, d] for d in by_domain)
            if approach == "without" and domain_total != n:
                basis.errors.append(f"{ALLOCATION}:1: {m} phase-by-domain charges sum to {domain_total}, not {n}")
            for d in by_domain:
                count = domain_counts[phase, d]
                check_published(basis, (WITH, DOMAIN_EFFORT, approach, "effort", m, d),
                                product(effort_rate, (count,) * 3),
                                f"{m} / {d} effort must use its {count} uniquely charged files")
            if m in smaller:
                check_published(basis, (WITH, DETAIL, approach, "effort", m, ""), hours,
                                f"{m} smaller-phase effort must repeat its phase total")
            check_availability(basis, (WITH, GOVERNANCE, approach, "effort", m, ""), governance,
                               f"{m} governance effort requires the approach's governance rate")
        for group, (start, end) in SPANS.items():
            for measure in series:
                exact = rollup(series, measure, start - 1, end)
                check_published(basis, (section, group, approach, measure, "", ""), exact,
                                f"{group} {measure} must reconcile to its exact phase values")
        first_end = SPANS[GROUPS[1]][1]
        first_finish = rollup(series, "elapsed", 0, first_end)
        comparisons = {
            "Benchmark slice": elapsed_rate,
            "First project": first_finish,
            "Full codebase": rollup(series, "elapsed", 0, len(PHASES)),
            "Total sized engineering hours": rollup(series, "effort", 0, len(PHASES)),
            "Peak engineering staffing": rollup(series, "staffing", 0, len(PHASES)),
        }
        for item, exact in comparisons.items():
            key = (WITH, item, approach, COMPARISON[item], "", "")
            check_published(basis, key, exact, f"{item} must use the exact approach-specific measure")
            paired[approach, item] = exact
        if approach == "with":
            pool = rollup(series, "effort", 0, first_end)
            check_pod(basis, rate, pool, product(first_finish, productive))
    for index, item in enumerate(COMPARISON):
        baseline, assisted = (paired[a, item] for a in APPROACHES)
        baseline_id = COMPARISON_START + 3 * index
        ratio = quotient(assisted, baseline, f"without Blitzy {item.lower()} (SB-{baseline_id:03})")
        unresolved = isinstance(ratio, Unresolved)
        compression = ratio if unresolved else tuple(1 - q for q in reversed(ratio))
        missing = tuple(a for a in APPROACHES if isinstance(paired[a, item], Unresolved))
        rule = f"{item} compression must be 1 - with / without using opposite exact bounds"
        if missing:
            inputs = " and ".join(f"{a}-Blitzy" for a in missing)
            rule = f"{item} compression has unresolved comparison input: {inputs}"
        elif unresolved:
            rule = f"{item} compression has a zero without-Blitzy denominator"
        check_published(basis, (WITH, item, "both", "compression", "", ""), compression, rule,
                        compression_missing=missing if unresolved else None)


def run(root: Path) -> list[str]:
    errors = []
    location = ALLOCATION
    try:
        charged, domains = read_allocation(root, errors)
        smaller = smaller_milestones(charged)
        location = BASIS
        basis = Schedule(root, errors, smaller=smaller)
        check_charge_rows(basis, charged, domains)
        location = ASSUMPTIONS
        stream_groups = read_stream_groups(root, errors)
        location = DOC
        layout = Layout((root / DOC).read_text(encoding="utf-8"), errors)
        check_boundary(layout, basis, stream_groups)
        check_roadmaps(layout, basis)
        check_details(layout, basis, smaller)
        check_first_project(layout, basis)
        layout.check_order()
        basis.check_coverage()
        location = ASSUMPTIONS
        rates = arithmetic_rates(root)
        location = BASIS
        check_rollups(basis, charged, domains, smaller, rates, stream_groups)
    except (OSError, UnicodeError, csv.Error, ValueError, InvalidOperation) as exc:
        message = str(exc)
        errors.append(message if message.startswith(f"{location}:") else f"{location}:1: {message}")
    return errors
