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

The [CBOM](data/2-cbom.csv) measures 2,991 assets, including 1,022 PROD assets; the table excludes coverage rows and is a baseline, not a closing inventory [data/2-cbom.csv:row_type, scope_tag, class].

| Class | PROD | TEST | VENDORED | TOOLING | Total |
| --- | ---: | ---: | ---: | ---: | ---: |
| CLASSICAL-WEAK | 14 | 55 | 0 | 2 | 71 |
| Q-VULN-KX | 106 | 162 | 0 | 0 | 268 |
| Q-VULN-SIG | 242 | 997 | 1 | 1 | 1,241 |
| Q-RESIZE | 63 | 116 | 0 | 1 | 180 |
| PQC-PRESENT | 19 | 39 | 0 | 0 | 58 |
| Q-SAFE | 131 | 184 | 0 | 4 | 319 |
| UNKNOWN | 447 | 318 | 84 | 5 | 854 |
| Total | 1,022 | 1,871 | 85 | 13 | 2,991 |

The [requirements catalog](data/4-traceability.csv) defines 61 proposed requirements, covering all 59 families with a replace, resize or hybrid treatment and all 25 future-state rules [data/4-traceability.csv:family_ids, rule_ids] [data/3-replacement-map.csv:mode] [data/2-business-rules.csv:state].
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

Quarkus selects the Java cryptographic provider class by FIPS mode and installs it at startup; startup fails if the class cannot be loaded or instantiated [quarkus/deployment/src/main/java/org/keycloak/quarkus/deployment/KeycloakProcessor.java:L1055-L1065] [quarkus/runtime/src/main/java/org/keycloak/quarkus/runtime/KeycloakRecorder.java:L325-L337].
Only when no provider is set does `CryptoIntegration` use Java `ServiceLoader` to select the highest-priority provider; auto-detection fails if none loads [common/src/main/java/org/keycloak/common/crypto/CryptoIntegration.java:L29-L37, L59-L75].
Selecting or enabling an SPI provider for an optimized server requires rebuilding [docs/guides/server/configuration-provider.adoc:L56-L120]; at request time, the session instead looks up an already registered provider by algorithm ID, as in token signing [services/src/main/java/org/keycloak/jose/jws/DefaultTokenManager.java:L78-L87].
The session factory registers providers, discovery reads the registry, and the token signer resolves the client setting before the realm setting and fallback [services/src/main/java/org/keycloak/services/DefaultKeycloakSessionFactory.java:L462-L486] [services/src/main/java/org/keycloak/protocol/oidc/OIDCWellKnownProvider.java:L271-L295] [services/src/main/java/org/keycloak/jose/jws/DefaultTokenManager.java:L205-L243].
FR-01 and FR-02 require separate proof of provider capability at build and startup, and of authorized algorithm choice at request time; listing an algorithm in discovery must not authorize it for a client.

TLS is selected before the realm or client policy is known: the JVM reads its named groups once, and an explicit `jdk.tls.namedGroups` replaces the feature's preferred list [quarkus/runtime/src/main/java/org/keycloak/quarkus/runtime/tls/HybridKeyExchange.java:L85-L107].
The enabled feature prefers hybrid groups but retains classical groups and does not disable TLS 1.2; outgoing Java clients do not inherit the HTTPS listener's protocol settings [docs/guides/server/post-quantum-cryptography.adoc:L38-L99].
For FR-07 to FR-09, require TLS 1.3 and hybrid-only effective groups on each strict route, confirm the selected group, and permit a named classical peer only on its approved compatible route.
Verify main and management listener protocols independently from `jdk.tls.client.protocols`; before independent group controls exist, separate strict and compatible connections by process or proxy.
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
The traced PROD asset **CB-CON-0073** sets an implicit ES256 fallback when the registration page receives no algorithms [themes/src/main/resources/theme/base/login/resources/js/webauthnRegister.js:L78-L96] [data/2-cbom.csv:CB-CON-0073].
The trace runs from CB-CON-0073 through FAM-13, DE-10 and FR-16 to WI-110 under BR-F-16 [data/3-replacement-map.csv:FAM-13] [3-target-design.md:High-level design] [data/4-traceability.csv:FR-16] [data/5-backlog.csv:WI-110] [data/2-business-rules.csv:BR-F-16].
On EXT-02 and EXT-22, the proposed strict path offers policy-approved ML-DSA-65 or clearly refuses unsupported enrollment; it never supplies an implicit ES256 fallback [data/3-external-interfaces.csv:EXT-02, EXT-22].
With the same eligible browser and authenticator, record the offered algorithm, registration of the ML-DSA-65 credential and verification of its subsequent sign-in assertion; T-23 covers the successful flow and authorized classical control, and T-24 covers rejection of disallowed enrollment or an invalid assertion [data/4-tests.csv:T-23, T-24] [data/4-parity.csv:PM-29, PM-31 through PM-34].
T-38 must verify the complete registration and sign-in forms; a modeled fit establishes neither browser or authenticator support nor provider approval under T-27 [data/3-limit-checks.csv:LC-055 through LC-058] [data/4-tests.csv:T-27, T-38].
The trace specifies evidence to collect; it does not establish a completed proof or pass.

