"""Reply Drafter agent: writes a reply using the email, its tasks and retrieved templates (RAG).

How it works:
  1. retrieve()  - RAG: find the 2 reply templates closest to this email
  2. the LLM     - writes the reply in the chosen tone, guided by those templates
  3. we attach the template file names to the draft, so the user can see the evidence
"""
from datetime import date
from pathlib import Path
from typing import Optional

from app.llm import get_llm, structured
from app.rag.retrieve import retrieve
from app.schemas import Draft, DraftLLM, Email, Summary, Task
from app.tools.thread import latest_message

PROMPT = (Path(__file__).parent.parent / "prompts" / "drafter.txt").read_text(encoding="utf-8")
TONES = ("formal", "friendly", "brief")


def first_name(address: str) -> str:
    """'Dr. Elena García <elena.garcia@example.edu>' -> 'Elena'; 'All Students <...>' -> 'All Students'."""
    name = address.split("<")[0].strip().strip('"') or address
    words = [w for w in name.split() if w.rstrip(".").lower() not in ("dr", "prof", "mr", "mrs", "ms")]
    if not words:
        return name
    # Group addresses (teams, offices) keep their full name
    if any(w.lower() in ("all", "team", "office", "committee", "staff", "students", "department") for w in words):
        return " ".join(words)
    return words[0]


def human_date(iso: str | None) -> str:
    """'2026-12-04' -> 'Friday, 4 December 2026'. Dates in emails should be written in words."""
    if not iso:
        return "no exact date"
    d = date.fromisoformat(iso)
    return f"{d.strftime('%A')}, {d.day} {d.strftime('%B %Y')}"


def _format_tasks(tasks: list[Task]) -> str:
    if not tasks:
        return "   (no tasks found)"
    return "\n".join(f"   - {t.action} (owner: {t.owner or 'unknown'}, due: {human_date(t.due_date)})"
                     for t in tasks)


def _format_templates(hits: list[dict]) -> str:
    if not hits:
        return "   (no matching template - write a short, polite reply)"
    return "\n\n".join(f"   [{h['source']}] {h['title']}\n{h['body']}" for h in hits)


def signoff_for(email: Email, signature: str = "") -> str:
    """The sign-off line: the saved signature if there is one, else the recipient's first name."""
    return signature.strip() or first_name(email.to)


def draft_reply(email: Email, summary: Optional[Summary], tasks: list[Task],
                tone: str = "friendly", llm=None, retriever=retrieve, signature: str = "") -> Draft:
    """Write a draft reply. `retriever` and `llm` can be swapped for fakes in tests."""
    if tone not in TONES:
        raise ValueError(f"tone must be one of {TONES}, got {tone!r}")
    llm = llm or get_llm()

    # 1. RAG: search with the subject + summary (short and focused)
    query = f"{email.subject}. {summary.one_line if summary else ''}"
    hits = retriever(query, k=2)

    # 2. Ask the LLM for the draft
    prompt = PROMPT.format(
        writer=first_name(email.to),       # the user, who will send the reply
        signoff=signoff_for(email, signature),
        addressee=first_name(email.sender),  # the person who wrote the email
        recipient=email.to,
        sender=email.sender,
        tone=tone,
        tasks=_format_tasks(tasks),
        templates=_format_templates(hits),
        sent_at=email.sent_at or "unknown",
        subject=email.subject,
        body=latest_message(email.body),
    )
    result = structured(llm, DraftLLM).invoke(prompt)

    # 3. Attach the evidence: which templates guided this draft
    return Draft(**result.model_dump(), tone=tone, template_sources=[h["source"] for h in hits])
