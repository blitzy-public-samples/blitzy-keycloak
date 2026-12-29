"""Check portable Markdown and PDF links and reconcile sibling destinations."""

import json
import os
import re
import subprocess
from ctypes import byref, c_int, create_string_buffer
from pathlib import Path
from urllib.parse import unquote, urlsplit

TITLE = "Markdown and PDF links"
RULES, DESIGN, REQUIREMENTS, PLAN = (
    "2-business-rules-and-security.pdf", "3-target-design.pdf",
    "4-requirements-and-acceptance.pdf", "5-implementation-plan.pdf",
)
DOCUMENTS = tuple(Path(name).with_suffix(".md").name for name in (RULES, DESIGN, REQUIREMENTS, PLAN))

# Distinct (target PDF, section) pairs from the Markdown and PDFs at 3c6538b21b.
# An empty section opens the sibling document without a section destination.
FROZEN_SIBLINGS = {
    RULES: {
        (DESIGN, ""),
        (DESIGN, "high-level-design"),
        (DESIGN, "representative-component-and-proposed-proof-slice"),
        (DESIGN, "target-state-architecture"),
        (DESIGN, "webauthn-enrollment-policy"),
        (REQUIREMENTS, ""),
        (REQUIREMENTS, "requirements-traceability-matrix"),
        (PLAN, ""),
        (PLAN, "defined-scope-of-delivery"),
        (PLAN, "engineering-backlog"),
    },
    DESIGN: {
        (RULES, ""),
        (RULES, "current-state-business-rules"),
        (RULES, "dependency-evidence"),
        (RULES, "evidence-appendix"),
        (RULES, "future-state-business-rules"),
        (REQUIREMENTS, ""),
        (PLAN, ""),
        (PLAN, "defined-scope-of-delivery"),
        (PLAN, "risk-register"),
    },
    REQUIREMENTS: {
        (RULES, ""),
        (RULES, "current-state-business-rules"),
        (RULES, "dependency-evidence"),
        (RULES, "evidence-appendix"),
        (RULES, "findings-and-proposed-controls"),
        (RULES, "future-state-business-rules"),
        (RULES, "inventory-and-risk"),
        (DESIGN, ""),
        (DESIGN, "agility-by-component-and-area"),
        (DESIGN, "encoded-message-limits"),
        (DESIGN, "external-interfaces"),
        (DESIGN, "policy-and-transport-boundaries"),
        (DESIGN, "replacement-map-and-gates"),
        (DESIGN, "target-state-architecture"),
        (DESIGN, "webauthn-enrollment-policy"),
        (PLAN, ""),
        (PLAN, "defined-scope-of-delivery"),
        (PLAN, "implementation-sequencing"),
    },
    PLAN: {
        (RULES, ""),
        (RULES, "current-state-business-rules"),
        (RULES, "dependency-evidence"),
        (RULES, "evidence-appendix"),
        (RULES, "findings-and-proposed-controls"),
        (RULES, "future-state-business-rules"),
        (RULES, "inventory-and-risk"),
        (DESIGN, ""),
        (DESIGN, "agility-by-component-and-area"),
        (DESIGN, "encoded-message-limits"),
        (DESIGN, "external-interfaces"),
        (DESIGN, "policy-and-transport-boundaries"),
        (DESIGN, "replacement-map-and-gates"),
        (DESIGN, "representative-component-and-proposed-proof-slice"),
        (DESIGN, "target-state-architecture"),
        (DESIGN, "version-and-dependency-gates"),
        (DESIGN, "webauthn-enrollment-policy"),
        (REQUIREMENTS, ""),
        (REQUIREMENTS, "complete-message-checks"),
        (REQUIREMENTS, "functional-parity-matrix"),
        (REQUIREMENTS, "requirements-traceability-matrix"),
        (REQUIREMENTS, "verification-boundaries-and-controls"),
    },
}

CONTROL = re.compile(r"[\x00-\x1f\x7f]")
NETWORK_SCHEMES = {"http", "https", "ftp"}
CONTACT_SCHEMES = {"mailto", "tel"}
TITLE_BLOCK = ("title", "subtitle", "author", "date", "abstract")
CURRENT_CHECKS = re.compile(
    r"^Current package checks[ \t]*\n(.*?)(?=^(?:Current|Historical) package checks\b|\Z)", re.M | re.S
)
PDF_LINKS_BULLET = re.compile(r"^-[ \t]+PDF links:[ \t]*([^\n]*(?:\n[ \t]+[^\n]*)*)", re.M)
PDF_LINKS_COUNTS = re.compile(
    r"\b([0-9]+)\s+(?:distinct\s+)?sibling links(?:\s+by source document and target)?:\s+"
    r"([0-9]+)\s+with section destinations\s+and\s+([0-9]+)\s+that open the sibling document without a section\b"
)


