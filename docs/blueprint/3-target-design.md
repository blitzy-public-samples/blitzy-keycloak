---
title: "Keycloak post-quantum migration: Target design"
lang: en-US
---

## Executive summary

Require hybrid key exchange on approved transport hops and move application signatures, certificates and key management independently as their protocol and peer gates clear.
Keep exception authority explicit: a compatibility route, a published public key or an advertised algorithm does not establish quantum-resistant operation.
The proposed design lets operators change registered application algorithms by policy without rebuilding, while keeping provider installation and pre-realm TLS under separate controls.
**Evidence limits.** The pinned source establishes shipped behavior and configuration choices, while deployment settings, actual handshakes, peer capabilities and end-to-end message capacity remain unknown [data/2-cbom.csv:value_status] [data/3-external-interfaces.csv:evidenced_support] [data/3-limit-checks.csv:fit].

## Target-state architecture

![Provider installation, runtime policy and transport enforcement](charts/3-target-architecture.svg)

| Key | Boundary and pinned evidence |
| --------- | ------------------------------------------------------------------------------------------- |
| E1 | Configuring a single or default SPI provider, enabling it or installing it in an optimized server requires a rebuild, which fixes provider selection at agility level 3 [docs/guides/server/configuration-provider.adoc:L56-L122]. |
| E2 | Quarkus selects the Java cryptographic provider class by FIPS mode and installs it at startup; startup fails if the class cannot be loaded or instantiated [quarkus/deployment/src/main/java/org/keycloak/quarkus/deployment/KeycloakProcessor.java:L1055-L1065] [quarkus/runtime/src/main/java/org/keycloak/quarkus/runtime/KeycloakRecorder.java:L325-L337]. Only when no provider is set does `CryptoIntegration` use Java `ServiceLoader` to select the highest-priority provider; auto-detection fails if none loads [common/src/main/java/org/keycloak/common/crypto/CryptoIntegration.java:L29-L37, L59-L75]. |
| E3 | The session factory maintains a separate map of SPI factories by provider type and ID and exposes their lookup and enumeration [services/src/main/java/org/keycloak/services/DefaultKeycloakSessionFactory.java:L431-L442, L462-L471]. |
| E4 | OIDC discovery reads factory IDs to advertise protocol capabilities; it neither installs providers nor establishes peer support [services/src/main/java/org/keycloak/protocol/oidc/OIDCWellKnownProvider.java:L138-L146, L271-L295]. |
| E5 | JSSE reads process-wide named groups once before realm or client selection; the operator's explicit list takes precedence over feature defaults, and Java client settings govern outbound TLS [quarkus/runtime/src/main/java/org/keycloak/quarkus/runtime/tls/HybridKeyExchange.java:L38-L41, L85-L107] [docs/guides/server/post-quantum-cryptography.adoc:L85-L93]. |
| E6 | Admin Console and Admin REST share `/admin` on the main listener; Admin REST authenticates requests separately [services/src/main/java/org/keycloak/services/resources/admin/AdminRoot.java:L68-L75, L192-L225]. |
| E7 | Health and metrics use the separate management listener, which can override inherited TLS settings [docs/guides/server/management-interface.adoc:L10-L20, L37-L45]. |
| E8 | A terminating proxy controls the client-side connection; only re-encryption makes a separate TLS connection to Keycloak, whereas passthrough leaves termination at Keycloak [docs/guides/server/reverseproxy.adoc:L16-L35]. |

| Decision | Proposed choice | Alternatives considered | Consequence |
| --------------- | ------------------------------- | ---------------------- | -------------------------------- |
| Primitive provider | DE-01 reports operation, parameter, runtime and provider approval separately. | Infer capability from installed packages or select a primitive provider per request. | Refuse required capabilities that are absent; record which exact module and operation are available. |
| Registry and advertisement | DE-02 registers approved factories at optimized build time and publishes a policy-aware subset through discovery. | Hard-code a discovery list or advertise every provider primitive. | A registered implementation is selectable without a rebuild; an unregistered or policy-disabled algorithm is not offered. |
| Application policy | DE-03 and DE-14 enforce an allowlist, minimums, defaults and expiring exceptions at each protocol boundary. | Set one global algorithm or accept the algorithm requested by any peer. | Resolve authorized client, then realm, then server policy where the protocol allows it; reject explicit disallowed or unavailable choices instead of silently downgrading. |
| TLS group policy | DE-04 assigns policy to each actual TLS endpoint, with separate settings for listeners and outbound clients. | Use one mixed process list everywhere, or require hybrid everywhere before peers are ready. | Until segregation exists in the runtime, isolate strict and approved compatible traffic with separate processes or a proxy; inspect the group negotiated on each hop. |
| Certificate and signing chains | DE-05, DE-06 and DE-12 govern certificate issuance, validation and rollover separately from DE-07 and DE-11 realm-token signing and publication. | Treat hybrid negotiation or old and new key publication as proof of authentication. | Validate trust chain, endpoint identity and applicable status on the certificate path, and verify each token against its declared algorithm and eligible key. |

### Policy and transport boundaries

For applicable external tokens, current signing resolves a client or realm setting after the connection exists, then requests a registered signer by algorithm ID [services/src/main/java/org/keycloak/jose/jws/DefaultTokenManager.java:L78-L87, L205-L243].
The proposed registry contract distinguishes implemented, approved, offered, and verified with a particular peer.
Discovery reports the offer; the request path applies policy and selects the key for that use.

The experimental feature prefers hybrid groups but keeps classical groups; even a hybrid-capable inbound peer can negotiate classical exchange if it offers a classical share first [docs/guides/server/post-quantum-cryptography.adoc:L12-L20, L38-L70].
The main listener's protocol and suite settings and their management counterparts govern inbound TLS, not outbound; outbound uses JSSE client protocol and suite settings [docs/guides/server/post-quantum-cryptography.adoc:L85-L93].
TLS 1.2 remains classical under this feature [docs/guides/server/post-quantum-cryptography.adoc:L85-L87].
Require TLS 1.3 only on the relevant listener for strict inbound or in `jdk.tls.client.protocols` for strict outbound, with a suite allowing TLS 1.3 and a process list containing only supported hybrid groups [docs/guides/server/post-quantum-cryptography.adoc:L85-L96] [quarkus/runtime/src/main/java/org/keycloak/quarkus/runtime/tls/HybridKeyExchange.java:L96-L107].
Verify negotiation rather than inferring it from startup, listener or proxy configuration.

The current FIPS path rejects enabling hybrid TLS alongside FIPS, the OAuth ML-DSA feature guard independently excludes FIPS, and the WebAuthn ML-DSA feature depends on the provider's approved algorithms in FIPS mode [docs/guides/server/post-quantum-cryptography.adoc:L94-L99] [services/src/main/java/org/keycloak/utils/FeatureHelper.java:L7-L9] [docs/guides/server-admin/partials/authentication/webauthn.adoc:L133-L144].
Lift none of these gates until the exact validated module, approved operation, runtime, product integration and intended peer combination have separate evidence.

## High-level design

### Design elements

| ID | Element | Proposed contract |
| ---------- | ---------------------------------- | -------------------------------------------------------- |
| DE-01 | Crypto provider abstraction and capability reporting | Report the effective implementation, parameter sets and approval by operation; fail startup for required but unavailable capabilities. |
| DE-02 | Algorithm registry and discovery | Keep provider IDs stable and advertise only the relevant registered, permitted protocol algorithms. |
| DE-03 | Algorithm policy: permitted, default and retired algorithms per realm and client | Validate configured profiles and enforce precedence, parameters and defaults at the protocol boundary after transport. |
| DE-04 | Hybrid TLS key exchange | Bind approved group, strictness and peer scope to the actual connection; record negotiated protocol and group without exposing key material. |
| DE-05 | TLS certificate profile | Require compatible chain, issuer and handshake authentication; enforce identity and configured peer verification on each hop. |
| DE-06 | Cluster transport certificates | Rotate compatible credentials through the certificate SPI; verify trust, group negotiation and connectivity in both directions on rolling changes. |
| DE-07 | ML-DSA token signing and verification | Issue one signature per token with the active eligible key; verify with a permitted algorithm and matching key ID. |
| DE-08 | Token encryption | Require both an approved key-management method and approved content encryption; retain compatible decryption keys under policy. |
| DE-09 | SAML cryptographic profile | Validate signature, key management and content methods independently by binding and partner; reject an unsupported required method. |
| DE-10 | Passkey and verifiable credential signatures | Offer approved registered algorithms and verify credential signatures in their own profile; do not infer browser, authenticator or wallet support. |
| DE-11 | Key lifecycle and custody: rotation, coexistence, vault and keystores | Keep active and passive roles distinct, restrict private access, publish only supported public keys, and retain recoverable state for rollback. |
| DE-12 | Certificate and signing chain | Check issuer, identity, chain and applicable revocation; handle certificate rollover independently of realm-token keys. |
| DE-13 | Symmetric, hash and password parameters | Enforce operation-specific minimums; keep compliant primitives, and upgrade legacy credentials by their own migration rules. |
| DE-14 | Weak algorithm retirement and exception register | Require named scope, owner, approver, residual limit, expiry and review trigger; do not count exceptions as interoperability passes. |

### Replacement map and gates

The [replacement map](data/3-replacement-map.csv) owns every family treatment and its exact design joins, gate, control, control limit and size result.
It records 167 families: 1 `hybrid`, 40 `replace`, 18 `resize` and 108 `none` [data/3-replacement-map.csv:mode].
`none` may mean keep a suitable operation, resolve an unknown before assigning a treatment, or retain a compatibility path pending disposition; it does not confer policy compliance [data/3-replacement-map.csv:FAM-28, FAM-37, FAM-85].

