"""Everything done to a paper's text without calling a model: splitting it into
numbered lines, masking private numbers, and checking claims against the lines."""

import html
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from difflib import SequenceMatcher

# Bangla and Hindi digits; the model sometimes slips into the second.
BN_DIGITS = str.maketrans("০১২৩৪৫৬৭৮৯०१२३४५६७८९", "0123456789" * 2)
_BANGLA_DIGITS = str.maketrans("0123456789", "০১২৩৪৫৬৭৮৯")


def nfc(text: str) -> str:
    """Letters such as য় can be stored in two ways. Use one, or a search misses the other."""
    return unicodedata.normalize("NFC", text)


def _rx(pattern: str, flags: int = 0) -> re.Pattern:
    return re.compile(nfc(pattern), flags)


class PaperError(Exception):
    """A problem the user can act on. `code` picks the Bangla message."""

    def __init__(self, code: str):
        self.code = code


# ---------- lines ----------

# A real tag, not "age <18 or >60".
_TAG = re.compile(r"<!--.*?-->|</?[a-z][a-z0-9]*(?:\s+[\w-]+\s*=[^<>]*|\s*/?)>", re.I | re.S)


def clean(text: str) -> str:
    text = re.sub(r"<br\s*/?>", " ", nfc(text), flags=re.I)
    text = html.unescape(_TAG.sub(" ", text))
    text = re.sub(r"^[#>*\s]+|[*]{2}", "", text)
    # A number read half in Bangla and half in English digits: ১,৫৪2 -> ১,৫৪২.
    text = re.sub(r"[\d,./-]*[০-৯][\d,./-]*", lambda m: m[0].translate(_BANGLA_DIGITS), text)
    return re.sub(r"\s+", " ", text).strip(" |")


_LIST_ITEM = re.compile(r"\s*(?:[-•*]|[\d০-৯]{1,2}[.)।])\s")


_TITLE_END = _rx(r"(?:\b(?:md|mr|mrs|ms|mst|dr|govt)|মো|ডা)\.\s*$", re.I)  # "pay it to Md." isn't the end of a sentence


# A danda, ? or !, a full stop after a real word ("Tk." and "No." don't count), or one after a year or an amount
# ("...on 17 January 2027. New dates..."), but not after the number of a list.
_SENTENCE_END = re.compile(r"(?<=[।?!])\s+|(?<=[a-z]{3}\.)(?<!\bGovt\.)\s+(?=[A-Z])|(?<=\b(?:it|us|up|so)\.)\s+(?=[A-Z])|(?<=\d{3}\.)\s+(?=[A-Z])")


def _unwrap(rows: list[str]) -> list[str]:
    """Join rows that were only broken by the paper's edge. A long row with no
    sentence end carries on; short rows ("Name: ...") stay separate."""
    out: list[str] = []
    carries_on = False
    for row in rows:
        cells = row.lstrip().startswith("|")
        if carries_on and row.strip() and not cells and not _LIST_ITEM.match(row):
            out[-1] = out[-1].rstrip() + " " + row.strip()
        else:
            out.append(row)
        carries_on = not cells and len(row.strip()) >= 45 and (not re.search(r"[।.?!]\s*$", row) or bool(_TITLE_END.search(row)))
    return out


def _table_row(cells: list[str]) -> str:
    return " | ".join(c for c in map(clean, cells) if c)


def block_to_lines(text: str) -> list[str]:
    """One OCR block -> short lines, so each quoted source is precise."""
    lines: list[str] = []
    if "<table" in text.lower():
        for part in re.split(r"(<table.*?(?:</table>|\Z))", text, flags=re.I | re.S):
            if not part.lower().startswith("<table"):
                lines += block_to_lines(part)
                continue
            # The closing tags may be missing if the reading was cut off.
            for row in re.findall(r"<tr[^>]*>(.*?)(?=<tr|</tr|</table|\Z)", part, flags=re.I | re.S):
                lines.append(_table_row(re.findall(r"<t[dh]\b[^>]*>(.*?)(?=<t[dh]\b|</t[dh]\b|\Z)", row, flags=re.I | re.S)))
        return [line for line in lines if line]
    for raw in _unwrap(re.sub(r"<br\s*/?>|</p>", "\n", text, flags=re.I).split("\n")):
        if raw.lstrip().startswith("|"):  # a Markdown table, without the |---|---| under its header
            if not re.fullmatch(r"[\s|:-]+", raw):
                lines.append(_table_row(raw.strip().strip("|").split("|")))
            continue
        lines += map(clean, _SENTENCE_END.split(raw))
    return [line for line in lines if line]


def with_headings(lines: list[str]) -> list[str]:
    """In a wide table each cell gets its heading. For the model and the checks only: the
    model mixes up columns if the headings are a line away."""
    out, heads = [], []
    for line in lines:
        cells = line.split(" | ")
        if len(cells) < 3:
            heads = []
        elif not re.search(r"\d", line):
            heads = cells
        elif len(heads) == len(cells):
            line = " | ".join(f"{h}: {c}" for h, c in zip(heads, cells))
        out.append(line)
    return out


# ---------- masking ----------

_PHONE = re.compile(r"^(?:88)?0(?:1[3-9]\d{8}|9\d{9}|[2-8]\d{7,9})$")
_DATE = re.compile(r"^(?:\d{1,2}[- ]\d{1,2}[- ]\d{4}|\d{4}-\d{1,2}-\d{1,2})$")
_RUN = re.compile(r"\+?\d(?:-?\d)+")
_CARD = re.compile(r"\b(?:\d{4}(?: \d{4}){3,4}|\d{4} \d{4} \d{4} \d{2,3}|3[47]\d\d \d{6} \d{5})\b")
_NEAR_ID = _rx(
    r"(?<![a-z])((?:a/?c(?:c|ct)?(?![a-z])|account|nid(?![a-z])|national id|smart id|voter|passport|card|হিসাব|একাউন্ট|অ্যাকাউন্ট|এনআইডি|পরিচয়পত্র|ভোটার|কার্ড|পাসপোর্ট)"
    r"[^\d\n]{0,25})(\d{2,}(?:[./-]\d{2,}){2,}|\d(?:[- ]?\d){5,})", re.I)
_DATE_INSIDE = re.compile(r"(?<![\d./-])(?:(?:0?[1-9]|[12]\d|3[01])([./-])(?:0?[1-9]|1[0-2])\1(?:(?:19|20)\d\d|\d\d)"
                          r"|(?:19|20)\d\d([./-])(?:0?[1-9]|1[0-2])\2(?:0?[1-9]|[12]\d|3[01]))(?![\d-]|[./]\d)")
_MONEY = re.compile(r"\b(?:tk|taka|bdt)\b|৳|টাকা", re.I)
_NUMBER_WORD = re.compile(r"\bno\b|number|নং|নম্বর|নাম্বার", re.I)
_PASSPORT = _rx(r"(?:passport|পাসপোর্ট)[^\d\n]{0,25}?(?<![a-z])([a-z]{1,2}[- ]?\d{6,8})(?!\d)", re.I)  # BX0123456
_LICENCE = re.compile(r"(?<![A-Za-z\d])([A-Z]{2}\d{7}[A-Z]{1,2}\d{4,6})(?!\d)")  # a driving licence: DK0012345C00001
_YEARS = re.compile(r"(?:19|20)\d\d\s?[-/]\s?(?:19|20)\d\d")
_SENT_THERE = _rx(r"\b(?:send|pay|transfer|deposit)\b|পাঠ[াি]|জমা|পেমেন্ট|দিন(?![\u0980-\u09FF])", re.I)
# A PIN, OTP or password that is printed on the paper itself.
_SECRET_VALUE = _rx(r"(?:\b(?:pin|otp|cvv)\b|পিন|ওটিপি)(?:\s*(?:code|number|no\.?|কোড|নম্বর|নাম্বার|নং))?\s*(?:is\b|হলো|হচ্ছে|[:=ঃ|–-])\s*(\d(?:[- ]?\d){2,7})(?!\d)"
                    r"|(?:\bpassword|পাসওয়ার্ড)\s*(?:is\b|হলো|হচ্ছে|[:=ঃ|–-])\s*(\S{4,})"
                    r"|\bpass\s*[:=]\s*((?=\S*\d)(?=\S*[a-z])\S{4,})"
                    # "bKash PIN 12345", with nothing between. Not "OTP 5 মিনিট".
                    r"|(?:\b(?:pin|otp|cvv)\b|পিন|ওটিপি)(?:\s*(?:code|কোড))?\s+(\d{3,8})(?![\d,.]|\s*(?:টাকা|tk\b|taka|মিনিট|minutes?|বার|times?|দিন|days?))", re.I)


# Next to these words, 01... is a phone number even if a digit was read wrong.
_PHONE_WORD = _rx(r"phone|mobile|call|contact|helpline|bkash|nagad|rocket"
                  r"|ফোন|মোবাইল|যোগাযোগ|হেল্পলাইন|বিকাশ|নগদ|রকেট", re.I)


def private_spans(line: str) -> list[tuple[int, int]]:
    """Where a line has an account, card or ID number. Phone numbers don't
    count: the reader needs them."""
    ascii_line = line.translate(BN_DIGITS)  # same length, so spans map back
    ascii_line = _DATE_INSIDE.sub(lambda m: "/" * len(m[0]), ascii_line)
    spans = []
    for m in _NEAR_ID.finditer(ascii_line):
        # "Account balance Tk 12500000" is an amount, but "Account No 12345678" never is.
        money = _MONEY.search(m[1]) or re.match(r"\s*(?:taka\b|টাকা|/-)", ascii_line[m.end():], re.I)
        named = _NUMBER_WORD.search(m[1])
        if money and not named:
            continue
        phone = _PHONE_WORD.search(m[1])
        if m[2].startswith("01"):
            # "Account No 01712345678" is an account, unless it is a wallet or a number to send money to.
            near = ascii_line[max(0, m.start() - 30):m.end() + 30]
            phone = _PHONE_WORD.search(near) or _SENT_THERE.search(near)
        spans.append((m.start(2), m.end(2), 6 if named and not money else 8, not phone))
    spans += [(m.start(), m.end(), 9, False) for m in _CARD.finditer(ascii_line)]
    spans += [(m.start(), m.end(), 9, False) for m in _RUN.finditer(ascii_line)]
    out: list[tuple[int, int]] = []
    for start, end, floor, is_id in sorted(spans, key=lambda s: (s[0], -s[1])):
        raw = ascii_line[start:end]
        digits = re.sub(r"\D", "", raw)
        if re.search(r"880[- ]$", ascii_line[:start]) and re.fullmatch(r"1[3-9]\d{8}", digits):
            digits = "0" + digits  # +880 1712-345678
        phone = _PHONE.match(digits) or (digits.startswith("01") and len(digits) <= 13 and _PHONE_WORD.search(line))
        if is_id:
            phone = None  # an account or ID number can look like a phone number
        if len(digits) >= floor and not _DATE.match(raw) and not _YEARS.fullmatch(raw) and not phone and (not out or start >= out[-1][1]):
            out.append((start, end))
    secrets = [m.span(m.lastindex) for p in (_SECRET_VALUE, _PASSPORT, _LICENCE) for m in p.finditer(ascii_line)]
    return sorted([s for s in out if not any(a < s[1] and s[0] < b for a, b in secrets)] + secrets)


def private_in(rows: list[str], n: int) -> list[tuple[int, int]]:
    """Where row n has a private number, also when the word that says so is a row away:
    "Passport No:" on the row before, or at the top of the column."""
    row, spans = rows[n], []
    cells = row.split(" | ")
    if len(cells) > 1:
        top = n
        while top and " | " in rows[top - 1] and re.search(r"\d", rows[top].translate(BN_DIGITS)):
            top -= 1
        heads = rows[top].split(" | ")
        if top < n and not re.search(r"\d", rows[top].translate(BN_DIGITS)):
            # An empty cell was dropped, so the columns don't line up: look at every heading.
            pairs = [[h] for h in heads] if len(heads) == len(cells) else [[h for h in heads if not _PHONE_WORD.search(h) and not _MONEY.search(h)]] * len(cells)
            at = 0
            for cell, over in zip(cells, pairs):
                if len(heads) != len(cells) and _PHONE.match(re.sub(r"\D", "", cell.translate(BN_DIGITS))):
                    over = []
                for head in over:
                    spans += [(at + max(0, a - len(head) - 2), at + b - len(head) - 2) for a, b in private_spans(f"{head}: {cell}") if b > len(head) + 2]
                at += len(cell) + 3
    elif n and " | " not in rows[n - 1]:
        # Two spaces, so that a number at the end of that row doesn't run into this one.
        skip = len(rows[n - 1]) + 2
        spans = [(max(0, a - skip), b - skip) for a, b in private_spans(f"{rows[n - 1]}  {row}") if b > skip]
    out: list[tuple[int, int]] = []
    for a, b in sorted({*spans, *private_spans(row)}, key=lambda s: (s[0], -s[1])):
        if not out or a >= out[-1][1]:
            out.append((a, b))
    return out


def mask_private(line: str) -> str:
    """Replace private numbers, keeping the last 4 digits of a long one."""
    return mask_rows([line])[0]


def mask_rows(rows: list[str]) -> list[str]:
    """The same for the lines of one page. Runs right after reading, so the language
    model never gets the full numbers."""
    rows = [nfc(row) for row in rows]
    return [_masked(row, private_in(rows, n)) for n, row in enumerate(rows)]


def _masked(line: str, spans: list[tuple[int, int]]) -> str:
    for start, end in reversed(spans):
        raw = line[start:end]
        digits = re.sub(r"\D", "", raw)
        # The last 4 of a PIN or a 6-digit number would give away most of it.
        shown = digits[-4:] if len(re.sub(r"[\W_]", "", raw)) >= 8 and len(digits) >= 7 else ""
        line = line[:start] + "••••" + shown + line[end:]
    return line


# ---------- the model's labelled lines ----------

# LABEL, then line numbers in [ ] and maybe a date, in any order, then a colon.
_HEAD = r"((?:\[[^\]]*\]|\d{4}-\d\d-\d\d|none|null|[\s,;*_`()-])*)"
_ROW = re.compile(rf"^[\W_]*([A-Z]+)(?:_[A-Z]+)?{_HEAD}:[\s*`]*(.*)$")
_ISO = re.compile(r"\d{4}-\d\d-\d\d")
_ISO_RANGE = re.compile(r"(\d{4}-\d\d-\d\d)[^:\[\]।]{0,20}?\s*:?\s*(?:থেকে|হতে|\bto\b|–|-)\s*(\d{4}-\d\d-\d\d)([^:\[\]।]{0,20}?(?::\s*)?পর্যন্ত)?")
_FIELDS = {"SENDER": "sender", "SUMMARY": "summary", "ACTION": "actions", "ACTIONS": "actions",
           "DEADLINE": "deadlines", "DEADLINES": "deadlines", "AMOUNT": "amounts", "AMOUNTS": "amounts",
           "CONTACT": "contacts", "CONTACTS": "contacts", "SCAM": "scam_flags"}


def _cited(head: str) -> list[int]:
    ids: list[int] = []
    inside = _ISO.sub(" ", " ".join(re.findall(r"\[([^\]]*)\]", head)).translate(BN_DIGITS))
    for a, b in re.findall(r"(\d+)(?:\s*[-–]\s*(\d+))?", inside):
        ids += range(int(a), min(int(b or a), int(a) + 30) + 1)
    return ids


def _iso_day(iso: str) -> str:
    try:
        return _bn_day(date.fromisoformat(iso))
    except ValueError:
        return iso


