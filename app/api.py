"""Step 10: the Email & Task Agent as a web API (FastAPI).

Run from the email-agent folder:
    uvicorn app.api:app --reload
Then open http://localhost:8000/docs to try every endpoint in the browser.

The flow is the same as the Streamlit app:
    POST /analyse         -> status "needs_guard_decision", "needs_approval" or "done"
    POST /guard-decision  -> answer a blocked email: "stop" or "restricted"
    POST /approve         -> "approve", "reject", or "edit" with new text
Nothing is ever sent: an approved reply is returned for the user to copy.
"""
import os
import uuid
from datetime import date, datetime
from typing import Literal, Optional

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from app.graph import build_graph, make_checkpointer, pause_kind, resume_email, run_email
from app.memory import load_prefs, reset_prefs, save_prefs
from app.schemas import Email
from app.tools.export import tasks_to_csv, tasks_to_ics

app = FastAPI(
    title="Email & Task Agent API",
    description="Summarise an email, extract tasks and draft a reply. A human approves everything; nothing is sent.",
    version="1.0",
)

_graph = None


def get_graph():
    """One workflow for the whole API. CHECKPOINT_DB=data/checkpoints.db keeps paused emails across restarts."""
    global _graph
    if _graph is None:
        _graph = build_graph(checkpointer=make_checkpointer(os.getenv("CHECKPOINT_DB") or None))
    return _graph


# ---------------- request and response shapes ----------------
class AnalyseRequest(BaseModel):
    sender: str = Field(..., max_length=200, examples=["Dr. Elena García <elena.garcia@example.edu>"])
    to: str = Field(..., max_length=200, examples=["Daniel Kim <daniel.kim@example.edu>"])
    subject: str = Field("(no subject)", max_length=300, examples=["Lab report submission"])
    sent_on: date = Field(..., examples=["2026-11-30"], description="Used to work out 'tomorrow', 'this Friday' etc.")
    body: str = Field(..., min_length=1, max_length=8000,
                      examples=["Please submit your Lab 4 report through the course portal by 10 December 2026."])
    tone: Optional[Literal["formal", "friendly", "brief"]] = Field(None, description="Empty = saved preference")
    signature: Optional[str] = Field(None, max_length=60, description="Empty = saved preference")


class GuardDecision(BaseModel):
    thread_id: str = Field(..., max_length=200)
    decision: Literal["stop", "restricted"]


class ApprovalDecision(BaseModel):
    thread_id: str = Field(..., max_length=200)
    action: Literal["approve", "reject", "edit"]
    text: Optional[str] = Field(None, max_length=8000, description="The new reply, only for action = edit")


class Preferences(BaseModel):
    tone: Optional[Literal["formal", "friendly", "brief"]] = None
    signature: Optional[str] = Field(None, max_length=60)


def to_response(result: dict) -> dict:
    """Turn the workflow's state into a plain JSON answer."""
    kind = pause_kind(result)
    status = {"guard": "needs_guard_decision", "approval": "needs_approval"}.get(kind, "done")
    question = result["__interrupt__"][0].value if kind else None
    draft = result.get("draft")
    tasks = result.get("tasks", [])
    approved = bool(result.get("final_reply"))
    return {
        "thread_id": result["thread_id"],
        "status": status,
        "question": question.get("question") if question else None,
        "guard": result["guard"].model_dump() if result.get("guard") else None,
        "restricted": result.get("restricted", False),
        "label": result["label"].model_dump() if result.get("label") else None,
        "summary": result["summary"].model_dump() if result.get("summary") else None,
        "tasks": [t.model_dump() for t in tasks],
        "draft": draft.model_dump() if draft else None,
        "issues": question.get("issues") if kind == "approval" else
                  ([i.model_dump() for i in result["validation"].issues] if result.get("validation") else []),
        "can_approve": question.get("can_approve") if kind == "approval" else None,
        "approval": result.get("approval"),
        "final_reply": result.get("final_reply"),
        # exports exist ONLY after a human approved
        "tasks_csv": tasks_to_csv(tasks) if approved and tasks else None,
        "tasks_ics": tasks_to_ics(tasks) if approved and tasks else None,
        "trace": result.get("trace", []),
        "errors": result.get("errors", []),
    }


def current_pause(thread_id: str) -> Optional[str]:
    """Which pause is this email waiting at? 404 if unknown."""
    graph = get_graph()
    snap = graph.get_state({"configurable": {"thread_id": thread_id}})
    if not snap.values:
        raise HTTPException(status_code=404, detail="Unknown thread_id")
    if not snap.interrupts:
        return None
    return "approval" if "draft" in snap.interrupts[0].value else "guard"


# ---------------- endpoints ----------------
@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/analyse")
def analyse(req: AnalyseRequest):
    prefs = load_prefs()
    email = Email(file_name="api", sender=req.sender, to=req.to, subject=req.subject, body=req.body.strip(),
                  sent_at=datetime.combine(req.sent_on, datetime.min.time()).isoformat(timespec="minutes"))
    result = run_email(get_graph(), email, tone=req.tone or prefs["tone"],
                       thread_id=f"api-{uuid.uuid4().hex}",
                       signature=req.signature if req.signature is not None else prefs["signature"])
    return to_response(result)


@app.post("/guard-decision")
def guard_decision(req: GuardDecision):
    if current_pause(req.thread_id) != "guard":
        raise HTTPException(status_code=409, detail="This email is not waiting for a guard decision")
    return to_response(resume_email(get_graph(), req.thread_id, req.decision))


@app.post("/approve")
def approve(req: ApprovalDecision):
    if current_pause(req.thread_id) != "approval":
        raise HTTPException(status_code=409, detail="This email is not waiting for approval")
    if req.action == "edit":
        if not req.text or not req.text.strip():
            raise HTTPException(status_code=422, detail="action 'edit' needs the new reply in 'text'")
        answer = {"action": "edit", "text": req.text}
    else:
        answer = req.action
    return to_response(resume_email(get_graph(), req.thread_id, answer))


@app.get("/preferences")
def get_preferences():
    return load_prefs()


@app.post("/preferences")
def set_preferences(prefs: Preferences):
    return save_prefs(tone=prefs.tone, signature=prefs.signature)


@app.delete("/preferences")
def delete_preferences():
    reset_prefs()
    return load_prefs()
