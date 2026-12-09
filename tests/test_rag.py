"""Tests for RAG and the Reply Drafter. No API quota and no model download needed:
a tiny fake embedding function stands in for the real one.
"""
import chromadb
import pytest
from chromadb.api.types import EmbeddingFunction

from app.agents import drafter
from app.email_loader import parse_email_text
from app.rag import ingest as ingest_module
from app.rag.ingest import load_templates
from app.rag.retrieve import retrieve
from app.schemas import DraftLLM, Task


class KeywordEmbedding(EmbeddingFunction):
    """Fake embeddings: counts a few keywords. Enough to test that search works."""
    WORDS = ["submit", "deadline", "notes", "share", "register", "book", "documents", "upload", "broken", "extension"]

    def __init__(self):
        pass

    def __call__(self, input):
        return [[float(text.lower().count(w)) + 0.01 for w in self.WORDS] for text in input]

    @staticmethod
    def name():
        return "keyword-test"

    def get_config(self):
        return {}


def test_templates_load_with_title_and_body():
    templates = load_templates()
    assert len(templates) >= 8
    for t in templates:
        assert t["title"] and t["body"] and t["source"].endswith(".md")


def test_retrieve_finds_matching_template(tmp_path, monkeypatch):
    monkeypatch.setattr(ingest_module, "CHROMA_DIR", tmp_path)  # use a temporary store
    ef = KeywordEmbedding()
    ingest_module.ingest(embedding_function=ef)
    hits = retrieve("please upload your documents", k=1, embedding_function=ef)
    assert hits and hits[0]["source"] == "06_documents_submission.md"


def test_retrieve_empty_query_returns_nothing():
    assert retrieve("   ") == []


EMAIL = parse_email_text("From: Ana <ana@example.edu>\nTo: Ben <ben@example.edu>\nDate: Mon, 30 Nov 2026 10:30\n"
                         "Subject: Report\n\nPlease submit the report by Friday.")


class FakeLLM:
    def __init__(self):
        self.prompt = None

    def with_structured_output(self, schema, **kwargs):
        outer = self

        class S:
            def invoke(self, prompt):
                outer.prompt = prompt
                return DraftLLM(body="Hi Ana, I will submit the report by Friday. Ben", open_questions=[])
        return S()


def test_drafter_uses_templates_and_records_sources():
    llm = FakeLLM()
    fake_hits = [{"source": "01_confirm_deadline.md", "title": "Confirm", "body": "I will [task] by [deadline].", "distance": 0.1}]
    task = Task(action="Submit the report", owner="Ben", due_text="by Friday", source_quote="x",
                confidence=0.9, due_date="2026-12-04")
    draft = drafter.draft_reply(EMAIL, None, [task], tone="formal", llm=llm, retriever=lambda q, k=2: fake_hits)
    assert draft.template_sources == ["01_confirm_deadline.md"]
    assert draft.tone == "formal"
    assert "I will [task] by [deadline]." in llm.prompt   # the template reached the prompt
    assert "Submit the report" in llm.prompt               # the tasks reached the prompt


def test_drafter_rejects_unknown_tone():
    with pytest.raises(ValueError):
        drafter.draft_reply(EMAIL, None, [], tone="angry", llm=FakeLLM(), retriever=lambda q, k=2: [])


def test_first_name_and_human_date():
    assert drafter.first_name("Daniel Kim <daniel.kim@example.edu>") == "Daniel"
    assert drafter.first_name("Dr. Elena García <elena.garcia@example.edu>") == "Elena"
    assert drafter.first_name("Finance Office <finance@example.edu>") == "Finance Office"
    assert drafter.human_date("2026-12-04") == "Friday, 4 December 2026"
    assert drafter.human_date(None) == "no exact date"


def test_drafter_prompt_names_writer_and_addressee():
    llm = FakeLLM()
    drafter.draft_reply(EMAIL, None, [], tone="friendly", llm=llm, retriever=lambda q, k=2: [])
    assert "You are writing AS Ben, replying TO Ana" in llm.prompt
    assert "Sign off with exactly: Ben" in llm.prompt
