"""Validate canonical CBOM asset identities and classification metadata."""

import csv
import io
import re
import subprocess
from collections import Counter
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


DELIVERED_INVENTORY = "5aa709d02434770f3acfbf4cc863d52814884566:docs/blueprint/data/2-cbom.csv"
BIT_WIDTH = r"([0-9]+)(?:[ -]?BITS?)"
NON_KEY_PARAMETER = re.compile(r"\b(?:(?:SALT|DIGEST|HASH)(?:SIZE|LENGTH|WIDTH)?|MGF1)\b")
EC_PARAMETER = r"(?:EC(?:C|DSA|DHE?)?|ELLIPTIC[- ]CURVE) (?:CURVE|(?:PUBLIC |PRIVATE )?KEY)"
RSA_ALGORITHM = re.compile(
    r"RSA(?:[-_].+|1_5)?|(?:RS|PS)(?:1|256|384|512)|RSASSA-PSS|XML ENCRYPTION(?: 1\.1)? RSA-.+"
)


def git_blob(spec: str) -> bytes:
    """Read an immutable Git object, never a source file in the working tree."""
    try:
        result = subprocess.run(
            ["git", "--no-replace-objects", "-C", str(Path(__file__).resolve().parent), "cat-file", "blob", spec],
            capture_output=True, check=False, timeout=30,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ValueError(f"cannot read Git evidence {spec}: {exc}") from exc
    if result.returncode:
        raise ValueError(f"cannot read Git evidence {spec}: {result.stderr.decode(errors='replace').strip()}")
    return result.stdout


def delivered_assets() -> dict[str, dict[str, str]]:
    with io.StringIO(git_blob(DELIVERED_INVENTORY).decode("utf-8"), newline="") as data:
        return {row["asset_id"]: row for row in csv.DictReader(data) if row["row_type"] == "asset"}


def normalized_algorithm(text: str) -> str:
    alg = text.strip().upper()
    if alias := re.fullmatch(r"SHA[ _-]?(1|224|256|384|512)\s*WITH\s*(RSA|ECDSA|DSA)(?:ENCRYPTION|ANDMGF1)?", alg):
        return f"{alias[2]}-SHA-{alias[1]}"
    if alias := re.fullmatch(r"(RSA|ECDSA|DSA)[-_ ]SHA[-_ ]?(1|224|256|384|512)", alg):
        return f"{alias[1]}-SHA-{alias[2]}"
    for pattern, name in (
        (r"RSA[ _-]?(?:PSS|SSA[ _-]?PSS)", "RSASSA-PSS"),
        (r"EC(?:C|\s+PUBLIC\s+KEY)", "EC"),
        (r"DIFFIE[ -]HELLMAN", "DH"),
    ):
        if re.fullmatch(pattern, alg):
            return name
    return re.sub(r"\bSHA[ _-]?(1|224|256|384|512)\b", r"SHA-\1", alg)


def determined_class(row: dict[str, str]) -> str | None:
    """Return the first supported policy class; None requires classification review."""
    alg = normalized_algorithm(row["algorithm"])
    size, purpose = (row[key].strip().upper() for key in ("parameter_size", "purpose"))
    if alg == "UNKNOWN" or re.search(r"\bUNKNOWN\b", size):
        return "UNKNOWN"
    rsa = RSA_ALGORITHM.fullmatch(alg)
    ec = re.fullmatch(r"EC(?:DH|DSA|DHE)?(?:[-+].+)?|ES(?:256|384|512)|SECP\d+[RK]\d+", alg)
    bits = re.match(rf"{BIT_WIDTH}\b", size)
    bare_width = re.fullmatch(r"([0-9]+)(?:[ -]?BITS?)?", size)
    # An unlabeled width in a digest or salt operation does not establish a key size.
    bare_key_width = bare_width if not NON_KEY_PARAMETER.search(purpose) else None
    modulus = (re.search(rf"{BIT_WIDTH}\s+(?:FACTORY DEFAULT )?(?:RSA (?:SIGNER )?)?MODULUS\b", size)
               or re.search(rf"\b(?:RSA (?:SIGNER )?)?MODULUS\s*[:=]?\s*{BIT_WIDTH}\b", size)
               or (bare_key_width if alg == "RSA" else None))
    if alg == "PBKDF2" and "PRF VARIES" in size:
        return "UNKNOWN"
    curve = (re.search(r"\b(?:[PKB]-|SEC[PT])([0-9]+)(?:[RK][0-9]+)?\b", size)
             or re.search(rf"{BIT_WIDTH}\s+{EC_PARAMETER}\b", size)
             or re.search(rf"\b{EC_PARAMETER}\s*[:=]?\s*{BIT_WIDTH}\b", size)
             or re.fullmatch(r"SECP([0-9]+)[RK][0-9]+", alg)
             or (bare_key_width if alg in {"EC", "ECDSA", "ECDH", "ECDHE"} else None))
    signing = re.search(r"\b(?:SIGN(?:ED|ING|ATURES?|ER)?|VERIFY|VERIFICATION)\b", purpose)
    # 1. Check known weak metadata before distinguishing the operation.
    if (re.search(r"(?:^|[-_/])(?:MD5|3DES|DES3|DES|RC4)(?:$|[-_/])", alg)
            or alg in {"RS1", "RSA-SHA-1", "DSA-SHA-1", "ECDSA-SHA-1"}
            or (rsa and modulus and int(modulus[1]) < 2048)
            or (ec and curve and int(curve[1]) < 224)
            or (alg == "DSA" and bits and int(bits[1]) < 1024)
            or (alg == "SHA-1" and "NON-SIGNATURE" not in purpose
                and (signing or "XML REFERENCE" in purpose))):
        return "CLASSICAL-WEAK"
    # The named hybrid is classed as a whole; its classical component is not a second match.
    if re.fullmatch(r"(?:X25519|X448|SECP\d+R1)[ +_-]?ML-?KEM[-_]?(?:512|768|1024)", alg):
        return "PQC-PRESENT"
    if rsa and modulus is None:
        return None  # A signature digest or salt width cannot stand in for the modulus.
    if ec and curve is None and (bare_width or NON_KEY_PARAMETER.search(size)):
        return None  # A non-key width does not establish the curve either.
    # 2. Exchange takes precedence over signatures for dual-use RSA keys.
    if (re.match(r"^(?:TLS_(?:EC)?DHE_|ECDHE?(?:$|[-+])|(?:FF)?DHE?\d*$|X(?:25519|448)$|"
                 r"(?:XML ENCRYPTION(?: 1\.1)? )?RSA(?:1_5|-OAEP\b))", alg)
            or (rsa and re.search(r"\b(?:KEY TRANSPORT|KEY WRAP(?:PING)?|"
                                  r"ENCRYPTION (?:(?:TEST |PRIVATE )?KEYS?|CERTIFICATE|FIXTURES?)|"
                                  r"DECRYPTION KEY|RECIPIENT (?:RSA )?KEY|DUAL[- ]USE|"
                                  r"ENCRYPT(?:ION)? AND SIGN(?:ING)?|SIGN(?:ING)? AND ENCRYPT(?:ION)?|"
                                  r"JWKS? ENCRYPTION|RESPONSE ENCRYPTION|GENERATEDRSAENC)\b", purpose))
            or (ec and re.search(r"\b(?:KEY EXCHANGE|KEY AGREEMENT|SHARED SECRET|ECDH-ES|NAMED GROUP)\b|"
                                 r"\bP-[0-9]+ GROUP\b", purpose))):
        return "Q-VULN-KX"
    # 3. A signing alias or a stated signing purpose, not merely any RSA or EC key.
    if (re.fullmatch(r"ECDSA(?:-.+)?|ES(?:256|384|512)|ED(?:DSA|25519|448)|DSA(?:-SHA-.+)?|"
                     r"RSA-SHA-.+|RSASSA-PSS|(?:RS|PS)(?:256|384|512)", alg)
            or ((rsa or ec) and (signing or re.search(
                r"\b(?:DPOP PROOFS?|OAUTH CLIENT ASSERTIONS?|PRIVATE-KEY JWT|OIDC LOGOUT TOKENS?|"
                r"GENERATEDRSA REALM|SELF-SIGNED|SSH AUTHENTICATION|MUTUAL TLS CLIENT AUTHENTICATION|"
                r"AUTHENTICATE CLUSTER PEERS WITH A TRANSPORT CERTIFICATE)\b", purpose)))):
        return "Q-VULN-SIG"
    aes = re.match(r"(?:AES[-_ ]?|TLS_AES_)(128|192|256)(?![A-Z0-9])|^A(128|192|256)(?:KW|GCM|CBC)\b|"
                   r"^A(128|192|256)CBC-HS(?:256|384|512)\b", alg)
    symmetric_width = (next(value for value in aes.groups() if value) if aes else
                       bits[1] if bits and (alg.startswith("AES") or alg == "HMAC"
                                           or (alg == "DIR" and "AES KEY" in size)) else None)
    collision_use = re.search(r"COLLISION|DISCLOSURE|MDOC DATA|CERTIFICATE THUMBPRINT|"
                              r"VERIFIABLE CREDENTIAL SIGNING INPUT|BIND THE OID4VP VERIFIER CLIENT IDENTIFIER", purpose)
    non_collision_use = re.search(r"\b(?:HMAC|PASSWORD HASH(?:ING)?|TOKEN KEY IDENTIFIER)\b|"
                                  r"\bTHUMBPRINT\b.*\b(?:IN|MEMBER OF) (?:AN? )?(?:RSA )?JWK\b", purpose)
    # 4. Apply the size policy only to the named use, not to every occurrence of a digest.
    if (re.search(r"(?:^|-)HMAC-SHA-?1(?:$|-)", alg)
            or (symmetric_width in {"128", "192"})
            or (alg == "SHA-1" and re.search(r"THUMBPRINT|OCSP|SAML (?:LOGOUT )?ARTIFACT|"
                                             r"ARTIFACT (?:BINDING )?SOURCE|CHECKSUM|SIDECARS|OAEP|"
                                             r"DPOP PROOF IDENTIFIER.*REPLAY CACHE", purpose))
            or (alg == "SHA-224" and "SD-JWT DISCLOSURE DIGEST" in purpose)
            or (alg == "SHA-256" and collision_use and not non_collision_use and row["data_longevity"] in {"4", "5"})):
        return "Q-RESIZE"
    # 5. Named PQC algorithms; hybrids are handled as a unit above.
    if re.fullmatch(r"ML-?KEM(?:[-_]?(?:512|768|1024))?|ML-?DSA(?:[-_]?(?:44|65|87))?|"
                    r"SLH-?DSA(?:[-_]?(?:(?:SHA2|SHAKE)[-_])?(?:128|192|256)[SF])?", alg):
        return "PQC-PRESENT"
    # 6. Use explicit known-safe metadata; unsupported algorithm profiles need review.
    if (symmetric_width == "256" or (alg == "HMAC" and symmetric_width and int(symmetric_width) >= 256)
            or re.fullmatch(r"SHA-(384|512)|SHA3-(256|384|512)|SHAKE(?:128|256)|HS(256|384|512)|"
                            r"(?:(?:PBKDF2-)?HMAC|SCRAM)-SHA-?(256|384|512)|ARGON2(?:ID|I|D)?|MGF1-SHA-256", alg)
            or (alg == "SHA-256" and (row["data_longevity"] in LEVELS[:3] or non_collision_use))):
        return "Q-SAFE"
    return None


# Keep path components and locator line numbers out of the anchor text.
EVIDENCE_LOCATOR = re.compile(
    r"(?<![\w./-])(?:[\w.-]+/)*[\w.-]+:"
    r"(?:L\d+(?:-L\d+)?(?:, L\d+(?:-L\d+)?)*\b|file\b|class\b|"
    r"entr(?:y|ies)(?:=[\w.$-]+)?\b|key\b|\$[^\s;]*|[\w-]+[.\[][^\s;]*)"
)
ANCHOR_WORDS = {
    "longevity": re.compile(
        r"\b(?:short[- ]lived|long[- ]lived|ephemeral|expir\w*|no (?:later use|fixed expiry)|"
        r"(?:policy[- ]retained|retained|persisted|reusable|stored)\b|kept by policy|"
        r"(?:across|survives) (?:requests|sessions|restarts|an update)|cross-session data|private key|key custody|"
        r"certificates?|trust anchors?|trust material|"
        r"test[- ]only (?:JWE payload|public certificate)|test (?:fixture )?(?:data|material|fixtures?|vault secrets)|"
        r"fixtures? data|live metrics|during a login flow|for the replay-check window|"
        r"inbound credential issuance data|during (?:the|a) session|for the session)\b", re.IGNORECASE,
    ),
    "exposure": re.compile(
        r"\b(?:public or partner|(?:public|private|partner|external|client[- ]facing) "
        r"(?:network|interface|protocol exchange|HTTPS|exchanges?|boundary)|"
        r"(?:SAML |the |with a |to a )partner|partner (?:SAML metadata|(?:OCSP )?responder)|"
        r"service provider|relying parties|external (?:wallet|clients)|"
        r"(?:sent|returned|issued|delivered|published) (?:to|for) (?:[\w-]+ ){0,3}clients?|OAuth client sends|"
        r"client[- ]facing|browser[- ]facing|browser|authenticator|SMTP hop|authorization response|"
        r"wallet submits|travels with|broker authorization-code exchange|SAML IdP metadata|resource URLs|"
        r"in[- ]process|process memory|server (?:memory|storage)|local(?:ly)?|in-memory|adapter process|"
        r"internal|on the server|cluster nodes|(?:main|management) listener|retained for (?:HMAC(?: or AES)?|AES) reuse|"
        r"test[- ]only (?:exposure|execution)|in tests only|"
        r"(?:only|outside) (?:in |with |by )?(?:[\w-]+ ){0,5}(?:tests?|test fixtures?)|"
        r"fixture test|setup test|unit test|runs? only in (?:the |this )?fixture|"
        r"confined to the cited configuration or TLS tests|build invocation|file and process storage)\b",
        re.IGNORECASE,
    ),
}
TEST_FIXTURE_ANCHORS = re.compile(
    r"\b(?:only (?:a |with )?(?:SAML )?test fixtures?|(?:generated and )?used only in the test fixture|"
    r"confined to the cited configuration or TLS tests|only for the test TLS context|"
    r"only the test parser consumes the vendored metadata fixture|only covers a SAML XML reference in a unit test)\b",
    re.IGNORECASE,
)


def numeric_anchors(text: str) -> dict[str, set[str]]:
    """Extract explicit anchor numbers, including repeat statements of either anchor."""
    anchors: dict[str, set[str]] = {"longevity": set(), "exposure": set()}
    for anchor, abbreviation in (("longevity", "L"), ("exposure", "E")):
        # A secondary line reference such as "declared at L50" is not a longevity claim.
        shorthand = r"(?<!\bat )\bL" if abbreviation == "L" else r"\bE"
        pattern = (rf"\b{anchor}\b(?:[\s-]+(?:anchor|score|level|rating|only)\b)*"
                   rf"(?:\s+(?:is|of)\b)?\s*(?:[:=]\s*)?\(?([+-]?\d+)\b"
                   rf"|{shorthand}\s*([+-]?\d+)\b")
        anchors[anchor].update(first or second for first, second in re.findall(pattern, text, re.IGNORECASE))
    for value in re.findall(r"\bboth (?:score )?anchors?\s*(?:are\s+|[:=]\s*)?([+-]?\d+)\b", text, re.IGNORECASE):
        for values in anchors.values():
            values.add(value)
    for longevity, exposure in re.findall(
        r"(?<!\w)([+-]?\d+)\s*(?:[x×]|\bby\b)\s*([+-]?\d+)\b", text, re.IGNORECASE,
    ):
        anchors["longevity"].add(longevity)
        anchors["exposure"].add(exposure)
    # Narrative annotations such as "test data (1), used only in tests (1)" apply
    # to the closest preceding anchor phrase, not to the closest naked number.
    start = 0
    for number in re.finditer(r"\(\s*([+-]?\d+)\s*\)", text):
        clause = text[start:number.start()]
        nearest = max(((match.end(), anchor) for anchor, pattern in ANCHOR_WORDS.items()
                       for match in pattern.finditer(clause)), default=None)
        if nearest:
            anchors[nearest[1]].add(number[1])
        start = number.end()
    return anchors


def risk_failures(row: dict[str, str]) -> list[str]:
    """Check explicit anchors; the fit of descriptive prose to the scores is an editorial check."""
    longevity, exposure, score, band = (row[key] for key in ("data_longevity", "exposure", "risk_score", "risk_band"))
    errors = []
    basis = row["score_basis"]
    if not has_basis(basis):
        errors.append("score_basis must give the score anchors and evidence or the reason scores are unknown")
    if (longevity, exposure, score, band) == ("UNKNOWN",) * 4:
        return errors
    if longevity not in LEVELS or exposure not in LEVELS:
        return [*errors, "data_longevity and exposure must both be 1 to 5 or all four score fields UNKNOWN"]
    text, citations = EVIDENCE_LOCATOR.subn(" ", basis)
    own_file = row["path"]
    if own_file:
        text, files = re.subn(rf"(?<![\w./-]){re.escape(own_file)}(?![\w./-])", " ", text)
        citations += files
    if not citations:
        errors.append("score_basis must identify locator evidence for the score anchors")
    anchors = numeric_anchors(text)
    for anchor, value in (("longevity", longevity), ("exposure", exposure)):
        if not (anchors[anchor] or ANCHOR_WORDS[anchor].search(text) or TEST_FIXTURE_ANCHORS.search(text)):
            errors.append(f"score_basis must substantiate the {anchor} anchor")
        for stated in sorted(anchors[anchor] - {value}):
            errors.append(f"score_basis {anchor} anchor {stated} disagrees with the recorded value {value}")
    expected = int(longevity) * int(exposure)
    expected_band = "1" if expected >= 15 else "2" if expected >= 8 else "3"
    if score != str(expected):
        errors.append(f"risk_score {score!r} must equal {longevity} × {exposure} = {expected}")
    if band != expected_band:
        errors.append(f"risk_band {band!r} must be {expected_band} for score {expected}")
    return errors


SOURCE_COMMIT = "ce60841c614732531770409d53d214b48e085335"
LINE_SPAN = r"L([1-9][0-9]*)(?:-L([1-9][0-9]*))?"
SOURCE_PATH = r"[\w.-]+(?:/[\w.-]+)*"
SPLIT_CITATION = re.compile(rf"\[({SOURCE_PATH}/)\s*\+\s*({SOURCE_PATH}),\s*(L\d+(?:-L\d+)?)\]")
SOURCE_CITATION = re.compile(
    rf"(?<![\w./-])(?P<path>{SOURCE_PATH}):(?P<locator>L\d+(?:-L\d+)?(?:,\s*L\d+(?:-L\d+)?)*|"
    r"file|entry=[\w.$-]*[\w$])(?![\w/-])"
)
DEFAULT_RELATION = re.compile(
    r"\b(?:default\w*|fall(?:s)? back|fallback|inherit\w*|select\w*|chooses?|picks?|prefer\w*|"
    r"suppl\w*|defin\w*|generat\w*|fixed|only registration|with HS512)\b", re.IGNORECASE,
)
DEFAULT_APPLICATION = re.compile(
    r"\b(?:without (?:[\w-]+ ){0,5}(?:size|modulus|variant|parameters?|algorithm|curve|override)|"
    r"when (?:[\w-]+ ){0,8}(?:algorithm|curve|key|unset|configured)|"
    r"omits?|leaves?|unset|(?:supplies the )?missing|only registration|inherits?|"
    r"(?:does not (?:set|specify)|no (?:key\s*size|size|content algorithm|override))|"
    r"configur(?:es|able)|first supported|looks up|verifies the certificate|uses? the digest|"
    r"selects the [\w-]+ password provider|"
    r"(?:registry factory|installer|fixture endpoint|endpoint) generates?|generator builds|"
    r"ordinary self-signing selects|(?:RSA )?branch selects|prefers an active)\b", re.IGNORECASE,
)


class AssumptionSources:
    """Resolve cited default evidence from one pinned tree with a per-check source cache."""

    def __init__(self) -> None:
        self.cache: dict[str, list[str] | None] = {}

    def lines(self, path: str) -> list[str] | None:
        if any(part in {"", ".", ".."} for part in path.split("/")):
            return None
        if path not in self.cache:
            try:
                self.cache[path] = git_blob(f"{SOURCE_COMMIT}:{path}").decode("utf-8").splitlines()
            except ValueError:
                self.cache[path] = None
        return self.cache[path]

    def resolve(self, path: str, locator: str) -> list[tuple[int, int, str]]:
        lines = self.lines(path)
        if lines is None:
            return []
        if locator == "file":
            return [(0, 0, "")]  # A file citation locates context but does not identify a default.
        if locator.startswith("entry="):
            entry = locator.removeprefix("entry=")
            return [(number, number, entry) for number, line in enumerate(lines, 1) if line.strip() == entry]
        excerpts = []
        for span in locator.split(","):
            match = re.fullmatch(LINE_SPAN, span.strip())
            if match is None:
                return []
            start, end = int(match[1]), int(match[2] or match[1])
            if not 1 <= start <= end <= len(lines):
                return []
            excerpt = "\n".join(lines[start - 1:end]).strip()
            if not excerpt and start == end and start > 1:
                # A citation at the blank immediately below a declaration includes that declaration.
                excerpt = lines[start - 2].strip()
            excerpts.append((start, end, excerpt))
        return excerpts


KEY_PROVIDER_SOURCE = "services/src/main/java/org/keycloak/keys/"


def default_key_width_evidence(row: dict[str, str], path: str, source: str) -> bool:
    """Match a key-width declaration only for the provider or operation that uses it."""
    algorithm = normalized_algorithm(row["algorithm"])
    purpose = row["purpose"].upper()
    realm_key = (re.search(r"\bREALM\b.*\b(?:KEYS?|PROVIDER)\b", purpose)
                 and re.search(r"\b(?:CONFIGURE|GENERAT\w+|REGISTER|SEED|SET|RESOLVE|SELECT)\b", purpose)
                 and not re.search(r"\b(?:IMPORTED|EXTERNAL|REMOTE|PEER)\b", purpose))
    realm_jwe = re.search(r"\bJWE\b", purpose) and re.search(
        r"\b(?:RESTART LOGIN COOKIE|CIBA AUTHENTICATION REQUEST IDENTIFIERS?)\b", purpose,
    )
    rsa = RSA_ALGORITHM.fullmatch(algorithm)
    source_bits_per_unit = 1
    if path == f"{KEY_PROVIDER_SOURCE}AbstractGeneratedRsaKeyProviderFactory.java" and rsa and realm_key:
        declaration = r"\bDEFAULTKEYSIZE\s*=\s*([0-9]+)\b|\bGETINT\(ATTRIBUTES\.KEY_SIZE_KEY,\s*([0-9]+)\b"
    elif (path == f"{KEY_PROVIDER_SOURCE}GeneratedAesKeyProviderFactory.java"
          and ((realm_key and re.fullmatch(r"AES(?:-(?:128|192|256))?", algorithm))
               or (realm_jwe and re.fullmatch(r"DIR|A(?:128|192|256)(?:GCM|CBC-HS(?:256|384|512))", algorithm)))):
        declaration = r"\bDEFAULT_AES_KEY_SIZE\s*=\s*([0-9]+)\b"
        source_bits_per_unit = 8
    elif (path == f"{KEY_PROVIDER_SOURCE}GeneratedHmacKeyProviderFactory.java" and realm_key
          and re.fullmatch(r"HMAC(?:-SHA-(?:1|256|384|512))?|HS(?:256|384|512)", algorithm)):
        declaration = r"\bDEFAULT_HMAC_KEY_SIZE\s*=\s*([0-9]+)\b"
        source_bits_per_unit = 8
    elif (path == "model/infinispan/src/main/java/org/keycloak/jgroups/certificates/KeySpec.java"
          and rsa and "JGROUPS TRANSPORT CERTIFICATE" in purpose):
        declaration = r"\bDEFAULT_KEY_SIZE\s*=\s*([0-9]+)\b"
    elif rsa and "KEYTYPE.RSA" in source and "REGISTRY TLS" in purpose:
        declaration = r"\bKEYGEN\.INITIALIZE\(\s*([0-9]+)\s*,"
    elif rsa and "GETEXPECTEDSUPPORTEDRSAKEYSIZES" in source and "JOSE SIGNING FIXTURES" in purpose:
        declaration = r'\bDEFAULT\s*->\s*NEW STRING\[\]\s*\{\s*"([0-9]+)"'
    elif rsa and (('CASE ALGORITHM.' in source and "OAUTH CLIENT ASSERTION SIGNING" in purpose)
                  or ("KEYUSE.ENC" in source and "OIDC USERINFO RECIPIENT DECRYPTION KEY" in purpose)):
        declaration = r"\bGENERATERSAKEYPAIR\(\s*([0-9]+)\s*\)"
    else:
        return False
    source_widths = {int(value) * source_bits_per_unit for match in re.finditer(declaration, source)
                     for value in match.groups() if value}
    return any(
        int(width) * (8 if unit.startswith("BYTE") else 1) in source_widths
        for parameter in re.split(r"[,;/]", row["parameter_size"].upper())
        if not NON_KEY_PARAMETER.search(parameter)
        for width, unit in re.findall(r"\b([0-9]+)[- ]?(BITS?|BYTES?)\b", parameter)
    )


def default_value_evidence(row: dict[str, str], path: str, source: str, sources: AssumptionSources) -> bool:
    """Match cited value evidence, following named shared defaults where needed."""
    source = "\n".join(line for line in source.upper().splitlines()
                       if not line.lstrip().startswith(("//", "/*", "*", "<!--", "#")))
    if re.search(r"\bDEFAULT_(?:ECDH|ECDSA)_ELLIPTIC_CURVE\s*=\s*DEFAULT_EC_ELLIPTIC_CURVE\b", source):
        curve = sources.resolve("services/src/main/java/org/keycloak/keys/AbstractEcKeyProviderFactory.java", "L29")
        if curve:
            source += "\n" + curve[0][2].upper()
    if not re.search(r"[=(<]|\b(?:RETURN|CASE)\b", source):
        return False
    algorithm = row["algorithm"].upper()
    size = row["parameter_size"].upper()
    if algorithm == "ARGON2" and "ARGON2PARAMETERS.DEFAULT_TYPE" in source:
        definition = sources.resolve("crypto/default/src/main/java/org/keycloak/crypto/hash/Argon2Parameters.java", "L9")
        if definition and (variant := re.search(r'\bDEFAULT_TYPE\s*=\s*"(id|i|d)"', definition[0][2])):
            return bool(re.search(rf"\bARGON2{variant[1].upper()}\b", size))
    aliases = set(re.findall(r"\b(?:SHA|P|ED|ML-DSA|ARGON)[-_]?[0-9]+[A-Z]*\b", size))
    if re.fullmatch(r"[A-Z][A-Z0-9_-]+", algorithm) and any(char.isdigit() for char in algorithm):
        aliases.add(algorithm)
    for alias in aliases:
        pattern = re.sub(r"[-_]", "[-_ ]?", alias)
        if re.search(rf"(?<![A-Z0-9]){pattern}(?=$|[^A-Z0-9]|WITH[A-Z])", source):
            return True
    return default_key_width_evidence(row, path, source)


def assumed_default_failures(row: dict[str, str], sources: AssumptionSources) -> list[str]:
    basis = SPLIT_CITATION.sub(r"[\1\2:\3]", row["basis"])
    prose = SOURCE_CITATION.sub(" ", basis)
    if not (DEFAULT_RELATION.search(prose) and DEFAULT_APPLICATION.search(prose)):
        return ["ASSUMED basis must name a specific repository default and explain why it applies"]
    supported = operation_cited = False
    for ref in SOURCE_CITATION.finditer(basis):
        path, locator = ref["path"], ref["locator"]
        excerpts = sources.resolve(path, locator)
        if not excerpts:
            return [f"ASSUMED basis source does not resolve at the pinned commit: {path}:{locator}"]
        for start, end, excerpt in excerpts:
            if path == row["path"] and (row["locator_type"], row["locator"]) == ("line", str(start)) and start == end:
                operation_cited = True
                continue  # A use-site citation alone does not establish an inherited default.
            supported |= default_value_evidence(row, path, excerpt, sources)
    if not supported and operation_cited and (
        row["asset_id"] == "CB-TSA-3304" and row["algorithm"] == "A128CBC-HS256"
        and row["parameter_size"] == "128-bit AES key"
        and re.search(r"\bID token encryption fallback in DefaultTokenManager\b", prose)
        and row["path"] == "tests/base/src/test/java/org/keycloak/tests/oidc/IdTokenEncryptionTest.java"
        and row["locator_type"] == "line" and row["locator"] == "141"
    ):
        # This row names the fallback by class, with a citation only to the test that passes no override.
        operation = sources.resolve(row["path"], "L141")
        default = sources.resolve("services/src/main/java/org/keycloak/jose/jws/DefaultTokenManager.java", "L331-L332")
        supported = (bool(operation and re.search(r",\s*null\s*\);", operation[0][2]))
                     and bool(default and "case ID:" in default[0][2]
                              and "JWEConstants.A128CBC_HS256" in default[0][2]))
    return [] if supported else [
        "ASSUMED basis must cite a resolvable source that supplies the named default for this algorithm and use"
    ]


def value_status_failures(row: dict[str, str], sources: AssumptionSources) -> list[str]:
    status = row["value_status"]
    if status not in {"EVIDENCED", "ASSUMED", "UNKNOWN"}:
        return [f"invalid value_status {status!r}"]
    if status in {"EVIDENCED", "ASSUMED"}:
        unknown = [field for field in ("algorithm", "parameter_size")
                   if re.search(r"\bUNKNOWN\b", row[field], re.IGNORECASE)]
        if unknown:
            return [f"{status} value cannot have UNKNOWN {', '.join(unknown)}"]
    if status == "ASSUMED":
        return assumed_default_failures(row, sources)
    if (row["class"] == "UNKNOWN" or status == "UNKNOWN") and not has_basis(row["basis"]):
        return ["basis must explain the unknown value"]
    return []


def classification_review(row: dict[str, str], expected: str | None) -> str | None:
    """Name the evidence gaps found in the frozen inventory, not a class override."""
    if expected == "UNKNOWN":
        if row["class"] == "CLASSICAL-WEAK":
            return "weak signature named but RSA/DSA size unknown"
        if row["class"] == "Q-VULN-KX" and row["algorithm"].startswith("ECDH-ES"):
            return "ECDH-ES agreement named but peer curve unknown"
    if expected is None:
        if row["algorithm"] == "SHA-256":
            return "SHA-256 caller's data longevity or collision requirement unknown"
        if normalized_algorithm(row["algorithm"]) in {"RSA", "EC"}:
            if row["class"] == "UNKNOWN":
                return "raw RSA key metadata without an identified consumer"
            return "RSA/EC operation not settled by the row metadata"
    return None


def run(root: Path) -> list[str]:
    failures = []
    reviews: dict[str, Counter[str]] = {}
    frozen = None
    sources = AssumptionSources()
    ids: dict[str, int] = {}
    tuples: dict[tuple[str, ...], int] = {}
    previous_key = None
    previous_number: dict[str, int] = {}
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
        elif (expected := determined_class(row)) != classification:
            review = classification_review(row, expected)
            if review and frozen is None:
                try:
                    frozen = delivered_assets()
                except ValueError as exc:
                    return [*failures, f"{CBOM}: cannot review unchanged rows against the protected package: {exc}"]
            # The directive freezes the delivered inventory. Do not transfer its review allowance
            # to a modified row, even one that retains the original ID.
            if review and frozen is not None and frozen.get(identifier) == row:
                reviews.setdefault(review, Counter())[classification] += 1
            elif expected is None:
                problems.append(f"class {classification!r} not substantiated: unsupported or ambiguous algorithm, "
                                "parameters or operation")
            else:
                problems.append(f"class {classification!r} must be {expected} by the first matching rule")
        problems.extend(value_status_failures(row, sources))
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
    for reason, counts in sorted(reviews.items()):
        classes = ", ".join(f"{name}={count}" for name, count in sorted(counts.items()))
        print(f"REVIEW asset_rows: {reason}: {sum(counts.values())} unchanged delivered rows ({classes})")
    return failures
