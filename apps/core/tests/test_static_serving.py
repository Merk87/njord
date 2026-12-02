from fastapi.testclient import TestClient

from njord.api.app import create_app
from njord.config import Settings
from njord.db import make_engine
from njord.models import Base


def make_client(tmp_path, with_static=True):
    site = tmp_path / "site"
    (site / "assets").mkdir(parents=True)
    (site / "index.html").write_text("<!doctype html><title>Njord</title>")
    (site / "assets" / "app.js").write_text("console.log(1)")
    engine = make_engine(tmp_path / "s.db")
    Base.metadata.create_all(engine)
    settings = Settings(
        db_path=tmp_path / "s.db",
        allowed_hosts=["testserver"],
        static_dir=site if with_static else None,
    )
    return TestClient(create_app(settings=settings, engine=engine))


def test_the_dashboard_is_served_and_client_side_routes_fall_back_to_the_index(tmp_path):
    c = make_client(tmp_path)
    assert "<title>Njord</title>" in c.get("/").text
    assert "<title>Njord</title>" in c.get("/mortgages").text
    assert c.get("/assets/app.js").text == "console.log(1)"


def test_api_routes_win_and_unknown_api_paths_are_not_served_the_index(tmp_path):
    c = make_client(tmp_path)
    assert c.get("/api/meta/health").status_code == 200
    missing = c.get("/api/does-not-exist")
    assert missing.status_code == 404 and "<title>" not in missing.text


def test_nothing_is_served_when_no_static_directory_is_configured(tmp_path):
    assert make_client(tmp_path, with_static=False).get("/").status_code == 404


def test_path_traversal_cannot_leave_the_static_directory(tmp_path):
    (tmp_path / "secret.txt").write_text("nope")
    c = make_client(tmp_path)
    assert "nope" not in c.get("/..%2fsecret.txt").text
    assert "nope" not in c.get("/assets/..%2f..%2fsecret.txt").text
