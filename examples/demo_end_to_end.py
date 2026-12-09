"""End-to-end demo.

Runs the full pipeline against the bundled sample lead list and prints the
report. No network, no API keys, no install.

    python examples/demo_end_to_end.py
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from leadpipe import (  # noqa: E402
    AuditLog,
    build_markdown,
    build_pipeline,
    plan_sync,
    score_lead,
)
from leadpipe.cli import load_leads  # noqa: E402
from leadpipe.followup import build_sequence  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))


class FixedClock:
    """A deterministic clock, so the demo output is reproducible."""

    def __init__(self):
        self.tick = 0

    def __call__(self) -> str:
        self.tick += 1
        return f"2026-01-09T09:{self.tick:02d}:00Z"


def main() -> int:
    leads = load_leads(os.path.join(HERE, "sample_leads.csv"))
    audit = AuditLog(clock=FixedClock())
    pipeline = build_pipeline(leads, audit=audit)

    snapshot = pipeline.snapshot

    print("=" * 70)
    print("leadpipe - client delivery pipeline")
    print("=" * 70)
    print(f"rows in         : {snapshot.total + snapshot.duplicate_count}")
    print(f"unique leads    : {snapshot.total}")
    print(f"duplicates      : {snapshot.duplicate_count} merged")
    print(f"open leads      : {snapshot.open_leads}")
    print(f"average score   : {snapshot.average_score:.1f} / 100")
    print(f"qualified rate  : {snapshot.qualified_rate * 100:.1f}%")
    print(f"complete record : {snapshot.average_completeness * 100:.0f}%")
    print(f"stale           : {snapshot.stale_count}")
    print(f"opted out       : {snapshot.opted_out_count}")
    print()

    print("Duplicates merged")
    for kept, duplicate, reason in pipeline.dedupe.duplicates[:6]:
        print(
            f"  {kept.business_name:<26} <- {duplicate.source.value:<16} ({reason})"
        )
    if len(pipeline.dedupe.duplicates) > 6:
        print(f"  ...and {len(pipeline.dedupe.duplicates) - 6} more")
    print()

    print("Qualified leads")
    for lead in pipeline.qualified[:8]:
        breakdown = pipeline.scores[pipeline._key(lead)]
        contact = lead.email or lead.phone or "(no contact on file)"
        print(
            f"  {lead.business_name:<28} {breakdown.total:5.1f}   {contact}"
        )
    print()

    print("Excluded from the pipeline")
    for lead in pipeline.disqualified:
        breakdown = pipeline.scores[pipeline._key(lead)]
        print(f"  {lead.business_name:<28} {'; '.join(breakdown.disqualifiers)}")
    print()

    print("CRM sync plan")
    for action, count in sorted(pipeline.sync_plan.summary().items()):
        print(f"  {action:<12} {count}")
    print(f"  {'skipped':<12} {pipeline.sync_plan.skipped_count}")
    for action in pipeline.sync_plan.skipped[:4]:
        print(f"    - {action.lead_id}: {action.reason}")
    print()

    sample = pipeline.dedupe.unique[0]
    sequence = build_sequence(sample)
    print(f"Follow-up sequence for {sample.business_name}")
    for touch in sequence.touches:
        subject = f" - {touch.subject}" if touch.subject else ""
        print(f"  day {touch.day:>2}  {touch.channel:<8} {touch.template}{subject}")
    for rule, reason in sequence.skipped:
        print(f"  skipped {rule.channel:<8} ({reason})")
    print()

    audit_summary = audit.summary()
    print(
        f"Audit log: {audit_summary['entries']} entries, chain "
        f"{'valid' if audit_summary['chain_valid'] else 'BROKEN'}"
    )
    print(f"  {audit_summary['chain_reason']}")
    print()

    report = build_markdown(
        pipeline,
        title="Client pipeline review - January",
    )
    out = os.path.join(HERE, "demo-report.md")
    with open(out, "w", encoding="utf-8") as handle:
        handle.write(report)
    print(f"Full Markdown report written to: {out}")
    print()
    print("First 28 lines of the report:")
    print("-" * 70)
    for line in report.splitlines()[:28]:
        print(line)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
