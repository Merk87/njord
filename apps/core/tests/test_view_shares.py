"""The share of an amount each view counts: exact, sign-preserving, and the members add up."""

from hypothesis import given
from hypothesis import strategies as st

from njord.accounts.service import create_account, create_institution, create_member
from njord.reporting.spending import median
from njord.reporting.views import ViewShares


@given(
    amount=st.integers(min_value=-(10**12), max_value=10**12),
    first=st.integers(min_value=1, max_value=9_999),
)
def test_member_parts_add_up_to_the_amount_and_keep_its_sign(amount, first):
    shares = {1: [(1, first), (2, 10_000 - first)]}
    views = []
    for member in (1, 2):
        v = ViewShares.__new__(ViewShares)
        v.view, v.member_id, v.owners = f"member:{member}", member, shares
        views.append(v)
    parts = [v.share(1, amount) for v in views]
    assert sum(parts) == amount
    assert all(p == 0 or (p > 0) == (amount > 0) for p in parts)
    # A refund splits exactly like the payment it reverses.
    assert [v.share(1, -amount) for v in views] == [-p for p in parts]


def test_views_include_and_split_accounts_by_their_owners(session):
    alex, sam = create_member(session, "Alex"), create_member(session, "Sam")
    bank = create_institution(session, "Bank")
    own = create_account(
        session, institution_id=bank.id, name="Own", type="current", currency="GBP",
        owners={alex.id: 10000},
    )  # fmt: skip
    joint = create_account(
        session, institution_id=bank.id, name="Joint", type="current", currency="GBP",
        owners={alex.id: 6000, sam.id: 4000},
    )  # fmt: skip
    household, shared = ViewShares(session), ViewShares(session, "joint")
    a, s = ViewShares(session, f"member:{alex.id}"), ViewShares(session, f"member:{sam.id}")
    assert household.share(own.id, -101) == -101 and household.share(joint.id, -101) == -101
    assert shared.share(own.id, -101) is None and shared.share(joint.id, -101) == -101
    assert (a.share(joint.id, -101), s.share(joint.id, -101)) == (-61, -40)
    assert a.share(own.id, 500) == 500 and s.share(own.id, 500) is None


def test_the_median_takes_the_half_even_mean_of_the_middle_two():
    assert median([5]) == 5
    assert median([3, 1, 2]) == 2
    assert median([1, 2]) == 2  # 1.5 -> 2 (even)
    assert median([1, 4]) == 2  # 2.5 -> 2 (even)
    assert median([0, 0, 7, 9]) == 4  # 3.5 -> 4
    assert median([-3, -2]) == -2  # -2.5 -> -2
