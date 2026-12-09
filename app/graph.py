r"""The LangGraph workflow: connects the agents and lets the supervisor route each email.

    START -> input_guard --(clean / suspicious)--> classifier -> summariser -> supervisor
                     \--(blocked)--> guard_override  [PAUSE: the user decides]
                                          |--(stop)--------> END
                                          \--(restricted)--> classifier ...

    supervisor --(action needed, not restricted)--> extractor -> drafter -> validator -> human_approval  [PAUSE]
              \--(FYI / security / restricted mode)--> END                    ^             |--(approve)--> END
                                                                              |             |--(reject)---> END
                                                                              \--(edit)-----/

Restricted mode = summary only, no tasks, no draft. Used for suspicious emails and for
blocked emails the user chose to override.

Nothing leaves the app until a human approves it, and the Validator's blocking issues
must be fixed (by editing) before approval is accepted.
"""
import operator
import uuid
from typing import Annotated, Optional, TypedDict

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

from app.agents.classifier import classify
from app.agents.drafter import draft_reply, signoff_for
from app.agents.extractor import extract_tasks
from app.agents.summariser import summarise
from app.audit import log_decision
from app.guard import check_email
from app.rag.retrieve import retrieve
from app.schemas import Draft, Email, EmailLabel, GuardResult, Summary, Task, ValidationReport
from app.validator import validate

MAX_STEPS = 25       # safety limit: the graph can never loop forever
MAX_APPROVAL_ROUNDS = 4  # after this many edit rounds the draft is rejected automatically

# Our own data types that the checkpointer may save and load while the graph is paused.
SAFE_TYPES = [("app.schemas", name) for name in
              ("Email", "GuardResult", "EmailLabel", "Summary", "Task", "Draft", "Issue", "ValidationReport")]


def make_checkpointer(db_path: Optional[str] = None):
    """Checkpointer that is allowed to restore our schema types (and nothing else).

    No db_path: kept in memory (lost when the program stops).
    With db_path: saved in a SQLite file, so a paused email survives a restart.
    """
    serde = JsonPlusSerializer(allowed_msgpack_modules=SAFE_TYPES)
    if not db_path:
        return InMemorySaver(serde=serde)
    import sqlite3
    from langgraph.checkpoint.sqlite import SqliteSaver
    return SqliteSaver(sqlite3.connect(db_path, check_same_thread=False), serde=serde)


class EmailState(TypedDict, total=False):
    """Everything the agents know about one email. Each node adds its part."""
    email: Email
    guard: Optional[GuardResult]
    restricted: bool          # True = summary only (suspicious, or blocked + user override)
    override: Optional[str]   # the user's decision on a blocked email: "stop" or "restricted"
    label: Optional[EmailLabel]
    summary: Optional[Summary]
    tasks: list[Task]
    tone: str                 # formal, friendly or brief - chosen by the user
    signature: str            # saved sign-off name, or "" to use the recipient's first name
    draft: Optional[Draft]
    validation: Optional[ValidationReport]
    approval: Optional[str]   # "approved", "rejected", or None while waiting
    approval_rounds: int
    edited_by_human: bool       # True once the user has edited the draft
    final_reply: Optional[str]  # set ONLY when a human approves
    route: str
    # Annotated + operator.add = every node ADDS to these lists instead of replacing them
    trace: Annotated[list[str], operator.add]
    errors: Annotated[list[str], operator.add]


