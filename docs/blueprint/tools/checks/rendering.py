"""Check that committed charts and PDFs reproduce and are readable."""

import csv
import ctypes
import os
import re
import subprocess
import sys
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit
from xml.etree import ElementTree

TITLE = "Rendering"
TOOLS = Path(__file__).resolve().parents[1]
SVG = "{http://www.w3.org/2000/svg}"


def run(root: Path) -> list[str]:
    """Use the pinned interpreter even when the validation runner uses system Python."""
    location = os.environ.get("BLUEPRINT_TOOLCHAIN")
    if not location:
        return ["BLUEPRINT_TOOLCHAIN is not set; run tools/setup_toolchain.sh first"]
    toolchain = Path(location).expanduser().resolve()
    try:
        result = subprocess.run([str(toolchain / "venv/bin/python"), str(Path(__file__).resolve()),
                                 str(root.resolve()), str(toolchain)], stdin=subprocess.DEVNULL,
                                capture_output=True, text=True, check=False, timeout=1200)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return [f"Cannot run blueprint rendering check: {exc}"]
    if result.returncode not in (0, 1) or result.stderr.strip():
        return [f"Rendering check failed: {(result.stderr or result.stdout).strip()}"]
    return result.stdout.splitlines()


def check_chart(svg, source, schedule):
    tree = ElementTree.parse(svg).getroot()
    labels = [" ".join(element.itertext()).strip() for element in tree.iter(SVG + "text")]
    if not any(labels):
        return [f"{svg.name}: no visible SVG text labels"]
    if not source.name.endswith(".vl.json"):
        return []
    marks = [child for group in tree.iter(SVG + "g") if "role-mark" in group.get("class", "").split()
             for child in group if child.get("aria-label") or (child.tag == SVG + "text" and child.text)]
    if not marks:
        return [f"{svg.name}: Vega-Lite did not render any labeled data marks"]
    # The historical sequence chart is ordinal; only the two comparison figures display
    # unknown finishes or effort. Count the corresponding visible labels, not legend text.
    displays = {"5-milestone-finish": {"Milestone finish comparison"},
                "5-person-hours": {"Person-hours by phase and domain", "Smaller phases", "Technical governance"}}
    items = displays.get(svg.stem, set())
    unknown = sum(row["value"] == "to be verified" and row["item"] in items and
                  row["section"] == "Blitzy transformation roadmap" and row["approach"] in {"with", "without"}
                  for row in schedule)
    visible = sum(label == "to be verified" for label in labels)
    if visible != unknown and items:
        return [f"{svg.name}: {visible} visible 'to be verified' labels; expected {unknown}"]
    return []


def page_links(raw, document, page):
    position = ctypes.c_int()
    link = raw.FPDF_LINK()
    targets = []
    while raw.FPDFLink_Enumerate(page, ctypes.byref(position), ctypes.byref(link)):
        action = raw.FPDFLink_GetAction(link)
        kind = raw.FPDFAction_GetType(action) if action else None
        if kind == raw.PDFACTION_URI:
            size = raw.FPDFAction_GetURIPath(document, action, None, 0)
            address = ctypes.create_string_buffer(size)
            raw.FPDFAction_GetURIPath(document, action, address, size)
            targets.append(("URI", address.value.decode("utf-8")))
        elif dest := raw.FPDFLink_GetDest(document, link):
            count = ctypes.c_ulong()
            coordinates = (ctypes.c_float * 4)()
            view = raw.FPDFDest_GetView(dest, ctypes.byref(count), coordinates)
            targets.append(("destination", raw.FPDFDest_GetDestPageIndex(document, dest),
                            view, tuple(coordinates[:count.value])))
        else:
            targets.append(("unsupported", kind))
    return sorted(targets, key=repr)


def compare_pdf(committed, fresh):
    import pypdfium2 as pdf
    from pypdfium2 import raw

    failures = []
    expected = pdf.PdfDocument(committed)
    try:
        actual = pdf.PdfDocument(fresh)
        try:
            title = actual.get_metadata_value("Title")
            if not title or title != expected.get_metadata_value("Title"):
                failures.append(f"{fresh.name}: PDF title metadata is missing or differs")
            if len(actual) != len(expected):
                failures.append(f"{fresh.name}: PDF has {len(actual)} fresh pages, {len(expected)} committed")
            for index in range(len(actual)):
                page = actual[index]
                prior = expected[index] if index < len(expected) else None
                try:
                    failures.extend(compare_page(raw, actual, page, expected, prior, title, fresh.name, index))
                finally:
                    page.close()
                    if prior is not None:
                        prior.close()
        finally:
            actual.close()
    finally:
        expected.close()
    return failures


