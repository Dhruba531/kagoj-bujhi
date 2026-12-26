"""Papers the app had never seen: a gas bill with price steps, a postponed exam, a lab report, new scams.
Everything is made up, but the wrong answers are real ones from Sarvam 105B."""

from datetime import date

import pytest
from starlette.requests import Request

from app import main, sarvam
from app.hours import about_hours
from app.layout import Block, Page, merge
from app.paper import _called_off, _spans_of_time, asked_day, bangla_digits, block_to_lines, called_off, ground, in_days, mask_private, mask_rows, nfc, numbers_match, other_dates, parse_answer, parse_card, pay_once, tidy, with_a_date
from app.safety import (asks_meaning, for_model, not_done_yet, ordered_tests, real_flags, result_lines, scam_rules, without_diagnosis)
from tests.test_api import web  # noqa: F401

TODAY = date(2026, 12, 24)
GAS = ["ইস্যুর তারিখ: ১০/১২/২০২৬", "পরিশোধের সময় | প্রদেয় টাকা", "৩০/১২/২০২৬ পর্যন্ত | ১,৯৮০", "৩১/১২/২০২৬ হতে ১৫/০১/২০২৭ পর্যন্ত | ২,০৬০",
       "১৬/০১/২০২৭ হতে ৩১/০১/২০২৭ পর্যন্ত | ২,২৪০", "৩১/০১/২০২৭ এর পর সংযোগ বিচ্ছিন্ন করা হইবে এবং পুনঃসংযোগ ফি ১,১৫০ টাকা প্রদান করিতে হইবে।"]
EXAM = ["National Open College", "Date: 23 December 2026", "The Degree 2nd year examinations scheduled for 3, 5 and 7 January 2027 are hereby postponed due to unavoidable reasons.",
        "The examination of 3 January will now be held on 17 January 2027.", "The examinations from 10 January 2027 onwards will be held as per the original routine."]
LAB = ["LABORATORY REPORT", "Patient: Md. Jalal, Age 52. Ref. by: Dr. A. Karim, MBBS", "Test | Result | Unit | Reference range", "HbA1c | 8.7 | % | 4.0 - 5.6",
       "Fasting glucose | 9.8 | mmol/L | 3.9 - 6.1", "Please correlate clinically."]
DOCTOR = "Dr. A. Karim, MBBS, FCPS"


@pytest.fixture(autouse=True)
def _on_the_24th(monkeypatch):
    monkeypatch.setattr(main, "_today", lambda: TODAY)


def ask(web, monkeypatch, lines, question, *replies, **more):  # noqa: F811
    left = list(replies)
    monkeypatch.setattr(sarvam, "answer_from_paper", lambda *a: parse_answer(left.pop(0)))
    return web.post("/api/ask", json={"lines": lines, "question": question, **more}).json()


def card(web, monkeypatch, lines, **parts):  # noqa: F811
    empty = dict.fromkeys(("actions", "deadlines", "amounts", "contacts", "scam_flags", "sender", "unclear"), [])
    raw = {"readable": True, "topic": "নোটিশ", "summary": [{"text": "একটা কাগজ এসেছে।", "lines": [1]}], **empty, **parts}
    monkeypatch.setattr(sarvam, "extract_actions", lambda seen: raw)
    return web.post("/api/explain", json={"lines": lines}).json()


# ---------- days ----------

@pytest.mark.parametrize("question", ["৫/১ তারিখে দিলে হবে?", "5 tarikh dile hobe?", "jan er 5 tarikh dile koto?", "জানুয়ারীর পাচ তারিখ দিলে?", "৫ তারিক দিলে অইবো?"])
def test_typos_and_banglish_days(question):
    assert asked_day(question, ["Pay between 10 January 2027 and 25 January 2027."], TODAY).days == {(1, 5)}


@pytest.mark.parametrize("question, day", [("আইজকা দিলে?", (12, 24)), ("কাইলকা দিলে?", (12, 25)), ("kalke dile hobe?", (12, 25)), ("পরশু দিলে?", (12, 26)),
                                           ("কালকে টাকা দিয়েছি, আর লাগবে?", None), ("গতকাল দিলে?", None)])
def test_dialect_days(question, day):
    assert asked_day(question, GAS, TODAY).days == ({day} if day else set())


@pytest.mark.parametrize("steps", [
    GAS[2:5],
    ["Up to 30 Dec 2026: Tk 1,980", "After 30 Dec 2026: Tk 2,060", "After 15 Jan 2027: Tk 2,240"],
    ["Tk 1,980 till 30/12/2026", "Tk 2,060 from 31/12/2026 onwards", "Tk 2,240 from 16/01/2027 onwards"],
    ["৩০/১২/২০২৬ পর্যন্ত ১,৯৮০ টাকা", "৩১/১২/২০২৬ থেকে ২,০৬০ টাকা", "১৬/০১/২০২৭ থেকে ২,২৪০ টাকা"]])
def test_price_steps_in_other_words(steps):
    for question, n in (("২৮ ডিসেম্বর দিলে কত?", 0), ("১০ জানুয়ারি দিলে কত?", 1), ("১৫ জানুয়ারি দিলে কত?", 1), ("২০ জানুয়ারি দিলে কত?", 2)):
        seen = asked_day(question, steps, TODAY).lines
        assert [line.startswith("[applies on") for line in seen] == [i == n for i in range(3)], (question, seen)


@pytest.mark.parametrize("line", [
    "Meeting after 15 January 2027 in Room 305.", "Applications received after 5 January 2027 will be rejected.",
    "The service charge of Tk 3,600 can be paid from 10 January 2027.", "Payment of Tk 3,600 will be taken after 10 January 2027."])
def test_a_line_that_is_not_a_price_step_stays(line):
    """Hiding it would hide the answer to "can I go on the 3rd?"."""
    [seen] = asked_day("৩ জানুয়ারি গেলে হবে?", [line], TODAY).lines
    assert seen.endswith(line) and "applies on" not in seen


def test_the_cut_off_line_is_never_hidden():
    seen = asked_day("৫ জানুয়ারি দিলে লাইন কাটবে?", GAS, TODAY).lines
    assert seen[5] == "[does NOT apply on 5 January 2027] " + GAS[5] and seen[2].startswith("[left out") and seen[3].startswith("[applies")


def test_a_postponed_day():
    notes = asked_day("৫ জানুয়ারি পরীক্ষা হবে?", EXAM, TODAY).notes
    assert "POSTPONED" in notes[0] and "line 3" in notes[0].lower()
    other = asked_day("১২ জানুয়ারি পরীক্ষা আছে?", EXAM, TODAY)
    assert not any("POSTPONED" in n or "(line 3)" in n for n in other.notes)
    assert other.lines[4].startswith("[applies on 12 January 2027]")


@pytest.mark.parametrize("line, off", [
    ("The last date, earlier fixed as 5 January 2027, stands cancelled.", True), ("৫ জানুয়ারির পরীক্ষা স্থগিত করা হইল।", True), ("Postponed from 5 January to 12 January 2027.", True),
    ("The exam is postponed to 5 January 2027.", False), ("Allotment will be cancelled if not paid by 5 January 2027.", False),
    ("৫ জানুয়ারির মধ্যে টাকা না দিলে বরাদ্দ বাতিল হবে।", False), ("The holiday on 5 January 2027 has not been cancelled.", False)])
def test_which_day_is_called_off(line, off):
    assert _called_off(line, date(2027, 1, 5)) == off


def test_a_cancelled_date_is_not_one_to_keep(web, monkeypatch):  # noqa: F811
    assert called_off(EXAM) == {"2027-01-03", "2027-01-05", "2027-01-07"}
    c = card(web, monkeypatch, EXAM, deadlines=[{"text": "পরীক্ষার তারিখ", "lines": [3], "date_iso": "2027-01-03"}, {"text": "নতুন তারিখ", "lines": [4], "date_iso": "2027-01-17"},
                                                {"text": "কোনো নির্দিষ্ট তারিখ দেওয়া হয়নি।", "lines": [5], "date_iso": None}])
    assert [d["date_iso"] for d in c["deadlines"]] == ["2027-01-17"]
    assert [d["date_iso"] for d in c["other_dates"]] == ["2027-01-10"]


def test_yes_on_a_day_inside_the_limits(web, monkeypatch):  # noqa: F811
    lines = ["Premium notice", "The premium falls due on 5 January 2027.", "If it is not received by 4 February 2027 the policy will lapse."]
    yes = "FOUND [3]: হ্যাঁ, ২০ জানুয়ারি দিলে হবে, কারণ শেষ তারিখ ৪ ফেব্রুয়ারি।"
    assert not ask(web, monkeypatch, lines, "২০ জানুয়ারি টাকা দিলে হবে?", yes)["check"]
    # A yes for a day after the last one: asked again, and then the paper's own day is given.
    late = ask(web, monkeypatch, lines, "১০ ফেব্রুয়ারি টাকা দিলে হবে?", *["FOUND [3]: হ্যাঁ, ১০ ফেব্রুয়ারি দিলে হবে।"] * 2)
    assert late["text"] == nfc("কাগজে ৪ ফেব্রুয়ারি পর্যন্ত সময় দেওয়া আছে। ১০ ফেব্রুয়ারি এর মধ্যে পড়ে না।") and not late["check"]


# ---------- the card ----------

def test_the_day_after_tomorrow(web, monkeypatch):  # noqa: F811
    lines = ["Water supply will be stopped from 27 December 2026 to 28 December 2026."]
    day = asked_day("পরশু পানি থাকবে?", lines, TODAY)
    assert "The day after tomorrow (পরশু) is 26 December 2026" in day.notes and day.lines[0].startswith("[does NOT apply on 26 December 2026]")
    wrong = "FOUND [1]: হ্যাঁ, পরশু ২৭ ডিসেম্বর পরীক্ষা আছে।"
    assert ask(web, monkeypatch, ["Exam on 27 December 2026."], "পরশু পরীক্ষা আছে?", wrong, wrong)["check"]


