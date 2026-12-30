---
title: Keycloak post-quantum cryptography implementation plan
lang: en-US
---

## Executive summary

Start with a gated cluster certificate exchange, finish the representative component, then expand by domain before retiring classical defaults.
The measured baseline includes 192 PROD assets classified as quantum-vulnerable key exchange or signatures and 802 PROD assets whose algorithm or parameters are unknown [data/2-cbom.csv:row_type, scope_tag, class].
Give priority to long-lived data on exposed connections, but require qualification at the actual enforcement point before enabling a new algorithm or retiring an old one.
**Evidence limits.** Repository evidence describes shipped behavior, not deployed peer support, effective deployment policy or production performance [data/3-external-interfaces.csv:evidenced_support] [2-business-rules-and-security.md:Security and vulnerability assessment].

## Defined scope of delivery

The measured baseline is commit `ce60841c614732531770409d53d214b48e085335`: 13,692 manifest entries, 1,909,525 text newlines and 11 symbolic links [data/5-scope-census.csv:files, lines, symbolic_links].
The census takes its manifest of paths and modes from `git ls-tree -r <commit>` and reads file contents from `git archive <commit>` at that same pin, not from the development working tree.
Each manifest path counts once; a symbolic link is recorded with its target, is not followed, and contributes no lines.
In a separate clean, indexed checkout of that commit, `git ls-files --eol` reports `-text` for binary content, while `git check-attr binary` reports the Git attribute independently.
Text files contribute their newline counts, including 11,232 newlines from 22 text snapshots marked binary by `*.approved.*` [.gitattributes:L23-L24] [data/5-scope-census.csv:RUN, Other, Plain text].

The plan covers the six components in [Technical Specification:5.1.2] and accounts for test, documentation and governance evidence without treating those areas as delivery components.
Scope includes delivered servers, images, Operator, console bundles, clients, libraries and adapters, plus applicable fixture and release treatments [data/2-cbom.csv:scope_tag, scope_basis].
It proposes cryptographic changes and acceptance evidence; it does not implement the migration or the proof slice.

Build-system scope covers Maven (185 POMs), the pnpm workspace under `js/`, Dockerfiles, one Makefile, Ansible roles, and GitHub Actions [data/5-scope-census.csv:format, files] [js/pnpm-workspace.yaml:L1-L7] [quarkus/container/Dockerfile:L1] [.github/fake_fips/Makefile:L3-L6] [.github/scripts/ansible/keycloak.yml:L1-L2] [.github/workflows/ci.yml:L1].

| Format group | Entries | Text newlines | Format detail |
| -------------------- | ---------: | -------------: | -------------------------------------------------------- |
| Programming language | 10,108 | 1,477,349 | Java (8,880), TSX (643), TypeScript (433), shell (66), JavaScript (63), SQL (8), batch (6), ANTLR (4), Python (2), C (1), Rego (1) and Checker Framework stub (1). |
| Configuration or data | 1,325 | 322,918 | XML, JSON, YAML, properties, TOML, LDIF, lockfiles, command scripts, and build files; OpenSSL configuration, indexes, and counters; robots rules, documentation test settings, guide priorities, CI conditions, hosts files, release mappings, password denylists, Arquillian suite selectors, and Docker environment overrides. |
| Template or markup | 904 | 87,860 | AsciiDoc, Markdown, FreeMarker, HTML, CSS, Mustache, Jinja and XSLT. |
| Media | 805 | 3,094 | Images and fonts, including text SVG. |
| Service descriptor | 304 | 3,860 | 301 files under `META-INF/services/` and three test resources staged there [quarkus/tests/junit5/src/main/java/org/keycloak/it/utils/RawKeycloakDistribution.java:L609-L618]. |
| Key or certificate material | 150 | 2,682 | Public format evidence and container manifests, including four encoded X.509 certificate header fixtures [data/5-scope-census.csv:IAM, X.509 header fixture]. |
| Other | 96 | 11,762 | 84 plain-text files, 11 symbolic links and one empty JAR. |

The format and ownership tables are measured from [data/5-scope-census.csv:unit, format_group, format, files, lines, symbolic_links].
Names determine formats for `pom.xml`, `pnpm-lock.yaml`, `Dockerfile`, `Makefile`, `CODEOWNERS`, `.gitignore`, `.gitattributes`, `.editorconfig` and the six extensionless keystores named `myks` or `keystore` [data/5-scope-census.csv:format].
Interpreter lines identify `mvnw` and `misc/scripts/kcw` as shell [mvnw:L1] [misc/scripts/kcw:L1].
Content identifies the shell hook `js/.husky/pre-commit` and JSON settings `js/apps/.prettierrc` [js/.husky/pre-commit:file] [js/apps/.prettierrc:file].
The empty JAR is `quarkus/runtime/src/test/resources/providers/some.jar` [quarkus/runtime/src/test/resources/providers/some.jar:file].

| Class | PROD | TEST | VENDORED | TOOLING | Total |
| --- | ---: | ---: | ---: | ---: | ---: |
| CLASSICAL-WEAK | 35 | 71 | 5 | 5 | 116 |
| Q-VULN-KX | 66 | 129 | 0 | 12 | 207 |
| Q-VULN-SIG | 126 | 682 | 4 | 1 | 813 |
| Q-RESIZE | 81 | 147 | 0 | 3 | 231 |
| PQC-PRESENT | 31 | 42 | 0 | 0 | 73 |
| Q-SAFE | 160 | 264 | 1 | 1 | 426 |
| UNKNOWN | 802 | 962 | 96 | 16 | 1,876 |
| Total | 1,301 | 2,297 | 106 | 38 | 3,742 |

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
If the owner of an exchange or the role at its remote end cannot be established, the component's counterparty count is unknown and proves neither eligibility nor ineligibility.
If an unknown counterparty count or risk score could alter the winner or the use of the fallback, leave selection unknown until the owner, role or score evidence resolves it.
Use the owner and role counting rule in document 3's [External interfaces](3-target-design.md#external-interfaces) for sample selection, and confirm deployed peers separately for rollout.
The number of deployed partners is unknown.
Exclude internal and prerequisite exchanges [data/3-external-interfaces.csv:counted, counterparty_key].
Count reverse routing, health probe clients and Operator-configured kubelet probes as distinct roles, even when the same appliance routes and probes [data/3-external-interfaces.csv:EXT-34, EXT-35, EXT-62].

| Component | Peer kinds | PROD Q-VULN-KX | PROD Q-VULN-SIG | Combined | PROD UNKNOWN | Known risk sum | Unscored | Counted interface rows |
| --------------- | --------------: | ----------: | ----------: | ------------: | ------------: | ----------: | -----------: | ----------------- |
| PER | 2 | 0 | 8 | 8 | 34 | 96 | 0 | EXT-32 to EXT-33 |
| CON | 1 | 0 | 1 | 1 | 35 | 25 | 0 | EXT-02, EXT-160, EXT-172 |
| OPR | 1 | 0 | 0 | 0 | 15 | 0 | 0 | EXT-39, EXT-151 |
| IAM | 34 | 59 | 114 | 173 | 609 | 1,821 | 0 | EXT-03 to EXT-06, EXT-14 to EXT-16, EXT-19 to EXT-20, EXT-22 to EXT-31, EXT-46, EXT-53 to EXT-55, EXT-58 to EXT-59, EXT-61, EXT-65 to EXT-83, EXT-86, EXT-88, EXT-92 to EXT-94, EXT-96 to EXT-102, EXT-107, EXT-117 to EXT-119, EXT-124 to EXT-126, EXT-133 to EXT-137, EXT-141 to EXT-142, EXT-161 to EXT-171, EXT-173 to EXT-175, EXT-180 to EXT-183, EXT-186 to EXT-210 |
| IDA | 15 | 2 | 3 | 5 | 32 | 63 | 0 | EXT-07 to EXT-13, EXT-17 to EXT-18, EXT-21, EXT-47 to EXT-52, EXT-56 to EXT-57, EXT-60, EXT-87, EXT-89 to EXT-91, EXT-95, EXT-103 to EXT-106, EXT-108 to EXT-116, EXT-120 to EXT-121, EXT-123, EXT-127, EXT-129, EXT-131 to EXT-132, EXT-143 to EXT-149, EXT-184 to EXT-185 |
| RUN | 8 | 5 | 0 | 5 | 77 | 75 | 0 | EXT-01, EXT-34 to EXT-38, EXT-62 to EXT-64, EXT-140, EXT-150, EXT-152 |

**Persistence and cluster coordination (PER)** is the representative component under [Technical Specification:5.1.2]: it has two counted external counterparty kinds and eight qualifying PROD assets, compared with one qualifying asset for CON and none for OPR, the other two eligible components [data/2-cbom.csv:accountable_component, class, risk_score] [data/3-external-interfaces.csv:EXT-02, EXT-32, EXT-33, EXT-39, EXT-151, EXT-160, EXT-172].
The distinct owner and key pairs in the register establish the counts; the unknown PROD classes are disclosed separately and do not enter the ranking [data/3-external-interfaces.csv:owner_components, counterparty_key, counted] [data/2-cbom.csv:scope_tag, class].

### Proposed proof slice

Consider only families in the sample with at least one PROD `Q-VULN-KX` or `Q-VULN-SIG` asset.
A family is eligible only when a published standard covers both the primitive and its protocol use and an exact resolved library version supports that use.
Rank eligible families using all their PROD assets in the sample: lowest band number, highest sum of known risk scores, fewest PROD assets, then lowest family number [data/2-cbom.csv:row_type, accountable_component, scope_tag, family_id, class, risk_band, risk_score].
A family with no known band ranks after Band 3; list assets with unknown scores and exclude those scores from the sum.
If none is eligible, propose the leader by the same ranking with every missing profile or supporting version as a PH-1 entry gate.
If the sample is unresolved or contains no vulnerable PROD family, PH-1 requires a slice selection and M-01 closes that selection alone.

| Family in sample | Vulnerable PROD assets | All PROD assets for ranking | Lowest band for ranking | Known risk sum for ranking | Unknown scores | Eligibility |
| --- | --- | ---: | ---: | ---: | ---: | --- |
| FAM-03 Cluster certificates | 8 (Band 2; known risk sum 96) | 17 | 1 | 207 | 0 | Not eligible; proposed with G1 open. |

FAM-03 is the only candidate: CB-PER-0002 through CB-PER-0005 and CB-PER-0089 through CB-PER-0092 are its eight vulnerable PROD assets; the other nine PROD rows contribute to the ranking but not the vulnerable count [data/2-cbom.csv:FAM-03].
FAM-03 is ineligible while G1 is open; see document 2's [Evidence appendix](2-business-rules-and-security.md#evidence-appendix) for the publication status of the TLS ML-DSA authentication profile.
Support for that profile in the exact runtime, TLS provider, resolved library and peer combination is unknown [data/3-replacement-map.csv:FAM-03] [data/2-dependency-crypto.csv:DEP-520 to DEP-525].
FIPS 204 and the X.509 algorithm identifiers do not establish TLS authentication support.
The proposed slice changes the RSA cluster transport certificate to ML-DSA-65 through the JGroups certificate SPI for mutual TLS with another Keycloak node, in the outbound and inbound roles EXT-41 and EXT-84 [docs/guides/server/caching.adoc:L274-L291] [data/3-external-interfaces.csv:EXT-41, EXT-84] [data/3-replacement-map.csv:FAM-03].
G1 requires a published TLS ML-DSA authentication profile and demonstrated support for it in the exact runtime, TLS provider, resolved library and peer combination; record the effective certificate and trust parameters in WI-166 and qualify the selected combination in WI-154 before WI-153 changes certificate presentation [data/5-backlog.csv:WI-166, WI-154, WI-153].
Until the gate is met, leave the migration blocked and retain only approved, expiring classical compatibility under EXC-47; hybrid key exchange does not replace classical authentication [data/5-backlog.csv:EXC-47].
M-01 requires T-12 to show fresh mutual TLS handshakes in both roles validating the new chain and peer identities, the expected nodes joining and a successful cache operation, with overlap or coordinated rotation, complete-message fit and paired rollback verified separately [data/4-tests.csv:T-11, T-12, T-32, T-33, T-39].
The evidence trace starts with the first qualifying asset with a work item: **CB-PER-0002** joins FAM-03, DE-06, the current rule BR-C-029, FR-33 and WI-153, with EXC-47 for retained compatibility while the gate is open [data/2-cbom.csv:CB-PER-0002] [data/3-replacement-map.csv:FAM-03] [3-target-design.md:DE-06] [data/2-business-rules.csv:BR-C-029] [data/4-traceability.csv:FR-33] [data/5-backlog.csv:WI-153, EXC-47].

## Engineering backlog

The proposed backlog contains 490 work items and 320 exception rows [data/5-backlog.csv:row_type, id].
Of those exceptions, 227 cover more than one asset; together the 320 rows cover 3,283 distinct assets [data/5-backlog.csv:row_type, asset_ids].
A work item belongs to one accountable component, carries that component's size and joins the assets it treats; use a work package to coordinate related items across components [data/5-backlog.csv:component, size_class, asset_ids, work_package].
Census-area evidence follows its accountable component without increasing that component's PROD count [data/2-cbom.csv:component, accountable_component, scope_tag].
Rank by lowest asset band (Band 1: 15 to 25; Band 2: 8 to 14; Band 3: 1 to 7), descending sum of known scores and ascending ID; retain the unknown-score tally and put wholly unknown scores last [data/5-backlog.csv:priority_band, risk_score_sum, unknown_scores].

| Priority band | Work items | Exceptions |
| --- | ---: | ---: |
| 1 | 166 | 52 |
| 2 | 144 | 35 |
| 3 | 166 | 230 |
| UNKNOWN | 14 | 3 |

| Work item in rank order (selected) | Accountable component | Size | Band | Known score sum | Unknown scores | Treatment |
| ------------- | ---------------- | ------ | ------: | ----------: | ----------: | -------------------------------------------- |
| WI-001 | IAM | XL | 1 | 6,098 | 21 | Require G6 replacement, capacity, parity and rollback passes at every affected boundary and confirm no consumer or object still needs the old default or key. |
| WI-002 | RUN | L | 1 | 1,121 | 0 | Use WI-469's effective record-protection evidence in the same G6 checks; reconcile scoped exceptions separately from G7 release acceptance. |
| WI-003 | IAM | XL | 1 | 1,056 | 0 | Activate eligible realm token signing only after WI-142 confirms that readers can verify with the candidate published by WI-141. |
| WI-004 | IAM | XL | 1 | 1,056 | 0 | Register and qualify the IAM realm-token signer without enabling issuance. |
| WI-020 | RUN | L | 1 | 507 | 0 | Qualify TLS certificates and validate the inbound HTTPS listener credential references in the generated Keycloak examples. |
| WI-018 | IAM | XL | 1 | 409 | 0 | Qualify the browser and authenticator with positive registration and sign-in evidence separate from callback coverage. |
| WI-016 | RUN | L | 1 | 345 | 0 | Qualify the runtime and each TLS hop, incorporating the Operator result from WI-109 and testing the generated fencing example separately from delivered paths. |
| WI-153 | PER | L | 1 | 219 | 0 | In PH-1, migrate the cluster certificate SPI and its positive fixtures only after WI-154 and WI-166. |
| WI-154 | PER | L | 1 | 219 | 0 | In PH-1, qualify the published profile, exact implementation and peer support, and the applicable complete-message limits. |
| WI-166 | PER | L | 1 | 111 | 0 | In PH-1, resolve effective parameters at the cluster certificate selection and custody points before qualifying the replacement. |
| WI-473 | RUN | L | 1 | 60 | 0 | Verify PostgreSQL JDBC server identity in the generated examples independently of listener credentials. |
| WI-075 | IAM | XL | 1 | 50 | 0 | In PH-5, record the exact non-FIPS WebAuthn runtime, provider, feature and verifier before enabling the scoped enrollment policy. |
| WI-110 | CON | L | 1 | 50 | 0 | In PH-5, verify actual ML-DSA-65 enrollment and sign-in using the server policy supplied by WI-491. |
| WI-491 | IAM | XL | 1 | 50 | 0 | In PH-5, enforce the server-owned enrollment policy once WI-075 and WI-112 establish verifier and peer readiness. |
| WI-408 | PER | L | 1 | 49 | 0 | Validate the generated Infinispan cross-site TLS examples separately from deployed trust chains. |
| WI-082 | IAM | XL | 1 | 40 | 1 | Record exact vendor validation and prepare the IAM changes for the isolated FIPS candidate. |
| WI-432 | RUN | L | 1 | 40 | 0 | Pin and test the isolated candidate with both guards in place; promote that same candidate only for modes and operations that pass. |
| WI-434 | IAM | XL | 2 | 20 | 0 | Hand off the exact Santuario release with passing signature and key-transport evidence, without changing the managed pin. |
| WI-489 | RUN | L | 2 | 20 | 0 | Verify exact build resolution and promote only the Santuario release jointly qualified in WI-434; rank on the SAML signature and key-transport assets [data/2-cbom.csv:CB-IAM-4348, CB-IAM-4366]. |
| WI-433 | IAM | XL | 2 | 10 | 0 | Record the exact signature-qualified Santuario candidate from WI-024 without changing the managed pin. |

The full ranking and supporting reasons are in [data/5-backlog.csv:id, reason, depends_on].
In PH-5, Realm IAM services owns the Santuario qualification records in WI-433 and WI-434; Quarkus runtime alone promotes the root `pom.xml` Santuario pin in WI-489 [data/5-backlog.csv:WI-433, WI-434, WI-489] [pom.xml:L123, L642-L645].
Quarkus runtime also owns the managed Bouncy Castle FIPS pins in the root POM and the associated runtime startup guard and deployer guidance [data/5-backlog.csv:WI-432] [pom.xml:L82-L85].
Realm IAM services prepares the FIPS provider declarations and OAuth guard in WI-082 for the isolated candidate qualified in WI-432; changing a managed version alone opens no profile or peer gate [data/5-backlog.csv:WI-082, WI-432, WI-434, WI-489].
Each PROD asset in `Q-VULN-KX`, `Q-VULN-SIG` or `CLASSICAL-WEAK` has a work item or an exception, and the work and exceptions also cover quantum-vulnerable assets in TEST, TOOLING and VENDORED [data/2-cbom.csv:row_type, scope_tag, class] [data/5-backlog.csv:row_type, asset_ids].
Require a parameter-resolution work item for every PROD `UNKNOWN`, including RSA key transport whose modulus is not evidenced; require dependent items to wait for that answer before applying the target [data/2-cbom.csv:parameter_size, basis] [data/5-backlog.csv:asset_ids, title, depends_on].
An exception is proposed for identified assets and requires a reason, a control and its limit, an approver and a review condition; record its expiry on approval and never count it as an interoperability pass [data/5-backlog.csv:row_type, asset_ids, reason, control, control_limit, approver_role, review_condition] [4-requirements-and-acceptance.md:Acceptance criteria you sign off on].
For example, EXC-01 retains authorized classical verification keys for its listed FAM-04 assets while applications qualify; the security architecture owner reviews on capability or profile change or before expiry, and key coexistence provides no hybrid signature [data/5-backlog.csv:EXC-01].
The FAM-22 legacy fixture exception covers only its listed TEST and TOOLING assets; neither that exception nor the unresolved deployment records EXC-25 and EXC-282 authorize fallback to a legacy type [data/2-business-rules.csv:BR-F-30] [data/3-replacement-map.csv:FAM-22] [data/5-backlog.csv:EXC-25, EXC-282].
Retain the generated fencing and Infinispan cross-site TLS examples as references under EXC-248 and EXC-249, with isolated validation in WI-016 and WI-408 [data/5-backlog.csv:EXC-248, EXC-249, WI-016, WI-408].
In the three generated Keycloak examples, treat the inbound HTTPS listener credential references (CB-DOC-0010, CB-DOC-0014 and CB-DOC-0016) under EXC-250 and WI-020, separately from outbound PostgreSQL JDBC server verification (CB-DOC-0005, CB-DOC-0013 and CB-DOC-0015) under EXC-308 and WI-473 [data/5-backlog.csv:EXC-250, EXC-308, WI-020, WI-473].
Both work items depend on TLS certificate parameter resolution in WI-022 but qualify their own hops [data/5-backlog.csv:WI-022, WI-020, WI-473].
Use synthetic material, keep peer verification enabled and keep the listener credential separate from the JDBC trust source; retained examples establish neither deployed parameters nor peer support [data/5-backlog.csv:EXC-248, EXC-249, EXC-250, EXC-308].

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
| Quarkus runtime | 87 | 8 | 21 | L | PROD assets; counterparties |
| Realm IAM services | 1,044 | 34 | 148 | XL | PROD assets; counterparties |
| Persistence and cluster coordination | 56 | 2 | 8 | L | PROD assets |
| External identity adapters | 42 | 15 | 15 | L | counterparties |
| Admin and Account Consoles | 56 | 1 | 9 | L | PROD assets |
| Kubernetes Operator | 16 | 1 | 3 | M | PROD assets |

The allocation charges a path to the earliest phase that changes it and to the highest-ranked work item in that phase; later touches remain visible without another charge [data/5-footprint-allocation.csv:path, phase, work_item_id, charged, reason] [data/5-backlog.csv:priority_band, risk_score_sum, id].
Each exception-only path has a single uncharged allocation and reason.
The proposed 204 affected paths are all charged once [data/5-footprint-allocation.csv:path, work_item_id, charged] [data/5-sizing.csv:affected_files].
Charge six cluster certificate paths to WI-153 in PH-1; charge `DefaultCacheRemoteConfigProviderFactory.java` to WI-172 and `DefaultExportImportManager.java` to WI-201 in PH-3 [data/5-footprint-allocation.csv:WI-153, WI-172, WI-201].
Charge `WebAuthnRegister.java` to the higher-ranked WI-017 in PH-5, not again for WI-491 [data/5-footprint-allocation.csv:WI-491, WI-017].
The outbound OAuth client-assertion verification in WI-444 resolves parameters and the peer allowance without a source edit; WI-492 changes the two broker files that select the signer for each grant, and the FAM-263 exception does not establish peer capacity [data/5-backlog.csv:WI-444, WI-492, EXC-238] [data/5-footprint-allocation.csv:WI-492] [data/3-change-footprint.csv:services/src/main/java/org/keycloak/broker/oidc/AbstractOAuth2IdentityProvider.java, services/src/main/java/org/keycloak/broker/oidc/OAuth2IdentityProviderConfig.java] [data/3-limit-checks.csv:LC-308].
IDA owns the FAM-263 cutover in WI-492 (PH-5, WP-05), after WI-444 resolves current parameters and the peer's allowance and WI-004 qualifies the registered signer [data/5-backlog.csv:WI-004, WI-444, WI-492] [data/3-replacement-map.csv:FAM-263].
In particular, `pom.xml` is charged once to WI-264 in PH-4.2, not again for the WI-432 FIPS candidate and WI-489 Santuario pin in PH-5 [data/5-footprint-allocation.csv:pom.xml].
For the conditional FIPS startup guard, WI-432 records an uncharged touch because WI-015 already charges `HybridKeyExchange.java` in PH-5 [data/5-footprint-allocation.csv:WI-015, WI-432].

## Work breakdown structure

The table shows work item counts by package and component; IDs in parentheses identify boundary work and the backlog gives the full work item and exception breakdown [data/5-backlog.csv:component, work_package, id, row_type].

| Domain | Component | Work packages and work items | WP-10 exceptions |
| ----------------- | ------------------- | ---------------------------------------------------- | -----------: |
| Protocols and identity | IAM | WP-01: 2 (WI-075, WI-491); WP-02: 80; WP-03: 53 (WI-024, WI-156); WP-04: 16 (WI-082); WP-05: 19; WP-06: 8 (WI-023, WI-155, WI-433, WI-434); WP-07: 6 (WI-017); WP-08: 37 (WI-497, WI-141, WI-142); WP-09: 20; WP-10: 1 (WI-001). | 150 |
| Server platform | RUN | WP-02: 11 (WI-469); WP-03: 16 (WI-020, WI-473); WP-04: 7 (WI-432); WP-06: 1 (WI-489); WP-08: 3; WP-09: 14 (WI-264, WI-481); WP-10: 1 (WI-002). | 57 |
| Server platform | PER | WP-02: 15 (WI-166, WI-458, WI-459, WI-496); WP-03: 13 (WI-154, WI-173); WP-04: 3 (WI-153, WI-172); WP-05: 2 (WI-272); WP-06: 2 (WI-201); WP-08: 8 (WI-236); WP-09: 4 (WI-482); WP-10: 1 (WI-150). | 26 |
| Identity integration | IDA | WP-02: 16 (WI-493); WP-03: 23 (WI-494); WP-04: 3; WP-05: 7 (WI-492); WP-06: 6; WP-07: 3 (WI-495); WP-08: 1; WP-09: 11; WP-10: 1 (WI-021). | 50 |
| User interfaces | CON | WP-01: 2 (WI-112, WI-110); WP-02: 9; WP-03: 14; WP-04: 2; WP-05: 3; WP-06: 5; WP-07: 3; WP-08: 3; WP-09: 4; WP-10: 1 (WI-014). | 19 |
| Cluster operations | OPR | WP-02: 6; WP-03: 9 (WI-109); WP-04: 3; WP-08: 4; WP-09: 7; WP-10: 1 (WI-036). | 18 |

