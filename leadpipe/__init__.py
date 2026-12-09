"""leadpipe - a client delivery pipeline you can audit.

Standard library only. Lead capture, scoring, deduplication, CRM sync
planning and follow-up sequencing, with a tamper-evident handoff log.

The problem it solves is not "find leads". It is "never tell a client a lead
is qualified when the evidence says otherwise" - and "never lose a lead
between one tool and the next".
"""

from .models import (
    Lead,
    LeadSource,
    Stage,
    ScoreBreakdown,
    PipelineSnapshot,
    SyncAction,
    SyncPlan,
)
from .scoring import ScoreWeights, score_lead, score_many, explain
from .dedupe import dedupe, DedupeResult
from .followup import FollowUpRule, FollowUpSequence, build_sequence
from .sync import plan_sync, SyncAdapter
from .audit import AuditLog, AuditEntry
from .pipeline import Pipeline, build_pipeline
from .report import build_markdown, build_html, write_report

__all__ = [
    "Lead",
    "LeadSource",
    "Stage",
    "ScoreBreakdown",
    "PipelineSnapshot",
    "SyncAction",
    "SyncPlan",
    "ScoreWeights",
    "score_lead",
    "score_many",
    "explain",
    "dedupe",
    "DedupeResult",
    "FollowUpRule",
    "FollowUpSequence",
    "build_sequence",
    "plan_sync",
    "SyncAdapter",
    "AuditLog",
    "AuditEntry",
    "Pipeline",
    "build_pipeline",
    "build_markdown",
    "build_html",
    "write_report",
]

__version__ = "1.0.0"
