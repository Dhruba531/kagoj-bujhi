"""Kagoj Bujhi web server. It keeps no papers: photos live in memory for one
request, and the browser holds the paper's text and sends it back with each question."""

import hashlib
import ipaddress
import logging
import os
import re
import time
from collections import defaultdict, deque
from concurrent.futures import ThreadPoolExecutor
from contextvars import ContextVar
from datetime import date
from itertools import accumulate
from pathlib import Path
from threading import Lock

import httpx
from fastapi import FastAPI, File, Request, UploadFile
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sarvamai.core.api_error import ApiError

from . import pdf, sarvam
from .hours import (Also, Told, about_hours, against_the_days, asks_yes_or_no, by_the_last_day, late_price, lost_by_then, needs_counting, other_way, plainly_no, right_half, without_own_number, without_question,
                    without_sums, without_worked_out, wrong_limit, wrong_weekday, yes_outside)
from .paper import AskedDay, PaperError, _rx, asked_day, bangla_digits, called_off, dhaka_today, forgotten_amounts, ground, in_days, in_that_month, numbers_match, odd_phone, other_dates, pay_once, tidy, with_a_date, without_made_up_ifs
from .safety import (ASK_DOCTOR, CANT_VOUCH, MEDICINE_ADVICE, NO_DOSE, SCAM_STOP, SHOW_DOCTOR, asks_dose, as_their_claim, asks_if_real, asks_meaning, asks_to_act, for_model, get_tests,
                     hidden_lines, may_translate, medicine_lines, not_done_yet, only_way, ordered_tests, real_flags, result_lines, scam_rules, show_doctor,
                     vetted, without_contact, without_diagnosis, without_odd_no, without_unsafe)

log = logging.getLogger("kagoj")
MAX_PAPER = 12 * 1024 * 1024
MAX_AUDIO = 5 * 1024 * 1024
MAX_PAGES = 20  # Sarvam's own limit
MAX_LINES, MAX_LETTERS = 1500, 60_000  # of one paper, for Sarvam 105B
PER_MINUTE = 90  # one paper takes about 10: read, explain, and a sound for each sentence
DAILY_CAP = int(os.environ.get("DAILY_CALL_CAP", "600"))  # very roughly 200 to 300 credits a day
VISITOR_SHARE = 3  # one visitor can use a third of that, about 12 papers, so nobody can use up everyone's day
ON_RAILWAY = "RAILWAY_PROJECT_ID" in os.environ  # Railway sets this itself
STATIC = Path(__file__).parent / "static"
SAMPLES = {hashlib.sha256(f.read_bytes()).hexdigest() for f in (STATIC / "samples").glob("*.jpg")}

MESSAGES = {
    "no_key": (503, "অ্যাপটা এখনো চালু হয়নি। (SARVAM_API_KEY সেট করা নেই)"),
    "bad_key": (503, "অ্যাপটা এখন কাজ করছে না। (Sarvam API key ঠিক নেই)"),
    "no_credit": (503, "অ্যাপটা এখন কাজ করছে না। (Sarvam ক্রেডিট শেষ)"),
    "busy": (429, "এখন অনেক চাপ। এক মিনিট পরে আবার চেষ্টা করুন।"),
    "slow": (504, "কাগজটা পড়তে বেশি সময় লাগছে। আবার চেষ্টা করুন।"),
    "unreadable": (422, "কাগজটা পড়া গেল না। আলোতে রেখে, সোজা করে, কাছ থেকে আবার ছবি তুলুন।"),
    "confused": (502, "কাগজটা ঠিকমতো বোঝা গেল না। আবার চেষ্টা করুন।"),
    "bad_file": (415, "এই ফাইলটা খোলা গেল না। ছবি (JPG, PNG) বা PDF দিন।"),
    "locked": (415, "এই PDF-এ পাসওয়ার্ড দেওয়া আছে। পাসওয়ার্ড ছাড়া কপি বা ছবি দিন।"),
    "too_long": (413, "কাগজটা ২০ পাতার বেশি। শুধু দরকারি পাতাগুলো দিন।"),
    "full": (429, "আজকের মতো অ্যাপের সীমা শেষ। কাল আবার চেষ্টা করুন।"),
    "too_big": (413, "ফাইলটা অনেক বড়। ছোট একটা ছবি দিন।"),
    "not_heard": (422, "কথাটা শোনা যায়নি। মাইকের কাছে এসে আবার বলুন।"),
    "down": (502, "সংযোগে সমস্যা হচ্ছে। একটু পরে আবার চেষ্টা করুন।"),
}

