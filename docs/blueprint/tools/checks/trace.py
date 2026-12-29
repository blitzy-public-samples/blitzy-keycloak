"""Follow the selected blueprint validation sample through the rendered package."""

import csv
import re
from collections import defaultdict
from pathlib import Path

from checks._inventory import COMPONENTS, markdown_tables

TITLE = "End-to-end trace"
CBOM = "data/2-cbom.csv"
BACKLOG = "data/5-backlog.csv"
REPLACEMENTS = "data/3-replacement-map.csv"
REQUIREMENTS = "data/4-traceability.csv"
DESIGN = "3-target-design.md"
PLAN = "5-implementation-plan.md"
DOC2 = "2-business-rules-and-security.md"
DOC4 = "4-requirements-and-acceptance.md"
SCOPE = "Defined scope of delivery"
SAMPLE = "Representative component"
SLICE = "Proposed proof slice"
WORKED = "Representative component and proposed proof slice"
EXAMPLES = {
    DOC2: ("Worked example", "Evidence appendix"),
    DESIGN: (WORKED, "Evidence appendix"),
    DOC4: (WORKED, "Evidence appendix"),
    PLAN: (SLICE, "Engineering backlog"),
}
TRACE_ID = re.compile(r"(?<![\w-])(?:CB\s*-\s*[A-Z]{3}|FAM|DE|FR|WI)\s*-\s*"
                      r"[0-9]+(?:[ \t]*\n[ \t]*[0-9]+)*(?![\w-])")
PLAN_TRACE = r"The evidence trace starts\b"
ASSET_TRACE = (r"(?:The traced (?:PROD )?asset|Trace (?:the )?(?:PROD )?asset|"
               r"The worked example starts|The evidence trace starts)\b")
ASSET_ID = r"CB-[A-Z]{3}-[0-9]+"
ASSET_SUBJECT = rf"{ASSET_TRACE}[ ,]+(?:(?:at|with|is) )?({ASSET_ID})(?![\w-])"
RULE_ID = r"BR-[CF]-[0-9]+"
# After stripping citations, match the affirmative link wording rather than a bag of IDs.
LINK_LIST = (rf"(FAM-[0-9]+), (DE-[0-9]+), (?:(?:the current rule )?{RULE_ID}(?:,| and) )?"
             r"(FR-[0-9]+),? (?:and|to) (WI-[0-9]+)\b")
PLAN_LINK = re.compile(rf"{PLAN_TRACE}(?:[^:]*:| (?:at|with)) ({ASSET_ID}) (?:and )?joins {LINK_LIST}", re.IGNORECASE)
ASSET_INTRO = re.compile(ASSET_SUBJECT, re.IGNORECASE)
ASSET_LINK = re.compile(rf"{ASSET_SUBJECT}(?: \(Q-VULN-(?:KX|SIG)\))?,? (?:and )?(?:joins|through) {LINK_LIST}",
                        re.IGNORECASE)
DESIGN_LINK = re.compile(rf"(FAM-[0-9]+) would replace [^;().]+ \((DE-[0-9]+)\), applying "
                         rf"{RULE_ID} through (FR-[0-9]+) and (WI-[0-9]+)\b", re.IGNORECASE)
DOC2_LINKS = (
    ("FAM", re.compile(r"(?:^|, and )(FAM-[0-9]+)(?: [^;,.]+?)? is (?:its|the) proposed proof slice\b", re.IGNORECASE)),
    ("DE", re.compile(r"(?:^|; )see the (DE-[0-9]+) design trace\b", re.IGNORECASE)),
    ("FR", re.compile(r"^(FR-[0-9]+) in the requirements traceability matrix links the verification criteria\b",
                      re.IGNORECASE)),
    ("WI", re.compile(r"(?:^|, and )the engineering backlog records the migration work item (WI-[0-9]+)\b",
                      re.IGNORECASE)),
)
ABSENT_STATUS = r"(?:unknown|unavailable|unresolved|not selected)\b"
ABSENCE = r"(?:(?:is|remains)\s+|:\s*)" + ABSENT_STATUS
NO_SAMPLE = r"(?:the )?(?:representative component|sample)(?: selection)?\s*" + ABSENCE
SLICE_NAME = r"(?:proposed )?(?:proof )?slice"
TRACE_NAME = r"(?:(?:worked|evidence) )?trace"
SLICE_SUBJECT = rf"(?:the |a )?{SLICE_NAME}"
SLICE_OR_TRACE_SUBJECT = rf"(?:the |a )?(?:{SLICE_NAME}|{TRACE_NAME})"
JOINT_SUBJECT = rf"(?:the )?{SLICE_NAME} and (?:the )?{TRACE_NAME}"
ABSENT_SLICE = rf"(?:{SLICE_SUBJECT}\s*{ABSENCE}|{JOINT_SUBJECT} are {ABSENT_STATUS})"
NO_SLICE = (rf"{ABSENT_SLICE}|(?:there is )?no {SLICE_NAME}(?: or {TRACE_NAME})?"
            r"(?: (?:is|has been) (?:available|selected|proposed)\b| exists\b|(?=\s*(?:[.,;]|$)))")
