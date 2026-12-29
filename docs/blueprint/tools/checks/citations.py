"""Resolve repository and package citations, without judging evidentiary support."""

import csv
import json
import re
import subprocess
from collections import defaultdict
from pathlib import Path, PurePosixPath

import yaml

TITLE = "Citation locations"
BASE = "ce60841c614732531770409d53d214b48e085335"
PATH = r"(?:[\w.@+-]+/)+[\w.@+-]+|\.?[\w+-]+(?:\.[\w+-]+)*"
JSON_STRING = re.compile(r'"(?:[^"\\\n]|\\.)*"')
# A semicolon in a quoted key belongs to the selector, not to the citation list.
ADDRESS = re.compile(rf"(?:^|;\s*)(?P<path>{PATH}):(?P<locator>(?:\[{JSON_STRING.pattern}\]|.)*?)(?=;\s*(?:{PATH}):|$)")
LINES = re.compile(r"L(\d+)(?:-L?(\d+))?")
ID_RANGE = re.compile(r"((?:[\w]+-)+)([0-9]+)\s+(?:to|through)\s+((?:[\w]+-)+)([0-9]+)")
BRACKET_TOKEN = re.compile(r'[\[\]"\n]')
SELECTOR = re.compile(rf'\.([\w-]+)|\[(0|[1-9][0-9]*|{JSON_STRING.pattern})\]')
QUICKSTART_TEMPLATE = "quarkus/tests/integration/src/test/resources/quickstart-realm.json"
TEMPLATE_TOKEN = re.compile(rf'{JSON_STRING.pattern}|(\$\{{[A-Z_][A-Z0-9_]*:(?:true|false)\}})(?=\s*[,}}\]])')
DEPENDENCIES = "data/2-dependency-crypto.csv"
CBOM = "data/2-cbom.json"
ASSETS = "data/2-cbom.csv"
RULES = "data/2-business-rules.csv"
# These proposed rules do not describe an existing implementation.
PROPOSED_RULES_WITHOUT_LOCATORS = {"BR-F-13", "BR-F-20", "BR-F-22", "BR-F-23", "BR-F-24", "BR-F-30"}
LOCATOR_TABLES = {
    ASSETS: {"locator_type", "row_type"},
    RULES: {"rule_id", "state"},
    "data/2-findings.csv": set(),
    "data/3-external-interfaces.csv": set(),
    "data/3-limit-checks.csv": set(),
    "data/4-parity.csv": set(),
}
TABLE_SEPARATOR = re.compile(r"\|?\s*:?-+:?\s*(?:\|\s*:?-+:?\s*)+\|?")
TABLE_PIPE = re.compile(r"(?<!\\)\|")
# Identify evidence-bearing cells by their headings, not by citations already in the rows.
# Uncited protected-flow rows use the register/CBOM IDs or adjacent cited text instead.
CLAIM_COLUMNS = {
    "2-business-rules-and-security.md": {
        "Current behavior and evidence": (), "Outcome on failure or absence": (),
        "Pinned evidence": (), "What the source supports": (), "Source evidence": (),
    },
    "3-target-design.md": {
        "Boundary and pinned evidence": ("E7",),  # Proposed checkpoint; points to Document 2.
        "ML-KEM reporting": (), "Evidence and gate": (), "Boundary and required capability": (),
        "ArtifactResolve request consumers": (), "ArtifactResponse reply consumers": (),
        "Protection and evidence": ("TA07", "TA12", "TA24", "TR10", "TR11", "TR20", "TR29", "TR31", "TR32", "TR35"),
    },
    "4-requirements-and-acceptance.md": {
        "Existing behavior and proposed outcome": (), "Evidence and acceptance relevance": (),
    },
    "5-implementation-plan.md": {"Required coexistence and partner test": ()},
}
# Stable prose leads identify existing-system claims in otherwise mixed sections.
CLAIM_LEADS = {
    "2-business-rules-and-security.md": re.compile(
        r"^(?:The inventory identifies |\*\*(?:BR-C-\d+|F-007|F-012)\.\*\*)"
    ),
    "3-target-design.md": re.compile(r"^\*\*CB-CON-\d+\*\*"),
    "5-implementation-plan.md": re.compile(
        r"^(?:The measured baseline |The documentation reactor |Those workflows can still start "
        r"|\*\*(?:Token revocation|Broker token retrieval|Token-based logout)\.\*\*)"
    ),
}
# These sections mix current behavior with proposed work. Match stable claim leads
# within each section so nearby proposals and package cross-references cannot supply
# the repository address for a current-system claim.
PINNED_CLAIM_LEADS = {
    "2-business-rules-and-security.md": {
        "Current-state business rules": (
            r"The client-policy executors|\*\*BR-C-\d+\.\*\*|If neither input is nonblank"
            r"|Health can be routed|Legacy observability routes|Without that override"
            r"|Replace an unusable database certificate"
        ),
        "Cryptographic context": (
            r"The main HTTPS listener|Read the health-probe hop|Key lookup is a control relationship"
            r"|Encryption at rest inside the database"
        ),
        "Inventory and risk": r"The generated fencing Lambda|Three Infinispan manifests|Three Keycloak manifests",
        "Post-quantum capabilities and their limits": r"The feature registry declares",
        "Dependency evidence": (
            r"For example, the Oracle distribution test|The main and management HTTPS mappers"
            r"|FIPS mode disables|Both container recipes|The server checks hybrid groups"
            r"|The server configures the default or FIPS provider"
        ),
        "Worked example: Cluster certificates": r"The traced PROD asset|Under .*\(BR-C-029\)",
    },
    "3-target-design.md": {
        "Target-state architecture": r"For E2, Quarkus fails startup|Only when no provider is installed",
        "Policy and transport boundaries": (
            r"For applicable external tokens, current signing|Client-signature verification has its own registry"
            r"|Registration and discovery do not prefer|The wallet issuance endpoint validates"
            r"|The experimental feature prefers|The main listener's protocol|TLS 1\.2 remains classical"
            r"|SMTP sets|The packaged SAML adapter passes|Startup fails for|The deployment processor schedules"
            r"|The OAuth ML-DSA feature guard|WebAuthn ML-DSA depends"
        ),
        "Provider capabilities and verification": (
            r"The default provider's bundled|The Elytron path delegates|Its certificate path"
            r"|Neither FIPS mode|The separate FIPS certificate implementation"
        ),
        "Replacement map and gates": (
            r"The experimental OAuth ML-DSA feature|Generation defaults to|The existing direct JWE route"
            r"|Restart-cookie decoding looks up|If JWE handling throws|CIBA request identifiers also use"
        ),
        "Encoded-message limits": (
            r"The HTTP form limit|The authorization parser checks|PAR rejects|PAR checks|The stock limit"
            r"|SAML POST has a separate limit|Keycloak's default resolver|`SimpleHttp` reads the response"
            r"|Regular token client authentication precedes|UMA authenticates within the grant"
        ),
        "Version and dependency gates": r"The Keycloak database mapper|The Keycloak guide gives|The FIPS guide reports",
        "Target integration architecture": r"The database stores|Separately, the configured realm vault",
        "External interfaces": r"The optional hostname diagnostic|The browser opens|The generated ServiceMonitor",
        "Agility by component and area": (
            r"The OIDC client form already consumes|The SAML and OTP controls backed by local literals"
            r"|The runtime syslog option and mapper"
        ),
        "Protected-data flows": (
            r"A terminating proxy owns|TR01 can carry|The outbound hops below use|With (?:Apache|Vert\.x) selected"
            r"|On that Apache path|CB-IAM-5290 identifies|The PostgreSQL mapper can set"
        ),
        "WebAuthn enrollment policy": (
            r"The server converts supported realm policy|The shared login theme renders"
            r"|\*\*CB-CON-\d+\*\*|During registration verification"
        ),
        "Representative component and proposed proof slice": r"The worked example starts at",
    },
    "4-requirements-and-acceptance.md": {
        "Functional parity matrix": r"The broker checks the required signatures",
        "Verification boundaries and controls": (
            r"The Java 27 hybrid CI job|The FIPS unit and integration container scripts|T-23 and T-24 have a partial baseline"
        ),
        "Complete-message checks": r"Keycloak passes the EXT-54 response entity stream",
        "Representative component and proposed proof slice": r"The present default uses",
    },
    "5-implementation-plan.md": {
        "Defined scope of delivery": r"Text files contribute their newline counts|The documentation reactor|Those workflows",
        "Proposed proof slice": r"The proposed slice changes",
        "Codebase boundary and benchmark": r"For the target technical stack, the Keycloak guide|The guide records integration testing",
        "Migration strategy": (
            r"The default outbound HTTP client factory|Otherwise it logs a warning|Realm asymmetric token signing"
            r"|Verification by key ID|JWKS publishes|OIDC discovery derives|For a (?:legacy offline|client JWE|legacy encrypted restart)"
        ),
        "Inbound application and broker cutover": (
            r"\*\*(?:Token revocation|Broker token retrieval|Token-based logout)\.\*\*|If DPoP is enabled"
            r"|When client policy applies the mutual TLS|Opt-in version 2 POST|A signed client assertion is one selectable"
            r"|When DPoP is required, the verifier checks|The handler delegates|The refresh-token verifier checks"
        ),
        "WebAuthn rollout and recovery": r"A preserved record alone does not preserve sign-in",
        "Evidence to collect at the enforcing boundary": (
            r"- \*\*FIPS:\*\*|The OAuth ML-DSA feature guard|The existing dedicated hybrid fork|FIPS jobs use"
            r"|The pinned `WebAuthnMLDSATest`|The virtual test does not establish"
        ),
    },
}
# Only these rows of mixed tables assert a repository boundary in the selected column.
PINNED_CLAIM_ROWS = {
    "2-business-rules-and-security.md": {
        "Basis and repository evidence": {
            "2.1 Feature Catalog", "5.1.1 System Overview", "6.4.3 Data Protection", "6.6 Testing Strategy", "8.5 CI/CD Pipeline",
        },
    },
    "3-target-design.md": {
        "Boundary and implication": {"LC-001 to LC-034, LC-190 to LC-195: JOSE query, headers and forms"},
    },
    "5-implementation-plan.md": {
        "Specification and extrapolation implication": {"Target technical stack"},
        "Responsibility": {"Certificate SPI and provider factory", "Database-backed credentials", "File-backed credentials"},
    },
}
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


