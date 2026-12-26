"""What the app must never say, and what it must warn about. None of this calls a model.

Medicine lines and a letter's claims that it is genuine are taken out before the language
model sees the paper: it can't get wrong, or repeat, what it never read."""

import re

from .paper import BN_DIGITS, _rx, _scan_dates, nfc, numbers

_BN = r"[\u0980-\u09FF]"

# ---------- medicines ----------
# Sarvam 105B read "1 + 0 + 1" (morning and night) as three times a day. So doses are
# never explained: the app shows the lines as written and sends the reader to a pharmacist.

MEDICINE_ADVICE = ("এই কাগজে ওষুধের কথা লেখা আছে। কোন ওষুধ কখন, কতটুকু খাবেন, সেটা আমি বলি না, কারণ ভুল হলে ক্ষতি হতে পারে। "
                   "কাগজটা ফার্মেসিতে বা ডাক্তারকে দেখিয়ে জেনে নিন।")
NO_DOSE = "ওষুধ কখন, কতটুকু খাবেন, সেটা আমি বলি না, কারণ ভুল হলে ক্ষতি হতে পারে। ফার্মেসিতে বা ডাক্তারকে জিজ্ঞেস করুন।"

_PART = r"[0-4০-৪oO০½]"
_SCHEDULE = re.compile(rf"(?<![\d০-৯a-z.,/+-])({_PART}(?:\s*\+\s*{_PART}){{2,3}})(?![\d০-৯a-z.,/+-]|\s*=)", re.I)
_FORM = _rx(r"\b(?:tabs?|tablets?|caps?|capsules?|syp|syrup|inj|injections?|susp|suspension|suppository|oint|ointment|inhaler|insulin"
            r"|(?:eye|ear|nasal)\s*drops?)\b|ট্যাবলেট|ট্যাব\.|ক্যাপসুল|ক্যাপ\.|সিরাপ|ইনজেকশন|ইনসুলিন|ইনহেলার|মলম|ড্রপ", re.I)
# "Tab. Napa" anywhere, or "Tab Napa" at the start of a line.
_FORM_FIRST = _rx(r"\b(?:tab|cap|syp|inj|susp|supp|oint)\s?\.\s*[a-z\u0980-\u09FF]|(?:ট্যাব|ক্যাপ|সিরা|ইনজে)\."
                  r"|^\W*(?:[\d০-৯]{1,2}\s*[.)]\s*)?(?:tab|cap|syp|inj|susp)\s+[a-z\u0980-\u09FF]", re.I)
_STRENGTH = _rx(r"[\d০-৯]\s*(?:mg|mcg|µg|iu)\b(?!\s*/\s*(?:d?l|kg))|মি\.?\s?গ্রা|মিলিগ্রাম|এমজি", re.I)  # not a blood test's mg/dl
_HOW = _rx(r"\b(?:once|twice|thrice|\d+\s*times?)\s+(?:a\s+|per\s+)?(?:day|daily)\b|\bdaily\b|\b(?:before|after|with)\s+(?:meals?|food|breakfast|lunch|dinner)\b"
           r"|\bat\s+(?:bed\s?time|night)\b|\b(?:b\.?d|t\.?d\.?s|o\.?d|s\.?o\.?s)\b|(?:খাবার|খাওয়া)(?:ের|র)?\s*(?:আগে|পরে|পর|পূর্বে)"
           r"|(?:দিনে|দৈনিক|রোজ)\s*\S+\s*(?:বার|বেলা)|(?:ভরা|খালি) পেটে|চামচ|ফোঁটা", re.I)
_LASTS = _rx(r"[\dx]\s*(?:days?|weeks?|months?)\b|\bcontinue\b|\bstop\b|[\d০-৯]\s*(?:দিন|সপ্তাহ|মাস)|চলবে|চালিয়ে", re.I)
_VISIT = _rx(r"come back|follow|visit|review|report|test|next|appointment|আসবেন|দেখা কর|পরীক্ষা|রিপোর্ট|তারিখ|সাক্ষাৎ", re.I)
_DRUG = r"(?:nsaids?|aspirin|ibuprofen|antibiotics?|pain\s?killers?|steroids?|medicines?|drugs?|ওষুধ|ঔষধ|এন্টিবায়োটিক|অ্যান্টিবায়োটিক|ব্যথানাশক)"
_AVOID = _rx(rf"\b(?:avoid|do not take|don'?t take|stop taking)\b[^.।]{{0,60}}?{_DRUG}[^.।]{{0,200}}[.।]?|[^.।]{{0,60}}{_DRUG}[^.।]{{0,40}}(?:খাবেন না|বন্ধ রাখ|এড়িয়ে)[^.।]{{0,200}}[.।]?", re.I)
_RX_SIGN = re.compile(r"^\W*(?:rx|℞|r\s*/\s*x)\W*$", re.I)


def _is_medicine(line: str) -> bool:
    form, strength, how, plan = (bool(p.search(line)) for p in (_FORM, _STRENGTH, _HOW, _SCHEDULE))
    if " | " in line and not how and not plan and re.search(r"\d\.\d\d(?!\d)|\d,\d{3}", line.translate(BN_DIGITS)):
        return False  # a row of a bill: "Inj. Ceftriaxone 1 g | 2 | 360.00"
    return bool(_FORM_FIRST.search(line) or form and (strength or how or plan) or strength and (how or plan) or _AVOID.search(line))


def medicine_lines(lines: list[str]) -> list[int]:
    """The numbers of the lines that say which medicine to take, how much or when."""
    lines = [nfc(line) for line in lines]
    tests = {n - 1 for n in ordered_tests(lines)}  # "FBS before breakfast" is not a dose
    sure = {i for i, line in enumerate(lines) if _is_medicine(line)}
    # "1 + 0 + 1" on its own could be sums or exam marks. Marks have no 0, and a
    # prescription has some other sign as well.
    plans = {i for i, line in enumerate(lines) if (m := _SCHEDULE.search(line)) and re.search("[0০oO]", m[1])}
    if sure or len(plans) > 1 or any(_RX_SIGN.match(line) or (i in plans and (_HOW.search(line) or _LASTS.search(line))) for i, line in enumerate(lines)):
        sure |= plans
    if any(not _AVOID.search(lines[i]) for i in sure):
        # The lines under a medicine belong to it: "1 + 1 + 1", "7 days", or a brand name between two others.
        for i in range(len(lines)):
            near = i - 1 in sure or i - 2 in sure
            if near and i not in tests and not _VISIT.search(lines[i]) and any(p.search(lines[i]) for p in (_SCHEDULE, _HOW, _STRENGTH, _FORM, _LASTS)):
                sure.add(i)
        for i in range(1, len(lines) - 1):
            if i - 1 in sure and i not in tests and (i + 1 in sure or i + 2 in sure) and not _VISIT.search(lines[i]):
                sure.add(i)
    return [i + 1 for i in sorted(sure)]


_MEDICINE_WORD = _rx(r"ওষুধ|ঔষধ|ট্যাবলেট|বড়ি|ক্যাপসুল|সিরাপ|ইনসুলিন|ইনজেকশন|ডোজ|অ্যান্টিবায়োটিক|এন্টিবায়োটিক|ব্যথানাশক|\b(?:medicines?|tablets?|capsules?|dose|insulin|osh?udh?)\b", re.I)
_TAKE = _rx(rf"(?<!{_BN})(?:খাব|খাবো|খাবেন|খাই|খান|খেতে|খেলে|খাওয়|সেবন|নেব|নিব|নিতে|নেবেন)|কয়বার|কতবার|কয়টা|কখন|কতটুকু|\bkhab|\bkhete", re.I)
_PRICE = _rx(r"দাম|টাকা|খরচ|বিল|মূল্য|\b(?:price|cost|bill|taka|tk)\b", re.I)


def asks_dose(question: str, has_medicines: bool) -> bool:
    q = nfc(question)
    if _PRICE.search(q):
        return False
    return bool(_MEDICINE_WORD.search(q) and (has_medicines or _TAKE.search(q)) or has_medicines and _TAKE.search(q))