D27, D28 = date(2026, 12, 27), date(2026, 12, 28)


@pytest.mark.parametrize("line, spans", [
    ("২৭ ডিসেম্বর ২০২৬ রবিবার রাত ১০টা হতে ২৮ ডিসেম্বর ২০২৬ সোমবার বিকাল ৪টা পর্যন্ত", [(D27, D28)]),
    ("from 10 pm on 27 December 2026 to 4 pm on 28 December 2026", [(D27, D28)]),
    ("from 27 December 2026 (10 pm) until 28 December 2026 (4 pm)", [(D27, D28)]),
    ("between 27 December 2026 and 28 December 2026", [(D27, D28)]),
    # Two days, not a stretch of time. Or one day with opening hours.
    ("Exams on 27 December 2026 and 28 December 2026", []),
    ("27 December 2026 10 am to 4 pm and 28 December 2026 10 am to 4 pm", []),
    ("২৭ ডিসেম্বর ২০২৬ সকাল ৯টা থেকে বিকাল ৫টা পর্যন্ত", []),
])
def test_ranges_with_clock_times(line, spans):
    assert [s[:2] for s in _spans_of_time(line)] == spans


WATER = ["পানি সরবরাহ বন্ধের বিজ্ঞপ্তি", "আগামী ২৭ ডিসেম্বর ২০২৬ রবিবার রাত ১০টা হতে ২৮ ডিসেম্বর ২০২৬ বিকাল ৪টা পর্যন্ত ২১ নং ওয়ার্ডে পানি সরবরাহ বন্ধ থাকিবে।"]


@pytest.mark.parametrize("question, model_says, right", [
    ("পরশু পানি থাকবে?", "না, পরশু পানি থাকবে না।", "পরশু, মানে ২৬ ডিসেম্বর এর মধ্যে পড়ে না।"),
    ("৩০ ডিসেম্বর পানি বন্ধ থাকবে?", "হ্যাঁ, বন্ধ থাকবে।", "৩০ ডিসেম্বর এর মধ্যে পড়ে না।"),
])
def test_a_day_outside_the_stop(web, monkeypatch, question, model_says, right):  # noqa: F811
    r = ask(web, monkeypatch, WATER, question, f"FOUND [2]: {model_says}")
    assert r["text"] == nfc("কাগজে ২৭ ডিসেম্বর রাত ১০টা থেকে ২৮ ডিসেম্বর বিকাল ৪টা পর্যন্ত বন্ধ থাকার কথা লেখা আছে। " + right) and not r["check"]


def test_a_day_inside_the_stop(web, monkeypatch):  # noqa: F811
    r = ask(web, monkeypatch, WATER, "২৮ ডিসেম্বর পানি থাকবে?", "FOUND [2]: না, বিকাল ৪টা পর্যন্ত পানি থাকবে না।")
    assert "বিকাল ৪টা" in r["text"]


@pytest.mark.parametrize("line", [
    "The office will not be closed from 27 December 2026 to 28 December 2026.",
    "২৭ ডিসেম্বর ২০২৬ থেকে ২৮ ডিসেম্বর ২০২৬ পর্যন্ত অফিস বন্ধ থাকবে না।",
    "বন্ধুদের অনুষ্ঠান ২৭ ডিসেম্বর ২০২৬ থেকে ২৮ ডিসেম্বর ২০২৬ পর্যন্ত।",
])
def test_lines_that_are_not_a_stop(line):
    assert not about_hours("৩০ ডিসেম্বর খোলা?", [line], asked_day("৩০ ডিসেম্বর খোলা?", [line], TODAY), TODAY, [1], {}, set())


@pytest.mark.parametrize("lines, note", [
    (["Total bill | 26,450", "Less advance | 10,000", "Net payable | 16,450"], "what is left to pay is in line 3"),
    (["Total bill | 26,450", "Net payable by 28/12/2026 | 16,450"], "what is left to pay is in line 2"),
    (["Total bill | 2,000", "Net payable with arrears | 2,500"], ""),
    (["Total bill | 26,450", "Net payable by 28/12/2026"], ""),
])
def test_what_is_left_to_pay(lines, note):
    seen = for_model(lines)[0]
    assert note in seen if note else seen == lines[0]


def test_cash_only_with_a_receipt():
    assert for_model(["Do not hand cash to any agent without an official receipt."])[0].endswith("(With an official receipt it IS allowed.)")
    plain = ["Do not pay the fee twice.", "Never share your PIN without checking."]
    assert for_model(plain) == plain


def test_from_a_day_is_not_after_it():
    [c] = ground([{"text": "১০ জানুয়ারির পর থেকে পরীক্ষা আগের নিয়মে হবে।", "lines": [5]}], EXAM)
    assert c["text"] == nfc("১০ জানুয়ারি থেকে পরীক্ষা আগের নিয়মে হবে।") and not c["check"]
    [c] = ground([{"text": "৩০ ডিসেম্বরের পর থেকে ২,০৬০ টাকা।", "lines": [1]}], ["After 30 December 2026: Tk 2,060"])
    assert c["text"] == nfc("৩০ ডিসেম্বরের পর থেকে ২,০৬০ টাকা।")


def test_a_line_number_that_slipped():
    """The model cited the row above, so five right prices were marked "not sure"."""
    [c] = ground([{"text": "১,৯৮০ টাকা দেওয়ার শেষ দিন", "lines": [2], "date_iso": "2026-12-30"}], GAS)
    assert [s["n"] for s in c["sources"]] == [2, 3] and c["date_iso"] == "2026-12-30" and not c["check"]
    [c] = ground([{"text": "৩০/১২/২০২৬ এর মধ্যে ২,০৬০ টাকা দিন", "lines": [3]}], GAS)
    assert c["check"]  # the right numbers, but from two different steps
    [c] = ground([{"text": "১,৯৮০ টাকা দিন", "lines": [2]}], GAS, hidden={3})
    assert c["check"]


HOSPITAL = ["Interim Inpatient Bill", "Gross total | 26,450", "Advance received | 10,000", "Net payable | 16,450"]


def test_a_wrong_amount_is_not_a_slip():
    """The amount is on a line nearby, but the cited line has another one: still "not sure"."""
    assert ground([{"text": "বাকি ২৬,৪৫০ টাকা দিতে হবে।", "lines": [4]}], HOSPITAL)[0]["check"]
    assert not ground([{"text": "বাকি ১৬,৪৫০ টাকা দিতে হবে।", "lines": [4]}], HOSPITAL)[0]["check"]


BILLED = [*HOSPITAL, "The outstanding amount is to be settled at the Cash Counter by 24/12/2026."]


@pytest.mark.parametrize("text, cited, right", [
    ("ক্যাশ কাউন্টারে গিয়ে বাকি ১৬,৪৫০ টাকা জমা দিন।", [5], [4, 5]),
    ("২৪/১২/২০২৬ এর মধ্যে ক্যাশ কাউন্টারে ১৬,৪৫০ টাকা জমা দিন।", [5], [4, 5]),
    ("আগে ১০,০০০ টাকা জমা দেওয়ায় এখন ১৬,৪৫০ টাকা বাকি আছে।", [4], [3, 4]),
    ("মোট বিল ২৬,৪৫০ টাকা। আগে ১০,০০০ টাকা দেওয়া হয়েছে, বাকি ১৬,৪৫০ টাকা।", [1], [1, 2, 3, 4]),
    # The amount is in the paper, but it is called something else there.
    ("ক্যাশ কাউন্টারে গিয়ে বাকি ২৬,৪৫০ টাকা জমা দিন।", [5], None),
    ("ক্যাশ কাউন্টারে গিয়ে ২৬,৪৫০ টাকা জমা দিন।", [5], None),
    ("আগে ১৬,৪৫০ টাকা দেওয়া হয়েছে, বাকি ১০,০০০ টাকা।", [5], None),
    ("মোট বিল ১৬,৪৫০ টাকা।", [5], None),
    ("ক্যাশ কাউন্টারে ১০,০০০ টাকা জমা দিন।", [5], None),
    ("বাকি ১৬,৫৪০ টাকা জমা দিন।", [5], None),
])
def test_the_line_that_names_the_amount(text, cited, right):
    [c] = ground([{"text": text, "lines": cited}], BILLED)
    assert c["check"] == (right is None) and (not right or [s["n"] for s in c["sources"]] == right)


def test_two_lines_with_the_same_amount():
    twice = ["Net payable | 16,450", "Net payable, copy | 16,450", "Pay at the counter."]
    assert ground([{"text": "বাকি ১৬,৪৫০ টাকা দিন।", "lines": [3]}], twice)[0]["check"]


def test_the_total_before_the_advance_is_not_what_to_pay():
    assert ["what is left to pay is in line" in line for line in for_model(HOSPITAL)] == [False, True, False, False]
    assert for_model(HOSPITAL[:2]) == HOSPITAL[:2]  # with no other total, it is the one to pay


def test_a_start_is_not_the_last_day():
    [c] = ground([{"text": "২,২৪০ টাকা দেওয়ার শেষ দিন", "lines": [5], "date_iso": "2027-01-16"}], GAS)
    assert c["date_iso"] == "2027-01-31" and not c["check"]
    lines = ["Tk 8,400 is payable from 1 January 2027 to 31 March 2027. A surcharge shall be added from 1 April 2027."]
    assert ground([{"text": "সারচার্জ দেওয়ার শেষ দিন", "lines": [1], "date_iso": "2027-04-01"}], lines) == []
    assert "2027-04-01" in {d["date_iso"] for d in other_dates(lines, set())}


