"""Exercise chart evidence using the delivered package and private SVG mutations."""

import csv
import re
import shutil
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.etree import ElementTree as ET

from checks._render_charts import check_chart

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
    "5-milestone-finish": ("layer_1_layer_1_marks", "comparison bar"),
    "5-milestone-sequence": ("layer_1_layer_0_marks", "milestone diamond"),
    "5-person-hours": ("effort_panel_layer_1_layer_2_marks", "visible comparison value"),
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

    def test_comparison_columns_follow_the_visible_key(self):
        cases = (
            ("5-milestone-finish", "Without Blitzy", "With Blitzy"),
            ("5-person-hours", "Without Blitzy left; With Blitzy right.", "With Blitzy left; Without Blitzy right."),
        )
        for stem, shown, swapped in cases:
            with self.subTest(chart=stem, change="key"):
                svg = ET.parse(CHARTS / f"{stem}.svg")
                runs = [node for node in svg.iter() if node.text in (shown, swapped)]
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

    def test_unresolved_vega_labels_cannot_move_between_keys(self):
        cases = (
            ("5-milestone-sequence", "SB-048", "Milestone: M-01; Finish with Blitzy:",
             "Milestone: M-02; Finish with Blitzy:", "visible sequence finish", "M-01"),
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
                if stem != "5-milestone-sequence":
                    for parent in svg.iter():
                        for node in list(parent):
                            if node.tag.endswith("}line") and node.get("aria-label", "").startswith(wanted):
                                parent.remove(node)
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
