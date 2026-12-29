"""Validate CycloneDX 1.6 locally and compare its inventory with both CSV exports."""

import json
import os
import subprocess
import sys
from collections import Counter
from pathlib import Path

from checks._inventory import ASSET_COLUMNS, CBOM, DEPENDENCIES, csv_rows, members

TITLE = "CSV and JSON"
BOM = "data/2-cbom.json"
SCHEMAS = ("bom-1.6.schema.json", "jsf-0.82.schema.json", "spdx.schema.json")
PREFIX = "keycloak:pqc:"
DEPENDENCY_COLUMNS = (
    "dependency_id", "registry", "package", "version", "provenance", "parent", "consuming_manifest",
    "version_source", "scope_tag", "purpose", "crypto_supplied", "crypto_used", "pqc_support",
    "pqc_source", "integration_constraint", "family_ids", "asset_ids",
)


def run(root: Path) -> list[str]:
    installed = os.environ.get("BLUEPRINT_TOOLCHAIN")
    if not installed:
        return [f"{BOM}:1: set BLUEPRINT_TOOLCHAIN to the directory created by setup_toolchain.sh"]
    toolchain = Path(installed).resolve()
    python = toolchain / "venv/bin/python"
    required = [python, *(toolchain / "schemas" / filename for filename in SCHEMAS)]
    missing = [str(path) for path in required if not path.is_file()]
    if missing:
        return [f"{BOM}:1: missing toolchain file {path}; run setup_toolchain.sh" for path in missing]
    result = subprocess.run(
        [str(python), "-B", "-m", "checks.cbom_json", str(root.resolve()), str(toolchain / "schemas")],
        cwd=Path(__file__).resolve().parents[1], capture_output=True, text=True, timeout=120, check=False,
    )
    if result.returncode:
        detail = (result.stderr or result.stdout).strip()
        return [f"{BOM}:1: toolchain validation failed (exit {result.returncode}): {detail}"]
    return json.loads(result.stdout)


def schema_failures(bom: dict, directory: Path) -> list[str]:
    from jsonschema.validators import validator_for
    from referencing import Registry, Resource

    schemas = [json.loads((directory / filename).read_text(encoding="utf-8")) for filename in SCHEMAS]
    registry = Registry().with_resources((schema["$id"], Resource.from_contents(schema)) for schema in schemas)
    validator = validator_for(schemas[0])(schemas[0], registry=registry)
    return [f"{BOM}:{error.json_path}: {error.message}" for error in validator.iter_errors(bom)]


def compare_columns(label, expected, actual):
    failures = []
    for field in expected.keys() | actual.keys():
        if field not in actual:
            failures.append((field, "missing from JSON"))
        elif field not in expected:
            failures.append((field, "unexpected in JSON"))
        elif expected[field] != actual[field]:
            failures.append((field, f"JSON {actual[field]!r} != CSV {expected[field]!r}"))
    return [f"{label}: {field}: {message}" for field, message in sorted(failures)]


