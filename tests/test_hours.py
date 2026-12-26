"""Hours and days of the week. The papers are made up, but the wrong answers are real ones from Sarvam 105B."""

from datetime import date

import pytest

from app import main
from app.hours import _dated, _period, _window, about_hours, wrong_weekday
from app.paper import _is_stop, asked_day, bangla_digits, nfc
from tests.test_api import web  # noqa: F401
from tests.test_new_papers import ask

TODAY = date(2026, 12, 24)  # a Thursday
WATER = ["তারিখ: ২২ ডিসেম্বর ২০২৬", "২৭ ডিসেম্বর ২০২৬ রবিবার রাত ১০টা হতে ২৮ ডিসেম্বর ২০২৬ সোমবার বিকাল ৪টা পর্যন্ত পানি সরবরাহ বন্ধ থাকিবে।", "২৩ নং ওয়ার্ড এই বিজ্ঞপ্তির আওতামুক্ত।"]
POWER = ["তারিখ: ২৩ ডিসেম্বর ২০২৬", "আগামী ২৮ ডিসেম্বর সোমবার সকাল ৯টা হতে বিকাল ৫টা পর্যন্ত বিদ্যুৎ সরবরাহ বন্ধ থাকবে।"]
COUNTER = ["Date: 20 December 2026", "Renew your licence by 7 January 2027.", "The counter is open from 10 am to 3 pm, Sunday to Thursday."]
HOSPITAL = ["Admitted: 19/12/2026", "The amount is to be settled at the Cash Counter by 24/12/2026, 5:00 PM."]
DOCTOR = ["Dr. Rahima Begum, MBBS", "রোগী দেখার সময়: বিকাল ৫টা থেকে রাত ৯টা (শুক্রবার বন্ধ)"]
CUT, OPEN = "২৮ ডিসেম্বর সকাল ৯টা থেকে বিকাল ৫টা পর্যন্ত", "রবিবার থেকে বৃহস্পতিবার, সকাল ১০টা থেকে বিকাল ৩টা পর্যন্ত"


@pytest.fixture(autouse=True)
def _on_the_24th(monkeypatch):
    monkeypatch.setattr(main, "_today", lambda: TODAY)


def told(question, lines, cited=()):
    return about_hours(question, lines, asked_day(question, lines, TODAY), TODAY, list(cited), {}, set())


@pytest.mark.parametrize("line, shut, text", [
    (WATER[1], True, "২৭ ডিসেম্বর রাত ১০টা থেকে ২৮ ডিসেম্বর বিকাল ৪টা পর্যন্ত"),
    ("Water supply will be stopped from 10 pm on 27 December 2026 to 4 pm on 28 December 2026.", True, "২৭ ডিসেম্বর রাত ১০টা থেকে ২৮ ডিসেম্বর বিকাল ৪টা পর্যন্ত"),
    (POWER[1], True, CUT),
    ("Electricity supply will be suspended from 8:00 am to 2:00 pm on 28 December 2026.", True, "২৮ ডিসেম্বর সকাল ৮টা থেকে দুপুর ২টা পর্যন্ত"),
    ("২৭ থেকে ২৯ ডিসেম্বর প্রতিদিন সকাল ১০টা থেকে দুপুর ২টা পর্যন্ত গ্যাস সরবরাহ বন্ধ থাকবে।", True, "২৭ ডিসেম্বর থেকে ২৯ ডিসেম্বর পর্যন্ত, সকাল ১০টা থেকে দুপুর ২টা পর্যন্ত"),
    ("The office will be closed from 27 December 2026 to 29 December 2026.", True, "২৭ ডিসেম্বর থেকে ২৯ ডিসেম্বর পর্যন্ত"),
    (COUNTER[2], False, OPEN),
    ("কাউন্টার খোলা: রবি থেকে বৃহস্পতিবার, সকাল ১০টা থেকে ৩টা।", False, OPEN),
    ("অফিস সময়: সকাল ৯.০০ - বিকাল ৫.০০ (শুক্র ও শনিবার বন্ধ)", False, "রবিবার থেকে বৃহস্পতিবার, সকাল ৯টা থেকে বিকাল ৫টা পর্যন্ত"),
    ("অফিস সময়: সকাল ৯টা থেকে বিকাল ৫টা", False, "সকাল ৯টা থেকে বিকাল ৫টা পর্যন্ত"),
    ("Pay by 7 January 2027.", False, "৭ জানুয়ারি পর্যন্ত"),
    ("বিল পরিশোধের শেষ তারিখ ৩১/১২/২০২৬", False, "৩১ ডিসেম্বর পর্যন্ত"),
    ("Re-admission shall commence on 27 December 2026 and conclude on 7 January 2027.", False, "২৭ ডিসেম্বর থেকে ৭ জানুয়ারি পর্যন্ত"),
    ("পরীক্ষার ফি ৭ জানুয়ারি ২০২৭ বিকাল ৪টার মধ্যে জমা দিতে হবে।", False, "৭ জানুয়ারি বিকাল ৪টা পর্যন্ত"),
    (DOCTOR[1], False, "শনিবার থেকে বৃহস্পতিবার, বিকাল ৫টা থেকে রাত ৯টা পর্যন্ত"),
    ("Open every day except Friday, 9 am to 8 pm.", False, "শনিবার থেকে বৃহস্পতিবার, সকাল ৯টা থেকে রাত ৮টা পর্যন্ত"),
    ("শুক্রবার ও শনিবার অফিস বন্ধ।", True, "শুক্রবার ও শনিবার"),
    ("Fees are to be deposited between 9:00 AM and 1:00 PM.", False, "সকাল ৯টা থেকে দুপুর ১টা পর্যন্ত"),
    ("কাউন্টার সাড়ে ৯টা থেকে দেড়টা পর্যন্ত খোলা।", False, "সকাল সাড়ে ৯টা থেকে দুপুর দেড়টা পর্যন্ত"),
    ("টাকা জমা নেওয়া হয় সকাল দশটা থেকে দুপুর দুইটা পর্যন্ত।", False, "সকাল ১০টা থেকে দুপুর ২টা পর্যন্ত"),
    ("সময়: সকাল ৮টা থেকে দুপুর ২টা (শুক্রবার বন্ধ)", False, "শনিবার থেকে বৃহস্পতিবার, সকাল ৮টা থেকে দুপুর ২টা পর্যন্ত"),
    ("Saturday to Wednesday: 9:00 am to 2:00 pm", False, "শনিবার থেকে বুধবার, সকাল ৯টা থেকে দুপুর ২টা পর্যন্ত"),
    ("Closed on Friday and government holidays", True, "শুক্রবার"),
    (HOSPITAL[1], False, "২৪ ডিসেম্বর বিকাল ৫টা পর্যন্ত"),
    ("২৪ ডিসেম্বর বিকাল ৫টার মধ্যে টাকা জমা দিতে হবে।", False, "২৪ ডিসেম্বর বিকাল ৫টা পর্যন্ত"),
])
def test_what_a_line_says(line, shut, text):
    w = _window(1, line, [TODAY])
    assert (w.shut, bangla_digits(nfc(w.text()))) == (shut, nfc(text))


