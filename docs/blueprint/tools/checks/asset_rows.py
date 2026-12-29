"""Validate canonical CBOM asset identities and classification metadata."""

import re
from pathlib import Path, PurePosixPath

from checks._inventory import (
    ASSET_COLUMNS,
    CBOM,
    CLASSES,
    COMPONENTS,
    ROLES,
    SCOPES,
    csv_rows,
)

TITLE = "Asset rows"
LOCATORS = ("file", "line", "key", "entry")
LEVELS = ("1", "2", "3", "4", "5")
OWNER_PREFIXES = {
    "CON": ("js/", "themes/", "rest/admin-ui-ext/"),
    "DOC": ("docs/",),
    "GOV": ("distribution/", "misc/", "boms/", "dependencies/", "skills/"),
    "IAM": ("services/", "authz/", "authzen/", "rest/", "scim/", "ssf/", "common/", "core/",
            "crypto/", "server-spi/", "server-spi-private/", "saml-core/", "saml-core-api/",
            "integration/", "adapters/"),
    "IDA": ("federation/", "services/src/main/java/org/keycloak/broker/",
            "services/src/main/java/org/keycloak/social/",
            "services/src/main/java/org/keycloak/services/resources/IdentityBrokerService.java"),
    "OPR": ("operator/",),
    "PER": ("model/",),
    "RUN": ("quarkus/",),
    "TSA": ("tests/", "testsuite/", "test-framework/", "util/"),
}
OWNER_PATHS = sorted(((prefix, owner) for owner, prefixes in OWNER_PREFIXES.items() for prefix in prefixes),
                     key=lambda pair: -len(pair[0]))


def has_basis(text: str) -> bool:
    return any(char.isalpha() for char in text) and text.strip().casefold() not in {
        "unknown", "not applicable", "n/a", "none",
    }


def path_owner(path: str) -> str | None:
    for prefix, owner in OWNER_PATHS:
        if (prefix.endswith("/") and path.startswith(prefix)) or path == prefix:
            return owner
    return "GOV" if "/" not in path or path.startswith(".") else None


