from app.paper import (block_to_lines, date_matches, ground, mask_private, numbers_match, other_dates, parse_answer,
                       parse_card, tidy)
from app.safety import real_flags, scam_rules


def test_lines_split_on_sentences_not_abbreviations():
    assert block_to_lines("Pay Tk. 500 at the counter. Bring your NID.") == ["Pay Tk. 500 at the counter.", "Bring your NID."]
    assert block_to_lines("প্রথম কথা। দ্বিতীয় কথা।") == ["প্রথম কথা।", "দ্বিতীয় কথা।"]


def test_table_rows_become_lines():
    t = "<table><tr><th>Item</th><th>Tk</th></tr><tr><td>Bed &amp; food</td><td>6,000</td></tr></table>"
    assert block_to_lines(t) == ["Item | Tk", "Bed & food | 6,000"]


def test_masks_account_and_id_numbers():
    assert mask_private("Savings Account No: 1184302975561") == "Savings Account No: ••••5561"
    assert mask_private("জাতীয় পরিচয়পত্র নং ১৯৯০১২৩৪৫৬") == "জাতীয় পরিচয়পত্র নং ••••৩৪৫৬"
    assert mask_private("Card 4111 1111 1111 1234 is blocked") == "Card ••••1234 is blocked"
    assert mask_private("A/C 12345678") == "A/C ••••5678"


def test_keeps_phones_dates_and_amounts():
    for line in ["Call 09612-000184 or 01700-000212", "ফোন ০১৭১২৩৪৫৬৭৮, +8801712345678", "Phone: 0821-000456",
                 "Pay by 15-01-2027", "update your account by 15-01-2027", "মোট ২৫,০০,০০০ টাকা", "Total 6000 4500 8350"]:
        assert mask_private(line) == line


def test_numbers_must_be_in_the_cited_line():
    src = ["Net payable | 16,450"]
    assert numbers_match("১৬,৪৫০ টাকা দিতে হবে", src)
    assert not numbers_match("২৬,৪৫০ টাকা দিতে হবে", src)
    assert numbers_match("০৯৬১২০০০১৮৪ নম্বরে ফোন করুন", ["please call 09612-000184"])
    assert numbers_match("আপনার ব্যাংক চিঠি পাঠিয়েছে", src)


def test_dates_must_be_in_the_cited_line():
    assert date_matches("2027-01-15", ["on or before 15 January 2027"])
    assert date_matches("2026-12-31", ["শেষ তারিখ: ৩১/১২/২০২৬।"])
    assert date_matches("2027-01-05", ["05-01-27"])
    assert not date_matches("2027-05-01", ["Pay by 05/01/2027"])  # day and month swapped
    assert not date_matches("2027-02-15", ["15 January 2027"])
    assert not date_matches("2028-01-15", ["15 January 2027"])
    assert not date_matches("not a date", ["15 January 2027"])


def test_ground_drops_unsourced_and_marks_wrong_numbers():
    lines = ["Pay Tk 500 by 7 January 2027."]
    out = ground([{"text": "৫০০ টাকা দিন", "lines": [1]}, {"text": "৯০০ টাকা দিন", "lines": [1]},
                  {"text": "ফোন করুন", "lines": [4]}, {"text": "ফোন করুন", "lines": []}], lines)
    assert [(o["text"], o["check"]) for o in out] == [("৫০০ টাকা দিন", False), ("৯০০ টাকা দিন", True)]
    assert out[0]["sources"] == [{"n": 1, "text": lines[0]}]


def test_wrong_deadline_is_removed_not_shown():
    lines = ["Pay by 7 January 2027."]
    [good, bad] = ground([{"text": "শেষ দিন", "lines": [1], "date_iso": "2027-01-07"},
                          {"text": "শেষ দিন", "lines": [1], "date_iso": "2027-07-01"}], lines)
    assert good["date_iso"] == "2027-01-07" and not good["check"]
    assert bad["date_iso"] is None and bad["check"]


def test_scam_rules():
    assert scam_rules(["আপনার বিকাশ পিন ও ওটিপি নম্বর আমাদের জানান।"])
    assert scam_rules(["৮,৫০০ টাকা বিকাশ নম্বর ০১৭০০-০০০৯৯৯ এ সেন্ড মানি করুন।"])
    assert not scam_rules(["The Bank never asks for your PIN or OTP."])
    assert not scam_rules(["পিন বা ওটিপি কাউকে জানাবেন না।"])
    assert not scam_rules(["Contact: 01700-000212 (school office)."])


def test_wrapped_rows_are_joined_but_fields_are_not():
    assert block_to_lines("দুই মাসের অধিক বকেয়া থাকায় ১০/০১/২০২৭ তারিখের মধ্যে সমুদয় বকেয়া\nপরিশোধ না করিলে সংযোগ বিচ্ছিন্ন হইবে।") == [
        "দুই মাসের অধিক বকেয়া থাকায় ১০/০১/২০২৭ তারিখের মধ্যে সমুদয় বকেয়া পরিশোধ না করিলে সংযোগ বিচ্ছিন্ন হইবে।"]
    assert block_to_lines("Bill No: NGH-26-77120\nDate: 22/12/2026") == ["Bill No: NGH-26-77120", "Date: 22/12/2026"]
    assert len(block_to_lines("1. Photocopy of National ID card (original to be shown)\n2. Two photographs")) == 2


def test_relative_deadline_is_not_a_mismatch():
    [d] = ground([{"text": "২৪ ঘণ্টার মধ্যে", "lines": [1], "date_iso": "2026-12-23"}], ["২৪ ঘণ্টার মধ্যে ফি দিন"])
    assert d["date_iso"] is None and not d["check"]


