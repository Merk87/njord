"""The synthetic example household (fixtures/synthetic/demo-household/) loads into a fresh database.

It is what people try Njord with, so it must keep working with the importers: every file imports,
the balances CSV commits, own transfers are recognised, and the money flow of its newest month has
something in every group. Loaded into a temporary database only.
"""

from datetime import date
from pathlib import Path

import pytest

from njord.imports import snapshot_csv
from njord.loader import load_manifest
from njord.reporting.flow import flow_report

DATASET = Path(__file__).resolve().parent / "fixtures" / "synthetic" / "demo-household"


@pytest.fixture
def loaded(session):
    report = load_manifest(session, DATASET / "manifest.json")
    session.commit()
    return report


def test_every_statement_file_imports(loaded):
    imported = {r.file: r for r in loaded if r.file}
    assert set(imported) == {
        "alex-current.csv",
        "sam-current.csv",
        "joint-bills.csv",
        "alex-card.csv",
    }
    for result in imported.values():
        assert result.status == "imported", (result.file, result.detail)
        assert result.added > 0


def test_loading_twice_adds_nothing(session, loaded):
    again = load_manifest(session, DATASET / "manifest.json")
    assert {r.status for r in again if r.file} == {"nothing new"}


def test_the_balances_csv_commits(session, loaded):
    data = (DATASET / "balances.csv").read_bytes()
    preview = snapshot_csv.preview(session, data)
    assert preview.can_commit
    batch = snapshot_csv.commit(session, data, None)
    assert batch.row_count == 54


def test_the_newest_month_has_a_full_flow_with_own_transfers_left_out(session, loaded):
    report = flow_report(session, date(2026, 11, 30), 1, "GBP")
    groups = {n["id"] for n in report["nodes"] if n["column"] == 1}
    assert groups == {"grp:housing", "grp:everyday", "grp:saved"}
    sources = {n["label"] for n in report["nodes"] if n["column"] == 0}
    assert {"Alex salary", "Sam salary"} <= sources
    assert "Transfers" not in sources  # the money moved into Joint Bills is not income
    food = [n for n in report["nodes"] if n["id"] == "dst:everyday:Food"]
    assert food and food[0]["value_minor"] > 0