def compare_page(raw, document, page, committed, prior, title, name, index):
    at = f"{name}, page {index + 1}"
    failures = []
    width, height = page.get_size()
    if abs(width - 595.276) > 0.1 or abs(height - 841.890) > 0.1:
        failures.append(f"{at}: expected A4, got {width:.2f} × {height:.2f} pt")
    text = page.get_textpage()
    try:
        footer = text.get_text_bounded(bottom=0, top=45)
        if title not in " ".join(footer.split()) or not re.search(rf"\b{index + 1}\s*/\s*{len(document)}\b", footer):
            failures.append(f"{at}: missing title footer or page number")
        for i in range(text.count_chars()):
            if not raw.FPDFText_IsGenerated(text, i):
                left, bottom, right, top = text.get_charbox(i)
                if left < -0.5 or bottom < -0.5 or right > width + 0.5 or top > height + 0.5:
                    failures.append(f"{at}: PDF text leaves the page")
                    break
        if prior is not None:
            old_text = prior.get_textpage()
            try:
                if text.get_text_bounded() != old_text.get_text_bounded():
                    failures.append(f"{at}: PDF text differs from a fresh render")
            finally:
                old_text.close()
    finally:
        text.close()
    targets = page_links(raw, document, page)
    for kind, *arguments in targets:
        if kind == "URI":
            parts = urlsplit(arguments[0])
            if parts.scheme in {"file", "blueprint-relative"} or (not parts.netloc and parts.path.startswith("/")):
                failures.append(f"{at}: non-portable PDF link: {arguments[0]}")
        elif kind == "unsupported":
            failures.append(f"{at}: unsupported PDF link action: {arguments[0]}")
    if prior is not None:
        if targets != page_links(raw, committed, prior):
            failures.append(f"{at}: PDF link targets differ from a fresh render")
        if pixel_digest(page) != pixel_digest(prior):
            failures.append(f"{at}: PDF page image differs from a fresh render")
    return failures


def pixel_digest(page):
    bitmap = page.render(scale=1.5)
    try:
        return bitmap.width, bitmap.height, sha256(bitmap.buffer).digest()
    finally:
        bitmap.close()


def verify(root, toolchain):
    env = dict(os.environ, HOME=str(toolchain / "home"), TMPDIR=str(toolchain / "tmp"),
               XDG_CACHE_HOME=str(toolchain / "xdg-cache"), XDG_CONFIG_HOME=str(toolchain / "xdg-config"),
               XDG_DATA_HOME=str(toolchain / "xdg-data"))
    with TemporaryDirectory(prefix="render-check-", dir=toolchain / "tmp") as temp:
        fresh = Path(temp) / "output"
        result = subprocess.run([sys.executable, str(TOOLS / "render.py"), "all", "--root", str(root),
                                 "--out", str(fresh)], env=env, stdin=subprocess.DEVNULL, capture_output=True,
                                text=True, check=False, timeout=1080)
        if result.returncode:
            return [f"Fresh render failed: {(result.stderr or result.stdout).strip()}"]
        with (root / "data/5-schedule-basis.csv").open(newline="", encoding="utf-8") as stream:
            schedule = list(csv.DictReader(stream))
        sources = {p.name.removesuffix(".mmd").removesuffix(".vl.json"): p for p in (root / "charts").iterdir()
                   if p.name.endswith((".mmd", ".vl.json"))}
        failures = []
        for pattern in ("charts/*.svg", "[2-5]-*.pdf"):
            delivered = {p.relative_to(root) for p in root.glob(pattern)}
            generated = {p.relative_to(fresh) for p in fresh.glob(pattern)}
            failures.extend(f"{p}: no committed artifact" for p in sorted(generated - delivered))
            failures.extend(f"{p}: no rendering source" for p in sorted(delivered - generated))
            for path in sorted(generated & delivered):
                expected, actual = root / path, fresh / path
                if actual.suffix == ".svg":
                    failures.extend(check_chart(actual, sources[actual.stem], schedule))
                    if expected.read_bytes() != actual.read_bytes():
                        failures.append(f"{path}: SVG bytes differ from a fresh render")
                else:
                    try:
                        failures.extend(compare_pdf(expected, actual))
                    except RuntimeError as exc:
                        failures.append(f"{path}: cannot read PDF: {exc}")
        return failures


if __name__ == "__main__":
    try:
        errors = verify(Path(sys.argv[1]), Path(sys.argv[2]))
    except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
        errors = [str(exc)]
    for error in errors:
        print(" ".join(error.splitlines()))
    sys.exit(bool(errors))