def round_trip(root: Path, bom: dict) -> list[str]:
    expected = {}
    expected_provides = Counter()
    failures = []

    def add(identifier, component_type, filename, line, row):
        if identifier in expected:
            failures.append(f"{filename}:{line}: duplicate exchange identifier {identifier!r}")
        expected[identifier] = (component_type, filename, line, row)

    for line, row in csv_rows(root, CBOM, *ASSET_COLUMNS):
        if row["row_type"] == "asset":
            add(row["asset_id"], "cryptographic-asset", CBOM, line, row)
        elif row["row_type"] == "coverage":
            add(f"coverage-{row['component']}", "application", CBOM, line, row)
        else:
            failures.append(f"{CBOM}:{line}: invalid row_type {row['row_type']!r}")
    for line, row in csv_rows(root, DEPENDENCIES, *DEPENDENCY_COLUMNS):
        identifier = row["dependency_id"]
        add(identifier, "library", DEPENDENCIES, line, row)
        expected_provides.update((identifier, asset_id) for asset_id in members(row["asset_ids"]))

    assets = {identifier for identifier, (kind, *_) in expected.items() if kind == "cryptographic-asset"}
    libraries = {identifier for identifier, (kind, *_) in expected.items() if kind == "library"}
    seen = set()
    for index, component in enumerate(bom.get("components", [])):
        identifier = component.get("bom-ref")
        label = f"{BOM}:components[{index}] ({identifier})"
        if identifier in seen:
            failures.append(f"{label}: duplicate bom-ref")
        seen.add(identifier)
        if identifier not in expected:
            failures.append(f"{label}: no corresponding CSV row")
            continue
        kind, filename, line, row = expected[identifier]
        label += f" against {filename}:{line}"
        if component["type"] != kind:
            failures.append(f"{label}: expected component type {kind}")
            continue
        actual = {}
        for prop in component.get("properties", []):
            name = prop["name"]
            if not name.startswith(PREFIX):
                continue
            column = name.removeprefix(PREFIX)
            if column in actual:
                failures.append(f"{label}: repeated property {name}")
            actual[column] = prop.get("value")
        if kind == "cryptographic-asset":
            if component["name"] != row["algorithm"] or "cryptoProperties" not in component:
                failures.append(f"{label}: expected native name from algorithm and cryptoProperties")
            locator_kind = row["locator_type"]
            occurrence = {"location": row["path"]}
            if locator_kind == "line":
                try:
                    occurrence["line"] = int(row["locator"])
                except ValueError:
                    failures.append(f"{CBOM}:{line} ({identifier}): invalid line locator {row['locator']!r}")
            elif locator_kind in {"key", "entry"}:
                occurrence["additionalContext"] = row["locator"]
            if component.get("evidence", {}).get("occurrences") != [occurrence]:
                failures.append(f"{label}: evidence.occurrences does not encode the CSV path and locator")
            properties = {field: value for field, value in row.items() if field not in {"asset_id", "path", "locator"}}
        elif kind == "library":
            if component["name"] != row["package"] or component.get("version") != row["version"]:
                failures.append(f"{label}: native library name or version differs from the CSV")
            properties = {field: value for field, value in row.items() if field != "dependency_id"}
        else:
            properties = {("coverage" if field == "basis" else field): value for field, value in row.items()}
        failures.extend(compare_columns(label, properties, actual))
    for identifier in sorted(expected.keys() - seen):
        _, filename, line, _ = expected[identifier]
        failures.append(f"{filename}:{line} ({identifier}): missing component in {BOM}")

    reported_provides = Counter()
    providers = {}
    for index, entry in enumerate(bom.get("dependencies", [])):
        provider = entry["ref"]
        label = f"{BOM}:dependencies[{index}] ({provider})"
        if provider not in libraries or provider in providers:
            failures.append(f"{label}: provider must identify a unique library")
        providers[provider] = index
        if not entry.get("provides"):
            failures.append(f"{label}: missing provided asset IDs")
        for asset_id in entry.get("provides", []):
            if asset_id not in assets:
                failures.append(f"{label}: provides references unknown asset {asset_id}")
            reported_provides[provider, asset_id] += 1
    for provider, asset_id in sorted(reported_provides - expected_provides):
        failures.append(f"{BOM}:dependencies[{providers[provider]}] ({provider}): unexpected or duplicate "
                        f"provides edge to {asset_id}")
    for provider, asset_id in sorted(expected_provides - reported_provides):
        failures.append(f"{DEPENDENCIES}:{expected[provider][2]} ({provider}): missing {BOM} provides edge to {asset_id}")
    return failures


def validate(root: Path, schemas: Path) -> list[str]:
    try:
        bom = json.loads((root / BOM).read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        return [f"{BOM}:{error.lineno}:{error.colno}: {error.msg}"]
    failures = schema_failures(bom, schemas)
    if failures:
        return failures
    if bom["specVersion"] != "1.6":
        return [f"{BOM}:specVersion: expected CycloneDX 1.6"]
    return round_trip(root, bom)


if __name__ == "__main__":
    try:
        print(json.dumps(validate(Path(sys.argv[1]), Path(sys.argv[2]))))
    except ModuleNotFoundError as error:
        raise SystemExit(f"Missing {error.name} in the toolchain venv; run setup_toolchain.sh") from error