@pytest.mark.parametrize("line", [
    "The test will be held from 10:00 am to 1:00 pm on 9 January 2027.",  # half an hour late is too late
    "আপনার অ্যাকাউন্ট ৩১ ডিসেম্বর ২০২৬ বন্ধ হয়ে যাবে।",  # and it stays closed
    "পরীক্ষা চলাকালে সকাল ১০টা থেকে ১টা পর্যন্ত মোবাইল ফোন বন্ধ রাখতে হবে।",
    "অফিস খোলা সকাল ১০টা-১২টা ও বিকাল ৫টা-৮টা",
    "It must be valid until at least 20 November 2027.",
    "Payment will not be accepted until 10 January 2027.",
    "The result will be published by 10 January 2027.",
    "৫% surcharge shall be added from 1 April 2027.",
    "Closed on Fridays from 1 pm to 2:30 pm.",
    "The office will not be closed from 27 December 2026 to 28 December 2026.",
    "রবি নম্বরে ফোন করলে খোলা পাবেন।",  # a phone company, not Sunday
    "জমা দিতে ৩টা ছবি থেকে ২টা ছবি লাগবে।",
    "রাত ১২টা থেকে সকাল ৬টা পর্যন্ত পানি বন্ধ থাকবে।",  # of which night?
])
def test_lines_that_are_left_alone(line):
    assert _window(1, line, [TODAY]) is None


@pytest.mark.parametrize("lines, question, how", [
    (WATER, "২৭ তারিখ রাত ৯টায় পানি থাকবে?", "out"), (WATER, "২৭ তারিখ রাত ১১টায় পানি থাকবে?", "in"), (WATER, "২৭ তারিখ পানি থাকবে?", "part"),
    (WATER, "২৮ তারিখ দুপুরে পানি পাব?", "in"), (WATER, "২৮ তারিখ সন্ধ্যায় পানি পাব?", "out"), (WATER, "28 tarikh sondhay pani pabo?", "out"),
    (WATER, "সোমবার দুপুরে পানি পাব?", "in"), (WATER, "পরশু পানি থাকবে?", "out"), (WATER, "রাত ৯টায় পানি থাকবে?", None),  # of which day?
    (POWER, "২৮ তারিখ সকাল ৮টায় কারেন্ট থাকবে?", "out"), (POWER, "২৯ তারিখ কারেন্ট থাকবে?", "out"), (POWER, "সকাল ৮টায় কারেন্ট থাকবে?", "out"),
    (POWER, "২৮ তারিখ সকালে কারেন্ট থাকবে?", "part"), (POWER, "২৮ তারিখ বিকাল ৫টায় কারেন্ট আসবে?", "part"), (POWER, "২৮ তারিখ বিকাল ৫টার পরে কারেন্ট আসবে?", "out"),
    (POWER, "২৮ তারিখ কারেন্ট কখন আসবে?", None), (POWER, "২৮ তারিখ কারেন্ট বন্ধ কেন?", None), (POWER, "২৮ তারিখ ২টা মোমবাতি লাগবে?", None),
    (COUNTER, "বিকাল ৫টায় গেলে হবে?", "out"), (COUNTER, "৫টায় গেলে হবে?", "out"), (COUNTER, "দুপুর বারোটায় গেলে টাকা নেবে?", "in"),
    (COUNTER, "শুক্রবার গেলে হবে?", "out"), (COUNTER, "রবিবার গেলে হবে?", "in"), (COUNTER, "রবিবার বিকাল ৪টায় গেলে হবে?", "out"),
    (COUNTER, "আগামীকাল গেলে হবে?", "out"), (COUNTER, "৩ জানুয়ারি গেলে হবে?", "in"), (COUNTER, "ফি কি ২,৫০০ টাকা?", None),
    (HOSPITAL, "২৪ তারিখ সন্ধ্যা ৬টায় গেলে হবে?", "out"), (HOSPITAL, "আজ বিকাল ৪টায় গেলে হবে?", "in"), (HOSPITAL, "২৬ তারিখ গেলে হবে?", "late"),
    (DOCTOR, "শুক্রবার গেলে ডাক্তার পাব?", "out"), (DOCTOR, "কাল সন্ধ্যায় গেলে ডাক্তার পাব?", "out"), (DOCTOR, "শনিবার রাত ৮টায় গেলে ডাক্তার পাব?", "in"),
])
def test_the_time_in_a_question(lines, question, how):
    assert [t.how for t in told(question, lines)[:1]] == ([how] if how else [])


