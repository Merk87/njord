"""Mappings, the balance check and the guess for any bank's CSV."""

from datetime import date
from pathlib import Path

import pytest
from pydantic import ValidationError

from njord.imports.any_csv import read_any_csv
from njord.imports.formats import (
    BalanceCheck,
    Guess,
    Mapping,
    ReadRow,
    balance_check,
    column_roles,
    guess_mapping,
    read_rows,
)
from njord.imports.snapshot_csv import ImportFormatError

FIXTURES = Path(__file__).parent / "fixtures" / "synthetic" / "csv"


def load(name: str):
    return read_any_csv((FIXTURES / name).read_bytes())


def csv_of(text: str):
    return read_any_csv(text.encode("utf-8"))


def mapping(**overrides) -> Mapping:
    data = {
        "date": "Date",
        "date_order": "dmy",
        "description": ["Description"],
        "amount": {"signed": "Amount", "flip": False},
        "balance": None,
    }
    data.update(overrides)
    return Mapping.model_validate(data)


HARBOUR = {
    "date": "Date",
    "date_order": "dmy",
    "description": ["Description"],
    "amount": {"money_in": "Paid in", "money_out": "Paid out"},
    "balance": "Balance",
}


# --- reading rows ----------------------------------------------------------------------------


def test_three_amount_shapes():
    # Signed, with and without flip.
    bare = load("bare.csv")
    rows = read_rows(bare, mapping())
    assert [r.amount_minor for r in rows] == [-820, 180000, -380, 5000]
    assert rows[0].posted_on == date(2026, 11, 2)
    assert rows[0].description == "Corner Shop"
    assert rows[0].line == 2
    assert all(r.error is None for r in rows)
    flipped = read_rows(bare, mapping(amount={"signed": "Amount", "flip": True}))
    assert [r.amount_minor for r in flipped] == [820, -180000, 380, -5000]

    # Money in and money out, one side blank.
    harbour = read_rows(load("harbour_split.csv"), Mapping.model_validate(HARBOUR))
    assert [r.amount_minor for r in harbour] == [250000, -4560, 20000, -14200, -380, -125000]
    assert harbour[0].balance_minor == 320000
    assert all(r.error is None for r in harbour)

    # A value and a direction.
    directed = csv_of(
        "Date,Details,Value,Type\n"
        "01/11/2026,Coffee,3.80,Debit\n"
        "02/11/2026,Salary,1800.00,Credit\n"
        "03/11/2026,Rent,950.00,DEBIT\n"
    )
    rows = read_rows(
        directed,
        Mapping.model_validate(
            {
                "date": "Date",
                "description": ["Details"],
                "amount": {"value": "Value", "direction": "Type", "out_words": ["debit"]},
            }
        ),
    )
    assert [r.amount_minor for r in rows] == [-380, 180000, -95000]


def test_description_joins_columns_and_account_and_category_are_read():
    data = csv_of(
        "Date,Account,Payee,Memo,Amount,Category\n"
        "01/11/2026,Joint,Kite,Latte, -3.80 ,Eating out\n"
        "02/11/2026,Bills,Gas,,-64.20,\n"
    )
    rows = read_rows(
        data,
        Mapping.model_validate(
            {
                "date": "Date",
                "description": ["Payee", "Memo"],
                "amount": {"signed": "Amount"},
                "account": "Account",
                "category": "Category",
            }
        ),
    )
    assert rows[0].description == "Kite Latte"
    assert rows[0].account == "Joint"
    assert rows[0].category == "Eating out"
    assert rows[1].description == "Gas"
    assert rows[1].category is None


def test_mapping_columns_are_found_whatever_the_case():
    # A stored format applies to a file whose header differs only in case.
    rows = read_rows(load("harbour_split.csv"), Mapping.model_validate({**HARBOUR, "date": "DATE"}))
    assert rows[0].posted_on == date(2026, 11, 1)


