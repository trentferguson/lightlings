from __future__ import annotations

import logging
from collections.abc import Container

from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

logger = logging.getLogger(__name__)

# What a cosmetic (a skin, an aura) needs before it can be worn. Every field given has to
# be met; leaving them all out means it's free. Skins read Bond and prestige from their own
# companion; auras are account-wide, so they read your best companion's.


class Unlock(BaseModel):
    # Highest Bond level ever reached, so prestiging (back to Bond 1) never locks it again
    bond_level: int = Field(1, ge=1)
    prestige: int = Field(0, ge=0)
    # A seal id from content/triumphs/seals.yaml, which must be complete
    seal: str | None = None

    def met(self, best_bond: int, prestige: int, seals: Container[str], level: int = 1) -> bool:
        return (
            best_bond >= self.bond_level
            and prestige >= self.prestige
            and level >= getattr(self, "player_level", 1)
            and (self.seal is None or self.seal in seals)
        )

    def unlock_label(self) -> str | None:
        # "Bond 10", "Prestige 1", "Lone Wolf seal", "Level 20" - joined if there are several
        from .triumphs import get_seals

        parts = []
        if (level := getattr(self, "player_level", 1)) > 1:
            parts.append(f"Level {level}")
        if self.bond_level > 1:
            parts.append(f"Bond {self.bond_level}")
        if self.prestige:
            parts.append(f"Prestige {self.prestige}")
        if self.seal:
            seal = next((s for s in get_seals() if s.id == self.seal), None)
            parts.append(f"{seal.name if seal else self.seal} seal")
        return " · ".join(parts) or None

    def unlock_fields(self) -> dict:
        # For API views: the raw requirement, plus a label the app can show as-is
        return {
            "bond_level": self.bond_level,
            "prestige": self.prestige,
            "seal": self.seal,
            "unlock_label": self.unlock_label(),
        }


class AccountUnlock(Unlock):
    player_level: int = Field(1, ge=1)

    def unlock_fields(self) -> dict:
        return {"player_level": self.player_level, **super().unlock_fields()}


def _named_seals() -> set[str]:
    from .auras import get_auras
    from .companions import get_companions

    rules: list[Unlock] = [v for c in get_companions() for v in c.variants]
    rules += get_auras()
    return {r.seal for r in rules if r.seal}


def _complete(db: Session) -> frozenset[str]:
    from .triumphs import seal_views

    return frozenset(s["id"] for s in seal_views(db) if s["complete"])


class LazySeals(Container[str]):
    # Which seals are complete, worked out the first time something asks: seal progress
    # reads a lot of history, and most checks never reach a seal. Ask while `db` is open.
    def __init__(self, db: Session) -> None:
        self._db = db
        self._ids: frozenset[str] | None = None

    def __contains__(self, seal_id: object) -> bool:
        if self._ids is None:
            self._ids = _complete(self._db)
        return seal_id in self._ids


def completed_seals(db: Session) -> frozenset[str]:
    # Up front, for code that reads it after the session closes. Free when no skin or
    # aura asks for a seal.
    return _complete(db) if _named_seals() else frozenset()


def check_seal_references() -> None:
    # Skins and auras load before seals, so their seal names are checked once everything
    # is in. Warnings only: a misspelled seal just can't be met.
    from .triumphs import get_seals

    known = {s.id for s in get_seals()}
    for seal_id in sorted(_named_seals() - known):
        logger.warning("A skin or aura needs seal '%s', which doesn't exist - it can't unlock",
                       seal_id)
