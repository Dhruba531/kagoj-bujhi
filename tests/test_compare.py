"""The model compares the days and hours in a line of its own before it answers. These are real replies from Sarvam 105B."""

import ast
from collections import Counter
from datetime import date
from pathlib import Path

import pytest

from app import main
from app.hours import _window, without_worked_out
from app.paper import asked_day, fix_penalty, in_that_month, nfc, parse_answer, pay_once, tidy, with_a_date, without_made_up_ifs
from app.safety import for_model
from tests.test_api import web  # noqa: F401
from tests.test_new_papers import ask, card

TODAY = date(2026, 12, 24)
CARD = ["চরপাড়া ইউনিয়নের ভোটারদের স্মার্ট কার্ড দেওয়া হবে ৫ জানুয়ারি থেকে ৮ জানুয়ারি ২০২৭ পর্যন্ত।", "প্রতিদিন সকাল ৯টায় শুরু হয়ে বিকাল ৪টায় শেষ হবে।"]
CLINIC = ["সকাল ৯টা থেকে দুপুর ১টা পর্যন্ত রোগী দেখা হয়।", "টিকা দেওয়া হয় প্রতি মাসের প্রথম রবিবার।"]
COLLEGE = ["Online application: 26 December 2026 to 10 January 2027", "Result: 15 January 2027"]
POLICE = ["আপনাকে আগামী ৯ জানুয়ারি ২০২৭ শনিবার বেলা ১১টায় তদন্ত কর্মকর্তার সামনে উপস্থিত হতে বলা হলো।"]
BUS = ["Journey date: 28 December 2026 (Monday)", "Departure: 10:00 PM", "Tickets can be cancelled up to 12 hours before departure with a 20% charge."]
WATER = ["পাম্প মেরামতের কারণে আগামীকাল ২৫ ডিসেম্বর সকাল ৬টা থেকে পরবর্তী ২৪ ঘণ্টা পানি থাকবে না।"]


@pytest.fixture(autouse=True)
def _on_the_24th(monkeypatch):
    monkeypatch.setattr(main, "_today", lambda: TODAY)


def test_the_line_for_itself_is_never_part_of_the_answer():
    for reply in ("THINK: Line 3 says 8 January. => NO\nFOUND [3]: না, ৮ জানুয়ারি শেষ দিন।", "**THINK:** লাইন ৩ বলছে ৮ জানুয়ারি।\nতাই না। => NO\n\nFOUND [3]: না, ৮ জানুয়ারি শেষ দিন। => NO",
                  "THINK: Line 3 says 8 January. => NO FOUND [3]: না, ৮ জানুয়ারি শেষ দিন।\n</t>"):
        assert parse_answer(reply) == {"found": True, "answer": nfc("না, ৮ জানুয়ারি শেষ দিন।"), "lines": [3], "agrees": True}, reply
    assert not parse_answer("THINK: No line says anything about parking. => NOT THERE\nMISSING: এই কথাটা কাগজে লেখা নেই।")["found"]
    assert parse_answer("THINK: They ask about 9 January. Line 3 says") is None  # cut off, so ask again
    assert parse_answer("THINK: x => YES\nFOUND [2]: না, হবে না।")["agrees"] is False
    assert "agrees" not in parse_answer("THINK: x => YES\nFOUND [9]: না গেলে একতরফা রায় হবে।")  # "if you don't go", not "no"


def test_an_answer_against_its_own_reasoning(web, monkeypatch):  # noqa: F811
    lines = ["Power will be off in Sector 7 on Saturday, 2 January 2027.", "Sector 9 will not be affected."]
    torn, right = "THINK: Sector 9 will not be affected. => YES\nFOUND [2]: না, ৯ নম্বর সেক্টরে কারেন্ট থাকবে না।", "THINK: Sector 9 will not be affected. => YES\nFOUND [2]: হ্যাঁ, ৯ নম্বর সেক্টরে কারেন্ট থাকবে।"
    got = ask(web, monkeypatch, lines, "৯ নম্বর সেক্টরে কারেন্ট থাকবে?", torn, right)
    assert (got["text"], got["check"]) == (nfc("হ্যাঁ, ৯ নম্বর সেক্টরে কারেন্ট থাকবে।"), False)
    assert ask(web, monkeypatch, lines, "৯ নম্বর সেক্টরে কারেন্ট থাকবে?", torn, torn)["check"]
    # With a plain "no" in the paper only the "=> YES" is careless. The model is asked once more and then believed.
    free = "THINK: Line 1 clearly says that no fee is payable. => YES\nFOUND [1]: না, এই সার্ভিসের জন্য কোনো টাকা লাগবে না।"
    assert not ask(web, monkeypatch, ["No fee is payable for this service.", "Mirpur Branch"], "টাকা লাগবে?", free, free)["check"]
    yes = "THINK: Line 1 says that no fee is payable. => NO\nFOUND [1]: হ্যাঁ, এই সার্ভিসের জন্য টাকা লাগবে।"
    assert ask(web, monkeypatch, ["No fee is payable for this service.", "Mirpur Branch"], "টাকা লাগবে?", yes, yes)["check"]
    assert "everything goes on as usual" in for_model(lines, asked=True)[1]


@pytest.mark.parametrize("lines, question, reply, check", [
    # The person's own day and hour aren't in the paper. That is no reason for doubt if the model has compared them.
    (CARD, "৬ জানুয়ারি বিকাল ৫টায় গেলে হবে?", "THINK: 5 pm is after 4 pm. => NO\nFOUND [1, 2]: না, ৬ জানুয়ারি বিকাল ৪টায় শেষ হবে। ৫টায় গেলে হবে না।", False),
    (CARD, "৬ জানুয়ারি বিকাল ৫টায় গেলে হবে?", "FOUND [1, 2]: না, ৬ জানুয়ারি বিকাল ৪টায় শেষ হবে। ৬ জানুয়ারি বিকাল ৫টায় হবে না।", True),
    (CLINIC, "৩ জানুয়ারি টিকা দেবে?", "THINK: 3 January is the first Sunday. => YES\nFOUND [2]: হ্যাঁ, ৩ জানুয়ারি প্রথম রবিবার হওয়ায় টিকা দেওয়া হবে।", False),
    # But not if it is given out as the paper's own, or if the paper's dates say otherwise.
    (CARD, "৬ জানুয়ারি বিকাল ৫টায় গেলে হবে?", "THINK: 5 pm is after 4 pm. => NO\nFOUND [1, 2]: না, বিকাল ৫টার পরে গেলে হবে না।", True),
    (BUS, "২৮ তারিখ বিকালে টিকিট বাতিল করা যাবে?", "THINK: Departure is at 10 pm. => YES\nFOUND [1, 3]: হ্যাঁ, ২৮ ডিসেম্বর বিকালে টিকিট বাতিল করা যাবে।", True)])
