# Blueprint tools

Run the commands from the repository root in a checkout with full Git history, not a shallow clone or a source archive, because the citation check reads commit `ce60841c614732531770409d53d214b48e085335`.
On Linux x86-64, install Bash, Git, Python 3.13 with `venv`, Node.js `^18.19` or `>=20.0` with npm, and the `curl`, `tar`, `sha256sum`, `realpath`, and `fc-match` utilities.
Install Pango and HarfBuzz for WeasyPrint and Noto Sans for rendering.
Setup needs network access to download the pinned tools and schemas.
Keep Chromium's sandbox enabled and use a host that permits unprivileged user namespaces.
Keep the toolchain outside the repository and export its absolute path so both validation and rendering can find it.

Run as an unprivileged user whenever possible.
Choose a fresh directory for a new toolchain installation, and create its parent first:

```sh
export BLUEPRINT_TOOLCHAIN="$HOME/.local/share/keycloak-blueprint-toolchain"
mkdir -p "$(dirname -- "$BLUEPRINT_TOOLCHAIN")" &&
  bash docs/blueprint/tools/setup_toolchain.sh "$BLUEPRINT_TOOLCHAIN" &&
  python3 docs/blueprint/tools/validate.py
```

Root runs require `runuser` because the renderer starts Chromium as `nobody`.
Use a dedicated root-owned directory, and make sure `nobody` can traverse every ancestor of the toolchain path and execute Node.js.
Use a normally traversable location such as `/var/tmp` instead of widening private ancestors or reusing a shared writable toolchain.
The root example grants search but not listing or write access to the toolchain directory and uses `umask 022` during setup so `nobody` can reach the installed browser and its dependencies.

```sh
BLUEPRINT_TOOLCHAIN=$(mktemp -d /var/tmp/keycloak-blueprint-toolchain.XXXXXXXX) &&
  chmod 0711 "$BLUEPRINT_TOOLCHAIN" &&
  export BLUEPRINT_TOOLCHAIN &&
  (umask 022 && bash docs/blueprint/tools/setup_toolchain.sh "$BLUEPRINT_TOOLCHAIN") &&
  python3 docs/blueprint/tools/validate.py
```

`validate.py` restarts under the toolchain's Python when `BLUEPRINT_TOOLCHAIN` is set, because the PDF and schema checks need its libraries.
List the available checks with `python3 docs/blueprint/tools/validate.py --list`.
Run one check with `python3 docs/blueprint/tools/validate.py --check asset_rows` or repeat `--check` to select multiple checks.
To check another blueprint directory, pass `--root` with its path.
An unfiltered run fails if any of the 16 required check modules is missing.
A failed check or missing tool returns a nonzero exit status.

## Regenerate the schedule and rendered artifacts

After editing `docs/blueprint/data/5-schedule-assumptions.csv`, regenerate the schedule basis.

```sh
python3 docs/blueprint/tools/estimate_schedule.py
```

The three Vega-Lite schedule charts read the basis.
Update the published copies by hand before rendering:

- In `5-implementation-plan.md`, update the figures in the four schedule sections and refresh the table of largest swings from `python3 docs/blueprint/tools/estimate_schedule.py --sensitivity`.
- In `charts/5-phase-sequence.mmd`, update the milestone finishes in the ten phase nodes.
- In `5-run-summary.txt`, update the current figures, statuses, and any unresolved reasons under "Unresolved schedule values" from the corresponding basis rows.
  Update the ranked assumption IDs from the same sensitivity output used for the plan.

To find discrepancies, run `python3 docs/blueprint/tools/validate.py --check schedule_format --check estimates`.
Then render the figures and PDFs and validate the package.

```sh
python3 docs/blueprint/tools/render.py all
python3 docs/blueprint/tools/validate.py
```

## What the checks verify

- `asset_rows` verifies canonical IDs, row metadata, classifications that the recorded fields settle, risk arithmetic and agility metadata; it does not repeat the source inventory or infer deployment settings.
- `coverage_rows` checks every owner/search-group cell and its reported hit dispositions, reconciles credit totals by owner against the CBOM, and verifies zero-asset coverage rows.
  It does not rerun the searches or show that the credits belong to the right search group.
  Record an independent attribution review against search-event records or canonical asset evidence.
- `cbom_json` validates CycloneDX 1.6 using the local schemas and compares asset, coverage and dependency rows and `provides` pairs with the CSV exports; it does not establish that the underlying dependency or asset evidence is correct.
- `class_counts` compares the four Markdown class tables and their scope totals with the CBOM, excluding coverage rows; it does not validate rendered layout.
- `joins` resolves references to their owning records and compares inverse pairs across the registers; it does not decide whether a real exchange is compatible or whether a schedule estimate is achievable.
- `backlog_coverage` verifies that the required asset populations have work items or exceptions as applicable, including work items for every production asset in class `UNKNOWN`; it does not show that any work is complete or that an exception is approved.
- `acceptance_criteria` checks Document 4 for the required criterion topics, populations, countable thresholds, and closing evidence.
  It does not establish that a criterion has been met or that the stated evidence is sufficient.
- `allocation` checks joins to the counted footprint and backlog, verifies that each path with work is charged once to the highest-ranked listed item in its earliest phase, and reconciles affected-file counts with sizing.
  Review whether all candidate work items for each path are listed; consistent joins do not prove completeness.
- `citations` recognizes citation patterns and resolves local paths and locators against the pinned commit or the package; it reports external source locations without verifying them.
  Read the cited evidence to determine whether it supports the claim and its qualifiers.
- `estimates` reproduces the schedule basis from the assumptions and charged work, checks assumption IDs and ordered ranges, and validates `ESTIMATED` labels in the data, Document 5, and the schedule figures.
  It compares chart values with the basis and labeled values in the PDF with the plan.
  It reconciles current summary figures, statuses, and unresolved reasons with their basis rows, and checks the plan's largest-swings table and the summary's ranked assumption IDs against recomputed sensitivity results.
  Review whether unresolved reasons explain what prevents computation and whether the assumptions and estimates reflect real work.
- `links` resolves local Markdown targets and headings, matches portable sibling-PDF links and named destinations to the Markdown, and reports distinct links with and without section destinations.
  It does not check external URL availability or exercise links in a reader's PDF viewer.
- `rendering` checks SVG labels and compares the delivered SVGs and PDF page images, text, and links with a fresh render.
  Inspect every PDF page for layout and legibility, including complete, readable tables and figures.
- `schedule_format` checks the four schedule sections, table columns and row order, milestone sequence, and rollups, and reconciles the published schedule values with the basis and charged-file counts.
  It does not judge whether the proposed schedule is achievable.
- `text_rules` uses patterns and structural checks to flag publication-rule violations, such as out-of-scope schedule wording, version or evidence-term formatting, possible copied sensitive values, and missing chart tables.
  Pattern matches cannot establish that factual qualifiers or evidence wording are fair; review those in context.
- `trace` follows one qualifying production asset with a work item from the CBOM through its replacement, design element, requirement, and work item, and checks that its ID appears in all four PDFs.
  The trace verifies the documented example, not whether the migration or its tests have run.
- `write_set` checks the package manifest and repository write boundary, freezes the delivered allocation and sizing files and inventory classes, and preserves asset, work item, exception, and requirement counts and IDs.
  It does not establish that those baseline records are complete or correct.
