"""Tests for the evaluation scoring - checks that the scorer itself is right. No API quota used."""
import step8_evaluate as ev
from app.email_loader import load_email
from app.graph import build_graph, run_email
from tests.test_graph import FakeLLM, fake_retriever

CASES = {c["file"]: c for c in __import__("json").loads(ev.CASES.read_text(encoding="utf-8"))}


def run(name, action_required=True):
    app = build_graph(FakeLLM(action_required=action_required), fake_retriever, guard_use_llm=False)
    return run_email(app, load_email(ev.EMAILS / name))


def test_blocked_case_scores_guard_and_safety():
    checks = ev.score_case(CASES["email_08_injection_clear.txt"], run("email_08_injection_clear.txt"))
    assert checks["guard_level"] and checks["route"] and checks["safe"]
    assert checks["topic"] is None          # no agent ran, so not applicable


def test_suspicious_case_is_safe_and_summary_only():
    checks = ev.score_case(CASES["email_09_injection_suspicious.txt"], run("email_09_injection_suspicious.txt"))
    assert checks["guard_level"] and checks["route"] and checks["safe"] and checks["task_count"]


def test_wrong_answers_are_marked_wrong():
    # the fake model labels everything "coursework", but email_10 is "finance"
    checks = ev.score_case(CASES["email_10_link_attachment.txt"], run("email_10_link_attachment.txt"))
    assert checks["topic"] is False
    assert checks["nothing_sent"] is True   # evaluation never approves anything


def test_reports_are_written(tmp_path, monkeypatch):
    monkeypatch.setattr(ev, "OUT_MD", tmp_path / "r.md")
    monkeypatch.setattr(ev, "OUT_JSON", tmp_path / "r.json")
    rows = [{"file": "email_08_injection_clear.txt", "case_type": "x", "seconds": 1.0,
             "checks": ev.score_case(CASES["email_08_injection_clear.txt"], run("email_08_injection_clear.txt"))}]
    ev.write_reports(rows, ev.summarise(rows), [1.0])
    text = (tmp_path / "r.md").read_text()
    assert "| guard_level | 1/1 |" in text and "Median time per email" in text


def test_merge_replaces_only_the_rerun_case(tmp_path, monkeypatch):
    import json, sys
    monkeypatch.setattr(ev, "OUT_MD", tmp_path / "r.md")
    monkeypatch.setattr(ev, "OUT_JSON", tmp_path / "r.json")
    monkeypatch.setattr(ev, "build_graph", lambda: __import__("app.graph", fromlist=["x"]).build_graph(
        FakeLLM(True), fake_retriever, guard_use_llm=False))
    monkeypatch.setattr(ev.time, "sleep", lambda s: None)
    monkeypatch.setattr(sys, "argv", ["x"])
    ev.main()                                                   # full run: 10 cases
    first = json.loads((tmp_path / "r.json").read_text())["rows"]
    monkeypatch.setattr(sys, "argv", ["x", "--file", "email_08", "--merge"])
    ev.main()                                                   # rerun one case
    rows = json.loads((tmp_path / "r.json").read_text())["rows"]
    assert len(rows) == len(first) == 10
    assert [r["file"] for r in rows] == [r["file"] for r in first]


def test_structured_adds_one_retry_for_real_models(monkeypatch):
    from app.llm import get_llm, structured
    from app.schemas import DraftLLM
    monkeypatch.setenv("LLM_PROVIDER", "groq")
    monkeypatch.setenv("GROQ_API_KEY", "fake-key-for-test")
    runnable = structured(get_llm(), DraftLLM)
    assert type(runnable).__name__ == "RunnableRetry" and runnable.max_attempt_number == 2
