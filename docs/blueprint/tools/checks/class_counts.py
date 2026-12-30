"""Compare published asset and class count claims to the CBOM, not to one another."""

import re
from collections import Counter, defaultdict
from pathlib import Path

from checks._inventory import CLASSES, COMPONENTS, DOCUMENTS, SCOPES, asset_rows, markdown_tables

TITLE = "Class counts"
TOTAL = "Total"
VULNERABLE = "Q-VULN-KX or Q-VULN-SIG"
VULNERABLE_CLASSES = {"Q-VULN-KX", "Q-VULN-SIG"}
CLASS_LABELS = {label.lower(): label for label in (*CLASSES, VULNERABLE)}
CLASS_LABELS.update({
    "q-vuln-kx and q-vuln-sig": VULNERABLE,
    "q-vuln-sig or q-vuln-kx": VULNERABLE,
    "q-vuln-sig and q-vuln-kx": VULNERABLE,
})
SCOPE_LABELS = {label.lower(): label for label in (*SCOPES, TOTAL)}
SCOPE_LABELS.update({"production": "PROD", "all": TOTAL, "all scopes": TOTAL, "overall": TOTAL})
COMPONENT_LABELS = {label.lower(): code for code, (name, _) in COMPONENTS.items() for label in (code, name)}
INTEGER = r"(?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)"
NUMBER_WORDS = {word: i for i, word in enumerate("zero one two three four five six seven eight nine ten".split())}
NUMBER_WORDS["none"] = 0
PROSE_COUNT = rf"(?<![\w.-])(?P<count>{INTEGER}|{'|'.join(NUMBER_WORDS)})(?![\w,.])"

# Bind each published baseline claim independently so a surviving figure cannot mask a missing one.
ASSET_TOTALS = (
    ("overall asset count", rf"\bCBOM\s+measures\s+{PROSE_COUNT}\s+assets\b", (TOTAL, TOTAL)),
    ("PROD asset count", rf"\b(?:including|of\s+which)\s+{PROSE_COUNT}\s+(?:PROD\s+assets|are\s+PROD)\b",
     (TOTAL, "PROD")),
)
BASELINE_CLAIMS = {
    DOCUMENTS[1]: ("Measured baseline and proposed footprint", ASSET_TOTALS),
    DOCUMENTS[2]: ("Whole-system requirements", (
        *ASSET_TOTALS,
        ("vulnerable PROD asset count", rf"{PROSE_COUNT}\s+PROD assets in {VULNERABLE}\b", (VULNERABLE, "PROD")),
        *((f"{name} PROD asset count", rf"{PROSE_COUNT}\s+in {name}\b", (name, "PROD"))
          for name in sorted(VULNERABLE_CLASSES)),
    )),
    DOCUMENTS[3]: ("Executive summary", (
        ("vulnerable PROD asset count", rf"{PROSE_COUNT}\s+PROD assets classified as quantum-vulnerable key exchange or"
         r" signatures\b", (VULNERABLE, "PROD")),
        ("UNKNOWN PROD asset count", rf"{PROSE_COUNT}\s+PROD assets whose algorithm or parameters are unknown\b",
         ("UNKNOWN", "PROD")),
    )),
}


def plain(text: str) -> str:
    return re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text).replace("*", "").replace("`", "").strip()


def prose_sections(path: Path) -> dict[str, list[tuple[int, str]]]:
    """Read prose under its current heading, excluding tables and evidence-limit statements."""
    sections = defaultdict(list)
    heading = ""
    for line, text in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        text = text.strip()
        if match := re.match(r"#{1,6}\s+(.+)", text):
            heading = plain(match[1])
        elif text and not text.startswith(("|", "**Evidence limits.**")):
            sections[heading].append((line, plain(text)))
    return sections


def label(text: str) -> str:
    return " ".join(plain(text).lower().split())


def count_label(text: str) -> str:
    return re.sub(r"\s+(?:(?:asset )?counts?|totals?|assets?)$", "", text)


def scope_column(text: str) -> str | None:
    name = label(text)
    if name in {"count", "asset count", "assets", "class count", "class total"}:
        return TOTAL
    return SCOPE_LABELS.get(count_label(name))


def population(text: str) -> tuple[str, str] | None:
    """Map a count row label to its class and scope; either dimension can be pooled."""
    name = count_label(label(text))
    if name in SCOPE_LABELS:
        return TOTAL, SCOPE_LABELS[name]
    if name in CLASS_LABELS:
        return CLASS_LABELS[name], TOTAL
    first, _, rest = name.partition(" ")
    head, _, last = name.rpartition(" ")
    for scope, classification in ((first, rest), (last, head)):
        if scope in SCOPE_LABELS and classification in CLASS_LABELS:
            return CLASS_LABELS[classification], SCOPE_LABELS[scope]
    return None


