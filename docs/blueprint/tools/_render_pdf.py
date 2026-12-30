#!/toolchain/venv/bin/python
"""Pinned Pandoc PDF adapter, executed only in an isolated render worker."""

import argparse
import json
import logging
import os
import re
import stat
import sys
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit


class RenderError(Exception):
    """The staged HTML, its resources, or the PDF layout are invalid."""


INPUT = Path("/input")
RESOURCE_LIMIT = 16 * 1024**2
TAGS = {
    "html": {"lang"}, "head": set(), "meta": {"charset", "name", "content"}, "title": set(),
    "style": set(), "body": set(), "header": {"id"}, "div": {"style", "id"},
    "section": {"style", "id"}, "a": {"href", "title"}, "img": {"src", "alt", "title", "style"},
    "table": {"style"}, "thead": set(), "tbody": set(), "tfoot": set(), "colgroup": set(),
    "col": {"style"}, "tr": {"class"}, "th": {"style", "colspan", "rowspan"},
    "td": {"style", "colspan", "rowspan"}, "figcaption": {"aria-hidden"},
    "caption": set(), "figure": set(), "p": set(), "br": set(), "pre": set(), "code": set(),
    "strong": set(), "em": set(), "ul": set(), "ol": {"start"}, "li": set(),
    **{f"h{level}": {"id", "class"} for level in range(1, 7)},
}
LAYOUT_BLOCK = r"(?:break-before: page; |border: 1pt solid #173b5c; padding: 6pt 8pt; )?break-inside: avoid;"
STYLES = {
    "div": LAYOUT_BLOCK,
    "section": LAYOUT_BLOCK,
    "img": r"width: *(?:[1-9]?[0-9](?:\.[0-9]+)?|100(?:\.0+)?)%;?",
    "table": r"width:100%;",
    "col": r"width: (?:[1-9]?[0-9]|100)%",
    "th": r"text-align: (?:left|center|right);",
    "td": r"text-align: (?:left|center|right);",
}


def read_file(path):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_size > RESOURCE_LIMIT:
            raise RenderError(f"not a bounded regular PDF input: {path}")
        content = stream.read(RESOURCE_LIMIT + 1)
        if len(content) != info.st_size:
            raise RenderError(f"PDF input changed while reading: {path}")
        return content


class ChartResources:
    """Supply only exact SVG resources declared by the PDF stage."""

    def __init__(self, root, charts):
        self._paths = {}
        self.denied = []
        chart_dir = root / "charts"
        if not stat.S_ISDIR(chart_dir.lstat().st_mode):
            raise RenderError(f"not a regular staged chart directory: {chart_dir}")
        for name in charts:
            if not re.fullmatch(r"[2-5]-[a-z0-9-]+\.svg", name):
                raise RenderError(f"invalid chart resource name: {name}")
            path = chart_dir / name
            self._paths[path.as_uri()] = path
        self.sources = {f"charts/{name}" for name in charts}

    def fetch(self, url):
        try:
            if url not in self._paths:
                raise RenderError(f"PDF resource is not an authorized staged SVG: {url}")
            return {"string": read_file(self._paths[url]), "mime_type": "image/svg+xml"}
        except (RenderError, OSError) as exc:
            # WeasyPrint can report a failed fetch and continue with a blank image.
            self.denied.append(str(exc))
            raise

    def check(self):
        if self.denied:
            raise RenderError("; ".join(self.denied))


def validate_html(html, stylesheet, sources):
    styles = 0
    images = set()
    for element in html.etree_element.iter():
        tag = element.tag
        if tag not in TAGS or element.attrib.keys() - TAGS[tag]:
            raise RenderError(f"unexpected PDF markup: {tag} with {', '.join(sorted(element.attrib))}")
        if tag == "style":
            styles += 1
            if (element.text or "").strip() != stylesheet.strip():
                raise RenderError("PDF markup contains an unapproved stylesheet")
        if "style" in element.attrib and not re.fullmatch(STYLES.get(tag, r"(?!)"), element.attrib["style"]):
            raise RenderError(f"unexpected inline CSS on {tag}")
        if tag == "img":
            source = element.get("src")
            if source not in sources:
                raise RenderError(f"PDF image is not an authorized staged SVG: {source}")
            images.add(source)
        if tag == "meta" and element.attrib not in ({"charset": "utf-8"}, {"name": "generator", "content": "pandoc"}):
            raise RenderError("unexpected PDF metadata element")
    if styles != 1:
        raise RenderError("expected one embedded blueprint stylesheet")
    if missing := sources - images:
        raise RenderError(f"PDF omitted staged chart references: {', '.join(sorted(missing))}")


