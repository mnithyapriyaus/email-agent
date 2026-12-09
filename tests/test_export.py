"""Tests for exports and for reading real .eml files. No API quota used."""
from email.message import EmailMessage

from app.email_loader import parse_date, parse_eml_bytes
from app.schemas import Task
from app.tools.export import tasks_to_csv, tasks_to_ics

TASKS = [
    Task(action="Submit the report, with code", owner="Daniel", due_text="by 10 December 2026",
         source_quote="Submit it.", confidence=1, due_date="2026-12-10"),
    Task(action="Share notes", owner=None, due_text=None, source_quote="Share notes.", confidence=1, due_date=None),
]


def test_csv_has_header_and_one_row_per_task():
    lines = tasks_to_csv(TASKS).strip().splitlines()
    assert lines[0].startswith("action,owner,due_date")
    assert len(lines) == 3
    assert '"Submit the report, with code"' in lines[1]  # commas are quoted safely


def test_ics_has_one_event_per_dated_task():
    ics = tasks_to_ics(TASKS)
    assert ics.startswith("BEGIN:VCALENDAR") and ics.strip().endswith("END:VCALENDAR")
    assert ics.count("BEGIN:VEVENT") == 1                 # the undated task is skipped
    assert "DTSTART;VALUE=DATE:20261210" in ics
    assert "Submit the report\\, with code" in ics        # commas escaped for calendars


def test_parse_date_formats():
    assert parse_date("Mon, 30 Nov 2026 09:15") == "2026-11-30T09:15"
    assert parse_date("Mon, 30 Nov 2026 09:15:00 -0500") == "2026-11-30T09:15"
    assert parse_date("not a date") is None


def test_eml_file_uses_text_and_lists_attachments_without_opening():
    m = EmailMessage()
    m["From"], m["To"], m["Subject"] = "A <a@example.edu>", "B <b@example.edu>", "Docs"
    m["Date"] = "Tue, 01 Dec 2026 10:00:00 +0000"
    m.set_content("Please upload the form by Friday.")
    m.add_attachment(b"%PDF secret", maintype="application", subtype="pdf", filename="bank_form.pdf")
    email = parse_eml_bytes(bytes(m), "test.eml")
    assert email.sent_at == "2026-12-01T10:00"
    assert "upload the form" in email.body
    assert "bank_form.pdf" in email.body and "secret" not in email.body