PRESENT_STATUS = r"(?:selected|chosen|proposed|available)\b"
PRESENT_SLICE = (
    rf"{SLICE_SUBJECT}(?:\s+(?:is|remains)\s+|\s*:\s*)(?!(?:{ABSENT_STATUS}|not\b|to be\b))\w"
    rf"|{SLICE_OR_TRACE_SUBJECT} (?:is|remains|has been|was) (?:already )?{PRESENT_STATUS}"
    rf"|{SLICE_SUBJECT} changes\b|(?:we|the plan) (?:select(?:s|ed)?|chooses?|chose) {SLICE_SUBJECT}\b"
    rf"|{JOINT_SUBJECT} are {PRESENT_STATUS}"
    rf"|{ABSENT_SLICE}[^;.!?]*?\b(?:and|but|yet)\s+"
    rf"(?:(?:is|are|remains?|has been|have been)\s+)?(?:already )?{PRESENT_STATUS}(?=\s*(?:[.;!?]|$|(?:as|for|in)\b))"
    r"|(?!(?:no|none|neither)\b)[^;.!?]+? (?:is|(?:was|has been) selected as) (?:its|the) proposed proof slice\b"
)


def rows(root, name, fields):
    with (root / name).open(encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream, strict=True)
        if missing := set(fields.split()) - set(reader.fieldnames or ()):
            raise ValueError(f"{name}:1: missing columns {', '.join(sorted(missing))}")
        for row in reader:
            if None in row or None in row.values():
                raise ValueError(f"{name}:{reader.line_num}: wrong number of CSV cells")
            yield row


def ids(value):
    return set(value.split(";")) - {""}


def heading_pattern(title):
    suffix = r"(?:[ \t]*:[^\n]*)?" if title == "Worked example" else ""
    return r"[ \t\n]+".join(map(re.escape, title.split())) + suffix


def markdown_section(text, location, title):
    headings = list(re.finditer(r"(?m)^(#{1,6})[ \t]+(.+?)[ \t]*$", text))
    matches = [i for i, heading in enumerate(headings)
               if re.fullmatch(heading_pattern(title), heading[2].rstrip(" #"), re.IGNORECASE)]
    if len(matches) != 1:
        raise ValueError(f"{location}: expected one '{title}' heading")
    index = matches[0]
    heading = headings[index]
    end = next((other.start() for other in headings[index + 1:] if len(other[1]) <= len(heading[1])), len(text))
    return text[heading.end():end]


def prose(text, *, markdown=False):
    if markdown:
        text = re.sub(r"(?m)^[ \t]*\|.*$", "", text)
        text = re.sub(r"\[([^\[\]]+)\]\([^\n)]*\)", r"\1", text)
        text = text.replace("**", "").replace("`", "")
    text = re.sub(r"\[[^\[\]]*:[^\[\]]*\]", "", text)
    text = TRACE_ID.sub(lambda match: re.sub(r"\s+", "", match[0]), text)
    return " ".join(text.split())


def sentences(text):
    return re.split(r"(?<=[.!?])\s+", text) if text else []


def mentions(text, identifier):
    return re.search(rf"(?<![\w-]){re.escape(identifier)}(?![\w-])", text) is not None


def components_in(text):
    return {code for code, (name, _) in COMPONENTS.items() if mentions(text, code) or mentions(text, name)}