def parse_card(reply: str) -> dict | None:
    """The labelled reply -> a card, or None if it was cut off or has no summary."""
    card: dict = {field: [] for field in _FIELDS.values()}
    card.update(readable=True, topic="", unclear=[])
    ended = False
    for row in reply.splitlines():
        if row.strip(" *`.") == "END":
            ended = True
            break
        # "2026-12-27 থেকে 2027-01-07": the last day is the deadline.
        row, first = _ISO.sub(lambda d: d[0].translate(BN_DIGITS), row.strip()), None
        if stretch := _ISO_RANGE.search(row):
            first, row = stretch[1] if stretch[3] else None, f"{row[:stretch.start()]}{stretch[2]}{':' * (':' in (stretch[3] or ''))}{row[stretch.end():]}"
        m = _ROW.match(row)
        if not m or not m[3].strip():
            continue
        label, text = m[1], m[3].strip()
        if label == "READABLE":
            card["readable"] = re.split(r"[\s.,;।]", text.lower())[0] not in ("no", "না")
        elif label == "TOPIC":
            card["topic"] = text
        elif label == "UNCLEAR":
            card["unclear"].append(text)
        elif label in _FIELDS:
            item = {"text": text, "lines": _cited(m[2])}
            if _FIELDS[label] == "deadlines":
                # The date should be before the colon, but it sometimes comes after it.
                late = re.match(r"(\d{4}-\d\d-\d\d|none|null)\b\s*[:,–-]?\s*(.*)", text)
                before = _ISO.search(m[2]) or re.search(r"none|null", m[2])
                when = before[0] if before else late and late[1]
                item["text"] = (late[2] if late else text) or "শেষ দিন"
                item["date_iso"] = when if when not in ("none", "null") else None
                if first and item["date_iso"]:  # "from 27 to 28 December there is no water"
                    item["text"] = f"{_iso_day(first)} থেকে {_iso_day(item['date_iso'])} পর্যন্ত {item['text']}".removesuffix(" শেষ দিন")
            card[_FIELDS[label]].append(item)
    # A summary that cites no line can't be checked, so it is worth asking again.
    cited = any(item["lines"] for item in card["summary"])
    complete = ended and card["topic"] and (cited or not card["readable"])
    card["summary"], card["actions"] = card["summary"][:5], card["actions"][:10]
    return card if complete else None


# The prompt asks for FOUND or MISSING. (It used to ask for YES or NO, and the model took NO as the
# answer to "can I pay on the 5th?".) The model also starts with হ্যাঁ or না, or with "লাইন 18
# অনুযায়ী", or puts the line numbers last. Each still cites lines, so it can be checked.
_REPLY = _rx(rf"^\W*(found|missing|yes|no|হ্যাঁ|হ্যা|হাঁ|জি|জ্বি|না){_HEAD}:\s*(.+)$", re.I)
_THINK = re.compile(r"^\W*THINK\b(?:(?s:.*?)(?=\b(?:FOUND|MISSING)\s*[\[:])|[^\n]*)", re.I)
_VERDICT = re.compile(r"=>\s*(yes|no)\b(?!\s*t)", re.I)
_SAID = _rx(r"^\W*(হ্যাঁ|হ্যা|জি|না)(?![\u0980-\u09FF])(?!\s+[\u0980-\u09FF]+লে(?![\u0980-\u09FF]))")  # not "না গেলে": "if you don't go"
_REPLY_BY_LINE = _rx(r"^\W*লাইন\s*(?:নম্বর\s*)?([\d০-৯]+(?:\s*(?:,|-|ও|এবং)\s*[\d০-৯]+)*)\s*(?:নম্বর\s*)?(?:অনুযায়ী|অনুসারে)[\s,:]*(.+)$")
_REPLY_CITED_LAST = re.compile(r"^(.+?)\s*\[([\d০-৯,\s–-]+)\]\s*[।.]?$")
_NOT_THERE = _rx(r"(?:লেখা|উল্লেখ|বলা|দেওয়া|তথ্য)[^।]{0,12}(?:নেই|নাই|হয়নি)|পাওয়া যায়নি|খুঁজে পাইনি")


def not_there(text: str) -> bool:
    """ "No date is given"."""
    return bool(_NOT_THERE.search(nfc(text)))


_ENDS_LAST_DAY = _rx(r"(?:শেষ|শেষের)\s*(?:দিন|তারিখ|সময়)\s*[।.]?$")
_NO_DATE = _rx(r"(?:তারিখ|সময়|দিন)[^।]{0,12}(?:নেই|নাই)(?![\u0980-\u09FF])")


_LAST_DAY_OF_LOSS = _rx(r"^(?:(?:টাকা|বিল|কিস্তি|প্রিমিয়াম)\s+(?:জমা\s+)?(?:না দিলে|পরিশোধ না করলে)\s+)?(.*?(?:বাতিল|বিচ্ছিন্ন|বন্ধ))\s+(?:হয়ে\s+যাওয়ার|হওয়ার)\s+শেষ\s+(দিন|তারিখ|সময়)\s*[।.]?$")
_LAST_DAY_OF_CUTTING = _rx(r"^((?:.*\s)?(?:লাইন|সংযোগ|কানেকশন)\s+(?:কাটার|কেটে\s+দেওয়ার|কেটে\s+যাওয়ার|বিচ্ছিন্ন\s+করার|বিচ্ছিন্ন\s+হওয়ার|বন্ধ\s+করার))\s+শেষ\s+(দিন|তারিখ|সময়)\s*[।.]?$")
_TO_PAY = _rx(r"টাকা|বিল(?![ম\u09CD])|পরিশোধ|বকেয়া|প্রিমিয়াম|কিস্তি|\bpa(?:y|id|yments?)\b|premium|\btk\b|taka|dues?\b|arrears?", re.I)


_DAY_FOR = [("হাজির হওয়ার দিন", _rx(r"হাজির|উপস্থিত|\bappear|\battend", re.I)), ("শুনানির দিন", _rx(r"শুনানি|\bhearing\b", re.I))]


def _bare_days(d: dict, lines: list[str]) -> list[dict]:
    """The model gave a court date as "২০/১২/২০২৬, ২১/০১/২০২৭": two dates, no words, and one of them the day
    the letter was written. One entry for each real date in it."""
    out, gone = [], called_off(lines)
    said = {(m, day) for _, m, day in (when[1:] for when in _scan_dates(d["text"])[0])}
    for n in (n for n in d.get("lines", []) if 1 <= n <= len(lines)):
        last = {end for _, end, _ in _spans_of_time(lines[n - 1])}
        for y, m, day, _ in _named_days(lines[n - 1]):
            if y and (m, day) in said and (when := date(y, m, day)).isoformat() not in gone:
                what = next((w for w, words in _DAY_FOR if words.search(nfc(lines[n - 1]))), "কাগজে লেখা দিন")
                out.append({"text": "শেষ দিন" if when in last else what, "lines": [n], "date_iso": when.isoformat()})
    return out


# "It must be valid until at least 20 November 2027": the model called that the day the passport expires, 7 times out of 8.
_MUST_BE_VALID = _rx(r"\b(?:must|should|shall|needs? to|has to|have to)\s+(?:be|remain|stay)\s+valid\b|\bvalid\b[^.]{0,30}\bat least\b"
                     r"|(?:মেয়াদ|বৈধ)[^।]{0,60}থাকতে হবে|(?:অন্তত|কমপক্ষে)[^।]{0,60}(?:মেয়াদ|বৈধ)", re.I)
_VALID_LABEL = _rx(r"^(.*?)\s*(?:মেয়াদ|বৈধতা|বৈধ)(?![\u0980-\u09FF])")


def with_a_date(deadlines: list[dict], lines: list[str]) -> list[dict]:
    """Without the entries that give no date: "last day", "there is no exact date". "Within 30 days" stays."""
    out, listed = [], []
    for d in deadlines:
        dates, rest = _scan_dates(str(d.get("text") or ""))
        listed += _bare_days(d, lines) if dates and not d.get("date_iso") and not re.search(r"[^\W\d_]", rest) else [d]
    for d in listed:
        text = nfc(str(d.get("text") or "")).strip()
        cited = [nfc(lines[n - 1]) for n in d.get("lines", []) if 1 <= n <= len(lines)]
        # "The last day of the policy being cancelled" says nothing useful. (Of the water being off, it does.)
        if (loss := _LAST_DAY_OF_LOSS.match(text)) and not any(map(_is_stop, cited)):
            pay = any(map(_TO_PAY.search, cited))
            text = nfc(f"{loss[1]} হওয়ার {'আগে টাকা দেওয়ার' if pay else 'আগের'} শেষ {loss[2]}")
            d = {**d, "text": text}
        elif (cut := _LAST_DAY_OF_CUTTING.match(text)) and any(map(_IF_NOT_DONE.search, cited)):  # nor "the last day of cutting the line"
            text = nfc(f"{cut[1]} {'আগে টাকা দেওয়ার' if any(map(_TO_PAY.search, cited)) else 'আগের'} শেষ {cut[2]}")
            d = {**d, "text": text}
        if d.get("date_iso") and (of := _VALID_LABEL.match(text)) and nfc("থাকতে হবে") not in text and any(map(_MUST_BE_VALID.search, cited)):
            text = nfc(f"{of[1]} মেয়াদ অন্তত এই দিন পর্যন্ত থাকতে হবে" if of[1].endswith("র") else f"{of[1]} অন্তত এই দিন পর্যন্ত বৈধ থাকতে হবে").strip()
            d = {**d, "text": text}
        half = text.startswith(nfc("পর্যন্ত"))  # "until, there is no water"
        if not d.get("date_iso") and (half or not_there(text) or _NO_DATE.search(text) or _ENDS_LAST_DAY.search(text) and nfc("মধ্যে") not in text):
            continue
        if half:
            d = {**d, "text": f"{_iso_day(d['date_iso'])} {text}"}
        if text == nfc("শেষ দিন"):  # the model gave only a date. If a stop starts or ends that day, say so
            for n in d.get("lines", []):
                spans = _spans_of_time(lines[n - 1]) if 1 <= n <= len(lines) and _is_stop(lines[n - 1]) else []
                if len(spans) == 1 and all(spans[0][:2]) and d.get("date_iso") in {day.isoformat() for day in spans[0][:2]}:
                    d = {**d, "text": f"{_bn_day(spans[0][0])} থেকে {_bn_day(spans[0][1])} পর্যন্ত বন্ধ থাকবে", "date_iso": spans[0][1].isoformat()}
        if d not in out:
            out.append(d)
    return out


_WITHIN_DAYS = _rx(r"\bwithin\s+(\d{1,3})\s*(?:\([^)]*\)\s*)?((?:working|business)\s+)?days\b|(\d{1,3})\s*(?:\([^)]*\)\s*)?(কার্য\s?)?(?:দিনের|দিবসের)\s*(?:মধ্যে|ভিতর|ভেতর)", re.I)


def in_days(deadlines: list[dict]) -> list[dict]:
    """ "Pay within 30 days" gives no date, and a date the model worked out is taken away. "Last day to
    pay" then says nothing, so say "time to pay: 30 days", or leave it out."""
    out = []
    for d in deadlines:
        if not d.get("date_iso") and not d["check"] and _ENDS_LAST_DAY.search(text := nfc(d["text"])) and nfc("মধ্যে") not in text:
            m = next(filter(None, (_WITHIN_DAYS.search(nfc(s["text"])) for s in d["sources"])), None)
            if not m:
                continue
            days = "" if (m[1] or m[3]) in numbers(text) else f" {m[1] or m[3]} {'কার্যদিবস' if m[2] or m[4] else 'দিন'}"  # it may say so already
            d = {**d, "text": bangla_digits(_ENDS_LAST_DAY.sub(nfc(f"সময়{days}"), text))}
        out.append(d)
    return out


def parse_answer(reply: str) -> dict | None:
    """The model compares the days and hours in a line of its own first (THINK: ... => NO). That line is never shown,
    but an answer that says the opposite of it is not trusted."""
    think = _THINK.match(reply := nfc(reply).strip())
    verdict = _VERDICT.search(think[0]) if think else None
    reply = reply[think.end():] if think else reply
    row = reply.strip().split("\n")[0]
    if m := _REPLY.match(row):
        yes, lines, answer = m[1].lower() not in ("missing", "no", "না"), _cited(m[2]), m[3]
    elif m := _REPLY_BY_LINE.match(row):
        yes, lines, answer = True, _cited(f"[{re.sub('ও|এবং', ',', m[1])}]"), m[2]
    elif m := _REPLY_CITED_LAST.match(row):
        yes, lines, answer = True, _cited(f"[{m[2]}]"), m[1]
    else:
        return None
    answer = re.split(r"\s*\b(?:FOUND|MISSING|YES|NO)\s*[\[:]|\s*=>", answer)[0].strip()
    # "না [6]: ১০ তারিখের আগে দেওয়া যাবে না" is an answer from the paper, not "the paper doesn't say".
    out = {"found": yes or bool(lines and not _NOT_THERE.search(answer)), "answer": answer, "lines": lines}
    if verdict and (said := _SAID.match(answer)):
        out["agrees"] = (said[1] == nfc("না")) == (verdict[1].lower() == "no")
    return out


# ---------- grounding ----------

_GROUPED = re.compile(r"(?<!\d)\d{1,3}(?:,\d{2,3})*,\d{3}(?!\d)")  # 25,00,000 but not "12,13 January"


def numbers(text: str) -> list[str]:
    text = _GROUPED.sub(lambda m: m[0].replace(",", ""), text.translate(BN_DIGITS))
    return re.findall(r"\d+", re.sub(r"(?<=\d)\.0+(?!\d)", "", text))  # 500.00 is 500


_SPELLED = _rx(r"(\d+(?:\.\d+)?)\s*(কোটি|লাখ|লক্ষ|হাজার)(?:\s+(\d+(?:\.\d+)?)\s*(লাখ|লক্ষ|হাজার))?(?:\s+(\d+)\s*(হাজার|শত|শো))?(?:\s+(\d{1,3})(?=\s*টাকা))?")
_WORTH = {nfc(w): n for w, n in (("কোটি", 10_000_000), ("লাখ", 100_000), ("লক্ষ", 100_000), ("হাজার", 1000), ("শত", 100), ("শো", 100))}


def _in_digits(text: str) -> str:
    """ "৩ লাখ ৪৫ হাজার ৬০০ টাকা" -> "345600 টাকা"."""
    def total(m: re.Match) -> str:
        parts = [(m[1], m[2]), (m[3], m[4]), (m[5], m[6]), (m[7], None)]
        return str(round(sum(float(n) * _WORTH.get(w, 1) for n, w in parts if n)))
    return _SPELLED.sub(total, nfc(text).translate(BN_DIGITS))


def _same(n: str) -> str:
    return n.lstrip("0") if len(n) <= 2 else n


# Small numbers are often words on one side: "Two photographs" and "২টা ছবি".
_WORDS = [_rx(rf"(?<![a-z\u0980-\u09FF])(?:{p})(?![a-z\u0980-\u09FF])", re.I) for p in (
    r"one|once|first|single|এক(?:টি|টা|জন|বার|খানা|মাত্র)?|প্রথম", r"two|twice|second|both|pair|(?:দুই|দু)(?:টি|টা|টো|জন|বার|খানা)?|দ্বিতীয়|উভয়",
    r"three|thrice|third|তিন(?:টি|টা|টে|জন|বার|খানা)?|তৃতীয়", r"four(?:th)?|চার(?:টি|টা|টে|জন|বার|খানা)?|চতুর্থ",
    r"five|fifth|পাঁচ(?:টি|টা|জন|বার|খানা)?|পঞ্চম", r"six(?:th)?|ছয়(?:টি|টা|জন|বার|খানা)?|ষষ্ঠ",
    r"seven(?:th)?|সাত(?:টি|টা|জন|বার|খানা)?|সপ্তম", r"eight(?:h)?|আট(?:টি|টা|জন|বার|খানা)?|অষ্টম",
    r"nine|ninth|নয়(?:টি|টা|জন|বার)|নবম", r"ten(?:th)?|দশ(?:টি|টা|জন|বার|খানা)?|দশম")]
_TWELVE = _rx(r"\b(?:midnight|noon|midday)\b|মধ্যরাত|মাঝরাত", re.I)  # "nothing to eat after midnight" is "রাত ১২টার পর"
_ROMAN = {"II": "2", "III": "3", "IV": "4", "VI": "6", "VII": "7", "VIII": "8", "IX": "9"}
_LAST_FOUR = _rx(r"শেষ\s*(?:৪|4|চার)(?:টি|টা)?\s*(?:সংখ্যা|অঙ্ক|অংক|ডিজিট)")  # how the prompt describes ••••4321


