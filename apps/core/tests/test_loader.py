import json
from datetime import date

import pytest
from pdf_helpers import make_pdf, statement_pdf
from sqlalchemy import func, select

from njord.db import make_engine, session_scope
from njord.loader import LoadError, load_manifest
from njord.models import (
    Account,
    AccountOwner,
    BalanceSnapshot,
    BankTransaction,
    HouseholdMember,
    Mortgage,
)

CSV = (
    "Number,Date,Account,Amount,Subcategory,Memo\r\n"
    "\t0,10/11/2026,20-00-00 11111111,-5.00,Direct Debit,SHOP            \tDD\t\r\n"
    "\t0,11/11/2026,20-00-00 11111111,10.00,Funds Transfer,FROM FRIEND\r\n"
    "\t0,11/11/2026,20-00-00 22222222,99.00,Funds Transfer,OTHER ACCOUNT\r\n"
)
MORTGAGE = make_pdf(
    [
        [
            (58, 780 - 14 * i, t)
            for i, t in enumerate(
                [
                    "Today: Mon Nov 30 09:51:41 GMT 2026",
                    "Mortgage Summary",
                    "Mortgage balance \xa3400,000.50",
                    "Monthly payment \xa32,000.25",
                    "Current interest rate 3.95%",
                    "Interest charged Daily",
                    "15/11/2026 Instalment due \xa32,000.25",
                ]
            )
        ]
    ]
)
STATEMENT = statement_pdf(
    [
        ("06 Feb", "Start balance", "", "", "1,000.00"),
        ("07 Feb", "Direct Debit to Gym", "25.00", "", "975.00"),
        ("05 Mar", "End balance", "", "", "975.00"),
    ]
)


@pytest.fixture
def folder(tmp_path):
    d = tmp_path / "files"
    d.mkdir()
    (d / "own.csv").write_text(CSV)
    (d / "stmt1.pdf").write_bytes(STATEMENT)
    (d / "home.pdf").write_bytes(MORTGAGE)
    manifest = {
        "members": ["Ann", "Bo"],
        "accounts": [
            {
                "name": "Ann current",
                "institution": "Bank A",
                "type": "current",
                "owners": {"Ann": 100},
                "files": [{"glob": "own.csv", "file_account": "20-00-00 11111111"}],
            },
            {
                "name": "Bo current",
                "institution": "Bank A",
                "type": "current",
                "owners": {"Bo": 100},
                "files": ["stmt*.pdf"],
            },
            {
                "name": "Home",
                "institution": "Bank B",
                "type": "mortgage",
                "owners": {"Ann": 50, "Bo": 50},
                "files": ["home.pdf"],
            },
        ],
    }
    (d / "manifest.json").write_text(json.dumps(manifest))
    return d


@pytest.fixture
def engine(tmp_path):
    from njord.models import Base

    eng = make_engine(tmp_path / "t.db")
    Base.metadata.create_all(eng)
    return eng


def _counts(engine):
    with session_scope(engine) as s:
        return {
            "accounts": s.scalar(select(func.count()).select_from(Account)),
            "tx": s.scalar(select(func.count()).select_from(BankTransaction)),
            "snaps": s.scalar(select(func.count()).select_from(BalanceSnapshot)),
        }


def test_the_manifest_creates_members_accounts_owners_and_imports_every_file(folder, engine):
    with session_scope(engine) as s:
        report = load_manifest(s, folder / "manifest.json")
    assert [r.status for r in report] == ["imported", "imported", "imported"]
    with session_scope(engine) as s:
        assert {m.name for m in s.scalars(select(HouseholdMember))} == {"Ann", "Bo"}
        home = s.scalar(select(Account).where(Account.name == "Home"))
        shares = sorted(
            o.share_bp
            for o in s.scalars(select(AccountOwner).where(AccountOwner.account_id == home.id))
        )
        assert shares == [5000, 5000]
        assert s.get(Mortgage, home.id) is not None
    counts = _counts(engine)
    # 2 rows of the file's own account (the third row belongs to another account), 1 statement row
    assert counts["tx"] == 3
    assert counts["snaps"] == 3  # statement start and end balances, and the mortgage balance


def test_loading_twice_changes_nothing(folder, engine):
    with session_scope(engine) as s:
        load_manifest(s, folder / "manifest.json")
    before = _counts(engine)
    with session_scope(engine) as s:
        report = load_manifest(s, folder / "manifest.json")
    assert _counts(engine) == before
    assert all(r.status in ("nothing new", "imported") and r.added == 0 for r in report)


def test_dry_run_saves_nothing_but_reports_what_would_be_added(folder, engine):
    with session_scope(engine) as s:
        report = load_manifest(s, folder / "manifest.json", dry_run=True)
    assert [r.added for r in report] == [2, 1, 1]
    assert _counts(engine) == {"accounts": 0, "tx": 0, "snaps": 0}


