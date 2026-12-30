# Blueprint tools

Run the commands from the repository root in a Git checkout, not a source archive.
The following checks require two pinned commits:

- `ce60841c614732531770409d53d214b48e085335` (analyzed source): `asset_rows` and `citations` resolve source evidence, and `write_set` checks the repository write boundary.
- `5aa709d02434770f3acfbf4cc863d52814884566` (protected package): `asset_rows` identifies unchanged CBOM rows for review, and `write_set` checks the frozen CSVs.

Check each object locally with `git --no-replace-objects cat-file -e '<commit>^{commit}'`, replacing `<commit>` with the full ID.
If a pin is missing from a shallow checkout, run `git fetch --unshallow origin`, substituting the remote that serves the required history if it is not `origin`.
If the pin is still missing, fetch a branch or tag that contains it from a remote that serves that history.
After a squash merge, no branch or tag may contain the protected package; fetch it by ID with `git fetch origin 5aa709d02434770f3acfbf4cc863d52814884566`.
Verify the object again before rerunning the checks.

## Rendering prerequisites

Byte-identical output requires Pango 1.57.0, HarfBuzz 12.3.2, and these exact font revisions:

- Noto Sans revision `131334`: Regular, Bold, Italic, Bold Italic.
- Liberation Sans revision `137625`: Regular, Bold, Italic, Bold Italic.
- Liberation Sans Narrow revision `70123`: Regular, used in the person-hours comparison.
- DejaVu Sans Mono revision `155320`: Book, Bold, Oblique, Bold Oblique.

The render command below reports a native rendering profile mismatch with the expected and detected versions.
All rendering tools run in a networkless bubblewrap sandbox, and Chromium keeps its own sandbox.
Use Linux x86-64 with pidfd support and PID, mount, network, IPC, UTS, and cgroup namespaces, plus user namespaces when running unprivileged.
Provide `bwrap`, `prlimit`, and, for root, `setpriv` on `/usr/bin:/bin`.
The renderer uses `/usr/bin/python3` and `/usr/bin/node`, with Node.js 18.19 or newer within 18.x, or 20 or newer.

## Install the toolchain

Setup needs Bash, CPython 3.13 with `venv`, `node` at the supported version, `npm`, `curl`, `tar`, `sha256sum`, `realpath`, `fc-match`, and `flock`.
It needs network access to install from the locks in `tools/toolchain/` and download Pandoc, the schemas, and a Chrome archive whose SHA-256 it verifies before extraction.
Choose a dedicated path outside the repository and create its parent first so the installer can create the toolchain directory itself.
The installer rejects unrelated destinations, unsafe ancestors, symlinked installation paths, and installations moved from their original paths.
Rerunning setup reuses an unchanged verified installation.

Run as an unprivileged user whenever possible and export the absolute path for validation and rendering:

```sh
export BLUEPRINT_TOOLCHAIN="$HOME/.local/share/keycloak-blueprint-toolchain"
mkdir -p "$(dirname -- "$BLUEPRINT_TOOLCHAIN")" &&
  bash docs/blueprint/tools/setup_toolchain.sh "$BLUEPRINT_TOOLCHAIN"
```

For root, choose a dedicated path under an existing parent that `nobody` can traverse, such as `/var/tmp`.
The installer sets the permissions it needs, and the renderer drops privileges inside the sandbox.

```sh
export BLUEPRINT_TOOLCHAIN=/var/tmp/keycloak-blueprint-toolchain
bash docs/blueprint/tools/setup_toolchain.sh "$BLUEPRINT_TOOLCHAIN"
```

## Validate the package

Run the full gate with `python3 docs/blueprint/tools/validate.py`.
With a valid `BLUEPRINT_TOOLCHAIN`, `validate.py` restarts under the toolchain's Python to use its PDF and schema libraries.
List the available checks with `python3 docs/blueprint/tools/validate.py --list`.
Run one check with `python3 docs/blueprint/tools/validate.py --check asset_rows` or repeat `--check` to select multiple checks.
To check another blueprint directory, pass `--root` with its path.
An unfiltered run fails if any of the 16 required check modules is missing.
A failed check returns a nonzero exit status.

## Run the unit tests

Use the system Python, not the toolchain's Python, and leave `BLUEPRINT_TOOLCHAIN` exported.
Without it, the tests that require the pinned toolchain are skipped.

```sh
PYTHONPATH=docs/blueprint/tools python3 -B -m unittest discover -s docs/blueprint/tools/tests
```

## Regenerate the schedule and rendered artifacts

After editing `docs/blueprint/data/5-schedule-assumptions.csv`, regenerate the schedule basis.

```sh
python3 docs/blueprint/tools/estimate_schedule.py
```

Computed rows have `ESTIMATED` status, assumption IDs, and low, expected, and high values.
If you remove an assumption row or set its status to `unknown` and clear its three bounds, the estimator names the unavailable input, writes `to be verified` with a reason in each dependent row, and exits with status 0.
The three Vega-Lite schedule charts read the basis.
Update the other published copies by hand before rendering:

