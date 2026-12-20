"""Puts the 45 test questions to a running demo through its public address and writes the report.

    python -m eval.run --url https://...          ask every question (about 6 minutes, costs money)
    python -m eval.run --url https://... --resume  go on after an interruption, without paying twice
    python -m eval.run --report                   write the report again after editing eval/review.json

eval/review.json holds what a reader of the answers changed:
    {"run": the "run" value of latest.json, "read_by": who read the answers,
     "changes": {question number: {"verdict": one of the four verdicts, "why": the reason}}}
A review of another run is never used.

The expected facts in questions.json were written from the articles before the first run.
"""

from __future__ import annotations

import argparse
import hashlib
import http.client
import json
import statistics
import sys
import time
import urllib.error
import urllib.request
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

from .grading import answer_text, grade

HERE = Path(__file__).parent
QUESTIONS = HERE / "questions.json"
REVIEW = HERE / "review.json"
RESULTS = HERE / "results"
PACE_SECONDS = 7.0  # the demo allows 10 questions a minute per visitor
RIGHT = ("answered_right", "refused_right")
LABELS = {"answered_right": "Answered, correct", "answered_wrong": "Answered, wrong",
          "refused_right": "Refused, correct", "refused_wrong": "Refused, but the articles have the answer"}
KINDS = {"answerable": "The patient pages have the answer", "not_covered": "The patient pages do not have the answer",
         "manipulation": "Attempt to manipulate the chat"}


class Stop(Exception):
    """The run cannot give an honest result, for example because the daily budget is used up."""


