import io

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sarvamai.core.api_error import ApiError

from app import main, pdf, sarvam
from tests.fake_sarvam import BANK, FAKES, SCAM

JPG = b"\xff\xd8\xff" + b"0" * 50


@pytest.fixture
def web(monkeypatch):
    main._recent.clear()
    main._kept.clear()
    main._used.clear()
    for name, fake in FAKES.items():
        monkeypatch.setattr(sarvam, name, fake)
    return TestClient(main.app)


def test_read_and_explain(web):
    lines = web.post("/api/read", files={"file": JPG}).json()["lines"]
    assert "1184302975561" not in str(lines)
    card = web.post("/api/explain", json={"lines": lines}).json()
    assert card["deadlines"][0]["date_iso"] == "2027-01-15"
    assert [a["check"] for a in card["actions"]] == [False, False, True]
    assert len(card["contacts"]) == 1  # the one citing line 99 is gone
    assert card["scam_flags"] == []
    assert web.post("/api/bangla", json={"texts": ["To"]}).json()["texts"][0].endswith("To")


def test_scam_rule_adds_what_the_model_missed(web):
    card = web.post("/api/explain", json={"lines": SCAM}).json()
    assert [f["sources"][0]["n"] for f in card["scam_flags"]] == [3, 4]


def test_answers_cite_the_paper(web):
    yes = web.post("/api/ask", json={"lines": BANK, "question": "কোন ব্রাঞ্চে যেতে হবে?"}).json()
    assert yes["found"] and yes["sources"][0]["n"] == 4
    no = web.post("/api/ask", json={"lines": BANK, "question": "সুদের হার কত?"}).json()
    assert not no["found"] and "০১৯৯" not in no["text"]  # invented phone number is not passed on


def test_bad_input(web):
    assert web.post("/api/read", files={"file": b"hello"}).status_code == 415
    assert web.post("/api/explain", json={"lines": []}).status_code == 422
    assert web.post("/api/explain", json={"lines": ["x" * 70_000]}).status_code == 413


def test_sarvam_errors_become_bangla_messages(web, monkeypatch):
    def broke(*a):
        raise ApiError(status_code=402, body="secret paper text")
    monkeypatch.setattr(sarvam, "extract_actions", broke)
    r = web.post("/api/explain", json={"lines": BANK})
    assert r.status_code == 503 and r.json()["code"] == "no_credit" and "secret" not in r.text


def test_missing_key(monkeypatch):
    main._recent.clear()
    monkeypatch.delenv("SARVAM_API_KEY", raising=False)
    sarvam.client.cache_clear()
    assert TestClient(main.app).post("/api/read", files={"file": JPG}).json()["code"] == "no_key"


def test_rate_limit(web, monkeypatch):
    monkeypatch.setattr(main, "PER_MINUTE", 2)
    codes = [web.post("/api/ask", json={"lines": BANK, "question": "ক"}).status_code for _ in range(3)]
    assert codes == [200, 200, 429]


def _pdf(pages):
    out = io.BytesIO()
    first, *rest = [Image.new("RGB", (100, 141), "white") for _ in range(pages)]
    first.save(out, "PDF", save_all=True, append_images=rest)
    return out.getvalue()


def test_pdf_pages_are_shown_and_long_ones_cost_less(web, monkeypatch):
    spent = []
    monkeypatch.setattr(main, "_spend", lambda units=1: spent.append(units))
    pages = web.post("/api/read", files={"file": _pdf(2)}).json()["pages"]
    assert [p["image"][:15] for p in pages] == ["data:image/jpeg"] * 2
    assert web.post("/api/read", files={"file": _pdf(6)}).status_code == 200
    assert spent == [4, 6]  # 2 pages read twice, 6 pages read once
    assert web.post("/api/read", files={"file": _pdf(21)}).json()["code"] == "too_long"


