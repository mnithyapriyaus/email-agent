"""Step 7: the Email & Task Agent as a web page.

Run from the email-agent folder:
    streamlit run ui/streamlit_app.py
"""
import sys
import uuid
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))  # so "import app" works when Streamlit starts from ui/

import streamlit as st  # noqa: E402

from app.email_loader import load_all_emails, parse_email_text, parse_eml_bytes  # noqa: E402
from app.graph import build_graph, make_checkpointer, pause_kind, resume_email, run_email  # noqa: E402
from app.memory import load_prefs, reset_prefs, save_prefs  # noqa: E402
from app.schemas import Email  # noqa: E402
from app.tools.export import tasks_to_csv, tasks_to_ics  # noqa: E402

SAMPLES = ROOT / "data" / "sample_emails"
MAX_UPLOAD_BYTES = 200_000  # 200 KB is plenty for a text email

st.set_page_config(page_title="Email & Task Agent", page_icon="✉️", layout="wide")


# ---------- one graph for the whole app (kept between page refreshes) ----------
@st.cache_resource
def get_app():
    return build_graph(checkpointer=make_checkpointer())


def reset_run():
    for key in ("result", "thread_id"):
        st.session_state.pop(key, None)


# ---------- sidebar: preferences ----------
prefs = load_prefs()
with st.sidebar:
    st.header("Preferences")
    tone = st.selectbox("Reply tone", ["formal", "friendly", "brief"],
                        index=["formal", "friendly", "brief"].index(prefs["tone"]))
    signature = st.text_input("Sign-off name (empty = your first name)", value=prefs["signature"], max_chars=60)
    col1, col2 = st.columns(2)
    if col1.button("Save", width="stretch"):
        save_prefs(tone=tone, signature=signature)
        st.success("Saved")
    if col2.button("Reset", width="stretch"):
        reset_prefs()
        st.rerun()
    st.caption("Only tone and sign-off are saved, and only when you click Save. "
               "Email text, tasks and drafts are never stored.")

st.title("✉️ Email & Task Agent")
st.caption("Paste an email to get a summary, a task list and a draft reply. "
           "Nothing is sent: you review and approve everything.")

# ---------- 1. the email ----------
st.subheader("1. The email")
source = st.radio("Where is the email?", ["Sample email", "Upload a file", "Type or paste"], horizontal=True,
                  on_change=reset_run)
email = None

if source == "Sample email":
    samples = {e.file_name: e for e in load_all_emails(SAMPLES)}
    name = st.selectbox("Choose a sample", list(samples), on_change=reset_run, key="sample")
    email = samples[name]
    st.text_area("Email", f"From: {email.sender}\nTo: {email.to}\nSent: {email.sent_at}\nSubject: {email.subject}\n\n{email.body}",
                 height=220, disabled=True)

elif source == "Upload a file":
    upload = st.file_uploader("A .txt or .eml email file", type=["txt", "eml"], on_change=reset_run)
    if upload is not None:
        data = upload.getvalue()
        if len(data) > MAX_UPLOAD_BYTES:
            st.error("That file is too large for an email (limit 200 KB).")
        elif upload.name.lower().endswith(".eml"):
            email = parse_eml_bytes(data, file_name=upload.name)
        else:
            email = parse_email_text(data.decode("utf-8", errors="replace"), file_name=upload.name)
        if email is not None and not email.body.strip():
            st.error("No text found in that file.")
            email = None
        if email is not None:
            st.text_area("Email", f"From: {email.sender}\nTo: {email.to}\nSent: {email.sent_at}\n"
                                  f"Subject: {email.subject}\n\n{email.body}", height=220, disabled=True)

else:
    c1, c2 = st.columns(2)
    sender = c1.text_input("From", "Sender Name <sender@example.edu>")
    to = c2.text_input("To (you)", "Your Name <you@example.edu>")
    c3, c4 = st.columns([3, 1])
    subject = c3.text_input("Subject", "")
    sent_day = c4.date_input("Sent on", value=date.today())
    body = st.text_area("Email text", height=200, max_chars=8000,
                        placeholder="Paste the body of the email here")
    if body.strip():
        email = Email(file_name="pasted", sender=sender, to=to, subject=subject or "(no subject)",
                      sent_at=datetime.combine(sent_day, datetime.min.time()).isoformat(timespec="minutes"),
                      body=body.strip())

if st.button("Analyse email", type="primary", disabled=email is None):
    with st.spinner("The agents are reading the email..."):
        thread_id = f"{email.file_name}-{uuid.uuid4().hex[:8]}"
        st.session_state.result = run_email(get_app(), email, tone=tone, thread_id=thread_id, signature=signature)
        st.session_state.thread_id = thread_id

