---
title: "Keycloak Post-Quantum Cryptography: Requirements and Acceptance"
lang: en-US
---

## Executive summary

Sign-off requires evidence that the migration retires or explicitly excepts vulnerable cryptography, preserves authorized identity flows, and works with each in-scope counterparty at the actual enforcement boundary.
The proposed release gates require a reconciled inventory, settings-only selection where policy permits a choice, complete-message capacity, and tested rollback.
**Evidence limits.** The measured inventory describes the pinned source; enabled deployment profiles, provider approval, negotiated algorithms and peer readiness are unknown until verified for the configured exchange [data/2-cbom.csv:scope_basis] [data/3-external-interfaces.csv:evidenced_support].

## Functional requirements

### Whole-system requirements

The [CBOM](data/2-cbom.csv) measures 3,739 assets, including 1,298 PROD assets; the table excludes coverage rows and is a baseline, not a closing inventory [data/2-cbom.csv:row_type, scope_tag, class].

| Class | PROD | TEST | VENDORED | TOOLING | Total |
| --- | ---: | ---: | ---: | ---: | ---: |
| CLASSICAL-WEAK | 35 | 71 | 5 | 5 | 116 |
| Q-VULN-KX | 119 | 186 | 0 | 12 | 317 |
| Q-VULN-SIG | 126 | 681 | 4 | 1 | 812 |
| Q-RESIZE | 81 | 147 | 0 | 3 | 231 |
| PQC-PRESENT | 31 | 42 | 0 | 0 | 73 |
| Q-SAFE | 160 | 264 | 1 | 1 | 426 |
| UNKNOWN | 746 | 906 | 96 | 16 | 1,764 |
| Total | 1,298 | 2,297 | 106 | 38 | 3,739 |

The [requirements catalog](data/4-traceability.csv) defines 61 proposed requirements, covering all 66 families with a replace, resize or hybrid treatment and all 30 future-state rules [data/4-traceability.csv:family_ids, rule_ids] [data/3-replacement-map.csv:mode] [data/2-business-rules.csv:state].
The following work areas account for every requirement; the CSV gives each requirement's exact wording and joins.

| Work area | Requirements | Proposed behavior to verify |
| --- | --- | --- |
| Provider, policy and exceptions | FR-01, FR-02, FR-06, FR-12, FR-13, FR-24, FR-26 to FR-29 | Verify operation-specific capability, authorized selection, explicit weak-algorithm retirement and scoped exceptions; require resolution work for every PROD UNKNOWN even in a mode-none family. |
| Transport and trust | FR-07 to FR-10, FR-33, FR-37, FR-41, FR-42, FR-51, FR-54, FR-58 | Verify negotiated groups per hop, certificate trust separately from key exchange, cluster rotation and distinct registry trust; gate test SSH and SASL independently of TLS. |
| Tokens, assertions, events and proofs | FR-03 to FR-05, FR-17, FR-20, FR-21, FR-31, FR-32, FR-34, FR-35, FR-48, FR-55, FR-56, FR-59 to FR-61 | Gate asymmetric wire profiles, keep both decisions for JWE and distinct SAML protection, move internal HMAC choice to server policy, and verify each complete carrier and consumer. |
| Credentials and custody | FR-11, FR-14 to FR-16, FR-18, FR-19, FR-23, FR-36, FR-38, FR-44 to FR-47, FR-49, FR-50, FR-52, FR-53, FR-57 | Verify authorized rotation, recovery, password rehash, OTP enrollment, WebAuthn and wallet exchanges; keep symmetric strengths and positive fixtures aligned with their profile. |
| Other digest and authentication operations | FR-22, FR-25, FR-39, FR-40, FR-43 | Verify identifiers and relied-on release checksums by their own formats, retain DPoP replay decisions across cutover, resolve negotiated Kerberos types and validate release signatures with their consumers. |
| Performance | FR-30 | Compare handshake and signing operations with a classical control under matched conditions; do not infer compatibility or size fit from performance. |

### Where the requirements are enforced

Quarkus explicitly installs the crypto implementation at bootstrap according to FIPS mode: the default provider when disabled, or the strict or non-strict FIPS provider when enabled [common/src/main/java/org/keycloak/common/crypto/FipsMode.java:L3-L6] [quarkus/deployment/src/main/java/org/keycloak/quarkus/deployment/KeycloakProcessor.java:L1053-L1067] [quarkus/runtime/src/main/java/org/keycloak/quarkus/runtime/KeycloakRecorder.java:L325-L339].
Startup fails when that class cannot be loaded or instantiated [quarkus/runtime/src/main/java/org/keycloak/quarkus/runtime/KeycloakRecorder.java:L325-L337].
When no implementation has been installed, as in standalone initialization, `CryptoIntegration` falls back to Java `ServiceLoader`, selects the highest-ordered implementation and fails if none loads [common/src/main/java/org/keycloak/common/crypto/CryptoIntegration.java:L29-L37, L58-L76].
Selecting or enabling an SPI provider for an optimized server requires rebuilding; that is not request-time algorithm agility [docs/guides/server/configuration-provider.adoc:L56-L120].
The session factory registers enabled provider factories, and OIDC discovery reads their identifiers [services/src/main/java/org/keycloak/services/DefaultKeycloakSessionFactory.java:L356-L395] [services/src/main/java/org/keycloak/protocol/oidc/OIDCWellKnownProvider.java:L271-L295].
At request time token signing looks up the registered signer by the resolved algorithm, using the client setting where applicable before the realm setting and built-in fallback [services/src/main/java/org/keycloak/jose/jws/DefaultTokenManager.java:L78-L86, L205-L243].
For FR-01 and DE-01, T-01 must distinguish explicit Quarkus installation from standalone fallback and verify operation capability separately from installation [data/4-tests.csv:T-01] [3-target-design.md:DE-01].
FR-02 verifies authorized algorithm choice at request time; listing an algorithm in discovery must not authorize it for a client.

