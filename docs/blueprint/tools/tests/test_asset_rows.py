"""Focused regressions for the blueprint CBOM asset-row checker."""

import csv
import io
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from checks import asset_rows


class RiskTests(unittest.TestCase):
    def test_score_basis_forms(self):
        path = "services/src/main/java/Example.java"
        for basis, longevity, exposure, error in (
            ("", 1, 1, "substantiate the longevity"),
            ("Longevity 1", 1, 1, "substantiate the exposure"),
            ("Exposure 1; appropriate risk", 1, 1, "substantiate the longevity"),
            ("Longevity and exposure are appropriate", 1, 1, "substantiate the longevity"),
            ("Short-lived identity claims", 2, 5, "substantiate the exposure"),
            ("Longevity 1; exposure 1", 1, 1, None),
            ("Test data (longevity anchor 1) and tests only (exposure anchor 1)", 1, 1, None),
            ("Both anchors are 1", 1, 1, None),
            ("(1 x 1)", 1, 1, None),
            ("1 by 1", 1, 1, None),
            ("L1 and E1", 1, 1, None),
            ("Test data and test-only exposure", 1, 1, None),
            ("Short-lived identity claims sent to a client over a public or partner interface", 2, 5, None),
            ("Short-lived identity claims (2) sent to a partner (5)", 2, 5, None),
            ("Longevity 1; exposure 1, then exposure anchor 5", 1, 1, "exposure anchor 5 disagrees"),
            ("Both anchors are 1; L1 and E4", 1, 1, "exposure anchor 4 disagrees"),
            ("Both anchors are 1; (3 x 1)", 1, 1, "longevity anchor 3 disagrees"),
            ("Longevity 1 and exposure 9", 1, 1, "exposure anchor 9 disagrees"),
            ("Short-lived claims (3) sent to a partner (5)", 2, 5, "longevity anchor 3 disagrees"),
            ("Test data (1), test-only exposure (1), or server storage (2)", 1, 1, "exposure anchor 2 disagrees"),
            ("Test data and test-only exposure (exposure score 3)", 1, 1, "exposure anchor 3 disagrees"),
            ("Short-lived identity claims (longevity anchor score of 3) returned to a client", 2, 5,
             "longevity anchor 3 disagrees"),
            ("Exposure level: 5 and data longevity score is 2; risk score 10", 2, 5, None),
            ("Test data and test-only exposure (exposure score 1)", 1, 1, None),
            ("NOCITE: L1 and E1", 1, 1, "locator evidence"),
        ):
            with self.subTest(basis=basis):
                score = longevity * exposure
                text = basis.removeprefix("NOCITE: ") if basis.startswith("NOCITE: ") else f"[{path}:L5] {basis}"
                row = {"path": path, "score_basis": text, "data_longevity": str(longevity),
                       "exposure": str(exposure), "risk_score": str(score),
                       "risk_band": "1" if score >= 15 else "2" if score >= 8 else "3"}
                failures = asset_rows.risk_failures(row)
                if error:
                    self.assertIn(error, "\n".join(failures))
                else:
                    self.assertEqual(failures, [])

    def test_delivered_scored_rows_retain_their_anchor_evidence(self):
        scored = [row for row in asset_rows.delivered_assets().values() if row["risk_score"].isdigit()]
        self.assertEqual(len(scored), 3690)
        for row in scored:
            with self.subTest(asset_id=row["asset_id"]):
                self.assertEqual(asset_rows.risk_failures(row), [])

    def test_risk_product_bands_and_unknown_reason(self):
        path = "services/src/main/java/Example.java"
        for longevity, exposure, score, band, basis, expected in (
            (1, 5, 5, 3, "L1 and E5", None),
            (2, 4, 8, 2, "L2 and E4", None),
            (3, 5, 15, 1, "L3 and E5", None),
            (2, 4, 7, 3, "L2 and E4", "risk_score '7' must equal"),
            (3, 5, 15, 2, "L3 and E5", "risk_band '2' must be 1"),
            ("UNKNOWN", "UNKNOWN", "UNKNOWN", "UNKNOWN", "The actual operation is not known", None),
            ("UNKNOWN", "UNKNOWN", "UNKNOWN", "UNKNOWN", "", "reason scores are unknown"),
            ("UNKNOWN", 5, "UNKNOWN", "UNKNOWN", "The actual operation is not known", "both be 1 to 5"),
        ):
            with self.subTest(longevity=longevity, exposure=exposure, score=score, band=band, basis=basis):
                row = {"path": path, "score_basis": f"[{path}:L5] {basis}" if basis else "",
                       "data_longevity": str(longevity), "exposure": str(exposure),
                       "risk_score": str(score), "risk_band": str(band)}
                failures = asset_rows.risk_failures(row)
                if expected:
                    self.assertIn(expected, "\n".join(failures))
                else:
                    self.assertEqual(failures, [])


