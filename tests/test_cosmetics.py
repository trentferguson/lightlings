import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from lightlings.core import auras
from lightlings.core.auras import AuraError, aura_for, load_auras, set_aura
from lightlings.core.bond import BondInfo
from lightlings.core.companion_state import variant_views
from lightlings.core.companions import VariantDef, _load_one, get_companions, load_companions
from lightlings.core.unlocks import AccountUnlock, Unlock, completed_seals

from .conftest import REPO_CONTENT_DIR
from .test_companions import make_companion


def bond(best=1, prestige=0, level=None):
    # `level` is this climb's Bond; before any prestige it's the best ever
    return BondInfo(level=best if level is None else level, total_xp=0, xp_into_level=0,
                    xp_for_next_level=None, prestige=prestige, best_level=best)


def test_a_head_position_goes_to_the_app_and_must_fit_the_frame(tmp_path):
    from lightlings.core.companions import assets_view

    blob = _load_one(make_companion(tmp_path / "ok", extra="head: [1, 0]\n"))
    assert assets_view(blob)["head"] == [1, 0]
    assert assets_view(_load_one(make_companion(tmp_path / "none")))["head"] is None
    with pytest.raises(ValueError, match="outside the 2x2 frame"):
        _load_one(make_companion(tmp_path / "bad", extra="head: [2, 0]\n"))

    # Every shipped companion has one, inside its frame
    for c in load_companions(REPO_CONTENT_DIR / "companions"):
        assert c.head and 0 <= c.head[0] < c.width and 0 <= c.head[1] < c.height, c.id


def test_unlock_rules_need_every_part_and_say_what_they_need():
    free = Unlock()
    assert free.met(bond(), ()) and free.unlock_label() is None

    rule = Unlock(bond_level=9, seal="no-such-seal")
    assert not rule.met(bond(best=9), ())
    assert not rule.met(bond(best=8), {"no-such-seal"})
    # Bond alone is the best ever, so prestiging back to Bond 1 keeps it
    assert rule.met(bond(best=10, prestige=1, level=1), {"no-such-seal"})
    # An unknown seal still gets a label (its id), and check_seal_references warns about it
    assert rule.unlock_label() == "Bond 9 · no-such-seal seal"

    account = AccountUnlock(player_level=20)
    assert not account.met(bond(best=10), (), level=19) and account.met(bond(), (), level=20)
    assert account.unlock_fields()["unlock_label"] == "Level 20"


def test_a_prestige_reward_is_earned_on_the_climb_after_it():
    # Bond 5 again after the first prestige - not the moment you prestige, when the
    # companion's best Bond is already 10
    rule = Unlock(prestige=1, bond_level=5)
    assert rule.unlock_label() == "Bond 5 after Prestige 1"
    assert not rule.met(bond(best=10), ())
    assert not rule.met(bond(best=10, prestige=1, level=1), ())
    assert not rule.met(bond(best=10, prestige=1, level=4), ())
    assert rule.met(bond(best=10, prestige=1, level=5), ())
    # Prestiging again finished that climb, so it stays
    assert rule.met(bond(best=10, prestige=2, level=1), ())
    # Prestige alone still unlocks the moment you prestige
    assert Unlock(prestige=1).met(bond(best=10, prestige=1, level=1), ())
    assert Unlock(prestige=1).unlock_label() == "Prestige 1"


def test_prestige_skins_get_a_bond_up_popup_on_the_climb_after(monkeypatch):
    from lightlings.core.celebrations import _bond_up

    load_companions(REPO_CONTENT_DIR / "companions")
    chicken = next(c for c in get_companions() if c.id == "chicken")
    monkeypatch.setattr(chicken, "variants", [
        VariantDef(id="early", name="Early", colors={}, bond_level=3),
        VariantDef(id="royal", name="Royal", colors={}, prestige=1, bond_level=5),
        VariantDef(id="sealed", name="Sealed", colors={}, bond_level=3, seal="lone-wolf"),
    ])

    def popup(b, before):
        return [v["id"] for v in _bond_up(chicken, b, before)["variants_unlocked"]]

    assert popup(bond(best=3), before=2) == ["early"]
    assert popup(bond(best=10, prestige=1, level=3), before=2) == []
    assert popup(bond(best=10, prestige=1, level=5), before=4) == ["royal"]
    assert popup(bond(best=10, prestige=2, level=5), before=4) == []