def determined_class(row: dict[str, str]) -> str | None:
    """Return a class only when the recorded metadata settles the deciding facts."""
    alg, size, purpose = (row[key].upper() for key in ("algorithm", "parameter_size", "purpose"))
    rsa = bool(re.match(r"^(?:RSA|(?:RS|PS)(?:256|384|512)$|XML ENCRYPTION 1\.1 RSA)", alg))
    ec = bool(re.match(r"^(?:EC(?:DH|DSA)?(?:\b|$)|ES(?:256|384|512)$|SECP)", alg))
    bits = re.match(r"(\d+)-BIT\b", size)
    modulus = re.search(r"(\d+)-BIT (?:RSA (?:SIGNER )?)?MODULUS\b", size)
    curve = re.match(r"(?:[PKB]-|SECP)(\d+)\b", size) or re.search(r"(\d+)-BIT EC (?:CURVE|KEY)", size)
    signing = re.search(r"\b(?:SIGN(?:ING|ATURES?|ER)?|VERIFY|VERIFICATION)\b", purpose)
    if (re.search(r"(?:^|[-_/])(?:MD5|3DES|DES3|DES|RC4)(?:$|[-_/])", alg)
            or alg in {"RS1", "RSA-SHA-1", "RSA-SHA1", "DSA-SHA1", "DSA-SHA-1"}
            or (rsa and modulus and int(modulus[1]) < 2048)
            or (ec and curve and int(curve[1]) < 224)
            or (alg == "DSA" and bits and int(bits[1]) < 1024)
            or (alg == "SHA-1" and "NON-SIGNATURE" not in purpose
                and re.search(r"\b(?:SIGNED|XML REFERENCE|SIGNATURE)\b", purpose))):
        return "CLASSICAL-WEAK"
    if alg == "UNKNOWN" or size == "UNKNOWN":
        return "UNKNOWN"
    # A named ECDH-ES provider profile establishes the agreement family, not the peer's curve.
    if "UNKNOWN" in size and not re.fullmatch(r"ECDH-ES(?:\+A(?:128|192|256)KW)?", alg):
        return "UNKNOWN"
    if re.search(r"ML-?KEM|ML-?DSA|SLH-?DSA", alg):
        return "PQC-PRESENT"
    if re.match(r"^(?:TLS_(?:EC)?DHE_|ECDH(?:$|-)|(?:FF)?DHE?\d*$|X(?:25519|448)$|RSA(?:1_5|-OAEP\b))", alg):
        return "Q-VULN-KX"
    if (rsa and re.search(r"\b(?:KEY TRANSPORT|KEY WRAP(?:PING)?|ENCRYPTION (?:KEY|CERTIFICATE)|"
                          r"DECRYPTION KEY|RECIPIENT (?:RSA )?KEY)\b", purpose)
            or ec and re.search(r"\b(?:KEY EXCHANGE|KEY AGREEMENT|SHARED SECRET)\b", purpose)):
        return "Q-VULN-KX"
    if re.match(r"^(?:ECDSA(?:$|-)|ES(?:256|384|512)$|ED(?:DSA|25519|448)$|DSA$|"
                r"RSA-SHA|RSASSA-PSS$|(?:RS|PS)(?:256|384|512)$)", alg) or ((rsa or ec) and signing):
        return "Q-VULN-SIG"
    if re.search(r"HMAC-SHA-?1(?:$|-)", alg):
        return "Q-RESIZE"
    aes = re.search(r"(?:^A(?:ES[_ -]?)?|TLS_AES_)(128|192|256)", alg)
    if aes or (alg.startswith("AES") and bits):
        width = int(aes[1] if aes else bits[1])
        if width in {128, 192, 256}:
            return "Q-SAFE" if width == 256 else "Q-RESIZE"
    if alg == "SHA-1" and re.search(r"THUMBPRINT|OCSP|ARTIFACT SOURCE|CHECKSUM|SIDECARS|OAEP", purpose):
        return "Q-RESIZE"
    if re.fullmatch(r"SHA-(384|512)|HS(256|384|512)|HMAC-SHA-?(256|384|512)|"
                    r"PBKDF2-HMAC-SHA-?(256|384|512)|ARGON2(?:ID|I|D)?", alg):
        return "Q-SAFE"
    if alg == "SHA-256":
        if row["data_longevity"] in LEVELS[:3] or re.search(r"\b(?:HMAC|PASSWORD HASH)\b", purpose):
            return "Q-SAFE"
        if row["data_longevity"] in {"4", "5"} and re.search(
            r"DISCLOSURE|MDOC DATA|CERTIFICATE THUMBPRINT|VERIFIABLE CREDENTIAL SIGNING INPUT|"
            r"BIND THE OID4VP VERIFIER CLIENT IDENTIFIER", purpose,
        ):
            return "Q-RESIZE"
    return None


def risk_failures(row: dict[str, str]) -> list[str]:
    longevity, exposure, score, band = (row[key] for key in ("data_longevity", "exposure", "risk_score", "risk_band"))
    errors = []
    basis = row["score_basis"]
    if not has_basis(basis):
        errors.append("score_basis must give the score anchors and evidence or the reason scores are unknown")
    if (longevity, exposure, score, band) == ("UNKNOWN",) * 4:
        return errors
    if longevity not in LEVELS or exposure not in LEVELS:
        return [*errors, "data_longevity and exposure must both be 1 to 5 or all four score fields UNKNOWN"]
    if row["path"] not in basis and not re.search(
        r":(?:L[0-9]+|file\b|entr(?:y|ies)\b|key\b|class\b|\$|[A-Za-z_][\w-]*[.\[])", basis,
    ):
        errors.append("score_basis must identify evidence for the score anchors")
    for anchor, value in (("longevity", longevity), ("exposure", exposure)):
        match = re.search(rf"\b{anchor}\s+([1-5])\b", basis, re.IGNORECASE)
        if match and match[1] != value:
            errors.append(f"score_basis {anchor} anchor {match[1]} disagrees with the recorded value {value}")
    expected = int(longevity) * int(exposure)
    expected_band = "1" if expected >= 15 else "2" if expected >= 8 else "3"
    if score != str(expected):
        errors.append(f"risk_score {score!r} must equal {longevity} × {exposure} = {expected}")
    if band != expected_band:
        errors.append(f"risk_band {band!r} must be {expected_band} for score {expected}")
    return errors


