"""Tests for follow-up sequencing."""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from leadpipe.followup import (  # noqa: E402
    DEFAULT_RULES,
    FollowUpRule,
    build_sequence,
    sequence_summary,
)
from leadpipe.models import Lead, LeadSource  # noqa: E402


def make_lead(**kwargs) -> Lead:
    base = dict(
        name="Ada Lovelace",
        business_name="Analytical Engines",
        email="ada@analyticalengines.co.uk",
        phone="+44 20 7946 0958",
        source=LeadSource.REFERRAL,
    )
    base.update(kwargs)
    return Lead(**base)


class SequenceTests(unittest.TestCase):
    def test_lead_with_email_and_phone_gets_all_touches(self):
        sequence = build_sequence(make_lead())
        self.assertEqual(sequence.length, len(DEFAULT_RULES))
        self.assertEqual(sequence.last_day, 14)

    def test_email_only_lead_skips_the_call(self):
        sequence = build_sequence(make_lead(phone=None))
        self.assertNotIn("phone", sequence.channels)
        self.assertEqual(sequence.length, 3)

    def test_phone_only_lead_skips_emails(self):
        sequence = build_sequence(make_lead(email=None))
        self.assertNotIn("email", sequence.channels)
        self.assertEqual(sequence.length, 1)

    def test_opted_out_lead_gets_nothing(self):
        sequence = build_sequence(make_lead(opted_out=True))
        self.assertEqual(sequence.length, 0)
        self.assertEqual(len(sequence.skipped), len(DEFAULT_RULES))

    def test_skipped_touches_carry_a_reason(self):
        sequence = build_sequence(make_lead(phone=None))
        reasons = [reason for _, reason in sequence.skipped]
        self.assertTrue(any("no phone" in reason for reason in reasons))

    def test_opted_out_reason_is_explicit(self):
        sequence = build_sequence(make_lead(opted_out=True))
        for _, reason in sequence.skipped:
            self.assertIn("opted out", reason)

    def test_linkedin_rule_only_fires_for_linkedin_leads(self):
        rules = [
            FollowUpRule(
                day=1,
                channel="linkedin",
                template="linkedin_note",
                requires=("email",),
            )
        ]
        linkedin_lead = make_lead(source=LeadSource.LINKEDIN)
        other_lead = make_lead(source=LeadSource.REFERRAL)
        self.assertEqual(build_sequence(linkedin_lead, rules).length, 1)
        self.assertEqual(build_sequence(other_lead, rules).length, 0)

    def test_custom_rules_are_respected(self):
        rules = [FollowUpRule(day=2, channel="email", template="only_one")]
        sequence = build_sequence(make_lead(), rules)
        self.assertEqual(sequence.length, 1)
        self.assertEqual(sequence.touches[0].day, 2)
        self.assertEqual(sequence.touches[0].template, "only_one")

    def test_lead_key_defaults_to_email(self):
        sequence = build_sequence(make_lead())
        self.assertEqual(sequence.lead_key, "ada@analyticalengines.co.uk")

    def test_explicit_lead_key_wins(self):
        sequence = build_sequence(make_lead(), lead_key="custom")
        self.assertEqual(sequence.lead_key, "custom")

    def test_missing_requirements_are_reported(self):
        rule = FollowUpRule(
            day=1, channel="email", template="x", requires=("business_name",)
        )
        lead = make_lead(business_name="")
        self.assertEqual(rule.missing_requirements(lead), ["business_name"])


class SummaryTests(unittest.TestCase):
    def test_summary_counts_touches_and_skips(self):
        leads = [
            make_lead(email="a@one.com", phone="111"),
            make_lead(email="b@two.com", phone=None),
            make_lead(email="c@three.com", phone="333", opted_out=True),
        ]
        summary = sequence_summary(leads)
        self.assertEqual(summary["leads"], 3)
        self.assertEqual(summary["with_email"], 3)
        self.assertEqual(summary["with_phone"], 2)
        self.assertEqual(summary["opted_out"], 1)
        self.assertEqual(summary["touches"], 4 + 3 + 0)
        self.assertEqual(summary["skipped"], 0 + 1 + 4)


if __name__ == "__main__":
    unittest.main()
