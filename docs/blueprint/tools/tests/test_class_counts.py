"""Focused replays of the count claims in the delivered blueprint."""

import csv
import shutil
import sys
import tempfile
import unittest
from importlib import import_module
from pathlib import Path

BLUEPRINT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(BLUEPRINT / "tools"))
inventory = import_module("checks._inventory")
run = import_module("checks.class_counts").run
CBOM, DOCUMENTS = inventory.CBOM, inventory.DOCUMENTS
_, DESIGN, REQUIREMENTS, PLAN = DOCUMENTS


class PublishedClassCountsTest(unittest.TestCase):
    def setUp(self):
        scratch = self.enterContext(tempfile.TemporaryDirectory())
        self.root = Path(scratch)
        (self.root / CBOM).parent.mkdir()
        shutil.copyfile(BLUEPRINT / CBOM, self.root / CBOM)
        for document in DOCUMENTS:
            shutil.copyfile(BLUEPRINT / document, self.root / document)

    def overwrite(self, document, before, after, *replacements):
        path = self.root / document
        source = (BLUEPRINT / document).read_text(encoding="utf-8")
        for before, after in ((before, after), *replacements):
            self.assertEqual(source.count(before), 1, before)
            source = source.replace(before, after)
        path.write_text(source, encoding="utf-8")

    def assert_failure(self, document, claim, detail):
        failures = run(self.root)
        self.assertEqual(len(failures), 1, failures)
        self.assertTrue(failures[0].startswith(f"{document}:"), failures)
        self.assertIn(claim, failures[0])
        self.assertIn(detail, failures[0])

    def test_delivered_documents_match_cbom(self):
        self.assertEqual(run(self.root), [])

    def test_baseline_prose_requires_each_value_even_when_tables_are_correct(self):
        cases = (
            (DESIGN, "3,742 assets, of which", "overall asset count"),
            (DESIGN, "1,301 are PROD", "PROD asset count"),
            (REQUIREMENTS, "3,742 assets, including", "overall asset count"),
            (REQUIREMENTS, "1,301 PROD assets", "PROD asset count"),
            (REQUIREMENTS, "192 PROD assets in Q-VULN-KX", "vulnerable PROD asset count"),
            (REQUIREMENTS, "66 in Q-VULN-KX", "Q-VULN-KX PROD asset count"),
            (REQUIREMENTS, "126 in Q-VULN-SIG", "Q-VULN-SIG PROD asset count"),
            (PLAN, "192 PROD assets classified", "vulnerable PROD asset count"),
            (PLAN, "802 PROD assets whose", "UNKNOWN PROD asset count"),
        )
        for document, original, claim in cases:
            expected, context = original.split(" ", 1)
            wrong = str(int(expected.replace(",", "")) + 1)
            for replacement, detail in ((wrong, f"expected {expected.replace(',', '')}"), ("", "missing prose claim")):
                with self.subTest(document=document, claim=claim, replacement=replacement):
                    self.overwrite(document, original, f"{replacement} {context}")
                    self.assert_failure(document, claim, detail)
                    shutil.copyfile(BLUEPRINT / document, self.root / document)

    def test_alternate_scope_and_population_tables_do_not_hide_behind_canonical_tables(self):
        cases = (
            ("| Classification | Production assets | Class total |\n"
             "| --- | ---: | ---: |\n| Q-VULN-SIG | {count} | 813 |\n", "126", "Q-VULN-SIG / PROD"),
            ("| Inventory population | Asset count |\n| --- | ---: |\n"
             "| UNKNOWN PROD assets | {count} |\n", "802", "UNKNOWN / PROD"),
            ("| Inventory measure | Count |\n| --- | ---: |\n| Overall assets | {count} |\n",
             "3,742", "Total / Total"),
        )
        path = self.root / DESIGN
        source = path.read_text(encoding="utf-8")
        for table, correct, claim in cases:
            with self.subTest(claim=claim):
                path.write_text(source + "\n" + table.format(count=correct), encoding="utf-8")
                self.assertEqual(run(self.root), [])
                path.write_text(source + "\n" + table.format(count=0), encoding="utf-8")
                self.assert_failure(DESIGN, claim, f"expected {correct.replace(',', '')}")

    def test_renamed_matrix_retains_required_scope_and_class_validation(self):
        self.overwrite(DESIGN, "| CBOM class | PROD", "| Inventory classification | PROD")
        self.assertEqual(run(self.root), [])
        path = self.root / DESIGN
        source = path.read_text(encoding="utf-8")
        path.write_text(source.replace("| Q-VULN-KX | 66 |", "| Q-VULN-KX | 65 |"), encoding="utf-8")
        self.assert_failure(DESIGN, "Q-VULN-KX / PROD", "expected 66")

    def test_representative_and_proof_counts_are_bound_to_their_cbom_populations(self):
        component_row = "| PER | 2 | 0 | 8 | 8 | 34 |"
        cases = (
            (component_row, "| PER | 2 | 1 | 8 | 8 | 34 |", "PER / Q-VULN-KX / PROD", 0),
            (component_row, "| PER | 2 | 0 | 7 | 8 | 34 |", "PER / Q-VULN-SIG / PROD", 8),
            (component_row, "| PER | 2 | 0 | 8 | 7 | 34 |", "PER / Q-VULN-KX or Q-VULN-SIG / PROD", 8),
            (component_row, "| PER | 2 | 0 | 8 | 8 | 33 |", "PER / UNKNOWN / PROD", 34),
            ("| 8 (Band 2; known risk sum 96) |", "| 9 (Band 2; known risk sum 96) |",
             "FAM-03 vulnerable PROD assets in PER", 8),
            ("eight qualifying PROD assets", "nine qualifying PROD assets", "PER qualifying PROD assets", 8),
            ("its eight vulnerable PROD assets", "its nine vulnerable PROD assets",
             "FAM-03 vulnerable PROD assets in PER", 8),
        )
        for original, wrong, claim, expected in cases:
            with self.subTest(claim=claim, text=original):
                self.overwrite(PLAN, original, wrong)
                self.assert_failure(PLAN, claim, f"expected {expected}")

    def test_proof_ranking_header_alias_retains_count_validation(self):
        for count in (17, 18):
            with self.subTest(count=count):
                self.overwrite(PLAN, "| All PROD assets for ranking |", "| All PROD assets (ranking) |",
                               ("| 17 | 1 | 207 |", f"| {count} | 1 | 207 |"))
                if count == 17:
                    self.assertEqual(run(self.root), [])
                else:
                    self.assert_failure(PLAN, "FAM-03 all PROD assets in PER", "expected 17")

    def test_proof_table_rejects_missing_count_projections(self):
        separator = "| --- | --- | ---: | ---: | ---: | ---: | --- |"
        cases = (
            ("Vulnerable PROD assets", "---", "| 8 (Band 2; known risk sum 96) | 17 |", "| 17 |"),
            ("All PROD assets for ranking", "---:", "| 17 | 1 | 207 |", "| 1 | 207 |"),
        )
        for heading, marker, row, reduced_row in cases:
            with self.subTest(heading=heading):
                self.overwrite(PLAN, f"| {heading} |", "|",
                               (separator, separator.replace(f"| {marker} |", "|", 1)), (row, reduced_row))
                self.assert_failure(PLAN, "missing proof-slice count column", heading)

    def test_proof_table_rejects_ambiguous_count_projections(self):
        cases = (
            ("Vulnerable PROD assets", "Vulnerable PROD assets"),
            ("All PROD assets (ranking)", "All PROD assets for ranking"),
        )
        for duplicate, heading in cases:
            with self.subTest(heading=heading):
                self.overwrite(PLAN, "| Lowest band for ranking |", f"| {duplicate} |")
                self.assert_failure(PLAN, "ambiguous proof-slice count column", heading)

    def test_other_evidence_and_thresholds_are_not_class_counts(self):
        path = self.root / PLAN
        source = path.read_text(encoding="utf-8")
        source = source.replace("Band 2; known risk sum 96) | 17 | 1 | 207",
                                "Band 3; known risk sum 95) | 17 | 2 | 209")
        source = source.replace("| S | 0 to 10 |", "| S | 0 to 9 |")
        source = source.replace("**Evidence limits.** Repository evidence",
                                "**Evidence limits.** It does not mean 5 PROD assets whose algorithm or parameters "
                                "are unknown are deployed. Repository evidence")
        source = source.replace("Zero PROD Q-VULN-KX or Q-VULN-SIG assets without", "At most 1 PROD asset without")
        path.write_text(source, encoding="utf-8")
        self.assertEqual(run(self.root), [])

    def test_csv_is_authoritative_and_coverage_rows_do_not_count(self):
        path = self.root / CBOM
        with path.open(encoding="utf-8", newline="") as source:
            reader = csv.DictReader(source)
            asset = next(row for row in reader if row["row_type"] == "asset" and row["scope_tag"] == "PROD")
        with path.open("a", encoding="utf-8", newline="") as target:
            writer = csv.DictWriter(target, list(asset), lineterminator="\n")
            writer.writerow({**asset, "row_type": "coverage"})
        self.assertEqual(run(self.root), [])
        with path.open("a", encoding="utf-8", newline="") as target:
            csv.DictWriter(target, list(asset), lineterminator="\n").writerow(asset)
        failures = run(self.root)
        for document in DOCUMENTS:
            self.assertTrue(any(failure.startswith(f"{document}:") and "Total / PROD" in failure
                                for failure in failures), failures)


if __name__ == "__main__":
    unittest.main()
