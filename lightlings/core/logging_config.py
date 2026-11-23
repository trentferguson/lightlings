import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

from .config.env import getenv

LOG_DIR_ENV_VAR = "LL_LOG_DIR"

DEFAULT_LOG_DIR = Path("data/logs")


def get_log_dir() -> Path:
    raw = getenv(LOG_DIR_ENV_VAR)
    if raw:
        return Path(raw)
    return DEFAULT_LOG_DIR


LOG_FILENAME = "lightlings.log"


def get_log_file() -> Path:
    # Resolved when logging is set up, not at import, so importing the package never
    # creates a directory
    return get_log_dir() / LOG_FILENAME


def level_from_name(name: str) -> int:
    return getattr(logging, name.upper(), logging.INFO)


def _configure_handlers(root: logging.Logger, level: int, log_file: Path) -> None:
    existing_handler_types = {type(handler) for handler in root.handlers}

    formatter = logging.Formatter(
        fmt="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    if RotatingFileHandler not in existing_handler_types:
        file_handler = RotatingFileHandler(
            log_file, maxBytes=5_000_000, backupCount=3, encoding="utf-8"
        )
        file_handler.setFormatter(formatter)
        file_handler.setLevel(level)
        root.addHandler(file_handler)

    if logging.StreamHandler not in existing_handler_types:
        console_handler = logging.StreamHandler()
        console_handler.setFormatter(formatter)
        console_handler.setLevel(level)
        root.addHandler(console_handler)


class _HideAuthUrls(logging.Filter):
    # uvicorn's access log prints query strings, and /auth/* ones carry OAuth and login
    # codes. They're single use, but there's no reason to keep them.
    def filter(self, record: logging.LogRecord) -> bool:
        args = record.args if isinstance(record.args, tuple) else ()
        return not (len(args) > 2 and str(args[2]).startswith("/auth/"))


def setup_logging(level: int | str = logging.INFO, reconfigure: bool = False) -> None:
    if isinstance(level, str):
        level = level_from_name(level)

    root = logging.getLogger()
    root.setLevel(level)

    if reconfigure:
        root.handlers.clear()

    log_file = get_log_file()
    log_file.parent.mkdir(parents=True, exist_ok=True)
    _configure_handlers(root, level, log_file)

    for handler in root.handlers:
        handler.setLevel(level)

    # Keep noisy third-party loggers at WARNING even in DEBUG. apscheduler logs every
    # job run at INFO; our scheduler logs what matters itself.
    for noisy in ("urllib3", "httpcore", "httpx", "apscheduler"):
        logging.getLogger(noisy).setLevel(logging.WARNING)

    access = logging.getLogger("uvicorn.access")
    if not any(isinstance(f, _HideAuthUrls) for f in access.filters):
        access.addFilter(_HideAuthUrls())

    logging.captureWarnings(True)
    root.debug(
        "Logging configured (level=%s, handlers=%d, log_file=%s)",
        logging.getLevelName(level),
        len(root.handlers),
        log_file,
    )
