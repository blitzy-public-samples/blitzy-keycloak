"""Regression tests for phase label roles and the native dependency layout."""

import csv
import os
import re
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.etree import ElementTree as ET

from _render_phase import STEM, SVG, by_class, finish_runs
from checks import estimates, text_rules
from checks._render_charts import check_chart, surface_labels
from render import BROWSER, TOOLS, check_svg_bounds, render_svg, run_render, stage_dir, stage_file, toolchain_path

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "charts" / f"{STEM}.mmd"


def check_standalone_viewports(toolchain, work, svg, *, last_card=None):
    # setContent (used by the bounds check) does not exercise standalone SVG's mobile viewport.
    script = r"""
const assert = require('node:assert/strict');
const [puppeteer, executablePath, url, lastCard] = process.argv.slice(1);
(async () => {
    const browser = await require(puppeteer).launch({executablePath, headless: 'shell', pipe: true});
    try {
        const page = await browser.newPage();
        await page.setOfflineMode(true);
        await page.setJavaScriptEnabled(false);
        for (const [width, height, mobile] of [[768, 1024, false], [1920, 1080, false], [1280, 900, false],
                                               [375, 812, false], [375, 812, true]]) {
            await page.setViewport({width, height, isMobile: mobile, hasTouch: mobile, deviceScaleFactor: 1});
            await page.goto(url);
            const {scale, font, widthToPan, heightToPan, clipped, keyClearance} = await page.evaluate(async phase => {
                await document.fonts.ready;
                const viewport = visualViewport;
                const svg = document.documentElement;
                const labels = Array.from(svg.querySelectorAll('text')).filter(text => text.textContent.trim());
                const sizes = labels.map(text => {
                    const {a, b} = text.getScreenCTM();
                    return parseFloat(getComputedStyle(text).fontSize) * Math.hypot(a, b) * viewport.scale;
                });
                const outside = labels.find(label => {
                    const {left, right} = label.getBoundingClientRect();
                    return left < 0 || right > viewport.width;
                });
                const pageWidth = Math.max(svg.width.baseVal.value, document.scrollingElement.scrollWidth);
                const keyClearance = phase ? (() => {
                    const badge = svg.querySelector('.estimate .label-container').getBoundingClientRect();
                    const keys = Array.from(svg.querySelectorAll('.routeKey .label-container'));
                    return Math.min(...keys.map(key => {
                        const box = key.getBoundingClientRect();
                        return Math.max(badge.left - box.right, box.left - badge.right,
                                        badge.top - box.bottom, box.top - badge.bottom);
                    }));
                })() : null;
                return {scale: viewport.scale, font: Math.min(...sizes), widthToPan: pageWidth - viewport.width,
                        heightToPan: svg.height.baseVal.value - viewport.height, clipped: outside?.textContent,
                        keyClearance};
            }, Boolean(lastCard));
            assert.equal(scale, 1, `${width}×${height}: standalone SVG must open at native scale`);
            assert.ok(Number.isFinite(font) && font >= 11, `${width}×${height}: minimum effective font is ${font}px`);
            assert.ok(widthToPan <= 0, `${width}×${height}: viewport crops ${widthToPan}px of the figure width`);
            assert.equal(clipped, undefined, `${width}×${height}: label outside the viewport: ${clipped}`);
            if (lastCard) assert.ok(keyClearance >= 1.5, 'dependency key must not overpaint the estimate border');
            if (!mobile || !lastCard) continue;
            assert.ok(heightToPan > 0, 'the phone should scroll vertically through the chart');
            const {touchscreen} = page;
            async function swipe(x, y, dx, dy) {
                await touchscreen.touchStart(x, y);
                for (let step = 1; step <= 12; step++) {
                    await touchscreen.touchMove(x + dx * step / 12, y + dy * step / 12);
                    await new Promise(resolve => setTimeout(resolve, 25));
                }
                await touchscreen.touchEnd();
            }
            await swipe(345, 415, -315, 0);
            await swipe(200, 750, 0, -680);
            await page.waitForFunction(max => visualViewport.pageTop >= max - 2, {timeout: 4000}, heightToPan);
            const {pageLeft, finalScale, lastVisible} = await page.evaluate(milestone => {
                const viewport = visualViewport;
                const card = Array.from(document.querySelectorAll('.phase')).at(-1);
                const {left, top, right, bottom} = card.getBoundingClientRect();
                return {pageLeft: viewport.pageLeft, finalScale: viewport.scale,
                        lastVisible: card.textContent.includes(milestone) && left >= 0 && top >= 0 &&
                                     right <= viewport.width && bottom <= viewport.height};
            }, lastCard);
            assert.equal(pageLeft, 0, 'vertical touch scrolling must not require horizontal panning');
            assert.equal(finalScale, 1, 'touch scrolling must not change zoom');
            assert.ok(lastVisible, `${lastCard} must fit entirely in the phone viewport after scrolling`);
        }
    } finally {
        await browser.close();
    }
})().catch(error => { console.error(error.message); process.exitCode = 1; });
"""
    inputs = stage_dir(work / "viewports")
    stage_file(TOOLS / "_render_fonts.conf", inputs / "fonts.conf")
    stage_file(svg, inputs / svg.name)
    run_render(["/usr/bin/node", "-e", script, "/toolchain/render-js/node_modules/puppeteer", BROWSER,
                f"file:///input/{svg.name}", last_card or ""], toolchain, inputs, work / "output-viewports",
               name="Standalone SVG viewports")


