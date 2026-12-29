"""Enforce the frozen blueprint manifest and the repository write boundary."""

import subprocess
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


def git(cwd, *args):
    result = subprocess.run(["git", *args], cwd=cwd, capture_output=True, check=True, timeout=30)
    return result.stdout.decode("utf-8", errors="surrogateescape").rstrip("\n")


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

    try:
        repository = Path(git(root, "rev-parse", "--show-toplevel")).resolve()
        diff = ("diff", "--no-renames", "--name-only", "-z")
        changed = set(git(repository, *diff, BASE, "--").split("\0"))
        changed.update(git(repository, *diff, "--cached", BASE, "--").split("\0"))
        changed.update(git(repository, "ls-files", "--others", "--exclude-standard", "-z").split("\0"))
    except (OSError, subprocess.SubprocessError):
        errors.append(f"docs/blueprint: cannot compare the checkout to pinned commit {BASE}; full Git history is required")
        return errors
    for path in sorted(changed - {""}):
        if not path.startswith(("docs/blueprint/", "blitzy/documentation/")):
            errors.append(f"{path}: differs from the pinned commit outside the authorized write set")
    return errors