TLS is selected before the realm or client policy is known: the JVM reads its named groups once, and an explicit `jdk.tls.namedGroups` replaces the feature's preferred list [quarkus/runtime/src/main/java/org/keycloak/quarkus/runtime/tls/HybridKeyExchange.java:L85-L107].
The enabled feature prefers hybrid groups but retains classical groups and does not disable TLS 1.2; outgoing Java clients do not inherit the HTTPS listener's protocol settings [docs/guides/server/post-quantum-cryptography.adoc:L38-L99].
For FR-07 to FR-09, require TLS 1.3 and hybrid-only effective groups on each strict route, confirm the selected group, and permit a named classical peer only on its approved compatible route.
Verify main and management listener protocols independently from `jdk.tls.client.protocols` [docs/guides/server/post-quantum-cryptography.adoc:L85-L93].
Because JSSE named groups are process-wide today, separate strict and compatible connections by process or proxy until independent group controls exist [quarkus/runtime/src/main/java/org/keycloak/quarkus/runtime/tls/HybridKeyExchange.java:L38-L52, L96-L124].
A terminating proxy owns client-facing TLS; test its backend hop separately when it re-encrypts, and record the actual terminator when it passes TLS through [docs/guides/server/reverseproxy.adoc:L16-L33].

The hybrid TLS feature conflicts with FIPS at startup; the OAuth ML-DSA feature has its own FIPS guard, while WebAuthn ML-DSA requires a capable browser and authenticator and depends on the configured provider's approved algorithms in FIPS mode [docs/guides/server/post-quantum-cryptography.adoc:L94-L110] [services/src/main/java/org/keycloak/utils/FeatureHelper.java:L7-L9] [docs/guides/server-admin/partials/authentication/webauthn.adoc:L137-L144].
FR-12 requires evidence for those three gates independently, for the exact runtime and provider combination, without substituting nonapproved implementations.

### Domain and component coverage

Use the owners in Technical Specification section 5.1.2 and in the [interface register](data/3-external-interfaces.csv) to assign verification; CI coverage is not a substitute for proving a deployed interface [data/3-external-interfaces.csv:owner_components, evidenced_support].

| Domain and component | Verification focus |
| --- | --- |
| Server platform: Quarkus runtime | FR-07, FR-08 and FR-20: main, management, outbound and proxy routes are separate protocol, group and capacity checks. |
| Server platform: Persistence and cluster coordination | FR-18, FR-19 and FR-33: custody, matched recovery, database and cluster peer evidence. |
| Protocols and identity: Realm IAM services | FR-02 to FR-05, FR-11, FR-16 and FR-17: policy selection, signed and encrypted artifacts, credentials and authorized old-key processing. |
| Identity integration: External identity adapters | FR-26, FR-32, FR-34 and FR-39: exchange-specific broker, directory and Kerberos verification. |
| User interfaces: Admin and Account Consoles | FR-16, FR-20 and FR-27: capability-aware controls, passkey handoff, and complete browser carriers. |
| Cluster operations: Kubernetes Operator | FR-08, FR-18 and FR-26: verify the Kubernetes API and Secret boundary separately from the Operator-to-server hop. |

### Representative component and proposed proof slice