def test_the_day_and_hour_of_the_question(web, monkeypatch, lines, question, reply, check):  # noqa: F811
    assert ask(web, monkeypatch, lines, question, reply, reply)["check"] == check


def test_a_yes_after_the_last_day(web, monkeypatch):  # noqa: F811
    reply = "THINK: it is open. => YES\nFOUND [1]: হ্যাঁ, ১২ জানুয়ারি আবেদন করা যাবে।"
    got = ask(web, monkeypatch, COLLEGE, "১২ জানুয়ারি আবেদন করা যাবে?", reply, reply)
    assert got["check"] or not got["text"].startswith(nfc("হ্যাঁ"))


def test_the_question_is_not_the_papers_last_day(web, monkeypatch):  # noqa: F811
    got = ask(web, monkeypatch, COLLEGE, "৫ জানুয়ারি আবেদন করা যাবে?", *["THINK: 5 January is inside. => YES\nFOUND [1]: হ্যাঁ, ৫ জানুয়ারি ২০২৭ পর্যন্ত অনলাইনে আবেদন করা যাবে।"] * 2)
    assert nfc("৫ জানুয়ারি ২০২৭ পর্যন্ত") not in got["text"] and nfc("১০ জানুয়ারি পর্যন্ত") in got["text"] and not got["check"]


def test_the_same_hour_in_other_words(web, monkeypatch):  # noqa: F811
    got = ask(web, monkeypatch, POLICE, "৯ তারিখ সকাল ১১টায় যাব?", "THINK: x => NO\nFOUND [1]: না, ৯ জানুয়ারি বেলা ১১টায় যেতে হবে, সকাল ১১টায় নয়।")
    assert got["text"] == nfc("কাগজে ৯ জানুয়ারি সকাল ১১টায় সময় দেওয়া আছে।")


@pytest.mark.parametrize("line, text", [
    (WATER[0], "২৫ ডিসেম্বর সকাল ৬টা থেকে ২৬ ডিসেম্বর সকাল ৬টা পর্যন্ত"),
    ("Water will be off from 6 am on 25 December 2026 for the next 24 hours.", "২৫ ডিসেম্বর সকাল ৬টা থেকে ২৬ ডিসেম্বর সকাল ৬টা পর্যন্ত"),
    ("Gas supply will be shut down on 28 December 2026 from 10:00 PM for 12 hours.", "২৮ ডিসেম্বর রাত ১০টা থেকে ২৯ ডিসেম্বর সকাল ১০টা পর্যন্ত"),
    ("২ জানুয়ারি ২০২৭ সকাল ৮টা হতে টানা ৪ ঘণ্টা বিদ্যুৎ সরবরাহ বন্ধ থাকবে।", "২ জানুয়ারি সকাল ৮টা থেকে দুপুর ১২টা পর্যন্ত"),
    ("জরুরি প্রসব সেবা ২৪ ঘণ্টা খোলা।", None), (BUS[2], None)])
def test_a_cut_for_so_many_hours(line, text):
    window = _window(1, line, [TODAY])
    assert (nfc(window.text()).translate(str.maketrans("0123456789", "০১২৩৪৫৬৭৮৯")) if window else None) == (text and nfc(text))


@pytest.mark.parametrize("question, reply, start", [
    ("২৬ তারিখ সকাল ৮টায় পানি পাব?", "না, ২৫ ডিসেম্বর সকাল ৬টা থেকে পরবর্তী ২৪ ঘণ্টা পানি থাকবে না।", "কাগজে ২৫ ডিসেম্বর সকাল ৬টা থেকে ২৬ ডিসেম্বর সকাল ৬টা পর্যন্ত বন্ধ থাকার কথা লেখা আছে। ২৬ ডিসেম্বর সকাল ৮টা এর মধ্যে পড়ে না।"),
    ("২৬ তারিখ ভোর ৫টায় পানি থাকবে?", "না, ২৬ ডিসেম্বর সকাল ৬টা থেকে ২৪ ঘণ্টা পানি থাকবে না।", "কাগজে ২৫ ডিসেম্বর সকাল ৬টা থেকে"),
    ("২৬ তারিখ ভোর ৫টায় পানি থাকবে?", "না, ২৫ ডিসেম্বর সকাল ৬টা থেকে পরবর্তী ২৪ ঘণ্টা পানি থাকবে না।", "না, ২৫ ডিসেম্বর সকাল ৬টা থেকে পরবর্তী ২৪ ঘণ্টা পানি থাকবে না।")])
def test_when_the_water_is_back(web, monkeypatch, question, reply, start):  # noqa: F811
    assert ask(web, monkeypatch, WATER, question, f"THINK: x => NO\nFOUND [1]: {reply}")["text"].startswith(nfc(start))


def test_come_a_quarter_of_an_hour_early(web, monkeypatch):  # noqa: F811
    lines = ["Biometric enrolment: 6 January 2027, 11:00 AM", "Please arrive 15 minutes early."]
    for time, check in (("১০:৪৫", False), ("১০:৩০", True)):
        assert ask(web, monkeypatch, lines, "কয়টায় যেতে হবে?", *[f"THINK: x => TELL\nFOUND [1, 2]: আপনাকে সকাল {time}টায় যেতে হবে।"] * 2)["check"] == check
    assert without_worked_out("সকাল ১০:৪৫টায়", lines[:1]) == nfc("সকাল ১০:৪৫টায়")


def test_the_day_of_the_week_when_the_paper_has_no_dates():
    assert asked_day("৩ জানুয়ারি টিকা দেবে?", CLINIC, TODAY).notes == ["3 January 2027 is the first Sunday of that month"]


def test_an_english_month_in_a_bangla_answer():
    assert tidy("আপনাকে 4 January 2027, সন্ধ্যা 6:30 টায় যেতে হবে।") == nfc("আপনাকে ৪ জানুয়ারি ২০২৭, সন্ধ্যা ৬:৩০ টায় যেতে হবে।")
    assert "Chest X-ray" in tidy("আপনার Chest X-ray করতে হবে।")


