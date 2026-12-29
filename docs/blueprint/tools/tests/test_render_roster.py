"""Regression checks for the fixed blueprint render roster and PDF dependencies."""

import os
import re
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from _render_roster import artifact_failures, chart_dependencies, inventory

BLUEPRINT = Path(__file__).resolve().parents[2]
DOCUMENTS = {
    "2-business-rules-and-security",
    "3-target-design",
    "4-requirements-and-acceptance",
    "5-implementation-plan",
}
SOURCES = {
    "2-assets-by-class": "2-assets-by-class.vl.json",
    "2-crypto-context": "2-crypto-context.mmd",
    "2-prod-risk-by-domain": "2-prod-risk-by-domain.vl.json",
    "3-agility-scores": "3-agility-scores.vl.json",
    "3-certificate-signing-chain": "3-certificate-signing-chain.mmd",
    "3-dataflow-credentials-keys": "3-dataflow-credentials-keys.mmd",
    "3-dataflow-tokens-assertions": "3-dataflow-tokens-assertions.mmd",
    "3-dataflow-transport": "3-dataflow-transport.mmd",
    "3-target-architecture": "3-target-architecture.mmd",
    "5-milestone-finish": "5-milestone-finish.vl.json",
    "5-milestone-sequence": "5-milestone-sequence.vl.json",
    "5-person-hours": "5-person-hours.vl.json",
    "5-phase-sequence": "5-phase-sequence.mmd",
}
FIGURE = re.compile(r"!\[[^\]\n]*\]\(charts/([a-z0-9-]+)\.svg\)(?:\{[^}\n]*\})?")