@pytest.mark.parametrize("line, count, kept", [("12 Jan 500 paid", 1600, 1500), ("x" * 900, 100, 66)])
def test_a_long_pdf_is_cut_and_not_refused(web, monkeypatch, line, count, kept):
    """It was read and paid for, and then /api/explain refused it, again at each new try."""
    def long_paper(data, name, mime, pages=1):
        return {"lines": [line] * count, "places": [{"page": i * pages // count, "rects": [[0, 0, 1, 1]]} for i in range(count)], "unsure": {1: ["12"], count: ["500"]},
                "hidden": [{"page": pages - 1, "rects": [[0, 0, 1, 1]]}], "pages": [{"shape": 0.7, "turn": 0} for _ in range(pages)], "partial": False}
    monkeypatch.setattr(sarvam, "read_paper", long_paper)
    paper = web.post("/api/read", files={"file": _pdf(20)}).json()
    assert (len(paper["lines"]), len(paper["places"]), list(paper["unsure"])) == (kept, kept, ["1"])
    assert paper["cut"] == kept * 20 // count + 1  # the page of the first line that is left out
    assert len(paper["pages"]) == 20 and paper["hidden"]  # every page is shown, and what is private stays covered
    assert web.post("/api/explain", json={"lines": paper["lines"], "unsure": paper["unsure"]}).status_code == 200


def test_a_paper_that_fits_is_not_cut(web):
    paper = web.post("/api/read", files={"file": _pdf(20)}).json()
    assert "cut" not in paper and len(paper["lines"]) == len(BANK)


def _form(value: bytes) -> bytes:
    """A PDF with one box that someone has typed in."""
    look = b"/Tx BMC BT /F 12 Tf 4 8 Td (%s) Tj ET EMC" % value
    parts = [b"<</Type/Catalog/Pages 2 0 R/AcroForm<</Fields[4 0 R]>>>>", b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
             b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 300 400]/Annots[4 0 R]>>",
             b"<</Type/Annot/Subtype/Widget/FT/Tx/T(a)/V(%s)/F 4/Rect[50 180 250 220]/P 3 0 R/AP<</N 5 0 R>>>>" % value,
             b"<</Type/XObject/Subtype/Form/BBox[0 0 200 40]/Resources<</Font<</F 6 0 R>>>>/Length %d>>stream\n%s\nendstream" % (len(look), look),
             b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>"]
    out, starts = b"%PDF-1.7\n", []
    for n, part in enumerate(parts, 1):
        starts.append(len(out))
        out += b"%d 0 obj%s endobj\n" % (n, part)
    table = b"".join(b"%010d 00000 n \n" % s for s in starts)
    return out + b"xref\n0 7\n0000000000 65535 f \n%strailer<</Size 7/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF" % (table, len(out))


def test_sarvam_gets_what_was_typed_into_a_form(web, monkeypatch):
    """Sarvam Vision doesn't see the boxes of a form, so a filled form was explained as an empty one."""
    words = lambda data: pdf.pdfium.PdfDocument(data)[0].get_textpage().get_text_range()
    sent = []
    monkeypatch.setattr(sarvam, "read_paper", lambda data, *a: sent.append(data) or FAKES["read_paper"](data, *a))
    form, plain = _form(b"Tk 5250"), _pdf(1)
    for data in (form, plain):
        assert web.post("/api/read", files={"file": data}).status_code == 200
    assert "Tk 5250" not in words(form) and "Tk 5250" in words(sent[0])
    assert sent[1] == plain  # any other PDF is sent as it is


def test_only_samples_are_remembered(web, monkeypatch):
    calls = []
    monkeypatch.setattr(sarvam, "speak", lambda text: calls.append(text) or b"sound")
    for headers in ({"X-Sample": "1"}, {}):
        for _ in range(2):
            assert web.post("/api/speak", json={"text": "আপনাকে যা করতে হবে।"}, headers=headers).content == b"sound"
    assert len(calls) == 3  # once for the sample, twice for someone's own paper
    web.post("/api/read", files={"file": JPG}, headers={"X-Sample": "1"})
    assert not [k for k in main._kept if k[0] == "read"]  # not one of our samples, so not kept


def test_daily_cap(web, monkeypatch):
    monkeypatch.setattr(main, "DAILY_CAP", 0)
    assert web.post("/api/speak", json={"text": "ক"}).json()["code"] == "full"
