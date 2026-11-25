import pytest
from fastapi.testclient import TestClient

from lightlings.core.config import reload_config
from lightlings.web.app import StartupError, create_app
from lightlings.web.app_version import HEADER, parse_version


@pytest.fixture
def minimum(monkeypatch):
    def _set(version: str | None, url: str | None = None):
        for name, value in (("LL_MIN_APP_VERSION", version), ("LL_APP_UPDATE_URL", url)):
            if value is None:
                monkeypatch.delenv(name, raising=False)
            else:
                monkeypatch.setenv(name, value)
        reload_config()

    yield _set
    monkeypatch.delenv("LL_MIN_APP_VERSION", raising=False)
    monkeypatch.delenv("LL_APP_UPDATE_URL", raising=False)
    reload_config()


def test_versions_compare_as_numbers():
    assert parse_version("1.2") == parse_version("1.2.0") == (1, 2, 0)
    assert parse_version("1.10.0") > parse_version("1.9.9")
    for bad in ("", "1.x", "v1.2", "1.2.3.4", "1..2", "²"):
        assert parse_version(bad) is None


def test_old_apps_are_told_to_update(minimum):
    minimum("1.2.0", "https://testflight.apple.com/join/abc")
    with TestClient(create_app()) as client:
        old = client.get("/api/health", headers={HEADER: "1.1.9"})
        assert old.status_code == 426
        assert old.json()["detail"]["code"] == "update_required"
        assert old.json()["detail"]["update_url"] == "https://testflight.apple.com/join/abc"
        # Every route, not just health
        assert client.get("/api/summary", headers={HEADER: "1.0"}).status_code == 426

        for version in ("1.2", "1.2.0", "1.10.0", "2.0.0"):
            assert client.get("/api/health", headers={HEADER: version}).status_code == 200
        # Not the app (curl, monitors, Bungie's redirect), or a version we can't read
        assert client.get("/api/health").status_code == 200
        assert client.get("/api/health", headers={HEADER: "dev"}).status_code == 200


def test_no_minimum_no_check(minimum):
    minimum(None)
    with TestClient(create_app()) as client:
        assert client.get("/api/health", headers={HEADER: "0.0.1"}).status_code == 200


def test_a_bad_minimum_refuses_to_start(minimum):
    minimum("latest")
    with pytest.raises(StartupError, match="LL_MIN_APP_VERSION"):
        create_app()