def test_ten_at_night_stays_at_night(web, monkeypatch):  # noqa: F811
    lines = ["Support by phone: every day, 8 AM to 11 PM.", "Bill counter: 10 AM to 6 PM, closed on Fridays."]
    got = ask(web, monkeypatch, lines, "রাত ১০টায় ফোন করলে ধরবে?", "THINK: 10 pm is before 11 pm. => YES\nFOUND [1]: হ্যাঁ, রাত ১০টায় ফোন করলে ধরবে।")
    assert (got["text"], got["check"]) == (nfc("হ্যাঁ, রাত ১০টায় ফোন করলে ধরবে।"), False)


def test_an_hour_early_is_not_wrong(web, monkeypatch):  # noqa: F811
    lines = ["The hearing will be held on 18 January 2027 at 10:00 AM."]
    got = ask(web, monkeypatch, lines, "১৮ তারিখ সকাল ৯টায় গেলে চলবে?", "THINK: x => NO\nFOUND [1]: না, ১৮ জানুয়ারি সকাল ১০টায় শুনানি হবে। সকাল ৯টায় গেলে চলবে না।")
    assert got["text"] == nfc("কাগজে ১৮ জানুয়ারি সকাল ১০টায় সময় দেওয়া আছে। সকাল ৯টা তার আগে।")


BANK = ["Your account has been marked for a KYC update.", "Please submit the documents at Mirpur Branch on or before 15 January 2027."]  # 15 January is a Friday
UNTIL = "কাগজে ১৫ জানুয়ারি পর্যন্ত সময় দেওয়া আছে।"


@pytest.mark.parametrize("question, says", [
    ("শুক্রবার বিকালে গেলে হবে?", f"{UNTIL} তবে শুক্রবার বিকালে খোলা থাকে কি না, কাগজে লেখা নেই।"),
    ("১০ জানুয়ারি বিকাল ৪টায় গেলে হবে?", f"{UNTIL} ১০ জানুয়ারি এর মধ্যে পড়ে। তবে সেদিন বিকাল ৪টায় খোলা থাকে কি না, কাগজে লেখা নেই।"),
    ("১৫ জানুয়ারি গেলে হবে?", f"{UNTIL} ১৫ জানুয়ারি এর মধ্যে পড়ে। তবে সেদিন শুক্রবার, খোলা থাকে কি না, কাগজে লেখা নেই।"),
    ("৫ জানুয়ারি গেলে হবে?", "হ্যাঁ, ১৫ জানুয়ারির মধ্যে গেলে হবে।")])
def test_a_last_day_says_nothing_about_opening_hours(web, monkeypatch, question, says):  # noqa: F811
    for reply in ("THINK: x => YES\nFOUND [2]: হ্যাঁ, ১৫ জানুয়ারির মধ্যে গেলে হবে।", "MISSING: এই কথাটা কাগজে লেখা নেই।") if "শুক্রবার" in question else ("THINK: x => YES\nFOUND [2]: হ্যাঁ, ১৫ জানুয়ারির মধ্যে গেলে হবে।",):
        got = ask(web, monkeypatch, BANK, question, reply, reply)
        assert (got["text"], got["check"]) == (nfc(says), False)


def test_the_hours_are_in_another_line(web, monkeypatch):  # noqa: F811
    lines = ["Your return must be filed by 31 January 2027.", "Help desk: Sunday to Thursday, 10 am to 4 pm, until 31 January."]
    got = ask(web, monkeypatch, lines, "শুক্রবার হেল্প ডেস্কে গেলে হবে?", *["THINK: x => YES\nFOUND [1]: হ্যাঁ, শুক্রবার গেলে হবে।"] * 2)
    assert nfc("শুক্রবার এর মধ্যে পড়ে।") not in got["text"]


BILL = ["বিল ইস্যুর তারিখ: ১০/১২/২০২৬", "সর্বমোট প্রদেয় | ৩,০১৭", "বিল পরিশোধের শেষ তারিখ: ৩১/১২/২০২৬।", "নির্ধারিত তারিখের পর বিলম্ব মাশুলসহ মোট ৩,১৬৮ টাকা প্রদেয় হইবে।",
        "১০/০১/২০২৭ তারিখের মধ্যে সমুদয় বকেয়া পরিশোধ না করিলে বিনা নোটিশে সংযোগ বিচ্ছিন্ন করা হইবে।"]
LATE = "তবে ৫ জানুয়ারি দিলে মোট ৩,১৬৮ টাকা দিতে হবে।"


@pytest.mark.parametrize("question, reply, text", [
    ("৫ জানুয়ারি বিল দিলে হবে?", "THINK: x => YES\nFOUND [4, 5]: হ্যাঁ, ৫ জানুয়ারি বিল দিলে হবে। ১০/০১/২০২৭ তারিখের মধ্যে বকেয়া পরিশোধ করতে হবে।",
     f"হ্যাঁ, ৫ জানুয়ারি বিল দিলে হবে। ১০/০১/২০২৭ তারিখের মধ্যে বকেয়া পরিশোধ করতে হবে। {LATE}"),
    ("৫ জানুয়ারি বিল দিলে হবে?", "THINK: x => NO\nFOUND [5]: না, ১০/০১/২০২৭ তারিখের মধ্যে বকেয়া পরিশোধ না করলে সংযোগ বিচ্ছিন্ন করা হবে।",
     f"১০/০১/২০২৭ তারিখের মধ্যে বকেয়া পরিশোধ না করলে সংযোগ বিচ্ছিন্ন করা হবে। {LATE}"),
    ("৫ জানুয়ারি বিল দিলে হবে?", "THINK: x => YES\nFOUND [4]: হ্যাঁ, তবে ৩,১৬৮ টাকা দিতে হবে।", "হ্যাঁ, তবে ৩,১৬৮ টাকা দিতে হবে।"),  # once is enough
    ("৫ জানুয়ারি দিলে লাইন কাটবে?", "THINK: x => NO\nFOUND [5]: না, ১০/০১/২০২৭ তারিখের মধ্যে না দিলে সংযোগ বিচ্ছিন্ন করা হবে।", "না, ১০/০১/২০২৭ তারিখের মধ্যে না দিলে সংযোগ বিচ্ছিন্ন করা হবে।"),
    ("২৮ ডিসেম্বর বিল দিলে হবে?", "THINK: x => YES\nFOUND [3]: হ্যাঁ, ৩১ ডিসেম্বরের মধ্যে দিলে হবে।", "হ্যাঁ, ৩১ ডিসেম্বরের মধ্যে দিলে হবে।")])
