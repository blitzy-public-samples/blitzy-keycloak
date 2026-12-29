"""Require byte equality with a fresh render and diagnose differences using isolated PDFium."""

import ctypes
import json
import os
import re
import stat
import subprocess
import sys
from collections import Counter
from contextlib import ExitStack
from filecmp import cmp
from hashlib import sha256
from math import isfinite
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import unquote, urlsplit

_INPUT_LIMIT = 32 * 1024 * 1024


def _stage_file(source: Path, destination: Path) -> None:
    parts = source.absolute().parts
    directory_flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    with ExitStack() as stack:
        directory = os.open(parts[0], directory_flags)
        stack.callback(os.close, directory)
        for part in parts[1:-1]:
            directory = os.open(part, directory_flags, dir_fd=directory)
            stack.callback(os.close, directory)
        fd = os.open(parts[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
        stack.callback(os.close, fd)
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or not 0 < info.st_size <= _INPUT_LIMIT:
            raise ValueError(f"{source}: expected a nonempty regular file up to {_INPUT_LIMIT // (1024 * 1024)} MiB")
        stream = stack.enter_context(os.fdopen(fd, "rb", closefd=False))
        with destination.open("xb") as output:
            remaining = info.st_size
            while remaining:
                block = stream.read(min(remaining, 64 * 1024))
                if not block:
                    break
                output.write(block)
                remaining -= len(block)
            after = os.fstat(fd)
            if remaining or (info.st_size, info.st_mtime_ns, info.st_ctime_ns) != (
                after.st_size, after.st_mtime_ns, after.st_ctime_ns
            ):
                raise ValueError(f"{source}: file changed while staging the PDF comparison")
        destination.chmod(0o644)


def compare_isolated(committed: Path, fresh: Path, toolchain: Path) -> list[str]:
    """Copy two PDFs into a read-only input mount and validate the worker response."""
    from _render_worker import RenderError, run_worker

    name = fresh.name
    try:
        with TemporaryDirectory(prefix="compare-pdf-", dir=(toolchain / "tmp").resolve(strict=True)) as work:
            inputs, output = Path(work) / "input", Path(work) / "output"
            inputs.mkdir()
            inputs.chmod(0o755)
            output.mkdir(mode=0o700)
            _stage_file(committed, inputs / "committed.pdf")
            _stage_file(fresh, inputs / "fresh.pdf")
            _stage_file(Path(__file__), inputs / "compare.py")
            command = ["/toolchain/venv/bin/python", "-I", "-B", "/input/compare.py", name]
            result = run_worker(command, toolchain=toolchain, inputs=inputs, output=output, name=name)
        if result.returncode or result.stderr.strip():
            diagnostic = result.stderr.strip() or f"exit status {result.returncode}"
            return [f"{name}: PDF comparison worker failed: {diagnostic}"]
        try:
            failures = json.loads(result.stdout)
        except (ValueError, RecursionError):
            failures = None
        if not isinstance(failures, list) or not all(
            isinstance(item, str) and item.startswith((f"{name}:", f"{name}, page ")) for item in failures
        ):
            return [f"{name}: invalid PDF comparison worker response"]
        return failures
    except (OSError, ValueError, RenderError, subprocess.TimeoutExpired) as exc:
        diagnostic = str(exc).removeprefix(f"{name}: ")
        return [f"{name}: could not complete isolated PDF comparison: {diagnostic}"]


def _portable_uri(address):
    if not address or any(ord(character) < 32 or character in "\x7f\\" for character in address):
        return False
    try:
        uri = urlsplit(address)
    except ValueError:
        return False
    path = unquote(uri.path).replace("\\", "/")
    if uri.scheme:
        return uri.scheme not in {"file", "blueprint-relative"} and len(uri.scheme) != 1
    return not uri.netloc and not path.startswith("/") and not re.match(r"^[a-zA-Z]:", path)


def _link_target(raw, document, link):
    action = raw.FPDFLink_GetAction(link)
    kind = raw.FPDFAction_GetType(action) if action else None
    if kind == raw.PDFACTION_URI:
        size = raw.FPDFAction_GetURIPath(document, action, None, 0)
        if not 1 < size <= _INPUT_LIMIT:
            raise ValueError("missing or oversized PDF link URI")
        address = ctypes.create_string_buffer(size)
        if raw.FPDFAction_GetURIPath(document, action, address, size) != size:
            raise ValueError("cannot read PDF link URI")
        return "URI", address.raw[:-1].decode("utf-8")
    if dest := raw.FPDFLink_GetDest(document, link):
        count = ctypes.c_ulong()
        coordinates = (ctypes.c_float * 4)()
        view = raw.FPDFDest_GetView(dest, ctypes.byref(count), coordinates)
        return ("destination", raw.FPDFDest_GetDestPageIndex(document, dest), view, tuple(coordinates[:count.value]))
    return "unsupported", kind


def _normalize_rectangle(rectangle, bounds):
    if not all(map(isfinite, rectangle)):
        return None
    # PDF rectangles may list either pair of opposite corners first.
    first_x, first_y, second_x, second_y = rectangle
    left, right = sorted((first_x, second_x))
    bottom, top = sorted((first_y, second_y))
    x0, y0, x1, y1 = bounds
    if not (x0 <= left < right <= x1 and y0 <= bottom < top <= y1):
        return None
    width, height = x1 - x0, y1 - y0
    return (left - x0) / width, (bottom - y0) / height, (right - x0) / width, (top - y0) / height


def _page_links(raw, document, page, at):
    bounds = page.get_bbox()
    x0, y0, x1, y1 = bounds
    if not all(map(isfinite, bounds)) or not (x0 < x1 and y0 < y1):
        return Counter(), [f"{at}: invalid PDF page bounds for link annotations"]
    position = ctypes.c_int()
    link = raw.FPDF_LINK()
    links = Counter()
    failures = []
    while raw.FPDFLink_Enumerate(page, ctypes.byref(position), ctypes.byref(link)):
        try:
            target = _link_target(raw, document, link)
        except ValueError as exc:
            failures.append(f"{at}: {exc}")
            continue
        if target[0] == "URI" and not _portable_uri(target[1]):
            failures.append(f"{at}: non-portable PDF link: {target[1]!r}")
        elif target[0] == "unsupported":
            failures.append(f"{at}: unsupported PDF link action: {target[1]}")
        rect = raw.FS_RECTF()
        if not raw.FPDFLink_GetAnnotRect(link, ctypes.byref(rect)):
            failures.append(f"{at}: missing PDF link rectangle for {target!r}")
            continue
        rectangle = _normalize_rectangle((rect.left, rect.bottom, rect.right, rect.top), bounds)
        if rectangle is None:
            failures.append(f"{at}: nonfinite, empty or off-page PDF link rectangle for {target!r}")
            continue
        links[target, rectangle] += 1
    return links, failures


def _compare_pdf(committed: Path, fresh: Path, name: str) -> list[str]:
    import pypdfium2 as pdf
    from pypdfium2 import raw

    failures = []
    if not cmp(committed, fresh, shallow=False):
        failures.append(f"{name}: PDF bytes differ from a fresh render")
    with ExitStack() as documents:
        expected = pdf.PdfDocument(committed)
        documents.callback(expected.close)
        actual = pdf.PdfDocument(fresh)
        documents.callback(actual.close)
        title = actual.get_metadata_value("Title")
        if not title or title != expected.get_metadata_value("Title"):
            failures.append(f"{name}: PDF title metadata is missing or differs")
        if len(actual) != len(expected):
            failures.append(f"{name}: PDF has {len(actual)} fresh pages, {len(expected)} committed")
        for index in range(max(len(actual), len(expected))):
            with ExitStack() as pages:
                page = actual[index] if index < len(actual) else None
                if page is not None:
                    pages.callback(page.close)
                prior = expected[index] if index < len(expected) else None
                at = f"{name}, page {index + 1}"
                old_links = None
                if prior is not None:
                    pages.callback(prior.close)
                    old_links, old_failures = _page_links(raw, expected, prior, f"{at} (committed)")
                    failures.extend(old_failures)
                if page is None:
                    continue
                new_links, new_failures = _page_links(raw, actual, page, f"{at} (fresh)")
                failures.extend(new_failures)
                if old_links is not None and new_links != old_links:
                    failures.append(f"{at}: PDF link targets or rectangles differ from a fresh render")
                failures.extend(_compare_page(raw, actual, page, prior, title, at, index))
    return failures


def _compare_page(raw, document, page, prior, title, at, index):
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
    if prior is not None and _pixel_digest(page) != _pixel_digest(prior):
        failures.append(f"{at}: PDF page image differs from a fresh render")
    return failures


def _pixel_digest(page):
    bitmap = page.render(scale=1.5)
    try:
        return bitmap.width, bitmap.height, sha256(bitmap.buffer).digest()
    finally:
        bitmap.close()


def _main() -> int:
    inputs = Path(__file__).parent
    try:
        failures = _compare_pdf(inputs / "committed.pdf", inputs / "fresh.pdf", sys.argv[1])
    except (OSError, RuntimeError, ValueError) as exc:
        print(f"cannot compare PDFs: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(failures))
    return 0


if __name__ == "__main__":
    raise SystemExit(_main())
