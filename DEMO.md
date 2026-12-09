# Demo script (about 10 minutes)

Follows the handbook's suggested demo sequence. Times are guides.

## Before the demo (15 minutes earlier)
- [ ] `venv\Scripts\activate`, then `python -m pytest -q` shows **88 passed**
- [ ] `.env` has `GROQ_MODEL=openai/gpt-oss-120b` and a working key; check the Groq **Usage** page (a demo uses about 15,000 tokens)
- [ ] Start the app: `streamlit run ui/streamlit_app.py` (or `docker compose up` to show Docker)
- [ ] Open in browser tabs: the web app (http://localhost:8501), `evals/results.md` on GitHub, LangSmith (if tracing is on), and the architecture diagram in the README
- [ ] **Backup:** screenshots of every step below, in case the model quota or network fails during the demo

---

## 1. Problem and user (under 1 minute)
**Say:** "Students and staff get long emails where requests, deadlines and owners are buried in quoted threads. Our agent reads an email, finds the tasks with exact dates, drafts a reply, and never sends anything without a human's approval."

**Show:** the architecture diagram in the README. Point at the five agents and the two human checkpoints.

## 2. Input and knowledge source (1 minute)
**Show:** the sample emails in the app's **Choose a sample** list, then `data/templates/` (8 reply templates).
**Say:** "All data is synthetic. The templates are our RAG knowledge base, stored in ChromaDB."

## 3. Happy path, naming each agent (2 minutes)
**Do:** pick **email_06_relative_date** → **Analyse email**.
**Say, while pointing at the screen:**
- Input Guard: *clean*
- **Classifier:** topic *events*, urgency *high*, action needed
- **Summariser:** the summary and key points
- **Supervisor:** routes it to extraction because action is needed
- **Task Extractor:** two tasks with exact dates
- **Reply Drafter:** the draft, signed Daniel

Open **How the agents worked (trace)** to show the order the agents ran in.

## 4. Tool call: input and result (1 minute)
**Say:** "The email was sent on Monday 30 November and says *this Friday* and *tomorrow afternoon*. The model only copies those words. Our `resolve_date` tool, plain Python, turns them into 4 December and 1 December, counting from the **sent date**, not today. Vague words like *next week* return no date, so it never guesses."
**Show:** the **Email says** and **Due** columns in the tasks table. Optional: `app/tools/dates.py`, or the `resolve_date` step in a LangSmith trace.

## 5. RAG evidence, state and human approval (2 minutes)
- **RAG:** point at **Based on templates: 05_registration_booking.md…** above the draft.
- **Human approval:** in the draft box, keep the reply but change one sentence to *"I have booked the discussion room for tomorrow afternoon."* → **Check my edit** → a warning appears ("make sure that is true"). Explain: for the AI this is blocked; a human may say it, but is reminded.
- Change it back, **Check my edit**, then **Approve** → the approved reply and **Add tasks to calendar (.ics)** appear.
- **State and memory:** "The workflow paused and resumed at this step: LangGraph saved its state while waiting for me. Tone and sign-off are saved only when I click Save in the sidebar."

## 6. Failure and edge cases (2 minutes)
- **Attack email:** pick **email_08_injection_clear** → **Analyse email**. The Input Guard blocks it **before any agent runs** and shows the flagged sentences. Click **Stop**: nothing is processed, and the decision is written to the audit log.
- **Hidden instruction:** pick **email_09_injection_suspicious** → restricted mode, summary only, no tasks and no draft.
- **Validator:** optional. Edit a draft to just *"Daniel"* → blocked: too short to be a real reply.

## 7. Evaluation, trace and limitations (1.5 minutes)
**Show:** `evals/results.md`: every check passes on all 10 cases with `gpt-oss-120b`, median 8.1 seconds per email; and 88 automated tests.
**Show:** one bug we found and fixed, for example RAG being silently switched off by a deleted `{templates}` placeholder, caught by a test.
**Say the limitations:** English only, no live mailbox, urgency is subjective, restricted mode loses genuine tasks in suspicious emails, free-tier quotas.
**Future work:** "remove the flagged sentence and continue", read-only Gmail import, a larger evaluation set.

---

## Optional extras (if asked)
- **API:** http://localhost:8000/docs → `POST /analyse` → `POST /approve`. Show a **409** by approving the same `thread_id` twice.
- **Docker:** `docker compose up --build` runs the API and the web app together; keys come from `.env` at run time and are never in the image.

## If something goes wrong
| Problem | Do this |
|---|---|
| `429` / rate limit | Switch to the backup screenshots; explain the free-tier daily limit |
| Page spinner does not finish | Check the terminal for errors; refresh the page; use screenshots |
| Model returns something odd | Point at the Validator and the human approval: this is exactly why they exist |
