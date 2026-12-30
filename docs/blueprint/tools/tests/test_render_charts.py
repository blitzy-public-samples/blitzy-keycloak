"""Exercise chart evidence using the delivered package and private SVG mutations."""

import csv
import json
import os
import re
import shutil
import unittest
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.etree import ElementTree as ET

from checks import estimates
from checks._render_charts import check_chart, comparison_slot, coordinate
from estimate_schedule import main as regenerate_estimates
from render import RenderError, check_svg_bounds, render_svg, toolchain_path
from test_phase_sequence import check_standalone_viewports

BLUEPRINT = Path(__file__).resolve().parents[2]
CHARTS = BLUEPRINT / "charts"
BASIS = BLUEPRINT / "data/5-schedule-basis.csv"
SVG = "{http://www.w3.org/2000/svg}"
TEXT = SVG + "text"
UNRESOLVED = "to be verified"
OMISSIONS = {
    "2-assets-by-class": ("marks", "asset bar"),
    "2-crypto-context": ("node", "Mermaid node label"),
    "2-prod-risk-by-domain": ("child_layer_1_marks", "visible count"),
    "3-agility-scores": ("concat_2_marks", "agility point"),
    "3-certificate-signing-chain": ("flowchart-link", "Mermaid link"),
    "3-dataflow-credentials-keys": ("node", "Mermaid node label"),
    "3-dataflow-tokens-assertions": ("edgeLabel", "Mermaid link"),
    "3-dataflow-transport": ("cluster-label", "Mermaid subgraph label"),
    "3-target-architecture": ("flowchart-link", "Mermaid link"),
    "5-milestone-finish": ("comparison_bars_marks", "comparison bar"),
    "5-milestone-sequence": ("layer_1_layer_0_marks", "milestone diamond"),
    "5-person-hours": ("comparison_values_marks", "visible comparison value"),
    "5-phase-sequence": ("phase", "visible phase finish"),
}


def source_for(stem):
    diagram = CHARTS / f"{stem}.mmd"
    return diagram if diagram.is_file() else CHARTS / f"{stem}.vl.json"


def schedule_with_unresolved(basis):
    with BASIS.open(newline="", encoding="utf-8") as stream:
        rows = list(csv.DictReader(stream))
    for row in rows:
        if row["basis_id"] == basis:
            row.update(value=UNRESOLVED, low="", expected="", high="", evidence_term="unknown", assumption_ids="")
    return rows


def visible_text(node):
    return " ".join(" ".join(node.itertext()).split())


def replace_text(node, value):
    del node[:]
    node.text = value


