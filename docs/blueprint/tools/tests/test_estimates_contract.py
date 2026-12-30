"""Regressions for validation against the packaged schedule contract."""

import csv
import importlib.util
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from xml.etree import ElementTree

TOOLS = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("estimates", TOOLS / "checks/estimates.py")
estimates = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(estimates)


class EstimatesContractTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (self.root / "data").mkdir()
        self.basis = self.root / estimates.BASIS
        for name in (estimates.BASIS, estimates.ASSUMPTIONS, "data/5-backlog.csv", "data/5-footprint-allocation.csv"):
            shutil.copyfile(TOOLS.parent / name, self.root / name)
        with self.basis.open(encoding="utf-8", newline="") as stream:
            reader = csv.DictReader(stream)
            self.rows = list(reader)
            self.fields = reader.fieldnames

    def check(self, rows):
        with self.basis.open("w", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=self.fields, lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
        errors = []
        with patch.object(estimates.subprocess, "run", side_effect=AssertionError("data check must not run Git")):
            estimates.check_data(self.root, errors)
        return errors

    def test_accepts_canonical_schedule_without_subprocesses(self):
        self.assertEqual(self.check(self.rows), [])

    def test_reports_frozen_field_drift(self):
        cases = (
            ("SB-001", "unit", "hours", "unit must be 'person-hours per affected file'"),
            ("SB-047", "domain", "Identity integration", "domain must be 'Server platform'"),
            ("SB-047", "milestone_id", "M-02", "milestone_id must be 'M-01'"),
            ("SB-011", "value", "7", "fixed row value must be '6'"),
            ("SB-011", "evidence_term", "inferred", "fixed row evidence_term must be 'proposed'"),
            ("SB-193", "source", "data/5-schedule-assumptions.csv;data/5-backlog.csv:WI-155",
             "governance source must name 'data/5-backlog.csv:WI-154;data/5-footprint-allocation.csv'"),
            *(("SB-011", field, value, f"fixed row {field} must be ''") for field, value in (
                ("low", "6"), ("expected", "6"), ("high", "6"), ("assumption_ids", "SA-01"),
            )),
        )
        for sid, field, changed, expected in cases:
            with self.subTest(sid=sid, field=field):
                idx = next(i for i, row in enumerate(self.rows) if row["basis_id"] == sid)
                rows = self.rows.copy()
                rows[idx] = rows[idx] | {field: changed}
                found = changed.removeprefix(f"{estimates.ASSUMPTIONS};") if field == "source" else changed
                self.assertIn(f"{estimates.BASIS}:{idx + 2}: {sid}: {expected}, found {found!r}", self.check(rows))

    def test_reports_swap_at_both_positions(self):
        first, second, *rest = self.rows
        errors = self.check([second, first, *rest])
        self.assertIn(f"{estimates.BASIS}:2: SB-002: basis_id must be 'SB-001', found 'SB-002'", errors)
        self.assertIn(f"{estimates.BASIS}:3: SB-001: basis_id must be 'SB-002', found 'SB-001'", errors)

    def test_reports_deleted_row_even_at_end_of_file(self):
        for idx in (10, len(self.rows) - 1):
            with self.subTest(row=idx):
                sid = self.rows[idx]["basis_id"]
                errors = self.check(self.rows[:idx] + self.rows[idx + 1:])
                self.assertIn(f"{estimates.BASIS}:1: expected 191 canonical rows, found 190", errors)
                self.assertIn(f"{estimates.BASIS}:1: missing canonical row; expected basis_id {sid!r}, "
                              "found no row with that ID", errors)

    def test_schedule_disclosure_contract(self):
        # Exercise the published statement and benchmark opening without unrelated roadmap prose.
        source = (TOOLS.parent / estimates.DOC).read_text(encoding="utf-8")
        source = source.partition("\n## Without Blitzy roadmap (traditional GSI delivery)\n")[0]
        visible = ("The schedule estimates are based on stated assumptions; see the "
                   "planning estimate statement in Implementation sequencing for their limits.")
        heading = "## Codebase boundary and benchmark\n\n"
        opening = source.split(heading, 1)[1].splitlines()[0]
        cases = (
            ("canonical", opening, None),
            ("bare pointer", ("See the [planning estimate statement in Implementation sequencing]"
                              "(#implementation-sequencing) for how to interpret the schedule."),
             "assumption-based disclosure cross-reference"),
            ("misplaced", f"Both approaches use the same footprint.\n{opening}",
             "unexpected or repeated schedule disclosure cross-reference"),
            ("duplicate statement", f"{opening}\n\n{estimates.DISCLOSURE}",
             "expected exactly one canonical schedule disclosure, found 2"),
            ("benchmark claim", f"{opening}\n\nThe figures are based on benchmarks.",
             "altered, repeated or contradictory schedule disclosure"),
            ("delivery promise", f"{opening}\n\nThe schedule is guaranteed.",
             "altered, repeated or contradictory schedule disclosure"),
        )
        for case, replacement, diagnostic in cases:
            with self.subTest(case=case):
                text = source.replace(f"{heading}{opening}\n", f"{heading}{replacement}\n", 1)
                (self.root / estimates.DOC).write_text(text, encoding="utf-8")
                errors = []
                _, _, reference = estimates.check_prose(self.root, errors)
                if diagnostic is None:
                    self.assertEqual(errors, [])
                    self.assertEqual(reference, visible)
                else:
                    self.assertTrue(any(diagnostic in error for error in errors), errors)

    def test_pdf_value_joined_to_the_preceding_cell_is_recognized(self):
        source = [(1, "| M-03* | ESTIMATED 36.12 (19.14 to 62.22) person-hours | to be verified (Unavailable input.) |"),
                  (2, "| M-05* | ESTIMATED 72.24 (38.28 to 124.44) person-hours | to be verified (Unavailable input.) |")]
        shown = ("M-03* ESTIMATED 36.12 (19.14 to 62.22) person-hoursto be verified (Unavailable input.)\n"
                 "M-05* ESTIMATED 72.24 (38.28 to 124.44) person-hoursto be verified (Unavailable input.)\n")
        for text, accepted in ((shown, True), (shown.replace("hoursto be verified", "hours 27.02", 1), False)):
            with self.subTest(accepted=accepted):
                errors = []
                estimates.check_pdf_section(text, 0, len(text), "Smaller phases", source, errors)
                self.assertEqual(not errors, accepted, errors)

    def test_effort_source_requires_explanations_and_tooltip_fields(self):
        source = (TOOLS.parent / "charts/5-person-hours.vl.json").read_text(encoding="utf-8")
        for missing, diagnostic in (
            *((note, "subtitle must explain") for note in estimates.EFFORT_SUBTITLE_NOTES),
            ("Expected", "tooltip must show Expected"), ("Unit", "tooltip must show Expected"),
        ):
            with self.subTest(missing=missing):
                spec = json.loads(source)
                if missing in estimates.EFFORT_SUBTITLE_NOTES:
                    spec["title"]["subtitle"] = [line for line in spec["title"]["subtitle"] if missing not in line]
                else:
                    layer = next(layer for layer, encoding in estimates.vega_layers(spec) if "tooltip" in encoding)
                    layer["encoding"]["tooltip"] = [field for field in layer["encoding"]["tooltip"]
                                                     if field["title"] != missing]
                with self.assertRaisesRegex(ValueError, diagnostic):
                    estimates.check_vega_source(spec, ordinal=False, effort=True)

    def test_comparison_rejects_regressions_in_its_rendered_contract(self):
        for name, effort in (("5-person-hours", True), ("5-milestone-finish", False)):
            chart = TOOLS.parent / "charts" / name
            style = estimates.check_vega_source(json.loads(chart.with_suffix(".vl.json").read_text(encoding="utf-8")),
                                                ordinal=False, effort=effort)
            finishes = {(row["milestone_id"], row["approach"]): row for row in self.rows
                        if row["item"] == estimates.FINISH_ITEM}
            effort_rows = [row for row in self.rows if row["item"] in estimates.EFFORT_PANELS.values()]
            svg = chart.with_suffix(".svg")
            for variant, diagnostic in (
                ("canonical", None), ("wide", "fit 375px"), ("fake axis", "must not expose a layout axis"),
                ("unhidden bar", "decorative bar layer"), ("dashed assisted bar", "approach encoding"),
                ("incorrect range", "range end does not plot"), ("phantom key", "accessible legend"),
            ):
                with self.subTest(chart=name, variant=variant):
                    tree = ElementTree.parse(svg).getroot()
                    lines = [group for group in estimates.svg_elements(tree, "role-mark")
                             if "mark-rule" in group.get("class", "").split()]
                    if variant == "wide":
                        tree.set("width", "376")
                    elif variant == "fake axis":
                        ElementTree.SubElement(tree, estimates.SVG + "g", {"class": "role-axis"})
                    elif variant == "unhidden bar":
                        lines[1].attrib.pop("aria-hidden")
                    elif variant == "dashed assisted bar":
                        lines[1][1].set("stroke-dasharray", "1,1")
                    elif variant == "incorrect range":
                        lines[0][0].set("x2", str(float(lines[0][0].get("x2")) + 1))
                    elif variant == "phantom key":
                        legend, = estimates.svg_elements(tree, "role-legend")
                        legend.set("aria-label", legend.get("aria-label") + ", other evidence")
                    errors = []
                    estimates.check_vega_svg(tree, finishes, effort_rows, style, False, effort, svg.name, errors)
                    if diagnostic:
                        self.assertIn(diagnostic, "\n".join(errors))
                    else:
                        self.assertEqual(errors, [])
