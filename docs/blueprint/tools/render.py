#!/usr/bin/env python3
"""Render the blueprint with the private pinned toolchain and Linux bubblewrap.

Linux PID, mount and network namespaces, pidfd, bubblewrap and prlimit are
required. Root workers also use setpriv. Chromium keeps its own sandbox and
requires /usr/bin/node (18.19 or newer within 18.x, or 20.x or newer). The
sandbox checks the native profile defined in _render_native.py. There is no
unisolated rendering mode.
"""

import argparse
import json
import os
import re
import stat
import sys
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.etree import ElementTree

import _render_phase
from _render_io import copy_worker_output, publish, validate_output_path
from _render_roster import chart_dependencies, inventory
from _render_worker import RenderError, run_worker

TOOLS = Path(__file__).resolve().parent
SVG = "{http://www.w3.org/2000/svg}"
XHTML = "{http://www.w3.org/1999/xhtml}"
BROWSER = ("/toolchain/chrome/chrome-headless-shell/linux-131.0.6778.204/"
           "chrome-headless-shell-linux64/chrome-headless-shell")
WORKER_ENV = {"FONTCONFIG_FILE": "/input/fonts.conf"}
DIRECTORY = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
INPUT_LIMIT = 16 * 1024**2
VEGA_CSV = {
    "2-assets-by-class": "2-cbom.csv",
    "2-prod-risk-by-domain": "2-cbom.csv",
    "3-agility-scores": "3-gap-analysis.csv",
    "5-milestone-finish": "5-schedule-basis.csv",
    "5-milestone-sequence": "5-schedule-basis.csv",
    "5-person-hours": "5-schedule-basis.csv",
}
SCHEDULE_FIGURES = {_render_phase.STEM, *(stem for stem, csv in VEGA_CSV.items() if csv == "5-schedule-basis.csv")}


def toolchain_path():
    location = os.environ.get("BLUEPRINT_TOOLCHAIN")
    if not location:
        raise RenderError("BLUEPRINT_TOOLCHAIN is not set; run tools/setup_toolchain.sh first")
    return Path(location).expanduser().resolve(strict=True)


@contextmanager
def directory(path):
    """Open a trusted directory by walking from / without following links."""
    parts = validate_output_path(path).parts[1:]
    fd = os.open("/", DIRECTORY)
    try:
        for part in parts:
            child = os.open(part, DIRECTORY, dir_fd=fd)
            os.close(fd)
            fd = child
        yield fd
    finally:
        os.close(fd)