def test_skin_animations_are_checked_on_load(tmp_path):
    def skin(animate):
        return ("variants:\n  - id: glow\n    name: Glow\n    bond_level: 2\n"
                "    colors: {'#FF0000': '#00FF00'}\n" f"    animate: {animate}\n")

    good = ("[{kind: pulse, to: {'#FF0000': '#FFFFFF'}, ms: 1200},"
            " {kind: shimmer, order: ['#FF0000', '#0000FF']},"
            " {kind: cycle, colors: {'#0000FF': ['#000000', '#FFFFFF80']}},"
            " {kind: flash, every_ms: 2000, times: 2},"
            " {kind: flicker, colors: {'#FF0000': ['#FF6A2B', '#FFD25A']}},"
            " {kind: hue, strength: 0.5}]")
    blob = _load_one(make_companion(tmp_path / "ok", extra=skin(good)))
    effects = blob.variants[0].animate
    assert [e.kind for e in effects] == ["pulse", "shimmer", "cycle", "flash", "flicker", "hue"]
    # Colors come out the way the app's palette spells them
    assert effects[0].to == {"#FF0000FF": "#FFFFFFFF"}
    assert effects[2].colors == {"#0000FFFF": ["#000000FF", "#FFFFFF80"]}

    for i, (animate, error, problem) in enumerate([
        ("[{kind: sparkle}]", ValidationError, "sparkle"),
        ("[{kind: pulse, to: {'#123456': '#FFFFFF'}}]", ValueError, "not in sheet.png"),
        ("[{kind: cycle, colors: {'#FF0000': ['#000000']}}]", ValidationError, "two colors"),
        ("[{kind: cycle, colors: {'#FF0000': ['#000000', '#FFFFFF']}, ms: 200, fade_ms: 300}]",
         ValidationError, "fade_ms"),
        ("[{kind: flash, every_ms: 300, ms: 100, times: 2}]", ValidationError, "don't fit"),
        ("[{kind: shimmer, order: ['#FF0000'], every_ms: 1000, ms: 2000}]",
         ValidationError, "every_ms"),
        ("[{kind: pulse, to: {'#FF0000': 'red'}}]", ValidationError, "isn't a #RRGGBB"),
        ("[{kind: hue, wobble: 3}]", ValidationError, "wobble"),
    ]):
        with pytest.raises(error, match=problem):
            _load_one(make_companion(tmp_path / f"bad{i}", extra=skin(animate)))


def test_skins_can_unlock_by_prestige_or_seal(monkeypatch):
    load_companions(REPO_CONTENT_DIR / "companions")
    chicken = next(c for c in get_companions() if c.id == "chicken")
    monkeypatch.setattr(chicken, "variants", [
        *chicken.variants,
        VariantDef(id="royal", name="Royal", colors={}, prestige=1),
        VariantDef(id="wolfish", name="Wolfish", colors={}, bond_level=5, seal="lone-wolf"),
    ])

    def unlocked(b, seals=()):
        return {v["id"] for v in variant_views(chicken, b, seals) if v["unlocked"]}

    assert {"royal", "wolfish"}.isdisjoint(unlocked(bond(best=10)))
    assert "royal" in unlocked(bond(best=10, prestige=1))
    assert "wolfish" not in unlocked(bond(best=4), {"lone-wolf"})
    assert "wolfish" in unlocked(bond(best=5), {"lone-wolf"})
    view = next(v for v in variant_views(chicken, bond(), ()) if v["id"] == "royal")
    assert (view["prestige"], view["unlock_label"], view["animate"]) == (1, "Prestige 1", [])