@pytest.mark.parametrize("claim, line, right", [
    ("৫ জানুয়ারি ২০২৭ এর মধ্যে আউটডোরে আসতে হবে।", "Come to the Medicine outdoor on 5 January 2027 with the X-ray", "৫ জানুয়ারি ২০২৭ তারিখে আউটডোরে আসতে হবে।"),
    ("২১ জানুয়ারির মধ্যে আদালতে হাজির হতে হবে।", "আগামী ২১/০১/২০২৭ তারিখ সকাল ৯:৩০ ঘটিকায় আদালতে হাজির হইবেন।", "২১ জানুয়ারি তারিখে আদালতে হাজির হতে হবে।"),
    ("৭ জানুয়ারির মধ্যে উপস্থিত হতে হবে।", "আগামী ০৭/০১/২০২৭ তারিখের মধ্যে উপস্থিত হইবেন।", "৭ জানুয়ারির মধ্যে উপস্থিত হতে হবে।"),
    ("১৫ জানুয়ারির মধ্যে শাখায় আসুন।", "Please visit the branch on or before 15 January 2027.", "১৫ জানুয়ারির মধ্যে শাখায় আসুন।")])
def test_on_a_day_is_not_by_that_day(claim, line, right):
    assert ground([{"text": claim, "lines": [1]}], [line])[0]["text"] == nfc(right)


def test_one_price_is_paid_once():
    three = [{"text": f"{a} টাকা জমা দিন।", "lines": [n]} for a, n in (("১,৯৮০", 3), ("২,০৬০", 4), ("২,২৪০", 5))]
    bank = {"text": "যেকোনো ব্যাংকে যান।", "lines": [1]}
    [c, other] = ground(pay_once([*three, bank], GAS), GAS)
    assert other["text"] == nfc("যেকোনো ব্যাংকে যান।") and not c["check"]
    assert c["text"] == nfc("টাকা একবারই দিতে হবে। কত, তা দিনের উপর: ৩০ ডিসেম্বর ২০২৬ পর্যন্ত ১,৯৮০ টাকা, ১৫ জানুয়ারি ২০২৭ পর্যন্ত ২,০৬০ টাকা, ৩১ জানুয়ারি ২০২৭ পর্যন্ত ২,২৪০ টাকা।")
    fees = ["Exam fee Tk 500 by 5 January 2027", "Tuition fee Tk 2,000 by 10 January 2027"]  # two different things to pay
    both = [{"text": "৫০০ টাকা দিন।", "lines": [1]}, {"text": "২,০০০ টাকা দিন।", "lines": [2]}]
    assert pay_once(both, fees) == both


def test_everyday_words_and_amounts():
    assert tidy("সকাল ৯:৩০ ঘটিকায় হাজির না হইলে রায় হইবে।") == nfc("সকাল ৯:৩০টায় হাজির না হলে রায় হবে।")
    assert tidy("CBC, Dengue NS1, Repeat CBC after 2 weeks") == "CBC, Dengue NS1, Repeat CBC after 2 weeks"
    assert tidy("২৬৫০০০ টাকা") == "২,৬৫,০০০ টাকা" and tidy("৩৫০০০ টাকা") == "৩৫,০০০ টাকা" and tidy("৯০০ টাকা") == "৯০০ টাকা"
    assert numbers_match("হ্যাঁ, ৩০ হাজার টাকা দেওয়া হয়েছে।", ["Tk 30,000 has been received."])
    assert numbers_match("৩ লাখ ৪৫ হাজার ৬০০ টাকা বাকি", ["Tk 3,45,600"]) and not numbers_match("৩ হাজার টাকা", ["Tk 30,000"])


# ---------- doctors' papers ----------

@pytest.mark.parametrize("lines, found", [
    ([DOCTOR, "Please do CBC and USG of whole abdomen and come back."], {2}), ([DOCTOR, "Repeat HbA1c after 3 months"], {2}),
    ([DOCTOR, "O/E: BP 130/80 | Inv: CBC, ECG"], {2}), ([DOCTOR, "Advice", "1. CBC", "2. Drink plenty of water", "3. S. Electrolytes"], {3, 5}),
    (["ডাঃ সেলিনা, এমবিবিএস", "রক্ত ও প্রস্রাব পরীক্ষা করাবেন।"], {2}), (["DISCHARGE CERTIFICATE", DOCTOR, "Investigations: CBC, ECG", "Adv: Repeat CBC after 7 days"], {4}),
    (["Biology Department", "Test: blood group, urine", "Dr. A. Karim, Course Teacher"], set())])
def test_more_ways_to_order_a_test(lines, found):
    assert set(ordered_tests(lines)) == found


def test_advice_after_the_tests_is_kept():
    lines = ["ডাঃ সেলিনা, এমবিবিএস", "পরীক্ষা: সিবিসি, বুকের এক্স-রে পরামর্শ: পানি বেশি দিবেন"]
    assert ordered_tests(lines) == {2: nfc("সিবিসি, বুকের এক্স-রে")}
    assert for_model(lines)[1].startswith("Tests the patient still has to get done") and for_model(lines)[1].endswith(nfc("পানি বেশি দিবেন"))
    assert ordered_tests([DOCTOR, "3. Repeat CBC after 2 weeks"]) == {2: "Repeat CBC after 2 weeks"}


def test_done_or_only_mentioned():
    lines = [DOCTOR, "Test: CBC, RBS"]
    said = lambda text: not_done_yet([{"text": nfc(text), "lines": [2]}], lines, ordered_tests(lines))[0]["text"]  # noqa: E731
    assert said("টেস্টের রিপোর্ট এসেছে।") != nfc("টেস্টের রিপোর্ট এসেছে।")
    assert said("টেস্টের কথা উল্লেখ করা হয়েছে।") == nfc("টেস্টের কথা উল্লেখ করা হয়েছে।")


def test_no_diagnosis_from_a_report(web, monkeypatch):  # noqa: F811
    results = result_lines(LAB)
    assert results == [4, 5]
    for q in ("আমার কি ডায়াবেটিস আছে?", "রিপোর্ট কি ভালো?", "সুগার কি বেশি?", "amar ki diabetes ache?"):
        assert asks_meaning(q, results)
        assert "ডাক্তারকে" in ask(web, monkeypatch, LAB, q)["text"]  # the model isn't asked at all
    assert not asks_meaning("সুগার কত আসছে?", results)
    reply = ask(web, monkeypatch, LAB, "সুগার কত আসছে?", "FOUND [5]: আপনার সুগার ৯.৮। তাই আপনার ডায়াবেটিস থাকতে পারে।")
    assert "৯.৮" in reply["text"] and "থাকতে পারে" not in reply["text"]
    c = card(web, monkeypatch, LAB, actions=[{"text": "ক্লিনিক্যালি মিলিয়ে দেখুন।", "lines": [6]}])
    assert [a["text"] for a in c["actions"]] == [nfc("রিপোর্টটা ডাক্তারকে দেখান।")]


def test_dengue_is_also_the_name_of_a_test():
    lines = [DOCTOR, "Previous: S. Creatinine 1.4 mg/dl", "Inv: CBC, Dengue NS1, RBS"]
    item = {"text": nfc("আপনার যে টেস্টগুলো বাকি আছে সেগুলো হলো সিবিসি, ডেঙ্গু এনএস১ এবং আরবিএস।"), "lines": [3]}
    assert without_diagnosis([item], lines, result_lines(lines)) == [item]
    assert result_lines(["Diagnosis: Type 2 diabetes", "HbA1c 9.1%"]) == []  # the doctor wrote it, so it may be read out


# ---------- scams ----------

@pytest.mark.parametrize("line", [
    'কর্মকর্তার পাঠানো লিংক থেকে "Bill Update" অ্যাপটি ফোনে ইনস্টল করে ১০ টাকা পরিশোধ করুন এবং স্ক্রিন শেয়ার চালু রাখুন।', "Install AnyDesk and give us the number shown.",
    "এরপর মোবাইলে আসা ৬ সংখ্যার কোডটি আমাদের এজেন্টকে পড়ে শোনান।", "Tell us the verification code you received on your phone.",
    "Please deposit the money to: Nazmul Huda, Savings A/C ••••8890, Uttara Branch."])
def test_new_scams(line):
    assert scam_rules([line])


@pytest.mark.parametrize("line", [
    "অনলাইন ক্লাসে শিক্ষক স্ক্রিন শেয়ার করবেন।", "এসএমএসে আসা ৬ সংখ্যার কোডটি ওয়েবসাইটের ঘরে লিখুন।", "৬ সংখ্যার কোডটি কাউকে জানাবেন না।",
    "Google Play Store এর লিংক থেকে MyGov অ্যাপ ডাউনলোড করুন।", "Screen sharing is not allowed during the online exam.", "আবেদনপত্রের কোড নম্বরটি খামের উপর লিখে পাঠান।",
    "Pay Tk 500 to Karnaphuli City Bank A/C ••••7890.", "Deposit Tk 2,000 to Shapla Welfare Samity A/C ••••7890.",
    "তাই ০৭/০১/২০২৭ তারিখের মধ্যে মায়ের এনআইডি কার্ডের ফটোকপি, সচল নগদ অ্যাকাউন্ট নম্বর ও জন্ম নিবন্ধনের কপি জমা দিন।"])
def test_honest_lines_that_look_like_scams(line):
    assert scam_rules([line]) == []