def test_digits_shown_in_bangla():
    [c] = ground([{"text": "09612-000184, www.bank24.com", "lines": [1]}], ["call 09612-000184 www.bank24.com"])
    assert c["text"] == "০৯৬১২-০০০১৮৪, www.bank24.com" and not c["check"]


REPLY = """READABLE: yes
TOPIC: বিদ্যুৎ বিল
SENDER [1, 2]: আলোক বিদ্যুৎ
SUMMARY [3-5]: বিল এসেছে।
**ACTION [১৭]:** ব্যাংকে যান।
DEADLINE [14] 2026-12-31: শেষ দিন
DEADLINE [9] none: ২৪ ঘণ্টার মধ্যে
AMOUNT []:
SCAM_FLAGS [8, 9]: পিন চেয়েছে।
END"""


def test_parse_card():
    card = parse_card(REPLY)
    assert card["topic"] == "বিদ্যুৎ বিল" and card["readable"]
    assert card["summary"] == [{"text": "বিল এসেছে।", "lines": [3, 4, 5]}]
    assert card["actions"][0]["lines"] == [17]
    assert [d["date_iso"] for d in card["deadlines"]] == ["2026-12-31", None]
    assert card["amounts"] == [] and card["scam_flags"][0]["lines"] == [8, 9]


def test_incomplete_replies_are_rejected():
    assert parse_card(REPLY.removesuffix("END")) is None  # cut off
    assert parse_card("READABLE: yes\nTOPIC: বিল\nEND") is None  # no summary
    assert parse_card("") is None
    assert parse_answer("হ্যাঁ, পারবেন") is None


def test_parse_answer():
    assert parse_answer("YES [4]: মিরপুর শাখায়।") == {"found": True, "answer": "মিরপুর শাখায়।", "lines": [4]}
    assert parse_answer("NO: কাগজে লেখা নেই।") == {"found": False, "answer": "কাগজে লেখা নেই।", "lines": []}


def test_miscopied_phone_is_replaced_with_the_real_one():
    assert not numbers_match("০১৭০০-০০০০২১২", ["01700-000212"])  # one zero too many
    [c] = ground([{"text": "স্কুলের ফোন 01700-0000212", "lines": [1]}], ["Contact: 01700-000212 (school office)."])
    assert c["text"] == "স্কুলের ফোন ০১৭০০-০০০২১২" and not c["check"]
    [c] = ground([{"text": "ফোন ০৯৬১২-০০০০१८४", "lines": [1]}], ["please call 09612-000184"])
    assert c["text"] == "ফোন ০৯৬১২-০০০১৮৪" and not c["check"]
    [c] = ground([{"text": "ফোন 01700-0000212", "lines": [1]}], ["01700-000212 or 01800-000313"])
    assert c["check"]  # two numbers: can't tell which, so mark it


def test_date_after_the_colon():
    card = parse_card("TOPIC: বিল\nSUMMARY [1]: ক\nDEADLINE [11]: 2027-01-15: শেষ দিন\nDEADLINE [2]: none: আজই\nEND")
    assert [(d["date_iso"], d["text"]) for d in card["deadlines"]] == [("2027-01-15", "শেষ দিন"), (None, "আজই")]


def test_answers_are_tidied():
    assert parse_answer("YES [9]: দলিল নিতে হবে। YES [৯]: উক্ত তারিখে")["answer"] == "দলিল নিতে হবে।"
    assert tidy("মোট 3,168 টাকা দিতে হবে, যা ১৩ এবং ১৫ নম্বর লাইনে বলা হয়েছে।") == "মোট ৩,১৬৮ টাকা দিতে হবে।"


def test_safety_advice_is_not_a_scam():
    lines = ["The Bank never asks for your PIN or OTP.", "ব্যাংক কখনো পিন চায় না।", "পিন না দিলে পুরস্কার বাতিল হবে।", "আপনার পিন জানান।"]
    assert real_flags([{"text": "x", "lines": [1]}, {"text": "x", "lines": [2]}], lines) == []
    assert len(real_flags([{"text": "x", "lines": [3]}, {"text": "x", "lines": [1, 4]}], lines)) == 2
    assert [f["lines"] for f in scam_rules(lines)] == [[3], [4]]


def test_dates_are_not_taken_for_phones():
    [c] = ground([{"text": "০৫-০১-২০২৭ এর মধ্যে দিন", "lines": [1]}], ["Pay by 05/01/2027, call 01700-000212"])
    assert c["text"] == "০৫-০১-২০২৭ এর মধ্যে দিন" and not c["check"]
    assert numbers_match("+8801700000212", ["01700-000212"])


def test_note_that_was_only_about_a_line_number_disappears():
    assert tidy("১৯ নম্বর লাইনে লেখা আছে এটি নমুনা।") == ""


def test_dates_the_model_left_out_are_found():
    lines = ["Date: 21 December 2026", "Admission from 27 December 2026 to 7 January 2027.", "Not renewed by January 14, 2027",
             "১২/০১/২০২৭ তারিখে শুনানি, ১৫ই ফেব্রুয়ারি ২০২৭", "বিল ইস্যুর তারিখ: ১০/১২/২০২৬", "Memo 21/45/2026-27, 99/99/2027"]
    out = other_dates(lines, {"2027-01-14"})
    assert [(d["date_iso"], d["sources"][0]["n"]) for d in out] == [
        ("2026-12-27", 2), ("2027-01-07", 2), ("2027-01-12", 4), ("2027-02-15", 4)]
