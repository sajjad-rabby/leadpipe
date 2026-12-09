"""Command-line interface for leadpipe."""

from __future__ import annotations

import argparse
import csv
import json
import os
import sys
from typing import Dict, List, Optional, Sequence

from .audit import AuditLog
from .models import Lead, LeadSource, Stage
from .pipeline import build_pipeline
from .report import build_html, build_markdown, write_report
from .scoring import QUALIFIED_THRESHOLD, ScoreWeights
from .sync import DEFAULT_ADAPTER, SyncAdapter, plan_to_json


def _parse_stage(value: str) -> Stage:
    try:
        return Stage(value.strip().lower())
    except ValueError:
        raise ValueError(
            f"unknown stage {value!r}; choose one of: "
            f"{', '.join(s.value for s in Stage)}"
        ) from None


def _parse_source(value: str) -> LeadSource:
    try:
        return LeadSource(value.strip().lower())
    except ValueError:
        raise ValueError(
            f"unknown source {value!r}; choose one of: "
            f"{', '.join(s.value for s in LeadSource)}"
        ) from None


def load_leads(path: str) -> List[Lead]:
    """Load leads from a CSV with a header row.

    Recognised columns: ``name``, ``business_name``, ``email``, ``phone``,
    ``website``, ``city``, ``country``, ``source``, ``stage``, ``notes``,
    ``tags``, ``employee_count``, ``last_activity_days``, ``opted_out``.
    Missing columns are simply absent.
    """
    if not os.path.isfile(path):
        raise SystemExit(f"error: no such file: {path}")

    leads: List[Lead] = []
    with open(path, "r", encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            cleaned = {
                (k or "").strip().lower(): (v or "").strip()
                for k, v in row.items()
                if k
            }

            source = LeadSource.OTHER
            if cleaned.get("source"):
                try:
                    source = _parse_source(cleaned["source"])
                except ValueError:
                    source = LeadSource.OTHER

            stage = Stage.NEW
            if cleaned.get("stage"):
                try:
                    stage = _parse_stage(cleaned["stage"])
                except ValueError:
                    stage = Stage.NEW

            # Tags may be separated by commas or semicolons - semicolons are
            # common in spreadsheets exported from European locales.
            tags = [
                tag.strip()
                for tag in cleaned.get("tags", "").replace(";", ",").split(",")
                if tag.strip()
            ]

            def as_int(name: str) -> Optional[int]:
                raw = cleaned.get(name, "")
                if not raw:
                    return None
                try:
                    return int(float(raw))
                except ValueError:
                    return None

            leads.append(
                Lead(
                    name=cleaned.get("name", ""),
                    business_name=cleaned.get("business_name", ""),
                    email=cleaned.get("email") or None,
                    phone=cleaned.get("phone") or None,
                    website=cleaned.get("website") or None,
                    city=cleaned.get("city", ""),
                    country=cleaned.get("country", ""),
                    source=source,
                    stage=stage,
                    tags=tags,
                    notes=cleaned.get("notes", ""),
                    notes_count=as_int("notes_count") or 0,
                    employee_count=as_int("employee_count"),
                    has_website=bool(cleaned.get("website")),
                    has_phone=bool(cleaned.get("phone")),
                    opted_out=cleaned.get("opted_out", "").lower()
                    in {"yes", "true", "1"},
                    last_activity_days=as_int("last_activity_days"),
                )
            )
    return leads


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="leadpipe",
        description=(
            "Client delivery pipeline: deduplicate, score, sequence follow-ups "
            "and plan CRM writes, with a tamper-evident audit log."
        ),
    )
    parser.add_argument("leads", nargs="?", help="CSV file of leads")
    parser.add_argument(
        "--format",
        choices=["summary", "markdown", "html", "json", "plan"],
        default="summary",
        help="what to print (default: summary)",
    )
    parser.add_argument("--out", default=None, help="write both reports into this directory")
    parser.add_argument("--audit", default=None, help="append the audit log to this JSONL file")
    parser.add_argument("--title", default="Lead pipeline review", help="report title")
    parser.add_argument(
        "--qualified-threshold",
        type=float,
        default=QUALIFIED_THRESHOLD,
        help=f"score at which a lead counts as qualified (default {QUALIFIED_THRESHOLD:.0f})",
    )
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if not args.leads:
        parser.print_help()
        return 1

    try:
        leads = load_leads(args.leads)
    except SystemExit:
        raise
    except Exception as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    if not leads:
        print("error: no leads loaded", file=sys.stderr)
        return 2

    audit = AuditLog(path=args.audit) if args.audit else None
    pipeline = build_pipeline(
        leads,
        audit=audit,
        qualified_threshold=args.qualified_threshold,
    )

    try:
        if args.format == "json":
            payload = {
                "snapshot": {
                    "total": pipeline.snapshot.total,
                    "duplicates": pipeline.snapshot.duplicate_count,
                    "open": pipeline.snapshot.open_leads,
                    "average_score": round(pipeline.snapshot.average_score, 2),
                    "qualified_rate": round(pipeline.snapshot.qualified_rate, 4),
                    "by_stage": pipeline.snapshot.by_stage,
                    "by_source": pipeline.snapshot.by_source,
                },
                "qualified": [
                    {
                        "business": lead.business_name or lead.name,
                        "email": lead.email,
                        "score": pipeline.scores[Pipeline_key(lead)].total,
                    }
                    for lead in pipeline.qualified
                ],
                "disqualified": [
                    {
                        "business": lead.business_name or lead.name,
                        "reasons": pipeline.scores[Pipeline_key(lead)].disqualifiers,
                    }
                    for lead in pipeline.disqualified
                ],
                "sync": pipeline.sync_plan.summary(),
                "audit": pipeline.audit.summary() if pipeline.audit else None,
            }
            print(json.dumps(payload, indent=2, sort_keys=True))
        elif args.format == "markdown":
            print(build_markdown(pipeline, args.title))
        elif args.format == "html":
            print(build_html(pipeline, args.title))
        elif args.format == "plan":
            print(plan_to_json(pipeline.sync_plan))
        else:
            snapshot = pipeline.snapshot
            print(f"leads in        : {snapshot.total + snapshot.duplicate_count}")
            print(f"unique leads    : {snapshot.total}")
            print(f"duplicates      : {snapshot.duplicate_count}")
            print(f"open leads      : {snapshot.open_leads}")
            print(f"average score   : {snapshot.average_score:.1f} / 100")
            print(f"qualified rate  : {snapshot.qualified_rate * 100:.1f}%")
            print(f"qualified leads : {len(pipeline.qualified)}")
            print(f"disqualified    : {len(pipeline.disqualified)}")
            print()
            print("sync plan:")
            for action, count in sorted(pipeline.sync_plan.summary().items()):
                print(f"  {action:<12} {count}")
            print(f"  {'skipped':<12} {pipeline.sync_plan.skipped_count}")
            if pipeline.audit:
                audit_summary = pipeline.audit.summary()
                print()
                print(
                    f"audit log: {audit_summary['entries']} entries, "
                    f"chain {'valid' if audit_summary['chain_valid'] else 'BROKEN'}"
                )
    except Exception as exc:  # pragma: no cover - defensive CLI guard
        print(f"error: {exc}", file=sys.stderr)
        return 1

    if args.out:
        paths = write_report(pipeline, args.out, args.title)
        if args.format == "summary":
            print(f"\nwrote {paths['markdown']}")
            print(f"wrote {paths['html']}")

    return 0


def Pipeline_key(lead: Lead) -> str:
    """The stable key the pipeline uses for a lead."""
    return lead.email_key or lead.phone_key or f"{lead.business_name}|{lead.city}"


if __name__ == "__main__":
    raise SystemExit(main())
