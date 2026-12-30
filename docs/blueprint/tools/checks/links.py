"""Check portable Markdown and PDF links and reconcile sibling destinations."""

import json
import os
import re
import subprocess
from collections import defaultdict
from contextlib import ExitStack
from pathlib import Path
from urllib.parse import unquote, urlsplit

from checks._pdf_extract import staged_pdf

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


def pdf_siblings(root, source, links, destinations, errors):
    siblings = {}
    for page, file_spec, address in links:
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
                destinations[target].append((fragment, location, address))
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


def check_named_destinations(documents, destinations, errors):
    for target, references in destinations.items():
        if target not in documents:
            continue  # Its extraction already failed; there is no trustworthy destination evidence.
        names = sorted({fragment for fragment, _, _ in references})
        try:
            available = documents[target].named_destinations(names)
        except ValueError as exc:
            errors.append(str(exc))
            continue
        missing = {name for name, exists in zip(names, available, strict=True) if not exists}
        for fragment, location, address in references:
            if fragment in missing:
                errors.append(f"{location}: named destination does not exist: {address!r}")


def run(root: Path) -> list[str]:
    try:
        location = os.environ.get("BLUEPRINT_TOOLCHAIN")
        pandoc = Path(location).expanduser().resolve() / "pandoc/bin/pandoc" if location else None
        if not pandoc or not pandoc.is_file():
            raise ValueError("missing $BLUEPRINT_TOOLCHAIN/pandoc/bin/pandoc")
    except (OSError, ValueError, RuntimeError) as exc:
        return [f"{name}: {exc}; run tools/setup_toolchain.sh first" for name in DOCUMENTS]
    root = root.resolve()
    errors = []
    documents = {}
    destinations = defaultdict(list)
    try:
        expected = markdown(pandoc, root, errors)
        found = {}
        with ExitStack() as snapshots:
            for name, links in expected.items():
                source = Path(name).with_suffix(".pdf").name
                try:
                    pdf = snapshots.enter_context(staged_pdf(root / source))
                    evidence = pdf.links()
                except ValueError as exc:
                    errors.append(str(exc))
                    continue
                documents[source] = pdf
                for page, annotation, issue in evidence["issues"]:
                    at = f"{source}:page {page}" + (f":annotation {annotation}" if annotation else "")
                    errors.append(f"{at}: {issue}")
                actual = pdf_siblings(root, source, evidence["links"], destinations, errors)
                found[source] = actual
                for missing in sorted(links - actual.keys()):
                    errors.append(f"{name}: sibling link missing from {source}: {missing}")
                for extra in sorted(actual.keys() - links):
                    errors.append(f"{source}:page {actual[extra]}: sibling link not in Markdown: {extra}")
                check_frozen_siblings(source, actual.keys(), errors)
            check_named_destinations(documents, destinations, errors)
        total = sum(len(links) for links in found.values())
        sections = sum(bool(fragment) for links in found.values() for _, fragment in links)
        without_sections = total - sections
        check_summary(root, (total, sections, without_sections), errors)
        print(f"PDF sibling links: {total} distinct by source document and target; "
              f"{sections} with a section; {without_sections} without a section")
    except (OSError, ValueError) as exc:
        errors.append(f"Markdown/PDF links: {exc}")
    return errors
