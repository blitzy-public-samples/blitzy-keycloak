"""Resolve repository and package citations, without judging evidentiary support."""

import csv
import json
import re
import subprocess
from collections import defaultdict
from pathlib import Path, PurePosixPath

TITLE = "Citation locations"
BASE = "ce60841c614732531770409d53d214b48e085335"
PATH = r"(?:[\w.@+-]+/)+[\w.@+-]+|\.?[\w+-]+(?:\.[\w+-]+)*"
ADDRESS = re.compile(rf"(?:^|;\s*)(?P<path>{PATH}):(?P<locator>.*?)(?=;\s*(?:{PATH}):|$)")
LINES = re.compile(r"L(\d+)(?:-L?(\d+))?")
ID_RANGE = re.compile(r"((?:[\w]+-)+\d+)\s+(?:to|through)\s+((?:[\w]+-)+\d+)")
BRACKET = re.compile(r'\[((?:[^\[\]\n]|\[(?:\d+|"[^"]*")\])+)\]')
JSON_STRING = re.compile(r'"(?:[^"\\]|\\.)*"')
SELECTOR = re.compile(r'\.([\w-]+)|\[(\d+|"(?:[^"\\]|\\.)*")\]')
DEPENDENCIES = "data/2-dependency-crypto.csv"
CBOM = "data/2-cbom.json"
REST_SOURCE = "https://repo.maven.apache.org/maven2/io/rest-assured/rest-assured/6.0.1/rest-assured-6.0.1-sources.jar"
LOG_SOURCE = ("https://repo.maven.apache.org/maven2/org/jboss/logmanager/jboss-logmanager/"
              "3.2.2.Final/jboss-logmanager-3.2.2.Final-sources.jar")
REST_LOCATIONS = (
    "io/restassured/config/SSLConfig.java:L22, L279-L315",
    "io/restassured/internal/RequestSpecificationImpl.groovy:L1276-L1283",
)
EXTERNAL = {
    "DEP-336": ("io.rest-assured:rest-assured:jar:6.0.1", "crypto_used", "crypto_used", REST_SOURCE, REST_LOCATIONS),
    "DEP-3054": ("io.rest-assured:rest-assured:jar:6.0.1", "crypto_used", "crypto_used", REST_SOURCE, REST_LOCATIONS),
    "DEP-880": ("io.quarkus:quarkus-core:jar:3.40.2", "crypto_supplied", "pqc_source", LOG_SOURCE,
                ("JBoss LogManager 3.2.2.Final SyslogHandler.java:L1397-L1398",)),
}


def _collect(text, location, references, errors, external_links, excluded=()):
    for bracket in BRACKET.findall(text):
        if bracket in excluded:
            continue
        matches = list(ADDRESS.finditer(bracket))
        if not matches and re.search(r":\s*L\d", bracket):
            external_match = re.fullmatch(
                r"[\w.-]+ [\w.-]+ ([\w.]+):(L\d+(?:-L\d+)?): (https://[^\s]+)", bracket
            )
            if external_match and external_match[3].endswith(f"/{external_match[1]}#{external_match[2]}"):
                external_links.add(external_match[3])
            else:
                errors.append(f"{location}: unclassified line citation {bracket!r}")
        for match in matches:
            path, locator = match["path"], match["locator"].strip()
            if path in {"http", "https", "mailto"} or locator.startswith(("https://", "http://")):
                continue
            references.setdefault((path, locator), location)


def _external(record, location, errors):
    dependency = record.get("dependency_id")
    if dependency not in EXTERNAL:
        return None, ()
    parent, column, url_column, url, addresses = EXTERNAL[dependency]
    if record.get("parent") != parent or url not in record.get(url_column, ""):
        errors.append(f"{location}: {dependency}: external citation source archive or parent does not match")
    for address in addresses:
        if f"[{address}]" not in record.get(column, ""):
            errors.append(f"{location}: {dependency} {column}: missing expected external citation [{address}]")
    return column, addresses