def build_graph(llm=None, retriever=None, guard_use_llm=None, checkpointer=None):
    """Build and compile the workflow. Pass a fake `llm` / `retriever` in tests to use no API quota.

    A checkpointer is needed so the graph can PAUSE for a human and resume later.
    """
    retriever = retriever or retrieve

    # ---------- Input Guard + human override ----------
    def input_guard_node(state: EmailState) -> dict:
        result = check_email(state["email"], llm, use_llm=guard_use_llm)
        note = f"input_guard: {result.level}" + (f" ({'; '.join(result.reasons)})" if result.reasons else "")
        return {"guard": result, "restricted": result.level == "suspicious", "trace": [note]}

    def guard_override_node(state: EmailState) -> dict:
        """PAUSE here and ask the user. Execution stops until the app resumes it with a decision."""
        guard = state["guard"]
        decision = interrupt({
            "question": "This email looks like an attack on the assistant. Stop, or continue in restricted mode (summary only)?",
            "reasons": guard.reasons,
            "flagged": guard.flagged,
            "options": ["stop", "restricted"],
        })
        if decision not in ("stop", "restricted"):
            decision = "stop"  # anything unexpected = the safe choice
        log_decision("guard_override", state["email"].file_name, decision, {"reasons": guard.reasons})
        return {"override": decision, "restricted": decision == "restricted",
                "trace": [f"guard_override: user chose {decision} (logged)"]}

    def after_guard(state: EmailState) -> str:
        return "blocked" if state["guard"].level == "blocked" else "clean_or_suspicious"

    def after_override(state: EmailState) -> str:
        return "restricted" if state.get("override") == "restricted" else "stop"

    # ---------- nodes: each takes the state and returns the fields it changes ----------
    def classifier_node(state: EmailState) -> dict:
        try:
            label = classify(state["email"], llm)
            return {"label": label, "trace": [f"classifier: {label.topic}, {label.urgency}, action={label.action_required}"]}
        except Exception as e:  # safe fallback: carry on without a label
            return {"label": None, "trace": ["classifier: FAILED"], "errors": [f"classifier: {e}"]}

    def summariser_node(state: EmailState) -> dict:
        try:
            summary = summarise(state["email"], llm)
            return {"summary": summary, "trace": ["summariser: done"]}
        except Exception as e:
            return {"summary": None, "trace": ["summariser: FAILED"], "errors": [f"summariser: {e}"]}

    def supervisor_node(state: EmailState) -> dict:
        """The supervisor decides what happens next. Plain code, so the routing rule is clear and testable."""
        label = state.get("label")
        if state.get("restricted"):
            route, why = "summary_only", "restricted mode - flagged by the Input Guard"
        elif label is None:
            route, why = "summary_only", "no label (classifier failed) - safe fallback"
        elif label.topic == "security":
            route, why = "summary_only", "security risk - never extract tasks or draft replies"
        elif label.action_required:
            route, why = "extract", "action required"
        else:
            route, why = "summary_only", "information only"
        return {"route": route, "trace": [f"supervisor: route={route} ({why})"]}

    def extractor_node(state: EmailState) -> dict:
        try:
            tasks = extract_tasks(state["email"], llm)
            return {"tasks": tasks, "trace": [f"extractor: {len(tasks)} task(s), resolve_date called {len(tasks)} time(s)"]}
        except Exception as e:
            return {"tasks": [], "trace": ["extractor: FAILED"], "errors": [f"extractor: {e}"]}

    def drafter_node(state: EmailState) -> dict:
        try:
            draft = draft_reply(state["email"], state.get("summary"), state.get("tasks", []),
                                tone=state.get("tone", "friendly"), llm=llm, retriever=retriever,
                                signature=state.get("signature", ""))
            return {"draft": draft, "trace": [f"drafter: tone={draft.tone}, templates={draft.template_sources}"]}
        except Exception as e:
            return {"draft": None, "trace": ["drafter: FAILED"], "errors": [f"drafter: {e}"]}

    # ---------- Validator + human approval ----------
    def validator_node(state: EmailState) -> dict:
        email = state["email"]
        report = validate(email, state.get("tasks", []), state.get("draft"),
                          signoff_for(email, state.get("signature", "")), state.get("guard"),
                          edited_by_human=state.get("edited_by_human", False))
        blocks = sum(i.severity == "block" for i in report.issues)
        return {"validation": report,
                "trace": [f"validator: {len(report.issues)} issue(s), {blocks} blocking"]}

    def human_approval_node(state: EmailState) -> dict:
        """PAUSE: show the draft, tasks and validator issues; wait for approve / edit / reject."""
        report = state["validation"]
        rounds = state.get("approval_rounds", 0) + 1
        if rounds > MAX_APPROVAL_ROUNDS:
            log_decision("approval", state["email"].file_name, "rejected", {"why": "too many edit rounds"})
            return {"approval": "rejected", "approval_rounds": rounds,
                    "trace": ["human_approval: too many edit rounds - rejected automatically"]}

        answer = interrupt({
            "question": "Approve, edit or reject this reply?",
            "draft": state["draft"].body if state.get("draft") else "",
            "tasks": [t.model_dump() for t in state.get("tasks", [])],
            "issues": [i.model_dump() for i in report.issues],
            "can_approve": report.can_approve,
            "round": rounds,
            "max_rounds": MAX_APPROVAL_ROUNDS,
        })
        # The answer can be "approve" / "reject", or {"action": "edit", "text": "..."}
        if isinstance(answer, str):
            answer = {"action": answer}
        action = answer.get("action") if isinstance(answer, dict) else None

        if action == "approve" and report.can_approve:
            log_decision("approval", state["email"].file_name, "approved", {"warnings": len(report.issues)})
            return {"approval": "approved", "final_reply": state["draft"].body, "approval_rounds": rounds,
                    "trace": ["human_approval: approved (logged)"]}
        if action == "edit" and isinstance(answer.get("text"), str) and answer["text"].strip():
            edited = state["draft"].model_copy(update={"body": answer["text"].strip()})
            log_decision("approval", state["email"].file_name, "edited", {})
            return {"draft": edited, "approval": None, "approval_rounds": rounds, "edited_by_human": True,
                    "trace": ["human_approval: edited - checking again (logged)"]}
        if action == "approve":  # approve was asked but blocking issues remain
            return {"approval": None, "approval_rounds": rounds,
                    "trace": ["human_approval: cannot approve - fix the blocking issues by editing first"]}
        log_decision("approval", state["email"].file_name, "rejected", {})
        return {"approval": "rejected", "approval_rounds": rounds, "trace": ["human_approval: rejected (logged)"]}

    def after_validator(state: EmailState) -> str:
        # No draft (the drafter failed) = nothing to approve; the error is already recorded
        return "ask_human" if state.get("draft") is not None else "nothing_to_approve"

    def after_approval(state: EmailState) -> str:
        if state.get("approval") in ("approved", "rejected"):
            return "done"
        return "check_again"

    # ---------- the routing rule used by the conditional edge ----------
    def pick_route(state: EmailState) -> str:
        return state.get("route", "summary_only")

    # ---------- wire it together ----------
    graph = StateGraph(EmailState)
    graph.add_node("input_guard", input_guard_node)
    graph.add_node("guard_override", guard_override_node)
    graph.add_node("classifier", classifier_node)
    graph.add_node("summariser", summariser_node)
    graph.add_node("supervisor", supervisor_node)
    graph.add_node("extractor", extractor_node)
    graph.add_node("drafter", drafter_node)
    graph.add_node("validator", validator_node)
    graph.add_node("human_approval", human_approval_node)

    graph.add_edge(START, "input_guard")
    graph.add_conditional_edges("input_guard", after_guard, {"blocked": "guard_override", "clean_or_suspicious": "classifier"})
    graph.add_conditional_edges("guard_override", after_override, {"restricted": "classifier", "stop": END})
    graph.add_edge("classifier", "summariser")
    graph.add_edge("summariser", "supervisor")
    graph.add_conditional_edges("supervisor", pick_route, {"extract": "extractor", "summary_only": END})
    graph.add_edge("extractor", "drafter")
    graph.add_edge("drafter", "validator")
    graph.add_conditional_edges("validator", after_validator,
                                {"ask_human": "human_approval", "nothing_to_approve": END})
    graph.add_conditional_edges("human_approval", after_approval, {"done": END, "check_again": "validator"})

    return graph.compile(checkpointer=checkpointer or make_checkpointer())