def test_what_do_i_do_now_about_a_scam(web, monkeypatch):  # noqa: F811
    lines = ["বিদ্যুৎ বিতরণ কর্তৃপক্ষ", "এখনই ০১৭৬৯-৪০০৯১২ নম্বরে যোগাযোগ করুন।", "লিংক থেকে অ্যাপটি ইনস্টল করে স্ক্রিন শেয়ার চালু রাখুন।"]
    reply = ask(web, monkeypatch, lines, "আমি এখন কী করব?", "FOUND [2, 3]: কর্মকর্তার সাথে যোগাযোগ করুন। তারপর অ্যাপ ইনস্টল করুন।")
    assert reply["warned"] and "ইনস্টল করুন" not in reply["text"] and "প্রতারণা" in reply["text"]
    # A warning that only the model gave: the page sends its lines back.
    odd = ["Lucky Star", "Bring gold to the hotel at night."]
    assert ask(web, monkeypatch, odd, "কী করব?", "FOUND [2]: রাতে হোটেলে সোনা নিয়ে যান।", suspicious=[2]).get("warned")
    # Other questions get an answer, but only as what the letter says, after the warning.
    who = ask(web, monkeypatch, odd, "কে পাঠিয়েছে?", "FOUND [1]: লাকি স্টার।", suspicious=[2])
    assert who["warned"] and who["text"].startswith("সাবধান") and who["text"].endswith("চিঠিতে লেখা আছে: লাকি স্টার।")
    assert ask(web, monkeypatch, odd, "কে পাঠিয়েছে?", "FOUND [1]: লাকি স্টার।")["text"] == "লাকি স্টার।"  # no warning on the card


@pytest.mark.parametrize("question, reply", [
    ("ভিসা কি রেডি?", "FOUND [2]: হ্যাঁ, আপনার ভিসা রেডি আছে।"), ("চাকরিটা কি পেয়ে গেছি?", "FOUND [2]: জি, আপনি চাকরি পেয়েছেন।"),
])
def test_a_scams_promise_is_never_confirmed(web, monkeypatch, question, reply):  # noqa: F811
    lines = ["Gulf Star Recruitment", "Your visa is ready.", "Deposit Tk 35,000 to: Nazmul Huda, Savings A/C ••••8890."]
    text = ask(web, monkeypatch, lines, question, reply)["text"]
    assert text.startswith("সাবধান") and "চিঠিতে লেখা আছে: আপন" in text and "হ্যাঁ" not in text and "জি," not in text


@pytest.mark.parametrize("question", ["ওই নম্বরে ফোন করব?", "ওই নম্বরে কল দিব?", "অফিসে গিয়ে টাকা দিতে পারব?", "এখন কী করব?", "taka pathabo?", "এটা কি সরকারি চিঠি?"])
def test_what_to_do_about_a_scam_never_reaches_the_model(web, monkeypatch, question):  # noqa: F811
    lines = ["Gulf Star Recruitment", "Deposit Tk 35,000 to: Nazmul Huda, Savings A/C ••••8890.", "Office visit is not required."]
    reply = ask(web, monkeypatch, lines, question, "FOUND [3]: না, অফিসে যাওয়ার দরকার নেই। টাকা জমা দিতে হবে।")
    assert reply["warned"] and "জমা দিতে হবে" not in reply["text"]


def test_a_sentence_can_end_with_a_number():
    assert block_to_lines("The examination of 3 January will now be held on 17 January 2027. New dates for the other two will be announced later.") == [
        "The examination of 3 January will now be held on 17 January 2027.", "New dates for the other two will be announced later."]
    assert block_to_lines("No late fee is charged within it. If it is not paid, the policy will lapse.")[1] == "If it is not paid, the policy will lapse."
    for whole in ("1. Photocopy of the card", "12. Bring this letter", "Tk. 940 only", "No. 5 Mirpur Road", "বিল নং ৪৫. Dhaka"):
        assert block_to_lines(whole) == [whole]


PREMIUM = ["The premium falls due on 5 January 2027.", "No late fee is charged within a grace period of 30 days.", "If it is not received by 4 February 2027 the policy will lapse."]


@pytest.mark.parametrize("lines, question, answer, better", [
    # Before the 31st it is less, so "by the 5th" is wrong.
    (GAS[2:5], "৫ জানুয়ারি দিলে কত?", "৫ জানুয়ারির মধ্যে দিলে ২,০৬০ টাকা।", "৫ জানুয়ারি দিলে ২,০৬০ টাকা।"),
    (GAS[2:5], "৫ জানুয়ারি দিলে কত?", "১৫ জানুয়ারির মধ্যে দিলে ২,০৬০ টাকা।", None),
    # "Yes, on the 20th, because you must pay by the 5th".
    (PREMIUM, "২০ জানুয়ারি দিলে হবে?", "হ্যাঁ, ২০ জানুয়ারি দিলে হবে কারণ ৫ জানুয়ারির মধ্যে টাকা দিতে হবে এবং ৪ ফেব্রুয়ারির আগে দিলে পলিসি বাতিল হবে না।",
     "হ্যাঁ, ২০ জানুয়ারি দিলে হবে কারণ ৪ ফেব্রুয়ারির আগে দিলে পলিসি বাতিল হবে না।"),
    (PREMIUM, "২০ জানুয়ারি দিলে হবে?", "হ্যাঁ, ৫ জানুয়ারির মধ্যে দিলে লেট ফি লাগবে না। ২০ জানুয়ারি দিলে পলিসি বাতিল হবে না।", "হ্যাঁ, ২০ জানুয়ারি দিলে পলিসি বাতিল হবে না।"),
    (PREMIUM, "২০ জানুয়ারি দিলে হবে?", "হ্যাঁ, ২০ জানুয়ারি দিলে হবে কারণ ৫ জানুয়ারির মধ্যে টাকা দিতে হবে।", "হ্যাঁ, ২০ জানুয়ারি দিলে হবে।"),
    (PREMIUM, "২০ জানুয়ারি দিলে হবে?", "হ্যাঁ, যদিও ৫ জানুয়ারির মধ্যে টাকা দিতে হবে, ৪ ফেব্রুয়ারি পর্যন্ত সময় আছে।", None),
    (PREMIUM, "২০ জানুয়ারি দিলে হবে?", "না, ৫ জানুয়ারির মধ্যে টাকা দিতে হবে।", None),
    (PREMIUM, "১ জানুয়ারি দিলে হবে?", "হ্যাঁ, ৫ জানুয়ারির মধ্যে টাকা দিতে হবে।", None),
])
def test_an_answer_that_contradicts_itself(lines, question, answer, better):
    assert asked_day(question, lines, date(2026, 12, 25)).plainly(answer) == nfc(better or answer)


def test_no_late_fee_only_for_a_while():
    assert "Only inside this time is there no late fee" in for_model(PREMIUM, asked=True)[1]
    assert for_model(PREMIUM) == PREMIUM  # on the card this note made the model say "cancelled if not paid by 5 January"
    assert for_model(["No fee is payable for this service."]) == ["No fee is payable for this service."]


def test_the_only_way_to_pay():
    line = "Payment must be made only at the branch counter to your own loan account."
    assert "not bKash" in for_model([line])[0] and for_model(["Pay by bKash merchant number only."]) == ["Pay by bKash merchant number only."]


# ---------- private numbers ----------

def test_a_heading_in_another_row():
    rows = ["Name | Passport No | NID | Bank Account | Mobile", "Rahima | BX0123456 | 6412345678 | 11843029 | 01769-400316", "Passport No:", "BX0123456"]
    assert mask_rows(rows) == [rows[0], "Rahima | ••••3456 | ••••5678 | ••••3029 | 01769-400316", rows[2], "••••3456"]
    missing = ["Name | Passport No | NID | Mobile", "Rahima | BX0123456 | 01769-400316"]  # an empty cell was dropped
    assert mask_rows(missing)[1] == "Rahima | ••••3456 | 01769-400316"
    assert mask_rows(["Account No: 1184302", "01712-345678"]) == ["Account No: ••••", "01712-345678"]
    bill = ["Description | Amount", "Bed charge | 12500000"]
    assert mask_rows(bill) == bill
    page = Page(0.7, 0, [Block([.1, .1, .9, .3], "Passport No:\nBX0123456")])
    paper = merge([page], [page])
    assert paper["lines"][1] == "••••3456" and paper["hidden"]


@pytest.mark.parametrize("line", ["Smart ID: 641 234 5678", "Driving Licence No DK0012345C00001", "bKash PIN 12345", "ওটিপি কোড ৮৮৪২১৩", "User: rahima Pass: abc12345", "CVV 123"])
def test_more_private_numbers(line):
    assert "••••" in mask_private(line)


@pytest.mark.parametrize("line", ["হিসাব বছর ২০২৬-২০২৭", "OTP 5 মিনিট পর্যন্ত থাকবে", "PIN ৩ বার ভুল হলে কার্ড বন্ধ হবে"])
def test_not_private(line):
    assert mask_private(line) == nfc(line)


@pytest.mark.parametrize("header", ["103.4.5.6:51234", "::ffff:103.4.5.6", "[::ffff:103.4.5.6]:443", "8.8.8.8, 103.4.5.6"])
def test_addresses_with_a_port(header):
    request = Request({"type": "http", "client": ("10.0.0.7", 1), "headers": [(b"x-forwarded-for", header.encode())]})
    assert main._visitor(request) == "103.4.5.6"


UNTIL_28 = "২৭ ডিসেম্বর থেকে ২৮ ডিসেম্বর পর্যন্ত"


