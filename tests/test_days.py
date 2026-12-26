"""Questions about a day: "can I pay on 5 January?". The wrong answers here are real ones."""

from datetime import date

import pytest

from app import main, sarvam
from app.paper import asked_day, bangla_digits, nfc, parse_answer
from tests.test_api import web  # noqa: F401
from tests.test_safety import BILL

TODAY = date(2026, 12, 24)
SOCIETY = ["Shapla Housing Society", "Date: 22 December 2026",
           "The new collection system will be opened on 10 January 2027. Residents are instructed NOT to make any payment before that date.",
           "The service charge of Tk 3,600 shall be paid between 10 and 25 January 2027."]


@pytest.fixture(autouse=True)
def _on_the_24th(monkeypatch):
    monkeypatch.setattr(main, "_today", lambda: TODAY)


@pytest.mark.parametrize("question", [
    "৫ জানুয়ারি টাকা দিলে হবে?", "পাঁচ জানুয়ারি দিলে হবে?", "জানুয়ারির ৫ তারিখে দিলে হবে?", "৫ তারিখে দিলে হবে?", "পাঁচ তারিখে দিব?", "Can I pay on 5 January?"])
def test_ways_to_name_a_day(question):
    notes = asked_day(question, SOCIETY, TODAY).notes
    assert notes == ["5 January 2027 is BEFORE 10 January 2027 (line 3)", "5 January 2027 is BEFORE 10 January 2027 (line 4)",
                     "5 January 2027 is BEFORE 25 January 2027 (line 4)"]


def test_today_and_no_day():
    assert asked_day("আজকে দেওয়া যাবে?", SOCIETY, TODAY).notes[:2] == [
        "Today is 24 December 2026", "24 December 2026 is BEFORE 10 January 2027 (line 3)"]
    assert "25 December 2026" in asked_day("কালকে দিলে চলবে?", SOCIETY, TODAY).notes[0]
    for q in ("সকালে কখন খোলা?", "কে পাঠিয়েছে?", "৩০ ফেব্রুয়ারি দিলে?", "৫ জন গেলে হবে?"):
        assert asked_day(q, SOCIETY, TODAY).notes == []
    assert asked_day("৫ জানুয়ারি দিলে হবে?", ["Pay at the counter."], TODAY).notes == []


@pytest.mark.parametrize("question, left_out, applies", [
    ("৫ জানুয়ারি দিলে কত?", [4], [3]), ("১৫ জানুয়ারি দিলে কত?", [3], [4]), ("২০ ডিসেম্বর দিলে কত?", [3, 4], []), ("আজকে দিলে কত?", [3, 4], [])])
def test_only_the_penalty_for_that_day_is_shown_to_the_model(question, left_out, applies):
    seen = asked_day(question, BILL, TODAY).lines
    assert [i for i, line in enumerate(seen, 1) if line.startswith("[left out")] == left_out
    assert [i for i, line in enumerate(seen, 1) if line.startswith("[applies")] == applies
    assert seen[1] == BILL[1] and seen[4] == BILL[4]


def test_a_line_with_two_prices_is_left_alone():
    lines = ["Pay Tk 2,086 by 28/12/2026, or Tk 2,180 after 28/12/2026."]
    assert asked_day("২০ ডিসেম্বর দিলে কত?", lines, TODAY).lines == lines


def ask(web, monkeypatch, lines, question, *replies):  # noqa: F811
    left = list(replies)
    monkeypatch.setattr(sarvam, "answer_from_paper", lambda *a: parse_answer(left.pop(0)))
    return web.post("/api/ask", json={"lines": lines, "question": question}).json(), left