def _brackets(text):
    # Keep unsupported nested selectors intact so locator validation can reject them.
    starts = []
    offset = 0
    while match := BRACKET_TOKEN.search(text, offset):
        offset = match.end()
        token = match[0]
        if token == "[":
            starts.append(offset)
        elif token == "]" and starts:
            bracket = text[starts.pop():match.start()]
            if starts and JSON_STRING.fullmatch(bracket):
                continue  # A quoted selector is part of its enclosing citation.
            if "[" not in bracket or ADDRESS.match(bracket):
                yield bracket
        elif token == '"' and len(starts) > 1 and (string := JSON_STRING.match(text, match.start())):
            offset = string.end()
        elif token == "\n":
            starts.clear()


def _collect(text, location, references, errors, external_links, excluded=()):
    found_local = set()
    for bracket in _brackets(text):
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
            references.setdefault((path, locator), {}).setdefault("", location)
            if locator:
                found_local.add(path)
    return found_local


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


def _csv_reference(name, row, location, references, errors):
    path = row.get("path", "").strip()
    locator = row.get("locator", "").strip()
    kind = row.get("locator_type", "").strip()
    if name == ASSETS and row["row_type"] != "asset":
        return
    if (name == RULES and row["state"] == "future"
            and row["rule_id"] in PROPOSED_RULES_WITHOUT_LOCATORS and not (path or locator)):
        return

    local_path = path and not path.startswith(("https://", "http://"))
    if name in LOCATOR_TABLES:
        if not local_path:
            errors.append(f"{location}: missing required local path")
        if name == ASSETS and kind not in {"file", "line", "entry", "key"}:
            errors.append(f"{location}: missing or invalid required locator_type")
        if name == ASSETS and kind == "file":
            if locator:
                errors.append(f"{location}: file locator must be empty")
            locator = "file"
        elif not locator:
            errors.append(f"{location}: missing required locator")
    if local_path and locator:
        if kind == "line" and re.fullmatch(r"\d+(?:-\d+)?", locator):
            locator = "L" + locator.replace("-", "-L")
        references.setdefault((path, locator), {}).setdefault(kind, location)