def package_path(root, path, address):
    if path.startswith("/") or "\\" in path or ":" in path or CONTROL.search(path):
        raise ValueError(f"local target is not a portable relative path: {address!r}")
    destination = (root / path).resolve()
    if Path(os.path.normpath(path)).parts[:1] == ("..",) or not destination.is_relative_to(root):
        raise ValueError(f"local target escapes the package: {address!r}")
    return destination


def package_file(root, path, address):
    destination = package_path(root, path, address)
    if not destination.is_file():
        raise ValueError(f"relative target does not exist: {address!r}")
    return destination


def resolve_target(root, source, address, *, file_spec=False):
    if not address or address != address.strip() or CONTROL.search(address):
        raise ValueError(f"empty or malformed link target: {address!r}")
    uri = urlsplit(address)
    if not file_spec:
        if uri.scheme in NETWORK_SCHEMES and uri.hostname and "\\" not in uri.netloc:
            return None
        if uri.scheme in CONTACT_SCHEMES and not uri.netloc and uri.path:
            return None
    if uri.scheme or uri.netloc:
        raise ValueError(f"local target is not a portable relative path: {address!r}")
    if file_spec:
        # File specifications are literal paths, but must not hide an absolute path or escape.
        package_path(root, unquote(address, errors="strict"), address)
        return package_file(root, address, address), uri
    path = unquote(uri.path, errors="strict")
    return package_file(root, path or source, address), uri


def sibling_fragment(uri, address):
    if uri.query:
        raise ValueError(f"sibling target must not have a query: {address!r}")
    if not uri.fragment:
        return ""
    if not uri.fragment.startswith("nameddest=") or uri.fragment == "nameddest=":
        raise ValueError(f"sibling fragment is not a named destination: {address!r}")
    fragment = unquote(uri.fragment.removeprefix("nameddest="), errors="strict")
    if CONTROL.search(fragment):
        raise ValueError(f"invalid sibling named destination: {address!r}")
    return fragment


def ast_nodes(value):
    if isinstance(value, dict):
        if value.get("t") in {"Header", "Link", "Image"}:
            yield value["t"], value["c"]
        for child in value.values():
            yield from ast_nodes(child)
    elif isinstance(value, list):
        for item in value:
            yield from ast_nodes(item)


def read_markdown(pandoc, root, name, errors):
    try:
        package_file(root, name, name)
        result = subprocess.run([pandoc, "--from=markdown", "--to=json", "--", name],
                                cwd=root, capture_output=True, text=True, encoding="utf-8", check=True, timeout=30)
        document = json.loads(result.stdout)
    except subprocess.TimeoutExpired:
        errors.append(f"{name}: Pandoc timed out parsing Markdown")
        return []
    except subprocess.CalledProcessError as exc:
        errors.append(f"{name}: Pandoc could not parse Markdown: {exc.stderr.strip()}")
        return []
    except (OSError, ValueError) as exc:
        errors.append(f"{name}: cannot read Markdown: {exc}")
        return []
    metadata = document["meta"]
    return list(ast_nodes([document["blocks"], *(metadata.get(key) for key in TITLE_BLOCK)]))


def heading_ids(nodes):
    return {content[1][0] for kind, content in nodes if kind == "Header"}