## Functional parity matrix

The [full parity matrix](data/4-parity.csv) is the AC-09 population: 57 measured rows, of which 32 are preserved and 25 are intended differences, all linked to FR-27 and T-47 [data/4-parity.csv:verdict, requirement_ids, test_ids].
Compare authorized outcomes before and after each change, including refusal of unauthorized use, and record the row-specific difference only where the matrix declares one.

| Parity rows | Existing behavior and proposed outcome | Joined FR and T examples |
| --- | --- | --- |
| PM-01 to PM-04 | Preserve authorized password, OTP and signed client authentication; rehash an eligible legacy password only after successful verification [services/src/main/java/org/keycloak/credential/PasswordCredentialProvider.java:L218-L252] [services/src/main/java/org/keycloak/credential/OTPCredentialProvider.java:L102-L129] [services/src/main/java/org/keycloak/authentication/authenticators/client/JWTClientAuthenticator.java:L87-L131]. | FR-14 / T-29; FR-15 / T-30; FR-32 / T-14, T-15 |
| PM-05 to PM-12 | Preserve authorized signing, discovery and decryption semantics, including conditional encryption when both algorithms resolve and eligible passive keys for decryption; change signing defaults, JWE parameters and internal HMAC selection by policy [services/src/main/java/org/keycloak/jose/jws/DefaultTokenManager.java:L131-L179, L205-L297] [data/4-parity.csv:PM-05 through PM-12]. | FR-02 / T-02; FR-04 / T-17; FR-11 / T-25, T-26; FR-21 / T-43 |
| PM-13 to PM-16 | Preserve required SAML signature validation and assertion encryption/decryption; fail closed when required protection cannot be supplied [services/src/main/java/org/keycloak/protocol/saml/SamlService.java:L349-L359] [services/src/main/java/org/keycloak/protocol/saml/SamlProtocol.java:L596-L621] [services/src/main/java/org/keycloak/broker/saml/SAMLEndpoint.java:L585-L608]. | FR-17 / T-19; FR-34 / T-20 |
| PM-17 to PM-19 | Preserve Admin REST authentication and Admin Console routing on the main listener, separate from management health and metrics [services/src/main/java/org/keycloak/services/resources/admin/AdminRoot.java:L68-L75, L168-L235] [docs/guides/server/management-interface.adoc:L10-L20, L37-L51]. | FR-08 / T-04, T-47 |
| PM-20 to PM-22 | Preserve filtering and provider names in the realm key list and preserve server-defined create and edit forms [js/apps/admin-ui/src/realm-settings/keys/KeysListTab.tsx:L93-L111] [js/apps/admin-ui/src/realm-settings/keys/key-providers/KeyProviderForm.tsx:L38-L87, L112-L117]. | FR-01 / T-01; FR-11 / T-25, T-39 |
| PM-23 to PM-25 | Preserve the client signing, key-management and content selectors, and distinguish asymmetric client JWT from client-secret MAC [js/apps/admin-ui/src/clients/advanced/FineGrainOpenIdConnect.tsx:L26-L62, L91-L123, L152-L186] [js/apps/admin-ui/src/clients/credentials/SignedJWT.tsx:L15-L45]. | FR-02 / T-02; FR-05 / T-18; FR-32 / T-15 |
| PM-26 to PM-28 | Retain SAML client and broker sign and encryption controls, but change the options to match approved profiles and retire weak choices [js/apps/admin-ui/src/clients/add/SamlSignature.tsx:L10-L17, L67-L87] [js/apps/admin-ui/src/identity-providers/add/DescriptorSettings.tsx:L210-L235, L263-L280]. | FR-06 / T-03; FR-17 / T-19; FR-34 / T-20 |
| PM-29 and PM-30 | Retain WebAuthn and OTP policy controls; change the proposed WebAuthn offer and new OTP default without silently changing existing credential parameters [js/apps/admin-ui/src/authentication/policies/WebauthnPolicy.tsx:L119-L136, L170-L176] [js/apps/admin-ui/src/authentication/policies/OtpPolicy.tsx:L32-L34, L50-L56, L137-L146]. | FR-16 / T-23, T-24; FR-15 / T-30 |
| PM-31 to PM-34 | Keep the Account Console handoff and interactive and conditional sign-in; change the registration offer as specified for the proof slice [js/apps/account-ui/src/account-security/SigningIn.tsx:L314-L326] [themes/src/main/resources/theme/base/login/webauthn-register.ftl:L25-L46] [themes/src/main/resources/theme/base/login/webauthn-authenticate.ftl:L119-L137] [themes/src/main/resources/theme/base/login/passkeys.ftl:L19-L41]. | FR-16 / T-23, T-24, T-38 |
| PM-35 to PM-40 | Expect larger encoded keys, tokens, OAuth client assertions, SAML assertions, certificate chains and hybrid handshakes; verify complete artifacts against the consumer checks below [data/4-parity.csv:PM-35 through PM-40] [data/3-limit-checks.csv:consumer, limit]. | FR-20 / T-33, T-34, T-35, T-37, T-39 |
| PM-42 to PM-46 | Preserve direct JWE restart cookies and CIBA redemption, response and ping contracts; treat the larger signed CIBA initiation request as a separate intended difference [data/4-parity.csv:PM-42 through PM-46]. | FR-59 / T-35, T-49; FR-60 / T-36 |