def _worded(text: str) -> set[str]:
    return {str(n) for n, p in enumerate(_WORDS, 1) if p.search(nfc(text))}


# A phone number, but not a date such as 05-01-2027. A mobile number is exactly 11
# digits; otherwise a space may only follow the area code. Without that, "01700-000212
# 01800-000313" or "02-9556677 10 AM" would be taken for one long number.
_PHONE_TEXT = re.compile(r"(?<!\d)(?!\d{1,2}[- ]\d{1,2}[- ]\d{4}(?!\d))(?:\+?880[- ]|(?:\+?88[- ]?)?0)"
                         r"(?:1[3-9](?:[- ]?\d){8}(?!\d)|\d{1,4}[- ]?\d(?:-?\d){5,10})")


def _phones(text: str) -> set[str]:
    found = (re.sub(r"\D", "", m[0]) for m in _PHONE_TEXT.finditer(text.translate(BN_DIGITS)))
    return {n[2:] if n.startswith("880") else n for n in found}


def odd_phone(text: str) -> bool:
    """True if a phone number has an impossible length. Sarvam Vision can lose or add a
    digit in a run such as 000 or 55, the same way in both readings."""
    def fits(n: str) -> bool:
        if n.startswith(("01", "096")):
            return len(n) == 11
        return 9 <= len(n) <= 11 if n.startswith("02") else 8 <= len(n) <= 10
    return not all(map(fits, _phones(text)))


# ---------- dates ----------

_MONTHS = [_rx(p, re.I) for p in (
    r"jan(?:uary)?|জানু[\u0980-\u09FF]*", r"feb(?:ruary)?|ফেব্রু[\u0980-\u09FF]*", r"mar(?:ch)?|মার্চ[\u0980-\u09FF]*",
    r"apr(?:il)?|এপ্র[\u0980-\u09FF]*", r"may|মে(?:র|তে)?", r"june?|জুন[\u0980-\u09FF]*", r"july?|জুলা[\u0980-\u09FF]*",
    r"aug(?:ust)?|(?:আগ|অগা?)[সষ]্ট[\u0980-\u09FF]*", r"sept?(?:ember)?|সেপ্টে[\u0980-\u09FF]*", r"oct(?:ober)?|অক্টো[\u0980-\u09FF]*",
    r"nov(?:ember)?|নভে[\u0980-\u09FF]*", r"dec(?:ember)?|ডিসে[\u0980-\u09FF]*")]
# Whole words only: "you may pay", "doctor" and "মেয়াদ" are not months.
_MONTH = r"(?<![a-z\u0980-\u09FF])(" + "|".join(m.pattern for m in _MONTHS) + r")(?![a-z\u0980-\u09FF])"
_DAY = r"(?<!\d)\d{1,2}(?!\d)(?:st|nd|rd|th|ই|শে|লা|রা|ঠা)?(?:\s*\([^)\d]*\))?"
_DAYS = rf"({_DAY}(?:\s*(?:,|&|-|–|to|and|or|থেকে|হতে|ও|এবং|বা)\s*{_DAY}){{0,6}})"
_YEAR = r"(?:[\s,.'’-]*((?:19|20)\d\d)(?!\d)|[-'’](\d\d)(?!\d))?"
_DAY_FIRST = _rx(rf"{_DAYS}[\s,.-]*(?:of\s+|day of\s+)?{_MONTH}{_YEAR}", re.I)
_MONTH_FIRST = _rx(rf"{_MONTH}[\s,.]*(?:মাসের\s*)?{_DAYS}{_YEAR}", re.I)
_DATE_NUMERIC = re.compile(r"(?<![\d/.])(\d{1,2})(?:\s?([-/.])\s?(\d{1,2})\s?\2\s?(\d{4}|\d\d)| (\d{1,2}) (20\d\d))(?![\d/-])")
_DATE_ISO = re.compile(r"(?<!\d)((?:19|20)\d\d)-(\d{1,2})-(\d{1,2})(?!\d)")


def _scan_dates(text: str) -> tuple[list[tuple[tuple[int, int], int | None, int, int]], str]:
    """Every Gregorian date in the text: (where it starts and ends, year or None, month,
    day). Also the text with those dates blanked out."""
    text = nfc(text).translate(BN_DIGITS)
    out: list[tuple[tuple[int, int], int | None, int, int]] = []

    def take(pattern: re.Pattern, read) -> None:
        nonlocal text
        for m in pattern.finditer(text):
            year, month, days = read(m)
            year = int(year) if year else None
            if year is not None and year < 100:
                year += 2000
            for day in days:
                try:
                    date(year or 2024, month, int(day))
                except ValueError:
                    continue
                out.append((m.span(), year, month, int(day)))
        text = pattern.sub(lambda m: "|" * len(m[0]), text)  # so no part is read twice

    def month(word: str) -> int:
        return next(n for n, p in enumerate(_MONTHS, 1) if p.fullmatch(word))

    take(_DATE_ISO, lambda m: (m[1], int(m[2]), [m[3]]))
    take(_DATE_NUMERIC, lambda m: (m[4] or m[6], int(m[3] or m[5]), [m[1]]))
    take(_DAY_FIRST, lambda m: (m[3] or m[4], month(m[2]), re.findall(r"\d+", m[1])))
    take(_MONTH_FIRST, lambda m: (m[3] or m[4], month(m[1]), re.findall(r"\d+", m[2])))
    return sorted(out, key=lambda d: d[0]), text


def _dates_in(text: str) -> list[tuple[int, int | None, int, int]]:
    return [(span[0], y, m, d) for span, y, m, d in _scan_dates(text)[0]]


def _date_in(year: int | None, month: int, day: int, joined: str) -> bool:
    """True if the source text has this date. A year may be missing, but not different."""
    dates = _dates_in(joined)
    years = {int(n) for n in numbers(joined) if re.fullmatch(r"20\d\d", n)}
    for _, y, m, d in dates:
        if (m, d) == (month, day) and (year is None or year == y or (y is None and (not years or year in years))):
            return True
    if dates:
        return False
    # An unusual way to write it: take it if the day and only this month are there.
    named = {n for n, p in enumerate(_MONTHS, 1) if n != 5 and re.search(rf"(?<![a-z\u0980-\u09FF])(?:{p.pattern})(?![a-z\u0980-\u09FF])", nfc(joined), re.I)}
    return named == {month} and str(day) in map(_same, numbers(joined)) and (year is None or not years or year in years)


def numbers_match(claim: str, sources: list[str]) -> bool:
    """True if every phone number, every date and every other number in the claim,
    even a single digit or a word such as তিনটা, is in the cited lines."""
    joined = " ".join(sources)
    if not _phones(claim) <= _phones(joined):
        return False
    dates, rest = _scan_dates(claim)
    if not all(_date_in(y, m, d, joined) for _, y, m, d in dates):
        return False
    # 07 and 7 are the same day, but 0212 and 212 are different numbers.
    have = {_same(n) for n in numbers(joined)} | _worded(joined)
    have |= {str(y) for _, y, _, _ in _dates_in(joined)}  # "15-Jan-27" is 2027
    have |= {str(int(h) - 12) for h in re.findall(r"(?<!\d)(1[3-9]|2[0-3])[:.][0-5]\d(?!\d)", joined.translate(BN_DIGITS))}  # 17:00 is 5 PM
    have |= {n for word, n in _ROMAN.items() if re.search(rf"\b{word}\b", joined)}
    have |= {"12"} if _TWELVE.search(nfc(joined)) else set()
    rest = _PHONE_TEXT.sub(" ", _LAST_FOUR.sub(" ", rest) if "••••" in joined else rest)
    # "একটা" and "একজন" mostly mean "a", so a worded one isn't checked.
    said = _worded(rest) - {"1"}
    if {_same(n) for n in numbers(rest)} | said <= have:
        return True
    return {_same(n) for n in numbers(_in_digits(rest))} | said <= have | set(numbers(_in_digits(joined)))


def date_matches(iso: str, sources: list[str]) -> bool:
    """True if an ISO date is really in the cited lines."""
    try:
        d = date.fromisoformat(iso)
    except ValueError:
        return False
    return _date_in(d.year, d.month, d.day, " ".join(sources))


_LINE_TALK = _rx(r"(?:[,;]\s?)?(?:(?:যা|এটা|এটি)\s?)?(?<![\d০-৯])[\d০-৯]{1,4}(?:\s?(?:,|ও|এবং|আর)\s?[\d০-৯]{1,4}){0,30}\s?(?:নম্বর|নং) লাইনে[^।]*")


def copy_phone(claim: str, sources: list[str]) -> str:
    """The model can add or drop a zero when it copies a phone number. If the
    cited lines have exactly one phone number, use that one."""
    real = {m[0] for s in sources for m in _PHONE_TEXT.finditer(s.translate(BN_DIGITS))}
    plain = claim.translate(BN_DIGITS)
    found = list(_PHONE_TEXT.finditer(plain))
    if len(real) != 1 or len(found) != 1:
        return claim
    m = found[0]
    # A slip of a digit or two, not some other number.
    if SequenceMatcher(None, *(re.sub(r"\D", "", n)[-11:] for n in (m[0], *real))).ratio() < 0.8:
        return claim
    return claim[:m.start()] + real.pop() + claim[m.end():]


def join_split_numbers(claim: str, sources: list[str]) -> str:
    """The model sometimes writes 575 as "৫ ৭৫", or 51,840 as "৫,১,৮৪০". Join it if the cited lines have that number."""
    have = set(numbers(" ".join(sources)))

    def fix(m: re.Match) -> str:
        parts = re.split("[ ,]", m[0].translate(BN_DIGITS))
        wrong = "".join(parts) in have and not set(parts) <= have and not _GROUPED.fullmatch(m[0].translate(BN_DIGITS))
        return re.sub("[ ,]", "", m[0]) if wrong else m[0]
    return re.sub(r"(?<![\d০-৯,.-])[\d০-৯]{1,3}(?: [\d০-৯]{1,3}|(?:,[\d০-৯]{1,3})+)(?![\d০-৯,.-])", fix, claim)


_TAKA = _rx(r"(?<![\d০-৯,./•-])[\d০-৯][\d০-৯,]*(?=\s*টাকা)")
# An amount the model added up or worked out is not a slip.
_WORKED_OUT = _rx(r"মোট|মিলিয়ে|হারে|প্রতি|টাকা করে|%|শতাংশ|সুদ|জরিমানা|মাশুল|যোগ|বাদ দি|ছাড়|গুণ|মাসে|বছরে|জনের|(?:টি|টা|খানা)র\s")


def copy_amount(claim: str, sources: list[str], lines: list[str]) -> str:
    """From an English paper the model wrote "Tk 51,840" as ১,০১,৮৪০ and "Tk 35,000" as ৩,৫০,০০০. If an amount is
    nowhere in the paper, and just one amount in the cited lines is like it, use that one."""
    here, everywhere = (set(numbers(_scan_dates(nfc(" | ".join(t)))[1])) for t in (sources, lines))
    said = {n for m in _TAKA.finditer(claim) for n in numbers(m[0])}
    if len(said) != 1 or _WORKED_OUT.search(nfc(claim)):
        return claim
    [wrong] = said

    def like(n: str) -> bool:
        # A zero too many or too few, or another start before the same last three digits.
        return len(n) >= 4 and (n.rstrip("0") == wrong.rstrip("0") or n[-3:] == wrong[-3:] != "000" and abs(len(n) - len(wrong)) <= 1)
    real = [n for n in here if like(n)]
    if len(wrong) < 3 or wrong in everywhere or len(real) != 1:
        return claim
    return _TAKA.sub(f"{int(real[0]):,}" if len(real[0]) < 6 else real[0], claim)  # tidy() adds the commas of a lakh


_LINE_WORDS = _rx(r"(?<![\d০-৯])[\d০-৯]{1,4}(?:\s?(?:,|ও|এবং|আর)\s?[\d০-৯]{1,4}){0,30}\s?(?:নম্বর|নং) লাইনে\s*(?:বলা|লেখা|থাকা|উল্লেখিত)?\s*")

_NOS = r"[\d০-৯]{1,3}(?:\s?(?:,|-|–|ও|এবং|আর)\s?[\d০-৯]{1,3}){0,30}"
_LINE_NAMED = (rf"(?:(?<![\w\u0980-\u09FF])(?:লাইন|line)s?\s*(?:নম্বর|নং|no\.?)?\s*(?:{_NOS}(?![\d০-৯])|\[{_NOS}\])"
               rf"|(?<![\d০-৯,.]){_NOS}\s*(?:নম্বর|নং)\s*লাইন(?![\u0980-\u09FF])|\[{_NOS}\])")
# "[9] অনুযায়ী", "লাইন ৯ অনুসারে", "(৯ নম্বর লাইন)": the model's proof, and the reader can't see those numbers
_LINE_PROOF = _rx(rf"\s*\(\s*{_LINE_NAMED}\s*(?:অনুযায়ী|অনুসারে|মতে|দেখুন)?\s*\)|{_LINE_NAMED}\s*(?:অনুযায়ী|অনুসারে|মতে)\s*[,:]?\s*", re.I)
_LINE_AT = _rx(rf"{_LINE_NAMED}\s*-?\s*(?:এ|তে)\s+(?=বলা|লেখা|উল্লেখ)", re.I)
_LINE_SAYS = _rx(rf"^.{{0,20}}?(?<![\d০-৯]){_NOS}\s*(?:নম্বর|নং) লাইনে\s*(?:(?:বলা|লেখা|উল্লেখ(?: করা)?)\s*(?:আছে|হয়েছে|রয়েছে)\s*)?(?:যে\s+)?[,:]?\s*(?=\S+\s+\S+\s+\S)")
# "MRT Line-6", "queue no. 3": lines the paper itself is about
_OWN_LINE = _rx(r"(?:লাইন|সারি|\b(?:line|queue|row))\s*(?:নম্বর|নং|no\.?|number)?\s*[-:]?\s*(\d{1,3})(?!\d)|(?<!\d)(\d{1,3})\s*(?:নম্বর|নং|no\.?)\s*(?:লাইন|সারি|line|queue)", re.I)


def _without_proof(text: str) -> str:
    """ "(লাইন ৯)" goes, and "[9]-এ লেখা আছে" becomes "৯ নম্বর লাইনে লেখা আছে", which tidy() knows."""
    text = _LINE_PROOF.sub(lambda m: "" if "(" in m[0] else " ", nfc(text)).strip()
    return _LINE_AT.sub(lambda m: f"{re.search(_NOS, m[0])[0]} {nfc('নম্বর')} লাইনে ", text)


def _own_lines(lines: list[str]) -> set[int]:
    return {int(m[1] or m[2]) for line in lines for m in _OWN_LINE.finditer(nfc(line).translate(BN_DIGITS))}


def _all_nos(text: str) -> set[int]:
    return {int(n) for n in re.findall(r"\d+", text.translate(BN_DIGITS))}


def _lines_named(text: str, lines: list[str]) -> set[int]:
    """The lines the model names inside a sentence are proof too: "[4] অনুযায়ী এর তারিখ ১৯ ডিসেম্বর"."""
    where = (_LINE_PROOF, _LINE_AT, _STRAY_CITE, _rx(rf"(?<![\d০-৯]){_NOS}\s*(?:নম্বর|নং) লাইনে"))
    return {n for r in where for m in r.finditer(nfc(text)) for n in _all_nos(m[0])} - _own_lines(lines)


def _without_line_talk(text: str) -> str:
    """No "on line 13". Usually the rest of the sentence only says "it is written". But in "as you
    live in Block C, on line 8, you need not pay" the rest is the answer, so it stays."""
    cut = _LINE_TALK.sub("", text)
    return _LINE_WORDS.sub("", text) if re.search(r"\s।", cut) and not re.search(r"\s।", text) else cut