class ClassTests(unittest.TestCase):
    def test_ordered_metadata_rules(self):
        for algorithm, size, purpose, longevity, expected in (
            ("RSA", "1024-bit", "sign a fixture", "1", "CLASSICAL-WEAK"),
            (" rsa ", "1024 bits", "key transport and signing", "1", "CLASSICAL-WEAK"),
            ("RSA", "RSA modulus: 1024 bits; SHA-512 digest", "sign a fixture", "1", "CLASSICAL-WEAK"),
            ("RSA", "SHA-512; RSA modulus UNKNOWN", "sign a fixture", "1", "UNKNOWN"),
            ("RSA", "512-bit digest", "sign a fixture", "1", None),
            ("RSA", "512-bit", "set digest size for a signature", "1", None),
            ("RSA", "256 bits", "set the PSS salt for signing", "1", None),
            ("RSA", "256 bits", "set saltLength for signing", "1", None),
            ("RSA", "1024 bits", "sign with RSA-PSS", "1", "CLASSICAL-WEAK"),
            ("RSA", "2048 bits", "sign with RSA-PSS", "1", "Q-VULN-SIG"),
            ("RSA", "32-bit salt; 2048-bit modulus", "set the PSS salt for signing", "1", "Q-VULN-SIG"),
            ("RSA", "2048", "sign and encrypt test data", "1", "Q-VULN-KX"),
            ("RSA", "2048-bit", "generate a key", "1", None),
            ("RS256", "1024-bit", "sign a fixture", "1", None),
            ("SHA1withRSA", "2048-bit modulus", "sign a fixture", "1", "CLASSICAL-WEAK"),
            ("RSA_SHA1", "2048-bit modulus", "verify a fixture", "1", "CLASSICAL-WEAK"),
            ("RSA_PSS", "2048-bit modulus", "sign a fixture", "1", "Q-VULN-SIG"),
            ("ECDSA", "192-bit", "sign a fixture with a 192-bit EC key", "1", "CLASSICAL-WEAK"),
            ("ECDSA", "224 bits", "sign a fixture", "1", "Q-VULN-SIG"),
            ("ECDSA", "192 bits", "set the digest for signing", "1", None),
            ("ECDSA", "digest: 192 bits", "sign a fixture", "1", None),
            ("ECDSA", "SHA-512 digest", "sign a fixture", "1", None),
            ("ECDSA", "192-bit digest; EC key: 256 bits", "sign a fixture", "1", "Q-VULN-SIG"),
            ("ECDSA-SHA-256", "192-bit EC key; SHA-256 digest", "sign a fixture", "1", "CLASSICAL-WEAK"),
            ("ECC", "secp192r1", "key agreement", "1", "CLASSICAL-WEAK"),
            ("Diffie Hellman", "2048-bit prime", "key agreement", "1", "Q-VULN-KX"),
            ("ECDH-ES+A256KW", "256-bit AES key wrapping; peer curve UNKNOWN", "key agreement", "1", "UNKNOWN"),
            ("SecP256r1MLKEM768", "P-256 / ML-KEM-768", "key agreement", "1", "PQC-PRESENT"),
            ("ML-DSA-65", "ML-DSA-65", "sign a fixture", "1", "PQC-PRESENT"),
            ("ML-KEM-999", "ML-KEM-999", "establish a session", "1", None),
            ("TLS_AES_128_GCM_SHA256", "128-bit AES key", "transport", "1", "Q-RESIZE"),
            ("SHA256", "256-bit digest", "collision-resistant disclosure digest", "5", "Q-RESIZE"),
            ("SHA256", "256-bit digest", "password hashing", "5", "Q-SAFE"),
            ("SHA1", "SHA-1", "verify a signature", "1", "CLASSICAL-WEAK"),
            ("SHA1", "SHA-1", "derive a SAML logout artifact source identifier", "1", "Q-RESIZE"),
            ("Unrecognized cipher", "128-bit", "encrypt a fixture", "1", None),
        ):
            with self.subTest(algorithm=algorithm, size=size, purpose=purpose):
                row = {"algorithm": algorithm, "parameter_size": size, "purpose": purpose,
                       "data_longevity": longevity}
                self.assertEqual(asset_rows.determined_class(row), expected)

    def test_only_unchanged_frozen_rows_get_classification_review(self):
        frozen = asset_rows.delivered_assets()["CB-TSA-4328"]
        for changes, expected in (
            ({}, None),
            ({"purpose": "generate an RSA key for an unspecified use"}, "unsupported or ambiguous"),
            ({"algorithm": "UnknownExample", "class": "Q-SAFE"}, "unsupported or ambiguous"),
            ({"parameter_size": "1024-bit", "class": "Q-VULN-SIG"}, "must be CLASSICAL-WEAK"),
        ):
            with self.subTest(changes=changes), tempfile.TemporaryDirectory() as directory, redirect_stdout(io.StringIO()) as output:
                root = Path(directory)
                path = root / asset_rows.CBOM
                path.parent.mkdir()
                with path.open("w", encoding="utf-8", newline="") as stream:
                    writer = csv.DictWriter(stream, fieldnames=asset_rows.ASSET_COLUMNS, lineterminator="\n")
                    writer.writeheader()
                    writer.writerow(frozen | changes)
                failures = asset_rows.run(root)
                if expected:
                    self.assertIn(expected, "\n".join(failures))
                    self.assertNotIn("REVIEW", output.getvalue())
                else:
                    self.assertEqual(failures, [])
                    self.assertIn("raw RSA key metadata without an identified consumer: 1 unchanged", output.getvalue())

    def test_unchanged_row_review_requires_the_pinned_git_blob(self):
        spec = asset_rows.DELIVERED_INVENTORY
        data = asset_rows.git_blob(spec)
        commit, git_path = spec.split(":", 1)
        for unavailable in (f"{'0' * 40}:{git_path}", f"{commit}:{git_path}.missing"):
            with self.subTest(spec=unavailable), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                path = root / asset_rows.CBOM
                path.parent.mkdir()
                path.write_bytes(data)
                with patch.object(asset_rows, "DELIVERED_INVENTORY", unavailable):
                    failures = asset_rows.run(root)
                self.assertEqual(len(failures), 1)
                self.assertIn("cannot review unchanged rows against the protected package", failures[0])
                self.assertIn(f"cannot read Git evidence {unavailable}", failures[0])