def test_paying_after_the_due_date(web, monkeypatch, question, reply, text):  # noqa: F811
    got = ask(web, monkeypatch, BILL, question, reply, reply)
    assert (got["text"], got["check"]) == (nfc(text), False)


def test_which_price_after_the_due_date():
    assert asked_day("৫ জানুয়ারি দিলে কত?", BILL, TODAY).late == (4, "3168", False) and asked_day("২৮ ডিসেম্বর দিলে কত?", BILL, TODAY).other == {"3168"}
    fine = "After the due date a fine of Tk 100 will be charged."
    assert asked_day("১৮ জানুয়ারি দিলে কত?", ["Last date: 5 January 2027", "Last date for the form: 9 January 2027", fine], TODAY).late is None  # after which of them?


FEE, FEE_BN = "Fees of Tk 850 are due by 15 January 2027.", "বেতন ৮৫০ টাকা ১৫ জানুয়ারি ২০২৭ তারিখের মধ্যে দিতে হবে।"


@pytest.mark.parametrize("fee, fine, amount", [
    (FEE, "After the due date a fine of Tk 100 will be charged.", "100"), (FEE, "After 15 January 2027 a fine of Tk 100 will be charged.", "100"),
    (FEE, "A late fee of Tk 300 shall be applicable after the last date.", "300"), (FEE, "After the due date a late fee will be charged at Tk. 100/-", "100"),
    (FEE_BN, "নির্ধারিত তারিখের পর ১০০ টাকা জরিমানা দিতে হবে।", "100"), (FEE_BN, "১৫ জানুয়ারি ২০২৭ তারিখের পর অতিরিক্ত ৩০০ টাকা দিতে হবে।", "300"),
    (FEE_BN, "শেষ তারিখের পর জরিমানা হিসেবে ১,০০০ টাকা দিতে হবে।", "1000"), (FEE_BN, "নির্ধারিত তারিখের পর প্রতিদিন ৫০ টাকা জরিমানা লাগবে।", "50")])
def test_a_fine_comes_on_top_of_the_price(fee, fine, amount):
    """The card said "until the 15th Tk 850, after that Tk 100"."""
    lines = [fee, fine, "Pay at the bank."]
    late, early = asked_day("১৮ জানুয়ারি দিলে কত?", lines, TODAY), asked_day("১০ জানুয়ারি দিলে কত?", lines, TODAY)
    assert late.late == (2, amount, True) and not late.other and late.lines[0] == fee and late.lines[1].startswith("[applies on 18 January 2027]")
    assert early.late is None and early.lines[1].startswith("[does NOT apply on 10 January 2027]")
    steps = [{"text": "১৫ জানুয়ারির মধ্যে ৮৫০ টাকা দিন।", "lines": [1]}, {"text": f"এর পরে দিলে {amount} টাকা জরিমানা দিন।", "lines": [2]}]
    assert pay_once(steps, lines) == steps


@pytest.mark.parametrize("fee, later", [
    (FEE, "After the due date Tk 950 is payable including the late fee."), (FEE, "After 15 January 2027 Tk 950 with late fee."),
    (FEE, "A surcharge of 5% shall be added from 16 January 2027, making the amount Tk 950."), (FEE_BN, "নির্ধারিত তারিখের পর বিলম্ব ফিসহ ৯৫০ টাকা দিতে হবে।")])
def test_a_price_that_holds_the_fine(fee, later):
    day = asked_day("১৮ জানুয়ারি দিলে কত?", [fee, later], TODAY)
    assert (day.late, day.applies, day.other) == ((2, "950", False), {"950"}, {"850"})


@pytest.mark.parametrize("lines", [
    ["ফরম ফি ৫০০ টাকা ৫ জানুয়ারি ২০২৭ পর্যন্ত।", "ভর্তি ফি ১২,০০০ টাকা ৬ জানুয়ারি ২০২৭ থেকে।"],  # two different things
    [FEE, "After the due date the bill is Tk 950, a fine of Tk 50 and Tk 850 for the month."],
    [FEE_BN, "১৫ জানুয়ারি ২০২৭ তারিখের পর ১০০ টাকা।"], [FEE, "After 15 January 2027 the fine for late payment: Tk 300"]])  # can't be the whole price
def test_two_amounts_that_are_not_one_price(lines):
    day = asked_day("১৮ জানুয়ারি দিলে কত?", lines, TODAY)
    assert not day.other and "left out" not in " ".join(day.lines)
    steps = [{"text": line, "lines": [i]} for i, line in enumerate(lines, 1)]
    assert pay_once(steps, lines) == steps


def test_only_the_fine_is_not_the_whole_price(web, monkeypatch):  # noqa: F811
    lines = ["Fees of Tk 850 are due by 15 January 2027.", "After the due date a fine of Tk 100 will be charged.", "Pay at the bank."]
    got = ask(web, monkeypatch, lines, "১৮ জানুয়ারি দিলে হবে?", *["THINK: x => YES\nFOUND [3]: হ্যাঁ, ব্যাংকে দিলে হবে।"] * 2)
    assert got["text"].endswith(nfc("তবে ১৮ জানুয়ারি দিলে ১০০ টাকা জরিমানা লাগবে।"))
    lines[1] = "After the due date a late fee of Tk 100 per day applies."
    got = ask(web, monkeypatch, lines, "১৮ জানুয়ারি দিলে হবে?", *["THINK: x => YES\nFOUND [3]: হ্যাঁ, ব্যাংকে দিলে হবে।"] * 2)
    assert got["text"].endswith(nfc("তবে ১৮ জানুয়ারি দিলে প্রতিদিন ১০০ টাকা করে জরিমানা লাগবে।"))
    lines[1] = "After the due date a late fee of Tk 100 per month applies."
    got = ask(web, monkeypatch, lines, "১৮ জানুয়ারি দিলে হবে?", *["THINK: x => YES\nFOUND [3]: হ্যাঁ, ব্যাংকে দিলে হবে।"] * 2)
    assert "তবে" not in got["text"]


NET = ["Bill for December 2026: Tk 1,050", "Last date of payment: 10 January 2027", "After the last date a late fee of Tk 50 per day applies.",
       "If the bill is not paid by 25 January 2027 the line will be disconnected."]


