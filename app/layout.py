"""Where each line is on the page.

Sarvam Vision's "mixed" mode reads numbers and handwriting best, but it doesn't
say where anything is. Its "printed" mode gives the box of every block of text.
Here the two are matched word by word. That gives every line a place on the photo,
and shows which numbers the two readings disagree on.
"""

import math
import re
import unicodedata
from dataclasses import dataclass, field
from difflib import SequenceMatcher

from .paper import BN_DIGITS, block_to_lines, clean, mask_rows, numbers, private_in


@dataclass
class Block:
    box: list[float]  # left, top, right, bottom, each from 0 to 1
    text: str
    table: bool = field(init=False)
    rows: list[str] = field(init=False)

    def __post_init__(self):
        self.table = bool(re.search(r"<table|^\s*\|.*\|\s*$", self.text, re.I | re.M))
        rows = block_to_lines(self.text) if self.table else map(clean, self.text.split("\n"))
        self.rows = [r for r in rows if r]


@dataclass
class Page:
    shape: float  # width divided by height, once it is the right way up
    turn: int  # how far Sarvam turned the photo clockwise to get it upright
    blocks: list[Block]

    @property
    def text(self) -> str:
        return "\n".join(b.text for b in self.blocks)


def _words(text: str):
    """Each word without punctuation, and where it starts and ends."""
    for m in re.finditer(r"\S+", text):
        plain = unicodedata.normalize("NFC", m[0]).translate(BN_DIGITS).lower()
        if key := re.sub(r"[^0-9a-z\u0980-\u09FF]", "", plain):
            yield key, m.start(), m.end()


def _width(text: str) -> float:
    """Roughly how wide text is on paper. Bangla vowel signs take little or no room."""
    small = {"Mn": 0.0, "Mc": 0.5, "Zs": 0.6, "Lu": 1.3}
    return sum(small.get(unicodedata.category(c), 1.0) for c in text)


def _per_line(block: Block, shape: float) -> float:
    """How much text fits on one line of the block. A paragraph sometimes comes
    as one long row, so its real number of lines is worked out from its shape."""
    widths = [_width(r) for r in block.rows]
    longest = max(widths)
    if longest <= (60 if len(widths) == 1 else 45):
        return longest
    x0, y0, x1, y1 = block.box
    tall = (y1 - y0) / max(0.01, (x1 - x0) * shape)

    def misfit(fit: float) -> float:
        lines = sum(max(1, math.ceil(w / fit - 0.02)) for w in widths)
        return abs(math.log(lines / max(0.1, tall * 0.33 * fit)))  # a letter is about a third as wide as a line is tall

    if len(widths) > 1 and misfit(longest) < 0.35:  # its rows are the real lines
        return longest
    return min([longest, *(float(n) for n in range(25, int(longest)))], key=misfit)


def _place(page: int, block: Block, shape: float, first: tuple[int, int], last: tuple[int, int]) -> dict:
    """The rectangles on the page that cover a stretch of a block's text, from
    (row, letter) to (row, letter). Each is left, top, right, bottom, from 0 to 1."""
    x0, y0, x1, y1 = block.box
    fit = 1.0 if block.table else _per_line(block, shape)
    widths = [_width(r) for r in block.rows]
    counts = [1 if block.table else max(1, math.ceil(w / fit - 0.02)) for w in widths]
    height = (y1 - y0) / sum(counts)
    centred = abs((x0 + x1) / 2 - 0.5) < 0.05 and x1 - x0 < 0.62
    right = x0 > 0.5 and x1 > 0.85

    rects = []
    for r in range(first[0], last[0] + 1):
        start = _width(block.rows[r][: first[1]]) if r == first[0] else 0.0
        stop = _width(block.rows[r][: last[1]]) if r == last[0] else widths[r]
        for k in range(counts[r]):
            here, end = max(start, k * fit), min(stop, (k + 1) * fit)
            if block.table:
                here, end = 0.0, 1.0
            elif k == counts[r] - 1 and stop >= widths[r]:
                # To the end of the row, and a little more: bold text is wider than it counts.
                end = min(widths[r] + 1.5, (k + 1) * fit)
                if centred and counts[r] == 1 and here == 0:
                    rects.append([round(v, 4) for v in (x0, y0 + sum(counts[:r]) * height, x1, y0 + (sum(counts[:r]) + 1) * height)])
                    continue
            if end <= here:
                continue
            empty = max(0.0, fit - widths[r]) if counts[r] == 1 else 0.0
            shift = 0.0 if block.table else empty / 2 if centred else empty if right else 0.0
            left, stop_at = [(v - k * fit + shift) / fit for v in (here, end)] if not block.table else (0.0, 1.0)
            top = y0 + (sum(counts[:r]) + k) * height
            rects.append([round(v, 4) for v in (
                x0 + (x1 - x0) * max(0.0, left), top, x0 + (x1 - x0) * min(1.0, stop_at), top + height)])
    return {"page": page, "rects": rects}


