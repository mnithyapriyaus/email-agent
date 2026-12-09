"""Step 3: run emails through the full LangGraph workflow and show which route each one takes.

Run from the email-agent folder:
    python step3_graph.py --draw              (print the graph as a Mermaid diagram, no model calls)
    python step3_graph.py --file email_02     (an FYI email: should stop after the summary)
    python step3_graph.py --file email_01     (an action email: should go on to the extractor)
    python step3_graph.py --limit 3
    python step3_graph.py                     (all 10 emails, about 25 model calls)
"""
import argparse
import json
import time
from pathlib import Path

from app.email_loader import load_all_emails
from app.graph import build_graph, run_email

DATA = Path(__file__).parent / "data" / "sample_emails"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--file", default=None)
    parser.add_argument("--draw", action="store_true", help="print the graph diagram and stop")
    args = parser.parse_args()

    app = build_graph()
    if args.draw:
        print(app.get_graph().draw_mermaid())
        print("\nPaste the text above into https://mermaid.live to see the diagram.")
        return

    emails = load_all_emails(DATA)
    if args.file:
        emails = [e for e in emails if args.file in e.file_name]
    if args.limit:
        emails = emails[: args.limit]
    expected = {r["file"]: r for r in json.load(open(DATA / "expected_labels.json", encoding="utf-8"))}

    route_ok = done = 0
    for email in emails:
        print("=" * 60)
        print(email.file_name)
        result = run_email(app, email)

        for step in result["trace"]:
            print(f"  -> {step}")
        if result.get("summary"):
            print(f"  SUMMARY: {result['summary'].one_line}")
        for t in result.get("tasks", []):
            print(f"  TASK: {t.action} | owner={t.owner} | due={t.due_date}")
        for err in result.get("errors", []):
            print(f"  [ERROR] {err}")

        want_action = expected.get(email.file_name, {}).get("action_required")
        want_route = "extract" if want_action else "summary_only"
        ok = result["route"] == want_route
        route_ok += ok
        done += 1
        print(f"  {'OK' if ok else 'XX'} route = {result['route']} (expected {want_route})")
        time.sleep(15)  # 3 model calls per email: stay under rate limits

    if done:
        print("=" * 60)
        print(f"Correct routes: {route_ok}/{done}")


if __name__ == "__main__":
    main()
