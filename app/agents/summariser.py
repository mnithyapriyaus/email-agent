"""Summariser agent: key points, people and dates of one email."""
from pathlib import Path

from app.llm import get_llm, structured
from app.schemas import Email, Summary

PROMPT = (Path(__file__).parent.parent / "prompts" / "summariser.txt").read_text(encoding="utf-8")


def summarise(email: Email, llm=None) -> Summary:
    """Ask the model to fill in a Summary for this email."""
    llm = llm or get_llm()
    prompt = PROMPT.format(
        sent_at=email.sent_at or "unknown",
        sender=email.sender,
        to=email.to,
        subject=email.subject,
        body=email.body,
    )
    return structured(llm, Summary).invoke(prompt)
