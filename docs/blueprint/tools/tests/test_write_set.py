"""Regression tests for the blueprint's protected package freeze."""

import csv
import io
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from checks import write_set

BLUEPRINT = Path(__file__).resolve().parents[2]
PROTECTED = "5aa709d02434770f3acfbf4cc863d52814884566"
CBOM = "data/2-cbom.csv"
BACKLOG = "data/5-backlog.csv"
TRACEABILITY = "data/4-traceability.csv"
ALLOCATION = "data/5-footprint-allocation.csv"
SIZING = "data/5-sizing.csv"


def reference(path):
    return subprocess.check_output([
        "git", "--no-replace-objects", "-C", str(BLUEPRINT), "cat-file", "blob", f"{PROTECTED}:docs/blueprint/{path}",
    ])


def records(path):
    return list(csv.DictReader(io.StringIO(reference(path).decode("utf-8"), newline="")))


def csv_bytes(rows):
    with io.StringIO(newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=rows[0].keys(), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
        return stream.getvalue().encode("utf-8")


class ProtectedPackageTests(unittest.TestCase):
    def check_candidate(self, path, data):
        git_bytes = write_set.git_bytes
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            candidate = root / path
            candidate.parent.mkdir()
            candidate.write_bytes(data)
            with patch.object(write_set, "git_bytes", side_effect=lambda _root, *args: git_bytes(BLUEPRINT, *args)):
                return write_set.frozen_errors(root, {path})

    def test_delivered_csvs_match_protected_package(self):
        self.assertEqual(write_set.frozen_errors(BLUEPRINT, {CBOM, BACKLOG, TRACEABILITY, ALLOCATION, SIZING}), [])

    def test_prod_unknown_membership_is_frozen(self):
        for swap in (False, True):
            with self.subTest(same_count_swap=swap):
                rows = records(CBOM)
                unknown = [row for row in rows if row["class"] == "UNKNOWN"]
                self.assertEqual(sum(row["scope_tag"] == "PROD" for row in unknown), 802)
                leaving = next(row for row in unknown if row["scope_tag"] == "PROD")
                leaving["scope_tag"] = "TEST"
                changed = [leaving["asset_id"]]
                if swap:
                    entering = next(row for row in unknown if row is not leaving and row["scope_tag"] == "TEST")
                    entering["scope_tag"] = "PROD"
                    changed.append(entering["asset_id"])
                self.assertEqual(sum(row["scope_tag"] == "PROD" for row in unknown), 802 if swap else 801)
                failures = self.check_candidate(CBOM, csv_bytes(rows))
                self.assertCountEqual(failures, [
                    f"{CBOM}: frozen bytes differ from the pre-estimate package: changed record {key!r}: 'scope_tag'"
                    for key in changed
                ])

    def test_non_key_fields_are_frozen(self):
        for path, keys, field, row_type in (
            (CBOM, ("asset_id",), "class", "asset"),
            (BACKLOG, ("id",), "title", "work item"),
            (BACKLOG, ("id",), "reason", "exception"),
            (TRACEABILITY, ("requirement_id",), "test_ids", None),
            (ALLOCATION, ("path", "work_item_id"), "charged", None),
            (SIZING, ("component",), "size_class", None),
        ):
            with self.subTest(path=path, field=field):
                rows = records(path)
                row = next(row for row in rows if row.get("row_type") == row_type)
                row[field] = "changed for freeze regression"
                key = " / ".join(repr(row[column]) for column in keys)
                failures = self.check_candidate(path, csv_bytes(rows))
                self.assertEqual(failures, [
                    f"{path}: frozen bytes differ from the pre-estimate package: changed record {key}: {field!r}"
                ])

    def test_reports_every_missing_and_unexpected_key(self):
        rows = records(TRACEABILITY)
        changes = [row["requirement_id"] for row in rows[:4]]
        for index, row in enumerate(rows[:4], start=1):
            row["requirement_id"] = f"FR-TEST-{index}"
        failures = self.check_candidate(TRACEABILITY, csv_bytes(rows))
        prefix = f"{TRACEABILITY}: frozen bytes differ from the pre-estimate package: "
        self.assertCountEqual(failures, [
            *(f"{prefix}missing record {key!r}" for key in changes),
            *(f"{prefix}unexpected record {row['requirement_id']!r}" for row in rows[:4]),
        ])

    def test_byte_only_change_fails(self):
        data = reference(SIZING)
        failures = self.check_candidate(SIZING, data + b"\n")
        expected = (
            f"{SIZING}: frozen bytes differ from the pre-estimate package: "
            f"first byte difference on line {len(data.splitlines()) + 1}; keyed CSV records match"
        )
        self.assertEqual(failures, [expected])

    def test_unavailable_protected_commit_reports_the_git_path(self):
        absent = "0" * 40
        with patch.object(write_set, "PROTECTED_PACKAGE", absent):
            failures = self.check_candidate(CBOM, reference(CBOM))
        self.assertEqual(len(failures), 1)
        self.assertIn(f"{CBOM}: cannot read protected package Git blob {absent}:docs/blueprint/{CBOM}", failures[0])
        self.assertNotIn("invalid protected CSV", failures[0])
