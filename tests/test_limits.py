"""Private numbers, limits, and what is remembered. Each case got through in the test of Dec 24, 2026."""

import re
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from app import main, sarvam
from app.paper import mask_private
from app.safety import scam_rules
from tests.fake_sarvam import BANK
from tests.test_api import JPG, web  # noqa: F401


@pytest.mark.parametrize("line, shown", [
    ("Passport No: BX0123456", "Passport No: ••••3456"), ("পাসপোর্ট নং EA0123456", "পাসপোর্ট নং ••••3456"), ("Passport No | A01234567", "Passport No | ••••4567"),
    ("Account No 01712345678", "Account No ••••5678"), ("NID 01712345678", "NID ••••5678"), ("হিসাব নং ০১৫৫ ১২৩৪ ৫৬৭", "হিসাব নং ••••৪৫৬৭"),
    ("Savings A/C 118.430.297.5561", "Savings A/C ••••5561"), ("হিসাব নম্বরঃ ১১৮৪/৩০২৯/৭৫৫৬১", "হিসাব নম্বরঃ ••••৫৫৬১"),
    ("একাউন্ট নাম্বার 1184302", "একাউন্ট নাম্বার ••••"), ("4123 4567 8901 23", "••••0123"), ("Deposit to A/C 0212345678", "Deposit to A/C ••••5678"),
    ("Your PIN is 4321", "Your PIN is ••••"), ("OTP: 884213", "OTP: ••••"), ("User ID rahima, Password: Rk@99812", "User ID rahima, Password: ••••")])
def test_private_numbers_are_hidden(line, shown):
    assert mask_private(line) == shown


@pytest.mark.parametrize("line", [
    "Update your account by 15/01/2027 10:00", "Update your account by 15.01.27 10:00", "A/C rent 1500.00 2500.00", "Account number 5, Tk 250000",
    "Card fee Tk 575 by 15/01/2027", "নামজারি মামলা নং: ২১৪৫/২০২৬-২৭", "Passport office phone 02-9556677", "পাসপোর্ট সাইজের ২ কপি ছবি",
    "Never share your PIN or OTP - call 16247", "OTP is valid for 5 minutes", "স্মারক নং-০৫.৪৪.২৬০০.০১২.১৮.০০১.২৬-১১৮৪"])
def test_public_numbers_stay(line):
    assert mask_private(line) == line


def test_a_scammers_number_stays_visible():
    line = "একাউন্ট নম্বর ০১৭১২৩৪৫৬৭৮ এ ৫,০০০ টাকা পাঠান"
    assert mask_private(line) == line and scam_rules([line])


# ---------- limits ----------

def _from(peer, monkeypatch):
    main._recent.clear()
    main._used.clear()
    monkeypatch.setattr(main, "_day", [0, 0])
    client = TestClient(main.app, client=(peer, 1))
    return lambda chain=None: client.post("/api/speak", json={"text": "ক"}, headers={"X-Forwarded-For": chain} if chain else {})


def test_a_made_up_address_does_not_reset_the_limit(web, monkeypatch):  # noqa: F811
    monkeypatch.setattr(main, "PER_MINUTE", 2)
    send = _from("10.0.0.7", monkeypatch)  # the host's proxy adds the real address last
    assert [send(f"8.8.{i}.1, 103.4.5.6, 10.1.1.1").status_code for i in range(3)] == [200, 200, 429]
    assert send("8.8.0.1, 103.4.5.7, 10.1.1.1").status_code == 200  # someone else
    send = _from("103.4.5.6", monkeypatch)  # no proxy, so the header is the visitor's own
    assert [send(f"8.8.{i}.1").status_code for i in range(3)] == [200, 200, 429]
    send = _from("10.0.0.7", monkeypatch)
    assert [send(f"2a01:4f8:1:2::{i}").status_code for i in range(3)] == [200, 200, 429]  # one home, many addresses


