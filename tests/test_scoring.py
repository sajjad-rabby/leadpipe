"""Tests for lead scoring."""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from leadpipe.models import Lead, LeadSource, Stage  # noqa: E402
from leadpipe.scoring import (  # noqa: E402
    CONTACTED_THRESHOLD,
    DEFAULT_WEIGHTS,
    QUALIFIED_THRESHOLD,
    ScoreWeights,
    explain,
    score_lead,
    score_many,
    stage_for_score,
)


def make_lead(**kwargs) -> Lead:
    base = dict(
        name="Ada Lovelace",
        business_name="Analytical Engines Ltd",
        email="ada@analyticalengines.co.uk",
        phone="+44 20 7946 0958",
        website="https://analyticalengines.co.uk",
        city="London",
        country="UK",
        source=LeadSource.REFERRAL,
        stage=Stage.NEW,
        has_website=True,
        has_phone=True,
        last_activity_days=3,
    )
    base.update(kwargs)
    return Lead(**base)


class ScoreTests(unittest.TestCase):
    def test_complete_referral_scores_high(self):
        breakdown = score_lead(make_lead())
        self.assertGreater(breakdown.total, 80.0)
        self.assertFalse(breakdown.is_disqualified)

    def test_score_is_bounded_by_one_hundred(self):
        breakdown = score_lead(make_lead())
        self.assertLessEqual(breakdown.total, 100.0)

    def test_bare_lead_scores_lower(self):
        bare = Lead(name="Nobody", source=LeadSource.COLD_OUTREACH)
        breakdown = score_lead(bare)
        self.assertLess(breakdown.total, 20.0)

    def test_every_component_is_kept(self):
        breakdown = score_lead(make_lead())
        self.assertEqual(
            set(breakdown.components),
            {
                "completeness",
                "contactability",
                "source_quality",
                "business_fit",
                "engagement",
            },
        )

    def test_component_contributions_sum_to_raw_total(self):
        weights = DEFAULT_WEIGHTS
        breakdown = score_lead(make_lead())
        raw = sum(
            value * weight for value, weight in breakdown.components.values()
        )
        expected = (raw / weights.maximum) * 100.0
        self.assertAlmostEqual(breakdown.total, expected, places=1)

    def test_referral_beats_cold_outreach(self):
        referral = score_lead(make_lead(source=LeadSource.REFERRAL)).total
        cold = score_lead(make_lead(source=LeadSource.COLD_OUTREACH)).total
        self.assertGreater(referral, cold)

    def test_business_email_beats_free_email(self):
        business = score_lead(make_lead(email="hi@analyticalengines.co.uk")).total
        free = score_lead(make_lead(email="hi@gmail.com")).total
        self.assertGreater(business, free)

    def test_recent_activity_beats_stale(self):
        recent = score_lead(make_lead(last_activity_days=1)).total
        stale = score_lead(make_lead(last_activity_days=200)).total
        self.assertGreater(recent, stale)

    def test_missing_phone_is_not_a_disqualifier(self):
        breakdown = score_lead(make_lead(phone=None, has_phone=False))
        self.assertFalse(breakdown.is_disqualified)


class DisqualifierTests(unittest.TestCase):
    def test_opted_out_is_disqualified(self):
        breakdown = score_lead(make_lead(opted_out=True))
        self.assertTrue(breakdown.is_disqualified)
        self.assertEqual(breakdown.total, 0.0)
        self.assertIn("opted out", breakdown.disqualifiers)

    def test_no_contact_details_is_disqualified(self):
        breakdown = score_lead(make_lead(email=None, phone=None, has_phone=False))
        self.assertTrue(breakdown.is_disqualified)

    def test_already_disqualified_stage_is_disqualified(self):
        breakdown = score_lead(make_lead(stage=Stage.DISQUALIFIED))
        self.assertTrue(breakdown.is_disqualified)

    def test_disqualified_lead_has_no_components(self):
        breakdown = score_lead(make_lead(opted_out=True))
        self.assertEqual(breakdown.components, {})


