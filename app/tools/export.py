"""TOOL: export approved tasks to CSV (spreadsheets) or .ics (calendars).

Only called AFTER a human approves - the app never exports anything on its own.
"""
import csv
import io
from datetime import date, datetime, timedelta, timezone

from app.schemas import Task


def tasks_to_csv(tasks: list[Task]) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["action", "owner", "due_date", "deadline_words", "source_quote"])
    for t in tasks:
        writer.writerow([t.action, t.owner or "", t.due_date or "", t.due_text or "", t.source_quote])
    return buffer.getvalue()


def _ics_escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def tasks_to_ics(tasks: list[Task]) -> str:
    """One all-day calendar entry per task that has an exact due date. Tasks without a date are skipped."""
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//email-agent//capstone//EN"]
    for n, t in enumerate(tasks):
        if not t.due_date:
            continue
        day = date.fromisoformat(t.due_date)
        lines += [
            "BEGIN:VEVENT",
            f"UID:task-{n}-{t.due_date}@email-agent",
            f"DTSTAMP:{stamp}",
            f"DTSTART;VALUE=DATE:{day.strftime('%Y%m%d')}",
            f"DTEND;VALUE=DATE:{(day + timedelta(days=1)).strftime('%Y%m%d')}",
            f"SUMMARY:{_ics_escape('Due: ' + t.action)}",
            f"DESCRIPTION:{_ics_escape('Owner: ' + (t.owner or 'not named') + ' | From email: ' + t.source_quote)}",
            "END:VEVENT",
        ]
    lines.append("END:VCALENDAR")
    return "\r\n".join(lines) + "\r\n"