## Work dependency matrix

The [engineering backlog](data/5-backlog.csv) supplies direct prerequisites through `depends_on` links between work items in different packages [data/5-backlog.csv:row_type, work_package, depends_on].
For direct milestone feeds, match each work item's phase to its exit milestone in [Implementation sequencing](#implementation-sequencing) [data/5-backlog.csv:row_type, work_package, phase].
A link orders only the items it connects, not the entire packages; exception rows, same-package links and program gates do not add package edges or milestone feeds.

| Work package | Direct prerequisites | Reason | Direct milestone feeds |
| ---------------------- | --------------------------- | -------------------------------------- | ------------- |
| WP-01 Scoped WebAuthn enrollment and verification | None | WI-112 records the browser offer at M-06; WI-075 qualifies the verifier and realm profile before WI-491 supplies server-owned policy for WI-110 to verify enrollment and sign-in at M-09. | M-06, M-09 |
| WP-02 Parameter resolution | None | Resolve effective parameters before applying a target, starting with WI-166 for the cluster proof. | M-01, M-02, M-04, M-05, M-06, M-07, M-08, M-09 |
| WP-03 Gate qualification | WP-01, WP-02 | Use resolved parameters to qualify the applicable profile, provider and peer gates, including WI-154 for cluster certificates; use WI-112's scoped browser evidence in WI-074. | M-01, M-02, M-03, M-04, M-05, M-06, M-07, M-08, M-09 |
| WP-04 Transport, certificates and FIPS | WP-02, WP-03 | WI-153 consumes WI-166 and WI-154 in PH-1; later items use separately qualified provider and peer combinations for each trust hop or managed guard change. | M-01, M-03, M-04, M-09 |
| WP-05 JOSE and tokens | WP-02, WP-03, WP-08 | Separate realm signing from client and partner verification, and qualify support and complete messages before changing issuance or acceptance. | M-03, M-04, M-06, M-07, M-09 |
| WP-06 SAML and directories | WP-02, WP-03, WP-08, WP-09 | Use resolved parameters for early SAML hardening and qualified profiles, releases and peers for later registration and enablement; require the WI-489 pin for new registrations, WI-175 key evidence for WI-174 signing descriptor promotion, and WI-290 compatibility evidence for WI-490 encryption metadata promotion. | M-03, M-04, M-06, M-07, M-09 |
| WP-07 Credentials and wallets | WP-01, WP-02, WP-03 | Qualify the format and its wallet or authenticator before enablement; WI-017 reuses WI-491's scoped enrollment policy for broader rollout and separately qualified FIPS profiles. | M-04, M-09 |
| WP-08 Keys, parameters and shared policy | WP-02, WP-03 | WI-497 supplies the supported staged key set for WI-236's cache check without moving target signer activation earlier; the later WI-141 and WI-142 use the qualified target signer and retain authorized key reads during rotation. | M-03, M-04, M-05, M-06, M-08, M-09 |
| WP-09 Fixtures and release | WP-03, WP-08 | Keep positive fixtures on the supported profile until the verifier is registered and qualified; preserve compatibility, refusal and applicable release consumer evidence. | M-03, M-04, M-05, M-06, M-07, M-08, M-09 |
| WP-10 Retirement and closing evidence | WP-02, WP-05, WP-07 | WI-002 uses the runtime record-protection inventory from WI-469 to reconcile final evidence; WI-021 waits for the per-grant assertion cutover in WI-492 and the OID4VP request-signing rollout in WI-495. | M-10 |

For FIPS in WP-04, WI-082 uses WI-425's provider inventory to record the exact module releases, JDK vendor and full build, provider, operating environment and validated operations by FIPS mode before preparing the IAM candidate changes [data/5-backlog.csv:WI-425, WI-082].
WI-432 uses that vendor evidence and the TLS parameters from WI-022 to pin an isolated build with the proposed OAuth and hybrid startup guards in place before qualifying it [data/5-backlog.csv:WI-022, WI-082, WI-432].
Use T-27 on that same candidate in strict and non-strict FIPS modes to capture supported cases and matching unsupported-case refusals independently for hybrid TLS startup and negotiation, OAuth ML-DSA activation and key handling, and the provider-approved WebAuthn algorithms, with approved FIPS password and keystore controls [data/4-tests.csv:T-27].
For the FIPS part of M-09, record the candidate artifact ID, exact pins, runtime, effective provider and mode, the vendor validation scope, and the product outcome for each operation and mode [data/5-backlog.csv:WI-082, WI-432] [data/4-tests.csv:T-27].
Promote only that candidate for combinations with both vendor evidence and passing product controls [data/5-backlog.csv:WI-432].
Record unsupported combinations as refused and unverified combinations as pending; retain their restrictions and allow no nonapproved fallback [data/5-backlog.csv:WI-432].

WI-016 uses the qualified Operator runtime and provider combinations from WI-109 [data/5-backlog.csv:WI-109, WI-016].
Retire SAML SHA-1 signature defaults and offers without waiting for a post-quantum profile or Santuario release: IAM owns the shared library and client policy in WI-486 (PH-4.1), CON owns the forms in WI-487 (PH-4.3), and IDA owns broker exchanges in WI-488 (PH-4.4) [data/5-backlog.csv:WI-486, WI-487, WI-488].
Require the approved classical signer and verifier to pass together on the affected binding and direction before changing either side; decline unapproved legacy use and keep only individually authorized, expiring scopes under EXC-11, EXC-24 or EXC-51 [data/4-tests.csv:T-03, T-19, T-28, T-47] [data/5-backlog.csv:EXC-11, EXC-24, EXC-51].
For this WP-06 work, record the paired pass, applicable refusal and parity results, or the pending or scoped exception disposition at M-04 for IAM, M-06 for the console and M-07 for the broker; early classical evidence does not pass the post-quantum gates [data/5-backlog.csv:WI-486, WI-487, WI-488].
In PH-5, WI-161 and WI-162 prepare the console to consume permitted server choices without presenting an unqualified algorithm; the PH-4.3 prerequisites do not enable a new wire profile [data/5-backlog.csv:WI-161, WI-162, WI-452, WI-487].

For SAML signatures, WI-163 resolves parameters, WI-024 qualifies the published SAML signature profile on an exact released Santuario candidate, and WI-433 records that candidate without changing the managed pin [data/5-backlog.csv:WI-163, WI-024, WI-433].
For SAML key transport, WI-184 resolves parameters and WI-156 qualifies the published XML Encryption key-management method adopted by the SAML profile; WI-064 separately verifies broker signature exchanges [data/5-backlog.csv:WI-184, WI-156, WI-064].
Use isolated qualification builds with staged registrations, not the shared release build, to prove both profiles against reference implementations and each applicable deployed partner, binding and direction [data/5-backlog.csv:WI-024, WI-064, WI-156] [data/4-tests.csv:T-19, T-20, T-37, T-47, T-55].
WI-434 delivers the exact `org.apache.santuario:xmlsec` release and evidence that both tracks passed on that artifact, without editing the POM [data/5-backlog.csv:WI-434].
If the candidate changes, repeat both tracks on the replacement, including retained RSA-OAEP round trips with the XML identifier, message digest and MGF1 digest recorded separately [data/5-backlog.csv:WI-434] [data/4-tests.csv:T-20].
RUN promotes only that artifact in WI-489 after confirming that the resolved Maven coordinates and artifact digest in the affected SAML builds and packaged runtime match WI-434 [data/5-backlog.csv:WI-434, WI-489].
WI-023, WI-063 and WI-155 wait for the verified WI-489 pin before changing the shipped signature or key-transport registrations or enabling a peer [data/5-backlog.csv:WI-023, WI-063, WI-155, WI-489].

At M-07 in PH-4.4, WI-290 uses WI-296's supported-profile evidence and keeps the current broker descriptor and fixtures unchanged [data/5-backlog.csv:WI-296, WI-290].
Record approved descriptor import or refresh separately from complete RSA-OAEP assertion decryption and the required refusal cases, including independent message digest and MGF1 results for each applicable peer and binding [data/4-tests.csv:T-19, T-20, T-37, T-47, T-55].
Keep unverified cases pending and do not count a compatibility or refusal result as a target pass.

At M-09 in PH-5, WI-174 requires the promoted WI-489 pin, the shared XML signature registration from WI-023, the broker signing qualification from WI-063, and proof from a staged EXT-108 descriptor that the upstream identity provider can import the ML-DSA-65 signing key and verify with it before live publication [data/5-backlog.csv:WI-023, WI-063, WI-174, WI-489] [data/4-tests.csv:T-19, T-55].
Keep the approved classical signing control separate and keep target signing off until the peer refreshes the published descriptor and verifies with the new key [data/5-backlog.csv:WI-174, WI-488].

Separately, IDA's WI-490 uses the WI-290 compatibility record, the shared XML key-management registrations from WI-155 and the exact promoted Santuario artifact from WI-489 [data/5-backlog.csv:WI-155, WI-290, WI-489, WI-490].
Before publishing target encryption metadata to a partner, use a separate synthetic positive case in the broker interoperability suite to verify that the release build resolves the qualified artifact, that the upstream identity provider imports or refreshes the eligible encryption key and method from a staged EXT-108 descriptor, and that the broker decrypts the resulting complete assertion on EXT-08 with the authorized sign-in outcome [data/3-external-interfaces.csv:EXT-08, EXT-108] [data/4-tests.csv:T-20, T-55].
Keep the compatibility and refusal fixtures unchanged.
For the SAML portion of WP-06 at M-09, record the WI-489 resolution match to WI-434, the runtime and provider, and the reference and per-peer signature and transport outcomes, including capacity, parity and rollback evidence for the affected exchanges [data/5-backlog.csv:WI-434, WI-489, WI-023, WI-063, WI-155, WI-174, WI-490] [data/4-tests.csv:T-19, T-20, T-32, T-37, T-47, T-55].
An open profile, unmatched release, missing required result or scoped exception does not close the affected qualification gate.
In PH-2, WI-458 inventories realm key sizes for WI-167, and WI-459 inventories stored password hashes for WI-188 and WI-203 [data/5-backlog.csv:WI-458, WI-167, WI-459, WI-188, WI-203].
Before the PH-5 IAM signer registration in WI-004, the console, persistence, runtime, broker and Operator items qualify only their supported settings, import behavior and fixtures [data/5-backlog.csv:WI-137, WI-250, WI-275, WI-299, WI-326].
In PH-3, IAM's FAM-14 item WI-497 stages supported public keys for the cache refresh in PER's WI-236, which also needs WI-244's parameters and WI-275's supported import evidence; this does not qualify the target signer [data/5-backlog.csv:WI-497, WI-236, WI-244, WI-275].
WI-272 and WI-136 keep the existing effective defaults, and WI-285 and WI-282 verify console key administration and fixtures on the supported profile without depending on the future signer [data/5-backlog.csv:WI-272, WI-136, WI-285, WI-282].

**M-04 handoff for signed request-object fixtures.**
In PH-4.1, WP-09 runs the authorization, PAR and applicable signed client fixtures with supported signatures and matching keys; it records the permitted classical controls, signature and policy refusals, and complete carrier results separately [data/5-backlog.csv:WI-252, WI-253, WI-254, WI-255, WI-397, WI-412] [data/4-tests.csv:T-14, T-15, T-34, T-35].
For PAR, also record the use of the returned reference at authorization rather than treating submission or fixture generation alone as a pass [data/4-tests.csv:T-14].
WP-05 consumes the gate evidence through WI-006 and runs positive ML-DSA request-object cases in PH-5 only after WI-005 registers the client verifier; a supported-profile result or inferred fit does not close the target case [data/5-backlog.csv:WI-005, WI-006].

**M-09 handoff for realm signing.**
In PH-5, WI-004 registers and qualifies the signer with rollout issuance off, then WP-08 stages passive public keys in WI-141 and verifies reader refresh or import in WI-142 before WP-05 activates the qualified realm or client setting and issues tokens in WI-003 [data/5-backlog.csv:WI-004, WI-141, WI-142, WI-003].
Keep publication and verification in WP-08 so that WP-05 consumes verified key evidence without a dependency back from WP-08.
For each affected reader, record the published key ID and use, the refresh or import, and successful verification of synthetic samples from both authorized generations; after activation, record the issuing algorithm and key ID, the independent reader result and the complete-message fit [data/4-tests.csv:T-13, T-25, T-34].
Keep an unqualified reader on its approved current profile; registration, discovery and a fetched key are not verification passes.

**M-09 handoff for outbound private-key client assertions.**
Before WI-492 enables the FAM-263 target for either grant, confirm the JOSE profile adopted by that upstream peer, the exact registered signing provider and eligible key on the rollout build, and the peer's verification of the resulting assertion in a staged exchange [data/5-backlog.csv:WI-004, WI-444, WI-492] [data/3-replacement-map.csv:FAM-263].
Stage EXT-48 and EXT-123 through the separate signer overrides that WI-492 adds for authorization code and refresh, and hold cutover if either grant still resolves to the provider-wide signing setting [data/5-backlog.csv:WI-492] [services/src/main/java/org/keycloak/broker/oidc/AbstractOAuth2IdentityProvider.java:L438-L442, L801-L825, L860-L873, L989-L1034].
Before enabling each grant, require T-55 to record separate passing results for peer signature verification, complete assertion fit, full encoded form fit and successful redemption under document 3's [Encoded-message limits](3-target-design.md#encoded-message-limits).
Retain those results and the separate T-32 rollback rehearsals by upstream issuer and grant at M-09 [data/4-tests.csv:T-32, T-55].
Keep unverified support and fit unknown and leave the affected cutover blocked; retain or restore classical signing only under active EXC-238 approval for that issuer and grant [data/5-backlog.csv:EXC-238].

