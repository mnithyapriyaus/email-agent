"""Read a sample email file and turn it into an Email object.

Expected file layout:
    From: ...
    To: ...
    Date: Mon, 30 Nov 2026 09:15
    Subject: ...
    <blank line>
    body text...
"""
from datetime import datetime
from email import message_from_bytes, policy
from email.utils import parsedate_to_datetime
from pathlib import Path

from app.schemas import Email

MAX_BODY_CHARS = 8000  # very long emails are cut so they don't overload the model


def parse_email_text(text: str, file_name: str = "pasted") -> Email:
    """Split raw email text into headers and body."""
    header_part, _, body = text.strip().partition("\n\n")
    headers = {}
    for line in header_part.splitlines():
        if ":" in line:
            key, _, value = line.partition(":")
            headers[key.strip().lower()] = value.strip()

    return Email(
        file_name=file_name,
        sender=headers.get("from", "unknown"),
        to=headers.get("to", "unknown"),
        sent_at=parse_date(headers.get("date")),
        subject=headers.get("subject", "(no subject)"),
        body=body.strip()[:MAX_BODY_CHARS],
    )


def parse_date(text):
    """'Mon, 30 Nov 2026 09:15' or a full email date like 'Mon, 30 Nov 2026 09:15:00 -0500' -> ISO, else None."""
    if not text:
        return None
    try:
        return datetime.strptime(text.strip(), "%a, %d %b %Y %H:%M").isoformat(timespec="minutes")
    except ValueError:
        pass
    try:
        return parsedate_to_datetime(text).replace(tzinfo=None).isoformat(timespec="minutes")
    except (TypeError, ValueError, IndexError):
        return None  # unknown date format: leave it empty rather than guess


def parse_eml_bytes(data: bytes, file_name: str = "uploaded.eml") -> Email:
    """Read a real .eml file (as saved by Outlook, Gmail, Thunderbird). Uses only the plain-text part.
    Attachments are never opened - only their names are listed."""
    msg = message_from_bytes(data, policy=policy.default)
    part = msg.get_body(preferencelist=("plain",))
    body = part.get_content() if part else ""
    attachments = [a.get_filename() for a in msg.iter_attachments() if a.get_filename()]
    if attachments:
        body += "\n\n[Attachments, not opened: " + ", ".join(attachments) + "]"
    return Email(
        file_name=file_name,
        sender=str(msg.get("From", "unknown")),
        to=str(msg.get("To", "unknown")),
        sent_at=parse_date(msg.get("Date")),
        subject=str(msg.get("Subject", "(no subject)")),
        body=body.strip()[:MAX_BODY_CHARS],
    )


def load_email(path: Path) -> Email:
    """Load one .txt email file."""
    return parse_email_text(path.read_text(encoding="utf-8"), file_name=path.name)


def load_all_emails(folder: Path) -> list[Email]:
    """Load every .txt email in a folder, sorted by file name."""
    return [load_email(p) for p in sorted(folder.glob("*.txt"))]
