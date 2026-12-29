"""Check the implementation plan's schedule layout and reconcile it with the basis."""

import csv
import re
from collections import Counter
from decimal import ROUND_CEILING, Decimal, InvalidOperation
from pathlib import Path

TITLE = "Schedule format and basis reconciliation"
DOC = "5-implementation-plan.md"
BASIS = "data/5-schedule-basis.csv"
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
SMALLER = tuple(MILESTONES[i] for i in (0, 1, 2, 4, 5, 6, 7, 9))
SEQUENCE = "Milestone sequence"
FINISH = "Milestone finish comparison"
DOMAIN_EFFORT = "Person-hours by phase and domain"
DOMAIN_COUNT = "Charged files by phase and domain"
DETAIL = "Smaller phases"
GOVERNANCE = "Technical governance"
PRODUCTIVE = "Productive hours per person per elapsed hour"
MILESTONE_ITEMS = {SEQUENCE, FINISH, DOMAIN_EFFORT, DOMAIN_COUNT, DETAIL, GOVERNANCE}
COMPARISON = {"Benchmark slice": "elapsed", "First project": "elapsed", "Full codebase": "elapsed",
              "Total sized engineering hours": "effort", "Peak engineering staffing": "staffing"}
NUMBER = r"[-+]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?%?"
ESTIMATE = re.compile(rf"ESTIMATED ({NUMBER}) \(({NUMBER}) to ({NUMBER})\)(?: (.+))?")
DISPLAY_UNITS = {
    "elapsed hours": {"h", "elapsed hours"}, "person-hours": {"person-hours"},
    "full-time equivalents": {"FTE", "full-time equivalents"},
}
SPLIT_CELLS = re.compile(r"(?<!\\)\|")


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


class Schedule:
    def __init__(self, root, errors):
        self.errors = errors
        self.index = {}
        self.used = set()
        ids = set()
        columns = ("basis_id section item approach measure milestone_id domain value unit evidence_term "
                   "step_start step_end conditional rollup_row low expected high assumption")
        for line, row in rows(root, BASIS, columns):
            section, item, approach, measure, milestone, domain = (
                row[k] for k in ("section", "item", "approach", "measure", "milestone_id", "domain")
            )
            key = section, item, approach, measure, milestone if item in MILESTONE_ITEMS else "", domain
            if key in self.index or row["basis_id"] in ids:
                errors.append(f"{BASIS}:{line}: duplicate schedule key or ID {row['basis_id']}")
                continue
            ids.add(row["basis_id"])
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
        lines = document.splitlines()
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

    def check_order(self):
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



def check_boundary(layout, basis):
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
    lists = (
        ("Parallel streams", "count", ("PH-1+PH-2+PH-3", "PH-4.1", "PH-4.2+PH-4.3+PH-4.4+PH-4.5", "PH-5+PH-6")),
        ("Effort split by role", "effort", ROLES[:-1]),
    )
    for tag, block in zip(blocks[1::2], blocks[2::2]):
        block = re.sub(r"\s*\[data/[^\]]+\]", "", block)
        values = re.split(r"<br\s*/?>|;\s*", block)
        for label, item, measure in rates:
            prefix = f"{label}:"
            found = [cell.strip()[len(prefix):].strip() for cell in values if cell.strip().casefold().startswith(prefix.casefold())]
            basis.compare(line, found[0] if len(found) == 1 else "", BOUNDARY, item, tag.lower(), measure)
        for item, measure, parts in lists:
            for part in parts:
                start, *rest = part.split("+")
                label = f"{start} to {rest[-1]}" if rest else start
                prefix = f"{label}:"
                matches = [suffix.strip().removesuffix(".") for cell in values
                           if (suffix := cell.partition(prefix)[2])]
                basis.compare(line, matches[0] if len(matches) == 1 else "", BOUNDARY, item, tag.lower(), measure, part=part)


def check_roadmaps(layout, basis):
    for approach, section in ROADMAPS.items():
        last = "Engineering deliverable" if approach == "without" else "Execution and verification"
        table = layout.table(section, "Phased codebase schedule and sizing", f"Phase|Timeline with staffing|Person-hours|{last}", GROUPS)
        for group in GROUPS:
            if group not in table:
                continue
            line, (_, timeline, effort, _) = table[group]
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
            row = basis.get(WITH, SEQUENCE, "both", "step", milestone, domain)
            basis.compare(line, start, WITH, SEQUENCE, "both", "step", milestone, domain)
            step = i + 1
            group = next(g.split()[0] for g, (low, high) in SPANS.items() if low <= step <= high)
            if (start, end, rollup) != (str(step), str(step), group):
                layout.errors.append(f"{DOC}:{line}: {milestone} must be step {step} in {group}")
            if row and (start, end, rollup, shown_domain, conditional.lower()) != (
                row["step_start"], row["step_end"], row["rollup_row"], domain or "None", row["conditional"]
            ):
                layout.errors.append(f"{DOC}:{line}: {milestone} sequence metadata differs from {row['basis_id']}")
        if milestone in catalog:
            line, (_, step, stream, with_blitzy, without, _) = catalog[milestone]
            basis.compare(line, step, WITH, SEQUENCE, "both", "step", milestone, domain)
            if stream != WORKSTREAMS[i]:
                layout.errors.append(f"{DOC}:{line}: {milestone} workstream must be {WORKSTREAMS[i]}")
            basis.compare(line, with_blitzy, WITH, FINISH, "with", "finish", milestone, domain)
            basis.compare(line, without, WITH, FINISH, "without", "finish", milestone, domain)
        if milestone in finish:
            line, (_, without, with_blitzy) = finish[milestone]
            basis.compare(line, without, WITH, FINISH, "without", "finish", milestone, domain)
            basis.compare(line, with_blitzy, WITH, FINISH, "with", "finish", milestone, domain)


