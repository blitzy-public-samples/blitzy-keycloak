---
title: Keycloak post-quantum cryptography implementation plan
lang: en-US
---

## Executive summary

Deliver the migration in gates: qualify one passkey exchange, finish the representative component, then expand by domain before retiring classical defaults.
The measured baseline includes 348 PROD assets classified as quantum-vulnerable key exchange or signatures and 447 PROD assets whose algorithm or parameters are unknown [data/2-cbom.csv:row_type, scope_tag, class].
Give priority to long-lived data on exposed connections, but require qualification at the actual enforcement point before enabling a new algorithm or retiring an old one.
**Evidence limits.** Repository evidence describes shipped behavior, not deployed peer support, effective deployment policy or production performance [data/3-external-interfaces.csv:evidenced_support] [2-business-rules-and-security.md:Security and vulnerability assessment].

## Defined scope of delivery

The measured baseline is commit `ce60841c614732531770409d53d214b48e085335`: 13,692 manifest entries, 1,909,525 text newlines and 11 symbolic links, counted as entries without following their targets or adding lines [data/5-scope-census.csv:files, lines, symbolic_links].
The plan covers the six components in [Technical Specification:5.1.2] and accounts for test, documentation and governance evidence without treating those areas as delivery components.
Scope includes delivered servers, images, Operator, console bundles, clients, libraries and adapters, plus applicable fixture and release treatments [data/2-cbom.csv:scope_tag, scope_basis].
It proposes cryptographic changes and acceptance evidence; it does not implement the migration or the proof slice.

| Format group | Entries | Text newlines | Format detail |
| -------------------- | ---------: | -------------: | -------------------------------------------------------- |
| Programming language | 10,108 | 1,477,349 | Java (8,880), TSX (643), TypeScript (433), shell (66), JavaScript (63), SQL (8), batch (6), ANTLR (4), Python (2), C (1), Rego (1) and Checker Framework stub (1). |
| Configuration or data | 1,284 | 322,279 | Maven POMs (185), pnpm lockfile, XML, JSON, YAML, properties, TOML, LDIF, command and build files. |
| Template or markup | 904 | 87,860 | AsciiDoc, Markdown, FreeMarker, HTML, CSS, Mustache, Jinja and XSLT. |
| Media | 805 | 3,094 | Images and fonts, including text SVG. |
| Service descriptor | 301 | 3,842 | Service registrations classified by directory rather than suffix. |
| Key or certificate material | 146 | 2,682 | Public format evidence and container manifests; embedded material is not reproduced. |
| Other | 144 | 12,419 | 132 plain-text files, 11 symbolic links and one empty JAR. |

The format and ownership tables are measured from [data/5-scope-census.csv:unit, format_group, format, files, lines, symbolic_links].
Names determine formats for `pom.xml`, `pnpm-lock.yaml`, `Dockerfile`, `Makefile`, `CODEOWNERS`, `.gitignore`, `.gitattributes`, `.editorconfig` and the six extensionless keystores named `myks` or `keystore` [data/5-scope-census.csv:format].
Interpreter lines identify `mvnw` and `misc/scripts/kcw` as shell [mvnw:L1] [misc/scripts/kcw:L1].
Content identifies the shell hook `js/.husky/pre-commit` and JSON settings `js/apps/.prettierrc` [js/.husky/pre-commit:file] [js/apps/.prettierrc:file].
The empty JAR is `quarkus/runtime/src/test/resources/providers/some.jar` [quarkus/runtime/src/test/resources/providers/some.jar:file].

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

Class counts exclude coverage rows; the CycloneDX projection is not a second inventory [data/2-cbom.csv:row_type, class, scope_tag] [data/2-cbom.json:components].

| Domain or area | Component or census unit | Entries | Text newlines | Symbolic links |
| --------------------- | ---------------------------------------- | -----------: | --------------: | -----------: |
| Protocols and identity | Realm IAM services (IAM) | 4,921 | 609,996 | 0 |
| Server platform | Quarkus runtime (RUN) | 466 | 65,504 | 0 |
| Server platform | Persistence and cluster coordination (PER) | 1,095 | 136,757 | 0 |
| Identity integration | External identity adapters (IDA) | 282 | 42,397 | 0 |
| User interfaces | Admin and Account Consoles (CON) | 1,938 | 316,303 | 0 |
| Cluster operations | Kubernetes Operator (OPR) | 171 | 30,518 | 0 |
| Census-only | Test suites and frameworks (TSA) | 3,329 | 603,807 | 3 |
| Census-only | Documentation (DOC) | 1,196 | 82,219 | 7 |
| Census-only | Build, distribution and governance (GOV) | 294 | 22,024 | 1 |

Use the longest owned path for the census and the accountable component for asset counts [Technical Specification:5.1.2] [data/5-scope-census.csv:unit] [data/2-cbom.csv:component, accountable_component].
The documentation reactor lists its modules without this plan, and the path selectors for guide and documentation jobs name other documentation trees [docs/pom.xml:L32-L47] [.github/actions/conditional/conditions:L41-L42].
Those workflows can still start on qualifying pull requests, pushes or manual dispatches [.github/workflows/guides.yml:L3-L12] [.github/workflows/documentation.yml:L3-L12].

### Representative component

Among components with at most five distinct counted external counterparty keys, choose the one with the most PROD `Q-VULN-KX` or `Q-VULN-SIG` assets [data/2-cbom.csv:accountable_component, scope_tag, class] [data/3-external-interfaces.csv:counted, owner_components, counterparty_key].
Only if all six known counts exceed five, take the top three by those assets and choose the one with the fewest counterparties.
Break ties on the deciding count by the higher sum of known risk scores over those assets, then by component name, before assigning a rank.
If an unknown counterparty count or risk score could alter the winner or the use of the fallback, leave selection unknown until the owner, role or score evidence resolves it.
Count kinds of counterparty, not deployed instances; internal and prerequisite exchanges are not counted, and the kubelet probe role is distinct from the proxy or load balancer [data/3-external-interfaces.csv:counted, counterparty_key, EXT-34, EXT-35, EXT-62].

| Component | Counterparty kinds | PROD Q-VULN-KX | PROD Q-VULN-SIG | Combined | PROD UNKNOWN | Known risk sum | Unknown risk scores | Counted interface rows |
| ------ | -------: | -------: | -------: | ------: | --------: | -------: | --------: | ------------------------------------- |
| CON | 1 | 13 | 11 | 24 | 7 | 270 | 0 | EXT-02, EXT-93 |
| PER | 2 | 2 | 9 | 11 | 24 | 120 | 0 | EXT-32, EXT-33 |
| OPR | 1 | 0 | 0 | 0 | 13 | 0 | 0 | EXT-39 |
| IAM | 27 | 84 | 216 | 300 | 316 | 3,299 | 1 | EXT-03 to EXT-06, EXT-14 to EXT-16, EXT-19, EXT-20, EXT-22 to EXT-31, EXT-46, EXT-53 to EXT-55, EXT-58, EXT-59, EXT-61, EXT-65 to EXT-83, EXT-86, EXT-88, EXT-92, EXT-94, EXT-96 to EXT-99 |
| IDA | 11 | 2 | 6 | 8 | 19 | 135 | 0 | EXT-07 to EXT-13, EXT-17, EXT-18, EXT-21, EXT-47 to EXT-52, EXT-56, EXT-57, EXT-60, EXT-87, EXT-89 to EXT-91, EXT-95 |
| RUN | 6 | 5 | 0 | 5 | 68 | 75 | 0 | EXT-01, EXT-34 to EXT-38, EXT-62 to EXT-64 |

**Admin and Account Consoles** is the representative component: it leads the eligible set, ahead of Persistence and cluster coordination and the Kubernetes Operator [data/2-cbom.csv:accountable_component, class, risk_score] [data/3-external-interfaces.csv:EXT-02, EXT-32, EXT-33, EXT-39, EXT-93].
The distinct owner and key pairs in the register establish the counts; the unknown PROD classes are disclosed separately and do not enter the ranking [data/3-external-interfaces.csv:owner_components, counterparty_key, counted] [data/2-cbom.csv:scope_tag, class].