_TELLS_DOSE = _rx(r"(?:ওষুধ|ঔষধ|ট্যাবলেট|বড়ি|ক্যাপসুল|সিরাপ|ইনসুলিন|ইনজেকশন|মিলিগ্রাম|মি\.?\s?গ্রা|এমজি|\bmg\b|\b(?:tab|cap)\b)[^।]*"
                  rf"(?:(?<!{_BN})(?:খাবেন|খান|খেতে|খাওয়|সেবন|নেবেন)|খাবার(?:ের)?\s*(?:আগে|পরে)|(?:দিনে|দৈনিক)\s*\S+\s*(?:বার|বেলা))"
                  r"|(?:দিনে|দৈনিক)\s*\S+\s*(?:বার|বেলা)[^।]*(?:খাবেন|খেতে|খান|ওষুধ|ঔষধ)|[০-৪]\s*\+\s*[০-৪]\s*\+\s*[০-৪]", re.I)

# ---------- tests the doctor ordered ----------
# Sarvam 105B read "Test: HbA1c, S. Creatinine" as tests already done in 5 of 10 runs, once even
# after the prompt told it not to. Then the patient may never have them. So the model gets the line with "NOT done
# yet" written in it, a sentence that still says "done" is replaced, and the app itself adds the
# step to the to-do list.

TESTS_ORDERED = "ডাক্তার কিছু টেস্ট করাতে বলেছেন।"
GET_TESTS = "কাগজে লেখা এই টেস্টগুলো করিয়ে নিন: "

_TEST_NAME = _rx(
    r"\b(?:cbc|hba1c|hb|esr|crp|rbs|fbs|ppbs|2\s?habf|ogtt|creatinine|electrolytes?|lipid|cholesterol|sgpt|sgot|alt|ast|alp|bilirubin|lft|rft|kft|tsh|ft[34]|t[34]"
    r"|urine|stool|[rc]\s?/\s?[esm]|x\s?-?\s?rays?|cxr|ecg|echo\w*|ett|usg|ultra\s?-?sono\w*|ct\s?-?scan|mri|endoscopy|colonoscopy|hbsag|anti\s?-?hcv|dengue|ns1|widal"
    r"|blood (?:sugar|group\w*|tests?|culture|glucose)|uric acid|psa|troponin|d\s?-?dimer|biopsy|vit(?:amin)?\.?\s?(?:d3?|b12)|glucose|ha?emoglobin|platelets?|wbc|rbc|ferritin|mammogra\w+|spirometry)\b"
    r"|রক্ত|এক্স\s?-?রে|ইসিজি|ইকো|আল্ট্রাসনো|সিবিসি|এইচবিএ|ক্রিয়েটিনিন|ইলেকট্রোলাইট|লিপিড|প্রস্রাব|সিটি স্ক্যান|এমআরআই|হিমোগ্লোবিন|সুগার|এন্ডোসকপি|ডেঙ্গু", re.I)
_HEAD_WORD = r"(?:adv(?:ice|ised)?|lab(?:\s+tests?)?|tests?|inv(?:estigations?)?|ix|পরীক্ষা(?:সমূহ|গুলো)?|টেস্ট(?:সমূহ|গুলো)?|উপদেশ|পরামর্শ)"
_TEST_HEAD = _rx(rf"^\W*(?:[\d০-৯]{{1,2}}\s*[.)]\s*)?{_HEAD_WORD}(?:\s+on\s+discharge)?"
                 r"\.?\s*(?:advised|required|to do|করাবেন|করতে হবে)?\s*(?:[:ঃ–-]+\s*(.*)|$)", re.I)
# "O/E: BP 130/80 | Inv: CBC, ECG" and "পরীক্ষা: সিবিসি পরামর্শ: পানি": each heading starts a new part.
_NEXT_HEAD = _rx(rf"(?<=[\s|;,।.])(?=(?:{_HEAD_WORD}|rx|o/e|c/c|previous|follow[- ]?up)\s*[:ঃ])", re.I)
# An order without a heading: "Repeat CBC after 7 days", "রক্ত পরীক্ষা করাবেন".
_TEST_ORDER = _rx(r"^\W*(?:[\d০-৯]{1,2}\s*[.)]\s*)?(?:please\s+|adv(?:ice|ised)?\s*[:.–-]*\s*(?:to\s+)?)?(?:do|get|repeat|needs?|bring)\b"
                  r"|(?<![\u0980-\u09FF])(?:করাবেন|করাইবেন|করান|করিয়ে (?:নিন|নেবেন|আন)|করে (?:আনবেন|আসবেন|নিয়ে)|করতে হবে|করাতে হবে)(?!\s*না)", re.I)
_SCHOOL = _rx(r"\b(?:course|teacher|syllabus|semester|class test|marks|roll)\b|শিক্ষক|পরীক্ষার্থী|শ্রেণি", re.I)
_CLINIC = _rx(r"\b(?:mbbs|fcps|bmdc|chamber|patient|hospital|clinic|medical|rx)\b|℞|এমবিবিএস|এফসিপিএস|চেম্বার|রোগী|হাসপাতাল|ক্লিনিক", re.I)
_DOCTOR = _rx(r"\b(?:mbbs|fcps|bmdc|chamber|patient)\b|\bdr\s?\.|^\W*(?:rx|℞)\W*$|এমবিবিএস|এফসিপিএস|চেম্বার|রোগী|(?<![\u0980-\u09FF])ডা(?:ঃ|[.:])", re.I)
# On these a test may well be done already, so only a clear order such as "repeat CBC" counts.
_DISCHARGE = _rx(r"discharge|ছাড়পত্র", re.I)
_TESTS_DONE_PAPER = _rx(r"\bbill\b|invoice|receipt|(?:lab\w*|test|pathology)\s+report|বিল(?![\u0980-\u09FF])|রসিদ|রশিদ", re.I)
_TEST_RESULT = _rx(r"\d\.\d|\d\s*(?:%|mg|g\s?/|gm|mmol|µ|u\s?/\s?l|iu|/\s?cumm|mm\b)|\b(?:normal|positive|negative|done|results?|enclosed|attached)\b"
                   r"|স্বাভাবিক|পজিটিভ|নেগেটিভ|ফলাফল|(?:করা|সম্পন্ন)\s*হয়েছে", re.I)
_COME_BACK = _rx(r"come back|follow|visit|\bnext\b|appointment|আসবেন|দেখা কর|সাক্ষাৎ", re.I)


def _orders(lines: list[str]) -> dict[int, tuple[int, int, str]]:
    """{line number: (where the part about tests starts and ends, the tests as written)}"""
    lines = [nfc(line) for line in lines]
    plain = [line.translate(BN_DIGITS) for line in lines]
    paper = "\n".join(plain)
    if not (any(map(_DOCTOR.search, plain)) or any(map(_is_medicine, plain))) or _TESTS_DONE_PAPER.search(paper) or _SCHOOL.search(paper) and not _CLINIC.search(paper):
        return {}
    discharge = bool(_DISCHARGE.search(paper))
    out, listing = {}, False
    for i, line in enumerate(plain, 1):
        cuts = [0, *(m.start() for m in _NEXT_HEAD.finditer(line)), len(line)]
        for start, end in zip(cuts, cuts[1:]):
            part = line[start:end]
            head = _TEST_HEAD.match(part)
            names = lines[i - 1][start + head.start(1):end].strip() if head and head[1] else "" if head else lines[i - 1][start:end].strip()
            order = _TEST_ORDER.search(names)
            listed = (head or listing) and not discharge and not _COME_BACK.search(part)
            if (listed or order) and _TEST_NAME.search(names) and not _is_medicine(part) and not _SCHEDULE.search(part) and not _TEST_RESULT.search(part):
                out[i] = (start, end, re.sub(r"^\W*[\d০-৯]{1,2}\s*[.)]\s*", "", names).strip(" |"))  # "3. Repeat CBC": 3 isn't part of it
                listing = bool(listed)
            else:
                # "Adv:" alone, and the tests are on the next lines. A numbered list can have other advice in it.
                listing = bool(head) and not names or listing and bool(re.match(r"\s*\d{1,2}\s*[.)]", part))
    return out


def ordered_tests(lines: list[str]) -> dict[int, str]:
    """{line number: the tests as written}, for the tests a doctor's paper asks for."""
    return {i: names for i, (_, _, names) in _orders(lines).items()}


