"""Defensive filesystem contract tests for blueprint artifact I/O."""

import fcntl
import os
import stat
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import _render_io as render_io


class PublicationTests(unittest.TestCase):
    def setUp(self):
        workspace = self.enterContext(TemporaryDirectory())
        self.workspace = Path(workspace)
        self.stage = self.workspace / "stage"
        self.stage.mkdir()
        self.out = self.workspace / "output"

    def write(self, base, relative, content):
        path = base / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        return path

    def assert_no_holding_directories(self):
        self.assertEqual(list(self.out.rglob(".blueprint-render-*")), [])

    def test_replaces_atomically_and_preserves_exact_bytes(self):
        pdf = self.write(self.out, "report.pdf", b"old PDF")
        pdf.chmod(0o640)
        self.write(self.stage, "report.pdf", b"new PDF")
        self.write(self.stage, "charts/report.svg", b"new SVG")
        with pdf.open("rb") as previous:
            render_io.publish(self.stage, self.out, ["report.pdf", Path("charts/report.svg")])
            self.assertEqual(previous.read(), b"old PDF")
        self.assertEqual(pdf.read_bytes(), b"new PDF")
        self.assertEqual(stat.S_IMODE(pdf.stat().st_mode), 0o640)
        self.assertEqual((self.out / "charts/report.svg").read_bytes(), b"new SVG")
        self.assert_no_holding_directories()

    def test_rejects_nondirectory_or_link_in_output_path(self):
        self.write(self.stage, "charts/report.svg", b"new SVG")
        actual = self.workspace / "real"
        actual.mkdir()
        link = self.workspace / "linked"
        link.symlink_to(actual, target_is_directory=True)
        self.out.mkdir()
        chart_link = self.out / "charts"
        chart_link.symlink_to(actual, target_is_directory=True)
        for output in (link, link / "nested", self.out):
            with self.subTest(output=output), self.assertRaises(NotADirectoryError):
                render_io.publish(self.stage, output, ["charts/report.svg"])
        self.assertEqual(list(actual.iterdir()), [])
        self.assertTrue(chart_link.is_symlink())
        self.assert_no_holding_directories()

    def test_rejects_existing_nonregular_artifact(self):
        self.write(self.stage, "charts/report.svg", b"new SVG")
        self.out.mkdir()
        (self.out / "charts").mkdir()
        destination = self.out / "charts/report.svg"
        other = self.write(self.workspace, "untouched.svg", b"other")
        for kind in ("link", "directory", "fifo"):
            with self.subTest(kind=kind):
                if kind == "link":
                    destination.symlink_to(other)
                elif kind == "directory":
                    destination.mkdir()
                else:
                    os.mkfifo(destination)
                before = destination.lstat()
                with self.assertRaisesRegex(ValueError, "output is not a regular file"):
                    render_io.publish(self.stage, self.out, ["charts/report.svg"])
                self.assertEqual(destination.lstat().st_ino, before.st_ino)
                if kind == "directory":
                    destination.rmdir()
                else:
                    destination.unlink()
        self.assertEqual(other.read_bytes(), b"other")
        self.assert_no_holding_directories()

    def test_validates_paths_before_creating_output_directory(self):
        for outputs in (["../report.pdf"], ["/report.pdf"], ["."], ["bad\0.pdf"],
                        ["charts", "charts/report.svg"], ["report.pdf", "./report.pdf"]):
            with self.subTest(outputs=outputs), self.assertRaises(ValueError):
                render_io.publish(self.stage, self.out, outputs)
        self.assertFalse(self.out.exists())
        for output in (self.out / ".." / "other", Path("//other"), Path("bad\0path")):
            with self.subTest(output=output), self.assertRaisesRegex(ValueError, "invalid output directory"):
                render_io.validate_output_path(output)
        self.assertEqual(render_io.validate_output_path(Path("relative/output")), Path.cwd() / "relative/output")

    def test_preparation_error_keeps_previous_outputs(self):
        first = self.write(self.out, "first.pdf", b"old PDF")
        self.write(self.stage, "first.pdf", b"new PDF")
        with self.assertRaises(FileNotFoundError):
            render_io.publish(self.stage, self.out, ["first.pdf", "not-rendered.pdf"])
        self.assertEqual(first.read_bytes(), b"old PDF")
        self.assertFalse((self.out / "not-rendered.pdf").exists())
        self.assert_no_holding_directories()

    def test_rename_error_rolls_back_replacements_and_new_files(self):
        first = self.write(self.out, "first.pdf", b"old PDF")
        last = self.write(self.out, "charts/last.svg", b"old SVG")
        old_inode = first.stat().st_ino
        for name in ("first.pdf", "charts/added.svg", "charts/last.svg"):
            self.write(self.stage, name, b"new")

        real_replace = os.replace

        def fail_last_new_file(source, destination, **kwargs):
            if (source, destination) == ("new", "last.svg"):
                self.assertEqual(first.read_bytes(), b"new")
                self.assertEqual((self.out / "charts/added.svg").read_bytes(), b"new")
                raise OSError("injected publication failure")
            return real_replace(source, destination, **kwargs)

        with patch.object(os, "replace", side_effect=fail_last_new_file):
            with self.assertRaisesRegex(OSError, "injected publication failure"):
                render_io.publish(self.stage, self.out, ["first.pdf", "charts/added.svg", "charts/last.svg"])
        self.assertEqual(first.read_bytes(), b"old PDF")
        self.assertEqual(first.stat().st_ino, old_inode)
        self.assertEqual(last.read_bytes(), b"old SVG")
        self.assertFalse((self.out / "charts/added.svg").exists())
        self.assert_no_holding_directories()

    def test_publication_excludes_another_lock_on_same_directory(self):
        self.write(self.stage, "report.pdf", b"new PDF")
        self.out.mkdir()
        observer = os.open(self.out, os.O_DIRECTORY)
        self.addCleanup(os.close, observer)
        real_replace = os.replace

        def observe_lock(*args, **kwargs):
            with self.assertRaises(BlockingIOError):
                fcntl.flock(observer, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return real_replace(*args, **kwargs)

        with patch.object(os, "replace", side_effect=observe_lock) as replace:
            render_io.publish(self.stage, self.out, ["report.pdf"])
        replace.assert_called_once()
        fcntl.flock(observer, fcntl.LOCK_EX | fcntl.LOCK_NB)
        self.assertEqual([path.name for path in self.out.iterdir()], ["report.pdf"])


class WorkerOutputTests(unittest.TestCase):
    def setUp(self):
        workspace = Path(self.enterContext(TemporaryDirectory()))
        self.worker = workspace / "worker"
        self.worker.mkdir()
        self.stage = workspace / "stage"
        self.stage.mkdir()
        self.directory_fd = os.open(self.worker, os.O_DIRECTORY | os.O_NOFOLLOW)
        self.addCleanup(os.close, self.directory_fd)

    def test_accepts_regular_svg_and_pdf_from_open_directory(self):
        opened = self.worker.with_name("original-worker")
        self.worker.rename(opened)
        self.worker.mkdir()
        for extension in ("svg", "pdf"):
            with self.subTest(extension=extension):
                name = f"worker.{extension}"
                payload = (f"test {extension}\n" * 9000).encode()
                (opened / name).write_bytes(payload)
                (self.worker / name).write_bytes(b"different directory")
                destination = self.stage / f"staged.{extension}"
                render_io.copy_worker_output(self.directory_fd, name, destination)
                self.assertEqual(destination.read_bytes(), payload)
        self.assertTrue(stat.S_ISDIR(os.fstat(self.directory_fd).st_mode))

    def test_rejects_nonregular_worker_entries_without_reading(self):
        source = self.worker / "result.svg"
        source.write_bytes(b"unchanged")
        (self.worker / "link.svg").symlink_to(source)
        (self.worker / "directory.svg").mkdir()
        os.mkfifo(self.worker / "fifo.svg")
        for name, error in (("link.svg", OSError), ("directory.svg", ValueError), ("fifo.svg", ValueError)):
            with self.subTest(name=name), patch.object(os, "read") as read:
                with self.assertRaises(error):
                    render_io.copy_worker_output(self.directory_fd, name, self.stage / "result.svg")
                read.assert_not_called()
            self.assertEqual(list(self.stage.iterdir()), [])
        self.assertEqual(source.read_bytes(), b"unchanged")

    def test_rejects_invalid_worker_names_and_non_directory_descriptor(self):
        destination = self.stage / "result.pdf"
        for name in ("", ".", "..", "nested/report.pdf", "../report.pdf", "/report.pdf", "bad\0.pdf"):
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, "invalid worker output name"):
                render_io.copy_worker_output(self.directory_fd, name, destination)
        with (self.worker / "report.pdf").open("wb") as regular:
            with self.assertRaisesRegex(NotADirectoryError, "worker output descriptor is not a directory"):
                render_io.copy_worker_output(regular.fileno(), "report.pdf", destination)
        self.assertEqual(list(self.stage.iterdir()), [])

    def test_rejects_oversized_file_before_any_read(self):
        with (self.worker / "result.pdf").open("wb") as stream:
            stream.truncate(render_io._MAX_ARTIFACT_BYTES + 1)
        with patch.object(os, "read") as read:
            with self.assertRaisesRegex(ValueError, "artifact exceeds"):
                render_io.copy_worker_output(self.directory_fd, "result.pdf", self.stage / "result.pdf")
            read.assert_not_called()
        self.assertEqual(list(self.stage.iterdir()), [])

    def test_bounds_reads_when_regular_file_grows_after_stat(self):
        source = self.worker / "result.svg"
        source.write_bytes(b"abcd")
        destination = self.stage / "result.svg"
        destination.write_bytes(b"old")
        real_read = os.read
        requests = []

        def grow_then_read(fd, count):
            if not requests:
                with source.open("ab") as stream:
                    stream.write(b"efghijklmnop")
            requests.append(count)
            return real_read(fd, count)

        with (patch.multiple(render_io, _MAX_ARTIFACT_BYTES=8, _CHUNK_BYTES=4),
              patch.object(os, "read", side_effect=grow_then_read)):
            with self.assertRaisesRegex(ValueError, "artifact exceeds 8 bytes"):
                render_io.copy_worker_output(self.directory_fd, "result.svg", destination)
        self.assertEqual(requests, [4, 4, 1])
        self.assertEqual(destination.read_bytes(), b"old")
        self.assertEqual(list(self.stage.iterdir()), [destination])


if __name__ == "__main__":
    unittest.main()
