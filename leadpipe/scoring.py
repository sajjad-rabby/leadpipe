"""Lead scoring.

The score is a weighted sum of evidence, and every contribution is kept so
the result can be explained. That is the whole point: a lead score that
cannot be explained to a client is a lead score the client will not trust.

Two behaviours are deliberate:

* **Disqualifiers override the score.** A lead that opted out, or has no way
  to be contacted, is not a low-scoring lead - it is a disqualified lead.
  Averaging it into the distribution would quietly inflate the average.
* **Missing data is not bad data.** A lead with no phone number scores
  lower on contactability, but it is not disqualified for it. The score
  reflects what is known, and says what is missing.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence

from .models import Lead, LeadSource, ScoreBreakdown, Stage


@dataclass(frozen=True)
class ScoreWeights:
    """How much each signal contributes to the total score.

    The defaults encode a B2B services default. Contactability and
    completeness carry the most weight because a lead nobody can reach is
    not an opportunity, whatever else is true about it. Source quality is
    deliberately the smallest contributor: a referral is worth more than a
    cold list, but a referral with no phone number is still not a lead
    anybody can work.
    """

    completeness: float = 30.0
    contactability: float = 25.0
    source_quality: float = 15.0
    business_fit: float = 20.0
    engagement: float = 10.0

    @property
    def maximum(self) -> float:
        """The highest score the weights can produce."""
        return (
            self.completeness
            + self.contactability
            + self.source_quality
            + self.business_fit
            + self.engagement
        )


DEFAULT_WEIGHTS = ScoreWeights()

# The default line between "worth a conversation" and "not yet".
#
# A score of 75 means the record is complete, the lead is reachable, the
# business is identifiable, and there is recent evidence of interest. Below
# that, a record can still be worth contacting - it is just not qualified
# yet, and it should not be reported to a client as such.
#
# Both thresholds are arguments everywhere they are used. What counts as
# qualified changes with the offer: a consultancy selling to enterprises
# and one selling to sole traders need different lines.
QUALIFIED_THRESHOLD = 75.0
CONTACTED_THRESHOLD = 55.0

# Source quality, 0 to 1.
SOURCE_QUALITY: Dict[LeadSource, float] = {
    LeadSource.REFERRAL: 1.0,
    LeadSource.WEBSITE_FORM: 0.95,
    LeadSource.EVENT: 0.85,
    LeadSource.LINKEDIN: 0.70,
    LeadSource.PAID_AD: 0.65,
    LeadSource.GOOGLE_MAPS: 0.60,
    LeadSource.COLD_OUTREACH: 0.35,
    LeadSource.OTHER: 0.40,
}

# Engagement, 0 to 1, based on days since last activity.
# Recent activity scores high; a stale lead scores low but is not zero -
# an old lead is still a lead.
_ENGAGEMENT_BANDS = (
    (7, 1.0),
    (14, 0.85),
    (30, 0.65),
    (60, 0.45),
    (90, 0.30),
    (180, 0.15),
)

# A lead with no activity history is unproven rather than neutral. It
# scores below the midpoint, because "we do not know" is not evidence of
# interest.
UNKNOWN_ENGAGEMENT = 0.35

# Free-mail providers. An email at one of these is still an email, but it
# is weaker evidence of a real business than a company domain.
FREE_MAIL_DOMAINS = {
    "gmail.com", "yahoo.com", "hotmail.com", "outlook.com", "aol.com",
    "icloud.com", "mail.com", "protonmail.com", "gmx.com", "yandex.com",
    "live.com", "msn.com", "zoho.com",
}


def _engagement_score(days: Optional[int]) -> float:
    if days is None:
        return UNKNOWN_ENGAGEMENT
    if days < 0:
        return 1.0
    for threshold, score in _ENGAGEMENT_BANDS:
        if days <= threshold:
            return score
    return 0.05


def _business_fit_score(lead: Lead) -> float:
    """Fit from signals a services business can actually act on.

    A business website is the strongest of these: it means the company
    exists, has a market presence, and is worth talking to. A company name
    and a city are supporting evidence.
    """
    score = 0.0
    if lead.has_website:
        score += 0.50
    if lead.business_name:
        score += 0.30
    if lead.city:
        score += 0.20
    return min(score, 1.0)


def _contactability_score(lead: Lead) -> float:
    """How reachable this lead is.

    An email beats a phone number for most service businesses, because it
    can be followed up without a call. A business-domain email beats a
    free-mail address. A website adds a third route to the same person.
    """
    score = 0.0
    if lead.email:
        domain = lead.email.split("@")[-1].lower()
        if domain and domain not in FREE_MAIL_DOMAINS:
            score += 0.50
        else:
            score += 0.25
    if lead.phone:
        score += 0.35
    if lead.has_website:
        score += 0.15
    return min(score, 1.0)


def _disqualifiers(lead: Lead) -> List[str]:
    """Reasons this lead cannot be worked."""
    reasons: List[str] = []
    if lead.opted_out:
        reasons.append("opted out")
    if not lead.email and not lead.phone:
        reasons.append("no email and no phone - cannot be contacted")
    if lead.stage is Stage.DISQUALIFIED:
        reasons.append("already disqualified")
    return reasons


def score_lead(
    lead: Lead,
    weights: ScoreWeights = DEFAULT_WEIGHTS,
) -> ScoreBreakdown:
    """Score one lead and explain the result.

    Returns a :class:`ScoreBreakdown` with the total, every component and
    its contribution, human-readable reasons, and any disqualifiers.
    """
    disqualifiers = _disqualifiers(lead)
    if disqualifiers:
        return ScoreBreakdown(
            total=0.0,
            components={},
            reasons=list(disqualifiers),
            disqualifiers=disqualifiers,
        )

    completeness = lead.completeness
    contactability = _contactability_score(lead)
    source_quality = SOURCE_QUALITY.get(lead.source, 0.4)
    business_fit = _business_fit_score(lead)
    engagement = _engagement_score(lead.last_activity_days)

    components = {
        "completeness": (completeness, weights.completeness),
        "contactability": (contactability, weights.contactability),
        "source_quality": (source_quality, weights.source_quality),
        "business_fit": (business_fit, weights.business_fit),
        "engagement": (engagement, weights.engagement),
    }

    reasons: List[str] = []
    if lead.email:
        reasons.append(f"has email ({lead.email})")
    else:
        reasons.append("no email on record")
    if lead.has_website:
        reasons.append(f"business website present ({lead.domain})")
    if lead.business_name:
        reasons.append(f"business identified ({lead.business_name})")
    reasons.append(f"source: {lead.source.value}")
    if lead.last_activity_days is not None:
        reasons.append(f"last activity {lead.last_activity_days} days ago")
    if lead.opted_out is False and not lead.email:
        reasons.append("phone only - slower to follow up")

    total = sum(value * weight for value, weight in components.values())
    maximum = weights.maximum
    if maximum > 0:
        total = (total / maximum) * 100.0

    return ScoreBreakdown(
        total=round(total, 2),
        components={
            name: (round(value, 4), round(value * weight, 2))
            for name, (value, weight) in components.items()
        },
        reasons=reasons,
        disqualifiers=[],
    )


def score_many(
    leads: Sequence[Lead],
    weights: ScoreWeights = DEFAULT_WEIGHTS,
) -> Dict[str, ScoreBreakdown]:
    """Score a set of leads, keyed by a stable identity.

    The key is the email when there is one, otherwise the phone, otherwise
    the business name plus city. Any stable key works; the point is that
    the caller can look a score up later.
    """
    results: Dict[str, ScoreBreakdown] = {}
    for lead in leads:
        key = lead.email_key or lead.phone_key or f"{lead.business_name}|{lead.city}"
        results[key] = score_lead(lead, weights)
    return results


def explain(breakdown: ScoreBreakdown) -> str:
    """Render a score breakdown as a sentence a person can read."""
    if breakdown.is_disqualified:
        return "Disqualified: " + "; ".join(breakdown.disqualifiers)

    parts = []
    for name, (value, contribution) in breakdown.components.items():
        parts.append(f"{name} {value:.2f} ({contribution:.1f} pts)")
    detail = ", ".join(parts)
    return f"Score {breakdown.total:.1f}/100 - {detail}"


def stage_for_score(
    score: float,
    qualified_threshold: float = QUALIFIED_THRESHOLD,
    contacted_threshold: float = CONTACTED_THRESHOLD,
) -> Stage:
    """Map a score onto a recommended stage.

    The thresholds are arguments rather than constants because what counts
    as qualified changes with the offer. A consultancy that sells to
    enterprises and one that sells to sole traders need different lines.
    """
    if score >= qualified_threshold:
        return Stage.QUALIFIED
    if score >= contacted_threshold:
        return Stage.CONTACTED
    return Stage.NEW
