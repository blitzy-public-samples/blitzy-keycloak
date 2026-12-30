"""Regressions for the standalone publication-text check."""

import csv
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("text_rules", TOOLS / "checks/text_rules.py")
text_rules = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(text_rules)

PUBLICATION = "## Executive summary\n\n**Evidence limits.** Runtime behavior is unknown.\n"
SEQUENCING = "## Implementation sequencing\n\n"
SCHEDULE = "## Codebase boundary and benchmark\n\n"
FIGURE = "![Milestone finishes](charts/5-phase-sequence.svg)"
TABLE = "Key | Detail\n:--- | ---:\nM-01 | Proof slice"


class TextRulesTest(unittest.TestCase):
    def setUp(self):
        workspace = tempfile.TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.root = Path(workspace.name)
        for name, heading in text_rules.WORKED_EXAMPLES.items():
            self.write(name, PUBLICATION + f"\n### {heading}\n\nThe proof slice remains proposed.\n")

    def write(self, name, text):
        path = self.root / name
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_text(text, encoding="utf-8")
        return path

    def check_markdown(self, body, name=text_rules.PLAN, *, add_example=True):
        if add_example:
            heading = text_rules.WORKED_EXAMPLES[name]
            body += f"\n\n## Example section\n\n### {heading}\n\nThe proof slice remains proposed.\n"
        self.write(name, PUBLICATION + "\n" + body)
        errors = []
        text_rules._markdown(self.root, name, errors)
        return errors

    def test_only_the_authorized_duration_is_exempt(self):
        cases = (
            ("Audit logs are retained for 30 days.", False),
            ("Retain records for 3 months.", False),
            ("A statutory deadline is within 72 hours.", False),
            ("A 30-day data retention period is required.", False),
            ("A 72-hour regulatory reporting deadline applies.", False),
            ("Data retention: 30 to 60 days.", False),
            ("The report took 4 hours for data retention analysis.", True),
            ("A 4-hour data retention analysis was performed.", True),
            ("The work for data retention took 4 hours.", True),
            ("We finished the work for data retention in 4 hours.", True),
            ("Data retention: 30 to 60 days, and renew certificates after 24 hours.", True),
            ("The regulatory deadline is in 5 days and the token lasts 3 hours.", True),
            ("Data retention is documented and the token lasts 4 hours.", True),
            ("Token lifetime is 2 hours despite the regulatory deadline of 5 days.", True),
        )
        for phrase, rejected in cases:
            with self.subTest(phrase=phrase):
                errors = self.check_markdown(f"| Item | Timing |\n| --- | --- |\n| Rule | {phrase} |")
                self.assertEqual(any("time or effort" in error for error in errors), rejected, errors)

    def test_only_the_authorized_rate_is_exempt(self):
        cases = (
            (SCHEDULE, "Productivity rates use the charged-file count.", False),
            (SCHEDULE, "Rate: 4 person-hours per affected file.", False),
            (SCHEDULE, "Rate: 2 parallel streams.", False),
            (SCHEDULE, "Role share rates apply to the verification pod.", False),
            (SCHEDULE, "Productivity rates and the interest rate differ.", True),
            (SCHEDULE, "The interest rate is unrelated to hours per affected file.", True),
            (SCHEDULE, "Rate: 4 person-hours per affected file; another rate applies to invoices.", True),
            (SEQUENCING, "Productivity rates use the charged-file count.", True),
            (SEQUENCING, "There are 1600 UTF-8 bytes budgeted for the public fields.", False),
            (SEQUENCING, "There are 1600 bytes budgeted; the monetary budget is larger.", True),
        )
        for section, phrase, rejected in cases:
            with self.subTest(section=section, phrase=phrase):
                errors = self.check_markdown(section + phrase)
                self.assertEqual(any("commercial wording" in error for error in errors), rejected, errors)

    def test_vega_capture_is_not_a_price(self):
        expression = r"replace(datum.label, /^(.+) (.+)$/, '$1\n$2')"
        cases = (("calculate", expression, False), ("title", expression, True),
                 ("calculate", expression + " + '$5'", True),
                 ("calculate", expression.replace("$2", "$9"), True))
        for key, value, rejected in cases:
            with self.subTest(key=key, value=value):
                self.write("charts/5-person-hours.vl.json", json.dumps({key: value}))
                errors = text_rules.run(self.root)
                self.assertEqual(any("commercial wording" in error for error in errors), rejected, errors)

    def test_markdown_figure_forms_require_a_table(self):
        self.root = self.root / "docs" / "blueprint"
        cases = (
            ("![A [nested] caption](<./charts/new.svg> \"Title with )\"){width=90%}", ""),
            ("[![Linked chart](charts/new.svg 'Title')](5-implementation-plan.md)", ""),
            ("![A chart][plot]", '[plot]: charts/new.svg "Chart title"'),
            ("![plot][]", "[PLOT]: <./charts/new.svg>"),
            ("![plot]", "[plot]:\n  charts/new.svg"),
            ("![A chart\nwith two lines](charts/new.svg)", ""),
            (r"![A \] caption](charts/chart(1).svg)", ""),
            (FIGURE.replace("charts/", "../blueprint/charts/"), ""),
            ("![Plot][plot]", "[plot]: charts/../charts/new%2Esvg?view=full#figure"),
        )
        for figure, definition in cases:
            for table in ("", TABLE):
                with self.subTest(figure=figure, table=bool(table)):
                    errors = self.check_markdown(f"{figure}\n\n{definition}\n\n{table}")
                    self.assertEqual(any("adjacent nonempty data table" in error for error in errors),
                                     not table, errors)
        for before, prefix, separator in (
            ("1.  A figure follows.\n\n", "    ", "\n\n"),
            ("- Parent item\n  - A figure follows.\n\n", "    ", "\n\n"),
            ("> 1.  A figure follows.\n>\n", ">     ", "\n>\n"),
        ):
            for table in ("", prefix + TABLE.replace("\n", "\n" + prefix)):
                with self.subTest(container=before, table=bool(table)):
                    errors = self.check_markdown(before + prefix + FIGURE + separator + table)
                    self.assertEqual(any("adjacent nonempty data table" in error for error in errors),
                                     not table, errors)
        citation = f"[{text_rules.BASIS}:SB-052]"
        phase = FIGURE.replace("finishes", f"finishes; source {citation}")
        for figure in (phase.replace("charts/", "../blueprint/charts/"),
                       "1.  A figure follows.\n\n    " + phase, "> " + phase):
            with self.subTest(noncanonical=figure):
                errors = self.check_markdown(SEQUENCING + text_rules.DISCLAIMER + "\n\n" + figure + "\n\n" + TABLE)
                self.assertTrue(any("unapproved benchmark disclaimer" in error for error in errors), errors)
                self.assertTrue(any("schedule basis reference" in error for error in errors), errors)
                self.assertFalse(any("adjacent nonempty data table" in error for error in errors), errors)
        for prefix in ("> ", "1.  "):
            with self.subTest(container_heading=prefix):
                errors = self.check_markdown(prefix + SCHEDULE + "ESTIMATED 3 hours.\n\n" + FIGURE + "\n\n" + TABLE)
                self.assertTrue(any("time or effort figure outside the schedule" in error for error in errors), errors)

    def test_figure_and_table_examples_in_code_are_not_structural(self):
        for body in ("`" + FIGURE + "`", "```md\n" + FIGURE + "\n```", "    " + FIGURE,
                     "> ~~~\n> " + FIGURE + "\n> ~~~", "\\" + FIGURE,
                     "1.  Example\n\n        " + FIGURE, "1.  Example\n\n    ~~~\n    " + FIGURE + "\n    ~~~",
                     "1.  ~~~\n    " + FIGURE + "\n    ~~~",
                     f'[Link](5-implementation-plan.md "Title contains {FIGURE}")',
                     *(FIGURE.replace("charts/", path) for path in (
                         "https://example.org/charts/", "//example.org/charts/", "/charts/", "../charts/",
                         "charts/../../charts/", "%2Fcharts/",
                     ))):
            with self.subTest(body=body):
                self.assertEqual(self.check_markdown(body), [])
        for non_table in ("```\n" + TABLE + "\n```", "| Key | Detail |\n| --- | --- |\n| | |",
                          "Text before the table.\n\n" + TABLE, r"Key \| Detail" + "\n--- | ---\nM-01 | Proof"):
            with self.subTest(non_table=non_table):
                errors = self.check_markdown(f"{FIGURE}\n\n{non_table}")
                self.assertTrue(any("adjacent nonempty data table" in error for error in errors), errors)

    def test_table_row_limit_with_optional_outer_pipes(self):
        for template in ("{}", "| {} |", "| {}"):
            for count in (50, 51):
                with self.subTest(template=template, count=count):
                    rows = ["Key | Detail", "--- | ---", *[r"M-01 | escaped \| separator"] * count]
                    errors = self.check_markdown(FIGURE + "\n\n" + "\n".join(template.format(row) for row in rows))
                    self.assertEqual(any("exceeds 50 data rows" in error for error in errors), count == 51, errors)
                    self.assertFalse(any("adjacent nonempty data table" in error for error in errors), errors)

    def test_disclaimer_is_accepted_only_at_the_phase_embed(self):
        canonical = text_rules.DISCLAIMER
        phase = f"{FIGURE}\n\n{TABLE}"
        cases = (
            (SEQUENCING + canonical + "\n\n" + phase, False),
            (SEQUENCING + canonical + "\n" + phase, False),
            (SCHEDULE + "ESTIMATED 3 hours", False),  # estimates.py owns presence and order.
            (SCHEDULE + canonical, True),
            (SEQUENCING + canonical + "\n\n\n" + phase, True),
            (SEQUENCING + canonical + "\n\nAn intervening paragraph.\n\n" + phase, True),
            (SEQUENCING + "These are not benchmarked figures.\n\n" + phase, True),
            (SCHEDULE + "These schedule estimates have never been benchmarked.", True),
            (SCHEDULE + "These figures are unbenchmarked planning estimates.", True),
            (SCHEDULE + "The estimates haven't been benchmarked.", True),
            (SCHEDULE + "Benchmarking has not yet been performed.", True),
            (SCHEDULE + "No benchmarking was performed.", True),
            (SCHEDULE + "These estimates were not independently benchmarked.", True),
            (SCHEDULE + "Benchmark selection follows the proposed test plan.", False),
            (SCHEDULE + "Assumptions only; not a delivery commitment.", True),
        )
        for body, rejected in cases:
            with self.subTest(body=body):
                errors = self.check_markdown(body)
                self.assertEqual(any("unapproved benchmark disclaimer" in error for error in errors), rejected, errors)

    def test_unresolved_reason_only_exempts_its_own_text(self):
        cases = (
            (SCHEDULE, "The finish remains to be verified (missing inputs include the peer list).", False),
            (SCHEDULE, "Finish: to be verified because the peer list (including standbys) has missing inputs.", False),
            (SCHEDULE, "Finish: to be verified (the peer list (including standbys) has missing inputs).", False),
            (SCHEDULE, "Finish: to be verified: missing inputs include the peer list.", False),
            (SCHEDULE, "The finish remains to be verified (the peer list is not final). "
                       "Missing inputs are tracked internally.", True),
            (SCHEDULE, "Finish: to be verified (the peer list (including standbys) is not final) "
                       "and missing inputs are tracked internally.", True),
            (SCHEDULE, "Finish: to be verified because the peer list is not final. Missing inputs are tracked.", True),
            (SCHEDULE, "Finish: to be verified: the peer list is not final; missing inputs are tracked.", True),
            (SCHEDULE, "Finish: to be verified: (the peer list is not final) and missing inputs are tracked.", True),
            (SCHEDULE, "Finish: to be verified (the peer list is not final. Missing inputs are tracked).", True),
            (SCHEDULE, "Finish: to be verified (missing inputs include the peer list.", True),
            (SCHEDULE, "Finish: to be verified (missing inputs are listed in the run summary).", True),
            (SEQUENCING, "Finish: to be verified because missing inputs include the peer list.", True),
        )
        for section, phrase, rejected in cases:
            with self.subTest(section=section, phrase=phrase):
                errors = self.check_markdown(section + phrase)
                self.assertEqual(any("internal run" in error for error in errors), rejected, errors)

    def test_basis_permissions_are_independent_of_schedule_values(self):
        citation = f"[{text_rules.BASIS}:SB-052]"
        punctuated = f"See {text_rules.BASIS}."
        phase = f"![Milestone finishes; source {citation}]({text_rules.PHASE_SVG})\n\n{TABLE}"
        twice = phase.replace(citation, f"{citation} and [{text_rules.BASIS}:SB-053]")
        for body, rejected in ((SEQUENCING + phase, False), (SCHEDULE + citation, False),
                               (SEQUENCING + twice, True),
                               (SEQUENCING + phase.replace(citation, punctuated), False),
                               (SEQUENCING + punctuated, True),
                               (SEQUENCING + citation, True), (SEQUENCING + TABLE + " " + citation, True),
                               (SEQUENCING + phase.replace("5-phase-sequence.svg", "5-person-hours.svg"), True),
                               (SEQUENCING + "Unrelated prose " + phase, True),
                               (SEQUENCING + "> " + SCHEDULE + citation, True)):
            with self.subTest(body=body):
                errors = self.check_markdown(body)
                self.assertEqual(any("schedule basis reference" in error for error in errors), rejected, errors)
        self.assertEqual(self.check_markdown(""), [])
        for name, content, rejected in (
            (text_rules.BASIS, f"evidence_term,comment\nESTIMATED,{citation}", False),
            (text_rules.ASSUMPTIONS, f"status,comment\nESTIMATED,3 hours; {citation}", True),
            (text_rules.ASSUMPTIONS, f"status,comment\nESTIMATED,{punctuated}", True),
            ("data/other.csv", f"comment\n{citation}", True),
            ("data/other.csv", "source\n5-schedule-basis%2Ecsv%2E", True),
            ("data/other.csv", f"source\nSee {text_rules.BASIS}.bak.", False),
            ("charts/5-phase-sequence.mmd", f"accDescr: {citation}", True),
            (text_rules.PHASE_SVG, f"<svg><desc>{citation}</desc></svg>", True),
            ("charts/5-person-hours.svg", f"<svg><desc>{citation}</desc></svg>", False),
            ("charts/5-milestone-finish.vl.json", json.dumps({"source": citation}), False),
        ):
            with self.subTest(name=name):
                path = self.write(name, content)
                try:
                    errors = text_rules.run(self.root)
                    self.assertEqual(any("schedule basis reference" in error for error in errors), rejected, errors)
                    self.assertFalse(any("time or effort" in error for error in errors), errors)
                finally:
                    path.unlink()

    def test_decoded_fields_and_credential_context(self):
        value = "synthetic-" + "marker-only"
        csv_path = self.write("data/sample.csv", "")
        with csv_path.open("w", encoding="utf-8", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(["name", "value"])
            writer.writerow(["client-secret", value])
            writer.writerow(["label", 'A quoted "name", followed by an em dash\u2014'])
        self.write("data/sample.json", json.dumps({
            "nested": [{"d": value, "kty": "RSA"}, {"clientSecret": value},
                       {"value": value, "name": "refresh_token"},
                       {"title\u2013": ["roadmap attachment", "Version v1.2"]}],
        }).replace("roadmap", r"road\u006dap"))
        self.write("charts/example.svg", (
            '<svg xmlns="http://www.w3.org/2000/svg"><metadata><label>'
            'Internal <i>draft</i></label></metadata><text>price<tspan>d</tspan></text>'
            '<desc aria-description="roadmap &#97;ttachment" data-label="A&#x2014;B"/>'
            f'<g><title>password=&quot;{value}&quot;</title></g></svg>'
        ))
        errors = text_rules.run(self.root)
        for name, expected in (
            ("data/sample.csv", {"credential material", "en or em dash"}),
            ("data/sample.json", {"credential material", "en or em dash", "internal run", "leading v"}),
            ("charts/example.svg", {"credential material", "en or em dash", "internal run", "commercial wording"}),
        ):
            with self.subTest(name=name):
                diagnostics = [error for error in errors if error.startswith(name + ":")]
                self.assertTrue(all(any(part in error for error in diagnostics) for part in expected), diagnostics)
        self.assertEqual(sum("credential material" in error for error in errors), 5, errors)
        self.assertTrue(all(value not in error for error in errors))

        descriptions = {"status": "not copied", "location": "config/example.json"}
        name = "charts/credentials.vl.json"
        for case, fields, rejected in (
            ("descriptions", {"password": descriptions}, False),
            ("redaction", {"password": "[REDACTED]"}, False),
            ("redacted payload", {"password": {**descriptions, "value": "[REDACTED]"}}, False),
            ("nested literal", {"password": {**descriptions, "value": value}}, True),
            ("nested array", {"password": {"status": [{"value": value}]}}, True),
            ("assignment in descriptive text", {"password": {"location": f'password="{value}"'}}, True),
            ("described credential plus a separate assignment", {"password": descriptions, "apiKey": value}, True),
            ("named redaction", {"name": "accessToken", "value": "[REDACTED]"}, False),
            ("named literal despite redaction", {"name": "token", "value": "[REDACTED]", "content": value}, True),
            ("metadata in an explicit value slot", {"name": "password", "value": descriptions}, True),
            ("numeric assignment", {"name": "password", "value": 0}, True),
        ):
            with self.subTest(case=case):
                self.write(name, json.dumps({"usermeta": fields}))
                errors = [error for error in text_rules.run(self.root) if error.startswith(name + ":")]
                self.assertEqual(any("credential material" in error for error in errors), rejected, errors)
                self.assertTrue(all(value not in error for error in errors))

        for case, header, row, rejected in (
            ("direct redaction", "password", "[REDACTED]", False),
            ("direct literal", "password", value, True),
            ("named redaction", "name,value", "password,[REDACTED]", False),
        ):
            with self.subTest(case=case):
                name = "data/sample.csv"
                self.write(name, f"{header}\n{row}\n")
                errors = [error for error in text_rules.run(self.root) if error.startswith(name + ":")]
                self.assertEqual(any("credential material" in error for error in errors), rejected, errors)
                self.assertTrue(all(value not in error for error in errors))

    def test_sensitive_data_in_inline_objects_and_svg_metadata(self):
        marker = "synthetic-" + "marker-only"
        for case, fields, rejected in (
            ("private JWK", {"d": marker}, True),
            ("public JWK", {"n": marker}, False),
            ("redacted JWK", {"d": "[REDACTED]"}, False),
            ("redacted and literal JWK fields", {"d": "[REDACTED]", "p": marker}, True),
        ):
            with self.subTest(case=case):
                inline = json.dumps({"kty": "RSA", **fields})
                errors = self.check_markdown(f"Example: `{inline}`.")
                self.assertEqual(any("credential material" in error for error in errors), rejected, errors)
                self.assertTrue(all(marker not in error for error in errors))
        for case, assignment, rejected in (
            ("bare redaction", "password=[REDACTED]", False),
            ("quoted redaction", 'password="[REDACTED]"', False),
            ("code span redaction", "password=`[REDACTED]`", False),
            ("bare suffixed redaction", f"password=[REDACTED]{marker}", True),
            ("quoted suffixed redaction", f'password="[REDACTED]{marker}"', True),
            ("literal beside redaction", f'password=[REDACTED]; client-secret="{marker}"', True),
            ("quoted literal with a backtick", f'password="x`{marker}"', True),
            ("bare literal with a backtick", f"password=x`{marker}", True),
        ):
            with self.subTest(case=case):
                span = f"`` {assignment} ``" if "`" in assignment else f"`{assignment}`"
                errors = self.check_markdown(f"Example: {span}.")
                self.assertEqual(any("credential material" in error for error in errors), rejected, errors)
                self.assertTrue(all(marker not in error for error in errors))
        name = "charts/metadata.svg"
        for case, node, rejected in (
            ("named literal", f'<meta name="password" content="{marker}"/>', True),
            ("named redaction", '<meta name="password" content="[REDACTED]"/>', False),
            ("inline redaction", '<desc>password=&quot;[REDACTED]&quot;</desc>', False),
        ):
            with self.subTest(case=case):
                self.write(name, f"<!-- Comment --><svg>{node}</svg>")
                errors = [error for error in text_rules.run(self.root) if error.startswith(name + ":")]
                self.assertTrue(any("XML comment" in error for error in errors), errors)
                self.assertEqual(any("credential material" in error for error in errors), rejected, errors)
                self.assertTrue(all(marker not in error for error in errors))

    def test_phase_finish_does_not_authorize_other_durations(self):
        label = "ESTIMATED finish of M-01, elapsed hours: without Blitzy 72 (21 to 114); with Blitzy 27 (15 to 96)"
        for name, template in (("charts/5-phase-sequence.mmd", 'P1["{}"]'),
                               (text_rules.PHASE_SVG, '<svg><text>{}</text></svg>')):
            for extra in ("", "; token lifetime 2 hours"):
                with self.subTest(name=name, extra=extra):
                    path = self.write(name, template.format(label + extra))
                    errors = text_rules.run(self.root)
                    self.assertEqual(any("time or effort" in error for error in errors), bool(extra), errors)
                    path.unlink()

    def test_all_four_worked_examples_require_proposed_status_in_the_body(self):
        for name, heading in text_rules.WORKED_EXAMPLES.items():
            for body, rejected in (
                ("The proof slice remains **proposed**.", False),
                ("The proposed\nproof slice uses a qualified peer.", False),
                ("Proposed closing evidence uses a qualified peer.", True),
                ("#### Proposed proof slice\n\nEvidence is pending.", True),
                ("1.  #### Proposed proof slice\n\nEvidence is pending.", True),
                ("> #### Proposed proof slice\n\nEvidence is pending.", True),
                ("`The proof slice remains proposed.`", True),
                ("The proof slice is not proposed.", True),
                ("There is no proposed proof slice.", True),
                ("There is not a proposed proof slice.", True),
                ("There is no evidence of a proposed proof slice.", True),
                ("No proof slice is proposed.", True),
                ("### Another section\n\nThe proof slice remains proposed.", True),
            ):
                with self.subTest(name=name, body=body):
                    errors = self.check_markdown(f"### {heading}\n\n{body}", name, add_example=False)
                    self.assertEqual(any("worked example body" in error for error in errors), rejected, errors)

    def test_only_affirmative_proof_slice_execution_claims_are_flagged(self):
        heading = text_rules.WORKED_EXAMPLES[text_rules.PLAN]
        for claim, rejected in (
            ("The proof slice was demonstrated successfully.", True),
            ("The team executed the proposed proof slice.", True),
            ("The team demonstrated that the proposed proof slice worked.", True),
            ("We have not demonstrated that the proof slice works.", False),
            ("Proof slice demonstration succeeded.", True),
            ("The demonstration of the proof slice succeeded.", True),
            ("The execution of the proposed slice has been successful.", True),
            ("The demonstration of the proof slice will succeed after qualification.", False),
            ("The demonstration of the proof slice was not successful.", False),
            ("No demonstration of the proof slice succeeded.", False),
            ("There is no evidence that the demonstration of the proof slice succeeded.", False),
            ("If the demonstration of the proof slice succeeded, record the results.", False),
            ("Proof slice status: demonstrated.", True),
            ("The slice had already been run.", True),
            ("The slice has been\ndemonstrated.", True),
            ("The slice was not only proposed, but the proof slice passed.", True),
            ("The proof slice is proposed, but it has already been demonstrated.", True),
            ("The proof slice has not been demonstrated.", False),
            ("We have never demonstrated the proof slice.", False),
            ("We have not yet successfully demonstrated the proof slice.", False),
            ("The proof slice will be demonstrated after qualification.", False),
            ("Once the proof slice is demonstrated, record the results.", False),
            ("G1 requires demonstrated support in the exact runtime and provider combination.", False),
        ):
            with self.subTest(claim=claim):
                body = f"### {heading}\n\nThe proof slice is proposed.\n{claim}"
                errors = self.check_markdown(body, add_example=False)
                self.assertEqual(any("editorial review required" in error for error in errors), rejected, errors)
        for claim, rejected in (
            ("We demonstrated the proof slice.", True),
            ("The demonstration of the proof slice succeeded.", True),
            ("A demonstration of the slice is welcome once the gate is met.", False),
        ):
            with self.subTest(outside_worked_example=claim):
                errors = self.check_markdown("## Other section\n\n" + claim)
                self.assertEqual(any("editorial review required" in error for error in errors), rejected, errors)


if __name__ == "__main__":
    unittest.main()
