"""TOOL: resolve_date - turns deadline words into a real calendar date.

This is plain Python, not AI, because dates must be exact and testable.
It works out relative words ("tomorrow", "this Friday") from the date the
EMAIL WAS SENT, not from today's date.

Rule: if the words are vague ("next week", "soon", "when you get a chance"),
return None. Never guess a date.
"""
from langsmith import traceable  # shows this step in LangSmith traces (does nothing when tracing is off)
import re
from datetime import date, datetime, timedelta
from typing import Optional

WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
MONTHS = {
    "jan": 1, "january": 1, "feb": 2, "february": 2, "mar": 3, "march": 3, "apr": 4, "april": 4,
    "may": 5, "jun": 6, "june": 6, "jul": 7, "july": 7, "aug": 8, "august": 8,
    "sep": 9, "sept": 9, "september": 9, "oct": 10, "october": 10,
    "nov": 11, "november": 11, "dec": 12, "december": 12,
}
MONTH_NAMES = "|".join(sorted(MONTHS, key=len, reverse=True))


def _sent_day(sent_at: Optional[str]) -> Optional[date]:
    """Turn the email's ISO sent time (2026-11-30T09:15) into a date."""
    if not sent_at:
        return None
    try:
        return datetime.fromisoformat(sent_at).date()
    except ValueError:
        return None


def _safe_date(year: int, month: int, day: int) -> Optional[date]:
    try:
        return date(year, month, day)
    except ValueError:  # e.g. 31 February
        return None


@traceable(run_type="tool", name="resolve_date")
def resolve_date(due_text: Optional[str], sent_at: Optional[str]) -> Optional[str]:
    """Return an ISO date 'YYYY-MM-DD' for the deadline words, or None.

    Examples (email sent Monday 2026-11-30):
        "by 10 December 2026" -> "2026-12-10"
        "tomorrow"            -> "2026-12-01"
        "this Friday"         -> "2026-12-04"
        "next Friday"         -> "2026-12-11"  (Friday of the following week)
        "next week"           -> None          (no exact day)
    """
    # --- 1. validate the input ---
    if not due_text or not isinstance(due_text, str):
        return None
    text = due_text.strip().lower()
    if not text or len(text) > 200:
        return None
    sent = _sent_day(sent_at)

    # --- 2. full ISO date: 2026-12-10 ---
    m = re.search(r"\b(\d{4})-(\d{1,2})-(\d{1,2})\b", text)
    if m:
        d = _safe_date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        return d.isoformat() if d else None

    # --- 3. "10 December 2026", "10th Dec" ---
    m = re.search(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+({MONTH_NAMES})\.?(?:,?\s+(\d{{4}}))?\b", text)
    if m:
        return _with_year(int(m.group(1)), MONTHS[m.group(2)], m.group(3), sent)

    # --- 4. "December 10, 2026", "Dec 10th" ---
    m = re.search(rf"\b({MONTH_NAMES})\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?(?:,?\s+(\d{{4}}))?\b", text)
    if m:
        return _with_year(int(m.group(2)), MONTHS[m.group(1)], m.group(3), sent)

    # Everything below is relative, so it needs the sent date.
    if sent is None:
        return None

    # --- 5. today / tonight / tomorrow ---
    if re.search(r"\b(today|tonight|end of (the )?day|eod)\b", text):
        return sent.isoformat()
    if re.search(r"\btomorrow\b", text):
        return (sent + timedelta(days=1)).isoformat()

    # --- 6. "in 3 days" ---
    m = re.search(r"\bin (\d{1,2}) days?\b", text)
    if m:
        return (sent + timedelta(days=int(m.group(1)))).isoformat()

    # --- 7. weekdays: "this Friday", "next Friday", "on Friday", "Friday" ---
    m = re.search(r"\b(this|next|on|by|before|until)?\s*(" + "|".join(WEEKDAYS) + r")\b", text)
    if m:
        target = WEEKDAYS.index(m.group(2))
        days_ahead = (target - sent.weekday()) % 7  # 0 = same weekday as sent
        if m.group(1) == "next":
            # "next Friday" = the Friday in the following week (Monday-start weeks)
            start_of_next_week = sent + timedelta(days=7 - sent.weekday())
            return (start_of_next_week + timedelta(days=target)).isoformat()
        return (sent + timedelta(days=days_ahead)).isoformat()

    # --- 8. anything else is too vague: do not guess ---
    return None


def _with_year(day: int, month: int, year_text: Optional[str], sent: Optional[date]) -> Optional[str]:
    """Use the written year, or else the sent year (rolling into next year if the date already passed)."""
    if year_text:
        d = _safe_date(int(year_text), month, day)
        return d.isoformat() if d else None
    if sent is None:
        return None
    d = _safe_date(sent.year, month, day)
    if d and d < sent:
        d = _safe_date(sent.year + 1, month, day)
    return d.isoformat() if d else None
