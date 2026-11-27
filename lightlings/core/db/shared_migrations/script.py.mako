# ${message}
#
# Revision: ${up_revision}
# Revises: ${repr(down_revision)}
# Created: ${create_date}
import sqlalchemy as sa  # noqa: F401
from alembic import op  # noqa: F401
${imports if imports else ""}
revision = ${repr(up_revision)}
down_revision = ${repr(down_revision)}
branch_labels = ${repr(branch_labels)}
depends_on = ${repr(depends_on)}


def upgrade() -> None:
    ${upgrades if upgrades else "pass"}


def downgrade() -> None:
    # No downgrades: each release's migrations stay readable by the previous one, and a
    # bad migration is undone from a backup.
    raise NotImplementedError("Downgrades aren't supported; restore a backup instead.")