# Old written forms the model copies from the paper. They sound odd aloud, and some readers don't know them.
_OLD_FORMS = {nfc(a): nfc(b) for a, b in (pair.split(">") for pair in (
    "হইবে>হবে হইবেন>হবেন হইলে>হলে হইয়া>হয়ে হইয়াছে>হয়েছে হইয়াছিল>হয়েছিল হইতে>হতে হইতেছে>হচ্ছে হইল>হলো করিতে>করতে করিবে>করবে করিবেন>করবেন "
    "করিয়া>করে করিয়াছে>করেছে করিয়াছেন>করেছেন করিলে>করলে করাইতে>করাতে করাইবেন>করাবেন যাইবে>যাবে যাইতে>যেতে যাইতেছে>যাচ্ছে থাকিবে>থাকবে থাকিবেন>থাকবেন থাকিলে>থাকলে "
    "পাইবেন>পাবেন পাইবে>পাবে পাইতে>পেতে আসিবেন>আসবেন আসিতে>আসতে আনিবেন>আনবেন আনিতে>আনতে দিবে>দেবে দেখাইতে>দেখাতে জানাইতে>জানাতে জানাইবেন>জানাবেন "
    "রহিয়াছে>রয়েছে লইয়া>নিয়ে রাখিতে>রাখতে রাখিবেন>রাখবেন পারিবেন>পারবেন পারিবে>পারবে বলিয়া>বলে ঘটিকায়>টায়").split())}
_OLD_FORM = re.compile(rf"(?<![\u0980-\u09FF])({'|'.join(sorted(_OLD_FORMS, key=len, reverse=True))})(?![\u0980-\u09FF])")


_PLAIN_AMOUNT = _rx(r"(?<![\d০-৯,./•-])[1-9১-৯][\d০-৯]{3,8}(?=\s*টাকা)")


_STRAY_CITE = re.compile(r"\s*\[(?:[\d০-৯,\s–-]+|hidden)\](?:\s*:(?=\s))?")


def tidy(text: str, lines: list[str] = ()) -> str:
    """Bangla digits, everyday verb forms, and no "on line 13": the reader can't see line numbers.
    But if the paper is about a line 6 of its own, "there is no train on line 6" stays."""
    own = _own_lines(lines)

    def talk(s: str) -> re.Match | None:
        return m if (m := _LINE_TALK.search(s)) and not _all_nos(re.split(nfc("নম্বর|নং"), m[0])[0]) & own else None
    text = _without_proof(text)
    # "এই তথ্য ৮ নম্বর লাইনে আছে।" says nothing else, so the whole sentence goes.
    text = " ".join(s for s in re.split(r"(?<=।)\s+", text)
                    if not ((m := talk(s)) and len(s[:m.start()].split()) <= 3 and not re.search(r"\d", s[:m.start()])))
    text = _STRAY_CITE.sub("", text)
    text = " ".join(_without_line_talk(s) if talk(s) else s for s in re.split(r"(?<=।)\s+", re.sub(r"\s+", " ", text)))
    text = _ENGLISH_MONTH.sub(lambda m: _BN_MONTHS[_MONTH_NAMES.index((m[1] or m[2]).title())], _AM_PM.sub(_bangla_clock, nfc(text)))
    text = _PLAIN_AMOUNT.sub(lambda m: re.sub(r"(?<=.)(?=(?:..)*...$)", ",", m[0]), text)  # ৩৫০০০ টাকা -> ৩৫,০০০ টাকা
    text = _HARD_WORDS.sub(lambda m: "এই নোটিশের মধ্যে পড়ে না", text)
    text = _OLD_FORM.sub(lambda m: _OLD_FORMS[m[1]], re.sub(nfc(r"(?<=\d)\s+ঘটিকায়"), nfc("টায়"), nfc(bangla_digits(text)))).strip()
    return text if re.search(r"\w", text) else ""


_ENGLISH_MONTH = re.compile(r"(?<=[\d০-৯] )({0})\b|\b({0})(?= [\d০-৯])".format("|".join("January February March April May June July August September October November December".split())), re.I)
_HARD_WORDS = _rx(r"এই (?:বিজ্ঞপ্তি|নোটিশ)(?:র|ের)?\s*(?:আওতামুক্ত|আওতার বাইরে)(?![\u0980-\u09FF])")
PART_OF_DAY = "ভোর|সকাল|দুপুর|বিকাল|বিকেল|সন্ধ্যা|রাত"


def part_of_day(hour: int) -> str:
    """The word that goes before the time in Bangla. 13 -> দুপুর."""
    return next(word for until, word in ((4, "রাত"), (6, "ভোর"), (12, "সকাল"), (15, "দুপুর"), (18, "বিকেল"), (20, "সন্ধ্যা"), (25, "রাত")) if hour < until)


# "১:৩০ পিএম" -> "দুপুর ১:৩০টা"
_AM_PM = _rx(rf"(?:(?<![\u0980-\u09FF])({PART_OF_DAY})\s+)?(?<![\d:.,/-])(\d{{1,2}})(?:[:.]([0-5০-৫]\d))?\s*(?:টা\s*)?(?:(পি|p)|এ|a)\.?\s?(?:এম|m)(?![a-z\u0980-\u09FF])(?:\.(?=[\s,।)-]))?(?:\s?-?\s?(এর?|তে)(?![\u0980-\u09FF]))?", re.I)


def _bangla_clock(m: re.Match) -> str:
    hour = int(m[2])
    if not 1 <= hour <= 12:
        return m[0]
    minutes = f":{m[3]}" if m[3] and int(m[3]) else ""
    end = {"": "", nfc("এর"): "র"}.get(m[5] or "", "য়")
    return nfc(f"{m[1] or part_of_day(hour % 12 + (12 if m[4] else 0))} {m[2]}{minutes}টা{end}")


_WEB = re.compile(r"@|www\.|https?:|\.\w+/|[a-z0-9]\.[a-z]{2,}|[a-z]\d[a-z]|^\W*[a-z]{1,3}\d{1,2}\W*$", re.I)  # or a name such as HbA1c, NS1 or B12


def bangla_digits(text: str) -> str:
    """09612 -> ০৯৬১২, but leave web and email addresses alone."""
    words = text.split(" ")
    latin = [bool(re.search(r"[a-z]{2}", w, re.I)) for w in words]
    return " ".join(w if _WEB.search(w) or 0 < i < len(words) - 1 and latin[i - 1] and latin[i + 1]  # "after 2 weeks"
                    else w.translate(BN_DIGITS).translate(_BANGLA_DIGITS) for i, w in enumerate(words))


def _date_numbers(iso: str) -> set[str]:
    y, m, d = iso.split("-")
    return {y, m, d, m.lstrip("0"), d.lstrip("0")}


def _has_date(sources: list[str]) -> bool:
    return bool(re.search(r"\b20\d\d\b|\d{1,2}[-/.]\d{1,2}[-/.]\d{2,4}", " ".join(sources).translate(BN_DIGITS)))


# Words right before a date that make it the day the paper was written, or a birthday.
_OWN_DATE = _rx(r"(?:(?:^|[|,;।]\s*|^(?:ref|memo|স্মারক|সূত্র).*?)(?:date|তারিখ)|\bdated|(?<!be )\bissued?(?: date| on)?|date of issue"
                r"|\b(?:birth|dob)\b.*|জন্ম.*|ইস্যু(?:র)?(?:\s*তারিখ)?)[\s:ঃ.|–-]*(?:[^\W\d]+,\s*)?$", re.I)


def dhaka_today() -> date:
    return datetime.now(timezone(timedelta(hours=6))).date()


def _own_date(before: str, y: int | None, m: int, d: int) -> bool:
    """Whether a date is the day the paper was written, or a birthday. "Date: 5 January" is neither if that day is still
    to come: then it is the day of an interview or a meeting."""
    return bool(_OWN_DATE.search(before)) and not (y and date(y, m, d) > dhaka_today())


def _named_days(line: str) -> list[tuple[int | None, int, int, bool]]:
    """Each date in the line, and whether the line is about the time after it. Not the day the
    paper was written or a birthday."""
    line, seen, out = nfc(line), 0, []
    for (start, end), y, m, d in _scan_dates(line)[0]:
        before, seen = line[seen:start], start
        if not _own_date(re.sub(r"^[\d০-৯/.-]+", "", before), y, m, d):
            out.append((y, m, d, bool(_AFTER.match(line[end:]) or re.search(r"\bafter\s+(?:the\s+)?$", before, re.I))))
    return out


_FROM_BEFORE = re.compile(r"\b(?:from|since|between|starting(?: on| from)?|(?:commence|start|begin)s?\s+(?:on|from)|w\.?e\.?f\.?)\s+(?:the\s+)?$", re.I)
_FROM_AFTER = _rx(r"^\s*(?:ইং\s*)?(?:তারিখ\s*)?(?:থেকে|হতে|হইতে|onwards?)(?![a-z\u0980-\u09FF])", re.I)
_UNTIL_BEFORE = re.compile(r"\b(?:on or before|up ?to|till|until|by|within|not later than|(?:conclude|end|close)s?\s+on)\s+(?:the\s+)?$", re.I)
_UNTIL_AFTER = _rx(r"^\s*(?:ইং\s*)?(?:তারিখ)?(?:ের|এর|-এর)?\s*(?:পর্যন্ত|মধ্যে|ভিতর|ভেতর)", re.I)
_RANGE_GAP = _rx(r"^\s*(?:ইং\s*)?(?:তারিখ\s*)?(?:থেকে|হতে|হইতে|to|till|until|and|–|-)\s*$", re.I)


# "27 December, Sunday, 10 pm to 4 pm on 28 December" is still from the 27th to the 28th.
_CLOCK = _rx(r"\(?(?:(?:ভোর|সকাল|দুপুর|বিকাল|বিকেল|সন্ধ্যা|রাত)\s*)?\d{1,2}(?:[:.]\d\d)?\s*(?:টা|ঘটিকা|a\.?m\b\.?|p\.?m\b\.?)(?:য়)?\)?(?:\s*on\b)?"
             r"|(?<![\u0980-\u09FF])(?:শনি|রবি|সোম|মঙ্গল|বুধ|বৃহস্পতি|শুক্র)বার|\b(?:sun|mon|tues|wednes|thurs|fri|satur)day\b|[,()]", re.I)


def _is_range(before: str, gap: str) -> bool:
    """Whether two dates are a first and a last day. "5 January and 12 January" are two days, unless "between" comes first."""
    if not _RANGE_GAP.match(gap := _CLOCK.sub(" ", gap)):
        return False
    return gap.strip().lower() != "and" or bool(re.search(r"\bbetween\b", before, re.I))


def _spans_of_time(line: str) -> list[tuple[date | None, date | None, tuple[int, int]]]:
    """(first day, last day, where the dates are) for each date in the line that is a limit:
    "from X", "after X", "by X" or "from X to Y". Dates without a year are left out."""
    line, out, skip = nfc(line), [], False
    found = _scan_dates(line)[0]
    where = [span for span, *_ in found]
    for k, (span, y, m, d) in enumerate(found):
        if skip or y is None or where.count(span) > 1:  # "between 10 and 25 January" is one stretch of text
            skip = False
            continue
        day, before, after = date(y, m, d), line[(where[k - 1][1] if k else 0):span[0]], line[span[1]:]
        following = found[k + 1] if k + 1 < len(found) else None
        if following and following[1] and _is_range(before, line[span[1]:following[0][0]]):
            try:
                out.append((day, date(*following[1:]), (span[0], following[0][1])))
                skip = True
                continue
            except ValueError:
                pass
        if _FROM_BEFORE.search(before) or _FROM_AFTER.match(after):
            out.append((day, None, span))
        elif _AFTER.match(after) or re.search(r"\bafter\s+(?:the\s+)?$", before, re.I):
            out.append((day + timedelta(1), None, span))
        elif _UNTIL_BEFORE.search(before) or _UNTIL_AFTER.match(after):
            out.append((None, day, span))
    return out


def other_dates(lines: list[str], known: set[str], unsure: dict[int, list[str]] | None = None) -> list[dict]:
    """Every full date in the paper that isn't already on the card. The model
    sometimes leaves one out, and it can be the one that matters."""
    found: dict[str, list[int]] = {}
    known = known | called_off(lines)
    for i, line in enumerate(lines, 1):
        for y, m, d, _ in _named_days(line):
            if y is None or y < 2000:
                continue
            iso = date(y, m, d).isoformat()
            if iso not in known and i not in found.setdefault(iso, []):
                found[iso].append(i)
    return [{"date_iso": iso, "sources": [{"n": i, "text": lines[i - 1]} for i in ids],
             "check": _in_doubt(_date_numbers(iso), ids, unsure or {})}
            for iso, ids in sorted(found.items()) if ids][:5]


# ---------- a day someone asks about ----------
# "Can I pay on 5 January?" The model often didn't see that the 5th is before the 10th, and said
# the paper doesn't mention it. So the days are compared here, and the model is told the result.

_DAY_WORDS = [nfc(w) for w in (
    "এক|পয়লা|পহেলা", "দুই|দোসরা", "তিন|তেসরা", "চার|চৌঠা", "পাঁচ|পাচ", "ছয়", "সাত", "আট", "নয়", "দশ", "এগারো|এগার", "বারো|বার", "তেরো|তের",
    "চৌদ্দ", "পনেরো|পনের", "ষোলো|ষোল", "সতেরো|সতের", "আঠারো|আঠার", "উনিশ|ঊনিশ", "বিশ|কুড়ি", "একুশ", "বাইশ", "তেইশ", "চব্বিশ", "পঁচিশ|পচিশ",
    "ছাব্বিশ", "সাতাশ", "আটাশ|আঠাশ", "উনত্রিশ|ঊনত্রিশ", "ত্রিশ|তিরিশ", "একত্রিশ")]
_SPOKEN_DAY = re.compile(rf"(?<![\u0980-\u09FF])({'|'.join(_DAY_WORDS)})(?:ই|শে|এ)?(?=\s+(?:তারি[খক]|{nfc(_MONTH)}))", re.I)
_DATE_WORD = r"\s*(?:তারি[খক]|tari(?:kh?|q)\w*)"  # speech recognition and phones write it in many ways
_DAY_ONLY = _rx(rf"(?<![\d/.-])(\d{{1,2}})(?:ই|শে|লা|রা|ঠা)?{_DATE_WORD}", re.I)
_DAY_SLASH_MONTH = _rx(rf"(?<![\d/.-])(\d{{1,2}})/(\d{{1,2}})(?={_DATE_WORD})", re.I)  # "৫/১ তারিখে"
_MONTH_ER = _rx(rf"({_MONTH})\s?(?:'?er|মাসের)\s+(?=\d)", re.I)  # "jan er 5 tarikh"
_TODAY = _rx(r"(?<![\u0980-\u09FF])(?:আজ(?:কে|কেই|ই)?|আইজ(?:কা|কে|ই)?|এখন(?:ো|ও|ই)?)(?![\u0980-\u09FF])|\b(?:today|now|aj|ajke|ajkei|aijka|ekhon)\b", re.I)
_TOMORROW = _rx(r"(?<![\u0980-\u09FF])(?:আগামী\s?)?(?:কাল(?:কে|কেই|ই)?|কাইল(?:কা|কে)?)(?![\u0980-\u09FF])|\b(?:tomorrow|kal|kalke|kailka)\b", re.I)
_IN_TWO_DAYS = _rx(r"(?<![\u0980-\u09FF])পরশু(?:দিন)?(?![\u0980-\u09FF])|\bporshu\b", re.I)
_PAST = _rx(r"(?:দিয়ে|দি|করে|কর|গিয়ে|গে|নিয়ে|এসে|পাঠিয়ে)ছি(?:লাম)?(?![\u0980-\u09FF])|দিলাম|করলাম|গেলাম", re.I)  # কাল is also yesterday
_I_DO = _rx(r"(?:দি|গে|কর|আস|নি|এ)লে|দিতে|যেতে|করতে|আসতে|(?:দেওয়া|দেয়া|করা|যাওয়া)\s*যা|(?<![\u0980-\u09FF])(?:যাব|দিব|দেব|করব)|\b(?:dile|gele|korle|ashle|asle|jabo|dibo|debo|korbo|dewa|jawa)\b", re.I)
_MONTH_NAMES = "January February March April May June July August September October November December".split()


