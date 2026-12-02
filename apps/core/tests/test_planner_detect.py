from datetime import date

from njord.planner.detect import Item, Tx, detect, normalize

D = date
TODAY = D(2026, 11, 30)


def monthly(account, desc, amount, day, months=(6, 7, 8, 9, 10, 11), jitter=None):
    out = []
    for i, m in enumerate(months):
        d = day + (jitter[i] if jitter else 0)
        out.append(Tx(account, D(2026, m, d), amount, desc))
    return out


def test_the_key_ignores_references_and_numbers():
    assert normalize("Direct Debit to Tandem Bank Ltd Ref: 12345") == "DIRECT DEBIT TO TANDEM"
    assert normalize("BARCLAYS PRTNR FIN    000 1111 DD") == "BARCLAYS PRTNR FIN DD"
    assert normalize("12 34") == ""


def test_a_payment_in_four_months_on_a_steady_day_is_recurring():
    items = detect(monthly(1, "Direct Debit to Water Co", -7_200, 7), TODAY, set())
    assert len(items) == 1
    item = items[0]
    assert (item.account_id, item.direction, item.amount, item.day) == (1, "out", 7_200, 7)
    assert item.months == 6 and item.variable is False
    assert item.label == "Direct Debit to Water Co"


def test_income_is_detected_the_same_way():
    items = detect(monthly(2, "Received From EMPLOYER LTD", 800_000, 24), TODAY, set())
    assert [(i.direction, i.amount, i.day) for i in items] == [("in", 800_000, 24)]


def test_the_amount_is_the_median_of_the_last_three_and_a_wide_spread_is_flagged():
    txs = [
        Tx(1, D(2026, 6, 3), -10_000, "Direct Debit to Energy"),
        Tx(1, D(2026, 7, 3), -12_000, "Direct Debit to Energy"),
        Tx(1, D(2026, 8, 3), -9_000, "Direct Debit to Energy"),
        Tx(1, D(2026, 9, 3), -20_000, "Direct Debit to Energy"),
        Tx(1, D(2026, 10, 3), -22_000, "Direct Debit to Energy"),
        Tx(1, D(2026, 11, 3), -24_000, "Direct Debit to Energy"),
    ]
    (item,) = detect(txs, TODAY, set())
    assert item.amount == 22_000 and item.variable is True


def test_two_months_is_not_enough_and_a_stopped_payment_is_dropped():
    assert detect(monthly(1, "Gym Club", -3_000, 5, months=(10, 11)), TODAY, set()) == []
    stopped = monthly(1, "Old Subscription", -999, 5, months=(2, 3, 4, 5))
    assert detect(stopped, TODAY, set()) == []


def test_payments_between_the_households_own_accounts_are_not_expenses():
    txs = monthly(1, "Transfer to Sort Code 20-00-00", -150_000, 12)
    txs += monthly(1, "Bill Payment to Alex Smith", -30_000, 8)
    txs += monthly(1, "Received From ALEX SMITH", 5_000, 9)
    assert detect(txs, TODAY, {"ALEX"}) == []


def test_the_same_payee_in_two_accounts_is_two_items():
    txs = monthly(1, "Direct Debit to Phone Co", -3_000, 4) + monthly(
        2, "Direct Debit to Phone Co", -2_500, 4
    )
    assert sorted((i.account_id, i.amount) for i in detect(txs, TODAY, set())) == [
        (1, 3_000),
        (2, 2_500),
    ]


def test_gaps_in_the_pattern_make_it_irregular():
    txs = monthly(1, "Odd Payment", -1_000, 5, months=(1, 4, 8, 11))
    assert detect(txs, TODAY, set()) == []


def test_the_day_is_the_usual_one_so_weekend_shifts_do_not_matter():
    txs = monthly(1, "Direct Debit to Council", -20_000, 15, jitter=(0, 1, 0, 2, 0, 0))
    assert detect(txs, TODAY, set())[0].day == 15


def test_item_is_a_plain_value():
    assert isinstance(Item(1, "K", "out", "L", 1, 1, 1, D(2026, 1, 1), False), Item)


