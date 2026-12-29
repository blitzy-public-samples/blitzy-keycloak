"""Follow the selected blueprint validation sample through the rendered package."""

import csv
import re
from pathlib import Path

TITLE = "End-to-end trace"
CBOM = "data/2-cbom.csv"
BACKLOG = "data/5-backlog.csv"
REPLACEMENTS = "data/3-replacement-map.csv"
REQUIREMENTS = "data/4-traceability.csv"
DESIGN = "3-target-design.md"
PLAN = "5-implementation-plan.md"
DOCUMENTS = ("2-business-rules-and-security.md", DESIGN, "4-requirements-and-acceptance.md", PLAN)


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


def has_id(text, asset_id):
    return re.search(rf"(?<![\w-]){re.escape(asset_id)}(?![\w-])", text) is not None


def choose_asset(assets, work):
    slice_items = [item for item in work if item["phase"] == "PH-1"]
    linked = set().union(*(ids(item["asset_ids"]) for item in work))
    slice_keys = {(item["component"], family) for item in slice_items for family in ids(item["family_ids"])}
    candidates = [asset_id for asset_id, asset in assets.items() if asset_id in linked
                  and (asset["accountable_component"], asset["family_id"]) in slice_keys]
    if candidates:
        return min(candidates)
    # The backlog is already in priority order; use the ID to order assets within an item.
    for item in work:
        candidates = assets.keys() & ids(item["asset_ids"])
        if candidates:
            return min(candidates)
    return None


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
    if not assets:
        print("End-to-end trace: unavailable; no qualifying production asset")
        return []
    work = [row for row in rows(root, BACKLOG, "id row_type phase component family_ids asset_ids")
            if row["row_type"] == "work item"]
    asset_id = choose_asset(assets, work)
    if not asset_id:
        return [f"{BACKLOG}: no qualifying asset from {CBOM} has a work item; exceptions do not count"]
    family = assets[asset_id]["family_id"]
    replacements = [row for row in rows(root, REPLACEMENTS, "family_id design_element_ids")
                    if row["family_id"] == family]
    if len(replacements) != 1:
        return [f"{REPLACEMENTS}: {asset_id}: expected one replacement row for {family}"]
    design_text = (root / DESIGN).read_text(encoding="utf-8")
    defined = set(re.findall(r"(?m)^\|\s*(DE-\d+)\s*\|", design_text))
    elements = defined & ids(replacements[0]["design_element_ids"])
    if not elements:
        return [f"{DESIGN}: {asset_id}: no defined design element for {family}"]
    requirements = [row for row in rows(root, REQUIREMENTS, "requirement_id family_ids design_element_ids")
                    if family in ids(row["family_ids"]) and elements & ids(row["design_element_ids"])]
    if not requirements:
        return [f"{REQUIREMENTS}: {asset_id}: no requirement joins {family} and its design elements"]
    items = [item for item in work if asset_id in ids(item["asset_ids"]) and family in ids(item["family_ids"])
             and item["component"] == assets[asset_id]["accountable_component"]]
    if not items:
        return [f"{BACKLOG}: {asset_id}: no work item joins {family} and its accountable component"]

    # Prefer the explicit worked trace when present: its links must form a real joined chain.
    example = next(((number, line) for number, line in enumerate(
        (root / PLAN).read_text(encoding="utf-8").splitlines(), 1
    ) if line.startswith("The evidence trace starts")), None)
    if example:
        number, line = example
        declared = re.sub(r"\[[^\]]+:[^\]]+\]", "", line)
        if not has_id(declared, asset_id) or not has_id(declared, family):
            return [f"{PLAN}:{number}: worked trace must start with {asset_id} and {family}"]
        requirements = [row for row in requirements if has_id(declared, row["requirement_id"])]
        elements = {element for element in elements if has_id(declared, element)}
        items = [item for item in items if has_id(declared, item["id"])]
    chain = next((
        (element, row["requirement_id"], item["id"])
        for row in requirements for element in sorted(elements & ids(row["design_element_ids"]))
        for item in items
    ), None)
    if not chain:
        return [f"{PLAN}:{example[0] if example else 'worked trace'}: {asset_id} has a broken design, requirement or work-item link"]

    errors = []
    for name in DOCUMENTS:
        file = Path(name).with_suffix(".pdf")
        try:
            if not _contains(root / file, asset_id, pdfium):
                errors.append(f"{file}: text across all pages does not contain traced asset {asset_id}")
        except (OSError, pdfium.PdfiumError) as exc:
            errors.append(f"{file}: could not read rendered text: {exc}")
    if not errors:
        print("End-to-end trace: " + " > ".join((asset_id, family, *chain)) + " in all four PDFs")
    return errors


def _contains(path, asset_id, pdfium):
    document = pdfium.PdfDocument(path)
    try:
        for page in document:
            try:
                text = page.get_textpage()
                try:
                    if has_id(text.get_text_bounded().replace("\u00ad", ""), asset_id):
                        return True
                finally:
                    text.close()
            finally:
                page.close()
        return False
    finally:
        document.close()