def test_totals_row_and_blank_cells():
    data = csv_of(
        "Date,Description,Paid in,Paid out,Balance\n"
        "01/11/2026,Salary,2500.00,,2500.00\n"
        "03/11/2026,Shop,,45.60,2454.40\n"
        "Total,,2500.00,45.60,\n"
    )
    rows = read_rows(data, Mapping.model_validate(HARBOUR))
    assert [r.error is None for r in rows] == [True, True, False]
    assert rows[2].error
    assert rows[2].amount_minor is None or rows[2].posted_on is None
    # The blank side counts as zero.
    assert rows[0].amount_minor == 250000
    assert rows[1].amount_minor == -4560

    # A last row of `Total,,1234.56,,` in the signed shape reads the same way.
    last = csv_of(
        "Date,Description,Amount,Balance,Extra\n01/11/2026,Shop,-1.00,9.00,\nTotal,,1234.56,,\n"
    )
    rows = read_rows(last, mapping(balance="Balance"))
    assert rows[0].error is None
    assert rows[1].error


def test_a_bad_cell_is_a_row_error_and_never_stops_the_others():
    data = csv_of(
        "Date,Description,Amount\n"
        "01/11/2026,Shop,-1.00\n"
        "32/11/2026,Bad date,-2.00\n"
        "03/11/2026,Bad amount,abc\n"
        "04/11/2026,Short row\n"
        "05/11/2026,Fine,-5.00\n"
    )
    rows = read_rows(data, mapping())
    assert [bool(r.error) for r in rows] == [False, True, True, True, False]
    assert rows[4].amount_minor == -500
    # The message never carries what was in the cell.
    assert all("abc" not in (r.error or "") and "32/11" not in (r.error or "") for r in rows)


def test_decimal_commas_are_read_only_when_the_mapping_says_so():
    northbank = load("northbank_preamble.csv")
    commas = mapping(date="Date", amount={"signed": "Amount (£)"}, balance="Balance (£)")
    commas = commas.model_copy(update={"decimal": ","})
    rows = read_rows(northbank, commas)
    assert [r.amount_minor for r in rows] == [250000, -8950, -20000, 125]
    assert [r.balance_minor for r in rows] == [350000, 341050, 321050, 321175]
    # Read as dots, a decimal comma is a row error, never a thousands separator.
    dots = commas.model_copy(update={"decimal": "."})
    assert all(r.error for r in read_rows(northbank, dots))


def test_a_mapping_for_columns_the_file_lacks_is_refused():
    with pytest.raises(ValueError):
        read_rows(load("bare.csv"), Mapping.model_validate(HARBOUR))


# --- the mapping as data ---------------------------------------------------------------------


def test_mapping_refuses_unknown_columns():
    header = ["Date", "Description", "Amount", "Balance"]
    data = mapping(balance="Balance").model_dump()
    assert Mapping.for_header(data, header).balance == "Balance"
    with pytest.raises(ValueError):
        Mapping.for_header({**data, "balance": "Running"}, header)
    with pytest.raises(ValueError):
        Mapping.for_header({**data, "description": ["Description", "Memo"]}, header)
    with pytest.raises(ValueError):
        Mapping.for_header({**data, "amount": {"signed": "Value"}}, header)
    with pytest.raises(ValueError):
        Mapping.for_header({**data, "account": "Account"}, header)


@pytest.mark.parametrize(
    "bad",
    [
        {"unexpected": 1},
        {"date_order": "ydm"},
        {"decimal": ";"},
        {"currency": "ZZZ"},
        {"currency": "gbp"},
        {"description": []},
        {"description": ["A"] * 6},
        {"description": "Description"},
        {"amount": {}},
        {"amount": {"signed": "Amount", "money_in": "In"}},
        {"amount": {"money_in": "In"}},
        {"amount": {"value": "V", "direction": "D"}},
        {"amount": {"value": "V", "direction": "D", "out_words": []}},
        {"amount": {"value": "V", "direction": "D", "out_words": ["x"] * 11}},
        {"amount": {"value": "V", "direction": "D", "out_words": ["x" * 41]}},
        {"amount": {"signed": "Amount", "flip": "yes"}},
        {"amount": {"signed": "Amount", "flip": 1}},
        {"amount": {"signed": "Amount", "extra": 1}},
        {"balance_owed": "false"},
        {"date": ""},
        {"date": "x" * 201},
    ],
)
def test_mapping_is_strict_data(bad):
    data = mapping().model_dump()
    data.update(bad)
    with pytest.raises(ValidationError):
        Mapping.model_validate(data)


