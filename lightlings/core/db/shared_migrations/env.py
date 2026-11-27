from lightlings.core.db.migrate import run_migrations_env
from lightlings.core.db.shared import SharedBase

run_migrations_env(SharedBase.metadata)
