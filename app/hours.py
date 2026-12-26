"""Hours and days of the week: "will there be power at 4 pm?", "can I go on Friday?" Sarvam 105B reads the hours in a paper
right, but the yes or no it put in front was often a guess, or it said the paper doesn't mention it. So the comparing is
done here, and the app says what the paper says."""

import re
from dataclasses import dataclass, replace
from datetime import date, timedelta

from .paper import (_BAD_THING, _DAY_ONLY, _DAY_WORDS, _I_DO, _IF_THEN, _IN_TWO_DAYS, _LATE_FEE, _MONEY, _PAST, _TAKA, _TODAY, _TOMORROW, _TOO_LATE, _UNTIL_AFTER, _UNTIL_BEFORE, AS_A_LIMIT, BN_DIGITS, AskedDay, _bn_day, _dates_in,
                    _fine_on_top, _in_doubt, _is_stop, _nearest, _own_date, _rx, _scan_dates, _spans_of_time, bangla_digits, nfc, numbers)
from .safety import _ASKS_IF_OFF, _ASKS_IF_ON, _EXEMPT

ALL_DAY = 24 * 60

# ---------- times ----------

# The parts of a day: how each is written, also in Latin letters, and its hours if no time is named.
_PARTS = {"ভোর": (r"ভোর|\bbhor", 4, 6), "সকাল": (r"সকাল|\bsh?okal|\bmorning", 6, 11), "দুপুর": (r"দুপুর|\bdupur", 12, 15),
          "বিকাল": (r"বিক[াে]ল|\bbik[ae]l|\bafternoon", 15, 18), "সন্ধ্যা": (r"সন্ধ্য[াে]|সন্ধা|\bsh?ondh?[yh]*[ao]|\bevening", 18, 20),
          "রাত": (r"রাত(?!ার)|\braat|\brat(?=\s*\d|e\b|er\b)|\bnight", 20, 24)}
_PART = {name: _rx(rf"(?<![\u0980-\u09FF])(?:{word})", re.I) for name, (word, *_) in _PARTS.items()}
_TIME = _rx(rf"(?:(?<![\u0980-\u09FF])(?P<part>{'|'.join(word for word, *_ in _PARTS.values())}|বেলা|\bbela)(?:ে|য়|বেলা|ey?\b|y\b)?\s*)?"
            r"(?P<less>সাড়ে|সোয়া|পৌনে|\bsh?are|\bsh?oya|\bpoune)?\s*(?<![\d:./])(?P<h>\d{1,2})(?:[:.](?P<m>[0-5]\d))?(?![\d/])"
            r"\s*(?P<unit>(?:টা|টো)(?!কা)|ঘটিকা|ta(?:y|r|i)?\b|[ap]\.?\s?m\b\.?|noon\b|o'?clock)?(?:\s*(?P<min>[0-5]?\d)\s*মি)?", re.I)
_HOUR_WORD = re.compile(rf"(?<![\u0980-\u09FF])({'|'.join(_DAY_WORDS[:12])})(?=\s?টা)")
_AT = _rx(r"^\s*(?:য়|র|তে|বাজে|দিকে|নাগাদ)")  # "২টায়" is a time, "২টা ছবি" isn't
_SIDE = _rx(r"^\s*(?:র|এর)?\s*(?:(?P<after>পরে?|por(?:e)?\b)|(?P<before>আগে|মধ্যে|age\b|moddhe\b))", re.I)


def _digits(text: str) -> str:
    """ "দশটায়" -> "10টায়", "দেড়টা" -> "1:30টা"."""
    text = nfc(text).translate(BN_DIGITS).replace(nfc("দেড়টা"), "1:30টা").replace(nfc("আড়াইটা"), "2:30টা")
    return _HOUR_WORD.sub(lambda m: str(next(n for n, w in enumerate(_DAY_WORDS, 1) if re.fullmatch(w, m[1]))), text)


@dataclass
class _Clock:
    span: tuple[int, int]
    minutes: list[int]  # after midnight. Two if it could be morning or evening, none if it could be two dates
    certain: bool  # it can't be "2 photos"


def _clocks(text: str) -> list[_Clock]:
    dates, out = [span for span, *_ in _scan_dates(text)[0]], []
    for m in _TIME.finditer(text):
        part, unit = m["part"] or "", (m["unit"] or "").lower()
        if any(a < m.end() and m.start() < b for a, b in dates) or not (unit or m["m"] and (part or ":" in m[0])) or int(m["h"]) > 24:
            continue  # "দুপুরে ২৩ নম্বর ওয়ার্ডে" is not 23 o'clock
        name = next((n for n, word in _PART.items() if word.match(part)), "বেলা" if part else "")
        h, more = int(m["h"]), int(m["m"] or m["min"] or 0)
        for word, step in (("সাড়ে|sh?are", 30), ("সোয়া|sh?oya", 15), ("পৌনে|poune", -15)):
            more += step if m["less"] and re.match(nfc(word), m["less"], re.I) else 0
        if h > 12 or unit == "noon":
            hours = [h]
        elif unit[:1] in ("a", "p"):
            hours = [h % 12 + (12 if unit[0] == "p" else 0)]
        elif name in ("ভোর", "সকাল"):
            hours = [h]
        elif name in ("দুপুর", "বেলা"):
            hours = [h if h >= 10 else h + 12]
        elif name in ("বিকাল", "সন্ধ্যা"):
            hours = [h % 12 + 12]
        elif name == "রাত":
            hours = [h + 12] if 6 <= h < 12 else []  # is "রাত ১টা, ২৭ ডিসেম্বর" early on the 27th or the 28th?
        else:
            hours = [h % 12, h % 12 + 12]
        out.append(_Clock(m.span(), [x * 60 + more for x in hours], bool(part or unit[:1] in ("a", "p", "n", "o") or unit in ("ঘটিকা", "tay", "tar", "tai") or _AT.match(text[m.end():]))))
    return out


def _bn_time(minutes: int) -> str:
    """570 -> "সকাল সাড়ে ৯টা"."""
    h, m = divmod(minutes, 60)
    part = next(name for until, name in ((4, "রাত"), (6, "ভোর"), (12, "সকাল"), (15, "দুপুর"), (18, "বিকাল"), (20, "সন্ধ্যা"), (25, "রাত")) if h < until)
    return f"{part} {_bn_hour((h - 1) % 12 + 1, m)}"


def _bn_hour(h: int, m: int) -> str:
    return ({(1, 30): "দেড়টা", (2, 30): "আড়াইটা"}.get((h, m))
            or {0: f"{h}টা", 15: f"সোয়া {h}টা", 30: f"সাড়ে {h}টা", 45: f"পৌনে {h % 12 + 1}টা"}.get(m, f"{h}টা {m} মিনিট"))


# ---------- days of the week ----------

_BN_WEEK = ["সোম", "মঙ্গল", "বুধ", "বৃহস্পতি", "শুক্র", "শনি", "রবি"]  # as in date.weekday()
_WEEKDAY = _rx(r"(?<![\u0980-\u09FF])(?:" + "|".join(f"(?P<d{n}>{word})" for n, word in enumerate((
    r"সোম|\bmon|\bsh?om(?=bar)", r"মঙ্গল|\btues?|\bmongol(?=bar)", r"বুধ|\bwed(?:nes)?|\bbudh?(?=bar)", r"বৃহস্পতি|বৃহঃ|\bthu(?:rs?)?|\bbri[a-z]*?(?=bar)",
    r"শুক্র|\bfri|\bsh?ukro(?=bar)", r"শনি|\bsat(?:ur)?|\bsh?oni(?=bar)", r"রবি|\bsun|\brobi(?=bar)")))
    + r")(?P<whole>\s?বার(?:ে|ের|েও|ও|ই)?|days?|bar(?:e|er)?)?(?![a-z\u0980-\u09FF])", re.I)
_TO = _rx(r"\s*(?:থেকে|হতে|হইতে|to|till|until|through|-|–|—)\s*", re.I)
_AND = _rx(r"\s*(?:,\s*)?(?:ও|এবং|and|&|or|বা|,|/)\s*", re.I)
_EXCEPT_AFTER, _EXCEPT_BEFORE = _rx(r"^\s*(?:ছাড়া|ব্যতীত|বাদে)"), re.compile(r"\b(?:except|excluding|other than)\s*(?:on\s*)?$", re.I)
_SHUT_AFTER = _rx(r"^[\s:,–-]*(?:সাপ্তাহিক\s*)?(?:ছুটি|বন্ধ|closed|off\b|holiday)", re.I)
_SHUT_BEFORE = _rx(r"(?:closed|holidays?|weekend|ছুটি|বন্ধ)\s*(?:on\b|:|-|–|\()?\s*$", re.I)