@pytest.mark.parametrize("question, reply, text", [
    # Paying late costs more, but it can be done.
    ("১৫ জানুয়ারি বিল দিলে হবে?", "THINK: x => NO\nFOUND [2, 3]: না, ১০ জানুয়ারির পরে দিলে প্রতিদিন ৫০ টাকা জরিমানা দিতে হবে।", "১০ জানুয়ারির পরে দিলে প্রতিদিন ৫০ টাকা জরিমানা দিতে হবে।"),
    ("১৫ জানুয়ারি বিল দিলে হবে?", "THINK: x => NO\nFOUND [2]: না, শেষ তারিখ ১০ জানুয়ারি। তার পরে দিলে জরিমানা হবে।",
     "শেষ তারিখ ১০ জানুয়ারি। তার পরে দিলে জরিমানা হবে। তবে ১৫ জানুয়ারি দিলে প্রতিদিন ৫০ টাকা করে জরিমানা লাগবে।"),
    ("১৫ জানুয়ারি দিলে জরিমানা লাগবে?", "THINK: x => YES\nFOUND [3]: হ্যাঁ, প্রতিদিন ৫০ টাকা জরিমানা দিতে হবে।", "হ্যাঁ, প্রতিদিন ৫০ টাকা জরিমানা দিতে হবে।"),
    # By then the line is cut.
    ("২৮ জানুয়ারি দিলে কী হবে?", "THINK: x => TELL\nFOUND [2, 3]: ২৮ জানুয়ারি দিলে প্রতিদিন ৫০ টাকা করে লেট ফি দিতে হবে।",
     "২৮ জানুয়ারি দিলে প্রতিদিন ৫০ টাকা করে লেট ফি দিতে হবে। তবে ২৫ জানুয়ারি তারিখের মধ্যে না দিলে লাইন কেটে দেওয়ার কথা কাগজে আছে।"),
    ("২৮ জানুয়ারি দিলে কী হবে?", "THINK: x => TELL\nFOUND [3, 4]: প্রতিদিন ৫০ টাকা জরিমানা দিতে হবে এবং লাইন কেটে দেওয়া হবে।", "প্রতিদিন ৫০ টাকা জরিমানা দিতে হবে এবং লাইন কেটে দেওয়া হবে।"),
    ("২০ জানুয়ারি দিলে কী হবে?", "THINK: x => TELL\nFOUND [3]: প্রতিদিন ৫০ টাকা জরিমানা দিতে হবে।", "প্রতিদিন ৫০ টাকা জরিমানা দিতে হবে।")])
def test_paying_late_and_too_late(web, monkeypatch, question, reply, text):  # noqa: F811
    got = ask(web, monkeypatch, NET, question, reply, reply)
    assert (got["text"], got["check"]) == (nfc(text), False)


def test_the_last_day_without_the_fine():
    rent = ["দোকান ভাড়া ১২,০০০ টাকা ৭ জানুয়ারি ২০২৭ তারিখের মধ্যে দিতে হবে।", "৭ জানুয়ারি ২০২৭ তারিখের পর দিলে অতিরিক্ত ৫০০ টাকা জরিমানা লাগবে।"]
    assert fix_penalty("অতিরিক্ত ৫০০ টাকা জরিমানাসহ দেওয়ার শেষ দিন", rent, [rent[1]], "2027-01-07") == ("অতিরিক্ত ৫০০ টাকা জরিমানা ছাড়া দেওয়ার শেষ দিন", True)
    assert fix_penalty("জরিমানা ছাড়া দেওয়ার শেষ দিন", rent, [rent[1]], "2027-01-07") == ("জরিমানা ছাড়া দেওয়ার শেষ দিন", True)


@pytest.mark.parametrize("label, line, text", [
    ("সংযোগ কাটার শেষ তারিখ", "৩১/০১/২০২৭ তারিখের মধ্যে বিল না দিলে সংযোগ কেটে দেওয়া হবে।", "সংযোগ কাটার আগে টাকা দেওয়ার শেষ তারিখ"),
    ("গ্যাসের লাইন কেটে দেওয়ার শেষ দিন", "৩১/০১/২০২৭ তারিখের মধ্যে টাকা না দিলে সংযোগ কেটে দেওয়া হবে।", "গ্যাসের লাইন কেটে দেওয়ার আগে টাকা দেওয়ার শেষ দিন"),
    ("বিল দেওয়ার শেষ তারিখ", "৩১/০১/২০২৭ তারিখের মধ্যে বিল না দিলে সংযোগ কেটে দেওয়া হবে।", "বিল দেওয়ার শেষ তারিখ")])
def test_the_last_day_is_for_paying_not_for_cutting(label, line, text):
    [d] = with_a_date([{"text": label, "lines": [1], "date_iso": "2027-01-31"}], [line])
    assert d["text"] == nfc(text)


# ---------- six more papers, 26 December ----------

ADMISSION = ["Online application: 3 January 2027, 10:00 am to 20 January 2027, 11:59 pm", "Last date of fee payment: 22 January 2027", "Minimum GPA: 4.00 in both SSC and HSC."]
RENT = ["জানুয়ারি ২০২৭ থেকে প্রতিটি ফ্ল্যাটের ভাড়া ১৪,০০০ টাকার বদলে ১৫,৫০০ টাকা হবে।", "প্রতি মাসের ৭ তারিখের মধ্যে ভাড়া দিতে হবে।", "৭ তারিখের পর দিলে ৩০০ টাকা বিলম্ব ফি যোগ হবে।"]
EYES = ["Your cataract operation is on Monday, 4 January 2027 at 9:30 am.", "Please come one hour early and do not eat anything after midnight.", "Total cost: Tk 28,000.",
        "Advance of Tk 10,000 must be paid by 31 December 2026 at the cash counter.", "The rest is to be paid on the day of the operation."]
SAVINGS = "Deposits can be made at any branch, Sunday to Thursday, 10:00 am to 4:00 pm, or with the bank app at any time."