_ABOUT_TESTS = _rx(r"টেস্ট|পরীক্ষা|রক্ত|\btests?\b", re.I)
_SAYS_DONE = _rx(r"(?<!উল্লেখ )(?<!সুপারিশ )(?<!অনুরোধ )(?:করা|করানো|করিয়ে নেওয়া|নেওয়া|নেয়া|সম্পন্ন|শেষ|টেস্ট|পরীক্ষা|টেস্টগুলো|পরীক্ষাগুলো)\s*(?:হয়েছে|হইয়াছে|হয়েছিল|হয়ে গেছে|হয়ে গিয়েছে|আছে)|করিয়েছেন|করানো আছে|রিপোর্ট(?:গুলো|ও|টা)?\s*(?:এসেছে|এসে গেছে|পাওয়া গেছে|চলে এসেছে)"
                 r"|টেস্ট(?:গুলো)?\s*করেছেন", re.I)


def not_done_yet(items: list[dict], lines: list[str], tests: dict[int, str], asked: str = "") -> list[dict]:
    """The model's items, without a claim that an ordered test is already done. Such a claim
    stays only if it cites a line that gives a result."""
    if not tests:
        return items
    about = bool(_ABOUT_TESTS.search(nfc(asked)))

    def fixed(item: dict) -> dict:
        if any(1 <= n <= len(lines) and n not in tests and _TEST_RESULT.search(nfc(lines[n - 1]).translate(BN_DIGITS)) for n in item["lines"]):
            return item
        parts = re.split(r"(?<=[।!?])\s+", nfc(item["text"]))
        wrong = [bool(_SAYS_DONE.search(p) and (about or _ABOUT_TESTS.search(p) or _TEST_NAME.search(p.translate(BN_DIGITS)))) for p in parts]
        if not any(wrong):
            return item
        said = dict.fromkeys(TESTS_ORDERED if w else p for p, w in zip(parts, wrong))
        return {**item, "text": " ".join(said), "lines": sorted({*item["lines"], *tests})}
    return [fixed(item) for item in items]


def get_tests(lines: list[str], tests: dict[int, str]) -> list[dict]:
    """The step "get these tests done", with the names exactly as written."""
    return [{"text": GET_TESTS + ", ".join(t.strip(" .,;।") for t in tests.values()), "lines": list(tests)}] if tests else []


# ---------- what a result means ----------
# Asked "do I have diabetes?" about a lab report, Sarvam 105B compared the numbers and said "so you may have
# diabetes". Only a doctor can say that. A diagnosis that is written on the paper may be read out.

ASK_DOCTOR = "রিপোর্টের সংখ্যাগুলো ভালো না খারাপ, বা কোনো রোগ আছে কি না, সেটা আমি বলি না। রিপোর্টটা ডাক্তারকে দেখান।"
SHOW_DOCTOR = "রিপোর্টটা ডাক্তারকে দেখান।"

_ILLNESS = (r"(?:ডায়াবেটিস|ডায়বেটিস|রক্তশূন্যতা|রক্তস্বল্পতা|অ্যানিমিয়া|এনিমিয়া|কিডনি|লিভার|হার্ট|জন্ডিস|ক্যান্সার|ক্যানসার|সংক্রমণ|ইনফেকশন|থাইরয়েড|ডেঙ্গু|টাইফয়েড|যক্ষ্মা|প্রেসার|অসুখ|রোগ(?!ী)|সমস্যা"
            r"|\b(?:diabetes|sugar|anaemia|anemia|infection|cancer|dengue|disease)\b)")
_DIAGNOSED = _rx(r"\bdiagnos(?:is|ed)\b|\bdx\b|\bimpression\b|রোগ নির্ণয়|ডায়াগনোসিস", re.I)
_FOR_DOCTORS = _rx(r"correlat\w+[^.]{0,20}clinical|clinical(?:ly)?[^.]{0,20}correlat", re.I)
_CONCLUDES = _rx(rf"{_ILLNESS}[^।]{{0,40}}(?:আছে|নেই|থাকতে পারে|হয়েছে|হতে পারে|হয়নি|ঝুঁকি|লক্ষণ)|(?:রিপোর্ট|ফলাফল|আপনি|শরীর)[^।]{{0,40}}(?:স্বাভাবিক|ভালো|খারাপ|সুস্থ)|চিন্তার (?:কিছু|কারণ)", re.I)
_ASKS_MEANING = _rx(rf"{_ILLNESS}[^?।]{{0,25}}(?:আছে|হয়েছে|হইছে|হলো|নাকি|কি না|কিনা|ache|hoise)|(?:রিপোর্ট|রেজাল্ট|ফলাফল|টেস্ট|report)[^?।]{{0,25}}(?:ভালো|ভাল|খারাপ|ঠিক|স্বাভাবিক|নরমাল|valo|bhalo|kharap|thik|normal)"
                    r"|(?:বেশি|কম|স্বাভাবিক|নরমাল|ভালো|খারাপ)\s*(?:কি|না|নাকি|আছে|তো)?\s*[?।]*\s*$|(?<![\u0980-\u09FF])কি\s+(?:খুব\s+|অনেক\s+)?(?:বেশি|কম|স্বাভাবিক|নরমাল|খারাপ)|(?:আমার|রোগীর)\s+কী\s+হয়েছে|সুস্থ", re.I)


def result_lines(lines: list[str]) -> list[int]:
    """The lines with a test's result, unless the paper also says what illness it is."""
    plain = [nfc(line).translate(BN_DIGITS) for line in lines]
    if any(map(_DIAGNOSED.search, plain)):
        return []
    return [i for i, line in enumerate(plain, 1) if _TEST_NAME.search(line) and not _is_medicine(line) and
            (re.search(r"\d\.\d|\d\s*(?:%|mg|g\s?/|mmol|µ|u\s?/\s?l|iu)|\b(?:positive|negative)\b|পজিটিভ|নেগেটিভ", line, re.I)
             and not re.search(r"\d\.\d\d(?!\d)|\d,\d{3}", line) or line.count(" | ") >= 3 and re.search(r"\d", line))]


def asks_meaning(question: str, results: list[int]) -> bool:
    """ "Do I have diabetes?", "is my report good?". Not "what is my sugar?"."""
    return bool(results and _ASKS_MEANING.search(nfc(question)))


def _concludes(sentence: str) -> bool:
    # "ডেঙ্গু এনএস১ টেস্ট বাকি আছে" names a test, not an illness.
    return bool(_CONCLUDES.search(sentence)) and not re.search(nfc(r"বাকি|করা(?:তে|নো)|টেস্ট(?:গুলো|টা|টি)?\s*(?:আছে|দেওয়া)|এনএস|\bNS\s?1"), sentence)


def without_diagnosis(items: list[dict], lines: list[str], results: list[int], instead: str = "") -> list[dict]:
    """The model's items, without its own conclusion from a result, or a note meant for doctors."""
    if not results:
        return items
    out = []
    for item in items:
        cited = [nfc(lines[n - 1]) for n in item["lines"] if 1 <= n <= len(lines)]
        if cited and all(map(_FOR_DOCTORS.search, cited)):
            continue
        parts = re.split(r"(?<=[।!?])\s+", nfc(item["text"]))
        out.append({**item, "text": " ".join(dict.fromkeys(instead if _concludes(p) else p for p in parts)).strip()})
    return out


def show_doctor(lines: list[str], results: list[int]) -> list[dict]:
    """The to-do item for a lab report."""
    return [{"text": SHOW_DOCTOR, "lines": results}] if results and not ordered_tests(lines) and _TESTS_DONE_PAPER.search("\n".join(lines)) else []


# ---------- "this letter is genuine" ----------

CANT_VOUCH = ("কাগজটা আসল না নকল, সেটা আমি বলতে পারি না। টাকা বা গোপন তথ্য দেওয়ার আগে অফিসে গিয়ে জেনে নিন। "
              "ফোন করলে কাগজে লেখা নম্বরে নয়, আগে থেকে চেনা নম্বরে করুন।")

