# add meta table
#
# Revision: 0002
# Revises: '0001'
# Created: 2026-11-15 00:15:31.709979
import sqlalchemy as sa  # noqa: F401
from alembic import op  # noqa: F401

revision = '0002'
down_revision = '0001'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('meta',
    sa.Column('key', sa.String(), nullable=False),
    sa.Column('value', sa.String(), nullable=False),
    sa.PrimaryKeyConstraint('key', name=op.f('pk_meta'))
    )


def downgrade() -> None:
    # No downgrades: each release's migrations stay readable by the previous one, and a
    # bad migration is undone from a backup.
    raise NotImplementedError("Downgrades aren't supported; restore a backup instead.")
