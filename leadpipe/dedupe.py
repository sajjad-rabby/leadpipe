"""Deduplication.

The same business reaches a pipeline several ways: scraped from Maps, typed
into a form, and forwarded by a referral. Without deduplication the client
sees three rows and counts one opportunity three times.

Matching is deliberately conservative and explainable. Two records are the
same lead when they share a normalised email, a normalised phone, or a
business domain that is not a free-mail provider. Fuzzy name matching is not
used: it merges distinct businesses far more often than it catches
duplicates, and a false merge loses a real opportunity.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Set, Tuple

from .models import Lead

FREE_MAIL_DOMAINS = {
    "gmail.com", "yahoo.com", "hotmail.com", "outlook.com", "aol.com",
    "icloud.com", "mail.com", "protonmail.com", "gmx.com", "yandex.com",
    "live.com", "msn.com", "zoho.com",
}


@dataclass
class DedupeResult:
    """The outcome of a deduplication pass."""

    unique: List[Lead] = field(default_factory=list)
    duplicates: List[Tuple[Lead, Lead, str]] = field(default_factory=list)
    merged_count: int = 0

    @property
    def duplicate_count(self) -> int:
        return len(self.duplicates)

    @property
    def input_count(self) -> int:
        return len(self.unique) + len(self.duplicates)

    def groups(self) -> Dict[str, List[Lead]]:
        """Duplicates grouped by the record they matched."""
        grouped: Dict[str, List[Lead]] = {}
        for kept, duplicate, _reason in self.duplicates:
            grouped.setdefault(self._key(kept), []).append(duplicate)
        return grouped

    @staticmethod
    def _key(lead: Lead) -> str:
        return lead.email_key or lead.phone_key or lead.domain or lead.business_name


def _domain(lead: Lead) -> str:
    """Business domain from the email, empty for free-mail providers."""
    if not lead.email or "@" not in lead.email:
        return ""
    domain = lead.email.split("@")[-1].strip().lower()
    if not domain or domain in FREE_MAIL_DOMAINS:
        return ""
    return domain


def _phone_keys(lead: Lead) -> Set[str]:
    """Every phone form a lead can be matched on.

    A number written with a country code and the same number written
    without one must match, so a number longer than ten digits also
    contributes its national form. The trade-off is explicit: two
    different countries sharing the same ten-digit national number will
    merge. That is rare, and the merge is reversible - nothing is
    deleted, and the report shows what was merged and why.
    """
    digits = lead.phone_key
    if not digits:
        return set()
    keys = {digits}
    if len(digits) > 10:
        keys.add(digits[-10:])
    return keys


def _match_reason(left: Lead, right: Lead) -> Optional[str]:
    """Why these two records are the same lead, or None."""
    if left.email_key and left.email_key == right.email_key:
        return "same email"
    if _phone_keys(left) & _phone_keys(right):
        return "same phone"

    left_domain = _domain(left)
    right_domain = _domain(right)
    if left_domain and left_domain == right_domain:
        return f"same business domain ({left_domain})"

    return None


def _merge(kept: Lead, duplicate: Lead) -> Lead:
    """Fold a duplicate into the kept record.

    The kept record wins on every field it already has. The duplicate only
    fills gaps, and contributes its stage when it is further along. Notes
    and tags from both are kept.
    """
    merged = Lead(
        name=kept.name or duplicate.name,
        business_name=kept.business_name or duplicate.business_name,
        email=kept.email or duplicate.email,
        phone=kept.phone or duplicate.phone,
        website=kept.website or duplicate.website,
        city=kept.city or duplicate.city,
        country=kept.country or duplicate.country,
        source=kept.source,
        stage=max(kept.stage, duplicate.stage, key=lambda s: s.order),
        tags=sorted(set(kept.tags) | set(duplicate.tags)),
        notes="\n".join(part for part in (kept.notes, duplicate.notes) if part),
        notes_count=kept.notes_count + duplicate.notes_count,
        employee_count=kept.employee_count or duplicate.employee_count,
        has_website=kept.has_website or duplicate.has_website,
        has_phone=kept.has_phone or duplicate.has_phone,
        opted_out=kept.opted_out or duplicate.opted_out,
        last_activity_days=_min_optional(
            kept.last_activity_days, duplicate.last_activity_days
        ),
        source_metadata={**duplicate.source_metadata, **kept.source_metadata},
    )
    return merged


def _min_optional(a: Optional[int], b: Optional[int]) -> Optional[int]:
    values = [v for v in (a, b) if v is not None]
    return min(values) if values else None


def dedupe(leads: Sequence[Lead]) -> DedupeResult:
    """Collapse duplicate leads.

    The first record seen wins as the kept record, so the order of the input
    determines the survivor. Records are matched against every already-kept
    record, which means a chain (A matches B, B matches C) collapses only
    when A and C match directly - a conservative choice that avoids merging
    two businesses that merely share an intermediate record.
    """
    result = DedupeResult()
    kept: List[Lead] = []
    index: Dict[str, Lead] = {}

    for lead in leads:
        matched: Optional[Tuple[Lead, str]] = None

        for key in (lead.email_key, *_phone_keys(lead), _domain(lead)):
            if not key:
                continue
            candidate = index.get(key)
            if candidate is not None:
                reason = _match_reason(candidate, lead)
                if reason:
                    matched = (candidate, reason)
                    break

        if matched is None:
            kept.append(lead)
            for key in (lead.email_key, *_phone_keys(lead), _domain(lead)):
                if key and key not in index:
                    index[key] = lead
            continue

        existing, reason = matched
        result.duplicates.append((existing, lead, reason))
        merged = _merge(existing, lead)
        result.merged_count += 1

        # Replace the kept record in place and re-point the index at it.
        position = kept.index(existing)
        kept[position] = merged

        # Every index slot that pointed at the old record now points at the
        # merged one, so a later lead that matches on any of the old keys
        # still finds it.
        for key, value in list(index.items()):
            if value is existing:
                index[key] = merged
        for key in (merged.email_key, *_phone_keys(merged), _domain(merged)):
            if key:
                index[key] = merged

    result.unique = kept
    return result