def check_details(layout, basis):
    domain_labels = tuple(f"{m} / {d}" for m, domain in zip(MILESTONES, DOMAINS)
                          for d in ([domain] if domain else sorted({d for _, d in COMPONENTS.values()})))
    columns = "Milestone and scope|Without Blitzy|With Blitzy"
    domain_table = layout.table(WITH, DOMAIN_EFFORT, columns.replace("|Without", "|Charged files|Without"), domain_labels,
                                key=lambda label: label.replace(r"\*", "").replace("*", ""))
    smaller = layout.table(WITH, DETAIL, columns, SMALLER, key=lambda label: label.rstrip("\\*"))
    governance = layout.table(WITH, GOVERNANCE, columns, MILESTONES,
                              key=lambda label: label.split(" / ")[0].rstrip("\\*"))
    for item, table in ((DOMAIN_EFFORT, domain_table), (DETAIL, smaller), (GOVERNANCE, governance)):
        for label, (line, row) in table.items():
            milestone, _, domain = label.partition(" / ")
            if item == DOMAIN_EFFORT:
                basis.compare(line, row[1], WITH, DOMAIN_COUNT, "both", "count", milestone, domain)
            reference = basis.get(WITH, item, "with", "effort", milestone, domain)
            if reference and ("*" in row[0]) != (reference["conditional"] == "yes"):
                layout.errors.append(f"{DOC}:{line}: {milestone} conditional marker differs from {reference['basis_id']}")
            for approach, text in zip(APPROACHES, row[-2:]):
                basis.compare(line, text, WITH, item, approach, "effort", milestone, domain)
    comparison = layout.table(WITH, "Quantitative comparison summary", "Metric|Without|With|Net compression", COMPARISON)
    for item, (line, (_, without, with_blitzy, compression)) in comparison.items():
        if item in COMPARISON:
            basis.compare(line, without, WITH, item, "without", COMPARISON[item])
            basis.compare(line, with_blitzy, WITH, item, "with", COMPARISON[item])
            basis.compare(line, compression, WITH, item, "both", "compression")


def check_first_project(layout, basis):
    layout.table(FIRST, "", "Proposed step|Work and evidence", ("**Analyze**", "**Build**", "**Close parity**"))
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


def check_allocation(root, basis):
    seen, charged, deferred, phases, domains = {}, {}, {}, Counter(), Counter()
    for line, row in rows(root, ALLOCATION, "charged path work_item_id component phase"):
        path, phase, component, flag = (row[k] for k in ("path", "phase", "component", "charged"))
        if not path or component not in COMPONENTS or flag not in {"yes", "no"}:
            basis.errors.append(f"{ALLOCATION}:{line}: invalid path, component or charge flag")
            continue
        if row["work_item_id"]:
            seen.setdefault(path, line)
        elif flag == "no":
            deferred[path] = COMPONENTS[component][0]
        if flag != "yes":
            continue
        if path in charged:
            first, prev_phase, _ = charged[path]
            basis.errors.append(f"{ALLOCATION}:{line}: {path} charged twice ({prev_phase} at row {first}; {phase} at row {line})")
            continue
        if phase not in PHASES or not row["work_item_id"]:
            basis.errors.append(f"{ALLOCATION}:{line}: a charged path requires a schedule phase and work item")
            continue
        name, domain = COMPONENTS[component]
        charged[path] = line, phase, name
        phases[phase] += 1
        domains[phase, domain] += 1
    for path in seen.keys() - charged.keys():
        basis.errors.append(f"{ALLOCATION}:{seen[path]}: {path} is touched but never charged")
    accounted = Counter(name for _, _, name in charged.values()) + Counter(deferred.values())
    size_names = set()
    for line, row in rows(root, SIZING, "component affected_files"):
        name = row["component"]
        if name in size_names or row["affected_files"] != str(accounted[name]):
            basis.errors.append(f"{SIZING}:{line}: {name}: expected one sizing row with {accounted[name]} distinct affected files")
        size_names.add(name)
    if size_names != {name for name, _ in COMPONENTS.values()}:
        basis.errors.append(f"{SIZING}:1: sizing must account for each component once")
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
    return phases


def band(row):
    if row is None or row["value"] == "to be verified":
        return None
    if row["evidence_term"] != "ESTIMATED":
        return (number(row["value"]),) * 3
    return tuple(number(row[b]) for b in BOUNDS)