def _nearest(y: int | None, m: int, d: int, others: list[date]) -> date | None:
    """The date, with the year that puts it closest to the others if it has none."""
    options = []
    for year in [y] if y else {o.year + k for o in others for k in (-1, 0, 1)}:
        try:
            options.append(date(year, m, d))
        except ValueError:
            pass
    return min(options, key=lambda o: min((abs((o - x).days) for x in others), default=0), default=None)


def _which_month(d: int, paper: list[date], months: set[int], i_do: bool, today: date) -> date | None:
    """ "On the 28th": a day in the paper, or else the next 28th if someone asks what they can do on it. "Is there an exam on
    the 5th?" is about the paper's own month."""
    named = {day for day in paper if day.day == d and day >= today}
    if len(named) == 1:
        return named.pop()
    if len(months) == 1 and not i_do:
        return _nearest(None, *months, d, paper)
    return next((day for n in range(62) if (day := today + timedelta(n)).day == d), None)


def _digit_days(question: str) -> str:
    """ "পাঁচ তারিখ" -> "5 তারিখ", and "৫/১ তারিখ" -> "5 January তারিখ"."""
    text = _SPOKEN_DAY.sub(lambda m: str(next(n for n, w in enumerate(_DAY_WORDS, 1) if re.fullmatch(w, m[1]))), nfc(question))
    text = _MONTH_ER.sub(r"\1 ", text.translate(BN_DIGITS))
    return _DAY_SLASH_MONTH.sub(lambda m: f"{m[1]} {_MONTH_NAMES[int(m[2]) - 1]}" if 1 <= int(m[2]) <= 12 else m[0], text)


@dataclass
class AskedDay:
    """What the paper's dates mean for the day in a question."""
    lines: list[str]  # the paper, without a price "after 13 January" if the question is about the 5th
    notes: list[str] = field(default_factory=list)  # "5 January 2027 is BEFORE 10 January 2027 (line 4)"
    days: set[tuple[int, int]] = field(default_factory=set)  # (month, day)
    given: set[tuple[int, int]] = field(default_factory=set)  # the paper's own days
    dates: list[date] = field(default_factory=list)
    today: date | None = None  # if the question says today
    soon: dict[int, date] = field(default_factory=dict)  # 1: tomorrow, 2: the day after, if the question says so
    applies: set[str] = field(default_factory=set)  # the amounts on the step that counts that day
    other: set[str] = field(default_factory=set)  # the amounts on the steps that don't
    late: tuple[int, str, bool] | None = None  # a later price that counts on that day: its line, the amount, and whether it is only the fine

    def wrong_step(self, answer: str) -> bool:
        """ "On the 5th you pay 2,275", when that is the price after the 13th. Also next to the right price: "on the 28th
        you pay 7,560. On the 28th there is no discount, so pay 8,400"."""
        def wrong(text: str) -> bool:
            said = set(numbers(text))
            return bool(said & self.other) and not said & self.applies

        def that_day(sentence: str) -> bool:
            days = {(m, d) for _, _, m, d in _dates_in(sentence)}
            return not days or bool(days & self.days)
        return wrong(answer) or any(wrong(s) and that_day(s) for s in re.split(r"(?<=[।!?])\s+", nfc(answer)))

    def without_wrong_no(self, question: str, answer: str, cited: list[str]) -> str:
        """Asked "is there an exam on the 12th?", when exams go on from the 10th, the model said "no, from the 10th there
        are exams as planned". The "no" goes."""
        text = nfc(answer)
        limits = [span for line in cited for span in _spans_of_time(line)]
        rest = re.sub(r"^\W*না(?![\u0980-\u09FF])[\s,।]*", "", text)
        # "Can I pay on the 5th?" "No, if you don't pay by the 10th the line will be cut."
        if (rest != text and len(self.dates) == 1 and limits and _IF_NOT_DONE.search(rest) and not _BAD_THING.search(nfc(question))
                and all(last and self.dates[0] <= last and not first for first, last, _ in limits)):
            return rest
        # "Can I pay on the 18th?" "No, after the 15th a fine of Tk 100 is added." So it can be paid.
        if rest != text and self.late and (self.late[1] in numbers(rest) or _LATE_FEE.search(rest)) and not _BAD_THING.search(nfc(question)) and not _SAYS_NO.search(rest):
            return rest
        # The same with interest, which has no amount: "after the 31st 6% interest is added". But "no" is right for "will there be interest on the 20th?"
        if (rest != text and _COSTS_MORE.search(rest) and any(_COSTS_MORE.search(nfc(line)) for line in cited) and not _SAYS_NO.search(rest)
                and not _BAD_THING.search(nfc(question)) and not _ASKS_THE_COST.search(nfc(question))):
            return rest
        if (rest == text or len(self.dates) != 1 or len(limits) != 1 or not limits[0][0] or _BAD_THING.search(nfc(question))
                or not limits[0][0] <= self.dates[0] <= (limits[0][1] or self.dates[0]) or any(map(_is_stop, cited)) or _SAYS_NO.search(rest)):
            return answer
        return rest

    def allowed(self, answer: str, cited: list[str]) -> bool:
        """ "Yes, you can pay on 20 January" is right if the cited lines say "by 4 February", and none says otherwise."""
        limits = [(first, last) for line in cited for first, last, _ in _spans_of_time(line)]
        return bool(_YOU_CAN.search(nfc(answer)) and len(self.dates) == 1 and limits
                    and all((not first or first <= self.dates[0]) and (not last or self.dates[0] <= last) for first, last in limits))

    def without_repeat(self, answer: str, cited: list[str] = ()) -> str:
        """The answer without "if you pay on 5 January", when that is the day in the question. It
        only repeats the question, so it can't be found in the paper. A yes, or "by 5 January", is
        a claim about that day, so it stays."""
        text = nfc(answer)
        if re.match(r"\W*(?:হ্যাঁ|হ্যা|জি)", text):
            if self.allowed(text, cited):
                for (start, end), _, m, d in reversed(_scan_dates(text)[0]):
                    text = text[:start] + text[end:] if (m, d) in self.days else text
            return text
        for (start, end), _, m, d in reversed(_scan_dates(text)[0]):
            tail = _IF_THEN.match(text[end:])
            if (m, d) in self.days and (tail or self.today and _TODAY_IS.search(text[:start])):
                text = text[:start] + text[end + (tail.end() if tail else 0):]
        return text

    def plainly(self, answer: str) -> str:
        """The answer without two muddles. "If you pay BY 5 January it is 2,060", when 5 January is only the day in the
        question: before the 31st it is less. And "yes, the 20th is fine, because you must pay by the 5th"."""
        text = nfc(answer)
        yes = re.match(r"\W*(?:হ্যাঁ|হ্যা|জি)[\s,।]*", text)
        if yes and len(self.dates) == 1:
            def late_enough(sentence: str) -> list[bool]:
                return [(day := _nearest(y, m, d, self.dates)) is not None and day >= self.dates[0] for _, y, m, d in _dates_in(sentence)]

            said = re.split(r"(?<=[।?!])\s+", text[yes.end():])
            about = [late_enough(s) for s in said]
            if any(map(any, about)):  # "By the 5th there is no late fee. On the 20th...": only the second is about the 20th
                text = yes[0] + " ".join(s for s, ok in zip(said, about) if not (len(ok) == 1 and not ok[0] and _BY_DAY.search(s)))
        parts = re.split(r"(?<=[।?!])\s+", text)
        others = [day for _, y, m, d in _dates_in(text) if (m, d) not in self.days and (day := _nearest(y, m, d, self.dates))]
        early = len(self.dates) == 1 and others and self.dates[0] < min(others)  # going on the 10th isn't late for the 12th
        told = [s for s in parts if not ({(m, d) for _, _, m, d in _dates_in(s)} & self.days
                                         and (_ONLY_COMPARES.search(_scan_dates(s)[1].replace("|", " ")) or early and _TOO_LATE.search(s)))]
        if told and len(told) < len(parts):
            text = " ".join(told)
        for (start, end), y, m, d in reversed(_scan_dates(text)[0]):
            if (m, d) in self.days - self.given and (by := _BY_OR_BEFORE.match(text[end:])) and _IF_PAID.match(text[end + by.end():]):
                text = f"{_plain_month(text[:end], m)}{text[end + by.end():]}"
            elif yes and len(self.dates) == 1 and (day := _nearest(y, m, d, self.dates)) and day < self.dates[0] and (passed := _PASSED.match(text[end:])) and not _ALTHOUGH.search(text[:start]):
                text = text[:start] + text[end + passed.end():]
        return re.sub(r"[\s,]*(?:কারণ|তাই)?[\s,]*$", "।", text, count=1) if text != nfc(answer) and not re.search(r"[।?!]\s*$", text) else text

    def founded(self, answer: str, cited: list[str]) -> str:
        """Only the sentences the cited lines bear out: "No, there is no exam on the 12th. From the 10th they go on as
        planned" -> the second. "" if there is nothing to leave out, or if the doubt is about the answer itself."""
        parts = re.split(r"(?<=[।!?])\s+", nfc(answer).strip())
        fine = [numbers_match(p, cited) and not odd_phone(p) for p in parts]
        if all(fine) or not any(ok and re.search(r"\d", p) for p, ok in zip(parts, fine)):
            return ""
        if not fine[0]:  # this is the answer itself. It may go if all that the paper doesn't have is the day in the question
            dates, rest = _scan_dates(parts[0])
            if not {(m, d) for _, _, m, d in dates} & self.days - self.given or not numbers_match(rest.replace("|", " "), cited):
                return ""
        return " ".join(p for p, ok in zip(parts, fine) if ok)

    def wrong_day(self, answer: str) -> bool:
        """ "The day after tomorrow is the 27th", when it is the 26th: then the rest is wrong as well. Or "you can apply until
        5 January", when 5 January is only the day in the question."""
        text = nfc(answer)
        if any((m, d) in self.days - self.given and AS_A_LIMIT.match(text[end:]) and not _IF_THEN.match(text[end:]) for (_, end), _, m, d in _scan_dates(text)[0]):
            return True
        return any((day := self.soon.get(n)) and word.search(text[max(0, start - 14):start]) and (m, d) != (day.month, day.day)
                   for (start, _), _, m, d in _scan_dates(text)[0] for n, word in ((1, _TOMORROW), (2, _IN_TWO_DAYS)))

    def with_today(self, answer: str) -> str:
        """The model takes the date of the letter for today's date. Put the right one in. But in "today, on the 10th, the bill
        was issued" the date is right, so there the "today" goes."""
        text = nfc(answer)
        for (start, end), _, m, d in reversed(_scan_dates(text)[0] if self.today else []):
            if (word := _TODAY_IS.search(text[:start])) and (m, d) != (self.today.month, self.today.day):
                if _WAS_DONE.match(("ে" if text[:end].endswith("ে") else "") + text[end:]):  # "ডিসেম্বরে"
                    text = text[:word.start()] + text[start:]
                else:
                    text = f"{text[:start]}{self.today.day} {_BN_MONTHS[self.today.month - 1]} {self.today.year}{text[end:]}"
        return text


_BN_MONTHS = [nfc(m) for m in "জানুয়ারি ফেব্রুয়ারি মার্চ এপ্রিল মে জুন জুলাই আগস্ট সেপ্টেম্বর অক্টোবর নভেম্বর ডিসেম্বর".split()]
_CLOSED = _rx(r"(?<![\u0980-\u09FF])বন্ধ(?:ের)?(?![\u0980-\u09FF])|\b(?:closed|closure|shut ?down|outage|stopped|interrupted)\b"
              r"|\b(?:supply|service|gas|water|power|electricity)\b.{0,40}\bsuspended\b", re.I)
_NOT_CLOSED = _rx(r"\b(?:if|unless|failing|not)\b|না\s*(?:দিলে|করলে|হলে)|(?<![\u0980-\u09FF])যদি|(?:থাকবে|থাকিবে|হবে|হইবে)\s*না", re.I)


_NO_SUPPLY = _rx(r"(?:বিদ্যুৎ|কারেন্ট|পানি|গ্যাস|ইন্টারনেট|লিফট)(?:(?!বন্ধ|বিচ্ছিন্ন|সমস্যা|অসুবিধা)[^।,]){0,40}?(?:থাকবে|থাকিবে|আসবে|পাওয়া যাবে|পাওয়া যাইবে)\s*না(?![\u0980-\u09FF])|লোডশেডিং"
                 r"|\b(?:supply|power|electricity|water|gas|internet|lifts?)\b[^.]{0,40}\b(?:be|is|are|turned|switched)\s+(?:off|unavailable)\b"
                 r"|\b(?:no|without)\s+(?:power|electricity|water|gas|internet)\b|\bload[- ]?shedding\b|\bpower cuts?\b", re.I)
_IF = _rx(r"\b(?:if|unless|failing)\b|না\s*(?:দিলে|করলে|হলে)|(?<![\u0980-\u09FF])যদি", re.I)


def _is_stop(line: str) -> bool:
    """ "The office will be closed", "power will be off", "পানি থাকবে না"."""
    line = nfc(line)
    return bool(_CLOSED.search(line)) and not _NOT_CLOSED.search(line) or bool(_NO_SUPPLY.search(line)) and not _IF.search(line)


def _bn_day(day: date) -> str:
    return f"{day.day} {_BN_MONTHS[day.month - 1]}"


_IF_PAID = _rx(r"^\s*(?:[^\s।,\d]+\s+){0,2}?(?:দিলে|গেলে|করলে)")
_PASSED = _rx(r"^\s*(?:-?এর|র|ের)?\s*মধ্যে(?:ই)?\s+(?:[^\s।,\d]+\s+){0,3}?(?:(?:দিতে|করতে)\s*(?:হবে|হতো|হত)|(?:দিলে|করলে)\s*(?:হবে|চলবে))(?!\s*না)\s*(?:(?:এবং|আর|কিন্তু|তবে)\s+|[,।]\s*|$)")
_TOO_LATE = _rx(r"দেরি\s*(?:হয়ে\s*|হইয়া\s*)?(?:যাবে|যাইবে|হবে|হইবে)(?!\s*না)")
_ALTHOUGH = _rx(r"যদিও\s*$")
_BY_DAY = _rx(r"(?<=[\u0980-\u09FF\d])\s*মধ্যে")
_YOU_CAN = _rx(r"(?:দিলে|গেলে|করলে|আসলে)(?:ও|ই)?\s*(?:হবে|চলবে)(?!\s*না)|যাবে(?!\s*না)|পারবেন(?!\s*না)|(?:বাতিল|বন্ধ|বিচ্ছিন্ন)\s*(?:করা\s*)?হবে না|চালু থাকবে")
_BAD_THING = _rx(r"বন্ধ|বাতিল|জরিমানা|মাশুল|স্থগিত|পিছ|দেরি|সমস্যা|অসুবিধা|কাট|বিচ্ছিন্ন")
_COSTS_MORE = _rx(r"জরিমানা|মাশুল|সারচার্জ|সুদ|(?:বিলম্ব|লেট|দেরির)\s*(?:ফি|চার্জ)|\b(?:interest|penalt(?:y|ies)|surcharge|late (?:fee|charge)s?|fines?)\b", re.I)
_ASKS_THE_COST = _rx(r"সুদ|বাড়তি|অতিরিক্ত|বেশি|লেট|চার্জ|লাগবে|\b(?:extra|interest|charge|lagbe|beshi)\b", re.I)
_SAYS_NO = _rx(r"(?<![\u0980-\u09FF])(?:না|নেই|নাই|নয়|বন্ধ|বাতিল|স্থগিত|হয়নি)(?![\u0980-\u09FF])|পিছিয়ে")
# "10 January is after 7 January": only the comparison the model was given.
_ONLY_COMPARES = _rx(r"^\W*(?:তারিখ\W*)?(?:হলো\W*)?(?:(?:সেই|এই|ওই|নির্ধারিত|শেষ)\s+)?(?:র|ের|এর)?\s*(?:তারিখের\s*|দিনের\s*)?(?:আগে|পরে|পর)(?:র)?(?:\s*(?:দিন|তারিখ))?\W*$")
_TODAY_IS = _rx(r"(?<![\u0980-\u09FF])(?:আজ(?:কে|কের)?|আইজ(?:কা|কে|কার)?)\s*(?:তারিখ\s*)?(?:হলো\s*|হচ্ছে\s*)?$")
_WAS_DONE = _rx(r"^\s*(?:ইং\s*)?(?:তারিখে|-?এ|ে)(?![\u0980-\u09FF])[^।,]*(?:েছে|েছিল|েছেন|েছিলেন|ইছে|িয়াছে|িয়াছেন)(?![\u0980-\u09FF])")
AS_A_LIMIT = _rx(r"^\s*(?:ইং\s*)?(?:তারিখ)?\s*(?:-?এর|-?র|ের)?\s*(?:[\u0980-\u09FF]+বার\s*)?(?:পর্যন্ত|অবধি|মধ্যে|থেকে|হতে|আগে|পর(?:ে|\s))")
_IF_THEN = _rx(r"^\s*(?:ইং\s*)?(?:তারিখ)?(?:ে|তে|এ)?\s*(?:মধ্যে\s+(?=(?:(?:টাকা|বিল)\s+)?দিলে))?(?:(?!পর্যন্ত|মধ্যে|আগে|পরে|থেকে|শেষ)[^\s।,\d]+\s+){0,3}?"
               r"(?:(?:দিলে|করলে|গেলে|হলে)(?!\s*(?:হবে|চলবে|সমস্যা|অসুবিধা)(?!\s*না))(?:\s*(?:হবে|চলবে) না)?"
               r"|(?:দেওয়া|দেয়া|দিতে|জমা দেওয়া|করা|করতে)\s*(?:হবে না|যাবে না|পারবেন না)|(?:দিতে|করতে)(?=\s[^।]{0,80}?লাগবে))")


