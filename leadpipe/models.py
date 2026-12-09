"""Record shapes for the pipeline."""

from __future__ import annotations

import enum
from dataclasses import dataclass, field
from typing import Dict, List, Optional


class LeadSource(str, enum.Enum):
    """Where a lead came from."""

    GOOGLE_MAPS = "google_maps"
    WEBSITE_FORM = "website_form"
    REFERRAL = "referral"
    LINKEDIN = "linkedin"
    COLD_OUTREACH = "cold_outreach"
    EVENT = "event"
    PAID_AD = "paid_ad"
    OTHER = "other"


class Stage(str, enum.Enum):
    """Pipeline stage.

    The order is deliberate: ``QUALIFIED`` means evidence supports it, and
    ``DISQUALIFIED`` is a first-class stage rather than a deleted row, so a
    client can always be told why a lead was dropped.
    """

    NEW = "new"
    CONTACTED = "contacted"
    ENGAGED = "engaged"
    QUALIFIED = "qualified"
    CUSTOMER = "customer"
    DISQUALIFIED = "disqualified"

    @property
    def is_open(self) -> bool:
        """True while the lead is still in play."""
        return self not in (Stage.CUSTOMER, Stage.DISQUALIFIED)

    @property
    def order(self) -> int:
        """Numeric position, used for pipeline value ordering."""
        return {
            Stage.NEW: 0,
            Stage.CONTACTED: 1,
            Stage.ENGAGED: 2,
            Stage.QUALIFIED: 3,
            Stage.CUSTOMER: 4,
            Stage.DISQUALIFIED: -1,
        }[self]


@dataclass
class Lead:
    """One lead in the pipeline.

    ``email`` and ``phone`` are stored as given. ``email`` is normalised to
    lowercase for matching, because Gmail treats ``A.B+tag@gmail.com`` and
    ``ab@gmail.com`` as different addresses but most people treat them as
    the same inbox.
    """

    name: str = ""
    business_name: str = ""
    email: Optional[str] = None
    phone: Optional[str] = None
    website: Optional[str] = None
    city: str = ""
    country: str = ""
    source: LeadSource = LeadSource.OTHER
    stage: Stage = Stage.NEW
    tags: List[str] = field(default_factory=list)
    notes: str = ""
    notes_count: int = 0
    employee_count: Optional[int] = None
    has_website: bool = False
    has_phone: bool = False
    opted_out: bool = False
    last_activity_days: Optional[int] = None
    source_metadata: Dict[str, str] = field(default_factory=dict)

    @property
    def email_key(self) -> str:
        """Normalised email used for matching, empty when there is none."""
        if not self.email:
            return ""
        return self.email.strip().lower()

    @property
    def phone_key(self) -> str:
        """Digits-only phone used for matching, empty when there is none."""
        if not self.phone:
            return ""
        return "".join(ch for ch in self.phone if ch.isdigit())

    @property
    def domain(self) -> str:
        """Website domain, empty when there is none."""
        if not self.website:
            return ""
        text = self.website.strip().lower()
        for prefix in ("https://", "http://", "www."):
            if text.startswith(prefix):
                text = text[len(prefix):]
        return text.split("/")[0]

    @property
    def completeness(self) -> float:
        """How complete the record is, from 0 to 1.

        The fields are weighted rather than counted, because they are not
        equally useful. An email and a phone number are worth more than a
        city: a lead with a name and a location is thin, a lead with a
        name, a location and a way to contact them is workable.
        """
        checks = (
            (bool(self.name), 0.15),
            (bool(self.business_name), 0.15),
            (bool(self.email), 0.25),
            (bool(self.phone), 0.20),
            (bool(self.website), 0.15),
            (bool(self.city), 0.10),
        )
        return sum(weight for filled, weight in checks if filled)


@dataclass
class ScoreBreakdown:
    """Why a lead got its score.

    Every component that contributed is kept, including the ones that
    scored zero, so a client can be told exactly why a lead landed where
    it did. A score with no explanation is not usable in a sales meeting.
    """

    total: float
    components: Dict[str, float] = field(default_factory=dict)
    reasons: List[str] = field(default_factory=list)
    disqualifiers: List[str] = field(default_factory=list)

    @property
    def is_disqualified(self) -> bool:
        return bool(self.disqualifiers)

    def as_rows(self) -> List[tuple]:
        """Components as ``(name, value, contribution)`` rows."""
        return [
            (name, value, contribution)
            for name, (value, contribution) in self.components.items()
        ]


@dataclass
class SyncAction:
    """One planned write to a destination system."""

    action: str
    lead_id: str
    payload: Dict[str, str] = field(default_factory=dict)
    reason: str = ""

    @property
    def is_write(self) -> bool:
        """True when the action changes the destination."""
        return self.action in {"create", "update", "archive", "set_stage"}


@dataclass
class SyncPlan:
    """Everything that should happen in the destination system."""

    actions: List[SyncAction] = field(default_factory=list)
    skipped: List[SyncAction] = field(default_factory=list)

    @property
    def writes(self) -> List[SyncAction]:
        return [a for a in self.actions if a.is_write]

    @property
    def skipped_count(self) -> int:
        return len(self.skipped)

    def summary(self) -> Dict[str, int]:
        counts: Dict[str, int] = {}
        for action in self.actions:
            counts[action.action] = counts.get(action.action, 0) + 1
        return counts


@dataclass
class PipelineSnapshot:
    """The state of the pipeline at one moment."""

    total: int = 0
    by_stage: Dict[str, int] = field(default_factory=dict)
    by_source: Dict[str, int] = field(default_factory=dict)
    average_score: float = 0.0
    qualified_rate: float = 0.0
    average_completeness: float = 0.0
    stale_count: int = 0
    opted_out_count: int = 0
    duplicate_count: int = 0

    @property
    def open_leads(self) -> int:
        """Leads still in play."""
        return sum(
            count
            for stage, count in self.by_stage.items()
            if Stage(stage).is_open
        )
