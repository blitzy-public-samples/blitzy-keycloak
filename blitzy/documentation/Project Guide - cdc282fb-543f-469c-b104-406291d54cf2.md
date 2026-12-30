# 1. Status

The [Keycloak blueprint](docs/blueprint/) provides a source-linked cryptographic inventory, a proposed post-quantum design and acceptance plan, and a reproducible schedule with labeled planning estimates. The delivery is 94.1% complete by engineering hours: seven of the eight original blueprint outcomes and all 21 schedule-update requirements are complete; inventory evidence still needs review. Before publishing, reconcile that evidence, approve a merge that preserves the two required Git commits, and verify and publish the package as a unit.

```mermaid
%%{init: {'theme': 'base', 'themeVariables': {'pie1': '#5B39F3', 'pie2': '#FFFFFF', 'pieStrokeColor': '#B23AF2', 'pieOuterStrokeColor': '#B23AF2'}}}%%
pie title Project Completion: 94.1%
    "Completed Work (687h)" : 687
    "Remaining Work (43h)" : 43
```

| Complete | Remaining | Tests passing | Blocking |
| --- | --- | --- | --- |
| 94.1% (687h) | 43h | 126 of 126 unit tests and 16 of 16 package checks | 5 |

The hours are what an engineer working with an AI coding assistant would need, with testing, review and corrections included.

