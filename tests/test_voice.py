"""The voice: a chosen model first, and Bulbul v3 whenever that one fails."""

import base64
from types import SimpleNamespace

import httpx
import pytest
from sarvamai.core.api_error import ApiError

from app import sarvam

NEW = "new-voice:test"


@pytest.fixture
def voice(monkeypatch):
    """A fake client. `voice.fail` is what the new model raises."""
    fake = SimpleNamespace(calls=[], fail=None, sound=b"new")

    def convert(**k):
        fake.calls.append(k)
        if k["model"] != sarvam.TTS_MODEL:
            if fake.fail:
                raise fake.fail
            return SimpleNamespace(audios=[base64.b64encode(fake.sound).decode()])
        return SimpleNamespace(audios=[base64.b64encode(b"old").decode()])

    monkeypatch.setattr(sarvam, "client", lambda: SimpleNamespace(text_to_speech=SimpleNamespace(convert=convert)))
    monkeypatch.setattr(sarvam, "_refused", set())
    monkeypatch.setenv("TTS_MODEL", NEW)
    monkeypatch.setenv("TTS_SPEAKER", "someone_new")
    return fake


def test_without_settings_nothing_changes(voice, monkeypatch):
    monkeypatch.delenv("TTS_MODEL")
    monkeypatch.delenv("TTS_SPEAKER")
    assert sarvam.speak("CBC পরীক্ষা করান।") == b"old"
    [call] = voice.calls
    assert (call["model"], call["speaker"], call["text"]) == ("bulbul:v3", "roopa", "CBC পরীক্ষা করান।")
    assert call["enable_preprocessing"] is True


def test_v3_still_takes_another_speaker(voice, monkeypatch):
    monkeypatch.setenv("TTS_MODEL", "bulbul:v3")
    monkeypatch.setenv("TTS_SPEAKER", "shubh")
    sarvam.speak("ক")
    assert voice.calls[0]["speaker"] == "shubh"


def test_the_chosen_model_speaks(voice):
    assert sarvam.speak("৩,০১৭ টাকা দিন।") == b"new"
    [call] = voice.calls
    assert (call["model"], call["speaker"], call["text"]) == (NEW, "someone_new", "৩,০১৭ টাকা দিন।")


def test_long_text_goes_in_parts_and_in_order(voice):
    text = " ".join(f"এটি {i} নম্বর বাক্য, এতে ১,২৫,০০০.৫০ টাকা লেখা আছে।" for i in range(40))
    assert sarvam.speak(text) == b"new" * len(voice.calls)
    parts = sarvam.in_parts(text, sarvam.PART_LIMIT)
    assert len(parts) == len(voice.calls) > 1
    assert " ".join(parts) == text
    assert all(len(p) <= 500 and p.endswith("।") for p in parts)


@pytest.mark.parametrize("text", ["ক" * 1203, "শব্দ " * 300, "ছোট। " + "শব্দ " * 200 + "। শেষ।"])
def test_no_part_is_too_long_and_nothing_is_lost(text):
    parts = sarvam.in_parts(text, 500)
    assert all(0 < len(p) <= 500 for p in parts)
    assert "".join("".join(parts).split()) == "".join(text.split())


@pytest.mark.parametrize("status, asks_again", [(422, False), (403, False), (404, False), (429, True), (400, True), (503, True)])
def test_when_it_fails_v3_speaks(voice, status, asks_again):
    voice.fail = ApiError(status_code=status, body={})
    assert sarvam.speak("CBC পরীক্ষা।") == b"old"
    assert voice.calls[-1]["speaker"] == "roopa"  # the new model's speaker may not exist in v3
    assert voice.calls[-1]["text"] == "CBC পরীক্ষা।"
    voice.calls.clear()
    assert sarvam.speak("আবার।") == b"old"
    assert (voice.calls[0]["model"] == NEW) is asks_again


def test_a_slow_or_silent_model_is_not_waited_for(voice):
    voice.fail = httpx.ReadTimeout("slow")
    assert sarvam.speak("ক") == b"old"
    assert voice.calls[0]["request_options"] == {"timeout_in_seconds": 20, "max_retries": 0}
    voice.fail, voice.sound = None, b""
    assert sarvam.speak("ক") == b"old"


def test_only_marks_to_say_falls_back(voice):
    assert sarvam.speak("[<>]") == b"old"


@pytest.mark.parametrize("written, said", [
    ("BRTA অফিসে CBC রিপোর্ট নিয়ে যান।", "বিআরটিএ অফিসে সিবিসি রিপোর্ট নিয়ে যান।"),
    ("PIN বা OTP কাউকে দেবেন না।", "পিন বা ওটিপি কাউকে দেবেন না।"),
    ("DESCO-র বিল, VAT সহ", "ডেসকো-র বিল, ভ্যাট সহ"),
    # Words in capitals are not short forms. Spelling them gave "সিআইটিওয়াই বিএএনকে".
    ("CITY BANK, BRAC BANK: DUE, PAID, TAX", "CITY BANK, BRAC BANK: DUE, PAID, TAX"),
    ("www.BPDB.gov.bd, BPDB-এর অফিস, SHAPLA LTD", "www.BPDB.gov.bd, বিপিডিবি-এর অফিস, SHAPLA লিমিটেড"),
    ("Lipid Profile করান", "লিপিড Profile করান"),
    ("Serum Creatinine, HbA1c, AB12", "Serum Creatinine, HbA1c, AB12"),
    ("<angry>এখনই টাকা দিন![LAUGH]", "angry এখনই টাকা দিন! LAUGH"),
])
def test_words_for_the_new_model(written, said):
    assert sarvam.for_voice(written) == said