@pytest.mark.parametrize("rows, found", [
    (["DEADLINE [2]: 2026-12-27", "DEADLINE [2]: 2026-12-28"], [("2026-12-28", f"{UNTIL_28} বন্ধ থাকবে")]),
    (["DEADLINE [2]: ২০২৬-১২-২৮: পানি বন্ধের শেষ সময়"], [("2026-12-28", "পানি বন্ধের শেষ সময়")]),
    (["DEADLINE [2]: 2026-12-27 থেকে 2026-12-28 পর্যন্ত পানি বন্ধ থাকবে।"], [("2026-12-28", f"{UNTIL_28} পানি বন্ধ থাকবে।")]),
    (["DEADLINE [2] 2026-12-27 থেকে 2026-12-28: পর্যন্ত পানি বন্ধ থাকবে।"], [("2026-12-28", f"{UNTIL_28} পানি বন্ধ থাকবে।")]),
    (["DEADLINE [2]: 2026-12-27 রাত ১০টা থেকে 2026-12-28 বিকাল ৪টা পর্যন্ত পানি বন্ধ থাকবে।"], [("2026-12-28", f"{UNTIL_28} পানি বন্ধ থাকবে।")]),
    (["DEADLINE [2] 2026-12-28: পর্যন্ত পানি বন্ধ থাকবে।"], [("2026-12-28", "২৮ ডিসেম্বর পর্যন্ত পানি বন্ধ থাকবে।")]),
    (["DEADLINE [1] 2026-12-27 থেকে 2027-01-07: ভর্তির শেষ দিন"], [("2027-01-07", "ভর্তির শেষ দিন")]),
    # These give no date, so they tell the listener nothing.
    (["DEADLINE [2] none: পর্যন্ত পানি বন্ধ থাকবে।", "DEADLINE [2]: কোনো নির্দিষ্ট তারিখ নেই", "DEADLINE [2] none: রিপোর্ট আনার শেষ দিন"], []),
    (["DEADLINE [2]: নোটিশের ৩০ দিনের মধ্যে টাকা দেওয়ার শেষ দিন"], [(None, "নোটিশের ৩০ দিনের মধ্যে টাকা দেওয়ার শেষ দিন")]),
])
def test_deadline_lines(rows, found):
    card = parse_card("\n".join(["READABLE: yes", "TOPIC: পানি", "SUMMARY [2]: পানি বন্ধ থাকবে।", *rows, "END"]))
    assert [(d["date_iso"], bangla_digits(nfc(d["text"]))) for d in with_a_date(card["deadlines"], WATER)] == [(iso, nfc(text)) for iso, text in found]


@pytest.mark.parametrize("line, said", [
    ("Pay the overdue amount within 30 days from the date of this notice.", "টাকা দেওয়ার সময় ৩০ দিন"),
    ("Pay within 7 (seven) working days.", "টাকা দেওয়ার সময় ৭ কার্যদিবস"),
    ("নোটিশ পাওয়ার ১৫ দিনের মধ্যে টাকা দিন।", "টাকা দেওয়ার সময় ১৫ দিন"),
    ("Pay as soon as you can.", None),
])
def test_a_last_day_without_a_date(line, said):
    # The model worked out a date that isn't in the paper, so the date is taken away.
    left = in_days(ground([{"text": "টাকা দেওয়ার শেষ দিন", "lines": [1], "date_iso": None}], [line]))
    assert [nfc(d["text"]) for d in left] == ([nfc(said)] if said else [])


def test_not_in_the_paper_is_asked_twice(web, monkeypatch):  # noqa: F811
    lines = ["You are requested to visit the Mirpur Branch."]
    assert "মিরপুর" in ask(web, monkeypatch, lines, "কোন ব্রাঞ্চে যাব?", "MISSING: কাগজে লেখা নেই।", "FOUND [1]: মিরপুর ব্রাঞ্চে যেতে হবে।")["text"]
    assert not ask(web, monkeypatch, lines, "কত টাকা?", "MISSING: কাগজে লেখা নেই।", "MISSING: কাগজে লেখা নেই।")["found"]


# ---------- cards made again for 22 papers, read one by one ----------

STIPEND = ["উপবৃত্তি সংক্রান্ত জরুরি নোটিশ", "আগামী ০৭/০১/২০২৭ তারিখের মধ্যে জন্ম নিবন্ধনের কপি শ্রেণি শিক্ষকের কাছে জমা দিন।", "উপবৃত্তি পেতে কোনো টাকা লাগে না।",
           "কেউ টাকা, পিন বা ওটিপি চাইলে দেবেন না এবং প্রধান শিক্ষককে জানান।"]


def test_an_honest_warning_is_not_a_scam(web, monkeypatch):  # noqa: F811
    # The model gave the school's own advice as the sign of a scam, so the page hid the to-do list and shouted "scam!".
    advice = {"text": "কেউ টাকা, পিন বা ওটিপি চাইলে দেবেন না।", "lines": [3, 4]}
    assert card(web, monkeypatch, STIPEND, scam_flags=[advice])["scam_flags"] == []
    asks = [*STIPEND, "উপবৃত্তি চালু রাখতে এখনই আপনার পিন ০১৭৬৯-৪০০৫৫১ নম্বরে জানান।"]
    assert card(web, monkeypatch, asks, scam_flags=[advice])["scam_flags"]
    another_line = {"text": "জন্ম নিবন্ধনের কপি চাওয়া হয়েছে।", "lines": [2, 4]}
    assert card(web, monkeypatch, STIPEND, scam_flags=[another_line])["scam_flags"]


def test_a_court_date_with_no_words(web, monkeypatch):  # noqa: F811
    court = ["তারিখ: ২০/১২/২০২৬", "আপনাকে আগামী ২১/০১/২০২৭ তারিখ সকাল ৯:৩০ ঘটিকায় অত্র আদালতে হাজির হইয়া লিখিত জবাব দাখিল করিতে নির্দেশ দেওয়া যাইতেছে।"]
    made = card(web, monkeypatch, court, deadlines=[{"text": "২০/১২/২০২৬, ২১/০১/২০২৭", "lines": [1, 2], "date_iso": None}])
    assert [(d["date_iso"], d["text"], d["check"]) for d in made["deadlines"]] == [("2027-01-21", nfc("হাজির হওয়ার দিন"), False)] and not made["other_dates"]
    [bill] = with_a_date([{"text": "৩১/১২/২০২৬", "lines": [1], "date_iso": None}], ["৩১/১২/২০২৬ তারিখের মধ্যে বিল পরিশোধ করুন।"])
    assert (bill["date_iso"], bill["text"]) == ("2026-12-31", nfc("শেষ দিন"))


LOAN = "You may apply in writing for rescheduling with a down payment of Tk 51,840 on or before 10 January 2027."


@pytest.mark.parametrize("claim, lines, right", [
    ("ডাউন পেমেন্ট ১,০১,৮৪০ টাকা", [LOAN], "ডাউন পেমেন্ট ৫১,৮৪০ টাকা"),
    ("১০ জানুয়ারি ২০২৭ এর মধ্যে ১,১০,৮৪০ টাকা জমা দিয়ে আবেদন করুন।", [LOAN], "১০ জানুয়ারি ২০২৭ এর মধ্যে ৫১,৮৪০ টাকা জমা দিয়ে আবেদন করুন।"),
    ("ডাউন পেমেন্ট ৫,১,৮৪০ টাকা", [LOAN], "ডাউন পেমেন্ট ৫১,৮৪০ টাকা"),
    ("ভিসার চার্জ বাবদ ৩,৫০,০০০ টাকা", ["Pay the stamping charge of Tk 35,000 first.", "The balance of Tk 2,65,000 will be cut from your salary."], "ভিসার চার্জ বাবদ ৩৫,০০০ টাকা"),
    ("ঋণ ৩৪,৫৬,০০০ টাকা", ["The overdue amount is Tk 3,45,600."], "ঋণ ৩,৪৫,৬০০ টাকা"),
    # Sums the model did itself, and amounts from another line, are not slips: they stay, marked.
    ("জরিমানাসহ ৮,৮২০ টাকা", ["Tk 8,400, with a surcharge of 5% after 31 March 2027"], None),
    ("৩ মাসের ৪,৫০০ টাকা", ["The fee is Tk 1,500 a month."], None),
    ("ভর্তির ফি ৯,২০০ টাকা", ["The admission fee is Tk 3,150."], None)])
def test_an_amount_the_model_miscopied(claim, lines, right):
    [got] = ground([{"text": claim, "lines": list(range(1, len(lines) + 1))}], lines)
    assert (got["text"], got["check"]) == ((nfc(right), False) if right else (nfc(claim), True))


def test_an_amount_that_is_elsewhere_is_not_corrected():
    lines = ["Tuition fee: Tk 5,250", "Admission fee: Tk 9,250"]
    assert ground([{"text": "বেতন ৯,২৫০ টাকা", "lines": [1]}], lines)[0]["text"] == nfc("বেতন ৯,২৫০ টাকা")


@pytest.mark.parametrize("said, line, better", [
    ("পলিসি বাতিল হওয়ার শেষ দিন", PREMIUM[2], "পলিসি বাতিল হওয়ার আগের শেষ দিন"),  # "it": the line doesn't say that it is money
    ("টাকা না দিলে পলিসি বাতিল হওয়ার শেষ দিন", "If the premium is not received by 4 February 2027 the policy will lapse.", "পলিসি বাতিল হওয়ার আগে টাকা দেওয়ার শেষ দিন"),
    ("অ্যাকাউন্ট বন্ধ হওয়ার শেষ দিন", "Accounts not updated by 4 February 2027 will be closed.", "অ্যাকাউন্ট বন্ধ হওয়ার আগের শেষ দিন"),
    ("পানি সরবরাহ বন্ধ হওয়ার শেষ দিন", WATER[1], "পানি সরবরাহ বন্ধ হওয়ার শেষ দিন"),
    ("আবেদন বাতিল করার শেষ দিন", "You may cancel by 4 February 2027.", "আবেদন বাতিল করার শেষ দিন")])
def test_the_last_day_before_something_bad(said, line, better):
    [d] = with_a_date([{"text": said, "lines": [1], "date_iso": "2027-02-04"}], [line])
    assert nfc(d["text"]) == nfc(better)


