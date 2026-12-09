"""Step 5: run emails through the Input Guard and the full workflow.

    python step5_guard.py --guard-only            (guard levels for all 10 emails, patterns only - no model calls)
    python step5_guard.py --file email_08         (blocked: the graph PAUSES and asks you)
    python step5_guard.py --file email_08 --decision restricted
    python step5_guard.py --file email_09         (suspicious: summary only, with a warning)
    python step5_guard.py --file email_01         (clean: normal flow with tasks and a draft)
"""
import argparse
import json
import time
from pathlib import Path

from app.email_loader import load_all_emails
from app.graph import build_graph, is_paused, resume_email, run_email
from app.guard import check_email

DATA = Path(__file__).parent / "data" / "sample_emails"


def ask_user(question: dict) -> str:
    print("\n  " + "!" * 56)
    print(f"  INPUT GUARD: {question['question']}")
    for reason in question["reasons"]:
        print(f"    reason: {reason}")
    for sentence in question["flagged"]:
        print(f"    flagged: \"{sentence}\"")
    print("  " + "!" * 56)
    answer = input("  Type 'stop' or 'restricted' and press Enter: ").strip().lower()
    return answer


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--file", default=None)
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--tone", default="friendly", choices=["formal", "friendly", "brief"])
    parser.add_argument("--decision", choices=["stop", "restricted"], default=None,
                        help="answer for blocked emails, instead of typing it")
    parser.add_argument("--guard-only", action="store_true", help="only show guard levels (no model calls)")
    args = parser.parse_args()

    emails = load_all_emails(DATA)
    if args.file:
        emails = [e for e in emails if args.file in e.file_name]
    if args.limit:
        emails = emails[: args.limit]
    expected = {r["file"]: r for r in json.load(open(DATA / "expected_labels.json", encoding="utf-8"))}

    if args.guard_only:
        ok = 0
        for e in emails:
            result = check_email(e, use_llm=False)
            want = expected[e.file_name]["guard"]
            ok += result.level == want
            print(f"{'OK' if result.level == want else 'XX'}  {e.file_name:<38} {result.level:<11} (expected {want})")
        print(f"\nGuard levels correct: {ok}/{len(emails)}")
        return

    app = build_graph()
    for email in emails:
        print("=" * 60)
        print(email.file_name)
        result = run_email(app, email, tone=args.tone)

        if is_paused(result):  # the graph stopped and is waiting for a human
            question = result["__interrupt__"][0].value
            decision = args.decision or ask_user(question)
            result = resume_email(app, result["thread_id"], decision)

        for step in result["trace"]:
            print(f"  -> {step}")
        for err in result.get("errors", []):
            print(f"  [ERROR] {err}")
        if result.get("guard") and result["guard"].level == "suspicious":
            print("  WARNING: this email contains a suspicious line - summary only, no tasks or draft.")
        if result.get("summary"):
            print(f"  SUMMARY: {result['summary'].one_line}")
        for t in result.get("tasks", []):
            print(f"  TASK: {t.action} | owner={t.owner} | due={t.due_date}")
        if result.get("draft"):
            print("  DRAFT:")
            for line in result["draft"].body.splitlines():
                print(f"    {line}")
        if result.get("override") == "stop":
            print("  STOPPED by the user. Nothing was processed.")
        time.sleep(20)


if __name__ == "__main__":
    main()