def test_a_yes_for_a_day_after_the_last_one(web, monkeypatch):  # noqa: F811
    yes = "THINK: 21 January is between 3 January and 20 January. => YES\nFOUND [1]: হ্যাঁ, ৩ জানুয়ারি থেকে ২০ জানুয়ারির মধ্যে অনলাইনে আবেদন করা যাবে।"
    no = "THINK: 21 January is after 20 January. => NO\nFOUND [1]: না, অনলাইনে আবেদন ২০ জানুয়ারি রাত ১১:৫৯ পর্যন্ত করা যাবে।"
    question = "২১ জানুয়ারি আবেদন করা যাবে?"
    assert ask(web, monkeypatch, ADMISSION, question, yes, no)["text"] == nfc("না, অনলাইনে আবেদন ২০ জানুয়ারি রাত ১১:৫৯ পর্যন্ত করা যাবে।")
    got = ask(web, monkeypatch, ADMISSION, question, yes, yes)
    assert (got["text"], got["check"]) == (nfc("কাগজে ৩ জানুয়ারি সকাল ১০টা থেকে ২০ জানুয়ারি রাত ১১টা ৫৯ মিনিট পর্যন্ত সময় দেওয়া আছে। ২১ জানুয়ারি এর মধ্যে পড়ে না।"), False)
    assert ask(web, monkeypatch, ADMISSION, "১০ জানুয়ারি আবেদন করা যাবে?", yes)["text"].startswith(nfc("হ্যাঁ"))
    # The fee has its own last day, so "until the 20th" doesn't count for it.
    late = "THINK: 21 January is before 22 January. => NO\nFOUND [2]: না, ফি দেওয়ার শেষ তারিখ ২২ জানুয়ারি, তাই ২১ জানুয়ারিতে দিলে দেরি হয়ে যাবে।"
    assert ask(web, monkeypatch, ADMISSION, "২১ জানুয়ারি ফি দিলে হবে?", late)["text"] == nfc("কাগজে ২২ জানুয়ারি পর্যন্ত সময় দেওয়া আছে। ২১ জানুয়ারি এর মধ্যে পড়ে।")
    fine = "FOUND [1, 2]: হ্যাঁ, ২১ জানুয়ারি ফি দেওয়া যাবে, কারণ শেষ তারিখ ২২ জানুয়ারি ২০২৭।"
    assert ask(web, monkeypatch, ADMISSION, "২১ জানুয়ারি ফি দিলে হবে?", fine)["text"].startswith((nfc("হ্যাঁ"), nfc("কাগজে ২২ জানুয়ারি পর্যন্ত")))


def test_a_number_of_the_person_in_a_no(web, monkeypatch):  # noqa: F811
    no = "THINK: 3.80 is less than 4.00. => NO\nFOUND [3]: না, আপনার জিপিএ ৩.৮০ হলে আবেদন করতে পারবেন না, কারণ ন্যূনতম জিপিএ ৪.০০ হতে হবে।"
    assert not ask(web, monkeypatch, ADMISSION, "আমার জিপিএ ৩.৮০, আমি আবেদন করতে পারব?", no)["check"]
    # Not in a yes, and not if nothing of the paper is left to go by.
    yes = "THINK: They ask about 3.80. => YES\nFOUND [3]: হ্যাঁ, আপনার জিপিএ ৩.৮০ হলে আবেদন করতে পারবেন।"
    assert ask(web, monkeypatch, ADMISSION, "আমার জিপিএ ৩.৮০, আমি আবেদন করতে পারব?", yes, yes)["check"]
    bare = "THINK: 3.80 is too low. => NO\nFOUND [3]: না, জিপিএ ৩.৮০ হলে হবে না।"
    assert ask(web, monkeypatch, ADMISSION, "আমার জিপিএ ৩.৮০, আমি আবেদন করতে পারব?", bare, bare)["check"]


@pytest.mark.parametrize("question, first, second", [
    ("৯ জানুয়ারি ভাড়া দিলে কত?", "7 জানুয়ারি 2027 তারিখের মধ্যে ভাড়া দিতে হবে।", "7 জানুয়ারি 2027 তারিখের পর দিলে ৩০০ টাকা বিলম্ব ফি যোগ হবে।"),
    ("১০ ফেব্রুয়ারি দিলে হবে?", "7 ফেব্রুয়ারি 2027 তারিখের মধ্যে ভাড়া দিতে হবে।", "7 ফেব্রুয়ারি 2027 তারিখের পর দিলে ৩০০ টাকা বিলম্ব ফি যোগ হবে।"),
    ("৯ তারিখে দিলে হবে?", "7 জানুয়ারি 2027 তারিখের মধ্যে ভাড়া দিতে হবে।", "7 জানুয়ারি 2027 তারিখের পর দিলে ৩০০ টাকা বিলম্ব ফি যোগ হবে।"),
    ("ভাড়া কবে দিতে হয়?", RENT[1], RENT[2]), ("৩ জানুয়ারি আর ৫ ফেব্রুয়ারি দিলে?", RENT[1], RENT[2])])
def test_by_the_seventh_of_every_month(question, first, second):
    assert in_that_month(RENT, question, TODAY) == [RENT[0], nfc(first) if first != RENT[1] else first, nfc(second) if second != RENT[2] else second]


def test_by_the_fifth_of_each_month_in_english():
    lines = ["Rent is due by the 5th of each month.", "A late fee of Tk 500 applies after the 5th.", "Lift service on the 5th of January."]
    assert in_that_month(lines, "১০ জানুয়ারি দিলে কত টাকা?", TODAY) == ["Rent is due by 5 January 2027.", "A late fee of Tk 500 applies after 5 January 2027.", lines[2]]


def test_the_rent_and_the_late_fee(web, monkeypatch):  # noqa: F811
    total = "THINK: 9 January is after 7 January. => TELL\nFOUND [2, 3]: ৭ জানুয়ারির পরে দিলে ৩০০ টাকা বিলম্ব ফি যোগ হবে, তাই {} টাকা দিতে হবে।"
    got = ask(web, monkeypatch, RENT, "৯ জানুয়ারি ভাড়া দিলে কত টাকা দিতে হবে?", total.format("১৫,৮০০"))
    assert not got["check"] and nfc("১৫,৮০০") in got["text"]
    assert [s["text"] for s in got["sources"]] == RENT  # the paper's own words, not "7 January 2027"
    assert ask(web, monkeypatch, RENT, "৯ জানুয়ারি ভাড়া দিলে কত টাকা দিতে হবে?", *[total.format("১৫,৯০০")] * 2)["check"]
    # On the 5th there is no late fee, so that sum isn't right.
    early = "FOUND [1, 3]: মোট ১৫,৮০০ টাকা দিতে হবে।"
    assert ask(web, monkeypatch, RENT, "৫ জানুয়ারি ভাড়া দিলে কত টাকা দিতে হবে?", early, early)["check"]


def test_what_is_left_after_the_advance(web, monkeypatch):  # noqa: F811
    left = "THINK: Total 28,000 less the advance 10,000. => TELL\nFOUND [3, 5]: অপারেশনের দিন আপনাকে বাকি {} টাকা দিতে হবে।"
    got = ask(web, monkeypatch, EYES, "অপারেশনের দিন কত টাকা নিয়ে যেতে হবে?", left.format("১৮,০০০"))
    assert not got["check"] and [s["n"] for s in got["sources"]] == [3, 4, 5]
    assert ask(web, monkeypatch, EYES, "অপারেশনের দিন কত টাকা নিয়ে যেতে হবে?", *[left.format("১৭,০০০")] * 2)["check"]
    wrong = "FOUND [3, 4]: মোট ৩৮,০০০ টাকা দিতে হবে।"  # the advance is a part of the cost, not on top of it
    assert ask(web, monkeypatch, EYES, "মোট কত টাকা লাগবে?", wrong, wrong)["check"]


