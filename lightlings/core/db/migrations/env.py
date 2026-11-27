from lightlings.core.db import models  # noqa: F401  (registers tables on Base.metadata)
from lightlings.core.db.base import Base
from lightlings.core.db.migrate import run_migrations_env

run_migrations_env(Base.metadata)