@pytest.mark.parametrize("lines, question, model_says, text", [
    (WATER, "২৭ তারিখ রাত ৯টায় পানি থাকবে?", "FOUND [2]: না, ২৭ ডিসেম্বর রাত ১০টা থেকে ২৮ ডিসেম্বর বিকাল ৪টা পর্যন্ত পানি সরবরাহ বন্ধ থাকবে।",
     "কাগজে ২৭ ডিসেম্বর রাত ১০টা থেকে ২৮ ডিসেম্বর বিকাল ৪টা পর্যন্ত বন্ধ থাকার কথা লেখা আছে। ২৭ ডিসেম্বর রাত ৯টা এর মধ্যে পড়ে না।"),
    (POWER, "২৮ তারিখ সন্ধ্যায় কারেন্ট থাকবে?", "FOUND [2]: না, ২৮ ডিসেম্বর সকাল ৯টা হতে বিকাল ৫টা পর্যন্ত কারেন্ট থাকবে না।",
     f"কাগজে {CUT} বন্ধ থাকার কথা লেখা আছে। ২৮ ডিসেম্বর সন্ধ্যা এর মধ্যে পড়ে না।"),
    (COUNTER, "বিকাল ৫টায় গেলে হবে?", "MISSING: এই কথাটা কাগজে লেখা নেই।", f"কাগজে {OPEN} সময় দেওয়া আছে। বিকাল ৫টা এর মধ্যে পড়ে না।"),
    # Right, but the 12 isn't in the paper, so it used to be marked "not sure"
    (COUNTER, "দুপুর ১২টায় গেলে টাকা নেবে?", "FOUND [3]: হ্যাঁ, দুপুর ১২টায় গেলে টাকা নেবে।", None),
    # The cut is only for a part of that day, so neither yes nor no
    (WATER, "২৭ তারিখ পানি থাকবে?", "FOUND [2]: হ্যাঁ, ২৭ ডিসেম্বর রাত ১০টা থেকে ২৮ ডিসেম্বর বিকাল ৪টা পর্যন্ত পানি সরবরাহ বন্ধ থাকবে।",
     "২৭ ডিসেম্বর রাত ১০টা থেকে ২৮ ডিসেম্বর বিকাল ৪টা পর্যন্ত পানি সরবরাহ বন্ধ থাকবে।"),
    (POWER, "২৮ তারিখ দুপুরে কারেন্ট থাকবে?", "FOUND [2]: না, ২৮ ডিসেম্বর সকাল ৯টা হতে বিকাল ৫টা পর্যন্ত কারেন্ট থাকবে না।", None),
    (POWER, "২৮ তারিখ দুপুরে কারেন্ট বন্ধ থাকবে?", "FOUND [2]: হ্যাঁ, ২৮ ডিসেম্বর সকাল ৯টা হতে বিকাল ৫টা পর্যন্ত বন্ধ থাকবে।", None),
    (WATER, "২৮ তারিখ দুপুরে ২৩ নম্বর ওয়ার্ডে পানি পাব?", "FOUND [2, 3]: হ্যাঁ, ২৩ নং ওয়ার্ডে পানি থাকবে।", None),
])
def test_the_answer(web, monkeypatch, lines, question, model_says, text):  # noqa: F811
    r = ask(web, monkeypatch, lines, question, *[model_says] * 2)
    assert r["text"] == nfc(text or model_says.split(": ")[1]) and r["found"] and not r["check"]


def test_the_counter_is_closed_on_that_day(web, monkeypatch):  # noqa: F811
    yes = "হ্যাঁ, ৭ জানুয়ারির মধ্যে গেলে হবে।"
    r = ask(web, monkeypatch, COUNTER, "২ জানুয়ারি গেলে হবে?", f"FOUND [2]: {yes}")
    assert r["text"] == nfc(f"কাগজে ৭ জানুয়ারি পর্যন্ত, {OPEN} সময় দেওয়া আছে। ২ জানুয়ারি শনিবার এর মধ্যে পড়ে না।")  # and no "yes"
    assert [s["n"] for s in r["sources"]] == [2, 3] and not r["check"]
    assert ask(web, monkeypatch, COUNTER, "৩ জানুয়ারি গেলে হবে?", f"FOUND [2]: {yes}")["text"] == nfc(yes)
    assert ask(web, monkeypatch, COUNTER, "২ জানুয়ারি গেলে হবে?", f"FOUND [2]: {yes}", unsure={"3": ["3"]})["check"]


CAMP = ["টিকাদান ক্যাম্পেইন", "তারিখ: ১০ জানুয়ারি থেকে ২২ জানুয়ারি ২০২৭", "সময়: সকাল ৮টা থেকে দুপুর ২টা (শুক্রবার বন্ধ)"]
ONE_DAY = ["রক্তদান কর্মসূচি", "তারিখ: ১৫ জানুয়ারি ২০২৭", "অফিস সময়: সকাল ৮টা থেকে দুপুর ২টা", "জরুরি বিভাগ ২৪ ঘণ্টা খোলা।", "মূল এনআইডি সঙ্গে আনবেন।"]
NOT_FRIDAY = "শনিবার থেকে বৃহস্পতিবার, সকাল ৮টা থেকে দুপুর ২টা পর্যন্ত সময় দেওয়া আছে।"
STOCK = ["২৮ ডিসেম্বর ২০২৬ সকাল ১০টা থেকে দুপুর ১২টা পর্যন্ত অফিস বন্ধ থাকবে।", "The counter is open from 10 am to 3 pm, Sunday to Thursday."]


@pytest.mark.parametrize("line", ["তারিখ: ১০ জানুয়ারি থেকে ২২ জানুয়ারি ২০২৭", "Date: 10 to 22 January 2027", "Camp from 10 January to 22 January 2027", "তারিখ: ১০-২২ জানুয়ারি"])
def test_a_period_whose_first_day_has_no_year(line):
    assert _period(_dated(line, [TODAY])) == (date(2027, 1, 10), date(2027, 1, 22))