def _table_cells(line):
    cells = TABLE_PIPE.split(line.removeprefix("|"))
    if cells[-1] == "" and len(cells) > 1:
        cells.pop()
    return [cell.strip() for cell in cells]


def _is_package_file(path, candidate):
    return candidate.is_file() and (PurePosixPath(path).parts[0] in {"data", "charts", "docs"} or candidate.suffix == ".md")


def _has_pinned_citation(paths, root):
    return any(not _is_package_file(path, root / path.removeprefix("docs/blueprint/")) for path in paths)


def _markdown_citations(file, name, references, errors, external_links):
    rules = CLAIM_COLUMNS.get(name, {})
    pinned_rows = PINNED_CLAIM_ROWS.get(name, {})
    pinned_leads = PINNED_CLAIM_LEADS.get(name, {})
    lead = CLAIM_LEADS.get(name)
    lines = file.read_text(encoding="utf-8").splitlines()
    section = ""
    columns = []
    for index, line in enumerate(lines):
        location = f"{name}:{index + 1}"
        stripped = line.strip()
        if heading := re.fullmatch(r"#{1,6}\s+(.+)", stripped):
            section = heading[1]
        if "|" not in stripped:
            columns = []
        elif index + 1 < len(lines) and TABLE_SEPARATOR.fullmatch(lines[index + 1].strip()):
            columns = [(col, heading) for col, heading in enumerate(_table_cells(stripped))
                       if heading in rules or heading in pinned_rows]
        elif columns and not TABLE_SEPARATOR.fullmatch(stripped):
            cells = _table_cells(stripped)
            local = [_collect(cell, location, references, errors, external_links) for cell in cells]
            for col, heading in columns:
                paths = local[col] if col < len(local) else ()
                if cells[0] in pinned_rows.get(heading, ()) and not _has_pinned_citation(paths, file.parent):
                    errors.append(f"{location}: {cells[0]} ({heading}): missing required pinned repository citation")
                elif heading in rules and cells[0] not in rules[heading] and not paths:
                    errors.append(f"{location}: {cells[0]} ({heading}): missing required local citation")
            continue
        local = _collect(line, location, references, errors, external_links)
        if (pinned := pinned_leads.get(section)) and re.match(pinned, stripped):
            if not _has_pinned_citation(local, file.parent):
                errors.append(f"{location}: existing-system claim is missing a required pinned repository citation")
        elif name in CLAIM_COLUMNS and (stripped.startswith("**Evidence limits.**") or (lead and lead.match(stripped))):
            if not local:
                errors.append(f"{location}: existing-system claim is missing a required local citation")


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
                if name in LOCATOR_TABLES:
                    required = {"path", "locator"} | LOCATOR_TABLES[name]
                    if missing := required.difference(table.fieldnames or ()):
                        errors.append(f"{name}: missing required locator columns: {', '.join(sorted(missing))}")
                        continue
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
                    if name in LOCATOR_TABLES or "locator" in row:
                        _csv_reference(name, row, location, references, errors)
                if name == DEPENDENCIES:
                    for dependency in sorted(EXTERNAL.keys() - seen):
                        errors.append(f"{name}: missing external citation record {dependency}")
        elif name == CBOM:
            _cbom_citations(file, name, references, errors, external_links)
        elif file.suffix == ".md":
            _markdown_citations(file, name, references, errors, external_links)
        elif file.suffix in {".json", ".mmd"}:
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
    row_ids = set()
    if file.suffix == ".csv":
        with file.open(encoding="utf-8", newline="") as stream:
            table = csv.DictReader(stream, strict=True)
            headers = table.fieldnames or ()
            columns = set(headers)
            values.update(columns)
            id_field = {"2-cbom.csv": "asset_id", "5-backlog.csv": "id"}.get(file.name, next(iter(headers), ""))
            for row in table:
                primary_id = row.get(id_field, "")
                if primary_id:
                    row_ids.add(primary_id)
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
        row_ids.update(re.findall(r"(?m)^\|\s*((?:[A-Z]+-)+\d+)\s*\|", text))
        values.update(row_ids)
    elif file.suffix == ".json":
        doc = json.loads(text)
        if isinstance(doc, dict):
            values.update(doc)
    return len(text.splitlines()), values, row_ids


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


