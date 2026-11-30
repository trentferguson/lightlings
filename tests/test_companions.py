from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from pydantic import ValidationError

from lightlings.core import habitats, trinkets
from lightlings.core.companions import (
    RenameError,
    _load_one,
    display_name,
    display_names,
    get_companions,
    load_companions,
    load_shared_lines,
    set_name,
)
from lightlings.core.db import BountyClaim, ManualCheck, session_scope, utcnow
from lightlings.core.expeditions import ExpeditionError, away_until, board, preview, send
from lightlings.core.habitats import load_habitats
from lightlings.core.matcher import run_matcher
from lightlings.core.wishes import day_start

from .conftest import REPO_CONTENT_DIR, link_account, load_shipped_content

RED, BLUE = (255, 0, 0, 255), (0, 0, 255, 255)


def make_companion(parent, name="blob", frames=("idle", "hop"), size=(2, 2), sheet_size=None,
                   extra=""):
    # Frame 0: red left column; frame 1: blue everywhere. Transparent elsewhere.
    folder = parent / name
    folder.mkdir(parents=True)
    w, h = size
    img = Image.new("RGBA", sheet_size or (w * len(frames), h), (0, 0, 0, 0))
    for y in range(h):
        img.putpixel((0, y), RED)
        if len(frames) > 1:
            # min(): a deliberately wrong sheet_size can be narrower than 2 frames
            for x in range(w, min(2 * w, img.width)):
                img.putpixel((x, y), BLUE)
    img.save(folder / "sheet.png")
    (folder / "companion.yaml").write_text(
        f"name: Blob\nunlock_level: 3\nframe_size: [{w}, {h}]\n"
        f"frames: [{', '.join(frames)}]\n{extra}",
        encoding="utf-8",
    )
    return folder


def test_sprite_sheets_load_and_mistakes_are_explained(tmp_path):
    blob = _load_one(make_companion(tmp_path))
    assert blob.palette == ["#FF0000FF", "#0000FFFF"]
    assert blob.frames == [
        {"name": "idle", "rows": ["0.", "0."]},  # "." = transparent
        {"name": "hop", "rows": ["11", "11"]},
    ]
    assert (blob.width, blob.height, blob.unlock_level) == (2, 2, 3)

    # Idle speed: a default, overridable per companion, within sane bounds
    assert blob.idle_ms == 550
    assert _load_one(make_companion(tmp_path, "quick", extra="idle_ms: 150\n")).idle_ms == 150
    with pytest.raises(ValueError, match="idle_ms"):
        _load_one(make_companion(tmp_path, "strobe", extra="idle_ms: 20\n"))
    # ...or one per idle frame: a held pose, then a quick flick
    held = make_companion(tmp_path, "held", frames=("idle", "idle", "hop"),
                          extra="idle_ms: [1200, 90]\n")
    assert _load_one(held).idle_ms == [1200, 90]
    with pytest.raises(ValueError, match="2 idle frames"):
        _load_one(make_companion(tmp_path, "miscount", frames=("idle", "idle"),
                                 extra="idle_ms: [1200, 90, 90]\n"))
    with pytest.raises(ValueError, match="idle_ms"):
        _load_one(make_companion(tmp_path, "strobes", frames=("idle", "idle"),
                                 extra="idle_ms: [1200, 20]\n"))

    with pytest.raises(ValueError, match="need 4x2"):
        _load_one(make_companion(tmp_path, "wide", sheet_size=(3, 2)))
    with pytest.raises(ValueError, match="idle"):
        _load_one(make_companion(tmp_path, "no-idle", frames=("hop",)))
    variants = ('variants:\n  - id: green\n    name: Green\n    bond_level: 5\n'
                '    colors: {"#00FF00": "#123456"}\n')
    with pytest.raises(ValueError, match="not in sheet.png"):
        _load_one(make_companion(tmp_path, "green", extra=variants))

    # One broken folder is skipped, not fatal
    folder = tmp_path / "mixed"
    make_companion(folder, "good")
    make_companion(folder, "broken", sheet_size=(5, 5))
    assert [c.id for c in load_companions(folder)] == ["good"]


