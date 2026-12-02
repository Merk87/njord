import json
from datetime import date
from pathlib import Path

import pytest
from sqlalchemy import func, select

from njord.accounts.service import create_account, create_institution, create_member
from njord.imports.snapshot_csv import ImportBlocked, ImportFormatError, commit, preview
from njord.ledger.snapshots import add_snapshot, balance_as_of
from njord.models import AuditEvent, BalanceSnapshot, ImportBatch

FIXTURE = Path(__file__).parent / "fixtures" / "synthetic" / "snapshots_ok.csv"


@pytest.fixture
def world(session):
    alex = create_member(session, "Alex")
    bank = create_institution(session, "Bank")
    other = create_institution(session, "Other Bank")

    def acct(inst, name, currency="GBP", type_="current"):
        return create_account(
            session,
            institution_id=inst.id,
            name=name,
            type=type_,
            currency=currency,
            member_ids=[alex.id],
        )

    accounts = {
        "current": acct(bank, "Alex Current"),
        "joint": acct(bank, "Joint Savings, Premier", type_="savings"),
        "usd": acct(bank, "Sam USD", "USD", "investment"),
        "dup_a": acct(bank, "Savings", type_="savings"),
        "dup_b": acct(other, "Savings", type_="savings"),
    }
    session.commit()
    return accounts


def csv(*lines: str, bom=False) -> bytes:
    text = "\n".join(lines) + "\n"
    return (("﻿" if bom else "") + text).encode("utf-8")


def snapshot_count(session) -> int:
    return session.scalar(select(func.count()).select_from(BalanceSnapshot))


def statuses(prev):
    return [r.status for r in prev.rows]


def test_fixture_file_previews_clean_and_commits(session, world):
    data = FIXTURE.read_bytes()
    prev = preview(session, data)
    assert prev.can_commit and statuses(prev) == ["new", "new", "new"]
    assert [r.amount_minor for r in prev.rows] == [123_450, 1_000_000, 50_000]
    assert prev.rows[1].as_of == date(2026, 1, 31)
    batch = commit(session, data, actor_user_id=None)
    assert batch.row_count == 3 and snapshot_count(session) == 3


def test_bom_uk_dates_symbols_and_parentheses(session, world):
    data = csv(
        "Account,As_Of,Amount",
        "Alex Current,28/02/2026,(500.00)",
        'Alex Current,2026-03-31,"£2,000.00"',
        bom=True,
    )
    prev = preview(session, data)
    assert statuses(prev) == ["new", "new"]
    assert (prev.rows[0].as_of, prev.rows[0].amount_minor) == (date(2026, 2, 28), -50_000)
    assert prev.rows[1].amount_minor == 200_000


def test_blank_lines_are_ignored_and_line_numbers_are_reported(session, world):
    data = csv("account,as_of,amount", "", "Alex Current,2026-01-31,10.00", "", "Nope,2026-01-31,1")
    prev = preview(session, data)
    assert [(r.line, r.status) for r in prev.rows] == [(3, "new"), (5, "error")]


@pytest.mark.parametrize(
    "row,fragment",
    [
        ("Nope,2026-01-31,1.00", "unknown account"),
        ("Savings,2026-01-31,1.00", "ambiguous"),
        ("Alex Current,2026-13-45,1.00", "date"),
        ("Alex Current,31-01-2026,1.00", "date"),
        ("Alex Current,2026-01-31,abc", "amount"),
        ("Alex Current,2026-01-31,1.234", "amount"),
        ("Alex Current,2026-01-31,1.00,USD", "currency"),
        (",2026-01-31,1.00", "account"),
    ],
)
def test_bad_rows_are_errors_with_a_reason(session, world, row, fragment):
    prev = preview(session, csv("account,as_of,amount,currency", row))
    assert statuses(prev) == ["error"] and fragment in prev.rows[0].message.lower()
    assert prev.can_commit is False


def test_institution_slash_account_disambiguates(session, world):
    prev = preview(session, csv("account,as_of,amount", "Other Bank / Savings,2026-01-31,5.00"))
    assert statuses(prev) == ["new"]


def test_two_rows_same_key_different_amounts_conflict_both(session, world):
    data = csv(
        "account,as_of,amount",
        "Alex Current,2026-01-31,1.00",
        "Alex Current,2026-01-31,2.00",
    )
    prev = preview(session, data)
    assert statuses(prev) == ["conflict", "conflict"] and prev.can_commit is False


def test_identical_duplicate_rows_are_unchanged_not_conflicts(session, world):
    data = csv(
        "account,as_of,amount",
        "Alex Current,2026-01-31,1.00",
        "Alex Current,2026-01-31,1.00",
    )
    assert statuses(preview(session, data)) == ["new", "unchanged"]


def test_existing_snapshot_with_different_amount_conflicts(session, world):
    add_snapshot(session, world["current"].id, date(2026, 1, 31), 100, "csv")
    prev = preview(session, csv("account,as_of,amount", "Alex Current,2026-01-31,9.99"))
    assert statuses(prev) == ["conflict"]
    # a value from another source (a manual entry) is checked too: it must not be silently overridden
    add_snapshot(session, world["usd"].id, date(2026, 1, 31), 100, "manual")
    prev = preview(session, csv("account,as_of,amount", "Sam USD,2026-01-31,9.99"))
    assert statuses(prev) == ["conflict"] and "manual" in prev.rows[0].message
    assert statuses(preview(session, csv("account,as_of,amount", "Sam USD,2026-01-31,1.00"))) == [
        "unchanged"
    ]


