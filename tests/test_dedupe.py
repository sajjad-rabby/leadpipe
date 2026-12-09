"""Tests for deduplication."""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from leadpipe.dedupe import dedupe  # noqa: E402
from leadpipe.models import Lead, LeadSource, Stage  # noqa: E402


def make_lead(**kwargs) -> Lead:
    base = dict(
        name="Grace Hopper",
        business_name="Compiler Co",
        email="grace@compilerco.com",
        phone="+1 202 555 0143",
        website="https://compilerco.com",
        city="Arlington",
        source=LeadSource.GOOGLE_MAPS,
    )
    base.update(kwargs)
    return Lead(**base)


class DedupeTests(unittest.TestCase):
    def test_no_duplicates_returns_everything(self):
        leads = [
            make_lead(email="a@one.com", phone="111"),
            make_lead(email="b@two.com", phone="222"),
        ]
        result = dedupe(leads)
        self.assertEqual(len(result.unique), 2)
        self.assertEqual(result.duplicate_count, 0)

    def test_same_email_is_merged(self):
        leads = [
            make_lead(email="same@business.com", phone="111"),
            make_lead(email="SAME@business.com", phone="222"),
        ]
        result = dedupe(leads)
        self.assertEqual(len(result.unique), 1)
        self.assertEqual(result.duplicate_count, 1)
        self.assertIn("same email", result.duplicates[0][2])

    def test_same_phone_is_merged(self):
        leads = [
            make_lead(email="a@one.com", phone="+1 202 555 0143"),
            make_lead(email="b@two.com", phone="202-555-0143"),
        ]
        result = dedupe(leads)
        self.assertEqual(len(result.unique), 1)
        self.assertIn("same phone", result.duplicates[0][2])

    def test_same_phone_in_two_formats_is_merged(self):
        leads = [
            make_lead(email="a@one.com", phone="+44 20 7946 0958"),
            make_lead(email="b@two.com", phone="020 7946 0958"),
        ]
        result = dedupe(leads)
        self.assertEqual(len(result.unique), 1)
        self.assertIn("same phone", result.duplicates[0][2])

    def test_different_phones_are_not_merged(self):
        leads = [
            make_lead(email="a@one.com", phone="+44 20 7946 0958"),
            make_lead(email="b@two.com", phone="+44 161 496 0000"),
        ]
        result = dedupe(leads)
        self.assertEqual(len(result.unique), 2)

    def test_same_business_domain_is_merged(self):
        leads = [
            make_lead(email="a@business.com", phone="111"),
            make_lead(email="b@business.com", phone="222"),
        ]
        result = dedupe(leads)
        self.assertEqual(len(result.unique), 1)
        self.assertIn("business domain", result.duplicates[0][2])

    def test_free_mail_domain_is_not_a_business_match(self):
        leads = [
            make_lead(email="a@gmail.com", phone="111"),
            make_lead(email="b@gmail.com", phone="222"),
        ]
        result = dedupe(leads)
        self.assertEqual(len(result.unique), 2)

    def test_different_businesses_are_not_merged(self):
        leads = [
            make_lead(email="a@one.com", phone="111"),
            make_lead(email="b@two.com", phone="222"),
        ]
        result = dedupe(leads)
        self.assertEqual(len(result.unique), 2)

    def test_first_record_wins_and_fills_gaps_from_duplicate(self):
        leads = [
            make_lead(email="a@one.com", phone=None, has_phone=False, notes="first"),
            make_lead(email="a@one.com", phone="555", has_phone=True, notes="second"),
        ]
        result = dedupe(leads)
        merged = result.unique[0]
        self.assertEqual(merged.phone, "555")
        self.assertTrue(merged.has_phone)
        self.assertIn("first", merged.notes)
        self.assertIn("second", merged.notes)

    def test_merge_keeps_the_further_along_stage(self):
        leads = [
            make_lead(email="a@one.com", phone="111", stage=Stage.NEW),
            make_lead(email="a@one.com", phone="222", stage=Stage.QUALIFIED),
        ]
        result = dedupe(leads)
        self.assertIs(result.unique[0].stage, Stage.QUALIFIED)

    def test_merge_unions_tags(self):
        leads = [
            make_lead(email="a@one.com", phone="111", tags=["saas"]),
            make_lead(email="a@one.com", phone="222", tags=["enterprise", "saas"]),
        ]
        result = dedupe(leads)
        self.assertEqual(result.unique[0].tags, ["enterprise", "saas"])

    def test_opted_out_wins_on_merge(self):
        leads = [
            make_lead(email="a@one.com", phone="111", opted_out=False),
            make_lead(email="a@one.com", phone="222", opted_out=True),
        ]
        result = dedupe(leads)
        self.assertTrue(result.unique[0].opted_out)

    def test_empty_input(self):
        result = dedupe([])
        self.assertEqual(result.unique, [])
        self.assertEqual(result.duplicate_count, 0)

    def test_input_count_is_consistent(self):
        leads = [
            make_lead(email="a@one.com", phone="111"),
            make_lead(email="a@one.com", phone="222"),
            make_lead(email="b@two.com", phone="333"),
        ]
        result = dedupe(leads)
        self.assertEqual(result.input_count, 3)
        self.assertEqual(len(result.unique), 2)
        self.assertEqual(result.duplicate_count, 1)

    def test_groups_by_kept_record(self):
        leads = [
            make_lead(email="a@one.com", phone="111"),
            make_lead(email="a@one.com", phone="222"),
            make_lead(email="a@one.com", phone="333"),
        ]
        result = dedupe(leads)
        groups = result.groups()
        self.assertEqual(len(groups), 1)
        self.assertEqual(len(list(groups.values())[0]), 2)


if __name__ == "__main__":
    unittest.main()