def citations(root, errors):
    references = {}
    external_links = set()
    files = [*root.glob("*.md"), *(root / "data").iterdir(), *(root / "charts").glob("*.mmd"),
             *(root / "charts").glob("*.vl.json")]
    for file in sorted(files):
        name = file.relative_to(root).as_posix()
        if file.suffix == ".csv":
            with file.open(encoding="utf-8", newline="") as stream:
                table = csv.DictReader(stream, strict=True)
                seen = set()
                for row in table:
                    location = f"{name}:{table.line_num}"
                    if None in row or None in row.values():
                        errors.append(f"{location}: wrong number of CSV cells")
                        continue
                    column, excluded = _external(row, location, errors) if name == DEPENDENCIES else (None, ())
                    if column:
                        seen.add(row["dependency_id"])
                    for field, value in row.items():
                        _collect(value, location, references, errors, external_links, excluded if field == column else ())
                    if row.get("path") and "locator" in row and not row["path"].startswith(("https://", "http://")):
                        locator = row["locator"] or "file"
                        if row.get("locator_type") == "line" and re.fullmatch(r"\d+(?:-\d+)?", locator):
                            locator = "L" + locator.replace("-", "-L")
                        references.setdefault((row["path"], locator), location)
                if name == DEPENDENCIES:
                    for dependency in sorted(EXTERNAL.keys() - seen):
                        errors.append(f"{name}: missing external citation record {dependency}")
        elif name == CBOM:
            _cbom_citations(file, name, references, errors, external_links)
        elif file.suffix in {".md", ".json", ".mmd"}:
            for number, line in enumerate(file.read_text(encoding="utf-8").splitlines(), 1):
                values = (json.loads(token) for token in JSON_STRING.findall(line)) if file.suffix == ".json" else (line,)
                for value in values:
                    _collect(value, f"{name}:{number}", references, errors, external_links)
    return references, external_links


def _cbom_citations(file, name, references, errors, external_links):
    document = json.loads(file.read_text(encoding="utf-8"))
    seen = set()
    for index, component in enumerate(document["components"], 1):
        location = f"{name}:component row {index}"
        record = {prop["name"].removeprefix("keycloak:pqc:"): prop["value"]
                  for prop in component.get("properties", ())}
        record["dependency_id"] = component.get("bom-ref")
        column, excluded = _external(record, location, errors)
        if column:
            seen.add(record["dependency_id"])
        for field, value in record.items():
            if isinstance(value, str):
                _collect(value, location, references, errors, external_links, excluded if field == column else ())
        for occurrence in component.get("evidence", {}).get("occurrences", ()):
            _collect(occurrence.get("location", ""), location, references, errors, external_links)
    for dependency in sorted(EXTERNAL.keys() - seen):
        errors.append(f"{name}: missing external citation record {dependency}")


def package_index(file):
    text = file.read_text(encoding="utf-8")
    values = set()
    if file.suffix == ".csv":
        with file.open(encoding="utf-8", newline="") as stream:
            table = csv.DictReader(stream, strict=True)
            columns = set(table.fieldnames or ())
            values.update(columns)
            for row in table:
                for value in row.values():
                    if not isinstance(value, str):
                        raise csv.Error(f"{file.name}:{table.line_num}: wrong number of CSV cells")
                    values.add(value)
                    values.update(value.split(";"))
            if file.name == "2-cbom.csv" and "asset" in values:
                values.add("asset rows")
            if file.name == "3-limit-checks.csv" and {"interface_ids", "consumer"} <= columns:
                values.update(f"{family} by exchange and consumer" for family in tuple(values)
                              if re.fullmatch(r"FAM-\d+", family))
            if file.name == "5-schedule-basis.csv" and "First project scope" in values and any(
                "verification pod" in value.casefold() for value in values
            ):
                values.add("First project scope, verification pod")
    elif file.suffix == ".md":
        values.update(re.findall(r"(?m)^#{1,6}\s+(.+?)\s*$", text))
        values.update(re.findall(r"(?m)^\|\s*((?:[A-Z]+-)+\d+)\s*\|", text))
    elif file.suffix == ".json":
        doc = json.loads(text)
        if isinstance(doc, dict):
            values.update(doc)
    return len(text.splitlines()), values


def _line_problem(locator, count):
    parts = re.split(r"[,;]\s*", locator)
    for part in parts:
        match = LINES.fullmatch(part.strip())
        if not match:
            return f"invalid line locator {part!r}"
        start, end = int(match[1]), int(match[2] or match[1])
        if not 1 <= start <= end <= count:
            return f"{part} is outside lines 1–{count} or is reversed"
    return None


def _package_problem(locator, count, values):
    if locator in values or locator == "file":
        return None
    if re.match(r"L\d", locator):
        return _line_problem(locator, count)
    for piece in re.split(r"\s*[,;]\s*", locator):
        if piece in values or (" and " in piece and all(term in values for term in piece.split(" and "))):
            continue
        if match := ID_RANGE.fullmatch(piece):
            first = match[1].rsplit("-", 1)
            last = match[2].rsplit("-", 1)
            if (first[0] == last[0] and int(first[1]) <= int(last[1])
                    and all(part in values for part in match.groups())):
                continue
        return f"no package column, row or section matches {piece!r}"
    return None