class WeightTests(unittest.TestCase):
    def test_weights_are_configurable(self):
        weights = ScoreWeights(
            completeness=50.0,
            contactability=50.0,
            source_quality=0.0,
            business_fit=0.0,
            engagement=0.0,
        )
        breakdown = score_lead(make_lead(source=LeadSource.COLD_OUTREACH), weights)
        self.assertEqual(breakdown.total, 100.0)

    def test_maximum_is_the_sum_of_weights(self):
        weights = ScoreWeights(
            completeness=1.0,
            contactability=2.0,
            source_quality=3.0,
            business_fit=4.0,
            engagement=5.0,
        )
        self.assertEqual(weights.maximum, 15.0)

    def test_default_maximum_is_one_hundred(self):
        self.assertEqual(DEFAULT_WEIGHTS.maximum, 100.0)

    def test_score_many_keys_by_email(self):
        leads = [make_lead(), make_lead(email="other@example.com")]
        results = score_many(leads)
        self.assertIn("ada@analyticalengines.co.uk", results)
        self.assertIn("other@example.com", results)


class ExplainTests(unittest.TestCase):
    def test_explain_mentions_score_and_components(self):
        text = explain(score_lead(make_lead()))
        self.assertIn("Score", text)
        self.assertIn("completeness", text)

    def test_explain_disqualified_leads_with_reason(self):
        text = explain(score_lead(make_lead(opted_out=True)))
        self.assertTrue(text.startswith("Disqualified"))
        self.assertIn("opted out", text)


class StageThresholdTests(unittest.TestCase):
    def test_high_score_is_qualified(self):
        self.assertIs(stage_for_score(90.0), Stage.QUALIFIED)

    def test_mid_score_is_contacted(self):
        self.assertIs(stage_for_score(60.0), Stage.CONTACTED)

    def test_low_score_is_new(self):
        self.assertIs(stage_for_score(10.0), Stage.NEW)

    def test_thresholds_are_configurable(self):
        self.assertIs(stage_for_score(50.0, qualified_threshold=40.0), Stage.QUALIFIED)

    def test_default_thresholds_are_ordered(self):
        self.assertGreater(QUALIFIED_THRESHOLD, CONTACTED_THRESHOLD)


class CalibrationTests(unittest.TestCase):
    """The scores have to separate evidence, not just count fields."""

    def test_half_filled_form_does_not_clear_the_bar(self):
        """A free-mail address with nothing else is weak evidence."""
        lead = Lead(
            name="Someone",
            business_name="A Company",
            email="someone@gmail.com",
            city="Leeds",
            source=LeadSource.WEBSITE_FORM,
        )
        breakdown = score_lead(lead)
        self.assertLess(breakdown.total, QUALIFIED_THRESHOLD)

    def test_email_only_business_record_is_below_the_bar(self):
        """Reachable, but with no phone and no website it is not qualified."""
        lead = Lead(
            name="Someone",
            business_name="A Company",
            email="someone@a-company.co.uk",
            city="Leeds",
            source=LeadSource.WEBSITE_FORM,
        )
        breakdown = score_lead(lead)
        self.assertLess(breakdown.total, QUALIFIED_THRESHOLD)

    def test_complete_recent_record_clears_the_bar(self):
        breakdown = score_lead(make_lead())
        self.assertGreaterEqual(breakdown.total, QUALIFIED_THRESHOLD)

    def test_business_website_outranks_a_bare_business_name(self):
        with_site = score_lead(make_lead()).total
        without_site = score_lead(make_lead(has_website=False, website=None)).total
        self.assertGreater(with_site, without_site)

    def test_unknown_activity_scores_below_recent_activity(self):
        unknown = score_lead(make_lead(last_activity_days=None)).total
        recent = score_lead(make_lead(last_activity_days=1)).total
        self.assertLess(unknown, recent)


if __name__ == "__main__":
    unittest.main()
