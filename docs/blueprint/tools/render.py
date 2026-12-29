#!/usr/bin/env python3
"""Render the checked-in blueprint sources with the private pinned toolchain."""

import argparse
import json
import logging
import os
import re
import shlex
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit, urlunsplit
from xml.etree import ElementTree

TOOLS = Path(__file__).resolve().parent
SVG = "{http://www.w3.org/2000/svg}"


class RenderError(Exception):
    """A rendering input, tool or output failed validation."""


def svg_name(source):
    return source.name.removesuffix(".vl.json").removesuffix(".mmd") + ".svg"


def run_tool(command, cwd, env):
    result = subprocess.run(command, cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                            capture_output=True, text=True, timeout=300, check=False)
    diagnostic = (result.stderr + "\n" + result.stdout).strip()
    if result.returncode or re.search(r"(?im)\b(?:warn(?:ing)?|error)\b", diagnostic):
        raise RenderError(f"{command[0]} failed or reported a warning:\n{diagnostic}")


def toolchain_path():
    location = os.environ.get("BLUEPRINT_TOOLCHAIN")
    if not location:
        raise RenderError("BLUEPRINT_TOOLCHAIN is not set; run tools/setup_toolchain.sh first")
    return Path(location).expanduser().resolve(strict=True)


def tool_environment(toolchain):
    env = dict(os.environ, HOME=str(toolchain / "home"), TMPDIR=str(toolchain / "tmp"),
               XDG_CACHE_HOME=str(toolchain / "xdg-cache"), XDG_DATA_HOME=str(toolchain / "xdg-data"),
               XDG_CONFIG_HOME=str(toolchain / "xdg-config"), LANG="C.UTF-8", LC_ALL="C.UTF-8",
               TZ="UTC", SOURCE_DATE_EPOCH="0")
    for key in tuple(env):
        if key.startswith("PUPPETEER_"):
            env.pop(key)
    env["PUPPETEER_CACHE_DIR"] = str(toolchain / "chrome")
    return env


class ChartBrowser:
    """Run the pinned browser with private writable directories and its sandbox enabled."""

    def __init__(self, toolchain, work):
        self.directory = work / "browser"
        self.directory.mkdir(mode=0o755)
        self.directory.chmod(0o755)
        self.shell = toolchain / ("chrome/chrome-headless-shell/linux-131.0.6778.204/"
                                  "chrome-headless-shell-linux64/chrome-headless-shell")
        if not self.shell.is_file():
            raise RenderError(f"missing managed Chromium: {self.shell}; rerun tools/setup_toolchain.sh")
        node = shutil.which("node")
        if node is None:
            raise RenderError("Node.js is required to render SVG charts")
        self.env = {"HOME": str(self.directory / "home"), "TMPDIR": str(self.directory / "tmp"),
                    "XDG_CACHE_HOME": str(self.directory / "home/cache"), "LANG": "C.UTF-8", "TZ": "UTC",
                    "PUPPETEER_CACHE_DIR": str(toolchain / "chrome"),
                    "PATH": str(Path(node).parent) + ":/usr/bin:/bin"}
        writable = [self.directory / name for name in ("home", "tmp", "out")]
        for path in writable:
            path.mkdir(mode=0o700)
        self.prefix = []
        if os.geteuid() == 0:
            import pwd

            nobody = pwd.getpwnam("nobody")
            for path in writable:
                os.chown(path, nobody.pw_uid, nobody.pw_gid)
            runuser = shutil.which("runuser")
            if runuser is None:
                raise RenderError("root rendering requires runuser to drop privileges for Chromium")
            self.prefix = [runuser, "-u", nobody.pw_name, "--", "env", "-i",
                           *(f"{key}={value}" for key, value in self.env.items())]

    def run(self, command):
        run_tool([*self.prefix, *command], self.directory, self.env)

    def stage(self, source):
        # In a root run the browser can read these files, but it cannot change them.
        dest = self.directory / source.name
        shutil.copyfile(source, dest)
        dest.chmod(0o644)
        return dest


