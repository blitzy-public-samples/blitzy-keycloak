"""Exercise the PDF extraction boundary and the evidence used by its consumers."""

import json
import os
import stat
import subprocess
import unittest
from collections import defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from _render_worker import RenderError
from checks import _pdf_extract, estimates, links, trace
from checks._pdf_extract import _RESULT_LIMIT, page_text, staged_pdf
from checks._render_pdf import _stage_file

TOOLCHAIN = os.environ.get("BLUEPRINT_TOOLCHAIN")
ESTIMATE_PDFS = (estimates.PDF, links.RULES, links.DESIGN, links.REQUIREMENTS)


def write_pdf(path, *, lines=(), annotations=()):
    body = "BT /F1 12 Tf 36 750 Td " + " 0 -20 Td ".join(f"({line}) Tj" for line in lines) + " ET"
    refs = " ".join(f"{i} 0 R" for i in range(6, 6 + len(annotations)))
    objects = [
        "<< /Type /Catalog /Pages 2 0 R /Names << /Dests << /Names [(section) [3 0 R /Fit]] >> >> >>",
        "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 5 0 R >> >> "
        f"/Contents 4 0 R /Annots [{refs}] >>",
        f"<< /Length {len(body)} >>\nstream\n{body}\nendstream",
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        *(f"<< /Type /Annot /Subtype /Link /Rect [36 700 150 725] {action} >>" for action in annotations),
    ]
    pdf = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, obj in enumerate(objects, 1):
        offsets.append(len(pdf))
        pdf.extend(f"{number} 0 obj\n{obj}\nendobj\n".encode("ascii"))
    start = len(pdf)
    pdf.extend(f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode("ascii"))
    for offset in offsets:
        pdf.extend(f"{offset:010d} 00000 n \n".encode("ascii"))
    pdf.extend(f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{start}\n%%EOF\n".encode("ascii"))
    path.write_bytes(pdf)


class PdfExtractionBoundaryTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory(prefix="pdf-extraction-test-")
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name)
        toolchain = self.work / "toolchain"
        bin_dir = toolchain / "venv/bin"
        bin_dir.mkdir(parents=True)
        (bin_dir / "python").touch()
        env = patch.dict(os.environ, BLUEPRINT_TOOLCHAIN=str(toolchain))
        env.start()
        self.addCleanup(env.stop)
        self.path = self.work / "sample.pdf"
        self.path.write_bytes(b"original file")

    def test_only_the_required_inputs_and_python_are_mounted(self):
        snapshots = []

        def inspect(command, *, toolchain, inputs, output, name, timeout, components):
            self.assertEqual(command[:4], ["/toolchain/venv/bin/python", "-I", "-B", "/input/extract.py"])
            self.assertEqual(toolchain, self.work / "toolchain")
            self.assertEqual((name, timeout, components), (self.path.name, 30, ("venv",)))
            self.assertEqual(stat.S_IMODE(inputs.stat().st_mode), 0o755)
            self.assertEqual(stat.S_IMODE(output.stat().st_mode), 0o700)
            self.assertEqual(list(output.iterdir()), [])
            self.assertEqual((inputs / "document.pdf").read_bytes(), b"original file")
            self.assertTrue(all(stat.S_IMODE(p.stat().st_mode) == 0o644 for p in inputs.iterdir()))
            names = {p.name for p in inputs.iterdir()}
            if command[-1] == "links":
                self.assertEqual(names, {"document.pdf", "extract.py"})
                payload = {"page_count": 1, "links": [], "issues": []}
            else:
                self.assertEqual(command[-1], "destinations")
                self.assertEqual(names, {"document.pdf", "extract.py", "destinations.json"})
                self.assertEqual(json.loads((inputs / "destinations.json").read_text()), ["section"])
                payload = [True]
            snapshots.append(inputs)
            return subprocess.CompletedProcess(command, 0, json.dumps(payload), "")

        with patch("_render_worker.run_worker", side_effect=inspect), staged_pdf(self.path) as pdf:
            self.assertEqual(pdf.links()["links"], [])
            self.path.write_bytes(b"updated file")
            self.assertEqual(pdf.named_destinations(["section"]), [True])
        self.assertEqual(len(snapshots), 2)
        self.assertEqual(snapshots[0], snapshots[1])
        self.assertFalse(snapshots[0].exists())

    def test_rejects_unsafe_inputs_before_running_worker(self):
        alias = self.work / "symlink.pdf"
        alias.symlink_to(self.path)
        ancestor = self.work / "ancestor"
        ancestor.symlink_to(self.work, target_is_directory=True)
        fifo = self.work / "fifo.pdf"
        os.mkfifo(fifo)
        large = self.work / "large.pdf"
        with large.open("wb") as stream:
            stream.truncate(32 * 1024**2 + 1)
        empty = self.work / "empty.pdf"
        empty.touch()
        for path in (alias, ancestor / self.path.name, fifo, self.work, large, empty, self.work / "missing.pdf"):
            with self.subTest(path=path), patch("_render_worker.run_worker") as worker:
                with self.assertRaisesRegex(ValueError, rf"^{path.name}: cannot stage PDF"):
                    page_text(path)
                worker.assert_not_called()

    def test_unavailable_toolchain_or_worker_fails_closed(self):
        with patch.dict(os.environ, BLUEPRINT_TOOLCHAIN=""), patch("_render_worker.run_worker") as worker:
            with self.assertRaisesRegex(ValueError, r"^sample\.pdf: .*run tools/setup_toolchain\.sh"):
                page_text(self.path)
            worker.assert_not_called()
        outcomes = (
            RenderError("sample.pdf: render worker timed out"),
            subprocess.CompletedProcess([], -9, "", ""),
            subprocess.CompletedProcess([], 0, '["valid text"]', "worker warning"),
        )
        for outcome, diagnostic in zip(outcomes, ("timed out", "exit status -9", "worker warning"), strict=True):
            with self.subTest(diagnostic=diagnostic), patch("_render_worker.run_worker", side_effect=[outcome]):
                with self.assertRaisesRegex(ValueError, rf"^sample\.pdf: .*{diagnostic}"):
                    page_text(self.path)

    def test_response_size_and_schema_are_checked(self):
        cases = (
            ("text", "not JSON"),
            ("text", "[" * 2048 + "]" * 2048),
            ("text", '["' + "x" * _RESULT_LIMIT + '"]'),
            ("text", '["\\ud800"]'),
            ("text", '["\ufffd"]'),
            ("text", "[true]"),
            ("links", '{"page_count":1,"page_count":1,"links":[],"issues":[]}'),
            ("links", '{"page_count":true,"links":[],"issues":[]}'),
            ("links", '{"page_count":1,"links":[[2,false,"sibling.pdf"]],"issues":[]}'),
            ("links", '{"page_count":1,"links":[[1,0,"sibling.pdf"]],"issues":[]}'),
            ("links", '{"page_count":1,"links":[],"issues":[[1,0,"bad\\nissue"]]}'),
            ("destinations", "[]"),
            ("destinations", "[1]"),
        )
        for index, (mode, payload) in enumerate(cases):
            with self.subTest(mode=mode, case=index):
                result = subprocess.CompletedProcess([], 0, payload, "")
                with patch("_render_worker.run_worker", return_value=result), staged_pdf(self.path) as pdf:
                    with self.assertRaisesRegex(ValueError, rf"^sample\.pdf: invalid .*{mode} worker response"):
                        if mode == "destinations":
                            pdf.named_destinations(["section"])
                        else:
                            getattr(pdf, mode)()

    def test_estimates_dispatch_only_exact_pdf_roster(self):
        alias = Path(links.RULES).with_suffix(".PDF").name
        cases = (
            ("rogue.pdf", None, ["rogue.pdf: unexpected file"]),
            (alias, links.RULES, [f"{links.RULES}: missing expected file", f"{alias}: unexpected file"]),
            (alias, None, [f"{alias}: unexpected file",
                           f"{Path(alias).stem}: duplicate output stem ({alias}, {links.RULES})"]),
        )
        for index, (extra, missing, expected_errors) in enumerate(cases):
            with self.subTest(extra=extra, missing=missing):
                root = self.work / f"roster-{index}"
                root.mkdir()
                expected = [name for name in ESTIMATE_PDFS if name != missing]
                for name in (*expected, extra):
                    (root / name).write_text("PDF test fixture", encoding="utf-8")

                def evidence(command, *, name, **kwargs):
                    payload = [estimates.DISCLOSURE] if name == estimates.PDF else ["Evidence appendix"]
                    return subprocess.CompletedProcess(command, 0, json.dumps(payload), "")

                errors = []
                with patch("_render_worker.run_worker", side_effect=evidence) as worker:
                    estimates.check_pdf(root, ({}, {}, ""), errors)
                self.assertEqual([call.kwargs["name"] for call in worker.call_args_list], expected)
                self.assertEqual(errors, expected_errors)

    def test_estimates_share_deadline_across_staging_and_workers(self):
        root = self.work / "budget"
        root.mkdir()
        for name in ESTIMATE_PDFS:
            (root / name).write_text("PDF test fixture", encoding="utf-8")
        cases = (
            ("staging", 3, 6, [24, 12], 3),
            ("late result", 2, 12, [26, 10], 2),
        )
        for phase, copy_time, worker_time, timeouts, staged_count in cases:
            with self.subTest(phase=phase):
                now = 100
                snapshots = []

                def clock():
                    return now

                def stage(source, destination):
                    nonlocal now
                    now += copy_time
                    _stage_file(source, destination)
                    if destination.name == "document.pdf":
                        snapshots.append((source.name, destination.parent.parent))

                def evidence(command, **kwargs):
                    nonlocal now
                    now += worker_time
                    return subprocess.CompletedProcess(command, 0, '["Evidence appendix"]', "")

                errors = []
                with (
                    patch.object(estimates, "monotonic", clock),
                    patch.object(_pdf_extract, "monotonic", clock),
                    patch("checks._render_pdf._stage_file", side_effect=stage),
                    patch("_render_worker.run_worker", side_effect=evidence) as worker,
                ):
                    estimates.check_pdf(root, None, errors)
                self.assertEqual([(call.kwargs["name"], call.kwargs["timeout"]) for call in worker.call_args_list],
                                 list(zip(ESTIMATE_PDFS[:len(timeouts)], timeouts, strict=True)))
                self.assertEqual([name for name, _ in snapshots], list(ESTIMATE_PDFS[:staged_count]))
                self.assertTrue(all(not work.exists() for _, work in snapshots))
                expired = ESTIMATE_PDFS[staged_count - 1]
                self.assertEqual(errors, [f"{expired}: PDF text extraction deadline exceeded"])