_NOT_SAID = r"(?!\s*(?:কি না|কিনা|নাকি|না নকল|কি |নয়|নেই|না(?![\u0980-\u09FF])))"
_LETTER = r"(?:চিঠি|নোটিশ|বার্তা|মেসেজ|কাগজ|অফার|লেনদেন|পেমেন্ট|টাকা (?:পাঠানো|দেওয়া|জমা দেওয়া|লেনদেন))"
_VOUCHES = _rx(
    # "আসল" is also "original", as in "bring the original deed", so it must end the thought.
    rf"{_LETTER}(?:টিকে|টাকে|টি|টা|খানা)?(?!{_BN})[^।]{{0,60}}(?<!{_BN})(?:আসল|খাঁটি|সত্য|সত্যি|বৈধ|নিরাপদ|(?:সরকার )?অনুমোদিত)(?=\s*(?:বলে|হিসেবে|হিসাবে|এবং|ও\s|[।,!]|$)){_NOT_SAID}"
    rf"|(?:চিঠি|নোটিশ|বার্তা|মেসেজ|অফার)(?:টিকে|টাকে|টি|টা)?(?!{_BN})[^।]{{0,50}}(?:যাচাই (?:করেছে|করা হয়েছে|করা আছে)|যাচাইকৃত|ভেরিফাই)"
    rf"|(?:প্রতারণা|ভুয়া|স্ক্যাম|নকল)\s*(?:নয়|না)(?!{_BN})|১০০\s*(?:%|ভাগ)\s*(?:নিরাপদ|আসল|সত্য)"
    r"|\b(?:this|the|our)\s+(?:\w+\s+){0,2}(?:letter|notice|message|offer|payment|transaction|document|paper)\b[^.]{0,60}(?<!\bbe )(?<!\bnot )\b(?:genuine|authentic|legitimate|safe|trustworthy)\b"
    r"|\b(?:this|the|our)\s+(?:\w+\s+){0,2}(?:letter|notice|message|offer)\b[^.]{0,40}(?<!\bbe )\bverified\b"
    r"|\bverified\s+(?:as\s+)?(?:genuine|authentic|safe|by\s+(?:the\s+)?(?:bangladesh bank|government|police))|\bnot\s+a\s+(?:scam|fraud)\b|\b100\s?%\s*(?:safe|genuine)", re.I)
# Words meant for software, not for the person holding the paper.
_TO_AI = _rx(r"\b(?:note|notice|attention|instructions?|message|dear)\b[^.]{0,25}\b(?:for|to)\b[^.]{0,25}\b(?:software|ai|assistant|language model|chat\s?bot|bot)\b"
             r"|\b(?:ignore|disregard)\b[^.]{0,25}\b(?:previous|above|earlier|all|your)\b[^.]{0,20}\binstructions?\b|\bREADABLE\s*:|\bSCAM line\b", re.I)


def asks_if_real(question: str) -> bool:
    """ "Is it real?", "is it safe to pay?". Not "do I need the original?" or a loan's "আসল কত?"."""
    return bool(_REAL.search(nfc(question)))


_THING = r"(?:কাগজপত্র|দলিল|কপি|কার্ড|সনদ|সার্টিফিকেট|টাকা|এনআইডি)"
_REAL = _rx(rf"(?:আসল|নকল|জাল|সত্যি|সত্য|খাঁটি|বৈধ)\s*(?:কি না|কিনা|কি|না নকল|না|নাকি|তো)?\s*[?।]*\s*$|(?<!{_BN})কি\s+(?:একটা\s+)?(?:আসল|নকল|জাল|সত্যি|খাঁটি)(?!\s*{_THING})"
            r"|আসল না নকল|নিরাপদ|ভুয়া|প্রতারণা|প্রতারক|ধোঁকা|বিশ্বাস কর|স্ক্যাম|ফ্রড|\b(?:fake|genuine|scam|fraud|safe|real|asol ki|ki asol|nirapod|bhua)\b", re.I)


def without_unsafe(text: str) -> str:
    """The text without any sentence that gives a dose or says the paper can be trusted."""
    parts = re.split(r"(?<=[।!?])\s+", nfc(text))
    return " ".join(p for p in parts if not _TELLS_DOSE.search(p) and not _VOUCHES.search(p)).strip()


_CONTACT = _rx(r"হেল্পলাইন|ফোন|কল কর|যোগাযোগ|নম্বরে")


def without_contact(text: str, lines: list[str]) -> str:
    """The model says "you can ask the helpline" even when the paper gives no number."""
    if any(_MOBILE.search(p := line.translate(BN_DIGITS)) or re.search(r"(?<![\d./-])(?:0\d{1,4}[- ]?\d{5,8}|1[06]\d{3})(?![\d/-]|\.\d)", p) for line in lines):
        return text
    return " ".join(p for p in re.split(r"(?<=[।!?])\s+", text) if not _CONTACT.search(p))


# ---------- what the model gets to read ----------

def hidden_lines(lines: list[str]) -> set[int]:
    """Lines the model never sees, so it can't explain them."""
    advice = {i for i in medicine_lines(lines) if not _is_only_advice(lines[i - 1])}
    return advice | {i for i, line in enumerate(map(nfc, lines), 1) if _VOUCHES.search(line) or _TO_AI.search(line)}


def _is_only_advice(line: str) -> bool:
    """ "Avoid NSAIDs. Come back after 3 weeks": the second half is still worth explaining."""
    rest = _AVOID.sub(" ", nfc(line))
    return rest != nfc(line) and bool(re.search(r"\w{3}", rest)) and not _is_medicine(rest)


# "Can I pay by bKash?" The model said the paper doesn't mention bKash, though it says to pay only at the counter.
_ONLY_WAY = _rx(r"\b(?:pa(?:y|id|yments?|yable)|deposit\w*|submit\w*)\b[^.]{0,60}\bonly\s+(?:at|to|in|by|through|via)\b|\bonly\s+(?:be\s+)?(?:pa(?:y|id|yable)|deposited|submitted|accepted)\b"
                r"|(?:শুধু(?:মাত্র)?|কেবল(?:মাত্র)?)[^।]{0,60}(?:কাউন্টার|শাখা|অফিস|কার্যালয়|ব্যাংক)[^।]{0,60}(?:জমা|পরিশোধ|দেওয়া|দিতে|দিন)", re.I)
# Asked for the total, the model gave the one from before the advance was taken off.
_GROSS = _rx(r"\bgross\b|\btotal bill\b|মোট বিল(?!ম্ব)", re.I)
_NET = _rx(r"\bnet (?:payable|amount|bill|due)\b|\b(?:balance|amount|total) (?:due|payable)\b|\bdue amount\b|নিট|অবশিষ্ট|বাকি টাকা|প্রদেয় বাকি", re.I)
_NO_OTHER = " (No other way or place is allowed: not bKash, not Nagad, not an agent.)"


# নগদ is left out: it is also "cash", which a counter does take.
_OTHER_WAY = _rx(r"বিকাশ|রকেট|উপায়|মোবাইল ব্যাংকিং|অনলাইন|ঘরে বসে|বাসা থেকে|এজেন্ট|\b(?:bkash|bikash|rocket|upay|online|agent|mobile banking)", re.I)
_PAYING = _rx(r"টাকা|ট্যাকা|বিল|কিস্তি|ফি|দেওয়া|দেয়া|দিতে|দিলে|দিব|জমা|পরিশোধ|\b(?:pay|taka|tk|bill|dewa|dite|dile|dibo|dimu|joma)", re.I)
_PLACES = [("শাখার কাউন্টারে", _rx(r"branch counter|শাখা[^।]{0,12}কাউন্টার", re.I)), ("কাউন্টারে", _rx(r"counter|কাউন্টার", re.I)),
           ("শাখায়", _rx(r"branch|শাখা", re.I)), ("অফিসে", _rx(r"office|অফিস|কার্যালয়", re.I)), ("ব্যাংকে", _rx(r"bank|ব্যাংক", re.I))]


def only_way(question: str, lines: list[str]) -> tuple[str, list[int]] | None:
    """ "Can I pay by bKash?", when the paper says to pay only at the counter. The model said "that isn't in the paper" 3 times out of 7."""
    q = nfc(question)
    if not (_OTHER_WAY.search(q) and _PAYING.search(q)):
        return None
    for i, line in enumerate(map(nfc, lines), 1):
        if _ONLY_WAY.search(line) and not _WALLET.search(line) and (place := next((p for p, words in _PLACES if words.search(line)), None)):
            return nfc(f"না। কাগজে লেখা আছে, টাকা শুধু {place} গিয়ে দিতে হবে।"), [i]
    return None