def test_the_regular_salary_wins_over_other_one_off_payments_from_the_same_payer():
    salary = [
        Tx(1, D(2026, m, 24), 800_000, "Received From ACME PAYROLL") for m in (6, 7, 8, 9, 10, 11)
    ]
    extras = [
        Tx(1, D(2026, 9, 17), 100_000, "Received From ACME PAYROLL"),
        Tx(1, D(2026, 10, 15), 250_000, "Received From ACME PAYROLL"),
        Tx(1, D(2026, 10, 28), 60_000, "Received From ACME PAYROLL"),
    ]
    (item,) = detect(salary + extras, TODAY, set())
    assert (item.amount, item.day, item.months, item.variable) == (800_000, 24, 6, False)


def test_a_payment_that_really_varies_stays_one_variable_item():
    amounts = [10_000, 15_000, 22_000, 31_000, 12_500, 27_000]
    txs = [
        Tx(1, D(2026, m, 3), -a, "Direct Debit to Energy")
        for m, a in zip((6, 7, 8, 9, 10, 11), amounts, strict=True)
    ]
    (item,) = detect(txs, TODAY, set())
    assert item.variable is True and item.months == 6


def test_several_policies_under_one_description_are_several_items():
    txs = []
    for amount, day in ((1_800, 1), (2_000, 1), (4_500, 7), (4_000, 7)):
        txs += monthly(3, "Direct Debit to Insurer Life", -amount, day)
    items = detect(txs, TODAY, set())
    assert sorted((i.amount, i.day, i.months) for i in items) == [
        (1_800, 1, 6),
        (2_000, 1, 6),
        (4_000, 7, 6),
        (4_500, 7, 6),
    ]
    assert len({i.key for i in items}) == 4  # each can be corrected on its own


def test_a_single_payment_keeps_its_plain_key_so_old_corrections_still_apply():
    (item,) = detect(monthly(1, "Direct Debit to Water Co", -7_200, 7), TODAY, set())
    assert item.key == "DIRECT DEBIT TO WATER"


def test_a_bill_that_changed_price_is_not_dropped_because_the_old_price_went_stale():
    txs = [
        Tx(3, D(2026, 6, 8), -3_000, "Direct Debit to TV Licence"),
        Tx(3, D(2026, 7, 8), -3_000, "Direct Debit to TV Licence"),
        Tx(3, D(2026, 8, 10), -3_000, "Direct Debit to TV Licence"),
        Tx(3, D(2026, 9, 8), -1_500, "Direct Debit to TV Licence"),
        Tx(3, D(2026, 10, 8), -1_450, "Direct Debit to TV Licence"),
    ]
    (item,) = detect(txs, TODAY, set())
    assert (item.amount, item.day) == (1_500, 8)


def test_a_bill_with_one_catch_up_payment_is_still_found():
    txs = [Tx(3, D(2026, m, 27), -3_900, "Direct Debit to Mobile Co") for m in (5, 6, 7, 8)]
    txs.append(Tx(3, D(2026, 9, 28), -13_000, "Direct Debit to Mobile Co"))
    (item,) = detect(txs, TODAY, set())
    assert item.amount == 3_900 and item.months == 5


def test_a_payment_that_slips_past_weekends_keeps_its_real_due_day_not_an_average():
    # due on the 8th; collected on the 10th when the 8th was a weekend: an average (9) never happens
    txs = [
        Tx(1, D(2026, m, d), -14_000, "Direct Debit to Finance Co")
        for m, d in ((8, 10), (9, 8), (10, 8), (11, 10))
    ]
    (item,) = detect(txs, TODAY, set())
    assert item.day == 8


def test_a_salary_paid_early_before_weekends_keeps_the_later_usual_day():
    txs = [
        Tx(1, D(2026, m, d), 500_000, "Received From EMPLOYER LTD")
        for m, d in ((7, 24), (8, 22), (9, 24), (10, 22), (11, 24))
    ]
    (item,) = detect(txs, TODAY, set())
    assert item.day == 24  # the early ones are the weekend shifts