@unittest.skipUnless(TOOLCHAIN, "set BLUEPRINT_TOOLCHAIN for the pinned isolated PDF worker")
class RealPdfExtractionTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory(prefix="pdf-extraction-fixture-")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def test_portable_links_and_real_named_destinations(self):
        source = self.root / links.RULES
        target = self.root / links.DESIGN
        write_pdf(target)
        write_pdf(source, annotations=(
            f"/A << /S /URI /URI ({target.name}#nameddest=sec%74ion) >>",
            f"/A << /S /URI /URI ({target.name}#nameddest=missing) >>",
            f"/A << /S /URI /URI ({target.name}) >>",
            f"/A << /S /GoToR /F ({target.name}) /D [0 /Fit] >>",
            "/Dest [3 0 R /Fit]",
        ))
        errors, references = [], defaultdict(list)
        with staged_pdf(source) as pdf, staged_pdf(target) as dest:
            evidence = pdf.links()
            self.assertEqual(evidence["issues"], [])
            siblings = links.pdf_siblings(self.root, source.name, evidence["links"], references, errors)
            links.check_named_destinations({target.name: dest}, references, errors)
        self.assertEqual(siblings, {(target.name, s): 1 for s in ("section", "missing", "")})
        self.assertEqual(len(errors), 2)
        self.assertIn("sibling target must be a portable relative URI", errors[0])
        self.assertIn("named destination does not exist", errors[1])
        self.assertIn("nameddest=missing", errors[1])

    def test_strict_action_issues_and_invalid_internal_destination(self):
        source = self.root / "actions.pdf"
        uri = "/S /URI /URI (sibling.pdf)"
        write_pdf(source, annotations=(
            f"/A << {uri} >> /AA << /E << {uri} >> >>",
            f"/A << {uri} /Next << {uri} >> >>",
            f"/A [<< {uri} >>] /Dest [3 0 R /Fit]",
            "/Dest /unknown",
        ))
        with staged_pdf(source) as pdf:
            issues = pdf.links()["issues"]
        self.assertEqual(issues[:3], [
            [1, 1, "additional PDF link actions (/AA) are not supported"],
            [1, 2, "chained PDF link actions (/Next) are not supported"],
            [1, 3, "PDF link /A must be a single action dictionary"],
        ])
        self.assertIn([1, 0, "internal PDF destination does not exist"], issues[3:])

    def test_real_page_text_reaches_trace_and_estimate_checks(self):
        (self.root / estimates.PDF).write_bytes(b"This is not a PDF\n")
        sibling = self.root / links.RULES
        write_pdf(sibling, lines=("Worked example", "ESTIMATED 5 hours", "Evidence appendix"))
        for name in (links.DESIGN, links.REQUIREMENTS):
            write_pdf(self.root / name, lines=("Evidence appendix",))
        example = trace.pdf_section(sibling.name, page_text(sibling), "Worked example", "Evidence appendix")
        self.assertEqual(example.strip(), "ESTIMATED 5 hours")
        errors = []
        estimates.check_pdf(self.root, None, errors)
        self.assertEqual(len(errors), 2)
        self.assertRegex(errors[0], r"^5-implementation-plan\.pdf: PDF text worker failed: cannot extract PDF evidence")
        self.assertEqual(errors[1], f"{sibling.name}:page 1: schedule estimate outside permitted locations")


if __name__ == "__main__":
    unittest.main()