def markdown(pandoc, root, errors):
    documents = {name: read_markdown(pandoc, root, name, errors) for name in DOCUMENTS}
    anchors = {name: heading_ids(nodes) for name, nodes in documents.items()}
    siblings = {name: set() for name in DOCUMENTS}
    for name, nodes in documents.items():
        source_pdf = Path(name).with_suffix(".pdf").name
        for kind, content in nodes:
            if kind not in {"Link", "Image"}:
                continue
            address = content[-1][0]
            try:
                resolved = resolve_target(root, name, address)
                if resolved is None or kind == "Image":
                    continue
                destination, uri = resolved
                relative = destination.relative_to(root).as_posix()
                if destination.suffix == ".md":
                    fragment = unquote(uri.fragment, errors="strict")
                    if fragment:
                        if relative not in anchors:
                            anchors[relative] = heading_ids(read_markdown(pandoc, root, relative, errors))
                        if fragment not in anchors[relative]:
                            raise ValueError(f"heading fragment does not exist: {address!r}")
                    target = Path(relative).with_suffix(".pdf").as_posix()
                    if target in FROZEN_SIBLINGS and uri.query:
                        raise ValueError(f"sibling target must not have a query: {address!r}")
                elif relative in FROZEN_SIBLINGS and relative != source_pdf:
                    target, fragment = relative, sibling_fragment(uri, address)
                else:
                    continue
                if target in FROZEN_SIBLINGS and target != source_pdf:
                    siblings[name].add((target, fragment))
            except (OSError, ValueError) as exc:
                errors.append(f"{name}: {exc}")
    return siblings


def check_pdf_action_structure(path, errors):
    from pypdf import PdfReader
    from pypdf.generic import ArrayObject, DictionaryObject, NullObject, StreamObject

    # PDFium exposes the primary action, not its dictionary or chained actions.
    with path.open("rb") as stream:
        for number, page in enumerate(PdfReader(stream, strict=True).pages, 1):
            if "/Annots" not in page:
                continue
            annotations = page["/Annots"]
            if isinstance(annotations, NullObject):
                continue
            if not isinstance(annotations, ArrayObject):
                raise ValueError(f"page {number}: invalid PDF annotation list")
            for index, reference in enumerate(annotations, 1):
                annotation = reference.get_object()
                if not isinstance(annotation, DictionaryObject) or isinstance(annotation, StreamObject):
                    raise ValueError(f"page {number}:annotation {index}: invalid PDF annotation dictionary")
                if "/Subtype" not in annotation or annotation["/Subtype"] != "/Link":
                    continue
                location = f"{path.name}:page {number}:annotation {index}"
                if "/AA" in annotation:
                    errors.append(f"{location}: additional PDF link actions (/AA) are not supported")
                if "/A" not in annotation:
                    continue
                action = annotation["/A"]
                if isinstance(action, NullObject):
                    continue
                if not isinstance(action, DictionaryObject) or isinstance(action, StreamObject):
                    errors.append(f"{location}: PDF link /A must be a single action dictionary")
                elif "/Next" in action:
                    errors.append(f"{location}: chained PDF link actions (/Next) are not supported")


def action_address(getter, *args):
    size = getter(*args, None, 0)
    if size <= 1:
        raise ValueError("link action has no target")
    buffer = create_string_buffer(size)
    if getter(*args, buffer, size) != size:
        raise ValueError("cannot read link action target")
    return buffer.raw[:-1].decode("utf-8")


def valid_destination(document, raw, destination):
    return destination and 0 <= raw.FPDFDest_GetDestPageIndex(document, destination) < len(document)


def pdf_links(document, raw, source, errors):
    for number, page in enumerate(document, 1):
        try:
            position, link = c_int(), raw.FPDF_LINK()
            while raw.FPDFLink_Enumerate(page, byref(position), byref(link)):
                action = raw.FPDFLink_GetAction(link)
                kind = raw.FPDFAction_GetType(action) if action else None
                try:
                    if kind == raw.PDFACTION_URI:
                        yield number, False, action_address(raw.FPDFAction_GetURIPath, document, action)
                    elif kind in (raw.PDFACTION_REMOTEGOTO, raw.PDFACTION_LAUNCH):
                        yield number, True, action_address(raw.FPDFAction_GetFilePath, action)
                    elif kind is None or kind == raw.PDFACTION_GOTO:
                        if not valid_destination(document, raw, raw.FPDFLink_GetDest(document, link)):
                            raise ValueError("internal PDF destination does not exist")
                    else:
                        raise ValueError(f"unsupported PDF link action (PDFium type {kind})")
                except ValueError as exc:
                    errors.append(f"{source}:page {number}: {exc}")
        finally:
            page.close()