def test_one_hour_early(web, monkeypatch):  # noqa: F811
    at = "THINK: 9:30 am less one hour. => TELL\nFOUND [1, 2]: অপারেশনের দিন সকাল {} টায় হাসপাতালে পৌঁছাতে হবে।"
    assert not ask(web, monkeypatch, EYES, "অপারেশনের দিন কয়টায় পৌঁছাতে হবে?", at.format("৮:৩০"))["check"]
    assert ask(web, monkeypatch, EYES, "অপারেশনের দিন কয়টায় পৌঁছাতে হবে?", *[at.format("৮:০০")] * 2)["check"]
    assert without_worked_out("সকাল ৯টায়", ["পরীক্ষা সকাল ৯:৩০টায়", "আধা ঘণ্টা আগে আসতে হবে।"]) == nfc("য়")


def test_the_app_when_the_counter_is_closed(web, monkeypatch):  # noqa: F811
    no = "THINK: Friday is not one of those days. => NO\nFOUND [1]: না, শুক্রবারে শাখা খোলা থাকে না।"
    got = ask(web, monkeypatch, [SAVINGS], "শুক্রবারে টাকা জমা দেওয়া যাবে?", no)
    assert got["text"].endswith(nfc("শুক্রবার এর মধ্যে পড়ে না। তবে কাগজে লেখা আছে, অ্যাপে যেকোনো সময় করা যায়।")) and [s["n"] for s in got["sources"]] == [1]
    counter = ["Fees are accepted at the counter, Sunday to Thursday, 10:00 am to 4:00 pm.", "Helpline: 16263, open 24 hours. Download our app."]
    assert nfc("অ্যাপে") not in ask(web, monkeypatch, counter, "শুক্রবারে টাকা জমা দেওয়া যাবে?", no)["text"]


def test_a_consequence_the_paper_does_not_give(web, monkeypatch):  # noqa: F811
    summary = [{"text": "আপনার চোখের অপারেশন হবে।", "lines": [1]}, {"text": "অপারেশন না করলে বাকি টাকা দিতে হবে।", "lines": [4]}, {"text": "দেরি করলে টাকা জমা দেওয়ার নিয়ম আছে।", "lines": [4]}]
    assert [i["text"] for i in card(web, monkeypatch, EYES, summary=summary)["summary"]] == [nfc("আপনার চোখের অপারেশন হবে।")]
    for line, text in (("Applications without payment will be cancelled.", "টাকা না দিলে আবেদন বাতিল হবে।"), ("Discharge certificate will be issued upon clearance of dues.", "টাকা না দিলে ছাড়পত্র দেওয়া হবে না।"),
                       ("ধার্য তারিখে অনুপস্থিত থাকিলে একতরফাভাবে মামলাটি নিষ্পত্তি করা হইবে।", "শুনানিতে না গেলে একতরফাভাবে মামলা নিষ্পত্তি হবে।")):
        items = [{"text": text, "lines": [1]}, {"text": "একটা চিঠি এসেছে।", "lines": [1]}]
        assert without_made_up_ifs(items, [line]) == items, line


def test_the_house_number_is_on_another_line(web, monkeypatch):  # noqa: F811
    lines = ["নোটিশ", "বাড়ি নং ১২ (নমুনা), সকল ভাড়াটিয়ার জন্য", *RENT]
    said = "বাড়ি নং {} থেকে জানানো হয়েছে, জানুয়ারি ২০২৭ থেকে ফ্ল্যাটের ভাড়া ১৫,৫০০ টাকা হবে।"
    [item] = card(web, monkeypatch, lines, summary=[{"text": said.format("১২"), "lines": [3]}])["summary"]
    assert not item["check"] and [s["n"] for s in item["sources"]] == [2, 3]
    [item] = card(web, monkeypatch, lines, summary=[{"text": said.format("১৩"), "lines": [3]}])["summary"]
    assert item["check"]


SERVICE = ["The service charge of Tk 4,500 is payable by the 10th of each month.", "If it is paid after the 10th, Tk 200 will be added as late fee."]
GRANT = ["বৃত্তির পরিমাণ মাসে ২,৫০০ টাকা, মোট ১২ মাস দেওয়া হবে।"]
LOAN = ["সাপ্তাহিক কিস্তি: ১,২৫০ টাকা", "মোট কিস্তি ৪৪টি, বাকি আছে ১২টি কিস্তি।", "কোনো সপ্তাহে কিস্তি না দিলে পরের সপ্তাহে দুইটি কিস্তি একসঙ্গে দিতে হবে।"]
TAX = ["৩১ জানুয়ারি ২০২৭ তারিখের মধ্যে কর পরিশোধ করুন।", "এরপর বকেয়ার উপর ৬% হারে সুদ যোগ হবে।",
       "অফিসে রবিবার থেকে বৃহস্পতিবার সকাল ৯টা থেকে বিকাল ৫টা পর্যন্ত অথবা অনলাইনে যেকোনো সময় কর দেওয়া যাবে।"]