### Proposed proof slice

A family is eligible only when a published standard covers the protocol use and an exact resolved library version supports that use.
Rank eligible families by lowest band number, then descending known risk-score sum, fewest vulnerable PROD assets and lowest family number; put unknown bands after Band 3 and report unknown scores without summing them.
If none is eligible, propose the ranked leader with every missing profile or supporting version as a PH-1 entry gate.
If the sample is unresolved or contains no vulnerable PROD family, PH-1 requires a slice selection and M-01 closes that selection alone.

| Family in sample | Lowest band | Known risk sum | Vulnerable PROD assets | Unknown scores | Protocol and implementation evidence |
| -------------------- | -------: | ---------: | ---------: | --------: | ------------------------------------------- |
| FAM-13 WebAuthn signatures | 1 | 25 | 1 | 0 | WebAuthn Level 2 and RFC 9964; resolved WebAuthn4J 0.32.0.RELEASE ML-DSA support [data/2-dependency-crypto.csv:DEP-045, DEP-046]. |
| FAM-12 Verifiable credential signatures | 1 | 20 | 1 | 0 | A complete proof-format and wallet-verifier combination is not established [data/3-replacement-map.csv:FAM-12]. |
| FAM-04 Realm token signatures | 1 | 15 | 1 | 0 | RFC 9964 covers JOSE, but the realm signature provider is not registered [services/src/main/resources/META-INF/services/org.keycloak.crypto.SignatureProviderFactory:entries]. |
| FAM-09 SAML key transport | 2 | 130 | 13 | 0 | Requires an adopted XML Encryption method, SAML profile and release implementing them [data/3-replacement-map.csv:FAM-09]. |
| FAM-08 SAML signatures | 2 | 80 | 8 | 0 | Requires a SAML profile and supporting Santuario release [data/3-replacement-map.csv:FAM-08]. |

The proposed slice is one WebAuthn registration and sign-in with a named pilot browser and a compatible authenticator at EXT-02 and EXT-22; approval of that combination and of the non-FIPS verifier is the G1 entry condition [data/3-external-interfaces.csv:EXT-02, EXT-22] [data/5-backlog.csv:WI-075, WI-112].
Replace the implicit ES256 offer on the strict path with the realm's authorized ML-DSA-65 credential offer, or refuse registration when no approved choice is available [themes/src/main/resources/theme/base/login/resources/js/webauthnRegister.js:L78-L96] [data/5-backlog.csv:WI-110].
For M-01, require an ML-DSA-65 credential, a server-verified sign-in assertion, unsupported registration refusal paired with permitted compatibility enrollment, and complete form capacity, parity and rollback evidence [data/4-tests.csv:T-23, T-24, T-27, T-32, T-38, T-47].
The separate evidence trace starts with the first qualifying asset in the slice with a work item: **CB-CON-0073** joins FAM-13, DE-10, FR-16 and WI-110 under BR-F-16 [data/2-cbom.csv:CB-CON-0073] [data/3-replacement-map.csv:FAM-13] [3-target-design.md:High-level design] [data/4-traceability.csv:FR-16] [data/5-backlog.csv:WI-110] [data/2-business-rules.csv:BR-F-16].

## Engineering backlog

The proposed backlog contains 434 work items and 99 exception rows [data/5-backlog.csv:row_type, id].
A work item belongs to one accountable component, carries that component's size and joins the assets it treats; use a work package to coordinate related items across components [data/5-backlog.csv:component, size_class, asset_ids, work_package].
Census-area evidence follows its accountable component without increasing that component's PROD count [data/2-cbom.csv:component, accountable_component, scope_tag].
Rank by lowest asset band (Band 1: 15 to 25; Band 2: 8 to 14; Band 3: 1 to 7), descending sum of known scores and ascending ID; retain the unknown-score tally and put wholly unknown scores last [data/5-backlog.csv:priority_band, risk_score_sum, unknown_scores].

| Priority band | Work items | Exceptions |
| --- | ---: | ---: |
| 1 | 141 | 42 |
| 2 | 110 | 24 |
| 3 | 167 | 31 |
| UNKNOWN | 16 | 2 |

| Work item in rank order (selected) | Accountable component | Size | Band | Known score sum | Unknown scores | Treatment |
| ------------ | ---------- | ------- | ------: | ---------: | ---------: | -------------------------------------------- |
| WI-001 | IAM | XL | 1 | 4,867 | 33 | Reconcile final evidence and retire defaults only after coexistence and rollback checks. |
| WI-002 | RUN | L | 1 | 1,112 | 0 | Reconcile runtime evidence and close or renew exceptions. |
| WI-003 | IAM | XL | 1 | 1,033 | 0 | Migrate eligible realm token signing after WI-004. |
| WI-004 | IAM | XL | 1 | 1,033 | 0 | Qualify token signature support and request capacity. |
| WI-082 | IAM | XL | 1 | 40 | 1 | Qualify the FIPS module set and the three activation guards before WI-432. |
| WI-432 | RUN | L | 1 | 40 | 0 | Pin the qualified Bouncy Castle FIPS versions in the root build. |
| WI-110 | CON | M | 1 | 25 | 0 | Qualify the WebAuthn offer and sign-in after WI-075 and WI-112. |
| WI-433 | RUN | L | 2 | 10 | 0 | Pin the Santuario signature release after WI-024 and before WI-023. |
| WI-434 | RUN | L | 2 | 10 | 0 | Pin a compatible key-transport release after WI-156 and before WI-155, only if WI-433's release lacks the adopted method. |

The full ranking and supporting reasons are in [data/5-backlog.csv:id, depends_on].
WI-432, WI-433 and WI-434 are Quarkus runtime work in PH-5 at `pom.xml`, coordinated with the Realm IAM services qualification and registration items; a version change alone opens no protocol gate [data/5-backlog.csv:WI-082, WI-432, WI-024, WI-433, WI-023, WI-156, WI-434, WI-155] [pom.xml:L82-L85,L123].
Each PROD asset in `Q-VULN-KX`, `Q-VULN-SIG` or `CLASSICAL-WEAK` has a work item or an exception, and the work and exceptions also cover quantum-vulnerable assets in TEST, TOOLING and VENDORED [data/2-cbom.csv:row_type, scope_tag, class] [data/5-backlog.csv:row_type, asset_ids].
Every PROD `UNKNOWN` has parameter-resolution work; require dependent items to wait for the answer before applying the target [data/5-backlog.csv:asset_ids, title, depends_on].
An exception is proposed for identified assets and requires a reason, a control and its limit, an approver and a review condition; record its expiry on approval and never count it as an interoperability pass [data/5-backlog.csv:row_type, asset_ids, reason, control, control_limit, approver_role, review_condition] [4-requirements-and-acceptance.md:Acceptance criteria you sign off on].
For example, EXC-01 retains authorized classical verification keys for its listed FAM-04 assets while applications qualify; the security architecture owner reviews on capability or profile change or before expiry, and key coexistence provides no hybrid signature [data/5-backlog.csv:EXC-01].

## Effort estimation

Use the highest bracket reached by the three counts; the thresholds are proposed and size is ordinal [data/5-sizing.csv:prod_assets, external_counterparties, affected_files, size_class, deciding_count].
An unbounded required count makes the size class UNKNOWN.
The proposed footprint counts each affected source or configuration path once, not tests or documentation [data/3-change-footprint.csv:change_kind, counted, component].

| Size class | PROD assets | External counterparty kinds | Affected files |
| --- | --- | --- | --- |
| S | 0 to 10 | 0 to 1 | 0 to 10 |
| M | 11 to 50 | 2 to 5 | 11 to 50 |
| L | 51 to 200 | 6 to 20 | 51 to 200 |
| XL | Above 200 | Above 20 | Above 200 |

| Component | PROD assets | External counterparty kinds | Affected files | Size class | Deciding count |
| ------------------------------- | ----------: | -------------: | -----------: | --------- | ----------------------- |
| Quarkus runtime | 77 | 6 | 25 | L | PROD assets; counterparties |
| Realm IAM services | 802 | 27 | 131 | XL | PROD assets; counterparties |
| Persistence and cluster coordination | 46 | 2 | 8 | M | PROD assets; counterparties |
| External identity adapters | 33 | 11 | 7 | L | Counterparties |
| Admin and Account Consoles | 50 | 1 | 9 | M | PROD assets |
| Kubernetes Operator | 14 | 1 | 2 | M | PROD assets |

