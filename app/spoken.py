"""How to say what is written. The screen keeps the text as it is; only the voice gets this.

Heard word for word, Bulbul read "২য়" as "দুইও", "১লা জানুয়ারি" as "একলা" (alone), "৯:৩০টায়" as "নয় ত্রিশটায়",
"২৬/১২/২৬" as "ছাব্বিশ বাই বারো বাই ছাব্বিশ" and "৳১,২৫,০০০" as "এক পঁচিশ হাজার". Phone numbers and
amounts such as "১,২৫,০০০ টাকা" were right, so they are left alone."""

import re
from datetime import date

from .paper import _BN_MONTHS, _DATE_ISO, _DATE_NUMERIC, _MONTH, PART_OF_DAY, _rx, bangla_digits, nfc, part_of_day

_BN = r"[\u0980-\u09FF]"
# In Python \d is also ০-৯, and int("৯") is 9. But [0-5] is not ০-৫.

_SHORT = [(_rx(pattern), nfc(words)) for pattern, words in (
    (rf"(?<!{_BN})(?:মোঃ|মোহাঃ|মো[.:])\s*(?={_BN})|\b(?:Md|MD)\b\.?\s*(?=[A-Z][A-Za-z])", "মোহাম্মদ "),
    (rf"(?<!{_BN})মো[ছস](?:াঃ|া[.:]|াম্মদঃ)\s*(?={_BN})|\bMst\b\.?\s*(?=[A-Z])", "মোসাম্মৎ "),
    (rf"(?<!{_BN})ডা[ঃ.:]\s*(?={_BN})|\b(?:Dr|DR)\b\.?\s*(?=[A-Z][A-Za-z])", "ডাক্তার "),
    (rf"(?<!{_BN})প্রা[ঃ.:]", "প্রাইভেট"), (rf"(?<!{_BN})লি[ঃ.:](?!{_BN})", "লিমিটেড"), (rf"(?<!{_BN})কোং(?!{_BN})", "কোম্পানি"),
    (rf"(?<!{_BN})নং(?!{_BN})", "নম্বর"), (rf"(?<!{_BN})তাং(?!{_BN})", "তারিখ"),
    (rf"(?<=\d)\s*(?:ইং|খ্রি[ঃ.:]|খৃ[ঃ.:])(?!{_BN})", ""),
    (rf"(?<!{_BN})এ/সি(?!{_BN})|\bA/[Cc]\b", "অ্যাকাউন্ট"),
)]

_AMOUNT = r"\d[\d,]*(?:\.\d+)?"
_SIGN_FIRST = _rx(rf"(?:৳|\b(?:tk|taka|bdt)\b\.?)\s*({_AMOUNT}(?:\s*(?:লাখ|লক্ষ|কোটি|হাজার))?)(?:\s*/[-=])?(\s*টাকা)?", re.I)
_SLASH_DASH = _rx(rf"({_AMOUNT})\s*/[-=](\s*টাকা)?")

_TIME = _rx(rf"(?:(?<!{_BN})({PART_OF_DAY})\s+)?(?<![\d:/.,-])([01০১]?\d|[2২][0-3০-৩])([:.])([0-5০-৫]\d)(?![\d:/%]|\.\d|\s*ঘণ্টা)\s*(টায়|টার|টা|মিনিটে|মিনিটের|মিনিট|ঘটিকায়|ঘটিকার|ঘটিকা|-?এর|-?এ)?(?!{_BN})")
_CASE = {nfc(word): nfc(end) for end, words in (("য়", "টায় মিনিটে ঘটিকায় এ"), ("র", "টার মিনিটের ঘটিকার এর")) for word in words.split()}

_NTH = _rx(rf"(?<![\d.,/-])(\d{{1,2}})\s?(ম|য়|র্থ|ষ্ঠ|লা|রা|ঠা)(?!{_BN})")
_NTH_WORDS = {nfc(short): nfc(word) for short, word in (pair.split(">") for pair in (
    "1ম>প্রথম 2য়>দ্বিতীয় 3য়>তৃতীয় 4র্থ>চতুর্থ 5ম>পঞ্চম 6ষ্ঠ>ষষ্ঠ 7ম>সপ্তম 8ম>অষ্টম 9ম>নবম 10ম>দশম 1লা>পয়লা 2রা>দোসরা 3রা>তেসরা 4ঠা>চৌঠা").split())}

