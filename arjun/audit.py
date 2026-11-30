"""Append-only audit trail.

Every action Arjun takes — snapshot, check, verdict, approval, halt,
resume, export, verify — is appended as one JSON object per line to
``audit.log`` inside the Arjun home directory. The log is never rewritten
by Arjun itself, so it can be diffed and inspected by hand.
"""
import json
import os
from datetime import datetime, timezone


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class AuditLog:
    def __init__(self, home: str):
        self.path = os.path.join(home, "audit.log")

    def record(self, event: str, **fields) -> dict:
        entry = {"ts": _now(), "event": event}
        entry.update(fields)
        with open(self.path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry, sort_keys=True) + "\n")
        return entry

    def read(self):
        if not os.path.exists(self.path):
            return []
        out = []
        with open(self.path, encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if line:
                    out.append(json.loads(line))
        return out
