"""Step 4: run the full workflow, now including the Reply Drafter with RAG.

First, build the template store (once):
    python -m app.rag.ingest

Then:
    python step4_draft.py --file email_01                 (one email, friendly tone)
    python step4_draft.py --file email_06 --tone brief
    python step4_draft.py --file email_02                 (FYI email: no draft expected)
    python step4_draft.py --limit 3
"""
import argparse
import time
from pathlib import Path

from app.email_loader import load_all_emails
from app.graph import build_graph, run_email

DATA = Path(__file__).parent / "data" / "sample_emails"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--file", default=None)
    parser.add_argument("--tone", default="friendly", choices=["formal", "friendly", "brief"])
    args = parser.parse_args()

    app = build_graph()
    emails = load_all_emails(DATA)
    if args.file:
        emails = [e for e in emails if args.file in e.file_name]
    if args.limit:
        emails = emails[: args.limit]

    for email in emails:
        print("=" * 60)
        print(email.file_name)
        result = run_email(app, email, tone=args.tone)
        for step in result["trace"]:
            print(f"  -> {step}")
        for err in result.get("errors", []):
            print(f"  [ERROR] {err}")

        draft = result.get("draft")
        if draft:
            print(f"\n  DRAFT ({draft.tone}) based on templates: {draft.template_sources or 'none'}")
            print("  " + "-" * 56)
            for line in draft.body.splitlines():
                print(f"  {line}")
            print("  " + "-" * 56)
            for q in draft.open_questions:
                print(f"  ? CHECK BEFORE SENDING: {q}")
        else:
            print("\n  No draft (information-only or security email).")
        time.sleep(20)  # 4 model calls per email: stay under rate limits


if __name__ == "__main__":
    main()