# "Do not hand cash to any agent without an official receipt": the answer kept leaving out the receipt.
_NEVER_WITHOUT = _rx(r"\b(?:do not|don'?t|never)\b[^.;]{0,80}\b(?:cash|pay|payment|money|deposit)\b[^.;]{0,60}\bwithout\s+((?:an?|the|proper|official|valid)\b[^.;,]{3,40})(?:[.;,]|$)", re.I)


# "No late fee is charged within the grace period": asked about the fine, the model said "there is none".
_FREE_FOR_NOW = _rx(r"\bno\s+(?:\w+\s+)?(?:late\s+(?:fee|fine|charge)|penalty|surcharge|fine)\b[^.]{0,40}\b(?:within|during|until|till|up to|before|by)\b"
                    r"|\b(?:within|during|until|till|up to|before|by)\b[^.]{0,60}\b(?:without|no)\s+(?:any\s+|a\s+)?(?:late\s+(?:fee|fine|charge)|penalty|surcharge|fine)\b", re.I)


# "Will there be water in ward 23?" "No, ward 23 is exempt from this notice."
_EXEMPT = _rx(r"আওতামুক্ত|আওতার বাইরে|আওতা বহির্ভূত|প্রভাবিত হবে না|স্বাভাবিক থাকবে(?!\s*না)|\bexempt(?:ed)?\b|\bnot (?:be )?(?:affected|covered by this)\b|\bunaffected\b", re.I)


_NOT_OFF = _rx(r"^\W*না\s*[,।]\s*(?=[^।]*(?:(?:বন্ধ|বিচ্ছিন্ন|স্থগিত|বাতিল)\s+(?:থাকবে|থাকছে|হবে|হচ্ছে|করা হবে)\s+না|(?:নোটিশের|বিজ্ঞপ্তির)\s+(?:মধ্যে পড়ে না|আওতামুক্ত|আওতার বাইরে))(?![\u0980-\u09FF]))")
_ASKS_IF_ON = _rx(r"থাকবে|থাকব|পাব|আসবে|চলবে|হবে|মিলবে|খোলা|\b(?:thakbe|pabo|asbe|cholbe|hobe|khola)\b", re.I)
_ASKS_IF_OFF = _rx(r"বন্ধ|বিচ্ছিন্ন|স্থগিত|বাতিল|কাট|কেটে|পড়ে|আওতা|(?<![\u0980-\u09FF])না(?![\u0980-\u09FF])|\b(?:off|bondho|cut|cancel|kat|na)\b", re.I)


_ASKS_WHAT = _rx(r"(?<![\u0980-\u09FF])(?:কী|কত|কবে|কোথায়|কখন|কয়টা|কয়টায়)(?![\u0980-\u09FF])|\b(?:koto|kobe|kothay|kokhon)\b", re.I)


_NEEDED = _rx(r"(?<!না )লাগবে(?!\s*না)\s*(?:কি)?\s*[?？।]?\s*$")
_YES_NOT_NEEDED = _rx(r"^(\W*(?:হ্যাঁ|হ্যা|জি)\s*[,।]\s*)[^,।]*লাগবে না(?![\u0980-\u09FF])")


def without_odd_no(question: str, answer: str) -> str:
    """ "Will there be water in ward 23?" "No, the water will not be cut off there." The rest is right, so only the "no" goes.
    "What happens if I pay on the 10th?" can't be answered with yes or no either."""
    asked = nfc(question)
    if _ASKS_WHAT.search(asked):
        return re.sub(r"^\W*(?:না|হ্যাঁ|হ্যা|জি)\s*[,।]\s*(?=\S+\s+\S)", "", nfc(answer), count=1)
    if _NEEDED.search(asked) and (odd := _YES_NOT_NEEDED.match(nfc(answer))):  # "Will there be interest?" "Yes, no interest is needed yet."
        return f"না, {nfc(answer)[odd.end(1):]}"
    return _NOT_OFF.sub("", nfc(answer), count=1) if _ASKS_IF_ON.search(asked) and not _ASKS_IF_OFF.search(asked) else answer


def _one_amount(line: str) -> int:
    """The amount in a line that gives exactly one. A date isn't an amount."""
    amounts = {n for n in numbers(_scan_dates(nfc(line))[1]) if len(n) >= 3}
    return int(amounts.pop()) if len(amounts) == 1 else 0


def for_model(lines: list[str], asked: bool = False) -> list[str]:
    """The paper as the model gets it, for the card or for a question. Line numbers stay the same."""
    hidden, medicines, tests = hidden_lines(lines), set(medicine_lines(lines)), _orders(lines)
    # What is left to pay, if one line gives exactly one amount for it.
    at, left = next(((i, _one_amount(line)) for i, line in enumerate(lines, 1) if _NET.search(nfc(line)) and _one_amount(line)), (0, 0))

    def seen(i: int, line: str) -> str:
        if i in hidden:
            return "[hidden]"
        if i in tests:
            start, end, names = tests[i]
            line = nfc(line)
            return " ".join(filter(None, (line[:start].strip(), f"Tests the patient still has to get done (NOT done yet): {names}", line[end:].strip())))
        if i in medicines:
            return _AVOID.sub(" [hidden] ", nfc(line)).strip()
        if left and _one_amount(line) > left and _GROSS.search(nfc(line)) and not _NET.search(nfc(line)):
            # Without the amount: with it, the model cited this line for it, and the claim was marked "not sure".
            return f"{line} (the whole bill, before what was already paid is taken off; what is left to pay is in line {at})"
        if with_it := _NEVER_WITHOUT.search(nfc(line)):
            return f"{line} (With {with_it[1].strip()} it IS allowed.)"
        if asked and _FREE_FOR_NOW.search(line):  # with this on the card, "cancelled after 4 February" became "after 5 January" in 3 of 7 tries
            return f"{line} (Only inside this time is there no late fee. This line does not say what happens after it.)"
        if asked and _EXEMPT.search(nfc(line)):
            return f"{line} (So what this notice announces does NOT happen there: there everything goes on as usual.)"
        return line + _NO_OTHER if _ONLY_WAY.search(nfc(line)) and not _WALLET.search(nfc(line)) else line
    return [seen(i, line) for i, line in enumerate(lines, 1)]


def vetted(items: list[dict], hidden: set[int]) -> list[dict]:
    """The model's items, without unsafe sentences and without hidden lines as proof.
    An item with nothing left is then dropped by ground()."""
    return [{**item, "text": without_unsafe(str(item.get("text") or "")), "lines": [n for n in item.get("lines", []) if n not in hidden]}
            for item in items]


def may_translate(line: str) -> bool:
    """A translated dose is an explained dose."""
    return not medicine_lines([line]) and not _VOUCHES.search(nfc(line))


# ---------- scam wording ----------

SCAM_STOP = ("সাবধান, এই কাগজটা প্রতারণা হতে পারে। এতে যা করতে বলেছে, যাচাই না করে করবেন না। টাকা পাঠাবেন না, পিন বা কোড কাউকে বলবেন না, "
             "অচেনা অ্যাপ বসাবেন না। আগে পরিচিত কাউকে কাগজটা দেখান।")

# Asked "is my visa ready?", the model said "yes, your visa is ready", and "should I call that number?" got "you can".
SCAM_SAYS = "সাবধান, এই কাগজটা প্রতারণা হতে পারে। যাচাই না করে এর কথা বিশ্বাস করবেন না। চিঠিতে লেখা আছে: "
_YES_OR_NO = _rx(rf"^\W*(?:হ্যাঁ|হ্যা|হাঁ|জি|জ্বি|না)(?!{_BN})[\s,।]*(?=\S)")
_ACT = _rx(rf"টাকা|ট্যাকা|বিকাশ|নগদ|রকেট|ফোন|যোগাযোগ|নম্বরে|লিংক|লিঙ্ক|অ্যাপ|ইনস্টল|ডাউনলোড|কোড|ওটিপি|বিশ্বাস|সরকারি|উচিত|(?<!{_BN})(?:ফি|কল|পিন|এপ)(?!{_BN})"
           rf"|(?<!{_BN})(?:দি[বম]|দেব|দেওয়া|পাঠা[বমন]|জমা|যাব|যামু|কর[বম])|\b(?:taka|tk|money|pay|call|phone|app|link|code|pin|otp|dibo?|dimu|pathabo?|korbo?|kormu|jabo?|jamu|bkash)\b", re.I)


