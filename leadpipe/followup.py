"""Follow-up sequencing.

A follow-up sequence is a set of rules. Each rule says when to send, which
channel to use, and what to say. The sequencer turns a lead into a concrete
schedule of messages, skipping channels the lead cannot receive.

The design point: **a rule never fires on a channel the lead has no way to
receive.** A lead with an email but no phone gets email touches only. A lead
that opted out gets nothing at all.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence

from .models import Lead, LeadSource, Stage


@dataclass(frozen=True)
class FollowUpRule:
    """One touch in a sequence.

    ``day`` is days after the lead enters the sequence. ``channel`` is
    ``email``, ``phone`` or ``linkedin``. ``requires`` lists the lead fields
    that must be present for the rule to fire.
    """

    day: int
    channel: str
    template: str
    requires: tuple = ()
    subject: str = ""

    def applies_to(self, lead: Lead) -> bool:
        """True when this lead can actually receive this touch."""
        if lead.opted_out:
            return False
        if self.channel == "email":
            if not lead.email:
                return False
        elif self.channel == "phone":
            if not lead.phone:
                return False
        elif self.channel == "linkedin":
            if lead.source is not LeadSource.LINKEDIN:
                return False
        return True

    def missing_requirements(self, lead: Lead) -> List[str]:
        """Which required fields are absent on this lead."""
        missing = []
        for field_name in self.requires:
            if not getattr(lead, field_name, None):
                missing.append(field_name)
        return missing


@dataclass
class ScheduledTouch:
    """A rule resolved against a lead."""

    rule: FollowUpRule
    day: int
    channel: str
    template: str
    subject: str = ""


@dataclass
class FollowUpSequence:
    """The touches scheduled for one lead."""

    lead_key: str
    touches: List[ScheduledTouch] = field(default_factory=list)
    skipped: List[tuple] = field(default_factory=list)

    @property
    def channels(self) -> List[str]:
        """Distinct channels used, in order of first use."""
        seen: List[str] = []
        for touch in self.touches:
            if touch.channel not in seen:
                seen.append(touch.channel)
        return seen

    @property
    def length(self) -> int:
        return len(self.touches)

    @property
    def last_day(self) -> int:
        """Day of the final touch, zero when there are none."""
        return max((t.day for t in self.touches), default=0)


# The default sequence. Three email touches and one call, spaced out. The
# reasoning: most replies come early, but the call catches the leads who
# never open the email, and the final email gives a clean exit for the
# non-responders.
DEFAULT_RULES: List[FollowUpRule] = [
    FollowUpRule(
        day=0,
        channel="email",
        subject="Quick question about {{business_name}}",
        template="intro_email",
        requires=("email",),
    ),
    FollowUpRule(
        day=3,
        channel="email",
        subject="Re: Quick question about {{business_name}}",
        template="follow_up_1",
        requires=("email",),
    ),
    FollowUpRule(
        day=7,
        channel="phone",
        template="call_script",
        requires=("phone",),
    ),
    FollowUpRule(
        day=14,
        channel="email",
        subject="Closing the loop",
        template="breakup_email",
        requires=("email",),
    ),
]


def build_sequence(
    lead: Lead,
    rules: Sequence[FollowUpRule] = tuple(DEFAULT_RULES),
    lead_key: str = "",
) -> FollowUpSequence:
    """Resolve a rule set against one lead.

    Rules whose channel the lead cannot receive are recorded as skipped
    rather than silently dropped, so the sequence report can show what was
    missed and why.
    """
    sequence = FollowUpSequence(
        lead_key=lead_key or lead.email_key or lead.phone_key or lead.business_name
    )

    for rule in rules:
        if rule.applies_to(lead):
            sequence.touches.append(
                ScheduledTouch(
                    rule=rule,
                    day=rule.day,
                    channel=rule.channel,
                    template=rule.template,
                    subject=rule.subject,
                )
            )
        else:
            if lead.opted_out:
                reason = "lead opted out"
            elif rule.channel == "email" and not lead.email:
                reason = "no email on record"
            elif rule.channel == "phone" and not lead.phone:
                reason = "no phone on record"
            else:
                reason = f"channel {rule.channel} not available for this lead"
            sequence.skipped.append((rule, reason))

    return sequence


def sequence_summary(
    leads: Sequence[Lead],
    rules: Sequence[FollowUpRule] = tuple(DEFAULT_RULES),
) -> Dict[str, int]:
    """Count how many touches the sequence produces across a set of leads."""
    summary = {
        "leads": 0,
        "with_email": 0,
        "with_phone": 0,
        "touches": 0,
        "skipped": 0,
        "opted_out": 0,
    }
    for lead in leads:
        summary["leads"] += 1
        if lead.email:
            summary["with_email"] += 1
        if lead.phone:
            summary["with_phone"] += 1
        if lead.opted_out:
            summary["opted_out"] += 1
        sequence = build_sequence(lead, rules)
        summary["touches"] += sequence.length
        summary["skipped"] += len(sequence.skipped)
    return summary
