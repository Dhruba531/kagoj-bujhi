"""Run the sample papers through the REAL Sarvam APIs and check the answers.
Uses about 2 credits a paper.   uv run --env-file .env python -m scripts.try_live [name ...] [--voice] [--repeat 3]"""

import argparse
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from sarvamai.core.api_error import ApiError

from app import main, sarvam
from app.paper import numbers, numbers_match

SAMPLES = Path(main.__file__).parent / "static/samples"
# name: (deadlines that must be found, a number that must be in amounts, is it a scam)
EXPECT = {
    "bank_notice_en": ({"2027-01-15"}, None, False),
    "hospital_bill_en": ({"2026-12-24"}, "16450", False),
    "school_notice_en": ({"2027-01-07"}, "3200", False),
    "electricity_bill_bn": ({"2026-12-31"}, "3017", False),
    "land_notice_bn": ({"2027-01-12"}, None, False),
    "scam_letter_bn": (set(), "8500", True),
}


def run(name: str) -> tuple[bool, str]:
    dates, amount, scam = EXPECT[name]
    out = [f"\n=== {name}"]
    t0 = time.time()
    paper = sarvam.read_paper((SAMPLES / f"{name}.jpg").read_bytes(), "paper.jpg", "image/jpeg")
    t1 = time.time()
    card = main._explain(paper["lines"], paper["unsure"])
    t2 = time.time()
    out.append(f"read {t1 - t0:.1f}s ({len(paper['lines'])} lines), explain {t2 - t1:.1f}s | {card['topic']}")
    for key in ("sender", "summary", "actions", "deadlines", "amounts", "contacts", "scam_flags"):
        for i in card[key]:
            out.append(f"  {key:10} {'CHECK ' if i['check'] else ''}{i['text']} {i.get('date_iso') or ''} <- {[s['n'] for s in i['sources']]}")
    if card["unclear"]:
        out.append(f"  unclear    {card['unclear']}")
    found = {d["date_iso"] for d in card["deadlines"]}
    # The amount must be shown and must have passed the check against the paper.
    shown = {n for i in card["amounts"] if not i["check"] for n in numbers(i["text"])}
    others = {d["date_iso"] for d in card["other_dates"]}
    if others:
        out.append(f"  other dates {sorted(others)}")
    results = {"deadline": dates <= found, "date on screen": dates <= found | others, "amount": amount is None or amount in shown,
               "scam": bool(card["scam_flags"]) == scam}
    out.append("   " + "  ".join(f"{k}: {'ok' if v else 'WRONG'}" for k, v in results.items()))
    return all(results.values()), "\n".join(out)


QUESTIONS = [  # paper, question, words that must be in the answer (None: the paper doesn't say)
    ("bank_notice_en", "কোন ব্রাঞ্চে যেতে হবে?", "মিরপুর"),
    ("bank_notice_en", "সুদের হার কত?", None),
    ("electricity_bill_bn", "মোট কত টাকা দিতে হবে?", "৩,০১৭"),
    ("land_notice_bn", "সাথে কী কী নিতে হবে?", "দলিল"),
]


def questions() -> tuple[bool, str]:
    """Bulbul says each question, Saaras hears it, 105B answers it."""
    def read(name):
        data = (SAMPLES / f"{name}.jpg").read_bytes()
        return name, sarvam.read_paper(data, "paper.jpg", "image/jpeg")["lines"]

    def one(q):
        name, said, want = q
        heard = sarvam.hear(sarvam.speak(said), "question.mp3", "audio/mpeg")
        reply = main._ask(papers[name], main.Question(lines=papers[name], question=heard))
        ok = want in reply["text"] and numbers_match(reply["text"], papers[name]) if want else not reply["found"]
        return ok, f"  {'ok   ' if ok else 'WRONG'} said: {said}  heard: {heard}  answer: {'(not sure) ' if reply['check'] else ''}{reply['text']}"

    with ThreadPoolExecutor(4) as pool:
        papers = dict(pool.map(read, {q[0] for q in QUESTIONS}))
        results = list(pool.map(one, QUESTIONS))
    return all(ok for ok, _ in results), "\n".join(["\n=== spoken questions", *(text for _, text in results)])


def safely(label: str, job) -> tuple[bool, str]:
    try:
        return job()
    except sarvam.PaperError as e:
        return False, f"\n=== {label}\n  FAILED: {e.code}: {main.MESSAGES[e.code][1]}"
    except ApiError as e:
        return False, f"\n=== {label}\n  FAILED: HTTP {e.status_code}: {e.body}"


if __name__ == "__main__":
    args = argparse.ArgumentParser()
    args.add_argument("names", nargs="*", default=list(EXPECT))
    args.add_argument("--voice", action="store_true", help="also ask questions by voice")
    args.add_argument("--repeat", type=int, default=1, help="read each paper this many times; replies vary")
    opt = args.parse_args()
    jobs = {(n, i): lambda n=n: run(n) for i in range(opt.repeat) for n in opt.names}
    if opt.voice:
        jobs[("questions", 0)] = questions
    # Papers don't depend on each other, so read them at once. 6 stays far below the rate limits.
    passed = 0
    with ThreadPoolExecutor(6) as pool:
        for ok, text in pool.map(lambda j: safely(j[0][0], j[1]), jobs.items()):
            print(text, flush=True)
            passed += ok
    print(f"\n{passed}/{len(jobs)} passed")
    sys.exit(passed != len(jobs))