def with_wrap_width(text, width):
    return text if width is None else re.sub(r"(?<=wrappingWidth: )\d+", str(width), text, count=1)


def schedule_finishes():
    with (ROOT / estimates.BASIS).open(encoding="utf-8", newline="") as stream:
        schedule = list(csv.DictReader(stream))
    return schedule, {(r["milestone_id"], r["approach"]): r for r in schedule if r["item"] == estimates.FINISH_ITEM}


def styled_words(node):
    return " ".join(" ".join("".join(span.itertext()).split()) for span in by_class(node, "phase-finish"))


class PhaseSequenceTest(unittest.TestCase):
    def test_finish_style_starts_at_the_semantic_boundary(self):
        cases = (
            (["G1: Gate"], ["ESTIMATED finish of M-01, elapsed hours: without Blitzy 1; with Blitzy 1"]),
            (["G1: Gate", "with wrapped text"],
             ["ESTIMATED", "finish of M-01, elapsed", "hours: without Blitzy 1;", "with Blitzy 1"]),
        )
        for gate, finish in cases:
            with self.subTest(finish=finish):
                node = ET.Element(SVG + "g")
                rows = ["PH-1 Proof slice · M-01", *gate, *finish]
                for label in rows:
                    row = ET.SubElement(node, SVG + "tspan", {"class": "row"})
                    for index, word in enumerate(label.split()):
                        ET.SubElement(row, SVG + "tspan", {"class": "text-inner-tspan"}).text = (" " if index else "") + word
                finish_runs(node)
                self.assertEqual(styled_words(node), " ".join(finish))

    @unittest.skipUnless(os.environ.get("BLUEPRINT_TOOLCHAIN"), "set BLUEPRINT_TOOLCHAIN for pinned phase renders")
    def test_pinned_native_chart_preserves_routes_and_finish_roles(self):
        schedule, finishes = schedule_finishes()
        for width in (None, 176):
            with self.subTest(wrap_width=width), TemporaryDirectory(prefix="phase-sequence-") as temporary:
                work = Path(temporary)
                source = work / SOURCE.name
                source.write_text(with_wrap_width(SOURCE.read_text(encoding="utf-8"), width), encoding="utf-8")
                output = work / f"{STEM}.svg"
                toolchain = toolchain_path()
                render_svg(ROOT, source, output, toolchain, work)
                check_svg_bounds(toolchain, work, [output])
                if width is None:
                    check_standalone_viewports(toolchain, work, output, last_card="M-10")
                self.assertEqual(check_chart(output, source, schedule), [])
                publication_errors = []
                text_rules._svg(output, f"charts/{output.name}", publication_errors)
                self.assertEqual(publication_errors, [])
                tree = ET.parse(output).getroot()
                self.assertEqual(tree.get("viewBox"), f'0 0 {tree.get("width")} {tree.get("height")}')
                self.assertLessEqual(int(tree.get("width")), 375)
                self.assertNotIn("max-width", tree.get("style", ""))
                for tag, attribute in (("title", "aria-labelledby"), ("desc", "aria-describedby")):
                    element, = tree.findall(SVG + tag)
                    self.assertTrue(element.text.strip())
                    self.assertEqual(tree.get(attribute), element.get("id"))
                self.assertEqual(len(by_class(tree, "phase")), 10)
                keys = surface_labels(tree, "routeKey")
                self.assertCountEqual(keys, ["Solid arrows: Program order", "Dotted arrows: Direct dependencies that skip phases",
                                             "Pairs: Direct work-item pairs"])
                self.assertEqual(surface_labels(tree, "estimate"), ["planning estimate"])
                self.assertTrue(surface_labels(tree, "gate")[0].startswith("G7:"))
                edges = {path.get("data-id"): path for path in by_class(tree, "flowchart-link")}
                self.assertEqual(len(edges), 19)
                self.assertEqual(len({path.get("d") for path in edges.values()}), 19)
                self.assertTrue(all(path.get("marker-end") for path in edges.values()))
                self.assertEqual(sum("edge-pattern-dotted" in path.get("class").split() for path in edges.values()), 9)
                self.assertEqual(sum(bool(surface_labels(group)) for group in by_class(tree, "edgeLabel")), 13)
                self.assertEqual(sum(" Q" in path.get("d") for path in edges.values()), 1)
                self.assertIn(" Q", edges["L_P42_P5_0"].get("d"))
                self.assertEqual(len(by_class(tree, "route-bridge-clearance")), 1)
                self.assertTrue(all(path.get("d").count("M") == 1 for path in edges.values()))
                self.assert_labels_clear_arrowheads(tree, edges.values())
                ends = [float(edges[edge].get("d").rsplit("H", 1)[1]) for edge in ("L_P43_P5_0", "L_P44_P5_0")]
                phase_five = next(node for node in by_class(tree, "phase") if " · M-09" in surface_labels(node)[0])
                rect, = by_class(phase_five, "label-container")
                center = float(phase_five.get("transform").split(",", 1)[0].removeprefix("translate("))
                left = center + float(rect.get("x"))
                right = left + float(rect.get("width"))
                self.assertLess(ends[0], left)
                self.assertGreater(ends[1], right)
                errors = []
                estimates.check_phase_source(source.read_text(encoding="utf-8"), finishes, source, errors)
                estimates.check_phase_svg(tree, finishes, output, errors)
                self.assertEqual(errors, [])
                phase = by_class(tree, "phase")[0]
                gate = next(run for run in by_class(phase, "text-inner-tspan") if run.text == "G1:")
                last = by_class(phase, "phase-finish")[-1]
                for target, classes in ((gate, gate.get("class") + " phase-finish"),
                                        (last, last.get("class").removesuffix(" phase-finish"))):
                    with self.subTest(classes=classes):
                        original = target.get("class")
                        target.set("class", classes)
                        errors = []
                        estimates.check_phase_svg(tree, finishes, output, errors)
                        self.assertIn("style must cover only the estimated milestone finish text", "\n".join(errors))
                        target.set("class", original)

    def assert_labels_clear_arrowheads(self, tree, paths):
        labels = []
        for group in by_class(tree, "edgeLabel"):
            for rect in by_class(group, "background"):
                x, y = map(float, re.fullmatch(r"translate\(([^,]+), ([^)]+)\)", group.get("transform")).groups())
                offset = float(by_class(group, "label")[0].get("transform").rpartition(", ")[2][:-1])
                left, top = x + float(rect.get("x")), y + offset + float(rect.get("y"))
                labels.append((left, top, left + float(rect.get("width")), top + float(rect.get("height"))))
        self.assertEqual(len(labels), 13)
        for path in paths:
            run = re.fullmatch(r"M([-\d.]+),.* V ([-\d.]+)(?:.* H([-\d.]+))?", path.get("d"))
            x, y = float(run[3] or run[1]), float(run[2])
            for left, top, right, bottom in labels:  # Mermaid centers its 8 px arrowhead on the end of the path.
                self.assertFalse(left < x + 4 and x - 4 < right and top < y + 4 and y - 4 < bottom,
                                 f"{path.get('data-id')}: a label background covers its arrowhead")

    @unittest.skipUnless(os.environ.get("BLUEPRINT_TOOLCHAIN"), "set BLUEPRINT_TOOLCHAIN for pinned phase renders")
    def test_pinned_unavailable_finishes_remain_neutral(self):
        schedule, finishes = schedule_finishes()
        source_text = SOURCE.read_text(encoding="utf-8")
        cases = {"M-01": {"without", "with"}, "M-02": {"without"}, "M-03": {"with"}}
        expected = {}
        for milestone, unavailable in cases.items():
            header = f"finish of {milestone}, elapsed hours:"
            labels = []
            for approach in ("without", "with"):
                row = finishes[milestone, approach]
                labels.append(f"{approach} Blitzy {estimates.chart_value(row)}")
                if approach in unavailable:
                    row.update(value="to be verified", evidence_term="unknown", low="", expected="", high="", assumption_ids="")
            original = f"ESTIMATED {header} " + "; ".join(labels)
            actual = ("ESTIMATED " if len(unavailable) == 1 else "") + header + " " + "; ".join(
                f"{approach} Blitzy {estimates.chart_value(finishes[milestone, approach])}" for approach in ("without", "with"))
            self.assertIn(original, source_text)
            source_text = source_text.replace(original, actual, 1)
            # The semicolon belongs to the first approach, so it stays neutral if that approach is unavailable.
            tint = {"M-01": "", "M-02": f"ESTIMATED {header} {labels[1]}", "M-03": f"ESTIMATED {header} {labels[0]};"}
            expected[milestone] = actual, tint[milestone]
        for width in (None, 176):
            with self.subTest(wrap_width=width), TemporaryDirectory(prefix="phase-evidence-") as temporary:
                work = Path(temporary)
                source = work / SOURCE.name
                content = with_wrap_width(source_text, width)
                source.write_text(content, encoding="utf-8")
                output = work / f"{STEM}.svg"
                render_svg(ROOT, source, output, toolchain_path(), work)
                self.assertEqual(check_chart(output, source, schedule), [])
                errors = []
                for number, line in enumerate(content.splitlines(), 1):
                    text_rules._scan(errors, f"charts/{source.name}", number, line)
                text_rules._svg(output, f"charts/{output.name}", errors)
                tree = ET.parse(output).getroot()
                estimates.check_phase_source(content, finishes, source, errors)
                estimates.check_phase_svg(tree, finishes, output, errors)
                self.assertEqual(errors, [])
                for milestone, (label, tint) in expected.items():
                    with self.subTest(milestone=milestone):
                        phase = next(node for node in by_class(tree, "phase") if label in surface_labels(node)[0])
                        self.assertEqual(styled_words(phase), tint)
                        run = next(span for span in by_class(phase, "text-inner-tspan") if span.text.strip(" ;") == "verified")
                        original = run.get("class")
                        run.set("class", original + " phase-finish")
                        errors = []
                        estimates.check_phase_svg(tree, finishes, output, errors)
                        self.assertTrue(any(f"{milestone}: estimate style must cover only" in error for error in errors), errors)
                        run.set("class", original)


if __name__ == "__main__":
    unittest.main()