def test_mapping_round_trips_through_json_and_has_defaults():
    short = Mapping.model_validate_json(
        '{"date": "Date", "description": ["Description"], "amount": {"signed": "Amount"}}'
    )
    assert short.date_order == "dmy"
    assert short.decimal == "."
    assert short.currency == "GBP"
    assert short.balance is None and short.account is None and short.category is None
    assert short.balance_owed is False
    again = Mapping.model_validate_json(short.model_dump_json())
    assert again == short


def test_column_roles():
    header = load("harbour_split.csv").header
    assert column_roles(Mapping.model_validate(HARBOUR), header) == [
        "date",
        "description",
        "money_in",
        "money_out",
        "balance",
    ]
    bare = load("bare.csv").header
    assert column_roles(mapping(), bare) == ["date", "description", "signed"]
    # A column the mapping does not use is None; names match whatever the case.
    wide = ["Date", "Reference", "Details", "Value", "Type", "Account", "Category"]
    directed = Mapping.model_validate(
        {
            "date": "date",
            "description": ["details"],
            "amount": {"value": "Value", "direction": "Type", "out_words": ["debit"]},
            "account": "Account",
            "category": "Category",
        }
    )
    assert column_roles(directed, wide) == [
        "date",
        None,
        "description",
        "value",
        "direction",
        "account",
        "category",
    ]


# --- the balance check -----------------------------------------------------------------------


def test_balance_check_both_orders():
    harbour = read_rows(load("harbour_split.csv"), Mapping.model_validate(HARBOUR))
    check = balance_check(harbour, owed=False)
    assert isinstance(check, BalanceCheck)
    assert (check.state, check.checked, check.bad, check.newest_first) == ("ok", 5, 0, False)
    assert check.bad_lines == []

    kite = read_rows(load("kite_signed.csv"), mapping(date="Completed Date", balance="Balance"))
    check = balance_check(kite, owed=False)
    assert (check.state, check.checked, check.bad, check.newest_first) == ("ok", 4, 0, True)


def test_balance_check_for_a_card():
    card = load("kite_card.csv")
    flipped = mapping(
        description=["Merchant"], balance="Balance", amount={"signed": "Amount", "flip": True}
    )
    assert balance_check(read_rows(card, flipped), owed=True).state == "ok"
    assert balance_check(read_rows(card, flipped), owed=False).state == "bad"
    plain = mapping(description=["Merchant"], balance="Balance")
    # The balance only proves that flip and owed differ or agree: unflipped with owed fails,
    # unflipped without owed adds up the same as flipped with owed.
    assert balance_check(read_rows(card, plain), owed=True).state == "bad"
    assert balance_check(read_rows(card, plain), owed=False).state == "ok"


def test_balance_check_names_the_lines_that_do_not_add_up():
    data = csv_of(
        "Date,Description,Amount,Balance\n"
        "01/11/2026,A,-1.00,99.00\n"
        "02/11/2026,B,-2.00,97.00\n"
        "03/11/2026,C,-3.00,90.00\n"  # wrong: the balance should be 94.00
        "04/11/2026,D,-4.00,86.00\n"
    )
    check = balance_check(read_rows(data, mapping(balance="Balance")), owed=False)
    assert (check.state, check.checked, check.bad) == ("bad", 3, 1)
    assert check.bad_lines == [4]
    assert check.newest_first is False


def test_balance_check_skips_error_rows_and_rows_without_a_balance():
    data = csv_of(
        "Date,Description,Amount,Balance\n"
        "01/11/2026,A,-1.00,99.00\n"
        "02/11/2026,B,-2.00,\n"  # no balance: skipped, not bad
        "03/11/2026,C,-3.00,94.00\n"
        "xx,Total,0.00,0.00\n"  # an error row: skipped, not bad
    )
    check = balance_check(read_rows(data, mapping(balance="Balance")), owed=False)
    assert check.bad == 0
    assert check.bad_lines == []
    # Nothing to compare: neither ok nor bad.
    lone = read_rows(
        csv_of("Date,Description,Amount,Balance\n01/11/2026,A,-1.00,99.00\n"),
        mapping(balance="Balance"),
    )
    assert balance_check(lone, owed=False).state == "none"
    assert balance_check([], owed=False).state == "none"
    nobalance = read_rows(load("bare.csv"), mapping())
    assert balance_check(nobalance, owed=False).state == "none"


