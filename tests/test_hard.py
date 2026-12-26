"""Hard cases: papers and replies that broke earlier versions."""

from types import SimpleNamespace

import pypdfium2 as pdfium
import pytest

from app import main, pdf, sarvam
from app.paper import (block_to_lines, date_matches, ground, mask_private, odd_phone, other_dates, parse_answer, parse_card,
                       tidy)
from app.safety import real_flags, scam_rules
from tests.fake_sarvam import BANK, SCAM, item
from tests.test_api import JPG, _pdf, web  # noqa: F401


def check(claim, *sources, **how):
    return ground([{"text": claim, "lines": list(range(1, len(sources) + 1))}], list(sources), **how)[0]["check"]


@pytest.mark.parametrize("line", [
    "Call +880 1712-345678", "Tel: +880-2-9556677, 01712 345678", "Account balance Tk 12500000", "each 10000000 taka",
    "Update your account by 15-01-2027 10:00", "বিকাশ একাউন্ট নম্বর ০১৭০০-০০০৯৯৯"])
def test_not_masked(line):
    assert mask_private(line) == line


@pytest.mark.parametrize("line, secret", [
    ("A/C No. 2050-1234-5678-90", "1234"), ("Savings Account No: 09123456789", "0912"), ("Account Number 12345678 Tk 500", "1234"),
    ("জাতীয় পরিচয়পত্র: 123 456 7890", "123"), ("জাতী\u09df পরিচ\u09dfপত্র: 123 456 7890", "123")])
def test_masked(line, secret):
    assert secret not in mask_private(line)


def test_odd_text_from_the_reader():
    assert block_to_lines("If age <18 or >60 no fee is needed") == ["If age <18 or >60 no fee is needed"]
    assert block_to_lines("Bill\n<table><tr><td>Total</td><td>500</td></tr>") == ["Bill", "Total | 500"]  # cut off


@pytest.mark.parametrize("iso, line, ok", [
    ("2027-05-15", "You may pay by 15/01/2027", False), ("2027-10-15", "See the doctor on 15/01/2027", False),
    ("2027-05-15", "মেয়াদ শেষ ১৫/০১/২০২৭", False), ("2026-12-07", "From 27 December 2026 to 7 January 2027", False),
    ("2027-01-10", "15 January 10:30 AM", False), ("2027-01-15", "১ মাঘ ১৪৩৩", False),
    ("2027-01-15", "Memo 2026/44: pay by 15-01-27", True), ("2027-01-15", "15-Jan-27", True), ("2027-08-05", "০৫ আগষ্ট ২০২৭", True),
    ("2027-01-10", "১০ থেকে ১৫ জানুয়ারি ২০২৭", True), ("2027-01-15", "১৫ (পনেরো) জানুয়ারি ২০২৭", True)])
def test_dates(iso, line, ok):
    assert date_matches(iso, [line]) == ok


def test_a_wrong_date_in_a_sentence_is_marked():
    # In an answer the date may come from the question. On the card it is put right, unless it is a day off.
    assert check("১৫ ফেব্রুয়ারি ২০২৭ এর মধ্যে দিন", "Pay by 15 January 2027", asked=True)  # wrong month
    assert check("১৫ জানুয়ারি ২০২৩ এর মধ্যে দিন", "Pay by 15 January 2027", asked=True)
    assert check("৭ জানুয়ারির মধ্যে দিন", "Pay by 8 January 2027")  # wrong one-digit day
    assert not check("৭ জানুয়ারির মধ্যে দিন", "Pay by 07/01/2027")
    assert not check("১৫ জানুয়ারি ২০২৭ এর মধ্যে দিন", "Collect by 15-Jan-27")


def test_left_out_dates():
    def found(line):
        return [d["date_iso"] for d in other_dates([line], set())]
    assert found("Date of hearing: 12/01/2027") == ["2027-01-12"]
    assert found("Issue date: 10/12/2026 | Last date: 31/12/2026") == ["2026-12-31"]
    assert found("ইস্যুর তারিখঃ ১০/১২/২০২৬ পরিশোধের শেষ তারিখঃ ৩১/১২/২০২৬") == ["2026-12-31"]
    assert found("To avoid issues, pay by 2027-01-15") == ["2027-01-15"]
    assert found("তারিখঃ ২১/১২/২০২৬ ইং") == found("Letter dated 1 December 2026") == found("Date of birth: 05/06/2012") == []