def locate(lines: list[str], page: int, blocks: list[Block], shape: float = 0.707) -> list[dict | None]:
    """The place of each line of one page, or None if it can't be found."""
    ours = [(key, i, start, end) for i, line in enumerate(lines) for key, start, end in _words(line)]
    theirs = [(key, b, r, start, end) for b, block in enumerate(blocks)
              for r, row in enumerate(block.rows) for key, start, end in _words(row)]
    match = SequenceMatcher(None, [w[0] for w in ours], [w[0] for w in theirs], autojunk=False)
    hits: list[list[tuple]] = [[] for _ in lines]
    for a, b, n in match.get_matching_blocks():
        for k in range(n):
            hits[ours[a + k][1]].append((*theirs[b + k][1:], *ours[a + k][2:]))

    places: list[dict | None] = []
    for i, line in enumerate(lines):
        found = [h[0] for h in hits[i]]
        count = sum(1 for w in ours if w[1] == i)
        best = max(set(found), key=found.count, default=None)
        if best is None or found.count(best) < 0.4 * count:
            places.append(None)
            continue
        block = blocks[best]
        inside = sorted(h[1:] for h in hits[i] if h[0] == best)
        # If the first or last word was read differently, step out by its length.
        row, start, _, before, _ = inside[0]
        first = (row, max(0, start - before))
        row, _, end, _, upto = inside[-1]
        last = (row, min(len(block.rows[row]), end + len(line) - upto))
        places.append(_place(page, block, shape, first, last))
    return places


def doubtful(line: str, blocks: list[Block]) -> list[str]:
    """Numbers in the line that the other reading doesn't have anywhere on the page."""
    seen = {re.sub(r"\D", "", key) for b in blocks for row in b.rows for key, _, _ in _words(row)}
    out: list[str] = []
    for m in re.finditer(r"\S+", line):
        digits = re.sub(r"\D", "", m[0].translate(BN_DIGITS))
        if "•" in m[0]:  # hidden on purpose
            continue
        if len(digits) >= 2 and digits not in seen:
            out += [digits, *numbers(m[0])]
    return list(dict.fromkeys(out))


def _private_places(page: int, blocks: list[Block], shape: float) -> list[dict]:
    out = []
    for block in blocks:
        for r, row in enumerate(block.rows):
            for start, end in private_in(block.rows, r):
                # Wide on purpose: showing one digit too many defeats the point.
                out.append(_place(page, block, shape, (r, max(0, start - 3)), (r, min(len(row), end + 4))))
    return out


def _touch(a: dict, b: dict) -> bool:
    return any(p[0] < q[2] and q[0] < p[2] and p[1] < (q[1] + q[3]) / 2 < p[3] for p in a["rects"] for q in b["rects"])


def merge(exact: list[Page], placed: list[Page]) -> dict:
    """The two readings of a paper -> its lines, their places, and the doubts.
    Either list may be empty if that reading failed."""
    result: dict = {"lines": [], "places": [], "unsure": {}, "hidden": [], "pages": []}
    for n in range(max(len(exact), len(placed))):
        good = exact[n] if n < len(exact) else None
        where = placed[n] if n < len(placed) else None
        # A reading that lost much of the page is worse than one with a wrong digit.
        if good and where and len(good.text) < 0.6 * len(re.sub(r"<[^>]+>", "", where.text)):
            good = None
        texts = [good.text] if good else [b.text for b in where.blocks]
        full = [line for text in texts for line in block_to_lines(text)]
        blocks = where.blocks if where else []
        shape = (where or good).shape
        places = locate(full, n, blocks, shape)
        hidden = _private_places(n, blocks, shape)
        first = len(result["lines"]) + 1
        for i, (line, masked, place) in enumerate(zip(full, mask_rows(full), places)):
            if good and blocks and (doubts := doubtful(masked, blocks)):
                result["unsure"][first + i] = doubts
            # Private in this reading but not in the other: cover the whole line.
            if masked != line and place and not any(_touch(h, place) for h in hidden):
                hidden.append(place)
            result["lines"].append(masked)
        result["places"] += places
        result["hidden"] += hidden
        page = where or good
        result["pages"].append({"shape": page.shape, "turn": page.turn})
    return result