The allocation charges a path to the earliest phase that changes it and to the highest-ranked work item in that phase; later touches remain visible without another charge [data/5-footprint-allocation.csv:path, phase, work_item_id, charged, reason] [data/5-backlog.csv:priority_band, risk_score_sum, id].
An exception-only path with no changing item would have a single uncharged row and reason; the measured allocation of the proposed footprint has 182 charged paths and no such paths [data/5-footprint-allocation.csv:work_item_id, charged] [data/5-sizing.csv:affected_files].
In particular, `pom.xml` is charged once to WI-264 in PH-4.2, not again for WI-432, WI-433 or WI-434 in PH-5 [data/5-footprint-allocation.csv:pom.xml].

## Work breakdown structure

The table shows work item counts by package and component; IDs in parentheses identify boundary work and the backlog gives the full work item and exception breakdown [data/5-backlog.csv:component, work_package, id, row_type].

| Domain | Component | Work packages and work items | WP-10 exceptions |
| ----------------- | ------------------- | ---------------------------------------------------- | -----------: |
| Protocols and identity | IAM | WP-01: 1 (WI-075); WP-02: 73; WP-03: 49 (WI-024, WI-156); WP-04: 15 (WI-082); WP-05: 17; WP-06: 5 (WI-023, WI-155); WP-07: 5; WP-08: 35; WP-09: 15; WP-10: 1 (WI-001). | 47 |
| Server platform | RUN | WP-02: 7; WP-03: 21; WP-04: 6 (WI-432); WP-06: 2 (WI-433, WI-434); WP-08: 3; WP-09: 15 (WI-264); WP-10: 1 (WI-002). | 13 |
| Server platform | PER | WP-02: 11; WP-03: 11; WP-04: 3; WP-05: 2; WP-06: 3; WP-08: 6; WP-09: 1; WP-10: 1 (WI-150). | 12 |
| Identity integration | IDA | WP-02: 11; WP-03: 21; WP-04: 4; WP-05: 6; WP-06: 3; WP-07: 1; WP-08: 1; WP-09: 10; WP-10: 1 (WI-021). | 12 |
| User interfaces | CON | WP-01: 2 (WI-112, WI-110); WP-02: 4; WP-03: 13; WP-04: 2; WP-05: 3; WP-06: 4; WP-07: 3; WP-08: 3; WP-09: 2; WP-10: 1 (WI-014). | 10 |
| Cluster operations | OPR | WP-02: 6; WP-03: 10; WP-04: 3; WP-08: 3; WP-09: 7; WP-10: 1 (WI-036). | 5 |

## Work dependency matrix

Prerequisites identify evidence from the named packages or items, not a requirement to finish every item in a package before starting any item in another [data/5-backlog.csv:work_package, depends_on].

| Work package | Prerequisites | Reason | Milestone fed |
| ---------------------- | --------------------------- | -------------------------------------- | ------------- |
| WP-01 WebAuthn pilot | G1; WI-075 and WI-112 before WI-110 | Require an authorized offer and verifier before assessing the console path. | M-01 |
| WP-02 Parameter resolution | CBOM and accountable owner | Resolve cryptographic parameters before applying the family target. | M-02 and M-04 to M-07 |
| WP-03 Gate qualification | WP-01 and WP-02 where joined | Carry pilot evidence into WI-074 and resolved parameter evidence into the applicable profile, provider and peer gates. | M-02 to M-08 |
| WP-04 Transport, certificates and FIPS | WP-02 and WP-03; WI-082 before WI-432 | Qualify the exact Bouncy Castle FIPS set before pinning it; validate guards and each trust hop independently. | M-03, M-05 and M-08 |
| WP-05 JOSE and tokens | WP-02 and WP-03 | Resolve selected algorithms, qualify signer and verifier support, then register and verify complete messages. | M-03, M-04 and M-08 |
| WP-06 SAML and directories | WP-03; WI-024 before WI-433 before WI-023; WI-156 before WI-434 before WI-155 | Adopt published profiles and qualify Santuario before changing build or protocol registrations; reuse the signature release if it already supports key transport. | M-03, M-06 and M-08 |
| WP-07 Credentials and wallets | WP-03 | Qualify each credential format and wallet or authenticator before enablement. | M-03, M-04 and M-08 |
| WP-08 Keys, parameters and shared policy | WP-02 and WP-03 | Require known parameters, supported custody and verified old-key reads. | M-03, M-05 and M-08 |
| WP-09 Fixtures and release | WP-03 where joined | Migrate exercised fixtures and establish acceptance by the relevant release consumer. | M-03 to M-08 |
| WP-10 Retirement and closing evidence | M-08 and applicable closures from WP-01 to WP-09 | Reconcile final acceptance and review every exception before disabling classical defaults. | M-09 |

## Implementation sequencing

Assign an item to the first matching phase in this precedence: PH-6, PH-1, PH-2, PH-3, PH-5, PH-4.n; execute the phases in number order [data/5-backlog.csv:phase, family_ids, depends_on].
Promote only a blocking prerequisite as its own earlier work item, as with the pilot-only IAM verifier WI-075 in WP-01 [data/5-backlog.csv:WI-075, WI-110, WI-112].
PH-2 takes the sample's other Band 1 and unresolved parameter items; PH-3 takes its remaining migration, while PH-5 reserves out-of-sample certificate, custody and external interoperability work [data/5-backlog.csv:phase, priority_band, family_ids].

The wave order uses the descending sum of known risk scores over all PROD assets in each out-of-sample domain, with unknown scores reported, wholly unknown domains last and ties ordered by name [data/2-cbom.csv:domain, scope_tag, risk_score].

| Domain | Known PROD risk sum | Unknown scores | Assignment |
| --- | ---: | ---: | --- |
| Protocols and identity | 8,247 | 37 | PH-4.1 |
| Server platform | 1,656 | 0 | PH-4.2 |
| Identity integration | 482 | 0 | PH-4.3 |
| Cluster operations | 200 | 0 | PH-4.4 |
| User interfaces | 598 | 0 | PH-1 to PH-3 sample; not ranked as an outside wave. |

![Proposed phase sequence, with solid arrows for phase order and dotted arrows for additional wave prerequisites, not parallel phases.](charts/5-phase-sequence.svg)

| Phase | Entry gate | Milestone, exit gate and closing evidence |
| --------------------- | ---------------------------------- | --------------------------------------------- |
| PH-1 Proof slice | G1: Qualify pilot peer and verifier; WI-075 and WI-112 precede WI-110. | M-01: Record ML-DSA-65 registration, server-verified assertion, paired refusal and compatibility, capacity, parity and rollback for the pilot (AC-04, AC-05, AC-09, AC-10). |
| PH-2 Sample first pass | G2: Record proof-slice evidence; WI-112 precedes WI-074. | M-02: Record Band 1 and unknown-parameter dispositions, with gated items and approved exceptions distinguished from changes that passed (AC-01, AC-03, AC-08). |
| PH-3 Sample remainder | G3: Record first-pass dispositions; WI-137 precedes WI-285. | M-03: Record sample parity, capacity and rollback evidence, and resolve or scope open gates (AC-04, AC-05, AC-09, AC-10). |
| PH-4.1 Protocols and identity | G4.1: Record sample parity and rollback evidence. | M-04: Record protocol and credential treatments, complete-message evidence and prerequisites for PH-5 (AC-01, AC-03, AC-05, AC-08). |
| PH-4.2 Server platform | G4.2: Record protocols and identity wave evidence. | M-05: Record runtime, persistence and cluster treatments, agreed compatibility and release prerequisites and rollback evidence (AC-01, AC-02, AC-08, AC-10). |
| PH-4.3 Identity integration | G4.3: Record server platform wave evidence. | M-06: Record directory and broker treatments and partner gate evidence, separating each exchange direction (AC-03, AC-04, AC-08, AC-09). |
| PH-4.4 Cluster operations | G4.4: Record identity integration wave evidence. | M-07: Record Operator treatments and certificate and Kubernetes prerequisites, even where no new path is charged (AC-03, AC-04, AC-10). |
| PH-5 Cross-cutting | G5: Use wave evidence and verify family gates; execute the managed FIPS and Santuario version chains in the work dependency matrix. | M-08: Record profile, provider, certificate, custody, capacity and per-peer evidence; open gates are not passed (AC-04, AC-05, AC-08, AC-10). |
| PH-6 Completion | G6: Check coexistence and rollback before retirement. | M-09 / G7: Close or renew scoped exceptions; reconcile the final CBOM, reached agility, capacity, parity and retirement evidence without converting exceptions to interoperability passes (AC-01 to AC-10). |

