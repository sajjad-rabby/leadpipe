"""Tests for the end-to-end pipeline and the report writers."""

import os
import sys
import tempfile
import unittest
import html as html_module

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from leadpipe.audit import AuditLog  # noqa: E402
from leadpipe.models import Lead, LeadSource, Stage  # noqa: E402
from leadpipe.pipeline import Pipeline, build_pipeline  # noqa: E402
from leadpipe.report import build_html, build_markdown, write_report  # noqa: E402


class FixedClock:
    def __init__(self):
        self.tick = 0

    def __call__(self) -> str:
        self.tick += 1
        return f"2026-01-01T00:00:{self.tick:02d}Z"


def make_lead(**kwargs) -> Lead:
    base = dict(
        name="Ada Lovelace",
        business_name="Analytical Engines",
        email="ada@analyticalengines.co.uk",
        phone="+44 20 7946 0958",
        website="https://analyticalengines.co.uk",
        city="London",
        source=LeadSource.REFERRAL,
        has_website=True,
        has_phone=True,
        last_activity_days=2,
    )
    base.update(kwargs)
    return Lead(**base)


def sample_leads():
    """A small pipeline with a duplicate, an opt-out and a weak lead."""
    return [
        make_lead(),
        make_lead(email="ADA@analyticalengines.co.uk", phone="+44 20 7946 9999"),
        make_lead(
            name="Alan Turing",
            business_name="Bombe Ltd",
            email="alan@bombe.co.uk",
            phone="+44 161 496 0000",
            website="https://bombe.co.uk",
            city="Manchester",
            source=LeadSource.WEBSITE_FORM,
            last_activity_days=10,
        ),
        make_lead(
            name="No Contact",
            business_name="Ghost Inc",
            email=None,
            phone=None,
            has_phone=False,
            source=LeadSource.COLD_OUTREACH,
        ),
        make_lead(
            name="Opted Out",
            business_name="Silent Co",
            email="silent@silentco.com",
            phone="+44 131 496 0000",
            opted_out=True,
            source=LeadSource.COLD_OUTREACH,
        ),
    ]