def explicit_state(text, pattern):
    for sentence in sentences(text):
        if sentence.endswith("?") or re.match(r"(?:if|unless|when)\b", sentence, re.IGNORECASE):
            continue
        clauses = re.split(r";\s+|,?\s+(?:and|but|yet|so|therefore)\s+", sentence, flags=re.IGNORECASE)
        if any(re.match(pattern, clause, re.IGNORECASE) for clause in (sentence, *clauses[1:])):
            return True
    return False


def listed_candidates(text):
    return {code for sentence in sentences(text)
            if (match := re.search(r"\bcandidates\s*(?::|are\b|include\b)\s*(.+)", sentence, re.IGNORECASE))
            for code in components_in(match[1])}


def selection(plan):
    scope = markdown_section(plan, PLAN, SCOPE)
    sample = prose(markdown_section(scope, PLAN, SAMPLE), markdown=True)
    selected = set()
    for sentence in sentences(sample):
        match = re.match(r"(?:The )?representative component is (?!not\b)([^;:]+)"
                         r"|(.+?) is the representative component\b", sentence, re.IGNORECASE)
        if match:
            selected.update(components_in(match[1] or match[2]))
    unknown_sample = explicit_state(sample, NO_SAMPLE)
    candidates = listed_candidates(sample) if unknown_sample else set()
    if not ((len(selected) == 1 and not unknown_sample) or (not selected and candidates)):
        raise ValueError(f"{PLAN}: {SAMPLE}: declare one sample or state that selection is unknown and name candidates")

    worked = markdown_section(scope, PLAN, SLICE)
    families = set()
    for line in worked.splitlines():
        line = line.lstrip().replace("**", "").replace("`", "")
        if re.match(r"The proposed (?:proof )?slice is\s+(?!not\b)|FAM-[0-9]+ .+ is the proposed proof slice\b",
                    line, re.IGNORECASE):
            families.update(re.findall(r"\bFAM-[0-9]+\b", prose(line, markdown=True)))
        elif re.match(r"The proposed (?:proof )?slice changes\b", line, re.IGNORECASE):
            families.update(re.findall(rf"\[{re.escape(REPLACEMENTS)}:(FAM-[0-9]+)\]", line))
    no_slice = explicit_state(prose(worked, markdown=True), NO_SLICE)
    if len(families) == 1 and selected and not no_slice:
        return (next(iter(selected)), next(iter(families))), selected, candidates, worked
    if not families and no_slice:
        return None, selected, candidates, worked
    raise ValueError(f"{PLAN}: {SLICE}: declare one selected replacement family for the sample "
                     "or state there is no slice")


def work_rank(item):
    band = {"1": 1, "2": 2, "3": 3, "UNKNOWN": 4}.get(item["priority_band"])
    score = item["risk_score_sum"]
    if band is None or not re.fullmatch(r"[0-9]+", score):
        raise ValueError(f"{BACKLOG}: {item['id']}: invalid priority band or known risk score sum")
    return band, -int(score), item["id"]


def work_links(assets, work):
    for item in sorted(work, key=work_rank):
        families = ids(item["family_ids"])
        for asset_id in sorted(assets.keys() & ids(item["asset_ids"])):
            asset = assets[asset_id]
            if (item["component"] == asset["accountable_component"]
                    and asset["family_id"] in families):
                yield asset_id, item["id"]