- In `5-implementation-plan.md`, update the figures in the four schedule sections and refresh the table of largest swings from `python3 docs/blueprint/tools/estimate_schedule.py --sensitivity`.
- In `charts/5-phase-sequence.mmd`, update the milestone finishes in the ten phase nodes.
- In `5-run-summary.txt`, update the current figures, statuses, and any unresolved reasons under "Unresolved schedule values" from the corresponding basis rows.
  Update the ranked assumption IDs from the same sensitivity output used for the plan.

Render the figures and PDFs before checking the schedule against the published artifacts.
For a targeted run after rendering, use `python3 docs/blueprint/tools/validate.py --check schedule_format --check estimates`.
To render and run the full gate:

```sh
python3 docs/blueprint/tools/render.py all
python3 docs/blueprint/tools/validate.py
```

## What the checks verify

`rendering`, `links`, `trace`, and `estimates` parse PDFs in the bounded, networkless worker sandbox.

- `asset_rows` checks canonical IDs and order, scope and class, cited defaults for `ASSUMED` values, risk scores and anchors, and agility metadata.
  `REVIEW` lines flag unchanged inventory rows whose classification the recorded metadata does not substantiate; they are not passes on the underlying evidence or permission to change those rows.
  Check the source and deployment context to close those evidence gaps.
- `coverage_rows` reconciles each owner and search group's hit dispositions and named credits with the recorded assignment and canonical asset locators, checks owner totals, and validates zero-asset coverage rows.
  Record a manual attribution and completeness check against the original search evidence; the module does not rerun the searches.
- `cbom_json` validates CycloneDX 1.6 against local schemas and checks an exact CSV round trip for assets, coverage, and dependencies, including `provides` edges and CSV-backed native fields.
  It does not independently verify the source inventory or resolved dependencies.
- `class_counts` matches class-by-scope tables in all four Markdown documents, designated prose totals, and Document 5's component and proof-slice counts to the CBOM without coverage rows.
  It does not establish that the underlying classifications are correct.
- `joins` resolves references and inverse pairs, requires coverage for applicable families and future rules, and checks work dependencies for cycles, later-phase prerequisites, and agreement with the work-package matrix.
  Consistent joins do not establish that the work or exchanges are feasible.
- `backlog_coverage` requires a migration item or complete exception for quantum-vulnerable assets in any scope and weak production assets, and a resolution item for every production `UNKNOWN` asset.
  Credit requires the applicable action, accountable component, and family, not merely a mention of the asset.
  It does not show that the work is complete or the exceptions are approved.
- `acceptance_criteria` checks `AC-01` through `AC-10` by ID against their population, countable threshold, closing evidence, and sign-off responsibilities, including cited tests and the rollback roster.
  Sign-off still requires someone to assess the actual evidence and confirm that the criteria are met.
- `allocation` checks every counted path against the footprint and backlog, requires one charge at its earliest phase and highest-ranked listed item or a justified exception-only row, and reconciles counts with sizing.
  Check the source evidence to confirm all applicable file-changing work is listed.
- `citations` resolves local paths and locators against the pinned commit or the package and requires citations in designated claim blocks and table rows.
  It lists external sources without checking them; read the cited evidence to confirm it supports the claim.
- `estimates` needs no Git commit beyond `ce60841c` and reproduces the basis from the assumptions and charged work to check provenance, ordered ranges, and reasons for unavailable values.
  It checks values and `ESTIMATED` labels in Document 5, the schedule figures, and its PDF, and reconciles the run summary and sensitivity rankings.
  Check whether the assumptions represent the actual work.
- `links` checks local Markdown targets and every local PDF link annotation, compares sibling links with the exact frozen set and the Markdown, and checks the run summary's counts.
  It does not check external URLs or open links in a PDF viewer.
- `rendering` requires byte equality with fresh SVGs and PDFs, checks every chart mark against its source or data, and checks PDF page images, text, layout bounds, and links.
  The comparison figures wrap long keys and numeric labels without shortening the values or moving the zero baselines.
  Their lane budgets cover 11px Liberation Sans fallback glyphs, and the renderer checks lane boundaries, text overlap, and plot clipping at 375px with both native and fallback fonts.
  Inspect every PDF page for complete, legible tables and figures.
- `schedule_format` checks schedule layout, milestones, charged-file counts, and rollups, and reconciles published values with the basis.
  It accepts `to be verified` with a reason when a required assumption is unavailable; it does not judge whether the schedule is achievable.
- `text_rules` checks evidence-limit sentences, proposed proof-slice wording, and adjacent chart tables.
  It flags misplaced schedule figures or values, publication wording and version or evidence-term violations, and potentially copied sensitive values.
  Read the prose for factual context and assess any flagged text.
- `trace` checks that the selected qualifying production asset joins its replacement family, design element, requirement, and work item within each document's worked example, in Markdown and PDF.
  If no qualifying asset exists, the examples must say the slice is unavailable; neither result shows that migration or tests have run.
- `write_set` checks the package manifest and repository write boundary, and requires the canonical CBOM, backlog, traceability, allocation, and sizing CSVs to match the protected package byte for byte.
  It names missing, unexpected, and changed records and changed fields, including scope changes that alter the membership of the 802 production `UNKNOWN` assets.
  It does not establish that those baseline records are complete or correct.