def stage_file(source, destination, *, executable=False):
    """Stage one bounded regular input; the worker never sees the source tree."""
    with directory(source.parent) as parent:
        fd = os.open(source.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_size > INPUT_LIMIT:
            raise RenderError(f"{source}: expected a regular input up to {INPUT_LIMIT} bytes")
        data = stream.read(INPUT_LIMIT + 1)
        current = os.fstat(fd)
        if (len(data) != info.st_size or current.st_mtime_ns != info.st_mtime_ns
                or current.st_ctime_ns != info.st_ctime_ns):
            raise RenderError(f"{source}: input changed while staging")
    stage_bytes(destination, data, executable=executable)


def stage_dir(path):
    path.mkdir()
    path.chmod(0o755)
    return path


def stage_bytes(path, data, *, executable=False):
    with path.open("xb") as target:
        target.write(data)
    path.chmod(0o755 if executable else 0o644)


def stage_json(path, value):
    stage_bytes(path, json.dumps(value).encode("utf-8"))


def run_render(command, toolchain, inputs, output, *, name, artifact=None):
    output.mkdir(mode=0o700)
    output_fd = os.open(output, DIRECTORY)
    try:
        result = run_worker(command, toolchain=toolchain, inputs=inputs, output=output,
                            name=name, env=WORKER_ENV, artifact=artifact.name if artifact else None)
        diagnostic = (result.stderr + "\n" + result.stdout).strip()
        if result.returncode or re.search(r"(?im)\b(?:warn(?:ing)?|error)\b", diagnostic):
            raise RenderError(f"{name}: render worker failed (status {result.returncode}):\n{diagnostic}")
        if artifact is not None:
            copy_worker_output(output_fd, artifact.name, artifact)
    finally:
        os.close(output_fd)


def mermaid_config(stem):
    return {
        "htmlLabels": False,
        "flowchart": {"htmlLabels": False},
        "securityLevel": "strict",
        "deterministicIds": True,
        "deterministicIDSeed": stem,
        "secure": ["secure", "securityLevel", "startOnLoad", "maxTextSize",
                   "suppressErrorRendering", "maxEdges", "deterministicIds", "deterministicIDSeed"],
    }


def keep_native_scale(svg):
    """Keep a standalone figure at its own size on a phone, where Chrome otherwise lays it out wide and zooms out."""
    metadata = ElementTree.SubElement(svg, SVG + "metadata")
    ElementTree.SubElement(metadata, XHTML + "meta", name="viewport",
                           content="width=device-width, initial-scale=1, minimum-scale=1")
    ElementTree.register_namespace("xhtml", XHTML[1:-1])
    ElementTree.register_namespace("", SVG[1:-1])


def name_schedule_svg(svg, source, stem):
    """Name a standalone chart without treating its data marks as a single image."""
    spec = json.loads(source.read_text(encoding="utf-8"))
    title = spec.get("title")
    if isinstance(title, dict):
        title = title.get("text")
    if isinstance(title, list) and all(isinstance(line, str) for line in title):
        title = " ".join(title)
    description = spec.get("description")
    if not all(isinstance(text, str) and text.strip() for text in (title, description)):
        raise RenderError(f"{source.name}: schedule chart needs a visible title and a description")

    svg.set("role", "graphics-document document")
    for index, (tag, attribute, text) in enumerate((
        ("title", "aria-labelledby", title),
        ("desc", "aria-describedby", description),
    )):
        element_id = f"chart-{tag}-{stem}"
        element = ElementTree.Element(SVG + tag, id=element_id)
        element.text = text.strip()
        svg.insert(index, element)
        svg.set(attribute, element_id)


def render_svg(root, source, output, toolchain, work):
    inputs = stage_dir(work / f"chart-{output.stem}")
    stage_file(TOOLS / "_render_fonts.conf", inputs / "fonts.conf")
    charts = stage_dir(inputs / "charts")
    staged_source = charts / source.name
    stage_file(source, staged_source)
    if source.name.endswith(".vl.json"):
        csv = VEGA_CSV[output.stem]
        data = stage_dir(inputs / "data")
        stage_file(root / "data" / csv, data / csv)
        stage_file(TOOLS / "_render_vega.cjs", inputs / "vega.cjs")
        command = ["/usr/bin/node", "/input/vega.cjs", f"/input/charts/{source.name}", csv,
                   f"/output/{output.name}"]
    else:
        stage_json(inputs / "mermaid.json", mermaid_config(output.stem))
        stage_json(inputs / "puppeteer.json", {"pipe": True, "executablePath": BROWSER})
        command = ["/toolchain/render-js/node_modules/.bin/mmdc", "-p", "/input/puppeteer.json",
                   "-c", "/input/mermaid.json", "-i", f"/input/charts/{source.name}",
                   "-o", f"/output/{output.name}"]
    run_render(command, toolchain, inputs, work / f"output-{output.stem}",
               name=source.name, artifact=output)
    tree = ElementTree.parse(output)
    svg = tree.getroot()
    if svg.tag != SVG + "svg":
        raise RenderError(f"{source.name}: renderer did not produce an SVG")
    if any(element.tag.split("}")[-1] == "foreignObject" for element in svg.iter()):
        raise RenderError(f"{source.name}: SVG contains foreignObject; set both htmlLabels options to false")
    if output.stem == _render_phase.STEM:
        _render_phase.layout_phase_sequence(tree)
    elif output.stem in SCHEDULE_FIGURES:
        name_schedule_svg(svg, staged_source, output.stem)
    if output.stem in SCHEDULE_FIGURES:
        keep_native_scale(svg)
        tree.write(output, encoding="utf-8")


def check_svg_bounds(toolchain, work, outputs):
    # The DOM accounts for SVG transforms, tspans and font metrics that XML alone cannot check.
    script = r"""
const fs = require('node:fs');
const [puppeteer, executablePath, ...files] = process.argv.slice(1);
const comparisons = new Set(['5-person-hours.svg', '5-milestone-finish.svg']);

async function comparisonOverflow(fallback) {
    const svg = document.querySelector('svg');
    document.body.style.margin = '0';
    if (fallback) {
        for (const label of svg.querySelectorAll('.comparison_keys_marks > text, .comparison_values_marks > text')) {
            label.style.fontFamily = 'Liberation Sans';
        }
    }
    await document.fonts.ready;
    const frame = svg.getBoundingClientRect();
    if (frame.width > 375) return `native width ${frame.width}px exceeds 375px`;
    const panels = svg.querySelectorAll('.comparison_values_marks');
    if (!panels.length) return 'comparison value panels are missing';
    for (const panel of panels) {
        const headings = [...panel.parentElement.querySelectorAll(':scope > .comparison_headings_marks > text')];
        const keys = [...panel.parentElement.querySelectorAll(':scope > .comparison_keys_marks > text')];
        const values = [...panel.querySelectorAll(':scope > text')];
        const position = text => text.getScreenCTM().e;
        const starts = headings.map(position).sort((a, b) => a - b);
        if (starts.length !== 2 || starts[0] === starts[1] || !keys.length || !values.length) {
            return 'comparison row keys, values or column headings are missing';
        }
        const boxes = [...keys, ...values, ...headings].map(text => ({
            text, box: text.getBoundingClientRect(), name: text.getAttribute('aria-label') || text.textContent,
        }));
        for (const [i, {text, box, name}] of boxes.entries()) {
            if (parseFloat(getComputedStyle(text).fontSize) < 11) return `${name}: label is smaller than 11px`;
            const edge = starts.find(start => start > position(text) + 0.01) ?? frame.right;
            if (box.right > edge - 1) return `${name}: crosses its label lane (${(box.right - edge).toFixed(2)}px)`;
            const group = text.parentElement;
            const clip = group.getAttribute('clip-path');
            if (clip) {
                const id = /^url\(#([^()]+)\)$/.exec(clip)?.[1];
                const rect = id && document.getElementById(id)?.firstElementChild;
                if (rect?.localName !== 'rect') return `${name}: unexpected comparison label clip`;
                const matrix = group.getScreenCTM();
                const {x, y, width, height} = rect.getBBox();
                const min = new DOMPoint(x, y).matrixTransform(matrix);
                const max = new DOMPoint(x + width, y + height).matrixTransform(matrix);
                if (box.left < min.x - 1 || box.top < min.y - 1 || box.right > max.x + 1 || box.bottom > max.y + 1) {
                    return `${name}: label falls outside its plot clip`;
                }
            }
            for (const {box: other, name: otherName} of boxes.slice(0, i)) {
                if (box.left < other.right && other.left < box.right &&
                    box.top < other.bottom && other.top < box.bottom) {
                    return `${name}: label overlaps ${otherName}`;
                }
            }
        }
    }
}

(async () => {
    const browser = await require(puppeteer).launch({executablePath, headless: 'shell', pipe: true});
    try {
        const page = await browser.newPage();
        await page.setOfflineMode(true);
        await page.setJavaScriptEnabled(false);
        for (const file of files) {
            const comparison = comparisons.has(file.split('/').at(-1));
            await page.setViewport(comparison ? {width: 375, height: 900} : {width: 800, height: 600});
            await page.setContent(fs.readFileSync(file, 'utf8'));
            const overflow = await page.evaluate(async () => {
                await document.fonts.ready;
                const svg = document.querySelector('svg');
                const frame = svg.getBoundingClientRect();
                for (const text of svg.querySelectorAll('text')) {
                    if (!text.textContent.trim()) continue;
                    const r = text.getBoundingClientRect();
                    const excess = Math.max(frame.left - r.left, frame.top - r.top,
                                            r.right - frame.right, r.bottom - frame.bottom);
                    if (excess > 1) return `${excess.toFixed(2)}px: ${text.textContent}`;
                }
            });
            if (overflow) throw new Error(`${file}: SVG label outside its figure: ${overflow}`);
            if (comparison) {
                for (const fallback of [false, true]) {
                    const collision = await page.evaluate(comparisonOverflow, fallback);
                    if (collision) {
                        const profile = fallback ? 'Liberation Sans fallback' : 'native fonts';
                        throw new Error(`${file} (${profile}): ${collision}`);
                    }
                }
            }
        }
    } finally {
        await browser.close();
    }
})().catch(error => { console.error(error.message); process.exitCode = 1; });
"""
    inputs = stage_dir(work / "bounds")
    stage_file(TOOLS / "_render_fonts.conf", inputs / "fonts.conf")
    for path in outputs:
        stage_file(path, inputs / path.name)
    run_render(["/usr/bin/node", "-e", script, "/toolchain/render-js/node_modules/puppeteer", BROWSER,
                *(f"/input/{path.name}" for path in outputs)],
               toolchain, inputs, work / "output-bounds", name="SVG label bounds")


PDF_TEMPLATE = """<!DOCTYPE html>
<html lang="$lang$">
<head>
<meta charset="utf-8" />
<meta name="generator" content="pandoc" />
<title>$pagetitle$</title>
<style>
$styles.html()$
</style>
</head>
<body>
<header id="title-block-header">
<h1 class="title">$title$</h1>
</header>
$body$
</body>
</html>
"""


def render_pdf(document, documents, artifacts, work, toolchain):
    inputs = stage_dir(work / f"pdf-{document.stem}")
    stage_file(TOOLS / "_render_fonts.conf", inputs / "fonts.conf")
    stage_file(document, inputs / document.name)
    chart_dir = stage_dir(inputs / "charts")
    charts = sorted(f"{stem}.svg" for stem in chart_dependencies(document))
    for filename in charts:
        stage_file(artifacts / "charts" / filename, chart_dir / filename)
    stage_json(inputs / "pdf-resources.json", {"charts": charts, "siblings": sorted(p.name for p in documents)})
    templates = stage_dir(inputs / "templates")
    stage_file(TOOLS / "pdf-style.css", templates / "styles.html")
    stage_bytes(templates / "blueprint.html", PDF_TEMPLATE.encode("utf-8"))
    stage_file(TOOLS / "_render_markdown.lua", inputs / "blueprint.lua")
    stage_file(TOOLS / "_render_pdf.py", inputs / "weasyprint", executable=True)
    filename = document.with_suffix(".pdf").name
    # Pandoc stages the HTML in its current directory before invoking the engine.
    run_render(["/usr/bin/env", "--chdir=/tmp", "/toolchain/pandoc/bin/pandoc", f"/input/{document.name}",
                "--from=markdown-raw_tex-native_divs-native_spans", "--lua-filter=/input/blueprint.lua",
                "--data-dir=/input", "--template=/input/templates/blueprint.html",
                "--pdf-engine=/input/weasyprint", "-o", f"/output/{filename}"],
               toolchain, inputs, work / f"output-{document.stem}",
               name=document.name, artifact=artifacts / filename)


def render(root, mode, names, out):
    toolchain = toolchain_path()
    root, out = validate_output_path(root), validate_output_path(out)
    with directory(root):
        figures, docs = inventory(root)
    allowed = (figures if mode == "svg" else docs if mode == "pdf" else figures | docs)
    names = {re.sub(r"\.(?:vl\.json|mmd|svg|md|pdf)$", "", Path(name).name) for name in names}
    if unknown := names - allowed.keys():
        raise RenderError(f"unknown {mode} selection: {', '.join(sorted(unknown))}")
    svg_selection = {name for name in figures if mode != "pdf" and (not names or name in names)}
    pdf_selection = [doc for name, doc in docs.items() if mode != "svg" and (not names or name in names)]
    for doc in pdf_selection:
        svg_selection.update(chart_dependencies(doc))

    with TemporaryDirectory(prefix="render-", dir=(toolchain / "tmp").resolve(strict=True)) as temp:
        work = Path(temp)
        profile = stage_dir(work / "profile")
        stage_file(TOOLS / "_render_fonts.conf", profile / "fonts.conf")
        stage_file(TOOLS / "_render_native.py", profile / "native.py")
        run_render(["/toolchain/venv/bin/python", "/input/native.py",
                    BROWSER if svg_selection else "", "pdf" if pdf_selection else ""],
                   toolchain, profile, work / "output-profile", name="native rendering profile")
        artifacts = stage_dir(work / "artifacts")
        stage_dir(artifacts / "charts")
        svg_paths = [Path("charts") / f"{stem}.svg" for stem in sorted(svg_selection)]
        for relative in svg_paths:
            render_svg(root, figures[relative.stem], artifacts / relative, toolchain, work)
        if svg_paths:
            check_svg_bounds(toolchain, work, [artifacts / path for path in svg_paths])

        for document in pdf_selection:
            render_pdf(document, docs.values(), artifacts, work, toolchain)
        pdf_paths = [doc.with_suffix(".pdf").name for doc in pdf_selection]
        publish(artifacts, out, pdf_paths if mode == "pdf" else [*svg_paths, *pdf_paths])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("svg", "pdf", "all"))
    parser.add_argument("names", nargs="*", help="optional document or chart stems")
    parser.add_argument("--root", type=Path, default=TOOLS.parent)
    parser.add_argument("--out", type=Path, help="artifact output directory (defaults to the blueprint)")
    try:
        args = parser.parse_intermixed_args()
        root = validate_output_path(args.root)
        out = validate_output_path(args.out) if args.out else root
        if args.out and out.is_relative_to(root):
            raise RenderError("--out must be outside the blueprint input tree")
        render(root, args.mode, args.names, out)
    except (RenderError, OSError, ValueError, ElementTree.ParseError) as exc:
        print(f"Blueprint render: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
