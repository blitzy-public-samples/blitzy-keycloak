"""Extract bounded PDF evidence without loading a PDF parser in the validator."""

import json
import os
import sys
from contextlib import ExitStack, contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic

PDF_EXTRACTION_TIMEOUT = 30
_RESULT_LIMIT = 2 * 1024**2  # ASCII JSON bytes, below the worker's stdout limit.
_MAX_PAGES = 512
_MAX_ITEMS = 16384
_MAX_TEXT = 256 * 1024
_MAX_ADDRESS = 16 * 1024
_MAX_DIAGNOSTIC = 1024


def _bounded_string(value, limit):
    if not isinstance(value, str) or len(value) > limit:
        return False
    try:
        return len(value.encode("utf-8")) <= limit
    except UnicodeEncodeError:
        return False


def _unique_object(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate JSON fields")
    return result


def _valid_text(pages):
    return (isinstance(pages, list) and 0 < len(pages) <= _MAX_PAGES
            and all(_bounded_string(page, _MAX_TEXT) for page in pages))


def _valid_links(data):
    if not isinstance(data, dict) or data.keys() != {"page_count", "links", "issues"}:
        return False
    count = data["page_count"]
    if type(count) is not int or not 0 < count <= _MAX_PAGES:
        return False

    def valid_row(row):
        return (isinstance(row, list) and len(row) == 3
                and type(row[0]) is int and 1 <= row[0] <= count and bool(row[2]))

    links, issues = data["links"], data["issues"]
    return (isinstance(links, list) and len(links) <= _MAX_ITEMS
            and all(valid_row(row) and type(row[1]) is bool and _bounded_string(row[2], _MAX_ADDRESS)
                    for row in links)
            and isinstance(issues, list) and len(issues) <= _MAX_ITEMS
            and all(valid_row(row) and type(row[1]) is int and row[1] >= 0
                    and _bounded_string(row[2], _MAX_DIAGNOSTIC) and row[2].isprintable()
                    for row in issues))


class PdfExtractionTimeout(ValueError):
    """The caller's shared PDF text extraction deadline has expired."""


def _remaining_time(name, deadline):
    remaining = deadline - monotonic()
    if remaining <= 0:
        raise PdfExtractionTimeout(f"{name}: PDF text extraction deadline exceeded")
    return remaining


class _StagedPdf:
    def __init__(self, name, toolchain, inputs, output):
        self.name = name
        self.toolchain = toolchain
        self.inputs = inputs
        self.output = output

    def _read(self, mode, validate, *, deadline=None):
        from _render_worker import RenderError, run_worker

        command = ["/toolchain/venv/bin/python", "-I", "-B", "/input/extract.py", mode]
        timeout = PDF_EXTRACTION_TIMEOUT if deadline is None else _remaining_time(self.name, deadline)
        try:
            result = run_worker(command, toolchain=self.toolchain, inputs=self.inputs, output=self.output,
                                name=self.name, timeout=timeout, components=("venv",))
        except RenderError as exc:
            diagnostic = str(exc).removeprefix(f"{self.name}: ")
            raise ValueError(f"{self.name}: could not isolate PDF {mode} extraction: {diagnostic}") from exc
        if result.returncode or result.stderr.strip():
            detail = result.stderr.strip()[:_MAX_DIAGNOSTIC] or f"exit status {result.returncode}"
            raise ValueError(f"{self.name}: PDF {mode} worker failed: {detail}")
        payload = result.stdout
        if not isinstance(payload, str) or len(payload) > _RESULT_LIMIT or not payload.isascii():
            raise ValueError(f"{self.name}: invalid or oversized PDF {mode} worker response")
        try:
            data = json.loads(payload, object_pairs_hook=_unique_object)
        except (ValueError, RecursionError):
            data = None
        if not validate(data):
            raise ValueError(f"{self.name}: invalid PDF {mode} worker response")
        return data

    def text(self, *, deadline=None):
        return self._read("text", _valid_text, deadline=deadline)

    def links(self):
        return self._read("links", _valid_links)

    def named_destinations(self, names):
        if not names:
            return []
        request = json.dumps(names)
        if len(request) > _RESULT_LIMIT or len(names) > _MAX_ITEMS:
            raise ValueError(f"{self.name}: too many named PDF destinations to check")
        path = self.inputs / "destinations.json"
        try:
            with path.open("x", encoding="ascii") as stream:
                stream.write(request)
            path.chmod(0o644)
            try:
                return self._read("destinations", lambda data: isinstance(data, list) and len(data) == len(names)
                                  and all(type(found) is bool for found in data))
            finally:
                path.unlink()
        except OSError as exc:
            raise ValueError(f"{self.name}: cannot prepare named PDF destination check: {exc}") from exc


@contextmanager
def staged_pdf(path):
    """Keep one immutable snapshot for all probes of a PDF in this check."""
    from checks._render_pdf import _stage_file

    with ExitStack() as stack:
        try:
            location = os.environ.get("BLUEPRINT_TOOLCHAIN")
            toolchain = Path(location).expanduser().resolve() if location else None
            if toolchain is None or not (toolchain / "venv/bin/python").is_file():
                raise ValueError("missing $BLUEPRINT_TOOLCHAIN/venv/bin/python; run tools/setup_toolchain.sh first")
            work = Path(stack.enter_context(TemporaryDirectory(prefix="extract-pdf-")))
            inputs, output = work / "input", work / "output"
            inputs.mkdir()
            inputs.chmod(0o755)
            output.mkdir(mode=0o700)
            _stage_file(path, inputs / "document.pdf")
            _stage_file(Path(__file__), inputs / "extract.py")
        except (OSError, ValueError, RuntimeError) as exc:
            detail = str(exc).removeprefix(f"{path}: ")
            raise ValueError(f"{path.name}: cannot stage PDF for isolated extraction: {detail}") from exc
        yield _StagedPdf(path.name, toolchain, inputs, output)


def page_text(path, *, deadline=None):
    """Extract text, optionally charging staging and cleanup to a shared monotonic deadline."""
    if deadline is not None:
        _remaining_time(path.name, deadline)
    with staged_pdf(path) as pdf:
        pages = pdf.text(deadline=deadline)
    if deadline is not None:
        _remaining_time(path.name, deadline)
    return pages


def _page_text(document):
    pages = []
    size = 0
    for number, page in enumerate(document, 1):
        try:
            text = page.get_textpage()
            try:
                if text.count_chars() > _MAX_TEXT:
                    raise ValueError(f"page {number}: PDF text exceeds the extraction limit")
                data = text.get_text_bounded()
            finally:
                text.close()
        finally:
            page.close()
        if not _bounded_string(data, _MAX_TEXT):
            raise ValueError(f"page {number}: PDF text is invalid or exceeds the extraction limit")
        size += len(json.dumps(data))
        if size > _RESULT_LIMIT:
            raise ValueError("PDF page text exceeds the result limit")
        pages.append(data)
    return pages


def _action_issues(path):
    from pypdf import PdfReader
    from pypdf.generic import ArrayObject, DictionaryObject, NullObject, StreamObject

    # PDFium exposes the primary action, not its dictionary or chained actions.
    issues = []
    with path.open("rb") as stream:
        for number, page in enumerate(PdfReader(stream, strict=True).pages, 1):
            if number > _MAX_PAGES:
                raise ValueError("PDF annotation page count exceeds the extraction limit")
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
                if "/AA" in annotation:
                    issues.append((number, index, "additional PDF link actions (/AA) are not supported"))
                if "/A" in annotation:
                    action = annotation["/A"]
                    if isinstance(action, NullObject):
                        continue
                    if not isinstance(action, DictionaryObject) or isinstance(action, StreamObject):
                        issues.append((number, index, "PDF link /A must be a single action dictionary"))
                    elif "/Next" in action:
                        issues.append((number, index, "chained PDF link actions (/Next) are not supported"))
                if len(issues) > _MAX_ITEMS:
                    raise ValueError("PDF annotation issues exceed the extraction limit")
    return issues


def _action_address(getter, *args):
    from ctypes import create_string_buffer

    size = getter(*args, None, 0)
    if size <= 1:
        raise ValueError("link action has no target")
    if size > _MAX_ADDRESS + 1:
        raise ValueError("PDF link target exceeds the extraction limit")
    buffer = create_string_buffer(size)
    if getter(*args, buffer, size) != size:
        raise ValueError("cannot read link action target")
    return buffer.raw[:-1].decode("utf-8")


def _valid_destination(document, raw, destination):
    return bool(destination) and 0 <= raw.FPDFDest_GetDestPageIndex(document, destination) < len(document)


def _links(path, document, raw):
    from ctypes import byref, c_int

    issues = _action_issues(path)
    links = []
    size = 0
    for number, page in enumerate(document, 1):
        try:
            position, link = c_int(), raw.FPDF_LINK()
            while raw.FPDFLink_Enumerate(page, byref(position), byref(link)):
                action = raw.FPDFLink_GetAction(link)
                kind = raw.FPDFAction_GetType(action) if action else None
                try:
                    if kind == raw.PDFACTION_URI:
                        address = _action_address(raw.FPDFAction_GetURIPath, document, action)
                    elif kind in (raw.PDFACTION_REMOTEGOTO, raw.PDFACTION_LAUNCH):
                        address = _action_address(raw.FPDFAction_GetFilePath, action)
                    elif kind is None or kind == raw.PDFACTION_GOTO:
                        if not _valid_destination(document, raw, raw.FPDFLink_GetDest(document, link)):
                            raise ValueError("internal PDF destination does not exist")
                        continue
                    else:
                        raise ValueError(f"unsupported PDF link action (PDFium type {kind})")
                    links.append((number, kind != raw.PDFACTION_URI, address))
                    size += len(json.dumps(address))
                except ValueError as exc:
                    issues.append((number, 0, str(exc)))
                if max(len(links), len(issues)) > _MAX_ITEMS or size > _RESULT_LIMIT:
                    raise ValueError("PDF links or annotation issues exceed the extraction limit")
        finally:
            page.close()
    return {"page_count": len(document), "links": links, "issues": issues}


def _destinations(inputs, document, raw):
    with (inputs / "destinations.json").open(encoding="ascii") as stream:
        names = json.loads(stream.read(_RESULT_LIMIT + 1))
    if not isinstance(names, list) or len(names) > _MAX_ITEMS or not all(
            _bounded_string(name, _MAX_ADDRESS) and name and "\0" not in name for name in names):
        raise ValueError("invalid named PDF destination request")
    return [_valid_destination(document, raw, raw.FPDF_GetNamedDestByName(document, name.encode())) for name in names]


def _main(mode):
    from pypdfium2 import PdfDocument, raw

    inputs = Path(__file__).parent
    path = inputs / "document.pdf"
    document = PdfDocument(path)
    try:
        if not 0 < len(document) <= _MAX_PAGES:
            raise ValueError(f"expected between 1 and {_MAX_PAGES} PDF pages")
        if mode == "text":
            data = _page_text(document)
        elif mode == "links":
            data = _links(path, document, raw)
        elif mode == "destinations":
            data = _destinations(inputs, document, raw)
        else:
            raise ValueError("unknown PDF extraction mode")
    finally:
        document.close()
    result = json.dumps(data, separators=(",", ":"))
    if len(result) > _RESULT_LIMIT:
        raise ValueError("PDF extraction exceeds the result limit")
    sys.stdout.write(result)


if __name__ == "__main__":
    try:
        _main(sys.argv[1])
    except ImportError as exc:
        sys.exit(f"cannot load pinned PDF libraries: {exc}; run tools/setup_toolchain.sh first")
    except Exception as exc:
        # Include a bounded diagnostic for both native and strict parser failures.
        detail = ascii(str(exc))[:_MAX_DIAGNOSTIC - 80]
        sys.exit(f"cannot extract PDF evidence ({type(exc).__name__}): {detail}")
