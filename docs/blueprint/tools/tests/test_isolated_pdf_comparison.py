"""Test the PDF comparison boundary and replay the current blueprint PDFs."""

import os
import shutil
import stat
import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from _render_worker import RenderError
from checks._render_pdf import _normalize_rectangle, compare_isolated

BLUEPRINT = Path(__file__).resolve().parents[2]
DOCUMENTS = (
    "2-business-rules-and-security.pdf", "3-target-design.pdf",
    "4-requirements-and-acceptance.pdf", "5-implementation-plan.pdf",
)
TOOLCHAIN = os.environ.get("BLUEPRINT_TOOLCHAIN")
FIXTURE_TITLE = "PDF comparison fixture"
TOP = (50, 700, 150, 725)
BOTTOM = (50, 650, 150, 675)


def write_pdf(path, links, *, title=FIXTURE_TITLE, date="D:20260101000000Z", identifier=1):
    """Write a one-page PDF with a footer and invisible link borders."""
    content = f"BT /F1 12 Tf 36 24 Td ({title} 1 / 1) Tj ET"
    annotations = " ".join(f"{number} 0 R" for number in range(7, 7 + len(links)))
    objects = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        ("<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595.276 841.890] "
         f"/Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R /Annots [{annotations}] >>"),
        f"<< /Length {len(content)} >>\nstream\n{content}\nendstream",
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        f"<< /Title ({title}) /ModDate ({date}) >>",
    ]
    for target, rectangle in links:
        coordinates = " ".join(map(str, rectangle))
        objects.append(f"<< /Type /Annot /Subtype /Link /Rect [{coordinates}] /Border [0 0 0] "
                       f"/A << /S /URI /URI ({target}) >> >>")
    pdf = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, obj in enumerate(objects, 1):
        offsets.append(len(pdf))
        pdf.extend(f"{number} 0 obj\n{obj}\nendobj\n".encode("ascii"))
    start = len(pdf)
    pdf.extend(f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode("ascii"))
    for offset in offsets:
        pdf.extend(f"{offset:010d} 00000 n \n".encode("ascii"))
    pdf.extend((f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R /Info 6 0 R "
                f"/ID [<{identifier:032x}><{identifier:032x}>] >>\nstartxref\n{start}\n%%EOF\n").encode("ascii"))
    path.write_bytes(pdf)