| Families | Proposed treatment and gate | Control while the gate is open and residual limit |
| ------------------ | ---------------------------------------------- | ------------------------------------ |
| FAM-01, FAM-33 | Default approved hops to X25519MLKEM768 under RFC 10024; allow SecP384r1MLKEM1024 where policy requires it and retain the shipped hybrid group support. | Limit approved classical TLS 1.3 to a named compatible peer and isolate it from strict routes; long-lived data should avoid that hop where feasible, because the exception does not protect recorded traffic against later decryption. |
| FAM-02, FAM-03, FAM-16, FAM-25, FAM-26, FAM-36 | Adopt ML-DSA-65 for certificate issuance and verification, with SLH-DSA-SHA2-128s for compatible long-lived roots; require a published TLS authentication profile plus runtime, issuer and peer support before deploying TLS credentials. | Retain approved classical credentials with bounded validity, rotation and revocation; a stronger classical parameter or a hybrid group does not provide post-quantum authenticity. |
| FAM-04, FAM-05, FAM-14, FAM-30, FAM-34 | Adopt RFC 9964 ML-DSA-65 for eligible clients, with ML-DSA-87 selectable and per-partner verification policy; retain compliant HMAC but govern the internal fixed choice through policy. | Keep approved classical verification during rollover and verify both public-key types; key coexistence is not hybrid signing. |
| FAM-06, FAM-07, FAM-09, FAM-10, FAM-15, FAM-17, FAM-28, FAM-29, FAM-85 | Gate asymmetric ML-KEM-768 on a JOSE or XML profile defining derivation, wrapping, header or equivalent metadata, and identifiers; resize content and direct symmetric keys independently to AES-256, using `A256GCM` or `A256CBC-HS512` for JWE and AES-256-GCM for SAML. | Negotiate hybrid transport on supported hops and shorten legacy ciphertext retention; neither protects ciphertext retained or forwarded outside those hops. |
| FAM-08, FAM-11, FAM-12, FAM-13, FAM-35 | Retire SHA-1 signature choices first; gate ML-DSA-65 on SAML, CAEP or wallet profile readiness as applicable, and offer ML-DSA-65 first only to supported WebAuthn clients. | Preserve authorized peer verification while profiles and peers transition; that does not protect classical signatures against a future quantum threat. |
| FAM-18, FAM-19, FAM-31, FAM-32 | Keep approved hashes; rehash legacy passwords on successful sign-in using Argon2id or approved FIPS PBKDF2 with SHA-512, and offer HMAC-SHA256 for compatible new OTP enrollment. | Keep authorized legacy verification without reinterpreting existing credentials; new defaults alone do not upgrade historical credentials. |
| FAM-20, FAM-24, FAM-26, FAM-27 | Prefer SHA-256 or larger for relied-on checksums and the SHA-256 certificate identifier where the format or responder allows it. | Retain a format-bound identifier by exception and never use it alone as proof of trust. |
| FAM-21, FAM-22, FAM-23, FAM-37 | Resolve container protection, deployed Kerberos types, release signing parameters or unreadable key metadata before treatment; verify the approved AES-256 policy and release-channel support where applicable. | Require access control and storage encryption for keys and secrets, but neither protects a prior copy. |

Experimental ML-DSA realm key generation is not a token-signing path in the baseline: the key factory defaults to ML-DSA-65, but the signature provider descriptor registers no ML-DSA signer [services/src/main/java/org/keycloak/keys/GeneratedMlDsaKeyProviderFactory.java:L30-L39] [services/src/main/resources/META-INF/services/org.keycloak.crypto.SignatureProviderFactory:entries].
The existing direct JWE route maps the symmetric key length to its content cipher, so a generated 256-bit realm key implies `A256GCM` for restart cookies and `A256CBC-HS512` for CIBA identifiers, not the parameters of a configured or historical key [services/src/main/java/org/keycloak/keys/GeneratedAesKeyProviderFactory.java:L43-L53] [services/src/main/java/org/keycloak/protocol/RestartLoginCookie.java:L179-L215] [services/src/main/java/org/keycloak/protocol/oidc/grants/ciba/channel/CIBAAuthenticationRequest.java:L154-L162] [core/src/main/java/org/keycloak/util/TokenUtil.java:L220-L254].
The no-key-ID cookie compatibility path leaves historical parameters unknown [data/2-cbom.csv:CB-IAM-0872].
Keep direct `dir` key management under the AES policy; a KEM supplies a shared secret and cannot substitute for a wire profile or for direct symmetric encryption.

### Certificate and signing chain

![Certificate authentication and realm signing paths](charts/3-certificate-signing-chain.svg)

| Key | Exchange or decision | Evidence and gate |
| --------- | ----------------------- | -------------------------------------------------------------------- |
| CS01 | FAM-16 issuance | Require authority, certificate library and relying-party support before issuing ML-DSA-65 or policy-approved SLH-DSA roots; see RFC 9881 and RFC 9909. |
| CS02 | FAM-25 trust anchors | Install approved anchors; truststore configuration is not a CA enrollment exchange [docs/guides/server/keycloak-truststore.adoc:L9-L19] [data/3-external-interfaces.csv:EXT-43]. |
| CS03 | FAM-02 chain installation | Use endpoint credentials appropriate to the listener; confirm the complete installed chain [quarkus/config-api/src/main/java/org/keycloak/config/HttpOptions.java:L76-L103]. |
| CS04 | FAM-02 peer-facing handshake | Wait for a published ML-DSA TLS authentication profile, compatible runtime and peers, and separately approved modules where required; re-encryption and edge termination have different certificate endpoints [docs/guides/server/reverseproxy.adoc:L16-L35]. |
| CS05 | FAM-36 certificate construction | The default provider can construct an ML-DSA certificate; this is not evidence of handshake authentication support [crypto/default/src/main/java/org/keycloak/crypto/def/BCCertificateUtilsProvider.java:L202-L228]. |
| CS06 | FAM-03 cluster credentials | The default encrypted cluster stack uses generated RSA 3072 credentials and TLS 1.3; new certificate authentication requires the same profile and compatible runtime and peers in both directions [docs/guides/server/caching.adoc:L276-L286]. |
| CS07 | FAM-25 certificate status | Validate applicable CRL or OCSP signatures against approved issuers and compatible responders [services/src/main/java/org/keycloak/authentication/authenticators/x509/CertificateValidator.java:L402-L430, L789-L817]. |
| CS08 | FAM-26 OCSP identifier | Use SHA-256 where the responder accepts it; keep identifier choice separate from response signature verification [crypto/default/src/main/java/org/keycloak/crypto/def/BCOCSPProvider.java:L112-L128]. |
| CS09 | FAM-14 realm key selection | Pick the active key for use and algorithm; matching legacy public keys may remain enabled for verification under the proposed rotation policy [services/src/main/java/org/keycloak/keys/DefaultKeyManager.java:L59-L102] [core/src/main/java/org/keycloak/crypto/KeyStatus.java:L21-L36]. |
| CS10 | FAM-04 token signature | Use one signature per token under RFC 9964 only after provider registration, key eligibility and client verification pass [services/src/main/java/org/keycloak/jose/jws/DefaultTokenManager.java:L78-L87]. |
| CS11 | FAM-14 realm public-key publication | Publish eligible active and passive public keys during coexistence, never private keys [services/src/main/java/org/keycloak/protocol/oidc/utils/JWKSServerUtils.java:L39-L43, L51-L69]. |
| CS12 | Realm JWKS retrieval | Confirm application parsing, key caching and rollover behavior through EXT-74; a successful fetch does not establish usable verification [services/src/main/java/org/keycloak/protocol/oidc/OIDCLoginProtocolService.java:L200-L214]. |

### Encoded-message limits

The [limit checks](data/3-limit-checks.csv) record the full encoded example, its consumer, the boundary and the result, not just key or signature size.
The proposed sizing includes signature encoding, claims and headers for JOSE; XML, certificates and binding encoding for SAML; and both shares and other handshake fields for TLS.
FIPS 204 Table 2 gives ML-DSA-65's 1,952-byte public key and 3,309-byte signature (4,412 unpadded base64url characters); RFC 10024 gives X25519MLKEM768's 1,216-byte client share and 1,120-byte server share before message framing.
A family fits only when every applicable row fits; any failed comparison takes precedence over unknown, and a family with no applicable check is `not applicable` with its reason [data/3-replacement-map.csv:fit].
There are 142 checks: 59 `fits`, 2 `does not fit` and 81 `unknown`; the family results are 2 `fits`, 1 `does not fit`, 24 `unknown` and 140 `not applicable` [data/3-limit-checks.csv:fit] [data/3-replacement-map.csv:fit].