_DAYS_APART = _rx(rf"(?<![\d/.,-])(\d{{1,2}})\s?[-–]\s?(\d{{1,2}})(?=\s*{_MONTH})", re.I)
_TIMES_APART = _rx(rf"(?<=:\d\d)\s*[-–]\s*(?=\d{{1,2}}:\d\d)|(?<=টা)\s*[-–]\s*(?=(?:(?:{PART_OF_DAY})\s+)?\d)")
# "Call 999": a short number people know digit by digit.
_HOTLINE = _rx(rf"(?<![\d,./-])(\d)(\d)(\d)(?=\s*(?:নম্বরে|-?এ)\s*(?:ফোন|কল|যোগাযোগ|জানা))|(?<=হেল্পলাইন )(\d)(\d)(\d)(?![\d,./-])|(?<=হটলাইন )(\d)(\d)(\d)(?![\d,./-])")
_HIDDEN = _rx(r"(সংখ্যা\s*)?,?\s*•+\s?(\d{4})(?!\d)")


def _date(m: re.Match) -> str:
    """২৬/১২/২৬ -> ২৬ ডিসেম্বর ২০২৬."""
    day, month, year = (m[3], m[2], m[1]) if m.re is _DATE_ISO else (m[1], m[3] or m[5], m[4] or m[6])
    try:
        d = date(int(year) + (2000 if len(year) == 2 else 0), int(month), int(day))
    except ValueError:
        return m[0]
    return f"{d.day} {_BN_MONTHS[d.month - 1]} {d.year}"


def _time(m: re.Match) -> str:
    """৯:৩০টায় -> সাড়ে ৯টায়, ১:৩০টা -> দেড়টা, ৯:২০ -> ৯টা ২০ মিনিট."""
    part, hour, minute, suffix = m[1], int(m[2]), int(m[4]), (m[5] or "").lstrip("-")
    if m[3] == "." and not part and suffix in ("", nfc("এ"), nfc("এর")):
        return m[0]  # 9.30 is more often a number
    if not part and (hour > 12 or hour == 0):
        part = part_of_day(hour)
    hour, end = hour % 12 or 12, _CASE.get(suffix, "")
    if minute in (0, 15, 30):
        words = {0: f"{hour}টা", 15: f"সোয়া {hour}টা", 30: {1: "দেড়টা", 2: "আড়াইটা"}.get(hour, f"সাড়ে {hour}টা")}[minute] + end
    elif minute == 45:
        words = f"পৌনে {hour % 12 + 1}টা{end}"
    else:
        words = f"{hour}টা {minute} মিনিট" + {"": "", nfc("য়"): "ে", nfc("র"): "ের"}[end]
    return f"{part} {words}" if part else words


def spoken(text: str) -> str:
    text = nfc(text)
    for pattern, words in _SHORT:
        text = pattern.sub(words, text)
    text = _SIGN_FIRST.sub(r"\1 টাকা", text)
    text = _SLASH_DASH.sub(r"\1 টাকা", text)
    text = _DATE_ISO.sub(_date, text)
    text = _DATE_NUMERIC.sub(_date, text)
    text = _TIMES_APART.sub(" থেকে ", text)
    text = _TIME.sub(_time, text)
    text = _NTH.sub(lambda m: _NTH_WORDS.get(f"{int(m[1])}{m[2]}", m[0]), text)
    text = _DAYS_APART.sub(r"\1 থেকে \2", text)
    text = _HOTLINE.sub(lambda m: " ".join(filter(None, m.groups())), text)
    # Without the dots, "passport no. ••••3456" sounds as if 3456 were the whole number.
    text = _HIDDEN.sub(lambda m: f"{m[1]}{m[2]}" if m[1] else f", শেষ ৪ সংখ্যা {m[2]}", text)
    return re.sub(r"\s+", " ", bangla_digits(nfc(text))).strip()