def test_speech_lines(tmp_path):
    shared = tmp_path / "shared"
    shared.mkdir()
    (shared / "lines.yaml").write_text(
        'idle: ["Shared idle"]\nrun: ["Fun {activity}!"]\n', encoding="utf-8")
    make_companion(shared, extra='lines:\n  idle: ["Blob idle"]\n  pet: ["Squish"]\n')
    [blob] = load_companions(shared)
    # Its own lines mix in after the shared ones
    assert blob.lines == {
        "idle": ["Shared idle", "Blob idle"], "run": ["Fun {activity}!"], "pet": ["Squish"]}

    for name, lines, problem in [
        ("typo", 'run: ["Back from {activty}"]', r"activty.*\{activity\}"),
        ("idle", 'idle: ["Hi {activity}"]', "none"),  # idle has nothing to fill {activity}
        ("event", 'greeting: ["Hi"]', "unknown line event 'greeting'"),
    ]:
        with pytest.raises(ValueError, match=problem):
            _load_one(make_companion(tmp_path, name, extra=f"lines:\n  {lines}\n"))

    # A trait's own lines (said after a run it boosted) follow the 'perk' placeholders
    def trait(lines: str) -> str:
        return ("traits:\n  - id: fetch\n    name: Fetch\n    description: d\n    hook: run\n"
                "    when: { same_activity_again: true }\n"
                f"    effect: {{ bond_multiplier: 1.2 }}\n    lines: {lines}\n")

    fetch = _load_one(make_companion(tmp_path, "fetcher", extra=trait('["Again, {activity}!"]')))
    assert fetch.traits[0].lines == ["Again, {activity}!"]
    with pytest.raises(ValueError, match="goal"):
        _load_one(make_companion(tmp_path, "goaly", extra=trait('["{goal} again!"]')))

    # A broken shared file is ignored, not fatal
    broken = tmp_path / "broken"
    broken.mkdir()
    (broken / "lines.yaml").write_text('idle: ["Hi {nope}"]\n', encoding="utf-8")
    assert load_shared_lines(broken) == {}
    make_companion(broken)
    assert load_companions(broken)[0].lines == {}


def test_habitat_definitions(tmp_path):
    loaded = load_habitats(REPO_CONTENT_DIR / "habitats" / "habitats.yaml")
    assert loaded[0].unlock_level == 1
    assert {h.id for h in loaded} >= {"night-sky", "tower-sunset", "dreaming-city"}

    default = ("habitats:\n  - id: home\n    name: Home\n    sky: ['#000000', '#191C2B']\n"
               "    glow: '#82DBFF'\n    ground: '#82DBFF'\n")
    path = tmp_path / "habitats.yaml"
    for body, error, problem in [
        (default + "    decor: [volcano]\n", ValidationError, "volcano"),
        (default + "    decor: [snow, lights]\n", ValidationError, "need skyline"),
        (default.replace("'#82DBFF'", "'blue'", 1), ValidationError, "isn't a #RRGGBB"),
        (default + "    unlock_level: 5\n", ValueError, "unlock_level 1"),
        (default + "    window_colors: []\n", ValidationError, "at least one"),
        (default + "    window_colors: ['pink']\n", ValidationError, "isn't a #RRGGBB"),
        (default + "    traveler_scale: 3\n", ValidationError, "between 0.5 and 2"),
    ]:
        path.write_text(body, encoding="utf-8")
        with pytest.raises(error, match=problem):
            load_habitats(path)


def companion(companion_id):
    return next(c for c in get_companions() if c.id == companion_id)