def test_balance_check_keeps_each_account_apart_and_caps_the_bad_lines():
    data = csv_of(
        "Date,Account,Description,Amount,Balance\n"
        "01/11/2026,Joint,A,-1.00,99.00\n"
        "01/11/2026,Bills,B,-5.00,45.00\n"
        "02/11/2026,Joint,C,-2.00,97.00\n"
        "02/11/2026,Bills,D,-5.00,40.00\n"
    )
    split = mapping(balance="Balance", account="Account")
    assert balance_check(read_rows(data, split), owed=False).state == "ok"

    lines = ["Date,Description,Amount,Balance"]
    for i in range(700):
        lines.append(f"01/11/2026,Row {i},-1.00,{1000 + i * 5}.00")
    check = balance_check(
        read_rows(csv_of("\n".join(lines) + "\n"), mapping(balance="Balance")), owed=False
    )
    assert check.state == "bad"
    assert check.bad == 699
    assert len(check.bad_lines) == 500


# --- the guess -------------------------------------------------------------------------------


def test_guess_harbour():
    guess = guess_mapping(load("harbour_split.csv"))
    assert isinstance(guess, Guess)
    m = guess.mapping
    assert m.date == "Date" and m.date_order == "dmy"
    assert m.description == ["Description"]
    assert m.amount.model_dump() == {"money_in": "Paid in", "money_out": "Paid out"}
    assert m.balance == "Balance"
    assert m.decimal == "." and m.balance_owed is False
    assert guess.check == []
    assert guess.unplaced == []
    Mapping.for_header(m.model_dump(), load("harbour_split.csv").header)


def test_guess_kite_signed_uses_the_balance_to_choose_the_sign():
    kite = load("kite_signed.csv")
    guess = guess_mapping(kite)
    m = guess.mapping
    assert m.date == "Completed Date" and m.date_order == "dmy"  # ISO dates need no order check
    assert m.amount.model_dump() == {"signed": "Amount", "flip": False}
    assert m.balance == "Balance" and m.balance_owed is False
    # One signed column: the balance cannot say what a positive means, only the person can.
    assert guess.check == ["amount"]

    # The same file with every sign reversed: only the balance can say so.
    reversed_text = (
        "Date,Description,Amount,Balance\n"
        "28/11/2026,Kite Coffee,3.80,2734.01\n"
        "21/11/2026,Refund Kite Store,-15.00,2737.81\n"
        "14/11/2026,Gas bill,64.20,2722.81\n"
        "05/11/2026,Waterstones,12.99,2787.01\n"
        "02/11/2026,Salary Sam,-1800.00,2800.00\n"
    )
    guess = guess_mapping(csv_of(reversed_text))
    assert guess.mapping.amount.model_dump() == {"signed": "Amount", "flip": True}
    assert guess.mapping.balance_owed is False
    assert "amount" in guess.check  # the balance proves it, a person confirms it


def test_guess_a_card_sets_balance_owed():
    guess = guess_mapping(load("kite_card.csv"))
    m = guess.mapping
    assert m.description == ["Merchant"]
    assert m.amount.model_dump() == {"signed": "Amount", "flip": True}
    assert m.balance_owed is True
    assert {"amount", "balance"} <= set(guess.check)  # a card is never assumed quietly

    # A card whose file shows spending as negative still has a balance that rises.
    natural = csv_of(
        "Date,Description,Amount,Balance\n"
        "03/11/2026,Cinema,-12.50,12.50\n"
        "09/11/2026,Shop,-8.20,20.70\n"
        "20/11/2026,Payment,20.70,0.00\n"
    )
    m = guess_mapping(natural).mapping
    assert m.amount.model_dump() == {"signed": "Amount", "flip": False}
    assert m.balance_owed is True
    assert "balance" in guess_mapping(natural).check