def choose_trace(root, assets, slice_key):
    fields = "id row_type priority_band risk_score_sum component family_ids asset_ids"
    work = [row for row in rows(root, BACKLOG, fields) if row["row_type"] == "work item"]
    linked = defaultdict(set)
    # Search assets in order of their first eligible work item, retaining all their valid links.
    for asset_id, item in work_links(assets, work):
        linked[asset_id].add(item)
    if not linked:
        raise ValueError(f"{BACKLOG}: no complete trace for qualifying assets from {CBOM}: "
                         "no work item joins an asset, its accountable component and family; exceptions do not count")
    replacements = defaultdict(list)
    for row in rows(root, REPLACEMENTS, "family_id design_element_ids"):
        replacements[row["family_id"]].append(row)
    defined = {cells[0] for _, header, table in markdown_tables(root, DESIGN) if header[:2] == ["ID", "Element"]
               for _, cells in table if re.fullmatch(r"DE-[0-9]{2,}", cells[0])}
    requirements = list(rows(root, REQUIREMENTS, "requirement_id family_ids design_element_ids"))

    def design_links(asset_id):
        family = assets[asset_id]["family_id"]
        family_rows = replacements.get(family, ())
        if len(family_rows) != 1:
            raise ValueError(f"{REPLACEMENTS}: {asset_id}: expected one replacement row for {family}")
        elements = defined & ids(family_rows[0]["design_element_ids"])
        if not elements:
            raise ValueError(f"{DESIGN}: {asset_id}: no defined design element for {family}")
        pairs = {(element, row["requirement_id"]) for row in requirements if family in ids(row["family_ids"])
                 for element in elements & ids(row["design_element_ids"])}
        if not pairs:
            raise ValueError(f"{REQUIREMENTS}: {asset_id}: no requirement joins {family} and its design elements")
        return family, pairs

    # Select the slice by asset ID before checking downstream links: a gap there must block.
    slice_asset = min((asset_id for asset_id in linked if (
        assets[asset_id]["accountable_component"], assets[asset_id]["family_id"]
    ) == slice_key), default=None)
    if slice_asset:
        family, pairs = design_links(slice_asset)
        return slice_asset, family, pairs, linked[slice_asset]

    failures = []
    for asset_id, items in linked.items():
        try:
            family, pairs = design_links(asset_id)
        except ValueError as exc:
            failures.append(str(exc))
        else:
            return asset_id, family, pairs, items
    raise ValueError("No complete fallback trace; first broken candidate: " + failures[0])


def run(root: Path) -> list[str]:
    try:
        import pypdfium2 as pdfium
    except ImportError:
        return ["tools/checks/trace.py: missing pypdfium2==4.30.0; use $BLUEPRINT_TOOLCHAIN/venv"]
    try:
        return _check(root, pdfium)
    except (OSError, UnicodeError, csv.Error, ValueError) as exc:
        return [str(exc)]


def _check(root, pdfium):
    assets = {row["asset_id"]: row for row in rows(
        root, CBOM, "asset_id row_type scope_tag class accountable_component family_id"
    ) if row["row_type"] == "asset" and row["scope_tag"] == "PROD"
        and row["class"] in {"Q-VULN-KX", "Q-VULN-SIG"}}
    slice_key, sample, candidates, worked = selection((root / PLAN).read_text(encoding="utf-8"))
    chain = None
    errors = []
    if assets:
        asset_id, family, pairs, items = choose_trace(root, assets, slice_key)
        chain = plan_chain(prose(worked, markdown=True), asset_id, family, pairs, items)
    elif slice_key:
        return [f"{PLAN}: {SLICE}: a proof slice is declared but {CBOM} has no qualifying production asset"]

    for name, (heading, following) in EXAMPLES.items():
        if not chain or name != PLAN:
            location = f"{name}: {heading}"
            try:
                section = worked if name == PLAN else markdown_section(
                    (root / name).read_text(encoding="utf-8"), name, heading)
                text = prose(section, markdown=True)
                if chain:
                    verify_sibling_chain(name, location, text, chain)
                else:
                    verify_unavailable(text, location, sample, candidates)
            except (OSError, UnicodeError, ValueError) as exc:
                errors.append(str(exc))

        file = Path(name).with_suffix(".pdf")
        location = f"{file}: {heading}"
        try:
            section = prose(pdf_section(root / file, pdfium, heading, following))
            if chain:
                verify_pdf_chain(name, location, section, chain)
            else:
                verify_unavailable(section, location, sample, candidates)
        except (OSError, pdfium.PdfiumError) as exc:
            errors.append(f"{location}: could not read rendered text: {exc}")
        except ValueError as exc:
            errors.append(str(exc))
    if not errors:
        evidence = (" > ".join(chain) + " in all four PDFs" if chain else
                    "unavailable; no qualifying production asset; verified in Markdown and all four PDFs")
        print(f"{TITLE}: {evidence}")
    return errors


def trace_statements(text, pattern=ASSET_TRACE):
    return [sentence for sentence in sentences(text) if re.match(pattern, sentence, re.IGNORECASE)]


def trace_ids(statement, *prefixes):
    return {match[0] for match in TRACE_ID.finditer(statement) if match[0].partition("-")[0] in prefixes}