def _range_problem(match, row_ids):
    prefix, first, end_prefix, last = match.groups()
    start, end = int(first), int(last)
    width = len(first)
    if prefix != end_prefix or start > end or last != f"{end:0{width}d}":
        return f"invalid package ID range {match[0]!r}"
    for number in range(start, end + 1):
        member = f"{prefix}{number:0{width}d}"
        if member not in row_ids:
            return f"package ID range {match[0]!r} is missing {member}"
    return None


def _package_problem(locator, count, values, row_ids):
    if locator == "file":
        return None
    if re.match(r"L\d", locator):
        return _line_problem(locator, count)
    for piece in re.split(r"\s*[,;]\s*", locator):
        if match := ID_RANGE.fullmatch(piece):
            if problem := _range_problem(match, row_ids):
                return problem
        elif (locator not in values and piece not in values
              and not (" and " in piece and all(term in values for term in piece.split(" and ")))):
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
    elif _entry_exists(locator, content):
        return None
    return "locator does not exist in pinned file"


def _entry_exists(locator, content):
    token = locator.removeprefix("entry=")
    if token.startswith("<") and token.endswith(">"):
        token = token[1:-1]
    return bool(re.fullmatch(r"[\w.()+/-]+", token) and re.search(
        rb"(?<![\w.])" + re.escape(token.encode()) + rb"(?![\w.])", content
    ))