def test_names():
    load_companions(REPO_CONTENT_DIR / "companions")
    engram = companion("engram")
    assert display_name(engram) == "Engram"
    # Extra spaces (and line breaks) collapse to single spaces
    assert set_name(engram, "  Sir   Sparks\n ") == "Sir Sparks"
    assert display_name(engram) == display_names()["engram"] == "Sir Sparks"
    assert display_names()["crow"] == "Crow"
    for cleared in [None, "", "   ", "Engram"]:
        set_name(engram, "Sparky")
        assert set_name(engram, cleared) == "Engram" == display_name(engram)
    for bad, problem in [("A" * 17, "up to 16"), ("Spar\x07ky", "special characters"),
                         ("Sp​ark", "special")]:
        with pytest.raises(RenameError, match=problem):
            set_name(engram, bad)


def test_reports_and_errors_use_the_name_it_had_then():
    now = datetime(2026, 11, 12, 20, 0)
    load_shipped_content()
    link_account(tracking_started_at=now - timedelta(days=33))
    with session_scope() as db:
        db.add(ManualCheck(goal_id="ls-perdition:expert", checked_at=now - timedelta(days=3)))
    run_matcher()
    set_name(companion("engram"), "Sparky")
    set_name(companion("chicken"), "Nugget")

    with session_scope() as db:
        slot = next(o.slot for o in board(db, day_start(now)) if o.type.kind == "lost_sector")
        with pytest.raises(ExpeditionError, match="Nugget is with you"):
            preview(db, slot, ["chicken"], now)
        expedition = send(db, slot, ["engram"], now)
    assert expedition.report[0].startswith("Sparky")
    assert "Engram" not in " ".join(expedition.report)
    # Renaming later doesn't rewrite the report, but everything live uses the new name
    set_name(companion("engram"), None)
    assert expedition.report[0].startswith("Sparky")
    with session_scope() as db:
        [away] = away_until(db, now + timedelta(minutes=1))
    assert display_names()[away] == "Engram"


def test_the_lean_list_leaves_assets_to_their_own_endpoint():
    from lightlings.web.app import app

    with TestClient(app) as client:
        full = {c["id"]: c for c in client.get("/api/companions").json()["companions"]}
        lean_body = client.get("/api/companions?assets=false").json()
        assets = client.get("/api/companions/assets").json()
    # The lean list plus the assets is exactly the full list (what older app builds get)
    assert lean_body["assets_version"] == assets["version"]
    for c in lean_body["companions"]:
        assert "frames" not in c and "lines" not in c
        assert {**c, **assets["companions"][c["id"]]} == full[c["id"]]


def test_a_preferences_snapshot_reads_once_and_sees_its_own_writes():
    from lightlings.core.db.preferences import (
        get_preference,
        preferences_snapshot,
        set_preference,
    )

    set_preference("looks", {"chicken": "golden"})
    with preferences_snapshot():
        looks = get_preference("looks")
        looks["chicken"] = "void"  # an edit to what's read isn't a write
        assert get_preference("looks") == {"chicken": "golden"}
        set_preference("looks", looks)
        assert get_preference("looks") == {"chicken": "void"}
        assert get_preference("missing") is None
    assert get_preference("looks") == {"chicken": "void"}