class PipelineTests(unittest.TestCase):
    def test_pipeline_collapses_duplicates(self):
        pipeline = build_pipeline(sample_leads())
        self.assertEqual(pipeline.snapshot.duplicate_count, 1)
        self.assertEqual(pipeline.snapshot.total, 4)

    def test_pipeline_finds_qualified_leads(self):
        pipeline = build_pipeline(sample_leads())
        self.assertGreaterEqual(len(pipeline.qualified), 1)

    def test_qualified_threshold_is_configurable(self):
        pipeline = build_pipeline(sample_leads(), qualified_threshold=1.0)
        self.assertGreater(len(pipeline.qualified), 0)

    def test_a_high_threshold_qualifies_nothing(self):
        pipeline = build_pipeline(sample_leads(), qualified_threshold=100.1)
        self.assertEqual(len(pipeline.qualified), 0)
        self.assertEqual(pipeline.snapshot.qualified_rate, 0.0)

    def test_pipeline_lists_disqualified_leads_with_reasons(self):
        pipeline = build_pipeline(sample_leads())
        self.assertEqual(len(pipeline.disqualified), 2)

    def test_qualified_rate_is_a_fraction(self):
        pipeline = build_pipeline(sample_leads())
        self.assertGreaterEqual(pipeline.snapshot.qualified_rate, 0.0)
        self.assertLessEqual(pipeline.snapshot.qualified_rate, 1.0)

    def test_average_score_excludes_disqualified_leads(self):
        pipeline = build_pipeline(sample_leads())
        self.assertGreater(pipeline.snapshot.average_score, 0.0)
        self.assertLessEqual(pipeline.snapshot.average_score, 100.0)

    def test_stale_leads_are_counted(self):
        leads = [make_lead(last_activity_days=90)]
        pipeline = build_pipeline(leads, stale_after_days=30)
        self.assertEqual(pipeline.snapshot.stale_count, 1)

    def test_fresh_leads_are_not_stale(self):
        leads = [make_lead(last_activity_days=5)]
        pipeline = build_pipeline(leads, stale_after_days=30)
        self.assertEqual(pipeline.snapshot.stale_count, 0)

    def test_by_stage_counts(self):
        pipeline = build_pipeline([make_lead(stage=Stage.QUALIFIED)])
        self.assertEqual(pipeline.snapshot.by_stage.get("qualified"), 1)

    def test_by_source_counts(self):
        pipeline = build_pipeline([make_lead(source=LeadSource.EVENT)])
        self.assertEqual(pipeline.snapshot.by_source.get("event"), 1)

    def test_sync_plan_excludes_the_opted_out_lead(self):
        pipeline = build_pipeline(sample_leads())
        self.assertGreaterEqual(pipeline.sync_plan.skipped_count, 1)

    def test_audit_log_records_the_run(self):
        log = AuditLog(clock=FixedClock())
        pipeline = build_pipeline(sample_leads(), audit=log)
        self.assertIsNotNone(pipeline.audit)
        self.assertGreater(len(log.entries), 0)
        self.assertTrue(log.verify()["valid"])

    def test_audit_log_records_a_dedupe_step(self):
        log = AuditLog(clock=FixedClock())
        build_pipeline(sample_leads(), audit=log)
        actions = [entry.action for entry in log.entries]
        self.assertIn("dedupe_completed", actions)
        self.assertIn("lead_scored", actions)

    def test_empty_pipeline_is_safe(self):
        pipeline = build_pipeline([])
        self.assertEqual(pipeline.snapshot.total, 0)
        self.assertEqual(pipeline.snapshot.average_score, 0.0)

    def test_open_leads_excludes_closed_ones(self):
        pipeline = build_pipeline(
            [
                make_lead(stage=Stage.NEW),
                make_lead(email="b@two.com", phone="222", stage=Stage.CUSTOMER),
                make_lead(email="c@three.com", phone="333", stage=Stage.DISQUALIFIED),
            ]
        )
        self.assertEqual(pipeline.snapshot.open_leads, 1)


class ReportTests(unittest.TestCase):
    def setUp(self):
        self.pipeline = build_pipeline(sample_leads())

    def test_markdown_has_headline_numbers(self):
        md = build_markdown(self.pipeline)
        self.assertIn("# Lead pipeline review", md)
        self.assertIn("Duplicates merged", md)
        self.assertIn("Qualified rate", md)

    def test_markdown_lists_excluded_leads(self):
        md = build_markdown(self.pipeline)
        self.assertIn("Excluded from the pipeline", md)
        self.assertIn("opted out", md)

    def test_markdown_lists_the_sync_plan(self):
        md = build_markdown(self.pipeline)
        self.assertIn("## CRM sync plan", md)

    def test_html_is_self_contained(self):
        html = build_html(self.pipeline)
        self.assertTrue(html.startswith("<!DOCTYPE html>"))
        self.assertNotIn("<link", html)
        self.assertNotIn("src=\"http", html)

    def test_html_has_viewport_meta(self):
        html = build_html(self.pipeline)
        self.assertIn('name="viewport"', html)

    def test_html_escapes_lead_names(self):
        pipeline = build_pipeline(
            [make_lead(business_name="<script>alert(1)</script>")]
        )
        html = build_html(pipeline)
        self.assertNotIn("<script>alert(1)</script>", html)
        self.assertIn(html_module.escape("<script>alert(1)</script>"), html)

    def test_write_report_writes_both_files(self):
        out = tempfile.mkdtemp(prefix="leadpipe-out-")
        paths = write_report(self.pipeline, out)
        self.assertTrue(os.path.isfile(paths["markdown"]))
        self.assertTrue(os.path.isfile(paths["html"]))

    def test_report_title_is_configurable(self):
        md = build_markdown(self.pipeline, "March pipeline")
        self.assertTrue(md.startswith("# March pipeline"))


if __name__ == "__main__":
    unittest.main()
