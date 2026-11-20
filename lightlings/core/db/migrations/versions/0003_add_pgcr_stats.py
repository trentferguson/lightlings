# add pgcr stats
#
# Revision: 0003
# Revises: '0002'
# Created: 2026-11-18 16:12:09.272288
import sqlalchemy as sa  # noqa: F401
from alembic import op  # noqa: F401

revision = '0003'
down_revision = '0002'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('activity_runs', schema=None) as batch_op:
        batch_op.add_column(sa.Column('pgcr_stats', sa.JSON(none_as_null=True), nullable=True))

    # Backfill: runs whose PGCR was already read never kept the kill stats, so mark them
    # unread. Sync only fetches post-tracking runs and caps how many per sync, so the
    # backlog clears a little at a time.
    op.execute("UPDATE activity_runs SET pgcr_fetched_at = NULL")


def downgrade() -> None:
    # No downgrades: each release's migrations stay readable by the previous one, and a
    # bad migration is undone from a backup.
    raise NotImplementedError("Downgrades aren't supported; restore a backup instead.")