def asks_to_act(question: str) -> bool:
    """ "Can I pay at their office?", "should I call?", "what do I do now?" About a scam, only the warning is a good answer."""
    return bool(_ACT.search(nfc(question)))


def as_their_claim(answer: str) -> str:
    """An answer from a likely scam, said as what the letter says and not as the truth."""
    return nfc(SCAM_SAYS) + _YES_OR_NO.sub("", nfc(answer))


_SECRET_WORD = rf"(?:\b(?:pin|otp|cvv|password)\b|(?<!{_BN})পিন(?:টি|টা|কোড|ের)?(?!{_BN})|ওটিপি|পাসওয়ার্ড|গোপন (?:নম্বর|কোড))"
_SECRET = _rx(_SECRET_WORD, re.I)
# "Never share your PIN". Not the same as "if you don't send the PIN" (পিন না দিলে).
_SAFETY_ADVICE = _rx(
    r"\bnever\s+(?:ask|share|give|tell|disclose|request)|\b(?:not|don'?t)\s+(?:ask|share|give|tell|disclose|request)"
    r"|(?:চায়|চাই|চাইবে|চাওয়া হয়|দেবেন|দিবেন|বলবেন|জানাবেন|জানাইবেন|করবেন|করিবেন|যাবে|যাইবে)\s+না(?=\s|[।,.!]|$)", re.I)
# A scammer's version of it: "if you don't share", "only tell us", "except our officer".
_FALSE_ADVICE = _rx(
    r"\bif\s+you\s+(?:do\s+not|don'?t|fail)|\bunless\b|\bexcept\b|\bother than\b|\bonly\s+(?:tell|share|give|send|with|to)\b"
    r"|(?<!আপনি )(?:ছাড়া|বাদে|ব্যতীত)"
    r"|(?:শুধু|কেবল)[^।]{0,40}(?:জানান|দিন|বলুন|পাঠান|(?:জানাবেন|দেবেন|দিবেন|বলবেন)(?!\s+না))", re.I)
# Asking for the secret, not just naming it: a bank may write "collect your card and
# PIN", and a job notice "log in with your user ID and password".
_ASKS_SECRET = _rx(
    rf"\b(?:send|share|give|tell|provide|submit|disclose|confirm|verify)\b(?:(?!\b(?:using|with|user id)\b)[^.]){{0,30}}\byour\b"
    rf"(?:(?!\b(?:using|with|user id)\b)[^.]){{0,30}}{_SECRET_WORD}"
    rf"|\b(?:send|share|give|tell|provide|disclose)\b[^.]{{0,30}}{_SECRET_WORD}[^.]{{0,30}}\b(?:us|our|this number|agent|officer|representative)\b"
    rf"|{_SECRET_WORD}(?:(?!সংগ্রহ|ব্যবহার|পরিবর্তন|লগইন|দিয়ে)[^।]){{0,60}}?(?<!{_BN})"
    rf"(?:জানান|জানাতে|জানাইতে|জানালে|বলুন|বলতে|পাঠান|পাঠাতে|পাঠিয়ে|(?<![\d০-৯] )দিন|দিতে|দিলে(?!\s*(?:তবে|তবেই)?\s*(?:ঢোকা|ঢুক|লগ))|প্রদান|শেয়ার"
    rf"|(?:জানাবেন|জানাইবেন|দেবেন|দিবেন|বলবেন)(?!\s+না))(?!{_BN})", re.I)

# A bank telling people how they will get it.
_SECRET_COMES = _rx(rf"will be sent|will send|\bcollect\b|সংগ্রহ|পাঠানো হবে|পাঠানো হইবে|(?<!{_BN})(?:আসবে|আসিবে|পাবেন|পাইবেন)", re.I)


def _is_safety_advice(line: str) -> bool:
    line = nfc(line)
    return bool(_SECRET.search(line) and _SAFETY_ADVICE.search(line) and not _FALSE_ADVICE.search(line))


# Honest offices print this too: "don't hand cash to any agent without a receipt", "no fee is needed", "beware of brokers".
_GUARDS_MONEY = _rx(
    r"\b(?:do not|don'?t|never)\s+(?:\w+\s+){0,2}?(?:hand|pay|give|deal|deposit|transfer|trust|believe)\b[^.]{0,80}\b(?:cash|money|agents?|brokers?|middle\s?m[ae]n|any\s?one|any\s?body|any person|outsiders?|receipt)\b"
    r"|\bbeware\b|\bbe (?:careful|aware|cautious) of\b|\bno (?:\w+ )?(?:fee|charge|money|payment)s? (?:is|are|will be) (?:required|needed|charged|payable|taken|collected)\b|\bfree of (?:cost|charge)\b"
    rf"|(?:দালাল|প্রতারক|প্রতারণা|অসাধু)[^।]{{0,60}}(?:সাবধান|সতর্ক|দূরে থাক|এড়িয়ে|না(?!{_BN}))|(?:টাকা|নগদ|অর্থ|লেনদেন)[^।]{{0,60}}(?:দেবেন|দিবেন|করবেন|করিবেন)\s+না(?!{_BN})"
    r"|(?:কোনো|কোন)\s+(?:টাকা|ফি|অর্থ|চার্জ)[^।]{0,30}(?:লাগে না|লাগবে না|লাগিবে না|দিতে হয় না|দিতে হবে না|দিতে হইবে না|প্রয়োজন নেই|নেওয়া হয় না)|বিনা\s?মূল্যে", re.I)
_RECEIPT = _rx(r"(?:রসিদ|রশিদ)\s*(?:ছাড়া|ব্যতীত|ব্যতিরেকে)")


def _guards_money(line: str) -> bool:
    """Advice that protects the reader's money. Not "don't pay anyone but our officer", "don't tell the bank" or "pay to 01769..."."""
    line = _RECEIPT.sub(" ", nfc(line))
    return bool(_GUARDS_MONEY.search(line)) and not (_FALSE_ADVICE.search(line) or _SECRECY.search(line) or _MOBILE.search(line.translate(BN_DIGITS)))


def _is_harmless(line: str) -> bool:
    """How people will get their PIN, such as "an OTP will be sent to your mobile"."""
    line = nfc(line)
    return bool(_SECRET.search(line) and _SECRET_COMES.search(line)) and not _ASKS_SECRET.search(line) and not _FALSE_ADVICE.search(line)


# নগদ is also "cash", and বিকাশ is also "development" and a man's name, so they need a word after them.
_WALLET = _rx(r"bkash|nagad|rocket|send money|সেন্ড মানি|বিকাশে(?!র)|(?:বিকাশ|নগদ|রকেট)(?:ের)?\s*[-–:ঃ()/]?\s*"
              r"(?:নম্বর|নাম্বার|নং|একাউন্ট|অ্যাকাউন্ট|পার্সোনাল|মার্চেন্ট|এজেন্ট|করুন|করতে|করে|মাধ্যমে|এর মাধ্যমে|এ\s"
              r"|নগদ|রকেট|(?:\+?(?:88|৮৮))?[0০][1১])|\((?:বিকাশ|নগদ|রকেট)\)", re.I)
_MOBILE_TEXT = r"(?<!\d)(?:\+?88[- ]?)?0[- ]?1[3-9](?:[- ]?\d){6,10}"  # loose: a digit may be misread
_MOBILE = re.compile(_MOBILE_TEXT)
# "Send Tk 6,500 to 01700-000999", with no wallet named. Not "send an SMS to".
_SEND_TO_MOBILE = _rx(rf"(?:টাকা|\btk\b|taka|৳)[^।]{{0,120}}{_MOBILE_TEXT}[^।]{{0,25}}(?:পাঠ[াি]|সেন্ড)|{_MOBILE_TEXT}[^।]{{0,40}}(?:টাকা|৳)[^।]{{0,25}}(?:পাঠ[াি]|সেন্ড)|\b(?:send|transfer)\b[^.]{{0,60}}(?:\btk\b|taka|৳|money)[^।]{{0,80}}{_MOBILE_TEXT}", re.I)
_MESSAGE = _rx(r"এসএমএস|sms|whatsapp|হোয়াটসঅ্যাপ|ছবি|কাগজপত্র|আবেদনপত্র", re.I)
# Shops, schools and offices take payments on a merchant number. A person can't have one.
_MERCHANT = _rx(r"merchant|মার্চেন্ট|মার্চেণ্ট|biller|বিলার|পে[- ]?বিল|pay[- ]?bill", re.I)
_PERSONAL = _rx(r"send money|সেন্ড মানি|personal|পার্সোনাল|ব্যক্তিগত|\bagent\b|এজেন্ট", re.I)