## Requirements traceability matrix

Use the [full traceability matrix](data/4-traceability.csv) for FR-to-family or rule, design element, test and acceptance joins, and the [test catalog](data/4-tests.csv) for the exact reciprocal FR and interface joins.
The following decision paths show representative joins; the full CSV controls the remaining links.

| Requirement | Family or rule and design | Verification and sign-off |
| --- | --- | --- |
| FR-02: Settings-only selection | BR-F-02; DE-02, DE-03 | T-02 verifies the requested change and T-03 denies the disallowed choice; AC-06 to AC-09. |
| FR-07, FR-08 and FR-09: Separate strict and compatibility paths | FAM-01; DE-04 | T-04 to T-08 verify actual hop behavior; AC-04 and AC-09. |
| FR-16: WebAuthn | FAM-13 and BR-F-16; DE-10 | T-23 and T-24 at registration and assertion verification, T-38 for complete-message fit; AC-04, AC-05 and AC-09. |
| FR-19: Recovery | BR-F-19; DE-08, DE-09, DE-11, DE-14 | T-32 verifies compatible recovery per changed design element; AC-10. |
| FR-24: Unknown production assets | BR-F-24; DE-01, DE-11, DE-13, DE-14 | T-48 reconciles evidence and the approved exception register, T-31 checks custody and T-28 tests exception expiry; AC-03 and AC-06. |
| FR-31: Client assertions | FAM-05 and BR-F-20; DE-03, DE-07 | T-35 distinguishes ordinary and UMA parameter checks; AC-05. |
| FR-52: SD-JWT | FAM-211 and BR-F-20; DE-10 and DE-13 | T-40 covers issuance and both presentation modes, LC-095 through LC-099; AC-05. |
| FR-53: mdoc | FAM-221 and BR-F-20; DE-10 and DE-13 | T-41 covers issuance and gated presentation, LC-100 through LC-103; AC-05. |
| FR-56: DPoP | FAM-247 and BR-F-25; DE-07 and DE-11 | T-42 covers independent headers including LC-107; T-51 and T-52 cover replay and binding; AC-05 and AC-09. |
| FR-60: Direct JWE consumers | FAM-07, FAM-28 and BR-F-20; DE-08, DE-11, DE-13 | T-36 covers cookies and three CIBA carriers beyond initiation; AC-05 and AC-09. |
| FR-61: Realm token and client-assertion carriers | FAM-04, FAM-05 and BR-F-20; DE-03, DE-07 | T-34 and T-35 verify separate header, query, form and grant bounds; AC-05. |