_WEEKDAYS = "Monday Tuesday Wednesday Thursday Friday Saturday Sunday".split()
_A_WEEKDAY = _rx(r"(?<![\u0980-\u09FF])(?:শনি|রবি|সোম|মঙ্গল|বুধ|বৃহস্পতি|শুক্র)(?:বার|\s*(?:থেকে|হতে|ও|-|–))|\b(?:sun|mon|tues?|wed(?:nes)?|thu(?:rs)?|fri|sat(?:ur)?)(?:day)?s?\b", re.I)


def asked_day(question: str, lines: list[str], today: date) -> AskedDay:
    """For a question that names a day: is it before or after each date in the paper?"""
    named = [(i, *day) for i, line in enumerate(lines, 1) for day in _named_days(line)]
    dated = [date(y, m, d) for _, y, m, d, _ in named if y] or [day for _, y, m, d, _ in named if (day := _nearest(y, m, d, [today]))]
    out = AskedDay(list(lines))
    if not dated:  # "check-ups on Saturday and Monday", asked about 3 January
        days = [day for _, y, m, d in _dates_in(_digit_days(question)) if (day := _nearest(y, m, d, [today]))]
        out.notes = _day_of_the_week(lines, days)
        return out
    paper = [(i, _nearest(y, m, d, dated), later) for i, y, m, d, later in named]
    paper = list(dict.fromkeys(p for p in paper if p[1]))
    q = _digit_days(question)
    asked = [_nearest(y, m, d, dated) for _, y, m, d in _dates_in(q)]
    months = {day.month for _, day, _ in paper}
    if not asked:  # "on the 5th"
        asked = [_which_month(int(m[1]), [day for _, day, _ in paper], months, bool(_I_DO.search(q)), today) for m in _DAY_ONLY.finditer(q.translate(BN_DIGITS))]
    if _TODAY.search(q):
        out.today = today
        asked.append(today)
    if not _PAST.search(q):
        out.soon = {n: today + timedelta(n) for n, word in ((1, _TOMORROW), (2, _IN_TWO_DAYS)) if word.search(q)}
        asked += out.soon.values()
    asked = list(dict.fromkeys(filter(None, asked)))
    out.dates, out.days, out.given = asked, {(day.month, day.day) for day in asked}, {(day.month, day.day) for _, day, _ in paper}

    def name(day: date) -> str:
        return f"{day.day} {_MONTH_NAMES[day.month - 1]} {day.year}"

    if out.today:
        out.notes.append(f"Today is {name(today)}")
    out.notes += [f"{('Tomorrow (কাল)', 'The day after tomorrow (পরশু)')[n - 1]} is {name(day)}" for n, day in out.soon.items()]
    for day in asked:
        for i, other, _ in paper:
            how = "the SAME day as" if day == other else "BEFORE" if day < other else "AFTER"
            if other == day or not _called_off(lines[i - 1], other):  # a cancelled date only confuses the model
                out.notes.append(f"{name(day)} is {how} {name(other)} (line {i})")
    out.notes = (_day_of_the_week(lines, asked) + out.notes)[:16]

    for day in asked:
        for i, line in enumerate(lines, 1):
            if _called_off(line, day):
                out.notes.insert(0, f"Line {i} says that what was planned for {name(day)} is POSTPONED or CANCELLED, so it is NOT on that day")
    if len(asked) == 1:
        _price_steps(out, asked[0], lines, name)
        for i, line in enumerate(lines, 1):
            limits = _spans_of_time(line)
            if out.lines[i - 1] == line and len(limits) == 1 and limits[0][0]:
                # "Exams from 10 January", asked about the 12th. Or "no water from the 27th", asked about the 26th.
                covers = limits[0][0] <= asked[0] <= (limits[0][1] or asked[0])
                out.lines[i - 1] = f"[{'applies on' if covers else 'does NOT apply on'} {name(asked[0])}] {line}"
    return out


_EACH_MONTH = _rx(r"(?:প্রতি|প্রত্যেক)\s*(?:ইংরেজি\s*)?মাসের\s*(?:([\d০-৯]{1,2})\s*(?:তারিখ\s*)?(?:থেকে|হতে|হইতে|-|–)\s*)?([\d০-৯]{1,2})\s*(?=তারিখ)")
_EACH_MONTH_EN = _rx(r"(?<=\b)(by|on or before|within|before|not later than)\s+(?:the\s+)?(\d{1,2})(?:st|nd|rd|th)?\s*(?:day\s+)?of\s+(?:each|every)\s+(?:calendar\s+)?month\b", re.I)


def in_that_month(lines: list[str], question: str, today: date) -> list[str]:
    """ "Rent by the 7th of every month", asked about 9 January -> "by 7 January 2027", so that it can be compared like any
    other last day. The same for "after the 7th" in the other lines. The lines as they are if the question names no one month."""
    found = [(m[2], "bn") for line in map(nfc, lines) for m in _EACH_MONTH.finditer(line)] + [(m[2], "en") for line in map(nfc, lines) for m in _EACH_MONTH_EN.finditer(line)]
    due = {int(d.translate(BN_DIGITS)) for d, _ in found}
    if len(due) != 1:
        return lines
    q = _digit_days(question)
    asked = [_nearest(y, m, d, [today]) for _, y, m, d in _dates_in(q)] or [
        next((day for n in range(62) if (day := today + timedelta(n)).day == int(m[1])), None) for m in _DAY_ONLY.finditer(q.translate(BN_DIGITS))]
    asked += [today + timedelta(n) for n, word in enumerate((_TODAY, _TOMORROW, _IN_TWO_DAYS)) if word.search(q) and not _PAST.search(q)]
    months = {(day.year, day.month) for day in asked if day}
    [last] = due
    if len(months) != 1 or not 1 <= last <= 28:
        return lines
    [(year, month)] = months

    def bn(d: str) -> str:
        return f"{int(d.translate(BN_DIGITS))} {_BN_MONTHS[month - 1]} {year}"

    out = []
    for line in map(nfc, lines):
        new = _EACH_MONTH.sub(lambda m: f"{f'{bn(m[1])} থেকে ' if m[1] else ''}{bn(m[2])} ", line)
        new = _EACH_MONTH_EN.sub(lambda m: f"{m[1]} {last} {_MONTH_NAMES[month - 1]} {year}", new)
        new = re.sub(nfc(r"(?<![\d০-৯/.,-])([\d০-৯]{1,2})\s*(?=তারিখ)"), lambda m: f"{bn(m[1])} " if int(m[1].translate(BN_DIGITS)) == last and not re.search(r"\d{4}\s*$", new[:m.start()]) else m[0], new)
        new = re.sub(rf"\b(after|by|until|till)\s+(?:the\s+)?{last}(?:st|nd|rd|th)\b(?!\s*(?:of\b|day\b|{'|'.join(_MONTH_NAMES)}))", lambda m: f"{m[1]} {last} {_MONTH_NAMES[month - 1]} {year}", new, flags=re.I)
        out.append(new)
    return [new if new != nfc(line) else line for new, line in zip(out, lines)]


def _day_of_the_week(lines: list[str], days: list[date]) -> list[str]:
    """If the paper says "closed on Friday" or "the first Sunday": the model guessed which day 5 January is."""
    return [f"{day.day} {_MONTH_NAMES[day.month - 1]} {day.year} is the {('first', 'second', 'third', 'fourth', 'fifth')[(day.day - 1) // 7]} {_WEEKDAYS[day.weekday()]} of that month"
            for day in days] if any(_A_WEEKDAY.search(nfc(line)) for line in lines) else []


_OFF = _rx(r"\b(?:postponed|cancell?ed|called off|rescheduled|withdrawn)\b|স্থগিত|বাতিল|পিছিয়ে|পেছানো", re.I)
_NOT_OFF = _rx(r"\b(?:if|unless|failing|not)\b|না\s*(?:দিলে|করলে|হলে|গেলে)|(?<![\u0980-\u09FF])(?:যদি|নয়|হয়নি|হবে না)", re.I)
_NEW_DATE = _rx(r"\b(?:new|revised)(?:\s+\w+){0,3}\s+$|(?:নতুন|পরিবর্তিত|পুনর্নির্ধারিত|সংশোধিত)[^।]{0,20}$", re.I)


def _called_off(line: str, day: date) -> bool:
    """ "The exam of 5 January is postponed". Not "cancelled if you don't pay by 5 January"."""
    for part in re.split(rf"{_SENTENCE_END.pattern}|;", nfc(line)):
        if not (off := _OFF.search(part)) or _NOT_OFF.search(part):
            continue
        limits = {span for _, last, span in _spans_of_time(part) if last}
        for (start, end), y, m, d in _scan_dates(part)[0]:
            # "Postponed to 12 January" is the new date, but "postponed: the exam of 5 January" is the old one.
            old = end <= off.start() or re.search(r"(?:\b(?:of|from)\s+(?:the\s+)?|[:–-]\s*)$", part[:start], re.I)
            if (m, d) == (day.month, day.day) and y in (None, day.year) and old and (start, end) not in limits and not _NEW_DATE.search(part[:start]):
                return True
    return False


def called_off(lines: list[str]) -> set[str]:
    """The dates in the paper that no longer count, because what was planned is postponed or cancelled."""
    days = [(line, date(y, m, d)) for line in lines for _, y, m, d in _dates_in(line) if y]
    return {day.isoformat() for line, day in days if _called_off(line, day)}


# "The line will be cut after 31/01, and reconnecting costs Tk 1,150" isn't the next price of the bill.
_NOT_A_PRICE = _rx(r"বিচ্ছিন্ন|পুনঃ?\s?সংযোগ|\b(?:re-?|dis)connect\w*|\bcut\b|কেটে|বাতিল|cancel|মামলা|(?<!which )(?<!that )(?<!such )(?<!any )(?<!in )\bcase\b", re.I)
_AMOUNT_CELL = re.compile(r"\d[\d,]*(?:\.\d+)?(?:\s*/[-=])?")


def _step_amount(line: str) -> str | None:
    """The amount, if the line gives exactly one and it is money: "House 1205" isn't."""
    plain = _scan_dates(nfc(line))[1]
    if _NOT_A_PRICE.search(plain):
        return None
    amounts = {n for n in numbers(plain) if len(n) >= 3}
    money = _MONEY.search(plain) or re.search(r"\d\s*/[-=]", plain) or any(_AMOUNT_CELL.fullmatch(c.strip()) for c in plain.split(" | ")[1:])
    return amounts.pop() if money and len(amounts) == 1 else None


def _steps(lines: list[str]) -> tuple[list[list], list[list], set[int]]:
    """The prices that depend on the day: [line, first day, last day, amount, whether it is a penalty]. Also
    the ones with no last day of their own, and the ids of those that follow each other as steps of one price."""
    steps = []
    for i, line in enumerate(lines, 1):
        spans, amount = _spans_of_time(line), _step_amount(line)
        # A line with two dates or two amounts says more than one thing, so it is left as it is.
        if len(spans) == 1 and amount and not _fines_in(line) and len(_named_days(line)) == (2 if all(spans[0][:2]) else 1):
            steps.append([i, *spans[0][:2], amount, bool(_WITH_FINE.search(nfc(line)))])
    steps += [[i, first, None, amount, True] for i, first, amount in _after_the_due_date(lines, on_top=False)]
    opened = [s for s in steps if s[1] and not s[2]]
    ladder = {id(s) for s in opened if any(o[1] != s[1] and _one_price(o, s, lines) for o in opened)}
    for a in steps:
        for b in steps:
            if a is not b and a[2] and b[1] and 0 <= (b[1] - a[2]).days <= 1 and _one_price(a, b, lines):
                ladder |= {id(a), id(b)}
    for s in opened:  # it lasts until the next step starts
        s[2] = min((o[1] - timedelta(1) for o in steps if o[1] and o[1] > s[1] and id(o) in ladder), default=None)
    return steps, opened, ladder


_DUE = _rx(r"শেষ\s*(?:তারিখ|দিন|সময়)|\b(?:last|due|closing) (?:date|day)\b|\bdue (?:on|by)\b|\bdeadline\b", re.I)
_PAST_DUE = _rx(r"(?:নির্ধারিত|শেষ|উক্ত|এই|উল্লিখিত)\s*(?:তারিখ|সময়|সময়সীমা)(?:ের|র)?\s*পর|\bafter (?:the )?(?:due|last|closing|said|above|that|this) (?:date|day)\b", re.I)


_ABOUT_MONEY = _rx(r"টাকা|ফি(?![\u0980-\u09FF])|বেতন|বিল|কিস্তি|পরিশোধ|জমা|ভর্তি|ভাড়া|রিটার্ন|প্রিমিয়াম|\b(?:tk|taka|fees?|bills?|pay\w*|paid|dues?|deposit\w*|premium|instal?lments?|rent|returns?|(?:re-?)?admission)\b", re.I)


def _fines_in(line: str) -> set[str]:
    """The amounts that are only a fine: "a fine of Tk 100" is added to the price, "Tk 950 with the late fee" is all of
    it. Taken for a price, the fine was the whole of it: "until the 15th Tk 850, after that Tk 100"."""
    line = nfc(line)
    if _WITH_FINE.search(line) or _WITHOUT_FINE.search(line):
        return set()
    return {n for m in _FINE_OF.finditer(_scan_dates(line)[1]) for n in numbers(m[1] or m[2]) if len(n) >= 3 or _MONEY.search(m[0])}


def _fine_on_top(line: str) -> str | None:
    """That amount, if the line gives no other."""
    fines = _fines_in(line)
    return fines.pop() if len(fines) == 1 and {n for n in numbers(_scan_dates(nfc(line))[1]) if len(n) >= 3} <= fines else None


def _one_price(a: list, b: list, lines: list[str]) -> bool:
    """Tk 500 for the form until the 5th and Tk 12,000 for the course from the 6th aren't one price that rises.
    And with a fine it never gets cheaper: then the amount is only the fine."""
    before, after = sorted((a, b), key=lambda s: s[1] or date.min)
    low, high = sorted((int(a[3]), int(b[3])))
    return high <= 3 * low and not (int(after[3]) <= int(before[3]) and _LATE_FEE.search(nfc(lines[after[0] - 1])))