@pytest.mark.parametrize("lines, question, model_says, text, sources", [  # 15 January 2027 is a Friday
    (CAMP, "১৫ জানুয়ারি গেলে টিকা দেবে?", "FOUND [2]: হ্যাঁ, ১০ জানুয়ারি থেকে ২২ জানুয়ারি ২০২৭ এর মধ্যে গেলে টিকা দেবে।",
     f"কাগজে ১০ জানুয়ারি থেকে ২২ জানুয়ারি পর্যন্ত, {NOT_FRIDAY} ১৫ জানুয়ারি শুক্রবার এর মধ্যে পড়ে না।", [2, 3]),
    (CAMP, "১৫ জানুয়ারি টিকা দেবে?", "FOUND [2]: হ্যাঁ, ১৫ জানুয়ারি টিকা দেওয়া হবে।",
     f"কাগজে ১০ জানুয়ারি থেকে ২২ জানুয়ারি পর্যন্ত, {NOT_FRIDAY} ১৫ জানুয়ারি শুক্রবার এর মধ্যে পড়ে না।", [2, 3]),
    (CAMP, "শুক্রবার টিকা দেয়?", "FOUND [2]: হ্যাঁ, ১০ জানুয়ারি থেকে ২২ জানুয়ারি ২০২৭ পর্যন্ত টিকা দেওয়া হবে।", f"কাগজে {NOT_FRIDAY} শুক্রবার এর মধ্যে পড়ে না।", [3]),
    (CAMP, "১৪ জানুয়ারি টিকা দেবে?", "FOUND [2]: হ্যাঁ, ১০ জানুয়ারি থেকে ২২ জানুয়ারি ২০২৭ পর্যন্ত টিকা দেওয়া হবে।", "হ্যাঁ, ১০ জানুয়ারি থেকে ২২ জানুয়ারি ২০২৭ পর্যন্ত টিকা দেওয়া হবে।", [2]),
    (ONE_DAY, "১৫ জানুয়ারি বিকাল ৪টায় গেলে হবে?", "FOUND [2]: হ্যাঁ, ১৫ জানুয়ারি গেলে হবে।",
     "কাগজে সকাল ৮টা থেকে দুপুর ২টা পর্যন্ত সময় দেওয়া আছে। ১৫ জানুয়ারি বিকাল ৪টা এর মধ্যে পড়ে না।", [3]),
    (ONE_DAY, "বিকাল ৪টায় গেলে হবে?", "FOUND [5]: হ্যাঁ, মূল এনআইডি সঙ্গে নিয়ে গেলে হবে।", "কাগজে সকাল ৮টা থেকে দুপুর ২টা পর্যন্ত সময় দেওয়া আছে। বিকাল ৪টা এর মধ্যে পড়ে না।", [3]),
    # another line may be an exception, and what isn't a yes can stay
    (ONE_DAY, "বিকাল ৪টায় গেলে হবে?", "FOUND [4]: হ্যাঁ, জরুরি বিভাগ ২৪ ঘণ্টা খোলা।",
     "হ্যাঁ, জরুরি বিভাগ ২৪ ঘণ্টা খোলা। তবে কাগজে সকাল ৮টা থেকে দুপুর ২টা পর্যন্ত সময় দেওয়া আছে। বিকাল ৪টা এর মধ্যে পড়ে না।", [4, 3]),
    (ONE_DAY, "বিকাল ৪টায় গেলে হবে?", "FOUND [5]: মূল এনআইডি সঙ্গে আনতে হবে।",
     "মূল এনআইডি সঙ্গে আনতে হবে। তবে কাগজে সকাল ৮টা থেকে দুপুর ২টা পর্যন্ত সময় দেওয়া আছে। বিকাল ৪টা এর মধ্যে পড়ে না।", [5, 3]),
    (ONE_DAY, "১৪ জানুয়ারি বিকাল ৪টায় গেলে হবে?", "FOUND [2]: না, ১৫ জানুয়ারি যেতে হবে।", "না, ১৫ জানুয়ারি যেতে হবে।", [2]),
    # closed for the stocktaking at that hour: one no is enough
    (STOCK, "২৮ তারিখ সকাল ১১টায় গেলে হবে?", "FOUND [1]: না, অফিস বন্ধ থাকবে।", "না, অফিস বন্ধ থাকবে।", [1]),
    # not closed for it at 5 pm, but not open either
    (STOCK, "২৮ তারিখ বিকাল ৫টায় গেলে হবে?", "FOUND [1]: হ্যাঁ, দুপুর ১২টার পর অফিস খোলা।",
     f"কাগজে ২৮ ডিসেম্বর সকাল ১০টা থেকে দুপুর ১২টা পর্যন্ত বন্ধ থাকার কথা লেখা আছে। ২৮ ডিসেম্বর বিকাল ৫টা এর মধ্যে পড়ে না। তবে কাগজে {OPEN} সময় দেওয়া আছে। ২৮ ডিসেম্বর সোমবার বিকাল ৫টা এর মধ্যে পড়ে না।", [1, 2]),
])
def test_no_yes_before_a_closed_counter(web, monkeypatch, lines, question, model_says, text, sources):  # noqa: F811
    r = ask(web, monkeypatch, lines, question, model_says)
    assert (r["text"], [s["n"] for s in r["sources"]], r["check"]) == (nfc(text), sources, False)


def test_a_wrong_yes_goes():
    [shut] = told("২৮ তারিখ দুপুরে কারেন্ট থাকবে?", POWER, [2])
    wrong = "হ্যাঁ, কারেন্ট থাকবে।"
    assert shut.fits("২৮ তারিখ দুপুরে কারেন্ট থাকবে?", wrong, [2]) is None
    assert shut.fits("২৮ তারিখ দুপুরে কারেন্ট থাকবে?", wrong, [1, 2]) == wrong  # the other line may be an exception
    assert shut.fits("২৮ তারিখ দুপুরে কারেন্ট থাকবে না?", "হ্যাঁ, থাকবে না।", [2]) == "হ্যাঁ, থাকবে না।"  # yes and no are both right here


def test_digits_the_readings_disagree_on(web, monkeypatch):  # noqa: F811
    r = ask(web, monkeypatch, COUNTER, "বিকাল ৫টায় গেলে হবে?", "MISSING: লেখা নেই।", unsure={"3": ["3"]})
    assert r["check"]


def test_dates_without_a_year():
    notes = asked_day("২৯ ডিসেম্বর কারেন্ট থাকবে?", POWER, TODAY).notes
    assert notes == ["29 December 2026 is the fifth Tuesday of that month", "29 December 2026 is AFTER 28 December 2026 (line 2)"]


BILL = ["বিল ইস্যুর তারিখ ১০/১২/২০২৬", "বিল পরিশোধের শেষ তারিখ ৩১/১২/২০২৬", "শেষ তারিখের পর মোট ৩,১৬৮ টাকা", "১০/০১/২০২৭ তারিখের মধ্যে বকেয়া পরিশোধ না করিলে সংযোগ বিচ্ছিন্ন করা হইবে।"]
STIPEND = ["তারিখ: ২১/১২/২০২৬", "০৭/০১/২০২৭ তারিখের মধ্যে এনআইডির ফটোকপি শ্রেণি শিক্ষকের কাছে জমা দিন।"]
REBATE = ["A rebate of 10% is allowed if the full amount is paid on or before 31 December 2026, in which case Tk 7,560 is payable."]