class EvidenceStatusTests(unittest.TestCase):
    def test_evidenced_cannot_leave_a_value_unknown(self):
        for algorithm, size, expected in (
            ("RSA", "2048-bit modulus", None),
            ("UNKNOWN", "2048-bit modulus", "UNKNOWN algorithm"),
            ("RSA", "UNKNOWN", "UNKNOWN parameter_size"),
            ("unknown", "SHA-512; RSA modulus UNKNOWN", "UNKNOWN algorithm, parameter_size"),
        ):
            with self.subTest(algorithm=algorithm, size=size):
                row = {"value_status": "EVIDENCED", "class": "Q-VULN-SIG", "basis": "",
                       "algorithm": algorithm, "parameter_size": size}
                failures = asset_rows.value_status_failures(row, asset_rows.AssumptionSources())
                if expected:
                    self.assertIn(expected, "\n".join(failures))
                else:
                    self.assertEqual(failures, [])

    def test_assumed_default_requires_specific_pinned_evidence(self):
        source = "services/src/main/java/org/keycloak/keys/AbstractGeneratedRsaKeyProviderFactory.java"
        claim = "The caller creates a generated RSA signing key without setting a key size. The factory default applies."
        row = {"asset_id": "CB-IAM-9999", "value_status": "ASSUMED", "algorithm": "RSA", "class": "Q-VULN-SIG",
               "parameter_size": "2048-bit RSA modulus", "path": "services/src/main/java/Example.java",
               "purpose": "generate a realm RSA signing key", "locator_type": "line", "locator": "43"}
        for changes, basis, expected in (
            ({}, f"{claim} [{source}:L43]", None),
            ({}, f"{claim} [{source}:L43, L62]", None),
            ({}, f"{claim} [services/src/main/java/org/keycloak/ + keys/AbstractGeneratedRsaKeyProviderFactory.java, L43]", None),
            ({}, "The default applies here.", "name a specific repository default"),
            ({}, f"The default algorithm is assumed [{source}:L43].", "explain why it applies"),
            ({}, f"{claim} [services/NoSuchFactory.java:L43]", "does not resolve at the pinned commit"),
            ({}, f"{claim} [{source}:L99999]", "does not resolve at the pinned commit"),
            ({}, f"{claim} [{source}:L62-L43]", "does not resolve at the pinned commit"),
            ({}, f"{claim} [{source}:L45]", "source that supplies the named default"),
            ({}, f"{claim} [{source}:file]", "source that supplies the named default"),
            ({"path": source}, f"{claim} [{source}:L43]", "source that supplies the named default"),
            ({"parameter_size": "4096-bit RSA modulus"}, f"{claim} [{source}:L43]", "source that supplies the named default"),
            ({"parameter_size": "2048-bit digest; 4096-bit RSA modulus"}, f"{claim} [{source}:L43]", "algorithm and use"),
            ({"purpose": "configure an imported realm RSA signing key"}, f"{claim} [{source}:L43]", "algorithm and use"),
            ({"purpose": "choose an RSA private key for an external TLS client"}, f"{claim} [{source}:L43]", "algorithm and use"),
            ({"parameter_size": "UNKNOWN"}, f"{claim} [{source}:L43]", "UNKNOWN parameter_size"),
        ):
            with self.subTest(changes=changes, basis=basis):
                failures = asset_rows.value_status_failures(row | changes | {"basis": basis}, asset_rows.AssumptionSources())
                if expected:
                    self.assertIn(expected, "\n".join(failures))
                else:
                    self.assertEqual(failures, [])

    def test_hmac_assumption_requires_a_default_for_this_algorithm_and_use(self):
        row = asset_rows.delivered_assets()["CB-IAM-5412"] | {"value_status": "ASSUMED"}
        claim = "The generated key has no key size override, so the factory default applies."
        key_providers = "services/src/main/java/org/keycloak/keys"
        sources = asset_rows.AssumptionSources()
        for factory, size, changes, expected in (
            ("AbstractGeneratedRsaKeyProviderFactory", "2048-bit HMAC key", {}, False),
            ("GeneratedHmacKeyProviderFactory", "1024-bit HMAC key", {}, True),
            ("GeneratedHmacKeyProviderFactory", "128-byte HMAC key", {}, True),
            ("GeneratedHmacKeyProviderFactory", "128-bit HMAC key", {}, False),
            ("GeneratedHmacKeyProviderFactory", "1024-bit HMAC key",
             {"purpose": "verify messages with an imported HMAC key"}, False),
        ):
            with self.subTest(factory=factory, size=size, changes=changes):
                basis = f"{claim} [{key_providers}/{factory}.java:L43]"
                failures = asset_rows.value_status_failures(row | {
                    "basis": basis, "parameter_size": size,
                } | changes, sources)
                if expected:
                    self.assertEqual(failures, [])
                else:
                    self.assertIn("algorithm and use", "\n".join(failures))

    def test_every_delivered_assumption_still_has_applicable_evidence(self):
        sources = asset_rows.AssumptionSources()
        assumed = [row for row in asset_rows.delivered_assets().values() if row["value_status"] == "ASSUMED"]
        self.assertEqual(len(assumed), 71)
        for row in assumed:
            with self.subTest(asset_id=row["asset_id"]):
                self.assertEqual(asset_rows.value_status_failures(row, sources), [])

    def test_named_token_fallback_is_limited_to_the_cited_operation(self):
        row = asset_rows.delivered_assets()["CB-TSA-3304"]
        sources = asset_rows.AssumptionSources()
        self.assertEqual(asset_rows.value_status_failures(row, sources), [])
        for changes in (
            {"asset_id": "CB-TSA-9999"},
            {"basis": row["basis"].split(". ", 1)[1]},
            {"basis": row["basis"].replace("DefaultTokenManager", "UnrelatedProvider")},
        ):
            with self.subTest(changes=changes):
                failures = asset_rows.value_status_failures(row | changes, sources)
                self.assertIn("source that supplies the named default", "\n".join(failures))