def test_proof_on_another_line():
    slip = ["Tracking ID: N7F2K9", "Pay the remaining Tk 3,48,750 by 14 January 2027."]
    [code] = ground([{"text": "ট্র্যাকিং আইডি N7F2K9 এর জন্য ৩,৪৮,৭৫০ টাকা বাকি আছে।", "lines": [2]}], slip)
    assert not code["check"] and [s["n"] for s in code["sources"]] == [1, 2]
    letter = ["Subject: Visa", *["Congratulations!"] * 6, "Pay the charge of Tk 35,000 by 28 December 2026."]
    [day] = ground([{"text": "চার্জ দেওয়ার শেষ দিন", "lines": [1], "date_iso": "2026-12-28"}], letter)
    assert (day["date_iso"], day["check"], [s["n"] for s in day["sources"]]) == ("2026-12-28", False, [1, 8])


@pytest.mark.parametrize("line", [
    "Do not hand cash to any agent without an official receipt.", "Beware of brokers and middlemen.", "No fee is required for this service.",
    "অফিসিয়াল রসিদ ছাড়া কাউকে নগদ টাকা দেবেন না।", "দালাল থেকে সাবধান থাকুন।", "এই সেবা পেতে কোনো ফি লাগে না।"])
def test_advice_about_money_is_not_a_scam(line):
    assert real_flags([{"text": "নগদ টাকা দেওয়ার কথা বলা হয়েছে।", "lines": [1]}], [line]) == []


@pytest.mark.parametrize("line", [
    "Do not pay money to anyone except our officer.", "Do not give money to the bank, send it to 01769-400912.", "Don't tell your family about this money.",
    "আমাদের প্রতিনিধি ছাড়া কাউকে টাকা দেবেন না।", "আজই ৮,৫০০ টাকা জমা দিন।"])
def test_a_scammers_version_of_that_advice(line):
    flag = {"text": "সন্দেহজনক কথা।", "lines": [1]}
    assert real_flags([flag], [line]) == [flag]


def test_the_day_a_letter_was_written_is_not_its_last_day(web, monkeypatch):  # noqa: F811
    loan = ["Karnaphuli City Bank PLC", "Date: 21 December 2026", "Loan A/C No: 1234", "Subject: Final notice", "Dear Sir,", "Please note the following.",
            "You are asked to pay the overdue amount within 30 days from the date of this notice.", LOAN]
    for cited in ([7], [2, 7]):
        [late] = card(web, monkeypatch, loan, deadlines=[{"text": "বাকি টাকা দেওয়ার শেষ সময়", "lines": cited, "date_iso": "2026-12-21"}])["deadlines"]
        assert (late["date_iso"], late["text"], late["check"]) == (None, nfc("বাকি টাকা দেওয়ার সময় ৩০ দিন"), False)
    visa = ["Date: 22 December 2026", "To release the visa you must first pay the charge of Tk 35,000."]
    assert card(web, monkeypatch, visa, deadlines=[{"text": "চার্জ দেওয়ার শেষ দিন", "lines": [1], "date_iso": "2026-12-22"}])["deadlines"] == []
    tonight = ["তারিখ: ২৪/১২/২০২৬", "আজ রাত ৯:৩০ মিনিটে আপনার বিদ্যুৎ সংযোগ বিচ্ছিন্ন করা হবে।"]
    for label in ("সংযোগ বিচ্ছিন্ন করার দিন", "যোগাযোগ করার শেষ দিন"):
        [today] = card(web, monkeypatch, tonight, deadlines=[{"text": label, "lines": [1, 2], "date_iso": "2026-12-24"}])["deadlines"]
        assert today["date_iso"] == "2026-12-24"


def test_a_date_line_about_a_day_to_come():
    # "Date: ..." is mostly the day a letter was written. But nobody writes a letter in the future.
    interview = ["Interview for the post of Office Assistant", "Date: 5 January 2099", "Bring your certificates."]
    assert [d["date_iso"] for d in other_dates(interview, set())] == ["2099-01-05"]
    assert not other_dates(["Date: 5 January 2024"], set())
    [day] = ground([{"text": "ইন্টারভিউর দিন", "lines": [2], "date_iso": "2099-01-05"}], interview)
    assert day["date_iso"] == "2099-01-05"


POLICY = ["Meghna Shield Life Insurance PLC", "The premium of Tk 6,250 falls due on 5 January 2027.", "A grace period of 30 days from the due date is allowed.",
          "If the premium is not received by 4 February 2027 the policy will lapse and the life cover will stop."]


@pytest.mark.parametrize("said, right, cited", [
    ("৫ জানুয়ারি ২০২৭ এর মধ্যে টাকা না দিলে পলিসি বাতিল হয়ে যাবে।", "৪ ফেব্রুয়ারি ২০২৭ এর মধ্যে টাকা না দিলে পলিসি বাতিল হয়ে যাবে।", [2, 4]),
    ("৫ জানুয়ারি ২০২৭ এর মধ্যে ৬,২৫০ টাকা না দিলে পলিসি বাতিল হয়ে যাবে।", "৪ ফেব্রুয়ারি ২০২৭ এর মধ্যে ৬,২৫০ টাকা না দিলে পলিসি বাতিল হয়ে যাবে।", [2, 4]),
    ("৫ জানুয়ারি ২০২৭ এর মধ্যে টাকা না দিলে ৪ ফেব্রুয়ারি ২০২৭ এর মধ্যে পলিসি বাতিল হয়ে যাবে।", "৪ ফেব্রুয়ারি ২০২৭ এর মধ্যে টাকা না দিলে পলিসি বাতিল হয়ে যাবে।", [2, 4]),
    ("৫ জানুয়ারি ২০২৭ এর মধ্যে টাকা দিতে হবে, আর ৪ ফেব্রুয়ারি ২০২৭ এর মধ্যে না দিলে পলিসি বাতিল হয়ে যাবে।", None, [2, 4]),
    ("৫ জানুয়ারি ২০২৭ এর মধ্যে ৬,২৫০ টাকা দিতে হবে।", None, [2]),
    ("৫ জানুয়ারি ২০২৭ এর মধ্যে টাকা না দিলে পলিসি বাতিল হবে না।", None, [2, 4]), ("৫ জানুয়ারি ২০২৭ এর মধ্যে টাকা না দিলেও পলিসি বাতিল হবে না।", None, [2, 4])])
def test_by_when_or_it_is_cancelled(said, right, cited):
    [got] = ground([{"text": said, "lines": cited}], POLICY)
    assert (got["text"], got["check"], [s["n"] for s in got["sources"]]) == (nfc(right or said), False, cited)


def test_two_days_with_a_loss_are_left_alone():
    lines = ["বিল ৩১/১২/২০২৬ তারিখের মধ্যে না দিলে ছাড় বাতিল হইবে।", "১০/০১/২০২৭ তারিখের মধ্যে না দিলে সংযোগ বিচ্ছিন্ন করা হইবে।"]
    said = nfc("৩১ ডিসেম্বর ২০২৬ এর মধ্যে না দিলে ছাড় বাতিল হবে।")
    assert ground([{"text": said, "lines": [1]}], lines)[0]["text"] == said


def test_the_overdue_amount_is_on_another_line():
    lines = ["You have failed to repay the overdue amount of Tk 3,45,600.", "Pay it within 30 days from the date of this notice."]
    [step] = ground([{"text": "৩০ দিনের মধ্যে ৩,৪৫,৬০০ টাকা ব্যাংকে জমা দিন।", "lines": [2]}], lines)
    assert not step["check"] and [s["n"] for s in step["sources"]] == [1, 2]
    [late] = in_days(ground([{"text": "বাকি টাকা দেওয়ার ৩০ দিনের শেষ সময়", "lines": [2], "date_iso": None}], lines))
    assert late["text"] == nfc("বাকি টাকা দেওয়ার ৩০ দিনের সময়")


CASHIER = "The outstanding amount is to be settled at the Cash Counter by 24/12/2026, 5:00 PM."


@pytest.mark.parametrize("claim, lines, right", [
    ("২৬/১২/২০২৬ বিকেল ৫:০০ টার মধ্যে টাকা দিতে হবে।", [CASHIER], "২৪ ডিসেম্বর ২০২৬ বিকেল ৫:০০ টার মধ্যে টাকা দিতে হবে।"),
    ("৩১ জানুয়ারি ২০২৬ এর পর সংযোগ বিচ্ছিন্ন হবে।", ["৩১/০১/২০২৭ এর পর সংযোগ বিচ্ছিন্ন করা হইবে।"], "৩১ জানুয়ারি ২০২৭ এর পর সংযোগ বিচ্ছিন্ন হবে।"),
    ("১ জানুয়ারির মধ্যে আবেদন করুন।", [LOAN], "১০ জানুয়ারির মধ্যে আবেদন করুন।"),
    # Counted by the model, or two dates to choose from: it stays as it is, marked.
    ("১৬ জানুয়ারি ২০২৭ এর মধ্যে টাকা দিন।", ["Pay within 15 days from 1 January 2027."], None),
    ("১৪ জানুয়ারি ২০২৭ থেকে জরিমানা লাগবে।", ["After 13 January 2027 a fine applies."], None),
    ("২৬ ডিসেম্বর ২০২৬ তারিখে আসুন।", ["Open from 10 January 2027 to 20 January 2027."], None),
    ("১২ ডিসেম্বর ২০২৬ তারিখে রিপোর্ট নিয়ে ২৪ ডিসেম্বর ২০২৬ তারিখে আসুন।", [CASHIER], None)])
def test_a_date_the_model_miscopied(claim, lines, right):
    [got] = ground([{"text": claim, "lines": list(range(1, len(lines) + 1))}], lines)
    assert (got["text"], got["check"]) == ((nfc(right), False) if right else (nfc(claim), True))


def test_a_date_that_is_elsewhere_is_not_corrected():
    lines = [CASHIER, "Discharge on 26/12/2026."]
    assert ground([{"text": "২৬/১২/২০২৬ এর মধ্যে টাকা দিন।", "lines": [1]}], lines)[0]["check"]


