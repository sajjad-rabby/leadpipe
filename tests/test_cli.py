"""Tests for the CSV loader and the command-line interface."""

import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from leadpipe.cli import load_leads, main  # noqa: E402
from leadpipe.models import LeadSource, Stage  # noqa: E402


CSV = """name,business_name,email,phone,website,city,country,source,stage,tags,notes,employee_count,last_activity_days,opted_out
Ada Lovelace,Analytical Engines,ada@analyticalengines.co.uk,+44 20 7946 0958,https://analyticalengines.co.uk,London,UK,referral,new,saas;enterprise,First contact,12,3,no
Alan Turing,Bombe Ltd,alan@bombe.co.uk,,https://bombe.co.uk,Manchester,UK,website_form,contacted,,,8,10,no
No Contact,Ghost Inc,,,,, ,cold_outreach,new,,,,
"""


class LoaderTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="leadpipe-test-")
        self.path = os.path.join(self.dir, "leads.csv")
        with open(self.path, "w", encoding="utf-8") as handle:
            handle.write(CSV)

    def test_reads_every_row(self):
        self.assertEqual(len(load_leads(self.path)), 3)

    def test_maps_source_and_stage(self):
        leads = load_leads(self.path)
        self.assertIs(leads[0].source, LeadSource.REFERRAL)
        self.assertIs(leads[1].stage, Stage.CONTACTED)

    def test_unknown_source_falls_back_to_other(self):
        path = os.path.join(self.dir, "bad_source.csv")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write("name,source\nX,carrier_pigeon\n")
        leads = load_leads(path)
        self.assertIs(leads[0].source, LeadSource.OTHER)

    def test_splits_tags(self):
        leads = load_leads(self.path)
        self.assertEqual(leads[0].tags, ["saas", "enterprise"])

    def test_splits_tags_on_commas(self):
        path = os.path.join(self.dir, "comma_tags.csv")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write("name,tags\nX,\"saas,enterprise\"\n")
        leads = load_leads(path)
        self.assertEqual(leads[0].tags, ["saas", "enterprise"])

    def test_missing_values_become_none(self):
        leads = load_leads(self.path)
        self.assertIsNone(leads[1].phone)
        self.assertIsNone(leads[2].email)

    def test_has_website_and_has_phone_are_derived(self):
        leads = load_leads(self.path)
        self.assertTrue(leads[0].has_website)
        self.assertTrue(leads[0].has_phone)
        self.assertFalse(leads[1].has_phone)

    def test_reads_numeric_fields(self):
        leads = load_leads(self.path)
        self.assertEqual(leads[0].employee_count, 12)
        self.assertEqual(leads[0].last_activity_days, 3)

    def test_missing_file_exits(self):
        with self.assertRaises(SystemExit):
            load_leads(os.path.join(self.dir, "nope.csv"))


class CliTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="leadpipe-test-")
        self.path = os.path.join(self.dir, "leads.csv")
        with open(self.path, "w", encoding="utf-8") as handle:
            handle.write(CSV)

    def test_summary_format(self):
        self.assertEqual(main([self.path]), 0)

    def test_json_format(self):
        self.assertEqual(main([self.path, "--format", "json"]), 0)

    def test_markdown_format(self):
        self.assertEqual(main([self.path, "--format", "markdown"]), 0)

    def test_html_format(self):
        self.assertEqual(main([self.path, "--format", "html"]), 0)

    def test_plan_format(self):
        self.assertEqual(main([self.path, "--format", "plan"]), 0)

    def test_no_argument_prints_help(self):
        self.assertEqual(main([]), 1)

    def test_out_writes_both_reports(self):
        out = os.path.join(self.dir, "report")
        self.assertEqual(main([self.path, "--out", out]), 0)
        self.assertTrue(os.path.isfile(os.path.join(out, "leadpipe-report.md")))
        self.assertTrue(os.path.isfile(os.path.join(out, "leadpipe-report.html")))

    def test_audit_file_is_written(self):
        audit_path = os.path.join(self.dir, "audit.jsonl")
        self.assertEqual(main([self.path, "--audit", audit_path]), 0)
        self.assertTrue(os.path.isfile(audit_path))


if __name__ == "__main__":
    unittest.main()
