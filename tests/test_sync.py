"""Tests for CRM sync planning."""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from leadpipe.models import Lead, LeadSource, Stage  # noqa: E402
from leadpipe.sync import (  # noqa: E402
    DEFAULT_ADAPTER,
    SyncAdapter,
    lead_id,
    plan_sync,
    plan_to_json,
)


def make_lead(**kwargs) -> Lead:
    base = dict(
        name="Ada Lovelace",
        business_name="Analytical Engines",
        email="ada@analyticalengines.co.uk",
        phone="+44 20 7946 0958",
        website="https://analyticalengines.co.uk",
        city="London",
        source=LeadSource.REFERRAL,
    )
    base.update(kwargs)
    return Lead(**base)


class LeadIdTests(unittest.TestCase):
    def test_lead_id_is_deterministic(self):
        lead = make_lead()
        self.assertEqual(lead_id(lead), lead_id(make_lead()))

    def test_lead_id_differs_for_different_leads(self):
        self.assertNotEqual(
            lead_id(make_lead()), lead_id(make_lead(email="other@example.com"))
        )

    def test_lead_id_is_short_hex(self):
        identifier = lead_id(make_lead())
        self.assertEqual(len(identifier), 16)
        int(identifier, 16)


class AdapterTests(unittest.TestCase):
    def test_payload_uses_the_field_map(self):
        payload = DEFAULT_ADAPTER.to_payload(make_lead())
        self.assertEqual(payload["email"], "ada@analyticalengines.co.uk")
        self.assertEqual(payload["company"], "Analytical Engines")
        self.assertEqual(payload["firstname"], "Ada Lovelace")

    def test_empty_fields_are_omitted(self):
        payload = DEFAULT_ADAPTER.to_payload(make_lead(website=None))
        self.assertNotIn("website", payload)

    def test_stage_is_mapped(self):
        self.assertEqual(DEFAULT_ADAPTER.to_stage(Stage.QUALIFIED), "qualified")

    def test_custom_adapter_can_rename_fields(self):
        adapter = SyncAdapter(name="custom", field_map={"email": "contact_email"})
        payload = adapter.to_payload(make_lead())
        self.assertEqual(payload["contact_email"], "ada@analyticalengines.co.uk")


class PlanTests(unittest.TestCase):
    def test_new_lead_is_created(self):
        plan = plan_sync([make_lead()])
        self.assertEqual(len(plan.actions), 1)
        self.assertEqual(plan.actions[0].action, "create")

    def test_existing_lead_is_updated(self):
        identifier = lead_id(make_lead())
        plan = plan_sync([make_lead()], existing_ids={identifier: "crm-42"})
        self.assertEqual(plan.actions[0].action, "update")
        self.assertEqual(plan.actions[0].lead_id, "crm-42")

    def test_lead_without_required_field_is_skipped(self):
        plan = plan_sync([make_lead(email=None)])
        self.assertEqual(len(plan.actions), 0)
        self.assertEqual(plan.skipped_count, 1)
        self.assertIn("missing required field", plan.skipped[0].reason)

    def test_opted_out_lead_is_never_written(self):
        plan = plan_sync([make_lead(opted_out=True)])
        self.assertEqual(len(plan.actions), 0)
        self.assertIn("opted out", plan.skipped[0].reason)

    def test_score_is_written_to_the_payload(self):
        plan = plan_sync([make_lead()], scores={"ada@analyticalengines.co.uk": 87.5})
        self.assertEqual(plan.actions[0].payload["lead_score"], "87.50")

    def test_stage_is_included_in_the_payload(self):
        plan = plan_sync([make_lead(stage=Stage.QUALIFIED)])
        self.assertEqual(plan.actions[0].payload["stage"], "qualified")

    def test_summary_counts_by_action(self):
        identifier = lead_id(make_lead())
        plan = plan_sync(
            [
                make_lead(),
                make_lead(email="b@two.com", phone="222"),
                make_lead(email="a@one.com", phone="333", opted_out=True),
            ],
            existing_ids={identifier: "crm-42"},
        )
        summary = plan.summary()
        self.assertEqual(summary.get("update"), 1)
        self.assertEqual(summary.get("create"), 1)
        self.assertEqual(plan.skipped_count, 1)

    def test_writes_property_excludes_skips(self):
        plan = plan_sync([make_lead(), make_lead(email=None, phone=None)])
        self.assertEqual(len(plan.writes), 1)


class JsonTests(unittest.TestCase):
    def test_plan_json_is_valid_and_stable(self):
        plan = plan_sync([make_lead()])
        first = plan_to_json(plan)
        second = plan_to_json(plan)
        self.assertEqual(first, second)
        self.assertIn("actions", first)
        self.assertIn("skipped", first)
        self.assertIn("summary", first)


if __name__ == "__main__":
    unittest.main()
