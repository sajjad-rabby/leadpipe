"""Planning CRM writes.

This module does not talk to HubSpot or Zoho. It produces a *plan*: a
list of concrete actions describing what should be written and why. The
client reviews the plan, runs it against whichever CRM they use, and the
audit log records what happened.

That separation is the point. A tool that writes straight into a CRM cannot
be reviewed before it runs, and a client who does not trust the tool will not
let it near their pipeline.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence

from .models import Lead, LeadSource, Stage, SyncAction, SyncPlan


@dataclass
class SyncAdapter:
    """Describes one destination system.

    ``field_map`` maps a lead field onto the destination's field name.
    ``stage_map`` maps a pipeline stage onto the destination's stage name.
    """

    name: str
    field_map: Dict[str, str] = field(default_factory=dict)
    stage_map: Dict[str, str] = field(default_factory=dict)
    required_fields: tuple = ("email",)

    def to_payload(self, lead: Lead) -> Dict[str, str]:
        """Render a lead as a destination payload."""
        payload: Dict[str, str] = {}
        for source, destination in self.field_map.items():
            value = getattr(lead, source, None)
            if value is None or value == "":
                continue
            payload[destination] = str(value)
        return payload

    def to_stage(self, stage: Stage) -> str:
        """Map a pipeline stage onto the destination's vocabulary."""
        return self.stage_map.get(stage.value, stage.value)


DEFAULT_ADAPTER = SyncAdapter(
    name="generic_crm",
    field_map={
        "name": "firstname",
        "email": "email",
        "phone": "phone",
        "business_name": "company",
        "website": "website",
        "city": "city",
        "country": "country",
    },
    stage_map={
        Stage.NEW.value: "new",
        Stage.CONTACTED.value: "contacted",
        Stage.ENGAGED.value: "engaged",
        Stage.QUALIFIED.value: "qualified",
        Stage.CUSTOMER.value: "customer",
        Stage.DISQUALIFIED.value: "disqualified",
    },
    required_fields=("email",),
)


def lead_id(lead: Lead) -> str:
    """A stable identifier for a lead within the destination.

    Derived from the email when there is one, otherwise the phone, otherwise
    the business name and city. Deterministic, so re-running the sync
    updates the same record instead of creating a second one.
    """
    raw = lead.email_key or lead.phone_key or f"{lead.business_name}|{lead.city}"
    if not raw:
        raw = f"unknown|{id(lead)}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def plan_sync(
    leads: Sequence[Lead],
    adapter: SyncAdapter = DEFAULT_ADAPTER,
    existing_ids: Optional[Dict[str, str]] = None,
    scores: Optional[Dict[str, float]] = None,
) -> SyncPlan:
    """Build the list of writes a sync would perform.

    ``existing_ids`` maps a lead identifier to the destination's own record
    id, so the plan can distinguish an update from a create. ``scores`` maps
    a lead identifier to its score, which is written alongside the record so
    the destination can sort and filter on it.

    Leads missing a required field are skipped with a reason rather than
    written as a partial record.
    """
    plan = SyncPlan()
    existing_ids = existing_ids or {}

    for lead in leads:
        identifier = lead_id(lead)
        key = lead.email_key or lead.phone_key or f"{lead.business_name}|{lead.city}"

        missing = [
            field_name
            for field_name in adapter.required_fields
            if not getattr(lead, field_name, None)
        ]
        if missing:
            plan.skipped.append(
                SyncAction(
                    action="skip",
                    lead_id=identifier,
                    reason=f"missing required field(s): {', '.join(missing)}",
                )
            )
            continue

        if lead.opted_out:
            plan.skipped.append(
                SyncAction(
                    action="skip",
                    lead_id=identifier,
                    reason="lead opted out - must not be written to the CRM",
                )
            )
            continue

        payload = adapter.to_payload(lead)
        payload["stage"] = adapter.to_stage(lead.stage)

        if scores and key in scores:
            payload["lead_score"] = f"{scores[key]:.2f}"

        if identifier in existing_ids:
            plan.actions.append(
                SyncAction(
                    action="update",
                    lead_id=existing_ids[identifier],
                    payload=payload,
                    reason="record already exists in the destination",
                )
            )
        else:
            plan.actions.append(
                SyncAction(
                    action="create",
                    lead_id=identifier,
                    payload=payload,
                    reason="record is not in the destination yet",
                )
            )

    return plan


def plan_to_json(plan: SyncPlan, indent: int = 2) -> str:
    """Render a plan as JSON.

    The output is stable and diffable, so it can be committed and reviewed
    before the sync runs.
    """
    return json.dumps(
        {
            "actions": [
                {
                    "action": a.action,
                    "lead_id": a.lead_id,
                    "payload": a.payload,
                    "reason": a.reason,
                }
                for a in plan.actions
            ],
            "skipped": [
                {"action": a.action, "lead_id": a.lead_id, "reason": a.reason}
                for a in plan.skipped
            ],
            "summary": plan.summary(),
        },
        indent=indent,
        sort_keys=True,
    )
