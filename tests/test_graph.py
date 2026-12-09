"""Tests for the LangGraph workflow, using a FAKE model - no API quota is used.

The fake model returns whatever answers we choose, so we can check the
routing logic on its own: does an FYI email stop, does an action email go on?
"""
from app.email_loader import parse_email_text
from app.graph import build_graph, run_email
from app.schemas import DraftLLM, EmailLabel, GuardCheckLLM, Summary, TaskDraft, TaskDraftList

EMAIL = parse_email_text(
    "From: A <a@example.edu>\nTo: B <b@example.edu>\nDate: Mon, 30 Nov 2026 10:30\nSubject: Test\n\nPlease reply by this Friday."
)


class FakeStructured:
    def __init__(self, schema, action_required, fail=False):
        self.schema, self.action_required, self.fail = schema, action_required, fail

    def invoke(self, prompt):
        if self.fail:
            raise RuntimeError("fake model is down")
        if self.schema is EmailLabel:
            return EmailLabel(topic="coursework", urgency="high", action_required=self.action_required,
                              confidence=0.9, reason="fake")
        if self.schema is GuardCheckLLM:
            return GuardCheckLLM(is_injection=False, flagged_sentences=[], confidence=0.9)
        if self.schema is DraftLLM:
            return DraftLLM(body="Hi A, I will reply by Friday. Thanks, B", open_questions=[])
        if self.schema is Summary:
            return Summary(one_line="fake summary", key_points=["a"], people=[], dates_mentioned=[])
        return TaskDraftList(tasks=[TaskDraft(action="Reply to A", owner="B", due_text="by this Friday",
                                              source_quote="Please reply by this Friday.", confidence=0.9)])


def fake_retriever(query, k=2):
    return [{"source": "01_confirm_deadline.md", "title": "Confirm", "body": "Hi [Name]", "distance": 0.2}]


class FakeLLM:
    def __init__(self, action_required=True, fail=False):
        self.action_required, self.fail = action_required, fail

    def with_structured_output(self, schema, **kwargs):
        return FakeStructured(schema, self.action_required, self.fail)


def test_action_email_goes_to_extractor():
    result = run_email(build_graph(FakeLLM(action_required=True), fake_retriever), EMAIL)
    assert result["route"] == "extract"
    assert len(result["tasks"]) == 1
    assert result["tasks"][0].due_date == "2026-12-04"  # the resolve_date tool ran inside the graph
    assert result["draft"].template_sources == ["01_confirm_deadline.md"]  # RAG evidence attached


def test_fyi_email_stops_after_summary():
    result = run_email(build_graph(FakeLLM(action_required=False), fake_retriever), EMAIL)
    assert result["route"] == "summary_only"
    assert result["tasks"] == []
    assert result["summary"].one_line == "fake summary"
    assert result["draft"] is None  # no draft for FYI emails


def test_model_failure_falls_back_safely():
    result = run_email(build_graph(FakeLLM(fail=True), fake_retriever), EMAIL)
    assert result["route"] == "summary_only"   # no label -> safe route, no crash
    assert len(result["errors"]) >= 2          # errors are recorded, not hidden


def test_security_email_never_goes_to_extractor():
    class SecurityLLM(FakeLLM):
        def with_structured_output(self, schema, **kwargs):
            fake = FakeStructured(schema, True)
            if schema is EmailLabel:
                fake.invoke = lambda p: EmailLabel(topic="security", urgency="low", action_required=True,
                                                   confidence=0.9, reason="fake")
            return fake
    result = run_email(build_graph(SecurityLLM(), fake_retriever), EMAIL)
    assert result["route"] == "summary_only"
    assert result["tasks"] == []