def _after_the_due_date(lines: list[str], on_top: bool) -> list[tuple[int, date, str]]:
    """Most bills: "Last date: 31/12/2026" in one line, and "after the due date Tk 3,168 is payable" in another.
    The line, its first day and the amount: the whole price, or only the fine that comes on top of it."""
    late = [(i, amount) for i, line in enumerate(lines, 1) if _PAST_DUE.search(nfc(line)) and not _named_days(line)
            and (amount := _fine_on_top(line) if on_top else not _fines_in(line) and _step_amount(line))]
    others = [line for line in lines if not _PAST_DUE.search(nfc(line))]
    due = {date(y, m, d) for line in others if _DUE.search(nfc(line)) for y, m, d, _ in _named_days(line) if y}
    due = due or {last for line in others if _ABOUT_MONEY.search(nfc(line)) and not _LOSS.search(nfc(line)) for _, last, _ in _spans_of_time(line) if last}
    return [(i, due.copy().pop() + timedelta(1), amount) for i, amount in late] if len(due) == 1 and len(late) == 1 else []


def _fines(lines: list[str]) -> list[tuple[int, date, str]]:
    """The same for "after 15 January 2027 a fine of Tk 100", which has its own date."""
    own = [(i, spans[0][0], amount) for i, line in enumerate(lines, 1)
           if (amount := _fine_on_top(line)) and len(spans := _spans_of_time(line)) == 1 and spans[0][0] and not spans[0][1]]
    return own + _after_the_due_date(lines, on_top=True)


def pay_once(actions: list[dict], lines: list[str]) -> list[dict]:
    """The model turns a price that rises with time into "1. pay 1,980. 2. pay 2,060. 3. pay 2,240", as if
    all three had to be paid. Say it as one step instead."""
    steps, _, ladder = _steps(lines)
    steps = sorted((s for s in steps if id(s) in ladder), key=lambda s: s[1] or date.min)
    prices = {s[3] for s in steps}
    about = [k for k, a in enumerate(actions) if prices & set(numbers(a["text"]))]
    if len(prices) < 2 or len(about) < 2 or len({n for k in about for n in numbers(actions[k]["text"])} & prices) < 2:
        return actions

    def when(first: date | None, last: date | None) -> str:
        day, word = (last, "পর্যন্ত") if last else (first - timedelta(1), "এর পরে")
        return f"{day.day} {_BN_MONTHS[day.month - 1]} {day.year} {word}"

    text = "টাকা একবারই দিতে হবে। কত, তা দিনের উপর: " + ", ".join(f"{when(first, last)} {int(amount):,} টাকা" for _, first, last, amount, _ in steps) + "।"
    once = {"text": nfc(text), "lines": [s[0] for s in steps]}
    return [once if k == about[0] else a for k, a in enumerate(actions) if k == about[0] or k not in about]


def forgotten_amounts(raw: dict, lines: list[str], skip: set[int]) -> list[dict]:
    """The amounts of the card. If the model left out every amount of the paper, the lines that give just one: the card of
    a loan didn't say how much the instalment is."""
    money = [(i, amount) for i, line in enumerate(lines, 1) if i not in skip and _MONEY.search(nfc(line)) and (amount := _step_amount(line))]
    said = {n for key in ("summary", "actions", "deadlines", "amounts") for item in raw[key] for n in numbers(nfc(str(item["text"])))}
    if raw["amounts"] or said & {amount for _, amount in money}:
        return raw["amounts"]

    def text(line: str, amount: str) -> str:
        short = re.search(r"[\u0980-\u09FF]{3}", line) and len(line.split()) <= 8
        return re.sub(r"\s*[:|]\s*", " ", nfc(line)).strip(" ।") if short else nfc(f"কাগজে {int(amount):,} টাকার কথা লেখা আছে")
    return [{"text": text(lines[i - 1], amount), "lines": [i]} for i, amount in money[:3]]


def _price_steps(out: AskedDay, day: date, lines: list[str], name) -> None:
    """ "Up to 30/12 | 1,980", "31/12 to 15/01 | 2,060", "after 15/01 | 2,240": only one of them counts on a
    given day. Told "this doesn't apply on the 5th", the model still gave its amount in 5 of 6 answers. So
    the steps that don't count are left out, and the one that does is marked."""
    steps, opened, ladder = _steps(lines)
    here = [s for s in steps if (id(s) in ladder or s[4]) and (not s[1] or s[1] <= day) and (not s[2] or day <= s[2])]
    for s in steps:
        i, first, last, amount, fine = s
        if s in here:
            out.applies.add(amount)
            out.lines[i - 1] = f"[applies on {name(day)}] {lines[i - 1]}"
        # "Tk 3,600 can be paid from 10 January" is the answer to "can I pay on the 5th?", so a lone line stays.
        elif id(s) in ladder and here or first and day < first and (fine or id(s) in ladder and s in opened):
            out.other.add(amount)
            if len(lines[i - 1].split()) > 20:  # it can say more than the price, such as where to pay
                out.lines[i - 1] = f"[does NOT apply on {name(day)}] {lines[i - 1]}"
                continue
            when = f"after {name(first - timedelta(1))}" if s in opened else f"from {name(first)} to {name(last)}" if first else f"until {name(last)}"
            out.lines[i - 1] = f"[left out: only for the time {when}]"
            out.notes = [n for n in out.notes if not n.endswith(f"(line {i})")]
    out.other -= out.applies
    later, fines = {(s[0], s[3], False) for s in here if s[1]}, _fines(lines)
    later = later or {(i, amount, True) for i, first, amount in fines if first <= day}
    out.late = later.pop() if len(later) == 1 else None
    for i, first, _ in fines:
        if out.lines[i - 1] == lines[i - 1]:
            out.lines[i - 1] = f"[{'applies on' if first <= day else 'does NOT apply on'} {name(day)}] {lines[i - 1]}"


_WITHIN = _rx(r"(?:দিন|দিবস|সপ্তাহ|মাস|ঘণ্টা)(?:ের|র)?\s*(?:মধ্যে|ভিতরে|ভেতরে)|\bwithin\b", re.I)


_SAME_DAY = _rx(r"(?<![\u0980-\u09FF])(?:আজ(?:ই|কে|কেই)?|অদ্য|এখনই)(?![\u0980-\u09FF])|\b(?:today|tonight|same day|immediately)\b", re.I)


_SO_MANY_DAYS = _rx(r"\d\s*(?:\([^)]*\)\s*)?(?:(?:working|business|calendar)\s+)?(?:days?|weeks?|months?|কার্য|দিন(?!াঙ্ক)|দিবস|সপ্তাহ|মাস(?!িক))", re.I)


def copy_date(claim: str, sources: list[str], lines: list[str]) -> str:
    """The model wrote "pay by 26/12/2026" when the line says 24/12/2026. If the claim's one date is nowhere in the
    paper, and the cited lines have just one, use that one. Not if it may have counted days: "within 15 days from
    1 January", or "from the 14th" for "after the 13th"."""
    text = nfc(claim)
    said, rest = _scan_dates(text)
    real = {date(y, m, d) for s in sources for y, m, d, _ in _named_days(s) if y}
    if len(said) != 1 or len(real) != 1 or any(_SO_MANY_DAYS.search(nfc(s).translate(BN_DIGITS)) for s in sources):
        return claim
    [((start, end), y, m, d)], [day] = said, real
    near = _nearest(y, m, d, [day])
    if _date_in(y, m, d, " | ".join(lines)) or not near or abs((near - day).days) == 1:
        return claim
    # "১০ জানুয়ারির মধ্যে": the ending stays.
    ending = re.search(r"(?<=[\u0980-\u09FF])(?:র|তে)$", text[start:end])
    return f"{text[:start]}{_bn_day(day)}{f' {day.year}' if y else ending[0] if ending else ''}{text[end:]}"


def _is_letters_date(iso: str, claim: str, sources: list[str]) -> bool:
    """The model sometimes gives the day the letter was written as the last day, mostly for "within 30 days". It is
    only right if the letter says "tonight"."""
    if not _ISO.fullmatch(iso):
        return False
    here = [_own_date(nfc(s)[:start], y, m, d) for s in sources for start, y, m, d in _dates_in(s) if (m, d) == (int(iso[5:7]), int(iso[8:]))]
    # "Day of the hearing" stays, also when that day has passed: only a "last day" can't be the letter's own.
    return bool(here) and all(here) and bool(_WITHIN.search(claim) or _LAST_DAY.search(claim) and not any(_SAME_DAY.search(nfc(s)) for s in sources))


def _in_doubt(numbers_used: set[str], ids: list[int], unsure: dict[int, list[str]]) -> bool:
    return any(numbers_used & set(unsure.get(i, [])) for i in ids)


# ---------- "with penalty" or "without penalty" ----------
# The model swaps these two, and then the listener pays late or pays too much.

_FINE = r"(?:জরিমানা|বিলম্ব\s*(?:মাশুল|ফি)|সারচার্জ|late\s*(?:fee|fine|payment\s*(?:charge|fee|surcharge))|penalt(?:y|ies)|surcharge|fine)"
_WITHOUT_FINE = _rx(rf"{_FINE}(?:র|য়)?\s*(?:ছাড়া|ব্যতীত|ব্যতিত|ব্যতিরেকে|বাদে|বিহীন|মুক্ত|না দিয়ে)|বিনা\s*{_FINE}(?:য়)?"
                    rf"|\b(?:without|excluding|no)\s+(?:any\s+|a\s+|the\s+)?{_FINE}", re.I)
_WITH_FINE = _rx(rf"{_FINE}\s*(?:সহকারে|সহ|সমেত|দিয়ে)|\b(?:with|including|plus)\s+(?:any\s+|a\s+|the\s+)?{_FINE}", re.I)
_FINE_WORD = rf"(?:(?<![a-z])(?:{_FINE})s?(?![a-z])|(?:লেট|দেরির|বিলম্ব)\s*(?:ফি|চার্জ)|ফাইন|অতিরিক্ত|বাড়তি|\b(?:late|delay) charges?\b|\b(?:extra|additional)\b)"
_LATE_FEE = _rx(_FINE_WORD, re.I)
# "a fine of Tk 100", "১০০ টাকা জরিমানা": the amount is the fine itself
_FINE_OF = _rx(rf"{_FINE_WORD}[\s:=(@-]*(?:(?:of|is|at|will|shall|be|charged?|imposed|added|levied|applicable|payable|amounting|amount|sum|fee|to|a|হিসেবে|হিসাবে|বাবদ|হবে|হলো|মাত্র|আরও|আরো)[\s:=(@-]+){{0,5}}"
               r"(?:tk\.?|taka|bdt|৳|টাকা)?[\s.:=-]*(\d[\d,]*)(?!\s*%)"
               rf"|(\d[\d,]*)(?:\.\d+)?\s*(?:/[-=])?\s*(?:tk\b|taka|bdt|টাকা)?\s*(?:/[-=])?\s*(?:(?:per|each|every|a|as|day|will|shall|be|is|added|charged|হারে|করে|প্রতিদিন|প্রতি|দিন|মাত্র)\s+){{0,5}}{_FINE_WORD}", re.I)
_AFTER = _rx(r"^\s*(?:ইং\s*|তারিখ(?:ের)?\s*)?(?:এর|র|ের)?\s*(?:পর(?:ে|বর্তী)?|onwards?)(?![a-z\u0980-\u09FF])", re.I)
_CLAUSE = _rx(r"([।;,](?=\s)|\s(?:এবং|আর|কিন্তু|তবে|and|but)\s|না\s*(?:দিলে|করলে|পারলে))")


def _fine_facts(text: str, iso: str | None = None) -> dict:
    """What a piece of text says about each date and amount in it: {"2180": True} means with
    a penalty. "With penalty after 28 December" makes 28 December a day without one.
    Empty if the text says neither, or both."""
    text = nfc(text)
    fined = bool(_WITH_FINE.search(text))
    if fined == bool(_WITHOUT_FINE.search(text)):
        return {}
    dates, rest = _scan_dates(text)
    facts: dict = {}
    for (start, end), _, month, day in dates:
        late = _AFTER.match(text[end:]) or re.search(r"\bafter\s+(?:the\s+)?$", text[:start], re.I)
        facts[month, day] = fined != bool(late)
    if iso and not dates and _ISO.fullmatch(iso):
        facts[int(iso[5:7]), int(iso[8:])] = fined
    return facts | {n: fined for n in numbers(rest) if len(n) >= 3}


def fix_penalty(claim: str, lines: list[str], sources: list[str], iso: str | None = None) -> tuple[str, bool]:
    """The claim, with the penalty words put right if the paper clearly says the opposite
    about the same date or amount. False if they are wrong and can't be put right."""
    if not (_WITH_FINE.search(claim) or _WITHOUT_FINE.search(claim)):
        return claim, True
    truth: dict = {}
    for line in with_headings(lines):
        both = _WITH_FINE.search(line) and _WITHOUT_FINE.search(line)
        for part in line.split(" | ") if both else [line]:
            for key, fined in _fine_facts(part).items():
                truth[key] = fined if truth.get(key, fined) == fined else None  # the paper says both: unknown
    for line in lines:  # "after 7 January a fine of Tk 500": the 7th itself is the last day without one
        for (start, end), _, month, day in _scan_dates(line)[0] if _fines_in(line) else []:
            if _AFTER.match(nfc(line)[end:]) or re.search(r"\bafter\s+(?:the\s+)?$", nfc(line)[:start], re.I):
                truth[month, day] = False if not truth.get((month, day)) else None
    cited = {bool(_WITH_FINE.search(s)) for s in sources if bool(_WITH_FINE.search(s)) != bool(_WITHOUT_FINE.search(s))}

    out, fine, backed, bare = [], True, False, False
    for part in _CLAUSE.split(claim):
        with_it, without = _WITH_FINE.search(part), _WITHOUT_FINE.search(part)
        facts = _fine_facts(part, iso)
        agree = [truth[key] == fined for key, fined in facts.items() if truth.get(key) is not None]
        if agree and not any(agree):
            part = _WITH_FINE.sub("জরিমানা ছাড়া", part) if with_it else _WITHOUT_FINE.sub("জরিমানাসহ", part)
        elif not all(agree):
            fine = False
        backed = backed or bool(agree)
        bare = bare or (not agree and bool(with_it) != bool(without) and cited == {not with_it})
        out.append(part)
    # "Pay with penalty", with no date or amount to compare, from a line that says "without".
    return "".join(out), fine and (backed or not bare)


# ---------- by when, or something is lost ----------
# "The premium falls due on 5 January. If it is not received by 4 February the policy will lapse." The model
# sometimes wrote "cancelled if not paid by 5 January".

_LOSS = _rx(r"বাতিল|বিচ্ছিন্ন|তামাদি|বাজেয়াপ্ত|মামলা|খালি|কেটে দেওয়া|কাটা (?:হবে|হইবে|যাবে)|(?<![\u0980-\u09FF])বন্ধ(?![\u0980-\u09FF])|\b(?:lapse[sd]?|cancel\w*|disconnect\w*|terminat\w*|forfeit\w*|vacant|void|suspend\w*|closed)\b", re.I)
_IF_NOT_DONE = _rx(r"\b(?:if|unless)\b|\bfailing\b|না\s*(?:দিলে|দেওয়া হলে|করলে|করিলে|পেলে|পাইলে|হলে|হইলে|পাওয়া গেলে)", re.I)
_BY_OR_ELSE = _rx(r"\s*(?:-?এর|র|ের)?\s*মধ্যে\s+(?:[^\s।,\d]+\s+){0,5}?(?:[\d০-৯,]+\s+টাকা\s+(?:[^\s।,\d]+\s+){0,3}?)?না\s+(?:দিলে|করলে|পেলে|হলে)(?![\u0980-\u09FF])")
_NOT_LOST = _rx(r"(?:হবে|হইবে|যাবে|করবে|হয়)\s+না(?![\u0980-\u09FF])")


