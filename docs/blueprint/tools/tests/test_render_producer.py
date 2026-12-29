"""Focused regressions for the blueprint producers' staging and resource policies."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch
from xml.etree import ElementTree

from _render_native import verify_node
from _render_pdf import ChartResources, portable_links, validate_html
from _render_pdf import RenderError as PdfError
from render import RenderError, mermaid_config, stage_file


class RenderProducerTest(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory(prefix="render-producer-test-")
        self.addCleanup(temporary.cleanup)
        self.work = Path(temporary.name)

    def test_stage_rejects_symlinks_and_special_files(self):
        regular = self.work / "chart.mmd"
        regular.write_text("flowchart LR\nA --> B\n", encoding="utf-8")
        leaf = self.work / "linked.mmd"
        leaf.symlink_to(regular)
        ancestor = self.work / "linked-directory"
        ancestor.symlink_to(self.work, target_is_directory=True)
        destination = self.work / "staged.mmd"
        for source in (leaf, ancestor / regular.name, self.work):
            with self.subTest(source=source.name):
                with self.assertRaises((OSError, RenderError)):
                    stage_file(source, destination)
                self.assertFalse(destination.exists())
        stage_file(regular, destination)
        self.assertEqual(regular.read_bytes(), destination.read_bytes())
        self.assertEqual(destination.stat().st_mode & 0o777, 0o644)

    def test_node_preflight_enforces_the_mermaid_engine_range(self):
        for version, supported in ((None, False), ("v18.18.0", False), ("v18.19.0", True),
                                   ("v19.9.0", False), ("v20.0.0", True), ("v22.24.0", True)):
            with (self.subTest(version=version),
                  patch("_render_native.os.access", return_value=version is not None),
                  patch("_render_native.subprocess.check_output", return_value=version)):
                if supported:
                    verify_node()
                else:
                    with self.assertRaisesRegex(ValueError, r"/usr/bin/node.*18\.19.*20\.x"):
                        verify_node()

    def test_mermaid_configuration_protects_stable_per_chart_ids(self):
        first = mermaid_config("2-crypto-context")
        self.assertEqual(first, mermaid_config("2-crypto-context"))
        self.assertNotEqual(first["deterministicIDSeed"], mermaid_config("5-phase-sequence")["deterministicIDSeed"])
        self.assertTrue(first["deterministicIds"])
        self.assertTrue({"securityLevel", "deterministicIds", "deterministicIDSeed"} <= set(first["secure"]))
        self.assertFalse(first["htmlLabels"])
        self.assertFalse(first["flowchart"]["htmlLabels"])

    def test_pdf_fetch_uses_exact_staged_svg_only(self):
        charts = self.work / "charts"
        charts.mkdir()
        allowed = charts / "2-crypto-context.svg"
        allowed.write_bytes(b'<svg xmlns="http://www.w3.org/2000/svg"/>')
        resources = ChartResources(self.work, [allowed.name])
        self.assertEqual(resources.fetch(allowed.as_uri())["string"], allowed.read_bytes())
        resources.check()
        for url in ("https://example.invalid/chart.svg", allowed.as_uri() + "?v=1",
                    (charts / "3-agility-scores.svg").as_uri()):
            with self.subTest(url=url):
                with self.assertRaisesRegex(PdfError, "not an authorized staged SVG"):
                    resources.fetch(url)
        with self.assertRaisesRegex(PdfError, "not an authorized staged SVG"):
            resources.check()

        replacement = charts / "replacement.svg"
        allowed.rename(replacement)
        allowed.symlink_to(replacement)
        with self.assertRaises(OSError):
            resources.fetch(allowed.as_uri())

    def test_pdf_structure_preserves_table_breaks_and_portable_link_kinds(self):
        html = SimpleNamespace(etree_element=ElementTree.fromstring("""
          <html><head><style>body { color: black; }</style></head><body>
          <table><tbody><tr><td>first<br/>second</td></tr></tbody></table>
          <img src="charts/2-crypto-context.svg" style="width:90.0%" />
          <a href="3-target-design.md#interface">sibling section</a>
          <a href="./3-target-design.md">sibling document</a>
          <a href="data/2-cbom.csv">relative data</a>
          <a href="https://example.invalid/">external citation</a>
          </body></html>
        """))
        validate_html(html, "body { color: black; }", {"charts/2-crypto-context.svg"})
        targets = portable_links(html, {"3-target-design.md"})
        self.assertEqual(list(targets.values()), ["3-target-design.pdf#nameddest=interface",
                                                  "./3-target-design.pdf", "data/2-cbom.csv"])
        self.assertEqual(list(html.etree_element.iter("a"))[-1].get("href"), "https://example.invalid/")

    def test_pdf_markup_rejects_unapproved_constructs(self):
        stylesheet = "body { color: black; }"
        for content, failure in (
            ('<a href="notes.txt" rel="attachment">citation</a>', "unexpected PDF markup"),
            ('<link rel="stylesheet" href="other.css" />', "unexpected PDF markup"),
            ('<img src="figures/cover.eps" />', "not an authorized staged SVG"),
            ('<div style="width: 20px;">text</div>', "unexpected inline CSS"),
            ('<style>body {color: red;}</style>', "unapproved stylesheet"),
        ):
            with self.subTest(content=content):
                html = SimpleNamespace(etree_element=ElementTree.fromstring(
                    f"<html><head><style>{stylesheet}</style></head><body>{content}</body></html>"
                ))
                with self.assertRaisesRegex(PdfError, failure):
                    validate_html(html, stylesheet, set())


if __name__ == "__main__":
    unittest.main()
