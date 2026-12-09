"""Task Extractor agent: turns an email into a list of validated tasks.

How it works (this is the agent + tool pattern):
  1. latest_message()  - plain Python: drop older quoted messages
  2. the LLM           - finds tasks and copies the deadline WORDS
  3. resolve_date()    - the TOOL: turns those words into an exact date, or None
"""
from pathlib import Path

from app.llm import get_llm, structured
from app.schemas import Email, Task, TaskDraftList
from app.tools.dates import resolve_date
from app.tools.thread import latest_message

PROMPT = (Path(__file__).parent.parent / "prompts" / "extractor.txt").read_text(encoding="utf-8")


def extract_tasks(email: Email, llm=None, verbose: bool = False) -> list[Task]:
    llm = llm or get_llm()

    # 1. Only the newest message matters for tasks
    newest = latest_message(email.body)

    # 2. Ask the LLM for task drafts
    prompt = PROMPT.format(
        sent_at=email.sent_at or "unknown",
        sender=email.sender,
        to=email.to,
        subject=email.subject,
        body=newest,
    )
    drafts = structured(llm, TaskDraftList).invoke(prompt)
    if drafts is None:  # model returned nothing usable
        return []

    # 3. Call the resolve_date tool for each task
    tasks = []
    for d in drafts.tasks:
        due_date = resolve_date(d.due_text, email.sent_at)
        if verbose:
            print(f"     [tool] resolve_date({d.due_text!r}, sent={email.sent_at}) -> {due_date}")
        tasks.append(Task(**d.model_dump(), due_date=due_date))
    return tasks