### Verification boundaries and controls

The 55 planned tests comprise eight unit, 38 interoperability, two performance and seven negative tests [data/4-tests.csv:type].
Unit checks cover selection, registry availability, key and credential behavior and inventory reconciliation; interoperability evidence records the actual profile, verified operation and outcome at each counted exchange, and is rolled up only after its applicable exchanges pass [data/4-tests.csv:T-01, T-02, T-43, T-48, T-55].
For T-09, compare the complete hybrid handshake with a classical TLS handshake in the same run using the same hop, version, chain, load and runtime; report latency and CPU ratios and keep resumption separate.
For T-16, compare signing and verification separately with matching classical controls in the same run using equivalent claims, workload and provider mode; these ratios are separate from encoded fit or interoperability evidence [data/4-tests.csv:T-09, T-16].

| Negative test | Refusal boundary | Passing control where permitted |
| --- | --- | --- |
| T-03 | Startup capability gate for an unavailable required profile, or request-time policy, parameter validator and registry for a disallowed realm or client choice. | T-02, T-18 or T-19 with the permitted setting and registered operation. |
| T-05 | Terminating listener or initiating TLS client rejects the classical-only peer before HTTP on the strict hop; startup rejects an enabled feature with no available hybrid group. | T-04 and T-07 for supported hybrid; T-06 for the same approved classical peer on a separate route; T-08 proves the enforcing proxy hop. |
| T-11 | Applicable trust manager, certificate validator, cluster peer trust, revocation verifier or trusted proxy certificate lookup rejects invalid evidence. | T-10 and T-12 with a valid identity and chain. |
| T-15 | Client, realm, partner, credential, event or DPoP verifier rejects unauthorized or invalid signatures, separately from parser fit. | T-13, T-14, T-21, T-22 or T-52 for a permitted verified exchange. |
| T-24 | WebAuthn registration policy or assertion verifier refuses retired or unapproved algorithms and invalid assertions. | T-23 with supported ML-DSA and a separately approved existing classical credential. |
| T-27 | Check startup for hybrid TLS, feature activation for OAuth ML-DSA and approved provider operations for WebAuthn independently. | Supported FIPS password and keystore operations in each applicable mode, with the exact provider recorded. |
| T-28 | Exception register plus affected enforcement point denies unapproved, unscoped or expired cases. | T-06 with active scoped approval, or a retained fixture with effective approval on its permitted path. |

The Java 27 hybrid CI job pins a single named group in a dedicated fork whose suite currently selects only LDAP [.github/workflows/ci.yml:L353-L357] [tests/base/src/test/java/org/keycloak/tests/suites/HybridKeyExchangeTestSuite.java:L3-L18].
The FIPS unit and integration container scripts run Java 25; the integration workflow selects strict and non-strict modes and their corresponding suites [.github/workflows/ci.yml:L951-L997] [.github/scripts/run-fips-ut.sh:L3-L16, L21-L29] [.github/scripts/run-fips-it.sh:L4-L17, L25-L30, L60-L61] [tests/base/src/test/java/org/keycloak/tests/suites/FipsStrictTestSuite.java:L31-L77] [tests/base/src/test/java/org/keycloak/tests/suites/FipsNonStrictTestSuite.java:L31-L75].
Extend those tests with the profile and route cases above; the Java 21 compile baseline, a configured CI suite or an available vendor implementation does not prove production capability [pom.xml:L33-L41].