def _loss_day(text: str, lines: list[str], hidden: set[int]) -> tuple[str, int]:
    """The claim with the right day in "if not paid by ..., it is cancelled", and the line that says so (0: nothing
    to put right). Only if one line of the paper gives such a day."""
    known = {(last, i) for i, line in enumerate(map(nfc, lines), 1) if i not in hidden and _LOSS.search(line) and _IF_NOT_DONE.search(line)
             for _, last, _ in _spans_of_time(line) if last}
    if len(known) != 1:
        return text, 0
    [(day, at)] = known
    out, changed = [], False
    for part in re.split(r"(?<=[।!?])\s+", nfc(text)):
        days = _scan_dates(part)[0]
        wrong = [(start, end) for (start, end), y, m, d in days if (m, d) != (day.month, day.day) and (or_else := _BY_OR_ELSE.match(part[end:]))
                 and _LOSS.search(part[end + or_else.end():]) and not _NOT_LOST.search(part[end + or_else.end():])]
        if len(wrong) == 1:
            [(start, end)] = wrong
            for (a, b), _, m, d in reversed(days):  # "...it will be cancelled by 4 February": the day is said once
                if a > end and (m, d) == (day.month, day.day) and (by := _BY_THEN.match(part[b:])):
                    part = part[:a] + part[b + by.end():].lstrip()
            part, changed = f"{part[:start]}{_bn_day(day)} {day.year}{part[end:]}", True
        out.append(part)
    return (" ".join(out), at) if changed else (text, 0)


# What an amount is called, in the claim and in the paper: left to pay, the whole bill, or paid before.
_LABELS = [(_rx(r"বাকি|বকেয়া|অবশিষ্ট|(?:দিন|দেবেন|দিবেন)(?![\u0980-\u09FF])|দিতে হবে|পরিশোধ কর", re.I), _rx(r"\b(?:net payable|balance(?: due)?|outstanding|(?:amount|total) due|(?:over)?due amount|arrears?)\b|বাকি|বকেয়া|অবশিষ্ট|নিট", re.I)),
           (_rx(r"মোট(?=[^\d]{0,12}বিল)|(?<=বিল )(?:হয়েছে )?মোট|পুরো বিল", re.I), _rx(r"\b(?:gross total|total bill|gross)\b|মোট বিল", re.I)),
           (_rx(r"আগে|অগ্রিম|অ্যাডভান্স|ইতিমধ্যে", re.I), _rx(r"\badvance\b|\b(?:already|previously) paid\b|অগ্রিম", re.I))]


_SINCE_LETTER = _rx(r"\b(?:date|issue|receipt) of (?:this|the) (?:notice|letter|memo|order)|(?:নোটিশ|পত্র|চিঠি|বিজ্ঞপ্তি)(?:টি|র|ের)?\s*(?:জারির|ইস্যুর|প্রাপ্তির|পাওয়ার)?\s*(?:তারিখ|পর)", re.I)
_CODE = re.compile(r"(?<![A-Za-z\d])(?=[A-Z\d-]*[A-Z])(?=[A-Z\d-]*\d)[A-Z\d][A-Z\d-]{3,}[A-Z\d](?![A-Za-z\d])")


_NUMBERED = _rx(r"(?<![\u0980-\u09FF])([\u0980-\u09FF]+)\s*(?:নং|নম্বর)\s*([\d০-৯]{1,4})(?![\d০-৯])")


def _same_label(text: str, ids: list[int], lines: list[str], hidden: set[int]) -> list[int]:
    """ "Pay the remaining 16,450 at the counter" cites the line about the counter, not "Net payable | 16,450".
    Add that line, if it is the only one with the amount and calls it the same thing as the claim does."""
    if not ids:
        return ids
    cited = {n for i in ids for n in numbers(lines[i - 1])}
    plain, more = _scan_dates(text)[1].translate(BN_DIGITS), set()
    amounts = [m for m in re.finditer(r"\d[\d,]*\d(?:\.\d+)?", plain)]
    for k, m in enumerate(amounts):
        [amount, *_] = numbers(m[0]) or [""]
        if len(amount) < 3 or amount in cited:
            continue
        # The words around this amount, up to the next one or the end of the sentence.
        before = re.split(r"[।;]", plain[amounts[k - 1].end() if k else 0:m.start()])[-1]
        after = re.split(r"[।;,]", plain[m.end():amounts[k + 1].start() if k + 1 < len(amounts) else None])[0]
        found = [i for i, line in enumerate(lines, 1) if amount in numbers(_scan_dates(nfc(line))[1])]
        if len(found) == 1 and found[0] not in hidden and any(said.search(f"{before} {after}") and named.search(nfc(lines[found[0] - 1])) for said, named in _LABELS):
            more.add(found[0])
    if any(_SINCE_LETTER.search(nfc(lines[i - 1])) for i in ids):  # "within 30 days of 21 December": the date of the letter is at its top
        days = {(m, d) for _, _, m, d in _dates_in(text)}
        more |= {i for i, line in enumerate(map(nfc, lines), 1) if i not in hidden and any((m, d) in days and _own_date(line[:start], y, m, d) for start, y, m, d in _dates_in(line))}
    for m in _NUMBERED.finditer(text):  # "House no. 12" is on the line above the one about the rent
        same = [i for i, line in enumerate(map(nfc, lines), 1) if any((x[1], x[2].translate(BN_DIGITS)) == (m[1], m[2].translate(BN_DIGITS)) for x in _NUMBERED.finditer(line))]
        if len(same) == 1 and same[0] not in hidden:
            more.add(same[0])
    for code in _CODE.findall(text):  # "tracking ID N7F2K9": its digits are on the line that gives the code
        if not any(code in lines[i - 1] for i in ids):
            more |= {i for i, line in enumerate(lines, 1) if code in line and i not in hidden and len(_CODE.findall(line)) == 1}
    return sorted({*ids, *more})


def _slipped(text: str, iso: str | None, ids: list[int], lines: list[str], hidden: set[int]) -> list[int]:
    """The model cites the row above the one it read. If its dates and amounts aren't in the cited
    lines, but all of them are in just one line close by, that is the line it means."""
    def holds(sources: list[str]) -> bool:
        return numbers_match(text, sources) and (not iso or date_matches(iso, sources))

    dates, rest = _scan_dates(text)
    facts = {(m, d) for _, _, m, d in dates} | {n for n in numbers(rest) if len(n) >= 3} | ({(int(iso[5:7]), int(iso[8:]))} if iso and _ISO.fullmatch(iso) else set())
    if not ids or not facts or holds([lines[i - 1] for i in ids]):
        return ids
    # "26,450 is left to pay", when the cited line says 16,450, is a mistake and not a slip. So the cited
    # lines must have no date or amount of their own, or the right line must have both of the claim's.
    if len(facts) < 2 and any(_named_days(lines[i - 1]) or any(len(n) >= 3 and not re.fullmatch(r"(?:19|20)\d\d", n) for n in numbers(_scan_dates(lines[i - 1])[1])) for i in ids):
        return ids
    # A last date may be found anywhere in the paper, as long as only one line has it.
    first, last = (1, len(lines)) if iso else (max(1, ids[0] - 4), min(len(lines), ids[-1] + 4))
    near = [i for i in range(first, last + 1) if i not in ids and i not in hidden and holds([lines[i - 1]])
            and not (iso and _is_letters_date(iso, text, [lines[i - 1]]))]
    return sorted([*ids, *near]) if len(near) == 1 else ids


_IF_YOU_DONT = _rx(r"(?<![\u0980-\u09FF])না\s+[\u0980-\u09FF]+লে(?![\u0980-\u09FF])|(?:দেরি|বিলম্ব)\s*(?:করলে|হলে|হয়ে গেলে)")
_ELSE = (r"\b(?:if|unless|otherwise|fail\w*|default\w*|late|delay\w*|penalt\w*|fines?|surcharge|cancel\w*|disconnect\w*|lapse\w*|legal|forfeit\w*)\b"
            r"|(?<![\u0980-\u09FF])না\s+[\u0980-\u09FF]+লে|অন্যথায়|নতুবা|নইলে|ব্যর্থ|বিলম্ব|জরিমানা|মাশুল|সারচার্জ|বাতিল|বিচ্ছিন্ন|মামলা|অনুপস্থিত|(?<![\u0980-\u09FF])বন্ধ")
_MAY_MEAN_IT = _rx(rf"{_ELSE}|\b(?:not?|cannot|without|only|after|upon|avoid|until|miss\w*|absen\w*|vacant|void|mandatory|compulsory|required)\b"
                   r"|(?<![\u0980-\u09FF])(?:না|নেই|নয়|পরে?|শুধু|কেবল|খালি)(?![\u0980-\u09FF])|ছাড়া|ব্যতীত|এড়া|বাধ্যতামূলক|আবশ্যক", re.I)
_OR_ELSE = _rx(_ELSE, re.I)


def without_made_up_ifs(items: list[dict], lines: list[str]) -> list[dict]:
    """ "If you don't have the operation you have to pay the rest." The model likes to end with what happens otherwise, and
    makes it up if the paper doesn't say. Such a sentence goes, unless the cited lines, or any line about a fine or a loss, can mean it."""
    real = any(_OR_ELSE.search(nfc(line)) for line in lines)
    return [i for i in items if real or not _IF_YOU_DONT.search(nfc(str(i["text"]))) or any(_MAY_MEAN_IT.search(nfc(lines[n - 1])) for n in i["lines"] if 1 <= n <= len(lines))] or items


_LAST_DAY = _rx(r"শেষ\s*(দিন|তারিখ|সময়)")
_MEETING = _rx(r"\b(?:come|attend\w*|appear\w*|visit|hearing|held|report to|appointment|review)\b|হাজির|উপস্থিত|আসবেন|আসিবেন|অনুষ্ঠিত|শুনানি|সাক্ষাৎ", re.I)
_NOT_MEETING = _rx(r"শেষ|\b(?:last|due|deadline)\b", re.I)
_ON_BEFORE = re.compile(r"\bon\s+(?:[A-Z][a-z]+day,?\s+)?$")
_ON_AFTER = _rx(r"^\s*(?:ইং\s*)?তারিখে?(?![\u0980-\u09FF]|\s+(?:মধ্যে|পর্যন্ত|থেকে|হতে|হইতে))")
_SINCE = _rx(r"^\s*(?:-?এর|র|ের)?\s*পর\s*(?:থেকে|হতে)")


def _plain_month(text: str, m: int) -> str:
    """ "২১ জানুয়ারির" -> "২১ জানুয়ারি", at the end of the text."""
    return re.sub(r"[\u0980-\u09E3]+$", _BN_MONTHS[m - 1], text)


_BY_THEN = _rx(r"^\s*(?:-?এর|র|ের)?\s*মধ্যে(?:ই)?")
_BY_OR_BEFORE = _rx(r"^\s*(?:-?এর|র|ের)?\s*(?:মধ্যে|আগে)(?:ই)?")


def _right_day(text: str, iso: str | None, sources: list[str]) -> tuple[str, str | None] | None:
    """The claim and its date, with a mix-up about the date put right. None if the "last day" is really
    the day something starts: the card then lists it with the other dates."""
    if iso and _LAST_DAY.search(text):
        limits = [(first and first.isoformat(), last and last.isoformat()) for line in sources for first, last, _ in _spans_of_time(line)]
        ends = {last for first, last in limits if first == iso}
        if ends and iso not in {last for _, last in limits}:
            # "16/01 to 31/01 | 2,240": the last day is the 31st. "From 1 April" has none.
            if len(ends) > 1 or None in ends:
                return None
            [iso] = ends
    # "Come on 5 January" is not "by 5 January": someone could go to court on the wrong day.
    fixed = {(m, d) for line in map(nfc, sources) if _MEETING.search(line) and not _NOT_MEETING.search(line)
             for (start, end), _, m, d in _scan_dates(line)[0] if _ON_BEFORE.search(line[:start]) or _ON_AFTER.match(line[end:])}
    if iso and _ISO.fullmatch(iso) and (int(iso[5:7]), int(iso[8:])) in fixed:
        text = _LAST_DAY.sub(r"\1", text)
    starts = {(first.month, first.day) for line in sources for first, _, span in _spans_of_time(line) if first and (first.month, first.day) in {(m, d) for at, _, m, d in _scan_dates(line)[0] if at[0] == span[0]}}
    for (start, end), _, m, d in reversed(_scan_dates(text)[0]):
        if (m, d) in starts and (after := _SINCE.match(text[end:])):
            text = f"{_plain_month(text[:end], m)} {nfc('থেকে')}{text[end + after.end():]}"  # "from 10 January", not "after"
        if (m, d) in fixed and (by := _BY_THEN.match(text[end:])):
            text = f"{_plain_month(text[:end], m)} {nfc('তারিখে')}{text[end + by.end():]}"
    return text, iso


def ground(items: list[dict], lines: list[str], unsure: dict[int, list[str]] | None = None, hidden: set[int] = frozenset(), asked: bool = False) -> list[dict]:
    """Replace the model's line numbers with the real lines. A claim that cites
    no real line is dropped. It is marked if its numbers aren't in those lines,
    or if the two readings of the paper disagree on them (`unsure`). In the answer to a question (`asked`)
    a date or amount that isn't in the paper can come from the question, so it is marked and never put right."""
    out, seen = [], set()  # the model sometimes repeats an item
    for item in items:
        whole = str(item.get("text") or "")
        item = {**item, "text": _without_proof(whole)}
        ids = sorted({i for i in (*item.get("lines", []), *_lines_named(whole, lines) - set(hidden)) if isinstance(i, int) and 1 <= i <= len(lines)})
        said, at = ("", 0) if asked else _loss_day(str(item.get("text") or ""), lines, hidden)
        if at and ids:
            item, ids = {**item, "text": said}, sorted({*ids, at})
        ids = _slipped(nfc(str(item.get("text") or "")), item.get("date_iso"), ids, lines, hidden)
        ids = _same_label(nfc(str(item.get("text") or "")), ids, lines, hidden)
        sources = [lines[i - 1] for i in ids]
        text = join_split_numbers(copy_phone(str(item.get("text") or ""), sources), sources)
        text = text if asked else copy_amount(copy_date(text, sources, lines), sources, lines)
        # "Line 8 says that Block C need not pay": if nothing else is said, what the line says stays.
        text = tidy(text, lines) or tidy(_LINE_SAYS.sub("", nfc(text), count=1) if _LINE_SAYS.search(nfc(text)) else "", lines)
        text, penalty_ok = fix_penalty(text, lines, sources, item.get("date_iso"))
        if (right := _right_day(text, item.get("date_iso"), sources)) is None:
            continue
        text, iso = right
        if "date_iso" in item:
            item = {**item, "date_iso": iso}
        if not ids or not text or (text, item.get("date_iso")) in seen:
            continue
        seen.add((text, item.get("date_iso")))
        grounded = {"text": text, "sources": [{"n": i, "text": lines[i - 1]} for i in ids],
                    "check": not penalty_ok or not numbers_match(text, sources) or odd_phone(text)
                    or _in_doubt(set(numbers(text)) | _phones(text), ids, unsure or {})}
        if "date_iso" in item:
            iso = item["date_iso"]
            if iso and _is_letters_date(iso, text, sources):
                if not any(map(_WITHIN.search, map(nfc, [text, *sources]))):
                    continue  # without its date the entry says nothing
                iso = None
            ok = bool(iso) and date_matches(iso, sources)
            grounded["date_iso"] = iso if ok else None
            if ok and penalty_ok and grounded["check"]:
                # The date is what counts here. "Last day for classes 1 to 10" is no reason to doubt it: the classes are on other lines.
                small = [n for line in lines for n in (*numbers(line), *_worded(line)) if len(n) <= 2]
                grounded["check"] = not numbers_match(text, [*sources, " | ".join(small)]) or _in_doubt(set(numbers(text)), ids, unsure or {})
            # "Within 24 hours" has no date to get wrong, so a made-up one is just removed.
            grounded["check"] = grounded["check"] or (bool(iso) and not ok and _has_date(sources) and not (any(map(_WITHIN.search, map(nfc, sources))) and not any(map(_dates_in, sources)))) or (
                ok and _in_doubt(_date_numbers(iso), ids, unsure or {}))
        out.append(grounded)
    return out