def _week(text: str) -> tuple[list[int], list[int], int]:
    """The days of the week in a text, the ones it calls closed, and where those are: "Sunday to Thursday (closed on Friday)"."""
    groups: list[list] = []  # [days, start, end, how many were named, whether "রবি" was written as "রবিবার"]
    for m in _WEEKDAY.finditer(text):
        n = next(i for i in range(7) if m[f"d{i}"])
        gap = text[groups[-1][2]:m.start()] if groups else ""
        if groups and _TO.fullmatch(gap):
            last = groups[-1][0][-1]
            days = [(last + k) % 7 for k in range(1, (n - last) % 7 + 1)]
        elif groups and _AND.fullmatch(gap):
            days = [n]
        else:
            groups.append([[n], *m.span(), 1, bool(m["whole"])])
            continue
        groups[-1][0] += days
        groups[-1][2:] = [m.end(), groups[-1][3] + 1, groups[-1][4] or bool(m["whole"])]
    named, shut, where = [], [], -1
    for days, start, end, count, whole in groups:
        if not whole and count == 1:  # রবি is also a phone company
            continue
        if _EXCEPT_AFTER.match(text[end:]) or _EXCEPT_BEFORE.search(text[:start]):
            days = [d % 7 for d in range(5, 12) if d % 7 not in days]
        if _SHUT_AFTER.match(text[end:]) or _SHUT_BEFORE.search(text[:start]):
            shut, where = shut + days, start
        else:
            named += days
    return list(dict.fromkeys(named)), list(dict.fromkeys(shut)), where


def _bn_week(days: list[int]) -> str:
    """[6, 0, 1, 2, 3] -> "রবিবার থেকে বৃহস্পতিবার"."""
    names = [f"{_BN_WEEK[d]}বার" for d in days]
    if len(days) > 2 and (first := next((d for d in days if {(d + k) % 7 for k in range(len(days))} == set(days)), None)) is not None:
        return "প্রতিদিন" if len(days) == 7 else f"{_BN_WEEK[first]}বার থেকে {_BN_WEEK[(first + len(days) - 1) % 7]}বার"
    return " ও ".join(filter(None, [", ".join(names[:-1]), names[-1]]))


# ---------- the paper ----------

_OPEN = _rx(r"খোলা|\bopen(?:s|ing)?\b|(?:অফিস(?:ের)?|দেখার|দেখাবার|সাক্ষাতের|ভিজিটের|লেনদেনের|যোগাযোগের|কাউন্টার(?:ের)?)\s*(?:সময়|টাইম)|রোগী দেখ|সময়সূচি"
            r"|(?:জমা|টাকা|বিল|ফি|ফরম)\s*(?:নেওয়া|নেয়া|দেওয়া|দেয়া|দিতে|গ্রহণ)|\b(?:office|visiting|business|banking|consultation|counter|chamber|working|service)\s+(?:hours?|time)"
            r"|\b(?:deposit(?:ed)?|accept(?:ed)?|collect(?:ed)?|submit(?:ted)?|receive[ds]?|paid|pay|settled)\b", re.I)
_TIME_LINE = _rx(r"^\W*(?:সময়(?:সূচি|সীমা)?|টাইম|time|timings?|hours)\s*[:：–-]", re.I)
_TO_DO = _rx(r"জমা|পরিশোধ|দিতে (?:হ|পার)|আবেদন|নবায়ন|ভর্তি|দাখিল|রেজিস্ট্রেশন|নিবন্ধন|প্রদান|\b(?:pay(?:ments?|able)?|paid|deposit(?:ed|s)?|submit(?:ted)?|submissions?|renew(?:als?|ed)?|apply"
             r"|applications?|regist(?:er|ered|ration)|enrol(?:l|led|ment)?|admission|collect(?:ed)?|return(?:ed)?|settled?|received?|completed?|accept(?:ed)?)\b", re.I)
_LAST_DAY = _rx(r"শেষ\s*(?:তারিখ|দিন|সময়)|\b(?:last (?:date|day)|due date|deadline)\b", re.I)
_NOT_YET = _rx(r"\bnot\b.*\b(?:until|till|(?<!on or )before)\b|(?:হবে|হইবে|যাবে|যাইবে)\s*না|\bvalid\b|মেয়াদ", re.I)  # "no payment until 10 January", "valid until ..."
_EVENT = _rx(r"পরীক্ষা|শুনানি|সাক্ষাৎকার|সভা|অনুষ্ঠান|ক্লাস|\b(?:exam|test|hearing|interview|meeting|ceremony|class|event|program)", re.I)  # half an hour late is too late
_KEEP_OFF = _rx(r"বন্ধ\s+(?:রাখুন|রাখবেন|রাখিবেন|রাখতে|রাখিতে|রেখে)")  # "keep your phone off"
_OFFICE = _rx(r"অফিস|দপ্তর|কার্যালয়|ব্যাংক|শাখা|কাউন্টার|স্কুল|বিদ্যালয়|কলেজ|হাসপাতাল|ক্লিনিক|দোকান|\b(?:office|bank|branch|counter|school|college|hospital|clinic|shop)", re.I)


@dataclass
class Window:
    """When something is open or cut off: "no water from 10 pm on the 27th to 4 pm on the 28th", "open 10 to 3, Sunday to Thursday"."""
    line: int
    shut: bool
    first: date | None
    last: date | None
    week: list[int]
    start: int = 0  # minutes after midnight
    end: int = ALL_DAY
    every_day: bool = True  # the hours are the same each day. If not, they are for the first and the last day
    unclear: bool = False  # there are hours, but which ones isn't clear
    plain: bool = False  # "Time: 9 am to noon", for the days that another line gives

    @property
    def days_only(self) -> bool:
        return not self.week and self.every_day and (self.start, self.end) == (0, ALL_DAY)

    @property
    def one_stretch(self) -> bool:
        """The same, but maybe with the hour it begins and ends: "3 January, 10:00 am to 20 January, 11:59 pm"."""
        return self.days_only or bool(not self.shut and self.first and self.last and not self.every_day)

    def text(self) -> str:
        start, end = _bn_time(self.start), _bn_time(self.end)
        if not self.every_day:
            return f"{f'{_bn_day(self.first)} {start} থেকে ' if self.first else ''}{_bn_day(self.last)} {end} পর্যন্ত"
        hours = f"{start} থেকে {end} পর্যন্ত" if (self.start, self.end) != (0, ALL_DAY) else ""
        if self.first and self.first == self.last:
            return f"{_bn_day(self.first)} {hours}"
        days = " ".join(filter(None, [self.first and f"{_bn_day(self.first)} থেকে", self.last and f"{_bn_day(self.last)} পর্যন্ত"]))
        return ", ".join(filter(None, [days, self.week and _bn_week(self.week), hours]))

    def covers(self, asked: "_Asked", today: date) -> str | None:
        """Whether the time in a question is "in" it, "out" of it, only in "part", "early": before the first day, or "late":
        after the last. None if it can't be said."""
        day, weekday = asked.day, asked.weekday
        if self.first or self.last:
            if day is None and weekday is not None:
                day = today + timedelta((weekday - today.weekday()) % 7)
            if day is None and asked.timed and self.first == self.last:  # "at 8 o'clock?" about a notice for one day
                day = self.first
            if day is None:
                return None
            if self.first and day < self.first or self.last and day > self.last:
                return "out" if self.shut else "late" if self.last and day > self.last else "early"
            if not self.first and not self.every_day and (day != self.last or not asked.timed):
                return None
            if self.days_only and not self.shut:
                return "in"
        if self.week:
            if weekday is None and not asked.timed:
                return None
            if weekday is not None and weekday not in self.week:
                return "out"
        if self.unclear:
            return "part"
        if not asked.timed and not self.shut:
            return "in" if self.week or self.one_stretch else None
        start = self.start if self.every_day or day == self.first else 0
        end = self.end if self.every_day or day == self.last else ALL_DAY

        def how(a: int, b: int) -> str:
            if a == b:
                return "in" if start <= a < end else "part" if a == end else "out"
            return "out" if b <= start or a >= end else "in" if start <= a and b <= end else "part"
        found = {how(*span) for span in asked.spans}
        return found.pop() if len(found) == 1 else "part"


