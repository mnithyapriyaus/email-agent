"""Step 2: run the Summariser and Task Extractor, and check tasks against the answer key.

Run from the email-agent folder:
    python step2_extract.py                 (all 10 emails, about 20 model calls)
    python step2_extract.py --limit 3       (first 3 emails only - saves quota)
    python step2_extract.py --file email_06 (only emails whose name contains "email_06")
"""
import argparse
import json
import time
from pathlib import Path

from app.agents.extractor import extract_tasks
from app.agents.summariser import summarise
from app.email_loader import load_all_emails

DATA = Path(__file__).parent / "data" / "sample_emails"


def same_owner(got, want) -> bool:
    """Owners match if both are empty, or one name contains the other (e.g. 'Daniel' vs 'Daniel Kim')."""
    if not got or not want:
        return not got and not want
    got, want = got.lower(), want.lower()
    return want in got or got in want


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=None, help="only run the first N emails")
    parser.add_argument("--file", default=None, help="only run emails whose file name contains this text")
    parser.add_argument("--no-summary", action="store_true", help="skip the Summariser to save quota")
    args = parser.parse_args()

    emails = load_all_emails(DATA)
    if args.file:
        emails = [e for e in emails if args.file in e.file_name]
    if args.limit:
        emails = emails[: args.limit]
    expected = {r["file"]: r for r in json.load(open(DATA / "expected_labels.json", encoding="utf-8"))}

    count_ok = dates_ok = owners_ok = done = 0
    for email in emails:
        print("=" * 60)
        print(f"{email.file_name}   (sent {email.sent_at})")
        try:
            if not args.no_summary:
                s = summarise(email)
                print(f"  SUMMARY: {s.one_line}")
                for p in s.key_points:
                    print(f"    - {p}")
                time.sleep(6)

            tasks = extract_tasks(email, verbose=True)
        except Exception as error:
            print(f"  [ERROR] {error}")
            continue

        want = expected.get(email.file_name, {}).get("expected_tasks", [])
        print(f"  TASKS: found {len(tasks)}, expected {len(want)}")
        for t in tasks:
            print(f"    - {t.action}")
            print(f"        owner={t.owner}  due_text={t.due_text!r}  due_date={t.due_date}  conf={t.confidence:.2f}")

        # Score: same number of tasks, same set of due dates, owners matched in order of due date
        n_ok = len(tasks) == len(want)
        got_dates = sorted(str(t.due_date) for t in tasks)
        want_dates = sorted(str(w["due_date"]) for w in want)
        d_ok = got_dates == want_dates
        got_sorted = sorted(tasks, key=lambda t: str(t.due_date))
        want_sorted = sorted(want, key=lambda w: str(w["due_date"]))
        o_ok = n_ok and all(same_owner(g.owner, w["owner"]) for g, w in zip(got_sorted, want_sorted))

        print(f"  {'OK' if n_ok else 'XX'} task count   {'OK' if d_ok else 'XX'} due dates {got_dates} (expected {want_dates})"
              f"   {'OK' if o_ok else 'XX'} owners")
        count_ok += n_ok
        dates_ok += d_ok
        owners_ok += o_ok
        done += 1
        time.sleep(6)  # stay under free-tier rate limits

    if done:
        print("=" * 60)
        print(f"Task count correct: {count_ok}/{done}")
        print(f"Due dates correct:  {dates_ok}/{done}")
        print(f"Owners correct:     {owners_ok}/{done}")


if __name__ == "__main__":
    main()