Admin and Account Consoles is the representative component; [Defined scope of delivery](5-implementation-plan.md#defined-scope-of-delivery) owns its selection and the slice entry gate.
At the traced PROD asset **CB-CON-0215**, the browser offers ES256 when the login template supplies an empty signature algorithm array, not when the argument is omitted [themes/src/main/resources/theme/base/login/webauthn-register.ftl:L25-L32] [themes/src/main/resources/theme/base/login/resources/js/webauthnRegister.js:L19, L82-L90] [data/2-cbom.csv:CB-CON-0215].
Separately, the server expects ES256 and RS256 for registration when the realm's WebAuthn policy has an empty signature algorithm list [services/src/main/java/org/keycloak/authentication/requiredactions/WebAuthnRegister.java:L435-L442] [server-spi-private/src/main/java/org/keycloak/models/Constants.java:L96].
The trace runs from CB-CON-0215 through FAM-13, DE-10 and FR-16 to WI-110 under BR-F-16 [data/3-replacement-map.csv:FAM-13] [3-target-design.md:High-level design] [data/4-traceability.csv:FR-16] [data/5-backlog.csv:WI-110] [data/2-business-rules.csv:BR-F-16].
For creation and registration on EXT-02 and EXT-22, the proposed strict path offers policy-approved ML-DSA-65 or clearly refuses unsupported enrollment without an implicit ES256 fallback [data/3-external-interfaces.csv:EXT-02, EXT-22].
With the same eligible browser and authenticator, record the offered algorithm and registered credential, then request its assertion on EXT-160 and verify that assertion on EXT-58 [data/3-external-interfaces.csv:EXT-160, EXT-58].
T-23 covers the successful flow and authorized classical control, and T-24 covers rejection of disallowed enrollment or an invalid assertion [data/4-tests.csv:T-23, T-24] [data/4-parity.csv:PM-29, PM-31 through PM-34].
T-38 must verify the complete registration and sign-in forms; a modeled fit does not establish browser support, authenticator support or provider capability [data/3-limit-checks.csv:LC-055 through LC-058] [data/4-tests.csv:T-38].
Qualify the exact non-FIPS runtime and provider with the selected browser and authenticator before exercising the pilot in T-23 and T-24 [5-implementation-plan.md:Defined scope of delivery] [data/4-tests.csv:T-23, T-24].
Use T-27 only for provider qualification in strict and non-strict FIPS modes [data/4-tests.csv:T-27].
The trace specifies evidence to collect; it does not establish a completed proof or pass.

## Functional parity matrix

The [full parity matrix](data/4-parity.csv) is the AC-09 population: 59 measured rows, of which 32 are preserved and 27 are intended differences, all linked to FR-27 and T-47 [data/4-parity.csv:verdict, requirement_ids, test_ids].
Compare authorized outcomes before and after each change, including refusal of unauthorized use, and record the row-specific difference only where the matrix declares one.

| Parity rows | Existing behavior and proposed outcome | Joined FR and T examples |
| --- | --- | --- |
| PM-01 to PM-04 | Preserve authorized password, OTP and signed client authentication; rehash an eligible legacy password only after successful verification [services/src/main/java/org/keycloak/credential/PasswordCredentialProvider.java:L218-L252] [services/src/main/java/org/keycloak/credential/OTPCredentialProvider.java:L102-L129] [services/src/main/java/org/keycloak/authentication/authenticators/client/JWTClientAuthenticator.java:L87-L131]. | FR-14 / T-29; FR-15 / T-30; FR-32 / T-14, T-15 |
| PM-05 to PM-12 | Preserve registry-based discovery, eligible passive keys for decryption, encryption of signed tokens when both algorithms resolve, and all four UserInfo response modes from its independent signing and encryption settings; change signing defaults, JWE parameters and internal HMAC selection by policy [services/src/main/java/org/keycloak/protocol/oidc/OIDCWellKnownProvider.java:L271-L290] [services/src/main/java/org/keycloak/jose/jws/DefaultTokenManager.java:L131-L179, L205-L297] [services/src/main/java/org/keycloak/protocol/oidc/OIDCAdvancedConfigWrapper.java:L55-L85] [services/src/main/java/org/keycloak/protocol/oidc/endpoints/UserInfoEndpoint.java:L323-L358] [data/4-parity.csv:PM-05 through PM-12]. | FR-02 / T-02; FR-04 / T-17; FR-05 / T-18; FR-11 / T-25, T-26; FR-21 / T-43 |
| PM-13 to PM-16 | Preserve required SAML signature validation and assertion encryption/decryption; fail closed when required protection cannot be supplied [services/src/main/java/org/keycloak/protocol/saml/SamlService.java:L349-L359] [services/src/main/java/org/keycloak/protocol/saml/SamlProtocol.java:L596-L621] [services/src/main/java/org/keycloak/broker/saml/SAMLEndpoint.java:L585-L608]. | FR-17 / T-19; FR-34 / T-20 |
| PM-17 to PM-19 | Preserve Admin REST authentication and Admin Console routing on the main listener; verify management metrics and health on its configured management or main listener independently [services/src/main/java/org/keycloak/services/resources/admin/AdminRoot.java:L68-L75, L168-L235] [docs/guides/server/management-interface.adoc:L10-L20, L37-L51] [docs/guides/observability/health.adoc:L76-L102] [data/3-external-interfaces.csv:EXT-35]. | FR-08 / T-04, T-47 |
| PM-20 to PM-22 | Preserve filtering and provider names in the realm key list, rendering of server-defined properties, creation without an existing ID, and loading and updating by ID [js/apps/admin-ui/src/realm-settings/keys/KeysListTab.tsx:L93-L111] [js/apps/admin-ui/src/realm-settings/keys/key-providers/KeyProviderForm.tsx:L38-L40, L54-L68, L77-L83, L112-L117]. | FR-01 / T-01; FR-11 / T-25, T-39 |
| PM-23 to PM-25 | Preserve the client signing, key-management and content selectors, and distinguish asymmetric client JWT from client-secret MAC [js/apps/admin-ui/src/clients/advanced/FineGrainOpenIdConnect.tsx:L26-L62, L91-L123, L152-L186] [js/apps/admin-ui/src/clients/credentials/SignedJWT.tsx:L15-L45]. | FR-02 / T-02; FR-05 / T-18; FR-32 / T-15 |
| PM-26 to PM-28 | Retain SAML client and broker sign and encryption controls, but change the options to match approved profiles and retire weak choices [js/apps/admin-ui/src/clients/add/SamlSignature.tsx:L10-L17, L67-L87] [js/apps/admin-ui/src/identity-providers/add/DescriptorSettings.tsx:L210-L235, L263-L280]. | FR-06 / T-03; FR-17 / T-19; FR-34 / T-20 |
| PM-29 and PM-30 | Retain WebAuthn and OTP policy controls; change the proposed WebAuthn offer and new OTP default without silently changing existing credential parameters [js/apps/admin-ui/src/authentication/policies/WebauthnPolicy.tsx:L119-L136, L170-L176] [js/apps/admin-ui/src/authentication/policies/OtpPolicy.tsx:L32-L34, L50-L56, L137-L146]. | FR-16 / T-23, T-24; FR-15 / T-30 |
| PM-31 to PM-34 | Keep the Account Console handoff and manual sign-in, and keep automatic WebAuthn subject to eligibility and configured mediation (conditional by default); change the registration offer as specified for the proof slice [js/apps/account-ui/src/account-security/SigningIn.tsx:L314-L326] [themes/src/main/resources/theme/base/login/webauthn-register.ftl:L25-L46] [themes/src/main/resources/theme/base/login/webauthn-authenticate.ftl:L119-L137] [themes/src/main/resources/theme/base/login/passkeys.ftl:L19-L46] [themes/src/main/resources/theme/base/login/resources/js/passkeysConditionalAuth.js:L31-L83]. | FR-16 / T-23, T-24, T-38 |
| PM-35 to PM-40 | Expect larger encoded keys, tokens, OAuth client assertions, SAML assertions, certificate chains and hybrid handshakes; verify complete artifacts against the consumer checks below [data/4-parity.csv:PM-35 through PM-40] [data/3-limit-checks.csv:consumer, limit]. | FR-20 / T-33, T-34, T-35, T-37, T-39 |
| PM-42 to PM-46 | Preserve direct JWE restart cookies [services/src/main/java/org/keycloak/protocol/RestartLoginCookie.java:L126-L142, L179-L215] and CIBA redemption [services/src/main/java/org/keycloak/protocol/oidc/grants/ciba/CibaGrantType.java:L138-L157], response [services/src/main/java/org/keycloak/protocol/oidc/grants/ciba/endpoints/BackchannelAuthenticationEndpoint.java:L100-L134] and ping contracts [services/src/main/java/org/keycloak/protocol/oidc/grants/ciba/endpoints/BackchannelAuthenticationCallbackEndpoint.java:L219-L238]; treat the larger signed CIBA initiation request as a separate intended difference [services/src/main/java/org/keycloak/protocol/oidc/grants/ciba/endpoints/request/BackchannelAuthenticationEndpointRequestParserProcessor.java:L59-L81] [data/4-parity.csv:PM-42 through PM-46]. | FR-59 / T-35, T-49; FR-60 / T-36 |

## Requirements traceability matrix

Use the [full traceability matrix](data/4-traceability.csv) for FR-to-family or rule, design element, test and acceptance joins, and the [test catalog](data/4-tests.csv) for the exact reciprocal FR and interface joins.
The following decision paths show representative joins; the full CSV controls the remaining links.

| Requirement | Family or rule and design | Verification and sign-off |
| --- | --- | --- |
| FR-02: Settings-only selection | BR-F-02, BR-C-047 and BR-C-048; DE-02, DE-03 | T-02 maps setting changes to tests and exchanges; T-03 verifies refusal. AC-06 to AC-09. |
| FR-07, FR-08 and FR-09: Separate strict and compatibility paths | FAM-01, FAM-261, FAM-270 to FAM-272; DE-04 | T-04 to T-08 verify actual hop behavior. Check the TLS 1.2 compatibility cipher and TLS 1.3 listener suites separately from the negotiated group; AC-04 and AC-09. |
| FR-16: WebAuthn | FAM-13 and BR-F-16; DE-10 | T-23 and T-24 at registration and assertion verification, T-38 for complete-message fit; AC-04, AC-05 and AC-09. |
| FR-19: Recovery | BR-F-19; DE-08, DE-09, DE-11, DE-14 | T-32 names one recovery case for each wire or stored-key change in DE-04 through DE-13; see AC-10. |
| FR-24: Unknown production assets | BR-F-24; DE-01, DE-11, DE-13, DE-14 | T-48 reconciles evidence and the approved exception register, T-31 checks custody and T-28 tests exception expiry; AC-03 and AC-06. |
| FR-31: Client assertions | FAM-05 and BR-F-20; DE-03, DE-07 | T-35 distinguishes ordinary and UMA parameter checks; AC-05. |
| FR-39: Kerberos | FAM-22 and BR-F-30; DE-01, DE-03, DE-13, DE-14 | T-46 records the negotiated type and sign-in parity; T-28 and T-48 verify the exception and disposition (AC-03, AC-04, AC-09). |
| FR-52: SD-JWT | FAM-211 and BR-F-20; DE-10 and DE-13 | T-40 covers issuance and both presentation modes, LC-095 through LC-099; AC-05. |
| FR-53: mdoc | FAM-221 and BR-F-20; DE-10 and DE-13 | T-41 covers issuance and gated presentation, LC-100 through LC-103; AC-05. |
| FR-56: DPoP | FAM-76 and FAM-247; BR-F-26; DE-07, DE-11 and DE-13 | T-42 covers independent headers including LC-107; T-51 and T-52 cover replay and binding; AC-05 and AC-09. |
| FR-60: Direct JWE consumers | FAM-268 for direct key management; FAM-07 and FAM-28 for content encryption; BR-F-20; DE-08, DE-11, DE-13 | T-36 covers cookies and the three CIBA carriers for redemption, initiation response and ping; AC-05 and AC-09. |
| FR-61: Realm token and client-assertion carriers | FAM-04, FAM-05, FAM-263 and BR-F-20; DE-03, DE-07 | T-34 and T-35 verify separate header, query, form and grant bounds; T-55 verifies the upstream assertion under LC-308; AC-04 and AC-05. |

### Verification boundaries and controls

The 55 planned tests comprise eight unit, 38 interoperability, two performance and seven negative tests [data/4-tests.csv:type].
Unit checks cover selection, registry availability, key and credential behavior and inventory reconciliation; interoperability evidence records the actual profile, verified operation and outcome at each counted exchange, and is rolled up only after its applicable exchanges pass [data/4-tests.csv:T-01, T-02, T-43, T-48, T-55].
For T-09, compare full hybrid and classical handshakes in the same run with the same peer, hop, TLS version, certificate chain, load and runtime; record the sample and negotiated groups, median and tail latency ratios and CPU per-handshake ratio, with resumption reported separately [data/4-tests.csv:T-09].
For T-16, compare signing and verification separately with matching classical controls in the same run using equivalent claims, workload and provider mode; these ratios are separate from encoded fit or interoperability evidence [data/4-tests.csv:T-09, T-16].

| Negative test | Refusal boundary | Passing control where permitted |
| --- | --- | --- |
| T-03 | Startup capability gate for an unavailable required profile, or request-time policy, parameter validator and registry for a disallowed realm or client choice. | T-02, T-18 or T-19 with the permitted setting and registered operation. |
| T-05 | Terminating listener or initiating TLS client rejects the classical-only peer before HTTP on the strict hop; with the hybrid feature enabled, startup rejects a configuration with no available hybrid group [quarkus/deployment/src/main/java/org/keycloak/quarkus/deployment/KeycloakProcessor.java:L1053-L1067] [quarkus/runtime/src/main/java/org/keycloak/quarkus/runtime/tls/HybridKeyExchange.java:L38-L52, L96-L124]. | T-04 and T-07 for supported hybrid; T-06 for the same approved classical peer on a separate route; T-08 proves the enforcing proxy hop. For each split UMA exchange EXT-199 to EXT-210, require active approval for that peer and hop before exercising the classical control; otherwise mark it strict-only [data/4-tests.csv:T-05, T-06]. |
| T-11 | Applicable trust manager, certificate validator, cluster peer trust, revocation verifier or trusted proxy certificate lookup rejects invalid evidence. | T-10 and T-12 with a valid identity and chain. |
| T-15 | Client, realm, partner, credential, event or DPoP verifier rejects unauthorized or invalid signatures, separately from parser fit. | T-13, T-14, T-21, T-22 or T-52 for a permitted verified exchange. |
| T-24 | WebAuthn registration policy or assertion verifier refuses retired or unapproved algorithms and invalid assertions. | T-23 with supported ML-DSA and a separately approved existing classical credential. |
| T-27 | Check startup for hybrid TLS, feature activation for OAuth ML-DSA and approved provider operations for WebAuthn independently. | Supported FIPS password and keystore operations in each applicable mode, with the exact provider recorded. |
| T-28 | Exception register plus affected enforcement point denies unapproved, unscoped or expired cases. | T-06 with active scoped approval, or a retained fixture with effective approval on its permitted path. |

The Java 27 hybrid CI job pins a single named group in a dedicated fork whose suite currently selects only LDAP [.github/workflows/ci.yml:L353-L357] [tests/base/src/test/java/org/keycloak/tests/suites/HybridKeyExchangeTestSuite.java:L3-L18].
The FIPS unit and integration container scripts run Java 25; the integration workflow selects strict and non-strict modes and their corresponding suites [.github/workflows/ci.yml:L951-L997] [.github/scripts/run-fips-ut.sh:L3-L16, L21-L29] [.github/scripts/run-fips-it.sh:L4-L17, L25-L30, L60-L61] [tests/base/src/test/java/org/keycloak/tests/suites/FipsStrictTestSuite.java:L31-L77] [tests/base/src/test/java/org/keycloak/tests/suites/FipsNonStrictTestSuite.java:L31-L75].
T-23 and T-24 have a partial baseline: virtual Chrome registration and sign-in, invalid-signature rejection and stored counter checks, including ML-DSA-65 [tests/webauthn/src/test/java/org/keycloak/tests/webauthn/WebAuthnMLDSATest.java:L32-L53, L63-L103, L123-L128] [data/4-tests.csv:T-23, T-24].
That test does not cover the Account Console handoff, concurrent assertions, physical authenticators or deployment support.
The test catalog distinguishes partial evidence from cases with no matching pinned baseline; neither the Java 21 compile baseline, a configured CI suite nor an available vendor implementation proves production capability [pom.xml:L33-L41] [data/4-tests.csv:existing_suite].

T-45 records release signature verification on EXT-211 separately from checksum download and verification on EXT-212 [data/4-tests.csv:T-45].
T-53 records test-host provisioning on EXT-213 separately from SSH authentication on EXT-214 [data/4-tests.csv:T-53].
These tests do not contribute to the counted counterparty rollup [data/3-external-interfaces.csv:EXT-211 to EXT-214].

### Complete-message checks

The [limit-check register](data/3-limit-checks.csv) defines the AC-05 population.
Its 227 rows record the design comparison at each consumer: 87 `fits`, 137 `unknown` and 3 `does not fit` [data/3-limit-checks.csv:family_id, consumer, fit].
Close each row with the complete encoded artifact, effective configured bound and passing result at its actual consumer; examples, raw cryptographic sizes and an adjacent consumer's result do not qualify.

| Check group | Proposed closing exercise |
| --- | --- |
| LC-029 and LC-030: `client_assertion` | Compare client credentials and no-bearer UMA in T-35: in warning mode, client credentials authenticates before the oversized field is removed from the grant form, whereas only the no-bearer UMA branch delegates to client authentication after the check and the assertion authenticator reads the original decoded request [services/src/main/java/org/keycloak/protocol/oidc/endpoints/TokenEndpoint.java:L145-L165, L261-L285] [services/src/main/java/org/keycloak/protocol/oidc/grants/PermissionGrantType.java:L59-L84, L111-L119] [services/src/main/java/org/keycloak/authentication/authenticators/client/ClientAssertionState.java:L62-L66]. |
| LC-029 to LC-031: effective client-assertion limits | Fail-fast must reject an oversized client assertion in the ordinary grant and no-bearer UMA comparison at the parameter check; test the stock 4,000-character bound and the configured bound independently of the HTTP form and proxy limits [services/src/main/java/org/keycloak/protocol/oidc/OIDCProviderConfig.java:L27-L30, L73-L96] [services/src/main/java/org/keycloak/protocol/oidc/endpoints/TokenEndpoint.java:L261-L285]. |
| LC-202 to LC-204: listed grant parameters | Verify the grant-listed `subject_token`, `actor_token` and JWT grant `assertion` separately against the stock 20,000-character token-parameter bound, the effective setting and the HTTP form limit [services/src/main/java/org/keycloak/protocol/oidc/grants/TokenExchangeGrantType.java:L109-L112] [services/src/main/java/org/keycloak/protocol/oidc/grants/JWTAuthorizationGrantType.java:L239-L242] [services/src/main/java/org/keycloak/protocol/oidc/OIDCProviderConfig.java:L44-L49, L84-L96] [services/src/main/java/org/keycloak/protocol/oidc/endpoints/TokenEndpoint.java:L261-L285] [quarkus/runtime/src/main/resources/application.properties:L68-L69]. |
| LC-190 to LC-195 and LC-200 to LC-204: signed realm tokens and assertions | Check each form-encoded POST attribute before percent decoding and the whole encoded proxy body separately, including form fields accompanying an assertion; measure the entire HTTP/1.1 request line and HTTP/2 uncompressed header list including `:path` and field overhead separately [quarkus/runtime/src/main/resources/application.properties:L68-L86] [RFC 9113](https://www.rfc-editor.org/rfc/rfc9113.html#name-http-fields). |
| LC-308: outbound broker private-key `client_assertion` (FAM-263) | In T-55, check the full compact assertion against the effective upstream token-endpoint limit on EXT-48 and EXT-123, and record the upstream verifier and token exchange outcomes separately from inbound authentication [data/3-limit-checks.csv:LC-308] [data/4-tests.csv:T-55]. |
| PM-47: broker retrieval | Measure the realm access token in `Authorization` on default-enabled EXT-95 V1 GET; on opt-in EXT-120 V2 POST, measure the `token` form field and any configured confidential-client assertion separately from the DPoP proof header when required [common/src/main/java/org/keycloak/common/Profile.java:L205-L206] [services/src/main/java/org/keycloak/services/resources/IdentityBrokerService.java:L304-L369, L439-L455] [data/3-external-interfaces.csv:EXT-95, EXT-120]. |
| LC-032 to LC-034 and LC-170 to LC-189: JWE and CIBA | Close FAM-268 direct symmetric JWE (LC-170 to LC-173 and LC-182 to LC-185) using complete consumer evidence, not the asymmetric KEM gate; measure restart cookie storage and return at the browser and request headers, the separate signed CIBA initiation form, `auth_req_id` redemption at the grant, the initiation JSON response at the client, and the ping JSON at its receiver [data/4-tests.csv:T-34 through T-36] [data/4-parity.csv:PM-42 through PM-46]. |
| PM-42 and PM-44 to PM-46: independent carriers | Apply the token endpoint parameter bound only to the applicable grant parameter; do not reuse it for cookies, response JSON or notification JSON [services/src/main/java/org/keycloak/protocol/RestartLoginCookie.java:L126-L142, L179-L215] [services/src/main/java/org/keycloak/protocol/oidc/grants/ciba/CibaGrantType.java:L138-L157] [services/src/main/java/org/keycloak/protocol/oidc/grants/ciba/endpoints/BackchannelAuthenticationEndpoint.java:L100-L134] [services/src/main/java/org/keycloak/protocol/oidc/grants/ciba/endpoints/BackchannelAuthenticationCallbackEndpoint.java:L219-L238]. |
| LC-304 and LC-305: refresh and offline introspection | Use T-34 to measure the form-encoded HS512 `token` attribute at Keycloak and the complete encoded proxy body on EXT-170 and EXT-171; use T-35 to check a configured client assertion independently (LC-031 and LC-195) [data/4-tests.csv:T-34, T-35] [data/3-external-interfaces.csv:EXT-170, EXT-171] [data/3-limit-checks.csv:consumer, LC-031, LC-195]. |
| LC-040, LC-042, LC-047 and LC-052: SAML Redirect and POST | In T-37 use the full Redirect request line and actual encoding, not the LC-040 upper bound, to establish fit. Measure the percent-encoded POST attribute before decoding, independently of any proxy body or decoded XML limit [data/3-limit-checks.csv:LC-037, LC-040, LC-042, LC-047, LC-052] [data/4-tests.csv:T-37]. |
| LC-074, LC-075 and LC-091: certificate storage and validation | In T-39 record default-provider cluster JSON and the database read-back separately from the column-width comparison. For chain validation, distinguish the root-inclusive DER model from the actual consumer carrier; record whether the root is sent, supplied separately as a trust anchor, or both [data/3-limit-checks.csv:LC-074, LC-075, LC-091] [data/4-tests.csv:T-39]. |
| LC-306 and LC-307: direct SAML SOAP logout | Use T-37 to measure the complete request and response envelopes separately on EXT-101, using the service provider's request allowance and Keycloak's outbound HTTP client response allowance rather than the Redirect, browser POST or artifact resolver limits [data/4-tests.csv:T-37] [data/3-external-interfaces.csv:EXT-101] [data/3-limit-checks.csv:consumer]. |
| LC-073: hybrid groups on the main listener | With the hybrid feature enabled, the TLS 1.3 offer depends on the runtime and effective named groups [docs/guides/server/post-quantum-cryptography.adoc:L38-L56, L85-L95] [quarkus/runtime/src/main/java/org/keycloak/quarkus/runtime/tls/HybridKeyExchange.java:L96-L107]. Verify the complete handshake on the actual hop, including HTTPS hostname diagnostics on EXT-152 when enabled; use RFC 9846 for framing and RFC 10024 for hybrid shares, and capture extensions, the applicable certificate chain and separate evidence for provider availability, proxy behavior and peer limits [data/3-limit-checks.csv:LC-073] [data/3-external-interfaces.csv:EXT-152] [data/4-tests.csv:T-33]. |
| LC-095 to LC-107: wallet and DPoP limits | Verify SD-JWT and mdoc fit with the actual wallet and verifier, and count DPoP with the complete header set at each ingress and backend, including device-code redemption on EXT-175 when a proof is required. LC-107 belongs to the separately deployed protected API, not to Keycloak or the proxy [docs/guides/securing-apps/dpop.adoc:L128-L141, L167-L199] [data/3-external-interfaces.csv:EXT-175] [data/4-tests.csv:T-40 through T-42]. |
| LC-311: X.509 certificate key identifiers | Measure the full encoded certificate or chain with the selected identifier fields in T-44. Record the actual allowance and acceptance independently of the chain signature check [data/3-limit-checks.csv:LC-311]. |
| Additional independent consumers | Record separate results for SAML signing and encryption certificate storage and import, SAML artifact resolver SOAP, realm key storage and administration, cluster storage, DPoP header lists, CIBA request and JWKS, HTTP CRL and OCSP responses and the LDAP CRL route, wallet responses, remote JWKS, backchannel logout, Hot Rod fixture frames and both replay-marker storage paths. Do not substitute another boundary or a stock-capacity model for a deployed peer result [data/3-limit-checks.csv:consumer] [data/4-tests.csv:T-30, T-34 to T-46, T-53, T-54]. |

## Acceptance criteria you sign off on

Sign off on the final evidence by criterion, not on the baseline class totals, proposed treatments or an exception presented as success.
For any asset exception, retain the asset IDs, peer if relevant, approver, reason, compensating control and its limit, expiry and review trigger; record residual exposure separately from migrated assets.

| ID | Population | Threshold | Closing evidence |
| --- | --- | --- | --- |
| AC-01 | Final PROD `Q-VULN-KX` and `Q-VULN-SIG` assets. | Zero without an approved, active recorded exception. | Closing CBOM, migrated dispositions and exception register reconciled by T-48. |
| AC-02 | Final TEST, TOOLING and VENDORED `Q-VULN-KX` and `Q-VULN-SIG` assets. | Zero without an approved, active recorded exception. | Closing CBOM plus migrated fixture, vendor and release evidence or approved exception IDs, reconciled by T-48. |
| AC-03 | Final PROD `CLASSICAL-WEAK` and `UNKNOWN` assets. | Zero without an approved, active recorded exception; every PROD `UNKNOWN` has resolution work, including kept families. | Evidence of retirement or resolved operation and parameters; closed work-item or exception record per asset, reconciled by T-48. |
| AC-04 | Every distinct `counterparty_key` on a counted row of the [interface register](data/3-external-interfaces.csv): 54 keys across 186 counted exchanges; the four release and test-only rows are excluded. | At least one recorded pass per key covering every applicable registered exchange; zero missing passes. | T-55 ledger keyed by exchange and counterparty, with direction, capability and actual outcome per applicable test; excepted exchanges are not passed. |
| AC-05 | Every row in the [limit-check register](data/3-limit-checks.csv). | Every check fits; zero failed and zero unknown. | Record the complete encoded size, effective consumer limit and end-to-end result per check ID using T-30, T-33 through T-42, T-44 through T-46, T-51, T-53 and T-54; use the proposed T-55 cases on EXT-48 and EXT-123 for the private-key assertion (LC-308), the `client_secret_jwt` assertion value (LC-309) and the full encoded form body (LC-310), with separate evidence per grant and applicable boundary and no copied sensitive values [data/3-limit-checks.csv:LC-308, LC-309, LC-310] [data/4-tests.csv:T-55]. |
| AC-06 | Every targeted component in `data/3-gap-analysis.csv` and all PROD selection points. | Reached score meets or exceeds each target; zero unexcepted PROD points with unknown selection level. | T-48 score reconciliation against final CBOM plus setting, hybrid negotiation and rotation records; report exceptions separately. |
| AC-07 | Every PROD selection point, including single-choice algorithms. | Zero at agility level 1 without an approved, active recorded exception. | Final selection-point inventory independently checked by T-48, with resolved setting or exception evidence. |
| AC-08 | Every component and family pair where policy permits more than one algorithm; the proposed T-02 roster names 24 pairs. | At least one passed settings-only change test per pair; zero pairs without a pass. | Record both authorized settings and outcomes on the same built artifact for the exchanges mapped in T-02. Verify TLS at the actual listener or client engine before realm selection [data/4-tests.csv:T-02]. |
| AC-09 | All rows in `data/4-parity.csv`. | Zero unlisted differences; verify every preserved behavior and each declared intended difference. | T-47 and the row's joined test results keyed by PM ID, with matched input and outcome evidence. |
| AC-10 | Every DE that changes a wire format or stored key; T-32 names ten cases, DE-04 through DE-13. | At least one passed rollback test per affected DE; zero affected DEs without a pass. | Record the T-32 checkpoint, retained artifact or key and observed recovery per DE; after a schema change verify restoration of the old installation before its matched database backup [data/4-tests.csv:T-32] [docs/documentation/upgrading/topics/prep_migration.adoc:L8-L19]. |

The six components have proposed agility targets of 5, while the census-only areas have none [data/3-gap-analysis.csv:unit, agility_target].
For a reached level of 5, demonstrate runtime selection, working hybrid negotiation and passed rotation tests, and show that no non-excepted PROD selection point is below level 4.
Publishing old and new keys together does not count as hybrid support.
An unknown selection level under AC-06 is not the same population as unknown algorithm or parameter evidence under AC-03; use the role and agility fields, not the class, to determine the selection-point denominator [data/2-cbom.csv:role, agility_level, class].

## Evidence appendix

Repository citations refer to commit `ce60841c614732531770409d53d214b48e085335`; data citations name the owning file and exact rows or columns.
Technical Specification sections 2.1 and 5.1.1 through 5.1.2 establish feature, listener and component scope; sections 5.1.4 and 6.3.3 identify external systems; section 6.4.3 covers data protection; section 6.6 supplies the test baseline; section 8.5 governs paired rollback.

| Source | Use |
| --- | --- |
| [Business rules and security](2-business-rules-and-security.md), [target design](3-target-design.md) and [implementation plan](5-implementation-plan.md) | Rule rationale and baseline, proposed design and profile gates, and sample selection, sequencing and closing evidence. |
| [data/2-cbom.csv](data/2-cbom.csv), [data/2-coverage.csv](data/2-coverage.csv) and [data/2-findings.csv](data/2-findings.csv) | Canonical asset and scope evidence, search coverage and vulnerability evidence. |
| [data/2-business-rules.csv](data/2-business-rules.csv) and [data/2-dependency-crypto.csv](data/2-dependency-crypto.csv) | Current and future rule IDs, versioned supplier evidence and integration constraints. |
| [data/3-replacement-map.csv](data/3-replacement-map.csv) and [data/3-limit-checks.csv](data/3-limit-checks.csv) | Proposed treatment by family and per-consumer encoded-message comparisons. |
| [data/3-external-interfaces.csv](data/3-external-interfaces.csv), [data/3-gap-analysis.csv](data/3-gap-analysis.csv) and [data/3-change-footprint.csv](data/3-change-footprint.csv) | Exchange ownership and capability, proposed agility targets and change paths. |
| [data/4-traceability.csv](data/4-traceability.csv), [data/4-parity.csv](data/4-parity.csv), [data/4-tests.csv](data/4-tests.csv) and [data/5-backlog.csv](data/5-backlog.csv) | Complete requirement, parity and test registers and the proposed proof work item. |

| Standard or version | Status and acceptance relevance |
| --- | --- |
| [FIPS 203](https://csrc.nist.gov/pubs/fips/203/final), [FIPS 204](https://csrc.nist.gov/pubs/fips/204/final) and [FIPS 205](https://csrc.nist.gov/pubs/fips/205/final) | Final NIST standards for ML-KEM, ML-DSA and SLH-DSA; primitive encodings do not certify a module or prove protocol support. |
| [RFC 10024](https://www.rfc-editor.org/info/rfc10024), [RFC 9846](https://www.rfc-editor.org/info/rfc9846) and [IANA TLS parameters](https://www.iana.org/assignments/tls-parameters/tls-parameters.xhtml) | Published TLS 1.3 hybrid agreement profile and current base framing; X25519MLKEM768 is the registry's recommended hybrid group. |
| RFC 9113, [HTTP fields (§8.2)](https://www.rfc-editor.org/rfc/rfc9113.html#name-http-fields), [request pseudo-header fields (§8.3.1)](https://www.rfc-editor.org/rfc/rfc9113.html#name-request-pseudo-header-field) and [field-list size (§6.5.2)](https://www.rfc-editor.org/rfc/rfc9113.html#SETTINGS_MAX_HEADER_LIST_SIZE) | Published IETF Standards Track RFC for HTTP/2; include `:path` and per-field overhead when measuring the uncompressed header list. |
| [RFC 9964](https://www.rfc-editor.org/info/rfc9964), [IANA JOSE](https://www.iana.org/assignments/jose/jose.xhtml) and [IANA COSE](https://www.iana.org/assignments/cose/cose.xhtml) | Published ML-DSA signatures for JOSE and COSE; a registered COSE algorithm is not evidence of deployed authenticator support, and the JOSE registry has no ML-KEM key-management entry. |
| [RFC 9881](https://www.rfc-editor.org/info/rfc9881), [RFC 9909](https://www.rfc-editor.org/info/rfc9909) and [RFC 9935](https://www.rfc-editor.org/info/rfc9935) | Published X.509 profiles for ML-DSA, SLH-DSA and ML-KEM identifiers; verify TLS authentication separately. |
| [IETF ML-DSA TLS authentication](https://datatracker.ietf.org/doc/draft-ietf-tls-mldsa/) and [XML Security URIs](https://datatracker.ietf.org/doc/draft-eastlake-rfc9231bis-xmlsec-uris/) | Neither is yet a published standard; identifiable XML algorithms alone do not establish a compatible SAML profile. |
| [RFC 6960 §4.2.1](https://www.rfc-editor.org/rfc/rfc6960.html#section-4.2.1) and [RFC 9919 §§3.1.1](https://www.rfc-editor.org/rfc/rfc9919.html#section-3.1.1) and [3.2.2](https://www.rfc-editor.org/rfc/rfc9919.html#section-3.2.2) | Published IETF Standards Track RFCs; FR-51 and T-44 distinguish CertID hashing from ResponderID and responder authorization. |
| [OASIS SAML 2.0 Bindings §§3.6.4 and 3.6.4.2](https://docs.oasis-open.org/security/saml/v2.0/saml-bindings-2.0-os.pdf#page=28) | Published OASIS Standard; FR-22, T-37 and T-44 distinguish the SourceID derivation recommendation from the format and uniqueness requirements. |
| [The Ed25519 2018 Signature Suite](https://w3c-ccg.github.io/lds-ed25519-2018/) | W3C Digital Verification Community Group specification, not a W3C Recommendation; FR-44 and T-22 require original-suite verification and a separate suite for a different digest. |
| [OpenID CAEP Interoperability Profile 1.0, July 21, 2026, §2.6](https://openid.net/specs/openid-caep-interoperability-profile-1_0.html#section-2.6) | Not yet a published standard; this text requires RS256 with RSA keys of at least 2048 bits. |
| [OpenID CAEP Interoperability Profile 1.0, December 15, 2026, §2.6](https://openid.github.io/sharedsignals/openid-caep-interoperability-profile-1_0.html#section-2.6) and [revision history](https://openid.github.io/sharedsignals/openid-caep-interoperability-profile-1_0.html#appendix-C) | Not yet a published standard; §2.6 covers OAuth support and this text removes the event-signature requirement. |

Neither CAEP text establishes receiver adoption; keep FR-35 gated on a receiver-adopted profile that permits ML-DSA and verification evidence for both delivery modes.
Keycloak accepts only RS256 as a receiver's stream override [ssf/transmitter/src/main/java/org/keycloak/ssf/transmitter/stream/StreamService.java:L1245-L1255] [ssf/transmitter/src/main/java/org/keycloak/ssf/transmitter/event/SsfSignatureAlgorithms.java:L26-L38].
Without a nonblank override, the resolver uses the separate transmitter SPI signing setting, which defaults to RS256 and is not checked by the stream allowlist [ssf/transmitter/src/main/java/org/keycloak/ssf/transmitter/SsfTransmitterConfig.java:L112, L257-L268] [ssf/transmitter/src/main/java/org/keycloak/ssf/transmitter/event/SsfSignatureAlgorithms.java:L48-L64].
Only when neither input is nonblank does the resolver fall back to built-in RS256 [ssf/transmitter/src/main/java/org/keycloak/ssf/transmitter/event/SsfSignatureAlgorithms.java:L38, L48-L64].
Encoding fails if the selected signer is unavailable [ssf/transmitter/src/main/java/org/keycloak/ssf/transmitter/event/SecurityEventTokenEncoder.java:L53-L60].
BR-C-015 and PM-55 record these separate decisions [data/2-business-rules.csv:BR-C-015] [data/4-parity.csv:PM-55].

| Library or runtime | Evidence and acceptance relevance |
| --- | --- |
| [`com.webauthn4j:webauthn4j-core` 0.32.0.RELEASE](https://github.com/webauthn4j/webauthn4j/releases/tag/0.32.0.RELEASE) and [WebAuthn Level 2](https://www.w3.org/TR/webauthn-2/#dictdef-publickeycredentialparameters) | The W3C Recommendation defines the credential algorithm parameter; the pinned library adds ML-DSA but does not establish browser, authenticator or provider support [services/pom.xml:L268] [data/2-dependency-crypto.csv:DEP-046]. |
| [`io.vertx:vertx-core` 4.5.36](https://raw.githubusercontent.com/eclipse-vertx/vert.x/4.5.36/src/main/asciidoc/net.adoc) and OpenJDK 25.0.5 | The versioned networking documentation distinguishes relaxed, client-negotiated and strict policies on the selected engine; Keycloak resolves group policy separately, and the product guide gives this runtime as an example, not proof about a deployment [quarkus/runtime/src/main/java/org/keycloak/quarkus/runtime/tls/HybridKeyExchange.java:L85-L107] [docs/guides/server/post-quantum-cryptography.adoc:L94-L99] [data/2-dependency-crypto.csv:DEP-240]. |
| [`org.bouncycastle:bcprov-jdk18on` 1.86](https://www.bouncycastle.org/resources/new-release-bouncy-castle-java-1-86/), `org.bouncycastle:bcpkix-jdk18on` 1.86 and `org.bouncycastle:bcutil-jdk18on` 1.86 | The default provider artifact supplies PQC primitives; the companions supply PKIX and message structures respectively, without establishing the same algorithm support [crypto/default/pom.xml:L58-L64] [data/2-dependency-crypto.csv:DEP-420, DEP-434, DEP-452]. |
| [Bouncy Castle FIPS](https://www.bouncycastle.org/download/bouncy-castle-java-fips/): `org.bouncycastle:bc-fips` 2.1.3, `org.bouncycastle:bctls-fips` 2.1.25, `org.bouncycastle:bcpkix-fips` 2.1.13 and `org.bouncycastle:bcutil-fips` 2.1.8 | The deployer supplies these separate FIPS artifacts; verify the exact approved combination rather than inferring support from the default provider [quarkus/runtime/pom.xml:L210-L218] [docs/guides/server/fips.adoc:L40-L46] [data/2-dependency-crypto.csv:DEP-404, DEP-409, DEP-438, DEP-443]. |
| [`org.apache.santuario:xmlsec` 3.0.6](https://github.com/apache/santuario-xml-security-java/releases/tag/xmlsec-3.0.6) | The pinned library is part of the SAML implementation; its built-in method and provider boundaries are detailed below [saml-core/pom.xml:L64] [data/2-dependency-crypto.csv:DEP-389, DEP-391]. |
| [`org.postgresql:postgresql` 42.7.14](https://raw.githubusercontent.com/pgjdbc/pgjdbc/REL42.7.14/pgjdbc/src/main/java/org/postgresql/jdbc/SslMode.java) | The pinned driver defaults `sslmode` to `prefer` when neither `sslmode` nor `ssl` selects another mode; verify the effective deployment settings and negotiated connection rather than inferring them from Keycloak's database TLS mode [data/2-dependency-crypto.csv:DEP-534] [quarkus/runtime/src/main/java/org/keycloak/quarkus/runtime/configuration/mappers/DatabasePropertyMappers.java:L703-L723]. |

Santuario 3.0.6 has no built-in post-quantum signature or KEM method in its tagged [signature registrations](https://github.com/apache/santuario-xml-security-java/blob/xmlsec-3.0.6/src/main/java/org/apache/xml/security/algorithms/SignatureAlgorithm.java#L416-L533), [JCE mappings](https://github.com/apache/santuario-xml-security-java/blob/xmlsec-3.0.6/src/main/java/org/apache/xml/security/algorithms/JCEMapper.java#L60-L356) or [XML cipher methods](https://github.com/apache/santuario-xml-security-java/blob/xmlsec-3.0.6/src/main/java/org/apache/xml/security/encryption/XMLCipher.java#L295-L320).
Keycloak SAML requests `ApacheXMLDSig` for the DOM signature factory and falls back to the platform-selected DOM provider if the named provider is absent [saml-core/src/main/java/org/keycloak/saml/processing/core/util/XMLSignatureUtil.java:L165-L177].
The [merged but unreleased ML-DSA signature change](https://github.com/apache/santuario-xml-security-java/pull/651) does not close the separate XML profile and partner verification gates [data/2-dependency-crypto.csv:DEP-391].