def render_svg(source, output, toolchain, browser, env):
    bin_dir = toolchain / "render-js/node_modules/.bin"
    if source.name.endswith(".vl.json"):
        run_tool([str(bin_dir / "vl2svg"), source.name, str(output)], source.parent, env)
    else:
        diagram = browser.stage(source)
        config = browser.directory / "puppeteer.json"
        config.write_text(json.dumps({"pipe": True, "executablePath": str(browser.shell)}), encoding="utf-8")
        config.chmod(0o644)
        rendered = browser.directory / "out" / output.name
        browser.run([str(bin_dir / "mmdc"), "-p", str(config), "-i", str(diagram), "-o", str(rendered)])
        # Do not follow links created by the less privileged rendering process.
        fd = os.open(rendered, os.O_RDONLY | os.O_NOFOLLOW)
        with os.fdopen(fd, "rb") as stream, output.open("wb") as target:
            shutil.copyfileobj(stream, target)
    svg = ElementTree.parse(output).getroot()
    if svg.tag != SVG + "svg":
        raise RenderError(f"{source.name}: renderer did not produce an SVG")
    if any(element.tag.split("}")[-1] == "foreignObject" for element in svg.iter()):
        raise RenderError(f"{source.name}: SVG contains foreignObject; set both htmlLabels options to false")


def check_svg_bounds(browser, toolchain, outputs):
    # The DOM accounts for SVG transforms, tspans and font metrics that XML alone cannot check.
    script = r"""
const fs = require('node:fs');
const [puppeteer, executablePath, ...files] = process.argv.slice(1);
(async () => {
    const browser = await require(puppeteer).launch({executablePath, headless: 'shell', pipe: true});
    try {
        const page = await browser.newPage();
        await page.setOfflineMode(true);
        await page.setJavaScriptEnabled(false);
        for (const file of files) {
            await page.setContent(fs.readFileSync(file, 'utf8'));
            const overflow = await page.evaluate(async () => {
                await document.fonts.ready;
                const svg = document.querySelector('svg');
                const frame = svg.getBoundingClientRect();
                return [...svg.querySelectorAll('text')].find(text => {
                    if (!text.textContent.trim()) return false;
                    const r = text.getBoundingClientRect();
                    return Math.max(frame.left - r.left, frame.top - r.top,
                                    r.right - frame.right, r.bottom - frame.bottom) > 1;
                })?.textContent;
            });
            if (overflow) throw new Error(`${file}: SVG label outside its figure: ${overflow}`);
        }
    } finally {
        await browser.close();
    }
})().catch(error => { console.error(error.message); process.exitCode = 1; });
"""
    browser.run(["node", "-e", script, str(toolchain / "render-js/node_modules/puppeteer"),
                 str(browser.shell), *(str(browser.stage(path)) for path in outputs)])


def render_pdfs(documents, all_documents, stage, work, toolchain, env):
    xdg = work / "xdg"
    (xdg / "pandoc/templates").mkdir(parents=True)
    shutil.copyfile(TOOLS / "pdf-style.css", xdg / "pandoc/templates/styles.html")
    engine = work / "weasyprint"
    engine.write_text("#!/bin/sh\nexec " + shlex.join([str(toolchain / "venv/bin/python"), str(Path(__file__).resolve()),
                                                       "--weasyprint-engine"]) + ' "$@"\n', encoding="utf-8")
    engine.chmod(0o700)
    pdf_env = dict(env, XDG_DATA_HOME=str(xdg), PATH=f"{work}:{env['PATH']}",
                   BLUEPRINT_PDF_SIBLINGS=json.dumps(sorted(p.name for p in all_documents)))
    for document in documents:
        shutil.copyfile(document, stage / document.name)
        run_tool([str(toolchain / "pandoc/bin/pandoc"), document.name, "--pdf-engine=weasyprint", "-o",
                  document.with_suffix(".pdf").name], stage, pdf_env)