def combine(bands, operation=sum):
    return None if None in bands else tuple(operation(values) for values in zip(*bands))


def check_rollups(basis, charged):
    domain_rows = {m: [d for (_, item, a, _, milestone, d) in basis.index
                       if item == DOMAIN_COUNT and a == "both" and m == milestone] for m in MILESTONES}
    for m, phase in zip(MILESTONES, PHASES):
        counts = [band(basis.get(WITH, DOMAIN_COUNT, "both", "count", m, d)) for d in domain_rows[m]]
        if sum(b[1] for b in counts if b) != charged[phase]:
            basis.errors.append(f"{BASIS}:1: {m} phase-by-domain charges do not sum to {charged[phase]}")
    for a, section in ROADMAPS.items():
        def validate(row, expected, rule):
            if row and expected is not None and band(row) != expected:
                line = next(line for line, member in basis.index.values() if member is row)
                basis.errors.append(f"{BASIS}:{line}: {row['basis_id']} {row['approach']}: {rule}")

        def group(name, measure, *, section=section, approach=a):
            return basis.get(section, name, approach, measure)

        finish = [band(basis.get(WITH, FINISH, a, "finish", m, d)) for m, d in zip(MILESTONES, DOMAINS)]
        effort = [combine([band(basis.get(WITH, DOMAIN_EFFORT, a, "effort", m, d)) for d in domain_rows[m]])
                  for m in MILESTONES]
        elapsed = []
        previous = (0, 0, 0)
        for m, phase, end in zip(MILESTONES, PHASES, finish):
            duration = None if end is None or previous is None else tuple(e - s for e, s in zip(end, previous))
            if duration is not None and (min(duration) <= 0 if charged[phase] else any(duration)):
                basis.errors.append(f"{BASIS}:1: {m} {a}: finishes must rise for charged phases and stay equal for uncharged phases")
            elapsed.append(duration)
            previous = end
        productive = band(basis.get(BOUNDARY, PRODUCTIVE, a, "staffing"))
        staffing = []
        for phase, hours, duration in zip(PHASES, effort, elapsed):
            if not charged[phase]:
                staffing.append((0, 0, 0))
            elif (hours and duration and productive and min(duration) > 0 and min(productive) > 0):
                staffing.append(tuple((h / (e * p)).quantize(Decimal(".01"), rounding=ROUND_CEILING)
                                      for h, e, p in zip(hours, reversed(duration), reversed(productive))))
            else:
                staffing.append(None)
        for g, (start, end) in SPANS.items():
            span = slice(start - 1, end)
            validate(group(g, "effort"), combine(effort[span]), f"{g} person-hours must sum its phase-by-domain effort")
            validate(group(g, "elapsed"), combine(elapsed[span]), f"{g} elapsed hours must sum its phase durations")
            validate(group(g, "staffing"), combine(staffing[span], max), f"{g} staffing must equal its highest phase staffing")
        for measure in ("effort", "elapsed", "staffing"):
            validate(group("Total", measure), combine([band(group(g, measure)) for g in GROUPS[:-1]],
                                                       max if measure == "staffing" else sum),
                     f"total {measure} must reconcile to P1 through P4")
        for m in SMALLER:
            validate(basis.get(WITH, DETAIL, a, "effort", m), effort[MILESTONES.index(m)], "smaller-phase detail must repeat the phase total")
        validate(basis.get(WITH, "First project", a, "elapsed"), finish[2], "first project must finish at M-03")
        validate(group("Total", "elapsed"), finish[-1], "M-10 must equal total elapsed time")
        for item, measure in list(COMPARISON.items())[2:]:
            validate(basis.get(WITH, item, a, measure), band(group("Total", measure)), f"{item} must equal the roadmap total")
    pod_hours = band(basis.get(FIRST, ROLES[-1], "with", "effort"))
    first_hours = combine([band(basis.get(WITH, g, "with", "effort")) for g in GROUPS[:2]])
    if pod_hours is not None and first_hours is not None and pod_hours[1] != first_hours[1]:
        basis.errors.append(f"{BASIS}:1: expected verification pod person-hours must equal P1 plus P2")
    for measure in ("effort", "staffing"):
        total = band(basis.get(FIRST, ROLES[-1], "with", measure))
        parts = combine([band(basis.get(FIRST, role, "with", measure)) for role in ROLES[:-1]])
        if total is not None and parts is not None and total != parts:
            basis.errors.append(f"{BASIS}:1: verification pod {measure} total must sum the role rows")


def run(root: Path) -> list[str]:
    errors = []
    location = BASIS
    try:
        basis = Schedule(root, errors)
        location = DOC
        layout = Layout((root / DOC).read_text(encoding="utf-8"), errors)
        check_boundary(layout, basis)
        check_roadmaps(layout, basis)
        check_details(layout, basis)
        check_first_project(layout, basis)
        layout.check_order()
        basis.check_coverage()
        location = ALLOCATION
        charged = check_allocation(root, basis)
        location = BASIS
        check_rollups(basis, charged)
    except (OSError, UnicodeError, csv.Error, ValueError, InvalidOperation) as exc:
        errors.append(f"{location}:1: {exc}")
    return errors
