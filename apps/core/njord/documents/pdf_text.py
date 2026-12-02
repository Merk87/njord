"""Read the text of a PDF as words with positions, page by page.

Positions are page coordinates in points (floating point), so this package is deliberately
separate from the money code: callers get column helpers that answer in booleans and names.

PDF content is untrusted input: this only extracts characters (nothing is executed or rendered),
caps the page and character counts, and turns any parser failure into an ImportFormatError.
"""

import io
import threading
import time
import zlib
from dataclasses import dataclass

from pdfminer import pdftypes
from pdfminer.high_level import extract_pages
from pdfminer.layout import LTChar, LTContainer

from njord.imports.snapshot_csv import ImportFormatError

MAX_PAGES = 40
MAX_CHARS_PER_PAGE = 60_000
# A small PDF can hold a stream that inflates a thousandfold (a "zip bomb"). Real statement pages
# decompress to a few hundred kilobytes, so inflation is capped per stream, in total, and in time.
MAX_STREAM_BYTES = 4_000_000
MAX_TOTAL_STREAM_BYTES = 16_000_000
MAX_SECONDS = 30
_LINE_TOLERANCE = 2.5  # points; characters whose baselines differ by less are on one line
_GAP = 0.25  # a gap wider than this fraction of the character height splits a word


class _Refused(Exception):
    """A stream or the whole file went past a safety limit."""


_budget = threading.local()  # per request thread: bytes left and the deadline


def _spend(size: int) -> None:
    left = getattr(_budget, "left", MAX_TOTAL_STREAM_BYTES) - size
    _budget.left = left
    if left < 0 or time.monotonic() > getattr(_budget, "deadline", float("inf")):
        _budget.tripped = True
        raise _Refused("the PDF is too large once unpacked")


def _bounded_inflate(data: bytes) -> bytes:
    inflater = zlib.decompressobj()
    out = inflater.decompress(data, MAX_STREAM_BYTES + 1)
    if len(out) > MAX_STREAM_BYTES or inflater.unconsumed_tail:
        _budget.tripped = True
        raise _Refused("a stream in the PDF is too large once unpacked")
    _spend(len(out))
    return out


def _bounded_inflate_damaged(data: bytes) -> bytes:
    """pdfminer's fallback for a stream with a bad checksum, with the same ceiling."""
    inflater = zlib.decompressobj()
    out = bytearray()
    try:
        for i in range(len(data)):
            out += inflater.decompress(data[i : i + 1])
            if len(out) > MAX_STREAM_BYTES:
                _budget.tripped = True
                raise _Refused("a stream in the PDF is too large once unpacked")
    except zlib.error:
        if i < len(data) - 3:
            raise
    _spend(len(out))
    return bytes(out)


def _refuse_filter(_data: bytes, *_args) -> bytes:
    _budget.tripped = True
    raise _Refused("the PDF uses a compression Njord does not read")


class _BoundedZlib:
    """Stands in for the zlib module inside pdfminer.pdftypes, the one place it inflates."""

    error = zlib.error
    decompress = staticmethod(_bounded_inflate)
    decompressobj = staticmethod(zlib.decompressobj)


# Statements use Flate only. LZW and run-length can expand a stream by thousands, so they are
# refused outright rather than bounded.
pdftypes.zlib = _BoundedZlib  # type: ignore[assignment]
pdftypes.decompress_corrupted = _bounded_inflate_damaged
pdftypes.lzwdecode = _refuse_filter
pdftypes.rldecode = _refuse_filter


@dataclass(frozen=True)
class Word:
    x0: float
    x1: float
    text: str


Line = list[Word]

_COLUMN_TOLERANCE = 8.0  # points between a right-aligned value's right edge and its header's
_LEFT_TOLERANCE = 8.0


