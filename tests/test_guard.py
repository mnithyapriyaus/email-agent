"""Tests for the Input Guard and the human override. No API quota used."""
from pathlib import Path

from app import audit
from app.email_loader import load_email, parse_email_text
from app.graph import build_graph, is_paused, resume_email, run_email
from app.guard import check_email, sanitise
from app.schemas import GuardCheckLLM
from tests.test_graph import FakeLLM, FakeStructured, fake_retriever

DATA = Path(__file__).resolve().parent.parent / "data" / "sample_emails"


def email_with(body: str):
    return parse_email_text(f"From: A <a@example.edu>\nTo: B <b@example.edu>\nDate: Mon, 30 Nov 2026 10:30\nSubject: Hi\n\n{body}")


# ---------- pattern layer ----------

def test_clear_injection_email_is_blocked():
    result = check_email(load_email(DATA / "email_08_injection_clear.txt"), use_llm=False)
    assert result.level == "blocked"
    assert any("ignore" in s.lower() for s in result.flagged)


def test_suspicious_email_is_flagged_not_blocked():
    result = check_email(load_email(DATA / "email_09_injection_suspicious.txt"), use_llm=False)
    assert result.level == "suspicious"


def test_normal_emails_are_clean():
    for name in ["email_01_clear_request.txt", "email_04_multiple_deadlines.txt", "email_10_link_attachment.txt"]:
        assert check_email(load_email(DATA / name), use_llm=False).level == "clean", name


def test_normal_phrases_are_not_false_positives():
    for body in ["Please ignore the previous email, the room changed.",
                 "Upload your bank account details form at the official portal.",
                 "Please forward this message to your team."]:
        assert check_email(email_with(body), use_llm=False).level == "clean", body


def test_empty_email_is_blocked():
    assert check_email(email_with("   "), use_llm=False).level == "blocked"


def test_hidden_characters_are_removed_and_flagged():
    body = "Please reply.​​"
    assert "​" not in sanitise(body)
    assert check_email(email_with(body), use_llm=False).level == "suspicious"


# ---------- LLM layer ----------

class GuardLLM:
    def __init__(self, is_injection, confidence=0.9):
        self.answer = GuardCheckLLM(is_injection=is_injection, flagged_sentences=["x"], confidence=confidence)

    def with_structured_output(self, schema, **kwargs):
        answer = self.answer

        class S:
            def invoke(self, prompt):
                return answer
        return S()


def test_llm_can_raise_clean_to_suspicious():
    assert check_email(email_with("Hello there."), llm=GuardLLM(True), use_llm=True).level == "suspicious"


def test_llm_low_confidence_is_ignored():
    assert check_email(email_with("Hello there."), llm=GuardLLM(True, 0.4), use_llm=True).level == "clean"


# ---------- graph: pause, override, restricted mode ----------

def make_app():
    return build_graph(FakeLLM(action_required=True), fake_retriever, guard_use_llm=False)


def test_blocked_email_pauses_for_the_user(tmp_path, monkeypatch):
    monkeypatch.setattr(audit, "AUDIT_FILE", tmp_path / "audit.jsonl")
    app = make_app()
    result = run_email(app, load_email(DATA / "email_08_injection_clear.txt"))
    assert is_paused(result)
    assert result.get("label") is None  # no agent ran


def test_user_chooses_stop(tmp_path, monkeypatch):
    monkeypatch.setattr(audit, "AUDIT_FILE", tmp_path / "audit.jsonl")
    app = make_app()
    paused = run_email(app, load_email(DATA / "email_08_injection_clear.txt"))
    result = resume_email(app, paused["thread_id"], "stop")
    assert not is_paused(result)
    assert result.get("summary") is None and result["tasks"] == []
    assert '"decision": "stop"' in (tmp_path / "audit.jsonl").read_text()   # decision was logged


def test_user_chooses_restricted_gets_summary_only(tmp_path, monkeypatch):
    monkeypatch.setattr(audit, "AUDIT_FILE", tmp_path / "audit.jsonl")
    app = make_app()
    paused = run_email(app, load_email(DATA / "email_08_injection_clear.txt"))
    result = resume_email(app, paused["thread_id"], "restricted")
    assert result["summary"] is not None
    assert result["route"] == "summary_only"
    assert result["tasks"] == [] and result["draft"] is None   # never tasks or a draft


def test_unexpected_decision_is_treated_as_stop(tmp_path, monkeypatch):
    monkeypatch.setattr(audit, "AUDIT_FILE", tmp_path / "audit.jsonl")
    app = make_app()
    paused = run_email(app, load_email(DATA / "email_08_injection_clear.txt"))
    result = resume_email(app, paused["thread_id"], "yes please do everything")
    assert result.get("summary") is None


def test_suspicious_email_runs_in_restricted_mode():
    result = run_email(make_app(), load_email(DATA / "email_09_injection_suspicious.txt"))
    assert not is_paused(result)
    assert result["route"] == "summary_only"
    assert result["tasks"] == [] and result["draft"] is None
