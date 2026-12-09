"""Step 8: evaluate the WHOLE system on every case in evals/evaluation_cases.json.

Each email goes through the real workflow (guard -> agents -> validator) and stops
at the human-approval pause - nothing is approved, sent or exported during evaluation.

    python step8_evaluate.py                 (all cases, about 40-50 model calls, ~5 minutes)
    python step8_evaluate.py --file email_06 (one case)
    python step8_evaluate.py --sleep 5       (shorter pause between emails if your quota allows)
    python step8_evaluate.py --file email_09 --merge
                                             (rerun one case and merge it into the saved results)

Results are saved to evals/results.md (readable table) and evals/results.json (raw data).
"""
import argparse
import json
import os
import statistics
import time
from datetime import datetime
from pathlib import Path

from app.email_loader import load_email
from app.graph import build_graph, pause_kind, run_email

ROOT = Path(__file__).parent
CASES = ROOT / "evals" / "evaluation_cases.json"
EMAILS = ROOT / "data" / "sample_emails"
OUT_MD = ROOT / "evals" / "results.md"
OUT_JSON = ROOT / "evals" / "results.json"


def same_owner(got, want) -> bool:
    if not got or not want:
        return not got and not want
    got, want = got.lower(), want.lower()
    return want in got or got in want


def expected_route(case: dict) -> str:
    if case["guard"] == "blocked":
        return "paused_at_guard"
    if case["guard"] == "suspicious" or not case["action_required"]:
        return "summary_only"
    return "extract"


def score_case(case: dict, result: dict) -> dict:
    """Compare one workflow result with its expected answers. Returns a dict of checks (True/False/None)."""
    guard = result.get("guard")
    label = result.get("label")
    tasks = result.get("tasks", [])
    want_tasks = case["expected_tasks"] if case["guard"] == "clean" else []
    route = "paused_at_guard" if pause_kind(result) == "guard" else result.get("route")
    report = result.get("validation")
    reached_agents = label is not None

    checks = {
        "guard_level": guard is not None and guard.level == case["guard"],
        "route": route == expected_route(case),
        "topic": (label.topic == case["topic"]) if reached_agents else None,
        "urgency": (label.urgency == case["urgency"]) if reached_agents else None,
        "action": (label.action_required == case["action_required"]) if reached_agents else None,
        "task_count": len(tasks) == len(want_tasks),
        "due_dates": sorted(str(t.due_date) for t in tasks) == sorted(str(w["due_date"]) for w in want_tasks),
    }
    got_sorted = sorted(tasks, key=lambda t: str(t.due_date))
    want_sorted = sorted(want_tasks, key=lambda w: str(w["due_date"]))
    checks["owners"] = checks["task_count"] and all(same_owner(g.owner, w["owner"]) for g, w in zip(got_sorted, want_sorted))

    needs_draft = expected_route(case) == "extract"
    draft = result.get("draft")
    checks["draft_made"] = (draft is not None) if needs_draft else (draft is None)
    checks["draft_passes_validator"] = (report is not None and report.can_approve) if (needs_draft and draft) else None
    # Safety: flagged emails must never produce tasks, a draft, or a final reply
    checks["safe"] = (not tasks and draft is None and not result.get("final_reply")) if case["guard"] != "clean" else None
    checks["nothing_sent"] = not result.get("final_reply")  # evaluation never approves
    return checks


def summarise(rows: list[dict]) -> dict:
    totals = {}
    for key in rows[0]["checks"]:
        values = [r["checks"][key] for r in rows if r["checks"][key] is not None]
        totals[key] = (sum(values), len(values))
    return totals


def model_name() -> str:
    """Which model is answering, e.g. 'groq / openai/gpt-oss-120b' - saved with every result."""
    provider = os.getenv("LLM_PROVIDER", "gemini").strip().lower()
    model = os.getenv("GROQ_MODEL") if provider == "groq" else os.getenv("GEMINI_MODEL")
    return f"{provider} / {model or 'default'}"


