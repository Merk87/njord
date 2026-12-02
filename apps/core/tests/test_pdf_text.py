import pytest
from pdf_helpers import make_pdf

from njord.documents.pdf_text import MAX_PAGES, read_pages
from njord.imports.snapshot_csv import ImportFormatError


def test_words_keep_their_position_and_lines_are_grouped():
    pdf = make_pdf(
        [[(50, 700, "Date"), (200, 700, "Money out"), (400, 700, "Balance"), (50, 680, "05 Jan")]]
    )
    pages = read_pages(pdf)
    assert len(pages) == 1
    top, second = pages[0]  # lines run top to bottom
    assert [w.text for w in top] == ["Date", "Money", "out", "Balance"]
    assert top[0].x0 == pytest.approx(50, abs=1)
    assert top[1].x0 < top[2].x0 < top[3].x0
    assert [w.text for w in second] == ["05", "Jan"]


def test_each_page_is_separate():
    pdf = make_pdf([[(50, 700, "one")], [(50, 700, "two")]])
    pages = read_pages(pdf)
    assert [[w.text for line in p for w in line] for p in pages] == [["one"], ["two"]]


@pytest.mark.parametrize("data", [b"", b"not a pdf", b"%PDF-1.4\ngarbage"])
def test_garbage_is_a_format_error(data):
    with pytest.raises(ImportFormatError):
        read_pages(data)


def test_too_many_pages_is_refused():
    pdf = make_pdf([[(50, 700, "x")] for _ in range(MAX_PAGES + 1)])
    with pytest.raises(ImportFormatError, match="pages"):
        read_pages(pdf)