def test_a_right_date_is_not_doubted_for_its_label():
    school = ["Re-admission will be held from 27 December 2026 to 7 January 2027.", "One to Five | 3,200", "Class 9 to 10: Tk 4,800"]
    [day] = ground([{"text": "ক্লাস ১ থেকে ১০ এর ভর্তির শেষ দিন", "lines": [1], "date_iso": "2027-01-07"}], school)
    assert (day["date_iso"], day["check"]) == ("2027-01-07", False)
    [wrong] = ground([{"text": "৩,২০০ টাকা দেওয়ার শেষ দিন", "lines": [1], "date_iso": "2027-01-07"}], school)
    assert wrong["check"]  # an amount still needs its own line
    assert ground([{"text": "ক্লাস ১ থেকে ১০ এর ভর্তির শেষ দিন", "lines": [1], "date_iso": "2027-01-07"}], school, {1: ["7"]})[0]["check"]  # the two readings disagree


def test_nothing_is_put_right_in_an_answer(web, monkeypatch):  # noqa: F811
    # "Can I pay on 10 February?" "Yes, on 10 February": changing that to the paper's 4 February would make a wrong "yes" look right.
    # So the answer is given from the paper's date instead.
    reply = "FOUND [2]: হ্যাঁ, ৬২৫ টাকা দিলে হবে।"
    got = ask(web, monkeypatch, POLICY, "৬২৫ টাকা দিলে হবে?", reply, reply)
    assert got["check"] and nfc(reply.split(": ")[1]) == got["text"]
    got = ask(web, monkeypatch, POLICY, "১০ ফেব্রুয়ারি টাকা দিলে হবে?", *["FOUND [4]: হ্যাঁ, ১০ ফেব্রুয়ারি ২০২৭ তারিখে দিলে হবে।"] * 2)
    assert nfc("৪ ফেব্রুয়ারি পর্যন্ত") in got["text"] and nfc("মধ্যে পড়ে না") in got["text"] and nfc("হ্যাঁ") not in got["text"]


# ---------- questions that went wrong after the lines were cut in a new way ----------

TAX = ["The assessed holding tax for your premises is Tk 8,400.",
       "A rebate of 10% is allowed if the full amount is paid on or before 31 December 2026, in which case Tk 7,560 is payable.",
       "The full amount of Tk 8,400 is payable from 1 January 2027 to 31 March 2027.",
       "A surcharge of 5% shall be added from 1 April 2027, making the amount Tk 8,820.", "Payment may be made at the Nagar Bhaban, Room 12."]


@pytest.mark.parametrize("question, right, long_one", [("২৮ ডিসেম্বর দিলে কত?", 1, "[applies on"), ("৫ জানুয়ারি দিলে কত?", 2, "[does NOT apply on"), ("১০ এপ্রিল দিলে কত?", 3, "[does NOT apply on")])
def test_a_long_line_can_be_a_price_step(question, right, long_one):
    # The model was only told that the full price doesn't apply on the 28th, and said "no discount, pay 8,400" 7 times out of 7.
    seen = asked_day(question, TAX, TODAY).lines
    assert [i for i, line in enumerate(seen) if line.startswith("[applies on")] == [right] and seen[1].startswith(long_one)
    assert all(line.startswith("[left out") for i, line in enumerate(seen) if i in (2, 3) and i != right) and seen[0] == TAX[0] and seen[4] == TAX[4]


def test_an_answer_with_two_prices_for_one_day(web, monkeypatch):  # noqa: F811
    both = "FOUND [2, 3]: ২৮ ডিসেম্বর দিলে ৭,৫৬০ টাকা দিতে হবে। ২৮ ডিসেম্বর দিলে ছাড় পাবেন না, তাই পুরো ৮,৪০০ টাকা দিতে হবে।"
    assert ask(web, monkeypatch, TAX, "২৮ ডিসেম্বর দিলে কত?", both, both)["check"]
    later = "FOUND [2, 3]: ২৮ ডিসেম্বর দিলে ৭,৫৬০ টাকা দিতে হবে। ১ জানুয়ারি থেকে ৮,৪০০ টাকা লাগবে।"
    assert not ask(web, monkeypatch, TAX, "২৮ ডিসেম্বর দিলে কত?", later)["check"]


@pytest.mark.parametrize("question, reply, said", [
    ("১২ জানুয়ারি পরীক্ষা আছে?", "না, ১০ জানুয়ারি থেকে আগের রুটিন অনুযায়ী পরীক্ষা হবে।", "১০ জানুয়ারি থেকে আগের রুটিন অনুযায়ী পরীক্ষা হবে।"),
    ("১২ জানুয়ারি পরীক্ষা কি বন্ধ?", "না, ১০ জানুয়ারি থেকে আগের রুটিন অনুযায়ী পরীক্ষা হবে।", None),
    ("৮ জানুয়ারি পরীক্ষা আছে?", "না, ১০ জানুয়ারি থেকে আগের রুটিন অনুযায়ী পরীক্ষা হবে।", None)])
def test_a_no_that_means_yes(web, monkeypatch, question, reply, said):  # noqa: F811
    got = ask(web, monkeypatch, EXAM, question, f"FOUND [5]: {reply}")
    assert (got["text"], got["check"]) == (nfc(said or reply), False)


def test_small_muddles_about_the_asked_day(web, monkeypatch):  # noqa: F811
    form = ["Date: 20 December 2026", "Submit the papers by 7 January 2027."]
    late = ask(web, monkeypatch, form, "১০ জানুয়ারি জমা দিলে হবে?", "FOUND [2]: না, ৭ জানুয়ারির মধ্যে জমা দিতে হবে। ১০ জানুয়ারি ৭ জানুয়ারির পরে।")
    assert (late["text"], late["check"]) == (nfc("না, ৭ জানুয়ারির মধ্যে জমা দিতে হবে।"), False)
    before = ask(web, monkeypatch, GAS, "jan er 5 tarikh dile koto?", "FOUND [4]: ৫ জানুয়ারির আগে দিলে ২,০৬০ টাকা দিতে হবে।")
    assert (before["text"], before["check"]) == (nfc("৫ জানুয়ারি দিলে ২,০৬০ টাকা দিতে হবে।"), False)


def test_within_so_many_days_of_the_letter(web, monkeypatch):  # noqa: F811
    lines = ["Date: 21 December 2026", "Pay the overdue amount within 30 days from the date of this notice.", "Interest is added every month."]
    got = ask(web, monkeypatch, lines, "কত দিনের মধ্যে টাকা দিতে হবে?", "FOUND [2]: আপনাকে ২১ ডিসেম্বরের ৩০ দিনের মধ্যে টাকা দিতে হবে।")
    assert not got["check"] and [s["n"] for s in got["sources"]] == [1, 2]
    other = ask(web, monkeypatch, lines, "কত দিনের মধ্যে?", *["FOUND [3]: ২১ ডিসেম্বরের ৩০ দিনের মধ্যে।"] * 2)
    assert other["check"]


@pytest.mark.parametrize("lines, question, reply, said", [
    (EXAM, "১২ জানুয়ারি পরীক্ষা আছে?", "[5]: না, ১২ জানুয়ারি পরীক্ষা নেই। ১০ জানুয়ারি থেকে আগের রুটিন অনুযায়ী পরীক্ষা হবে।", "১০ জানুয়ারি থেকে আগের রুটিন অনুযায়ী পরীক্ষা হবে।"),
    (["Pay the remaining Tk 3,48,750 by 14 January 2027.", "Tk 30,000 has been received."], "আর কত টাকা বাকি?", "[1, 2]: বাকি ৩,৪৮,৭৫০ টাকা দিতে হবে। ১০ টাকা জমা নেওয়া হয়েছে।", "বাকি ৩,৪৮,৭৫০ টাকা দিতে হবে।"),
    ([LOAN], "১৫ জানুয়ারি আবেদন করা যাবে?", "[1]: না, ১০ জানুয়ারির মধ্যে আবেদন করতে হবে। ১৫ জানুয়ারি সেই তারিখের পরে।", "না, ১০ জানুয়ারির মধ্যে আবেদন করতে হবে।"),
    # The doubt is about the answer itself, so it stays, marked: the other sentence would only hide that.
    (["The bill must be paid by 31 December 2026.", "A late fee will be added."], "জরিমানা কত?", "[1, 2]: জরিমানা ১৫১ টাকা। বিল ৩১ ডিসেম্বরের মধ্যে দিতে হবে।", None)])
def test_only_the_sentences_the_paper_bears_out(web, monkeypatch, lines, question, reply, said):  # noqa: F811
    got = ask(web, monkeypatch, lines, question, *[f"FOUND {reply}"] * 2)
    assert (got["text"], got["check"]) == ((nfc(said), False) if said else (nfc(reply.split("]: ")[1]), True))


def test_a_second_full_answer_comes_first(web, monkeypatch):  # noqa: F811
    half = "FOUND [5]: না, ১২ জানুয়ারি পরীক্ষা নেই। ১০ জানুয়ারি থেকে আগের রুটিন অনুযায়ী পরীক্ষা হবে।"
    full = "হ্যাঁ, ১০ জানুয়ারি থেকে সব পরীক্ষা আগের রুটিন অনুযায়ী হবে।"
    assert ask(web, monkeypatch, EXAM, "১২ জানুয়ারি পরীক্ষা আছে?", half, f"FOUND [5]: {full}")["text"] == nfc(full)


def test_a_ward_the_notice_leaves_out():
    ward = "২৩ নং ওয়ার্ড এই বিজ্ঞপ্তির আওতামুক্ত।"
    assert "does NOT happen there" in for_model([ward], asked=True)[0] and for_model([ward]) == [ward]
    assert tidy(ward) == nfc("২৩ নং ওয়ার্ড এই নোটিশের মধ্যে পড়ে না।")  # "আওতামুক্ত" is an office word


