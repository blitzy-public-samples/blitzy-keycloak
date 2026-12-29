"""Resolve Markdown links and check portable sibling destinations in the PDFs."""

import re
from ctypes import byref, c_int, create_string_buffer
from pathlib import Path
from urllib.parse import unquote, urlsplit

TITLE = "Markdown and PDF links"
DOCUMENTS = (
    "2-business-rules-and-security.md", "3-target-design.md",
    "4-requirements-and-acceptance.md", "5-implementation-plan.md",
)
INLINE = re.compile(r"(?<!\\)\[[^]\n]*\]\(\s*(?:<([^>]+)>|([^\s()]+(?:\([^()]*\)[^\s()]*)*))")
REFERENCE = re.compile(r"^ {0,3}\[([^]]+)\]:\s*(?:<([^>]+)>|(\S+))")
HEADING = re.compile(r"^ {0,3}#{1,6}\s+(.*?)\s*#*\s*$")


def markdown(root, errors):
    documents = {}
    anchors = {}
    for name in DOCUMENTS:
        try:
            documents[name] = (root / name).read_text(encoding="utf-8").splitlines()
        except (OSError, UnicodeError) as exc:
            errors.append(f"{name}: cannot read Markdown: {exc}")
            continue
        anchors[name] = heading_ids(documents[name])
    siblings = {name: {} for name in DOCUMENTS}
    for name, lines in documents.items():
        for number, target in destinations(lines):
            location = f"{name}:{number}"
            try:
                uri = urlsplit(target)
            except ValueError:
                errors.append(f"{location}: invalid link {target!r}")
                continue
            if uri.scheme or uri.netloc:
                if uri.scheme == "file" or (not uri.scheme and uri.netloc):
                    errors.append(f"{location}: local target must be relative: {target}")
                continue
            path, fragment = unquote(uri.path), unquote(uri.fragment)
            destination = (root / (path or name)).resolve()
            if path.startswith("/") or not destination.is_relative_to(root):
                errors.append(f"{location}: local target must stay relative to the package: {target}")
            elif not destination.is_file():
                errors.append(f"{location}: relative target does not exist: {target}")
            elif fragment and destination.suffix == ".md":
                relative = destination.relative_to(root).as_posix()
                if relative not in anchors:
                    anchors[relative] = heading_ids(destination.read_text(encoding="utf-8").splitlines())
                if fragment not in anchors[relative]:
                    errors.append(f"{location}: heading fragment does not exist: {target}")
            other = destination.name
            if destination.parent == root and other in DOCUMENTS and other != name:
                siblings[name][(other.replace(".md", ".pdf"), fragment)] = number
    return siblings


def prose_lines(lines):
    fence = None
    for number, line in enumerate(lines, 1):
        mark = re.match(r"^ {0,3}(`{3,}|~{3,})", line)
        if mark:
            if fence is None:
                fence = mark[1]
            elif mark[1][0] == fence[0] and len(mark[1]) >= len(fence):
                fence = None
        elif fence is None:
            yield number, line


def destinations(lines):
    # Validate link definitions even if a reference is unused.
    for number, line in prose_lines(lines):
        line = re.sub(r"(`+).*?\1", "", line)
        if reference := REFERENCE.match(line):
            yield number, reference[2] or reference[3]
        else:
            for match in INLINE.finditer(line):
                yield number, match[1] or match[2]


def heading_ids(lines):
    result = set()
    for _, line in prose_lines(lines):
        if not (match := HEADING.match(line)):
            continue
        heading = match[1]
        if explicit := re.search(r"\{#([^ }]+)[^}]*\}$", heading):
            result.add(explicit[1])
            continue
        heading = re.sub(r"\[([^]]+)\]\([^)]*\)", r"\1", heading).casefold()
        heading = re.sub(r"[^\w.\s-]", "", heading)
        base = re.sub(r"\s+", "-", heading).lstrip("0123456789_.-") or "section"
        slug, index = base, 1
        while slug in result:
            slug = f"{base}-{index}"
            index += 1
        result.add(slug)
    return result