def test_aura_definitions(tmp_path):
    shipped = load_auras(REPO_CONTENT_DIR / "auras" / "auras.yaml")
    assert all(a.kind in auras.AURA_KINDS for a in shipped)

    path = tmp_path / "auras.yaml"
    one = "auras:\n  - id: glow\n    name: Glow\n    kind: halo\n"
    for body, error, problem in [
        (one.replace("halo", "volcano"), ValidationError, "volcano"),
        (one + "    colors: [gold]\n", ValidationError, "isn't a #RRGGBB"),
        (one + "    prestige: -1\n", ValidationError, "greater than or equal"),
        (one + one.removeprefix("auras:\n"), ValueError, "duplicate"),
    ]:
        path.write_text(body, encoding="utf-8")
        with pytest.raises(error, match=problem):
            load_auras(path)
    path.write_text("auras:\n", encoding="utf-8")
    assert load_auras(path) == []
    assert load_auras(tmp_path / "missing.yaml") == []


def test_auras_are_account_wide_and_lock_again_if_earned_back(monkeypatch):
    load_companions(REPO_CONTENT_DIR / "companions")
    monkeypatch.setattr(auras, "_auras", [auras.AuraDef(id="halo", name="Halo", kind="halo",
                                                        prestige=1)])
    nobody = {c.id: bond() for c in get_companions()}
    with pytest.raises(AuraError, match="unlocks with Prestige 1"):
        set_aura("crow", "halo", 1, nobody, ())
    with pytest.raises(AuraError, match="Unknown"):
        set_aura("crow", "volcano", 1, nobody, ())

    # The chicken's prestige unlocks it for the crow too
    one_prestige = {**nobody, "chicken": bond(best=10, prestige=1)}
    set_aura("crow", "halo", 1, one_prestige, ())
    assert aura_for("crow", 1, one_prestige, ()) == "halo"
    assert aura_for("crow", 1, nobody, ()) is None
    set_aura("crow", None, 1, one_prestige, ())
    assert aura_for("crow", 1, one_prestige, ()) is None


def test_seal_progress_is_only_read_when_something_needs_a_seal(monkeypatch):
    from lightlings.core.db import session_scope

    load_companions(REPO_CONTENT_DIR / "companions")
    monkeypatch.setattr(auras, "_auras", [])
    with session_scope() as db:
        assert completed_seals(db) == frozenset()


def test_aura_api(monkeypatch):
    from lightlings.web.app import app

    with TestClient(app) as client:
        body = client.get("/api/companions").json()
        halo = next(a for a in body["auras"] if a["id"] == "prestige-halo")
        assert (halo["kind"], halo["unlocked"], halo["unlock_label"]) == (
            "halo", False, "Prestige 1")
        assert all(c["aura"] is None for c in body["companions"])
        chicken = next(c for c in body["companions"] if c["id"] == "chicken")
        assert all({"animate", "prestige", "seal", "unlock_label"} <= set(v)
                   for v in chicken["variants"])

        wear = {"aura_id": "prestige-halo"}
        refused = client.put("/api/companions/chicken/aura", json=wear)
        assert refused.status_code == 409 and "Prestige 1" in refused.json()["detail"]
        assert client.put("/api/companions/chicken/aura",
                          json={"aura_id": "volcano"}).status_code == 404
        assert client.put("/api/companions/dragon/aura", json=wear).status_code == 404

        monkeypatch.setattr(auras.aura_by_id("prestige-halo"), "prestige", 0)
        assert client.put("/api/companions/chicken/aura", json=wear).json() == {
            "companion_id": "chicken", "aura_id": "prestige-halo"}
        listed = {c["id"]: c["aura"] for c in client.get("/api/companions").json()["companions"]}
        assert (listed["chicken"], listed["crow"]) == ("prestige-halo", None)
        assert client.put("/api/companions/chicken/aura", json={"aura_id": None}).status_code == 200
        listed = {c["id"]: c["aura"] for c in client.get("/api/companions").json()["companions"]}
        assert listed["chicken"] is None
