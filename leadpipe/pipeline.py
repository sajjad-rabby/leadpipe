"""The pipeline: the whole flow in one call.

``build_pipeline`` runs deduplication, scoring, follow-up planning and CRM
sync planning over a set of leads, then produces a snapshot plus a review
report. It is the path a client actually uses.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence

from .audit import AuditLog
from .dedupe import DedupeResult, dedupe
from .followup import DEFAULT_RULES, FollowUpRule, FollowUpSequence, build_sequence
from .models import Lead, LeadSource, PipelineSnapshot, ScoreBreakdown, Stage
from .scoring import (
    CONTACTED_THRESHOLD,
    DEFAULT_WEIGHTS,
    QUALIFIED_THRESHOLD,
    ScoreWeights,
    score_lead,
    score_many,
)
from .sync import DEFAULT_ADAPTER, SyncAdapter, SyncPlan, lead_id, plan_sync


@dataclass
class Pipeline:
    """The result of running a set of leads through the pipeline."""

    snapshot: PipelineSnapshot = field(default_factory=PipelineSnapshot)
    dedupe: DedupeResult = field(default_factory=DedupeResult)
    scores: Dict[str, ScoreBreakdown] = field(default_factory=dict)
    sequences: Dict[str, FollowUpSequence] = field(default_factory=dict)
    sync_plan: SyncPlan = field(default_factory=SyncPlan)
    audit: Optional[AuditLog] = None
    qualified_threshold: float = QUALIFIED_THRESHOLD

    @property
    def qualified(self) -> List[Lead]:
        """Leads whose score says they are qualified."""
        out = []
        for lead in self.dedupe.unique:
            breakdown = self.scores.get(self._key(lead))
            if (
                breakdown
                and not breakdown.is_disqualified
                and breakdown.total >= self.qualified_threshold
            ):
                out.append(lead)
        return out

    @property
    def disqualified(self) -> List[Lead]:
        """Leads that cannot be worked, with the reason attached."""
        out = []
        for lead in self.dedupe.unique:
            breakdown = self.scores.get(self._key(lead))
            if breakdown and breakdown.is_disqualified:
                out.append(lead)
        return out

    @staticmethod
    def _key(lead: Lead) -> str:
        return lead.email_key or lead.phone_key or f"{lead.business_name}|{lead.city}"


def build_pipeline(
    leads: Sequence[Lead],
    weights: ScoreWeights = DEFAULT_WEIGHTS,
    adapter: SyncAdapter = DEFAULT_ADAPTER,
    rules: Sequence[FollowUpRule] = tuple(DEFAULT_RULES),
    existing_ids: Optional[Dict[str, str]] = None,
    audit: Optional[AuditLog] = None,
    stale_after_days: int = 30,
    qualified_threshold: float = QUALIFIED_THRESHOLD,
) -> Pipeline:
    """Run a set of leads through the whole pipeline.

    The order is deliberate: deduplicate first so nothing is scored or
    synced twice, then score, then sequence follow-ups, then plan the CRM
    writes. Every stage writes to the audit log when one is supplied.
    """
    result = DedupeResult()
    result = dedupe(leads)

    if audit:
        audit.append(
            "dedupe_completed",
            "leadpipe",
            {
                "input": str(len(leads)),
                "unique": str(len(result.unique)),
                "duplicates": str(result.duplicate_count),
            },
        )

    scores = score_many(result.unique, weights)
    if audit:
        for lead in result.unique:
            breakdown = scores[Pipeline._key(lead)]
            audit.append(
                "lead_scored",
                "leadpipe",
                {
                    "lead_id": lead_id(lead),
                    "score": f"{breakdown.total:.2f}",
                    "disqualified": "yes" if breakdown.is_disqualified else "no",
                },
            )

    sequences: Dict[str, FollowUpSequence] = {}
    for lead in result.unique:
        sequences[Pipeline._key(lead)] = build_sequence(lead, rules, Pipeline._key(lead))

    score_map = {key: b.total for key, b in scores.items()}
    sync_plan = plan_sync(result.unique, adapter, existing_ids, score_map)

    if audit:
        for action in sync_plan.actions:
            audit.append(
                "crm_" + action.action,
                "leadpipe",
                {"lead_id": action.lead_id, "reason": action.reason},
            )
        for action in sync_plan.skipped:
            audit.append(
                "crm_skipped",
                "leadpipe",
                {"lead_id": action.lead_id, "reason": action.reason},
            )

    snapshot = _snapshot(result, scores, stale_after_days, qualified_threshold)
    return Pipeline(
        snapshot=snapshot,
        dedupe=result,
        scores=scores,
        sequences=sequences,
        sync_plan=sync_plan,
        audit=audit,
        qualified_threshold=qualified_threshold,
    )


def _snapshot(
    result: DedupeResult,
    scores: Dict[str, ScoreBreakdown],
    stale_after_days: int,
    qualified_threshold: float = QUALIFIED_THRESHOLD,
) -> PipelineSnapshot:
    """Roll the pipeline state into a snapshot."""
    snapshot = PipelineSnapshot(total=len(result.unique))

    for lead in result.unique:
        snapshot.by_stage[lead.stage.value] = snapshot.by_stage.get(lead.stage.value, 0) + 1
        snapshot.by_source[lead.source.value] = snapshot.by_source.get(lead.source.value, 0) + 1

        if lead.last_activity_days is not None and lead.last_activity_days > stale_after_days:
            snapshot.stale_count += 1
        if lead.opted_out:
            snapshot.opted_out_count += 1

        snapshot.average_completeness += lead.completeness

    if result.unique:
        snapshot.average_completeness /= len(result.unique)
        total_score = 0.0
        counted = 0
        for lead in result.unique:
            breakdown = scores.get(Pipeline._key(lead))
            if breakdown is None or breakdown.is_disqualified:
                continue
            total_score += breakdown.total
            counted += 1
        if counted:
            snapshot.average_score = total_score / counted

        qualified = sum(
            1
            for lead in result.unique
            if (b := scores.get(Pipeline._key(lead)))
            and not b.is_disqualified
            and b.total >= qualified_threshold
        )
        snapshot.qualified_rate = qualified / len(result.unique)

    snapshot.duplicate_count = result.duplicate_count
    return snapshot
