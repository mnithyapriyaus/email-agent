"""Step 1: run the Classifier on every sample email and compare with the answer key.

Run from the email-agent folder:
    python step1_classify.py
"""
import json
import time
from pathlib import Path

from app.agents.classifier import classify
from app.email_loader import load_all_emails

DATA = Path(__file__).parent / "data" / "sample_emails"


def main():
    emails = load_all_emails(DATA)
    expected = {row["file"]: row for row in json.load(open(DATA / "expected_labels.json", encoding="utf-8"))}
    print(f"Loaded {len(emails)} emails\n")

    topic_ok = action_ok = urgency_ok = done = 0
    for email in emails:
        try:
            label = classify(email)
        except Exception as error:  # keep going if one email fails
            print(f"[ERROR] {email.file_name}: {error}\n")
            continue

        want = expected.get(email.file_name, {})
        t = label.topic == want.get("topic")
        a = label.action_required == want.get("action_required")
        u = label.urgency == want.get("urgency")
        topic_ok += t
        action_ok += a
        urgency_ok += u
        done += 1

        mark = lambda ok: "OK " if ok else "XX "
        print(email.file_name)
        print(f"  {mark(t)}topic:   {label.topic:<11} (expected {want.get('topic')})")
        print(f"  {mark(u)}urgency: {label.urgency:<11} (expected {want.get('urgency')})")
        print(f"  {mark(a)}action:  {str(label.action_required):<11} (expected {want.get('action_required')})")
        print(f"     confidence {label.confidence:.2f} - {label.reason}\n")
        time.sleep(6)  # be gentle with free-tier rate limits

    if done:
        print("=" * 50)
        print(f"Topic accuracy:   {topic_ok}/{done}")
        print(f"Urgency accuracy: {urgency_ok}/{done}")
        print(f"Action accuracy:  {action_ok}/{done}")


if __name__ == "__main__":
    main()
