from api_helpers import make_account


def test_the_checkin_lists_open_accounts_with_their_last_value(client):
    a = make_account(client, "Lumen", "pension")
    b = make_account(client, "Tidewell", "savings")
    client.post(
        "/api/snapshots", json={"account_id": a["id"], "as_of": "2026-10-31", "amount": "5,000.00"}
    )
    rows = client.get("/api/checkin?as_of=2026-11-30").json()
    by_id = {r["account_id"]: r for r in rows}
    assert by_id[a["id"]]["last_minor"] == 500_000 and by_id[a["id"]]["last_as_of"] == "2026-10-31"
    assert by_id[a["id"]]["recorded_for_date"] is False
    assert by_id[b["id"]]["last_minor"] is None


def test_one_submission_records_every_filled_balance_and_skips_blanks(client):
    a = make_account(client, "Lumen", "pension")
    b = make_account(client, "Tidewell", "savings")
    r = client.post(
        "/api/checkin",
        json={
            "as_of": "2026-11-30",
            "entries": [
                {"account_id": a["id"], "amount": "5,100.00"},
                {"account_id": b["id"], "amount": ""},
            ],
        },
    )
    assert r.status_code == 200 and r.json() == {"saved": 1, "unchanged": 0}
    snaps = client.get(f"/api/snapshots?account_id={a['id']}").json()
    assert snaps[0]["amount_minor"] == 510_000 and snaps[0]["source"] == "manual"
    assert client.get(f"/api/snapshots?account_id={b['id']}").json() == []
    again = client.post(
        "/api/checkin",
        json={"as_of": "2026-11-30", "entries": [{"account_id": a["id"], "amount": "5,100.00"}]},
    )
    assert again.json() == {"saved": 0, "unchanged": 1}


def test_nothing_is_saved_if_any_entry_is_invalid_or_conflicts(client):
    a = make_account(client, "Lumen", "pension")
    b = make_account(client, "Tidewell", "savings")
    client.post(
        "/api/snapshots", json={"account_id": b["id"], "as_of": "2026-11-30", "amount": "10.00"}
    )
    bad = client.post(
        "/api/checkin",
        json={
            "as_of": "2026-11-30",
            "entries": [
                {"account_id": a["id"], "amount": "5,100.00"},
                {"account_id": b["id"], "amount": "99.00"},
            ],
        },
    )
    assert bad.status_code == 409
    assert client.get(f"/api/snapshots?account_id={a['id']}").json() == []
    worse = client.post(
        "/api/checkin",
        json={"as_of": "2026-11-30", "entries": [{"account_id": a["id"], "amount": "abc"}]},
    )
    assert worse.status_code == 422
    assert client.get(f"/api/snapshots?account_id={a['id']}").json() == []


def test_a_real_balance_that_replaces_an_estimate_counts_as_saved_not_unchanged(client, app):
    from datetime import date

    from njord.db import session_scope
    from njord.ledger.snapshots import add_snapshot

    a = make_account(client, "Lumen", "pension")
    with session_scope(app.state.engine) as s:
        add_snapshot(s, a["id"], date(2026, 11, 30), 400_000, "estimate")
    r = client.post(
        "/api/checkin",
        json={"as_of": "2026-11-30", "entries": [{"account_id": a["id"], "amount": "5,100.00"}]},
    )
    assert r.json() == {"saved": 1, "unchanged": 0}
