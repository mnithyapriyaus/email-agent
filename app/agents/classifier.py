"""Classifier agent: labels an email by topic, urgency and whether action is needed."""
from pathlib import Path

from app.llm import get_llm, structured
from app.schemas import Email, EmailLabel

PROMPT = (Path(__file__).parent.parent / "prompts" / "classifier.txt").read_text(encoding="utf-8")


def classify(email: Email, llm=None) -> EmailLabel:
    """Ask Gemini to fill in an EmailLabel for this email.

    `llm` can be swapped for a fake model in tests.
    """
    llm = llm or get_llm()
    # with_structured_output makes Gemini answer in the EmailLabel shape,
    # and Pydantic checks every field (types, allowed values, 0-1 range).
    structured_llm = structured(llm, EmailLabel)
    prompt = PROMPT.format(
        sent_at=email.sent_at or "unknown",
        sender=email.sender,
        to=email.to,
        subject=email.subject,
        body=email.body,
    )
    return structured_llm.invoke(prompt)