| Checks and consumer | Boundary and implication |
| ------------------------------ | ---------------------------------------------------------------------- |
| LC-001 to LC-034, LC-190 to LC-195: JOSE query, headers and forms | HTTP/1.1 permits a 32,779-byte request line and a separate 65,535-byte header allowance; HTTP/2 carries the path in the 65,535-byte header list, sharing that allowance with the other fields [quarkus/runtime/src/main/resources/application.properties:L83-L86] [RFC 9113](https://www.rfc-editor.org/info/rfc9113). |
| LC-005 to LC-028: authorization request and PAR | The per-attribute form limit is 131,072 bytes, the `request_uri` reference allows 512 characters, and PAR allows 20,000 characters for the request object [quarkus/runtime/src/main/resources/application.properties:L69] [services/src/main/java/org/keycloak/protocol/oidc/OIDCProviderConfig.java:L39-L51] [services/src/main/java/org/keycloak/protocol/oidc/par/endpoints/ParEndpoint.java:L279-L290]. |
| LC-029 to LC-031: `client_assertion` | The modeled 4,958-character ML-DSA-65 assertion fits the form attribute but exceeds the 4,000-character default for unlisted token parameters on client credentials and UMA, so FAM-05 does not fit as modeled [services/src/main/java/org/keycloak/protocol/oidc/OIDCProviderConfig.java:L29-L32] [services/src/main/java/org/keycloak/protocol/oidc/grants/ClientCredentialsGrantType.java:L147-L150] [services/src/main/java/org/keycloak/protocol/oidc/grants/PermissionGrantType.java:L205-L209]. |
| LC-035 to LC-054, LC-094: SAML | Apply the appropriate request line, header or form limit and separately check the 131,072-byte ceiling for inflated XML; the proposed but unprofiled FAM-09 Redirect envelope is unknown, not a demonstrated fit or failure [saml-core/src/main/java/org/keycloak/saml/processing/api/util/DeflateUtil.java:L38-L41] [data/3-limit-checks.csv:LC-040]; the artifact resolver has no fit result because the current format does not define the proposed SHA-256 source ID [data/3-limit-checks.csv:LC-094]. |
| LC-055 to LC-060: WebAuthn, security events and wallet messages | The FAM-13 and FAM-35 examples fit the Keycloak registration and authentication form fields; these checks do not establish authenticator, browser, intermediary, event receiver or wallet support [data/3-limit-checks.csv:LC-055 to LC-060]. |
| LC-061 to LC-073, LC-089 to LC-093, LC-196 to LC-199: TLS and certificate objects | Check hellos, chains and authentication proofs separately on each hop; the hello checks include hybrid groups Keycloak already offers for eligible main listener, management, proxy-to-Keycloak backend, outbound and cluster hops, but the allowance for each actual peer and runtime remains unknown [data/3-limit-checks.csv:LC-061 to LC-073, LC-089 to LC-093, LC-196 to LC-199]. |
| LC-074 to LC-088: storage, serialization and JWKS | Large-object columns fit the modeled values, but component and client forms, serialization, cluster files and application JWKS capacity are independent [model/jpa/src/main/resources/META-INF/jpa-changelog-23.0.0.xml:L22-L33] [model/jpa/src/main/resources/META-INF/jpa-changelog-20.0.0.xml:L83-L94] [model/jpa/src/main/resources/META-INF/jpa-changelog-26.2.0.xml:L21-L29]. |
| LC-095 to LC-107: SD-JWT, mdoc and DPoP | FAM-211's SD-JWT `direct_post` examples fit Keycloak's form consumer, while wallet and proxy capacity is unknown; FAM-221's mdoc presentation is proposed only and remains unknown; FAM-247's DPoP header examples fit the Keycloak listener, not the independent proxy or protected API allowances [data/3-limit-checks.csv:LC-095 to LC-107]. |
| LC-170 to LC-189: direct JWE | Restart cookies touch browser storage, request headers and the proxy; CIBA touches token redemption and initiation or ping recipients, with full sizes unknown and no new asymmetric KEM assumed [data/3-limit-checks.csv:LC-170 to LC-189]. |
| LC-190 to LC-195: revocation, broker retrieval, logout and device requests | The modeled realm-token form and RP logout query examples fit the checked listener settings; separate proxy query and POST-body allowances remain unknown [data/3-limit-checks.csv:LC-190 to LC-195]. |
| LC-200 to LC-204: inbound back-channel logout and OAuth grants | The modeled logout token and JWT authorization grant assertion fit Keycloak's 131,072-byte limit per form attribute [quarkus/runtime/src/main/resources/application.properties:L69] [services/src/main/java/org/keycloak/protocol/oidc/endpoints/LogoutEndpoint.java:L640-L647]; the modeled `subject_token` and `actor_token` for token exchange and `assertion` for the JWT authorization grant fit the 20,000-character default for listed token parameters [services/src/main/java/org/keycloak/protocol/oidc/OIDCProviderConfig.java:L45-L51] [services/src/main/java/org/keycloak/protocol/oidc/grants/TokenExchangeGrantType.java:L110-L112] [services/src/main/java/org/keycloak/protocol/oidc/grants/JWTAuthorizationGrantType.java:L240-L242]; the proxy allowance for the logout POST body is unknown [data/3-limit-checks.csv:LC-200 to LC-204]. |

Regular token client authentication precedes parameter checking; warning mode then removes the over-limit entry from the form map, while fail-fast rejects the request at that boundary [services/src/main/java/org/keycloak/protocol/oidc/endpoints/TokenEndpoint.java:L145-L150, L261-L285].
UMA authenticates within the grant after the parameter check, but the authenticator reads the original request rather than the filtered map, so only fail-fast rejects at that specific boundary [services/src/main/java/org/keycloak/protocol/oidc/grants/PermissionGrantType.java:L115, L205-L209] [services/src/main/java/org/keycloak/authentication/authenticators/client/ClientAssertionState.java:L62-L66].
Raise or specialize the parameter limit only after bounding and testing full requests with the intended proxy and peer, and retain both positive and fail-fast coverage in [Document 4](4-requirements-and-acceptance.md).

### Version and dependency gates

| Implementation | Version-specific capability and proposed change |
| ------------------------ | ---------------------------------------------------------------------------- |
| OpenJDK and Vert.x | JEP 496 and JEP 497 introduce ML-KEM and ML-DSA in Java 24, not a TLS group guarantee; Keycloak targets Java 21 for compilation, while the server and Operator images install OpenJDK 25 without a patch pin [pom.xml:L33, L41] [quarkus/container/Dockerfile:L20] [operator/Dockerfile:L4]. |
| Bouncy Castle default | `bcprov-jdk18on` 1.86 documents ML-KEM, ML-DSA and SLH-DSA, but primitive support does not establish protocol registration, TLS engine support or certificate consumer support; assess `bcpkix-jdk18on` and `bcutil-jdk18on` 1.86 by their own capabilities [crypto/default/pom.xml:L58-L64] [data/2-dependency-crypto.csv:package]. |
| Bouncy Castle FIPS | The supplied module set includes `bc-fips` 2.1.3, `bctls-fips` 2.1.25, `bcpkix-fips` 2.1.13 and `bcutil-fips` 2.1.8; adopt only a supported, validated replacement whose approval covers the intended operation, and revisit the distinct product gates [crypto/fips1402/pom.xml:L69-L79] [pom.xml:L467-L468] [docs/guides/server/fips.adoc:L40-L46]. |
| Apache Santuario | `xmlsec` 3.0.6 lacks documented ML-DSA use; require a suitable release plus interoperable signature and encryption profiles, not unregistered XML identifiers or a provider-only update [saml-core/pom.xml:L64] [saml-core/src/main/java/org/keycloak/saml/processing/core/util/XMLSignatureUtil.java:L165-L174]. |
| WebAuthn4J | `webauthn4j-core` 0.32.0.RELEASE adds ML-DSA; feature enablement, provider eligibility, browser and authenticator capabilities remain separate [services/pom.xml:L268] [docs/guides/server-admin/partials/authentication/webauthn.adoc:L133-L144]. |
| Database, cache and HTTP suppliers | Verify each resolved driver or client and its actual TLS engine separately; for example, the PostgreSQL 42.7.14 driver's default is `prefer`, while a configured JDBC URL can override the server mapper's setting [data/2-dependency-crypto.csv:package] [quarkus/runtime/src/main/java/org/keycloak/quarkus/runtime/configuration/mappers/DatabasePropertyMappers.java:L703-L723] [PostgreSQL JDBC configuration](https://jdbc.postgresql.org/documentation/use/). |

Set a supported runtime patch minimum for each provider combination; the guide cites OpenJDK 25.0.5 for the non-FIPS hybrid path, and neither Vert.x policy nor the hybrid CI job on Java 27 establishes deployment negotiation [docs/guides/server/post-quantum-cryptography.adoc:L94-L99] [.github/workflows/ci.yml:L353-L357].

## Target integration architecture

Expose application algorithm contracts through discovery and public keys through JWKS, then prove each peer can process the allowed wire formats before changing defaults.
For certificate-authenticated peers, verify the chain and negotiated TLS properties at the actual endpoint, including both sides of a terminating proxy where both use TLS.
For persisted private keys and secrets, verify access and storage controls in the actual database, filesystem or vault; configuration alone is not encryption at rest [docs/guides/server/db.adoc:L693-L703] [quarkus/config-api/src/main/java/org/keycloak/config/VaultOptions.java:L7-L40].
Route transition failures to the responsible owner rather than retrying with an unapproved algorithm.

### External interfaces

The [external interface register](data/3-external-interfaces.csv) owns one exchange per direction, including its owner, counterparty role, required capability, evidence and risk link.
It measures 99 records, 91 counted exchanges, 42 distinct counterparty keys and 459 exchange-family pairs [data/3-external-interfaces.csv:counted, counterparty_key, family_ids].
The counts describe kinds of counterparties per role, not deployed partner populations, whose sizes and capabilities are unknown.
The 95 records with unknown support link to RSK-02 in the [risk register](5-implementation-plan.md#risk-register); a vendor's advertised capability does not establish the deployed counterparty's behavior [data/3-external-interfaces.csv:evidenced_support, risk_id].

Assign FAM-01 and FAM-02 to the TLS variant of the connection delivering the message when Keycloak is an endpoint: all 41 counted inbound exchanges name both, while EXT-06, EXT-23, EXT-26, EXT-47 and EXT-51 do not for the browser, app or Docker client's final leg to its peer [data/3-external-interfaces.csv:direction, family_ids].
EXT-66 uses those families for the re-encrypted proxy-to-Keycloak hop, not the client-facing TLS terminated by the proxy [docs/guides/server/reverseproxy.adoc:L16-L35].
A family join describes the TLS-capable variant, not deployment activation or the negotiated group.
An asset joins an exchange when it processes that exchange's message, credential or connection; shared helpers and server-internal digests join none, and a browser cookie joins only EXT-01.
For a shared signature or JWE implementation, use the calling asset as exchange evidence rather than attributing an unjoined helper to the peer.
The directions below describe connection initiation; a response can carry the protected data in the opposite direction.
Internal Keycloak peers and clients, the terminating proxy's client-facing hop, trust-anchor provisioning without an evidenced CA exchange, unevidenced HSM or KMS integration and software suppliers are not counted as external counterparties [data/3-external-interfaces.csv:EXT-40 to EXT-45, EXT-84, EXT-85].

| Accountable owner | Distinct counted keys |
| ---------------------------------------------------------------------- | -----------------------------: |
| Quarkus runtime (RUN) | 6 |
| Realm IAM services (IAM) | 27 |
| Persistence and cluster coordination (PER) | 2 |
| External identity adapters (IDA) | 11 |
| Admin and Account Consoles (CON) | 1 |
| Kubernetes Operator (OPR) | 1 |

| ID | Direction and owner | Boundary and required capability |
| ---------- | ------------------------ | ------------------------------------------------------------------ |
| EXT-01 | Inbound, RUN, `browsers` | Direct or passthrough main listener for sign-in and the Admin Console; validate allowed TLS group and server identity [quarkus/config-api/src/main/java/org/keycloak/config/HttpOptions.java:L68-L103] [services/src/main/java/org/keycloak/services/resources/admin/AdminRoot.java:L68-L75]. |
| EXT-34 | Inbound, RUN, `proxy-or-load-balancer` | Require backend TLS for a protected re-encrypted hop and verify it independently; edge mode can use HTTP [docs/guides/server/reverseproxy.adoc:L16-L35]. |
| EXT-35 | Inbound, RUN, `proxy-or-load-balancer` | Health probing uses the management boundary; confirm probe transport separately [docs/guides/observability/health.adoc:L21-L23]. |
| EXT-36 | Inbound, RUN, `metrics-scraper` | Verify the management listener's metrics transport and certificate independently of admin routing [docs/guides/server/management-interface.adoc:L10-L20, L37-L45]. |
| EXT-61 | Inbound, IAM, `administration-clients` | The main listener carries Admin REST requests; authenticate the realm administrator and verify the selected token signature at this boundary [services/src/main/java/org/keycloak/services/resources/admin/AdminRoot.java:L192-L235]. |
| EXT-03 | Inbound, IAM, `applications` | Confirm OIDC and OAuth clients can verify the selected public keys and use the configured authentication and grant path [services/src/main/java/org/keycloak/protocol/oidc/endpoints/TokenEndpoint.java:class]. |
| EXT-06 | Outbound, IAM, `saml-service-providers` | Confirm the peer accepts assertions with the configured signature, encryption and binding; the browser's final hop is separate [services/src/main/java/org/keycloak/protocol/saml/SamlProtocol.java:L596-L629]. |
| EXT-09 | Outbound, IDA, `directory` | Validate LDAPS or StartTLS and its trust configuration; LDAP without either is not TLS [federation/ldap/src/main/java/org/keycloak/storage/ldap/idm/store/ldap/LDAPContextManager.java:L93-L121]. |
| EXT-22 | Inbound, IAM, `authenticators` | Confirm browser mediation and supported authenticator credential algorithms separately from provider capability [services/src/main/java/org/keycloak/authentication/requiredactions/WebAuthnRegister.java:L323-L377] [docs/guides/server-admin/partials/authentication/webauthn.adoc:L133-L144]. |
| EXT-32 | Outbound, PER, `database` | Verify driver, URL, certificate checks and negotiated transport under the deployed configuration [quarkus/runtime/src/main/java/org/keycloak/quarkus/runtime/configuration/mappers/DatabasePropertyMappers.java:L703-L723]. |
| EXT-39 | Outbound, OPR, `kubernetes-api` | Verify Operator API client trust and transport independently from Secrets used to install Keycloak listener certificates [operator/src/main/java/org/keycloak/operator/controllers/KeycloakController.java:L66-L85]. |
| EXT-40 | Outbound, OPR / IAM, not counted | Operator calls the main Admin REST interface; verify HTTPS and configured mutual TLS where applicable [docs/guides/operator/managing-clients.adoc:L44-L55]. |
| EXT-41 | Outbound, PER, not counted | Verify group and peer authentication for connections initiated from a Keycloak cluster node [docs/guides/server/caching.adoc:L274-L288]. |
| EXT-84 | Inbound, PER, not counted | Verify the reverse cluster direction independently; classical default credentials do not establish hybrid negotiation [docs/guides/server/caching.adoc:L274-L288]. |
| EXT-85 | Inbound, RUN, not counted | Test the client-facing endpoint at the terminating proxy, outside the Keycloak handshake boundary [docs/guides/server/reverseproxy.adoc:L16-L28]. |
| EXT-94 | Inbound, IAM, `applications` | Token revocation posts the token and uses configured client authentication; check DPoP or certificate binding when the relevant client policy applies [services/src/main/java/org/keycloak/protocol/oidc/endpoints/TokenRevocationEndpoint.java:L87-L116, L187-L229] [services/src/main/java/org/keycloak/services/clientpolicy/executor/DPoPBindEnforcerExecutor.java:L208-L220] [services/src/main/java/org/keycloak/services/clientpolicy/executor/HolderOfKeyEnforcerExecutor.java:L158-L170]. |
| EXT-95 | Inbound, IDA, `applications` | Broker token retrieval V1 GET verifies the realm access token from `Authorization`; V2 POST reads the realm token from the form and separately authenticates a confidential client [services/src/main/java/org/keycloak/services/resources/IdentityBrokerService.java:L304-L316, L331-L362, L439-L455]. |
| EXT-96 | Inbound, IAM, `applications` | RP-initiated logout accepts an optional ID token hint in a query or form and verifies its signature and type [services/src/main/java/org/keycloak/protocol/oidc/endpoints/LogoutEndpoint.java:L171-L225, L389-L407]. |
| EXT-97 | Inbound, IAM, `applications` | Device authorization posts the request with configured client authentication and returns device and user codes; browser verification and token polling are distinct [services/src/main/java/org/keycloak/protocol/oidc/grants/device/endpoints/DeviceEndpoint.java:L119-L135, L184-L216, L230-L254, L390-L402] [services/src/main/java/org/keycloak/protocol/oidc/grants/device/DeviceGrantType.java:class]. |
| EXT-98 | Inbound, IAM, `applications` | Refresh-token logout is the token-bearing POST branch, with configured client authentication and the matching certificate where the refresh token is bound [services/src/main/java/org/keycloak/protocol/oidc/endpoints/LogoutEndpoint.java:L389-L407, L568-L612] [services/src/main/java/org/keycloak/protocol/oidc/TokenManager.java:L408-L412, L457-L462]. |
| EXT-99 | Inbound, IAM, `oidc-providers` | Inbound back-channel logout requires a valid signature on the upstream provider's logout token; it is distinct from Keycloak sending logout messages [services/src/main/java/org/keycloak/protocol/oidc/endpoints/LogoutEndpoint.java:L640-L681] [services/src/main/java/org/keycloak/broker/oidc/OIDCIdentityProvider.java:L712-L725] [services/src/main/java/org/keycloak/protocol/oidc/OIDCLoginProtocol.java:L485-L491]. |

For EXT-95, when DPoP is enabled and the token is bound, the client uses the DPoP `Authorization` scheme and a separate proof header; the verifier checks the proof against the token supplied by the handler, including when V2 takes that token from the form [services/src/main/java/org/keycloak/services/util/DPoPUtil.java:L254-L283, L531-L536] [services/src/main/java/org/keycloak/services/resources/IdentityBrokerService.java:L351-L362].
Use LC-073 for the already-offered hybrid group envelope, LC-104 to LC-106 for DPoP headers, and LC-190 to LC-195 for query and form limits; none of the modeled listener checks proves peer readiness [data/3-limit-checks.csv:LC-073, LC-104 to LC-106, LC-190 to LC-195].

## Current-to-future-state gap analysis

### Measured baseline and proposed footprint

The [CBOM](data/2-cbom.csv) measures 2,991 assets, of which 1,022 are PROD, excluding coverage rows [data/2-cbom.csv:row_type, scope_tag, class].
Resolve every unknown production asset before disposition or record an approved exception; do not infer an algorithm from the family assignment.

| CBOM class | PROD | TEST | VENDORED | TOOLING | Total |
| --- | ---: | ---: | ---: | ---: | ---: |
| CLASSICAL-WEAK | 14 | 55 | 0 | 2 | 71 |
| Q-VULN-KX | 106 | 162 | 0 | 0 | 268 |
| Q-VULN-SIG | 242 | 997 | 1 | 1 | 1,241 |
| Q-RESIZE | 63 | 116 | 0 | 1 | 180 |
| PQC-PRESENT | 19 | 39 | 0 | 0 | 58 |
| Q-SAFE | 131 | 184 | 0 | 4 | 319 |
| UNKNOWN | 447 | 318 | 84 | 5 | 854 |
| Total | 1,022 | 1,871 | 85 | 13 | 2,991 |

The [proposed change footprint](data/3-change-footprint.csv) lists 237 distinct pinned paths: 169 source and 13 configuration paths are counted, while 44 test and 11 documentation paths are not [data/3-change-footprint.csv:change_kind, counted].
The footprint includes affected callers, consumers, policy and registration paths, not only files named by assets.
It distinguishes scoped changes held behind an open gate from deployment-only settings and compatibility assets that are not proposed for modification.
For example, the Kerberos family needs the deployment's encryption types before any source change can be specified [data/3-replacement-map.csv:FAM-22] [data/3-change-footprint.csv:Kerberos documentation].

### Agility by component and area

![Inferred current and proposed target agility](charts/3-agility-scores.svg)

| Unit in source order | Verdict | Current / scope | Target | Limiting assets and unknown selection levels |
| ------------------------- | ------------ | ------------------- | ---------: | ---------------------------------- |
| Quarkus runtime | extend | 1 PROD | 5 | CB-RUN-0027; 20 PROD, 38 TEST and 2 TOOLING unknown. |
| Realm IAM services | extend | 1 PROD | 5 | CB-IAM-0763 and CB-IAM-0769 among 171; 117 PROD and 61 TEST unknown. |
| Persistence and cluster coordination | replace | 1 PROD | 5 | CB-PER-0001 among 20; 6 PROD and 3 TEST unknown. |
| External identity adapters | replace | 1 PROD | 5 | CB-IDA-0017 among 12; 7 PROD and 10 TEST unknown. |
| Admin and Account Consoles | extend | 1 PROD | 5 | CB-CON-0066 and CB-CON-0073; 4 PROD and 4 TEST unknown. |
| Kubernetes Operator | extend | 1 PROD | 5 | CB-OPR-0001 among 4; 5 PROD and 3 TEST unknown. |
| Test suites and frameworks | follow | 1 TEST and TOOLING | None | CB-TSA-0001 among 850; 70 TEST unknown. |
| Documentation | follow | not assessable | None | No selection points. |
| Build, distribution and governance | follow | 1 TEST and TOOLING | None | CB-GOV-0001 among 8; 2 TOOLING unknown. |

The [gap analysis](data/3-gap-analysis.csv) owns the exact lists of limiting assets and unknown levels.
The current level is the lowest known eligible selection level, with nonproduction evidence labeled separately; unknown levels are not treated as hard-coded choices or as compliance [data/3-gap-analysis.csv:agility_current, agility_scope, unknown_levels].
The proposed level 5 targets come from FAM-01, not realm-key coexistence; reaching level 5 requires runtime selection, passed hybrid and rotation tests, and no non-excepted production selection point below level 4.
The runtime syslog option and mapper are separate: CB-RUN-0135 permits TLS at level 2, while CB-RUN-0136 applies the transport without determining the negotiated group or its agility level [quarkus/config-api/src/main/java/org/keycloak/config/LoggingOptions.java:L307-L312] [quarkus/runtime/src/main/java/org/keycloak/quarkus/runtime/configuration/mappers/LoggingPropertyMappers.java:L255-L259] [data/2-cbom.csv:CB-RUN-0135, CB-RUN-0136].

### Protected-data flows

The tables separate message and custody controls from transport; a CBOM ID identifies a repository operation or setting, not a successful deployment check.
For main-listener TLS evidence, a terminating proxy splits the route as shown in TR02 to TR04.

![Identity claims, security events and audit events](charts/3-dataflow-tokens-assertions.svg)

| Key | Class | Payload hop and interface | Protection and evidence |
| -------- | ---------------- | ------------------------- | --------------------------------------------------- |
| TA01 | Identity claims | Realm claims to token signer; internal | CB-IAM-0758 selects the configured signer for the issuance flow; signing is integrity, not confidentiality [services/src/main/java/org/keycloak/jose/jws/DefaultTokenManager.java:L78-L87]. |
| TA02 | Identity claims | Signed result to optional JWE response; internal | CB-IAM-0765 and CB-IAM-0766 select both providers; CB-IAM-0768 is the relevant ID token and UserInfo content selection, not proof that encryption is enabled [services/src/main/java/org/keycloak/jose/jws/DefaultTokenManager.java:L244-L250, L266-L297, L327-L343]. |
| TA03 | Identity claims | Token response to application, EXT-03 | CB-IAM-0758 for the signature, CB-IAM-0768 if the response uses that JWE choice, and CB-RUN-0010, CB-RUN-0011 for the main HTTPS variant [services/src/main/java/org/keycloak/protocol/oidc/TokenManager.java:L1500-L1529]. |
| TA04 | Identity claims | Client assertion to verifier, EXT-03 | CB-IAM-0657 selects its verifier; CB-RUN-0010 and CB-RUN-0011 describe the HTTPS variant [services/src/main/java/org/keycloak/authentication/authenticators/client/JWTClientAuthenticator.java:L99-L125]. |
| TA05 | Identity claims, verification support | Realm JWKS response to application, EXT-74 | CB-IAM-0934 marshals public keys; CB-RUN-0010 and CB-RUN-0011 cover the Keycloak HTTPS hop, not peer uptake [services/src/main/java/org/keycloak/protocol/oidc/utils/JWKSServerUtils.java:L38-L47, L51-L69]. |
| TA06 | Identity claims | Keycloak carries the SAML response to browser, EXT-01 | CB-RUN-0010 and CB-RUN-0011 for HTTPS; assertion message policy remains as in TA07 [services/src/main/java/org/keycloak/protocol/saml/SamlProtocol.java:L596-L629]. |
| TA07 | Identity claims | Browser delivers assertion to service provider, EXT-06 | Browser-to-peer TLS is unprotected by Keycloak; CB-IAM-0942, CB-IAM-0943 and CB-IAM-0945 apply configured SAML signing and key transport, not peer TLS [services/src/main/java/org/keycloak/protocol/saml/SamlProtocol.java:L596-L629] [services/src/main/java/org/keycloak/protocol/saml/SamlProtocolUtils.java:L151-L170]. |
| TA08 | Identity claims, request context | OIDC broker redirects browser, EXT-01 | CB-RUN-0010 and CB-RUN-0011 for main HTTPS; no protection by Keycloak is inferred for the browser's next hop [services/src/main/java/org/keycloak/broker/oidc/AbstractOAuth2IdentityProvider.java:L194-L202]. |
| TA09 | Identity claims, request context | Browser sends authorization request to upstream OIDC provider, EXT-47 | Transport unprotected by Keycloak; message cryptography unknown for this exchange [services/src/main/java/org/keycloak/broker/oidc/AbstractOAuth2IdentityProvider.java:L194-L202] [data/3-external-interfaces.csv:EXT-47]. |
| TA10 | Identity claims | Upstream OIDC tokens to broker on Keycloak-initiated EXT-48 | CB-IAM-0678 and CB-IAM-0672 on the HTTPS variant; CB-IDA-0030 and CB-IDA-0031 cover configured JWT verification [services/src/main/java/org/keycloak/broker/oidc/AbstractOAuth2IdentityProvider.java:L930-L950] [services/src/main/java/org/keycloak/broker/oidc/OIDCIdentityProvider.java:L571-L598]. |
| TA11 | Identity claims, request context | SAML broker sends request through browser, EXT-01 | CB-RUN-0010 and CB-RUN-0011 for HTTPS; message signing follows the policy in TA12 [services/src/main/java/org/keycloak/broker/saml/SAMLIdentityProvider.java:L188-L219]. |
| TA12 | Identity claims, request context | Browser sends request to upstream SAML provider, EXT-51 | Browser-to-peer TLS is unprotected by Keycloak; CB-IDA-0037 records the broker signature default and CB-IAM-0579 the configured XML signing operation [services/src/main/java/org/keycloak/broker/saml/SAMLIdentityProvider.java:L188-L219, L526-L533]. |
| TA13 | Identity claims | Upstream SAML assertion to browser, logical EXT-08 | Peer-to-browser TLS unprotected by Keycloak; the upstream assertion's applied parameters are unknown [services/src/main/java/org/keycloak/broker/saml/SAMLEndpoint.java:L587-L643]. |
| TA14 | Identity claims | Browser delivers upstream assertion, EXT-01 transport and EXT-08 message | CB-RUN-0010 and CB-RUN-0011 for Keycloak HTTPS; CB-IAM-0575 records the SAML key transport method where used, while the actual incoming signature and encryption choices remain unknown [services/src/main/java/org/keycloak/broker/saml/SAMLEndpoint.java:L587-L643] [saml-core/src/main/java/org/keycloak/saml/processing/core/util/XMLEncryptionUtil.java:L396-L431]. |
| TA15 | Identity claims | Keycloak registry token response to Docker client, EXT-83 | CB-IAM-0874 signs the token; CB-RUN-0010 and CB-RUN-0011 cover the listener's HTTPS variant [services/src/main/java/org/keycloak/protocol/docker/DockerAuthV2Protocol.java:L99-L146]. |
| TA16 | Identity claims | Docker client delivers token to registry, EXT-26 | CB-IAM-0874 is carried as the token signature; registry-hop TLS is unprotected by Keycloak [services/src/main/java/org/keycloak/protocol/docker/DockerAuthV2Protocol.java:L99-L146]. |
| TA17 | Security events | Selected events to SSF transmitter, internal | CB-IAM-1174 selects the signer and CB-IAM-1175 records the permitted signature, for selected events only [ssf/transmitter/src/main/java/org/keycloak/ssf/transmitter/event/SsfTransmitterEventListener.java:L68-L82] [ssf/transmitter/src/main/java/org/keycloak/ssf/transmitter/event/SecurityEventTokenEncoder.java:L38-L60]. |
| TA18 | Security events | Transmitter pushes to receiver, EXT-15 | CB-IAM-1175 for the payload; CB-IAM-0678 and CB-IAM-0672 cover the HTTPS variant, whose use is deployment-dependent [ssf/transmitter/src/main/java/org/keycloak/ssf/transmitter/delivery/push/PushDeliveryService.java:class]. |
| TA19 | Security events | Transmitter's response to receiver poll, EXT-16 | CB-IAM-1175 for the payload; CB-RUN-0010 and CB-RUN-0011 for listener TLS, separate from the payload signature [ssf/transmitter/src/main/java/org/keycloak/ssf/transmitter/resources/SsfStreamPollResource.java:L69-L90]. |
| TA20 | Audit events | User and admin events to event logger, internal | Unprotected by Keycloak at the message layer here; log formatting does not invoke the SSF signing path [services/src/main/java/org/keycloak/events/log/JBossLoggingEventListenerProvider.java:L67-L74, L89-L192]. |
| TA21 | Audit events | Logs to OTLP collector, EXT-63 | TLS use and effective parameters unknown; CB-RUN-0062 is an available hybrid choice only where the exporter uses compatible JSSE TLS [quarkus/config-api/src/main/java/org/keycloak/config/TelemetryOptions.java:L36-L53]. |
| TA22 | Audit events | Logs to syslog receiver, EXT-38 | CB-RUN-0135 permits TLS and CB-RUN-0136 applies the selection; plain TCP or UDP is unprotected by Keycloak at the transport layer [quarkus/config-api/src/main/java/org/keycloak/config/LoggingOptions.java:L307-L312] [quarkus/runtime/src/main/java/org/keycloak/quarkus/runtime/configuration/mappers/LoggingPropertyMappers.java:L255-L259]. |
| TA23 | Audit events | Events to the JPA store, internal | No Keycloak message signature or field encryption evidenced at insertion; unprotected by Keycloak at this layer [model/jpa/src/main/java/org/keycloak/events/jpa/JpaEventStoreProvider.java:L115-L141]. |
| TA24 | Audit events | Event storage to database, EXT-32 | CB-RUN-0044 and CB-RUN-0042 configure JDBC exchange and server validation; deployed TLS and storage encryption are unknown [quarkus/runtime/src/main/java/org/keycloak/quarkus/runtime/configuration/mappers/DatabasePropertyMappers.java:L703-L723] [docs/guides/server/db.adoc:L693-L703]. |
| TA25 | Identity claims | Signer returns signed-only response, internal | CB-IAM-0758 accounts for JWS signing; signed-only is not encrypted [services/src/main/java/org/keycloak/jose/jws/DefaultTokenManager.java:L78-L87, L244-L250]. |

![Credential and key custody paths](charts/3-dataflow-credentials-keys.svg)

| Key | Class | Payload hop and interface | Protection and evidence |
| -------- | ---------------- | ------------------------- | --------------------------------------------------- |
| CK01 | User credentials | Browser submits password to Keycloak, EXT-01 | CB-RUN-0010 and CB-RUN-0011 cover HTTPS; password hashing follows receipt and does not protect the wire [quarkus/config-api/src/main/java/org/keycloak/config/HttpOptions.java:L68-L103] [services/src/main/java/org/keycloak/authentication/authenticators/browser/UsernamePasswordForm.java:L56-L75]. |
| CK02 | User credentials | Password provider stores a hash, internal | CB-IAM-0681, CB-IAM-0682 and CB-IAM-0683 cover selection, verification and rehash, and CB-IAM-0349 is an Argon2 implementation operation; the store receives a hash, not the submitted password [services/src/main/java/org/keycloak/credential/PasswordCredentialProvider.java:L91-L105, L176-L181, L233-L247, L286-L330]. |
| CK03 | Secret keys | Enrollment page delivers OTP seed to browser, EXT-01 | CB-RUN-0010 and CB-RUN-0011 cover HTTPS; creating the seed does not protect its delivery [services/src/main/java/org/keycloak/forms/login/freemarker/model/TotpBean.java:L69-L75] [themes/src/main/resources/theme/base/login/login-config-totp.ftl:L17-L64]. |
| CK04 | Secret keys | Browser shows seed for scan or entry in OTP app, EXT-23 | Unprotected by Keycloak on this handoff; the OTP algorithm governs the code and does not encrypt the seed transfer [themes/src/main/resources/theme/base/login/login-config-totp.ftl:L17-L64] [data/3-external-interfaces.csv:EXT-23]. |
| CK05 | User credentials and secret keys | Browser submits enrollment seed and proof code, EXT-01; separate OTP check on EXT-59 | CB-RUN-0010 and CB-RUN-0011 cover HTTPS; CB-IAM-0641, CB-IAM-0642 and CB-IAM-0643 describe OTP algorithm policy for the separate code-check operation, not transport encryption [services/src/main/java/org/keycloak/authentication/requiredactions/UpdateTotp.java:L113-L137, L237-L239] [server-spi/src/main/java/org/keycloak/models/OTPPolicy.java:L50-L76]. |
| CK06 | Secret keys | Enrollment stores verified OTP credential, internal | Unprotected by Keycloak for seed confidentiality at this boundary; code verification precedes persistence but is not encryption [services/src/main/java/org/keycloak/authentication/requiredactions/UpdateTotp.java:L159-L165] [data/2-business-rules.csv:BR-C-004, BR-C-005]. |
| CK07 | Private and secret keys | Realm providers supply keys to key manager, internal | CB-IAM-0774, CB-IAM-0775 and CB-IAM-0779 are RSA defaults, generation and import lineage; CB-IAM-0778 is secret generation, not transport or at-rest encryption [services/src/main/java/org/keycloak/keys/DefaultKeyManager.java:L59-L102] [services/src/main/java/org/keycloak/keys/AbstractGeneratedSecretKeyProviderFactory.java:L38-L62]. |
| CK08 | Private and secret keys | Key manager supplies internal signer, internal | CB-IAM-0758 and CB-IAM-0763 cover realm signature and internal HMAC selection, not movement of key material over a wire [services/src/main/java/org/keycloak/jose/jws/DefaultTokenManager.java:L77-L87, L205-L213]. |
| CK09 | Private-key flow, public projection only | Keycloak returns JWKS to application, EXT-74 | CB-IAM-0934 marshals enabled public keys; CB-RUN-0010 and CB-RUN-0011 cover HTTPS; no private or secret signing material is published [services/src/main/java/org/keycloak/protocol/oidc/OIDCLoginProtocolService.java:L200-L214] [services/src/main/java/org/keycloak/protocol/oidc/utils/JWKSServerUtils.java:L39-L43, L51-L69]. |
| CK10 | Private and secret keys | Providers persist encoded key settings, internal | Unprotected by Keycloak for field confidentiality; CB-IAM-0775 and CB-IAM-0778 generate key material, not storage encryption [services/src/main/java/org/keycloak/keys/AbstractGeneratedRsaKeyProviderFactory.java:L116-L120] [services/src/main/java/org/keycloak/keys/AbstractGeneratedSecretKeyProviderFactory.java:L57-L62] [model/jpa/src/main/java/org/keycloak/models/jpa/RealmAdapter.java:L2182-L2196]. |
| CK11 | Private and secret keys | Rotation policy to key providers, internal | Proposed DE-11; current active and passive states establish lineage only, so the proposed rotation enforcement is unknown in the baseline [core/src/main/java/org/keycloak/crypto/KeyStatus.java:L21-L36]. |
| CK12 | Client secrets | Confidential client presents secret, EXT-03 | CB-RUN-0010 and CB-RUN-0011 cover HTTPS; credential comparison is authentication, not encryption [services/src/main/java/org/keycloak/protocol/oidc/endpoints/TokenEndpoint.java:L145-L150] [services/src/main/java/org/keycloak/authentication/authenticators/client/ClientIdAndSecretAuthenticator.java:L129-L170]. |
| CK13 | Client secrets | Stored client value to verifier, internal | Comparison can include an eligible rotated secret; field confidentiality is unprotected by Keycloak here [services/src/main/java/org/keycloak/authentication/authenticators/client/ClientIdAndSecretAuthenticator.java:L141-L167] [model/jpa/src/main/java/org/keycloak/models/jpa/ClientAdapter.java:L212-L235]. |
| CK14 | Stored personal data | User profile to persistence, internal | Unprotected by Keycloak for the profile field write; do not infer storage encryption [services/src/main/java/org/keycloak/services/resources/admin/UsersResource.java:L158-L178] [model/jpa/src/main/java/org/keycloak/models/jpa/entities/UserEntity.java:L71-L85]. |
| CK15 | User credentials, private keys, secret keys, client secrets and stored personal data | Persisted representations, including password hashes, from Keycloak to database, EXT-32 | CB-RUN-0044 and CB-RUN-0042 cover configuration and server validation; deployed TLS is unknown [quarkus/runtime/src/main/java/org/keycloak/quarkus/runtime/configuration/mappers/DatabasePropertyMappers.java:L703-L723]. |
| CK16 | Same five classes in stored form | Database engine writes to disk, outside Keycloak | At-rest confidentiality is unprotected by Keycloak; the database can supply transparent encryption but deployment use is unknown [docs/guides/server/db.adoc:L693-L703]. |

![Transport boundary and session-data paths](charts/3-dataflow-transport.svg)

| Key | Class | Initiating direction and interface | Transport and payload controls |
| -------- | ---------------- | ------------------------- | --------------------------------------------------- |
| TR01 | Identity claims, user credentials, OTP secret keys and session data | Browser into main listener, direct or passthrough EXT-01 | CB-RUN-0010 and CB-RUN-0011 for HTTPS; OTP enrollment can deliver a seed, whereas private keys are not transferred as part of TLS or passkey authentication [docs/guides/server/reverseproxy.adoc:L16-L35] [themes/src/main/resources/theme/base/login/login-config-totp.ftl:L17-L64]. |
| TR02 | Same browser-carried classes as TR01 | Browser to terminating proxy, EXT-85 | Client-facing TLS is unprotected by Keycloak; the proxy controls negotiation and the certificate [docs/guides/server/reverseproxy.adoc:L16-L28]. |
| TR03 | Same browser-carried classes as TR01 | Proxy initiates backend TLS to main listener, EXT-34 | CB-RUN-0010, CB-RUN-0011 and CB-RUN-0046 describe the separate re-encrypted hop; they say nothing about TR02 [docs/guides/server/reverseproxy.adoc:L16-L35]. |
| TR04 | Same browser-carried classes as TR01 | Proxy initiates backend HTTP to main listener, EXT-34 | Transport is unprotected by Keycloak; any signed payload retains only its separate message protection [docs/guides/server/reverseproxy.adoc:L16-L35]. |
| TR05 | User credential evidence, public certificate only | Trusted proxy forwards certificate evidence, EXT-66 on TR03 or TR04 | CB-IAM-0998 and CB-IAM-0999 describe path construction and trust where used; the forwarded header is not a handshake or private-key transfer [services/src/main/java/org/keycloak/services/x509/AbstractClientCertificateFromHttpHeadersLookup.java:L119-L136] [docs/guides/server/reverseproxy.adoc:L16-L35]. |
| TR06 | Identity claims and administered personal data where present | Administration client to main listener, EXT-61 | CB-RUN-0010 and CB-RUN-0011 for HTTPS and CB-IAM-0981 for token verification; management TLS does not apply [services/src/main/java/org/keycloak/services/resources/admin/AdminRoot.java:L68-L75, L192-L235]. |
| TR07 | Identity claims and client credential evidence | Operator initiates Admin REST, EXT-40 | CB-OPR-0003, CB-OPR-0005 and CB-OPR-0006 describe trust, TLS context and hostname policy; mutual TLS is conditional [docs/guides/operator/managing-clients.adoc:L44-L55] [operator/src/main/java/org/keycloak/operator/controllers/KeycloakClientBaseController.java:L364-L382]. |
| TR08 | None evidenced for the probe itself | Health checker to management, EXT-35 | CB-RUN-0014, CB-RUN-0016 and CB-RUN-0017 for the HTTPS variant; HTTP has no TLS protection [docs/guides/observability/health.adoc:L21-L23] [docs/guides/server/management-interface.adoc:L37-L45]. |
| TR09 | None evidenced for the scrape itself | Metrics scraper to management, EXT-36 | CB-RUN-0014, CB-RUN-0016 and CB-RUN-0017 for HTTPS; effective TLS and exposure are deployment-dependent [docs/guides/server/management-interface.adoc:L10-L20, L37-L45]. |
| TR10 | None evidenced for the probe itself | Kubelet to management, EXT-62 | CB-OPR-0012 chooses HTTPS where configured, with CB-RUN-0016 and CB-RUN-0017 on the HTTPS listener; kubelet negotiation is unknown [operator/src/main/java/org/keycloak/operator/controllers/KeycloakDeploymentDependentResource.java:L361-L398, L673-L682]. |
| TR11 | Stored personal data, session data, hashed credentials, client secrets and persisted private keys | Keycloak initiates JDBC, EXT-32 | CB-RUN-0044 and CB-RUN-0042 describe configuration and validation; outside verify-server Keycloak sets no TLS setting here, and a configured URL can take precedence, so deployed protection remains unknown [quarkus/runtime/src/main/java/org/keycloak/quarkus/runtime/configuration/mappers/DatabasePropertyMappers.java:L703-L723] [docs/guides/server/db.adoc:L693-L703] [docs/guides/server/caching.adoc:L102-L108, L276-L288]. |
| TR12 | Cluster session data | Keycloak initiates to cluster peer, EXT-41 | CB-PER-0021 for the context and CB-PER-0015, CB-PER-0016 for key and trust managers; default TLS 1.3 does not establish hybrid negotiation [docs/guides/server/caching.adoc:L274-L288]. |
| TR13 | Cluster session data | Cluster peer initiates to Keycloak, EXT-84 | CB-PER-0022 describes inbound protocol enforcement and CB-PER-0015, CB-PER-0016 cover mutual authentication; negotiated group remains unknown [model/infinispan/src/main/java/org/keycloak/spi/infinispan/impl/embedded/JGroupsConfigurator.java:L223-L235] [docs/guides/server/caching.adoc:L274-L288]. |
| TR14 | Session data and, where configured, cached login failures | Keycloak initiates to external cache, EXT-33 | CB-RUN-0004, CB-RUN-0031 and CB-PER-0024 are configurable TLS evidence, not deployment negotiation [docs/guides/server/caching.adoc:L89-L94, L185-L199]. |
| TR15 | Stored personal data and directory credentials | Keycloak to LDAP, EXT-09 | CB-IDA-0003, CB-IDA-0004 and CB-IDA-0005 apply on LDAPS or StartTLS; plain LDAP is unprotected by Keycloak at the transport layer [federation/ldap/src/main/java/org/keycloak/storage/ldap/idm/store/ldap/LDAPContextManager.java:L93-L121, L253-L263]. |
| TR16 | User credential evidence | Keycloak to Kerberos server, EXT-10 | CB-IDA-0001 records GSS authentication only; the effective encryption type is unknown [federation/kerberos/src/main/java/org/keycloak/federation/kerberos/impl/KerberosUsernamePasswordAuthenticator.java:L131-L140, L192-L203]. |
| TR17 | Stored personal data | Keycloak uses local SSSD D-Bus lookup, EXT-11 | Unprotected by Keycloak at the cryptographic layer; this is local IPC, not network TLS [federation/sssd/src/main/java/org/keycloak/federation/sssd/api/Sssd.java:L26-L38]. |
| TR18 | User credentials | Keycloak uses local PAM authentication, EXT-12 | Unprotected by Keycloak at this cryptographic boundary; do not infer off-host transmission or TLS [federation/sssd/src/main/java/org/keycloak/federation/sssd/impl/PAMAuthenticator.java:class]. |
| TR19 | Claims, session data and client credential data where configured | Keycloak initiates logout or broker origin exchanges, EXT-04, EXT-48, EXT-49, EXT-89 | CB-IAM-0678 and CB-IAM-0672 apply to HTTPS origin exchanges; EXT-04 carries a signed logout token (CB-IAM-0758), EXT-48 handles code redemption and token verification (CB-IDA-0030, CB-IDA-0031), EXT-49 fetches UserInfo, and EXT-89 sends upstream logout data [services/src/main/java/org/keycloak/protocol/oidc/OIDCLoginProtocol.java:L485-L491] [services/src/main/java/org/keycloak/broker/oidc/AbstractOAuth2IdentityProvider.java:L930-L950] [services/src/main/java/org/keycloak/broker/oidc/OIDCIdentityProvider.java:L153-L180, L396-L419]. |
| TR20 | Same classes as applicable to the origin exchange | Keycloak initiates via forward proxy, EXT-65 | CB-IAM-0678 and CB-IAM-0672 cover Keycloak's HTTPS client, not evidence that the proxy tunnels, terminates or re-encrypts a particular connection [services/src/main/java/org/keycloak/connections/httpclient/DefaultHttpClientFactory.java:L215-L256]. |
| TR21 | Client secrets | Keycloak requests mail OAuth token, EXT-28 | CB-IAM-0678 and CB-IAM-0672 cover HTTPS; effective TLS and peer support are unknown [services/src/main/java/org/keycloak/email/TokenAuthEmailAuthenticator.java:L146-L151]. |
| TR22 | Personal data in mail, and credential data where configured | Keycloak submits SMTP, EXT-27 | CB-IAM-0755 and CB-IAM-0756 configure optional TLS and trust; plaintext transport is unprotected by Keycloak [services/src/main/java/org/keycloak/email/DefaultEmailSenderProvider.java:L162-L172, L350-L357]. |
| TR23 | Security events | Keycloak pushes to receiver, EXT-15 | CB-IAM-0678 and CB-IAM-0672 cover the HTTPS variant; CB-IAM-1175 protects payload integrity without establishing TLS [ssf/transmitter/src/main/java/org/keycloak/ssf/transmitter/delivery/push/PushDeliveryService.java:class]. |
| TR24 | Security events in the response | Receiver polls Keycloak, EXT-16 | CB-RUN-0010 and CB-RUN-0011 cover listener TLS when used; CB-IAM-1175 accounts for the separate signed payload [ssf/transmitter/src/main/java/org/keycloak/ssf/transmitter/resources/SsfStreamPollResource.java:L69-L90]. |
| TR25 | Audit events where configured for export | Keycloak sends OTLP logs, EXT-63 | Deployed TLS and group are unknown; CB-RUN-0062 describes the hybrid choice only for an eligible JSSE hop [quarkus/config-api/src/main/java/org/keycloak/config/TelemetryOptions.java:L36-L53] [quarkus/runtime/src/main/java/org/keycloak/quarkus/runtime/tls/HybridKeyExchange.java:L38-L44, L85-L107]. |
| TR26 | Audit events where routed to syslog | Keycloak sends remote syslog, EXT-38 | CB-RUN-0135 and CB-RUN-0136 cover optional TLS; plain TCP and UDP provide no Keycloak TLS [quarkus/config-api/src/main/java/org/keycloak/config/LoggingOptions.java:L307-L312] [quarkus/runtime/src/main/java/org/keycloak/quarkus/runtime/configuration/mappers/LoggingPropertyMappers.java:L255-L259]. |
| TR27 | Bootstrap credentials, other Secret contents unknown | Operator initiates Kubernetes API exchange, EXT-39 | CB-OPR-0002 is credential generation, not transport protection; the API client's negotiated TLS is unknown, and mounted listener credentials do not establish it [operator/src/main/java/org/keycloak/operator/controllers/KeycloakController.java:L66-L85] [data/2-cbom.csv:CB-OPR-0002, CB-OPR-0011]. |

### Representative component and proposed proof slice

In the User interfaces domain, Admin and Account Consoles supplies the browser registration path and Realm IAM services performs the server credential check [data/3-external-interfaces.csv:EXT-02, EXT-22] [services/src/main/java/org/keycloak/authentication/requiredactions/WebAuthnRegister.java:L323-L377].
Admin and Account Consoles is the representative component; its selection is explained in [Defined scope of delivery](5-implementation-plan.md#defined-scope-of-delivery).
The traced asset is **CB-CON-0073**: an empty policy list received by the browser selects ES256 in the registration code [themes/src/main/resources/theme/base/login/resources/js/webauthnRegister.js:L78-L96] [data/2-cbom.csv:CB-CON-0073].
The design trace is CB-CON-0073 → FAM-13 → DE-10 → FR-16 → WI-110, governed by BR-F-16 [data/3-replacement-map.csv:FAM-13] [data/4-traceability.csv:FR-16] [data/5-backlog.csv:WI-110] [data/2-business-rules.csv:BR-F-16].

The proposed slice replaces the implicit ES256 fallback on the strict path with a policy-approved ML-DSA-65 offer or a clear refusal, while retaining authorized classical compatibility separately.
Verify registration and a subsequent assertion from the same approved browser and authenticator on EXT-02 and EXT-22; close with an ML-DSA-65 credential, successful signature verification, refusal of unsupported enrollment and a passing compatibility control [data/4-tests.csv:T-23, T-24].
RFC 9964's COSE registration and WebAuthn4J support do not establish browser or authenticator support, an approved FIPS operation or readiness to change the default [docs/guides/server-admin/partials/authentication/webauthn.adoc:L133-L144] [data/2-dependency-crypto.csv:DEP-046].

## Evidence appendix

Repository claims refer to commit `ce60841c614732531770409d53d214b48e085335`; each repository citation identifies a pinned path and locator.
The Technical Specification is the source for component ownership and control boundaries; the companion documents own the rules, proof of acceptance and delivery decisions.

| Technical Specification | Design use |
| ------------------------- | --------------------------------------------------------------------------- |
| Sections 2.1, 5.1.1 and 5.1.2 | Feature scope, six components, main versus management listeners and protocol enforcement points. |
| Sections 5.1.4 and 6.3.3 | External system and trust boundaries reconciled in the directional register. |
| Section 6.4.3 | Data protection, key roles and storage ownership. |
| Sections 6.6 and 8.5 | Existing test strategy and paired installation and database recovery after a schema change [docs/documentation/upgrading/topics/prep_migration.adoc:L8-L19]. |

| Source | Evidence used |
| ---------------------------------------- | ------------------------------------------------------------ |
| [Document 2](2-business-rules-and-security.md) | Current and future rule catalog and findings. |
| [Document 4](4-requirements-and-acceptance.md) | Functional parity, requirements, tests and sign-off criteria. |
| [Document 5](5-implementation-plan.md) | Work packages, sample and proposed proof slice, exception management and RSK-02. |
| [data/2-cbom.csv](data/2-cbom.csv) and [data/2-coverage.csv](data/2-coverage.csv) | Canonical asset rows, source locators, class counts, coverage and agility evidence. |
| [data/2-business-rules.csv](data/2-business-rules.csv), [data/2-dependency-crypto.csv](data/2-dependency-crypto.csv) and [data/2-findings.csv](data/2-findings.csv) | Enforcement rules, exact dependency resolutions and vulnerability evidence governing DE-14. |
| [data/3-replacement-map.csv](data/3-replacement-map.csv) and [data/3-limit-checks.csv](data/3-limit-checks.csv) | Per-family treatments and full consumer checks. |
| [data/3-external-interfaces.csv](data/3-external-interfaces.csv) | Direction, ownership, counterparty keys, capability evidence and risk joins. |
| [data/3-gap-analysis.csv](data/3-gap-analysis.csv) and [data/3-change-footprint.csv](data/3-change-footprint.csv) | Agility lineage and proposed change paths. |
| [data/4-traceability.csv](data/4-traceability.csv), [data/4-tests.csv](data/4-tests.csv) and [data/5-backlog.csv](data/5-backlog.csv) | End-to-end worked trace and proposed verification. |

| Authority or supplier | Publication and use |
| ---------------------------------------- | ------------------------------------------------------------ |
| NIST [FIPS 203](https://csrc.nist.gov/pubs/fips/203/final), [FIPS 204](https://csrc.nist.gov/pubs/fips/204/final), [FIPS 205](https://csrc.nist.gov/pubs/fips/205/final) | Final standards for ML-KEM, ML-DSA and SLH-DSA; their primitive encodings do not define application wire profiles. |
| [RFC 10024](https://www.rfc-editor.org/info/rfc10024) and [IANA TLS Parameters](https://www.iana.org/assignments/tls-parameters/tls-parameters.xhtml) | Published hybrid TLS 1.3 key agreement profile and recommended X25519MLKEM768 group; not a certificate authentication profile. |
| [RFC 9964](https://www.rfc-editor.org/info/rfc9964), [IANA JOSE](https://www.iana.org/assignments/jose/jose.xhtml), [IANA COSE](https://www.iana.org/assignments/cose/cose.xhtml) and [W3C WebAuthn](https://www.w3.org/TR/webauthn-3/) | Published ML-DSA profile for JOSE and COSE and WebAuthn's registered algorithm model; the [Document 2 Evidence appendix](2-business-rules-and-security.md#evidence-appendix) lists the JOSE registrations as standards evidence, not as Keycloak capabilities or proposed signing defaults, and notes that JOSE has no ML-KEM key management entry. |
| [RFC 9881](https://www.rfc-editor.org/info/rfc9881), [RFC 9909](https://www.rfc-editor.org/info/rfc9909) and [RFC 9935](https://www.rfc-editor.org/info/rfc9935) | Published X.509 algorithm identifiers for ML-DSA, SLH-DSA and ML-KEM respectively; identifiers do not establish TLS handshake authentication. |
| [IETF ML-DSA TLS authentication](https://datatracker.ietf.org/doc/draft-ietf-tls-mldsa/) | Not yet a published standard; code-point assignment alone does not close FAM-02 or FAM-03. |
| [IANA XML Security URIs](https://www.iana.org/assignments/xml-security-uris/xml-security-uris.xhtml) and [IETF XML Security URIs proposal](https://datatracker.ietf.org/doc/draft-eastlake-rfc9231bis-xmlsec-uris/) | The proposed PQC identifiers are not yet a published standard and do not provide an interoperable SAML profile. |
| [OpenID CAEP Interoperability Profile 1.0](https://openid.net/specs/openid-caep-interoperability-profile-1_0.html), section 2.6 | Not yet a published standard; it specifies RS256 with at least 2048-bit RSA keys. Keycloak accepts only RS256 as a receiver override [ssf/transmitter/src/main/java/org/keycloak/ssf/transmitter/stream/StreamService.java:L1245-L1255] [ssf/transmitter/src/main/java/org/keycloak/ssf/transmitter/event/SsfSignatureAlgorithms.java:L31-L38]; without an override, it uses the separately configured transmitter default without that allowlist check and falls back to RS256 if no default is configured [ssf/transmitter/src/main/java/org/keycloak/ssf/transmitter/SsfTransmitterConfig.java:L257-L268] [ssf/transmitter/src/main/java/org/keycloak/ssf/transmitter/event/SsfSignatureAlgorithms.java:L48-L64]. |
| [OpenJDK JEP 496](https://openjdk.org/jeps/496), [JEP 497](https://openjdk.org/jeps/497) and [Vert.x 4.5.36](https://raw.githubusercontent.com/eclipse-vertx/vert.x/4.5.36/src/main/asciidoc/net.adoc) | Public Java primitive and networking policy references; exact JSSE capabilities must be verified on each selected runtime. |
| [Bouncy Castle Java 1.86](https://www.bouncycastle.org/resources/new-release-bouncy-castle-java-1-86/), [Bouncy Castle FIPS](https://www.bouncycastle.org/download/bouncy-castle-java-fips/) and [NIST CMVP](https://csrc.nist.gov/projects/cryptographic-module-validation-program/certificate/4943) | The default provider's published primitives are not evidence of validated operations in the FIPS module. |
| [Santuario 3.0.6](https://github.com/apache/santuario-xml-security-java/releases/tag/xmlsec-3.0.6), [Santuario ML-DSA change](https://github.com/apache/santuario-xml-security-java/pull/651) and [WebAuthn4J 0.32.0.RELEASE](https://github.com/webauthn4j/webauthn4j/releases/tag/0.32.0.RELEASE) | Version-specific release evidence; the later Santuario change is not evidence for the pinned XML library, and WebAuthn4J support is not an authenticator capability claim. |