def test_commit_is_blocked_and_writes_nothing_on_any_bad_row(session, world):
    data = csv("account,as_of,amount", "Alex Current,2026-01-31,1.00", "Nope,2026-01-31,1.00")
    with pytest.raises(ImportBlocked):
        commit(session, data, actor_user_id=None)
    assert snapshot_count(session) == 0
    assert session.scalar(select(func.count()).select_from(ImportBatch)) == 0


def test_committing_the_same_file_twice_changes_nothing(session, world):
    data = FIXTURE.read_bytes()
    first = commit(session, data, actor_user_id=None)
    session.commit()
    second = commit(session, data, actor_user_id=None)
    session.commit()
    assert first.id == second.id
    assert session.scalar(select(func.count()).select_from(ImportBatch)) == 1
    assert snapshot_count(session) == 3


def test_overlapping_files_add_only_new_rows(session, world):
    one = csv(
        "account,as_of,amount", "Alex Current,2026-01-31,1.00", "Alex Current,2026-02-28,2.00"
    )
    two = csv(
        "account,as_of,amount", "Alex Current,2026-02-28,2.00", "Alex Current,2026-03-31,3.00"
    )
    commit(session, one, actor_user_id=None)
    batch = commit(session, two, actor_user_id=None)
    session.commit()
    assert snapshot_count(session) == 3
    assert statuses(preview(session, two)) == ["unchanged", "unchanged"]
    assert batch.row_count == 2
    assert balance_as_of(session, world["current"].id, date(2026, 3, 31)).amount_minor == 300


def test_commit_records_an_audit_event_without_amounts(session, world):
    commit(session, FIXTURE.read_bytes(), actor_user_id=7)
    event = session.scalars(select(AuditEvent)).one()
    assert event.action == "import.commit" and event.actor_user_id == 7
    assert set(json.loads(event.detail_json)) == {"rows", "new", "file"}


@pytest.mark.parametrize(
    "data",
    [b"", b"\xff\xfe\x00bad", csv("account,amount", "x,1"), csv("foo,bar,baz", "1,2,3")],
)
def test_malformed_files_raise_a_format_error(session, world, data):
    with pytest.raises(ImportFormatError):
        preview(session, data)


def test_oversized_files_are_rejected(session, world):
    big = csv("account,as_of,amount", *["Alex Current,2026-01-31,1.00"] * 6000)
    with pytest.raises(ImportFormatError):
        preview(session, big)


def test_unquoted_thousands_separator_is_an_error_not_a_wrong_amount(session, world):
    data = csv("account,as_of,amount", "Alex Current,2026-03-31,£2,000.00")
    prev = preview(session, data)
    assert statuses(prev) == ["error"]
    assert "column" in prev.rows[0].message.lower()
    assert prev.can_commit is False


def test_recommitting_a_file_after_deleting_a_row_restores_it(session, world):
    from njord.ledger.snapshots import delete_snapshot

    data = FIXTURE.read_bytes()
    commit(session, data, actor_user_id=None)
    session.commit()
    gone = session.scalars(select(BalanceSnapshot).order_by(BalanceSnapshot.id)).first()
    delete_snapshot(session, gone.id)
    session.commit()
    assert snapshot_count(session) == 2
    assert statuses(preview(session, data)).count("new") == 1  # the preview says what will happen
    commit(session, data, actor_user_id=None)
    session.commit()
    assert snapshot_count(session) == 3  # and the commit does it
    assert session.scalar(select(func.count()).select_from(ImportBatch)) == 1


def test_negative_amount_on_a_liability_is_flagged(session, world):
    bank = world["current"].institution_id
    card = create_account(
        session,
        institution_id=bank,
        name="Card",
        type="credit_card",
        currency="GBP",
        member_ids=[1],
    )
    prev = preview(session, csv("account,as_of,amount", "Card,2026-01-31,-1234.50"))
    assert statuses(prev) == ["new"]
    assert "in credit" in prev.rows[0].message and card.id == prev.rows[0].account_id
    assert (
        preview(session, csv("account,as_of,amount", "Card,2026-01-31,1234.50")).rows[0].message
        == ""
    )


def test_old_mac_line_endings_are_read(session, world):
    data = b"account,as_of,amount\rAlex Current,2026-01-31,1.00\rAlex Current,2026-02-28,2.00\r"
    assert statuses(preview(session, data)) == ["new", "new"]


def test_a_pathological_csv_is_a_format_error_not_a_crash(session, world):
    huge = 'account,as_of,amount\n"' + "x" * 200_000 + '",2026-01-31,1.00\n'
    with pytest.raises(ImportFormatError):
        preview(session, huge.encode())


# --- independent review (2026-12-01) -------------------------------------------------------


@pytest.mark.parametrize("soft", ["estimate", "market"])
def test_a_real_balance_in_a_file_replaces_a_reconstructed_one_instead_of_conflicting(
    session, world, soft
):
    current = world["current"]
    add_snapshot(session, current.id, date(2026, 10, 31), 99_900, soft)
    data = csv("account,as_of,amount", "Alex Current,2026-10-31,1000.00")
    prev = preview(session, data)
    assert statuses(prev) == ["new"] and prev.can_commit
    commit(session, data, None)
    rows = session.scalars(
        select(BalanceSnapshot).where(BalanceSnapshot.account_id == current.id)
    ).all()
    assert [(r.amount_minor, r.source) for r in rows] == [(100_000, "csv")]


def test_a_real_balance_equal_to_an_estimate_is_still_recorded_as_real(session, world):
    current = world["current"]
    add_snapshot(session, current.id, date(2026, 10, 31), 100_000, "estimate")
    data = csv("account,as_of,amount", "Alex Current,2026-10-31,1000.00")
    assert statuses(preview(session, data)) == ["new"]
    commit(session, data, None)
    point = balance_as_of(session, current.id, date(2026, 10, 31))
    assert point is not None and point.estimated is False