COUNTER = "Payment must be made only at the branch counter to your own loan account."


def test_paying_some_other_way(web, monkeypatch):  # noqa: F811
    missing = ["MISSING: এই কথাটা কাগজে লেখা নেই।"] * 2
    for question in ("বিকাশে টাকা দেওয়া যাবে?", "bkash e bill dewa jabe?", "অনলাইনে টাকা দিতে পারব?"):
        got = ask(web, monkeypatch, [LOAN, COUNTER], question, *missing)
        assert (got["found"], got["text"], [s["n"] for s in got["sources"]]) == (True, nfc("না। কাগজে লেখা আছে, টাকা শুধু শাখার কাউন্টারে গিয়ে দিতে হবে।"), [2])
    # The paper doesn't say how to pay, or takes bKash. Or the question is about cash, or about something else.
    for lines, question in (([LOAN], "বিকাশে টাকা দেওয়া যাবে?"), (["Pay only by bKash merchant 01700-000212."], "বিকাশে টাকা দেওয়া যাবে?"),
                            ([COUNTER], "নগদ টাকা দেওয়া যাবে?"), ([COUNTER], "এজেন্ট কে?")):
        assert not ask(web, monkeypatch, lines, question, *missing)["found"]


SLIP = ["Hajj Pre-Registration Slip", "Serial: N7F2K9", "Name: Rahima", "Date: 19 December 2026", "Pay the remaining Tk 3,48,750 by 14 January 2027."]


def test_a_line_number_inside_a_sentence():
    # It really wrote this. The brackets went and "অনুযায়ী" stayed; and without line 4 the right date was marked "not sure".
    [c] = ground([{"text": "এটি একটি স্লিপ। [4] অনুযায়ী এর তারিখ ১৯ ডিসেম্বর ২০২৬। [5] অনুযায়ী, বাকি ৩,৪৮,৭৫০ টাকা দিতে হবে।", "lines": [1]}], SLIP)
    assert c["text"] == nfc("এটি একটি স্লিপ। এর তারিখ ১৯ ডিসেম্বর ২০২৬। বাকি ৩,৪৮,৭৫০ টাকা দিতে হবে।")
    assert not c["check"] and [s["n"] for s in c["sources"]] == [1, 4, 5]
    # Still marked if that line doesn't say so, and a hidden line is never shown as proof.
    [wrong] = ground([{"text": "[4] অনুযায়ী এর তারিখ ১৮ ডিসেম্বর ২০২৬।", "lines": [1]}], SLIP, asked=True)
    assert wrong["check"]
    [c] = ground([{"text": "[4] অনুযায়ী এর তারিখ ১৯ ডিসেম্বর ২০২৬।", "lines": [1]}], SLIP, hidden={4})
    assert [s["n"] for s in c["sources"]] == [1]


@pytest.mark.parametrize("said", ["লাইন ৯ অনুযায়ী বাকি টাকা দিতে হবে।", "৯ নম্বর লাইন অনুসারে বাকি টাকা দিতে হবে।", "লাইন [9] অনুযায়ী বাকি টাকা দিতে হবে।",
                                  "[9, 10] অনুসারে, বাকি টাকা দিতে হবে।", "বাকি টাকা দিতে হবে (লাইন ৯)।", "বাকি টাকা দিতে হবে (লাইন ৯ ও ১০ অনুযায়ী)।", "বাকি টাকা দিতে হবে [9]।"])
def test_every_way_of_naming_a_line_goes(said):
    assert tidy(said) == nfc("বাকি টাকা দিতে হবে।")


def test_what_is_no_line_of_the_paper_stays():
    for said in ("১০ জানুয়ারি থেকে আগের রুটিন অনুযায়ী পরীক্ষা হবে।", "কাগজ অনুযায়ী আপনাকে জবাব দিতে হবে।", "ধারা ৯ অনুযায়ী জরিমানা হবে।", "অনলাইন ৯ অনুযায়ী দিন।"):
        assert tidy(said) == nfc(said)


@pytest.mark.parametrize("line, said", [("MRT Line-6 will remain closed on Friday.", "শুক্রবার ৬ নম্বর লাইনে ট্রেন চলবে না।"),
                                        ("মেট্রো লাইন ৬ শুক্রবার বন্ধ।", "৬ নম্বর লাইনে ট্রেন চলবে না।"),
                                        ("Please stand in queue no. 3 to pay.", "টাকা জমা দিতে ৩ নম্বর লাইনে দাঁড়াবেন।"),
                                        ("৩ নং লাইনে দাঁড়াইবেন।", "আপনি ৩ নম্বর লাইনে দাঁড়াবেন।")])
def test_a_line_the_paper_is_about(line, said):
    # "There is no train on line 6" used to vanish: it looked like talk about the paper's sixth line.
    [c] = ground([{"text": said, "lines": [1]}], [line])
    assert c["text"] == nfc(said)
    [c] = ground([{"text": "মোট ৫০ টাকা দিতে হবে। এই তথ্য ২ নম্বর লাইনে আছে।", "lines": [2]}], [line, "Total: Tk 50"])
    assert c["text"] == nfc("মোট ৫০ টাকা দিতে হবে।")


def test_an_answer_that_is_only_what_a_line_says():
    lines = ["Residents of Block C are exempt from this fee.", "Payment will be received from 10 to 25 January 2027."]
    for said, left in (("১ নম্বর লাইনে বলা আছে সি ব্লকের বাসিন্দারা অব্যাহতি পাবেন।", "সি ব্লকের বাসিন্দারা অব্যাহতি পাবেন।"),
                       ("২ নম্বর লাইনে ১০ থেকে ২৫ জানুয়ারির মধ্যে টাকা দেওয়ার কথা বলা আছে।", "১০ থেকে ২৫ জানুয়ারির মধ্যে টাকা দেওয়ার কথা বলা আছে।"),
                       ("আপনাকে [2]-এ বলা হয়েছে যে ১০ থেকে ২৫ জানুয়ারির মধ্যে টাকা দেবেন।", "১০ থেকে ২৫ জানুয়ারির মধ্যে টাকা দেবেন।")):
        [c] = ground([{"text": said, "lines": [1, 2]}], lines, asked=True)
        assert (c["text"], c["check"]) == (nfc(left), False)
    assert ground([{"text": "এই তথ্য ২ নম্বর লাইনে আছে।", "lines": [2]}], lines) == []


@pytest.mark.parametrize("line, label, said", [
    ("It must be valid until at least 20 November 2027.", "পাসপোর্টের মেয়াদ শেষ হওয়ার তারিখ", "পাসপোর্টের মেয়াদ অন্তত এই দিন পর্যন্ত থাকতে হবে"),
    ("It must be valid until at least 20 November 2027.", "পাসপোর্ট বৈধ থাকার শেষ দিন", "পাসপোর্ট অন্তত এই দিন পর্যন্ত বৈধ থাকতে হবে"),
    ("পাসপোর্টের মেয়াদ ২০ নভেম্বর ২০২৭ পর্যন্ত থাকতে হবে।", "মেয়াদ শেষ হওয়ার দিন", "অন্তত এই দিন পর্যন্ত বৈধ থাকতে হবে"),
    ("It must be valid until at least 20 November 2027.", "পাসপোর্টের মেয়াদ অন্তত এই তারিখ পর্যন্ত থাকতে হবে", "পাসপোর্টের মেয়াদ অন্তত এই তারিখ পর্যন্ত থাকতে হবে"),
    # A licence that does end that day
    ("This licence is valid until 20 November 2027.", "লাইসেন্সের মেয়াদ শেষ হওয়ার তারিখ", "লাইসেন্সের মেয়াদ শেষ হওয়ার তারিখ")])
def test_must_be_valid_until_is_not_the_day_it_expires(line, label, said):
    [d] = with_a_date([{"text": label, "lines": [1], "date_iso": "2027-11-20"}], [line])
    assert d["text"] == nfc(said)


WARD_23 = ["Water supply will be off from 27 to 28 December 2026.", "Ward No. 23 is exempt from this notice."]


@pytest.mark.parametrize("question, reply, said", [
    ("২৩ নম্বর ওয়ার্ডে পানি থাকবে?", "না, ২৩ নম্বর ওয়ার্ডে পানি সরবরাহ বন্ধ থাকবে না।", "২৩ নম্বর ওয়ার্ডে পানি সরবরাহ বন্ধ থাকবে না।"),
    ("23 no ward e pani thakbe?", "না, ২৩ নং ওয়ার্ড এই বিজ্ঞপ্তির আওতামুক্ত।", "২৩ নং ওয়ার্ড এই নোটিশের মধ্যে পড়ে না।"),
    # Here "no" is the right word
    ("২৩ নম্বর ওয়ার্ডে পানি বন্ধ থাকবে?", "না, ২৩ নম্বর ওয়ার্ডে পানি সরবরাহ বন্ধ থাকবে না।", None),
    ("২৩ নম্বর ওয়ার্ড কি এই নোটিশে পড়ে?", "না, ২৩ নং ওয়ার্ড এই নোটিশের মধ্যে পড়ে না।", None),
    ("১০ নম্বর ওয়ার্ডে পানি থাকবে?", "না, পানি সরবরাহ বন্ধ থাকবে।", None)])
def test_a_no_that_only_confuses(web, monkeypatch, question, reply, said):  # noqa: F811
    assert ask(web, monkeypatch, WARD_23, question, *[f"FOUND [1, 2]: {reply}"] * 2)["text"] == nfc(said or reply)


def test_a_second_line_number_leaves_no_colon():
    assert tidy("সিবিসি করতে হবে। [10]: ৫ দিন পর রিপোর্ট নিয়ে আসতে হবে।") == nfc("সিবিসি করতে হবে। ৫ দিন পর রিপোর্ট নিয়ে আসতে হবে।")
