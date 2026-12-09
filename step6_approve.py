"""Step 6: the full workflow with the Validator and human approval.

    python step6_approve.py --file email_01                (you approve, edit or reject the reply)
    python step6_approve.py --file email_01 --auto approve (no typing: approve automatically)
    python step6_approve.py --file email_08                (guard pause first, then stop/restricted)
    python step6_approve.py --save-tone formal --save-signature "Daniel K."   (save preferences, then exit)
    python step6_approve.py --show-prefs
    python step6_approve.py --reset-prefs
"""
import argparse
from pathlib import Path

from app.email_loader import load_all_emails
from app.graph import build_graph, make_checkpointer, pause_kind, resume_email, run_email
from app.memory import load_prefs, reset_prefs, save_prefs

DATA = Path(__file__).parent / "data" / "sample_emails"
LINE = "  " + "-" * 56


def ask_guard(q: dict) -> str:
    print("\n  !!! INPUT GUARD:", q["question"])
    for r in q["reasons"]:
        print(f"    reason: {r}")
    for s in q["flagged"]:
        print(f"    flagged: \"{s}\"")
    return input("  Type 'stop' or 'restricted': ").strip().lower()


def show_for_approval(q: dict):
    print(f"\n  ===== HUMAN APPROVAL (round {q.get('round', 1)} of {q.get('max_rounds', 4)}) =====")
    if q.get("round", 1) == q.get("max_rounds", 4):
        print("  NOTE: last round - choosing 'edit' now will reject the reply automatically.")
    if q["tasks"]:
        print("  TASKS:")
        for t in q["tasks"]:
            print(f"    - {t['action']} | owner={t['owner']} | due={t['due_date']}")
    print("  DRAFT REPLY:")
    print(LINE)
    for line in q["draft"].splitlines():
        print(f"  {line}")
    print(LINE)
    if q["issues"]:
        print("  VALIDATOR:")
        for i in q["issues"]:
            tag = "BLOCK" if i["severity"] == "block" else "warn "
            print(f"    [{tag}] {i['where']}: {i['message']}")
    else:
        print("  VALIDATOR: no issues")
    if not q["can_approve"]:
        print("  -> Approval is not possible until the BLOCK issues are fixed. Edit or reject.")


def ask_approval(q: dict):
    show_for_approval(q)
    choice = input("  Type 'approve', 'edit' or 'reject': ").strip().lower()
    if choice != "edit":
        return choice
    print("  Type the new reply. Finish with a line containing only END:")
    lines = []
    while (line := input()) != "END":
        lines.append(line)
    return {"action": "edit", "text": "\n".join(lines)}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--file", default=None)
    p.add_argument("--limit", type=int, default=None)
    p.add_argument("--tone", choices=["formal", "friendly", "brief"], default=None, help="this run only")
    p.add_argument("--auto", choices=["approve", "reject"], default=None, help="answer the approval pause automatically")
    p.add_argument("--guard", choices=["stop", "restricted"], default=None, help="answer the guard pause automatically")
    p.add_argument("--db", default=None, help="SQLite file for checkpoints, e.g. data/checkpoints.db")
    p.add_argument("--save-tone", choices=["formal", "friendly", "brief"])
    p.add_argument("--save-signature")
    p.add_argument("--show-prefs", action="store_true")
    p.add_argument("--reset-prefs", action="store_true")
    args = p.parse_args()

    # ----- preferences (saved only when you ask) -----
    if args.reset_prefs:
        reset_prefs()
        print("Preferences cleared:", load_prefs())
        return
    if args.save_tone or args.save_signature is not None:
        print("Saved:", save_prefs(tone=args.save_tone, signature=args.save_signature))
        return
    prefs = load_prefs()
    if args.show_prefs:
        print("Current preferences:", prefs)
        return
    tone = args.tone or prefs["tone"]

    # ----- run emails -----
    app = build_graph(checkpointer=make_checkpointer(args.db))
    emails = load_all_emails(DATA)
    if args.file:
        emails = [e for e in emails if args.file in e.file_name]
    if args.limit:
        emails = emails[: args.limit]

    for email in emails:
        print("=" * 60)
        print(f"{email.file_name}   (tone={tone}, sign-off={prefs['signature'] or 'first name'})")
        result = run_email(app, email, tone=tone, signature=prefs["signature"])

        while (kind := pause_kind(result)) is not None:   # keep answering pauses until the graph finishes
            q = result["__interrupt__"][0].value
            if kind == "guard":
                answer = args.guard or ask_guard(q)
            else:
                if args.auto:
                    show_for_approval(q)
                    answer = args.auto
                    print(f"  (auto: {answer})")
                else:
                    answer = ask_approval(q)
            result = resume_email(app, result["thread_id"], answer)

        print()
        for step in result["trace"]:
            print(f"  -> {step}")
        for err in result.get("errors", []):
            print(f"  [ERROR] {err}")
        if result.get("summary"):
            print(f"  SUMMARY: {result['summary'].one_line}")
        if result.get("final_reply"):
            print("  APPROVED REPLY (ready to copy):")
            print(LINE)
            for line in result["final_reply"].splitlines():
                print(f"  {line}")
            print(LINE)
        elif result.get("approval") == "rejected":
            print("  Reply REJECTED - nothing will be sent or exported.")


if __name__ == "__main__":
    main()