def test_phones():
    [c] = ground([{"text": "ফোন ০১৭০০-০০০২১২", "lines": [1]}], ["Call 01700-000212 01800-000313"])
    assert c["text"] == "ফোন ০১৭০০-০০০২১২" and not c["check"]
    [c] = ground([{"text": "ফোন ০২-৯৫৫৬৬৭৭", "lines": [1]}], ["Call 02-9556677 10 AM to 4 PM"])
    assert c["text"] == "ফোন ০২-৯৫৫৬৬৭৭" and not c["check"]
    assert not check("ফোন ০১৭১২-৩৪৫৬৭৮", "Call +880 1712-345678")
    assert check("ফোন ০১৮১১-১১১১১১", "Call 09612-000184")  # another number, not a slip


def test_phone_with_a_lost_or_extra_digit_is_marked():
    # Real misreadings of 02-9556677 and 0721-000333, the same in both readings.
    assert check("ফোন ০২-৯৫৬৬৭৭", "যোগাযোগঃ ০২-৯৫৬৬৭৭") and check("ফোন ০৭২১-০০০০৩৩৩", "অভিযোগ: ০৭২১-০০০০৩৩৩")
    assert not any(map(odd_phone, ["02-9556677", "0721-000333", "09612-000184", "+8801712345678", "0821-000456", "৩,০১৭ টাকা"]))


@pytest.mark.parametrize("line", [
    "Please collect your new card and PIN from the branch.", "An OTP will be sent to your mobile number.",
    "Download the admit card using your User ID and Password.", "প্রাপক: পিনাকী রায়", "ওটিপি কাউকে জানানো যাবে না।",
    "নগদ ৫০০ টাকা কাউন্টারে জমা দিন, ফোন ০১৭১২-৩৪৫৬৭৮", "শিশু বিকাশ কেন্দ্র, ফোন ০১৭১২-৩৪৫৬৭৮",
    "জনাব বিকাশ চন্দ্র দাস, মোবাইল ০১৭১২-৩৪৫৬৭৮"])
def test_honest_lines_are_not_scams(line):
    assert not scam_rules([line])


@pytest.mark.parametrize("line", [
    "If you do not share your OTP today your account will be blocked.", "Never share your PIN with anyone except our officer.",
    "পিন কাউকে দেবেন না, শুধু আমাদের অফিসারকে জানান।", "পুরস্কার পেতে আপনার ওটিপি দিন।", "আপনার পাসও\u09dfার্ড আমাদের জানান",
    "Send money to bKash 01712 345678", "বিকাশ/নগদ ০১৭১২-৩৪৫৬৭৮ নম্বরে টাকা পাঠান"])
def test_scams_are_caught(line):
    assert scam_rules([line]) and real_flags([{"text": "x", "lines": [1]}], [line])


def test_a_flag_on_a_banks_own_otp_notice_is_dropped():
    lines = ["An OTP will be sent to your mobile when you activate the card.", "Do not share your OTP or PIN with anyone."]
    assert real_flags([{"text": "x", "lines": [1, 2]}], lines) == []
    assert real_flags([{"text": "x", "lines": [1]}], lines) == []
    assert real_flags([{"text": "x", "lines": [1]}], ["Enter your PIN at win-bkash.example to get the prize."])
    assert real_flags([{"text": "x", "lines": [2, 3]}], [*lines, "Only tell our officer when he calls."])


def test_model_reply_shapes():
    for head in ("[3][4] 2027-01-15", "[3], [4] 2027-01-15", "2027-01-15 [3, 4]"):
        card = parse_card(f"TOPIC: ক\nSUMMARY [1]: ক\nDEADLINE {head}: শেষ দিন\nEND")
        assert card["deadlines"] == [{"text": "শেষ দিন", "lines": [3, 4], "date_iso": "2027-01-15"}]
    for row in ("[6] 2026-12-27: থেকে 2027-01-07: ভর্তি", "[6] 2026-12-27 থেকে 2027-01-07: ভর্তি"):
        [d] = parse_card(f"TOPIC: ক\nSUMMARY [1]: ক\nDEADLINE {row}\nEND")["deadlines"]
        assert d == {"text": "ভর্তি", "lines": [6], "date_iso": "2027-01-07"}
    assert parse_card("READABLE: No.\nTOPIC: ক\nEND")["readable"] is False
    assert parse_answer("YES [3], [4]: হ্যাঁ")["lines"] == [3, 4]
    assert tidy("মোট ৩,২৪০ টাকা দিতে হবে। এই তথ্য ৮ নম্বর লাইনে আছে। এছাড়া ৯ নম্বর লাইনে আছে।") == "মোট ৩,২৪০ টাকা দিতে হবে।"
    assert tidy("Visit bank24.com") == "Visit bank24.com"