NOTHING = re.compile(r"^(?:none|no|নেই|না|কোনো[^।]*(?:নেই|নাই))[।.]?$", re.I)  # "nothing is unclear" isn't worth showing

ONLY_SAYS = _rx(r"^(?!.*(?:কিন্তু|আবার|দুই|আলাদা|মিল|মেলে|অস্পষ্ট|স্পষ্ট|বোঝা|পড়া যা|কাটা|ভুল)).*লেখা আছে[।.]?$")  # that is what the paper says, not what is unclear in it

app = FastAPI(title="Kagoj Bujhi", docs_url=None, redoc_url=None, openapi_url=None)


def _fail(code: str) -> JSONResponse:
    status, message = MESSAGES[code]
    return JSONResponse({"code": code, "message": message}, status_code=status)


@app.exception_handler(PaperError)
def _paper_error(_: Request, e: PaperError):
    return _fail(e.code)


@app.exception_handler(ApiError)
def _api_error(_: Request, e: ApiError):
    # Status only: the body could echo text from someone's paper.
    log.error("Sarvam API returned %s", e.status_code)
    return _fail({401: "bad_key", 403: "bad_key", 402: "no_credit", 429: "busy"}.get(e.status_code, "down"))


@app.exception_handler(httpx.HTTPError)
def _network_error(_: Request, e: httpx.HTTPError):
    log.error("Could not reach Sarvam: %s", type(e).__name__)
    return _fail("down")


# ---------- limits, so a public demo can't drain the credits ----------

_recent: dict[str, deque] = defaultdict(deque)
_day = [0, 0]
_used: dict[str, int] = defaultdict(int)  # today, by visitor
_who: ContextVar[str] = ContextVar("who", default="")
_lock = Lock()


def _address(text: str):
    """The address in "103.4.5.6", "103.4.5.6:51234", "[2001:db8::1]:443" or "::ffff:103.4.5.6"."""
    text = text.strip().strip('"')
    if m := re.fullmatch(r"\[([^\]]+)\](?::\d+)?|([\d.]+):\d+", text):
        text = m[1] or m[2]
    try:
        ip = ipaddress.ip_address(text)
    except ValueError:
        return None
    return getattr(ip, "ipv4_mapped", None) or ip


def _visitor(request: Request) -> str:
    """The visitor's address. X-Forwarded-For counts only if a proxy on a private network, such as
    Hugging Face's, passed the request on. A proxy adds the real address at the end; anything
    before that can be made up by the visitor, so the last public address is used. Railway gives the
    address in X-Real-IP and promises nothing about X-Forwarded-For, so there only X-Real-IP counts."""
    peer = request.client.host if request.client else ""
    ip = _address(peer)
    if ip is None or not ip.is_global:
        header = "x-real-ip" if ON_RAILWAY else "x-forwarded-for"
        chain = ",".join(request.headers.getlist(header)).split(",")
        ip = next((a for a in map(_address, reversed(chain)) if a and a.is_global), ip)
    if ip is None:
        return peer
    # One home or phone gets a whole /64 of IPv6 addresses.
    return str(ipaddress.ip_network((ip, 64), strict=False)) if ip.version == 6 else str(ip)