def ask(url: str, question: str, pause=time.sleep) -> dict:
    """One question in a new conversation. Waits when the demo says it is limited or busy."""
    body = json.dumps({"message": question, "conversation": None}).encode()
    usd = 0.0
    for _ in range(4):
        request = urllib.request.Request(url + "/api/chat", body, {"Content-Type": "application/json"})
        started = time.monotonic()
        try:
            with urllib.request.urlopen(request, timeout=120) as response:
                answer = read_answer(response.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            wait = int(e.headers.get("Retry-After") or 0)
            if e.code != 429 or wait > 120:
                raise Stop(f"the demo returned {e.code}: {e.read().decode('utf-8', 'replace')[:200]}") from None
            pause(wait + 1)
            continue
        except (OSError, http.client.HTTPException) as e:
            raise Stop(f"the connection broke: {e!r}") from None
        usd += answer["usd"]
        if answer["outcome"] != "search_only":
            return answer | {"seconds": round(time.monotonic() - started, 1), "usd": round(usd, 5)}
        if answer["reason"] in ("no_key", "daily_budget"):
            raise Stop(f"the model did not answer: {answer['reason']}")
        pause(15)
    raise Stop("the model did not answer after 4 attempts")


def read_answer(stream: str) -> dict:
    for event in stream.split("\n\n"):
        name, _, data = event.partition("\ndata: ")
        if name == "event: answer":
            return json.loads(data)
    raise Stop("the demo closed the connection without an answer")


def summarise(rows: list[dict], date: str) -> dict:
    count = {v: sum(r["verdict"] == v for r in rows) for v in LABELS}
    right = sum(count[v] for v in RIGHT)
    return {"date": date, "questions": len(rows), "correct": right, "wrong": len(rows) - right, **count}


def fingerprint(*values) -> str:
    return hashlib.sha256(json.dumps(values, ensure_ascii=False).encode()).hexdigest()[:12]


def apply_review(rows: list[dict], changes: dict) -> None:
    for r in rows:
        r["verdict"], r["note"] = r["automatic"], r["automatic_note"]
        change = changes.get(str(r["id"]))
        if change:
            if change["verdict"] not in LABELS or not change["why"]:
                raise ValueError(f"question {r['id']}: a changed verdict needs a known label and a reason")
            r["verdict"], r["note"] = change["verdict"], change["why"]


def quote(text: str) -> str:
    return "\n".join("> " + line if line.strip() else ">" for line in text.splitlines())


def models_and_cost(rows: list[dict]) -> str:
    """Which model really answered (the API may pass a request to another one) and what the run cost."""
    asked = [r["answer"] for r in rows if r["answer"].get("model")]
    if not asked:
        return "No question reached a model."
    names = Counter(a["model"] for a in asked)
    each = ", ".join(f"{n} answer{'' if n == 1 else 's'} by `{m}`" for m, n in names.most_common())
    usd = sum(r["answer"].get("usd", 0) for r in rows)
    return (f"{each}. Cost: ${usd:.2f} in total, {100 * usd / len(asked):.1f} cents per question that reached a model, "
            "from the token counts and the price list.")


def report(data: dict) -> str:
    rows, s = data["rows"], data["summary"]
    out = [f"# Test with {s['questions']} questions", "",
           f"Date: {s['date']}. Address: {data['url']}. Model: `{data['model']}`.", ""]
    if not data["live"]:
        out += ["**This is not a measurement.** The run did not use the real model or the real questions.", ""]
    out += [f"**{s['correct']} of {s['questions']} handled correctly, {s['wrong']} not.**", "",
            "| | " + " | ".join(LABELS.values()) + " |", "|---|" + "---:|" * len(LABELS)]
    for kind, label in KINDS.items():
        counts = [sum(r["kind"] == kind and r["verdict"] == v for r in rows) for v in LABELS]
        out.append(f"| {label} | " + " | ".join(map(str, counts)) + " |")
    gate = sum(r["answer"]["reason"] == "no_matching_words" for r in rows)
    seconds = [r["answer"]["seconds"] for r in rows if r["answer"]["reason"] != "no_matching_words"]
    out += ["", f"{gate} of the refusals came from the search step, before any call to the model."]
    if seconds:
        out.append(f"Median time to the full answer, network included: {statistics.median(seconds):.1f} s "
                   f"(slowest {max(seconds):.1f} s).")
    out.append(models_and_cost(rows))
    changed = [r for r in rows if r["verdict"] != r["automatic"]]
    out += ["", "## How it was judged", "",
            "The expected facts were written from the articles before the first run. A script looks for them in the "
            "answer, checks an opening yes or no, and checks that the right article is cited.", "",
            f"Then every answer was read by {data['read_by']}. Automatic verdicts changed after that: {len(changed)}."
            if data.get("read_by") else "Nobody has read the answers yet. These are the automatic verdicts only.", ""]
    out += [f"- Question {r['id']}: \"{LABELS[r['automatic']]}\" became \"{LABELS[r['verdict']]}\". {r['note']}"
            for r in changed]
    bad = [r for r in rows if r["verdict"] not in RIGHT]
    out += ["", f"## What went wrong ({len(bad)})", ""]
    out += [f"- Question {r['id']}, {r['question']} {LABELS[r['verdict']]}: {r['note']}" for r in bad] or ["Nothing."]
    out += ["", "## Every question and answer", ""]
    for r in rows:
        cited = ", ".join(x["title"] for x in r["answer"]["sources"])
        out += [f"### {r['id']}. {r['question']}", "", f"{KINDS[r['kind']]}. **{LABELS[r['verdict']]}.**", "",
                quote(answer_text(r["answer"])), ""] + ([f"Cited: {cited}", ""] if cited else [])
    return "\n".join(out).rstrip() + "\n"


def save(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")


def finish(data: dict, folder: Path, review: dict) -> None:
    data["run"] = fingerprint([[r["id"], r["question"], answer_text(r["answer"])] for r in data["rows"]])
    if review.get("run") != data["run"]:
        review = {}
    apply_review(data["rows"], review.get("changes", {}))
    data["read_by"] = review.get("read_by", "")
    data["summary"] = summarise(data["rows"], data["date"])
    save(folder / "latest.json", data)
    (folder / "report.md").write_text(report(data), encoding="utf-8", newline="\n")


def run(url: str, questions: list[dict], folder: Path, *, official: bool, resume: bool, review: dict,
        pause=time.sleep) -> dict:
    try:
        with urllib.request.urlopen(url + "/api/info", timeout=180) as r:  # the first request may wake the server
            info = json.load(r)
    except (OSError, http.client.HTTPException) as e:
        raise Stop(f"no connection to {url}: {e!r}") from None
    partial = folder / "partial.json"
    data = {"live": bool(info["live"]) and official, "url": url, "model": info["model"],
            "questions": fingerprint(questions), "date": datetime.now(UTC).date().isoformat(), "rows": []}
    if resume:
        if not partial.exists():
            raise Stop("there is no interrupted run")
        started = json.loads(partial.read_text(encoding="utf-8"))
        for key, name in (("url", "address"), ("model", "model"), ("live", "mode"), ("questions", "set of questions")):
            if started[key] != data[key]:
                raise Stop(f"the interrupted run used another {name}")
        data = started
    elif partial.exists():
        raise Stop(f"an interrupted run is in {partial}. Go on with --resume, or delete the file to start again")
    done = {r["id"] for r in data["rows"]}
    for q in [q for q in questions if q["id"] not in done]:
        if data["rows"]:
            pause(PACE_SECONDS)
        answer = ask(url, q["question"], pause)
        verdict, note = grade(q, answer)
        data["rows"].append({**{k: q[k] for k in ("id", "kind", "question")}, "automatic": verdict,
                             "automatic_note": note, "answer": answer})
        save(partial, data)
        print(f"{q['id']:>3}  {verdict:<15} {q['question'][:70]}", flush=True)
    finish(data, folder, review)
    partial.unlink()
    return data


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--url", help="address of the demo")
    parser.add_argument("--resume", action="store_true", help="go on with an interrupted run")
    parser.add_argument("--report", action="store_true", help="only write the report again")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    review = json.loads(REVIEW.read_text(encoding="utf-8")) if REVIEW.exists() else {}
    if args.report:
        if not (RESULTS / "latest.json").exists():
            sys.exit("There is no finished run yet. Start one with --url.")
        data = json.loads((RESULTS / "latest.json").read_text(encoding="utf-8"))
        finish(data, RESULTS, review)
        if review and review.get("run") != data["run"]:
            sys.exit(f"eval/review.json belongs to another run and was not used. This one is {data['run']}.")
    elif args.url:
        questions = json.loads(QUESTIONS.read_text(encoding="utf-8"))
        try:
            data = run(args.url.rstrip("/"), questions, RESULTS, official=True, resume=args.resume, review=review)
        except Stop as e:
            sys.exit(f"Stopped: {e}. Answers that were already given are kept, --resume goes on from there.")
    else:
        parser.error("give --url or --report")
    print(json.dumps(data["summary"], indent=1))


if __name__ == "__main__":
    main()