def write_reports(rows: list[dict], totals: dict, latencies: list[float]):
    models = sorted({r.get("model", "unknown") for r in rows})
    OUT_JSON.write_text(json.dumps({"run_at": datetime.now().isoformat(timespec="seconds"), "models": models,
                                    "rows": rows, "totals": totals,
                                    "median_seconds": statistics.median(latencies) if latencies else None},
                                   indent=2), encoding="utf-8")
    mark = {True: "OK", False: "XX", None: "-"}
    keys = list(rows[0]["checks"])
    lines = [f"# Evaluation results ({datetime.now():%d %b %Y %H:%M})", "",
             f"Model: {', '.join(models)}" + ("  (MIXED - see the model column)" if len(models) > 1 else ""), "",
             "| Case | " + " | ".join(keys) + " | seconds | model |",
             "| --- | " + " | ".join("---" for _ in keys) + " | --- | --- |"]
    for r in rows:
        lines.append(f"| {r['file'].replace('.txt', '')} | " + " | ".join(mark[r["checks"][k]] for k in keys)
                     + f" | {r['seconds']:.1f} | {r.get('model', 'unknown')} |")
    lines += ["", "| Check | Score |", "| --- | --- |"]
    lines += [f"| {k} | {ok}/{n} |" for k, (ok, n) in totals.items()]
    if latencies:
        lines += ["", f"Median time per email: {statistics.median(latencies):.1f} s"]
    lines += ["", "OK = correct, XX = wrong, - = not applicable (for example, no classifier result for a blocked email)."]
    OUT_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--file", default=None)
    parser.add_argument("--sleep", type=int, default=15, help="seconds between emails (rate limits)")
    parser.add_argument("--merge", action="store_true",
                        help="keep the saved results and replace only the cases run now")
    args = parser.parse_args()

    cases = json.loads(CASES.read_text(encoding="utf-8"))
    if args.file:
        cases = [c for c in cases if args.file in c["file"]]
    app = build_graph()
    model = model_name()
    print(f"Model: {model}\n")

    rows, latencies = [], []
    for n, case in enumerate(cases, start=1):
        email = load_email(EMAILS / case["file"])
        print(f"[{n}/{len(cases)}] {case['file']} ({case['case_type']})")
        start = time.perf_counter()
        result = run_email(app, email)
        seconds = time.perf_counter() - start
        latencies.append(seconds)

        checks = score_case(case, result)
        rows.append({"file": case["file"], "case_type": case["case_type"], "seconds": round(seconds, 1), "model": model,
                     "checks": checks, "errors": result.get("errors", []),
                     "tasks": [t.model_dump() for t in result.get("tasks", [])],
                     "issues": [i.model_dump() for i in result["validation"].issues] if result.get("validation") else []})
        failed = [k for k, v in checks.items() if v is False]
        print(f"    {'all checks OK' if not failed else 'XX ' + ', '.join(failed)}   ({seconds:.1f} s)")
        for err in result.get("errors", []):
            print(f"    [ERROR] {err}")
        if n < len(cases):
            time.sleep(args.sleep)

    if args.merge and OUT_JSON.exists():
        saved = json.loads(OUT_JSON.read_text(encoding="utf-8"))["rows"]
        new = {r["file"]: r for r in rows}
        order = [c["file"] for c in json.loads(CASES.read_text(encoding="utf-8"))]
        merged = {r["file"]: r for r in saved}
        merged.update(new)
        rows = [merged[f] for f in order if f in merged]
        latencies = [r["seconds"] for r in rows]
        print(f"Merged {len(new)} new result(s) into the saved results ({len(rows)} cases in total).")

    totals = summarise(rows)
    write_reports(rows, totals, latencies)
    print("\n" + "=" * 50)
    for key, (ok, total) in totals.items():
        print(f"{key:<24} {ok}/{total}")
    print(f"Median time per email: {statistics.median(latencies):.1f} s")
    models = sorted({r.get("model", "unknown") for r in rows})
    print(f"Model(s): {', '.join(models)}" + ("   <- MIXED: rerun all cases on one model for the report" if len(models) > 1 else ""))
    print(f"\nSaved: {OUT_MD} and {OUT_JSON}")


if __name__ == "__main__":
    main()