def _near(lines: list[str], today: date) -> list[date]:
    """The paper's dates that have a year, or today: "28 December" is the one closest to them."""
    return [x for line in lines for _, y, m, d in _scan_dates(line)[0] if y and abs((x := date(y, m, d)) - today).days < 1000] or [today]


def _dated(line: str, near: list[date]) -> str:
    """ "28 December" -> "28 December 2026"."""
    line = _digits(line)
    for (_, end), y, m, d in reversed(_scan_dates(line)[0]):
        if y is None and (day := _nearest(y, m, d, near)) and not re.match(r" 20\d\d", line[end:]):
            line = f"{line[:end]} {day.year}{line[end:]}"
    return line


_HOURS_LONG = _rx(r"(?:পরবর্তী|একটানা|টানা|\bfor(?: the)?(?: next)?|\bthe next)\s*(\d{1,3})\s*(?:ঘণ্টা|ঘন্টা|hours?\b|hrs?\b)", re.I)


def _lasts(line: str) -> tuple[date, int, date, int] | None:
    """ "No water from 6 am on 25 December for the next 24 hours": when it starts and when it ends."""
    if not (m := _HOURS_LONG.search(line)):
        return None
    days, clocks = _scan_dates(line[:m.start()])[0], _clocks(line[:m.start()])
    if len(days) != 1 or not days[0][1] or len(clocks) != 1 or len(clocks[0].minutes) != 1:
        return None
    first, start = date(*days[0][1:]), clocks[0].minutes[0]
    more, end = divmod(start + int(m[1]) * 60, ALL_DAY)
    return (first, start, first + timedelta(more), end) if end else (first, start, first + timedelta(more - 1), ALL_DAY)


def _period(line: str) -> tuple[date | None, date | None] | None:
    """The first and the last day, if a line gives one stretch of days: "10 to 22 January", "by the 7th"."""
    limits, dates = _spans_of_time(line), _scan_dates(line)[0]
    if len(limits) == 1:
        return limits[0][:2]
    if len(limits) == 2 and limits[0][0] and not limits[0][1] and not limits[1][0]:  # "commences on 27 December and concludes on 7 January"
        return limits[0][0], limits[1][1]
    if not limits and len(dates) == 2 and dates[0][0] == dates[1][0] and dates[0][1] and re.search(nfc(r"থেকে|হতে|\bto\b|[-–]"), line[slice(*dates[0][0])]):
        return date(*dates[0][1:]), date(*dates[1][1:])  # "27 to 28 December"
    return None


def _window(n: int, line: str, near: list[date], simple: bool = False) -> Window | None:
    """`simple`: the paper is about no exam, hearing or closure, so "Time: 9 am to noon" is when to come."""
    line = _dated(line, near)
    shut, opens = _is_stop(line) and not _KEEP_OFF.search(line), bool(_OPEN.search(line)) and not _EVENT.search(line)
    if shut and (span := _lasts(line)):
        first, start, last, end = span
        return Window(n, True, first, last, [], start, end, first == last)
    to_do = not _NOT_YET.search(line) and bool(_TO_DO.search(line) or _LAST_DAY.search(line) and not _EVENT.search(line))
    plain = simple and not (shut or opens) and len(_clocks(line)) == 2 and bool(_TIME_LINE.search(line))
    # "Saturday to Wednesday: 9 am to 2 pm". But "7 am to 1 pm on Saturday, 2 January" can be about anything
    opens = opens or plain or not shut and not _EVENT.search(line) and len(_clocks(line)) == 2 and any(_week(line)[:2]) and not _scan_dates(line)[0]
    if not (shut or opens or to_do):
        return None
    days, seen = [], 0
    for (start, end), y, m, d in _scan_dates(line)[0]:
        if y and not _own_date(re.sub(r"^[\d/.-]+", "", line[seen:start]), y, m, d):
            days.append(((start, end), date(y, m, d)))
        seen = start
    limits, clocks = _spans_of_time(line), _clocks(line)
    if period := _period(line):
        first, last = period
    elif len(days) == 1 and not limits and to_do and _LAST_DAY.search(line):  # "Last date of payment: 31/12/2026"
        first, last = None, days[0][1]
    elif len(days) < 2 and not limits:
        first = last = days[0][1] if days else None
    else:
        return None
    named, closed, where = _week(_WEEKDAY.sub(lambda m: " " * len(m[0]) if _of_a_date(line, m, days) else m[0], line))
    if closed and clocks and (opens or where > clocks[-1].span[1]) or closed and named:  # "5 pm to 9 pm (Friday closed)"
        shut, opens, named = False, True, [d % 7 for d in range(5, 12) if d % 7 not in closed and (not named or d % 7 in named)]
    elif closed and clocks:
        return None
    out = Window(n, shut, first, last, named or closed, plain=plain)
    if not clocks and not shut and not out.week:  # "Pay by 7 January"
        return out if to_do and last and first != last else None
    if len(clocks) == 1 and days and last and not shut and (first is None or first == last) and _until(line, days[0][0], clocks[0].span):
        if len(clocks[0].minutes) != 1:
            return None
        out.first, out.end, out.every_day = None, clocks[0].minutes[0], False  # "by 24 December, 5 pm"
        return out
    # "Online application: 3 January, 10:00 am to 20 January, 11:59 pm"
    from_to = to_do and first and last and len(clocks) == 2 and any(clocks[0].span[1] <= a < clocks[1].span[0] for (a, _), *_ in _scan_dates(line)[0])
    if not (shut or opens or from_to):
        return None
    if len(clocks) == 2:
        gap = line[clocks[0].span[1]:clocks[1].span[0]]
        joined = _TO.fullmatch(re.sub(r"\bon\b|\bof\b|[,()|]", " ", _WEEKDAY.sub(" ", _scan_dates(gap)[1]), flags=re.I)) or (
            _AND.fullmatch(gap) and re.search(r"\bbetween\s*$", line[:clocks[0].span[0]], re.I))
        out.every_day = not any(clocks[0].span[1] <= a < clocks[1].span[0] for (a, _), _ in days)
        # "10 to 3 pm" starts in the morning, and "সকাল ১০টা থেকে ৪টা" ends in the afternoon: the shortest stretch by day.
        fits = [(a < 6 * 60, b - a, a, b) for a in clocks[0].minutes for b in (x or ALL_DAY for x in clocks[1].minutes) if b > a or not out.every_day]
        if joined and fits and (out.every_day or len(fits) == 1 and first and last):
            out.start, out.end = min(fits)[2:]
            return out
    out.every_day, out.unclear = True, bool(clocks)
    return out if out.week and not clocks or shut and first and last and first != last else None


def _of_a_date(line: str, weekday: re.Match, days: list) -> bool:
    """Whether "Monday" only says what day 28 December is."""
    return any(not line[min(end, weekday.end()):max(start, weekday.start())].strip(" ,()") for (start, end), _ in days)


def _until(line: str, day: tuple[int, int], clock: tuple[int, int]) -> bool:
    """Whether a day and an hour are the last moment: "by 24/12/2026, 5:00 PM", "২৪ ডিসেম্বর বিকাল ৫টার মধ্যে"."""
    a, b = min(day, clock), max(day, clock)
    if re.sub(r"\bat\b|\bon\b|[\s,()]", "", _WEEKDAY.sub("", line[a[1]:b[0]]), flags=re.I):
        return False
    return bool(_UNTIL_BEFORE.search(line[:a[0]]) or _UNTIL_AFTER.match(re.sub(r"^\s*র(?=\s)", "", line[b[1]:])))


# ---------- hearings, exams, appointments ----------

_MEETING = _rx(r"শুনানি|সাক্ষাৎ|ইন্টারভিউ|ভাইভা|(?<![\u0980-\u09FF])সভা(?!প)|মিটিং|হাজির|উপস্থিত|অ্যাপয়েন্টমেন্ট|বায়োমেট্রিক|পরীক্ষা|পরবর্তী\s*(?:ভিজিট|তারিখ)"
               r"|\b(?:next\s+(?:visit|date)|follow[- ]?up|hearing|interview|viva|meeting|exam(?:ination)?|appointment|biometric|appear(?:ance)?|attend(?:ance)?)\b", re.I)
_NO_MEETING = _rx(r"শেষ\s*(?:তারিখ|দিন|সময়)|জমা|(?<![\u0980-\u09FF])ফি(?![\u0980-\u09FF])|রিপোর্ট|ফলাফল|প্রকাশ|সংগ্রহ|ডেলিভারি"
                  r"|\b(?:last (?:date|day)|deadline|due|fees?|payments?|reports?|results?|deliver(?:y|ed)|collect(?:ed)?|publish(?:ed)?)\b", re.I)
