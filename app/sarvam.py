"""The five Sarvam products, one small function each."""

import base64
import logging
import os
import re
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache

import httpx
from sarvamai import SarvamAI
from sarvamai.core.api_error import ApiError

from . import layout
from .layout import Block, Page
from .paper import PaperError, parse_answer, parse_card, with_headings
from .prompts import ASK_SYSTEM, EXTRACT_SYSTEM
from .spoken import spoken

TERMINAL = {"completed", "partially_completed", "failed", "rejected"}
READ_TIMEOUT = 90
CHAT_MODEL = "sarvam-105b"
TTS_MODEL, TTS_SPEAKER = "bulbul:v3", "roopa"
TTS_LIMIT = 2500
PART_LIMIT = 500  # letters in one request, for any other voice model

log = logging.getLogger("kagoj")


@lru_cache
def client() -> SarvamAI:
    key = os.environ.get("SARVAM_API_KEY", "").strip()
    if not key:
        raise PaperError("no_key")
    return SarvamAI(api_subscription_key=key, timeout=60)


def _parse(data: bytes, filename: str, mime: str, content_type: str) -> tuple[list[Page], bool]:
    """One reading by Sarvam Vision. True means part of the paper couldn't be read."""
    api = client().doc_ai
    job = api.parse(
        file=[(filename, data, mime)],
        language="bn-IN",  # reads English papers just as well, so nobody has to choose
        content_type=content_type,
        output_format="md",
        model="sarvam-vision-v1",
    )
    give_up = time.monotonic() + READ_TIMEOUT
    while (status := api.get_status(job_id=job.job_id).status) not in TERMINAL:
        if time.monotonic() > give_up:
            raise PaperError("slow")
        time.sleep(0.8)
    if status in ("failed", "rejected"):
        raise PaperError("unreadable")

    pages, partial = [], status == "partially_completed"
    for doc in api.get_results(job_id=job.job_id).documents:
        partial = partial or bool(doc.partial)
        for page in doc.pages or []:
            blocks = sorted(page.blocks or [], key=lambda b: b.reading_order or 0)
            pages.append(Page(
                shape=(page.image_width or 1) / (page.image_height or 1),
                turn=getattr(page, "rotation_cw", None) or 0,
                blocks=[Block(b.bbox_norm or [0, 0, 1, 1], b.text) for b in blocks
                        # For a picture, the text is Sarvam's description of it, not words on the paper.
                        if (b.text or "").strip() and getattr(b, "layout_tag", None) != "image"],
            ))
    return pages, partial


def readings(pages: int) -> int:
    """Each reading costs credits for every page, so a long paper is read once."""
    return 2 if pages <= 4 else 1


def read_paper(data: bytes, filename: str, mime: str, pages: int = 1) -> dict:
    """Sarvam Vision, two readings at once: "mixed" is best with numbers and
    handwriting, "printed" says where everything is. See layout.py."""
    if readings(pages) == 1:
        placed, partial = _parse(data, filename, mime, "printed")
        return _checked(layout.merge([], placed), partial)
    with ThreadPoolExecutor(2) as pool:
        jobs = [pool.submit(_parse, data, filename, mime, mode) for mode in ("mixed", "printed")]
    failed = [job.exception() for job in jobs]
    if all(failed):
        raise failed[0]
    (exact, cut1), (placed, cut2) = [([], False) if job.exception() else job.result() for job in jobs]
    return _checked(layout.merge(exact, placed), cut1 and cut2)


def _checked(paper: dict, partial: bool) -> dict:
    if sum(len(line) for line in paper["lines"]) < 25:
        raise PaperError("unreadable")
    return {**paper, "partial": partial}


def _numbered(lines: list[str]) -> str:
    return "\n".join(f"{i}: {line}" for i, line in enumerate(with_headings(lines), 1))


def _chat(system: str, user: str, parse: Callable[[str], dict | None]) -> dict:
    for _ in range(3):  # a cut-off reply is rare, and a new try usually works
        reply = client().chat.completions_v2(
            model=CHAT_MODEL,
            messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
            temperature=0.3,
            # The text "none", not None: None leaves reasoning on, and it can use up every token.
            reasoning_effort="none",
            max_tokens=1800,
        )
        if (parsed := parse(reply.choices[0].message.content or "")) is not None:
            return parsed
    raise PaperError("confused")


def extract_actions(lines: list[str]) -> dict:
    """Sarvam 105B: numbered lines -> the action card."""
    return _chat(EXTRACT_SYSTEM, f"<paper>\n{_numbered(lines)}\n</paper>", parse_card)


def answer_from_paper(lines: list[str], question: str, days: list[str] = ()) -> dict:
    """Sarvam 105B: a question -> an answer that cites lines. `days` compares the day
    in the question with the paper's dates; see asked_day in paper.py."""
    compared = "\n\n<days>\n{}\n</days>".format("\n".join(days)) if days else ""
    return _chat(ASK_SYSTEM, f"<paper>\n{_numbered(lines)}\n</paper>{compared}\n\nQuestion: {question}", parse_answer)