class PdfComparisonTest(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory(prefix="pdf-comparison-test-")
        self.addCleanup(temporary.cleanup)
        self.work = Path(temporary.name)
        (self.work / "tmp").mkdir()
        self.committed = self.work / "delivered.pdf"
        self.fresh = self.work / "fresh.pdf"
        self.committed.write_bytes(b"delivered sample")
        self.fresh.write_bytes(b"fresh sample")

    def test_stage_contains_only_the_two_inputs_and_worker_code(self):
        def inspect(command, *, toolchain, inputs, output, name):
            self.assertEqual(command, ["/toolchain/venv/bin/python", "-I", "-B", "/input/compare.py", "fresh.pdf"])
            self.assertEqual(name, self.fresh.name)
            self.assertEqual(toolchain, self.work)
            self.assertEqual({p.name for p in inputs.iterdir()}, {"committed.pdf", "fresh.pdf", "compare.py"})
            self.assertEqual(stat.S_IMODE(inputs.stat().st_mode), 0o755)
            self.assertTrue(all(stat.S_IMODE(p.stat().st_mode) == 0o644 for p in inputs.iterdir()))
            self.assertEqual((inputs / "committed.pdf").read_bytes(), self.committed.read_bytes())
            self.assertEqual((inputs / "fresh.pdf").read_bytes(), self.fresh.read_bytes())
            self.assertEqual(stat.S_IMODE(output.stat().st_mode), 0o700)
            self.assertEqual(list(output.iterdir()), [])
            return subprocess.CompletedProcess(command, 0, "[]", "")

        with patch("_render_worker.run_worker", side_effect=inspect) as worker:
            self.assertEqual(compare_isolated(self.committed, self.fresh, self.work), [])
            worker.assert_called_once()
            self.assertFalse(worker.call_args.kwargs["inputs"].exists())

    def test_refuses_nonregular_oversized_or_symlinked_inputs(self):
        alias = self.work / "alias.pdf"
        alias.symlink_to(self.committed)
        ancestor = self.work / "ancestor"
        ancestor.symlink_to(self.work, target_is_directory=True)
        fifo = self.work / "fifo.pdf"
        os.mkfifo(fifo)
        large = self.work / "large.pdf"
        with large.open("wb") as stream:
            stream.truncate(32 * 1024 * 1024 + 1)
        for source in (alias, ancestor / self.committed.name, fifo, self.work, large):
            with self.subTest(source=source), patch("_render_worker.run_worker") as worker:
                failures = compare_isolated(source, self.fresh, self.work)
                worker.assert_not_called()
                self.assertEqual(len(failures), 1)
                self.assertTrue(failures[0].startswith("fresh.pdf: could not complete isolated PDF comparison"))

    def test_failed_worker_response_is_named(self):
        invalid = "invalid PDF comparison worker response"
        cases = (
            (RenderError("fresh.pdf: render worker timed out"), "timed out"),
            (subprocess.CompletedProcess([], -9, "", ""), "exit status -9"),
            (subprocess.CompletedProcess([], 0, "[]", "PDF diagnostic\n"), "PDF diagnostic"),
            (subprocess.CompletedProcess([], 0, "not JSON", ""), invalid),
            (subprocess.CompletedProcess([], 0, "[" * 2048 + "]" * 2048, ""), invalid),
            (subprocess.CompletedProcess([], 0, '["other.pdf: message"]', ""), invalid),
        )
        for result, message in cases:
            with self.subTest(result=result), patch("_render_worker.run_worker", side_effect=[result]):
                failures = compare_isolated(self.committed, self.fresh, self.work)
                self.assertEqual(len(failures), 1)
                self.assertTrue(failures[0].startswith("fresh.pdf:"))
                self.assertIn(message, failures[0])

    @unittest.skipUnless(TOOLCHAIN, "set BLUEPRINT_TOOLCHAIN to replay the pinned isolated worker")
    def test_real_pdfs_replay_through_shared_worker(self):
        for name in DOCUMENTS:
            with self.subTest(pdf=name):
                committed, fresh = BLUEPRINT / name, self.work / name
                shutil.copyfile(committed, fresh)
                self.assertEqual(compare_isolated(committed, fresh, Path(TOOLCHAIN)), [])

    def test_rectangle_coordinates_use_the_visible_page_origin_and_scale(self):
        bounds = (100, 200, 500, 600)
        for rectangle in ((200, 400, 300, 500), (300, 400, 200, 500), (200, 500, 300, 400)):
            with self.subTest(rectangle=rectangle):
                self.assertEqual(_normalize_rectangle(rectangle, bounds), (0.25, 0.5, 0.5, 0.75))
        for coordinate in (float("nan"), float("inf"), -float("inf")):
            with self.subTest(coordinate=coordinate):
                self.assertIsNone(_normalize_rectangle((200, 400, 300, coordinate), bounds))

    @unittest.skipUnless(TOOLCHAIN, "set BLUEPRINT_TOOLCHAIN to replay the pinned isolated worker")
    def test_links_are_compared_by_target_rectangle_and_multiplicity(self):
        first, second = "one.pdf#nameddest=section", "two.pdf"
        original = [(first, TOP), (second, BOTTOM)]
        write_pdf(self.committed, original)
        cases = (
            ([(first, (60, 700, 160, 725)), (second, BOTTOM)], True),
            ([(first, BOTTOM), (second, TOP)], True),
            ([*original, (first, TOP)], True),
            (list(reversed(original)), False),
        )
        for links, different in cases:
            with self.subTest(links=links):
                write_pdf(self.fresh, links)
                failures = compare_isolated(self.committed, self.fresh, Path(TOOLCHAIN))
                expected = ["fresh.pdf: PDF bytes differ from a fresh render"]
                if different:
                    expected.append("fresh.pdf, page 1: PDF link targets or rectangles differ from a fresh render")
                self.assertEqual(failures, expected)

    @unittest.skipUnless(TOOLCHAIN, "set BLUEPRINT_TOOLCHAIN to replay the pinned isolated worker")
    def test_invalid_link_rectangles_are_rejected_in_both_copies(self):
        for rectangle in ((50, 700, 50, 725), (-1, 700, 150, 725), (50, 700, 150, 842)):
            with self.subTest(rectangle=rectangle):
                for path in (self.committed, self.fresh):
                    write_pdf(path, [("one.pdf", rectangle)])
                failures = compare_isolated(self.committed, self.fresh, Path(TOOLCHAIN))
                self.assertEqual(len(failures), 2)
                for failure, source in zip(failures, ("committed", "fresh"), strict=True):
                    self.assertIn(f"page 1 ({source}): nonfinite, empty or off-page PDF link rectangle", failure)

    @unittest.skipUnless(TOOLCHAIN, "set BLUEPRINT_TOOLCHAIN to replay the pinned isolated worker")
    def test_nonportable_local_links_are_rejected_in_both_copies(self):
        for target in ("file:///sample/one.pdf", "/sample/one.pdf", "%2Fsample/one.pdf", "//sample/one.pdf"):
            with self.subTest(target=target):
                for path in (self.committed, self.fresh):
                    write_pdf(path, [(target, TOP)])
                failures = compare_isolated(self.committed, self.fresh, Path(TOOLCHAIN))
                self.assertEqual(len(failures), 2)
                for failure, source in zip(failures, ("committed", "fresh"), strict=True):
                    self.assertIn(f"page 1 ({source}): non-portable PDF link", failure)

    @unittest.skipUnless(TOOLCHAIN, "set BLUEPRINT_TOOLCHAIN to replay the pinned isolated worker")
    def test_metadata_only_differences_fail_exact_comparison(self):
        links = [("one.pdf", TOP)]
        write_pdf(self.committed, links)
        for metadata in ({"date": "D:20260201000000Z"}, {"identifier": 2}):
            with self.subTest(metadata=metadata):
                write_pdf(self.fresh, links, **metadata)
                self.assertEqual(compare_isolated(self.committed, self.fresh, Path(TOOLCHAIN)), [
                    "fresh.pdf: PDF bytes differ from a fresh render",
                ])

    @unittest.skipUnless(TOOLCHAIN, "set BLUEPRINT_TOOLCHAIN to replay the pinned isolated worker")
    def test_title_text_and_pixel_diagnostics_survive_byte_difference(self):
        write_pdf(self.committed, [])
        write_pdf(self.fresh, [], title="Different fixture title")
        self.assertEqual(compare_isolated(self.committed, self.fresh, Path(TOOLCHAIN)), [
            "fresh.pdf: PDF bytes differ from a fresh render",
            "fresh.pdf: PDF title metadata is missing or differs",
            "fresh.pdf, page 1: PDF text differs from a fresh render",
            "fresh.pdf, page 1: PDF page image differs from a fresh render",
        ])

    @unittest.skipUnless(TOOLCHAIN, "set BLUEPRINT_TOOLCHAIN to replay the pinned isolated worker")
    def test_unreadable_pdf_is_a_named_worker_failure(self):
        failures = compare_isolated(BLUEPRINT / DOCUMENTS[0], self.fresh, Path(TOOLCHAIN))
        self.assertEqual(len(failures), 1)
        self.assertIn("fresh.pdf: PDF comparison worker failed: cannot compare PDFs", failures[0])


if __name__ == "__main__":
    unittest.main()
