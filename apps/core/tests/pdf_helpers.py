"""Build tiny synthetic PDFs for tests: text placed at exact coordinates, no real data."""

Placed = tuple[float, float, str]  # x, y (from the bottom), text


def make_pdf(pages: list[list[Placed]], size: int = 9) -> bytes:
    objs: list[bytes] = []

    def add(body: bytes) -> int:
        objs.append(body)
        return len(objs)

    add(b"")  # 1: catalog (filled below)
    add(b"")  # 2: pages (filled below)
    font = add(b"<< /Type /Font /Subtype /Type1 /BaseFont /Courier /Encoding /WinAnsiEncoding >>")
    page_ids = []
    for placed in pages:
        ops = []
        for x, y, text in placed:
            safe = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
            ops.append(f"BT /F1 {size} Tf {x} {y} Td ({safe}) Tj ET")
        stream = "\n".join(ops).encode("cp1252")
        content = add(b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream")
        page_ids.append(
            add(
                f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 600 800] /Contents {content} 0 R "
                f"/Resources << /Font << /F1 {font} 0 R >> >> >>".encode()
            )
        )
    kids = " ".join(f"{p} 0 R" for p in page_ids)
    objs[0] = b"<< /Type /Catalog /Pages 2 0 R >>"
    objs[1] = f"<< /Type /Pages /Kids [{kids}] /Count {len(page_ids)} >>".encode()
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for i, body in enumerate(objs, start=1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n".encode() + b"0000000000 65535 f \n"
    for off in offsets:
        out += f"{off:010d} 00000 n \n".encode()
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return bytes(out)


def statement_pdf(
    rows: list[tuple[str, str, str, str, str]],
    period: str = "05 Feb 2026 - 05 Mar 2026",
    account: str = "Sort code 11-22-33 • Account number 12345678",
) -> bytes:
    """A one-table Barclays-style statement. Each row is (day, description, out, in, balance)."""
    char = 5.4

    def right(edge: float, text: str) -> float:
        return edge - len(text) * char

    cells: list[Placed] = [(58, 780, account), (58, 760, "Date"), (100, 760, "Description")]
    cells += [
        (256, 760, "Money out"),
        (318, 760, "Money in"),
        (right(412, "Balance"), 760, "Balance"),
    ]
    y = 740.0
    for day, desc, out, in_, bal in rows:
        for x, text in (
            (58, day),
            (100, desc),
            (right(305, out), out),
            (right(359, in_), in_),
            (right(412, bal), bal),
        ):
            if text:
                cells.append((x, y, text))
        y -= 14
    return make_pdf([[(58, 780, "Statement"), (58, 760, period)], cells])


def _printed(symbol: str, value: str) -> str:
    """How a statement prints an amount: a negative one carries its minus before the symbol."""
    return f"-{symbol}{value[1:]}" if value.startswith("-") else f"{symbol}{value}"


def revolut_pdf(sections: list[dict]) -> bytes:
    """A Revolut-style statement. Each section is {currency, symbol, period, opening, closing,
    rows: [(date, description, out, in, balance, [extra lines])]}; amounts are printed text."""
    char = 5.4
    pages: list[list[Placed]] = []
    for sec in sections:
        cells: list[Placed] = [
            (400, 800, f"{sec['currency']} Statement"),
            (43, 40, "\xa9 2026 Revolut Ltd"),
            (43, 770, "Balance summary"),
            (
                43,
                755,
                "Total "
                + " ".join(
                    _printed(sec["symbol"], value)
                    for value in (sec["opening"], "0.00", "0.00", sec["closing"])
                ),
            ),
            (43, 735, f"Account transactions from {sec['period']}"),
            (43, 715, "Date"),
            (125, 715, "Description"),
            (335, 715, "Money out"),
            (417, 715, "Money in"),
            (556 - 7 * char, 715, "Balance"),
        ]
        y = 700.0
        for date_text, desc, out, in_, bal, *extra in sec["rows"]:
            cells.append((43, y, date_text))
            cells.append((125, y, desc))
            if out:
                cells.append((335, y, f"{sec['symbol']}{out}"))
            if in_:
                cells.append((417, y, f"{sec['symbol']}{in_}"))
            if bal:
                text = _printed(sec["symbol"], bal)
                cells.append((556 - len(text) * char, y, text))
            y -= 12
            for line in extra[0] if extra else []:
                # a foreign-currency amount is printed under the Money out column
                x = 335 if line.endswith(" VND") else 125
                cells.append((x, y, line))
                y -= 12
        pages.append(cells)
    return make_pdf(pages)