The backlog supplies these direct wave prerequisites for PH-5; the first item in each pair precedes the second [data/5-backlog.csv:phase, depends_on].

| Wave | Prerequisite pairs into PH-5 |
| ------------------ | ---------------------------------------------------------------------------------- |
| PH-4.1 | WI-035 to WI-004; WI-043 to WI-006; WI-034 to WI-010; WI-038 to WI-013; WI-163 to WI-024; WI-089 to WI-033; WI-044 to WI-040; WI-113 to WI-042; WI-133 to WI-056; WI-114 to WI-081; WI-425 to WI-082; WI-237 and WI-261 to WI-152; WI-184 to WI-156; WI-185 to WI-160; WI-238 to WI-181. |
| PH-4.2 | WI-031 and WI-098 to WI-016; WI-179 to WI-173; WI-275 to WI-236; WI-299 to WI-260; WI-355 to WI-287. |
| PH-4.3 | WI-054 to WI-049; WI-135 to WI-059; WI-241 to WI-064; WI-090 to WI-070; WI-134 to WI-097; WI-250 to WI-175. |
| PH-4.4 | WI-115 to WI-109; WI-326 to WI-286. |

These milestones record evidence for the applicable subset, not approval of the final system; the acceptance population and thresholds are in [4-requirements-and-acceptance.md:Acceptance criteria you sign off on] and the requirement-to-test links are in [data/4-traceability.csv:acceptance_ids, test_ids].

## Codebase boundary and benchmark

Compare the two approaches against the same proposed footprint, phase order and acceptance evidence.
A file charged once is the unit of extrapolation, not a productivity benchmark.