def test_a_file_that_cannot_be_imported_is_reported_and_the_rest_continue(folder, engine):
    (folder / "stmt1.pdf").write_bytes(b"%PDF-1.4\nnonsense")
    with session_scope(engine) as s:
        report = load_manifest(s, folder / "manifest.json")
    assert [r.status for r in report] == ["imported", "blocked", "imported"]
    assert "PDF" in report[1].detail or "statement" in report[1].detail


def test_an_owner_who_is_not_listed_is_an_error(folder, engine):
    manifest = json.loads((folder / "manifest.json").read_text())
    manifest["accounts"][0]["owners"] = {"Ghost": 100}
    (folder / "manifest.json").write_text(json.dumps(manifest))
    with session_scope(engine) as s, pytest.raises(LoadError, match="Ghost"):
        load_manifest(s, folder / "manifest.json")


def test_a_pattern_that_matches_nothing_is_reported(folder, engine):
    manifest = json.loads((folder / "manifest.json").read_text())
    manifest["accounts"][1]["files"] = ["missing*.pdf"]
    (folder / "manifest.json").write_text(json.dumps(manifest))
    with session_scope(engine) as s:
        report = load_manifest(s, folder / "manifest.json")
    assert any(r.status == "no files" for r in report)


def test_report_never_contains_descriptions_or_amounts(folder, engine):
    with session_scope(engine) as s:
        report = load_manifest(s, folder / "manifest.json")
    text = " ".join(f"{r.file} {r.status} {r.detail}" for r in report)
    assert "SHOP" not in text and "Gym" not in text and "4000" not in text
    assert date  # keep the import used


def test_the_cli_loads_files_and_prints_only_counts(folder, tmp_path, monkeypatch, capsys):
    from njord import cli

    monkeypatch.setenv("NJORD_DB_PATH", str(tmp_path / "cli.db"))
    assert cli.main(["init-db"]) == 0
    assert cli.main(["load-files", "--manifest", str(folder / "manifest.json"), "--dry-run"]) == 0
    out = capsys.readouterr().out
    assert "dry run" in out and "own.csv" in out and "SHOP" not in out
    assert cli.main(["load-files", "--manifest", str(folder / "manifest.json")]) == 0
    assert cli.main(["load-files", "--manifest", str(folder / "missing.json")]) == 1


def test_a_history_recipe_adds_estimates_after_the_files_are_imported(folder, engine):
    manifest = json.loads((folder / "manifest.json").read_text())
    manifest["accounts"][1]["history"] = {
        "method": "linear",
        "opening": {"on": "2026-01-01", "amount": "500.00"},
    }
    (folder / "manifest.json").write_text(json.dumps(manifest))
    with session_scope(engine) as s:
        report = load_manifest(s, folder / "manifest.json")
    row = next(r for r in report if r.file == "(history)")
    assert (row.status, row.added) == ("estimated", 1)  # one month end before the statement
    with session_scope(engine) as s:
        sources = {x.source for x in s.scalars(select(BalanceSnapshot))}
    assert "estimate" in sources


def test_a_recipe_that_cannot_be_applied_is_reported_and_changes_nothing(folder, engine):
    manifest = json.loads((folder / "manifest.json").read_text())
    manifest["accounts"][0]["history"] = {
        "method": "linear",
        "opening": {"on": "bad", "amount": "1"},
    }
    (folder / "manifest.json").write_text(json.dumps(manifest))
    with session_scope(engine) as s:
        report = load_manifest(s, folder / "manifest.json")
    row = next(r for r in report if r.file == "(history)")
    assert row.status == "blocked"
    with session_scope(engine) as s:
        assert "estimate" not in {x.source for x in s.scalars(select(BalanceSnapshot))}


def test_an_account_with_only_a_recipe_is_not_reported_as_missing_files(folder, engine):
    manifest = json.loads((folder / "manifest.json").read_text())
    manifest["accounts"][2]["files"] = []
    (folder / "manifest.json").write_text(json.dumps(manifest))
    with session_scope(engine) as s:
        report = load_manifest(s, folder / "manifest.json")
    assert not any(r.status == "no files" for r in report)


def test_a_dry_run_over_accounts_that_already_exist_saves_nothing(folder, engine):
    manifest = json.loads((folder / "manifest.json").read_text())
    full = json.loads(json.dumps(manifest))
    for account in manifest["accounts"]:
        account["files"] = []  # first load only creates the accounts
    (folder / "manifest.json").write_text(json.dumps(manifest))
    with session_scope(engine) as s:
        load_manifest(s, folder / "manifest.json")
    before = _counts(engine)
    (folder / "manifest.json").write_text(json.dumps(full))
    with session_scope(engine) as s:
        report = load_manifest(s, folder / "manifest.json", dry_run=True)
    assert [r.status for r in report] == ["imported", "imported", "imported"]  # it would add them
    assert _counts(engine) == before  # but it did not