_MOVED = _rx(r"শুরু|আরম্ভ|স্থগিত|বাতিল|পিছ|পরিবর্ত|\b(?:begins?|starts?|commences?|postponed|cancell?ed|rescheduled|shifted|moved)\b", re.I)


def _meeting(lines: list[str], near: list[date], today: date, skip: set[int]) -> Window | None:
    """The one day, and the hour, of a hearing, an exam or an appointment. None if there are more, or if it isn't fixed."""
    found = []
    for n, line in enumerate(lines, 1):
        if n in skip or not _MEETING.search(nfc(line)) or _NO_MEETING.search(nfc(line)):
            continue
        line = _dated(line, near)
        if not (days := {date(y, m, d) for _, y, m, d in _scan_dates(line)[0] if y}):
            continue
        if len(days) > 1 or _spans_of_time(line) or _MOVED.search(line):
            return None
        at = [c.minutes[0] for c in _clocks(line) if len(c.minutes) == 1]
        found.append(Window(n, False, *days, *days, [], *(at * 2 if len(at) == 1 else ())))
    found = sorted((w for w in found if w.first >= today), key=lambda w: w.days_only)  # the line with the hour first
    return found[0] if len({w.first for w in found}) == 1 else None


def _against(meeting: Window, asked: "_Asked", spans: list) -> str | None:
    """How the time in a question compares with it. None if the paper has another date or period for that day, or if it can't be said."""
    if asked.day and asked.day != meeting.first or not asked.day and asked.weekday not in (None, meeting.first.weekday()):
        return None if any((not first or first <= asked.day) and (not last or asked.day <= last) for _, first, last in spans if asked.day) else "another day"
    if meeting.days_only or not asked.timed:
        return None
    how = {"same" if a == b == meeting.start else "too late" if a > meeting.start else "before" if b <= meeting.start else "" for a, b in asked.spans}
    return how.pop() or None if len(how) == 1 else None


def _at(time: str) -> str:
    """ "দুপুর ২টা" -> "দুপুর ২টায়", "বিকাল" -> "বিকালে"."""
    return time if re.search(nfc(r"(?:আগে|পরে)$"), time) else time + ("য়" if time.endswith("া") else "ে")


# ---------- the question ----------

_OTHER_QUESTION = _rx(r"(?<![\u0980-\u09FF])(?:কেন(?!া)|কখন|কবে|কয়টা|কটায়|কোথায়|কোন(?!ো)|কত|(?:কে|কারা|কাকে|কার)(?![\u0980-\u09FF]))"
                      r"|\b(?:keno|kokhon|kobe|koto|kothay|koyta|kon|why|when|where|which|how|who)\b", re.I)
_ON_OFF = _rx(r"থাকব|থাকে|পাব|আসব|চলব|খোলা|বন্ধ|\b(?:thakb|pab|asb|cholb|khola|bondho|open|closed)", re.I)
_GOING = _rx(r"গেলে|যাব|যাই|যেতে|আসলে|এলে|আসতে|খোলা|\b(?:gele|jabo|jab|jai|jete|asle|ashle|aste|khola|go|come|visit|open)\b", re.I)
_THEY_DO = _rx(r"(?:দেবে|দিবে|দেয়|নেবে|নিবে|নেয়|বসবে|বসেন?|দেখবে|দেখেন?)(?:ন)?(?![\u0980-\u09FF])|\b(?:debe|dibe|dey|nebe|nibe|ney|bosbe|boshbe|dekhbe)n?\b", re.I)
_SUPPLY = _rx(r"পানি|কারেন্ট|বিদ্যুৎ|ইলেকট্রিসিটি|গ্যাস|লাইন|নেট(?![\u0980-\u09FF])|\b(?:pani|current|biddut|gas|line|net|power|water|electricity)\b", re.I)
_PAYING = _rx(r"দিলে|দিতে|দেওয়া|দেয়া|জমা|নেবে|নিবে|নেয়|\b(?:dile|dite|joma|nebe|nibe|pay)\b", re.I)
_BAD_OR_LAST = _rx(r"বন্ধ|বাতিল|জরিমানা|মাশুল|ফাইন|সারচার্জ|সুদ|বাড়তি|অতিরিক্ত|বেশি|লেট|দেরি|সমস্যা|অসুবিধা|কাট|কেটে|বিচ্ছিন্ন|শেষ|\b(?:fine|late|penalty|last|jorimana|deri|shesh)\b", re.I)
_NOT = _rx(r"(?<![\u0980-\u09FF])না(?![\u0980-\u09FF])|\bna\b", re.I)  # "থাকবে না?" can be answered with yes or with no
_YES_NO = _rx(r"^\W*(হ্যাঁ|হ্যা|জি|না)(?![\u0980-\u09FF])[\s,।]*")


@dataclass
class _Asked:
    day: date | None
    weekday: int | None
    spans: list[tuple[int, int]]  # minutes after midnight. Two if "at 5" could be morning or evening
    timed: bool
    time: str


