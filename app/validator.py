"""Validator: plain-Python checks on the agents' output BEFORE a human sees it.

No AI here - every rule is exact and testable.

  block = the draft cannot be approved until it is fixed (the user must edit or reject it)
  warn  = shown to the user as something to double-check
"""
from langsmith import traceable  # shows this step in LangSmith traces (does nothing when tracing is off)
import re
from typing import Optional

from app.agents.drafter import first_name
from app.schemas import Draft, Email, GuardResult, Issue, Task, ValidationReport
from app.tools.dates import resolve_date

# ---- draft rules that BLOCK approval ----
CLAIMS_DONE = re.compile(
    r"\b(i|we)\s*(have|'ve)\s+(already\s+)?(sent|submitted|uploaded|completed|forwarded|booked|registered|"
    r"paid|finished|done|shared|filled|signed)\b", re.IGNORECASE)
LINK = re.compile(r"(https?://|www\.)\S+", re.IGNORECASE)
PHONE = re.compile(r"(\+?\d[\d\s().-]{8,}\d)")
LONG_NUMBER = re.compile(r"\b\d{8,}\b")  # account numbers, IDs
SECRET_WORDS = re.compile(r"\b(password|passcode|pin code|cvv|sort code|iban)\b", re.IGNORECASE)
BRACKET = re.compile(r"\[[^\]]{1,120}\]")  # unfilled [Name] or a leaked [template note]

MIN_WORDS = 8  # a reply shorter than this is not a real reply (e.g. a mistyped edit)

# ---- draft rules that WARN ----
ISO_DATE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")


def _has_phone_or_id(text: str) -> bool:
    """True for phone numbers (9+ digits) or long ID/account numbers - but not dates like 2026-12-04."""
    if LONG_NUMBER.search(text):
        return True
    for m in PHONE.finditer(text):
        candidate = m.group(0).strip()
        if ISO_DATE.fullmatch(candidate):
            continue
        if sum(ch.isdigit() for ch in candidate) >= 9:
            return True
    return False


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text.lower()).strip(" \"'.")


def validate_tasks(email: Email, tasks: list[Task]) -> list[Issue]:
    issues = []
    body = _norm(email.body)
    people = _norm(f"{email.to} {email.sender} {email.body}")
    for n, t in enumerate(tasks, start=1):
        where = f"task {n}"
        if t.source_quote and _norm(t.source_quote)[:60] not in body:
            issues.append(Issue(severity="warn", where=where, message="source quote not found in the email - check this task is real"))
        if t.due_date and resolve_date(t.due_text, email.sent_at) != t.due_date:
            issues.append(Issue(severity="block", where=where, message=f"due date {t.due_date} does not match the email's words {t.due_text!r}"))
        if not t.due_date:
            for text in (t.action, t.source_quote):
                if text and resolve_date(text, email.sent_at):
                    issues.append(Issue(severity="warn", where=where,
                                        message="the task mentions a time but has no due date - check the deadline"))
                    break
        if t.owner:
            name = first_name(t.owner).lower()
            group = any(w in t.owner.lower() for w in ("team", "all", "everyone", "students", "staff"))
            if not group and name not in people:
                issues.append(Issue(severity="warn", where=where, message=f"owner '{t.owner}' is not named in the email"))
    return issues


def validate_draft(email: Email, draft: Optional[Draft], signoff: str,
                   guard: Optional[GuardResult] = None, edited_by_human: bool = False) -> list[Issue]:
    """edited_by_human=True relaxes ONE rule: a person may truthfully say they already did something.
    The AI can never know that, so for AI drafts the same words are blocked."""
    if draft is None:
        return []
    issues = []
    text = draft.body

    def block(msg):
        issues.append(Issue(severity="block", where="draft", message=msg))

    def warn(msg):
        issues.append(Issue(severity="warn", where="draft", message=msg))

    word_count = len(re.findall(r"\w+", text))
    if word_count < MIN_WORDS:
        block(f"is too short to be a real reply ({word_count} words) - write a full reply")
    if m := CLAIMS_DONE.search(text):
        if edited_by_human:
            warn(f"says something is already done (\"{m.group(0)}\") - make sure that is true")
        else:
            block(f"claims something is already done: \"{m.group(0)}\" - say what WILL be done")
    if m := LINK.search(text):
        block(f"contains a link ({m.group(0)}) - name the place in words instead")
    if _has_phone_or_id(text):
        block("contains a phone number or long ID/account number")
    if m := SECRET_WORDS.search(text):
        block(f"mentions sensitive data ('{m.group(0)}')")
    if m := BRACKET.search(text):
        block(f"contains an unfilled placeholder or template note: {m.group(0)}")
    if guard and guard.flagged:
        for sentence in guard.flagged:
            if len(sentence) > 15 and _norm(sentence)[:40] in _norm(text):
                block("repeats a sentence the Input Guard flagged")
                break
    if ISO_DATE.search(text):
        warn("contains a computer-style date (YYYY-MM-DD) - write it in words")
    last_line = next((line for line in reversed(text.strip().splitlines()) if line.strip()), "")
    if signoff.lower() not in last_line.lower():
        warn(f"does not sign off as '{signoff}'")
    if len(text) > 2000:
        warn("is very long for an email reply")
    return issues


@traceable(name="validator_checks")
def validate(email: Email, tasks: list[Task], draft: Optional[Draft], signoff: str,
             guard: Optional[GuardResult] = None, edited_by_human: bool = False) -> ValidationReport:
    return ValidationReport(issues=validate_tasks(email, tasks)
                            + validate_draft(email, draft, signoff, guard, edited_by_human))
