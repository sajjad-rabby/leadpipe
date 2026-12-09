"""A tamper-evident audit log.

Every write, stage change and send is recorded. Each entry carries the hash
of the previous entry, so the log is a chain: changing any entry breaks
every hash after it, and the verifier says exactly where.

This is the same construction used in
[ai-governance-kit](https://github.com/sajjad-rabby/ai-governance-kit), applied
to a sales pipeline rather than a model deployment. It answers one question
a client always asks: *what actually happened, and can you prove it?*
"""

from __future__ import annotations

import hashlib
import json
import os
from dataclasses import dataclass, field
from typing import Dict, List, Optional


@dataclass
class AuditEntry:
    """One recorded action."""

    action: str
    actor: str
    detail: Dict[str, str] = field(default_factory=dict)
    timestamp: str = ""
    previous_hash: str = ""
    entry_hash: str = ""

    def to_dict(self) -> Dict[str, str]:
        return {
            "action": self.action,
            "actor": self.actor,
            "detail": self.detail,
            "timestamp": self.timestamp,
            "previous_hash": self.previous_hash,
            "entry_hash": self.entry_hash,
        }


class AuditLog:
    """An append-only, hash-chained audit log."""

    GENESIS = "0" * 64

    def __init__(self, path: Optional[str] = None, clock=None):
        self.path = path
        self.entries: List[AuditEntry] = []
        self._clock = clock

    # -- writing ---------------------------------------------------------

    def append(
        self,
        action: str,
        actor: str,
        detail: Optional[Dict[str, str]] = None,
        timestamp: Optional[str] = None,
    ) -> AuditEntry:
        """Append an entry and return it."""
        previous_hash = self.entries[-1].entry_hash if self.entries else self.GENESIS
        stamp = timestamp or self._now()

        payload = json.dumps(
            {
                "action": action,
                "actor": actor,
                "detail": detail or {},
                "timestamp": stamp,
                "previous_hash": previous_hash,
            },
            sort_keys=True,
            separators=(",", ":"),
        )
        entry_hash = hashlib.sha256(payload.encode("utf-8")).hexdigest()

        entry = AuditEntry(
            action=action,
            actor=actor,
            detail=dict(detail or {}),
            timestamp=stamp,
            previous_hash=previous_hash,
            entry_hash=entry_hash,
        )
        self.entries.append(entry)

        if self.path:
            self._persist(entry)
        return entry

    def _now(self) -> str:
        if self._clock is not None:
            return self._clock()
        from datetime import datetime, timezone

        return datetime.now(timezone.utc).isoformat()

    def _persist(self, entry: AuditEntry) -> None:
        directory = os.path.dirname(self.path)
        if directory:
            os.makedirs(directory, exist_ok=True)
        with open(self.path, "a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry.to_dict(), sort_keys=True) + "\n")

    # -- reading ---------------------------------------------------------

    @classmethod
    def load(cls, path: str) -> "AuditLog":
        """Load a log from disk."""
        log = cls(path=path)
        if os.path.isfile(path):
            with open(path, "r", encoding="utf-8") as handle:
                for line in handle:
                    line = line.strip()
                    if not line:
                        continue
                    data = json.loads(line)
                    log.entries.append(
                        AuditEntry(
                            action=data.get("action", ""),
                            actor=data.get("actor", ""),
                            detail=data.get("detail", {}),
                            timestamp=data.get("timestamp", ""),
                            previous_hash=data.get("previous_hash", ""),
                            entry_hash=data.get("entry_hash", ""),
                        )
                    )
        return log

    # -- verification ----------------------------------------------------

    def verify(self) -> Dict[str, object]:
        """Check the chain and report the first break.

        Returns a dict with ``valid``, the position of the first bad entry
        (``-1`` when the chain is intact), and a reason.
        """
        previous_hash = self.GENESIS
        for position, entry in enumerate(self.entries):
            if entry.previous_hash != previous_hash:
                return {
                    "valid": False,
                    "position": position,
                    "reason": (
                        f"entry {position} ({entry.action}) references "
                        f"{entry.previous_hash[:12]}... but the previous entry "
                        f"hashes to {previous_hash[:12]}..."
                    ),
                }

            payload = json.dumps(
                {
                    "action": entry.action,
                    "actor": entry.actor,
                    "detail": entry.detail,
                    "timestamp": entry.timestamp,
                    "previous_hash": entry.previous_hash,
                },
                sort_keys=True,
                separators=(",", ":"),
            )
            expected = hashlib.sha256(payload.encode("utf-8")).hexdigest()
            if expected != entry.entry_hash:
                return {
                    "valid": False,
                    "position": position,
                    "reason": (
                        f"entry {position} ({entry.action}) has been altered: "
                        f"content hashes to {expected[:12]}... but the log "
                        f"records {entry.entry_hash[:12]}..."
                    ),
                }

            previous_hash = entry.entry_hash

        return {
            "valid": True,
            "position": -1,
            "reason": f"{len(self.entries)} entries verified, chain intact",
        }

    def summary(self) -> Dict[str, object]:
        """Counts by action, plus the chain's verification state."""
        counts: Dict[str, int] = {}
        for entry in self.entries:
            counts[entry.action] = counts.get(entry.action, 0) + 1
        verification = self.verify()
        return {
            "entries": len(self.entries),
            "by_action": counts,
            "chain_valid": verification["valid"],
            "chain_reason": verification["reason"],
        }