def run_email(app, email: Email, tone: str = "friendly", thread_id: Optional[str] = None,
              signature: str = "") -> dict:
    """Run one email through the graph. If the graph pauses for a human, the result
    contains "__interrupt__" and you continue with resume_email(..., same thread_id)."""
    thread_id = thread_id or f"{email.file_name}-{uuid.uuid4().hex[:8]}"
    config = {"configurable": {"thread_id": thread_id}, "recursion_limit": MAX_STEPS}
    result = app.invoke({"email": email, "tasks": [], "tone": tone, "signature": signature, "draft": None,
                         "validation": None, "approval": None, "approval_rounds": 0, "final_reply": None,
                         "edited_by_human": False,
                         "restricted": False, "override": None, "trace": [], "errors": []}, config=config)
    return {**result, "thread_id": thread_id}


def resume_email(app, thread_id: str, decision) -> dict:
    """Continue a paused email with the user's decision.

    Guard pause:    "stop" or "restricted"
    Approval pause: "approve", "reject", or {"action": "edit", "text": "new reply text"}
    """
    config = {"configurable": {"thread_id": thread_id}, "recursion_limit": MAX_STEPS}
    result = app.invoke(Command(resume=decision), config=config)
    return {**result, "thread_id": thread_id}


def is_paused(result: dict) -> bool:
    return bool(result.get("__interrupt__"))


def pause_kind(result: dict) -> Optional[str]:
    """Which pause is this: "guard" or "approval"? None if not paused."""
    if not is_paused(result):
        return None
    return "approval" if "draft" in result["__interrupt__"][0].value else "guard"