def test_guess_bare_flags_the_date_order():
    guess = guess_mapping(load("bare.csv"))
    assert "date_order" in guess.check
    assert guess.mapping.date_order == "dmy"
    # No balance: nothing proves the sign.
    assert "amount" in guess.check
    assert guess.mapping.balance is None
    assert guess.unplaced == []


def test_guess_reads_the_other_orders_when_only_they_fit():
    us = csv_of(
        "Date,Description,Amount\n11/25/2026,A,-1.00\n11/26/2026,B,-2.00\n11/27/2026,C,-3.00\n"
    )
    guess = guess_mapping(us)
    assert guess.mapping.date_order == "mdy"
    assert "date_order" not in guess.check


def test_guess_northbank_reads_decimal_commas():
    northbank = load("northbank_preamble.csv")
    guess = guess_mapping(northbank)
    m = guess.mapping
    assert m.decimal == ","
    assert m.date == "Date"
    assert m.amount.model_dump() == {"signed": "Amount (£)", "flip": False}
    assert m.balance == "Balance (£)"
    assert guess.check == ["amount"]
    rows = read_rows(northbank, m)
    assert all(r.error is None for r in rows)
    assert balance_check(rows, owed=m.balance_owed).state == "ok"


def test_guess_never_reads_a_decimal_comma_as_thousands():
    # "1,250" is one thousand two hundred and fifty with dots, so dots win when the whole column fits.
    dots = csv_of(
        'Date,Description,Amount\n01/11/2026,A,"1,250"\n02/11/2026,B,-3.50\n03/11/2026,C,12\n'
    )
    assert guess_mapping(dots).mapping.decimal == "."


def test_totals_row_does_not_stop_the_guess():
    data = csv_of(
        "Date,Description,Paid in,Paid out,Balance\n"
        "01/11/2026,Salary,2500.00,,2500.00\n"
        "03/11/2026,Shop,,45.60,2454.40\n"
        "14/11/2026,Shop,,4.40,2450.00\n"
        "Total,,2500.00,50.00,\n"
    )
    guess = guess_mapping(data)
    assert guess.mapping.date == "Date"
    assert guess.mapping.amount.model_dump() == {"money_in": "Paid in", "money_out": "Paid out"}
    rows = read_rows(data, guess.mapping)
    assert [r.error is None for r in rows] == [True, True, True, False]
    assert balance_check(rows, owed=False).state == "ok"


def test_guess_value_and_direction():
    data = csv_of(
        "Booking date,Narrative,Value,Debit/Credit,Balance\n"
        "13/11/2026,Coffee,3.80,Debit,96.20\n"
        "14/11/2026,Salary,1800.00,Credit,1896.20\n"
        "15/11/2026,Rent,950.00,Debit,946.20\n"
    )
    m = guess_mapping(data).mapping
    assert m.date == "Booking date"
    assert m.description == ["Narrative"]
    assert m.amount.model_dump() == {
        "value": "Value",
        "direction": "Debit/Credit",
        "out_words": ["debit"],
    }
    rows = read_rows(data, m)
    assert [r.amount_minor for r in rows] == [-380, 180000, -95000]
    assert guess_mapping(data).check == []


def test_guess_by_values_when_the_names_say_nothing():
    data = csv_of(
        "When,What,Sum\n"
        "02/11/2026,Corner Shop,-8.20\n"
        "15/11/2026,Salary Alex,1800.00\n"
        "19/11/2026,Kite Coffee,-3.80\n"
    )
    guess = guess_mapping(data)
    m = guess.mapping
    assert m.date == "When"
    assert m.description == ["What"]
    assert m.amount.model_dump() == {"signed": "Sum", "flip": False}
    assert {"date", "description", "amount"} <= set(guess.check)
    assert guess.unplaced == []


def test_guess_leaves_unknown_columns_unplaced_and_finds_account_and_category():
    data = csv_of(
        "Date,Description,Amount,Account,Category,Reference,Balance\n"
        "01/11/2026,Coffee,-3.80,Joint,Eating out,R1,96.20\n"
        "02/11/2026,Salary,1800.00,Joint,Income,R2,1896.20\n"
    )
    guess = guess_mapping(data)
    assert guess.mapping.account == "Account"
    assert guess.mapping.category == "Category"
    assert guess.unplaced == ["Reference"]


