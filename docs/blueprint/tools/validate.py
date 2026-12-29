"""Run the blueprint's independent package checks."""

import argparse
import os
import sys
import traceback
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path


def run_check(path: Path, root: Path) -> bool:
    name = path.stem
    title = name
    try:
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
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=tools.parent, help="blueprint directory to check")
    parser.add_argument("--check", action="append", metavar="MODULE", help="select a check by module name")
    parser.add_argument("--list", action="store_true", help="list available checks without running them")
    args = parser.parse_args()

    checks = {path.stem: path for path in sorted((tools / "checks").glob("*.py"))
              if path.is_file() and not path.name.startswith("_")}
    selected = set(args.check or checks)
    unknown = sorted(selected - checks.keys())
    if unknown:
        print(f"Unknown check module(s): {', '.join(unknown)}", file=sys.stderr)
        return 1
    if not checks:
        print("No check modules found", file=sys.stderr)
        return 1
    if args.list:
        print("\n".join(name for name in checks if name in selected))
        return 0

    root = args.root.resolve()
    results = [run_check(path, root) for name, path in checks.items() if name in selected]
    return 0 if all(results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
