"""Authoritative blueprint inputs, render outputs, and PDF chart ownership."""

import os
from pathlib import Path

_DOCUMENT_CHARTS = {
    "2-business-rules-and-security": {
        "2-assets-by-class": ".vl.json",
        "2-crypto-context": ".mmd",
        "2-prod-risk-by-domain": ".vl.json",
    },
    "3-target-design": {
        "3-agility-scores": ".vl.json",
        "3-certificate-signing-chain": ".mmd",
        "3-dataflow-credentials-keys": ".mmd",
        "3-dataflow-tokens-assertions": ".mmd",
        "3-dataflow-transport": ".mmd",
        "3-target-architecture": ".mmd",
    },
    "4-requirements-and-acceptance": {},
    "5-implementation-plan": {
        "5-milestone-finish": ".vl.json",
        "5-milestone-sequence": ".vl.json",
        "5-person-hours": ".vl.json",
        "5-phase-sequence": ".mmd",
    },
}
_CHART_SOURCES = {
    stem: stem + suffix
    for charts in _DOCUMENT_CHARTS.values()
    for stem, suffix in charts.items()
}
_CHART_SOURCE_SUFFIXES = (".mmd", ".vl.json")
_DIRECTORY_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW


def _entries(directory: int, prefix: str, expected: set[str], suffixes: tuple[str, ...]) -> tuple[list[str], list[str]]:
    found = {}
    stems = {}
    with os.scandir(directory) as entries:
        for entry in entries:
            suffix = next((suffix for suffix in suffixes if entry.name.lower().endswith(suffix)), None)
            if suffix is not None:
                found[entry.name] = entry.is_file(follow_symlinks=False)
                stems.setdefault(entry.name[:-len(suffix)], []).append(entry.name)

    matches = sorted(expected & found.keys())
    failures = [f"{prefix}{name}: missing expected file" for name in sorted(expected - found.keys())]
    failures.extend(f"{prefix}{name}: unexpected file" for name in sorted(found.keys() - expected))
    failures.extend(
        f"{prefix}{name}: expected a regular file, not a symlink or special file"
        for name in matches if not found[name]
    )
    failures.extend(
        f"{prefix}{stem}: duplicate output stem ({', '.join(sorted(names))})"
        for stem, names in sorted(stems.items()) if len(names) > 1
    )
    return [name for name in matches if found[name]], failures


def _roster(root: Path, *, outputs: bool, include_charts: bool = True) -> tuple[list[str], list[str]]:
    document_suffix = ".pdf" if outputs else ".md"
    documents = {stem + document_suffix for stem in _DOCUMENT_CHARTS}
    try:
        root_fd = os.open(root, _DIRECTORY_FLAGS)
    except OSError as exc:
        return [], [f"{root}: cannot open blueprint directory without following symlinks: {exc.strerror}"]
    try:
        try:
            names, failures = _entries(root_fd, "", documents, (document_suffix,))
        except OSError as exc:
            return [], [f"{root}: cannot inspect blueprint directory: {exc.strerror}"]
        if include_charts:
            chart_suffixes = (".svg",) if outputs else _CHART_SOURCE_SUFFIXES
            charts = {stem + ".svg" for stem in _CHART_SOURCES} if outputs else set(_CHART_SOURCES.values())
            try:
                charts_fd = os.open("charts", _DIRECTORY_FLAGS, dir_fd=root_fd)
            except OSError as exc:
                failures.append(f"charts: cannot open directory without following symlinks: {exc.strerror}")
            else:
                try:
                    _, chart_failures = _entries(charts_fd, "charts/", charts, chart_suffixes)
                    failures.extend(chart_failures)
                finally:
                    os.close(charts_fd)
        return names, failures
    finally:
        os.close(root_fd)


def inventory(root: Path) -> tuple[dict[str, Path], dict[str, Path]]:
    """Return (chart sources, Markdown sources), by stem; reject an invalid source roster."""
    _, failures = _roster(root, outputs=False)
    if failures:
        raise ValueError("\n".join(failures))
    return (
        {stem: root / "charts" / name for stem, name in _CHART_SOURCES.items()},
        {stem: root / f"{stem}.md" for stem in _DOCUMENT_CHARTS},
    )


def chart_dependencies(document: Path) -> set[str]:
    """Return chart stems to render as charts/<stem>.svg for a known Markdown document.

    This ownership map avoids interpreting Markdown a second time. A PDF render
    must reject requests outside its staged chart set rather than fetch other files.
    """
    if document.suffix != ".md" or document.stem not in _DOCUMENT_CHARTS:
        raise ValueError(f"{document}: not a blueprint Markdown document")
    return set(_DOCUMENT_CHARTS[document.stem])


def pdf_inventory(root: Path) -> tuple[list[Path], list[str]]:
    """Return exact, regular PDF matches and roster diagnostics without checking charts."""
    names, failures = _roster(root, outputs=True, include_charts=False)
    return [root / name for name in names], failures


def artifact_failures(root: Path) -> list[str]:
    """Check one delivered or fresh output tree against the exact PDF and SVG roster."""
    _, failures = _roster(root, outputs=True)
    return failures