def test_on_railway_only_its_own_header_counts(web, monkeypatch):  # noqa: F811
    monkeypatch.setattr(main, "PER_MINUTE", 2)
    monkeypatch.setattr(main, "ON_RAILWAY", True)
    client = TestClient(main.app, client=("100.64.0.3", 1))
    send = lambda real, chain: client.post("/api/speak", json={"text": "ক"}, headers={"X-Real-IP": real, "X-Forwarded-For": chain}).status_code
    assert [send("103.4.5.6", f"8.8.{i}.1") for i in range(3)] == [200, 200, 429]
    assert send("103.4.5.7", "8.8.0.1") == 200  # someone else


def test_one_visitor_cannot_use_up_the_day(web, monkeypatch):  # noqa: F811
    monkeypatch.setattr(main, "DAILY_CAP", 9)
    send = _from("10.0.0.7", monkeypatch)
    assert [send("103.4.5.6").status_code for _ in range(4)] == [200, 200, 200, 429]
    assert send("103.4.5.7").status_code == 200
    send = _from("127.0.0.1", monkeypatch)  # on your own computer only the cap counts
    assert [send().status_code for _ in range(10)] == [200] * 9 + [429]


# ---------- what is remembered ----------

SAMPLE = {"X-Sample": "1"}


@pytest.fixture
def sample(web, monkeypatch):  # noqa: F811
    main._sample_papers.clear()
    monkeypatch.setattr(main, "SAMPLES", {main.hashlib.sha256(JPG).hexdigest()})
    monkeypatch.setattr(main, "_sample_words", set(main._sample_words))
    return web


def test_a_forged_header_keeps_nobodys_paper(sample):
    mine = ["Mr. Zahid Private", "Pay Tk 777 by 3 March 2027 at Counter 9."]
    sample.post("/api/explain", json={"lines": mine}, headers=SAMPLE)
    sample.post("/api/ask", json={"lines": mine, "question": "এটা কে পাঠিয়েছে?"}, headers=SAMPLE)
    sample.post("/api/bangla", json={"texts": mine}, headers=SAMPLE)
    sample.post("/api/speak", json={"text": "জনাব জাহিদ, ৭৭৭ টাকা দিন।"}, headers=SAMPLE)
    assert main._kept == {}


def test_a_typed_question_is_not_kept(sample):
    lines = sample.post("/api/read", files={"file": JPG}, headers=SAMPLE).json()["lines"]
    before = set(main._kept)
    sample.post("/api/ask", json={"lines": lines, "question": "আমার নাম জাহিদ, কোন ব্রাঞ্চে যাব?"}, headers=SAMPLE)
    assert set(main._kept) == before and "জাহিদ" not in main._sample_words


def test_a_sample_is_paid_for_once(sample, monkeypatch):
    calls = []
    for name in ("read_paper", "extract_actions", "answer_from_paper", "to_bangla", "speak"):
        real = getattr(sarvam, name)
        monkeypatch.setattr(sarvam, name, lambda *a, real=real, name=name: calls.append(name) or real(*a))

    def visit(_=None):
        lines = sample.post("/api/read", files={"file": JPG}, headers=SAMPLE).json()["lines"]
        card = sample.post("/api/explain", json={"lines": lines}, headers=SAMPLE).json()
        sample.post("/api/ask", json={"lines": lines, "question": "এটা কে পাঠিয়েছে?"}, headers=SAMPLE)
        sample.post("/api/bangla", json={"texts": [BANK[3]]}, headers=SAMPLE)
        for text in (card["summary"][1]["text"], f"{card['deadlines'][0]['text']}: ১৫ জানুয়ারি ২০২৭।", "আপনাকে যা করতে হবে।"):
            sample.post("/api/speak", json={"text": text}, headers=SAMPLE)
    with ThreadPoolExecutor(5) as pool:  # five visitors at the same moment
        list(pool.map(visit, range(5)))
    # The stand-in model says this isn't in the paper, and that is always asked twice.
    assert sorted(calls) == ["answer_from_paper", "answer_from_paper", "extract_actions", "read_paper", "speak", "speak", "speak", "to_bangla"]


def test_the_pages_own_questions_match_the_list():
    page = (main.STATIC / "app.js").read_text(encoding="utf-8")
    asked = set(re.findall(r'"([^"]+\?)"', page[page.index("const chips"):page.index('$("chips")')]))
    assert asked - {"কেন সন্দেহ হচ্ছে?"} == main.CHIPS