def _source_problem(path, locator, content):
    if locator == "file":
        return None
    if re.match(r"L\d", locator):
        return _line_problem(locator, len(content.splitlines()))
    if locator == "class":
        if re.search(rb"\b(?:class|interface|record|enum)\s+" + re.escape(Path(path).stem.encode()) + rb"\b", content):
            return None
    elif locator == "entries":
        if any(line.strip() and not line.lstrip().startswith(b"#") for line in content.splitlines()):
            return None
    elif locator.removeprefix("key=").startswith("$"):
        if _key_exists(path, locator.removeprefix("key="), content):
            return None
    else:
        token = locator.removeprefix("entry=")
        if token.startswith("<") and token.endswith(">"):
            token = token[1:-1]
        if re.fullmatch(r"[\w.()+/-]+", token) and re.search(
            rb"(?<![\w.])" + re.escape(token.encode()) + rb"(?![\w.])", content
        ):
            return None
    return "locator does not exist in pinned file"


def _key_exists(path, locator, content):
    matches = list(SELECTOR.finditer(locator[1:]))
    if not matches or "".join(match[0] for match in matches) != locator[1:]:
        return False
    keys = [match[1] if match[1] is not None else json.loads(match[2]) for match in matches]
    try:
        value = json.loads(content)
    except (UnicodeError, json.JSONDecodeError):
        # YAML and token-substituted JSON templates are cited by their named key.
        key = next((key for key in reversed(keys) if isinstance(key, str)), "")
        if not key:
            return False
        if Path(path).suffix in {".yaml", ".yml"}:
            return bool(re.search(rb"(?m)^\s*(?:-\s*)?[\"']?" + re.escape(key.encode()) + rb"[\"']?:", content))
        if Path(path).suffix == ".json" and len(keys) == 1:
            return bool(re.search(rb'"' + re.escape(key.encode()) + rb'"\s*:', content))
        return False
    try:
        for key in keys:
            value = value[key]
    except (KeyError, IndexError, TypeError):
        return False
    return True


def run(root: Path) -> list[str]:
    print("Citation locations: existence is not support for the cited claim.")
    try:
        return _check(root.resolve())
    except (OSError, UnicodeError, ValueError, KeyError, TypeError, csv.Error, subprocess.SubprocessError) as exc:
        return [f"Citation locations: {exc}"]


def _check(root):
    probe = subprocess.run(["git", "cat-file", "-e", f"{BASE}^{{commit}}"], cwd=root,
                           capture_output=True, timeout=15, check=False)
    if probe.returncode:
        return [(f"Citation locations: pinned commit {BASE} is missing; "
                 "fetch full history with `git fetch --unshallow origin` (shallow clone) "
                 "or `git fetch origin` (full clone without the commit).")]
    errors = []
    references, external_links = citations(root, errors)
    grouped = defaultdict(list)
    for (path, locator), location in references.items():
        grouped[path].append((locator, location))
    resolved = 0
    for path, uses in sorted(grouped.items()):
        normalized = PurePosixPath(path)
        package = root / path.removeprefix("docs/blueprint/")
        if normalized.is_absolute() or ".." in normalized.parts or not package.resolve().is_relative_to(root):
            errors.extend(f"{location}: {path}:{locator}: path escapes its citation root" for locator, location in uses)
            continue
        if package.is_file() and (normalized.parts[0] in {"data", "charts", "docs"} or package.suffix == ".md"):
            count, values = package_index(package)
            for locator, location in uses:
                if problem := _package_problem(locator, count, values):
                    errors.append(f"{location}: {path}:{locator}: {problem}")
                else:
                    resolved += 1
            continue
        result = subprocess.run(["git", "cat-file", "blob", f"{BASE}:{path}"], cwd=root,
                                capture_output=True, timeout=15, check=False)
        for locator, location in uses:
            problem = ("path does not exist at the pinned commit or in the package" if result.returncode
                       else _source_problem(path, locator, result.stdout))
            if problem:
                errors.append(f"{location}: {path}:{locator}: {problem}")
            else:
                resolved += 1
    print(f"Citation locations: {resolved} resolved of {len(references)} distinct local path and locator pairs")
    external = {address for entry in EXTERNAL.values() for address in entry[-1]}
    print(f"Citation locations: {len(external) + len(external_links)} distinct external source locations, not checked")
    for address in sorted(external_links):
        print(f"  External source, not checked: {address}")
    for dependency, (_, column, _, url, addresses) in EXTERNAL.items():
        print(f"  {dependency} {column}: {len(addresses)} external source location(s), not checked: {url}")
    return errors