@pytest.mark.parametrize("lines, question, model_says, text", [
    # "By the 7th" is not "not before the 7th"
    (STIPEND, "৩ জানুয়ারি কাগজ জমা দিলে হবে?", "FOUND [2]: না, ৭ জানুয়ারির আগে কাগজ জমা দিলে হবে না।", "কাগজে ৭ জানুয়ারি পর্যন্ত সময় দেওয়া আছে। ৩ জানুয়ারি এর মধ্যে পড়ে।"),
    (STIPEND, "৩ তারিখ কাগজ জমা দিলে হবে?", "FOUND [2]: ৭ জানুয়ারির আগে জমা নেবে না।", "কাগজে ৭ জানুয়ারি পর্যন্ত সময় দেওয়া আছে। ৩ জানুয়ারি এর মধ্যে পড়ে।"),
    # "The 28th" is the next one, also if the paper is about two months
    (BILL, "২৮ তারিখ বিল দিলে হবে?", "FOUND [1, 2]: না, শেষ তারিখ ৩১/১২/২০২৬। ২৮ তারিখ দিলে দেরি হয়ে যাবে।", "কাগজে ৩১ ডিসেম্বর পর্যন্ত সময় দেওয়া আছে। ২৮ ডিসেম্বর এর মধ্যে পড়ে।"),
    # A right yes stays, and so does a no for another reason
    (STIPEND, "৩ জানুয়ারি জমা দিলে হবে?", "FOUND [2]: হ্যাঁ, ৩ জানুয়ারি জমা দিলে হবে। শেষ তারিখ ৭ জানুয়ারি।", None),
    (REBATE, "২৮ ডিসেম্বর টাকা দিলে ছাড় পাব?", "FOUND [1]: হ্যাঁ, ২৮ ডিসেম্বর দিলে ১০% ছাড় পাবেন, তখন ৭,৫৬০ টাকা দিতে হবে।", None),
    (STIPEND, "৩ জানুয়ারি ফটোকপি ছাড়া গেলে হবে?", "FOUND [2]: না, এনআইডির ফটোকপি লাগবে।", None),
    # After the first last day there is a penalty, so "until 10 January" would leave out too much. But it can still be paid.
    (BILL, "৫ জানুয়ারি বিল দিলে হবে?", "FOUND [2, 3]: না, শেষ তারিখ ৩১ ডিসেম্বর। তার পর মোট ৩,১৬৮ টাকা।", "শেষ তারিখ ৩১ ডিসেম্বর। তার পর মোট ৩,১৬৮ টাকা।"),
])
def test_a_day_before_the_last_day(web, monkeypatch, lines, question, model_says, text):  # noqa: F811
    r = ask(web, monkeypatch, lines, question, *[model_says] * 2)
    assert r["text"] == nfc(text or model_says.split(": ")[1]) and not r["check"]


@pytest.mark.parametrize("question, day", [
    ("২৮ তারিখ দিলে হবে?", (12, 28)), ("৫ তারিখ দিলে হবে?", (1, 5)), ("১০ তারিখ দিলে হবে?", (1, 10)), ("২৪ তারিখ দিলে হবে?", (12, 24))])
def test_which_month(question, day):
    assert asked_day(question, BILL, TODAY).days == {day}
    exam = ["Date: 23 December 2026", "Exams from 10 February 2027."]
    assert asked_day("৫ তারিখ পরীক্ষা আছে?", exam, TODAY).days == {(2, 5)} and asked_day("৫ তারিখ গেলে হবে?", exam, TODAY).days == {(1, 5)}


def test_early_is_not_late(web, monkeypatch):  # noqa: F811
    lines = ["শুনানি আগামী ১২/০১/২০২৭ তারিখ সকাল ১০:৩০ ঘটিকায় অনুষ্ঠিত হইবে।"]
    no = "না, শুনানির তারিখ ১২/০১/২০২৭ সকাল ১০:৩০টায়।"
    assert ask(web, monkeypatch, lines, "১০ জানুয়ারি গেলে হবে?", f"FOUND [1]: {no} ১০ জানুয়ারি গেলে দেরি হয়ে যাবে।")["text"] == nfc(no)
    late = "১৫ জানুয়ারি গেলে দেরি হয়ে যাবে।"
    assert late.split()[0] in bangla_digits(asked_day("১৫ জানুয়ারি গেলে হবে?", lines, TODAY).plainly(f"{no} {late}"))


BOOTH = ["Saturday to Wednesday: 9:00 am to 2:00 pm", "Thursday: 9:00 am to 12:00 noon", "Closed on Friday and government holidays"]
COLLEGE = ["অনলাইনে আবেদন: ২৬ ডিসেম্বর ২০২৬ হতে ১০ জানুয়ারি ২০২৭ পর্যন্ত", "ভর্তি: ১৮ জানুয়ারি ২০২৭ হতে ২১ জানুয়ারি ২০২৭ পর্যন্ত"]
MISSING = "MISSING: এই কথাটা কাগজে লেখা নেই।"


@pytest.mark.parametrize("lines, question, model_says, text", [
    # Before the first day the hours don't count
    (CAMP, "৫ জানুয়ারি সকাল ৯টায় গেলে হবে?", "FOUND [2, 3]: না, ১০ জানুয়ারি থেকে শুরু হবে।", None),
    (BOOTH, "রবিবার দুপুর ১টায় গেলে হবে?", MISSING, "কাগজে শনিবার থেকে বুধবার, সকাল ৯টা থেকে দুপুর ২টা পর্যন্ত সময় দেওয়া আছে। রবিবার দুপুর ১টা এর মধ্যে পড়ে।"),
    (BOOTH, "রবিবার বিকাল ৪টায় গেলে হবে?", MISSING, "কাগজে শনিবার থেকে বুধবার, সকাল ৯টা থেকে দুপুর ২টা পর্যন্ত সময় দেওয়া আছে। রবিবার বিকাল ৪টা এর মধ্যে পড়ে না।"),
    (BOOTH, "বৃহস্পতিবার দুপুর ১টায় গেলে হবে?", MISSING, "কাগজে বৃহস্পতিবার, সকাল ৯টা থেকে দুপুর ১২টা পর্যন্ত সময় দেওয়া আছে। বৃহস্পতিবার দুপুর ১টা এর মধ্যে পড়ে না।"),
    (BOOTH, "শুক্রবার গেলে হবে?", MISSING, "কাগজে শুক্রবার বন্ধ থাকার কথা লেখা আছে। শুক্রবার এর মধ্যে পড়ে।"),
    (COLLEGE, "১২ জানুয়ারি আবেদন করা যাবে?", MISSING, "কাগজে ২৬ ডিসেম্বর থেকে ১০ জানুয়ারি পর্যন্ত সময় দেওয়া আছে। ১২ জানুয়ারি এর মধ্যে পড়ে না।"),
    (POWER, "সোমবার দুপুরে কারেন্ট থাকবে?", "FOUND [2]: না, সোমবার বিকাল থেকে কারেন্ট বন্ধ থাকবে।", f"কাগজে {CUT} বন্ধ থাকার কথা লেখা আছে। সোমবার দুপুর এর মধ্যে পড়ে।"),
])
def test_timetables_and_days_off(web, monkeypatch, lines, question, model_says, text):  # noqa: F811
    r = ask(web, monkeypatch, lines, question, *[model_says] * 2)
    assert r["text"] == nfc(text or model_says.split(": ")[1]) and r["found"] and not r["check"]


