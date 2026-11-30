from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware

from lightlings.core.auras import load_auras
from lightlings.core.bond import load_bond_rules
from lightlings.core.bounties import load_bounties
from lightlings.core.catalog import get_catalog
from lightlings.core.companions import load_companions
from lightlings.core.config import load_config, load_env_file
from lightlings.core.db import LOCAL_USER, use_local_database
from lightlings.core.db.shared import use_shared_database
from lightlings.core.db.users import shared_database_path
from lightlings.core.expeditions import load_expeditions
from lightlings.core.habitats import load_habitats
from lightlings.core.hosted_sync import start_hosted_scheduler, stop_hosted_scheduler
from lightlings.core.integrations.bungie_client import configure_rate_limit
from lightlings.core.logging_config import setup_logging
from lightlings.core.ready import check_content, ensure_ready
from lightlings.core.scheduler import start_sync_scheduler, stop_sync_scheduler
from lightlings.core.sync_worker import shutdown_pools
from lightlings.core.trinkets import load_trinkets
from lightlings.core.triumphs import load_seals
from lightlings.core.wishes import load_wishes
from lightlings.web.app_version import add_version_gate
from lightlings.web.deps import local_database, user_database
from lightlings.web.routers import (
    auth_router,
    bounties_router,
    celebrations_router,
    companions_router,
    content_router,
    demo_page_router,
    demo_router,
    expeditions_router,
    goals_router,
    health_router,
    settings_router,
    summary_router,
    sync_router,
    trinkets_router,
    triumphs_router,
    wishes_router,
)

logger = logging.getLogger(__name__)


def _load_content() -> None:
    # Process-wide content, parsed once: the same for every user's database
    load_companions()
    load_bounties()
    load_wishes()
    load_habitats()
    load_auras()
    load_bond_rules()
    # After Bond rules - expedition types name Bond categories, checked on load
    load_expeditions()
    load_trinkets()
    load_seals()
    # Trinket sources and seal objectives name catalog content - checked against a
    # throwaway database, since they're about content, not anyone's data
    check_content(get_catalog())


class StartupError(RuntimeError):
    pass


def _start_selfhost(database_url: str | None) -> None:
    if not load_config().api_token:
        logger.warning("LL_API_TOKEN is not set - API auth is DISABLED")
    _load_content()
    use_local_database(database_url)
    # Migrate, write the catalog if it changed, rematch so catalog edits (new goals,
    # fixed hashes) take effect, start the equip history
    ensure_ready(LOCAL_USER, rematch=True)
    start_sync_scheduler()


def _start_hosted() -> None:
    _load_content()
    shared = shared_database_path()
    shared.parent.mkdir(parents=True, exist_ok=True)
    use_shared_database(f"sqlite:///{shared.resolve()}")
    # User files are made ready on their first request (web/deps.py) or sync, not here
    start_hosted_scheduler()


def create_app(database_url: str | None = None) -> FastAPI:
    # `database_url` is for the CLI's --demo; otherwise the self-host database comes from
    # LL_DB (or the default file), read at startup
    load_env_file()
    try:
        config = load_config()
    except ValueError as exc:
        raise StartupError(str(exc)) from None
    # Checked here rather than at startup, where uvicorn wraps it in a long traceback
    problems = config.startup_problems()
    if problems:
        raise StartupError("Hosted mode can't start: " + "; ".join(problems))
    setup_logging(level=config.log_level, hosted=config.hosted)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        configure_rate_limit(config.bungie_rate)
        if config.hosted:
            _start_hosted()
        else:
            _start_selfhost(database_url)
        yield
        stop_sync_scheduler()
        stop_hosted_scheduler()
        shutdown_pools()

    # Hosted: no public Swagger (it maps every route for whoever asks)
    docs = (
        {"docs_url": None, "redoc_url": None, "openapi_url": None} if config.hosted else {}
    )
    app = FastAPI(title="Lightlings API", lifespan=lifespan, **docs)

    # Before CORS, so CORS wraps it and the web preview can read the 426 too
    if config.min_app_version:
        try:
            add_version_gate(app, config.min_app_version, config.app_update_url)
        except ValueError as exc:
            raise StartupError(str(exc)) from None

    # JSON squashes ~5-10x; production's Caddy compresses too, but self-host is served
    # straight from uvicorn. Small responses aren't worth the CPU.
    app.add_middleware(GZipMiddleware, minimum_size=1024)

    # Lets the Expo web preview (a browser page on localhost:8081) call the API. The
    # phone app doesn't need this - only browsers enforce CORS. Limited to localhost
    # pages so other sites you visit can't reach your API.
    app.add_middleware(
        CORSMiddleware,
        allow_origin_regex=r"http://(localhost|127\.0\.0\.1)(:\d+)?",
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Health stays unauthenticated so the Docker healthcheck works. Every other router
    # needs the LL_API_TOKEN bearer token and runs inside that user's context
    # (web/deps.py). It's attached here, not in each router, so a new router can't forget
    # it - without it, database access fails with NoUserContext.
    if config.hosted:
        # How a user gets a session, so not behind user_database
        app.include_router(auth_router)

    # Hosted health reads no user's data at all
    health_deps = [] if config.hosted else [Depends(local_database)]
    app.include_router(health_router, prefix="/api", dependencies=health_deps)
    for router in (
        summary_router,
        content_router,
        goals_router,
        sync_router,
        companions_router,
        bounties_router,
        celebrations_router,
        wishes_router,
        expeditions_router,
        trinkets_router,
        triumphs_router,
        settings_router,
    ):
        app.include_router(router, prefix="/api", dependencies=[Depends(user_database)])

    if not config.hosted:
        # The demo control panel; 404s unless the database is demo.sqlite
        app.include_router(demo_page_router, dependencies=[Depends(local_database)])
        app.include_router(demo_router, prefix="/api", dependencies=[Depends(user_database)])

    return app


# The ASGI entry point (`uvicorn lightlings.web.app:app`). Creating it only
# sets up logging; the database is opened by the lifespan at startup. A config
# problem exits with just its message.
try:
    app = create_app()
except StartupError as exc:
    raise SystemExit(f"ERROR: {exc}") from None