def test_long_hostile_lines_do_not_hang(web):  # noqa: F811
    import time
    start = time.time()
    for unit in ("15, ", "1,", "পিন ", "send your ", "account "):
        line = (unit * 5000)[:5000]
        other_dates([line], set()), scam_rules([line]), mask_private(line), tidy(line)
    assert time.time() - start < 5


def test_scam_warning_survives_a_bad_summary(web, monkeypatch):  # noqa: F811
    good = sarvam.extract_actions(SCAM)
    monkeypatch.setattr(sarvam, "extract_actions", lambda lines: {**good, "summary": [item("ক", 99)]})
    r = web.post("/api/explain", json={"lines": SCAM})
    assert r.status_code == 200 and r.json()["scam_flags"]


def test_an_answer_with_a_wrong_number_is_asked_again(web, monkeypatch):  # noqa: F811
    replies = [{"found": True, "answer": f"১৫ জানুয়ারি {y} এর মধ্যে।", "lines": [4]} for y in ("২০২৩", "২০২৭")]
    monkeypatch.setattr(sarvam, "answer_from_paper", lambda *a: replies.pop(0))
    reply = web.post("/api/ask", json={"lines": BANK, "question": "কবে?"}).json()
    assert "২০২৭" in reply["text"] and not reply["check"]


def test_damaged_pdf_page_does_not_lose_the_paper(web, monkeypatch):  # noqa: F811
    monkeypatch.setattr(pdfium.PdfPage, "render", lambda *a, **k: (_ for _ in ()).throw(pdfium.PdfiumError("Failed")))
    r = web.post("/api/read", files={"file": _pdf(2)})
    assert r.status_code == 200 and "image" not in r.json()["pages"][0]
    assert pdf.page_images(_pdf(1)) == [None]


def test_long_text_counts_for_more(web, monkeypatch):  # noqa: F811
    spent = []
    monkeypatch.setattr(main, "_spend", lambda units=1: spent.append(units))
    web.post("/api/bangla", json={"texts": ["x" * 2000] * 40})
    web.post("/api/bangla", json={"texts": ["Pay at the counter."]})
    assert spent == [201, 1]


def test_huge_upload_is_refused(web):  # noqa: F811
    assert web.post("/api/read", files={"file": JPG}, headers={"Content-Length": "999999999"}).json()["code"] == "too_big"
    assert web.post("/api/hear", files={"file": b""}).json()["code"] == "not_heard"


def test_a_description_of_a_picture_is_not_text(monkeypatch):
    block = SimpleNamespace(text="ছবিতে একটি পাহাড় দেখা যাচ্ছে।" * 3, layout_tag="image", bbox_norm=None, reading_order=1)
    page = SimpleNamespace(blocks=[block], image_width=1, image_height=1)
    api = SimpleNamespace(parse=lambda **k: SimpleNamespace(job_id="1"), get_status=lambda job_id: SimpleNamespace(status="completed"),
                          get_results=lambda job_id: SimpleNamespace(documents=[SimpleNamespace(partial=False, pages=[page])]))
    monkeypatch.setattr(sarvam, "client", lambda: SimpleNamespace(doc_ai=api))
    with pytest.raises(sarvam.PaperError) as e:
        sarvam.read_paper(b"", "paper.jpg", "image/jpeg")
    assert e.value.code == "unreadable"


def test_wide_table_cells_get_their_heading_for_the_model():
    rows = ["Start | Last date | Exam", "01/01/2027 | 20/01/2027 | 12/02/2027", "Total | 500"]
    assert sarvam._numbered(rows).split("\n")[1:] == ["2: Start: 01/01/2027 | Last date: 20/01/2027 | Exam: 12/02/2027", "3: Total | 500"]


def test_split_number_is_joined():
    [c] = ground([{"text": "ফি ৫ ৭৫ টাকা", "lines": [1]}], ["Annual card fee: Tk 575."])
    assert c["text"] == "ফি ৫৭৫ টাকা" and not c["check"]
