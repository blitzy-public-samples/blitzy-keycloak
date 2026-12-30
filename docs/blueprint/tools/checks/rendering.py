"""Check that committed charts and PDFs reproduce and are readable."""

import csv
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.etree import ElementTree

from _render_roster import artifact_failures, inventory
from _render_worker import RenderError
from checks._render_charts import check_chart
from checks._render_pdf import compare_isolated
from render import render, stage_file, toolchain_path

TITLE = "Rendering"


def run(root: Path) -> list[str]:
    try:
        return verify(root, toolchain_path())
    except (RenderError, OSError, ValueError, ElementTree.ParseError) as exc:
        return [f"Rendering check failed: {exc}"]


def verify(root: Path, toolchain: Path) -> list[str]:
    sources, documents = inventory(root)
    if failures := artifact_failures(root):
        return failures
    with TemporaryDirectory(prefix="render-check-", dir=(toolchain / "tmp").resolve(strict=True)) as work:
        fresh = Path(work) / "output"
        # The renderer owns and reaps each timed worker. Do not nest it under a
        # second process timeout that could skip the renderer's cleanup.
        render(root, "all", (), fresh)
        if failures := artifact_failures(fresh):
            return [f"Fresh render: {failure}" for failure in failures]
        basis = Path(work) / "5-schedule-basis.csv"
        stage_file(root / "data" / basis.name, basis)
        with basis.open(newline="", encoding="utf-8") as stream:
            schedule = list(csv.DictReader(stream))
        failures = []
        for stem, source in sorted(sources.items()):
            path = Path("charts") / f"{stem}.svg"
            expected, actual = root / path, fresh / path
            failures.extend(check_chart(actual, source, schedule))
            if expected.read_bytes() != actual.read_bytes():
                failures.append(f"{path}: SVG bytes differ from a fresh render")
        for document in documents.values():
            path = document.with_suffix(".pdf").name
            failures.extend(compare_isolated(root / path, fresh / path, toolchain))
        return failures