@pytest.mark.parametrize("lines, question, reply, check", [
    (SERVICE, "১২ জানুয়ারি দিলে কত টাকা লাগবে?", "FOUND [1, 2]: ১২ জানুয়ারি দিলে ৪,৭০০ টাকা লাগবে।", False),
    (SERVICE, "১২ জানুয়ারি দিলে কত টাকা লাগবে?", "FOUND [1, 2]: ১২ জানুয়ারি সার্ভিস চার্জ দিতে ৪,৫০০ টাকা এবং ২০০ টাকা লেট ফি লাগবে।", False),
    (SERVICE, "১২ জানুয়ারি দিলে কত টাকা লাগবে?", "FOUND [1, 2]: ১২ জানুয়ারি দিলে ৪,৯০০ টাকা লাগবে।", True),
    (SERVICE, "৮ জানুয়ারি দিলে কত টাকা লাগবে?", "FOUND [1, 2]: ৮ জানুয়ারি দিলে মোট ৪,৭০০ টাকা লাগবে।", True),
    (GRANT, "এক বছরে মোট কত টাকা পাব?", "FOUND [1]: আপনি মোট ৩০,০০০ টাকা পাবেন, কারণ মাসে ২,৫০০ টাকা করে ১২ মাস দেওয়া হবে।", False),
    (GRANT, "এক বছরে মোট কত টাকা পাব?", "FOUND [1]: আপনি মোট ৩২,০০০ টাকা পাবেন, কারণ মাসে ২,৫০০ টাকা করে ১২ মাস দেওয়া হবে।", True),
    (LOAN, "এই সপ্তাহে না দিলে পরের সপ্তাহে কত?", "FOUND [1, 3]: পরের সপ্তাহে ২,৫০০ টাকা দিতে হবে।", False),
    # 44 or 12 instalments? Only if the answer says which.
    (LOAN, "আর কত টাকা বাকি?", "FOUND [1, 2]: আপনার ৫৫,০০০ টাকা বাকি আছে।", True),
    (LOAN, "আর কত টাকা বাকি?", "FOUND [1, 2]: আপনার ১২টি কিস্তিতে ১৫,০০০ টাকা বাকি আছে।", False)])
def test_sums_are_done_again_here(web, monkeypatch, lines, question, reply, check):  # noqa: F811
    assert ask(web, monkeypatch, lines, question, reply, reply)["check"] == check


def test_no_extra_money_yet(web, monkeypatch):  # noqa: F811
    no = "THINK: 8 January is before 10 January. => NO\nFOUND [1, 2]: না, ৮ জানুয়ারি দিলে বাড়তি টাকা লাগবে না, কারণ বাড়তি টাকা লাগবে ১০ জানুয়ারির পরে দিলে।"
    assert ask(web, monkeypatch, SERVICE, "৮ তারিখে দিলে বাড়তি টাকা লাগবে?", no)["text"] == nfc(no.split("]: ")[1])
    odd = "THINK: No interest is added yet. => YES\nFOUND [1, 2]: হ্যাঁ, ২০ জানুয়ারি দিলে এখনো সুদ লাগবে না, কারণ ৩১ জানুয়ারির মধ্যে কর পরিশোধ করতে হবে।"
    got = ask(web, monkeypatch, TAX, "২০ জানুয়ারি দিলে সুদ লাগবে?", odd)
    assert (got["text"], got["check"]) == (nfc("না, ২০ জানুয়ারি দিলে এখনো সুদ লাগবে না, কারণ ৩১ জানুয়ারির মধ্যে কর পরিশোধ করতে হবে।"), False)
    yes = "THINK: 5 February is after 31 January. => YES\nFOUND [1, 2]: হ্যাঁ, ৩১ জানুয়ারির পরে দিলে ৬% হারে সুদ লাগবে।"
    assert ask(web, monkeypatch, TAX, "৫ ফেব্রুয়ারি দিলে সুদ লাগবে?", yes)["text"].startswith(nfc("হ্যাঁ"))


def test_paying_late_with_interest(web, monkeypatch):  # noqa: F811
    no = "THINK: 5 February is after 31 January. => NO\nFOUND [1, 2]: না, ৩১ জানুয়ারির পরে দিলে ৬% হারে সুদ যোগ হবে।"
    got = ask(web, monkeypatch, TAX, "৫ ফেব্রুয়ারি দিলে হবে?", no)
    assert (got["text"], got["check"]) == (nfc("৩১ জানুয়ারির পরে দিলে ৬% হারে সুদ যোগ হবে।"), False)
    # Here the "no" is the answer.
    assert ask(web, monkeypatch, TAX, "২০ জানুয়ারি দিলে সুদ লাগবে?", no)["text"].startswith(nfc("না"))


def test_the_tax_can_be_paid_online_on_a_friday(web, monkeypatch):  # noqa: F811
    no = "THINK: Friday is not one of those days. => NO\nFOUND [3]: না, অফিসে রবিবার থেকে বৃহস্পতিবার কর দেওয়া যাবে।"
    assert ask(web, monkeypatch, TAX, "শুক্রবারে কর দেওয়া যাবে?", no)["text"].endswith(nfc("তবে কাগজে লেখা আছে, অনলাইনে যেকোনো সময় করা যায়।"))


def test_a_card_that_forgot_the_money(web, monkeypatch):  # noqa: F811
    left = [{"text": "আপনার ১২টি কিস্তি বাকি আছে।", "lines": [2]}]
    assert [(i["text"], i["check"]) for i in card(web, monkeypatch, LOAN, summary=left)["amounts"]] == [(nfc("সাপ্তাহিক কিস্তি ১,২৫০ টাকা"), False)]
    assert [i["text"] for i in card(web, monkeypatch, SERVICE, summary=[{"text": "একটা নোটিশ এসেছে।", "lines": [1]}])["amounts"]] == [
        nfc("কাগজে ৪,৫০০ টাকার কথা লেখা আছে"), nfc("কাগজে ২০০ টাকার কথা লেখা আছে")]
    # Said anywhere on the card is enough, and what a scammer asks for isn't repeated.
    assert card(web, monkeypatch, LOAN, summary=[{"text": "সাপ্তাহিক কিস্তি ১,২৫০ টাকা।", "lines": [1]}])["amounts"] == []
    scam = card(web, monkeypatch, ["আপনি লটারিতে ৫০,০০০ টাকা জিতেছেন।", "টাকা পেতে আপনার পিন নম্বর দিন।"], summary=[{"text": "একটা চিঠি এসেছে।", "lines": [1]}])
    assert scam["scam_flags"] and scam["amounts"] == []


def test_midnight_is_twelve(web, monkeypatch):  # noqa: F811
    said = [{"text": "রাত ১২টার পর কিছু খাবেন না।", "lines": [2]}]
    assert not card(web, monkeypatch, EYES, summary=said)["summary"][0]["check"]
    assert card(web, monkeypatch, EYES, summary=[{"text": "রাত ১১টার পর কিছু খাবেন না।", "lines": [2]}])["summary"][0]["check"]


def test_no_name_is_defined_twice():
    """A second pattern with the same name takes the place of the first one, without any error."""
    for file in Path(main.__file__).parent.glob("*.py"):
        names = Counter()
        for node in ast.parse(file.read_text(encoding="utf-8")).body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                names[node.name] += 1
            elif isinstance(node, (ast.Assign, ast.AnnAssign)):
                names.update(t.id for t in getattr(node, "targets", None) or [node.target] if isinstance(t, ast.Name))
        assert not [name for name, times in names.items() if times > 1], file.name
