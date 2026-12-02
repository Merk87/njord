import pytest


@pytest.mark.parametrize(
    "path",
    [
        "/api/reports/spending?end=9999-12-31",
        "/api/reports/flow?end=9999-12-31",
        "/api/planner?as_of=9999-12-31",
        "/api/markets?as_of=9999-12-31",
        "/api/reports/overview?view=household&start=2026-01-01&end=9999-12-31",
    ],
)
def test_an_absurd_date_is_a_client_error_not_a_crash(client, path):
    r = client.get(path)
    assert r.status_code < 500, (path, r.status_code)  # refused or answered, never a crash
