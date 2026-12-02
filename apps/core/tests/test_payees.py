import pytest

from njord.reporting.payees import payee


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Direct Debit to Barclays UK Mtges", "Barclays UK Mtges"),
        ("Direct Debit to World Elite M/C", "World Elite M/C"),
        ("Bill Payment to American Exp 1234", "American Exp"),
        ("Card Purchase Google Play Apps On", "Google Play Apps"),
        ("Card Payment to National Lottery On 27 Jul", "National Lottery"),
        ("Cash Machine Withdrawal at Link", "Cash Machine Withdrawal at Link"),
        (
            "Corner Fish & Chips To: Corner Fish & Chips, Townsville Card: 400000***",
            "Corner Fish & Chips",
        ),
        ("Received From Acme Payroll Ltd", "Acme Payroll Ltd"),
        ("Payment from JORDAN EXAMPLE Reference: Rent", "JORDAN EXAMPLE"),
        ("Direct Debit to Some Very Long Company Name Ltd", "Some Very Long Company Name"),
        ("   ", "Unnamed"),
        ("Direct Debit to", "Unnamed"),
    ],
)
def test_the_payee_is_the_name_without_the_banks_wording_and_references(raw, expected):
    assert payee(raw) == expected


def test_the_same_payee_written_in_different_case_is_one_key():
    from njord.reporting.payees import payee_key

    assert payee_key("Direct Debit to TV Licence MBP") == payee_key(
        "direct debit to tv licence mbp"
    )
