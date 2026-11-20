# initial schema
#
# Revision: 0001
# Revises: None
# Created: 2026-11-14 20:14:59.807884
import sqlalchemy as sa  # noqa: F401
from alembic import op  # noqa: F401

revision = '0001'
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('activity_runs',
    sa.Column('instance_id', sa.BigInteger(), autoincrement=False, nullable=False),
    sa.Column('character_id', sa.BigInteger(), autoincrement=False, nullable=False),
    sa.Column('activity_hash', sa.BigInteger(), nullable=False),
    sa.Column('director_activity_hash', sa.BigInteger(), nullable=True),
    sa.Column('mode', sa.Integer(), nullable=True),
    sa.Column('period', sa.DateTime(), nullable=False),
    sa.Column('completed', sa.Boolean(), nullable=False),
    sa.Column('completion_reason', sa.Integer(), nullable=True),
    sa.Column('deaths', sa.Integer(), nullable=False),
    sa.Column('start_seconds', sa.Integer(), nullable=True),
    sa.Column('time_played_seconds', sa.Integer(), nullable=True),
    sa.Column('player_count', sa.Integer(), nullable=True),
    sa.Column('fireteam_deaths', sa.Integer(), nullable=True),
    sa.Column('started_from_beginning', sa.Boolean(), nullable=True),
    sa.Column('pgcr_fetched_at', sa.DateTime(), nullable=True),
    sa.PrimaryKeyConstraint('instance_id', 'character_id', name=op.f('pk_activity_runs'))
    )
    with op.batch_alter_table('activity_runs', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_activity_runs_activity_hash'), ['activity_hash'], unique=False)
        batch_op.create_index(batch_op.f('ix_activity_runs_period'), ['period'], unique=False)

    op.create_table('bounty_claims',
    sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
    sa.Column('bounty_id', sa.String(), nullable=False),
    sa.Column('week_start', sa.DateTime(), nullable=False),
    sa.Column('companion_id', sa.String(), nullable=False),
    sa.Column('bond_xp', sa.Integer(), nullable=False),
    sa.Column('claimed_at', sa.DateTime(), nullable=False),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_bounty_claims')),
    sa.UniqueConstraint('bounty_id', 'week_start', name=op.f('uq_bounty_claims_bounty_id_week_start'))
    )
    op.create_table('bungie_account',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('bungie_membership_id', sa.BigInteger(), nullable=False),
    sa.Column('membership_type', sa.Integer(), nullable=False),
    sa.Column('destiny_membership_id', sa.BigInteger(), nullable=False),
    sa.Column('display_name', sa.String(), nullable=True),
    sa.Column('access_token', sa.Text(), nullable=False),
    sa.Column('access_expires_at', sa.DateTime(), nullable=False),
    sa.Column('refresh_token', sa.Text(), nullable=True),
    sa.Column('refresh_expires_at', sa.DateTime(), nullable=True),
    sa.Column('last_synced_at', sa.DateTime(), nullable=True),
    sa.Column('tracking_started_at', sa.DateTime(), nullable=True),
    sa.Column('updated_at', sa.DateTime(), nullable=False),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_bungie_account'))
    )
    op.create_table('characters',
    sa.Column('character_id', sa.BigInteger(), autoincrement=False, nullable=False),
    sa.Column('class_type', sa.Integer(), nullable=True),
    sa.Column('light', sa.Integer(), nullable=True),
    sa.Column('deleted', sa.Boolean(), nullable=False),
    sa.Column('date_last_played', sa.DateTime(), nullable=True),
    sa.Column('history_backfilled', sa.Boolean(), nullable=False),
    sa.Column('last_history_sync_at', sa.DateTime(), nullable=True),
    sa.PrimaryKeyConstraint('character_id', name=op.f('pk_characters'))
    )
    op.create_table('companion_equips',
    sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
    sa.Column('companion_id', sa.String(), nullable=False),
    sa.Column('equipped_at', sa.DateTime(), nullable=False),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_companion_equips'))
    )
    with op.batch_alter_table('companion_equips', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_companion_equips_equipped_at'), ['equipped_at'], unique=False)

    op.create_table('companion_prestiges',
    sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
    sa.Column('companion_id', sa.String(), nullable=False),
    sa.Column('prestiged_at', sa.DateTime(), nullable=False),
    sa.Column('bond_xp_at', sa.Integer(), nullable=False),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_companion_prestiges'))
    )
    with op.batch_alter_table('companion_prestiges', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_companion_prestiges_companion_id'), ['companion_id'], unique=False)

    op.create_table('content',
    sa.Column('id', sa.String(), nullable=False),
    sa.Column('kind', sa.String(), nullable=False),
    sa.Column('parent_id', sa.String(), nullable=True),
    sa.Column('name', sa.String(), nullable=False),
    sa.Column('expansion', sa.String(), nullable=True),
    sa.Column('location', sa.String(), nullable=True),
    sa.Column('sort_order', sa.Integer(), nullable=False),
    sa.Column('available', sa.Boolean(), nullable=False),
    sa.ForeignKeyConstraint(['parent_id'], ['content.id'], name=op.f('fk_content_parent_id_content')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_content'))
    )
    with op.batch_alter_table('content', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_content_kind'), ['kind'], unique=False)
        batch_op.create_index(batch_op.f('ix_content_parent_id'), ['parent_id'], unique=False)

    op.create_table('expeditions',
    sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
    sa.Column('day_start', sa.DateTime(), nullable=False),
    sa.Column('slot', sa.Integer(), nullable=False),
    sa.Column('content_id', sa.String(), nullable=False),
    sa.Column('kind', sa.String(), nullable=False),
    sa.Column('companion_ids', sa.JSON(), nullable=False),
    sa.Column('sent_at', sa.DateTime(), nullable=False),
    sa.Column('base_returns_at', sa.DateTime(), nullable=False),
    sa.Column('chance', sa.Float(), nullable=False),
    sa.Column('success', sa.Boolean(), nullable=False),
    sa.Column('bond_xp', sa.Integer(), nullable=False),
    sa.Column('report', sa.JSON(), nullable=False),
    sa.Column('collected_at', sa.DateTime(), nullable=True),
    sa.Column('loot', sa.JSON(none_as_null=True), nullable=True),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_expeditions')),
    sa.UniqueConstraint('day_start', 'slot', name=op.f('uq_expeditions_day_start_slot'))
    )
    op.create_table('preferences',
    sa.Column('key', sa.String(), nullable=False),
    sa.Column('value', sa.JSON(), nullable=False),
    sa.Column('updated_at', sa.DateTime(), nullable=False),
    sa.PrimaryKeyConstraint('key', name=op.f('pk_preferences'))
    )
    op.create_table('record_states',
    sa.Column('record_hash', sa.BigInteger(), autoincrement=False, nullable=False),
    sa.Column('character_id', sa.BigInteger(), autoincrement=False, nullable=False),
    sa.Column('state', sa.Integer(), nullable=False),
    sa.Column('completed', sa.Boolean(), nullable=False),
    sa.Column('first_completed_at', sa.DateTime(), nullable=True),
    sa.Column('completed_before_tracking', sa.Boolean(), nullable=False),
    sa.Column('updated_at', sa.DateTime(), nullable=False),
    sa.PrimaryKeyConstraint('record_hash', 'character_id', name=op.f('pk_record_states'))
    )
    with op.batch_alter_table('record_states', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_record_states_completed'), ['completed'], unique=False)

    op.create_table('sync_runs',
    sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
    sa.Column('started_at', sa.DateTime(), nullable=False),
    sa.Column('finished_at', sa.DateTime(), nullable=True),
    sa.Column('status', sa.String(), nullable=False),
    sa.Column('error_message', sa.Text(), nullable=True),
    sa.Column('first_sync', sa.Boolean(), nullable=False),
    sa.Column('records_newly_completed', sa.Integer(), nullable=False),
    sa.Column('activities_added', sa.Integer(), nullable=False),
    sa.Column('pgcrs_fetched', sa.Integer(), nullable=False),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_sync_runs'))
    )
    op.create_table('wish_claims',
    sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
    sa.Column('day_start', sa.DateTime(), nullable=False),
    sa.Column('index', sa.Integer(), nullable=False),
    sa.Column('wish_id', sa.String(), nullable=False),
    sa.Column('companion_id', sa.String(), nullable=False),
    sa.Column('bond_xp', sa.Integer(), nullable=False),
    sa.Column('claimed_at', sa.DateTime(), nullable=False),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_wish_claims')),
    sa.UniqueConstraint('day_start', 'index', name=op.f('uq_wish_claims_day_start_index'))
    )
    op.create_table('goals',
    sa.Column('id', sa.String(), nullable=False),
    sa.Column('content_id', sa.String(), nullable=False),
    sa.Column('variant', sa.String(), nullable=False),
    sa.Column('xp', sa.Integer(), nullable=False),
    sa.Column('sort_order', sa.Integer(), nullable=False),
    sa.Column('implies', sa.JSON(), nullable=False),
    sa.Column('verify_method', sa.String(), nullable=True),
    sa.Column('record_hash', sa.BigInteger(), nullable=True),
    sa.Column('activity_hashes', sa.JSON(), nullable=True),
    sa.ForeignKeyConstraint(['content_id'], ['content.id'], name=op.f('fk_goals_content_id_content')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_goals'))
    )
    with op.batch_alter_table('goals', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_goals_content_id'), ['content_id'], unique=False)

    op.create_table('completions',
    sa.Column('goal_id', sa.String(), nullable=False),
    sa.Column('completed_at', sa.DateTime(), nullable=True),
    sa.Column('before_tracking', sa.Boolean(), nullable=False),
    sa.Column('source', sa.String(), nullable=False),
    sa.Column('implied_by', sa.String(), nullable=True),
    sa.Column('evidence', sa.JSON(), nullable=True),
    sa.Column('seen_at', sa.DateTime(), nullable=True),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['goal_id'], ['goals.id'], name=op.f('fk_completions_goal_id_goals')),
    sa.ForeignKeyConstraint(['implied_by'], ['goals.id'], name=op.f('fk_completions_implied_by_goals')),
    sa.PrimaryKeyConstraint('goal_id', name=op.f('pk_completions'))
    )
    with op.batch_alter_table('completions', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_completions_completed_at'), ['completed_at'], unique=False)

    op.create_table('manual_checks',
    sa.Column('goal_id', sa.String(), nullable=False),
    sa.Column('checked_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['goal_id'], ['goals.id'], name=op.f('fk_manual_checks_goal_id_goals')),
    sa.PrimaryKeyConstraint('goal_id', name=op.f('pk_manual_checks'))
    )


def downgrade() -> None:
    # No downgrades: each release's migrations stay readable by the previous one, and a
    # bad migration is undone from a backup.
    raise NotImplementedError("Downgrades aren't supported; restore a backup instead.")
