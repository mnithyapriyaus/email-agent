"""Saved preferences: reply tone and sign-off name.

Stored in data/preferences.json ONLY when the user chooses to save them.
Nothing else is remembered between runs - no email text, no tasks, no drafts.
"""
import json
from pathlib import Path

PREFS_FILE = Path(__file__).resolve().parent.parent / "data" / "preferences.json"
DEFAULTS = {"tone": "friendly", "signature": ""}
TONES = ("formal", "friendly", "brief")


def load_prefs() -> dict:
    """Return saved preferences, or the defaults."""
    try:
        saved = json.loads(PREFS_FILE.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        saved = {}
    prefs = {**DEFAULTS, **{k: v for k, v in saved.items() if k in DEFAULTS}}
    if prefs["tone"] not in TONES:
        prefs["tone"] = DEFAULTS["tone"]
    return prefs


def save_prefs(tone: str | None = None, signature: str | None = None) -> dict:
    """Save only what the user chose. Signature is kept short and plain."""
    prefs = load_prefs()
    if tone is not None:
        if tone not in TONES:
            raise ValueError(f"tone must be one of {TONES}")
        prefs["tone"] = tone
    if signature is not None:
        prefs["signature"] = signature.strip()[:60]
    PREFS_FILE.parent.mkdir(parents=True, exist_ok=True)
    PREFS_FILE.write_text(json.dumps(prefs, indent=2), encoding="utf-8")
    return prefs


def reset_prefs() -> None:
    """Forget everything saved."""
    PREFS_FILE.unlink(missing_ok=True)