def pdf_siblings(root, source, documents, raw, errors):
    siblings = {}
    for page, file_spec, address in pdf_links(documents[source], raw, source, errors):
        location = f"{source}:page {page}"
        try:
            resolved = resolve_target(root, source, address, file_spec=file_spec)
            if resolved is None:
                continue
            destination, uri = resolved
            target = destination.relative_to(root).as_posix()
            if target not in FROZEN_SIBLINGS:
                continue
            if target == source and (file_spec or not uri.fragment.startswith("nameddest=")):
                continue
            if file_spec:
                raise ValueError(f"sibling target must be a portable relative URI: {address!r}")
            fragment = sibling_fragment(uri, address)
            if fragment:
                target_pdf = documents.get(target)
                if target_pdf is None or not valid_destination(
                    target_pdf, raw, raw.FPDF_GetNamedDestByName(target_pdf, fragment.encode())
                ):
                    errors.append(f"{location}: named destination does not exist: {address!r}")
            if target != source:
                siblings[(target, fragment)] = page
        except (OSError, ValueError) as exc:
            errors.append(f"{location}: {exc}")
    return siblings


def check_frozen_siblings(source, actual, errors):
    frozen = FROZEN_SIBLINGS[source]
    for missing in sorted(frozen - actual):
        errors.append(f"{source}: frozen sibling link missing: {missing}")
    for extra in sorted(actual - frozen):
        errors.append(f"{source}: sibling link not in frozen set: {extra}")


def check_summary(root, counts, errors):
    summary = root / "5-run-summary.txt"
    try:
        sections = CURRENT_CHECKS.findall(summary.read_text(encoding="utf-8"))
    except (OSError, UnicodeError) as exc:
        errors.append(f"{summary.name}: cannot read PDF links summary: {exc}")
        return
    bullets = PDF_LINKS_BULLET.findall(sections[0]) if len(sections) == 1 else []
    if len(bullets) != 1:
        errors.append(f"{summary.name}: expected one PDF links bullet under Current package checks")
        return
    match = PDF_LINKS_COUNTS.search(bullets[0])
    if not match:
        errors.append(f"{summary.name}: PDF links bullet must report total, section and whole-document counts")
        return
    stated = tuple(map(int, match.groups()))
    if stated != counts:
        errors.append(f"{summary.name}: PDF links bullet reports {stated}; counted {counts} "
                      "(total, section, whole document)")


def run(root: Path) -> list[str]:
    try:
        import pypdfium2 as pdfium
        from pypdfium2 import raw
    except ImportError:
        return ["tools/checks/links.py: missing pypdfium2==4.30.0; use $BLUEPRINT_TOOLCHAIN/venv"]
    try:
        from pypdf.errors import PdfReadError
    except ImportError:
        return ["tools/checks/links.py: missing pypdf==6.7.0; use $BLUEPRINT_TOOLCHAIN/venv"]
    location = os.environ.get("BLUEPRINT_TOOLCHAIN")
    if not location:
        return ["BLUEPRINT_TOOLCHAIN is not set; run tools/setup_toolchain.sh first"]
    pandoc = Path(location).expanduser().resolve() / "pandoc/bin/pandoc"
    if not pandoc.is_file():
        return ["missing $BLUEPRINT_TOOLCHAIN/pandoc/bin/pandoc; run tools/setup_toolchain.sh first"]
    root = root.resolve()
    errors = []
    documents = {}
    try:
        expected = markdown(pandoc, root, errors)
        for source in FROZEN_SIBLINGS:
            try:
                path = package_file(root, source, source)
                check_pdf_action_structure(path, errors)
                documents[source] = pdfium.PdfDocument(path)
            except (OSError, ValueError, PdfReadError, pdfium.PdfiumError) as exc:
                errors.append(f"{source}: cannot read links: {exc}")
        found = {}
        for name, links in expected.items():
            source = Path(name).with_suffix(".pdf").name
            if source not in documents:
                continue
            actual = pdf_siblings(root, source, documents, raw, errors)
            found[source] = actual
            for missing in sorted(links - actual.keys()):
                errors.append(f"{name}: sibling link missing from {source}: {missing}")
            for extra in sorted(actual.keys() - links):
                errors.append(f"{source}:page {actual[extra]}: sibling link not in Markdown: {extra}")
            check_frozen_siblings(source, actual.keys(), errors)
        total = sum(len(links) for links in found.values())
        sections = sum(bool(fragment) for links in found.values() for _, fragment in links)
        without_sections = total - sections
        check_summary(root, (total, sections, without_sections), errors)
        print(f"PDF sibling links: {total} distinct by source document and target; "
              f"{sections} with a section; {without_sections} without a section")
    except (OSError, UnicodeError, ValueError, pdfium.PdfiumError) as exc:
        errors.append(f"Markdown/PDF links: {exc}")
    finally:
        for document in documents.values():
            document.close()
    return errors
