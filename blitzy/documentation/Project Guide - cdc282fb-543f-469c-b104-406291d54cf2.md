# 1. Status

At `5aa709d024`, the Keycloak blueprint gives your security and engineering teams a source-linked cryptographic inventory and a plan for adopting post-quantum cryptography without changing Keycloak. Five of eight requested outcomes are closed; inventory coverage, the numerical forecast and the validation summary have follow-ups. Before publishing the blueprint, confirm the outstanding inventory evidence, rerun the full documentation checks, and approve, merge and publish the package.

```mermaid
%%{init: {'theme': 'base', 'themeVariables': {'pie1': '#5B39F3', 'pie2': '#FFFFFF', 'pieStrokeColor': '#B23AF2', 'pieOuterStrokeColor': '#B23AF2'}}}%%
pie title Project Completion: 90.3%
    "Completed Work (339h)" : 339
    "Remaining Work (36.5h)" : 36.5
```

| Complete | Remaining | Tests passing | Blocking |
| --- | --- | --- | --- |
| 90.3% (339h) | 36.5h | 33 of 33 documentation checks | 4 |

The hours are what an engineer working with an AI coding assistant would need, with testing, review and corrections included. They cover the blueprint, not the migration it proposes.

The future migration milestones are listed in [Implementation sequencing](docs/blueprint/5-implementation-plan.md#implementation-sequencing). M-01 proves cluster certificates once the published TLS authentication profile and exact supported implementation are available; M-02 closes first-pass persistence work; M-03 closes the first project with parity, capacity and rollback evidence. M-04 through M-08 cover protocols and identity, the server platform, consoles, identity integration and the Operator, respectively. M-09 qualifies shared certificate, custody and interoperability changes; M-10 reconciles the final inventory and exceptions and closes retirement.

# 2. Work Completed

The delivered package contains 54 new files under [`docs/blueprint/`](docs/blueprint/), including four Markdown documents and their printable PDFs. The cryptographic bill of materials (CBOM) is the register of cryptographic assets and their source locations.

| Capability | Status | Hours | Proven by | Not covered |
| --- | --- | --- | --- | --- |
| Repository census, CBOM and dependency evidence | Partial | 66 | 7/7 checks. The pinned census and coverage reconcile to 3,742 assets across 117 coverage cells. CycloneDX 1.6 validates and reconstructs all asset and dependency rows from [`2-cbom.json`](docs/blueprint/data/2-cbom.json), including 441 dependency links. | Historical candidate attribution is not fully traceable. Nine versions are unresolved in the [dependency register](docs/blueprint/data/2-dependency-crypto.csv); dependency resolution was not rerun in this assessment. |
| Business rules and security findings | Complete | 35 | 3/3 checks. Current and proposed rules, source-linked findings tagged with Common Weakness Enumeration IDs, and the context figure reconcile to their register and PDF ([Document 2](docs/blueprint/2-business-rules-and-security.md)). | Deployed settings, trust policy and source claims beyond the reviewed citations were not verified. |
| Target design and interoperability | Complete | 110 | 8/8 checks. The 187 replacement families, 199 exchanges, 316 capacity checks and six design figures reconcile, including 919 exact exchange-to-family pairs ([Document 3](docs/blueprint/3-target-design.md)). | No deployed peer or complete-message capacity was exercised. Of the capacity comparisons, 88 fit, 225 are unknown and three exceed a stock bound; 195 register rows leave deployed support unknown. |
| Requirements, behavior parity and sign-off | Complete | 35 | 3/3 checks. The 62 proposed requirements link to 58 test definitions and ten acceptance criteria; the 63 parity rows distinguish preserved behavior from intended changes ([Document 4](docs/blueprint/4-requirements-and-acceptance.md)). | The proposed tests were not run on Keycloak. No deployment received acceptance sign-off. |
| Rollout plan and proposed proof slice | Complete | 50 | 5/5 checks. The 490 work items and 320 exceptions cover the required populations, including resolution work for all 802 production assets marked unknown. One path from cluster certificate asset `CB-PER-0002` through `FAM-03`, `DE-06`, `FR-33` and `WI-153` reaches all four PDFs ([Document 5](docs/blueprint/5-implementation-plan.md)). | The cluster certificate change, peer qualification, rotation, parity and rollback are proposed, not demonstrated. |
| Schedule basis, allocation and views | Partial | 37 | 4/4 checks. The schedule agrees with 204 uniquely charged paths and 191 basis rows; unresolved values show labels, not bars ([schedule basis](docs/blueprint/data/5-schedule-basis.csv)). | No benchmark-backed duration, effort or staffing has been calculated. |
| Package validation and handoff summary | Partial | 6 | 3/3 checks. Package scope, figure source conventions and sibling PDF link targets were checked against [`5-run-summary.txt`](docs/blueprint/5-run-summary.txt). All 13 regenerated SVGs matched byte for byte, and all 160 PDF pages matched in extracted text and page images. | The checks did not independently repeat the original full gate, browser link clicks, narrow-view checks or a page-by-page proofread. The summary needs the sibling link breakdown corrected. |

# 3. Work Remaining

| Task | Why it matters | Priority | Hours | Blocks release |
| --- | --- | --- | ---: | --- |
| T1. Reconcile 13 historical inventory leads with the pinned source and [`2-coverage.csv`](docs/blueprint/data/2-coverage.csv): six indeterminate leads and seven fixture-key locations. Recover the authorized source addresses or document that they cannot be matched to the final review. | The current counts reconcile, but they cannot show whether those specific earlier leads were dispositions of the same events. They are not 13 confirmed missing assets. | Medium | 6 | Yes |
| T2. Restore the temporary documentation validator and run the full check on the merge candidate; correct the link statement in [`5-run-summary.txt`](docs/blueprint/5-run-summary.txt#L192) and record the replay. | The current package can be read and rebuilt, but a fresh checkout cannot invoke the original full check directly. The published handoff needs an accurate, reproducible result. | Medium | 8 | Yes |
| T3. Have the security and engineering owners review and merge the blueprint. Sample the source citations behind material claims, approve or reject the history and classification decisions below, and sign off on publishing the roadmap without a numerical forecast. | A path and line number do not establish that the source supports the claim. Owners must decide which evidence and conventions to accept before publication. | Medium | 13.5 | Yes |
| T4. Publish the verified [`docs/blueprint/`](docs/blueprint/) folder as a unit, with the four PDFs and their source, chart and data companions. | The PDFs use relative links; distributing them apart from their companions breaks navigation and traceability. | Medium | 1 | Yes |
| T5. Supply the stock schedule template, its absent-value example and two authorized benchmark records, one per delivery approach ([required inputs](docs/blueprint/5-run-summary.txt#L11-L15)). | Each record needs comparable scope and file units, effort and one-stream elapsed time per file, demonstrated parallel streams, productive hours per person and the split by role. Without them the schedule cannot support staffing or dates. | Medium | 2 | No |
| T6. Once T5 is complete, apply the approved inputs to the 157 unresolved rows in [`5-schedule-basis.csv`](docs/blueprint/data/5-schedule-basis.csv), and regenerate and check Document 5 and its dependent charts. | The roadmap can be published with placeholders, but it cannot support a numerical delivery commitment until the formulas are populated and checked. | Medium | 6 | No |
| T7. Optionally polish the two layout issues in the transport diagram and the milestone table ([Document 3 PDF](docs/blueprint/3-target-design.pdf#page=44), [Document 5 PDF](docs/blueprint/5-implementation-plan.pdf#page=18)). | The current content is readable. The changes would separate two arrowhead bases and reduce unused page space. | Low | — | No |

A dash marks work outside the plan, which does not count toward completion. Release here means publication of the documentation. Qualifying deployments and peers, implementing the proof slice, exercising the proposed tests and meeting the production gates belong to the [migration backlog and acceptance plan](docs/blueprint/4-requirements-and-acceptance.md#acceptance-criteria-you-sign-off-on), not to the blueprint release.

# 4. Divergences

| Plan or rule said | Delivered | Why | Action |
| --- | --- | --- | --- |
| Publish five ordered, signed-off commits after the complete package passes validation. | The 54 files first appear across 24 commits; the branch has 48 signed-off commits, 29 of which touched the blueprint before the full package could pass ([Commits](docs/blueprint/5-run-summary.txt#L395-L400)). | Companion files were committed separately, and published history was kept intact. | T3: accept the published history or arrange a separate, approved five-commit release from the validated tree. |
| Run Spotless in a disposable export before the first commit. | Later disposable formatter runs are documented; a run before the first addition is not established ([formatting results](docs/blueprint/5-run-summary.txt#L52), [`AGENTS.md`](AGENTS.md#L48)). | The first additions preceded complete package assembly. No Java was changed. | T3: decide whether recorded disposable runs suffice for a documentation-only merge. |
| Give every pinned-source search hit an auditable disposition. | The final [coverage register](docs/blueprint/data/2-coverage.csv) reconciles by group, but the historical leads in T1 cannot be matched individually to the current rows. | Earlier per-hit addresses were not retained with the grouped counts. | T1: reconcile the leads or explicitly record the attribution limit. |
| Use `EXC-nn` identifiers and retain exact cross-file joins. | [The backlog](docs/blueprint/data/5-backlog.csv) keeps unique two- and three-digit suffixes. | The delivery treats `nn` as a minimum width to preserve distinct exception scopes and existing references. | T3: confirm the minimum-width interpretation. |
| Apply the stated classifier; its `UNKNOWN` case names an undetermined algorithm or size. | Four fixtures (`CB-TSA-4328` through `CB-TSA-4331` in the [CBOM](docs/blueprint/data/2-cbom.csv)) retain `UNKNOWN` class even though their RSA type and size are evidenced. | The material does not identify a consumer or show whether the key is for signing or key transport. | T3: approve the conservative interpretation or require source evidence of use before assigning a use-dependent class. |
| Report the measured validation result accurately. | [`5-run-summary.txt`](docs/blueprint/5-run-summary.txt#L192) says all 59 sibling PDF links name a destination; 47 have section destinations and 12 open the sibling document without a section. Both types resolve. | The reason the counts were combined is not recorded. | T2: correct the breakdown in the summary. |
| Keep directional connectors clear in protected-data figures. | The bases of TR01 and TR04 touch, but their tips, directions and labels remain distinct ([Document 3, page 44](docs/blueprint/3-target-design.pdf#page=44)). | Separate tips and readable labels were accepted without further spacing changes. | No action for release. T7 is optional. |
| Lay out schedule charts and their companion tables together and legibly. | The milestone table continues onto a mostly blank page with a repeated header and no missing rows ([Document 5, pages 17–18](docs/blueprint/5-implementation-plan.pdf#page=17)). | The narrower chart uses more vertical space, and the next section starts on a new page. | No action for release. T7 is optional. |

# 5. Run It

Open the four PDFs from the same [`docs/blueprint/`](docs/blueprint/) directory so that relative links work. There is no Keycloak service to start and no credentials, ports, database or runtime configuration to set.

For a checkout check, use Git with `origin/main` available, Bash, and Python 3.13.18 with `venv`. Set `W` to a private work directory for the virtual environment and scratch files. The exports give subprocesses private home, temporary and cache, data and configuration directories. Run from the repository root:

```bash
: "${W:?Set W to a private work directory}"
mkdir -p "$W"/{home,tmp,xdg-cache,xdg-data,xdg-config}
export HOME="$W/home" TMPDIR="$W/tmp" XDG_CACHE_HOME="$W/xdg-cache"
export XDG_DATA_HOME="$W/xdg-data" XDG_CONFIG_HOME="$W/xdg-config"

git diff --check origin/main...HEAD
git ls-files 'docs/blueprint/*.pdf'
python3 -m venv "$W/venv"
"$W/venv/bin/python" -m pip --no-input install pypdfium2==4.30.0
"$W/venv/bin/python" - <<'PY'
import csv
from pathlib import Path
import pypdfium2 as pdf

root = Path('docs/blueprint')
asset = 'CB-PER-0002'
with (root / 'data/2-cbom.csv').open(newline='', encoding='utf-8') as f:
    rows = [r for r in csv.DictReader(f) if r['asset_id'] == asset]
assert len(rows) == 1 and rows[0]['family_id'] == 'FAM-03'
for path, page in zip(sorted(root.glob('[2-5]-*.pdf')), (26, 51, 23, 4), strict=True):
    document = pdf.PdfDocument(path)
    try:
        assert asset in document[page - 1].get_textpage().get_text_bounded(), path
        print(f'{path.name}: trace on page {page}')
    finally:
        document.close()
PY
```

The trace check confirms the asset in the inventory and the four published PDFs; it is not the full package check. For a full rebuild (T2), use Node 22.24.0/npm 11.21.3, Mermaid CLI 11.4.2 with Puppeteer 23.11.1 and sandboxed Chromium headless shell 131.0.6778.204, Vega-Lite 5.21.0 with Vega 5.33.0, and Pandoc 3.1.11 with WeasyPrint 62.3, pydyf 0.10.0, Pango/HarfBuzz and Noto Sans. Restore the shared A4 stylesheet, PDF link mapping and private validator with jsonschema 4.23.0 and the local CycloneDX 1.6 schemas. The repository ships the rendered artifacts, not the temporary build and check scripts ([Current package checks](docs/blueprint/5-run-summary.txt#L152-L169)). Re-resolving Maven evidence is separate: it needs registry access, a disposable export of `ce60841c614732531770409d53d214b48e085335`, Temurin JDK 21.0.13.1+2 and the [Maven 3.9.16 wrapper](.mvn/wrapper/maven-wrapper.properties), with ICU 78.2 available for Kiota.