def test_companion_api(monkeypatch):
    from lightlings.web.app import app

    with TestClient(app) as client:
        def listed():
            return {c["id"]: c for c in client.get("/api/companions").json()["companions"]}

        body = client.get("/api/companions").json()
        assert body["active"] == {"companion_id": "chicken", "variant_id": "original"}
        assert body["max_name_length"] == 16
        chicken = listed()["chicken"]
        assert chicken["unlocked"] and (chicken["width"], chicken["height"]) == (64, 64)
        # Frames come through in sheet order (compared with the loader, not a fixed list,
        # so redrawing the art doesn't break this)
        assert chicken["frames"] == companion("chicken").frames
        assert "idle" in [f["name"] for f in chicken["frames"]]
        assert chicken["idle_ms"] == companion("chicken").idle_ms
        assert all(len(f["rows"]) == 64 for f in chicken["frames"])
        assert (chicken["display"], chicken["display_slots"]) == ({"right": None, "left": None}, 1)
        assert chicken["bond"]["prestige"] == 0
        # The shipped lines must all pass validation, or the companion is skipped at startup
        assert set(listed()) >= {"chicken", "crow", "engram"}
        for c in listed().values():
            for event in ("completion", "run", "idle", "pet", "asleep"):
                assert c["lines"].get(event), f"{c['id']} has no '{event}' lines"

        # Skins unlock by Bond: Void needs the chicken at Bond 3 (650 Bond XP)
        void = {"companion_id": "chicken", "variant_id": "void"}
        assert client.put("/api/companions/active", json=void).status_code == 409
        with session_scope() as db:
            db.add(BountyClaim(bounty_id="x", week_start=utcnow(), companion_id="chicken",
                               bond_xp=650))
        assert client.put("/api/companions/active", json=void).status_code == 200
        # Each companion remembers its look: swap away and back without naming a color
        monkeypatch.setattr(companion("engram"), "unlock_level", 1)
        assert client.put("/api/companions/active", json={"companion_id": "engram"}).json() == {
            "active": {"companion_id": "engram", "variant_id": "original"}}
        assert listed()["chicken"]["look"] == "void"
        back = client.put("/api/companions/active", json={"companion_id": "chicken"}).json()
        assert back["active"] == void
        assert client.put("/api/companions/active",
                          json={"companion_id": "dragon"}).status_code == 404

        # Habitats: the default first; locked ones refused; each companion keeps its own
        assert body["habitats"][0]["id"] == "night-sky" and body["habitats"][0]["unlocked"]
        assert listed()["chicken"]["habitat"] == "night-sky"
        tower = {"habitat_id": "tower-sunset"}  # unlocks at level 5; the account is level 1
        assert client.put("/api/companions/chicken/habitat", json=tower).status_code == 409
        monkeypatch.setattr(
            next(h for h in habitats.get_habitats() if h.id == "tower-sunset"), "unlock_level", 1)
        assert client.put("/api/companions/chicken/habitat", json=tower).status_code == 200
        assert (listed()["chicken"]["habitat"], listed()["crow"]["habitat"]) == (
            "tower-sunset", "night-sky")
        assert client.put("/api/companions/chicken/habitat",
                          json={"habitat_id": "volcano"}).status_code == 404
        assert client.put("/api/companions/dragon/habitat",
                          json={"habitat_id": "night-sky"}).status_code == 404

        # Trinket display and prestige refuse what isn't earned yet
        collection = client.get("/api/trinkets").json()
        assert (collection["total"], collection["found"]) == (len(trinkets.get_trinkets()), 0)
        assert [r["id"] for r in collection["rarities"]][-1] == "exotic"
        refused = client.put("/api/companions/chicken/display", json={"right": "tower-token"})
        assert refused.status_code == 409 and "haven't found" in refused.json()["detail"]
        assert client.put("/api/companions/frog/display", json={}).status_code == 404
        early = client.post("/api/companions/chicken/prestige")
        assert early.status_code == 409 and "max Bond" in early.json()["detail"]

        # Names
        renamed = client.put("/api/companions/chicken/name", json={"name": "Nugget"})
        assert renamed.json() == {"companion_id": "chicken", "name": "Nugget", "species": "Chicken"}
        assert (listed()["chicken"]["name"], listed()["chicken"]["species"]) == (
            "Nugget", "Chicken")
        too_long = client.put("/api/companions/chicken/name", json={"name": "N" * 17})
        assert too_long.status_code == 422 and "16" in too_long.json()["detail"]
        assert client.put("/api/companions/frog/name", json={"name": "Hop"}).status_code == 404
        reset = client.put("/api/companions/chicken/name", json={"name": None})
        assert reset.json()["name"] == "Chicken"