LAND = ["তারিখ: ১৭/১২/২০২৬", "শুনানির নোটিশ", "নামজারি আবেদনের শুনানি আগামী ১২/০১/২০২৭ তারিখ সকাল ১০:৩০ ঘটিকায় নিম্নস্বাক্ষরকারীর কার্যালয়ে অনুষ্ঠিত হইবে।",
        "ধার্য তারিখে অনুপস্থিত থাকিলে একতরফাভাবে মামলা নিষ্পত্তি করা হইবে।"]
SLIP = ["APPOINTMENT SLIP", "Your biometric enrolment is on 6 January 2027 (Wednesday) at 11:00 AM, Room 204.", "Please arrive 15 minutes early.", "Office hours: 9:00 AM to 4:00 PM."]
AT_11, AT_1030 = "কাগজে ৬ জানুয়ারি সকাল ১১টায় সময় দেওয়া আছে", "কাগজে ১২ জানুয়ারি সকাল সাড়ে ১০টায় সময় দেওয়া আছে"


@pytest.mark.parametrize("lines, question, model_says, text", [
    # another day than the hearing or the appointment
    (LAND, "১০ জানুয়ারি গেলে হবে?", "FOUND [3, 4]: হ্যাঁ, ১০ জানুয়ারি গেলে হবে। কিন্তু ১২ জানুয়ারির শুনানির তারিখে উপস্থিত না থাকলে একতরফাভাবে মামলা নিষ্পত্তি করা হইবে।", f"{AT_1030}, ১০ জানুয়ারি না।"),
    (LAND, "১৩ জানুয়ারি গেলে হবে?", "FOUND [3]: না, ১২/০১/২০২৭ তারিখে শুনানি হবে। ১৩ জানুয়ারি গেলে শুনানি মিস হয়ে যাবে।", None),
    (SLIP, "৭ জানুয়ারি গেলে হবে?", "FOUND [2]: না, ৬ জানুয়ারির আগে গেলে হবে না।", f"{AT_11}, ৭ জানুয়ারি না।"),
    (SLIP, "৫ জানুয়ারি গেলে হবে?", "FOUND [2, 3]: না, ৫ জানুয়ারি গেলে হবে না। আপনাকে ১৫ মিনিট আগে আসতে বলা হয়েছে।", f"{AT_11}, ৫ জানুয়ারি না।"),
    (SLIP, "বৃহস্পতিবার গেলে হবে?", "FOUND [4]: হ্যাঁ, সকাল ৯টা থেকে বিকাল ৪টার মধ্যে গেলে হবে।", f"{AT_11}, বৃহস্পতিবার না।"),
    # another hour: the office is open until 4, but the appointment is at 11
    (SLIP, "৬ তারিখ দুপুর ২টায় গেলে হবে?", MISSING, f"{AT_11}। দুপুর ২টায় গেলে দেরি হয়ে যাবে।"),
    (SLIP, "৬ তারিখ বিকালে গেলে হবে?", "FOUND [2, 4]: হ্যাঁ, বিকাল ৪টা পর্যন্ত অফিস খোলা।", f"{AT_11}। বিকালে গেলে দেরি হয়ে যাবে।"),
    (SLIP, "৬ তারিখ সকাল ১০টায় গেলে হবে?", MISSING, f"{AT_11}। সকাল ১০টা তার আগে।"),
    (SLIP, "৬ তারিখ সকাল ১১টায় গেলে হবে?", "FOUND [2, 3]: হ্যাঁ, ৬ জানুয়ারি সকাল ১১টায় গেলে হবে। তবে ১৫ মিনিট আগে আসতে হবে।", None),
    (LAND, "১২ জানুয়ারি দুপুর ২টায় গেলে হবে?", MISSING, f"{AT_1030}। দুপুর ২টায় গেলে দেরি হয়ে যাবে।"),
    (LAND, "১২ জানুয়ারি দুপুর ২টায় গেলে হবে?", "FOUND [3]: না, শুনানির সময় ১২/০১/২০২৭ সকাল ১০:৩০টায়। দুপুর ২টায় গেলে দেরি হয়ে যাবে।", None),
    # before the first day, and what the question is about
    (COLLEGE, "২৫ তারিখ আবেদন করা যাবে?", MISSING, "কাগজে ২৬ ডিসেম্বর থেকে ১০ জানুয়ারি পর্যন্ত সময় দেওয়া আছে। ২৫ ডিসেম্বর এর মধ্যে পড়ে না।"),
    (COLLEGE, "৫ জানুয়ারি ভর্তি হওয়া যাবে?", MISSING, "কাগজে ১৮ জানুয়ারি থেকে ২১ জানুয়ারি পর্যন্ত সময় দেওয়া আছে। ৫ জানুয়ারি এর মধ্যে পড়ে না।"),
    (COLLEGE, "২২ জানুয়ারি আবেদন করা যাবে?", MISSING, "কাগজে ২৬ ডিসেম্বর থেকে ১০ জানুয়ারি পর্যন্ত সময় দেওয়া আছে। ২২ জানুয়ারি এর মধ্যে পড়ে না।"),
])
def test_appointments(web, monkeypatch, lines, question, model_says, text):  # noqa: F811
    r = ask(web, monkeypatch, lines, question, *[model_says] * 2)
    assert r["text"] == nfc(text or model_says.split(": ")[1]) and r["found"] and not r["check"]