def pdf_links(document, raw):
    for number, page in enumerate(document, 1):
        try:
            position, link = c_int(), raw.FPDF_LINK()
            while raw.FPDFLink_Enumerate(page, byref(position), byref(link)):
                action = raw.FPDFLink_GetAction(link)
                if not action:
                    continue
                kind = raw.FPDFAction_GetType(action)
                if kind == raw.PDFACTION_URI:
                    size = raw.FPDFAction_GetURIPath(document, action, None, 0)
                    if size:
                        buffer = create_string_buffer(size)
                        raw.FPDFAction_GetURIPath(document, action, buffer, size)
                        yield number, kind, buffer.value.decode("utf-8", errors="replace")
                elif kind in (raw.PDFACTION_REMOTEGOTO, raw.PDFACTION_LAUNCH):
                    size = raw.FPDFAction_GetFilePath(action, None, 0)
                    if size:
                        buffer = create_string_buffer(size)
                        raw.FPDFAction_GetFilePath(action, buffer, size)
                        yield number, kind, buffer.value.decode("utf-8", errors="replace")
        finally:
            page.close()


def run(root: Path) -> list[str]:
    try:
        import pypdfium2 as pdfium
        from pypdfium2 import raw
    except ImportError:
        return ["tools/checks/links.py: missing pypdfium2==4.30.0; use $BLUEPRINT_TOOLCHAIN/venv"]
    root = root.resolve()
    errors = []
    documents = {}
    try:
        expected = markdown(root, errors)
        for name in DOCUMENTS:
            path = name.replace(".md", ".pdf")
            try:
                documents[path] = pdfium.PdfDocument(root / path)
            except (OSError, pdfium.PdfiumError) as exc:
                errors.append(f"{path}: cannot read links: {exc}")
        found = {}
        for name, links in expected.items():
            source = name.replace(".md", ".pdf")
            if source not in documents:
                continue
            actual = {}
            for page, kind, address in pdf_links(documents[source], raw):
                uri = urlsplit(address.replace("\\", "/"))
                path = unquote(uri.path)
                target = Path(path).name
                if target not in documents and target not in {n.replace(".md", ".pdf") for n in DOCUMENTS}:
                    continue
                if (kind != raw.PDFACTION_URI or uri.scheme or uri.netloc or path.startswith("/")
                        or uri.query or (root / path).resolve() != root / target):
                    errors.append(f"{source}:page {page}: sibling target is not a portable relative URI: {address}")
                    continue
                if uri.fragment and not uri.fragment.startswith("nameddest="):
                    errors.append(f"{source}:page {page}: sibling fragment is not a named destination: {address}")
                    continue
                fragment = unquote(uri.fragment.removeprefix("nameddest="))
                if uri.fragment and (not fragment or target not in documents or
                                     not raw.FPDF_GetNamedDestByName(documents[target], fragment.encode())):
                    errors.append(f"{source}:page {page}: named destination does not exist: {address}")
                actual[(target, fragment)] = page
            found[source] = actual
            for missing in sorted(links.keys() - actual.keys()):
                errors.append(f"{name}:{links[missing]}: sibling link missing from {source}: {missing}")
            for extra in sorted(actual.keys() - links.keys()):
                errors.append(f"{source}:page {actual[extra]}: sibling link not in Markdown: {extra}")
        total = sum(len(links) for links in found.values())
        sections = sum(bool(fragment) for links in found.values() for _, fragment in links)
        print(f"PDF sibling links: {total} distinct by source document and target; "
              f"{sections} with a section; {total - sections} without a section")
    except (OSError, UnicodeError, ValueError, pdfium.PdfiumError) as exc:
        errors.append(f"Markdown/PDF links: {exc}")
    finally:
        for document in documents.values():
            document.close()
    return errors