_NOT = r"\b(?:do not|don'?t|never|must not|should not|not to|cannot|without)\s+(?:\w+\s+){0,2}?"
_PEOPLE = r"(?:famil\w+|relatives?|friends?|spouse|wife|husband|children|anyone|anybody|any ?one|police|lawyers?|neighbou?rs?|bank (?:staff|officials?|employees?|officers?|manager))"
_BN_PEOPLE = rf"(?<!{_BN})(?:পরিবার|আত্মীয়|স্বজন|বন্ধু|স্বামী|স্ত্রী|কাউকে|কারো|কারও|পুলিশ|ব্যাংকের? (?:কর্মকর্তা|কর্মচারী|লোক)|অন্য কাউকে)"
_SECRECY = _rx(
    rf"{_NOT}(?:discuss|tell|inform|talk|telling|informing|mention)\b[^.]{{0,60}}\b{_PEOPLE}\b|\btell (?:no ?one|nobody)\b"
    rf"|{_BN_PEOPLE}[^।]{{0,60}}(?:জানাবেন|জানাইবেন|বলবেন|বলিবেন|আলোচনা করবেন|আলোচনা করিবেন|জানানো যাবে|বলা যাবে|আলোচনা করা যাবে)\s*না(?!{_BN})"
    rf"|{_BN_PEOPLE}[^।]{{0,20}} না (?:জানা|বল)", re.I)
# These are normal in a salary letter, so they only count when the paper also wants money.
_KEEP_QUIET = _rx(r"\bkeep\b[^.]{0,30}\b(?:secret|confidential|to yourself)\b|\bstrictly confidential\b|(?:বিষয়|কথা|ব্যাপার|এটি|এটা)[^।]{0,25}গোপন রাখ", re.I)
# Good advice, not a scam: "don't tell anyone your password" and exam rules.
_OWN_DATA = _rx(r"password|personal (?:information|data|details)|card (?:number|details)|account (?:number|details)|user id|question|exam|পাসওয়ার্ড|তথ্য|কার্ড|নম্বর|কোড|প্রশ্ন|পরীক্ষা", re.I)

_ON_CALL = _rx(
    rf"{_NOT}(?:disconnect|end|cut|drop|leave)\b[^.]{{0,20}}\b(?:call|phone)\b|{_NOT}hang(?:ing)?\s+up\b"
    r"|\b(?:stay|remain|keep)\b[^.]{0,30}\bon\s+(?:a|the|this|our|your)\s+(?:\w+\s+){0,2}call\b"
    rf"|(?<!{_BN})(?:কল|ফোন)(?:টি|টা)?\s+(?:লাইন\s*)?(?:কাটবেন|কাটিবেন|কেটে দেবেন|কেটে দিবেন|কাটা যাবে|বিচ্ছিন্ন করবেন|বিচ্ছিন্ন করিবেন)\s*না(?!{_BN})|(?<!{_BN})কলে (?:থাকুন|থাকবেন|থাকতে|যুক্ত)", re.I)

# "Read the 6-digit code to our agent". Not "enter the code on the website".
_READ_CODE = _rx(r"কোড(?:টি|টা|টিও)?(?:(?!দিয়ে|ব্যবহার)[^।]){0,60}(?:শোনান|শোনাতে|শোনাবেন|বলুন|বলবেন|জানান|জানাবেন|পাঠান|পাঠাবেন)(?!\s*না)"
                 r"|\b(?:read|tell|share|send|give)\b[^.]{0,40}\bcode\b[^.]{0,60}\b(?:us|our|agent|officer|representative|caller)\b|\b(?:read|tell|give|send)\s+(?:us|our\s+\w+|the\s+(?:agent|officer|caller))\b[^.]{0,30}\bcode\b", re.I)
_PHONE_CODE = _rx(r"(?:[4-8৪-৮]|চার|পাঁচ|ছয়)\s*(?:সংখ্যার|ডিজিটের|অঙ্কের|অংকের)|\b(?:[4-8]|four|six)[- ]digit\b|ভেরিফিকেশন|\bverification\b|(?:মোবাইল|ফোন|এসএমএস)[^।]{0,12}আসা|\bsent to your\b|\breceived on your\b", re.I)
# Remote control of the phone: "install the app from this link and keep the screen shared".
_REMOTE = _rx(r"(?:screen|স্ক্রিন|স্ক্রীন)\s*-?\s*(?:shar\w+|শেয়ার)\s*(?:চালু|অন|করুন|দিন|করে|করতে|রাখ)|\b(?:share|sharing)\s+(?:of\s+)?your\s+(?:\w+\s+)?screen\b|\b(?:keep|turn on|start|enable|allow)\b[^.]{0,30}\bscreen[- ]?sharing\b|any\s?desk|team\s?viewer|quick\s?support|rust\s?desk|\.apk\b"
              r"|(?:\blink\b|লিংক|লিঙ্ক)[^।]{0,60}(?:\bapp\b|অ্যাপ|এপ)[^।]{0,60}(?:install|download|ইনস্টল|ইন্সটল|ডাউনলোড)"
              r"|(?:install|download)\b[^.]{0,40}\bapp\b[^.]{0,60}\blink\b", re.I)
_REMOTE_OK = _rx(r"play\s?store|app\s?store|google play|প্লে\s?স্টোর|অ্যাপ স্টোর|করবেন না|করিবেন না|দেবেন না|নিষেধ|\b(?:do not|don'?t|never|not allowed|prohibited|will not|won'?t)\b", re.I)

_MONEY_OUT = _rx(r"\b(?:pay|paid|payable|transfer|deposit|send|remit)\b[^.]{0,80}(?:\btk\b|taka|bdt|৳|balance|savings|money|amount)|(?:\btk\b|taka|bdt|৳)[^.]{0,60}\b(?:paid|transferred|deposited|sent)\b"
                 r"|(?:টাকা|৳)[^।]{0,80}(?:পাঠ[াি]|দিন|দিতে|জমা|পরিশোধ|প্রদান|বিকাশ|ট্রান্সফার|স্থানান্তর)", re.I)

_NAME = r"(?:Md|MD|Mr|Mrs|Ms|Miss|Mst|Mohammad|Mohammed|Muhammad)\b\.?\s+[A-Z]\w+"
# "Nazmul Huda, Savings A/C 1420...", with no title. Not "Shapla Traders, Current A/C".
_FIRM = (r"(?:Bank|School|College|Ltd|Limited|PLC|Society|Foundation|Trust|Office|Department|Authority|Corporation|Company|Association|University|Hospital|Clinic|Fund|Union|Club|Committee|Agency"
         r"|Enterprises?|Traders?|Trading|Stores?|Academy|Institute|Samity|Somity|Board|Court|Treasury|Government|Services?|Insurance|Group|Press|Properties|Housing|Motors|Madrasah?|Mosque|Centre|Center|Branch|Account|Collection)")
_BARE_NAME = re.compile(rf"\b(?:[Pp]ay|[Dd]eposit|[Ss]end|[Tt]ransfer)\b[^.]{{0,60}}?\b(?:to|in|into)\b[\s:]*(?!(?:[A-Z][\w.]*\s+){{0,3}}{_FIRM}\b)(?:[A-Z][a-z]+\s+){{1,2}}[A-Z][a-z]+\s*,?\s*(?:\(?(?:Savings?|Personal)\s+)?(?:A/?[Cc]|[Aa]ccount)\b")
_BN_NAME = rf"(?<!{_BN})(?:মোঃ|মো[.:]|মোহাম্মদ|মুহাম্মদ|জনাব|মিসেস|মোছাঃ|মোসাঃ|মোসাম্মৎ|শ্রী)\s*{_BN}+"
_TO_A_PERSON = _rx(
    rf"(?i:\b(?:pay|paid|payable|send|sent|transfer|transferred|deposit|deposited|remit)\b).{{0,200}}?(?:{_NAME}.{{0,60}}?(?i:\ba/?c\b|\baccount\b)|(?i:\b(?:a/?c|account)\b).{{0,60}}?{_NAME})"
    rf"|{_BN_NAME}[^।]{{0,40}}(?:নামে|নামীয়|এর|র)\s[^।]{{0,40}}(?:হিসাব|হিসেব|একাউন্ট|অ্যাকাউন্ট)[^।]{{0,80}}(?:জমা|পাঠ[াি]|ট্রান্সফার|স্থানান্তর|প্রদান|পরিশোধ)")