@pytest.mark.parametrize("lines, question", [
    (["পরীক্ষা শুরু ২০ জানুয়ারি ২০২৭ সকাল ১০টায়।"], "২২ জানুয়ারি গেলে হবে?"),  # it goes on after the first day
    (["রক্ত পরীক্ষার রিপোর্ট ২৬ ডিসেম্বর ২০২৬ বিকাল ৫টায় দেওয়া হবে।"], "২৭ তারিখ গেলে হবে?"),  # the next day is fine
    (["পরীক্ষার ফি জমার শেষ তারিখ: ৫ জানুয়ারি ২০২৭"], "৪ জানুয়ারি ফরম আনতে গেলে হবে?"),
    (["১০ জানুয়ারি ২০২৭ বাংলা পরীক্ষা", "১২ জানুয়ারি ২০২৭ ইংরেজি পরীক্ষা"], "১১ জানুয়ারি গেলে হবে?"),
    ([*LAND, "ঐ দিন না পারলে ১৯/০১/২০২৭ তারিখে আসিবেন।"], "১৯ জানুয়ারি গেলে হবে?"),  # another line has that day
    ([*LAND, "আপত্তি ২৭/১২/২০২৬ হতে ০৫/০১/২০২৭ পর্যন্ত নেওয়া হবে।"], "৩ জানুয়ারি গেলে হবে?"),
    (["আগামী ১২/০১/২০২৭ তারিখের শুনানি স্থগিত করা হলো।"], "১৩ জানুয়ারি গেলে হবে?"),
    (LAND, "১২ জানুয়ারি সকালে গেলে হবে?"),  # the hearing is in the morning as well
])
def test_not_an_appointment(lines, question):
    assert not [t for t in told(question, lines) if t.how in ("another day", "too late")]


def test_going_early_is_not_late_in_formal_bangla():
    day = asked_day("১০ জানুয়ারি গেলে হবে?", LAND, TODAY)
    assert day.plainly("না, ১২ জানুয়ারির আগে শুনানি হইবে না। ১০ জানুয়ারি গেলে দেরি হইবে।") == nfc("না, ১২ জানুয়ারির আগে শুনানি হইবে না।")


RESCHEDULE = ["You may apply in writing for rescheduling on or before 10 January 2027."]
PREMIUM = ["If the premium is not received by 4 February 2027 the policy will lapse."]


@pytest.mark.parametrize("lines, question, model_says, text", [
    # BY the 10th, so the 10th counts as well
    (RESCHEDULE, "১৫ জানুয়ারি আবেদন করা যাবে?", "না, আবেদন ১০ জানুয়ারির আগে করতে হবে।", "না, আবেদন ১০ জানুয়ারির মধ্যে করতে হবে।"),
    (RESCHEDULE, "১৫ জানুয়ারি আবেদন করা যাবে?", "না, ১০ জানুয়ারির আগে বা ওই তারিখে আবেদন করতে হবে।", None),
    (PREMIUM, "২০ জানুয়ারি টাকা দিলে হবে?", "হ্যাঁ, ২০ জানুয়ারি দিলে হবে কারণ ৪ ফেব্রুয়ারির আগে দিলে পলিসি বাতিল হবে না।", "হ্যাঁ, ২০ জানুয়ারি দিলে হবে কারণ ৪ ফেব্রুয়ারির মধ্যে দিলে পলিসি বাতিল হবে না।"),
    (PREMIUM, "টাকা না দিলে কী হবে?", "৪ ফেব্রুয়ারির আগে টাকা না দিলে পলিসি বাতিল হয়ে যাবে।", "৪ ফেব্রুয়ারির মধ্যে টাকা না দিলে পলিসি বাতিল হয়ে যাবে।"),
    (PREMIUM, "১০ ফেব্রুয়ারি দিলে কী হবে?", "না, ৪ ফেব্রুয়ারির মধ্যে টাকা না পেলে পলিসি বাতিল হয়ে যাবে।", "৪ ফেব্রুয়ারির মধ্যে টাকা না পেলে পলিসি বাতিল হয়ে যাবে।"),  # not a yes-or-no question
    # turned round
    (RESCHEDULE, "১৫ জানুয়ারি আবেদন করা যাবে?", "না, ১০ জানুয়ারির আগে আবেদন করা যাবে না।", "কাগজে ১০ জানুয়ারি পর্যন্ত সময় দেওয়া আছে। ১৫ জানুয়ারি এর মধ্যে পড়ে না।"),
    (RESCHEDULE, "কবে আবেদন করা যাবে?", "১০ জানুয়ারির আগে আবেদন করা যাবে না।", "কাগজে ১০ জানুয়ারি পর্যন্ত সময় দেওয়া আছে।"),
    (COUNTER, "৩ জানুয়ারি গেলে হবে?", "না, ৭ জানুয়ারির আগে লাইসেন্স রিনিউ করবে না।", "কাগজে ৭ জানুয়ারি পর্যন্ত সময় দেওয়া আছে। ৩ জানুয়ারি এর মধ্যে পড়ে।"),
    (COUNTER, "২ জানুয়ারি গেলে হবে?", "না, ৭ জানুয়ারির আগে রিনিউ করা যাবে না।", f"কাগজে ৭ জানুয়ারি পর্যন্ত, {OPEN} সময় দেওয়া আছে। ২ জানুয়ারি শনিবার এর মধ্যে পড়ে না।"),
    # here it IS "not before the 10th"
    (["Residents are instructed NOT to make any payment before 10 January 2027."], "৫ জানুয়ারি টাকা দেওয়া যাবে?", "না, ১০ জানুয়ারির আগে টাকা দেওয়া যাবে না।", None),
    (COLLEGE, "১৫ জানুয়ারি ভর্তি হওয়া যাবে?", "না, ১৮ জানুয়ারির আগে ভর্তি হওয়া যাবে না।", None),
])
def test_by_the_10th_is_not_before_the_10th(web, monkeypatch, lines, question, model_says, text):  # noqa: F811
    r = ask(web, monkeypatch, lines, question, *[f"FOUND [{len(lines) if lines is COLLEGE else 2 if lines is COUNTER else 1}]: {model_says}"] * 2)
    assert r["text"] == nfc(text or model_says) and r["found"] and not r["check"]


POWER_OFF = ["Date: 24 December 2026", "Power will be off in Sector 7 from 7:00 AM to 1:00 PM on Saturday, 2 January 2027 for transformer work.", "Sector 9 will not be affected."]
DENTIST = ["Next visit: 4 January 2027, 6:30 PM", "Chamber hours: 5:00 PM to 9:00 PM, Saturday to Thursday. Friday closed."]
SALE = ["বিক্রির দিন: ২৮, ২৯ ও ৩০ ডিসেম্বর ২০২৬", "সময়: সকাল ৯টা থেকে দুপুর ১২টা"]
OFF, AT_630 = "কাগজে ২ জানুয়ারি সকাল ৭টা থেকে দুপুর ১টা পর্যন্ত বন্ধ থাকার কথা লেখা আছে।", "কাগজে ৪ জানুয়ারি সন্ধ্যা সাড়ে ৬টায় সময় দেওয়া আছে"