@app.middleware("http")
async def limit(request: Request, call_next):
    if request.url.path.startswith("/api/"):
        # Turn away a huge upload before it is stored, not after.
        size = request.headers.get("content-length", "0")
        if size.isdigit() and int(size) > MAX_PAPER + 100_000:
            return _fail("too_big")
        now = time.time()
        who = _visitor(request)
        _who.set(who)
        with _lock:
            if len(_recent) > 5000:
                _recent.clear()
            hits = _recent[who]
            while hits and hits[0] < now - 60:
                hits.popleft()
            if len(hits) >= PER_MINUTE:
                return _fail("busy")
            hits.append(now)
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store" if request.url.path.startswith("/api/") else "no-cache"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


def _spend(units: int = 1) -> None:
    """Count work against the day's cap: 1 for a call, 2 for each page read, and
    more for long text, because Sarvam charges speech and translation by the letter."""
    today, who = int(time.time() // 86400), _who.get()
    ip = _address(who.split("/")[0])
    with _lock:
        if _day[0] != today:
            _day[:] = [today, 0]
            _used.clear()
        # Someone running the app on their own computer has no share, only the cap.
        if _day[1] + units > DAILY_CAP or (ip and ip.is_global and _used[who] + units > DAILY_CAP // VISITOR_SHARE):
            raise PaperError("full")
        _day[1] += units
        _used[who] += units


# ---------- sample papers ----------
# Most visitors try the same samples, so their results are paid for once and remembered.
# The page sets X-Sample, but anyone can send that, so it is only a hint: something is
# kept only if the server can tell that it comes from a sample. Nobody's own paper is
# ever kept, and neither is a question someone typed.

_kept: dict[tuple, object] = {}
_busy: dict[tuple, Lock] = {}
_sample_papers: set[tuple[str, ...]] = set()
_WORD = re.compile(r"[a-z0-9\u0980-\u09FF•]+", re.I)
_sample_words = set(_WORD.findall((STATIC / "app.js").read_text(encoding="utf-8")))  # the page's own sentences
CHIPS = {"মোট কত টাকা দিতে হবে?", "সাথে কী কী নিতে হবে?", "সময়মতো না করলে কী হবে?", "এটা কে পাঠিয়েছে?", "কে পাঠিয়েছে?"}  # the page's own questions


def _learn(result: dict) -> None:
    """The words of a sample's card or answer. The page may ask to hear them."""
    for key, value in result.items():
        for it in value if isinstance(value, list) else [result] if key == "text" else [value]:
            if isinstance(it, dict):
                _sample_words.update(_WORD.findall(it.get("text", "")))
                if iso := it.get("date_iso"):
                    _sample_words.update(bangla_digits(part.lstrip("0")) for part in iso.split("-"))


def _from_sample(text: str) -> bool:
    return set(_WORD.findall(text)) <= _sample_words


def _once(request: Request, key: tuple, work, known: bool):
    if not known or request.headers.get("x-sample") != "1":
        return work()
    with _lock:
        turn = _busy.setdefault(key, Lock())
    with turn:  # visitors who open the same sample at once wait for the first one's result
        if key not in _kept:
            result = work()
            with _lock:
                if len(_kept) >= 400:
                    _kept.pop(next(iter(_kept)))
                _kept[key] = result
                _busy.pop(key, None)
        return _kept.get(key) or work()


# ---------- API ----------

def _sniff(data: bytes) -> tuple[str, str]:
    if data.startswith(b"\xff\xd8\xff"):
        return "paper.jpg", "image/jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "paper.png", "image/png"
    if data.startswith(b"%PDF-"):
        return "paper.pdf", "application/pdf"
    raise PaperError("bad_file")


def _read_upload(file: UploadFile, limit_bytes: int) -> bytes:
    data = file.file.read(limit_bytes + 1)
    if len(data) > limit_bytes:
        raise PaperError("too_big")
    return data


@app.post("/api/read")
def read(request: Request, file: UploadFile = File()):
    data = _read_upload(file, MAX_PAPER)
    name, mime = _sniff(data)
    if mime != "application/pdf":
        def photo() -> dict:
            _spend(2)
            return sarvam.read_paper(data, name, mime)

        mark = hashlib.sha256(data).hexdigest()
        paper = _once(request, ("read", mark), photo, mark in SAMPLES)
        if mark in SAMPLES:
            _sample_papers.add(tuple(paper["lines"]))
        return paper

    count = pdf.page_count(data)
    if count > MAX_PAGES:
        raise PaperError("too_long")
    _spend(sarvam.readings(count) * count)
    data = pdf.flat(data)
    with ThreadPoolExecutor(1) as pool:
        images = pool.submit(pdf.page_images, data)
        paper = sarvam.read_paper(data, name, mime, count)
        for page, image in zip(paper["pages"], images.result()):
            if image:
                page["image"] = image
    return _that_fits(paper)


def _that_fits(paper: dict) -> dict:
    """A long PDF can have more text than /api/explain takes. Then its first part is explained, and "cut" is the
    page from which something is left out. It used to be read, paid for and refused, again at each new try."""
    lines, places = paper["lines"], paper["places"]
    keep = min(MAX_LINES, sum(letters <= MAX_LETTERS for letters in accumulate(map(len, lines))))
    if keep == len(lines):
        return paper
    page = next((p["page"] for p in places[keep:] if p), len(paper["pages"]) - 1)
    return {**paper, "lines": lines[:keep], "places": places[:keep], "cut": page + 1,
            "unsure": {n: numbers for n, numbers in paper["unsure"].items() if n <= keep}}


class Paper(BaseModel):
    lines: list[str] = Field(min_length=1, max_length=MAX_LINES)
    unsure: dict[int, list[str]] = Field(default={}, max_length=MAX_LINES)  # as /api/read returned it

    def checked(self) -> list[str]:
        if sum(map(len, self.lines)) > MAX_LETTERS:
            raise PaperError("too_big")
        return self.lines


@app.post("/api/explain")
def explain(request: Request, paper: Paper):
    lines = paper.checked()
    known = tuple(lines) in _sample_papers
    card = _once(request, ("explain", str(paper.unsure), *lines), lambda: _explain(lines, paper.unsure), known)
    if known:
        _learn(card)
    return card


def _explain(lines: list[str], unsure: dict[int, list[str]]) -> dict:
    medicines, hidden, rules = medicine_lines(lines), hidden_lines(lines), scam_rules(lines)
    tests, results = ordered_tests(lines), result_lines(lines)
    raw = dict.fromkeys(("summary", "actions", "deadlines", "amounts", "contacts", "scam_flags", "sender", "unclear"), [])
    raw |= {"readable": True, "topic": "ওষুধের কাগজ" if medicines else "চিঠি"}
    if sum(len(line) for i, line in enumerate(lines, 1) if i not in hidden) >= 25:
        _spend()
        try:
            raw = sarvam.extract_actions(for_model(lines))
        except PaperError as e:
            if e.code != "confused" or not (medicines or rules):  # the warnings below don't need the model
                raise
    # The rules' own words come first: they are clearer than the model's about the same lines.
    ruled = {n for f in rules for n in f["lines"]}
    raw["scam_flags"] = rules + [f for f in vetted(real_flags(raw["scam_flags"], lines), set()) if not set(f["lines"]) <= ruled]
    # The tests to get done are the app's own item, so the model's version of it isn't needed.
    raw["actions"] = get_tests(lines, tests) + show_doctor(lines, results) + [a for a in raw["actions"] if not a["lines"] or not set(a["lines"]) <= set(tests)]
    # What was postponed is not a date to keep, and "no date is given" isn't one either.
    gone = called_off(lines)
    raw["deadlines"] = with_a_date([d for d in raw["deadlines"] if d.get("date_iso") not in gone], lines)
    raw["actions"] = pay_once(raw["actions"], lines)
    raw["summary"] = without_made_up_ifs(raw["summary"], lines)
    if not raw["scam_flags"] and not medicines:
        raw["amounts"] = forgotten_amounts(raw, lines, hidden)
    card = {key: ground(without_diagnosis(not_done_yet(vetted(raw[key], hidden), lines, tests), lines, results), lines, unsure, hidden)
            for key in ("summary", "actions", "deadlines", "amounts", "contacts")}
    card["deadlines"] = in_days(card["deadlines"])
    card["scam_flags"] = ground(raw["scam_flags"], lines, unsure, hidden)
    card["sender"] = ground(vetted(raw["sender"][:1], hidden), lines, unsure, hidden)

    card["medicines"] = _as_written(MEDICINE_ADVICE, medicines, lines) if medicines else None

    # A warning is worth showing even if the rest of the card is bad.
    if not card["scam_flags"] and not medicines and not (raw["readable"] and card["summary"]):
        raise PaperError("unreadable")

    card["other_dates"] = other_dates(lines, {d["date_iso"] for d in card["deadlines"]}, unsure)
    card["topic"] = without_unsafe(raw["topic"]) or "চিঠি"
    card["unclear"] = [t for t in (tidy(without_unsafe(t)) for t in raw["unclear"]) if t and not NOTHING.search(t) and not ONLY_SAYS.search(t)]
    return card


def _as_written(text: str, ids: list[int], lines: list[str]) -> dict:
    """The app's own words above lines of the paper, which are shown but not explained."""
    return {"text": text, "sources": [{"n": i, "text": lines[i - 1]} for i in ids], "check": False, "as_is": True}


class Question(Paper):
    question: str = Field(min_length=1, max_length=500)
    suspicious: list[int] = Field(default=[], max_length=200)  # the lines behind the card's scam warnings


@app.post("/api/ask")
def ask(request: Request, q: Question):
    lines = q.checked()
    known = tuple(lines) in _sample_papers and q.question in CHIPS
    reply = _once(request, ("ask", q.question, str(q.unsure), str(q.suspicious), *lines), lambda: _ask(lines, q), known)
    if known:
        _learn(reply)
    return reply


def _today() -> date:
    return dhaka_today()


def _ask(lines: list[str], q: Question) -> dict:
    """The answer, with the paper's own lines under it."""
    reply = _answer(in_that_month(lines, q.question, _today()), q)
    return {**reply, "sources": [{**s, "text": lines[s["n"] - 1]} for s in reply["sources"]]}


def _answer(lines: list[str], q: Question) -> dict:
    # Three questions the model must not answer: how to take a medicine, whether a paper is genuine, and what a test result means.
    medicines, hidden = medicine_lines(lines), hidden_lines(lines)
    if asks_dose(q.question, bool(medicines)):
        return {"found": False, **_as_written(NO_DOSE, medicines, lines)}
    if asks_if_real(q.question):
        return {"found": False, **_as_written(CANT_VOUCH, [], lines)}
    if asks_meaning(q.question, results := result_lines(lines)):
        return {"found": False, **_as_written(ASK_DOCTOR, results, lines)}
    scam = sorted({n for f in scam_rules(lines) for n in f["lines"]} | {n for n in q.suspicious if 1 <= n <= len(lines)})
    stop = {"found": True, **_as_written(SCAM_STOP, scam, lines), "warned": True}
    if scam and asks_to_act(q.question):
        return stop
    day, tests = asked_day(q.question, for_model(lines, asked=True), _today()), ordered_tests(lines)

    def closed(reply: dict, told: list[Told]) -> dict:
        return _with_closing(reply, [*told, *late_price(q.question, reply["text"], lines, day, q.unsure), *lost_by_then(q.question, reply, lines, day, q.unsure)], lines)
    for last_try in (False, True):  # a wrong number is usually a slip, so ask once more
        _spend()
        raw = sarvam.answer_from_paper(day.lines, q.question, day.notes)
        said = vetted([{"text": without_odd_no(q.question, day.plainly(day.with_today(raw["answer"]))), "lines": raw["lines"]}], hidden)
        torn = raw.get("agrees") is False and asks_yes_or_no(q.question)  # it says the opposite of its own reasoning
        said = without_diagnosis(not_done_yet(said, lines, tests, q.question), lines, results, SHOW_DOCTOR) or [{"text": "", "lines": []}]
        if raw["found"] and not scam:
            said[0]["text"], turned = by_the_last_day(q.question, right_half(q.question, said[0]["text"], lines), lines, day, _today(), q.unsure, hidden | set(medicines))
            if turned:
                told = about_hours(q.question, lines, day, _today(), turned.lines, q.unsure, hidden | set(medicines)) or [turned]
                return closed(_by_the_clock(told[0], lines), told[1:])
        grounded = ground(said, lines, q.unsure, hidden, asked=True) if raw["found"] else []
        cited = [s["n"] for s in grounded[0]["sources"]] if grounded else []
        torn = torn and not (last_try and plainly_no(said[0]["text"], [lines[n - 1] for n in cited]))
        told = [] if scam else about_hours(q.question, lines, day, _today(), cited, q.unsure, hidden | set(medicines))
        if told and (not cited or told[0].lines[0] in cited):  # a day or an hour is compared here, not by the model
            kept = told[0].fits(q.question, said[0]["text"], cited) if grounded else None
            again = kept and ground([{**said[0], "text": told[0].without_asked(kept)}], lines, q.unsure, hidden, asked=True)
            if again and not again[0]["check"] and not torn and not _off(kept, q.question, day, lines):
                reply = {"found": True, **grounded[0], "text": ground([{**said[0], "text": kept}], lines, q.unsure, hidden, asked=True)[0]["text"], "check": False}
            else:
                reply = _by_the_clock(told[0], lines)
            return closed(reply, [*told[1:], *other_way(told[0], reply, lines, hidden)])
        if day.notes and grounded:
            if (right := day.without_wrong_no(q.question, said[0]["text"], [s["text"] for s in grounded[0]["sources"]])) != said[0]["text"]:
                said[0]["text"] = right
                grounded = ground(said, lines, q.unsure, hidden, asked=True)
        if grounded and grounded[0]["check"]:
            text, cited_lines = said[0]["text"], [s["text"] for s in grounded[0]["sources"]]
            compared = raw.get("agrees") and not against_the_days(q.question, text, cited_lines, day, _today())
            text = without_question(q.question, text, day, _today()) if compared else day.without_repeat(text, cited_lines)
            text = without_own_number(q.question, text) if raw.get("agrees") else text
            text, parts = without_sums(without_worked_out(text, cited_lines), [s["n"] for s in grounded[0]["sources"]], lines, day)
            again = ground([{**said[0], "text": text}], lines, q.unsure, hidden, asked=True)
            grounded[0]["check"] = not again or again[0]["check"]
            if not grounded[0]["check"] and not {*parts} & hidden:  # the lines behind "18,000 is left"
                grounded[0]["sources"] = sorted([*grounded[0]["sources"], *({"n": n, "text": lines[n - 1]} for n in parts)], key=lambda s: s["n"])
        if last_try and grounded and grounded[0]["check"] and (part := day.founded(grounded[0]["text"], [s["text"] for s in grounded[0]["sources"]])):
            grounded = ground([{**said[0], "text": part}], lines, q.unsure, hidden, asked=True)
        if grounded and (torn or needs_counting(q.question, grounded[0]["text"], [s["text"] for s in grounded[0]["sources"]], day, _today()) or _off(grounded[0]["text"], q.question, day, lines)):
            grounded[0]["check"] = True
        if grounded and not scam and (instead := yes_outside(q.question, grounded[0]["text"], [s["n"] for s in grounded[0]["sources"]], lines, day, _today(), q.unsure)):
            if last_try:
                return closed(_by_the_clock(instead, lines), [])
            grounded[0]["check"] = True
        # "It doesn't say" is sometimes wrong, so it is worth a second try. (Asked 30 times about things
        # that really weren't in the paper, the model never made up an answer.)
        # A space before the last danda means the end was cut off with a line number.
        if grounded and not grounded[0]["check"] and not grounded[0]["text"].endswith(" ।"):
            break
    # "What do I do now?" about a scam: the model answers "install their app and pay".
    if grounded and {s["n"] for s in grounded[0]["sources"]} & set(scam):
        return stop
    if not grounded and (way := only_way(q.question, lines)):
        return {"found": True, **_as_written(*way, lines), "as_is": False}
    if not grounded:
        # Never pass on an answer that points to no line in the paper.
        text = without_contact(tidy(said[0]["text"], lines), lines)
        if medicines:  # the model didn't see those lines, so it can't say what the paper leaves out
            text = "এটা আমি কাগজে খুঁজে পাইনি। ওষুধের কথা হলে ফার্মেসিতে বা ডাক্তারকে জিজ্ঞেস করুন।"
        elif raw["found"] or not text or not numbers_match(text, lines) or odd_phone(text):
            text = "এই কথাটা কাগজে লেখা নেই।"
        return {"found": False, "text": text, "sources": [], "check": False}
    if scam:
        return {"found": True, **grounded[0], "text": as_their_claim(grounded[0]["text"]), "warned": True}
    if told and told[0].beats(grounded[0]["text"], [s["text"] for s in grounded[0]["sources"]]):
        return closed(_by_the_clock(told[0], lines), [])
    return closed({"found": True, **grounded[0]}, told)


def _off(answer: str, question: str, day: AskedDay, lines: list[str]) -> bool:
    """A price for another day, a wrong day of the week, or the day or hour in the question given out as the paper's own."""
    return day.wrong_step(answer) or day.wrong_day(answer) or wrong_weekday(answer, lines, _today()) or wrong_limit(question, answer, lines, day, _today())


def _by_the_clock(told: Told, lines: list[str]) -> dict:
    return {"found": True, **_as_written(told.text, told.lines, lines), "check": told.check, "as_is": False}


def _with_closing(reply: dict, told: list[Told | Also], lines: list[str]) -> dict:
    """The model answered from another line, or the paper is about something being closed. The counter isn't open then either."""
    for t in told if not re.match(r"না(?![\u0980-\u09FF])", reply["text"]) else []:  # one "no" is enough
        shown = {s["n"] for s in reply["sources"]}
        reply = {**reply, "text": f"{reply['text']} তবে {t.text}", "sources": [*reply["sources"], *({"n": n, "text": lines[n - 1]} for n in t.lines if n not in shown)],
                 "check": reply["check"] or t.check}
    return reply


class English(BaseModel):
    texts: list[str] = Field(min_length=1, max_length=40)


@app.post("/api/bangla")
def bangla(request: Request, english: English):
    """Bangla for English lines of the paper, when someone opens them. Translating
    every line up front would cost more than the rest of the work together."""
    known = {line for paper in _sample_papers for line in paper}
    return _once(request, ("bangla", *english.texts), lambda: _bangla(english), set(english.texts) <= known)


def _bangla(english: English) -> dict:
    _spend(1 + sum(len(t[:2000]) for t in english.texts) // 400)

    def one(text: str) -> str | None:
        if not may_translate(text):
            return None
        try:
            return sarvam.to_bangla(text)
        except (ApiError, httpx.HTTPError):
            return None  # the original line is still shown

    with ThreadPoolExecutor(6) as pool:
        return {"texts": list(pool.map(one, english.texts))}


@app.post("/api/hear")
def hear(file: UploadFile = File()):
    data = _read_upload(file, MAX_AUDIO)
    if not data:
        raise PaperError("not_heard")
    _spend()
    # Safari records MP4, Firefox Ogg, other browsers WebM.
    kind = "mp4" if data[4:8] == b"ftyp" else "ogg" if data[:4] == b"OggS" else "webm"
    text = sarvam.hear(data, f"question.{kind}", f"audio/{kind}")
    if not text:
        raise PaperError("not_heard")
    return {"text": text[:500]}


class Speech(BaseModel):
    text: str = Field(min_length=1, max_length=4000)


@app.post("/api/speak")
def speak(request: Request, s: Speech):
    def work() -> bytes:
        _spend(1 + len(s.text) // 400)
        return sarvam.speak(s.text)

    return Response(_once(request, ("speak", s.text), work, _from_sample(s.text)), media_type="audio/mpeg")


app.mount("/", StaticFiles(directory=STATIC, html=True))