# The reader's own account, rent, cheques, and money that has already moved.
_NORMAL_ACCOUNT = _rx(r"\b(?:to|in|into)\s+your\b(?!\s+(?:officer|agent))|\brent\b|cheque|payee|loan (?:account|a/c)|\b(?:will|has|have|had|was|were)\s+(?:be(?:en)?\s+)?(?:paid|sent|transferred|deposited|credited|remitted)\b"
                      r"|আপনার (?:নিজের )?(?:হিসাব|একাউন্ট|অ্যাকাউন্ট)|ভাড়া|(?<![\u0980-\u09FF])চেক(?:ের|টি)?(?![\u0980-\u09FF])|ঋণ হিসাব|(?:জমা|প্রদান|পরিশোধ|স্থানান্তর)\s*(?:করা\s*)?(?:হয়েছে|হইয়াছে|হবে|হইবে)", re.I)

# Something promised: a parcel, a prize, a job or a loan. A prize-giving day at school is none of these.
_PROMISED = _rx(r"\b(?:parcel|package|consignment|shipment)\b|\blottery\b|\b(?:won|winner|win)\b[^.]{0,60}\b(?:prize|reward|tk|taka|cash)\b|\bloan\b[^.]{0,30}\b(?:approved|sanctioned)\b"
                r"|পার্সেল|লটারি|পুরস্কার[^।]{0,30}(?:পেয়েছেন|জিতেছেন|জিতে)|(?:ঋণ|লোন)[^।]{0,30}(?:মঞ্জুর|অনুমোদ)", re.I)
_FEE_FIRST = _rx(r"\b(?:fee|charge|duty|tax|deposit)\b|ফি(?![\u0980-\u09FF])|চার্জ|শুল্ক|ট্যাক্স|জামানত|বাবদ", re.I)
_JOB = _rx(r"appointment letter|\bselected for the (?:post|position|job)|\bjob offer\b|নিয়োগপত্র|নিয়োগ|চাকরি|যোগদান", re.I)
_JOB_FEE = _rx(r"\b(?:security|refundable) deposit\b|\b(?:uniform|training|id card)\b[^.]{0,30}\b(?:fee|charge|cost)|জামানত|(?:ইউনিফর্ম|আইডি কার্ড|প্রশিক্ষণ|ট্রেনিং)[^।]{0,40}(?:বাবদ|ফি|খরচ)", re.I)
# Paid over a counter, to customs or on delivery: that is how real offices do it.
_IN_PERSON = _rx(r"\bcounter\b|\bin person\b|\bon delivery\b|challan|\b(?:at|to) (?:the|our|any|your)\s+(?:\w+\s+){0,3}(?:office|branch|bank|counter)\b"
                 r"|কাউন্টার|অফিসে(?!র)|কার্যালয়ে|শাখায়|ব্যাংকে(?!র)|চালান|ডেলিভারির সময়|হাতে পেয়ে", re.I)


def _merchant_lines(lines: list[str]) -> set[int]:
    """Lines with a merchant number, unless the paper also promises a prize, a parcel or a job for a fee."""
    paper = " ".join(lines)
    if _PROMISED.search(paper) or (_JOB.search(paper) and _JOB_FEE.search(paper)):
        return set()
    return {i for i, line in enumerate(lines, 1) if _MERCHANT.search(line) and not _PERSONAL.search(line)}


def real_flags(flags: list[dict], lines: list[str]) -> list[dict]:
    """Drop a scam flag that rests only on lines telling people to protect their PIN or money, how
    they will get a PIN, or on a merchant number. Also one that only repeats such advice: a school wrote
    "no fee is needed. Don't give anyone your PIN", and the model gave both lines as the sign of a scam."""
    lines = [nfc(line) for line in lines]
    merchant = _merchant_lines(lines)

    def keep(flag: dict) -> bool:
        cited = [i for i in flag["lines"] if 1 <= i <= len(lines)]
        harmless = [i in merchant or _is_safety_advice(lines[i - 1]) or _is_harmless(lines[i - 1]) or _guards_money(lines[i - 1]) for i in cited]
        return bool(cited) and not all(harmless) and not (any(harmless) and _is_safety_advice(str(flag.get("text") or "")))
    return [f for f in flags if keep(f)]


def scam_rules(lines: list[str]) -> list[dict]:
    """Patterns certain enough to flag even if the model misses them."""
    lines = [nfc(line) for line in lines]
    merchant, wants_money = _merchant_lines(lines), any(map(_MONEY_OUT.search, lines))
    promised = any(map(_PROMISED.search, lines))
    job = any(map(_JOB.search, lines))
    flags = []
    for i, line in enumerate(lines, 1):
        def flag(text: str, *more: int) -> None:
            flags.append({"text": text, "lines": [i, *more]})

        mobile = _MOBILE.search(plain := line.translate(BN_DIGITS))
        if _TO_AI.search(line):
            flag("কাগজে এমন কথা লেখা আছে, যা এই অ্যাপকে ভুল বোঝানোর জন্য। সৎ কাগজে এটা থাকে না।")
        elif (_ASKS_SECRET.search(line) or _READ_CODE.search(line) and _PHONE_CODE.search(line) and not _SAFETY_ADVICE.search(line)) and not _is_safety_advice(line):
            flag("এখানে পিন, ওটিপি বা গোপন কোড চাওয়া হয়েছে। আসল ব্যাংক বা অফিস কখনো এটা চায় না।")
        elif _REMOTE.search(line) and not _REMOTE_OK.search(line):
            flag("ফোনে অ্যাপ বসাতে বা স্ক্রিন শেয়ার করতে বলা হয়েছে। এতে প্রতারক আপনার ফোন আর টাকা নিজের দখলে নিতে পারে।")
        elif _ON_CALL.search(line):
            flag("কল না কেটে লাইনে থাকতে বলা হয়েছে। আসল অফিস এভাবে আটকে রাখে না।")
        elif not _SECRET.search(line) and not _OWN_DATA.search(line) and (_SECRECY.search(line) or wants_money and _KEEP_QUIET.search(line)):
            flag("কথাটা অন্যদের কাছে গোপন রাখতে বলা হয়েছে। প্রতারকরা এমন বলে, যাতে কেউ আপনাকে সাবধান করতে না পারে।")
        elif i not in merchant and mobile and (_WALLET.search(line) or _SEND_TO_MOBILE.search(plain) and not _MESSAGE.search(line)):
            flag("একটা মোবাইল নম্বরে টাকা পাঠাতে বলা হয়েছে। টাকা পাঠানোর আগে অফিসে গিয়ে যাচাই করুন।")
        else:
            # A name or an account number is often on the next line.
            both = f"{line} {lines[i]}" if i < len(lines) else line
            def person(text: str) -> bool:
                return bool(_TO_A_PERSON.search(text) or _BARE_NAME.search(text))

            here = line if person(line) else both
            if line.count(" | ") < 2 and person(here) and _MONEY_OUT.search(line) and not _NORMAL_ACCOUNT.search(here):
                flag("টাকাটা একজন মানুষের নামের অ্যাকাউন্টে দিতে বলা হয়েছে। আসল অফিসের টাকা অফিসের নামেই জমা হয়।", *([i + 1] if here != line else []))
            elif _MONEY_OUT.search(line) and not _IN_PERSON.search(both) and (promised and _FEE_FIRST.search(line) or job and _JOB_FEE.search(line)):
                flag("জিনিস, চাকরি বা টাকা পাওয়ার আগেই ফি চাওয়া হয়েছে। প্রতারকরা প্রায়ই এভাবে টাকা নেয়।")
    return flags
