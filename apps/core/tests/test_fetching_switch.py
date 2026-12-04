"""Fetching exchange rates and share prices automatically: a switch in Settings, kept with the
household, that starts and stops the refresh without a restart (share prices send tickers to Yahoo,
so the desktop app starts with it off)."""

from api_helpers import audit_actions
from fastapi.testclient import TestClient

from njord.api.app import create_app


def test_it_follows_the_server_setting_until_someone_chooses(client, app):
    assert client.get("/api/settings/fetching").json() == {"automatic": False}
    assert app.state.auto_fetch.running is False


def test_switching_it_on_starts_the_refresh_and_off_stops_it(client, app):
    r = client.put("/api/settings/fetching", json={"automatic": True})
    assert r.status_code == 200 and r.json() == {"automatic": True}
    assert app.state.auto_fetch.running is True
    assert client.put("/api/settings/fetching", json={"automatic": False}).json() == {
        "automatic": False
    }
    assert app.state.auto_fetch.running is False
    assert audit_actions(app).count("settings.fetching") == 2


def test_the_choice_is_kept_and_applied_at_the_next_start(client, app):
    client.put("/api/settings/fetching", json={"automatic": True})
    app.state.auto_fetch.stop()
    again = create_app(settings=app.state.settings, engine=app.state.engine)
    again.state.fx_get = lambda url: '{"rates": {}}'
    again.state.market_get = app.state.market_get
    with TestClient(again):
        assert again.state.auto_fetch.running is True
    assert again.state.auto_fetch.running is False  # stopped when the server stops


def test_it_needs_a_session(anon):
    assert anon.get("/api/settings/fetching").status_code == 401