def compare(failures, location, claim, value, expected):
    value = plain(value)
    if re.fullmatch(INTEGER, value):
        observed = int(value.replace(",", ""))
    else:
        observed = NUMBER_WORDS.get(value.lower())
    if observed != expected:
        failures.append(f"{location}: {claim} is {value!r}; expected {expected} from the CBOM")


def check_prose(failures, document, prose, claim, pattern, expected):
    matches = [(line, match["count"]) for line, sentence in prose
               for match in re.finditer(pattern, sentence, re.IGNORECASE)]
    if not matches:
        failures.append(f"{document}: missing prose claim for {claim}")
    for line, value in matches:
        compare(failures, f"{document}:{line}", claim, value, expected)


def inventory_tables(failures, document, tables, counts):
    """Check scope matrices and alternate count projections by their row/column semantics."""
    complete_matrix = False
    for header_line, header, rows in tables:
        columns = {i: scope for i, cell in enumerate(header[1:], 1) if (scope := scope_column(cell))}
        populations = [population(cells[0]) for _, cells in rows]
        named_count_rows = (
            any(key not in (None, (TOTAL, TOTAL)) for key in populations)
            or any(label(cells[0]) in {"all assets", "overall assets", "total assets"} for _, cells in rows)
        )
        if not columns or not named_count_rows:
            continue
        if len(columns) != len(set(columns.values())):
            failures.append(f"{document}:{header_line}: repeated scope or total count column")
        full_scope = Counter(columns.values()) == Counter((*SCOPES, TOTAL))
        seen = set()
        for (line, cells), key in zip(rows, populations):
            location = f"{document}:{line}"
            if key is None:
                if full_scope:
                    failures.append(f"{location}: unknown class count row {cells[0]!r}")
                continue
            if key in seen or len(cells) != len(header):
                failures.append(f"{location}: repeated or incomplete count row {cells[0]!r}")
                continue
            seen.add(key)
            classification, row_scope = key
            for index, column_scope in columns.items():
                if row_scope != TOTAL and column_scope not in (TOTAL, row_scope):
                    continue
                scope = column_scope if row_scope == TOTAL else row_scope
                compare(failures, location, f"{classification} / {scope}", cells[index], counts[classification, scope])
        complete_matrix |= full_scope and all((name, TOTAL) in seen for name in (*CLASSES, TOTAL))
    if not complete_matrix:
        failures.append(f"{document}: missing complete class-by-scope table (all classes, scopes and totals required)")


def component_tables(failures, document, tables, counts):
    required = {"Q-VULN-KX", "Q-VULN-SIG", VULNERABLE, "UNKNOWN"}
    found = False
    for header_line, header, rows in tables:
        if label(header[0]) != "component":
            continue
        columns = {}
        for i, cell in enumerate(header[1:], 1):
            if label(cell) == "combined":
                columns[i] = VULNERABLE
            elif (key := population(cell)) and key[1] == "PROD":
                columns[i] = key[0]
        if not columns:
            continue
        seen = set()
        for line, cells in rows:
            location = f"{document}:{line}"
            component = COMPONENT_LABELS.get(label(cells[0]))
            if component is None or component in seen or len(cells) != len(header):
                failures.append(f"{location}: unknown, repeated or incomplete component count row {cells[0]!r}")
                continue
            seen.add(component)
            for index, classification in columns.items():
                compare(failures, location, f"{component} / {classification} / PROD", cells[index],
                        counts[component, classification])
        if required <= set(columns.values()):
            found = True
            if missing := COMPONENTS.keys() - seen:
                failures.append(f"{document}:{header_line}: missing representative-component counts for "
                                f"{', '.join(sorted(missing))}")
    if not found:
        failures.append(f"{document}: missing representative-component PROD class count table")