def plan_chain(text, asset, family, pairs, items, *, location=f"{PLAN}: {SLICE}"):
    statements = trace_statements(text, PLAN_TRACE)
    if len(statements) != 1:
        raise ValueError(f"{location}: expected one worked trace ('The evidence trace starts') for {asset}")
    statement = statements[0]
    declared = trace_ids(statement, "CB", "FAM", "DE", "FR", "WI")
    if (match := PLAN_LINK.match(statement)) and not statement.endswith("?"):
        chain = match.groups()
        found_asset, found_family, element, requirement, item = chain
        if ((found_asset, found_family) == (asset, family) and (element, requirement) in pairs
                and item in items and declared == set(chain)):
            return chain
    raise ValueError(f"{location}: worked trace for {asset} and {family} must affirmatively join a matching "
                     f"design, requirement and work item (found {', '.join(sorted(declared)) or 'no IDs'})")


def verify_pdf_chain(name, location, text, chain):
    if name == PLAN:
        asset, family, element, requirement, item = chain
        plan_chain(text, asset, family, {(element, requirement)}, {item}, location=location)
    else:
        verify_sibling_chain(name, location, text, chain)


def verify_sibling_chain(name, location, text, chain):
    asset, family, element, requirement, item = chain
    expected = (family, element, requirement, item)
    statements = [s for s in sentences(text) if not s.endswith("?")]
    asset_statements = [s for s in statements if (match := ASSET_INTRO.match(s))
                        and match[1] == asset and trace_ids(s, "CB") == {asset}]
    if not asset_statements:
        raise ValueError(f"{location}: worked example does not trace {asset} unambiguously")
    if any((match := ASSET_LINK.match(s)) and match.groups() == chain
           and trace_ids(s, "CB", "FAM", "DE", "FR", "WI") == set(chain) for s in asset_statements):
        return
    if name == DOC2:
        # Document 2 spreads the links across its proof-slice, design and verification prose.
        missing = [identifier for identifier, (prefix, pattern) in zip(expected, DOC2_LINKS)
                   if not any((match := pattern.search(s)) and match[1] == identifier
                              and trace_ids(s, prefix) == {identifier} for s in statements)]
        if not missing:
            return
        raise ValueError(f"{location}: worked trace for {asset} lacks affirmative links to {', '.join(missing)}")
    if name == DESIGN and any((match := DESIGN_LINK.match(s)) and match.groups() == expected
                              and trace_ids(s, "FAM", "DE", "FR", "WI") == set(expected) for s in statements):
        return
    raise ValueError(f"{location}: worked trace for {asset} does not show joined {' > '.join(expected)}")


def verify_unavailable(text, location, sample, candidates):
    if not explicit_state(text, NO_SLICE):
        raise ValueError(f"{location}: explicitly state that the proof slice is unknown or unavailable")
    if explicit_state(text, PRESENT_SLICE) or any(trace_ids(s, "CB") for s in trace_statements(text)):
        raise ValueError(f"{location}: an unavailable worked example cannot also declare a selected slice or trace")
    if sample and not sample <= components_in(text):
        raise ValueError(f"{location}: unavailable worked example must name sample {next(iter(sample))}")
    if candidates and not candidates <= listed_candidates(text):
        raise ValueError(f"{location}: unavailable worked example must name candidates {', '.join(sorted(candidates))}")


def pdf_section(path, pdfium, title, following):
    document = pdfium.PdfDocument(path)
    pages = []
    try:
        for page in document:
            try:
                text = page.get_textpage()
                try:
                    data = text.get_text_bounded().replace("\u00ad", "").replace("\x02", "-")
                    lines = data.splitlines()
                    # Page footers can interrupt a wrapped heading, sentence or ID.
                    if lines and re.fullmatch(r"Keycloak .+\s[0-9]+ / [0-9]+", lines[-1].strip()):
                        lines.pop()
                    pages.append("\n".join(lines))
                finally:
                    text.close()
            finally:
                page.close()
    finally:
        document.close()
    text = "\n".join(pages)
    anchors = list(re.finditer(rf"^[ \t]*{heading_pattern(title)}[ \t]*$", text, re.MULTILINE | re.IGNORECASE))
    if len(anchors) != 1:
        problem = "missing" if not anchors else "duplicate"
        raise ValueError(f"{path.name}: {problem} '{title}' worked-example heading")
    example = text[anchors[0].end():]
    end = re.search(rf"^[ \t]*{heading_pattern(following)}[ \t]*$", example, re.MULTILINE | re.IGNORECASE)
    if not end:
        raise ValueError(f"{path.name}: missing '{following}' heading after '{title}'")
    return example[:end.start()]
