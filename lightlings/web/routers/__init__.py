
from .auth import router as auth_router
from .bounties import router as bounties_router
from .celebrations import router as celebrations_router
from .companions import router as companions_router
from .content import router as content_router
from .expeditions import router as expeditions_router
from .goals import router as goals_router
from .health import router as health_router
from .settings import router as settings_router
from .summary import router as summary_router
from .sync import router as sync_router
from .trinkets import router as trinkets_router
from .triumphs import router as triumphs_router
from .wishes import router as wishes_router

__all__ = [
    "auth_router",
    "bounties_router",
    "celebrations_router",
    "companions_router",
    "content_router",
    "expeditions_router",
    "goals_router",
    "health_router",
    "settings_router",
    "summary_router",
    "sync_router",
    "trinkets_router",
    "triumphs_router",
    "wishes_router",
]