def proof_counts(failures, document, prose, tables, component, counts):
    count_headers = {
        VULNERABLE: ("Vulnerable PROD assets",),
        TOTAL: ("All PROD assets for ranking", "All PROD assets (ranking)"),
    }
    found = False
    for header_line, header, rows in tables:
        headers = list(map(label, header))
        if headers[0] != "family in sample":
            continue
        found = True
        columns = {}
        for classification, headings in count_headers.items():
            aliases = {label(heading) for heading in headings}
            matches = [i for i, cell in enumerate(headers[1:], 1) if cell in aliases]
            if len(matches) == 1:
                columns[classification] = matches[0]
            else:
                problem = "ambiguous" if matches else "missing"
                failures.append(f"{document}:{header_line}: {problem} proof-slice count column for {headings[0]!r}")
        if len(columns) != len(count_headers):
            continue
        seen = set()
        for line, cells in rows:
            location = f"{document}:{line}"
            match = re.match(r"FAM-[0-9]+\b", plain(cells[0]))
            if not match or match[0] in seen or len(cells) != len(header):
                failures.append(f"{location}: unrecognized, repeated or incomplete proof-slice count row {cells[0]!r}")
                continue
            family = match[0]
            seen.add(family)
            value = plain(cells[columns[VULNERABLE]])
            # The optional parenthesis gives the band and score sum, not another asset count.
            count = re.fullmatch(rf"({INTEGER})(?:\s+\(.*\))?", value)
            compare(failures, location, f"{family} vulnerable PROD assets in {component}",
                    count[1] if count else value, counts[component, family, VULNERABLE])
            compare(failures, location, f"{family} all PROD assets in {component}",
                    cells[columns[TOTAL]], counts[component, family, TOTAL])
        expected = {family for code, family, classification in counts
                    if code == component and classification == VULNERABLE}
        if seen != expected:
            failures.append(f"{document}:{header_line}: proof-slice count table families differ from the CBOM; "
                            f"missing {sorted(expected - seen)}, unexpected {sorted(seen - expected)}")
    if not found:
        failures.append(f"{document}: missing proof-slice PROD count table")
    for line, sentence in prose:
        match = re.match(r"(FAM-[0-9]+)\b.*\b(?:vulnerable PROD assets|vulnerable count)\b", sentence)
        if match:
            family = match[1]
            vulnerable = counts[component, family, VULNERABLE]
            check_prose(failures, document, [(line, sentence)], f"{family} vulnerable PROD assets in {component}",
                        rf"{PROSE_COUNT}\s+vulnerable PROD assets\b", vulnerable)
            check_prose(failures, document, [(line, sentence)], f"{family} other PROD assets in {component}",
                        rf"\bother\s+{PROSE_COUNT}\s+PROD rows\b", counts[component, family, TOTAL] - vulnerable)


def run(root: Path) -> list[str]:
    counts: Counter[tuple[str, str]] = Counter()
    components: Counter[tuple[str, str]] = Counter()
    families: Counter[tuple[str, str, str]] = Counter()
    for _, row in asset_rows(root, "class", "scope_tag", "accountable_component", "family_id"):
        classification, scope = row["class"], row["scope_tag"]
        groups = (classification, TOTAL, VULNERABLE) if classification in VULNERABLE_CLASSES else (classification, TOTAL)
        counts.update((group, s) for group in groups for s in (scope, TOTAL))
        if scope == "PROD":
            components.update((row["accountable_component"], group) for group in groups)
            families.update((row["accountable_component"], row["family_id"], group) for group in groups)

    failures: list[str] = []
    for document in DOCUMENTS:
        tables = list(markdown_tables(root, document))
        inventory_tables(failures, document, tables, counts)
        if document not in BASELINE_CLAIMS:
            continue
        sections = prose_sections(root / document)
        heading, claims = BASELINE_CLAIMS[document]
        for claim, pattern, key in claims:
            check_prose(failures, document, sections[heading], claim, pattern, counts[key])
        if document == DOCUMENTS[3]:
            component_tables(failures, document, tables, components)
            selections = [(line, sentence, match[1]) for line, sentence in sections["Representative component"]
                          if (match := re.search(r"\(([A-Z]{3})\) is the representative component\b", sentence))]
            if len(selections) != 1 or selections[0][2] not in COMPONENTS:
                failures.append(f"{document}: expected one named representative component for proof-slice counts")
                continue
            line, sentence, component = selections[0]
            check_prose(failures, document, [(line, sentence)], f"{component} qualifying PROD assets",
                        rf"{PROSE_COUNT}\s+qualifying PROD assets\b", components[component, VULNERABLE])
            for match in re.finditer(rf"{PROSE_COUNT}(?: qualifying assets?)? for (?P<component>[A-Z]{{3}})\b", sentence):
                peer = match["component"]
                if peer in COMPONENTS:
                    compare(failures, f"{document}:{line}", f"{peer} qualifying PROD assets", match["count"],
                            components[peer, VULNERABLE])
            proof_counts(failures, document, sections["Proposed proof slice"], tables, component, families)
    return failures