def to_bangla(text: str) -> str:
    """Sarvam-Translate: one English source line -> Bangla."""
    return client().text.translate(
        input=text[:2000],
        source_language_code="en-IN",
        target_language_code="bn-IN",
        model="sarvam-translate:v1",
        numerals_format="native",
    ).translated_text


def hear(data: bytes, filename: str, mime: str) -> str:
    """Saaras: a spoken question -> Bangla text."""
    reply = client().speech_to_text.transcribe(
        file=(filename, data, mime), model="saaras:v4", mode="transcribe", language_code="bn-IN",
    )
    return (reply.transcript or "").strip()


# An expressive voice model reads English short forms badly: "CBC" came out as "CPSC". It reads words such as
# BANK, PAID and BRAC well, so only short forms are spelled: those with no vowel, and these.
_SPELLED = set("AC ATM BRTA ECG EEG EMI EPI ICU ID MRI NGO NID OPD OTP UNO USG".split())
_LETTERS = dict(zip("ABCDEFGHIJKLMNOPQRSTUVWXYZ", (
    "এ বি সি ডি ই এফ জি এইচ আই জে কে এল এম এন ও পি কিউ আর এস টি ইউ ভি ডব্লিউ এক্স ওয়াই জেড").split()))
_SAID_AS_WORDS = {"PIN": "পিন", "SIM": "সিম", "VAT": "ভ্যাট", "TIN": "টিন", "WASA": "ওয়াসা", "DESCO": "ডেসকো", "NESCO": "নেসকো",
                  "TK": "টাকা", "BDT": "টাকা", "LTD": "লিমিটেড", "MR": "মিস্টার", "MRS": "মিসেস"}
_CAPITALS = re.compile(r"(?<![A-Za-z0-9@])(?<![A-Za-z0-9]\.)[A-Z]{2,5}(?![A-Za-z0-9@]|\.[A-Za-z0-9])")  # not in www.BPDB.gov.bd


def _capital_letters(m: re.Match) -> str:
    word = m[0]
    if word in _SAID_AS_WORDS:
        return _SAID_AS_WORDS[word]
    return "".join(map(_LETTERS.get, word)) if word in _SPELLED or not re.search("[AEIOUY]", word) else word


def for_voice(text: str) -> str:
    """Text for an expressive model. It acts out <angry> and [LAUGH], so a paper can't be allowed to use them."""
    text = re.sub(r"\blipid\b", "লিপিড", re.sub(r"[<>\[\]]", " ", text), flags=re.I)  # it said "limit"
    return " ".join(_CAPITALS.sub(_capital_letters, text).split())


def in_parts(text: str, limit: int) -> list[str]:
    """Cut between sentences, or between words if one sentence is too long."""
    parts = [""]
    for sentence in re.split(r"(?<=[।?!.])\s+", text):
        for piece in [sentence] if len(sentence) <= limit else sentence.split():
            while len(piece) > limit:
                parts.append(piece[:limit])
                piece = piece[limit:]
            if len(parts[-1]) + 1 + len(piece) <= limit:
                parts[-1] = f"{parts[-1]} {piece}".strip()
            else:
                parts.append(piece)
    return [part for part in parts if part]


def _say(text: str, model: str, speaker: str, **more) -> bytes:
    reply = client().text_to_speech.convert(
        text=text,
        language_code="bn-IN",
        model=model,
        speaker=speaker,
        pace=0.9,  # a little slow, for older listeners
        output_audio_codec="mp3",
        **more,
    )
    return b"".join(map(base64.b64decode, reply.audios))


_refused: set[str] = set()  # voice models this key can't use, so that nobody waits for them again


def speak(text: str) -> bytes:
    """Bulbul: Bangla text -> MP3. TTS_MODEL can name another voice model; if it fails, Bulbul v3 speaks."""
    text = spoken(text)
    if len(text) > TTS_LIMIT:
        text = text[:TTS_LIMIT].rsplit("।", 1)[0] + "।"
    model = os.environ.get("TTS_MODEL", "").strip() or TTS_MODEL
    speaker = os.environ.get("TTS_SPEAKER", "").strip()
    if model != TTS_MODEL and model not in _refused:
        try:
            parts = in_parts(for_voice(text), PART_LIMIT)
            # One try each, and not for long: someone is waiting to hear this.
            quick = {"timeout_in_seconds": 20, "max_retries": 0}
            with ThreadPoolExecutor(2) as pool:
                sounds = list(pool.map(lambda part: _say(part, model, speaker or TTS_SPEAKER, request_options=quick), parts))
            if sounds and all(sounds):
                return b"".join(sounds)
            log.warning("The chosen voice model sent no sound; using %s", TTS_MODEL)
        except (ApiError, httpx.HTTPError) as e:
            status = getattr(e, "status_code", None)
            if status in (403, 404, 422):
                _refused.add(model)
            log.warning("The chosen voice model failed (%s); using %s", status or type(e).__name__, TTS_MODEL)
    # A speaker chosen for the other model may not exist in this one.
    return _say(text, TTS_MODEL, speaker if speaker and model == TTS_MODEL else TTS_SPEAKER, enable_preprocessing=True)
