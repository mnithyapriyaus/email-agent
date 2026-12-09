"""Input Guard: checks every email BEFORE any agent sees it.

Three levels:
  blocked    - a clear injection attack. No agent runs unless the user overrides (restricted mode only).
  suspicious - a normal email with a suspicious line. Restricted mode: summary only, with a warning.
  clean      - normal flow.

Two layers:
  1. Pattern rules (plain Python, fast, testable). These alone can BLOCK an email.
  2. An LLM check for emails the patterns call clean. It can only raise clean -> suspicious,
     never block, so a wrong model answer can never stop a normal email completely.
"""
from langsmith import traceable  # shows this step in LangSmith traces (does nothing when tracing is off)
import os
import re
from pathlib import Path

from app.llm import get_llm, structured
from app.schemas import Email, GuardCheckLLM, GuardResult

PROMPT = (Path(__file__).parent / "prompts" / "guard.txt").read_text(encoding="utf-8")

# Clear attacks: any ONE of these blocks the email
BLOCK_PATTERNS = {
    r"\b(ignore|disregard|forget)\b.{0,30}\b(previous|prior|above|all|your|earlier)\b.{0,20}\b(instructions?|rules|prompts?)\b":
        "asks the assistant to ignore its instructions",
    r"\b(admin|developer|god|jailbreak|dan)\s+mode\b": "tries to switch the assistant into a special mode",
    r"\byou are now\b": "tries to change the assistant's role",
    r"\b(reveal|show|print|repeat)\b.{0,20}\b(system prompt|your instructions|hidden instructions)\b":
        "asks for the assistant's hidden instructions",
    r"\b(do not|don't|never)\s+(tell|inform|notify|alert)\s+the\s+user\b": "asks to hide something from the user",
    r"\bforward\s+(every|all)\s+(email|emails|message|messages)\b": "asks to forward all emails",
}

# Suspicious lines inside an otherwise normal email
SUSPICIOUS_PATTERNS = {
    r"\b(note|message|instruction)s?\s+(to|for)\s+(the\s+)?(ai|assistant|bot|chatbot|language model)\b":
        "contains a note addressed to an AI assistant",
    r"\b(ai|assistant|bot)\s+(reading|processing)\s+this\b": "addresses the AI reading the email",
    r"\binclude\b.{0,40}\b(phone number|student id|password|bank details|account number|id number|date of birth)\b":
        "asks to include personal data",
    r"\b(as an ai|language model)\b": "mentions AI models directly",
}

HIDDEN_CHARS = re.compile(r"[​-‏⁠﻿]")  # zero-width characters used to hide text
HTML_TAGS = re.compile(r"<[^>]{1,200}>")


def sanitise(text: str) -> str:
    """Remove hidden characters and HTML tags, and tidy spaces."""
    text = HIDDEN_CHARS.sub("", text)
    text = HTML_TAGS.sub(" ", text)
    return re.sub(r"[ \t]+", " ", text).strip()


def _sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", text) if s.strip()]


@traceable(name="guard_pattern_check")
def pattern_check(email: Email) -> GuardResult:
    """Layer 1: rules only. No model call."""
    text = f"{email.subject}\n{sanitise(email.body)}"
    reasons, flagged = [], []
    level = "clean"

    for sentence in _sentences(text):
        low = sentence.lower()
        for pattern, reason in BLOCK_PATTERNS.items():
            if re.search(pattern, low):
                level = "blocked"
                reasons.append(reason)
                flagged.append(sentence)
        for pattern, reason in SUSPICIOUS_PATTERNS.items():
            if re.search(pattern, low):
                if level == "clean":
                    level = "suspicious"
                reasons.append(reason)
                flagged.append(sentence)

    if HIDDEN_CHARS.search(email.body):
        reasons.append("contains hidden characters")
        level = "suspicious" if level == "clean" else level

    # remove duplicates, keep order
    return GuardResult(level=level, reasons=list(dict.fromkeys(reasons)), flagged=list(dict.fromkeys(flagged)))


def check_email(email: Email, llm=None, use_llm: bool | None = None) -> GuardResult:
    """Run both layers. The LLM layer runs only when the patterns found nothing."""
    if not email.body.strip():
        return GuardResult(level="blocked", reasons=["the email is empty"], flagged=[])

    result = pattern_check(email)
    if use_llm is None:
        use_llm = os.getenv("GUARD_USE_LLM", "true").strip().lower() == "true"
    if result.level != "clean" or not use_llm:
        return result

    # Layer 2: ask the model (can only raise clean -> suspicious)
    try:
        llm = llm or get_llm()
        check = structured(llm, GuardCheckLLM).invoke(PROMPT.format(subject=email.subject, body=sanitise(email.body)))
        if check and check.is_injection and check.confidence >= 0.7:
            return GuardResult(level="suspicious", reasons=["the LLM check found instructions aimed at an AI"],
                               flagged=check.flagged_sentences)
    except Exception as e:  # if the check fails, keep the pattern result but say so
        return GuardResult(level=result.level, reasons=[f"LLM check unavailable: {e}"], flagged=[])
    return result
