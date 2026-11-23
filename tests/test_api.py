from datetime import timedelta

from fastapi.testclient import TestClient

from lightlings.core.config import AppConfig
from lightlings.core.db import RecordState, session_scope, utcnow
from lightlings.core.integrations.bungie_client import BungieAuthError
from lightlings.core.matcher import run_matcher
from lightlings.core.progression import level_for_xp
from lightlings.core.sync import SyncInProgressError
from lightlings.web import deps
from lightlings.web.app import app
from lightlings.web.routers import sync as sync_router

from .conftest import link_account

GRASP_SOLO = 678858776
SHATTERED_SOLO = 3899996566


def test_level_curve():
    for xp, level, into in [(0, 1, 0), (54, 1, 54), (55, 2, 0), (116, 2, 61), (117, 3, 0),
                            (10927, 50, 0)]:
        info = level_for_xp(xp)
        assert (info.level, info.xp_into_level) == (level, into), xp


def test_content_and_checking_goals_off():
    # The lifespan runs on enter: init DB, load the real catalog, match
    with TestClient(app) as client:
        dungeons = client.get("/api/content", params={"kind": "dungeon"}).json()
        assert len(dungeons) == 11 and dungeons[0]["id"] == "shattered-throne"  # release order
        assert [g["variant"] for g in dungeons[0]["goals"]] == [
            "clear", "flawless", "solo", "solo_flawless"]
        assert dungeons[0]["xp_total"] == 450
        campaigns = client.get("/api/content", params={"kind": "campaign"}).json()
        assert [c["id"] for c in campaigns] == ["the-witch-queen", "lightfall", "the-final-shape"]
        wq = campaigns[0]
        assert len(wq["children"]) == 8 and wq["children"][0]["name"] == "The Arrival"
        assert (wq["total_goals"], wq["xp_total"]) == (16, 8 * 35)  # 8 x (normal + legendary)
        assert client.get("/api/content/not-a-thing").status_code == 404
        assert client.post("/api/goals/nope:clear/check").status_code == 404

        body = client.post("/api/goals/grasp-of-avarice:solo_flawless/check").json()
        assert len(body["changes"]["added"]) == 4 and body["level"]["total_xp"] == 450
        grasp = client.get("/api/content/grasp-of-avarice").json()
        assert grasp["completed_goals"] == 4
        # Only the goal actually ticked is undoable; the rest are implied
        assert {g["variant"]: g["manually_checked"] for g in grasp["goals"]} == {
            "clear": False, "flawless": False, "solo": False, "solo_flawless": True}

        # The feed groups implied rungs under the completion that caused them
        summary = client.get("/api/summary").json()
        [item] = summary["recent"]
        assert (item["goal_id"], item["xp"], len(item["implied"])) == (
            "grasp-of-avarice:solo_flawless", 450, 3)
        assert item["completed_at"].endswith("Z")  # explicit UTC, so phones don't read it as local
        assert summary["level"] == {
            "level": 7, "total_xp": 450, "xp_into_level": 15, "xp_for_next_level": 97}
        assert {"kind": "dungeon", "completed": 4, "total": 44} in summary["progress"]

        undone = client.delete("/api/goals/grasp-of-avarice:solo_flawless/check").json()
        assert len(undone["changes"]["removed"]) == 4 and undone["level"]["total_xp"] == 0

        client.post("/api/goals/wq-the-arrival:legendary/check")
        wq = client.get("/api/content/the-witch-queen").json()
        assert (wq["completed_goals"], wq["xp_earned"]) == (2, 35)  # legendary + implied normal
        feed = client.get("/api/summary").json()["recent"]
        assert (feed[0]["parent_name"], feed[0]["kind"]) == ("The Witch Queen", "mission")