class RenderRosterTest(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory(prefix="render-roster-test-")
        self.addCleanup(temporary.cleanup)
        self.work = Path(temporary.name)

    def package(self, name):
        root = self.work / name
        (root / "charts").mkdir(parents=True)
        for stem in DOCUMENTS:
            (root / f"{stem}.md").touch()
            (root / f"{stem}.pdf").touch()
        for stem, source in SOURCES.items():
            (root / "charts" / source).touch()
            (root / "charts" / f"{stem}.svg").touch()
        return root

    def test_checkout_matches_aap_roster(self):
        charts, docs = inventory(BLUEPRINT)
        self.assertEqual(charts, {stem: BLUEPRINT / "charts" / name for stem, name in SOURCES.items()})
        self.assertEqual(docs, {stem: BLUEPRINT / f"{stem}.md" for stem in DOCUMENTS})
        self.assertEqual(artifact_failures(BLUEPRINT), [])

    def test_dependency_map_covers_every_embedded_chart(self):
        charts, docs = inventory(BLUEPRINT)
        dependencies = set()
        for document in docs.values():
            with self.subTest(document=document.name):
                text = document.read_text(encoding="utf-8")
                # All package images use inline local targets, with an optional width attribute.
                image_lines = [line for line in text.splitlines() if "![" in line or "<img" in line.lower()]
                expected = set()
                for line in image_lines:
                    match = FIGURE.fullmatch(line)
                    self.assertIsNotNone(match, line)
                    expected.add(match.group(1))
                self.assertEqual(chart_dependencies(document), expected)
                dependencies.update(expected)
        self.assertEqual(dependencies, charts.keys())

    def test_dependencies_do_not_require_delivered_svgs(self):
        root = self.package("no-delivered-svg")
        for svg in (root / "charts").glob("*.svg"):
            svg.unlink()
        charts, docs = inventory(root)
        dependencies = chart_dependencies(docs["5-implementation-plan"])
        self.assertEqual({charts[stem].name for stem in dependencies}, {
            "5-milestone-finish.vl.json", "5-milestone-sequence.vl.json",
            "5-person-hours.vl.json", "5-phase-sequence.mmd",
        })

    def test_dependencies_refuse_an_unknown_document(self):
        for name in ("2-unlisted.md", "5-implementation-plan.pdf"):
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, "not a blueprint Markdown document"):
                chart_dependencies(self.work / name)

    def test_source_artifact_pairs_missing_from_both_trees(self):
        pairs = (
            ("4-requirements-and-acceptance.md", "4-requirements-and-acceptance.pdf"),
            ("charts/5-phase-sequence.mmd", "charts/5-phase-sequence.svg"),
        )
        for index, (source, artifact) in enumerate(pairs):
            with self.subTest(source=source):
                delivered = self.package(f"delivered-{index}")
                fresh = self.package(f"fresh-{index}")
                (delivered / source).unlink()
                for root in (delivered, fresh):
                    (root / artifact).unlink()
                    self.assertEqual(artifact_failures(root), [f"{artifact}: missing expected file"])
                with self.assertRaisesRegex(ValueError, re.escape(f"{source}: missing expected file")):
                    inventory(delivered)

    def test_wrong_chart_source_extension_is_not_a_substitute(self):
        root = self.package("wrong-extension")
        correct = root / "charts/5-phase-sequence.mmd"
        alternate = correct.with_suffix(".vl.json")
        correct.rename(alternate)
        with self.assertRaises(ValueError) as raised:
            inventory(root)
        self.assertEqual(str(raised.exception).splitlines(), [
            "charts/5-phase-sequence.mmd: missing expected file",
            "charts/5-phase-sequence.vl.json: unexpected file",
        ])

    def test_two_sources_with_same_output_stem_are_rejected(self):
        root = self.package("duplicate")
        (root / "charts/5-phase-sequence.vl.json").touch()
        with self.assertRaisesRegex(ValueError, "charts/5-phase-sequence: duplicate output stem"):
            inventory(root)

    def test_extra_candidates_are_rejected(self):
        sources = ("extra.md", "charts/extra.mmd")
        artifacts = ("extra.pdf", "charts/extra.svg")
        for index, relative in enumerate(sources + artifacts):
            with self.subTest(path=relative):
                root = self.package(f"extra-{index}")
                (root / relative).touch()
                expected = f"{relative}: unexpected file"
                if relative in sources:
                    with self.assertRaisesRegex(ValueError, re.escape(expected)):
                        inventory(root)
                else:
                    self.assertEqual(artifact_failures(root), [expected])

    def test_required_files_must_be_regular_without_following_links(self):
        target = self.work / "regular-file-outside-package"
        target.touch()
        sources = ("3-target-design.md", "charts/3-target-architecture.mmd")
        artifacts = ("3-target-design.pdf", "charts/3-target-architecture.svg")
        for index, relative in enumerate(sources + artifacts):
            for kind in ("symlink", "directory", "fifo"):
                with self.subTest(path=relative, kind=kind):
                    root = self.package(f"invalid-{index}-{kind}")
                    path = root / relative
                    path.unlink()
                    if kind == "symlink":
                        path.symlink_to(target)
                    elif kind == "directory":
                        path.mkdir()
                    else:
                        os.mkfifo(path)
                    expected = f"{relative}: expected a regular file, not a symlink or special file"
                    if relative in sources:
                        with self.assertRaisesRegex(ValueError, re.escape(expected)):
                            inventory(root)
                    else:
                        self.assertEqual(artifact_failures(root), [expected])

    def test_symlinked_directories_are_not_followed(self):
        for name in ("root", "charts"):
            with self.subTest(directory=name):
                root = self.package(f"package-{name}")
                directory = root if name == "root" else root / "charts"
                target = self.work / f"actual-{name}"
                directory.rename(target)
                directory.symlink_to(target, target_is_directory=True)
                with self.assertRaisesRegex(ValueError, "cannot open (blueprint )?directory without following"):
                    inventory(root)
                failures = artifact_failures(root)
                self.assertEqual(len(failures), 1)
                self.assertIn("without following symlinks", failures[0])