def run(root: Path) -> list[str]:
    failures = []
    ids = {}
    tuples = {}
    previous_key = None
    previous_number = {}
    for line, row in csv_rows(root, CBOM, *ASSET_COLUMNS):
        if row["row_type"] == "coverage":
            continue
        label = f"{CBOM}:{line} ({row['asset_id']})"
        problems = []
        if row["row_type"] != "asset":
            failures.append(f"{label}: invalid row_type {row['row_type']!r}")
            continue
        identifier = row["asset_id"]
        component, path = row["component"], row["path"]
        parsed_id = re.fullmatch(r"CB-([A-Z]{3})-([0-9]{4,})", identifier)
        if not parsed_id or parsed_id[1] != component or int(parsed_id[2]) == 0:
            problems.append("asset_id must have form CB-<path owner>-nnnn with a positive suffix")
        if identifier in ids:
            problems.append(f"duplicate asset_id (first at line {ids[identifier]})")
        ids.setdefault(identifier, line)
        accountable = row["accountable_component"]
        if accountable not in COMPONENTS or row["domain"] != COMPONENTS[accountable][1]:
            problems.append("accountable_component and domain must identify a matching component and domain")
        if component in COMPONENTS and accountable != component:
            problems.append("component-owned assets must be accountable to that component")
        path_parts = path.split("/")
        if (not path.strip() or PurePosixPath(path).is_absolute() or "\\" in path
                or any(part in {"", ".", ".."} for part in path_parts)):
            problems.append("path must be a nonempty repository-relative file path")
        elif path_owner(path) != component:
            problems.append(f"component {component!r} is not the owner of path {path!r}")
        for field in ("algorithm", "parameter_size", "purpose", "protected_data"):
            if not row[field].strip():
                problems.append(f"{field} must not be empty")
        if row["role"] not in ROLES and row["role"] != "UNKNOWN":
            problems.append(f"invalid role {row['role']!r}")
        identity = (path, *(row[key] for key in ("algorithm", "parameter_size", "purpose", "role")))
        if identity in tuples:
            problems.append(f"duplicate canonical asset tuple (first at line {tuples[identity]})")
        tuples.setdefault(identity, line)
        kind, locator = row["locator_type"], row["locator"]
        if (kind not in LOCATORS or (kind == "file" and locator)
                or (kind in {"key", "entry"} and not locator.strip())
                or (kind == "line" and not re.fullmatch(r"[1-9][0-9]*", locator))):
            problems.append(f"invalid {kind!r} locator {locator!r}")
        else:
            key = (component, path.encode(), LOCATORS.index(kind),
                   int(locator) if kind == "line" else locator.encode(),
                   *(value.encode() for value in identity[1:]))
            if previous_key is not None and key < previous_key:
                problems.append("asset is out of canonical owner/path/locator/algorithm/size/purpose/role order")
            previous_key = key
        if parsed_id:
            number = int(parsed_id[2])
            if number <= previous_number.get(component, 0):
                problems.append("asset suffix must increase in canonical order within its owner")
            previous_number[component] = number
        if row["scope_tag"] not in SCOPES or not has_basis(row["scope_basis"]):
            problems.append("scope_tag must name one scope and scope_basis must give its evidence")
        classification = row["class"]
        if classification not in CLASSES:
            problems.append(f"invalid class {classification!r}")
        elif (expected := determined_class(row)) and classification != expected:
            problems.append(f"class {classification!r} must be {expected} by the first matching rule")
        if row["value_status"] not in {"EVIDENCED", "ASSUMED", "UNKNOWN"}:
            problems.append(f"invalid value_status {row['value_status']!r}")
        if (classification == "UNKNOWN" or row["value_status"] in {"ASSUMED", "UNKNOWN"}) and not has_basis(row["basis"]):
            problems.append("basis must explain the unknown value or identify the applicable assumption")
        problems.extend(risk_failures(row))
        if row["agility_level"] not in {*LEVELS, "UNKNOWN", "not applicable"} or not has_basis(row["agility_basis"]):
            problems.append("agility_level must be 1 to 5, UNKNOWN or not applicable, with an agility_basis")
        elif row["role"] in ROLES and (row["agility_level"] == "not applicable") == (
            row["role"] in {"use", "default", "permitted"}
        ):
            problems.append("only selection points may carry a score or UNKNOWN agility_level")
        failures.extend(f"{label}: {problem}" for problem in problems)
    if not ids:
        failures.append(f"{CBOM}:1: no asset rows")
    return failures