### Complete-message checks

The [limit-check register](data/3-limit-checks.csv) has 142 rows: 59 fits, 81 unknown and two does not fit in the design comparison [data/3-limit-checks.csv:fit].
Close each row with the complete encoded artifact, effective configured bound and passing result at its actual consumer; examples, raw cryptographic sizes and an adjacent consumer's result do not qualify.

| Check group | Proposed closing exercise |
| --- | --- |
| LC-029 and LC-030: `client_assertion` | Record authentication and grant handling separately in T-35: with warning mode, client credentials has already authenticated before the oversized field is removed from the grant form; UMA checks first but its delegated authenticator reads the original decoded request [services/src/main/java/org/keycloak/protocol/oidc/endpoints/TokenEndpoint.java:L145-L165, L261-L285] [services/src/main/java/org/keycloak/protocol/oidc/grants/PermissionGrantType.java:L111-L115] [services/src/main/java/org/keycloak/authentication/authenticators/client/ClientAssertionState.java:L62-L66]. |
| LC-029 to LC-031: effective client-assertion limits | Fail-fast must reject an oversized ordinary or UMA client assertion at the parameter check; test both against the stock 4,000-character bound and the configured bound, independently of the HTTP form and proxy limits [services/src/main/java/org/keycloak/protocol/oidc/OIDCProviderConfig.java:L27-L30, L73-L96] [services/src/main/java/org/keycloak/protocol/oidc/endpoints/TokenEndpoint.java:L261-L285]. |
| LC-202 to LC-204: listed grant parameters | Verify `subject_token`, `actor_token` and the JWT grant `assertion` separately against the stock 20,000-character bound, the effective setting and the HTTP form limit [services/src/main/java/org/keycloak/protocol/oidc/OIDCProviderConfig.java:L44-L49, L84-L96] [services/src/main/java/org/keycloak/protocol/oidc/endpoints/TokenEndpoint.java:L261-L285] [quarkus/runtime/src/main/resources/application.properties:L68-L69]. |
| LC-190 to LC-195 and LC-200 to LC-204: signed realm tokens and assertions | Check each decoded POST attribute and whole encoded proxy body, including form fields accompanying an assertion; measure the entire HTTP/1.1 request line and HTTP/2 uncompressed header list including `:path` and field overhead separately [quarkus/runtime/src/main/resources/application.properties:L68-L86] [RFC 9113](https://www.rfc-editor.org/rfc/rfc9113.html#name-http-fields). |
| PM-47: broker retrieval | Check the Authorization header on the broker V1 GET path; on the broker V2 POST path, count a DPoP header separately from the form token and any client assertion used for confidential-client authentication [services/src/main/java/org/keycloak/services/resources/IdentityBrokerService.java:L304-L357, L439-L452]. |
| LC-032 to LC-034 and LC-170 to LC-189: direct JWE and CIBA | Close direct symmetric JWE using complete consumer evidence, not the asymmetric KEM gate; measure restart cookie storage and return at the browser and request headers, the separate signed CIBA initiation form, `auth_req_id` redemption at the grant, the initiation JSON response at the client, and the ping JSON at its receiver [data/4-tests.csv:T-34 through T-36] [data/4-parity.csv:PM-42 through PM-46]. |
| PM-42 and PM-44 to PM-46: independent carriers | Apply the token endpoint parameter bound only to the applicable grant parameter; do not reuse it for cookies, response JSON or notification JSON [services/src/main/java/org/keycloak/protocol/RestartLoginCookie.java:L126-L142, L179-L215] [services/src/main/java/org/keycloak/protocol/oidc/grants/ciba/CibaGrantType.java:L138-L157] [services/src/main/java/org/keycloak/protocol/oidc/grants/ciba/endpoints/BackchannelAuthenticationEndpoint.java:L100-L134] [services/src/main/java/org/keycloak/protocol/oidc/grants/ciba/endpoints/BackchannelAuthenticationCallbackEndpoint.java:L219-L238]. |
| LC-073: already-offered hybrid groups | Verify the complete negotiated handshake on the actual main-listener hop, including real key shares, extensions and certificate chain where applicable; provider availability, proxy behavior and peer limits all need separate evidence [data/3-limit-checks.csv:LC-073] [data/4-tests.csv:T-33]. |
| LC-095 to LC-107: wallet and DPoP limits | Prove SD-JWT and mdoc fit with the actual wallet and verifier, and count DPoP with the complete header set at each ingress and backend; LC-107 belongs to the separately deployed protected API, not to Keycloak or the proxy [docs/guides/securing-apps/dpop.adoc:L128-L141, L167-L199] [data/4-tests.csv:T-40 through T-42]. |

## Acceptance criteria you sign off on

Sign off on the final evidence by criterion, not on the baseline class totals, proposed treatments or an exception presented as success.
For any asset exception, retain the asset IDs, peer if relevant, approver, reason, compensating control and its limit, expiry and review trigger; record residual exposure separately from migrated assets.

| ID | Population | Threshold | Closing evidence |
| --- | --- | --- | --- |
| AC-01 | Final PROD `Q-VULN-KX` and `Q-VULN-SIG` assets. | Zero without an approved, active recorded exception. | Closing CBOM, migrated dispositions and exception register reconciled by T-48. |
| AC-02 | Final TEST, TOOLING and VENDORED `Q-VULN-KX` and `Q-VULN-SIG` assets. | Zero without an approved, active recorded exception. | Closing CBOM plus migrated fixture, vendor and release evidence or approved exception IDs, reconciled by T-48. |
| AC-03 | Final PROD `CLASSICAL-WEAK` and `UNKNOWN` assets. | Zero without an approved, active recorded exception; every PROD `UNKNOWN` has resolution work, including kept families. | Evidence of retirement or resolved operation and parameters; closed work-item or exception record per asset, reconciled by T-48. |
| AC-04 | Every distinct counted counterparty key in the interface register: 42 keys across 91 counted exchanges in the baseline [data/3-external-interfaces.csv:counted, counterparty_key]. | At least one recorded pass per key covering every applicable registered exchange; zero missing passes. | T-55 ledger keyed by exchange and counterparty, with direction, capability and actual outcome per applicable test; excepted exchanges are not passed. |
| AC-05 | Every row in `data/3-limit-checks.csv`. | Every check fits; zero failed and zero unknown. | T-33 through T-42 records keyed by check ID with exact complete encoding, configured per-consumer limits and end-to-end results. |
| AC-06 | Every targeted component in `data/3-gap-analysis.csv` and all PROD selection points. | Reached score meets or exceeds each target; zero unexcepted PROD points with unknown selection level. | T-48 score reconciliation against final CBOM plus setting, hybrid negotiation and rotation records; report exceptions separately. |
| AC-07 | Every PROD selection point, including single-choice algorithms. | Zero at agility level 1 without an approved, active recorded exception. | Final selection-point inventory independently checked by T-48, with resolved setting or exception evidence. |
| AC-08 | Every component and family pair where policy permits more than one algorithm. | At least one passed settings-only change test per pair; zero pairs without a pass. | Record authorized setting change and resulting operation before and after on the same built artifact; use T-02 and relevant operation tests. |
| AC-09 | All rows in `data/4-parity.csv`. | Zero unlisted differences; verify every preserved behavior and each declared intended difference. | T-47 and the row's joined test results keyed by PM ID, with matched input and outcome evidence. |
| AC-10 | Every DE that changes a wire format or stored key. | At least one passed rollback test per affected DE; zero affected DEs without a pass. | T-32 rehearsal keyed by DE, with authorized peer or retained-key recovery verified and paired installation and database restore after schema change [docs/documentation/upgrading/topics/prep_migration.adoc:L8-L19]. |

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
| [RFC 10024](https://www.rfc-editor.org/info/rfc10024) and [IANA TLS parameters](https://www.iana.org/assignments/tls-parameters/tls-parameters.xhtml) | Published TLS 1.3 hybrid agreement profile; X25519MLKEM768 is the registry's recommended hybrid group. |
| [RFC 9964](https://www.rfc-editor.org/info/rfc9964), [IANA JOSE](https://www.iana.org/assignments/jose/jose.xhtml) and [IANA COSE](https://www.iana.org/assignments/cose/cose.xhtml) | Published ML-DSA signatures for JOSE and COSE; a registered COSE algorithm is not evidence of deployed authenticator support, and the JOSE registry has no ML-KEM key-management entry. |
| [RFC 9881](https://www.rfc-editor.org/info/rfc9881), [RFC 9909](https://www.rfc-editor.org/info/rfc9909) and [RFC 9935](https://www.rfc-editor.org/info/rfc9935) | Published X.509 profiles for ML-DSA, SLH-DSA and ML-KEM identifiers; verify TLS authentication separately. |
| [IETF ML-DSA TLS authentication](https://datatracker.ietf.org/doc/draft-ietf-tls-mldsa/) and [XML Security URIs](https://datatracker.ietf.org/doc/draft-eastlake-rfc9231bis-xmlsec-uris/) | Neither is yet a published standard; identifiable XML algorithms alone do not establish a compatible SAML profile. |
| [OpenID CAEP Interoperability Profile 1.0](https://openid.net/specs/openid-caep-interoperability-profile-1_0.html), section 2.6 | Not yet a published standard; the profile requires RS256 with RSA keys of at least 2048 bits. Keycloak accepts only RS256 as a receiver override [ssf/transmitter/src/main/java/org/keycloak/ssf/transmitter/stream/StreamService.java:L1245-L1255] [ssf/transmitter/src/main/java/org/keycloak/ssf/transmitter/event/SsfSignatureAlgorithms.java:L31-L38]; without an override, it uses the separately configured transmitter default without that allowlist check and falls back to RS256 if no default is configured [ssf/transmitter/src/main/java/org/keycloak/ssf/transmitter/SsfTransmitterConfig.java:L257-L268] [ssf/transmitter/src/main/java/org/keycloak/ssf/transmitter/event/SsfSignatureAlgorithms.java:L48-L64]. |
| [WebAuthn Level 2](https://www.w3.org/TR/webauthn-2/#dictdef-publickeycredentialparameters) and [WebAuthn4J 0.32.0.RELEASE](https://github.com/webauthn4j/webauthn4j/releases/tag/0.32.0.RELEASE) | The W3C Recommendation defines the credential algorithm parameter; the pinned library adds ML-DSA but does not approve a browser, authenticator or provider [services/pom.xml:L268] [data/2-dependency-crypto.csv:DEP-046]. |
| [Vert.x 4.5.36](https://raw.githubusercontent.com/eclipse-vertx/vert.x/4.5.36/src/main/asciidoc/net.adoc) and OpenJDK 25.0.5 | The versioned networking documentation requires a capable TLS engine; the product guide gives this runtime as an example, not proof about a deployment [quarkus/runtime/src/main/java/org/keycloak/quarkus/runtime/tls/HybridKeyExchange.java:L85-L107] [docs/guides/server/post-quantum-cryptography.adoc:L94-L99] [data/2-dependency-crypto.csv:DEP-240]. |
| [Bouncy Castle Java 1.86](https://www.bouncycastle.org/resources/new-release-bouncy-castle-java-1-86/) and [Bouncy Castle FIPS](https://www.bouncycastle.org/download/bouncy-castle-java-fips/) | The default library supplies PQC primitives; the distinct deployment-supplied FIPS versions must be checked as an approved combination, including `bc-fips` 2.1.3, `bctls-fips` 2.1.25, `bcpkix-fips` 2.1.13 and `bcutil-fips` 2.1.8 [crypto/default/pom.xml:L58-L64] [crypto/fips1402/pom.xml:L69-L79] [docs/guides/server/fips.adoc:L40-L46] [data/2-dependency-crypto.csv:DEP-404, DEP-409, DEP-438, DEP-443]. |
| [Santuario XML Security 3.0.6](https://github.com/apache/santuario-xml-security-java/releases/tag/xmlsec-3.0.6) | The pinned release does not document the proposed ML-DSA or ML-KEM operations; later library work cannot close the XML and partner gates [saml-core/pom.xml:L64] [data/2-dependency-crypto.csv:DEP-389, DEP-391]. |