EVERYTHING = ["date", "date_order", "description", "amount", "decimal", "currency"]


def test_header_only_guess():
    empty = load("header_only.csv")
    assert empty.rows == []
    guess = guess_mapping(empty)
    assert guess.check == EVERYTHING
    assert guess.mapping.date == "Date"
    assert read_rows(empty, guess.mapping) == []
    assert balance_check([], owed=False).state == "none"

    # With a balance column the balance is to check too.
    with_balance = guess_mapping(csv_of("Date,Description,Paid in,Paid out,Balance\n"))
    assert with_balance.check == [
        "date",
        "date_order",
        "description",
        "amount",
        "balance",
        "decimal",
        "currency",
    ]

    # Nothing in the header means anything: still a valid mapping, everything to check.
    odd = csv_of("A,B,C\n")
    guess = guess_mapping(odd)
    Mapping.for_header(guess.mapping.model_dump(), odd.header)
    assert guess.check == EVERYTHING


def test_a_file_whose_rows_all_fail_still_guesses():
    for text in (
        "Date,Description,Amount\nnot a date,x,y\nnor this,x,y\n",  # every date and amount bad
        "Date,Description,Amount\n01/11/2026,x,y\n02/11/2026,x,z\n",  # every amount bad
        "Date,Description,Amount\nnot a date,x,-1.00\nnor this,x,-2.00\n",  # every date bad
    ):
        data = csv_of(text)
        guess = guess_mapping(data)
        assert guess.mapping.date == "Date"
        assert guess.check == EVERYTHING
        rows = read_rows(data, guess.mapping)
        assert len(rows) == 2 and all(r.error for r in rows)
        assert balance_check(rows, owed=False).state == "none"


def test_a_header_with_no_usable_column_is_refused_without_echoing_it():
    cells = ["a" * 201, "b" * 201, "c" * 201]
    data = csv_of(",".join(cells) + "\n1,2,3\n")
    with pytest.raises(ImportFormatError) as error:
        guess_mapping(data)
    message = str(error.value)
    assert message == "this file has no columns Njord can use"
    assert not any(cell[:10] in message for cell in cells)


def test_a_signed_amount_is_always_put_to_the_person():
    # A card: two purchases are positive, a refund and a payment are negative. The balance adds up
    # either way round, so the guess may well be right, but only the person can say.
    card = csv_of(
        "Date,Description,Amount,Balance\n"
        "03/11/2026,Cinema,12.50,12.50\n"
        "09/11/2026,Shop,8.20,20.70\n"
        "15/11/2026,Refund,-5.00,15.70\n"
        "20/11/2026,Payment,-15.70,0.00\n"
    )
    assert "amount" in guess_mapping(card).check
    # Even a file the balance fully agrees with.
    assert "amount" in guess_mapping(load("kite_signed.csv")).check
    # The other two shapes are settled by their structure and the balance.
    assert guess_mapping(load("harbour_split.csv")).check == []


def test_a_wide_file_is_guessed_without_a_blow_up():
    import time

    width = 200
    header = ",".join(
        ["Date", "Description", "Amount", "Balance"] + [f"Extra {i}" for i in range(width - 4)]
    )
    lines = [header]
    balance = 10_000_000
    for i in range(20_000):
        balance -= 150
        lines.append(
            f"{1 + i % 28:02d}/{1 + i % 12:02d}/2026,Shop,-1.50,{balance // 100}.{balance % 100:02d}"
        )
    data = csv_of("\n".join(lines) + "\n")
    # CPU time: the limit is on the work done, not on how busy the machine running the tests is.
    started = time.process_time()
    guess = guess_mapping(data)
    assert time.process_time() - started < 2
    assert guess.mapping.amount.model_dump() == {"signed": "Amount", "flip": False}
    assert len(guess.unplaced) == width - 4


def test_read_row_is_plain_data():
    row = ReadRow(1, None, "", None, None, "", None, "x")
    assert row.error == "x"