result = st.session_state.get("result")
if not result:
    st.stop()

app = get_app()
thread_id = st.session_state.thread_id


def resume(answer):
    with st.spinner("Working..."):
        st.session_state.result = resume_email(app, thread_id, answer)
    st.rerun()


# ---------- 2. Input Guard pause ----------
if pause_kind(result) == "guard":
    q = result["__interrupt__"][0].value
    st.subheader("2. Security check")
    st.error("🛑 The Input Guard blocked this email: it looks like an attack on the assistant.")
    for reason in q["reasons"]:
        st.write(f"- {reason}")
    with st.expander("Flagged sentences"):
        for sentence in q["flagged"]:
            st.code(sentence, language=None)
    st.write("Stop here, or continue in **restricted mode** (a summary only: no tasks and no draft)?")
    c1, c2 = st.columns(2)
    if c1.button("Stop", width="stretch"):
        resume("stop")
    if c2.button("Restricted mode", width="stretch"):
        resume("restricted")
    st.stop()

# ---------- 2. Results ----------
st.subheader("2. What the agents found")
guard = result.get("guard")
if result.get("override") == "stop":
    st.info("Stopped by you. Nothing was processed.")
    st.stop()
if guard and guard.level == "suspicious" or result.get("override") == "restricted":
    st.warning("⚠️ Restricted mode: this email contains instructions aimed at an AI assistant. "
               "Summary only - no tasks or draft reply.")
for err in result.get("errors", []):
    st.error(f"Something went wrong: {err}")

label = result.get("label")
if label:
    c1, c2, c3 = st.columns(3)
    c1.metric("Topic", label.topic)
    c2.metric("Urgency", label.urgency)
    c3.metric("Action needed", "Yes" if label.action_required else "No")

summary = result.get("summary")
if summary:
    st.markdown(f"**Summary:** {summary.one_line}")
    for point in summary.key_points:
        st.markdown(f"- {point}")

tasks = result.get("tasks", [])
if tasks:
    st.markdown("**Tasks**")
    st.dataframe([{"Task": t.action, "Owner": t.owner or "not named", "Due": t.due_date or "no exact date",
                   "Email says": t.due_text or "", "Confidence": round(t.confidence, 2)} for t in tasks],
                 width="stretch", hide_index=True)

with st.expander("How the agents worked (trace)"):
    for step in result.get("trace", []):
        st.text(f"-> {step}")

# ---------- 3. Human approval ----------
if pause_kind(result) == "approval":
    q = result["__interrupt__"][0].value
    st.subheader(f"3. Review the reply (round {q['round']} of {q['max_rounds']})")
    draft = result["draft"]
    if draft.template_sources:
        st.caption("Based on templates: " + ", ".join(draft.template_sources))
    for question in draft.open_questions:
        st.info(f"Check before sending: {question}")

    for issue in q["issues"]:
        text = f"{issue['where']}: {issue['message']}"
        if issue["severity"] == "block":
            st.error("BLOCK - " + text)
        else:
            st.warning(text)
    if not q["issues"]:
        st.success("Validator: no issues found.")

    edited = st.text_area("Draft reply (you can edit it)", value=q["draft"], height=220,
                          key=f"draft-{thread_id}-{q['round']}")
    changed = edited.strip() != q["draft"].strip()
    if q["round"] == q["max_rounds"]:
        st.caption("Last round: saving another edit will reject the reply automatically.")

    c1, c2, c3 = st.columns(3)
    if c1.button("Check my edit", width="stretch", disabled=not changed):
        resume({"action": "edit", "text": edited})
    if c2.button("Approve", type="primary", width="stretch",
                 disabled=changed or not q["can_approve"],
                 help="Check your edit first" if changed else None):
        resume("approve")
    if c3.button("Reject", width="stretch"):
        resume("reject")
    if changed:
        st.caption("You changed the reply - click **Check my edit** before approving.")
    st.stop()

# ---------- 4. Approved output ----------
if result.get("final_reply"):
    st.subheader("3. Approved ✅")
    st.write("Copy the reply into your email app (use the copy icon at the top right of the box):")
    st.code(result["final_reply"], language=None)
    if tasks:
        c1, c2 = st.columns(2)
        c1.download_button("Download tasks (CSV)", tasks_to_csv(tasks), file_name="tasks.csv", mime="text/csv",
                           width="stretch")
        c2.download_button("Add tasks to calendar (.ics)", tasks_to_ics(tasks), file_name="tasks.ics",
                           mime="text/calendar", width="stretch")
elif result.get("approval") == "rejected":
    st.info("Reply rejected. Nothing will be sent or exported.")
elif not result.get("draft"):
    st.info("No reply needed for this email.")