@pytest.mark.parametrize("lines, question, model_says, text", [
    # "off from 7 to 1" was once read as opening hours: "10 o'clock is within them"
    (POWER_OFF, "২ তারিখ সকাল ১০টায় কারেন্ট থাকবে?", MISSING, f"{OFF} ২ জানুয়ারি সকাল ১০টা এর মধ্যে পড়ে।"),
    (POWER_OFF, "২ তারিখ বিকালে কারেন্ট থাকবে?", MISSING, f"{OFF} ২ জানুয়ারি বিকাল এর মধ্যে পড়ে না।"),
    (POWER_OFF, "রবিবার কারেন্ট থাকবে?", MISSING, f"{OFF} রবিবার এর মধ্যে পড়ে না।"),
    # the chamber is open until 9, but the visit is at 6:30
    (DENTIST, "৪ জানুয়ারি সন্ধ্যা ৭টায় গেলে হবে?", "FOUND [1, 2]: হ্যাঁ, ৪ জানুয়ারি সন্ধ্যা ৭টায় গেলে হবে। কারণ চেম্বার সন্ধ্যা ৯টা পর্যন্ত খোলা থাকে।", f"{AT_630}। সন্ধ্যা ৭টায় গেলে দেরি হয়ে যাবে।"),
    (DENTIST, "৫ জানুয়ারি গেলে হবে?", "FOUND [1, 2]: না, ৫ জানুয়ারি শুক্রবার। শুক্রবার ডেন্টাল চেম্বার বন্ধ থাকে।", f"{AT_630}, ৫ জানুয়ারি না।"),
    (DENTIST, "কবে যেতে হবে?", "FOUND [1, 2]: আপনাকে ৪ জানুয়ারি ২০২৭, সন্ধ্যা ৬:৩০-এ যেতে হবে। শনিবার থেকে বৃহস্পতিবার সকাল ৫:০০ থেকে রাত ৯:০০ পর্যন্ত খোলা থাকে।",
     "আপনাকে ৪ জানুয়ারি ২০২৭, সন্ধ্যা ৬:৩০-এ যেতে হবে। শনিবার থেকে বৃহস্পতিবার বিকাল ৫টা থেকে রাত ৯:০০ পর্যন্ত খোলা থাকে।"),
    (DENTIST[1:], "৫ জানুয়ারি গেলে হবে?", "FOUND [1]: না, ৫ জানুয়ারি শুক্রবার। শুক্রবার চেম্বার বন্ধ থাকে।",
     "কাগজে শনিবার থেকে বৃহস্পতিবার, বিকাল ৫টা থেকে রাত ৯টা পর্যন্ত সময় দেওয়া আছে। ৫ জানুয়ারি মঙ্গলবার এর মধ্যে পড়ে।"),
    (SALE, "৩০ তারিখ দুপুর ১টায় গেলে হবে?", MISSING, "কাগজে সকাল ৯টা থেকে দুপুর ১২টা পর্যন্ত সময় দেওয়া আছে। ৩০ ডিসেম্বর দুপুর ১টা এর মধ্যে পড়ে না।"),
])
def test_a_second_set_of_unseen_notices(web, monkeypatch, lines, question, model_says, text):  # noqa: F811
    r = ask(web, monkeypatch, lines, question, *[model_says] * 2)
    assert r["text"] == nfc(text) and r["found"] and not r["check"]


@pytest.mark.parametrize("lines, question", [
    (SALE, "৩১ ডিসেম্বর সকাল ১০টায় গেলে হবে?"),  # the hours are for the three days of the sale
    (["Office hours: 9:00 AM to 5:00 PM", "Pay the bill at the counter."], "রাত ৮টায় কারেন্ট থাকবে?"),
    (["পরীক্ষার তারিখ: ১০ জানুয়ারি ২০২৭", "সময়: সকাল ১০টা থেকে দুপুর ১টা"], "১০ জানুয়ারি দুপুর ১২টায় গেলে হবে?"),  # two hours late
    (["২ জানুয়ারি বিদ্যুৎ বন্ধ থাকবে।", "সময়: সকাল ৯টা থেকে দুপুর ২টা"], "২ জানুয়ারি সকাল ১০টায় গেলে হবে?"),
])
def test_hours_that_say_nothing_about_the_question(lines, question):
    assert told(question, lines) == [] or all(t.window.shut for t in told(question, lines))


@pytest.mark.parametrize("line, stop", [
    ("Power will be off in Sector 7 from 7:00 AM to 1:00 PM.", True), ("২ জানুয়ারি সকাল ৭টা থেকে দুপুর ১টা পর্যন্ত বিদ্যুৎ থাকবে না।", True), ("There will be no water on 2 January.", True),
    ("পানি সরবরাহ বন্ধ থাকবে না।", False), ("If the bill is not paid, the power will be off.", False), ("Sector 9 will not be affected.", False), ("বিল না দিলে গ্যাস থাকবে না।", False)])
def test_what_counts_as_a_cut(line, stop):
    assert _is_stop(line) == stop


@pytest.mark.parametrize("answer, wrong", [
    ("না, ৫ জানুয়ারি শুক্রবার। শুক্রবার বন্ধ।", True), ("না, ৫ জানুয়ারি ২০২৭ (শনিবার) বন্ধ।", True), ("হ্যাঁ, ৫ জানুয়ারি মঙ্গলবার খোলা।", False),
    ("হ্যাঁ, ৫ জানুয়ারি শুক্রবার নয়।", False), ("৫ জানুয়ারি শুক্রবার হলে বন্ধ থাকবে।", False), ("৫ জানুয়ারি গেলে হবে। শুক্রবার বন্ধ।", False), ("২ জানুয়ারি ২০২৭ রবিবার খোলা।", False)])
def test_the_wrong_day_of_the_week(answer, wrong):
    paper = ["Date: 24 December 2026", "Open on Sunday, 2 January 2027. Friday closed."]  # the second date is wrong in the paper itself
    assert wrong_weekday(answer, paper, TODAY) == wrong


def test_the_model_is_told_the_day_of_the_week():
    assert asked_day("৫ জানুয়ারি গেলে হবে?", DENTIST, TODAY).notes[0] == "5 January 2027 is the first Tuesday of that month"
    assert asked_day("৫ জানুয়ারি গেলে হবে?", DENTIST[:1], TODAY).notes == ["5 January 2027 is AFTER 4 January 2027 (line 1)"]
