# Blueprint tools

Run the commands from the repository root in a checkout with full Git history, not a shallow clone or a source archive, because the citation check reads commit `ce60841c614732531770409d53d214b48e085335`.
Use Bash, Git, Python 3.13 with `venv`, Node.js with npm, and network access to install the pinned tools and download the schemas.
For rendering, install the native WeasyPrint libraries (Pango and HarfBuzz) and Noto Sans, and use an environment that permits Chromium's sandbox.
Keep the toolchain outside the repository and export its absolute path so both validation and rendering can find it.

```sh
export BLUEPRINT_TOOLCHAIN="$HOME/.local/share/keycloak-blueprint-toolchain"
bash docs/blueprint/tools/setup_toolchain.sh "$BLUEPRINT_TOOLCHAIN"
python3 docs/blueprint/tools/validate.py
```

`validate.py` restarts under the toolchain's Python when `BLUEPRINT_TOOLCHAIN` is set, because the PDF and schema checks need its libraries.
List the available checks with `python3 docs/blueprint/tools/validate.py --list`.
Run one check with `python3 docs/blueprint/tools/validate.py --check asset_rows` or repeat `--check` to select multiple checks.
To check another blueprint directory, pass `--root` with its path.
A failed check or missing tool returns a nonzero exit status.

## Regenerate the schedule and rendered artifacts

After editing `docs/blueprint/data/5-schedule-assumptions.csv`, regenerate the schedule basis.

```sh
python3 docs/blueprint/tools/estimate_schedule.py
```

The three Vega-Lite schedule charts read the basis.
These files hold copies of its values, so update them by hand before rendering:

- `5-implementation-plan.md`: the figures in the four schedule sections.
  Compare the table of largest swings with the output of `estimate_schedule.py --sensitivity`; no check covers that table.
- `charts/5-phase-sequence.mmd`: the milestone finishes in the ten phase nodes.
- `5-run-summary.txt`: the figures under "Unresolved schedule values"; no check covers them.

To list the lines still to change, run `python3 docs/blueprint/tools/validate.py --check schedule_format --check estimates`.
Then render the figures and PDFs and validate the package.

```sh
python3 docs/blueprint/tools/render.py all
python3 docs/blueprint/tools/validate.py
```

## Inventory checks

- `asset_rows` verifies canonical IDs, row metadata, classifications that the recorded fields settle, risk arithmetic and agility metadata; it does not repeat the source inventory or infer deployment settings.
- `coverage_rows` reconciles each owner and search-group cell, the asset credits by owner, and the presence of zero-asset coverage rows; it does not rerun the original searches.
- `cbom_json` validates CycloneDX 1.6 using the local schemas and compares asset and dependency rows and `provides` pairs with the CSV exports; it does not establish that the underlying dependency or asset evidence is correct.
- `class_counts` compares the four Markdown class tables and their scope totals with the CBOM, excluding coverage rows; it does not validate rendered layout.
- `joins` resolves references to their owning records and compares inverse pairs across the registers; it does not decide whether a real exchange is compatible or whether a schedule estimate is achievable.
- `backlog_coverage` verifies that the required asset populations have work items or exceptions as applicable, including work items for every production asset in class `UNKNOWN`; it does not show that any work is complete or that an exception is approved.