class ChartEvidenceTest(unittest.TestCase):
    def setUp(self):
        self.work = Path(self.enterContext(TemporaryDirectory(prefix="chart-evidence-")))

    def check_tree(self, svg, source, rows):
        output = self.work / f"{source.name.split('.')[0]}.svg"
        svg.write(output, encoding="utf-8")
        return check_chart(output, source, rows)

    def stage_source(self, stem, rows):
        source = self.work / "charts" / source_for(stem).name
        source.parent.mkdir(exist_ok=True)
        shutil.copyfile(source_for(stem), source)
        basis = self.work / "data" / BASIS.name
        basis.parent.mkdir(exist_ok=True)
        with basis.open("w", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, rows[0])
            writer.writeheader()
            writer.writerows(rows)
        return source

    def test_all_delivered_figures_have_complete_evidence(self):
        rows = schedule_with_unresolved(None)
        self.assertEqual(set(OMISSIONS), {path.stem for path in CHARTS.glob("*.svg")})
        for stem in OMISSIONS:
            with self.subTest(chart=stem):
                self.assertEqual(check_chart(CHARTS / f"{stem}.svg", source_for(stem), rows), [])

    def test_single_missing_mark_or_label_is_rejected(self):
        rows = schedule_with_unresolved(None)
        for stem, (selector, diagnostic) in OMISSIONS.items():
            with self.subTest(chart=stem):
                svg = ET.parse(CHARTS / f"{stem}.svg")
                nodes = {n: parent for parent in svg.iter() for n in parent}
                target = next(n for n in nodes if selector in n.get("class", "").split()
                              and (selector != "edgeLabel" or visible_text(n)))
                if "role-mark" in target.get("class", "").split():
                    target.remove(target[0])
                else:
                    nodes[target].remove(target)
                self.assertIn(diagnostic, "\n".join(self.check_tree(svg, source_for(stem), rows)))

    def test_unpainted_required_mark_or_label_is_rejected(self):
        rows = schedule_with_unresolved(None)
        cases = (
            ("no paint", "mark", {"fill": "none", "stroke": "none"}),
            ("inline style overrides attributes", "mark", {"style": "fill: none; stroke: none"}),
            ("important inline declaration", "mark", {"style": "fill: none !important; fill: red"}),
            ("group opacity", "mark group", {"opacity": "0.000"}),
            ("inherited fill opacity", "mark group", {"fill-opacity": "0%"}),
            ("separate channel opacities", "mark", {"stroke": "red", "fill-opacity": "0", "stroke-opacity": "0.0"}),
            ("zero stroke width", "mark", {"fill": "none", "stroke": "red", "stroke-width": "0px"}),
            ("transparent keyword", "mark", {"fill": "transparent"}),
            ("transparent short hex", "mark", {"fill": "#1230"}),
            ("transparent long hex", "mark", {"fill": "#12345600"}),
            ("transparent legacy color", "mark", {"fill": "rgba(18, 52, 86, 0.00)"}),
            ("transparent functional color", "mark", {"fill": "hsl(220 50% 50% / 0%)"}),
            ("transparent current color", "mark", {"fill": "currentColor", "color": "transparent"}),
            ("stylesheet override", "mark", {"stylesheet": ".role-mark path { fill: none; stroke: none; }"}),
            ("ancestor display", "mark ancestor", {"style": "display: none"}),
            ("inherited visibility", "mark ancestor", {"visibility": "hidden"}),
            ("transparent axis label", "label", {"style": "fill-opacity: 0; stroke-opacity: 0"}),
            ("transparent Mermaid link stroke", "edge", {"style": "stroke: transparent"}),
            ("unpainted Mermaid text run", "tspan", {"style": "fill: none !important; stroke: none"}),
        )
        for variant, target, attributes in cases:
            with self.subTest(variant=variant):
                stem = "3-certificate-signing-chain" if target in {"edge", "tspan"} else "2-assets-by-class"
                svg = ET.parse(CHARTS / f"{stem}.svg")
                root = svg.getroot()
                if target == "label":
                    node = next(n for n in root.iter(TEXT) if visible_text(n) == "Q-SAFE")
                    diagnostic = "missing visible class label 'Q-SAFE'"
                elif target == "edge":
                    node = next(n for n in root.iter(SVG + "path") if "flowchart-link" in n.get("class", "").split())
                    diagnostic = "visible Mermaid link"
                elif target == "tspan":
                    group = next(n for n in root.iter() if "node" in n.get("class", "").split())
                    node = next(n for n in group.iter(SVG + "tspan") if n.text and n.text.strip())
                    diagnostic = "visible Mermaid node label"
                else:
                    group = next(n for n in root.iter() if {"role-mark", "marks"} <= set(n.get("class", "").split()))
                    node = {"mark": group[0], "mark group": group,
                            "mark ancestor": next(n for n in root.iter() if group in n)}[target]
                    diagnostic = "asset bar"
                if "stylesheet" in attributes:
                    ET.SubElement(root, SVG + "style").text = attributes["stylesheet"]
                else:
                    node.attrib.update(attributes)
                errors = self.check_tree(svg, source_for(stem), rows)
                self.assertTrue(any(diagnostic in error and (target == "label" or "expected 1, found 0" in error)
                                    for error in errors), errors)

    def test_schedule_svg_roots_name_the_chart_without_hiding_data_marks(self):
        cases = (
            ("5-milestone-finish", "comparison_values_marks"),
            ("5-milestone-sequence", "layer_1_layer_3_marks"),
            ("5-person-hours", "comparison_values_marks"),
        )
        toolchain = toolchain_path() if os.environ.get("BLUEPRINT_TOOLCHAIN") else None
        for stem, mark_class in cases:
            with self.subTest(chart=stem):
                source = source_for(stem)
                spec = json.loads(source.read_text(encoding="utf-8"))
                expected = (("title", "aria-labelledby", spec["title"]["text"]),
                            ("desc", "aria-describedby", spec.get("description")))
                outputs = [CHARTS / f"{stem}.svg"]
                if toolchain:
                    fresh = self.work / outputs[0].name
                    render_svg(BLUEPRINT, source, fresh, toolchain, self.work)
                    outputs.append(fresh)
                for output in outputs:
                    with self.subTest(output=output):
                        root = ET.parse(output).getroot()
                        self.assertEqual(root.get("role"), "graphics-document document")
                        self.assertNotEqual(root.get("aria-hidden"), "true")
                        for tag, attribute, text in expected:
                            ref = f"chart-{tag}-{stem}"
                            self.assertEqual(root.get(attribute), ref)
                            node, = root.findall(SVG + tag)
                            self.assertEqual(node.get("id"), ref)
                            self.assertEqual(sum(e.get("id") == ref for e in root.iter()), 1)
                            self.assertTrue(text and text.strip())
                            self.assertEqual(node.text, text)
                        marks = [mark for group in root.iter() if mark_class in group.get("class", "").split()
                                 for mark in group]
                        self.assertTrue(marks)
                        for mark in marks:
                            self.assertEqual(mark.get("role"), "graphics-symbol")
                            self.assertTrue(mark.get("aria-label"))
                            self.assertNotEqual(mark.get("aria-hidden"), "true")

    @unittest.skipUnless(os.environ.get("BLUEPRINT_TOOLCHAIN"), "set BLUEPRINT_TOOLCHAIN for the pinned browser")
    def test_chart_figures_open_at_native_scale_on_a_phone(self):
        for stem in ("5-milestone-finish", "5-milestone-sequence", "5-person-hours"):
            with self.subTest(stem=stem), TemporaryDirectory(prefix="chart-viewports-") as temporary:
                check_standalone_viewports(toolchain_path(), Path(temporary), CHARTS / f"{stem}.svg")

    def test_comparison_columns_follow_the_visible_key(self):
        shown, swapped = "Without Blitzy", "With Blitzy"
        for stem in ("5-milestone-finish", "5-person-hours"):
            with self.subTest(chart=stem, change="key"):
                svg = ET.parse(CHARTS / f"{stem}.svg")
                runs = [node for group in svg.iter() if "comparison_headings_marks" in group.get("class", "").split()
                        for node in group if node.text in (shown, swapped)]
                self.assertTrue(runs)
                for node in runs:
                    node.text = swapped if node.text == shown else shown
                errors = "\n".join(self.check_tree(svg, source_for(stem), schedule_with_unresolved(None)))
                self.assertRegex(errors, "does not match its approach column|missing visible column key")
            with self.subTest(chart=stem, change="stray value"):
                svg = ET.parse(CHARTS / f"{stem}.svg")
                node = next(n for n in svg.iter(TEXT) if n.get("aria-label", "").startswith("SB-"))
                basis = node.get("aria-label").partition(",")[0]
                node.set("transform", re.sub(r"\([-\d.]+", "(7", node.get("transform"), count=1))
                errors = "\n".join(self.check_tree(svg, source_for(stem), schedule_with_unresolved(None)))
                self.assertIn(f"{basis}: comparison mark does not match its approach column", errors)

    @unittest.skipUnless(os.environ.get("BLUEPRINT_TOOLCHAIN"), "requires the pinned Vega and Chromium toolchain")
    def test_comparison_label_fit_survives_edited_assumptions_and_fallback(self):
        toolchain = toolchain_path()
        data = self.work / "data"
        data.mkdir()
        for name in (BASIS.name, "5-backlog.csv", "5-footprint-allocation.csv", "5-schedule-assumptions.csv"):
            shutil.copyfile(BLUEPRINT / "data" / name, data / name)
        assumptions = data / "5-schedule-assumptions.csv"
        with assumptions.open(newline="", encoding="utf-8") as stream:
            rows = list(csv.DictReader(stream))
        highs = {"SA-01": "90.51", "SA-02": "1000000000"}
        for row in rows:
            if row["assumption_id"] in highs:
                row["high"] = highs[row["assumption_id"]]
        with assumptions.open("w", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, rows[0])
            writer.writeheader()
            writer.writerows(rows)
        self.assertEqual(regenerate_estimates(["--root", str(self.work)]), 0)
        with (data / BASIS.name).open(newline="", encoding="utf-8") as stream:
            rows = {row["basis_id"]: row for row in csv.DictReader(stream)}
        self.assertEqual(rows["SB-104"]["high"], "10227.63")

        for stem, basis in (("5-person-hours", "SB-104"), ("5-milestone-finish", "SB-068")):
            with self.subTest(chart=stem):
                work = self.work / stem
                work.mkdir()
                source = self.work / "charts" / source_for(stem).name
                source.parent.mkdir(exist_ok=True)
                shutil.copyfile(source_for(stem), source)
                output = work / f"{stem}.svg"
                render_svg(self.work, source, output, toolchain, work)
                check_svg_bounds(toolchain, work, [output])
                self.assertEqual(check_chart(output, source, list(rows.values())), [])
                row = rows[basis]
                expected = f'{row["expected"]} ({row["low"]} to {row["high"]})'
                self.assertEqual(visible_text(self.comparison_label(ET.parse(output), basis)), expected)
                self.assert_rejects_unwrapped(output, basis, "native fonts")
        self.assert_rejects_unwrapped(CHARTS / "5-person-hours.svg", "SB-104", "Liberation Sans fallback")

    @staticmethod
    def comparison_label(svg, basis):
        return next(mark for mark in svg.iter(TEXT) if mark.get("aria-label", "").startswith(f"{basis}, "))

    def assert_rejects_unwrapped(self, original, basis, profile):
        svg = ET.parse(original)
        label = self.comparison_label(svg, basis)
        self.assertGreater(len(label), 0, "the wide value must wrap")
        replace_text(label, visible_text(label))
        collision = self.work / f"collision-{original.stem}-{profile}"
        collision.mkdir()
        modified = collision / original.name
        ET.register_namespace("", SVG[1:-1])
        svg.write(modified, encoding="utf-8")
        with self.assertRaisesRegex(RenderError, rf"{profile}\): {basis}, .*crosses its label lane"):
            check_svg_bounds(toolchain_path(), collision, [modified])

    def test_ordinal_source_requires_a_keyed_finish_description(self):
        source = source_for("5-milestone-sequence").read_text(encoding="utf-8")
        for variant, diagnostic in (
            ("missing channel", "accessible name"),
            ("hidden mark", "accessible name"),
            ("constant estimate", "finish_description: must project the keyed basis"),
        ):
            with self.subTest(variant=variant):
                spec = json.loads(source)
                layer = next(layer for layer, encoding in estimates.vega_layers(spec)
                             if encoding.get("text", {}).get("field") == "finish_label")
                if variant == "missing channel":
                    layer["encoding"].pop("description")
                elif variant == "hidden mark":
                    layer["mark"]["aria"] = False
                else:
                    projection = next(step for step in spec["transform"] if step.get("as") == "finish_description")
                    projection["calculate"] = "'planning estimate'"
                with self.assertRaisesRegex(ValueError, diagnostic):
                    estimates.check_vega_source(spec, ordinal=True, effort=False)

    @unittest.skipUnless(os.environ.get("BLUEPRINT_TOOLCHAIN"), "requires the pinned Vega toolchain")
    def test_ordinal_finishes_announce_their_own_evidence(self):
        stem = "5-milestone-sequence"
        rows = schedule_with_unresolved("SB-051")
        fixture = {row["basis_id"]: row for row in rows}
        fixture["SB-048"].update(value="75.48", low="", expected="", high="", evidence_term="measured", assumption_ids="")
        fixture["SB-054"].update(value="100.64", expected="100.64", low="56.21", high="184", evidence_term="ESTIMATED")
        source = self.stage_source(stem, rows)
        output = self.work / f"{stem}.svg"
        render_svg(self.work, source, output, toolchain_path(), self.work)
        svg = ET.parse(output)
        root = svg.getroot()
        group, = estimates.svg_elements(root, "layer_1_layer_3_marks")
        marks = {node.get("aria-label", "").partition(",")[0]: node for node in group}
        expected = {
            "M-01": ("measured, 75.48 elapsed hours", "Finish 75.48", "#334155"),
            "M-02": ("unknown, to be verified", "to be verified", "#334155"),
            "M-03": ("ESTIMATED (planning estimate), 100.64 (56.21 to 184) elapsed hours",
                     "ESTIMATED finish 100.64 (56.21 to 184)", "#5b2182"),
        }
        for milestone, (detail, label, fill) in expected.items():
            with self.subTest(milestone=milestone):
                node = marks[milestone]
                self.assertEqual(node.get("aria-label"), f"{milestone}, finish with Blitzy: {detail}")
                self.assertEqual(visible_text(node), label)
                self.assertEqual(node.get("fill"), fill)
        self.assertEqual([visible_text(node) for node in estimates.svg_elements(root, "role-legend-label")],
                         ["planning estimate"])
        self.assertEqual(check_chart(output, source, rows), [])

        style = estimates.check_vega_source(json.loads(source.read_text(encoding="utf-8")), ordinal=True, effort=False)
        finishes = {(row["milestone_id"], row["approach"]): row for row in rows if row["item"] == estimates.FINISH_ITEM}

        def estimate_errors(tree):
            errors = []
            estimates.check_vega_svg(tree.getroot(), finishes, [], style, True, False, output.name, errors)
            return "\n".join(errors)

        self.assertEqual(estimate_errors(svg), "")
        name = marks["M-01"].get("aria-label")
        for variant, attribute, changed, diagnostic, bad_position in (
            ("legend field", "aria-label", f"estimate_key: planning estimate; {name}", "accessible finish name", False),
            ("wrong status", "aria-label", name.replace("measured", "ESTIMATED (planning estimate)"),
             "accessible finish name", False),
            ("wrong amount", "aria-label", name.replace("75.48", "75.49"), "accessible finish name", False),
            ("wrong milestone", "aria-label", name.replace("M-01", "M-02"), "accessible finish name", True),
            ("moved mark", "transform", marks["M-02"].get("transform"), "accessible finish name", True),
            ("wrong color", "fill", "#5b2182", "does not use its evidence status style", False),
            ("wrong visible label", None, "Finish 75.49", "expected visible finish", False),
        ):
            with self.subTest(variant=variant):
                modified = deepcopy(svg)
                first = next(node for node in modified.iter(TEXT) if node.get("aria-label") == name)
                if attribute is None:
                    first.text = changed
                else:
                    first.set(attribute, changed)
                self.assertIn(diagnostic, estimate_errors(modified))
                if bad_position:
                    self.assertIn("wrong sequence step", "\n".join(self.check_tree(modified, source, rows)))

    def test_unresolved_vega_labels_cannot_move_between_keys(self):
        cases = (
            ("5-milestone-sequence", "SB-048", "M-01, finish with Blitzy:",
             "M-02, finish with Blitzy:", "visible sequence finish", "M-01"),
            ("5-milestone-finish", "SB-047", "SB-047, ", "SB-048, ", "visible comparison value", "Without Blitzy"),
            ("5-person-hours", "SB-098", "SB-098, ", "SB-101, ", "visible comparison value", "Cluster operations"),
        )
        for stem, basis, wanted, other, diagnostic, key in cases:
            with self.subTest(chart=stem):
                rows = schedule_with_unresolved(basis)
                source = self.stage_source(stem, rows)
                svg = ET.parse(CHARTS / f"{stem}.svg")
                first, second = (next(n for n in svg.iter(TEXT) if token in n.get("aria-label", ""))
                                 for token in (wanted, other))
                original = visible_text(first)
                replace_text(first, UNRESOLVED)
                if stem == "5-milestone-sequence":
                    first.set("aria-label", f"{wanted} unknown, {UNRESOLVED}")
                    first.set("fill", "#334155")
                else:
                    def panel_group(panel, name):
                        return next(group for group in panel if f"comparison_{name}_marks" in group.get("class", "").split())

                    value_layer = next(group for group in svg.iter() if first in group)
                    panel = next(group for group in svg.iter() if value_layer in group)
                    columns = {visible_text(node): coordinate(node, 0) for node in panel_group(panel, "headings")}
                    positions = {visible_text(node): coordinate(node, 1) for node in panel_group(panel, "keys")}
                    slot = comparison_slot(first, positions, columns)
                    for kind in ("bars", "ranges"):
                        group = panel_group(panel, kind)
                        for node in list(group):
                            if comparison_slot(node, positions, columns, range_start=kind == "ranges") == slot:
                                group.remove(node)
                self.assertEqual(self.check_tree(svg, source, rows), [])
                replace_text(first, original)
                replace_text(second, UNRESOLVED)
                errors = "\n".join(self.check_tree(svg, source, rows))
                self.assertIn(diagnostic, errors)
                self.assertIn(key, errors)

    def test_vega_projection_uses_the_csv_named_by_the_source(self):
        rows = schedule_with_unresolved("SB-048")
        source = self.stage_source("5-milestone-sequence", schedule_with_unresolved(None))
        basis = self.work / "data" / BASIS.name
        basis.rename(basis.with_name("fixture-basis.csv"))
        source.write_text(source.read_text(encoding="utf-8").replace(BASIS.name, "fixture-basis.csv"), encoding="utf-8")
        # The caller's schedule has a different disposition; only the CSV named
        # by this Vega chart determines whether its M-01 finish is unresolved.
        self.assertEqual(check_chart(CHARTS / "5-milestone-sequence.svg", source, rows), [])

    def test_phase_finish_placeholder_is_bound_to_its_approach(self):
        rows = schedule_with_unresolved("SB-047")
        source = self.stage_source("5-phase-sequence", rows)
        current = next(row for row in rows if row["basis_id"] == "SB-048")
        baseline = next(row for row in schedule_with_unresolved(None) if row["basis_id"] == "SB-047")

        def finish(row):
            return f'{row["value"]} ({row["low"]} to {row["high"]})'

        original = f"without Blitzy {finish(baseline)}; with Blitzy {finish(current)}"
        correct = f"without Blitzy {UNRESOLVED}; with Blitzy {finish(current)}"
        wrong = f"without Blitzy {finish(baseline)}; with Blitzy {UNRESOLVED}"
        source.write_text(source.read_text(encoding="utf-8").replace(original, correct, 1), encoding="utf-8")
        svg = ET.parse(CHARTS / "5-phase-sequence.svg")
        node = next(n for n in svg.iter(TEXT) if "finish of M-01," in visible_text(n))
        label = visible_text(node)
        replace_text(node, label.replace(original, correct))
        self.assertEqual(self.check_tree(svg, source, rows), [])
        replace_text(node, label.replace(original, wrong))
        errors = "\n".join(self.check_tree(svg, source, rows))
        self.assertIn("visible phase finish", errors)
        self.assertIn("'M-01', 'Without Blitzy', 'to be verified'", errors)

    def test_mermaid_evidence_does_not_depend_on_svg_element_ids(self):
        source = source_for("3-dataflow-transport")
        svg = ET.parse(CHARTS / "3-dataflow-transport.svg")
        ids = {node.get("id"): "diagram-seed-" + node.get("id") for node in svg.iter() if "id" in node.attrib}

        def rename_refs(value):
            return re.sub(r"#([\w-]+)", lambda match: "#" + ids.get(match[1], match[1]), value)

        for node in svg.iter():
            if "id" in node.attrib:
                node.set("id", ids[node.get("id")])
            for name, value in node.attrib.items():
                if "#" in value:
                    node.set(name, rename_refs(value))
            if node.tag.endswith("}style"):
                node.text = rename_refs(node.text)
        self.assertEqual(self.check_tree(svg, source, []), [])

    def test_mermaid_rejects_html_labels_even_when_native_labels_remain(self):
        source = source_for("3-dataflow-transport")
        svg = ET.parse(CHARTS / "3-dataflow-transport.svg")
        ET.SubElement(svg.getroot(), "{http://www.w3.org/2000/svg}foreignObject")
        self.assertIn("contains an SVG foreignObject", "\n".join(self.check_tree(svg, source, [])))


if __name__ == "__main__":
    unittest.main()
