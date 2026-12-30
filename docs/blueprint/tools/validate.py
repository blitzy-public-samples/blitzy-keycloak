"""Run the blueprint's independent package checks."""

import argparse
import os
import sys
import traceback
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

REQUIRED_CHECKS = (
    "acceptance_criteria",
    "allocation",
    "asset_rows",
    "backlog_coverage",
    "cbom_json",
    "citations",
    "class_counts",
    "coverage_rows",
    "estimates",
    "joins",
    "links",
    "rendering",
    "schedule_format",
    "text_rules",
    "trace",
    "write_set",
)


def run_check(path: Path, root: Path) -> bool:
    name = path.stem
    title = name
    try:
        if not path.is_file():
            print(f"FAIL {name}: required check module {path.name} is missing")
            return False
        spec = spec_from_file_location(f"checks.{name}", path)
        if spec is None or spec.loader is None:
            raise ImportError(f"cannot load {path.name}")
        module = module_from_spec(spec)
        # Some modules need to look themselves up while defining types (e.g. dataclasses).
        sys.modules[spec.name] = module
        spec.loader.exec_module(module)
        if not isinstance(module.TITLE, str):
            raise TypeError("TITLE must be a string")
        title = module.TITLE
        failures = module.run(root)
        if not isinstance(failures, list) or not all(isinstance(item, str) for item in failures):
            raise TypeError("run(root) must return a list of failure strings")
    # A plug-in failure must not prevent the remaining checks from running.
    except (Exception, SystemExit) as exc:  # noqa: BLE001
        frames = traceback.extract_tb(exc.__traceback__)
        if isinstance(exc, SyntaxError):
            location = f"{exc.filename or path.name}:{exc.lineno or 1}"
        else:
            frame = frames[-1]
            location = f"{Path(frame.filename).name}:{frame.lineno}"
        failures = [f"{location}: {type(exc).__name__}: {exc}"]
    print(f"{'FAIL' if failures else 'PASS'} {name}: {title}")
    for failure in failures:
        print(f"  {failure}")
    return not failures


def use_toolchain_python() -> None:
    """Restart under the toolchain's interpreter, which has the PDF and schema libraries."""
    location = os.environ.get("BLUEPRINT_TOOLCHAIN")
    if not location:
        return
    venv = Path(location).expanduser().resolve() / "venv"
    python = venv / "bin/python"
    if python.is_file() and (venv / "pyvenv.cfg").is_file() and Path(sys.prefix).resolve() != venv:
        os.execv(python, [str(python), *sys.argv])


def main() -> int:
    use_toolchain_python()
    sys.dont_write_bytecode = True
    tools = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "A full run requires the pinned toolchain and a checkout with full Git history.\n"
            "See docs/blueprint/tools/README.md for prerequisites.\n"
            "From the repository root, set up the toolchain outside the checkout:\n"
            '  export BLUEPRINT_TOOLCHAIN="$HOME/.local/share/keycloak-blueprint-toolchain"\n'
            '  bash docs/blueprint/tools/setup_toolchain.sh "$BLUEPRINT_TOOLCHAIN"\n'
            "\n"
            "Run the full gate:\n"
            "  python3 docs/blueprint/tools/validate.py\n"
            "\n"
            "Run a targeted check:\n"
            "  python3 docs/blueprint/tools/validate.py --check asset_rows"
        ),
    )
    parser.add_argument("--root", type=Path, default=tools.parent, help="blueprint directory to check")
    parser.add_argument("--check", action="append", metavar="MODULE", help="select a check by module name")
    parser.add_argument("--list", action="store_true", help="list available checks without running them")
    args = parser.parse_args()

    selected = set(args.check or REQUIRED_CHECKS)
    unknown = sorted(selected.difference(REQUIRED_CHECKS))
    if unknown:
        print(f"Unknown check module(s): {', '.join(unknown)}", file=sys.stderr)
        return 1
    checks = [tools / "checks" / f"{name}.py" for name in REQUIRED_CHECKS if name in selected]
    if args.list:
        for path in checks:
            if path.is_file():
                print(path.stem)
        return 0

    root = args.root.resolve()
    results = [run_check(path, root) for path in checks]
    return 0 if all(results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