def test_only_new_api_found_completions_wait_to_be_celebrated():
    link_account(tracking_started_at=utcnow() - timedelta(days=1))
    with session_scope() as db:
        db.add(RecordState(record_hash=GRASP_SOLO, character_id=0, state=0, completed=True,
                           completed_before_tracking=True))
    run_matcher()
    with TestClient(app) as client:
        # Before tracking: counts for XP, but not in the feed and not "new"
        summary = client.get("/api/summary").json()
        assert (summary["recent"], summary["unseen"]) == ([], [])
        assert summary["level"]["total_xp"] == 150  # solo + implied clear
        assert summary["account_name"] == "Tester#0001"
        client.post("/api/goals/warlords-ruin:solo_flawless/check")  # manual: born seen
        assert client.get("/api/summary").json()["unseen"] == []

        # As if a background sync just saw Shattered Throne solo complete (implies clear)
        with session_scope() as db:
            db.add(RecordState(record_hash=SHATTERED_SOLO, character_id=0, state=0,
                               completed=True, first_completed_at=utcnow()))
        run_matcher()
        unseen = client.get("/api/summary").json()["unseen"]
        assert [u["goal_id"] for u in unseen] == ["shattered-throne:solo"]
        assert unseen[0]["implied"] == ["shattered-throne:clear"]
        seen = client.post("/api/completions/seen", json={"goal_ids": ["shattered-throne:solo"]})
        assert seen.json()["marked"] == 2  # the solo + its implied clear
        summary = client.get("/api/summary").json()
        assert summary["unseen"] == []
        assert "shattered-throne:solo" in [r["goal_id"] for r in summary["recent"]]


def test_auth_errors_and_limits(monkeypatch):
    def raises(exc):
        def fn():
            raise exc
        return fn

    def preflight(origin):
        return client.options("/api/summary", headers={
            "Origin": origin, "Access-Control-Request-Method": "GET"})

    with TestClient(app) as client:
        database = client.get("/api/health").json()["components"]["database"]
        assert database["ok"] and database["details"]["content"] > 0
        # The Expo web preview runs in a browser on localhost; other sites must not get in
        assert preflight("http://localhost:8081").headers.get(
            "access-control-allow-origin") == "http://localhost:8081"
        assert "access-control-allow-origin" not in preflight("https://example.com").headers

        monkeypatch.setattr(sync_router, "start_sync_now", raises(SyncInProgressError("busy")))
        assert client.post("/api/sync").status_code == 409
        monkeypatch.setattr(sync_router, "start_sync_now", raises(BungieAuthError("expired")))
        reauth = client.post("/api/sync")
        assert reauth.status_code == 503
        assert reauth.json()["detail"]["code"] == "bungie_reauth_required"

        # SQLite reads a negative LIMIT as "no limit", so lists are bounded
        for url in ["/api/sync/runs?limit=-1", "/api/bond/log?limit=0", "/api/sync/runs?limit=101"]:
            assert client.get(url).status_code == 422, url
        assert client.post("/api/completions/seen",
                           json={"goal_ids": ["x"] * 1001}).status_code == 422

        monkeypatch.setattr(deps, "load_config", lambda: AppConfig(api_token="s3cret"))
        assert client.get("/api/summary").status_code == 401
        wrong = {"Authorization": "Bearer wrong"}
        assert client.get("/api/summary", headers=wrong).status_code == 401
        assert client.get("/api/summary",
                          headers={"Authorization": "Bearer s3cret"}).status_code == 200
        assert client.get("/api/health").status_code == 200  # stays open for the healthcheck


def test_the_phone_sets_the_time_zone():
    from zoneinfo import ZoneInfo

    from lightlings.core.bond import player_zone

    with TestClient(app) as client:
        assert player_zone() == ZoneInfo("UTC")  # LL_TIMEZONE's default until the app says
        assert client.put("/api/settings/timezone",
                          json={"timezone": "America/Chicago"}).status_code == 204
        assert player_zone() == ZoneInfo("America/Chicago")
        for bad in ("Mars/Olympus", "../etc", "x" * 65):
            assert client.put("/api/settings/timezone",
                              json={"timezone": bad}).status_code == 422
        assert player_zone() == ZoneInfo("America/Chicago")