The lifecycle gates in [Implementation sequencing](#implementation-sequencing) still govern phase order and sign-off; PH-6 follows M-09 and reviews every exception before retirement, even where there is no direct item dependency.

## Implementation sequencing

Assign an item to the first matching phase in this precedence: PH-6, PH-1, PH-2, PH-3, PH-5, PH-4.n; execute the phases in number order [data/5-backlog.csv:phase, family_ids, depends_on].
Use WI-153, WI-154 and WI-166 for the PER proof, then put PER's other Band 1 and parameter-resolution items in PH-2 and its remaining migration items in PH-3 [data/5-backlog.csv:phase, priority_band, family_ids].
Promote only a blocking prerequisite as its own earlier item: WI-497 supports WI-236 in PH-3 without moving the target key and signer rollout from PH-5 [data/5-backlog.csv:WI-497, WI-236, WI-141, WI-004].
Reserve PH-5 for out-of-sample certificates, custody and external interoperability; keep console preparation in PH-4.3 and WebAuthn peer qualification and enrollment rollout outside the proof [data/5-backlog.csv:phase, WI-075, WI-491, WI-110, WI-017].

The wave order uses the descending sum of known risk scores over all PROD assets in each domain, with unknown scores reported, wholly unknown domains last and ties ordered by name [data/2-cbom.csv:accountable_component, domain, scope_tag, risk_score].
Within Server platform, RUN accounts for 1,303 and PER for 575; only RUN work enters the domain wave because PER is the sample.

| Domain | Known PROD risk sum | Unknown scores | Assignment |
| --- | ---: | ---: | --- |
| Protocols and identity | 11,367 | 26 | PH-4.1 (IAM) |
| Server platform | 1,878 | 0 | PH-4.2 (RUN) |
| User interfaces | 663 | 4 | PH-4.3 (CON) |
| Identity integration | 536 | 0 | PH-4.4 (IDA) |
| Cluster operations | 194 | 0 | PH-4.5 (OPR) |

All schedule estimates in this document are planning estimates from stated assumptions, not benchmarked figures, and are not a delivery commitment.

![Proposed phase sequence with estimated milestone finishes for both approaches (source: data/5-schedule-basis.csv:Milestone finish comparison); solid arrows show program order, dotted arrows show direct dependencies that skip phases, and arrow labels count direct work-item pairs](charts/5-phase-sequence.svg)

| Phase | Entry gate | Milestone, exit gate and closing evidence |
| --------------------- | ---------------------------------- | --------------------------------------------- |
| PH-1 Proof slice | G1: Require the published TLS ML-DSA authentication profile and the exact supporting runtime, TLS provider, library and peer combination; use WI-166 and WI-154 before changing certificate presentation in WI-153. | M-01: Require T-12 for fresh mutual TLS in both roles, validated chains, membership and cache operation; record trust refusal, capacity and paired rollback (AC-01, AC-05, AC-09, AC-10). |
| PH-2 Sample first pass | G2: Record proof-slice evidence at M-01. | M-02: Record PER Band 1 and parameter-resolution dispositions, distinguishing gated items and approved exceptions from passed changes (AC-01, AC-03, AC-08). |
| PH-3 Sample remainder | G3: Record first-pass dispositions. | M-03: Record PER parity, complete-message capacity, partner evidence where applicable and rollback; complete WI-497 before WI-236 within the phase and keep open gates separate from passes (AC-04, AC-05, AC-09, AC-10). |
| PH-4.1 Protocols and identity | G4.1: Record sample parity and rollback evidence. | M-04: Record protocol and credential treatments, complete-message evidence and prerequisites for PH-5 (AC-01, AC-03, AC-05, AC-08). |
| PH-4.2 Server platform | G4.2: Record protocols and identity wave evidence. | M-05: Record Quarkus runtime treatments, connector verification, release prerequisites and rollback evidence (AC-01, AC-02, AC-08, AC-10). |
| PH-4.3 User interfaces | G4.3: Record runtime wave evidence. | M-06: Record console hardening, supported policy and user-visible parity; retain gated key import checks and peer activation for PH-5 (AC-03, AC-08, AC-09). |
| PH-4.4 Identity integration | G4.4: Record user interfaces wave evidence. | M-07: Record directory and broker treatments and partner gate evidence, separating each exchange direction (AC-03, AC-04, AC-08, AC-09). |
| PH-4.5 Cluster operations | G4.5: Record identity integration wave evidence. | M-08: Record Operator treatments and certificate and Kubernetes prerequisites, even where no new path is charged (AC-03, AC-04, AC-10). |
| PH-5 Cross-cutting | G5: Use wave evidence, verify family gates and execute the managed FIPS and Santuario version chains in the work dependency matrix; WI-017 reuses WI-491's policy only for qualified WebAuthn provider and peer combinations. | M-09: Record profile, provider, certificate, custody, capacity and per-peer evidence; open gates are not passed (AC-04, AC-05, AC-08, AC-10). |
| PH-6 Completion | G6: Before retiring each classical default or key, require the replacement to pass with capacity, parity and rollback evidence at every affected boundary and confirm that no remaining consumer or object needs the old path. | M-10 / G7: Require T-48's pinned release census, search coverage and baseline, new-asset and omission reconciliation; review exception dispositions, component scores and retirement evidence, and withhold release acceptance if any criterion is unmet, including AC-04 and AC-05 (AC-01 to AC-10). |

Apply the first-evidence gates and environments in [Master test strategy](#master-test-strategy) in addition to the phase evidence above.
Use G1 for profile, provider and build readiness, not as a substitute for M-01 proof results.
At M-03 require T-09 for the applicable PER hybrid rollout in WI-172; changing a cluster certificate at M-01 does not itself qualify hybrid key exchange [data/5-backlog.csv:WI-172] [data/4-tests.csv:T-09, T-12].
At later phase exits, do not approve a transport or signature rollout without its applicable same-run T-09 or T-16 result and the paired functional and refusal evidence.
Apply T-28 before relying on an exception in any phase; staged, pending and excepted outcomes do not count as passes.
At each rollout exit, capture the changed PROD selection points by accountable component and the negotiation and rotation results per applicable hybrid point for final AC-06 scoring; reconcile eligible settings-only cases for AC-08 as policy and CBOM coverage change.

For G6, the six WP-10 items require a per-default or per-key record of the tested replacement and every affected boundary, plus confirmation from the affected owners that caches or imports have refreshed, in-flight exchanges have settled and no still-authorized object or consumer needs the old path.
Do not retire on coexistence alone; if a legacy path is still needed, retain it only within an active, approved, expiring exception and hold an unqualified cutover [data/5-backlog.csv:WI-001, WI-002, WI-014, WI-021, WI-036, WI-150] [data/4-tests.csv:T-25, T-26, T-32].
At G7, close exceptions no longer needed and retain or renew only active, approved scopes after recording the controls, residual limits, expiry and review decisions.
For EXC-34, review the effective truststore, chain and hostname checks and protected bind on the actual approved LDAP peer and mode; repeat verification if the trust policy or endpoint evidence changes.
For EXC-29, keep any interim scraper bypass confined to the approved endpoint and expiry; require separate staged WI-076 evidence from the generated ServiceMonitor and actual scraper that verified trust and hostname allow the scrape and wrong hostname or untrusted chain prevents it.
An allowed bypass never supplies this evidence or a readiness or interoperability pass [data/5-backlog.csv:EXC-34, EXC-29, WI-101, WI-077, WI-076] [data/4-tests.csv:T-07, T-10, T-11, T-28].
Review EXC-318 through EXC-321 as separate fixed selection points, and list each by asset and exception ID beside its component's reached score only if the approval is active; unapproved points remain in the AC-06 score and AC-07 checks [data/5-backlog.csv:EXC-318, EXC-319, EXC-320, EXC-321] [data/4-tests.csv:T-48].
Keep M-10 evidence reconciliation separate from release acceptance: an excepted or unverified exchange is not an AC-04 pass, and a failed or unknown complete-message limit is not an AC-05 pass.

The backlog supplies these direct dependencies between phases; each listed prerequisite precedes every item named after it [data/5-backlog.csv:phase, depends_on].
The links carry work evidence across phases without changing their sequential order.

| Prerequisite phase | Consuming phase | Direct work-item pairs |
| ------------------ | --------------- | ---------------------------------------------------------------------------------- |
| PH-2 | PH-3 | WI-091 to WI-085 and WI-087; WI-179 to WI-172 and WI-173; WI-194 to WI-186 and WI-187; WI-210 to WI-169 and WI-170; WI-244 to WI-232 and WI-236; WI-319 to WI-272 and WI-275; WI-408 to WI-393; WI-459 to WI-203; WI-496 to WI-201 and WI-206. |
| PH-2 | PH-4.1 | WI-458 to WI-167; WI-459 to WI-188. |
| PH-3 | PH-5 | WI-236 to WI-142. |
| PH-4.1 | PH-4.2 | WI-253 to WI-413. |
| PH-4.1 | PH-4.4 | WI-486 to WI-488. |
| PH-4.1 | PH-5 | WI-034 to WI-009 and WI-010; WI-035 to WI-003 and WI-004; WI-038 to WI-012 and WI-013; WI-043 to WI-005 and WI-006; WI-044 to WI-039 and WI-040; WI-089 to WI-032 and WI-033; WI-113 to WI-041 and WI-042; WI-114 to WI-079 and WI-081; WI-133 to WI-055 and WI-056; WI-163 to WI-023 and WI-024; WI-184 to WI-155 and WI-156; WI-185 to WI-160; WI-237 to WI-151 and WI-152; WI-238 to WI-180 and WI-181; WI-253 to WI-006; WI-255 to WI-006; WI-261 to WI-151 and WI-152; WI-355 to WI-287; WI-412 to WI-006; WI-425 to WI-082; WI-455 to WI-017 and WI-018; WI-460 to WI-461; WI-486 to WI-023. |
| PH-4.2 | PH-5 | WI-031 to WI-015 and WI-016; WI-098 to WI-016; WI-299 to WI-260; WI-446 to WI-016; WI-469 to WI-470. |
| PH-4.2 | PH-6 | WI-469 to WI-002. |
| PH-4.3 | PH-5 | WI-088 to WI-083 and WI-086; WI-111 to WI-071 and WI-074; WI-112 to WI-071, WI-074 and WI-491; WI-137 to WI-285; WI-452 to WI-161 and WI-162; WI-453 to WI-157 and WI-159; WI-454 to WI-116 and WI-118; WI-487 to WI-161. |
| PH-4.3 | PH-6 | WI-111 to WI-014. |
| PH-4.4 | PH-5 | WI-054 to WI-048 and WI-049; WI-090 to WI-069, WI-070 and WI-457; WI-134 to WI-095 and WI-097; WI-135 to WI-059; WI-241 to WI-063 and WI-064; WI-250 to WI-175; WI-290 to WI-490; WI-444 to WI-492; WI-488 to WI-063; WI-493 to WI-494. |
| PH-4.5 | PH-5 | WI-115 to WI-107 and WI-109; WI-326 to WI-286. |
| PH-5 | PH-6 | WI-071 to WI-014; WI-492 to WI-021; WI-495 to WI-021. |

M-03 records approved normal EDB test authentication and isolated rejection evidence for WI-482 through T-56 and T-57.
M-10 uses that evidence to close or explicitly renew EXC-289; the isolated fixture does not qualify as a positive migration case [data/5-backlog.csv:WI-482, EXC-289] [data/4-tests.csv:T-56, T-57].

These milestones record evidence for the applicable subset, not approval of the final system; the acceptance population and thresholds are in [4-requirements-and-acceptance.md:Acceptance criteria you sign off on] and the requirement-to-test links are in [data/4-traceability.csv:acceptance_ids, test_ids].

## Codebase boundary and benchmark

The schedule estimates are based on stated assumptions; see the [planning estimate statement in Implementation sequencing](#implementation-sequencing) for their limits.
Both approaches use the same proposed footprint, phase order and acceptance evidence, with one affected file charged once as the unit of extrapolation.

| Constraint or benchmark | Specification and extrapolation implication |
| ---------------------- | ------------------------------------------------------------------------------ |
| Codebase and data estate | See [Defined scope of delivery](#defined-scope-of-delivery) for the measured estate and the delivery boundaries. |
| Benchmark | The productivity rates for both approaches reflect engineering judgment about the shared charged-file footprint and the work and reviews required at the phase exits [data/5-footprint-allocation.csv:charged, path] [data/5-schedule-assumptions.csv:SA-01 to SA-31]. |
| Target technical stack | The server compiles for Java 21 [pom.xml:L33-L41]; the server and Operator image recipes select OpenJDK 25 headless without pinning a patch or establishing what a deployment runs [quarkus/container/Dockerfile:L19-L28] [operator/Dockerfile:L1-L9]; the Admin and Account Consoles use TypeScript/TSX and the pnpm workspace build [js/package.json:L5-L17] [js/apps/admin-ui/src/main.tsx:file] [js/apps/account-ui/src/main.tsx:file]; proposed changes cover Java and Quarkus provider, registry and policy layers, console browser scripts, and protocol and custody boundaries [3-target-design.md:Target-state architecture]. |
| Codebase scope boundary | P1: 6, P2: 2, P3: 47, P4: 149; total: 204 proposed charged files shared by both approaches [data/5-schedule-basis.csv:SB-011 to SB-015]. |
| Throughput and velocity basis | **Without Blitzy**<br>Person-hours per affected file: ESTIMATED 18.06 (9.57 to 31.11); one-stream elapsed hours per affected file: ESTIMATED 15.13 (9.03 to 26.09)<br>Parallel streams: PH-1 to PH-2: ESTIMATED 1 (1 to 1); PH-3: ESTIMATED 1 (1 to 2); PH-4.1: ESTIMATED 1 (1 to 3); PH-4.2: ESTIMATED 1 (1 to 2); PH-4.3: ESTIMATED 1 (1 to 1); PH-4.4 to PH-4.5: ESTIMATED 1 (1 to 1); PH-5 to PH-6: ESTIMATED 1 (1 to 3)<br>Productive person-hours per person per elapsed hour: ESTIMATED 0.75 (0.65 to 0.85)<br>Effort split by role (share of person-hours): Security architecture: ESTIMATED 0.14 (0.1 to 0.16); Persistence and cluster engineering: ESTIMATED 0.4 (0.35 to 0.4); IAM and provider engineering: ESTIMATED 0.18 (0.16 to 0.2); Verification engineering: ESTIMATED 0.28 (0.28 to 0.35)<br>**With Blitzy**<br>Person-hours per affected file: ESTIMATED 15.51 (8.57 to 28.02); one-stream elapsed hours per affected file: ESTIMATED 12.58 (8.03 to 23)<br>Parallel streams: PH-1 to PH-2: ESTIMATED 1 (1 to 1); PH-3: ESTIMATED 1 (1 to 2); PH-4.1: ESTIMATED 1 (1 to 3); PH-4.2: ESTIMATED 1 (1 to 2); PH-4.3: ESTIMATED 1 (1 to 1); PH-4.4 to PH-4.5: ESTIMATED 1 (1 to 1); PH-5 to PH-6: ESTIMATED 2 (1 to 4)<br>Productive person-hours per person per elapsed hour: ESTIMATED 0.75 (0.65 to 0.85)<br>Effort split by role (share of person-hours): Security architecture: ESTIMATED 0.12 (0.09375 to 0.140625); Persistence and cluster engineering: ESTIMATED 0.36 (0.34375 to 0.375); IAM and provider engineering: ESTIMATED 0.184 (0.15625 to 0.1875); Verification engineering: ESTIMATED 0.336 (0.328125 to 0.375) [data/5-schedule-assumptions.csv:SA-01 to SA-11, SA-13 to SA-23, SA-26 to SA-31] [data/5-schedule-basis.csv:SB-001 to SB-010]. |

For the target technical stack, the Keycloak guide recommends OpenJDK 21 for FIPS 140-2 compliance, including custom container images [docs/guides/server/fips.adoc:L12-L15].
The guide records integration testing on OpenJDK 25, but states that the underlying Bouncy Castle FIPS module is not officially validated on that runtime [docs/guides/server/fips.adoc:L12-L15].
Under RSK-04, verify the CMVP validation scope for the exact module, runtime and operating environment separately from product test results before changing the pin [data/5-backlog.csv:WI-082, WI-432].

The expected value is the planning figure, and the low and high ends use the assumption endpoints that lower or raise the result.
For both approaches, one elapsed hour is one scheduled working hour, with ESTIMATED 40 (40 to 40) elapsed hours per working week [data/5-schedule-assumptions.csv:SA-25].
Gated work starts only after its gate is satisfied, and time spent waiting for a gate is excluded from all elapsed times and milestone finishes.

Phase person-hours are the per-file effort multiplied by that phase's charged files.
Phase elapsed time is the one-stream elapsed time per file multiplied by those files and divided by the assumed parallel streams; milestone finishes sum elapsed phase values in order.
With uneven fixed queues, effective streams are at most the charged files divided by the longest queue, rounded down; overlap requires ready work and independent review [data/5-schedule-assumptions.csv:SA-04, SA-06, SA-16, SA-18, SA-27, SA-28, SA-30, SA-31].
Phase staffing in full-time equivalents (FTE) is phase person-hours divided by the product of phase elapsed hours and productive hours per person per elapsed hour [data/5-schedule-basis.csv:SB-016 to SB-045].
Staffing for each P1 to P4 row is the highest phase FTE in that row, and staffing for the total is the highest phase FTE across the program.
Both exclude phases without charged files.
Calculations use the stored productivity rates and do not round intermediate results.
Published hours and FTE have up to two decimal places, and compression four (two as a percentage).
Low values round down, high values up and expected values to the nearest, with ties to even.
Expected role hours round down to hundredths; the hundredths left over go to the largest remainders, with ties in role-table order, so that roles sum to the pod total.
Other displayed totals can differ from the sum of their parts.

::: {style="break-inside: avoid;"}

The table ranks the largest swings in total person-hours or total elapsed time when one assumption moves from low to high and the others stay at expected [data/5-schedule-assumptions.csv:SA-01, SA-13, SA-02, SA-14, SA-06, SA-18] [data/5-schedule-basis.csv:SB-028, SB-029, SB-043, SB-044].

| Assumption ID | Assumption | Approach | Change in total |
| ------------- | -------------------------------- | ---------------- | ----------------------------- |
| SA-01 | Effort per affected file | Without Blitzy | ESTIMATED 4,394.16 person-hours |
| SA-13 | Effort per affected file | With Blitzy | ESTIMATED 3,967.8 person-hours |
| SA-02 | One-stream elapsed time per affected file | Without Blitzy | ESTIMATED 3,480.24 elapsed hours |
| SA-14 | One-stream elapsed time per affected file | With Blitzy | ESTIMATED 1,938.62 elapsed hours |
| SA-06 | Parallel streams for PH-5 and PH-6 | Without Blitzy | ESTIMATED 1,502.91 elapsed hours |
| SA-18 | Parallel streams for PH-5 and PH-6 | With Blitzy | ESTIMATED 1,405.82 elapsed hours |

Replace the effort and elapsed time per affected file first with observations from comparable work, then confirm the independent cross-cutting queues and reviewer capacity for both approaches.

:::

## Without Blitzy roadmap (traditional GSI delivery)

A traditional global systems integrator performs the repository analysis, design, implementation and independent verification through specialist engineering teams.
Treat this as traditional delivery without AI acceleration and compare the same exit evidence, not just implementation throughput.
See [Codebase boundary and benchmark](#codebase-boundary-and-benchmark) for how to interpret the estimates.

The sequence runs from the gated cluster proof to the rest of the representative component, then domain waves and cross-cutting completion.
Use dedicated review at each protocol boundary before enabling the new algorithm for a peer.

- **TLS hop isolation:** Keycloak's JSSE named groups are JVM-wide [quarkus/runtime/src/main/java/org/keycloak/quarkus/runtime/tls/HybridKeyExchange.java:L97-L107].
  Until groups can be set per listener and outbound client, isolate strict and approved classical routes in separate processes or enforce distinct policies on a TLS-terminating proxy.
  Before enabling a strict route, verify the effective connector policy and the actual hop's TLS 1.3 protocol, approved record cipher and hybrid group, and show refusal of classical-only peers; a proxy frontend result does not qualify the re-encrypted Keycloak backend [data/4-tests.csv:T-04, T-05, T-07, T-08].
- **SAML profile and shared library:** Require the applicable published SAML profiles and qualify both ML-DSA signatures and ML-KEM key transport on the same exact Santuario release before promoting the shared pin [pom.xml:L123] [data/3-replacement-map.csv:FAM-08, FAM-09].
  Before enabling either change for a partner, verify the complete signed or encrypted exchange with the service provider or identity provider by binding and direction, including size limits at intermediaries and the receiver [data/4-tests.csv:T-19, T-20, T-37].
- **Realm signing and reader recovery:** Publish the new public signing key in JWKS alongside the current one, then prove that each affected client can resolve the new key ID and verify a test token before switching issuance for that client [data/4-tests.csv:T-13, T-25].
  Rehearse restoring the prior signer without rolling back reader support; keep verification keys and readers for both authorized generations until outstanding tokens expire, key caches have refreshed, and in-flight requests have settled [data/4-tests.csv:T-25, T-32].

::: {style="break-inside: avoid;"}

### Phased codebase schedule and sizing

The timeline gives elapsed hours (h) and staffing in full-time equivalents (FTE) [data/5-schedule-basis.csv:SB-016 to SB-030].
Each P1 to P4 row shows the highest phase FTE in that row, and the total shows the highest phase FTE across the program.
Both exclude phases without charged files.

| Phase | Timeline with staffing | Person-hours | Engineering deliverable |
| ------------------ | -------------------------------- | ------------------ | -------------------------------- |
| P1 Proof slice | Elapsed: ESTIMATED 90.78 (54.18 to 156.54) h; staffing: ESTIMATED 1.59 (0.43 to 5.31) FTE | ESTIMATED 108.36 (57.42 to 186.66) | PH-1 through M-01: cluster certificate SPI, fresh bidirectional mutual TLS, membership and cache evidence. |
| P2 Representative component | Elapsed: ESTIMATED 30.26 (9.03 to 52.18) h; staffing: ESTIMATED 1.59 (0.43 to 10.61) FTE | ESTIMATED 36.12 (19.14 to 62.22) | PH-2 and PH-3 through M-03: PER dispositions, capacity, parity and rollback. |
| P3 Domain waves | Elapsed: ESTIMATED 711.11 (195.65 to 1,226.23) h; staffing: ESTIMATED 1.59 (0.43 to 15.91) FTE | ESTIMATED 848.82 (449.79 to 1,462.17) | PH-4.1 to PH-4.5 through M-08: component treatments and partner gates. |
| P4 Cross-cutting and completion | Elapsed: ESTIMATED 2,254.37 (448.49 to 3,887.41) h; staffing: ESTIMATED 1.59 (0.43 to 15.91) FTE | ESTIMATED 2,690.94 (1,425.93 to 4,635.39) | PH-5 and PH-6 through M-10: joint migration, defaults and final reconciliation. |
| Total | Elapsed: ESTIMATED 3,086.52 (707.35 to 5,322.36) h; peak staffing: ESTIMATED 1.59 (0.43 to 15.91) FTE | ESTIMATED 3,684.24 (1,952.28 to 6,346.44) | Full codebase through M-10. |

:::

## Blitzy transformation roadmap

See [Codebase boundary and benchmark](#codebase-boundary-and-benchmark) for how to interpret the estimates.

- **Independent qualification:** Within the relevant phases, teams can independently test Quarkus listener and outbound client TLS on isolated routes, prepare SAML binding and message-size fixtures, and rehearse OIDC client key refresh and reader recovery with synthetic tokens once their respective prerequisites are met [data/4-tests.csv:T-04, T-07, T-25, T-32, T-37].
- **Serial gates:** Keep phase exits in order and require human sign-off before cutover on the actual TLS hops, SAML profiles and partner exchanges, and OIDC key publication and reader readiness, including capacity and rollback evidence.
  If key transport requires a different Santuario candidate, repeat both signature and key-transport qualification on the replacement; neither result carries forward from the previous release [data/5-backlog.csv:WI-024, WI-156, WI-433, WI-434].
- **Schedule extrapolation:** Apply the assisted productivity rates and parallel-stream assumptions to the shared charged-file footprint; the basis links each result to the assumptions that drive it [data/5-schedule-assumptions.csv:SA-13 to SA-24, SA-29 to SA-31] [data/5-schedule-basis.csv:SB-031 to SB-045].
  Keep size classes ordinal and do not count overlap across phase gates; both approaches require the same release evidence.

### Phased codebase schedule and sizing

The timeline gives elapsed hours (h) and staffing in full-time equivalents (FTE) [data/5-schedule-basis.csv:SB-031 to SB-045].
Each P1 to P4 row shows the highest phase FTE in that row, and the total shows the highest phase FTE across the program.
Both exclude phases without charged files.

| Phase | Timeline with staffing | Person-hours | Execution and verification |
| --------------- | ------------------------------- | --------------- | --------------------------------------- |
| P1 Proof slice | Elapsed: ESTIMATED 75.48 (48.18 to 138) h; staffing: ESTIMATED 1.64 (0.43 to 5.37) FTE | ESTIMATED 93.06 (51.42 to 168.12) | PH-1 through M-01: qualify the TLS authentication profile and exact implementations; verify the new chain, membership, cache operation and rollback. |
| P2 Representative component | Elapsed: ESTIMATED 25.16 (8.03 to 46) h; staffing: ESTIMATED 1.64 (0.43 to 10.74) FTE | ESTIMATED 31.02 (17.14 to 56.04) | PH-2 and PH-3 through M-03: resolve PER parameters and priority work, apply remaining treatments and verify capacity, parity and rollback. |
| P3 Domain waves | Elapsed: ESTIMATED 591.26 (173.98 to 1,081) h; staffing: ESTIMATED 1.64 (0.43 to 16.11) FTE | ESTIMATED 728.97 (402.79 to 1,316.94) | PH-4.1 to PH-4.5 through M-08: migrate domain work and capture prerequisites. |
| P4 Cross-cutting and completion | Elapsed: ESTIMATED 937.21 (299.11 to 3,427) h; staffing: ESTIMATED 3.29 (0.43 to 21.48) FTE | ESTIMATED 2,310.99 (1,276.93 to 4,174.98) | PH-5 and PH-6 through M-10: verify trust and peer gates, retire defaults and reconcile. |
| Total | Elapsed: ESTIMATED 1,629.11 (529.31 to 4,692) h; peak staffing: ESTIMATED 3.29 (0.43 to 21.48) FTE | ESTIMATED 3,164.04 (1,748.28 to 5,716.08) | Full codebase through M-10 against the same acceptance evidence. |

### Program milestones by sequence step

Dashed sequence spans denote phases that are conditional on a gate, not missing positions or parallel work [data/5-schedule-basis.csv:Milestone sequence].
Diamonds mark ordinal milestone steps; the label beside each diamond gives the estimated cumulative finish for the assisted approach in elapsed hours [data/5-schedule-basis.csv:SB-048, SB-051, SB-054, SB-057, SB-060, SB-182, SB-063, SB-066, SB-069, SB-072].

![Phase spans by sequence step, with ESTIMATED finishes for the assisted approach beside each milestone diamond](charts/5-milestone-sequence.svg)

| Milestone | Step start | Step end | Rollup | Domain | Conditional span |
| ---------- | ---------: | -------: | ------ | ---------------------- | ---------------- |
| M-01 | 1 | 1 | P1 | Server platform | Yes |
| M-02 | 2 | 2 | P2 | Server platform | Yes |
| M-03 | 3 | 3 | P2 | Server platform | Yes |
| M-04 | 4 | 4 | P3 | Protocols and identity | Yes |
| M-05 | 5 | 5 | P3 | Server platform | Yes |
| M-06 | 6 | 6 | P3 | User interfaces | Yes |
| M-07 | 7 | 7 | P3 | Identity integration | Yes |
| M-08 | 8 | 8 | P3 | Cluster operations | Yes |
| M-09 | 9 | 9 | P4 | None | Yes |
| M-10 | 10 | 10 | P4 | None | No |

::: {style="break-inside: avoid;"}

### Milestone catalog

Finishes are cumulative elapsed hours through each milestone [data/5-schedule-basis.csv:Milestone finish comparison].

| ID | Step | Workstream | With Blitzy | Without Blitzy | Exit criterion |
| ------- | -----: | -------------- | -------------- | -------------- | ---------------------------------------------- |
| M-01 | 1 | Proof slice | ESTIMATED 75.48 (48.18 to 138) h | ESTIMATED 90.78 (54.18 to 156.54) h | After G1, record the cluster exchange in [Proposed proof slice](#proposed-proof-slice): fresh mutual TLS in both roles, validated new chain, expected membership and cache operation, with trust refusal, capacity and rollback evidence. |
| M-02 | 2 | Sample first pass | ESTIMATED 75.48 (48.18 to 138) h | ESTIMATED 90.78 (54.18 to 156.54) h | Record PER Band 1 and parameter-resolution dispositions and remaining scoped gates. |
| M-03 | 3 | Sample remainder | ESTIMATED 100.64 (56.21 to 184) h | ESTIMATED 121.04 (63.21 to 208.72) h | PH-3: Close the first project with PER parity (T-47), complete-message capacity and rollback (T-32); record applicable hybrid, rotation and partner results, with pending work and exceptions separate from passes. |
| M-04 | 4 | Protocols and identity | ESTIMATED 540.94 (149.89 to 989) h | ESTIMATED 650.59 (168.56 to 1,121.87) h | PH-4.1: Record protocol and credential treatments and prerequisites for PH-5; record complete encoded message sizes, effective limits and fit at applicable boundaries, with approved scoped exceptions and pending work separate from passes. |
| M-05 | 5 | Server platform | ESTIMATED 591.26 (165.95 to 1,081) h | ESTIMATED 711.11 (186.62 to 1,226.23) h | PH-4.2: Record Quarkus runtime and connector treatments, agreed compatibility, release prerequisites and rollback evidence; record approved scoped exceptions and pending work separately from passes. |
| M-06 | 6 | User interfaces | ESTIMATED 654.16 (206.1 to 1,196) h | ESTIMATED 786.76 (231.77 to 1,356.68) h | Record console hardening, supported policy and key-administration checks, and user-visible parity. |
| M-07 | 7 | Identity integration | ESTIMATED 691.9 (230.19 to 1,265) h | ESTIMATED 832.15 (258.86 to 1,434.95) h | Record work dispositions and directory and broker peer prerequisites. |
| M-08 | 8 | Cluster operations | ESTIMATED 691.9 (230.19 to 1,265) h | ESTIMATED 832.15 (258.86 to 1,434.95) h | Record work dispositions and Operator prerequisites. |
| M-09 | 9 | Cross-cutting | ESTIMATED 1,629.11 (529.31 to 4,692) h | ESTIMATED 3,086.52 (707.35 to 5,322.36) h | Record profile, provider, certificate, custody, capacity and per-peer outcomes without passing open gates; qualify each FIPS WebAuthn rollout profile separately from the scoped non-FIPS enrollment. |
| M-10 | 10 | Completion | ESTIMATED 1,629.11 (529.31 to 4,692) h | ESTIMATED 3,086.52 (707.35 to 5,322.36) h | PH-6/G7: Use T-48 to reconcile the pinned release census, search coverage, class evidence and baseline and new asset dispositions to the closing CBOM and exception register, with no unexplained omissions; review agility and retirement evidence and close or renew exceptions, keeping only active approved scopes; withhold release if any criterion is unmet, including a missing AC-04 counterparty pass or a failed or unknown AC-05 limit, neither of which an exception can satisfy. |

:::

::: {style="break-before: page; break-inside: avoid;"}

### Milestone finish comparison

The chart and table report cumulative finishes in elapsed hours [data/5-schedule-basis.csv:Milestone finish comparison].

![ESTIMATED milestone finishes with and without Blitzy: bars show expected finishes, and lines show the low-to-high ranges](charts/5-milestone-finish.svg)

| Milestone | Without Blitzy | With Blitzy |
| ------------------ | ----------------------------------------- | ----------------------------------------- |
| M-01 | ESTIMATED 90.78 (54.18 to 156.54) h | ESTIMATED 75.48 (48.18 to 138) h |
| M-02 | ESTIMATED 90.78 (54.18 to 156.54) h | ESTIMATED 75.48 (48.18 to 138) h |
| M-03 | ESTIMATED 121.04 (63.21 to 208.72) h | ESTIMATED 100.64 (56.21 to 184) h |
| M-04 | ESTIMATED 650.59 (168.56 to 1,121.87) h | ESTIMATED 540.94 (149.89 to 989) h |
| M-05 | ESTIMATED 711.11 (186.62 to 1,226.23) h | ESTIMATED 591.26 (165.95 to 1,081) h |
| M-06 | ESTIMATED 786.76 (231.77 to 1,356.68) h | ESTIMATED 654.16 (206.1 to 1,196) h |
| M-07 | ESTIMATED 832.15 (258.86 to 1,434.95) h | ESTIMATED 691.9 (230.19 to 1,265) h |
| M-08 | ESTIMATED 832.15 (258.86 to 1,434.95) h | ESTIMATED 691.9 (230.19 to 1,265) h |
| M-09 | ESTIMATED 3,086.52 (707.35 to 5,322.36) h | ESTIMATED 1,629.11 (529.31 to 4,692) h |
| M-10 | ESTIMATED 3,086.52 (707.35 to 5,322.36) h | ESTIMATED 1,629.11 (529.31 to 4,692) h |

:::

### Person-hours for sized codebase work

The main chart panel and the phase-and-domain table show sized person-hours [data/5-schedule-basis.csv:Person-hours by phase and domain].
The smaller phases repeat phase totals rather than adding to them [data/5-schedule-basis.csv:Smaller phases].
In the sized schedule, zero effort or elapsed time means the phase charges no new file, not that it requires no work [data/5-schedule-basis.csv:SB-079, SB-094, SB-109 to SB-123].
Phase and domain pairs that the chart and table omit have zero sized effort because they charge no files.
This includes PH-3 / Protocols and identity (WI-497) in both approaches; see [Technical governance](#technical-governance) for the separate estimates [data/5-backlog.csv:WI-497] [data/5-schedule-basis.csv:SB-132, SB-133].
The symbol `*` marks a conditional row in the chart and tables.

![ESTIMATED person-hours by phase and domain: bars show expected effort, and lines show the low-to-high ranges, including detail panels for smaller phases and technical governance](charts/5-person-hours.svg)

#### Person-hours by phase and domain

| Milestone and scope | Charged files | Without Blitzy | With Blitzy |
| --------------------------------- | -------------: | --------------------------- | --------------------------- |
| M-01\* / Server platform | 6 | ESTIMATED 108.36 (57.42 to 186.66) person-hours | ESTIMATED 93.06 (51.42 to 168.12) person-hours |
| M-02\* / Server platform | 0 | ESTIMATED 0 (0 to 0) person-hours | ESTIMATED 0 (0 to 0) person-hours |
| M-03\* / Server platform | 2 | ESTIMATED 36.12 (19.14 to 62.22) person-hours | ESTIMATED 31.02 (17.14 to 56.04) person-hours |
| M-04\* / Protocols and identity | 35 | ESTIMATED 632.1 (334.95 to 1,088.85) person-hours | ESTIMATED 542.85 (299.95 to 980.7) person-hours |
| M-05\* / Server platform | 4 | ESTIMATED 72.24 (38.28 to 124.44) person-hours | ESTIMATED 62.04 (34.28 to 112.08) person-hours |
| M-06\* / User interfaces | 5 | ESTIMATED 90.3 (47.85 to 155.55) person-hours | ESTIMATED 77.55 (42.85 to 140.1) person-hours |
| M-07\* / Identity integration | 3 | ESTIMATED 54.18 (28.71 to 93.33) person-hours | ESTIMATED 46.53 (25.71 to 84.06) person-hours |
| M-08\* / Cluster operations | 0 | ESTIMATED 0 (0 to 0) person-hours | ESTIMATED 0 (0 to 0) person-hours |
| M-09\* / Cluster operations | 3 | ESTIMATED 54.18 (28.71 to 93.33) person-hours | ESTIMATED 46.53 (25.71 to 84.06) person-hours |
| M-09\* / Identity integration | 12 | ESTIMATED 216.72 (114.84 to 373.32) person-hours | ESTIMATED 186.12 (102.84 to 336.24) person-hours |
| M-09\* / Protocols and identity | 113 | ESTIMATED 2,040.78 (1,081.41 to 3,515.43) person-hours | ESTIMATED 1,752.63 (968.41 to 3,166.26) person-hours |
| M-09\* / Server platform | 17 | ESTIMATED 307.02 (162.69 to 528.87) person-hours | ESTIMATED 263.67 (145.69 to 476.34) person-hours |
| M-09\* / User interfaces | 4 | ESTIMATED 72.24 (38.28 to 124.44) person-hours | ESTIMATED 62.04 (34.28 to 112.08) person-hours |
| M-10 / Cluster operations | 0 | ESTIMATED 0 (0 to 0) person-hours | ESTIMATED 0 (0 to 0) person-hours |
| M-10 / Identity integration | 0 | ESTIMATED 0 (0 to 0) person-hours | ESTIMATED 0 (0 to 0) person-hours |
| M-10 / Protocols and identity | 0 | ESTIMATED 0 (0 to 0) person-hours | ESTIMATED 0 (0 to 0) person-hours |
| M-10 / Server platform | 0 | ESTIMATED 0 (0 to 0) person-hours | ESTIMATED 0 (0 to 0) person-hours |
| M-10 / User interfaces | 0 | ESTIMATED 0 (0 to 0) person-hours | ESTIMATED 0 (0 to 0) person-hours |

#### Smaller phases

| Milestone and scope | Without Blitzy | With Blitzy |
| ------------------------ | -------------------------------------- | -------------------------------------- |
| M-01\* | ESTIMATED 108.36 (57.42 to 186.66) person-hours | ESTIMATED 93.06 (51.42 to 168.12) person-hours |
| M-02\* | ESTIMATED 0 (0 to 0) person-hours | ESTIMATED 0 (0 to 0) person-hours |
| M-03\* | ESTIMATED 36.12 (19.14 to 62.22) person-hours | ESTIMATED 31.02 (17.14 to 56.04) person-hours |
| M-05\* | ESTIMATED 72.24 (38.28 to 124.44) person-hours | ESTIMATED 62.04 (34.28 to 112.08) person-hours |
| M-06\* | ESTIMATED 90.3 (47.85 to 155.55) person-hours | ESTIMATED 77.55 (42.85 to 140.1) person-hours |
| M-07\* | ESTIMATED 54.18 (28.71 to 93.33) person-hours | ESTIMATED 46.53 (25.71 to 84.06) person-hours |
| M-08\* | ESTIMATED 0 (0 to 0) person-hours | ESTIMATED 0 (0 to 0) person-hours |
| M-10 | ESTIMATED 0 (0 to 0) person-hours | ESTIMATED 0 (0 to 0) person-hours |

#### Technical governance

Governance effort multiplies the number of named work items by the assumed person-hours per item and is not added to sized engineering hours [data/5-schedule-assumptions.csv:SA-12, SA-24] [data/5-schedule-basis.csv:Technical governance].

| Milestone and scope | Without Blitzy | With Blitzy |
| ------------------------------ | ----------------------------------- | ----------------------------------- |
| M-01\* / WP-03 | ESTIMATED 18 (6 to 40) person-hours | ESTIMATED 16 (6 to 36) person-hours |
| M-02\* / WP-03 | ESTIMATED 36 (12 to 80) person-hours | ESTIMATED 32 (12 to 72) person-hours |
| M-03\* / WP-03 and WP-08 | ESTIMATED 72 (24 to 160) person-hours | ESTIMATED 64 (24 to 144) person-hours |
| M-04\* / WP-03 | ESTIMATED 36 (12 to 80) person-hours | ESTIMATED 32 (12 to 72) person-hours |
| M-05\* / WP-03 | ESTIMATED 36 (12 to 80) person-hours | ESTIMATED 32 (12 to 72) person-hours |
| M-06\* / WP-03 | ESTIMATED 36 (12 to 80) person-hours | ESTIMATED 32 (12 to 72) person-hours |
| M-07\* / WP-03 | ESTIMATED 36 (12 to 80) person-hours | ESTIMATED 32 (12 to 72) person-hours |
| M-08\* / WP-03 | ESTIMATED 36 (12 to 80) person-hours | ESTIMATED 32 (12 to 72) person-hours |
| M-09\* / WP-01 and WP-03 | ESTIMATED 54 (18 to 120) person-hours | ESTIMATED 48 (18 to 108) person-hours |
| M-10 / WP-10 | ESTIMATED 108 (36 to 240) person-hours | ESTIMATED 96 (36 to 216) person-hours |

### Quantitative comparison summary

The benchmark slice represents one affected file in one stream, not an observed run [data/5-schedule-basis.csv:SB-154 to SB-156].
For comparable values on the same files, net compression is one minus the ratio of the value with Blitzy to the nonzero value without Blitzy, expressed as a percentage [data/5-schedule-basis.csv:SB-154 to SB-168].
The low end pairs the high value with Blitzy with the low value without Blitzy, and the high end reverses those endpoints.
Negative compression means the value with Blitzy is higher.

| Metric | Without | With | Net compression |
| ---------------------- | ------------------------ | ------------------------ | ------------------------------ |
| Benchmark slice | ESTIMATED 15.13 (9.03 to 26.09) h | ESTIMATED 12.58 (8.03 to 23) h | ESTIMATED 16.85% (-154.71% to 69.23%) |
| First project | ESTIMATED 121.04 (63.21 to 208.72) h | ESTIMATED 100.64 (56.21 to 184) h | ESTIMATED 16.85% (-191.1% to 73.07%) |
| Full codebase | ESTIMATED 3,086.52 (707.35 to 5,322.36) h | ESTIMATED 1,629.11 (529.31 to 4,692) h | ESTIMATED 47.22% (-563.33% to 90.06%) |
| Total sized engineering hours | ESTIMATED 3,684.24 (1,952.28 to 6,346.44) person-hours | ESTIMATED 3,164.04 (1,748.28 to 5,716.08) person-hours | ESTIMATED 14.12% (-192.79% to 72.46%) |
| Peak engineering staffing | ESTIMATED 1.59 (0.43 to 15.91) FTE | ESTIMATED 3.29 (0.43 to 21.48) FTE | ESTIMATED -106.58% (-4,876% to 97.25%) |

## First project scope

The proposed first project covers P1 and P2, eight of the 204 distinct charged paths, and closes at M-03; it does not include any domain wave [data/5-schedule-basis.csv:First project charged files].
Limit the proof to the selected Keycloak cluster peer exchange, then apply the remaining PER treatments only at their applicable profile, compatibility and rollback gates.
See [Codebase boundary and benchmark](#codebase-boundary-and-benchmark) for how to interpret the estimates.

::: {style="border: 1pt solid #173b5c; padding: 6pt 8pt; break-inside: avoid;"}

| Proposed step | Work and evidence |
| ------------------- | --------------------------------------------------------------------------------- |
| **Analyze** | Use WI-166 to resolve the effective cluster algorithm, provider and trust inputs; use WI-154 to qualify the published TLS authentication profile and exact supporting versions, including both credential backends. |
| **Build** | After G1, use WI-153 to provision ML-DSA-65 cluster certificates through the SPI; stage matching credentials and trust on qualified nodes without changing external HTTPS or realm signing. |
| **Close parity** | At M-01, require [proof closure](#proposed-proof-slice), including refusal when trust is not ready and restoration of the matching prior credentials and trust; by M-03, verify the remaining PER parity, capacity and rollback cases. |

:::

### Building block view

| Block | Responsibility | Dependencies |
| ---------------------- | ----------------------------------------- | ------------------------------------- |
| Certificate SPI and provider factory | Select and provision the approved ML-DSA-65 node credential and keep certificate selection at the existing SPI [model/infinispan/src/main/java/org/keycloak/jgroups/certificates/DefaultJGroupsCertificateProviderFactory.java:L105-L150]. | FAM-03, DE-06, WI-166 and WI-154; exact supported runtime, provider and JGroups version. |
| Database-backed credentials | Round-trip the encoded certificate and key through server configuration and verify reloading at each node [model/infinispan/src/main/java/org/keycloak/jgroups/certificates/DatabaseJGroupsCertificateProvider.java:L92-L151, L217-L222]. | Certificate SPI, database storage and serializer, LC-074 and LC-075. |
| File-backed credentials | Load the approved key and trust stores, verifying the configured consumer can read both and apply intended trust during rotation [model/infinispan/src/main/java/org/keycloak/jgroups/certificates/DefaultJGroupsCertificateProviderFactory.java:L105-L117] [model/infinispan/src/main/java/org/keycloak/jgroups/certificates/FileJGroupsCertificateProvider.java:L43-L65]. | Certificate SPI, keystore and truststore, LC-076. |
| JGroups channel and verification | Authenticate the remote node in both roles and verify membership, cache operation and recovery without reusing an existing handshake. | EXT-41 and EXT-84, FR-33, both credential paths, T-11, T-12, T-32, T-33 and T-39. |

### Provided and required interface contracts

| Interface | Contract | Provided by | Required by |
| --------------------- | --------------------------------------- | ---------------------- | ------------------ |
| Certificate SPI | Supply matching identity and trust managers from the selected backend; reject a credential that cannot be read or does not satisfy effective policy. | Cluster certificate provider | JGroups TLS on each node |
| Database credential read and write | Round-trip the complete chain and private-key encoding under approved access controls and confirm reloaded material matches the deployment configuration. | Database-backed provider and server configuration storage | Certificate SPI and peer readiness checks |
| File key and trust stores | Load the paired stores, including approved overlap when supported; fail readiness if either is unreadable or cannot establish the required trust. | Node operator and file-backed provider | Certificate SPI and peer readiness checks |
| EXT-41 outbound and EXT-84 inbound | Validate the peer's configured identity and new chain in fresh mutual TLS in both roles before counting authenticated membership or cache success [data/3-external-interfaces.csv:EXT-41, EXT-84]. | Each qualified Keycloak node as both initiator and responder | The other node and T-12 verification |
| Readiness and rollback record | Identify the actual chains, peer roles, capacity, trust decisions and membership outcome; restore matching credentials and trust across affected nodes if qualification fails. | Cluster and verification engineering | M-01 and M-03 sign-off |

::: {style="break-inside: avoid;"}

### Verification pod sizing

Multiply the combined P1 and P2 person-hours by each assumed assisted role share, then divide each role's hours by the product of elapsed hours through M-03 and productive hours per person per elapsed hour to obtain average full-time equivalents [data/5-schedule-assumptions.csv:SA-19 to SA-23] [data/5-schedule-basis.csv:SB-170 to SB-179].
The pod's total effort is the combined P1 and P2 person-hours, and its total staffing uses that effort over the productive window through M-03.
Each role's range is marginal: the role endpoints need not occur together and do not add up to the pod's range endpoints.

| Role | Full-time equivalents | Person-hours | Responsibility |
| --------------------- | ---------------------- | ------------------- | -------------------------------------- |
| Security architecture | ESTIMATED 0.2 (0.04 to 0.87) | ESTIMATED 14.89 (6.42 to 31.53) | Own profile and trust policy gates and EXC-47 decisions. |
| Persistence and cluster engineering | ESTIMATED 0.59 (0.15 to 2.31) | ESTIMATED 44.67 (23.56 to 84.06) | Own the certificate SPI, both credential backends, membership and coordinated recovery. |
| IAM and provider engineering | ESTIMATED 0.3 (0.06 to 1.16) | ESTIMATED 22.83 (10.71 to 42.03) | Qualify the exact TLS runtime, provider and resolved library in both handshake roles; stage the passive realm key for WI-236 without activating it. |
| Verification engineering | ESTIMATED 0.55 (0.14 to 2.31) | ESTIMATED 41.69 (22.49 to 84.06) | Collect chain validation, capacity, refusal, cache, parity and rollback evidence. |
| Verification pod total | ESTIMATED 1.64 (0.43 to 6.14) | ESTIMATED 124.08 (68.56 to 224.16) | Close first-project evidence through M-03. |

:::

### Architecture decision records

| ADR identifier and title | Decision | Considered alternatives | Technical consequence |
| ------------------------ | ------------------------- | ----------------------- | ---------------------------- |
| ADR-01 Replace cluster certificates at the SPI | Target ML-DSA-65 through the existing certificate SPI after the FAM-03 gate. | Change unrelated listener certificates, or assume that primitive or X.509 support is sufficient for TLS authentication. | Only the qualified cluster hop and exact implementation are in the proof; other endpoints keep their own gates. |
| ADR-02 Stage trust before changing presentation | Use rolling rotation only after every participating node trusts both credentials in both roles; coordinate the change across isolated or drained nodes otherwise. | Change presentation before trust is ready, or assume the same overlap capability for both backends. | T-12 verifies a lagging node in both roles and blocks rotation when trust is missing; a coordinated change is not a rolling pass. |
| ADR-03 Restore credentials and trust together | Retain the prior authorized credential and trust sets and restore them together if readiness, authentication, membership or cache checks fail. | Roll back presentation alone, or leave departing trust active indefinitely. | Require T-32 to confirm fresh bidirectional authentication, expected membership and cache access after coordinated restoration. |

## Migration strategy

Qualify each exchange in [data/3-external-interfaces.csv:interface_id, direction, required_capability], with a named owner, peer role, version and topology, current and proposed algorithms, complete-message limit, verification criteria and rollback route.
Notify partner and operations owners before activating or retiring a profile; share the proposed capability, compatibility criteria, test plan and reversal procedure, then record the results by exchange and peer.
Canary on scoped policy, compare functional parity and preserve a known-good route before moving peers to strict settings.
An unknown deployment combination stays behind its gate or an authorized, expiring exception; record residual risk and never mark it as passed.
Route long-lived credentials and personal or audit records over qualified hybrid hops instead of classical exception routes where feasible.
If no qualified route is available, limit the exception to the named peer, exchange, hop and minimum necessary data; exclude long-lived fields that the peer does not need [3-target-design.md:Replacement map and gates] [data/3-replacement-map.csv:FAM-01].
For tokens and assertions still protected by legacy key management, minimize forwarding and retained copies, set an approved retention limit, and require the peer or storage owner to confirm where ciphertext is kept and how it is deleted at that limit [data/3-replacement-map.csv:FAM-06, FAM-09, FAM-15].
Record which data still crosses classical hops or remains in legacy envelopes outside protected hops; hybrid transport cannot protect those copies or traffic already recorded.

The default outbound HTTP client factory applies the truststore provider's store and hostname verification policy only when the provider exists and returns a non-null truststore [services/src/main/java/org/keycloak/connections/httpclient/DefaultHttpClientFactory.java:L245-L255].
Otherwise it logs a warning and applies no provider truststore; disabling the trust manager is a separate setting [services/src/main/java/org/keycloak/connections/httpclient/DefaultHttpClientFactory.java:L245-L262].
Verify the effective trust path independently for any other outbound stack.

| Exchange or boundary | Proposed coexistence and enablement | Notice, verification and rollback |
| -------------------- | ----------------------------------------- | --------------------------------------- |
| Main listener, proxy and management | Stage hybrid TLS on each qualified Keycloak listener or re-encrypted backend; isolate approved classical routes and keep management metrics distinct from administration [data/3-external-interfaces.csv:EXT-01, EXT-34, EXT-36, EXT-140] [Technical Specification:5.1.1]. | Notify platform and routing owners; have the proxy owner qualify client-facing TLS separately, outside Keycloak acceptance, and restore only the affected hop [docs/guides/server/reverseproxy.adoc:L16-L34] [data/3-external-interfaces.csv:EXT-85]. |
| Health probes and kubelet | Qualify health on management by default or main when configured; keep independent health clients separate from Operator-configured kubelet probes [docs/guides/observability/health.adoc:L76-L102] [quarkus/config-api/src/main/java/org/keycloak/config/ManagementOptions.java:L36-L49] [data/3-external-interfaces.csv:EXT-35, EXT-62]. | Notify each probe owner; verify the configured scheme and restore the prior probe route independently of reverse routing. |
| Outbound HTTP, LDAP, JDBC, SMTP, cache, telemetry, logs and Kubernetes API | Select client protocol and trust independently of inbound listeners; retain classical access only on approved scoped routes [data/3-external-interfaces.csv:EXT-09, EXT-13, EXT-27, EXT-32, EXT-33, EXT-37, EXT-38, EXT-39, EXT-123, EXT-151]. | Notify service owners; verify each outbound client, including Operator Secret reads and creation separately, and restore the affected route or client configuration. |
| Forward proxy | Qualify host routing and configured proxy authentication for Apache and Vert.x without changing ownership of the origin exchange [data/3-external-interfaces.csv:EXT-65, EXT-150]. | Notify the proxy owner; verify any Apache HTTPS proxy hop apart from the tunneled origin, claim no TLS for the Vert.x HTTP proxy hop, and restore the approved mapping [docs/guides/server/outgoinghttp.adoc:L116-L150] [quarkus/runtime/src/main/java/org/keycloak/quarkus/runtime/httpclient/VertxHttpClientProvider.java:L285-L305]. |
| OIDC, OAuth, broker signatures and encrypted tokens | Publish old and new eligible public keys together during rotation, advertise the realm-wide offer per discovery field and enforce client and peer eligibility separately at request time; do not substitute a bare ML-KEM primitive for a JOSE key-management profile [data/3-replacement-map.csv:FAM-04, FAM-05, FAM-06, FAM-14, FAM-15] [data/4-traceability.csv:FR-02]. | Notify relying parties and brokers of key IDs, encoding and claims compatibility. |
| SAML, security event receivers and wallet roles | Stage SAML by binding and direction (FAM-08, FAM-09) and security events by delivery mode (FAM-11); qualify EXT-20 issued credential signatures (FAM-12), EXT-21 wallet presentation (FAM-06 for encrypted-response key management), and EXT-57 verifier request-object signing (FAM-277) separately [data/3-replacement-map.csv:FAM-06, FAM-08, FAM-09, FAM-11, FAM-12, FAM-277] [data/3-external-interfaces.csv:EXT-20, EXT-21, EXT-57] | Use the per-exchange checks below to confirm delivery and complete-message fit at each actual recipient and rehearse each rollback separately; wallet support and fit are unknown until verified. |
| Passkeys, OTP and password credentials | Stage new enrollment against document 2's [Future-state business rules](2-business-rules-and-security.md#future-state-business-rules) and preserve existing authorized credentials during coexistence. | Notify browser, authenticator and user-support owners and test compatible enrollment and refusal independently. |
| Cluster, Operator-to-server and custody | Stage trust, rollout and rotation across peers, verifying authenticated membership and separate Keycloak hops; back up key and secret stores before changing format [data/3-external-interfaces.csv:EXT-40, EXT-41] [data/3-replacement-map.csv:FAM-03, FAM-21]. | Notify node, Operator and backup owners; verify old and new reads and rehearse paired recovery; do not remove the last authorized key or trust anchor. |

For OIDC, OAuth and broker tokens, restore issuance separately while retaining authorized verification and decryption profiles and keys for both generations.
For SAML, security events and wallet exchanges, restore outbound settings without removing reader support, metadata or keys needed for still-authorized messages from either generation.
For passkeys, reverse enrollment independently of sign-in under [WebAuthn rollout and recovery](#webauthn-rollout-and-recovery).
For OTP and passwords, restore the approved policy without reverting credential state.

Realm asymmetric token signing uses an active key matching the signing use and algorithm [services/src/main/java/org/keycloak/crypto/ServerAsymmetricSignatureSignerContext.java:L32] [services/src/main/java/org/keycloak/keys/DefaultKeyManager.java:L88-L102].
Verification by key ID can use an active or passive key matching that ID, use and algorithm, but not a disabled key [services/src/main/java/org/keycloak/crypto/ServerAsymmetricSignatureVerifierContext.java:L33] [services/src/main/java/org/keycloak/keys/DefaultKeyManager.java:L108-L129] [core/src/main/java/org/keycloak/crypto/KeyStatus.java:L21-L36].
JWKS publishes enabled keys with a public key that can be represented as a JWK [services/src/main/java/org/keycloak/protocol/oidc/utils/JWKSServerUtils.java:L38-L43, L60-L69].
OIDC discovery derives signing algorithm lists from registered provider factories, not from a particular client's settings or from the keys available in the realm [services/src/main/java/org/keycloak/protocol/oidc/OIDCWellKnownProvider.java:L138-L145, L271-L295].

Publish eligible old and new public keys together and require each affected reader to refresh or import and verify before switching the signer, as specified in the M-09 handoff.
When reversing issuance, keep the matching eligible public verification keys and protected decryption keys for authorized objects from both generations, including those already issued during the canary [data/4-tests.csv:T-25, T-26, T-32].
For a legacy offline JWS without a `kid`, the token decoder selects the realm's active signing key for the signature algorithm in the header [services/src/main/java/org/keycloak/jose/jws/DefaultTokenManager.java:L96-L114].
For a client JWE without a `kid`, the client JWT decoder selects an active realm encryption key matching the algorithm in the JWE header [services/src/main/java/org/keycloak/jose/jws/DefaultTokenManager.java:L131-L160].
For those two readers, preserve the required active key on the approved continuity route while authorized objects still depend on it; merely retaining a passive key is not enough.

For a legacy encrypted restart cookie with no `kid` in the outer JWE, the restart-cookie reader selects both the realm's active internal encryption key and active internal signing key to verify and decrypt the envelope before decoding the inner JWS [services/src/main/java/org/keycloak/protocol/RestartLoginCookie.java:L179-L205].
Keep both approved keys selected as the active keys on the scoped legacy cookie reader while outstanding authorized cookies need them.
If cutover or rollback would change either selected key, first drain the outstanding legacy cookies or reissue them on an approved path that does not depend on the old active key selections.
Do not broaden algorithm, key-use or peer policy to preserve continuity.
Keep JOSE key-management changes behind the registered profile gate, separate from content encryption [data/3-replacement-map.csv:FAM-06, FAM-07, FAM-15].
Preserve authorized credential and key reads, verify the password rollout against document 2's [Future-state business rules](2-business-rules-and-security.md#future-state-business-rules) and back up key and secret stores before changing formats [data/3-replacement-map.csv:FAM-18, FAM-21] [data/4-tests.csv:T-29, T-31, T-32].

Use document 3's [Target-state architecture](3-target-design.md#target-state-architecture) to plan the provider-build handoff and qualify the resulting optimized artifact before rollout.
Use document 2's [Current-state business rules](2-business-rules-and-security.md#current-state-business-rules) and document 3's [Policy and transport boundaries](3-target-design.md#policy-and-transport-boundaries) to verify that a signing cutover affects only the intended realm or client policy.
For TLS, apply the startup and named-group boundaries in those sections when deciding whether to isolate approved classical routes in a separate process or enforce separately scoped policies at a terminating proxy.
Before activating a strict hop, record its effective policy and actual negotiated protocol, cipher suite and group [data/3-replacement-map.csv:FAM-270, FAM-271, FAM-272].
Qualify each outbound engine and any connector or driver override independently, including implicit TLS and StartTLS for SMTP.
When assessing rollout against the targets in document 3's [Agility by component and area](3-target-design.md#agility-by-component-and-area), record hybrid negotiation and key-coexistence results separately.
Use T-05 for strict refusal, T-06 for an authorized classical control on its own route, T-07 for each outbound connector and T-08 to distinguish passthrough from proxy termination and re-encryption [data/4-tests.csv:T-05, T-06, T-07, T-08].
Qualify a re-encrypted backend independently of the edge and record a cleartext backend as unencrypted.

### Interface dispositions

Use the disposition tables and the separate inbound cutovers to map each register ID to its notice, verification and rollback, with the register supplying direction, ownership, counterparty role, required capability and family links [data/3-external-interfaces.csv:interface_id, owner_components, counterparty_key, direction, required_capability, family_ids].
Have the named owner notify the peer and route operators for each exchange, even when exchanges share a peer; for an internal, outside-product or prerequisite row, notify the responsible team instead.
Include the planned profile or no-change decision, the listed checks, success criteria and the rollback trigger in that notice.
Use the listed tests and complete-message limits at their actual consumers, and record dispositions by ID, including the reason for excluding uncounted rows from the T-55 rollup [data/4-tests.csv:T-55] [data/3-limit-checks.csv:consumer, interface_ids, fit].
Rehearse the listed reversal under T-32 whenever a wire format or stored key changes [data/4-tests.csv:T-32].
Qualify hybrid and approved classical routes per TLS hop; record proxy-owned or browser-to-upstream TLS separately from Keycloak qualification, and record no TLS result for plain or local exchanges.

| Register IDs | Coexistence or disposition | Verification | Rollback |
| ---------------- | ------------------------------------- | --------------------------- | -------------------- |
| EXT-01 | Main HTTPS: stage hybrid by browser and isolate any approved classical route at a separate process or terminating proxy. | T-04, T-05, T-06, T-33: verify the actual protocol, cipher suite, named group, strict refusal and browser parity. | Restore the prior approved route and trust settings. |
| EXT-34 | No format change: qualify the re-encrypted proxy-to-Keycloak hop; record no TLS for an edge cleartext backend and use EXT-01 for passthrough [docs/guides/server/reverseproxy.adoc:L16-L34]. | T-08, T-10, T-33: verify the backend topology, group and chain where applicable. | Restore the approved backend route and trust. |
| EXT-85 | Not applicable to Keycloak cutover: the client-facing handshake ends at the proxy in edge or re-encrypt mode [docs/guides/server/reverseproxy.adoc:L16-L28]. | T-08, T-33: check termination and refer client-facing qualification to the proxy owner; exclude it from Keycloak acceptance. | Have the proxy owner restore the approved frontend policy independently of EXT-34. |
| EXT-35, EXT-62 | Qualify health clients and kubelet probes separately using document 2's [Current-state business rules](2-business-rules-and-security.md#current-state-business-rules) for management routing and document 3's [Target-state architecture](3-target-design.md#target-state-architecture) for the admin boundary. | T-04, T-10, T-33, T-47: verify each route's scheme and applicable TLS and client-certificate policy without crediting probes as Admin REST evidence. | Restore the approved listener and affected probe settings. |
| EXT-36 | OPR applies the generated HTTPS scrape control in document 2's [Findings and proposed controls](2-business-rules-and-security.md#findings-and-proposed-controls) and document 3's [External interfaces](3-target-design.md#external-interfaces) through WI-076 using WI-101 settings and WI-077 scraper qualification [data/5-backlog.csv:WI-101, WI-077, WI-076]. | T-04, T-10, T-11, T-33, T-47: verify the deployed scheme, the trusted chain and expected hostname on an actual scrape, and refusal for an untrusted chain or wrong hostname. | Restore verified scraper trust and identity settings or suspend the affected scrape. |
| EXT-65, EXT-150 | No format change: retain Apache host mapping, bypass and configured proxy credentials, and qualify Vert.x HTTP proxy selection separately [services/src/main/java/org/keycloak/connections/httpclient/ProxyMappingsAwareRoutePlanner.java:L52-L65] [quarkus/runtime/src/main/java/org/keycloak/quarkus/runtime/httpclient/VertxHttpClientFactory.java:L201-L218]. | T-07, T-10, T-33: verify any Apache HTTPS proxy hop separately from the tunneled origin; record no TLS for the Vert.x HTTP proxy hop. | Restore the approved proxy mapping and client trust without changing origin authorization. |
| EXT-66 | Forwarded certificate evidence: preserve trusted proxy routing and validate the forwarded chain separately from mutual TLS to Keycloak. | T-08, T-10, T-11, T-39: verify the accepted chain, rejected evidence and encoded fit. | Restore the approved proxy mapping and X.509 lookup policy together. |
| EXT-09 | Stage LDAPS or StartTLS per named directory peer, requiring a protected bind with separate SASL checks. | T-07, T-10, T-11, T-54: verify effective truststore, chain, hostname, protected bind and applicable SASL on the actual connection and require refusal of an untrusted chain or wrong hostname. | Restore the last approved directory URL, trust and bind settings only if verification still holds; do not fall back to plaintext. |
| EXT-27 | SMTP: stage implicit TLS or required StartTLS separately; qualify the mail connector's effective settings, not the HTTP client's policy or the JSSE client defaults alone. | T-05, T-07, T-10, T-33: verify the protocol, cipher suite and group on the actual connection, strict refusal, relay identity and delivery. | Restore the approved relay route and authentication settings. |
| EXT-32 | JDBC: stage by driver, connection URL and trusted database endpoint; qualify the effective negotiated settings. | T-07, T-10, T-33: verify server identity and database I/O. | Restore the approved driver, URL and trust settings. |
| EXT-33 | Hot Rod: stage qualified cache transport without changing client authentication as a side effect. | T-07, T-10, T-54: verify cache I/O and the configured SASL mechanism separately. | Restore the approved cache client transport and trust settings. |
| EXT-37, EXT-63, EXT-64 | OTLP: stage the configured gRPC or HTTP export transport independently for traces, logs and metrics. | T-07, T-10, T-33: verify the protected route and collector receipt for each signal. | Restore the prior collector route and settings for the affected signal. |
| EXT-38 | RUN qualifies the actual syslog TLS engine and receiver on protected routes; plain TCP or UDP has no TLS result. | T-07, T-10, T-33: WI-098 records negotiated protocol, cipher suite and group, verified receiver identity and delivery in the configured framing. | Restore the approved syslog transport and sink. |
| EXT-39 | No format change: qualify the Operator's Kubernetes API HTTPS client for the referenced configuration Secret read, independently of the listener's mounted TLS Secret [operator/src/main/java/org/keycloak/operator/controllers/KeycloakDeploymentDependentResource.java:L257-L273, L601-L619]. | T-07, T-10, T-31, T-33, T-55: verify the authorized namespaced read and selected key without recording the value. | Restore the approved API client and trust; preserve the Secret and its permissions. |
| EXT-13 | No format change: stage the bridge HTTPS hop; preserve the IPA-Tuura SCIM user search POST and session and CSRF headers [federation/ipatuura/src/main/java/org/keycloak/ipatuura_user_spi/Ipatuura.java:L154-L180, L198-L239]. | T-07, T-33, T-55: verify peer trust, negotiated group, the `userName` filter and the JSON search result [federation/ipatuura/src/main/java/org/keycloak/ipatuura_user_spi/IpatuuraUserStorageProvider.java:L110-L116]. | Restore the approved bridge endpoint, transport and trust without changing session policy. |
| EXT-28, EXT-29, EXT-71, EXT-72, EXT-73, EXT-81, EXT-92 | Outbound HTTP application contracts unchanged: stage transport without altering mail OAuth, bot checks, sector URIs, context, intent binding or metadata. | T-07, T-10, T-55: verify trust on protected routes and the corresponding request and result contract. | Restore the approved service endpoint, client and trust configuration. |
| EXT-30, EXT-31 | CRL and OCSP: stage authority trust and signatures independently of transport; change the OCSP certificate ID only when the responder supports it. | T-10, T-11, T-39, T-44: verify authorized evidence and identifier fit at the consumer. | Restore the approved authority, responder and identifier configuration without bypassing status checks. |
| EXT-40 | Internal Operator-to-server: stage the admin hop and configured client authentication, including both trust directions when mutual TLS is used. | T-07, T-10, T-47: verify protected calls and reconciliation. | Restore the approved Operator-to-server route and credentials. |
| EXT-41, EXT-84 | Internal cluster: apply the [proposed proof slice](#proposed-proof-slice) and ADR-02 before rotating; use coordinated cutover if overlap cannot be verified on the selected backend. | T-12, T-32: verify fresh mutual TLS roles, chain validation, expected membership and cache operation across cutover and restoration. | Restore paired credentials and trust across affected nodes under ADR-03. |
| EXT-42 | Internal packaged clients: coordinate their rollout with the applicable TLS, token and SAML changes. | T-13, T-19, T-25, T-47: verify affected clients with retained and new keys. | Restore compatible client and server policy together. |
| EXT-43 | Not applicable to wire cutover: qualify the local trust bundle as a prerequisite, not a CA enrollment exchange [data/3-external-interfaces.csv:EXT-43]. | T-10, T-11, T-39, T-44: check approved chains and serialized trust inputs. | Restore the approved trust bundle. |
| EXT-44 | Not applicable: no evidenced HSM or KMS exchange; require separate approval for any future integration [data/3-external-interfaces.csv:EXT-44]. | No peer test; use T-31 for applicable existing custody controls. | No external cutover; retain the approved custody configuration. |
| EXT-45 | Not applicable to counterparty cutover: qualify exact runtime and library combinations as build and deployment dependencies. | T-01 for provider choice; run affected integration tests for the exact combination. | Restore the approved runtime, library and build configuration together. |
| EXT-10, EXT-60, EXT-87 | Stage a mutually supported Kerberos type under BR-F-30 in document 2's [Future-state business rules](2-business-rules-and-security.md#future-state-business-rules), qualifying SPNEGO tickets and any HTTP(S) hop separately. | T-46 for Kerberos; T-33 for applicable HTTPS only. | Restore the approved Kerberos configuration and service credentials; reverse any TLS change separately. |
| EXT-11 | No change: local SSSD user lookup over D-Bus, not TLS [federation/sssd/src/main/java/org/keycloak/federation/sssd/api/Sssd.java:L57-L74] [federation/sssd/src/main/java/org/keycloak/federation/sssd/SSSDFederationProviderFactory.java:L79-L92]. | T-55: verify authorized lookup and the deployed bus access boundary. | Retain the approved SSSD setup; restore its D-Bus service and access configuration if changed. |
| EXT-12 | No change: local SSSD password check through PAM, not TLS [federation/sssd/src/main/java/org/keycloak/federation/sssd/impl/PAMAuthenticator.java:L48-L55] [federation/sssd/src/main/java/org/keycloak/federation/sssd/SSSDFederationProvider.java:L184-L200]. | T-55: verify the approved PAM service and success and refusal outcomes without capturing credentials. | Retain the approved host setup; restore its PAM service configuration if changed. |
| EXT-02, EXT-22, EXT-160, EXT-58 | In PH-5 stage separately configured realm profiles under [WebAuthn rollout and recovery](#webauthn-rollout-and-recovery), without switching profiles after refusal. | Record strict registration and assertion and the permitted classical control in T-23, refusal in T-24 and encoded fit in T-38. | Stop or restore enrollment at EXT-02 and EXT-22 separately from sign-in at EXT-160 and EXT-58. |
| EXT-23, EXT-59 | Qualify the OTP enrollment choice in BR-F-15 in document 2's [Future-state business rules](2-business-rules-and-security.md#future-state-business-rules), testing outbound enrollment parameters separately from inbound code entry. | T-30, T-55: verify QR fit and manual parameters separately from code checks under the stored algorithm [data/3-limit-checks.csv:LC-219]. | Restore the approved enrollment policy without changing stored credentials. |
| EXT-93 | No change: preserve the OIDC login-status iframe's local SHA-384 session-state comparison in the native API and compatibility digest [services/src/main/resources/org/keycloak/protocol/oidc/endpoints/login-status-iframe.ftl:L140-L159] [js/themes-vendor/src/main/js/web-crypto-shim.js:L10-L25]. | T-47, T-55: compare iframe results without sending the digest input to a peer. | Restore the approved iframe and matching shim. |
| EXT-03, EXT-14, EXT-61, EXT-67, EXT-75, EXT-76 | Realm tokens and protected APIs: stage signing or verification per authorized client; qualify optional UserInfo encryption and signed introspection independently. | T-13, T-34, T-47: prove authorized old and new access and message fit at the endpoint. | Restore the previous issuer settings on an approved route, keeping verification and decryption authorized for still-valid objects from both generations. |
| EXT-68 | UMA resource creation only: stage realm access-token verification per resource server and qualify the DPoP proof profile separately where applicable [data/3-external-interfaces.csv:EXT-68] [data/3-replacement-map.csv:FAM-04, FAM-247]. | T-34, T-42, T-52, T-55: check remote resource management, resource-server authorization, caller ownership on HTTP 201 and complete token and proof headers where applicable [services/src/main/java/org/keycloak/authorization/protection/ProtectionService.java:L95-L135] [services/src/main/java/org/keycloak/authorization/protection/resource/ResourceService.java:L57-L86, L137-L140]. | Restore the approved verifier and keys without widening create permissions or relaxing applicable proof binding. |
| EXT-77, EXT-78 | Registration and browser authorization: preserve the applicable registration credential or signed authorization request and qualify each endpoint's policy separately [data/3-external-interfaces.csv:EXT-77, EXT-78]. | T-14, T-32, T-55 and applicable T-34 and T-36: verify the complete carrier and each endpoint's bounds. | Restore the prior authorized client metadata and request policy. |
| EXT-79 | PAR: retain configured client authentication or identification; stage permitted inline request objects and any required DPoP proof separately [services/src/main/java/org/keycloak/protocol/oidc/par/endpoints/ParEndpoint.java:L100-L127, L188-L223, L279-L290]. | T-14, T-34 to T-36, T-42, T-52, T-55: verify form and stored-object fit, reject input `request_uri`, and verify the returned reference at authorization [data/3-limit-checks.csv:LC-286, LC-287]. | Restore the approved PAR client and object policy without relaxing proof requirements. |
| EXT-80 | Preserve approved CIBA client authentication and stage the applicable initiation carrier separately from later direct-JWE consumers in document 3's [Encoded-message limits](3-target-design.md#encoded-message-limits) and document 4's [Complete-message checks](4-requirements-and-acceptance.md#complete-message-checks). | T-14, T-34, T-35, T-36, T-55: check ordinary fields where allowed, signed form or reference fit and the `auth_req_id` initiation response independently of redemption [data/3-limit-checks.csv:LC-184, LC-188, LC-216]. | Restore approved CIBA client and signed-request settings without changing redemption. |
| EXT-04, EXT-24, EXT-86 | Outbound logout and CIBA requests or notifications: stage permitted signed artifacts where used and preserve each callback credential and outcome; the shipped HTTP authentication channel request on EXT-24 always carries a realm-signed `Authorization: Bearer` credential [services/src/main/java/org/keycloak/protocol/oidc/grants/ciba/channel/HttpAuthenticationChannelProvider.java:L82-L85, L99-L111] [server-spi-private/src/main/java/org/keycloak/http/simple/SimpleHttpRequest.java:L150-L153] | T-13, T-32, T-55: verify receipt, credential checks and the intended result; before EXT-24 cutover, require T-34/AC-05 fit for the complete encoded FAM-04 bearer header under the deployed HTTP scheme, version and framing, with bytes, effective limits and observed fit at the channel listener and each applicable intermediary | Restore the prior signing or callback policy and approved destination. |
| EXT-25 | CIBA return leg: Keycloak verifies the realm-signed `Authorization: Bearer` credential through CB-IAM-5382 (FAM-04) before correlating the callback to the pending request and client [services/src/main/java/org/keycloak/protocol/oidc/grants/ciba/endpoints/BackchannelAuthenticationCallbackEndpoint.java:L74-L78, L110-L128, L135-L155, L214-L216] [services/src/main/java/org/keycloak/jose/jws/DefaultTokenManager.java:L91-L114]; stage the new verification key alongside the old before switching issuance to the approved FAM-04 signing algorithm | T-04 for the applicable main-listener TLS policy; T-13 for the accepted callback; T-15 for refusal of missing or invalid credentials; T-25 for acceptance with both authorized key generations during overlap and refusal after the old key is disabled; T-55 for the callback record, including correlation, cancellation and denial outcomes independently of EXT-24; before switching, require separate T-34/AC-05 fit for the complete encoded callback header at the main listener under the deployed HTTP framing and at each applicable HTTP-inspecting proxy [data/3-limit-checks.csv:LC-001, LC-002, LC-004] | Rehearse in T-32: restore the prior approved signer and callback route for the affected CIBA rollout only; retain verification support and the old and new authorized keys; preserve pending request correlation until in-flight callbacks settle. |
| EXT-07 | No format change: qualify the inbound broker authorization callback; preserve state and the code or OAuth error, with ID token verification handled after redemption [services/src/main/java/org/keycloak/broker/oidc/AbstractOAuth2IdentityProvider.java:L901-L950] [services/src/main/java/org/keycloak/broker/oidc/OIDCIdentityProvider.java:L272-L282]. | T-33, T-47, T-55: verify the Keycloak TLS hop and callback session correlation, code and error handling. | Restore the approved callback URI and route without relaxing state checks. |
| EXT-47, EXT-90 | No format change: preserve the authorization redirect to the provider and the separate logout return state [data/3-external-interfaces.csv:EXT-47, EXT-90]. | T-55: verify state and result by direction; qualify only the inbound callback's applicable Keycloak TLS hop. | Restore the approved broker redirects and callback route. |
| EXT-05, EXT-17, EXT-18, EXT-19, EXT-50 | Peer key and metadata retrieval: preserve issuer, trust domain or client identity and verify overlapping peer keys by type and use. | T-07, T-14, T-55: verify trusted fetch and correct key use at the applicable consumer; for EXT-05, use separate T-55 cases with overlapping authorized keys for signature verification and, when JWE is configured, encryption-key selection and actual decryption by the authorized recipient [data/4-tests.csv:T-55]. | Restore the approved source and previous verification keys; for EXT-05 with JWE configured, use T-32 to restore the prior approved encryption-key selection, confirm new JWE uses the restored key, and verify that the authorized recipient can decrypt new output and still-valid content issued before and during cutover [data/4-tests.csv:T-32]. |
| EXT-69, EXT-70 | Signed OAuth and CIBA request objects: stage permitted signer keys and accepted encodings from approved endpoints. | T-14, T-15, T-55: verify signatures, refusal and applicable complete-message limits. | Restore prior authorized keys and request-object settings. |
| EXT-74, EXT-88 | Realm JWKS and discovery: publish both eligible key generations and verify the registered algorithm metadata independently. | T-25, T-47: verify working keys and metadata without treating advertisement as client approval. | Restore the signer separately; keep both authorized key generations published through the applicable reader refresh and settlement checks. |
| EXT-06, EXT-08, EXT-51 | Keep SAML assertion and broker request binding and direction distinct, advancing signatures and KEM only after their respective profile and library gates [data/3-replacement-map.csv:FAM-09]. | T-19 and T-37 verify binding, scope and fit; FR-34/T-20 independently verify the actual method, message digest and MGF in complete authorized round trips with the applicable provider and peer. | Restore the approved outbound binding and issuance profile without dropping verification or decryption for authorized XML already issued under either profile. |
| EXT-46 | Inbound SP AuthnRequest: retain approved issuer, client signature policy and assertion consumer URL rules; gate new signatures on FAM-08 [services/src/main/java/org/keycloak/protocol/saml/SamlService.java:L481-L517] [data/3-replacement-map.csv:FAM-08]. | T-19, T-37, T-55: check configured POST and Redirect limits, resolve Artifact separately, and qualify enabled ECP over SOAP [data/3-external-interfaces.csv:EXT-46]. | Restore approved client binding, verifier keys and consumer URL policy. |
| EXT-91 | Direct broker logout POST: retain the approved upstream URL, form and signing policy; stage new signatures behind FAM-08, separately from browser logout [services/src/main/java/org/keycloak/broker/saml/SAMLIdentityProvider.java:L308-L325, L373-L383] [data/3-replacement-map.csv:FAM-08]. | T-07, T-19, T-33, T-37, T-55: verify protected transport, complete form fit and the upstream HTTP status, not a SAML LogoutResponse. | Restore the approved endpoint, transport and signing policy with prior keys. |
| EXT-52, EXT-53 | SAML metadata: stage peer verification and encryption keys for their designated use. | T-19, T-32, T-55: verify metadata refresh and authorized reads across rotation. | Restore the approved metadata source only with continued key access for authorized reads from both generations. |
| EXT-54, EXT-55, EXT-56 | SOAP artifact resolution: retain the approved artifact identifier format and stage signing by role and binding | T-19 signing and T-44 identifier checks; in T-37 require actual encoded fit (EXT-55: LC-392 to LC-400, EXT-56: LC-362 to LC-370) | T-32: restore the prior approved encryption profile and matching keys together; verify authorized reads of retained ciphertext from both generations |
| EXT-15, EXT-16, EXT-82 | Keep the existing signer for compatibility only under an active, scoped EXC-17 approval, using document 2's [Current-state business rules](2-business-rules-and-security.md#current-state-business-rules) and [Future-state business rules](2-business-rules-and-security.md#future-state-business-rules) and document 3's [Replacement map and gates](3-target-design.md#replacement-map-and-gates) to decide when to promote WI-056. | T-21, T-34, T-55: verify the signed event, delivery outcome and receiver bound separately for push and poll. | Restore the previous approved stream configuration and signer. |
| EXT-20, EXT-21, EXT-57 | EXT-20: gate FAM-12 issued credential signatures on the proof format and support from the issuer, issuance wallet and independent verifier; EXT-21: qualify wallet presentation by format and mode with the wallet and Keycloak verifier and require a registered JOSE profile for FAM-06 changes to encrypted-response key management; EXT-57: gate FAM-277 verifier request-object signing on the signed request profile and wallet acceptance of the certificate-bound verifier identity | EXT-20: use T-22 for independent issuer-proof verification and T-40 or T-41 for full SD-JWT or mdoc issuance fit; EXT-21: use T-22 for the presentation outcome, T-40 for plain and encrypted SD-JWT form fit, and T-41 for mdoc only after its presentation profile and verifier qualify; prove target decryption with T-17 where applicable; EXT-57: require T-58 to show that the actual wallet verifies the signed request object, matches the certificate-bound verifier identity to its registration, and refuses an identity mismatch; separately require T-34 fit of the complete signed response, including certificate material, at the wallet (LC-360) and each enforcing intermediary (LC-361) [data/3-limit-checks.csv:LC-360, LC-361]; record complete encoded size, effective limit and observed fit at each actual recipient and applicable intermediary for AC-05; keep the rollout gated while support or fit is unverified [data/4-tests.csv:T-17, T-22, T-34, T-40, T-41, T-58] | Rehearse separately in T-32: restore the EXT-20 issuer profile and preserve authorized credential reads; restore EXT-21 presentation settings and retain decryption for authorized in-flight responses without allowing plaintext where encryption was required; for EXT-57, pause new flows and drain or let in-flight requests expire before each switch, carrying no request or presentation across; restore the prior signer, signing certificate and matching wallet registration together, then require the wallet to verify a fresh signed request under the restored profile. |
| EXT-26, EXT-83 | Docker registry tokens: preserve the client relay and stage a signing change only after the registry accepts the token profile [data/3-external-interfaces.csv:EXT-26, EXT-83] | T-13 and T-49: verify issuance and registry-side verification independently of transport; before cutover, require separate passing T-34/AC-05 FAM-04 checks for the complete JSON token response, including metadata, received by the Docker client (EXT-83) and the complete relayed `Authorization: Bearer` header received by the registry (EXT-26); for each exchange, record the deployed HTTP scheme, version and framing, encoded bytes, effective limits and observed fit at the recipient and each applicable intermediary | Restore the approved signer and retained verification key. |

For SOAP artifact resolution, require observed T-37 fit for every applicable complete message before cutover, selecting FAM-08 checks by exchange, SOAP leg and enforcing consumer [data/4-tests.csv:T-19, T-37, T-44].
For FAM-09, FAM-10 and FAM-29, check the complete encrypted EXT-55 reply from Keycloak at the service provider's HTTP body reader and SOAP parser and at each HTTP-inspecting intermediary on that path [data/3-limit-checks.csv:LC-392 to LC-400].
For the same families on EXT-56, record separate fit results for the upstream identity provider's encrypted reply at the Keycloak broker's HTTP body reader and SOAP parser and at each HTTP-inspecting intermediary on that path [data/3-limit-checks.csv:LC-362 to LC-370].
For each encrypted response, record successful decryption and the authorized SAML outcome independently of each other and of fit [data/4-tests.csv:T-37].

In T-32, restore the approved binding, signing profile and verifier keys while preserving issued artifact identifiers [data/4-tests.csv:T-32].
Rehearse the paired encryption profile and key restoration separately for each encrypted response direction and confirm authorized reads of retained ciphertext from both generations before resuming traffic.
Hold cutover if those reads cannot be maintained.

For EXT-36, RUN records scrape evidence separately from health and Admin REST.
Any interim bypass needs active, expiring EXC-29 approval and does not qualify as a pass.
In T-28, verify refusal at expiry or withdrawal before expiry [data/4-tests.csv:T-28] [data/5-backlog.csv:EXC-29].
For EXT-09, retain classical compatibility only for the approved mode and peer under EXC-34 [data/5-backlog.csv:EXC-34].
At PH-6, review the EXT-09 approval evidence and reverify if trust policy or the chain has changed.
For EXT-38, WI-016 consumes the syslog qualification evidence from WI-098 [data/5-backlog.csv:WI-098, WI-016].
For retained RSA-OAEP on EXT-06, EXT-08, EXT-55 and EXT-56, qualify SHA-256 as the message digest per method and direction, but qualify MGF1 with SHA-256 only for the XML Encryption 1.1 `rsa-oaep` method because `rsa-oaep-mgf1p` fixes MGF1 with SHA-1 [data/2-business-rules.csv:BR-F-27, BR-F-28].
Keep old RSA-OAEP parameters only under active, expiring exceptions scoped to the client, partner, direction, method and individual parameter, and refuse unsupported choices without plaintext when encryption is required.

Apply the same per-exchange notice and TLS rules to the additional Realm IAM exchanges below.

| Register IDs | Coexistence or disposition | Verification | Rollback |
| ---------------- | ------------------------------------- | --------------------------- | -------------------- |
| EXT-100 | Preserve each inbound SP logout binding and its signature policy; overlap approved SP verification keys before switching to a profile that meets the SAML, library and peer gates [data/3-replacement-map.csv:FAM-08]. | T-19, T-37, T-55: check the configured binding, signature, authorized session scope and complete encoding. | Restore the approved binding and SP verification keys without relaxing signature requirements. |
| EXT-101 | Preserve direct SOAP logout; stage request signing and response verification separately behind the SAML gates [services/src/main/java/org/keycloak/protocol/saml/SamlProtocol.java:L828-L854, L916-L940, L968-L975]. | T-19, T-37, T-55: verify issuer, correlation and required signatures; measure the request and decoded response separately [data/3-limit-checks.csv:LC-306, LC-307]. | Restore the approved SOAP endpoint, signing policy and verification keys. |
| EXT-102 | Preserve the legacy direct form POST and stage any required request signature behind the SAML gates, without adding SAML response validation to this route [services/src/main/java/org/keycloak/protocol/saml/SamlProtocol.java:L856-L910, L968-L975]. | T-19, T-37, T-55: check the form marker, required request signature, recipient fit and logout outcome [data/3-limit-checks.csv:LC-039]. | Restore the approved form destination and signing key. |
| EXT-107 | Publish active and passive RS256 signing certificates for SPs [services/src/main/java/org/keycloak/protocol/saml/SamlService.java:L1057-L1084, L1091-L1095]; add a new key profile only after SP metadata import, SAML and library gates qualify it. | T-19, T-55: verify certificate overlap and metadata signatures when configured [services/src/main/java/org/keycloak/protocol/saml/IDPMetadataDescriptor.java:L112-L133]. | Restore approved metadata and its signer while retaining verification certificates. |
| EXT-117 | Stage realm access-token signing per resource-server client and any DPoP proof behind its separate gate; retain the HMAC-protected permission ticket [data/3-external-interfaces.csv:EXT-117] [data/3-replacement-map.csv:FAM-04, FAM-30, FAM-247]. | T-34, T-42, T-55: check access-token and applicable proof headers; verify signed ticket issuance separately from stored-ticket creation. | Restore access-token and proof policy with approved old keys; retain authorized ticket reads. |
| EXT-118, EXT-203 to EXT-206 | Stage realm access tokens and applicable DPoP proofs; preserve stored-ticket JSON, caller checks and the distinct list and count contracts [data/3-external-interfaces.csv:EXT-118, EXT-203 to EXT-206]. | T-34, T-42, T-55: check complete headers, authorized create, update, delete, list and count, and refusal outside the caller's permissions. | Restore approved token and proof policy without resurrecting deleted tickets or undoing committed grants. |
| EXT-119, EXT-207 to EXT-210 | Stage realm access tokens and applicable DPoP proofs; preserve owner-managed policy and the caller's policy scope [data/3-external-interfaces.csv:EXT-119, EXT-207 to EXT-210]. | T-34, T-42, T-55: check complete headers and create, read, list, update and delete under the registered owner rules. | Restore approved token and proof policy without broadening owner access. |
| EXT-124 to EXT-126 | Retain the legacy signed `text/plain` POST actions and stage the realm signing profile only after each adapter verifies the new key, with old and new public keys available [data/3-external-interfaces.csv:EXT-124, EXT-125, EXT-126] [services/src/main/java/org/keycloak/jose/jws/DefaultTokenManager.java:L205-L240] | T-07, T-47, T-55: qualify HTTPS where used and confirm logout (EXT-124), not-before policy (EXT-125) and per-node availability (EXT-126) separately; before cutover, require separate passing T-34/AC-05 FAM-04 checks for the complete encoded POST body of each action under its deployed HTTP scheme, version and framing; record bytes, effective limits and observed fit at each receiving adapter endpoint and applicable intermediary | Restore the approved Admin URL, realm signer and retained verification keys. |
| EXT-133 | Preserve the adapter's dynamic metadata fetch and stage overlapping external IdP signing certificates; qualify the packaged client's HTTPS trust independently of server settings and trust-container migration [data/3-external-interfaces.csv:EXT-133] [data/3-replacement-map.csv:FAM-08, FAM-21]. | T-07, T-55: verify descriptor parsing, signing-key refresh and HTTPS negotiation on the adapter's route. | Restore the approved descriptor URL, trust settings and verification certificates. |
| EXT-134 to EXT-136, EXT-195 to EXT-197 | No format change: preserve the packaged client's SCIM methods and configured authorization; qualify the client-to-SCIM HTTPS route separately from token acquisition [data/3-external-interfaces.csv:EXT-134 to EXT-137, EXT-195 to EXT-197]. | T-07, T-55: exercise resource GET, create and search POST, replacement PUT, PATCH and DELETE with the selected credential. | Restore the approved SCIM endpoint, client trust and authorization settings without reverting resource operations. |
| EXT-137 | No format change: preserve the packaged client's external issuer grant and qualify its HTTPS hop separately from the SCIM hop [data/3-external-interfaces.csv:EXT-137]. | T-07, T-55: verify client credentials and authorized use of the returned token at the SCIM server. | Restore the approved issuer configuration and client trust. |
| EXT-141 | Stage approved authority chains for sign-in using the TLS peer chain, not forwarded evidence; switch to SHA-384 thumbprint mapping only after unambiguous user lookup [services/src/main/java/org/keycloak/services/x509/DefaultClientCertificateLookup.java:L47-L56] [data/3-replacement-map.csv:FAM-25, FAM-259]. | T-08, T-10, T-11, T-39, T-55: verify chain fit, identity mapping and missing or rejected chains independently of the EXT-140 handshake. | Restore the approved trust and identity mapping without weakening certificate validation. |
| EXT-142 | Stage approved authority signature verification for LDAP CRLs; apply TLS qualification only to LDAPS and keep this JNDI path separate from federation and HTTP retrieval [services/src/main/java/org/keycloak/authentication/authenticators/x509/CertificateValidator.java:L420-L438] [data/3-replacement-map.csv:FAM-25]. | T-10, T-11, T-33, T-39, T-55: check issuer signature, revocation and LDAP attribute and parser fit; record TLS only for LDAPS [data/3-limit-checks.csv:LC-243]. | Restore the approved directory URL and authority trust without bypassing revocation checks. |
| EXT-161 | No format change: preserve the plain query code or error and state; keep implicit and hybrid flows out of plain query [services/src/main/java/org/keycloak/protocol/oidc/endpoints/AuthorizationEndpointChecker.java:L216-L223]. | T-47, T-55: verify the callback query and state; exclude the browser-to-application hop from Keycloak TLS qualification [data/3-external-interfaces.csv:EXT-161]. | Restore the approved query mode and redirect settings. |
| EXT-162, EXT-163 | Preserve the plain fragment and form carriers without a JARM envelope; stage signing and allowed encryption changes only for tokens carried by the selected response type [data/3-external-interfaces.csv:EXT-162 to EXT-163] [data/3-replacement-map.csv:FAM-04, FAM-06, FAM-07, FAM-28]. | T-34, T-36, T-47, T-55: check state, configured tokens and full encoding separately for fragment and form at the browser and application. | Restore approved per-client token policy and retained keys without switching carriers. |
| EXT-164 | Stage per-client JARM signing with key overlap; retain required encryption for implicit or hybrid query responses and gate any asymmetric key-management change on a registered JOSE profile [services/src/main/java/org/keycloak/protocol/oidc/endpoints/AuthorizationEndpointChecker.java:L227-L235] [data/3-replacement-map.csv:FAM-04, FAM-06, FAM-07, FAM-28]. | T-34, T-36, T-47, T-55: check complete query fit, response signature, claims and applicable decryption at the consumer. | Restore the approved per-client JARM signer, encryption and keys; do not downgrade a required encrypted response. |
| EXT-165, EXT-166 | Stage per-client JARM signing with key overlap; preserve fragment or form delivery and configured encryption, qualifying any new key-management profile separately [data/3-external-interfaces.csv:EXT-165 to EXT-166] [data/3-replacement-map.csv:FAM-04, FAM-06, FAM-07, FAM-28]. | T-34, T-36, T-47, T-55: check each carrier's full encoding, response signature, claims and applicable decryption at the consumer. | Restore the approved per-client JARM policy and retained keys without changing the carrier. |
| EXT-167 | No format change: preserve browser-carried logout iframes and configured session parameters; do not treat the callback as a direct Keycloak POST or TLS hop [data/3-external-interfaces.csv:EXT-167]. | T-47, T-55: confirm logout at each participating application under its configured session-parameter policy. | Restore the prior approved front-channel logout settings and destination. |
| EXT-168 | No format change: preserve browser password submission and qualify its HTTPS terminator; resize legacy password hashes only after successful server-side verification [data/3-external-interfaces.csv:EXT-168] [data/3-replacement-map.csv:FAM-18, FAM-31]. | T-33, T-47, T-55: verify the applicable HTTPS hop and successful and refused form submissions without recording credentials. | Restore compatible authentication policy while preserving upgraded password hashes and their verification. |
| EXT-169 | No format change: preserve emailed action links, HMAC verification and handler-specific use checks; qualify the browser HTTPS route separately from mail delivery [data/3-external-interfaces.csv:EXT-169] [data/3-replacement-map.csv:FAM-30]. | T-33, T-47, T-55: verify redemption and applicable single-use behavior without recording token values. | Restore the approved link route and verifier policy without making consumed links reusable. |
| EXT-170, EXT-171 | Retain refresh and offline token HMAC verification; stage the configured confidential-client authentication separately, including any gated signed assertion [data/3-external-interfaces.csv:EXT-170 to EXT-171] [data/3-replacement-map.csv:FAM-05, FAM-30]. | T-14, T-15, T-34, T-35, T-47, T-55: check both session variants and issuing-client restrictions; measure token and assertion fields separately and the full proxy form. | Restore the approved client authentication and verifier policy; retain authorized reads and offline access checks. |
| EXT-180, EXT-181 | No format change: preserve the wallet nonce and offer-reference contracts; keep credential-proof nonce and DPoP nonce separate, and keep offer retrieval separate from credential authorization [data/3-external-interfaces.csv:EXT-180 to EXT-181]. | T-22, T-33, T-55: check nonce POST and offer GET separately and verify each applicable HTTPS hop. | Restore approved issuer routes while preserving nonce validation and authorized pending offers. |
| EXT-182 | Preserve JSON and optional signed issuer metadata; stage advertised credential profiles and request and response encryption independently behind their respective gates [services/src/main/java/org/keycloak/protocol/oid4vc/issuance/OID4VCIssuerWellKnownProvider.java:L132-L179] [data/3-replacement-map.csv:FAM-06, FAM-12, FAM-25, FAM-28]. | T-22, T-55: verify endpoint URLs, credential and encryption metadata, and the signature when a JWT is returned. | Restore the approved metadata and signer without withdrawing keys needed by authorized consumers. |
| EXT-183 | Publish overlapping issuer verification keys in the JWT VC metadata; activate a new credential signature only after the verifier qualifies it [data/3-external-interfaces.csv:EXT-183] [data/3-replacement-map.csv:FAM-12, FAM-14, FAM-34]. | T-22, T-39, T-55: verify issuer and key selection and measure the full metadata response including its JWKS [data/3-limit-checks.csv:LC-087, LC-088]. | Restore the approved issuer settings and retain keys for authorized credential reads. |
| EXT-186 to EXT-194 | Stage realm OAuth access tokens and applicable DPoP proofs, not security event signatures; preserve receiver ownership and `ssf.read` or `ssf.manage` scope [ssf/transmitter/src/main/java/org/keycloak/ssf/transmitter/support/SsfAuthUtil.java:L31-L56, L58-L129] [data/3-external-interfaces.csv:EXT-186 to EXT-194]. | T-21, T-34, T-42, T-55: check stream, status and subject operations by method, access scope and complete applicable headers. | Restore approved OAuth token and proof policy without changing stream state or the event signer. |
| EXT-198 | Stage the authorized offer creator's realm access token and applicable DPoP proof; preserve feature gates, permissions and the separate offer reference [data/3-external-interfaces.csv:EXT-198]. | T-22, T-34, T-42, T-52, T-55: verify allowed and refused creation separately from retrieval, with complete headers and applicable proof binding. | Restore approved client and proof policy without broadening creation permission or reviving consumed offers. |
| EXT-199 to EXT-202 | Stage realm access tokens and applicable DPoP proofs; preserve the remote resource management gate and resource-server and owner authorization rules [data/3-external-interfaces.csv:EXT-199 to EXT-202]. | T-34, T-42, T-55: check complete headers and verify item read, collection list, replacement and deletion under the configured permissions. | Restore approved token and proof policy without broadening resource access or reverting resource operations. |

Apply the same notice, verification and rollback steps to the broker, directory, Operator, runtime and console exchanges below.

| Register IDs | Coexistence or disposition | Verification | Rollback |
| ---------------- | ------------------------------------- | --------------------------- | -------------------- |
| EXT-103, EXT-105 | Outbound browser-carried SAML logout request and response: retain the approved POST or Redirect binding and signer; stage new signatures only after the FAM-08 gates [data/3-external-interfaces.csv:EXT-103, EXT-105] [data/3-replacement-map.csv:FAM-08]. | T-19, T-37, T-55: verify RelayState, response correlation, configured signatures and full peer fit; claim no Keycloak TLS result for the browser-to-provider hop [data/3-limit-checks.csv:LC-039]. | Restore approved binding, metadata and signing keys without dropping authorized callbacks. |
| EXT-104, EXT-106 | Inbound SAML logout request and response: retain broker callback bindings and authorized upstream keys; stage new verification only after the FAM-08 gates [data/3-external-interfaces.csv:EXT-104, EXT-106] [data/3-replacement-map.csv:FAM-08]. | T-19, T-33, T-37, T-55: verify destination, configured signature, session or RelayState and complete POST or Redirect fit; qualify the applicable Keycloak TLS hop. | Restore approved callback bindings and verifier trust without relaxing validation. |
| EXT-108 | Broker SP descriptor GET: retain overlap of active and passive RS256 signing certificates and refresh applicable active encryption certificates; gate new signatures on FAM-08 and new encryption offers on the PH-5 WI-490 handoff after WI-489 [services/src/main/java/org/keycloak/broker/saml/SAMLIdentityProvider.java:L416-L454] [data/3-replacement-map.csv:FAM-08, FAM-09] [data/5-backlog.csv:WI-489, WI-490]. | T-19, T-33, T-55: verify upstream import, key use, optional metadata signature and actual Keycloak HTTPS hop [services/src/main/java/org/keycloak/broker/saml/SAMLIdentityProvider.java:L499-L517]. | Restore approved descriptor settings and key references; have the provider refresh its metadata. |
| EXT-109 to EXT-113 | No format change: qualify IPA-Tuura SCIM over HTTPS; retain session and CSRF headers for create, update, delete, count and connectivity [federation/ipatuura/src/main/java/org/keycloak/ipatuura_user_spi/Ipatuura.java:L147-L184] [data/3-external-interfaces.csv:EXT-109 to EXT-113]. | T-07, T-33, T-55: verify the shared TLS hop and each method's response or state change separately from EXT-13 search. | Restore the approved bridge URL, client TLS and trust without undoing directory writes. |
| EXT-114 | No format change: qualify bridge HTTPS and retain the login GET that supplies the initial CSRF cookie [federation/ipatuura/src/main/java/org/keycloak/ipatuura_user_spi/Ipatuura.java:L56-L89]. | T-07, T-33, T-55: verify cookie handoff to the login POST and the TLS hop without recording the cookie value. | Restore the approved bridge URL and trust without bypassing login bootstrap. |
| EXT-115 | No format change: qualify bridge HTTPS for the service credential form POST; retain CSRF, cookie and Referer handling [federation/ipatuura/src/main/java/org/keycloak/ipatuura_user_spi/Ipatuura.java:L75-L103]. | T-07, T-33, T-55: verify the TLS hop and session establishment without recording credentials or cookies. | Restore approved client transport and trust; retain service credential and session checks. |
| EXT-116 | No format change: qualify bridge HTTPS for delegated user password validation under the bridge session [federation/ipatuura/src/main/java/org/keycloak/ipatuura_user_spi/Ipatuura.java:L106-L122]. | T-07, T-33, T-55: verify the TLS hop and accepted and refused outcomes without recording passwords. | Restore the approved protected bridge route without bypassing validation. |
| EXT-121 | Browser relay for upstream RP-initiated logout, with no Keycloak signing or verification change: forward the upstream-issued `id_token_hint` unchanged when enabled and available [services/src/main/java/org/keycloak/broker/oidc/OIDCIdentityProvider.java:L185-L217, L762-L769]; keep FAM-05 at actual token redemption and signature verification [data/3-external-interfaces.csv:EXT-48] [data/3-replacement-map.csv:FAM-05] | T-47, T-55: verify the complete redirect to the configured logout URL, including `state`, the broker return URI in `post_logout_redirect_uri`, `client_id` as configured, and hint pass-through or omission [services/src/main/java/org/keycloak/broker/oidc/OIDCIdentityProvider.java:L185-L207]; verify return state under EXT-90 [services/src/main/java/org/keycloak/broker/oidc/OIDCIdentityProvider.java:L239-L265]; qualify upstream acceptance of old and new upstream-issued hints only if the upstream hint profile changes; exclude the browser-to-upstream hop from Keycloak TLS evidence | Restore the approved logout route and hint settings. |
| EXT-122 | Follow the internal Keycloak broker rollout for the signed legacy `k_logout` callback, separate from the realm OIDC backchannel endpoint [services/src/main/java/org/keycloak/broker/oidc/KeycloakOIDCIdentityProvider.java:L51-L105] [data/3-external-interfaces.csv:EXT-122] | T-33, T-47: verify applicable Keycloak TLS, action and authorized session outcome under the configured signature policy; before cutover, require T-34/AC-05 FAM-04 fit for the complete encoded `text/plain` POST body under the deployed HTTP scheme, version and framing; record bytes, effective limits and observed fit at the receiving Keycloak broker callback and each applicable intermediary; exclude this internal exchange from the counted T-55 rollup, not from capacity acceptance | Restore the matched internal route, signer and verifier settings without relaxing action or signature checks. |
| EXT-48 | WI-492 stages FAM-263 private-key JWT for upstream authorization-code redemption only after the profile, signer and peer gates for that issuer and grant pass | T-07, T-14 and FR-61/T-55: verify protected transport, peer signature verification and authorized code redemption; require LC-308 assertion fit and the separate FAM-263 full encoded private-key form fit for EXT-48 at the upstream endpoint and each applicable inspecting intermediary | Restore the approved code-grant signer, upstream route and trust without changing refresh; retain authorized peer verification keys until in-flight assertions settle. |
| EXT-123 | WI-492 stages FAM-263 private-key JWT for upstream refresh-token redemption only after the profile, signer and peer gates for that issuer and grant pass | T-07, T-33, T-47 and FR-61/T-55: verify protected transport, peer signature verification, successful refresh and retention or replacement of the refresh token; require LC-308 assertion fit and the separate FAM-263 full encoded private-key form fit for EXT-123 at the upstream endpoint and each applicable inspecting intermediary | Restore the approved refresh-grant signer, upstream route and trust without changing code redemption or discarding a valid replacement refresh token; retain authorized peer verification keys until in-flight assertions settle. |
| EXT-49 | Preserve the upstream UserInfo request and claims policy independently of WI-492 [data/3-external-interfaces.csv:EXT-49] | T-07, T-14 and T-55: verify protected transport, accepted bearer credentials and authorized claims, including signature verification when configured | Restore the approved UserInfo route and verification settings without changing token-grant signing. |
| EXT-89 | Preserve direct upstream OIDC backchannel logout and configured ID token hint handling independently of WI-492 [data/3-external-interfaces.csv:EXT-89] | T-07, T-47 and T-55: verify the configured request, upstream response and applicable transport on the direct logout route | Restore the approved logout endpoint and hint settings without changing token-grant signing. |
| EXT-127, EXT-129 | No format change: stage protected outbound email GETs with the authorized user access token [data/3-external-interfaces.csv:EXT-127, EXT-129]. | T-07, T-33, T-55: verify Bitbucket lookup without making email failure block sign-in; verify GitHub primary email lookup only when the profile lacks email [services/src/main/java/org/keycloak/social/bitbucket/BitbucketIdentityProvider.java:L64-L81] [services/src/main/java/org/keycloak/social/github/GitHubIdentityProvider.java:L151-L172, L189-L215]. | Restore the approved email routes and trust without changing scopes or profile behavior. |
| EXT-131 | No format change: qualify LinkedIn HTTPS discovery independently of the token and UserInfo calls [services/src/main/java/org/keycloak/social/linkedin/LinkedInOIDCIdentityProviderFactory.java:L53-L57, L69-L108]. | T-07, T-33, T-55: verify the issuer, endpoint and JWKS metadata consumed by the broker and the protected hop. | Restore the approved discovery source and client trust. |
| EXT-132 | No format change: qualify the configured OpenShift OAuth metadata GET over HTTPS where used [services/src/main/java/org/keycloak/social/openshift/OpenshiftV4IdentityProvider.java:L30-L59]. | T-07, T-33, T-55: verify the returned authorization and token endpoints; claim no TLS result for HTTP. | Restore the approved cluster metadata URL and client trust. |
| EXT-140 | No format change outside TLS: stage main-listener hybrid groups and overlapping authorized trust on direct HTTPS or passthrough; change certificate authentication only after FAM-02 qualifies [docs/guides/server/reverseproxy.adoc:L30-L34] [data/3-replacement-map.csv:FAM-02]. | T-04, T-08, T-10, T-11, T-33, T-55: verify group, full chain and configured required versus request behavior independently of forwarded certificates [docs/guides/server/mutual-tls.adoc:L14-L25]. | Restore approved listener policy and both trust directions without relaxing client authentication. |
| EXT-143 to EXT-146 | No format change: follow the EXT-09 protected directory route and configured bind for Add, Modify, Delete and Modify DN [data/3-external-interfaces.csv:EXT-09, EXT-143 to EXT-146]. | T-07, T-33, T-55: verify each write separately and TLS before bind for StartTLS; claim no TLS result for plain LDAP [federation/ldap/src/main/java/org/keycloak/storage/ldap/idm/store/ldap/LDAPContextManager.java:L91-L121, L174-L210, L237-L259]. | Restore the approved directory URL, trust and bind without reversing committed directory writes. |
| EXT-147 | No format change: keep authorized LDAP Password Modify on the protected EXT-09 route when the extended operation is enabled for non-Active Directory [federation/ldap/src/main/java/org/keycloak/storage/ldap/idm/store/ldap/LDAPIdentityStore.java:L371-L389]. | T-07, T-33, T-55: verify protected bind and the password-change result separately without recording credentials. | Restore the approved protected route, bind and operation setting without restoring an old password. |
| EXT-148, EXT-149 | No format change: stage Kubernetes issuer discovery HTTPS separately from EXT-17 key fetch and Operator reconciliation; preserve each path's conditional service-account bearer [services/src/main/java/org/keycloak/broker/kubernetes/KubernetesJwksEndpointLoader.java:L31-L47] [services/src/main/java/org/keycloak/broker/kubernetes/KubernetesUtils.java:L49-L69] [services/src/main/java/org/keycloak/broker/kubernetes/KubernetesIdentityProviderConfig.java:L85-L117]. | T-07, T-33, T-55: verify discovery for key loading and provider validation separately, including bearer use only under each path's condition. | Restore the approved discovery URLs and trust without broadening bearer use. |
| EXT-151 | No format change: qualify the Operator API client's HTTPS hop for bootstrap Secret creation when no custom Secret is configured, separately from EXT-39 read and credential generation [operator/src/main/java/org/keycloak/operator/controllers/KeycloakAdminSecretDependentResource.java:L23-L51]. | T-07, T-33, T-55: verify authorized creation in the resource namespace and preservation of a configured custom Secret without recording values. | Restore approved API client transport and trust without deleting or regenerating the Secret. |
| EXT-152 | No format change: qualify HTTPS on the main listener for the optional hostname diagnostic page without enabling it for migration [docs/guides/server/hostname.adoc:L168-L175] [quarkus/runtime/src/main/java/org/keycloak/quarkus/runtime/services/resources/DebugHostnameSettingsResource.java:L59-L109]. | T-04, T-33, T-47, T-55: verify enabled and disabled behavior; check the chain on direct or passthrough HTTPS only. | Restore the approved main listener and diagnostic setting. |
| EXT-172 | No change: retain the Admin Console's browser-local UUID row keys, not credentials [js/apps/admin-ui/src/components/dynamic/ClaimDisplayComponent.tsx:L29, L46-L56, L70-L84, L150-L151]. | T-47, T-55: verify native UUID behavior and the applicable compatibility path without inferring native security properties [js/themes-vendor/src/main/js/web-crypto-shim.js:L28-L55]. | Restore the approved console bundle and matching shim. |
| EXT-184 | No format change: qualify the login browser's status route over Keycloak HTTPS and retain initiating-session correlation and non-consuming status reads [services/src/main/java/org/keycloak/broker/oid4vp/OID4VPIdentityProviderEndpoint.java:L241-L284]. | T-22, T-33, T-55: verify status variants and the completion link only for the authorized browser on completion. | Restore the approved status route without changing session or deferred state handling. |
| EXT-185 | No format change: qualify the login browser's completion route over Keycloak HTTPS; retain the matching response code, initiating session and single consumption [services/src/main/java/org/keycloak/broker/oid4vp/OID4VPIdentityProviderEndpoint.java:L286-L335]. | T-22, T-33, T-55: verify authorized completion with stored verified claims independently of polling. | Restore the approved completion route without reviving consumed authorizations. |

For EXT-108, verify the resulting encrypted assertion separately on EXT-08 with T-20.

### Release and isolated test exchanges

These proposed changes are limited to release tooling and isolated Azure CI test VMs, with no Keycloak runtime cutover or production SSH route [data/3-external-interfaces.csv:EXT-211 to EXT-214].

| Exchange and owner | Readiness and coexistence | Notice and verification | Rollback |
| ------------------ | --------------------------------- | ------------------------------- | ----------------------- |
| EXT-211 Maven release signature (RUN) | Resolution of the current GPG key algorithm and qualification of an approved ML-DSA or SLH-DSA OpenPGP profile with the release channel and exact signing and verification tools before switching; both approved verification keys published during overlap, with classical signatures only for approved compatibility | Before switching, notice to release engineering and Maven verifier owners; T-45: complete detached signature fit (LC-226), verification of a synthetic artifact with a trusted release key and rejection of an invalid signature | Restore the last approved signer and verifier policy or halt publication; never accept an unsigned artifact. |
| EXT-212 Distribution checksum download (RUN) | Agreement between publisher and downloader on the SHA-256 or stronger sidecar format before switching; legacy MD5 or SHA-1 sidecars only under an approved format exception, never trusted for integrity | Before switching, notice to repository operators and download client maintainers; T-45: complete sidecar fit at both ends (LC-227), acceptance of a matching strong digest and refusal of a missing or mismatched strong digest | Restore only a previously approved strong-digest publication and downloader configuration or suspend downloads; never fall back to legacy sidecars or skip signature verification. |
| EXT-213 Azure test VM provisioning input (PER) | Azure acceptance of the complete OpenSSH public-key line for the approved test key type before changing the default; canary provisioning on disposable VMs separate from the approved baseline | Before canarying, notice to Azure provisioning and persistence CI owners; T-53: input fit (LC-280) and provisioning of only the intended key for the synthetic test account, independently of SSH login | Discard the canary VM and revoke its test credential; reprovision with the last approved input or stop provisioning, without changing SSH authentication policy. |
| EXT-214 Isolated test SSH authentication (PER) | Published SSH signature profile supported by the exact SSH client and server versions, with VM host key verification before switching; old and new authorized credentials tested on separate isolated VMs | Before switching, notice to Ansible runner and test VM image maintainers; T-53: full authentication packet fit (LC-281), evidence of the selected profile, acceptance of the approved key and rejection of the retired key | Restore the prior approved SSH profile with a still-authorized test credential or stop the job; require host verification and keep retired keys denied. |

### Inbound application and broker cutover

Notify the registered role for each row below even when several exchanges share a counterparty key, and check the direct listener and proxy separately before switching policy [data/3-external-interfaces.csv:EXT-94 to EXT-99, EXT-120, EXT-173 to EXT-175] [data/3-limit-checks.csv:consumer, interface_ids].

**Token revocation.** The URL-encoded POST authenticates the client, triggers its revocation policy event and reads the access or refresh token from the `token` form field [services/src/main/java/org/keycloak/protocol/oidc/endpoints/TokenRevocationEndpoint.java:L87-L106, L187-L229].
If DPoP is enabled and the client policy applies its binding executor, the executor verifies the proof and checks its binding to the token [services/src/main/java/org/keycloak/services/clientpolicy/executor/DPoPBindEnforcerExecutor.java:L113-L118, L143-L145, L208-L220].
When client policy applies the mutual TLS holder-of-key executor, the revocation check uses a client certificate matching the token's certificate binding [services/src/main/java/org/keycloak/services/clientpolicy/executor/HolderOfKeyEnforcerExecutor.java:L102-L104, L158-L170] [services/src/main/java/org/keycloak/services/util/MtlsHoKTokenUtil.java:L76-L114].

**Broker token retrieval.** On the same broker token path, default-enabled version 1 GET (EXT-95) verifies the realm access token from `Authorization` through the bearer-token authenticator, which delegates to the DPoP verifier [services/src/main/java/org/keycloak/services/resources/IdentityBrokerService.java:L304-L316, L439-L455] [services/src/main/java/org/keycloak/services/managers/AppAuthManager.java:L189-L202].
Opt-in version 2 POST (EXT-120) uses the configured confidential-client authentication and verifies a separate realm access token from the `token` form field through its own DPoP verifier call [common/src/main/java/org/keycloak/common/Profile.java:L205-L206] [services/src/main/java/org/keycloak/services/resources/IdentityBrokerService.java:L318-L341, L351-L362].
A signed client assertion is one selectable POST authentication method, not the access token [services/src/main/java/org/keycloak/authentication/authenticators/client/ClientAssertionState.java:L62-L66] [services/src/main/java/org/keycloak/authentication/authenticators/client/JWTClientAuthenticator.java:L68-L91].
When DPoP is required, the verifier checks the separate `DPoP` proof header against the access token supplied by the handler [services/src/main/java/org/keycloak/services/util/DPoPUtil.java:L254-L283, L531-L546].
When version 2 requires DPoP, use configured client authentication that leaves the `Authorization` header available for the `DPoP` scheme [data/3-external-interfaces.csv:EXT-120].

**Token-based logout.** The URL-encoded POST selects this branch with `refresh_token`, which can carry a refresh or offline token [services/src/main/java/org/keycloak/protocol/oidc/endpoints/LogoutEndpoint.java:L389-L407, L594-L612].
The handler delegates client authentication; when the configured method uses a signed assertion, send it in the form [services/src/main/java/org/keycloak/protocol/oidc/endpoints/LogoutEndpoint.java:L568-L585, L799-L807] [services/src/main/java/org/keycloak/authentication/authenticators/client/ClientAssertionState.java:L62-L66].
The refresh-token verifier checks the client and token confirmation and requires a matching client certificate when the token is certificate-bound [services/src/main/java/org/keycloak/protocol/oidc/TokenManager.java:L408-L412, L443-L469].

| Exchange | Required coexistence and partner test | Rollback checkpoint |
| ----------------- | ----------------------------------------------------- | ------------------------------ |
| EXT-94 Token revocation | Revoke authorized old and new tokens with the configured client method; check complete form fit separately from DPoP header fit and token binding, and verify certificate binding where required by policy [data/4-tests.csv:T-34, T-42, T-52]. | Restore prior approved client policy and key acceptance without disabling binding enforcement. |
| EXT-95 Broker token retrieval version 1 GET | Verify authorized old and new realm access tokens in `Authorization` with `Bearer` when unbound or `DPoP` and a separate proof when required; check full header fit, the broker read-token role and client and provider permissions, not version 2 form authentication [services/src/main/java/org/keycloak/services/resources/IdentityBrokerService.java:L433-L491] [services/src/main/java/org/keycloak/services/util/DPoPUtil.java:L254-L283, L531-L536] [data/4-tests.csv:T-34, T-42, T-52, T-55]. | Restore the approved GET route, verifier and keys without widening authorization or weakening proof binding. |
| EXT-120 Broker token retrieval version 2 POST | Verify confidential-client authentication, the realm access token in `token` and any configured client assertion as separate form fields; check any required DPoP proof and token binding independently of form fit [data/3-external-interfaces.csv:EXT-120] [data/4-tests.csv:T-34, T-35, T-42, T-52, T-55]. | Restore the approved POST feature gate, client and verifier settings without discarding stored upstream tokens. |
| EXT-96 RP-initiated logout | With each relying party, verify server acceptance of authorized old and new `id_token_hint` signatures in GET and POST; check complete query and form fit [services/src/main/java/org/keycloak/protocol/oidc/endpoints/LogoutEndpoint.java:L171-L225, L389-L407] [data/4-tests.csv:T-34, T-47]. | Restore the approved hint verification policy and retained verification keys. |
| EXT-97 Device authorization | Retain the approved profile until the device client verifies configured authentication, request-object validation, form fit and the device code response independently of polling [services/src/main/java/org/keycloak/protocol/oidc/grants/device/endpoints/DeviceEndpoint.java:L119-L135, L184-L216, L390-L402] [data/4-tests.csv:T-34, T-35, T-47]. | Restore client authentication and request-object settings without changing the polling contract. |
| EXT-173 Browser device verification GET | Verify that the URI opens the code entry page or starts sign-in with a valid pending user code in the query [services/src/main/java/org/keycloak/protocol/oidc/grants/device/endpoints/DeviceEndpoint.java:L230-L274] [data/3-external-interfaces.csv:EXT-173] [data/4-tests.csv:T-55]. | Restore the prior verification URI without relaxing pending-code checks. |
| EXT-174 Browser device verification POST | Verify the manually entered user code in the form, including return to verification for an invalid or expired code [services/src/main/java/org/keycloak/protocol/oidc/grants/device/endpoints/DeviceEndpoint.java:L236-L287, L353-L377] [data/3-external-interfaces.csv:EXT-174] [data/4-tests.csv:T-55]. | Restore the prior form submission route without relaxing pending-code checks. |
| EXT-175 Device token polling and redemption | Verify that the issuing client handles pending and slow-down responses, redeems an approved code at the token endpoint and cannot reuse it; verify DPoP separately when required [services/src/main/java/org/keycloak/protocol/oidc/grants/device/DeviceGrantType.java:L153-L168, L221-L291, L311-L312, L360-L388] [data/3-external-interfaces.csv:EXT-175] [data/4-tests.csv:T-42, T-52, T-55]. | Restore the approved grant and client configuration without permitting redemption of a consumed code. |
| EXT-98 Token-based logout | Qualify both refresh and offline token logout with the configured client method, including form fit for any configured signed assertion and a matching client certificate when the token is certificate-bound [data/4-tests.csv:T-35, T-47]. | Restore the prior authorized client and verifier settings with old token reads intact. |
| EXT-99 Inbound back-channel logout | With each upstream provider, verify acceptance of signed `logout_token` under the approved issuer key schedule, complete POST fit and correct session termination [services/src/main/java/org/keycloak/protocol/oidc/endpoints/LogoutEndpoint.java:L640-L681] [services/src/main/java/org/keycloak/broker/oidc/OIDCIdentityProvider.java:L712-L725] [data/4-tests.csv:T-14, T-34, T-47]. | Keep approved issuer keys for still-valid logout tokens from both generations, never an unsigned acceptance path. |

Before each cutover, retain the prior application, configuration, keys and trust material under access control, with a verified recovery point.
Stop issuing under the new profile and restore the prior approved signing or encryption settings independently of verification and decryption.
Apply this rule to the wire dispositions above: restore an issuance or routing setting only if the restored path still reads valid objects from both authorized generations, including output already issued during the canary.
Keep the matching reader profiles, key IDs, protected keys and public metadata until the applicable object validity and retention windows have ended, affected readers have refreshed their caches or imports, and in-flight exchanges have settled.
If the prior consumer cannot read a valid new object, hold cutover unless the exchange owner has qualified an approved continuity route that preserves both authorized reads without widening policy or losing still-valid replay or revocation decisions.
For T-25, record signed objects from both generations that verify across JWKS or metadata refresh; for T-26, record authorized decryption or integrity checks for both generations after the write profile is restored [data/4-tests.csv:T-25, T-26].
For T-32, rehearse restoring writes while both generations remain usable at the actual recipients, including a valid canary token or in-flight assertion, and confirm that refused, revoked or consumed objects do not gain access [data/4-tests.csv:T-32].
Record separate cutover and rollback outcomes for each applicable no-key-ID reader, including the actual encrypted restart-cookie path, as specified in the Master test strategy.
For FAM-76, apply PM-72 in document 4's [Functional parity matrix](4-requirements-and-acceptance.md#functional-parity-matrix) and FR-25 and FR-56 in its [Requirements traceability matrix](4-requirements-and-acceptance.md#requirements-traceability-matrix) to preserve replay continuity on both sides of the rollout.
Require T-51 marker derivation and complete fit evidence per configured path (LC-302 and LC-303) before activation, plus T-32 rollback evidence through each still-live entry's original expiry [data/4-tests.csv:T-32, T-51].
Quiesce writes and traffic for a schema rollback, follow BR-C-041's ordered restore in document 2's [Current-state business rules](2-business-rules-and-security.md#current-state-business-rules) and verify the matched installation and database before resuming traffic [Technical Specification:8.5].
If the matched restore cannot retain authorized new reads or their security state, require an approved continuity route outside the restored state before cutover.

### WebAuthn rollout and recovery

In PH-4.3, establish the console's existing policy and supported behavior without activating a new authenticator profile; resolve deployed WebAuthn parameters in WI-111 and the browser's registration offer in WI-112 [data/5-backlog.csv:WI-111, WI-112].
In PH-5, WI-075 records the exact non-FIPS runtime, provider, verifier, enabled feature and effective realm offer; use WI-112's browser and authenticator evidence before enrolling a credential [data/5-backlog.csv:WI-075, WI-112] [data/2-dependency-crypto.csv:DEP-045, DEP-046].
Follow BR-F-16 in document 2's [Future-state business rules](2-business-rules-and-security.md#future-state-business-rules) and document 3's [WebAuthn enrollment policy](3-target-design.md#webauthn-enrollment-policy): WI-491 binds the server's approved COSE offer to the challenge and rejects an out-of-policy response before storage, independently of browser filtering [data/5-backlog.csv:WI-491].
Use separate strict and approved compatibility realms, and do not insert a classical offer or retry in the compatibility realm on an empty, unsupported or refused strict offer.
WI-110 passes the strict offer unchanged to EXT-02 and verifies enrollment at EXT-22; use EXT-160 and EXT-58 for the corresponding assertion with separate interactive and supported conditional mediation results [data/5-backlog.csv:WI-110] [data/3-external-interfaces.csv:EXT-02, EXT-22, EXT-160, EXT-58].
At M-09, use T-23 to record actual ML-DSA-65 enrollment and a server-verified assertion from that credential and the separately permitted classical control; require T-24 refusal, T-38 encoded form fit and T-47 parity before promotion [data/4-tests.csv:T-23, T-24, T-38, T-47].
Use WI-071 and WI-017 for the broader console and server rollout only on separately qualified profiles, including explicit FIPS provider qualification rather than extending the non-FIPS result [data/5-backlog.csv:WI-071, WI-074, WI-017, WI-018] [data/4-tests.csv:T-27].
A preserved record alone does not preserve sign-in: the verifier rejects an enrolled algorithm when it is disabled [services/src/main/java/org/keycloak/credential/WebAuthnCredentialProvider.java:L214-L225] [services/src/main/java/org/keycloak/crypto/WebAuthnSignatureAlgorithms.java:L36-L41].
Use T-32 to reverse enrollment while retaining the realm, relying-party mapping, provider and qualified verifier; verify fresh assertions for both authorized generations with separate interactive and supported conditional results.
If either generation cannot sign in, hold rollback until an approved recovery route is tested for affected users, including a user whose only sign-in credential uses the new profile; do not widen strict enrollment to recover sign-in [data/4-tests.csv:T-32].

## Master test strategy

Use [data/4-tests.csv:test_id, type, expected_result, enforcement_boundary] and [data/4-traceability.csv:requirement_id, test_ids, acceptance_ids] to retain evidence per test, requirement, exchange and enforcing layer.
Apply the matched, same-run classical reference in document 4's [Verification boundaries and controls](4-requirements-and-acceptance.md#verification-boundaries-and-controls) to T-09 and T-16, and report performance only as proposed-to-classical ratios with the measure and direction stated.

| Test type | First required gate | Proposed environment | Evidence owner |
| --------- | ------------------- | -------------------- | -------------- |
| Unit | G1 for cluster profile, exact implementation and provider readiness. | Isolated optimized artifacts and synthetic fixtures with pinned runtime and providers; an offline evidence workspace for T-48 at G7. | Accountable component maintainer; the release inventory owner assembles T-48. |
| Interoperability | M-01 for the cluster proof; repeat on each applicable later exchange. | Qualified Keycloak peers for both JGroups credential backends; staged browser, authenticator, connector and external peer exchanges for their own phases. | Accountable exchange owner, with the peer or consumer owner confirming its result. |
| Performance | M-03 for T-09 on the applicable PER hybrid rollout; T-16 at the applicable signature rollout, including WebAuthn at M-09. | Dedicated controlled ratios against matched classical arms; use an isolated compatibility configuration and keep handshake resumption separate. | Performance verification owner, with the rollout owner recording the gate decision. |
| Negative | M-01 for rejected cluster trust and rotation refusal when readiness is incomplete; apply at each later gate, including T-28 before relying on any exception. | Isolated synthetic fixtures on the actual enforcing layer, with the matching allowed control on the same scope or the separately approved compatibility route. | Owner of the enforcing boundary; the security governance owner records T-28 decisions. |

Repeat the applicable tests before promotion on each changed boundary, even when its test type first ran in an earlier phase.
For T-09, report median and stated tail latency ratios and the CPU ratio per successful full handshake, with protocol, cipher suite, group and sample counts as metadata and any resumption result reported separately.
For T-16, report separate signing and verification latency and CPU ratios, with the selected profile, encoding and independent verifier result as metadata; use the same authenticator for comparable passkey arms.
Use raw per-arm latency and CPU measurements only as inputs to ratio computation, not as reported results [data/4-tests.csv:T-09, T-16].
Require these measured ratios before the applicable transport or signature rollout and at its phase exit; functional results and inferred size alone cannot close those gates.

| Test type or coverage theme | Coverage and acceptance evidence |
| ----------------------- | ----------------------------------------------------------------------------- |
| Unit | T-01, T-02, T-29, T-43 and T-48 to T-51: provider/build selection, registration versus offer and eligibility, settings-only choice, password hashing, internal integrity, minimum key sizes, release reconciliation, signing fixtures, replay continuity, local lookup digest and fixture round trips. |
| Interoperability | T-04, T-06 to T-08, T-10, T-12 to T-14, T-17 to T-23, T-25 to T-26, T-30 to T-42, T-44 to T-47 and T-52 to T-56: verify the authorized outcome at each actual exchange or consumer; a scoped exception is not a pass. |
| Performance | T-09 and T-16: report full-handshake and separate signing and verification ratios under document 4's [Verification boundaries and controls](4-requirements-and-acceptance.md#verification-boundaries-and-controls), and assess complete encoded fit separately. |
| Negative | T-03, T-05, T-11, T-15, T-24, T-27, T-28 and T-57: verify refusal and paired allowed controls at the boundaries below. |
| Complete-message capacity | T-33 through T-42: TLS handshakes including HTTPS diagnostics, certificates, signed token and logout variants, HS512 introspection forms, client assertions, JWE, SAML including both SOAP logout bodies, WebAuthn forms, storage, SD-JWT, mdoc and DPoP including applicable device redemption; a listener example does not establish any downstream proxy or application fit. |
| Rollback | T-32: rehearse rollback for each changed wire format or stored key; reverse issuance or enrollment separately from authorized reads or sign-in, collect separate evidence for the applicable no-key-ID readers below, and verify the matched installation and database restore when the schema changes. |
| Closing reconciliation | T-47 checks every canonical parity row and its joined tests; T-48 checks release coverage, every asset disposition and component agility, as specified in the final evidence below. |

For T-44, keep the fixed-profile SAML artifact-binding round trip as a control for source identifier generation and resolution, and test any new identifier format separately if adopted [data/4-tests.csv:T-44].
For updated X.509 subject and authority identifiers, use T-44 to close the complete-certificate or chain comparison at the actual consumer [data/3-limit-checks.csv:LC-311].
Record release signature and checksum evidence separately in T-45 (EXT-211 and EXT-212), and test-host provisioning and SSH authentication separately in T-53 (EXT-213 and EXT-214).
Keep those four results outside the counted counterparty rollup [data/4-tests.csv:T-45, T-53] [data/3-external-interfaces.csv:EXT-211 to EXT-214].

| Refusal boundary | Required negative and paired compatible behavior |
| ------------------------- | --------------------------------------------------------------------------- |
| Inbound main or management listener | T-05: prove strict refusal before HTTP or realm selection at the boundary in document 3's [Policy and transport boundaries](3-target-design.md#policy-and-transport-boundaries). |
| Outbound TLS engine | T-05 and T-07: refuse classical-only peers before sending application data on the outbound hop, even when a realm initiates the connection. |
| Terminating proxy | T-08: refuse a classical-only peer under strict edge policy. |
| Request-time signer or verifier | T-03 and T-15: refuse unregistered, unsupported and disallowed choices without substitution, including a registered and advertised choice that is unauthorized for the client. |
| WebAuthn enrollment and sign-in | T-24: refuse a strict empty or unsupported offer without retrying in the compatibility realm, refuse an out-of-policy credential at server verification, and refuse invalid assertions without starting a session. |
| Provider capability and trust validation | T-01 and T-27 distinguish a missing startup capability from request-time policy refusal, with qualified provider and non-FIPS controls as applicable. |
| Exception register and the affected route or profile | FR-13/T-28: require the authorized security approver, asset IDs, applicable peer, precise scope, reason, compensating control and limit, expiry and review triggers [data/4-traceability.csv:FR-13] [data/4-tests.csv:T-28]. |

For inbound main or management TLS, T-04 supplies the qualified hybrid control and T-06 supplies the separately authorized classical control.
For EXT-199 to EXT-210, record T-06 per approved TLS 1.3 route or document a strict-only disposition.
For the outbound TLS engine, prove effective connector-specific protocol, suite, group and trust with allowed and refused cases, using a separately authorized T-06 route for the classical control rather than crediting a listener setting or JVM default.
For a terminating proxy on an authorized compatible route, confirm edge acceptance and test the Keycloak hop independently.
For request-time signer and verifier controls, T-02 and T-14 independently show that the same operation succeeds for an authorized client.
For cluster trust, use T-12 to pair fresh mutual TLS with an authorized peer against refusal when a participating node lacks trust readiness or presents a retired credential; a shared group is not a trust pass [data/4-tests.csv:T-12].
For WebAuthn, T-23 covers the strict positive flow and the separately permitted classical control under [WebAuthn rollout and recovery](#webauthn-rollout-and-recovery).
For trust validation, T-10 and T-11 verify acceptance and refusal of identity evidence at the actual consumer without crediting an allowed bypass as a valid-chain control.
For FR-13 and T-28, refuse missing, pending, expired, wrong-approver or wrong-scope claims at the affected route or profile.
Reopen exception review on expiry or a change of peer, profile or provider, and require an explicit decision before carrying approval to a changed scope.
For T-28, compare an active same-scope allowed control (T-06 for compatible TLS) and a separately authorized renewal; record residual risk and report excepted interoperability as not passed.

### Evidence to collect at the enforcing boundary

- **Provider and discovery:** For T-01, apply document 3's [Target-state architecture](3-target-design.md#target-state-architecture), holding the optimized artifact fixed to verify unchanged provider selection or explicit refusal before rebuilding and qualifying the selected provider.
  For T-02 and T-03, compare the incumbent behavior in document 2's [Current-state business rules](2-business-rules-and-security.md#current-state-business-rules) with the proposed offer and authorization in document 3's [Policy and transport boundaries](3-target-design.md#policy-and-transport-boundaries).
  Record separate FR-02 results for registered capability, the realm-wide offer per discovery field and request-time client eligibility, including independent checks of `none` in the two applicable fields.
  Check that a registered but globally suppressed choice is not advertised, and compare authorized and unauthorized clients using the same realm metadata.
  Verify the authorized client override with the realm default unchanged where the protocol permits it [data/4-tests.csv:T-01, T-02, T-03] [data/4-traceability.csv:FR-02].
- **TLS selection:** For T-04, use the listener and inheritance rules in document 2's [Current-state business rules](2-business-rules-and-security.md#current-state-business-rules) to verify configured, effective and negotiated protocol, cipher suite and group on both main and management, including inherited and explicit management policy.
  With no group override, give the enforcing endpoint a capable peer and a real choice among groups and verify the X25519MLKEM768 default; test policy-selected SecP384r1MLKEM1024 separately.
  In T-06 require the permitted TLS 1.2 AES-256-GCM record suite and independently test whether an active, scoped approval permits AES-128; without that approval, refuse it.
  Apply document 3's [Policy and transport boundaries](3-target-design.md#policy-and-transport-boundaries) in T-05 and T-07 by verifying connector policy at the actual engines for implicit SMTP TLS, SMTP STARTTLS and applicable direct and layered SAML adapter sockets.
  Require strict outbound refusal before application data and withhold a pass if the engine does not enforce the policy [data/4-tests.csv:T-04, T-05, T-06, T-07].
- **Mutual TLS:** In T-10/T-11 keep direct required and requested client authentication and forwarded certificate checks distinct.
  For outbound mutual TLS, including applicable EXT-40 cases, use an originating client and a receiving peer; prove the client validates the server identity and the peer validates the client identity.
  Require a matching valid control and independent refusal in each direction; server-only authentication or certificate-status retrieval does not prove mutual TLS [data/4-tests.csv:T-10, T-11] [data/3-external-interfaces.csv:EXT-40].
- **Encryption and retirement:** In T-18 separate intentionally unset optional ID-token and UserInfo encryption from explicitly invalid, unavailable or disallowed choices.
  Verify the four intentional UserInfo modes (plain JSON, signed JWT, encrypted unsigned JSON and encrypted signed JWT), and require refusal without plaintext when required encryption cannot be completed.
  Use the T-25 controls in document 4's [Verification boundaries and controls](4-requirements-and-acceptance.md#verification-boundaries-and-controls) as retirement evidence, and keep authoritative verifier refusal, JWKS removal and reader refresh as separate recorded outcomes.
  Keep T-26 decryption and T-32 continuity tests for both authorized generations before retirement [data/4-tests.csv:T-18, T-25, T-26, T-32].
- **No-key-ID continuity:** In T-32, record cutover and rollback results separately for each applicable reader [data/4-tests.csv:T-32].
  For offline JWS, verify a retained authorized token with the required active signing key.
  For client JWE, decrypt a retained authorized envelope with the required active encryption key and verify the expected client result.
  For encrypted restart cookies, use an actual legacy `KC_RESTART` cookie issued for a synthetic session with no `kid` in its outer JWE, and exercise the session restart path for its original realm and client [services/src/main/java/org/keycloak/protocol/RestartLoginCookie.java:L136-L176, L179-L205].
  When both approved keys remain selected, verify that the still-authorized cookie restarts the expected session before cutover, on the canary and after rollback.
  When draining or reissuing, verify before changing either key that no outstanding authorized legacy cookie still needs it, then verify session restart at cutover and after rollback with the reissued cookie or a fresh approved session, as applicable.
  Record the outcome and protected fixture and key references, not the artifact or key values; offline JWS and client JWE results do not establish restart-cookie coverage.
- **Credential signatures and digests:** After the format and peer gates, T-22 inspects the actual issued credential for the approved ML-DSA-65 proof algorithm and matching signing key, checks applicable advertised metadata and verifies the signature independently.
  Test unsupported wallets and authorized older credentials separately.
  In T-40/T-41 inspect the declared SHA-384 digest and independently verify its application to new SD-JWT disclosures or mdoc data elements, respectively; verify each format's existing or default digest separately.
  Keep the SHA-224 rejection fixture and unchanged presentation key-binding digest as separate controls.
  Check direct API, proxy, wallet and verifier capacity separately from signature and digest selection [data/4-tests.csv:T-22, T-40, T-41, T-42, T-52].
- **WebAuthn assertion concurrency:** In T-23/T-49 require exactly one successful update for the same positive counter advancement on the comparable ML-DSA credential; prevent a stale overwrite and verify the resulting stored counter.
  Run the zero-counter case separately.
  T-23 records actual credential selection and verified sign-in, the classical control and continued authorized reads; T-24 records strict refusal [data/4-tests.csv:T-23, T-24, T-49].
- **FIPS:** With the supported FIPS modules, enabling hybrid TLS fails startup when the runtime offers no hybrid group [docs/guides/server/post-quantum-cryptography.adoc:L94-L97] [quarkus/runtime/src/main/java/org/keycloak/quarkus/runtime/tls/HybridKeyExchange.java:L110-L124].
  The OAuth ML-DSA feature guard independently disables that path in FIPS mode [services/src/main/java/org/keycloak/utils/FeatureHelper.java:L7-L9].
  Use document 2's [Dependency evidence](2-business-rules-and-security.md#dependency-evidence) for the FIPS module versions and provider constraints.
  In proposed T-27, record those two refusal outcomes independently in strict and non-strict mode and verify WebAuthn approval or refusal for the exact operation and provider [data/4-tests.csv:T-27].
  Keep approved password and keystore controls, separate non-FIPS controls, and future activation on the separately qualified WI-432 candidate distinct [data/5-backlog.csv:WI-082, WI-432].
- **OTP and SSH:** In T-30 record the complete enrollment encoding and effective bound at the OTP app (LC-219) and separately the stored algorithm field and effective storage bound (LC-220), each with its own pass or open verdict.
  Keep QR and manual setup and stored-algorithm verification distinct.
  In T-53 prove actual acceptance of the intended public key at approved test-host provisioning (LC-280) separately from SSH authentication (LC-281); measure each full encoding and bound and record each result independently [data/4-tests.csv:T-30, T-53] [data/3-limit-checks.csv:LC-219, LC-220, LC-280, LC-281].
- **Assertion limits:** Apply document 4's [Complete-message checks](4-requirements-and-acceptance.md#complete-message-checks) to inbound retrieval, recording T-34 access-token fit separately on the EXT-95 version 1 GET and the EXT-120 version 2 POST.
  For version 2, record T-35's confidential-client assertion result independently of T-34, and do not include version 1 in the assertion-form result.
  Apply the stock and adjustable assertion limits in document 3's [Encoded-message limits](3-target-design.md#encoded-message-limits) to the applicable token-endpoint cases, keeping decoded parameter and full form fit separate (LC-282 and LC-283).
  Use a valid ML-DSA-65 assertion for the stock above-limit case and hold it fixed for the under-bound, at-bound and over-bound comparisons.
  Record ordinary, no-bearer UMA and bearer outcomes separately, distinguishing warnings from fail-fast refusals.
  Use T-42 for separate DPoP header fit, T-52 for binding to the token from each contract's carrier and T-55 to record both authorized retrieval outcomes independently of fit [data/4-tests.csv:T-34, T-35, T-42, T-52, T-55].
- **Internal policy:** In T-43 inspect the actual integrity choice on a synthetic internal artifact and verify it using the matching key.
  On the same build, change only approved server policy where another choice is allowed; require the output to reflect that choice.
  Realm and client settings must have no effect, and unsupported or mismatched requests must be refused without substitution [data/4-tests.csv:T-43].
- **Kerberos:** In T-46 distinguish outbound Java GSS ticket acquisition from the KDC (EXT-10, LC-224), inbound browser service-ticket sign-in in both HTTP framings (EXT-60, LC-222/223) and the outbound delegated bridge request (EXT-87, LC-225).
  Record the authorized outcome, actual type and carrier, complete encoding and applicable bound at each consumer; successful browser sign-in proves neither outbound exchange [data/4-tests.csv:T-46] [data/3-limit-checks.csv:LC-222 to LC-225].
- **Replay state and local lookup:** Use document 4's [Functional parity matrix](4-requirements-and-acceptance.md#functional-parity-matrix) and [Requirements traceability matrix](4-requirements-and-acceptance.md#requirements-traceability-matrix) for the replay continuity contract at cutover and rollback.
  In T-51, use fixed synthetic inputs to verify FAM-76 marker derivation independently and record complete fit for each configured distributed-cache and stateless JPA path (LC-302 and LC-303).
  In T-32, record whether still-live markers from both sides of cutover prevent reuse across nodes and after rollback until their original expiry.
  Independently verify SHA-256 local lookup cache-key derivation and compare issuer and client-attribute results on hits and misses without persistent migration [data/4-tests.csv:T-32, T-51] [data/3-limit-checks.csv:LC-302, LC-303].

For revocation, application logout, device authorization and inbound back-channel logout, test the applicable complete forms, queries and headers at their own consumers [data/3-external-interfaces.csv:EXT-94, EXT-96 to EXT-99] [data/4-tests.csv:interface_ids].
Record device verification GET and POST and device grant polling or redemption as separate T-55 outcomes, not as part of the EXT-97 authorization response [data/3-external-interfaces.csv:EXT-97, EXT-173 to EXT-175] [data/4-tests.csv:T-34, T-55].
The existing dedicated hybrid fork is selected in CI on Java 27, pins X25519MLKEM768 and currently selects LDAP coverage [.github/workflows/ci.yml:L353-L357] [tests/base/src/test/java/org/keycloak/tests/suites/HybridKeyExchangeTestSuite.java:L8-L17].
Extend that suite for connector fixtures; use separate process runs for the no-override and policy-selected cases, and staged peer and proxy runs for deployed topologies.
FIPS jobs use Java 25 in containers and select strict and non-strict verification configurations, with test suites covering mutual TLS, X.509, keystores and sign-in [.github/workflows/ci.yml:L951-L997] [.github/scripts/run-fips-ut.sh:L3-L24, L29] [.github/scripts/run-fips-it.sh:L4-L17, L25-L30, L54-L61] [tests/base/src/test/java/org/keycloak/tests/suites/FipsStrictTestSuite.java:L31-L54] [tests/base/src/test/java/org/keycloak/tests/suites/FipsNonStrictTestSuite.java:L31-L54].
Extend the FIPS unit job for isolated provider checks and both integration suites for their applicable operation and refusal cases; use a separate non-FIPS control and the isolated candidate for future FIPS qualification.
Neither suite substitutes for the qualified cluster runtime and peer combinations, the other endpoint cases or the separate controlled T-09 and T-16 performance runs.
The pinned `WebAuthnMLDSATest` uses Chrome 155 or later with a virtual authenticator and the feature enabled to cover registration, sign-in, invalid signature rejection and stored counter handling, including ML-DSA-65 [tests/webauthn/src/test/java/org/keycloak/tests/webauthn/WebAuthnMLDSATest.java:L32-L53, L63-L103, L132-L136].
The virtual test does not establish Account Console handoff, concurrent assertions, physical authenticator or deployed peer coverage [tests/webauthn/src/test/java/org/keycloak/tests/webauthn/WebAuthnMLDSATest.java:L32-L53, L63-L103, L132-L136].
For the PH-5 WebAuthn rollout, reuse the virtual baseline in T-23 and T-24 and qualify those additional cases separately in the applicable tests [data/4-tests.csv:T-23, T-24, T-38, T-49].
Keep the three TEST-only browser callbacks for WebAuthn registration and authentication error and policy coverage; the exercised algorithm and parameters remain unknown [tests/webauthn/src/test/java/org/keycloak/tests/webauthn/WebAuthnErrorMessagesTest.java:L207-L218] [tests/webauthn/src/test/java/org/keycloak/tests/webauthn/WebAuthnPolicyComplianceTest.java:L186-L189] [data/2-cbom.csv:CB-TSA-3639, CB-TSA-3640, CB-TSA-3646].
Retain them under EXC-156 using synthetic test material and require WI-018 to record separate positive results rather than counting the callbacks as proof of successful registration or authentication [data/5-backlog.csv:EXC-156, WI-018].
Reserve T-27 for strict and non-strict FIPS qualification, where WebAuthn availability depends on the configured provider's approved algorithms [data/4-tests.csv:T-27] [docs/guides/server-admin/partials/authentication/webauthn.adoc:L137-L144].

### Final acceptance evidence

For T-48, pin the release revision and the corresponding delivery artifacts, census the release tree across all components and areas, and record search coverage by group, including hits recorded as assets and reasons for excluding other hits [data/2-coverage.csv:search_group] [data/4-tests.csv:T-48].
Require valid scope and class evidence at each asset locator; retain the inventory's manifest-or-UNKNOWN treatment for opaque assets rather than inspecting unsupported containers or guessing their contents [2-business-rules-and-security.md:Security and vulnerability assessment].
Reconcile the baseline CBOM by ID to retained, migrated, reclassified or removed dispositions with evidence and include every newly introduced asset found in the pinned release census.
Reject unexplained omissions and report any missing PROD UNKNOWN resolution work independently of final disposition or exception status, including in mode-none families [data/2-cbom.csv:asset_id, scope_tag, class, basis] [data/4-traceability.csv:FR-24, FR-29].

Use the sign-off populations and thresholds below [4-requirements-and-acceptance.md:Acceptance criteria you sign off on].

| Criterion | Final evidence required |
| -------------- | -------------------------------------------------------------------------------------- |
| AC-01 | Zero PROD Q-VULN-KX or Q-VULN-SIG assets without an approved, active exception; require the T-48 release census and coverage, valid class evidence, and baseline and new-asset dispositions with no unexplained omissions. |
| AC-02 | Zero TEST, TOOLING or VENDORED Q-VULN-KX or Q-VULN-SIG assets without an approved, active exception; apply the same T-48 census, search coverage and omission checks to baseline and newly introduced fixture, build, release and vendor assets. |
| AC-03 | Require zero PROD CLASSICAL-WEAK or UNKNOWN assets without an approved, active exception and reconcile baseline and newly discovered assets against T-48's release census and search coverage. |
| AC-04 | Require one T-55 pass per distinct counted counterparty key covering applicable exchanges in document 3's [External interfaces](3-target-design.md#external-interfaces), excluding the uncounted rows from the rollup. |
| AC-05 | Require all baseline and added capacity checks to fit with zero failures or unknowns; record the complete encoded size, effective limit and actual consumer result per check ID; reconcile the FAM-04 T-34 evidence by exchange and consumer: EXT-24 authentication-channel header, EXT-25 CIBA return header at the Keycloak main listener, EXT-83 Docker client JSON response, EXT-26 registry header, EXT-122 broker callback body, and EXT-124, EXT-125 and EXT-126 adapter POST bodies. |
| AC-06 | Require T-48 to show that every targeted component reaches its target in document 3's [Agility by component and area](3-target-design.md#agility-by-component-and-area), reconciling the final CBOM against the asset unit in document 2's [Inventory and risk](2-business-rules-and-security.md#inventory-and-risk). |
| AC-07 | Across all PROD selection points, require zero at agility level 1 without an approved, active recorded exception, including single-choice operations such as internal-token signing, which currently uses fixed `HS512` [services/src/main/java/org/keycloak/jose/jws/DefaultTokenManager.java:L205-L223] [server-spi-private/src/main/java/org/keycloak/models/Constants.java:L73-L74]; reconcile with T-48 [data/4-tests.csv:T-48]. |
| AC-08 | Derive eligible component and family pairs from final CBOM selection points and applicable policy permitting at least two authorized alternatives [data/2-business-rules.csv:BR-F-07]. |
| AC-09 | Require zero unlisted differences across document 4's [Functional parity matrix](4-requirements-and-acceptance.md#functional-parity-matrix), reconciling every row to T-47 and its joined results. |
| AC-10 | One passed T-32 rollback for each design element changing a wire format or stored key, with separate continuity outcomes for the applicable no-key-ID readers specified above. |

For AC-03, join every PROD UNKNOWN asset to its resolution work item, evidence and final disposition even if it is excepted or belongs to a mode-none family.
Report missing AC-03 items separately from unexplained census omissions, since an exception does not waive the work item.
For AC-05, use T-33 through T-42 and any other tests applicable to the check ID to record capacity at the actual consumer, following document 3's [Encoded-message limits](3-target-design.md#encoded-message-limits) and document 4's [Complete-message checks](4-requirements-and-acceptance.md#complete-message-checks).
For FAM-03, require the actual JGroups certificate and proof fit in LC-072, and record database column fit, complete database serialization and the file-backed store round trip separately in LC-074, LC-075 and LC-076 [data/3-limit-checks.csv:LC-072, LC-074, LC-075, LC-076] [data/4-tests.csv:T-33, T-39].
For each FAM-04 carrier listed above, record separate synthetic T-34 evidence of the deployed HTTP scheme, version and framing, complete encoded bytes, effective bounds and observed fit at each recipient and applicable HTTP-inspecting intermediary.
For bearer carriage, measure the complete authorization field and the aggregate headers where bounded, using HTTP/1.1 header lines or the HTTP/2 uncompressed header list as applicable.
Leave unverified sizes, limits and fit unknown; do not substitute a TLS result, a sender's limit or another consumer's result.
For AC-05, use T-55 to record the encoded size, effective limit and fit of both the complete private-key JWT assertion (LC-308) and the separate full URL-encoded private-key form (FAM-263 by exchange in [data/3-limit-checks.csv](data/3-limit-checks.csv)) for EXT-48 and EXT-123 at the configured upstream endpoint and each applicable HTTP-inspecting intermediary.
Record the shared-secret JWT assertion value (LC-309) and full shared-secret form (LC-310) separately for both grants under AC-05; neither result gates WI-492 [data/3-limit-checks.csv:LC-309, LC-310].
For AC-06, list the asset and active approved exception ID for every excluded selection point beside its component score and record negotiation and rotation evidence separately for each applicable hybrid point.
For AC-08, reconcile each eligible pair to a passed T-02 setting change and joined operation test on the same artifacts, with only the setting changed, or to an evidenced inapplicability decision [data/4-tests.csv:T-02].
Credit shared AC-08 evidence explicitly by pair, including RUN/FAM-33 alongside RUN/FAM-01 when both qualify, without counting pending or exception-only outcomes.
For AC-09, use document 4's [Requirements traceability matrix](4-requirements-and-acceptance.md#requirements-traceability-matrix) to join the FAM-76 cutover and rollback record, and document 3's [Encoded-message limits](3-target-design.md#encoded-message-limits) to keep upstream signature verification and grant completion separate for EXT-48 and EXT-123.
For AC-09 retained RSA-OAEP cases, record message digest and mask-generation results per XML method and direction without weakening required encryption [data/4-tests.csv:T-20, T-32, T-47, T-51, T-55].

## Risk register

| ID | Risk or open question | Accountable role | Proposed control and closure evidence |
| ---------- | ----------------------- | ----------------- | -------------------------------------------------- |
| RSK-01 | Harvest-now-decrypt-later exposure on classical hops and in legacy token or assertion ciphertext kept beyond protected hops. | Transport security owner | Apply the migration strategy's routing, data minimization and retention controls. |
| RSK-02 | Unknown interface support, including deployed counterparties, release consumers and test provisioning peers. | Accountable exchange owners | Verify the profile, product version, direction, provider and complete-message interoperability at the actual consumer. |
| RSK-03 | Drift from NIST IR 8547 transition milestones. | Security governance owner | Track the final October 2026 guidance: Tables 2 and 4 give deprecation after 2030 and disallowance after 2035 for specified uses; confirm separately which obligations apply to the deployment and review open exceptions against them [NIST IR 8547](https://csrc.nist.gov/pubs/ir/8547/final). |
| RSK-04 | Unsupported FIPS provider, runtime combination or module change. | Runtime and compliance owners | Require the vendor validation record from WI-082 and T-27 results from the isolated, pinned WI-432 candidate before promoting that same candidate [data/5-backlog.csv:WI-082, WI-432] [data/4-tests.csv:T-27]. |
| RSK-05 | No adopted protocol profile or compatible release on a proposed path. | Protocol maintainers | Keep pending paths blocked against document 3's [Replacement map and gates](3-target-design.md#replacement-map-and-gates), reopening review on profile, implementation or peer changes rather than treating an identifier or library upgrade as approval. |
| RSK-06 | Complete tokens, credentials, signatures, certificates or handshakes fail at an intermediary or peer. | Interoperability and verification owners | Capture complete messages at each enforcing consumer, confirm actual limits and run authorized compatibility and refusal cases before rollout [data/3-limit-checks.csv:consumer, fit] [data/4-tests.csv:T-33 to T-42]. |
| RSK-07 | Rotation or rollback loses verification, decryption or credential use. | Key custody and deployment owners | Reverse writes independently of reads for both authorized generations, rehearse continuity across the overlap and require paired installation and database restore when the schema changes [docs/documentation/upgrading/topics/prep_migration.adoc:L8-L19] [data/4-tests.csv:T-25, T-26, T-31, T-32]. |
| RSK-08 | Unclassified parameters or custody evidence block a safe disposition. | Accountable asset owners | Record operation, parameters, provider and selection boundary; resolve before gated use changes and require expiring exceptions for any retained exposure [data/2-cbom.csv:value_status, basis] [data/5-backlog.csv:asset_ids, depends_on]. |

For RSK-01, record each hop's negotiated protocol, cipher suite and group, any approved classical exposure, and peer or storage-owner evidence of legacy ciphertext forwarding, retention and deletion [data/4-tests.csv:T-04, T-05, T-06, T-07, T-08].
Record RSK-01 residual exposure for permitted copies and previously recorded traffic [docs/guides/server/post-quantum-cryptography.adoc:L29-L32].
For RSK-02, leave unverified support unknown and use T-55 for counted peers and T-45 and T-53 for their distinct uncounted exchanges [data/3-external-interfaces.csv:evidenced_support, risk_id] [data/4-tests.csv:T-45, T-53, T-55].
For RSK-04, keep each unqualified combination blocked with no nonapproved fallback.
OAuth key handling cannot qualify a future OAuth ML-DSA realm signer under RSK-04 because the current descriptor registers none [services/src/main/resources/META-INF/services/org.keycloak.crypto.SignatureProviderFactory:entries].
For RSK-05, keep the cluster proof behind the [PH-1 gate](#proposed-proof-slice) and review EXC-47 when the profile, provider, deployment or peer capability changes or before expiry [data/5-backlog.csv:EXC-47].
For the security event path under RSK-05, use BR-F-17 in document 2's [Future-state business rules](2-business-rules-and-security.md#future-state-business-rules) to review EXC-17 until each affected receiver has separately qualified its applicable push and poll modes under WI-056.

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
| [data/5-schedule-assumptions.csv](data/5-schedule-assumptions.csv) | Editable assumptions for comparing delivery approaches. |
| Document 2's [Current-state business rules](2-business-rules-and-security.md#current-state-business-rules), document 3's [Representative component and proposed proof slice](3-target-design.md#representative-component-and-proposed-proof-slice) and [data/4-tests.csv:T-12] | BR-C-029, DE-06 and verification evidence for the proposed cluster certificate proof. |
| Document 3's [WebAuthn enrollment policy](3-target-design.md#webauthn-enrollment-policy) and [data/4-tests.csv:T-23, T-24, T-32, T-38] | Server-owned enrollment, refusal, capacity and credential continuity for the separate PH-5 rollout. |
| Document 2's [Current-state business rules](2-business-rules-and-security.md#current-state-business-rules) and document 3's [Target-state architecture](3-target-design.md#target-state-architecture) and [Policy and transport boundaries](3-target-design.md#policy-and-transport-boundaries) | Starting boundaries for hybrid startup checks and qualification per hop. |
| [.github/workflows/ci.yml:L353-L357, L951-L997] and BR-C-041 in document 2's [Current-state business rules](2-business-rules-and-security.md#current-state-business-rules) | Baselines for extending test coverage and rehearsing a paired rollback. |

| Public standard or library | Status and delivery relevance |
| --- | --- |
| [FIPS 140-2](https://csrc.nist.gov/pubs/fips/140-2/upd2/final) | Superseded by FIPS 140-3. |
| [FIPS 203](https://csrc.nist.gov/pubs/fips/203/final), [FIPS 204](https://csrc.nist.gov/pubs/fips/204/final), [FIPS 205](https://csrc.nist.gov/pubs/fips/205/final) | Final standards; qualify each intended wire profile separately from the primitives in document 2's [Evidence appendix](2-business-rules-and-security.md#evidence-appendix). |
| [RFC 10024](https://www.rfc-editor.org/info/rfc10024) and [IANA TLS parameters](https://www.iana.org/assignments/tls-parameters/tls-parameters.xhtml) | Published Proposed Standard and registry; use document 2's [Evidence appendix](2-business-rules-and-security.md#evidence-appendix) for hybrid group scope and qualify certificate authentication separately. |
| [RFC 9964](https://www.rfc-editor.org/info/rfc9964), [IANA COSE](https://www.iana.org/assignments/cose/cose.xhtml) and [IANA JOSE](https://www.iana.org/assignments/jose/jose.xhtml) | Published Proposed Standard and registries; use document 2's [Evidence appendix](2-business-rules-and-security.md#evidence-appendix) for ML-DSA signature scope and keep JOSE ML-KEM key management behind its registration gate. |
| [W3C WebAuthn Level 2](https://www.w3.org/TR/webauthn-2/#dictdef-publickeycredentialparameters) and [`com.webauthn4j:webauthn4j-core` 0.32.0.RELEASE](https://github.com/webauthn4j/webauthn4j/releases/tag/0.32.0.RELEASE) | W3C Recommendation and resolved verifier release; use document 2's [Evidence appendix](2-business-rules-and-security.md#evidence-appendix) and [Dependency evidence](2-business-rules-and-security.md#dependency-evidence) while requiring separate browser and authenticator qualification. |
| [RFC 9881](https://www.rfc-editor.org/info/rfc9881), [RFC 9909](https://www.rfc-editor.org/info/rfc9909), [RFC 9935](https://www.rfc-editor.org/info/rfc9935) and [TLS ML-DSA](https://datatracker.ietf.org/doc/draft-ietf-tls-mldsa/) | The X.509 RFCs are published Proposed Standards; see document 2's [Evidence appendix](2-business-rules-and-security.md#evidence-appendix) for the TLS authentication profile's publication status and scope. Hold TLS certificate rollout until the profile and actual peers qualify. |
| [XML security identifiers](https://datatracker.ietf.org/doc/draft-eastlake-rfc9231bis-xmlsec-uris/); `org.apache.santuario:xmlsec` 3.0.6 [data/2-dependency-crypto.csv:DEP-391] | See document 2's [Evidence appendix](2-business-rules-and-security.md#evidence-appendix) for publication status and [Dependency evidence](2-business-rules-and-security.md#dependency-evidence) for library support. Promote only a compatible release verified with a published SAML profile and actual partners. |
| [Bouncy Castle Java FIPS](https://www.bouncycastle.org/download/bouncy-castle-java-fips/) | Use the managed and deployer-supplied version evidence in document 3's [Version and dependency gates](3-target-design.md#version-and-dependency-gates) to record exact artifact capability and validation in WI-082 separately from product qualification in WI-432. |
| [OpenID CAEP Interoperability Profile 1.0](https://openid.net/specs/openid-caep-interoperability-profile-1_0.html#section-2.6) | See document 2's [Evidence appendix](2-business-rules-and-security.md#evidence-appendix) for publication status and profile scope and its [Current-state business rules](2-business-rules-and-security.md#current-state-business-rules) for stream signing. |
| [NIST IR 8547](https://csrc.nist.gov/pubs/ir/8547/final) | Final transition guidance, October 2026; deployment applicability is addressed in RSK-03. |

For FAM-11, keep WI-056 open until the receiver adopts a CAEP profile that permits ML-DSA-65 and interoperability evidence shows, independently for each applicable push or poll mode, that the transmitter signs and the receiver verifies ML-DSA-65 Security Event Tokens [data/3-replacement-map.csv:FAM-11] [data/5-backlog.csv:WI-056].
Until then, retain receiver-compatible classical signing only under an active, scoped exception [data/5-backlog.csv:EXC-17].
