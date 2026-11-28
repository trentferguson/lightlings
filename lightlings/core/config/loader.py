from __future__ import annotations

import logging
from pathlib import Path

from dotenv import load_dotenv

from .env import getenv
from .schema import AppConfig, BungieSettings

logger = logging.getLogger(__name__)


def _resolve_env(var_name: str) -> str | None:
    # Resolves an env var, with _FILE indirection for Docker secrets: e.g.
    # LL_BUNGIE_API_KEY_FILE=/run/secrets/bungie_api_key reads the secret from that file.
    file_var = f"{var_name}_FILE"
    from_file = getenv(file_var)
    from_env = getenv(var_name)

    if from_file and from_env:
        raise ValueError(
            f"Both {var_name} and {file_var} are set. Use only one."
        )

    if from_file:
        path = Path(from_file)
        if not path.is_file():
            raise ValueError(
                f"{file_var} points to '{from_file}' which is not a readable file"
            )
        value = path.read_text(encoding="utf-8").strip()
        if not value:
            raise ValueError(
                f"{file_var} points to '{from_file}' which is empty"
            )
        logger.debug(f"Using {var_name} from {file_var} (file: {from_file})")
        return value

    return from_env or None


def load_env_file(path: Path | str = ".env") -> bool:
    # Reads .env into the environment (local dev; Docker Compose sets the variables
    # itself). The entry points - create_app() and the CLI - call it, not import, so
    # importing the package has no side effects. Variables already set win over the file.
    env_file = Path(path)
    if not env_file.exists():
        return False
    load_dotenv(env_file)
    logger.debug(f"Loaded environment variables from {env_file}")
    return True


def _mode(value: str | None) -> str:
    mode = (value or "selfhost").strip().lower()
    if mode not in ("selfhost", "hosted"):
        raise ValueError(f"LL_MODE must be 'selfhost' or 'hosted', not '{value}'")
    return mode


_cached_config: AppConfig | None = None


def load_config(force_reload: bool = False) -> AppConfig:
    global _cached_config

    if not force_reload and _cached_config is not None:
        return _cached_config

    _cached_config = AppConfig(
        bungie=BungieSettings(
            api_key=_resolve_env("LL_BUNGIE_API_KEY"),
            client_id=_resolve_env("LL_BUNGIE_CLIENT_ID"),
            client_secret=_resolve_env("LL_BUNGIE_CLIENT_SECRET"),
        ),
        log_level=_resolve_env("LL_LOG_LEVEL") or "INFO",
        api_token=_resolve_env("LL_API_TOKEN"),
        sync_interval_minutes=int(_resolve_env("LL_SYNC_INTERVAL_MINUTES") or 15),
        instant_expeditions=(_resolve_env("LL_INSTANT_EXPEDITIONS") or "").lower()
        in ("1", "true", "yes", "on"),
        timezone=_resolve_env("LL_TIMEZONE") or "UTC",
        mode=_mode(_resolve_env("LL_MODE")),
        data_dir=Path(_resolve_env("LL_DATA_DIR") or "data"),
        token_key=_resolve_env("LL_TOKEN_KEY"),
        app_scheme=_resolve_env("LL_APP_SCHEME") or "lightlings",
        bungie_rate=float(_resolve_env("LL_BUNGIE_RATE") or 10),
        min_app_version=_resolve_env("LL_MIN_APP_VERSION"),
        app_update_url=_resolve_env("LL_APP_UPDATE_URL"),
        review_code=(_resolve_env("LL_REVIEW_CODE") or "").strip() or None,
    )
    return _cached_config


def reload_config() -> AppConfig:
    logger.info("Forcing config reload")
    return load_config(force_reload=True)
