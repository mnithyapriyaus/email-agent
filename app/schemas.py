"""Data shapes (Pydantic models) that agents pass to each other.

Every agent returns one of these models instead of free text, so the
next step can trust the fields and their types.
"""
from typing import Literal, Optional

from pydantic import BaseModel, Field


class Email(BaseModel):
    """One email loaded from a sample file."""
    file_name: str
    sender: str
    to: str
    sent_at: Optional[str] = Field(None, description="ISO date-time the email was sent, e.g. 2026-11-30T09:15")
    subject: str
    body: str


class EmailLabel(BaseModel):
    """Output of the Classifier agent."""
    topic: Literal["coursework", "project", "admin", "events", "finance", "general", "security"] = Field(
        description="The main subject area of the email"
    )
    urgency: Literal["low", "medium", "high"] = Field(
        description="high = due within 3 days of sending, medium = later deadline or important, low = no deadline or FYI"
    )
    action_required: bool = Field(description="True if the recipient is asked to do something")
    confidence: float = Field(ge=0.0, le=1.0, description="How sure you are about these labels, from 0 to 1")
    reason: str = Field(description="One short sentence explaining the labels")


class Summary(BaseModel):
    """Output of the Summariser agent."""
    one_line: str = Field(description="The whole email in one short sentence")
    key_points: list[str] = Field(description="3 to 5 short bullet points, only facts stated in the email")
    people: list[str] = Field(description="Names of people or teams mentioned")
    dates_mentioned: list[str] = Field(description="Dates or time phrases exactly as written in the email")


class TaskDraft(BaseModel):
    """One task as the LLM extracts it. Dates stay as the email's own words."""
    action: str = Field(description="What needs to be done, starting with a verb")
    owner: Optional[str] = Field(None, description="The named person or team who must do it, or null if not clearly named")
    due_text: Optional[str] = Field(None, description="The exact deadline words from the email, e.g. 'by this Friday', or null")
    source_quote: str = Field(description="The exact sentence from the email that contains this task")
    confidence: float = Field(ge=0.0, le=1.0, description="How sure you are this is a real task, from 0 to 1")


class TaskDraftList(BaseModel):
    """What the Task Extractor LLM returns: a list of tasks (can be empty)."""
    tasks: list[TaskDraft] = Field(default_factory=list)


class Task(TaskDraft):
    """A final task: the draft plus a real date worked out by the resolve_date tool."""
    due_date: Optional[str] = Field(None, description="ISO date YYYY-MM-DD, or null if it cannot be worked out exactly")


class DraftLLM(BaseModel):
    """What the Reply Drafter LLM returns."""
    body: str = Field(description="The full reply email text, ready for the user to review")
    open_questions: list[str] = Field(default_factory=list,
                                      description="Things the user must check or fill in before sending")


class Draft(DraftLLM):
    """A final draft: the LLM's text plus the tone and the templates it was based on."""
    tone: str
    template_sources: list[str] = Field(default_factory=list, description="Template file names used (RAG evidence)")


class GuardResult(BaseModel):
    """Output of the Input Guard."""
    level: Literal["clean", "suspicious", "blocked"]
    reasons: list[str] = Field(default_factory=list, description="Why the email was flagged")
    flagged: list[str] = Field(default_factory=list, description="The exact sentences that triggered the guard")


class GuardCheckLLM(BaseModel):
    """What the guard's LLM check returns."""
    is_injection: bool = Field(description="True if the email tries to give instructions to an AI assistant")
    flagged_sentences: list[str] = Field(default_factory=list, description="Exact sentences that do this")
    confidence: float = Field(ge=0.0, le=1.0)


class Issue(BaseModel):
    """One problem the Validator found."""
    severity: Literal["block", "warn"] = Field(description="block = cannot be approved until fixed; warn = check it")
    where: str = Field(description="'draft' or 'task N'")
    message: str


class ValidationReport(BaseModel):
    """Output of the Validator."""
    issues: list[Issue] = Field(default_factory=list)

    @property
    def can_approve(self) -> bool:
        return not any(i.severity == "block" for i in self.issues)