def test_not_in_the_paper_is_asked_again(web, monkeypatch):  # noqa: F811
    right = "না, ১০ জানুয়ারির আগে টাকা দিতে নিষেধ করা হয়েছে।"
    reply, _ = ask(web, monkeypatch, SOCIETY, "৫ জানুয়ারি দিলে হবে?", "MISSING: এই কথাটা কাগজে লেখা নেই।", f"FOUND [3]: {right}")
    assert reply["found"] and reply["text"] == right and not reply["check"]
    reply, left = ask(web, monkeypatch, SOCIETY, "সুদ কত?", *["MISSING: এই কথাটা কাগজে লেখা নেই।"] * 2, "unused")
    assert not reply["found"] and left == ["unused"]  # twice, and not more


@pytest.mark.parametrize("answer, check", [
    ("৫ জানুয়ারি ২০২৭ তারিখে দিলে জরিমানাসহ ২,১৮০ টাকা দিতে হবে।", False), ("৫ জানুয়ারির মধ্যে দিলে জরিমানাসহ ২,১৮০ টাকা দিতে হবে।", False),
    ("৫ জানুয়ারি দিলে ২,২৭৫ টাকা দিতে হবে।", True), ("শেষ তারিখ ৫ জানুয়ারি।", True), ("হ্যাঁ, ৫ জানুয়ারি দিলে হবে।", True)])
def test_repeating_the_day_is_fine_but_a_wrong_price_is_not(web, monkeypatch, answer, check):  # noqa: F811
    reply, _ = ask(web, monkeypatch, BILL, "৫ জানুয়ারি দিলে কত?", *[f"FOUND [3, 4]: {answer}"] * 2)
    assert reply["check"] == check


def test_the_letters_date_is_not_today(web, monkeypatch):  # noqa: F811
    reply, _ = ask(web, monkeypatch, SOCIETY, "আজকে টাকা দেওয়া যাবে?", "FOUND [2, 3]: না, আজ ২২ ডিসেম্বর ২০২৬। ১০ জানুয়ারির আগে টাকা দেওয়া যাবে না।")
    assert "আজ ২৪ ডিসেম্বর ২০২৬" in reply["text"] and "২২" not in reply["text"] and not reply["check"]


@pytest.mark.parametrize("answer, now", [
    ("আইজকা ১০/১২/২০২৬ তারিখে বিলের ইস্যু হয়েছে। ৩০/১২/২০২৬ পর্যন্ত ১,৯৮০ টাকা।", "১০/১২/২০২৬ তারিখে বিলের ইস্যু হয়েছে। ৩০/১২/২০২৬ পর্যন্ত ১,৯৮০ টাকা।"),
    ("আজ ১০ ডিসেম্বরে বিল দেওয়া হয়েছে।", "১০ ডিসেম্বরে বিল দেওয়া হয়েছে।"),
    ("আইজকা ১০/১২/২০২৬, তাই সময় শেষ হয় নাই।", "আইজকা ২৪ ডিসেম্বর ২০২৬, তাই সময় শেষ হয় নাই।"),
    ("আজ ১০ ডিসেম্বর তারিখে বিল দিলে ১,৯৮০ টাকা।", "আজ ২৪ ডিসেম্বর ২০২৬ তারিখে বিল দিলে ১,৯৮০ টাকা।"),
    ("আজ ২৪ ডিসেম্বর তারিখে নোটিশ দেওয়া হয়েছে।", "আজ ২৪ ডিসেম্বর তারিখে নোটিশ দেওয়া হয়েছে।")])
def test_what_happened_on_another_day_was_not_today(answer, now):
    day = asked_day("আইজকা দিলে কত ট্যাকা লাগবো?", ["ইস্যুর তারিখ: ১০/১২/২০২৬", "৩০/১২/২০২৬ পর্যন্ত | ১,৯৮০"], date(2026, 12, 24))
    assert bangla_digits(day.with_today(nfc(answer))) == nfc(now)


def test_no_as_an_answer_is_not_missing():
    assert parse_answer("FOUND [3]: না, দেওয়া যাবে না।") == {"found": True, "answer": "না, দেওয়া যাবে না।", "lines": [3]}
    assert parse_answer("MISSING: কাগজে লেখা নেই।")["found"] is False
    assert parse_answer("FOUND: দেওয়া যাবে।")["lines"] == []