def _locator_problem(path, locator, kind, content, package=None):
    if kind == "file":
        return None  # CSV collection already checked that the locator field is empty.
    if not locator:
        return "missing locator"
    if kind == "key" or (not kind and locator.startswith(("$", "key="))):
        selector = locator.removeprefix("key=")
        if not _key_exists(path, selector, content):
            return "structured locator does not exist or is not a supported rooted key path"
        return None
    if kind == "line":
        return _line_problem(locator, len(content.splitlines()))
    if kind == "entry":
        return None if _entry_exists(locator, content) else "entry locator does not exist"
    if kind:
        return "invalid locator type"
    if package is not None:
        return _package_problem(locator, *package)
    return _source_problem(path, locator, content)


def _structured_value(path, content):
    suffix = Path(path).suffix.lower()
    if suffix in {".yaml", ".yml"}:
        return yaml.safe_load(content)
    if suffix in {".json", ".jwks"}:
        if path == QUICKSTART_TEMPLATE:
            # This template has an unquoted boolean interpolation. Keep quoted text
            # unchanged and substitute only a structural value, not deployer data.
            content = TEMPLATE_TOKEN.sub(lambda match: "null" if match[1] else match[0], content.decode("utf-8"))
        return json.loads(content)
    raise ValueError("unsupported structured locator format")


def _key_exists(path, locator, content):
    if not locator.startswith("$"):
        return False
    selector = locator[1:]
    matches = list(SELECTOR.finditer(selector))
    if not matches or "".join(match[0] for match in matches) != selector:
        return False
    try:
        keys = [match[1] if match[1] is not None else json.loads(match[2]) for match in matches]
        value = _structured_value(path, content)
    except (ValueError, yaml.YAMLError, RecursionError):
        return False
    for key in keys:
        if isinstance(key, str) and isinstance(value, dict) and key in value:
            value = value[key]
        elif isinstance(key, int) and isinstance(value, list) and key < len(value):
            value = value[key]
        else:
            return False
    return True


def run(root: Path) -> list[str]:
    print("Citation locations: existence and required presence checked; evidentiary support requires editorial review.")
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
    for (path, locator), locations in references.items():
        grouped[path].append((locator, locations))
    resolved = 0
    for path, uses in sorted(grouped.items()):
        normalized = PurePosixPath(path)
        package = root / path.removeprefix("docs/blueprint/")
        if normalized.is_absolute() or ".." in normalized.parts or not package.resolve().is_relative_to(root):
            for locator, locations in uses:
                for location in set(locations.values()):
                    errors.append(f"{location}: {path}:{locator}: path escapes its citation root")
            continue
        index = None
        if _is_package_file(path, package):
            index = package_index(package)
            content = package.read_bytes()
        else:
            result = subprocess.run(["git", "cat-file", "blob", f"{BASE}:{path}"], cwd=root,
                                    capture_output=True, timeout=15, check=False)
            content = None if result.returncode else result.stdout
        for locator, locations in uses:
            valid = True
            for kind, location in locations.items():
                problem = ("path does not exist at the pinned commit or in the package" if content is None
                           else _locator_problem(path, locator, kind, content, index))
                if problem:
                    errors.append(f"{location}: {path}:{locator}: {problem}")
                    valid = False
            resolved += valid
    if not resolved:
        errors.append("Citation locations: no eligible distinct local path and locator pairs resolved")
    print(f"Citation locations: {resolved} resolved of {len(references)} distinct local path and locator pairs")
    external = {address for entry in EXTERNAL.values() for address in entry[-1]}
    print(f"Citation locations: {len(external) + len(external_links)} distinct external source locations, not checked")
    for address in sorted(external_links):
        print(f"  External source, not checked: {address}")
    for dependency, (_, column, _, url, addresses) in EXTERNAL.items():
        print(f"  {dependency} {column}: {len(addresses)} external source location(s), not checked: {url}")
    return errors