def portable_links(html, siblings):
    targets = {}
    for anchor in html.etree_element.iter("a"):
        href = anchor.get("href", "")
        parts = urlsplit(href)
        if ((parts.scheme and parts.scheme not in {"http", "https", "mailto"})
                or (not parts.scheme and (parts.netloc or parts.path.startswith("/")))
                or "\\" in href or any(ord(char) < 32 for char in href)):
            raise RenderError(f"PDF hyperlink is not portable: {href}")
        if parts.scheme or not href or href.startswith("#"):
            continue
        target = href
        if not parts.netloc and parts.path.removeprefix("./") in siblings:
            fragment = f"nameddest={parts.fragment}" if parts.fragment else ""
            target = urlunsplit(parts._replace(path=parts.path[:-3] + ".pdf", fragment=fragment))
        key = f"blueprint-relative:{len(targets)}"
        anchor.set("href", key)
        targets[key] = target
    return targets


def check_boxes(page, page_number, headers_seen):
    from weasyprint.formatting_structure import boxes

    for box in page._page_box.descendants():
        if isinstance(box, boxes.TextBox) and (
                box.position_x < -0.5 or box.position_y < -0.5
                or box.position_x + box.width > page.width + 0.5
                or box.position_y + box.height > page.height + 0.5):
            raise RenderError(f"page {page_number}: text outside page: {box.text[:60]}")
        if isinstance(box, boxes.TableBox):
            if box.border_box_x() + box.border_width() > page.width - page._page_box.margin_right + 0.5:
                raise RenderError(f"page {page_number}: table extends past the page content width")
            if any(child.is_header for child in box.children):
                headers_seen.add(box.element)
            elif box.element in headers_seen or any(child.tag == "thead" for child in box.element):
                raise RenderError(f"page {page_number}: table header did not repeat")
        if box.element_tag == "figure" and isinstance(box, boxes.BlockBox):
            right = box.border_box_x() + box.border_width() + 0.5
            bottom = box.border_box_y() + box.border_height() + 0.5
            for item in box.descendants():
                if isinstance(item, (boxes.TextBox, boxes.ReplacedBox)) and (
                        item.position_x < box.border_box_x() - 0.5 or item.position_x + item.width > right
                        or item.position_y < box.border_box_y() - 0.5 or item.position_y + item.height > bottom):
                    raise RenderError(f"page {page_number}: figure image or caption extends beyond its frame")


def main():
    import pydyf
    from weasyprint import HTML, __version__

    if (__version__, pydyf.__version__) != ("62.3", "0.10.0"):
        raise RenderError("expected the pinned WeasyPrint 62.3 and pydyf 0.10.0")
    if sys.argv[1:] == ["--version"]:
        print(f"WeasyPrint version {__version__}")
        return

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("-q", "--quiet", action="store_true")
    parser.add_argument("input", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    logging.basicConfig(level=logging.WARNING)

    manifest = json.loads(read_file(INPUT / "pdf-resources.json"))
    resources = ChartResources(INPUT, manifest["charts"])
    stylesheet = read_file(INPUT / "templates/styles.html").decode()
    html = HTML(string=read_file(args.input).decode(), base_url=INPUT.as_uri() + "/",
                url_fetcher=resources.fetch)
    validate_html(html, stylesheet, resources.sources)
    targets = portable_links(html, set(manifest["siblings"]))
    document = html.render()
    resources.check()
    headers_seen = set()
    for number, page in enumerate(document.pages, 1):
        check_boxes(page, number, headers_seen)
        page.links[:] = [(kind, targets.get(target, target), rect, box) for kind, target, rect, box in page.links]
    document.metadata.created = document.metadata.modified = None
    document.write_pdf(args.output, attachments=[], pdf_identifier=False)
    resources.check()


if __name__ == "__main__":
    try:
        main()
    except (RenderError, OSError, ValueError) as exc:
        sys.exit(f"Blueprint PDF engine: {exc}")
