"""Enforce the frozen blueprint manifest and the repository write boundary."""

import csv
import io
import subprocess
from itertools import zip_longest
from pathlib import Path

TITLE = "Blueprint write set"
BASE = "ce60841c614732531770409d53d214b48e085335"
DOCUMENTS = (
    "2-business-rules-and-security", "3-target-design",
    "4-requirements-and-acceptance", "5-implementation-plan",
)
CSV = (
    "2-cbom", "2-business-rules", "2-dependency-crypto", "2-findings", "2-coverage",
    "3-replacement-map", "3-limit-checks", "3-external-interfaces", "3-gap-analysis", "3-change-footprint",
    "4-traceability", "4-parity", "4-tests",
    "5-scope-census", "5-sizing", "5-backlog", "5-footprint-allocation", "5-schedule-basis",
    "5-schedule-assumptions",
)
MERMAID = (
    "2-crypto-context", "3-target-architecture", "3-certificate-signing-chain",
    "3-dataflow-tokens-assertions", "3-dataflow-credentials-keys", "3-dataflow-transport", "5-phase-sequence",
)
VEGA = (
    "2-assets-by-class", "2-prod-risk-by-domain", "3-agility-scores",
    "5-milestone-sequence", "5-milestone-finish", "5-person-hours",
)
MANIFEST = (
    {f"{name}.{ext}" for name in DOCUMENTS for ext in ("md", "pdf")}
    | {"5-run-summary.txt", "data/2-cbom.json"}
    | {f"data/{name}.csv" for name in CSV}
    | {f"charts/{name}.{ext}" for name in MERMAID for ext in ("mmd", "svg")}
    | {f"charts/{name}.{ext}" for name in VEGA for ext in ("vl.json", "svg")}
)


# The protected package predates the planning estimates.
PROTECTED_PACKAGE = "5aa709d02434770f3acfbf4cc863d52814884566"
FROZEN_CSVS = {
    "data/2-cbom.csv": ("asset_id",),
    "data/4-traceability.csv": ("requirement_id",),
    "data/5-backlog.csv": ("id",),
    "data/5-footprint-allocation.csv": ("path", "work_item_id"),
    "data/5-sizing.csv": ("component",),
}


def csv_rows(data, required):
    reader = csv.reader(io.StringIO(data.decode("utf-8"), newline=""), strict=True)
    try:
        header = next(reader, [])
        missing = set(required) - set(header)
        if missing:
            raise ValueError(f"line 1: missing CSV columns: {', '.join(sorted(missing))}")
        if len(header) != len(set(header)) or "" in header:
            raise ValueError("line 1: duplicate or empty CSV column name")
        for values in reader:
            if not values:
                continue
            if len(values) != len(header):
                raise ValueError(f"line {reader.line_num}: expected {len(header)} fields, got {len(values)}")
            yield reader.line_num, dict(zip(header, values, strict=True))
    except csv.Error as exc:
        raise ValueError(f"line {reader.line_num}: malformed CSV: {exc}") from exc


def format_key(key):
    if isinstance(key, tuple):
        item = repr(key[1]) if key[1] else "(no work item)"
        return f"{key[0]!r} / {item}"
    return repr(key)


def add_record(records, key, value, line):
    identity = key[0] if isinstance(key, tuple) else key
    if not identity:
        raise ValueError(f"line {line}: empty record key")
    if key in records:
        raise ValueError(f"line {line}: duplicate record key {format_key(key)}")
    records[key] = value


def keyed_rows(data, columns):
    records = {}
    for line, row in csv_rows(data, columns):
        key = tuple(row[column] for column in columns)
        add_record(records, key if len(key) > 1 else key[0], row, line)
    return records


def check_exact(data, reference, columns):
    if data == reference:
        return []
    expected = keyed_rows(reference, columns)
    actual = keyed_rows(data, columns)
    errors = [
        f"{label} record {format_key(key)}"
        for label, keys in (("missing", expected.keys() - actual.keys()), ("unexpected", actual.keys() - expected.keys()))
        for key in sorted(keys)
    ]
    for key in sorted(expected.keys() & actual.keys()):
        before, after = expected[key], actual[key]
        fields = sorted(field for field in before.keys() | after.keys() if before.get(field) != after.get(field))
        if fields:
            errors.append(f"changed record {format_key(key)}: {', '.join(repr(field) for field in fields)}")
    if not errors:
        line = next(
            line for line, (before, after) in enumerate(
                zip_longest(reference.splitlines(keepends=True), data.splitlines(keepends=True)), 1,
            ) if before != after
        )
        errors.append(f"first byte difference on line {line}; keyed CSV records match")
    return [f"frozen bytes differ from the pre-estimate package: {item}" for item in errors]


