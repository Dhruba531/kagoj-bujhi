from app.layout import Block, Page, doubtful, locate, merge


def page(*blocks):
    return Page(0.707, 0, list(blocks))


def test_lines_get_the_place_of_the_matching_row():
    blocks = [Block([0.1, 0.1, 0.5, 0.2], "Bill No: 77\nWard: 14"), Block([0.1, 0.3, 0.9, 0.4], "Pay at the counter.")]
    first, second, missing = locate(["Ward: 14", "Pay at the counter.", "Something else"], 0, blocks)
    assert first["rects"][0][1] == 0.15 and second["rects"][0][1] == 0.3 and missing is None


def test_a_wrapped_paragraph_is_marked_line_by_line():
    text = "You are requested to submit the documents at the branch. " * 3 + "No fee is payable."
    place = locate(["No fee is payable."], 0, [Block([0.1, 0.4, 0.9, 0.48], text)])[0]
    assert all(r[1] > 0.43 for r in place["rects"])  # only the end of the paragraph


def test_a_number_the_readings_disagree_on_is_doubtful():
    blocks = [Block([0, 0, 1, 1], "শেষ তারিখ: ৩১/১২/২০২৮")]
    assert "2026" in doubtful("শেষ তারিখ: ৩১/১২/২০২৬", blocks)
    assert doubtful("শেষ তারিখ: ৩১/১২/২০২৮", blocks) == []


def test_private_numbers_are_masked_in_the_text_and_covered_on_the_page():
    text = "To\nMrs. Rahima Khatun\nSavings Account No: 1184302975561"
    paper = merge([page(Block([0, 0, 1, 1], text))], [page(Block([0.1, 0.1, 0.5, 0.25], text))])
    assert "1184302975561" not in str(paper)
    assert len(paper["hidden"]) == 1 and paper["hidden"][0]["rects"][0][1] == 0.2


def test_one_reading_is_enough():
    block = Block([0.1, 0.1, 0.9, 0.2], "শেষ তারিখ: ৩১/১২/২০২৬")
    assert merge([page(block)], [])["lines"] == merge([], [page(block)])["lines"] == ["শেষ তারিখ: ৩১/১২/২০২৬"]