def _asked(question: str, day: AskedDay, today: date) -> _Asked | None:
    q = _digits(question)
    clocks, parts = [c for c in _clocks(q) if c.certain], [name for name, word in _PART.items() if word.search(q)]
    if len(clocks) > 1 or not clocks and len(parts) > 1 or clocks and not clocks[0].minutes:
        return None
    spans, time = [(0, ALL_DAY)], ""
    if clocks:
        at = clocks[0].minutes
        time = _bn_time(at[0]) if len(at) == 1 else _bn_hour(at[0] // 60 or 12, at[0] % 60)
        side = _SIDE.match(q[clocks[0].span[1]:])
        spans = [(x, ALL_DAY) if side and side["after"] else (0, x) if side else (x, x) for x in at]
        time += f"{'র' if time.endswith('টা') else 'ের'} {'পরে' if side['after'] else 'আগে'}" if side else ""
    elif parts:
        spans, time = [(_PARTS[parts[0]][1] * 60, _PARTS[parts[0]][2] * 60)], parts[0]
    days = day.dates
    if not days and not _PAST.search(q):  # the paper has no dates
        days = ([today + timedelta(n) for n, word in enumerate((_TODAY, _TOMORROW, _IN_TWO_DAYS)) if word.search(q)]
                or [d for _, y, m, n in _dates_in(q) if (d := _nearest(y, m, n, [today]))])
    named, shut, _ = _week(q)
    week = named + shut
    if len(days) > 1 or not days and (len(week) > 1 or _DAY_ONLY.search(q)) or not (days or week or time):
        return None
    return _Asked(days[0] if days else None, days[0].weekday() if days else week[0] if week else None, spans, bool(time), time)


@dataclass
class Told:
    """What the paper's hours and last days say about the time in a question."""
    lines: list[int]
    how: str  # "in", "out", "part", "early", "late" or "unsaid". For a meeting "another day", "too late", "before" or "same"
    window: Window
    asked: _Asked
    text: str
    check: bool

    def fits(self, question: str, answer: str, cited: list[int]) -> str | None:
        """The model's answer, if it can stay. "No, you can't renew before 7 January", when the paper says BY 7 January, can't.
        A yes or no goes if the water is only off for a part of that day."""
        text, q, w = nfc(answer), nfc(question), self.window
        word = _YES_NO.match(text)
        rest = text[word.end():] if word else text
        if self.how == "unsaid":
            return None
        if self.how in ("before", "same"):  # "no, at বেলা ১১টা, not at সকাল ১১টা"
            return None if word and word[1] == "না" else answer  # nor is it wrong to come an hour early
        if self.how in ("another day", "too late"):  # "no, the hearing is on the 12th at 10:30" can stay
            named = any((m, d) == (w.first.month, w.first.day) for _, _, m, d in _scan_dates(text)[0]) if self.how == "another day" else any(
                w.start in c.minutes for c in _clocks(_digits(text)))
            return answer if word and word[1] == "না" and named and not re.search(nfc(r"আগে|পরে|মধ্যে"), rest) else None
        if self.how == "out" or not w.days_only and _PART_ONLY.search(text):
            return None
        if self.how == "part":
            return rest if rest and not (word and re.search(nfc(r"কারণ|তাই"), rest)) else None
        if w.shut and not w.every_day and w.first and any((m, d) != (w.first.month, w.first.day) and (c := next(iter(_clocks(text[end:end + 25].translate(BN_DIGITS))), None))
                                                          and not text[end:end + c.span[0]].strip() and re.match(nfc(r"\s*(?:থেকে|হতে)"), text[end + c.span[1]:])
                                                          for (_, end), _, m, d in _scan_dates(text)[0]):
            return None  # "from 6 am on the 26th", when it is from the 25th
        no = bool(word) and word[1] == "না"
        if not w.shut and w.last and any((m, d) == (w.last.month, w.last.day) and _NOT_BEFORE.match(text[end:]) for (_, end), _, m, d in _scan_dates(text)[0]):
            return None
        if w.one_stretch and not w.shut:
            return None if no and (_ABOUT_DAYS.search(rest) or _scan_dates(rest)[0]) else answer
        asks_off = bool(_ASKS_IF_OFF.search(q))
        if not word or _NOT.search(q) or not asks_off and not _ASKS_IF_ON.search(q) or no != (asks_off == w.shut):
            return answer
        return None if set(cited) == {w.line} else answer  # another line may be an exception: "Ward 23 is exempt"

    def beats(self, answer: str, cited: list[str]) -> bool:
        """Whether a "yes" from other lines has to go, because the counter is closed then. A line about an emergency ward,
        a website or other hours may be an exception."""
        yes = _YES_NO.match(nfc(answer))
        return bool(yes) and yes[1] != "না" and self.how in ("another day", "too late") or bool(yes) and yes[1] != "না" and self.how == "out" and not self.window.shut and not any(
            _ANY_TIME.search(nfc(line)) or _clocks(_digits(line)) or any(_week(_digits(line))[:2]) for line in cited)

    def without_asked(self, answer: str) -> str:
        return _without(answer, {(self.asked.day.month, self.asked.day.day)} if self.asked.day else set(), self.asked.spans)


def _without(answer: str, days: set[tuple[int, int]], spans: list) -> str:
    text = nfc(answer)
    cut = [span for span, _, m, d in _scan_dates(text)[0] if (m, d) in days]
    cut += [m.span() for m in _DAY_ONLY.finditer(text.translate(BN_DIGITS)) if int(m[1]) in {d for _, d in days}]
    cut += [c.span for c in _clocks(text.translate(BN_DIGITS)) if {(x, x) for x in c.minutes} & set(spans)]
    for start, end in sorted(cut, reverse=True):
        if not AS_A_LIMIT.match(text[end:]) or _IF_THEN.match(text[end:]):
            text = text[:start] + text[end:]
    return text


def without_question(question: str, answer: str, day: AskedDay, today: date) -> str:
    """The answer without the day and hour that the person named. The paper doesn't have to have those. "Until 5 January"
    and "after 5" stay: that is said of the paper."""
    asked = _asked(question, day, today)
    return _without(answer, day.days | ({(asked.day.month, asked.day.day)} if asked and asked.day else set()), asked.spans if asked and asked.timed else [])


_EARLIER = _rx(r"(\d{1,2}|(?<![\u0980-\u09FF])(?:আধা?|এক|দেড়|দুই)|\b(?:half an?|an?|one|two))\s*(মিনিট|ঘণ্টা|ঘন্টা|min(?:ute)?s?|hours?)\s*(?:আগে|পূর্বে|before|early|earlier|prior|in advance)", re.I)
_SO_LONG = {nfc(w): n for w, n in (("আধ", 0.5), ("আধা", 0.5), ("half a", 0.5), ("half an", 0.5), ("এক", 1), ("a", 1), ("an", 1), ("one", 1), ("দেড়", 1.5), ("দুই", 2), ("two", 2))}


def without_worked_out(answer: str, cited: list[str]) -> str:
    """The answer without "10:45", if the paper says 11 o'clock and "come 15 minutes early"."""
    lines = [_digits(line) for line in cited]
    early = [int((_SO_LONG.get(m[1].lower()) or int(m[1])) * (1 if m[2].lower()[:3] in (nfc("মিনিট")[:3], "min") else 60)) for line in lines for m in _EARLIER.finditer(line)]
    text, paper = nfc(answer), {x for line in lines for c in _clocks(line) for x in c.minutes}
    for c in reversed(_clocks(text.translate(BN_DIGITS))) if len(early) == 1 else []:
        if any(x + early[0] in paper for x in c.minutes):
            text = text[:c.span[0]] + text[c.span[1]:]
    return text


def against_the_days(question: str, answer: str, cited: list[str], day: AskedDay, today: date) -> bool:
    """A yes for a day outside the first and last day in the cited lines, or a no for a day inside them, when no hour or
    day of the week could be the reason."""
    limits = [(first, last) for line in cited for first, last, _ in _spans_of_time(line)]
    if len(day.dates) != 1 or not limits or not (word := _YES_NO.match(nfc(answer))):
        return False
    inside = all((not first or first <= day.dates[0]) and (not last or day.dates[0] <= last) for first, last in limits)
    if word[1] != "না":
        return not inside
    asked = _asked(question, day, today)
    return inside and not (asked and asked.timed) and not any(_is_stop(line) or _clocks(_digits(line)) or any(_week(_digits(line))[:2]) for line in cited)


_PER_DAY = _rx(r"\bper day\b|\b(?:each|every) day\b|\bdaily\b|প্রতি\s*দিন|দৈনিক|দিন\s*প্রতি", re.I)
_PER_OTHER = _rx(r"\bper\b|\b(?:each|every)\b|\bmonthly\b|প্রতি|মাসিক|হারে", re.I)


@dataclass
class Also:
    """One more thing to say after the answer."""
    text: str
    lines: list[int]
    check: bool


def late_price(question: str, answer: str, lines: list[str], day: AskedDay, unsure: dict[int, list[str]]) -> list[Also]:
    """ "Can I pay on 5 January?" "Yes, before the 10th." But the last date was 31 December, so it costs more by then."""
    if not day.late or not asks_yes_or_no(question) or not _PAYING.search(nfc(question)) or len(day.dates) != 1 or day.late[1] in numbers(answer):
        return []
    n, amount, only_the_fine = day.late
    line, money = nfc(lines[n - 1]), re.sub(r"(?<=.)(?=(?:..)*...$)", ",", amount)
    each_day = _PER_DAY.search(line)
    if _PER_OTHER.search(line) and not each_day:  # "Tk 50 per month" or "per form" needs more than one sentence
        return []
    text = f"{_bn_day(day.dates[0])} দিলে " + (f"{'প্রতিদিন ' * bool(each_day)}{money} টাকা {'করে ' * bool(each_day)}জরিমানা লাগবে।" if only_the_fine
                                              else f"মোট {money} টাকা দিতে হবে।")
    return [Also(bangla_digits(nfc(text)), [n], _in_doubt({amount}, [n], unsure))]


_LOST = [(_rx(r"বিচ্ছিন্ন|কেটে|কাটা (?:হবে|হইবে|যাবে)|\bdisconnect\w*|\bcut\b", re.I), "লাইন কেটে দেওয়ার"), (_rx(r"তামাদি|\blapse[sd]?\b", re.I), "পলিসি বাতিল হওয়ার"),
         (_rx(r"\bvacant\b|আসন[^।]{0,20}খালি", re.I), "আসন খালি ধরার"), (_rx(r"মামলা|\blegal action\b", re.I), "মামলা করার"), (_rx(r"বাতিল|\bcancel\w*", re.I), "বাতিল করার")]
_UNLESS_DONE = _rx(r"\b(?:if|unless)\b|\bfailing\b|\bnot \w+ (?:by|before|within)\b|না\s*(?:দিলে|দেওয়া হলে|করলে|করিলে|পেলে|পাইলে|হলে|হইলে)", re.I)


def lost_by_then(question: str, reply: dict, lines: list[str], day: AskedDay, unsure: dict[int, list[str]]) -> list[Also]:
    """ "What if I pay on the 28th?" "Tk 50 more for each day." But the line is cut if the bill isn't paid by the 25th."""
    cited = {s["n"] for s in reply["sources"]}
    if len(day.dates) != 1 or not _PAYING.search(nfc(question)) or any(rx.search(nfc(reply["text"])) for rx, _ in _LOST):
        return []
    for n, line in enumerate(map(nfc, lines), 1):
        spans = _spans_of_time(line)
        if n in cited or len(spans) != 1 or spans[0][0] or not spans[0][1] < day.dates[0] or not _UNLESS_DONE.search(line):
            continue
        for rx, what in _LOST:
            if rx.search(line):
                return [Also(bangla_digits(nfc(f"{_bn_day(spans[0][1])} তারিখের মধ্যে না দিলে {what} কথা কাগজে আছে।")), [n], _in_doubt(set(numbers(line)), [n], unsure))]
    return []


_A_NO = _rx(r"\b(?:no|not|never|nil|free)\b|(?<![\u0980-\u09FF])(?:না|নেই|নাই|নয়|নহে|বিনা|বিনামূল্যে)(?![\u0980-\u09FF])", re.I)


def plainly_no(answer: str, cited: list[str]) -> bool:
    """ "Will it cost money?" "No fee is payable. => YES. No, it costs nothing." The model is careless with that YES, and
    12 of 12 such answers were right. But "Sector 9 will not be affected" isn't a no: there the power stays on."""
    cited = [nfc(line) for line in cited]
    return bool(re.match(r"\W*না(?![\u0980-\u09FF])", nfc(answer)) and any(_A_NO.search(line) and not _UNLESS_DONE.search(line) for line in cited)) and not any(map(_EXEMPT.search, cited))


_BEFOREHAND = _rx(r"\d+\s*(?:ঘণ্টা|ঘন্টা|দিন|সপ্তাহ|মাস|hours?|days?|weeks?|months?)\s*(?:আগে|পূর্বে|before|prior|in advance)", re.I)


def needs_counting(question: str, answer: str, cited: list[str], day: AskedDay, today: date) -> bool:
    """A yes or no that hangs on "up to 12 hours before departure". The model often counts that wrong."""
    return bool(_YES_NO.match(nfc(answer)) and any(_BEFOREHAND.search(_digits(line)) for line in cited)) and not _OTHER_QUESTION.search(
        nfc(question)) and bool(_asked(question, day, today))


def asks_yes_or_no(question: str) -> bool:
    return not _OTHER_QUESTION.search(nfc(question))


def wrong_limit(question: str, answer: str, lines: list[str], day: AskedDay, today: date) -> bool:
    """ "You can't come after 5", when 5 o'clock is only the hour in the question and the paper says 4."""
    if not (asked := _asked(question, day, today)) or not asked.timed:
        return False
    text, paper = nfc(answer).translate(BN_DIGITS), {x for line in lines for c in _clocks(_digits(line)) for x in c.minutes}
    return any({(x, x) for x in c.minutes} & set(asked.spans) and not set(c.minutes) & paper and AS_A_LIMIT.match(text[c.span[1]:]) for c in _clocks(text))


def without_own_number(question: str, answer: str) -> str:
    """ "No, you can't with a GPA of 3.80, it has to be 4.00": the 3.80 is the person's own. Only for a no, and only if
    a number of the paper is left to go by."""
    text, mine = nfc(answer), {n.rstrip(".,") for n in re.findall(r"\d[\d,.]*", nfc(question).translate(BN_DIGITS))}
    if not re.match(r"\W*না(?![\u0980-\u09FF])", text):
        return answer
    plain = text.translate(BN_DIGITS)
    taken = [span for span, *_ in _scan_dates(text)[0]] + [c.span for c in _clocks(plain)]
    own = [m.span() for m in re.finditer(r"\d(?:[\d,.]*\d)?", plain) if m[0] in mine and not any(a < m.end() and m.start() < b for a, b in taken)]
    for start, end in reversed(own):
        text = text[:start] + text[end:]
    return text if own and re.search(r"[\d০-৯]", text) else answer


_IN_ALL = _rx(r"মোট|মিলিয়ে|মিলে|সহ(?![\u0980-\u09FF])")
_LEFT_TO_PAY = _rx(r"বাকি|অবশিষ্ট|বাদে|বাদ দি")
_ADVANCE = _rx(r"\badvance\b|\b(?:already|previously) paid\b|\bbooking money\b|অগ্রিম|বুকিং মানি", re.I)
_WHOLE_COST = _rx(r"\b(?:total|cost|price|charges?)\b|মোট|খরচ|দাম|মূল্য", re.I)


_SO_MANY = _rx(r"(?<![\d০-৯,.])([\d০-৯]{1,2}|(?<![\u0980-\u09FF])(?:দুই|তিন|চার|পাঁচ|ছয়)|\b(?:two|three|four|five|six))\s*(?:টি|টা)?\s*(?:মাস|কিস্তি|জন|months?\b|instal?lments?\b|persons?\b|people\b)", re.I)
_NUMBER_WORDS = {nfc(w): n for n, words in enumerate(("দুই two", "তিন three", "চার four", "পাঁচ five", "ছয় six"), 2) for w in words.split()}


def _count(m: re.Match) -> int:
    return _NUMBER_WORDS.get(m[1].lower()) or int(m[1].translate(BN_DIGITS))


def without_sums(answer: str, cited: list[int], lines: list[str], day: AskedDay) -> tuple[str, list[int]]:
    """The answer without "15,800 in all" or "the remaining 18,000", if the same sum is done here: the price and the fine
    that counts on that day, or the whole cost less the advance. And the lines the parts come from."""
    def amounts(n: int) -> set[int]:
        return {int(a) for a in numbers(_scan_dates(nfc(lines[n - 1]))[1]) if len(a) >= 3} if _MONEY.search(nfc(lines[n - 1])) else set()

    text, all_lines, parts = nfc(answer), range(1, len(lines) + 1), set()
    here = {a for n in cited for a in amounts(n)}
    fines = [(n, int(fine)) for n in all_lines if (fine := _fine_on_top(lines[n - 1])) and not _PER_DAY.search(nfc(lines[n - 1])) and not _PER_OTHER.search(nfc(lines[n - 1]))]
    if day.dates and not (day.late and day.late[2] and [day.late[0]] == [n for n, _ in fines]):  # no fine on that day
        fines = []
    many = {_count(m) for n in cited for m in _SO_MANY.finditer(nfc(lines[n - 1]))}
    many = many if len(many) == 1 else many & {_count(m) for m in _SO_MANY.finditer(text)}  # 44 instalments, and 12 are left: the answer has to say which
    whole, paid = ([(n, a) for n in all_lines if rx.search(line := nfc(lines[n - 1])) and bool(_ADVANCE.search(line)) == (rx is _ADVANCE) and len(found := amounts(n)) == 1 for a in found]
                   for rx in (_WHOLE_COST, _ADVANCE))
    for m in reversed(list(_TAKA.finditer(text))):
        [amount] = map(int, numbers(m[0])) if len(numbers(m[0])) == 1 else [0]
        sentence = re.split(r"[।;]", text[:m.start()])[-1] + re.split(r"[।;]", text[m.end():])[0]
        if not amount or amount in here:
            continue
        price = [n for n in all_lines if len(fines) == 1 and n != fines[0][0] and amount - fines[0][1] in amounts(n)]
        sure = _IN_ALL.search(sentence) or _LATE_FEE.search(sentence) or day.late and fines and fines[0][0] in cited
        if price and sure and (len(price) == 1 or {*price} & {*cited}):
            parts |= {fines[0][0], *({*price} & {*cited} or price)}
        elif any(amount == a * times for a in here for times in many):
            pass  # "2,500 a month for 12 months is 30,000"
        elif _LEFT_TO_PAY.search(sentence) and len(whole) == len(paid) == 1 and amount == whole[0][1] - paid[0][1]:
            parts |= {whole[0][0], paid[0][0]}
        else:
            continue
        text = text[:m.start()] + text[m.end():]
    return text, sorted(parts - set(cited))


def yes_outside(question: str, answer: str, cited: list[int], lines: list[str], day: AskedDay, today: date, unsure: dict[int, list[str]]) -> Told | None:
    """ "Can I apply on the 21st?" "Yes, from the 3rd to the 20th." If that day is outside every period in the cited lines,
    what the paper says instead."""
    q, word = nfc(question), _YES_NO.match(nfc(answer))
    if (not word or word[1] == "না" or len(day.dates) != 1 or day.late or _LATE_FEE.search(nfc(answer)) or _BAD_OR_LAST.search(q) or _NOT.search(q) or _ON_OFF.search(q)
            or _OTHER_QUESTION.search(q) or not (_PAYING.search(q) or _GOING.search(q) or _I_DO.search(q)) or not (asked := _asked(question, day, today))):
        return None
    near, periods = _near(lines, today), []
    for n in cited:
        line = _dated(lines[n - 1], near)
        if _is_stop(line):
            return None
        w = _window(n, line, near)
        periods += [w] if w and (w.first or w.last) else [Window(n, False, first, last, []) for first, last, _ in _spans_of_time(line)]
    if not periods or not all(w.first and asked.day < w.first or w.last and w.last < asked.day for w in periods):
        return None
    w = periods[0]
    how = "late" if w.last and w.last < asked.day else "early"
    return Told([w.line], how, w, asked, _reply(w, how, asked, day), _in_doubt(set(numbers(lines[w.line - 1])), [w.line], unsure))


_WHENEVER = r"(?:\bat any ?time\b|\bany ?time\b|\b24\s*(?:hours|/\s*7)|\bround the clock\b|যে\s*কোনো\s*সময়|২৪\s*(?:ঘণ্টা|ঘন্টা)|সার্বক্ষণিক|সব\s*সময়)"
_WAYS = [(_rx(rf"(?:{way})[^.।;]{{0,40}}?{_WHENEVER}|{_WHENEVER}[^.।;]{{0,40}}?(?:{way})", re.I), name) for way, name in (
    (r"\bapp\b|অ্যাপ", "অ্যাপে"), (r"\bonline\b|\bwebsite\b|অনলাইন|ওয়েবসাইট", "অনলাইনে"), (r"\bbkash\b|বিকাশ", "বিকাশে"), (r"\bmobile banking\b|মোবাইল ব্যাংকিং", "মোবাইল ব্যাংকিংয়ে"),
    (r"\b(?:atm|cdm)\b|এটিএম", "এটিএমে"))]


_CAN_BE_DONE = _rx(r"(?:দেওয়া|দেয়া|করা|নেওয়া)\s*যা")


def other_way(told: Told, reply: dict, lines: list[str], skip: set[int]) -> list[Also]:
    """The counter is closed on Friday, but "deposits can be made with the bank app at any time"."""
    if told.how != "out" or told.window.shut or told.window.first or told.window.last:
        return []
    for n, line in enumerate(map(nfc, lines), 1):
        way = next((name for rx, name in _WAYS if rx.search(line)), None) if n not in skip and (_TO_DO.search(line) or _CAN_BE_DONE.search(line)) else None
        if way and nfc(way) not in nfc(reply["text"]):
            return [Also(nfc(f"কাগজে লেখা আছে, {way} যেকোনো সময় করা যায়।"), [n], False)]
    return []


_PART_ONLY = _rx(r"(?:ভোর|সকাল|দুপুর|বিক[াে]ল|সন্ধ্যা|রাত)\s*(?:থেকে|হতে)")  # "off from the afternoon", when it is from 8 in the morning
_NOT_BEFORE = _rx(r"^\s*(?:-?এর|র|ের)?\s*আগে[^।]*(?:না|দেরি)(?![\u0980-\u09FF])")
_ABOUT_DAYS = _rx(r"দেরি|আগে|পরে|শেষ|তারিখ|সময়")
_ANY_TIME = _rx(r"(?:২৪|24)\s*(?:ঘণ্টা|ঘন্টা|hours?|/\s*7)|সার্বক্ষণিক|সব\s*সময়|যে\s*কোনো\s*(?:সময়|দিন)|প্রতিদিন|ছুটির দিনেও|জরুরি|অনলাইন|ওয়েবসাইট|অ্যাপ|বিকাশ|নগদ অ্যাপ|রকেট"
                r"|\b(?:any ?time|always|daily|every ?day|emergency|online|website|app|bkash|nagad|rocket)\b", re.I)


# If more than one line fits, which one answers best: "closed on Friday" for a Friday, but the opening hours for a Sunday.
_FIRST = [(True, "in"), (True, "part"), (False, "out"), (False, "part"), (False, "in"), (True, "out"), (False, "late"), (False, "early")]
# What someone wants to do: apply, be admitted, pay, hand in papers.
_THINGS = [_rx(words, re.I) for words in (
    r"আবেদন|\bappl(?:y|ications?)\b|\babedon", r"ভর্তি|নবায়ন|রিনিউ|নিবন্ধন|রেজিস্ট্রেশন|\b(?:admission|admitted|renew(?:al|ed)?|regist(?:er|ered|ration)|enrol(?:l|led|ment)?|vorti|bhorti)\b",
    r"টাকা|বিল|কিস্তি|প্রিমিয়াম|(?<![\u0980-\u09FF])ফি(?![\u0980-\u09FF])|\b(?:pay(?:ment|able)?|paid|fees?|bill|premium|charge|taka|tk)\b",
    r"কাগজ|দলিল|ফটোকপি|সনদ|ডকুমেন্ট|\b(?:documents?|papers?|photocop(?:y|ies)|certificates?|kagoj)\b")]


def about_hours(question: str, lines: list[str], day: AskedDay, today: date, cited: list[int], unsure: dict[int, list[str]], skip: set[int]) -> list[Told]:
    """For a yes-or-no question about a day or an hour: what the lines say that the model answered from (`cited`), or if it
    found nothing, the one line that fits. After it, a counter that is closed then."""
    q = nfc(question)
    if _OTHER_QUESTION.search(q) or not (asked := _asked(question, day, today)):
        return []
    years = _near(lines, today)
    simple = not any(_EVENT.search(nfc(line)) or _is_stop(line) for line in lines)
    windows = [w for n, line in enumerate(lines, 1) if n not in skip and (w := _window(n, line, years, simple))]
    if _SUPPLY.search(q) and not (_GOING.search(q) or _PAYING.search(q)):  # when an office is open says nothing about the power
        windows = [w for w in windows if w.shut]
    dated = [(n, _dated(line, years)) for n, line in enumerate(lines, 1) if n not in skip and not _is_stop(line)]
    spans = [(n, *span[:2]) for n, line in dated for span in [*_spans_of_time(line), *filter(None, [_period(line)])]]
    if things := [thing for thing in _THINGS if thing.search(q)]:  # the days to apply say nothing about admission
        same = [w for w in windows if any(thing.search(nfc(lines[w.line - 1])) for thing in things)]
        if any(w.one_stretch and not w.shut for w in same):
            windows = [w for w in windows if w.shut or not w.one_stretch or w in same]
    if rows := [w for w in windows if not w.shut and asked.weekday in w.week]:  # the hours for Thursday say nothing about Sunday
        windows = [w for w in windows if w.shut or not w.week or w in rows]
    going = bool(_GOING.search(q) or _THEY_DO.search(q) and not _SUPPLY.search(q))
    to_do = going or bool(_PAYING.search(q) or _I_DO.search(q))
    found = [(w, how) for w in windows if (how := w.covers(asked, today)) and (w.shut or not w.one_stretch or to_do and not _BAD_OR_LAST.search(q))]
    if going and (meeting := _meeting(lines, years, today, skip)) and not (asked.day and asked.day != meeting.first and any(
            (m, d) == (asked.day.month, asked.day.day) for _, line in dated for _, _, m, d in _scan_dates(line)[0])):
        if how := _against(meeting, asked, spans):
            return [Told([meeting.line], how, meeting, asked, _about_meeting(meeting, how, asked), _in_doubt(set(numbers(lines[meeting.line - 1])), [meeting.line], unsure))]
        found = [f for f in found if f[0].shut or f[0].days_only]  # an office that is open 9 to 4 doesn't move an appointment at 11
    early, late = [f for f in found if f[1] == "early"], [f for f in found if f[1] == "late"]
    # After a last day there may be a penalty, and the line about it says more than "until the 10th". And a camp that
    # is open 8 to 2 isn't open before its first day.
    other_days = asked.day and any(first and asked.day < first or last and last < asked.day for _, first, last in spans)
    if asked.day and not any((m, d) == (asked.day.month, asked.day.day) for _, line in dated for _, _, m, d in _scan_dates(line)[0]) and not any(
            (not first or first <= asked.day) and (not last or asked.day <= last) for _, first, last in spans):
        found = [f for f in found if not (f[0].plain and f[1] != "out")]  # "9 am to noon", but not on that day
    found = [f for f in found if f[0].shut or f[1] == "out" or f[1] != "early" and not late and not (other_days and not f[0].days_only)]
    mine = [f for f in found if f[0].line in cited]
    if not cited:
        mine = [(w, how) for w, how in found if (_ON_OFF.search(q) or to_do and (w.week or _OFFICE.search(nfc(lines[w.line - 1]))) if w.shut else to_do)]
        mine = mine or next((some for some in (late, early) if to_do and len(some) == 1), [])
        if len({w.shut for w, how in mine if how == "in"}) > 1:
            return []
    mine.sort(key=lambda f: (_FIRST.index((f[0].shut, f[1])), f[0].days_only))
    is_no = bool(mine) and mine[0][1] == ("in" if mine[0][0].shut else "out")
    also = [f for f in found if f not in mine and f[1] == "out" and not f[0].shut] if going and not is_no else []
    if len(also) > 1:
        return []

    def tell(w: Window, how: str, *ns: int) -> Told:
        return Told([*ns], how, w, asked, _reply(w, how, asked, day), any(_in_doubt(set(numbers(lines[n - 1])), [n], unsure) for n in ns))
    if also and not mine and asked.day:  # "Date: 10 to 22 January" above "Time: 8 am to 2 pm"
        mine = [(Window(n, False, first, last, []), "in") for n, first, last in spans if n in cited and first != last and not other_days
                and abs(n - also[0][0].line) < 3 and not _EVENT.search(nfc(lines[n - 1]))]
    if also and mine and mine[0][1] == "in" and mine[0][0].days_only:  # "yes, until the 7th" is wrong if the 2nd is a Saturday
        days, hours = mine[0][0], also[0][0]
        return [tell(hours if hours.first or hours.last else replace(hours, first=days.first, last=days.last), "out", days.line, hours.line)]
    if mine and not also and mine[0][1] == "in" and (w := mine[0][0]).days_only and not w.shut:
        # "By 15 January" doesn't say that they are open on a Friday afternoon.
        vague = asked.timed or asked.day is None
        written = any(_clocks(_digits(line)) or any(_week(_digits(line))[:2]) for line in lines)
        if vague and written:
            return []  # the model has seen the line with the hours
        if not written and (vague or going and asked.day.weekday() in (4, 5)):
            return [replace(tell(w, "unsaid", w.line), text=_not_said(w, asked, day))]
    return [tell(w, how, w.line) for w, how in mine[:1] + also]


_BEFORE = _rx(r"^(\s*(?:-?এর|র|ের)?\s*)আগে(?![\u0980-\u09FF])(?!\s*(?:বা|অথবা|কিংবা)(?![\u0980-\u09FF]))(?P<rest>[^।?!]*)")
_NEGATED = _rx(r"(?<![\u0980-\u09FF])(?:না|নয়|নেই|নাই)(?![\u0980-\u09FF])")
_IF_NOT = _rx(r"(?<![\u0980-\u09FF])না\s+[\u0980-\u09FF]+লে(?![\u0980-\u09FF])")  # "if you don't pay before the 31st"
_COSTS = _rx(r"চার্জ|সুদ|বাড়তি|অতিরিক্ত|লেট|লাগবে")


def by_the_last_day(question: str, answer: str, lines: list[str], day: AskedDay, today: date, unsure: dict[int, list[str]], skip: set[int]) -> tuple[str, Told | None]:
    """The model says "before 10 January" when the paper says BY 10 January, and that leaves out the 10th. It also turns it
    round: "you can't apply before 10 January". The answer put right, or if it is turned round, what the paper says."""
    text, near = nfc(answer), _near(lines, today)
    dated = {n: _dated(line, near) for n, line in enumerate(lines, 1) if n not in skip}
    spans = {n: [*_spans_of_time(line), *((*p, None) for p in [_period(line)] if p)] for n, line in dated.items()}
    until = {(last.month, last.day): n for n, found in spans.items() for first, last, _ in found if last and not first}
    # The same day may also be the first day of something, or the day of the exam
    until = {md: n for md, n in until.items() if not any(
        md in {(m, d) for _, _, m, d in _scan_dates(line)[0]} and md not in {(last.month, last.day) for first, last, _ in spans[k] if last and not first} for k, line in dated.items())}
    for (_, end), _, m, d in reversed(_scan_dates(text)[0]):
        if not (n := until.get((m, d))) or not (said := _BEFORE.match(text[end:])):
            continue
        rest = said["rest"]
        if _TOO_LATE.search(rest) or _NEGATED.search(rest) and not (_BAD_THING.search(rest) or _BAD_OR_LAST.search(rest) or _COSTS.search(rest) or _IF_NOT.search(rest)):
            w = _window(n, lines[n - 1], near)
            if not w or w.shut or not w.days_only:
                continue
            asked = _asked(question, day, today)
            how = w.covers(asked, today) if asked else None
            told = _reply(w, how, asked, day) if how in ("in", "early", "late") else bangla_digits(nfc(f"কাগজে {w.text()} সময় দেওয়া আছে।"))
            return answer, Told([n], how or "", w, asked, told, _in_doubt(set(numbers(lines[n - 1])), [n], unsure))
        text = f"{text[:end]}{said[1]}মধ্যে{rest}{text[end + said.end():]}"
    return (text if text != nfc(answer) else answer), None


def wrong_weekday(answer: str, lines: list[str], today: date) -> bool:
    """ "No, 5 January is a Friday", when it is a Tuesday. Unless the paper says so."""
    text, near = nfc(answer), _near(lines, today)
    for (_, end), y, m, d in _scan_dates(text)[0]:
        word = _WEEKDAY.search(text, end, end + 26)
        if not word or re.sub(nfc(r"তারিখে?|ইং|[\s,()0-9০-৯-]"), "", text[end:word.start()]) or not (day := _nearest(y, m, d, near)):
            continue
        said = next(n for n in range(7) if word[f"d{n}"])
        if said != day.weekday() and not re.match(nfc(r"(?:বার)?\s*(?:নয়|না|হলে|হইলে)(?![\u0980-\u09FF])"), text[word.end():]) and not any(
                (m, d) in {(b, c) for _, _, b, c in _scan_dates(line)[0]} and any(w[f"d{said}"] for w in _WEEKDAY.finditer(nfc(line))) for line in lines):
            return True
    return False


def right_half(question: str, answer: str, lines: list[str]) -> str:
    """ "From 5 in the morning", when the paper says 5:00 PM -> "from 5 in the afternoon"."""
    text, paper = nfc(answer), {c.minutes[0] for line in lines for c in _clocks(_digits(line)) if len(c.minutes) == 1}
    asked = {x for c in _clocks(_digits(question)) for x in c.minutes}  # "at 10 at night?" is not a slip for 10 AM
    for c in reversed(_clocks(text.translate(BN_DIGITS))):
        other = (c.minutes[0] + ALL_DAY // 2) % ALL_DAY if len(c.minutes) == 1 else None
        if other in paper and c.minutes[0] not in paper | asked:
            start, end = c.span
            text = f"{text[:start]}{bangla_digits(nfc(_bn_time(other)))}{text[start + len(text[start:end].rstrip()):]}"
    return text if text != nfc(answer) else answer


def _about_meeting(w: Window, how: str, asked: _Asked) -> str:
    text = f"কাগজে {_bn_day(w.first)} " + ("তারিখ দেওয়া আছে" if w.days_only else f"{_at(_bn_time(w.start))} সময় দেওয়া আছে")
    if how == "another day":
        text += f", {_bn_day(asked.day) if asked.day else _BN_WEEK[asked.weekday] + 'বার'} না।"
    else:
        text += "।" + {"too late": f" {_at(asked.time)} গেলে দেরি হয়ে যাবে।", "before": f" {asked.time} তার আগে।"}.get(how, "")
    return bangla_digits(nfc(text))


def _reply(w: Window, how: str, asked: _Asked, day: AskedDay) -> str:
    text = f"কাগজে {w.text()} {'বন্ধ থাকার কথা লেখা' if w.shut else 'সময় দেওয়া'} আছে।"
    if how != "part":
        name = _bn_day(asked.day) if asked.day else f"{_BN_WEEK[asked.weekday]}বার" if asked.weekday is not None else ""
        name += f" {_BN_WEEK[asked.weekday]}বার" if asked.day and w.week else ""
        soon = "পরশু, মানে " if 2 in day.soon else ""
        text += f" {soon}{' '.join(filter(None, [name, asked.time]))} এর মধ্যে পড়ে{'' if how == 'in' else ' না'}।"
    return bangla_digits(nfc(text))


def _not_said(w: Window, asked: _Asked, day: AskedDay) -> str:
    """The paper only gives a last day. It doesn't say whether they are open on a Friday, or at 4 in the afternoon."""
    text = _reply(w, "in", replace(asked, time=""), day) if asked.day else f"কাগজে {w.text()} সময় দেওয়া আছে।"
    weekday = f"{_BN_WEEK[asked.weekday]}বার" if asked.weekday in (4, 5) or not asked.day else ""
    when = f"{'সেদিন ' if asked.day else ''}{weekday}{',' if asked.day and weekday else ''} {_at(asked.time) if asked.time else ''}"
    return bangla_digits(nfc(f"{text} তবে {' '.join(when.split())} খোলা থাকে কি না, কাগজে লেখা নেই।"))