The [milestone catalog](docs/blueprint/5-implementation-plan.md#milestone-catalog) describes future migration work, not delivered changes to Keycloak. M-01 proves cluster certificates once a supported profile and implementation are available; M-02 records first-pass persistence decisions; M-03 closes the pilot with parity, capacity and rollback evidence. M-04 covers protocols and identity, M-05 the server platform, M-06 the consoles, M-07 identity integration, and M-08 the Kubernetes Operator. M-09 qualifies shared interoperability, certificate and key-custody changes; M-10 reconciles the closing inventory and exceptions and verifies retirement.

# 2. Work Completed

The cryptographic bill of materials (CBOM) records which cryptographic assets the pinned source contains and where they appear. The [published package](docs/blueprint/) includes four linked PDFs and their editable source, chart and data files. The checks below were run on `ef0b8c7083`.

| Capability | Status | Hours | Proven by | Not covered |
| --- | --- | ---: | --- | --- |
| Source census, inventory and dependency evidence | Partial | 40 | Four passing checks (`asset_rows`, `coverage_rows`, `cbom_json`, `class_counts`) cover identity, risk arithmetic, aggregate coverage and class counts, and the exact CycloneDX 1.6 round trip. The repository census and inventory cover 3,742 assets, with 441 dependency links ([Document 2](docs/blueprint/2-business-rules-and-security.md), [CBOM](docs/blueprint/data/2-cbom.csv)). | Search-group attribution, flagged classifications and dependency evidence need the review in T1, T2 and T7. Maven resolution was not rerun. |
| Current and proposed business rules and security findings | Complete | 74 | The `citations` check resolved 9,119 local locations across the package. [Document 2](docs/blueprint/2-business-rules-and-security.md#business-rules-catalog) presents 79 rules and 16 source-linked security findings. | The check locates evidence; it does not establish that each citation supports its claim or that a rule holds in a deployment. See T2 and T3. |
| Target design and interoperability | Complete | 112 | The `joins` check verified the links among [replacement families](docs/blueprint/data/3-replacement-map.csv), [external interfaces](docs/blueprint/data/3-external-interfaces.csv) and [capacity checks](docs/blueprint/data/3-limit-checks.csv). [Document 3](docs/blueprint/3-target-design.md) shows provider, registry, policy and discovery boundaries, key and certificate handling, and protected-data flows. | No deployed peer or complete-message capacity was exercised. The plan records 225 unknown fits and three limits exceeded; those are migration gates, not blueprint defects. See T10 for figure legibility. |
| Requirements, behavior parity and sign-off | Complete | 37 | The `acceptance_criteria` check passed all ten sign-off contracts. [Document 4](docs/blueprint/4-requirements-and-acceptance.md) links 62 requirements, 63 parity rows and 58 test definitions to the proposed implementation. | The 58 proposed tests were not run on Keycloak. No deployment received acceptance sign-off. |
| Sequenced rollout and proposed proof slice | Complete | 21 | The `backlog_coverage` and `trace` checks passed. The [backlog](docs/blueprint/data/5-backlog.csv) contains 490 work items and 320 exceptions, including resolution work for all 802 production assets marked `UNKNOWN`. The worked example links `CB-PER-0002 → FAM-03 → DE-06 → FR-33 → WI-153` across PDF pages 27, 51, 23 and 5 respectively ([validation sample](docs/blueprint/5-run-summary.txt#L402-L409)). | Cluster certificate interoperability, trust refusal, rotation, capacity and rollback are proposed, not demonstrated. |
| Planning estimates and schedule figures | Complete | 143 | `allocation`, `schedule_format` and `estimates` passed. The [estimator](docs/blueprint/tools/estimate_schedule.py) reproduces 157 estimates from 31 editable assumptions and 204 paths charged once, leaving 34 other [basis rows](docs/blueprint/data/5-schedule-basis.csv) unchanged and zero unresolved values. [Document 5](docs/blueprint/5-implementation-plan.md#codebase-boundary-and-benchmark) and four figures publish ranges and expected values for both delivery approaches, all ten milestone finishes, domain effort, verification team staffing by role and schedule differences. | No benchmark or calendar commitment. Elapsed estimates exclude gate waiting; zero newly charged files does not imply zero governance work. See T6 and T9. |
| Publication handoff and PDF navigation | Complete | 13 | The `links` check passed: 59 distinct sibling destinations, 47 to sections and 12 to whole documents. The [handoff](docs/blueprint/5-run-summary.txt) records schedule limits, fallback sources, validation and the final trace. | Remote recovery of the protected commit after a squash merge was not exercised. See T3. |
| Verified toolchain setup | Complete | 26 | The [installer](docs/blueprint/tools/setup_toolchain.sh) set up the locked dependencies and verified the browser archive from a fresh full-history checkout. It supported the renderer and the complete passing gate. | The documented Linux, font and native library prerequisites still apply. Updating the pins is separate (T11). |
| Reproducible rendering and page review | Complete | 59 | The `rendering` check regenerated 13 SVGs and four PDFs byte for byte in an isolated, networkless worker. The [publication handoff](docs/blueprint/5-run-summary.txt#L179-L207) records visual inspection of 163 pages and narrow-screen checks of the schedule figures. | No automated check catches awkward table splits; see T4. See T8 for the test interruption cases. |
| Repeatable package validation | Complete | 162 | All 16 [package checks](docs/blueprint/tools/validate.py) and 126 [unit tests](docs/blueprint/tools/tests/) passed in the fresh checkout, including schedule labels, publication text and the protected write set. | The documented run is a foreground run on the pinned toolchain, not a product test or a new search of the repository ([check limits](docs/blueprint/tools/README.md#what-the-checks-verify)). |

# 3. Work Remaining

Release means publication of the blueprint. Implementing the proof slice, qualifying deployed peers and running the proposed acceptance tests belong to the [future migration](docs/blueprint/4-requirements-and-acceptance.md#acceptance-criteria-you-sign-off-on).

| Task | Why it matters | Priority | Hours | Blocks release |
| --- | --- | --- | ---: | --- |
| T1. Reconcile search attribution in [`2-coverage.csv`](docs/blueprint/data/2-coverage.csv) with the pinned source. Obtain the earlier source addresses for 13 leads (six indeterminate and seven fixture-key locations), or record which cannot be recovered and how the final attribution was checked. | The totals agree, but a separate historical attribution differs in 53 of 117 search-group cells ([handoff](docs/blueprint/5-run-summary.txt#L257-L269)). The 13 leads are not 13 confirmed missing assets. | Medium | 10 | Yes |
| T2. Review the 114 unchanged classifications listed by `asset_rows` against source and applicable context. Check the six external source locations reported by `citations`. Record dispositions without changing the frozen inventory unless separately approved. | An internally consistent inventory does not establish that each classification or cited external claim is correct ([check limits](docs/blueprint/tools/README.md#what-the-checks-verify)). | Medium | 8 | Yes |
| T3. Have security and engineering owners review material source claims, approve the schedule’s planning-only use and the decisions in Section 4, and merge while keeping both [pinned commits](docs/blueprint/tools/README.md) reachable. Keep the documented isolation when approving use of the pinned renderer. | A line locator does not prove a claim. A squash merge can drop `5aa709d024`, preventing two checks from running in a fresh checkout; a history-preserving merge avoids that dependency on remote recovery. | Medium | 21 | Yes |
| T4. Run the [full package checks](docs/blueprint/tools/README.md#validate-the-package) on the merge candidate from fresh full history, record the result, and inspect [Document 5, pages 13–20](docs/blueprint/5-implementation-plan.pdf#page=13) after rendering. | A passing byte comparison does not detect a visually awkward split after a figure or table changes height. | Medium | 3 | Yes |
| T5. Publish [`docs/blueprint/`](docs/blueprint/) as one folder, with all four PDFs and their source, chart and data companions. | Separating the files breaks relative navigation and removes the evidence needed to reproduce the package. | Medium | 1 | Yes |
| T6. If measured forecasts are needed, supply one comparable authorized benchmark for each approach and refresh the assumptions and all published copies ([refresh procedure](docs/blueprint/tools/README.md#regenerate-the-schedule-and-rendered-artifacts)). | Planning ranges are not observed productivity. A benchmark must use the same affected-file unit, record single-stream elapsed time, effort per file, parallel streams, productive hours and role split, and qualify gate waiting separately. | Low | — | No |
| T7. When deployment and release evidence becomes available, fill or confirm the nine unresolved versions in the [dependency register](docs/blueprint/data/2-dependency-crypto.csv). | The deployed database drivers, Java and container builds, release tooling, runner and browser cannot be inferred from a different resolved dependency tree. | Low | — | No |
| T8. Make the two renderer cancellation test cases in [`test_render_worker.py`](docs/blueprint/tools/tests/test_render_worker.py) independent of the shell’s interrupt signal setting before using a background test runner. | Both interrupt cases fail if the test process inherits an ignored SIGINT; the documented foreground run passes. | Low | — | No |
| T9. Before mixing measured and estimated finishes within one phase card, update [`_render_phase.py`](docs/blueprint/tools/_render_phase.py) and its [estimate check](docs/blueprint/tools/checks/estimates.py) to carry a status per approach. Update the renderer’s `TRACKS` layout when editing phase dependencies. | The current phase-card tint can treat a measured finish as estimated, and the phase check rejects a measured row. All shipped finishes are estimates. | Low | — | No |
| T10. Improve narrow-screen legibility of the five unchanged [Document 3 diagrams](docs/blueprint/charts/) and separate the TR01/TR04 arrow bases in the [transport figure](docs/blueprint/3-target-design.pdf#page=44). | The diagrams need zoom at phone width; the transport arrow tips and labels remain distinct. | Low | — | No |
| T11. Plan a [renderer lock refresh](docs/blueprint/tools/toolchain/) and rerender the package when the pins may change. Keep the networkless worker and browser sandbox. | The current lock retains Vega 5.33.0 ([published advisory](https://github.com/vega/vega/security/advisories/GHSA-7f2v-3qq3-vvjf)) and a no-longer-supported Puppeteer release. The pins are for the isolated rebuild, not for processing untrusted inputs outside it. | Low | — | No |

A dash marks work outside the plan, which does not count toward completion.

# 4. Divergences

| Plan or rule said | Delivered | Why | Action |
| --- | --- | --- | --- |
| Use five ordered, signed-off commits for the initial blueprint. | The original 54 files first appeared across 24 commits; the initial blueprint ended at `5aa709d024` with 48 signed-off commits ([commit history](docs/blueprint/5-run-summary.txt#L411-L421)). | Companion files were committed in separate groups and the published history was kept. The schedule follow-up did not have to repeat the five-commit grouping. | T3: accept the history and preserve the protected package commit in the merge. |
| Run the complete check before the first commit. | The first 29 blueprint commits preceded a complete package check. The first schedule commit, `c36893839f`, passed only 14 checks before `ac8b6179ef` passed all 16 ([commit history](docs/blueprint/5-run-summary.txt#L411-L421)). | The full package was assembled after the first additions; the first schedule commit deferred two checks and their sequence updates. | T3: accept the documented timing difference. T4: record a complete replay on the merge candidate. |
| Run Spotless in a disposable export before the first commit. | A later disposable run is recorded, not a run before `32cfb7db76` ([formatting record](docs/blueprint/5-run-summary.txt#L56), [conventions](AGENTS.md)). | The first additions preceded package assembly. Spotless only formats Java; the follow-up explicitly did not require another run for documentation. | T3: decide whether the recorded run is sufficient. |
| Give every pinned-source search hit a reviewable disposition. | [`2-coverage.csv`](docs/blueprint/data/2-coverage.csv) reconciles grouped counts, not the original hit-to-asset mapping. | The historical aggregates do not preserve that mapping. | T1: confirm attribution or explicitly record the remaining evidence limit. |
| Use `EXC-nn` exception identifiers. | [`5-backlog.csv`](docs/blueprint/data/5-backlog.csv) uses two digits as a minimum width and retains longer suffixes. | Renumbering would change stable references; the schedule directive froze the IDs. | None. Keep the frozen identifiers and use the minimum-width convention. |
| Use the pinned `vl2svg` command for Vega-Lite charts. | [`_render_vega.cjs`](docs/blueprint/tools/_render_vega.cjs) invokes the same pinned libraries in the isolated renderer. | The dedicated entry point restricts data loading to staged chart inputs rather than using the generic loader. | T3: retain the isolated entry point. |
| Provision the managed browser through Puppeteer. | [`setup_toolchain.sh`](docs/blueprint/tools/setup_toolchain.sh) installs the same Chrome headless build from the publisher and checks the archive digest before extraction. | The direct download allows a pinned integrity check while preserving the managed version and sandbox. | None. Use the committed installer. |
| Use dashed spans for conditional work and distinguish the two approaches. | The [finish](docs/blueprint/charts/5-milestone-finish.svg) and [effort](docs/blueprint/charts/5-person-hours.svg) comparisons reserve dashes for the unassisted approach and use an asterisk for a gate. The [ordinal sequence](docs/blueprint/charts/5-milestone-sequence.svg) keeps dashed conditional spans. | A gate cue separate from the approach stroke preserves the comparison in grayscale. | T3: accept the chart convention. |
| Keep directional connectors clear. | The TR01 and TR04 arrow bases touch in the [transport diagram](docs/blueprint/3-target-design.pdf#page=44); both tips and labels are distinct. | The readable labels and directions were retained without changing the layout. | No release action. T10 is optional. |

The approved schedule update replaces benchmark-only placeholders with `ESTIMATED` ranges, uses the expected value as the planning figure, and adds the planning-only disclosure before the first estimate.
It permits the editable assumptions table, committed tooling, estimated finishes in both sequence figures and rebuilt PDF styling.
[Allocation](docs/blueprint/data/5-footprint-allocation.csv) and [sizing](docs/blueprint/data/5-sizing.csv) stay unchanged because they supply counts, not estimates; only the four schedule charts depend on the basis.
The approval keeps inventory and identifiers frozen, including the `UNKNOWN` classifications of fixtures `CB-TSA-4328` through `CB-TSA-4331` in the [CBOM](docs/blueprint/data/2-cbom.csv).

# 5. Run It

There is no running Keycloak service for this delivery. Open the four PDFs from the same [`docs/blueprint/`](docs/blueprint/) directory so relative links resolve. The rebuild does not need a database, credentials, service endpoints or ports.

- Use [the documented Linux x86-64 host profile](docs/blueprint/tools/README.md#rendering-prerequisites): Git with full history, Bash, CPython 3.13 with `venv`, Node 18.19 or newer within 18.x or Node 20 or newer, and npm. The tested versions were Python 3.13.18, Node 22.24.0 and npm 11.21.3. The host also needs `curl`, `tar`, `sha256sum`, `realpath`, `fc-match`, `flock`, `bwrap`, `prlimit`, and `setpriv` when running as root, plus the documented kernel namespace and process-descriptor support.
- For byte-identical output, use Pango 1.57.0, HarfBuzz 12.3.2, Noto Sans revision `131334`, Liberation Sans `137625`, Liberation Sans Narrow `70123` and DejaVu Sans Mono `155320`, with the faces listed in the README.
- The installer needs network access for locked downloads. It sets up Pandoc 3.1.11, WeasyPrint 62.3 and pydyf 0.10.0; Mermaid CLI 11.4.2, Puppeteer 23.11.1 and Chrome headless shell 131.0.6778.204; Vega-Lite 5.21.0 and Vega 5.33.0; and the PDF readers, `jsonschema` 4.23.0 and local CycloneDX 1.6 schemas. The [tool locks](docs/blueprint/tools/toolchain/) record the full versions.

Set `W` to an absolute private directory outside the checkout. Its path must not traverse symlinks, and if running as root the toolchain parent must be traversable by `nobody`. `BLUEPRINT_TOOLCHAIN` points the renderer and checks to the verified installation. The `HOME`, `TMPDIR` and `XDG_*` settings isolate subprocess files; `PYTHONDONTWRITEBYTECODE` keeps Python caches out of the checkout. `PYTHONPATH` makes the tooling importable for the unit test invocation.

From the repository root of a fresh full-history checkout of the delivery branch, run these commands in the foreground:

```bash
: "${W:?Set W to a private work directory outside this checkout}"
mkdir -p "$W"/{home,tmp,xdg-cache,xdg-data,xdg-config}
export HOME="$W/home" TMPDIR="$W/tmp" XDG_CACHE_HOME="$W/xdg-cache"
export XDG_DATA_HOME="$W/xdg-data" XDG_CONFIG_HOME="$W/xdg-config"
export BLUEPRINT_TOOLCHAIN="$W/toolchain" PYTHONDONTWRITEBYTECODE=1

git --no-replace-objects cat-file -e 'ce60841c614732531770409d53d214b48e085335^{commit}'
git --no-replace-objects cat-file -e '5aa709d02434770f3acfbf4cc863d52814884566^{commit}'
bash docs/blueprint/tools/setup_toolchain.sh "$BLUEPRINT_TOOLCHAIN"
python3 -B docs/blueprint/tools/estimate_schedule.py --check
python3 -B docs/blueprint/tools/render.py all
python3 -B docs/blueprint/tools/validate.py
PYTHONPATH=docs/blueprint/tools python3 -B -m unittest discover -s docs/blueprint/tools/tests
git diff --exit-code -- docs/blueprint
```

Stop if a command fails. If a Git object is missing, use the [history recovery guidance](docs/blueprint/tools/README.md) before running the full checks. The in-place render leaves the published artifacts unchanged on the verified host profile. A namespace test requires root and is skipped on an unprivileged run.