def render(root, mode, names, out):
    toolchain = toolchain_path()
    env = tool_environment(toolchain)
    sources = sorted([*(root / "charts").glob("*.mmd"), *(root / "charts").glob("*.vl.json")])
    documents = sorted(root.glob("[2-5]-*.md"))
    if not sources or not documents:
        raise RenderError(f"{root}: expected blueprint Markdown and chart sources")
    figures = {Path(svg_name(source)).stem: source for source in sources}
    docs = {document.stem: document for document in documents}
    allowed = (figures if mode == "svg" else docs if mode == "pdf" else figures | docs)
    names = {re.sub(r"\.(?:vl\.json|mmd|svg|md|pdf)$", "", Path(name).name) for name in names}
    if unknown := names - allowed.keys():
        raise RenderError(f"unknown {mode} selection: {', '.join(sorted(unknown))}")
    svg_selection = {name for name in figures if mode != "pdf" and (not names or name in names)}
    pdf_selection = [doc for name, doc in docs.items() if mode != "svg" and (not names or name in names)]
    if mode == "all":
        for doc in pdf_selection:
            svg_selection.update(re.findall(r"\]\(charts/([^ )]+)\.svg\b", doc.read_text(encoding="utf-8")))
    with TemporaryDirectory(prefix="render-", dir=toolchain / "tmp") as temp:
        work = Path(temp)
        # Allow traversal, but not listing or writes, by the unprivileged browser.
        if os.geteuid() == 0:
            work.chmod(0o711)
        stage = work / "package"
        charts = stage / "charts"
        charts.mkdir(mode=0o700, parents=True)
        outputs = []
        if svg_selection:
            browser = ChartBrowser(toolchain, work)
            for name in sorted(svg_selection):
                if name not in figures:
                    raise RenderError(f"no chart source for charts/{name}.svg")
                relative = Path("charts") / f"{name}.svg"
                render_svg(figures[name], stage / relative, toolchain, browser, env)
                outputs.append(relative)
            check_svg_bounds(browser, toolchain, [stage / path for path in outputs])
        if pdf_selection:
            for svg in sorted((root / "charts").glob("*.svg")):
                if not (charts / svg.name).exists():
                    shutil.copyfile(svg, charts / svg.name)
            render_pdfs(pdf_selection, documents, stage, work, toolchain, env)
            outputs.extend(doc.with_suffix(".pdf").name for doc in pdf_selection)
        for relative in outputs:
            destination = out / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(stage / relative, destination)


def portable_links(html, siblings):
    targets = {}
    for anchor in html.etree_element.iter("a"):
        href = anchor.get("href", "")
        parts = urlsplit(href)
        if parts.scheme == "file" or (not parts.netloc and parts.path.startswith("/")):
            raise RenderError(f"local absolute link is not portable: {href}")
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


def weasyprint_engine(arguments):
    from weasyprint import HTML, __version__

    if arguments == ["--version"]:
        print(f"WeasyPrint version {__version__}")
        return
    parser = argparse.ArgumentParser()
    parser.add_argument("-q", "--quiet", action="store_true")
    parser.add_argument("input")
    parser.add_argument("output")
    args = parser.parse_args(arguments)
    logging.basicConfig(level=logging.WARNING)
    html = HTML(filename=args.input, base_url=Path.cwd().as_uri() + "/")
    targets = portable_links(html, set(json.loads(os.environ["BLUEPRINT_PDF_SIBLINGS"])))
    document = html.render()
    headers_seen = set()
    for number, page in enumerate(document.pages, 1):
        check_boxes(page, number, headers_seen)
        page.links[:] = [(kind, targets.get(target, target), rect, box) for kind, target, rect, box in page.links]
    document.write_pdf(args.output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("svg", "pdf", "all"))
    parser.add_argument("names", nargs="*", help="optional document or chart stems")
    parser.add_argument("--root", type=Path, default=TOOLS.parent)
    parser.add_argument("--out", type=Path, help="artifact output directory (defaults to the blueprint)")
    try:
        if sys.argv[1:2] == ["--weasyprint-engine"]:
            weasyprint_engine(sys.argv[2:])
        else:
            args = parser.parse_intermixed_args()
            root = args.root.resolve(strict=True)
            out = args.out.resolve() if args.out else root
            if args.out and out.is_relative_to(root):
                raise RenderError("--out must be outside the blueprint input tree")
            render(root, args.mode, args.names, out)
    except (RenderError, OSError, ValueError, ElementTree.ParseError, subprocess.TimeoutExpired) as exc:
        print(f"Blueprint render: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