def frozen_errors(root, present):
    errors = []
    for path in sorted(FROZEN_CSVS.keys() & present):
        spec = f"{PROTECTED_PACKAGE}:docs/blueprint/{path}"
        try:
            reference = git_bytes(root, "cat-file", "blob", spec)
        except (OSError, subprocess.SubprocessError) as exc:
            detail = str(exc)
            if isinstance(exc, subprocess.CalledProcessError) and exc.stderr:
                detail = exc.stderr.decode("utf-8", errors="replace").strip() or detail
            errors.append(f"{path}: cannot read protected package Git blob {spec}: {detail}")
            continue
        try:
            data = (root / path).read_bytes()
            errors.extend(f"{path}: {failure}" for failure in check_exact(data, reference, FROZEN_CSVS[path]))
        except OSError as exc:
            errors.append(f"{path}: cannot read protected CSV: {exc.strerror}")
        except UnicodeDecodeError as exc:
            errors.append(f"{path}: invalid UTF-8 in protected CSV at byte {exc.start + 1}")
        except ValueError as exc:
            errors.append(f"{path}: invalid protected CSV: {exc}")
    return errors


def git_bytes(cwd, *args):
    return subprocess.run(
        ["git", "--no-replace-objects", *args], cwd=cwd, capture_output=True, check=True, timeout=30,
    ).stdout


def git(cwd, *args):
    return git_bytes(cwd, *args).decode("utf-8", errors="surrogateescape").rstrip("\n")


def is_text(data):
    # Use Git's EOL content heuristic, independent of attributes and diff drivers.
    data = data.replace(b"\r\n", b"\n").removesuffix(b"\x1a")
    if b"\0" in data or b"\r" in data:
        return False
    text_bytes = b"\b\t\n\f\x1b" + bytes(range(32, 127)) + bytes(range(128, 256))
    nonprintable = len(data.translate(None, text_bytes))
    printable = len(data) - data.count(b"\n") - nonprintable
    return nonprintable <= printable // 128


def text_hunks(repository, path, *options):
    diff = ("--no-literal-pathspecs", "diff", "--no-renames", "--no-ext-diff", "--no-textconv", "--no-color")
    # A literal pathspec can also select descendants when a file becomes a directory.
    comparison = (*options, BASE, "--", f":(literal){path}", f":(exclude,literal){path}/")
    raw = git(repository, *diff, "--raw", "-z", "--no-abbrev", *comparison)
    if not raw:
        return []
    old_mode, new_mode, old_blob, new_blob, _status = raw[1:].split("\0", 1)[0].split()
    sides = [(mode, blob) for mode, blob in ((old_mode, old_blob), (new_mode, new_blob)) if mode != "000000"]
    if any(not mode.startswith("100") for mode, _ in sides):
        return []
    for _, blob in sides:
        # A present side with an all-zero object ID comes from the working tree.
        data = git_bytes(repository, "cat-file", "blob", blob) if blob.strip("0") else (repository / path).read_bytes()
        if not is_text(data):
            return []

    patch = git(repository, *diff, "--text", "--unified=0", "--inter-hunk-context=0", *comparison)
    return [line.partition(" @@")[0] + " @@" for line in patch.split("\n") if line.startswith("@@ ")]


def run(root: Path) -> list[str]:
    root = root.resolve()
    errors = []
    present = set()
    for file in root.rglob("*"):
        relative = file.relative_to(root).as_posix()
        if file.is_symlink():
            errors.append(f"{relative}: symlinks are not blueprint package files")
        elif file.is_file():
            present.add(relative)
        elif not file.is_dir():
            errors.append(f"{relative}: not a regular blueprint package file")
    for path in sorted(MANIFEST - present):
        errors.append(f"{path}: required blueprint file is missing")
    for path in sorted(present - MANIFEST):
        if not path.startswith("tools/"):
            errors.append(f"{path}: unexpected blueprint file")
    errors.extend(frozen_errors(root, present))

    try:
        repository = Path(git(root, "rev-parse", "--show-toplevel")).resolve()
        diff = ("diff", "--no-renames", "--name-only", "-z")
        worktree = set(git(repository, *diff, BASE, "--").split("\0"))
        index = set(git(repository, *diff, "--cached", BASE, "--").split("\0"))
        untracked = set(git(repository, "ls-files", "--others", "--exclude-standard", "-z").split("\0"))
    except (OSError, subprocess.SubprocessError):
        errors.append(
            f"docs/blueprint: cannot compare the checkout to pinned commit {BASE}; full Git history is required"
        )
        return errors
    for path in sorted((worktree | index | untracked) - {""}):
        if path.startswith(("docs/blueprint/", "blitzy/documentation/")):
            continue
        details = []
        for label, paths, options in (("working tree", worktree, ()), ("index", index, ("--cached",))):
            if path not in paths:
                continue
            try:
                hunks = text_hunks(repository, path, *options)
            except (OSError, subprocess.SubprocessError):
                details.append(f"{label}: cannot read diff hunks")
            else:
                if hunks:
                    details.append(f"{label}: {', '.join(hunks)}")
        where = f" ({'; '.join(details)})" if details else ""
        errors.append(f"{path}: differs from the pinned commit outside the authorized write set{where}")
    return errors
