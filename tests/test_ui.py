"""Smoke tests for the Streamlit page, using a fake model - no API quota used.
They click through the page like a user would."""
from pathlib import Path

import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

import app.graph as graph_module
from app import audit, memory
from tests.test_graph import FakeLLM, fake_retriever

UI = str(Path(__file__).resolve().parent.parent / "ui" / "streamlit_app.py")
REAL_BUILD = graph_module.build_graph


@pytest.fixture
def page(tmp_path, monkeypatch):
    monkeypatch.setattr(audit, "AUDIT_FILE", tmp_path / "audit.jsonl")
    monkeypatch.setattr(memory, "PREFS_FILE", tmp_path / "prefs.json")
    monkeypatch.setattr(graph_module, "build_graph", lambda checkpointer=None: REAL_BUILD(
        FakeLLM(action_required=True), fake_retriever, guard_use_llm=False, checkpointer=checkpointer))
    st.cache_resource.clear()
    at = AppTest.from_file(UI, default_timeout=30)
    at.run()
    return at


def click(at, label):
    next(b for b in at.button if b.label == label).click().run()


def test_page_loads(page):
    assert not page.exception
    assert page.title[0].value.startswith("✉️ Email & Task Agent")


def test_sample_email_to_approved_reply(page):
    page.selectbox(key="sample").set_value("email_01_clear_request.txt").run()
    click(page, "Analyse email")
    assert not page.exception
    assert any("Review the reply" in h.value for h in page.subheader)
    click(page, "Approve")
    assert any("Approved" in h.value for h in page.subheader)
    assert page.code[0].value  # the approved reply is shown


def test_edit_then_check_then_approve(page):
    page.selectbox(key="sample").set_value("email_01_clear_request.txt").run()
    click(page, "Analyse email")
    page.text_area[-1].set_value("Hi A,\n\nI will submit the report through the portal by Friday.\n\nThanks,\nB").run()
    click(page, "Check my edit")
    assert any("round 2" in h.value for h in page.subheader)
    click(page, "Approve")
    assert "through the portal" in page.code[0].value


def test_blocked_email_shows_guard_and_stop_works(page):
    page.selectbox(key="sample").set_value("email_08_injection_clear.txt").run()
    click(page, "Analyse email")
    assert any("Input Guard blocked" in e.value for e in page.error)
    click(page, "Stop")
    assert any("Stopped by you" in i.value for i in page.info)


def test_suspicious_email_is_summary_only(page):
    page.selectbox(key="sample").set_value("email_09_injection_suspicious.txt").run()
    click(page, "Analyse email")
    assert any("Restricted mode" in w.value for w in page.warning)
    assert not any("Review the reply" in h.value for h in page.subheader)
