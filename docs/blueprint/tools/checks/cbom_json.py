"""Validate CycloneDX 1.6 locally and compare its inventory with both CSV exports."""

import json
import os
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path

from checks._inventory import (
    ASSET_COLUMNS,
    CBOM,
    DEPENDENCIES,
    DEPENDENCY_COLUMNS,
    csv_rows,
    members,
)

TITLE = "CSV and JSON"
BOM = "data/2-cbom.json"
SCHEMAS = ("bom-1.6.schema.json", "jsf-0.82.schema.json", "spdx.schema.json")
PREFIX = "keycloak:pqc:"

# Normalize the algorithm identifiers used by the inventory to CycloneDX primitives.
PRIMITIVE_PATTERNS = (
    ("mac", r"HMAC(?:-SHA\d+)?|HS(?:256|384|512)"),
    ("hash", r"MD5|SHA(?:3)?-\d+"),
    ("signature", r"DSA-SHA1|ECDSA(?:-SHA-\d+)?|Ed(?:DSA|25519|448)|ML-DSA(?:-\d+)?"
                  r"|(?:ES|PS|RS)\d+|RSA-SHA-\d+|RSA-SHA\d+-MGF1|RSASSA-PSS|SHA\d+withECDSA"),
    ("pke", r"(?:XML Encryption (?:1\.1 )?)?RSA-OAEP(?:-256)?|RSA1_5"),
    ("ae", r"A(?:128|192|256)(?:GCM|CBC-HS\d+)|AES(?:-\d+)?-GCM|AES/GCM/NoPadding|AES-CBC-HMAC"
           r"|aes(?:128|256)-cts-hmac-sha1-96|des-cbc-md5|des3-cbc-sha1-kd|rc4-hmac"),
    ("block-cipher", r"AES(?:-\d+)?(?:-CBC)?|AES/CBC/PKCS[57]Padding|3DES-CBC"),
    ("key-agree", r"ECDH(?:E|-ES(?:\+A\d+KW)?)?|X(?:25519|448)|ffdhe\d+|secp\d+r1"),
    ("combiner", r"(?:X25519|SecP(?:256|384)r1)MLKEM\d+"),
    ("xof", r"SHAKE256"),
    ("kdf", r"Argon2(?:d|i|id)?|PBKDF2(?:-HMAC-SHA\d+)?"),
    ("other", r"A\d+KW|AES-\d+ KeyWrap|CRAM-MD5|DIGEST-MD5|MGF1-SHA256|Math\.random|SCRAM-SHA-512|dir"),
    ("unknown", r"UNKNOWN|RSA|SHA1PRNG"),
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


def algorithm_properties(row):
    algorithm, parameters, purpose = (row[field] for field in ("algorithm", "parameter_size", "purpose"))
    properties = {}
    if algorithm == "EC":
        # An EC key type alone is not a signature or agreement operation.
        properties["primitive"] = ("unknown",)
        if re.search(r"\bECDH\b", purpose, re.I):
            properties["primitive"] = ("key-agree", "unknown")
        elif re.search(r"\b(?:signing|signature|verification)\b", purpose, re.I):
            properties["primitive"] = ("signature", "unknown")
    elif algorithm == "DSA":
        properties["primitive"] = ("signature", "unknown")
    elif algorithm == "AES-128" and re.search(r"\bwrapping key\b", purpose, re.I):
        properties["primitive"] = "other"
    else:
        for primitive, pattern in PRIMITIVE_PATTERNS:
            if re.fullmatch(pattern, algorithm):
                properties["primitive"] = primitive
                break

    if parameters and parameters != "UNKNOWN":
        properties["parameterSetIdentifier"] = parameters
        # A named SHAKE profile can be projected without claiming a specific output size.
        if algorithm == "SHAKE256" and parameters.startswith(f"{algorithm} profile;"):
            properties["parameterSetIdentifier"] = (algorithm, parameters)
    if curve := re.match(r"(?:[PK]-\d+|Ed(?:25519|448)|X(?:25519|448))\b", parameters):
        properties["curve"] = curve[0]

    if mode := re.search(r"(?:^|[-/]|^A\d+)(CBC|GCM)(?=$|[-/])", algorithm, re.I):
        properties["mode"] = mode[1].lower()
    elif re.fullmatch(r"aes(?:128|256)-cts-hmac-sha1-96", algorithm):
        # CycloneDX 1.6 has no ciphertext-stealing mode.
        properties["mode"] = "other"
    if re.search(r"\bOAEP\b", algorithm):
        properties["padding"] = "oaep"
    elif algorithm == "RSA1_5":
        properties["padding"] = "pkcs1v15"
    elif padding := re.search(r"/(PKCS[57])Padding$", algorithm):
        properties["padding"] = padding[1].lower()
    return properties


def material_properties(row):
    purpose = row["purpose"].lower()
    types = set(re.findall(r"\b(private|public|secret)[ -]key\b", purpose))
    if "provider secret material" in purpose:
        types.add("secret")
    if len(types) != 1:
        return {}
    (kind,) = types
    properties = {"type": f"{kind}-key"}
    # The material size is the key's size, not a digest, tag, or signer modulus.
    unit = r"(?:AES|HMAC) key" if kind == "secret" else r"RSA modulus"
    if size := re.match(rf"([0-9]+)-bit {unit}\b", row["parameter_size"]):
        properties["size"] = int(size[1])
    return properties


_TLS = r"(?:tls|https|starttls|ldaps)"
# Modifiers of the operation's object stop before a clause that can name external context.
_MODIFIERS = r"(?:(?!(?:for|from|in|into|on|over|to|using)\b)[\w.]+[ -])*"
_TLS_PURPOSES = tuple(re.compile(pattern, re.I) for pattern in (
    # Connections, negotiation and protocol settings.
    rf"(?:call|download|fetch|retrieve) .+ over {_TLS}\b",
    rf"(?:configure|verify) (?:an? )?(?:federated )?ldap (?:(?:test )?login|connectivity|bind) over {_TLS}\b",
    rf"negotiate (?:an? )?(?:(?:unconstrained|ldap) )*{_TLS}\b",
    r"make an? https request\b",
    rf"request (?:an? )?(?:embedded cache )?(?:implicit |mutual |outbound )?{_TLS}"
    r"(?: (?:connection|upgrade|for|from|to)\b|$)",
    rf"(?:activate|allow|enable|permit|require) {_MODIFIERS}{_TLS}"
    r"(?: (?:certificates|listener|transport|on|for|in|using|by|with|without)\b|$)",
    rf"(?:configure|default|restrict|select|set(?: up)?) {_MODIFIERS}{_TLS} "
    r"(?:\d|connection|credentials|listener(?! (?:key|trust) store path\b)|policy|protocol|scheme|transport)\b",
    rf"(?:configure|select) {_TLS} (?:on|for)\b",
    rf"configure (?:embedded cache mutual|implicit smtp|smtp|ldap) {_TLS}(?: in\b|$)",
    rf"(?:apply|override|reject|construct) {_MODIFIERS}{_TLS} (?:named groups|renegotiation|transport|clienthello)\b",
    rf"(?:configure .+ to use|default .+ to(?: inherit .+)?|set .+ connection url to) {_TLS}\b",
    rf"forward configured (?:or inherited )?cipher suites for .+ {_TLS} listener\b",
    rf"verify the .+ server on the outbound jdbc {_TLS} connection\b",
    # Transport engines, as distinct from inputs like a separate random-number generator.
    rf"(?:build|configure|construct|create|initialize|select|use) {_MODIFIERS}(?:jsse|{_TLS}) "
    r"(?:context|socket factory)\b",
    rf"(?:configure|select) (?:the )?trust socket factory for (?:implicit )?(?:ldap )?{_TLS}\b",
    rf"register {_MODIFIERS}{_TLS} (?:trust implementation|(?:transport )?configuration implementation|provider)\b",
    rf"register (?:the ldap federation provider for implicit {_TLS} and starttls connections"
    rf"|test email sender overrides with smtp {_TLS} support)\b",
    # Transport trust, endpoint identity and client authentication.
    rf"(?:apply|configure|default|permit|select|set|verify) {_MODIFIERS}{_TLS} "
    r"(?:certificate authentication|certificate verification|client authentication|hostname|"
    r"peer (?:certificate verification|hostname|validation)|trust(?! (?:store|using|from)\b))\b",
    rf"(?:apply|configure|disable|set) {_MODIFIERS}(?:certificate |hostname |certificate and hostname )"
    rf"(?:checking|verification(?: policy)?|trust policy) (?:only )?(?:for|in|on) {_MODIFIERS}{_TLS}\b",
    rf"(?:apply|configure|permit|select|set) {_MODIFIERS}(?:hostname (?:policy|verification policy|verifier)|"
    r"certificate trust strategy|trust anchors|certificate authentication|peer trust) "
    rf"(?:for|to) (?:[\w.]+[ -])*{_TLS}\b",
    rf"(?:acquire|configure|initialize|select|conditionally set) {_MODIFIERS}(?:jsse|{_TLS}) "
    r"(?:certificate |private-)?(?:key|trust)[ -]manager\b",
    rf"(?:configure|initialize|select) {_MODIFIERS}(?:key|trust)[ -]manager for (?:[\w.]+[ -])*{_TLS}\b",
    rf"(?:configure|supply) {_MODIFIERS}(?:trust anchors|truststore-backed peer trust) for (?:[\w.]+[ -])*{_TLS}\b",
    r"configure (?:an allowed certificate authority|client certificate matching|browser client identity) "
    r"for (?:oauth )?mutual tls\b",
    r"(?:parse certificates from tls information|build a certificate path for a tls client certificate) "
    r"forwarded by \w+\b",
    r"bind oauth access tokens to the tls client certificate\b",
    # Provisioning inputs for a TLS endpoint or its fixture, not generic keystore handling.
    rf"(?:configure|mount) {_MODIFIERS}{_TLS} "
    r"(?:listener certificate|termination credentials|client certificate|key and certificate)\b",
    rf"configure {_MODIFIERS}certificate and (?:encrypted )?private key(?: material)? "
    rf"for {_MODIFIERS}{_TLS} (?:endpoints?|listener)\b",
    rf"configure {_MODIFIERS}listener certificate and key from (?:[\w.]+[ -])*{_TLS} secret\b",
    r"(?:configure|default to|attach|load|import) (?:[\w'.]+[ -])*"
    rf"(?:truststore|trust material|identity key material|public certificate) (?:for|into) {_MODIFIERS}{_TLS}"
    r"(?: test truststore| integration test|$)",
    rf"(?:configure|open) {_MODIFIERS}{_TLS} (?:truststore|trust store|client keystore|"
    r"client (?:credential container|certificate keystore))\b(?! in \w+ format)",
    rf"(?:default|dispatch) {_MODIFIERS}{_TLS} (?:key or trust container|trust certificate format)\b",
    rf"configure an? pkcs12 key container for {_MODIFIERS}https listener\b",
    r"create an? (?:jks|pkcs12) keystore container for an? tls certificate fixture\b",
    r"load public certificate trust material from a local store for admin cli https\b",
    r"select an in-memory keystore for cluster tls managers\b",
    r"decode the persisted jgroups transport (?:certificate|private key|public key)\b",
    # JDBC driver settings and trust inputs; these do not determine the negotiated protocol parameters.
    r"request (?:encrypted .+ jdbc transport|.+ jdbc server identity verification)\b",
    r"(?:configure|forward) (?:[\w.]+[ -])*jdbc (?:truststore|trust certificate|root certificate) "
    r"for (?:database )?server (?:identity )?verification\b",
))

# For terse purposes, require a basis statement about the same setting rather than an incidental TLS mention.
_TLS_BASIS = tuple((re.compile(purpose, re.I), re.compile(basis, re.I)) for purpose, basis in (
    (r"verify the .+ server certificate chain", r"jdbc url explicitly requires transport encryption"),
    (r"configure management listener client authentication", r"sets management https client authentication"),
    (r"configure .+ trust material in the operator truststore integration test", r"configures a .+ as a trust source"),
    (r"configure the test server truststore for smtp peer certificates",
     r"sets the server truststore path for outbound smtp tls"),
    (r"configure truststore selection in the ldap group test fixture", r"selects the truststore socket factory"),
    (r"configure hostname verification for the test administration client",
     r"rest client fixes its hostname verification policy"),
    (r"configure optional hostname verification policy in the file truststore test", r"fixture configures any\b"),
    (r"load peer trust material and the test client trust strategy", r"supplies a trust store and trustallstrategy"),
    (r"forward the configured .+ jdbc client key store for mutual tls",
     r"forwards the configured client certificate key store"),
    (r"configure the .+ server keystore for tls", r"the tls keystore setting points to"),
))


def has_tls_operation(row):
    """Recognize a direct TLS operation or setting, not a family or transport context."""
    purpose = row["purpose"]
    return any(pattern.match(purpose) for pattern in _TLS_PURPOSES) or any(
        action.match(purpose) and evidence.search(row["basis"]) for action, evidence in _TLS_BASIS
    )


def native_projections(row):
    """Derive the allowed native metadata solely from the canonical asset row."""
    algorithm = row["algorithm"]
    if row["role"] == "key-material":
        material = material_properties(row)
        return {"related-crypto-material": {"relatedCryptoMaterialProperties": material} if material else {}}

    if version := re.fullmatch(r"TLS (\d+\.\d+)", algorithm):
        return {"protocol": {"protocolProperties": {"type": "tls", "version": version[1]}}}
    if re.fullmatch(r"TLS_[A-Z0-9_]+", algorithm):
        return {"protocol": {"protocolProperties": {"type": "tls", "cipherSuites": [{"name": algorithm}]}}}

    properties = algorithm_properties(row)
    projections = {"algorithm": {"algorithmProperties": properties} if properties else {}}
    if algorithm == "UNKNOWN" and has_tls_operation(row):
        projections["protocol"] = {"protocolProperties": {"type": "tls"}}
    return projections


def compare_native_fields(label, expected, actual):
    """Compare populated fields; absent optional fields make no extra claim."""
    if not isinstance(actual, dict):
        return [f"{label}: expected a native properties object"]
    failures = []
    for field, actual_value in sorted(actual.items()):
        path = f"{label}.{field}"
        if field not in expected:
            failures.append(f"{path}: no supporting CSV evidence")
            continue
        csv_value = expected[field]
        if isinstance(csv_value, dict):
            failures.extend(compare_native_fields(path, csv_value, actual_value))
        elif isinstance(csv_value, tuple):
            if actual_value not in csv_value:
                failures.append(f"{path}: expected one of the CSV-backed values {csv_value!r}")
        elif actual_value != csv_value:
            failures.append(f"{path}: expected CSV-backed value {csv_value!r}")
    return failures


def compare_crypto_properties(label, row, actual):
    label += ": cryptoProperties"
    if not isinstance(actual, dict):
        return [f"{label}: missing native crypto properties object"]
    projections = native_projections(row)
    asset_type = actual.get("assetType")
    if not isinstance(asset_type, str) or asset_type not in projections:
        return [f"{label}.assetType: expected a CSV-backed asset type ({', '.join(sorted(projections))})"]
    return compare_native_fields(label, projections[asset_type],
                                 {field: value for field, value in actual.items() if field != "assetType"})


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
        if kind != "cryptographic-asset" and "cryptoProperties" in component:
            failures.append(f"{label}: cryptoProperties: no supporting CSV asset row")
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
            if component["name"] != row["algorithm"]:
                failures.append(f"{label}: name: expected CSV algorithm {row['algorithm']!r}")
            failures.extend(compare_crypto_properties(label, row, component.get("cryptoProperties")))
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