| Constraint or benchmark | Specification and extrapolation implication |
| ------------------------- | --------------------------------------------------------------------------- |
| Codebase and data estate | See [Defined scope of delivery](#defined-scope-of-delivery) for the measured estate and the delivery boundaries. |
| Benchmark | Use a separate authorized record for each approach with comparable cryptography replacement, languages and file unit; apply only the parallelism shown by the record [data/5-schedule-basis.csv:SB-001 to SB-010]. |
| Target technical stack | Proposed Java and Quarkus provider, registry and policy layers; JavaScript console changes; protocol and custody changes through the existing interfaces [3-target-design.md:Target-state architecture]. |
| Codebase scope boundary | P1: 1, P2: 8, P3: 31, P4: 142; total: 182 proposed charged files shared by both approaches [data/5-schedule-basis.csv:SB-011 to SB-015]. |
| Throughput and velocity basis | For both approaches, person-hours per affected file: to be verified; one-stream elapsed time per affected file: to be verified; demonstrated parallel streams: to be verified; productive hours per person per elapsed hour: to be verified; effort split by role: to be verified [data/5-schedule-basis.csv:SB-001 to SB-010]. |

Phase person-hours are the per-file effort multiplied by that phase's charged files.
Phase elapsed time is the one-stream elapsed time per file multiplied by those files and divided by supported streams; milestone finishes sum elapsed phase values in order.
Staffing divides phase person-hours by the product of phase elapsed time and productive hours per person, and peak staffing is the maximum across phases, not across rollup averages.
A phase without charged files is not evidence that it needs no staff [data/5-schedule-basis.csv:SB-016 to SB-045].

## Without Blitzy roadmap (traditional GSI delivery)

A traditional global systems integrator performs the repository analysis, design, implementation and independent verification through specialist engineering teams.
Treat this as traditional delivery without AI acceleration and compare the same exit evidence, not just implementation throughput.

The sequence runs from pilot to representative component, then domain waves and cross-cutting completion.
Use dedicated review at each protocol boundary before enabling the new algorithm for a peer.

- Protocol profiles and provider releases must support the complete exchange, not just the primitive.
- Engineers must qualify each peer direction and measure the whole wire message through every intermediary.
- Key, certificate and storage changes require coexistence and proven rollback before retirement.

### Phased codebase schedule and sizing

The values are the elapsed, staffing and effort rows in [data/5-schedule-basis.csv:SB-016 to SB-030].

| Phase | Timeline with staffing | Person-hours | Engineering deliverable |
| ---------------------- | --------------------------- | -------------- | ------------------------------------- |
| P1 Proof slice | Elapsed: to be verified; staffing: to be verified | to be verified | PH-1 through M-01: pilot enrollment, assertion and refusal evidence. |
| P2 Representative component | Elapsed: to be verified; staffing: to be verified | to be verified | PH-2 and PH-3 through M-03: console policy, capacity, parity and rollback. |
| P3 Domain waves | Elapsed: to be verified; staffing: to be verified | to be verified | PH-4.1 to PH-4.4 through M-07: component treatments and partner gates. |
| P4 Cross-cutting and completion | Elapsed: to be verified; staffing: to be verified | to be verified | PH-5 and PH-6 through M-09: joint migration, defaults and final reconciliation. |
| Total | Elapsed: to be verified; peak staffing: to be verified | to be verified | Full codebase through M-09. |

## Blitzy transformation roadmap

- Apply the approach's own comparable measured effort and elapsed values only to the shared charged footprint; never multiply size classes.
- Model parallel streams only at the demonstrated concurrency, with sequential phase gates and no implied overlap from prerequisites.
- Keep human sign-off on provider, compatibility, capacity and rollback evidence; no difference in release criteria between approaches.

### Phased codebase schedule and sizing

The values are the elapsed, staffing and effort rows in [data/5-schedule-basis.csv:SB-031 to SB-045].

| Phase | Timeline with staffing | Person-hours | Execution and verification |
| ---------------------- | --------------------------- | -------------- | ------------------------------------- |
| P1 Proof slice | Elapsed: to be verified; staffing: to be verified | to be verified | PH-1 through M-01: isolate the WebAuthn policy change and verify the pilot contract. |
| P2 Representative component | Elapsed: to be verified; staffing: to be verified | to be verified | PH-2 and PH-3 through M-03: apply dispositions and verify console parity and rollback. |
| P3 Domain waves | Elapsed: to be verified; staffing: to be verified | to be verified | PH-4.1 to PH-4.4 through M-07: migrate domain work and capture prerequisites. |
| P4 Cross-cutting and completion | Elapsed: to be verified; staffing: to be verified | to be verified | PH-5 and PH-6 through M-09: verify trust and peer gates, retire defaults and reconcile. |
| Total | Elapsed: to be verified; peak staffing: to be verified | to be verified | Full codebase through M-09 against the same acceptance evidence. |

### Program milestones by sequence step

Dashed sequence spans denote phases that are conditional on a gate, not missing positions or parallel work [data/5-schedule-basis.csv:Milestone sequence].

![Ordinal phase spans and milestone diamonds from M-01 through M-09.](charts/5-milestone-sequence.svg)

| Milestone | Step start | Step end | Rollup | Domain | Conditional span |
| --- | ---: | ---: | --- | --- | --- |
| M-01 | 1 | 1 | P1 | User interfaces | Yes |
| M-02 | 2 | 2 | P2 | User interfaces | Yes |
| M-03 | 3 | 3 | P2 | User interfaces | Yes |
| M-04 | 4 | 4 | P3 | Protocols and identity | Yes |
| M-05 | 5 | 5 | P3 | Server platform | Yes |
| M-06 | 6 | 6 | P3 | Identity integration | Yes |
| M-07 | 7 | 7 | P3 | Cluster operations | Yes |
| M-08 | 8 | 8 | P4 | None | Yes |
| M-09 | 9 | 9 | P4 | None | No |

### Milestone catalog

| ID | Step | Workstream | With Blitzy | Without Blitzy | Exit criterion |
| --------- | ------: | ------------------- | -------------- | -------------- | ------------------------------------- |
| M-01 | 1 | Proof slice | to be verified | to be verified | Qualify the proposed pilot browser, authenticator and verifier; record enrollment, verified assertion, refusal and compatibility, capacity, parity and rollback. |
| M-02 | 2 | Sample first pass | to be verified | to be verified | Record first-pass dispositions and remaining scoped gates. |
| M-03 | 3 | Sample remainder | to be verified | to be verified | Close the first project with sample parity, capacity and rollback evidence. |
| M-04 | 4 | Protocols and identity | to be verified | to be verified | Record work dispositions and protocol and credential prerequisites. |
| M-05 | 5 | Server platform | to be verified | to be verified | Record work dispositions and runtime, cluster and release prerequisites. |
| M-06 | 6 | Identity integration | to be verified | to be verified | Record work dispositions and directory and broker peer prerequisites. |
| M-07 | 7 | Cluster operations | to be verified | to be verified | Record work dispositions and Operator prerequisites. |
| M-08 | 8 | Cross-cutting | to be verified | to be verified | Record profile, provider, certificate, custody, capacity and per-peer outcomes without passing open gates. |
| M-09 | 9 | Completion | to be verified | to be verified | Close the full codebase with final CBOM, agility, capacity, parity and retirement evidence; close or renew scoped exceptions. |

### Milestone finish comparison

The two finish columns of the milestone catalog are the data for this chart [data/5-schedule-basis.csv:Milestone finish comparison].

![Milestone finish comparison with and without Blitzy, with unknown finishes labeled to be verified and no bars.](charts/5-milestone-finish.svg)

### Person-hours for sized codebase work

Sized work uses charged files only; smaller phases repeat the same phase totals and do not add to them.
The technical-governance panel shows WP-03 and WP-10 work separately and does not add it to sized engineering hours [data/5-schedule-basis.csv:Person-hours by phase and domain, Smaller phases, Technical governance].
The symbol `*` marks a conditional row in the chart and tables.

![Person-hours by phase and domain with detail panels for smaller phases and technical governance.](charts/5-person-hours.svg)

#### Person-hours by phase and domain

| Milestone and scope | Without Blitzy | With Blitzy |
| --- | --- | --- |
| M-01\* / User interfaces | to be verified | to be verified |
| M-01\* / Protocols and identity | to be verified | to be verified |
| M-02\* / User interfaces | to be verified | to be verified |
| M-03\* / User interfaces | to be verified | to be verified |
| M-04\* / Protocols and identity | to be verified | to be verified |
| M-05\* / Server platform | to be verified | to be verified |
| M-06\* / Identity integration | to be verified | to be verified |
| M-07\* / Cluster operations | to be verified | to be verified |
| M-08\* / Cluster operations | to be verified | to be verified |
| M-08\* / Identity integration | to be verified | to be verified |
| M-08\* / Protocols and identity | to be verified | to be verified |
| M-08\* / Server platform | to be verified | to be verified |
| M-09 / Cluster operations | to be verified | to be verified |
| M-09 / Identity integration | to be verified | to be verified |
| M-09 / Protocols and identity | to be verified | to be verified |
| M-09 / Server platform | to be verified | to be verified |
| M-09 / User interfaces | to be verified | to be verified |

#### Smaller phases

| Milestone and scope | Without Blitzy | With Blitzy |
| --- | --- | --- |
| M-01\* | to be verified | to be verified |
| M-02\* | to be verified | to be verified |
| M-03\* | to be verified | to be verified |
| M-05\* | to be verified | to be verified |
| M-06\* | to be verified | to be verified |
| M-07\* | to be verified | to be verified |
| M-09 | to be verified | to be verified |

#### Technical governance

| Milestone and scope | Without Blitzy | With Blitzy |
| --- | --- | --- |
| M-02\* / WP-03 | to be verified | to be verified |
| M-03\* / WP-03 | to be verified | to be verified |
| M-04\* / WP-03 | to be verified | to be verified |
| M-05\* / WP-03 | to be verified | to be verified |
| M-06\* / WP-03 | to be verified | to be verified |
| M-07\* / WP-03 | to be verified | to be verified |
| M-08\* / WP-03 | to be verified | to be verified |
| M-09 / WP-10 | to be verified | to be verified |

### Quantitative comparison summary

Net compression is one minus the value with Blitzy divided by the value without, for the same measure and the same files and only where both are resolved and the denominator is nonzero [data/5-schedule-basis.csv:SB-154 to SB-168].

| Metric | Without | With | Net compression |
| --- | --- | --- | --- |
| Benchmark slice | to be verified | to be verified | to be verified |
| First project | to be verified | to be verified | to be verified |
| Full codebase | to be verified | to be verified | to be verified |
| Total sized engineering hours | to be verified | to be verified | to be verified |
| Peak engineering staffing | to be verified | to be verified | to be verified |

## First project scope

The proposed first project covers P1 and P2, nine distinct charged files, and closes at M-03; it does not include any domain wave [data/5-schedule-basis.csv:SB-169].
Limit the pilot to the selected browser, authenticator and verifier, then extend the console work only after its applicable profile, compatibility and rollback gates are verified.

| Proposed step | Work and evidence |
| ------------------- | --------------------------------------------------------------------------------- |
| **Analyze** | Join FAM-13 and the console CBOM to the user-visible offer, browser boundary and stored credential; qualify WI-075 and WI-112. |
| **Build** | WI-110 proposes strict policy-driven enrollment and sign-in with the approved peer; retain a distinct, explicitly configured compatibility offer. |
| **Close parity** | At M-01, record positive, refusal, capacity and rollback evidence for the slice; at M-03, record parity and dispositions for the full representative component. |

### Building-block view

| Block | Responsibility | Dependencies |
| ---------------------- | ----------------------------------------- | ------------------------------------- |
| Console registration and sign-in pages | Forward the authorized COSE offer, display a refusal when the approved choice is unavailable and preserve authorized sign-in. | EXT-02, browser WebAuthn API, realm policy, T-23 and T-24. |
| Realm WebAuthn policy | Supply runtime algorithm choice for strict and permitted compatibility enrollment without changing the optimized provider build. | DE-03, DE-10, provider capability and the realm's approved list. |
| Pilot IAM verifier | Record the credential key and verify subsequent assertions with its assigned algorithm; do not infer approval from library support. | EXT-22, WI-075, WebAuthn4J 0.32.0.RELEASE and approved provider evidence from T-27. |
| Verification and rollback | Capture encoded form fit, positive and negative parity and continued use of already approved credentials. | FR-16, T-23, T-24, T-32, T-38 and T-47. |

### Provided and required interface contracts

| Interface | Contract | Provided by | Required by |
| ---------------------- | -------------------------------------------- | ----------------- | ----------------- |
| Algorithm offer | Only configured, supported COSE choices are offered; a strict empty or unsupported offer is refused, not silently replaced by ES256. | Realm policy and registration template | Console registration flow |
| EXT-02 browser credential API | Forward the authorized offer and return the selected credential or a clear refusal. | Qualified browser | Console pages |
| EXT-22 authenticator exchange | Return an ML-DSA-65 credential and a signature for the corresponding assertion; preserve separate authorized classical compatibility behavior. | Qualified authenticator through the browser | Pilot IAM verifier |
| Verification result | Provide an auditable pass or refusal at the verifier; check full form encoding independently. | IAM verifier and verification engineering | Pilot sign-off and sample rollout |

### Verification pod sizing

Apply each authorized role share to the sum of P1 and P2 person-hours, then divide by elapsed time through M-03 and productive hours per person to obtain average full-time equivalents [data/5-schedule-basis.csv:SB-170 to SB-179].

| Role | Full-time equivalents | Person-hours | Responsibility |
| ------------------------- | --------------- | --------------- | --------------------------------------------- |
| Security architecture | to be verified | to be verified | Own algorithm policy, capability gates and exception decisions. |
| Console engineering | to be verified | to be verified | Own registration, sign-in and user-visible parity. |
| IAM and provider engineering | to be verified | to be verified | Qualify the pilot verifier, provider and configuration contracts. |
| Verification engineering | to be verified | to be verified | Collect interoperability, capacity, refusal, parity and rollback evidence. |
| Verification pod total | to be verified | to be verified | Close first-project evidence through M-03. |

### Architecture decision records

| ADR identifier and title | Decision | Considered alternatives | Technical consequence |
| ------------------------ | ------------------------- | ----------------------- | ---------------------------- |
| ADR-01 Policy controls the offer | Refuse an unsupported strict offer and make compatibility explicit. | Retain implicit ES256 fallback or require PQC for all peers immediately. | No hidden algorithm selection; verify refusal and approved compatibility independently. |
| ADR-02 Qualify one verifier first | Use a named non-FIPS pilot combination with a verified provider. | Promote the default across realms or infer approval from an installed library. | M-01 applies only to the qualified peers, policy and verifier. |
| ADR-03 Separate old and new credentials | Keep authorized enrolled credentials usable until compatible replacement and rollback are verified. | Re-enroll every credential at cutover or treat concurrent credentials as one hybrid signature. | Controlled rollback preserves sign-in without widening strict enrollment. |

## Migration strategy

Qualify each exchange in [data/3-external-interfaces.csv:interface_id, direction, required_capability], with a named owner, peer role, version and topology, current and proposed algorithms, complete-message limit, verification criteria and rollback route.
Notify partner and operations owners before activating or retiring a profile; share the proposed capability, compatibility criteria, test plan and reversal procedure, then record the results by exchange and peer.
Canary on scoped policy, compare functional parity and preserve a known-good route before moving peers to strict settings.
An unknown deployment combination stays behind its gate or an authorized, expiring exception; record residual risk and never mark it as passed.

| Exchange or boundary | Proposed coexistence and enablement | Notice, verification and rollback |
| -------------------- | ----------------------------------------- | --------------------------------------- |
| Main listener, proxy, management and probes | Use hybrid TLS where qualified; isolate classical-only peers on a separate approved process or terminating proxy route, and keep management distinct from administration [data/3-external-interfaces.csv:EXT-01, EXT-34, EXT-35, EXT-36, EXT-62] [Technical Specification:5.1.1]. | Notify platform and probe owners; test each TLS hop and restore the prior listener or proxy route on failure without changing another hop. |
| Outbound HTTP, LDAP, JDBC, SMTP, cache, telemetry, logs and Kubernetes API | Select runtime/provider and peer-compatible TLS independently of the inbound listener, including client protocol and trust; retain classical access only on approved scoped routes [data/3-external-interfaces.csv:EXT-07, EXT-09, EXT-27, EXT-32, EXT-33, EXT-37, EXT-38, EXT-39]. | Notify the outbound service owner, test the actual stack and trust path, and restore the approved route, listener or outbound configuration separately. |
| OIDC, OAuth, broker signatures and encrypted tokens | Publish old and new eligible public keys together during rotation, expose supported algorithms through discovery, and choose the permitted signing and decryption profile per realm, client or provider; do not substitute a bare ML-KEM primitive for a JOSE key-management profile [data/3-replacement-map.csv:FAM-04, FAM-05, FAM-06, FAM-14, FAM-15]. | Notify relying parties and brokers of key IDs, encoding and claims compatibility; rehearse restoration of the prior issuer or verifier setting while retaining old keys. |
| SAML, security event receivers and wallets | Stage policy and peer support by binding, direction and proof format; hold SAML, CAEP and unqualified wallet changes behind their specific gates [data/3-replacement-map.csv:FAM-08, FAM-09, FAM-11, FAM-12]. | Confirm signed or encrypted messages reach the actual consumer, including SD-JWT and mdoc cases; revert metadata, accepted profile and routing without dropping authorized in-flight reads. |
| Passkeys, OTP and password credentials | Offer approved new choices for new enrollment, preserve existing authorized credentials during coexistence and rehash passwords only on successful authentication [data/3-replacement-map.csv:FAM-13, FAM-18, FAM-19]. | Notify browser, authenticator and user-support owners; test compatible enrollment and refusal separately; restore approved policy and preserve credential state. |
| Cluster, Operator-to-server and custody | Stage trust, rollout and rotation across peers, verifying authenticated membership and separate Keycloak hops; back up key and secret stores before changing format [data/3-external-interfaces.csv:EXT-40, EXT-41] [data/3-replacement-map.csv:FAM-03, FAM-21]. | Notify node, Operator and backup owners; verify old and new reads and rehearse paired recovery; do not remove the last authorized key or trust anchor. |

Current named TLS groups are process-wide and an explicitly set list takes precedence [quarkus/runtime/src/main/java/org/keycloak/quarkus/runtime/tls/HybridKeyExchange.java:L96-L107].
Strict inbound today requires TLS 1.3 only on the listener and a group list without classical groups; strict outbound requires the same kind of list and TLS 1.3 only on the client side, independently of listener settings [docs/guides/server/post-quantum-cryptography.adoc:L81-L93].
If a proxy terminates TLS, its peer-facing group policy does not establish the Keycloak-hop result; verify termination, passthrough and re-encryption as separate cases [docs/guides/server/reverseproxy.adoc:L16-L32] [data/4-tests.csv:T-08].
The proposed per-listener and per-client TLS group controls do not follow from request-time realm or client algorithm selection [3-target-design.md:Target-state architecture].

### Inbound application and broker cutover

Notify the registered role for each row below even when several exchanges share a counterparty key, and check the direct listener and proxy separately before switching policy [data/3-external-interfaces.csv:EXT-94 to EXT-99] [data/3-limit-checks.csv:consumer, interface_ids].

| Exchange | Required coexistence and partner test | Rollback checkpoint |
| ----------------- | ----------------------------------------------------- | ------------------------------ |
| EXT-94 Token revocation | Application clients demonstrate authorized client authentication and revocation of an old and a new token; verify any required DPoP or mutual TLS binding and encoded form size [services/src/main/java/org/keycloak/protocol/oidc/endpoints/TokenRevocationEndpoint.java:L187-L229] [data/3-external-interfaces.csv:EXT-94]. | Restore prior approved client policy and key acceptance without disabling binding enforcement. |
| EXT-95 Broker token retrieval | Application and broker owners qualify both registered retrieval forms separately, including signed client assertion for the configured POST method and independent access-token and DPoP handling [services/src/main/java/org/keycloak/services/resources/IdentityBrokerService.java:L304-L316,L331-L362,L439-L455] [data/3-external-interfaces.csv:EXT-95]. | Restore the prior approved route and verifier policy; preserve stored upstream tokens and do not widen authorization. |
| EXT-96 RP-initiated logout | Relying parties verify optional `id_token_hint` in GET and POST with old and new signature acceptance during overlap; check complete query and form boundaries [services/src/main/java/org/keycloak/protocol/oidc/endpoints/LogoutEndpoint.java:L171-L225,L389-L407]. | Restore the approved hint verification policy and retained verification keys. |
| EXT-97 Device authorization | Device client owners verify configured authentication, request object validation and the device code response independently of polling; retain the approved existing profile until the replacement qualifies [services/src/main/java/org/keycloak/protocol/oidc/grants/device/endpoints/DeviceEndpoint.java:L119-L135,L184-L216,L390-L402] [data/3-external-interfaces.csv:EXT-97]. | Restore client authentication and request-object settings without changing the polling contract. |
| EXT-98 Token-based logout | Application clients check form-based refresh or offline token logout, signed client authentication when configured and the required client certificate binding [services/src/main/java/org/keycloak/protocol/oidc/endpoints/LogoutEndpoint.java:L389-L407,L568-L612] [data/3-external-interfaces.csv:EXT-98]. | Restore the prior authorized client and verifier settings with old token reads intact. |
| EXT-99 Inbound back-channel logout | Upstream identity providers verify signed `logout_token` acceptance under the approved issuer key schedule, the complete POST and correct session termination [services/src/main/java/org/keycloak/protocol/oidc/endpoints/LogoutEndpoint.java:L640-L681] [services/src/main/java/org/keycloak/broker/oidc/OIDCIdentityProvider.java:L712-L725]. | Restore old approved issuer keys, never an unsigned acceptance path. |

Before each cutover, retain the prior application, configuration, keys and trust material under access control, with a verified recovery point.
Roll back a compatible wire or setting change by restoring the previously approved route, algorithm and key reads; verify restored client and server behavior before resuming traffic.
If schema migration occurred, restore the old installation first, then its matching database backup, and verify both together before reopening service [docs/documentation/upgrading/topics/prep_migration.adoc:L8-L19] [Technical Specification:8.5].

## Master test strategy

Use [data/4-tests.csv:test_id, type, expected_result, enforcement_boundary] and [data/4-traceability.csv:requirement_id, test_ids, acceptance_ids] to retain evidence per test, requirement, exchange and enforcing layer.
Use the same runtime, provider, peer, workload and measurement method for the classical control and proposed mode; report performance as their ratio from the same run, with the measure and direction stated [data/4-tests.csv:T-09, T-16].

| Test family | Coverage and acceptance evidence |
| ----------------------- | ----------------------------------------------------------------------------- |
| Unit | T-01 to T-03, T-27 to T-31 and T-43 to T-44: provider availability, algorithm registry versus policy, settings-only selection, password and OTP policy, custody, minimum parameters and identifiers. |
| Interoperability | T-04, T-06 to T-08, T-10, T-12 to T-14, T-17 to T-26 and T-55: dispositions per exchange, key rotation, peer directions, hybrid transport, signatures, encryption, wallet and passkey behavior; a scoped exception is not a pass. |
| Performance | T-09 and T-16: compare full handshake, signing and verification performance to the same-run classical baseline and capture full encoded sizes by protocol and peer. |
| Complete-message capacity | T-33 through T-42: TLS handshakes, certificates, signed tokens and logout variants, client assertions, JWE, SAML, WebAuthn forms, storage, SD-JWT, mdoc and DPoP; a listener example does not establish any downstream proxy or application fit. |
| Negative and rollback | T-03, T-05, T-11, T-15, T-24, T-27, T-28 and T-32: refused algorithm, peer, chain, credential or exception at the specific boundary, plus settings and schema rollback on applicable paths. |
| Closing reconciliation | T-47 and T-48: parity and intended changes, final classifications, permitted exceptions, and actual agility and rotation evidence. |

| Refusal boundary | Required negative and paired compatible behavior |
| ------------------------- | --------------------------------------------------------------------------- |
| Inbound main or management listener | With TLS 1.3 only and an approved hybrid-only list, a classical-only peer must not negotiate that hop (T-05); a qualified hybrid peer passes there, and an authorized classical peer passes only on the separate compatible route (T-04 and T-06). |
| Outbound client | Require TLS 1.3 and hybrid groups at the outbound client boundary (T-07); permit classical on a separately authorized route only, and do not count a listener setting as evidence. |
| Terminating proxy | Refuse a classical-only peer under strict edge policy; on an authorized compatible route confirm edge acceptance and separately test the Keycloak hop (T-08). |
| Request-time signer, verifier or authenticator | Refuse disallowed algorithms and unsupported WebAuthn registration; pair with an approved peer or compatible credential and validate size and rollback (T-02, T-03, T-14, T-15, T-23, T-24, T-32 and T-38). |
| Provider startup and trust validation | Refuse unsupported FIPS combinations or invalid chains at startup or verification respectively; match with a supported provider mode and a valid chain, never a bypass (T-01, T-10, T-11 and T-27). |

For revocation, broker retrieval, both application logout variants, device authorization and inbound back-channel logout, test each complete form or query and independent headers with DPoP where applicable (T-34 to T-36 and T-42, T-52 and T-55) [data/3-external-interfaces.csv:EXT-94 to EXT-99] [data/4-tests.csv:interface_ids].
For credential proof capacity, record the direct API limit, every proxy limit and the actual wallet or protected-API result independently; deployed fit remains unknown without that evidence [data/3-limit-checks.csv:consumer, fit] [data/4-tests.csv:T-40, T-41, T-42, T-52].
The existing dedicated hybrid fork is selected in CI on Java 27, pins X25519MLKEM768 and currently selects LDAP coverage [.github/workflows/ci.yml:L353-L357] [tests/base/src/test/java/org/keycloak/tests/suites/HybridKeyExchangeTestSuite.java:L8-L17].
FIPS jobs use Java 25 in containers and select strict and non-strict verification configurations, with test suites covering mutual TLS, X.509, keystores and sign-in [.github/workflows/ci.yml:L951-L997] [.github/scripts/run-fips-ut.sh:L3-L24,L29] [.github/scripts/run-fips-it.sh:L4-L17,L25-L30,L54-L61] [tests/base/src/test/java/org/keycloak/tests/suites/FipsStrictTestSuite.java:L31-L54] [tests/base/src/test/java/org/keycloak/tests/suites/FipsNonStrictTestSuite.java:L31-L54].
Extend those suites rather than treating their configuration as production qualification or proof-slice results.

Use the sign-off populations and thresholds below [4-requirements-and-acceptance.md:Acceptance criteria you sign off on].

| Criterion | Final evidence required |
| -------------- | -------------------------------------------------------------------------------------- |
| AC-01 | Zero PROD quantum-vulnerable assets without an approved active exception; reconcile assets and dispositions with T-48. |
| AC-02 | Zero TEST, TOOLING or VENDORED quantum-vulnerable assets without an approved active exception; reconcile migrated fixture, release and vendor records with T-48. |
| AC-03 | Zero PROD weak or unknown assets without an approved active exception; provide resolution work for every PROD UNKNOWN and disposition evidence from T-48. |
| AC-04 | A recorded pass per distinct counted counterparty key covering applicable exchanges; use T-55 for the 42 keys in the baseline, not uncounted internal or prerequisite rows [data/3-external-interfaces.csv:counted, counterparty_key]. |
| AC-05 | All 142 baseline capacity checks reconciled against final complete encodings with zero failures or unknowns; use T-33 through T-42 [data/3-limit-checks.csv:check_id, fit]. |
| AC-06 | Reached agility at or above each target and no unexcepted unknown PROD selection levels; reconcile settings, hybrid support and rotation evidence in T-48. |
| AC-07 | Zero unexcepted hard-coded PROD selection points, including fixed internal algorithms; reconcile with T-48. |
| AC-08 | One settings-only pass per component and family pair that permits multiple algorithms; use T-02 and the joined operation test. |
| AC-09 | Zero unlisted differences across the 57 parity rows; reconcile T-47 and each row's joined results [data/4-parity.csv:parity_id, test_ids]. |
| AC-10 | One passed T-32 rollback for each design element changing a wire format or stored key. |

## Risk register

| ID | Risk or open question | Accountable role | Proposed control and closure evidence |
| ---------- | ----------------------- | ----------------- | -------------------------------------------------- |
| RSK-01 | Harvest-now-decrypt-later exposure on classical connections carrying long-lived data. | Transport security owner | Prioritize exposed long-lived data, qualify hybrid TLS per hop and isolate classical exceptions; record negotiated groups and residual exposure, since segregation does not protect traffic already recorded [docs/guides/server/post-quantum-cryptography.adoc:L29-L32] [data/4-tests.csv:T-04, T-05, T-07, T-08]. |
| RSK-02 | Deployed counterparty readiness and unknown interface support; the interface register joins each unknown row here. | Accountable exchange owners | Verify profile, product version, direction, provider and complete-message interoperability with each peer; retain open rows as unknown rather than inferring support from supplier or source evidence [data/3-external-interfaces.csv:evidenced_support, risk_id] [data/4-tests.csv:T-55]. |
| RSK-03 | Drift from NIST IR 8547 transition milestones. | Security governance owner | Track the final October 2026 guidance: Tables 2 and 4 give deprecation after 2030 and disallowance after 2035 for specified uses; confirm separately which obligations apply to the deployment and review open exceptions against them [NIST IR 8547](https://csrc.nist.gov/pubs/ir/8547/final). |
| RSK-04 | Unsupported FIPS provider, runtime combination or module change. | Runtime and compliance owners | Qualify the exact module set and runtime and test TLS startup, OAuth signature registration and WebAuthn approved algorithms separately; keep each existing guard until its own evidence passes [docs/guides/server/post-quantum-cryptography.adoc:L94-L99] [services/src/main/java/org/keycloak/utils/FeatureHelper.java:L7-L9] [docs/guides/server-admin/partials/authentication/webauthn.adoc:L137-L144] [data/5-backlog.csv:WI-082, WI-432]. |
| RSK-05 | No adopted protocol profile or compatible release on a proposed path. | Protocol maintainers | Keep TLS ML-DSA authentication, JOSE and SAML key management, SAML signing and security event signature changes gated on publication, exact implementation and actual peers; neither an assigned identifier nor a library upgrade opens a gate [data/3-replacement-map.csv:FAM-02, FAM-06, FAM-08, FAM-09, FAM-11]. |
| RSK-06 | Complete tokens, credentials, signatures, certificates or handshakes fail at an intermediary or peer. | Interoperability and verification owners | Capture complete messages at each enforcing consumer, confirm actual limits and run authorized compatibility and refusal cases before rollout [data/3-limit-checks.csv:consumer, fit] [data/4-tests.csv:T-33 to T-42]. |
| RSK-07 | Rotation or rollback loses verification, decryption or credential use. | Key custody and deployment owners | Keep authorized previous reads, test both generations through the overlap, rehearse recovery and require paired installation and database restore when the schema changes [docs/documentation/upgrading/topics/prep_migration.adoc:L8-L19] [data/4-tests.csv:T-25, T-26, T-31, T-32]. |
| RSK-08 | Unclassified parameters or custody evidence block a safe disposition. | Accountable asset owners | Record operation, parameters, provider and selection boundary; resolve before gated use changes and require expiring exceptions for any retained exposure [data/2-cbom.csv:value_status, basis] [data/5-backlog.csv:asset_ids, depends_on]. |

## Evidence appendix

The repository addresses above refer to the analyzed commit named in [Defined scope of delivery](#defined-scope-of-delivery).
Use [Technical Specification:2.1, 5.1.1, 5.1.2, 5.1.4, 6.3.3, 6.4.3, 6.6, 8.5] for the feature, component, interface, data protection, testing and upgrade boundaries.

| Evidence | Use in this plan |
| --- | --- |
| [2-business-rules-and-security.md](2-business-rules-and-security.md); [data/2-business-rules.csv](data/2-business-rules.csv); [data/2-findings.csv](data/2-findings.csv); [data/2-coverage.csv](data/2-coverage.csv) | Current and proposed policy, security findings and search coverage. |
| [data/2-cbom.csv](data/2-cbom.csv); [data/2-cbom.json](data/2-cbom.json); [data/2-dependency-crypto.csv](data/2-dependency-crypto.csv) | Asset denominators, CycloneDX projection and exact-version dependency evidence. |
| [3-target-design.md](3-target-design.md); [data/3-replacement-map.csv](data/3-replacement-map.csv); [data/3-external-interfaces.csv](data/3-external-interfaces.csv) | Proposed decisions, protocol gates and exchange owners. |
| [data/3-limit-checks.csv](data/3-limit-checks.csv); [data/3-gap-analysis.csv](data/3-gap-analysis.csv); [data/3-change-footprint.csv](data/3-change-footprint.csv) | Complete-message capacity, agility targets and proposed affected paths. |
| [4-requirements-and-acceptance.md](4-requirements-and-acceptance.md); [data/4-traceability.csv](data/4-traceability.csv); [data/4-parity.csv](data/4-parity.csv); [data/4-tests.csv](data/4-tests.csv) | Approval thresholds and trace from design through requirements, tests and parity. |
| [data/5-scope-census.csv](data/5-scope-census.csv); [data/5-sizing.csv](data/5-sizing.csv); [data/5-backlog.csv](data/5-backlog.csv); [data/5-footprint-allocation.csv](data/5-footprint-allocation.csv) | Repository census, size criteria, work, exceptions and one-time path charges. |
| [themes/src/main/resources/theme/base/login/resources/js/webauthnRegister.js:L78-L96] [services/src/main/java/org/keycloak/crypto/WebAuthnSignatureAlgorithms.java:L12-L25] [docs/guides/server-admin/partials/authentication/webauthn.adoc:L137-L144] | Current WebAuthn offer, fallback and capability boundary. |
| [quarkus/runtime/src/main/java/org/keycloak/quarkus/runtime/tls/HybridKeyExchange.java:L85-L107] [docs/guides/server/post-quantum-cryptography.adoc:L38-L56,L81-L99] | Process-wide hybrid group selection, compatibility and startup conditions. |
| [.github/workflows/ci.yml:L353-L357,L951-L997] [docs/documentation/upgrading/topics/prep_migration.adoc:L8-L19] | Existing CI scope and supported upgrade reversal order. |

| Public standard or library | Status and delivery relevance |
| --- | --- |
| [FIPS 203](https://csrc.nist.gov/pubs/fips/203/final), [FIPS 204](https://csrc.nist.gov/pubs/fips/204/final), [FIPS 205](https://csrc.nist.gov/pubs/fips/205/final) | Final standards for ML-KEM, ML-DSA and SLH-DSA; a primitive standard does not authorize a protocol use. |
| [RFC 10024](https://www.rfc-editor.org/info/rfc10024) and [IANA TLS parameters](https://www.iana.org/assignments/tls-parameters/tls-parameters.xhtml) | Published TLS 1.3 hybrid key agreement profile; separate from certificate authentication. |
| [RFC 9964](https://www.rfc-editor.org/info/rfc9964), [IANA COSE](https://www.iana.org/assignments/cose/cose.xhtml) and [IANA JOSE](https://www.iana.org/assignments/jose/jose.xhtml) | Published Proposed Standard for ML-DSA signatures in JOSE and COSE; the JOSE registry does not list ML-KEM key management. |
| [W3C WebAuthn Level 2](https://www.w3.org/TR/webauthn-2/#dictdef-publickeycredentialparameters) and [WebAuthn4J 0.32.0.RELEASE](https://github.com/webauthn4j/webauthn4j/releases/tag/0.32.0.RELEASE) | W3C Recommendation for negotiation by registered COSE algorithms; the exact resolved release adds ML-DSA, not evidence of deployed browser or authenticator support [data/2-dependency-crypto.csv:DEP-045, DEP-046]. |
| [RFC 9881](https://www.rfc-editor.org/info/rfc9881), [RFC 9909](https://www.rfc-editor.org/info/rfc9909), [RFC 9935](https://www.rfc-editor.org/info/rfc9935) and [TLS ML-DSA](https://datatracker.ietf.org/doc/draft-ietf-tls-mldsa/) | Published X.509 identifiers for ML-DSA, SLH-DSA and ML-KEM; use of ML-DSA for TLS 1.3 authentication is not yet a published standard. |
| [XML security identifiers](https://datatracker.ietf.org/doc/draft-eastlake-rfc9231bis-xmlsec-uris/) and [Santuario support change](https://github.com/apache/santuario-xml-security-java/pull/651) | The PQC XML identifiers are not yet a published standard; support in the resolved Santuario 3.0.6 release does not cover the proposed profile [data/2-dependency-crypto.csv:DEP-391]. |
| [Bouncy Castle Java FIPS](https://www.bouncycastle.org/download/bouncy-castle-java-fips) | Exact module capabilities and deployment approval are separate; compare managed and deployer-supplied versions before applying WI-432 [crypto/fips1402/pom.xml:L69-L79] [docs/guides/server/fips.adoc:L40-L46]. |
| [CAEP Interoperability Profile 1.0](https://openid.net/specs/openid-caep-interoperability-profile-1_0.html) | Not yet a published standard; section 2.6 requires RS256, and changing the security event default depends on an authorized successor. |
| [NIST IR 8547](https://doi.org/10.6028/NIST.IR.8547) | Final transition guidance, October 2026; deployment applicability is addressed in RSK-03. |