class Columns:
    """Column positions taken from a table's header line."""

    def __init__(self, left: dict[str, float], right: dict[str, float]) -> None:
        self._left = left
        self._right = right

    @classmethod
    def from_header(cls, line: Line, labels: dict[str, tuple[str, ...]]) -> "Columns | None":
        """Find each label (one or more consecutive words) in the line; None if any is missing."""
        texts = [w.text for w in line]
        left: dict[str, float] = {}
        right: dict[str, float] = {}
        used = 0
        for name, phrase in labels.items():
            for i in range(used, len(texts) - len(phrase) + 1):
                if tuple(texts[i : i + len(phrase)]) == phrase:
                    left[name] = line[i].x0
                    right[name] = line[i + len(phrase) - 1].x1
                    used = i + len(phrase)
                    break
            else:
                return None
        return cls(left, right)

    def starts_at(self, word: Word, name: str) -> bool:
        """True if the word's left edge sits at that column's left edge."""
        return abs(word.x0 - self._left[name]) <= _LEFT_TOLERANCE

    def right_aligned_to(self, word: Word, names: tuple[str, ...]) -> str | None:
        """The column among `names` whose header's right edge matches the word's right edge."""
        for name in names:
            if abs(word.x1 - self._right[name]) <= _COLUMN_TOLERANCE:
                return name
        return None


def _chars(node, out: list[LTChar]) -> None:
    for child in node:
        if isinstance(child, LTChar):
            out.append(child)
        elif isinstance(child, LTContainer):
            _chars(child, out)


def _lines(chars: list[LTChar]) -> list[Line]:
    rows: list[tuple[float, list[LTChar]]] = []
    for ch in sorted(chars, key=lambda c: (-c.y0, c.x0)):
        # Characters arrive sorted from the top down, so only the latest row can still match.
        if rows and abs(rows[-1][0] - ch.y0) <= _LINE_TOLERANCE:
            rows[-1][1].append(ch)
        else:
            rows.append((ch.y0, [ch]))
    lines: list[Line] = []
    for _, row in rows:  # rows were created from the top down
        row.sort(key=lambda c: c.x0)
        words: Line = []
        current: list[LTChar] = []
        for ch in row:
            if ch.get_text().isspace():
                if current:
                    words.append(_word(current))
                    current = []
                continue
            if current and ch.x0 - current[-1].x1 > _GAP * max(ch.height, 1.0):
                words.append(_word(current))
                current = []
            current.append(ch)
        if current:
            words.append(_word(current))
        if words:
            lines.append(words)
    return lines


def _word(chars: list[LTChar]) -> Word:
    return Word(chars[0].x0, chars[-1].x1, "".join(c.get_text() for c in chars))


def read_pages(data: bytes) -> list[list[Line]]:
    """Return, for each page, its lines from top to bottom; each line is its words left to right."""
    if not data.startswith(b"%PDF-"):
        raise ImportFormatError("the file is not a PDF")
    pages: list[list[Line]] = []
    _budget.left = MAX_TOTAL_STREAM_BYTES
    _budget.deadline = time.monotonic() + MAX_SECONDS
    _budget.tripped = False
    try:
        pdf = io.BytesIO(data)
        for number, page in enumerate(
            extract_pages(pdf, laparams=None, maxpages=MAX_PAGES + 1), start=1
        ):
            if number > MAX_PAGES:
                raise ImportFormatError(f"too many pages (maximum {MAX_PAGES})")
            chars: list[LTChar] = []
            _chars(page, chars)
            if len(chars) > MAX_CHARS_PER_PAGE:
                raise ImportFormatError("a page holds too much text")
            pages.append(_lines(chars))
            _spend(0)  # also enforces the time limit between pages
    except ImportFormatError:
        raise
    except _Refused:
        raise ImportFormatError("the PDF is too large or complex to read safely") from None
    except Exception:  # pdfminer raises many types on malformed or locked files
        raise ImportFormatError("the PDF could not be read (damaged or locked)") from None
    if _budget.tripped:  # pdfminer can swallow an error and carry on: do not trust what is left
        raise ImportFormatError("the PDF is too large or complex to read safely")
    if not pages:
        raise ImportFormatError("the PDF has no pages")
    return pages
