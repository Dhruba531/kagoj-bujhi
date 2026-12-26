"""Stand-ins for Sarvam, for tests and for looking at the page without a key.
Nothing here is real model output.   uv run python -m tests.fake_sarvam"""

import io
import math
import os
import struct
import time
import wave

from app import sarvam
from app.paper import mask_private

BANK = [mask_private(x) for x in [
    "Shapla Commercial Bank PLC", "Mirpur Branch, Section 10, Dhaka 1216", "Savings Account No: 1184302975561",
    "You are hereby requested to submit the following documents at Mirpur Branch on or before 15 January 2027.",
    "1. Photocopy of National ID card (original to be shown)", "2. Two recent passport size photographs",
    "Failing compliance within the stipulated date, transactions in the account shall be suspended without further intimation.",
    "No fee is payable for this service. Accounts will be closed on 31 January 2027.",
    "For any query please call 09612-000184 during banking hours.", "The Bank never asks for your PIN or OTP."]]
SCAM = ["ডিজিটাল পুরস্কার বিতরণ কেন্দ্র", "আপনি ২৫,০০,০০০ টাকা পুরস্কার পেয়েছেন।",
        "ফি বাবদ ৮,৫০০ টাকা বিকাশ নম্বর ০১৭০০-০০০৯৯৯ এ সেন্ড মানি করুন।", "আপনার বিকাশ পিন ও ওটিপি আমাদের জানান।"]


def item(text, *lines, **more):
    return {"text": text, "lines": list(lines), **more}


def read_paper(data, filename, mime, pages=1):
    time.sleep(PAUSE)
    lines = SCAM if os.environ.get("FAKE") == "scam" else BANK
    places = [{"page": 0, "rects": [[0.08, 0.05 + i * 0.06, 0.92, 0.08 + i * 0.06]]} for i in range(len(lines))]
    hidden = [p for p, line in zip(places, lines) if "••••" in line]
    return {"lines": lines, "places": places, "unsure": {}, "hidden": hidden,
            "pages": [{"shape": 1440 / 2006, "turn": 0} for _ in range(pages)], "partial": False}


def extract_actions(lines):
    time.sleep(PAUSE)
    if lines == SCAM:
        return {"readable": True, "topic": "পুরস্কারের চিঠি", "sender": [item("ডিজিটাল পুরস্কার বিতরণ কেন্দ্র নামে কেউ", 1)],
                "summary": [item("চিঠিতে বলা হয়েছে আপনি ২৫,০০,০০০ টাকা পুরস্কার পেয়েছেন।", 2)], "actions": [item("৮,৫০০ টাকা বিকাশ করুন।", 3)], "deadlines": [item("আজকের মধ্যে", 3, date_iso=None)],
                "amounts": [item("ফি হিসেবে ৮,৫০০ টাকা চাওয়া হয়েছে", 3)], "contacts": [],
                "scam_flags": [item("পুরস্কার দেওয়ার আগে ফি চাওয়া হয়েছে।", 3)], "unclear": []}
    return {"readable": True, "topic": "ব্যাংকের চিঠি", "sender": [item("শাপলা কমার্শিয়াল ব্যাংক, মিরপুর শাখা", 1, 2)],
            "summary": [item("আপনার ব্যাংক এই চিঠি পাঠিয়েছে।", 1), item("১৫ জানুয়ারি ২০২৭-এর মধ্যে কিছু কাগজ জমা দিতে হবে।", 4),
                        item("না দিলে আপনার হিসাবে টাকা তোলা বা জমা দেওয়া বন্ধ হয়ে যাবে।", 7)],
            "actions": [item("মিরপুর শাখায় যান।", 4), item("এনআইডি কার্ডের ফটোকপি নিন। আসল কার্ডও দেখাতে হবে।", 5),
                        item("পাসপোর্ট সাইজের ২৫টা ছবি নিন।", 6)],  # wrong on purpose: must be marked
            "deadlines": [item("ব্যাংকে কাগজ জমা দেওয়ার শেষ দিন", 4, date_iso="2027-01-15")],
            "amounts": [item("কোনো টাকা লাগবে না", 8)], "contacts": [item("ফোন: ০৯৬১২-০০০১৮৪", 9), item("made up", 99)],
            "scam_flags": [], "unclear": []}


def answer_from_paper(lines, question, days=()):
    time.sleep(PAUSE)
    if "ব্রাঞ্চ" in question:
        return {"found": True, "answer": "আপনাকে মিরপুর শাখায় যেতে হবে।", "lines": [4]}
    return {"found": False, "answer": "এই কথাটা কাগজে লেখা নেই। ০১৯৯৯৯৯৯৯৯৯ নম্বরে ফোন করুন।", "lines": []}


def speak(text):
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setparams((1, 2, 8000, 0, "NONE", ""))
        w.writeframes(b"".join(struct.pack("<h", int(3000 * math.sin(i / 4))) for i in range(24000)))
    return out.getvalue()


PAUSE = 0
FAKES = {"read_paper": read_paper, "extract_actions": extract_actions, "answer_from_paper": answer_from_paper,
         "to_bangla": lambda t: "(নকল অনুবাদ) " + t[:20], "hear": lambda *a: "কোন ব্রাঞ্চে যেতে হবে?", "speak": speak}

if __name__ == "__main__":
    import uvicorn

    PAUSE = 1
    for name, fake in FAKES.items():
        setattr(sarvam, name, fake)
    print("FAKE Sarvam replies. For the real thing see README.")
    uvicorn.run("app.main:app", port=8001)
