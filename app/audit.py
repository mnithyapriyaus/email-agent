"""Audit log: one line of JSON per human decision, saved in data/audit_log.jsonl.

Only decisions and metadata are stored - never the email body or personal data.
"""
import json
from datetime import datetime
from pathlib import Path

AUDIT_FILE = Path(__file__).resolve().parent.parent / "data" / "audit_log.jsonl"


def log_decision(kind: str, email_file: str, decision: str, details: dict | None = None) -> None:
    AUDIT_FILE.parent.mkdir(parents=True, exist_ok=True)
    entry = {
        "time": datetime.now().isoformat(timespec="seconds"),
        "kind": kind,            # e.g. "guard_override"
        "email": email_file,     # file name only
        "decision": decision,    # e.g. "stop" or "restricted"
        "details": details or {},
    }
    with open(AUDIT_FILE, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry) + "\n")
