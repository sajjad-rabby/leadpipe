"""Tests for the tamper-evident audit log."""

import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from leadpipe.audit import AuditLog  # noqa: E402


class FixedClock:
    """A deterministic clock, so hashes are reproducible in tests."""

    def __init__(self):
        self.tick = 0

    def __call__(self) -> str:
        self.tick += 1
        return f"2026-01-01T00:00:{self.tick:02d}Z"


class AuditLogTests(unittest.TestCase):
    def test_append_returns_an_entry(self):
        log = AuditLog(clock=FixedClock())
        entry = log.append("created", "agent", {"lead": "abc"})
        self.assertEqual(entry.action, "created")
        self.assertEqual(entry.actor, "agent")
        self.assertTrue(entry.entry_hash)

    def test_first_entry_links_to_genesis(self):
        log = AuditLog(clock=FixedClock())
        entry = log.append("created", "agent")
        self.assertEqual(entry.previous_hash, AuditLog.GENESIS)

    def test_chain_links_entries(self):
        log = AuditLog(clock=FixedClock())
        first = log.append("created", "agent")
        second = log.append("updated", "agent")
        self.assertEqual(second.previous_hash, first.entry_hash)

    def test_verify_passes_for_an_untouched_log(self):
        log = AuditLog(clock=FixedClock())
        log.append("created", "agent")
        log.append("updated", "agent")
        result = log.verify()
        self.assertTrue(result["valid"])
        self.assertEqual(result["position"], -1)

    def test_verify_detects_a_tampered_entry(self):
        log = AuditLog(clock=FixedClock())
        log.append("created", "agent")
        log.append("updated", "agent")
        log.entries[0].detail = {"tampered": "yes"}
        result = log.verify()
        self.assertFalse(result["valid"])
        self.assertEqual(result["position"], 0)
        self.assertIn("altered", result["reason"])

    def test_verify_detects_a_broken_link(self):
        log = AuditLog(clock=FixedClock())
        log.append("created", "agent")
        log.append("updated", "agent")
        log.entries[1].previous_hash = "f" * 64
        result = log.verify()
        self.assertFalse(result["valid"])
        self.assertEqual(result["position"], 1)

    def test_verify_detects_a_deleted_entry(self):
        log = AuditLog(clock=FixedClock())
        log.append("created", "agent")
        log.append("updated", "agent")
        log.append("closed", "agent")
        del log.entries[1]
        result = log.verify()
        self.assertFalse(result["valid"])

    def test_summary_counts_by_action(self):
        log = AuditLog(clock=FixedClock())
        log.append("created", "agent")
        log.append("created", "agent")
        log.append("updated", "agent")
        summary = log.summary()
        self.assertEqual(summary["entries"], 3)
        self.assertEqual(summary["by_action"]["created"], 2)
        self.assertTrue(summary["chain_valid"])


class PersistenceTests(unittest.TestCase):
    def test_entries_are_written_to_disk(self):
        directory = tempfile.mkdtemp(prefix="leadpipe-test-")
        path = os.path.join(directory, "audit.jsonl")
        log = AuditLog(path=path, clock=FixedClock())
        log.append("created", "agent")
        log.append("updated", "agent")
        self.assertTrue(os.path.isfile(path))
        with open(path, encoding="utf-8") as handle:
            lines = [line for line in handle.read().splitlines() if line.strip()]
        self.assertEqual(len(lines), 2)

    def test_loaded_log_verifies(self):
        directory = tempfile.mkdtemp(prefix="leadpipe-test-")
        path = os.path.join(directory, "audit.jsonl")
        log = AuditLog(path=path, clock=FixedClock())
        log.append("created", "agent")
        log.append("updated", "agent")

        loaded = AuditLog.load(path)
        self.assertEqual(len(loaded.entries), 2)
        self.assertTrue(loaded.verify()["valid"])

    def test_load_of_a_missing_file_is_empty(self):
        directory = tempfile.mkdtemp(prefix="leadpipe-test-")
        log = AuditLog.load(os.path.join(directory, "nope.jsonl"))
        self.assertEqual(log.entries, [])
        self.assertTrue(log.verify()["valid"])


if __name__ == "__main__":
    unittest.main()
