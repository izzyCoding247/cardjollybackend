"""add login_event, user_event tables and indexes to admin_logs

Revision ID: k1l2m3n4o5p6
Revises: b0409a60fb85
Create Date: 2026-05-24 12:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'k1l2m3n4o5p6'
down_revision = 'b0409a60fb85'
branch_labels = None
depends_on = None


def upgrade():
    # ── login_events ─────────────────────────────────────────────────────────────
    op.create_table(
        'login_events',
        sa.Column('id',             sa.String(length=36),  nullable=False),
        sa.Column('user_id',        sa.String(length=36),  nullable=True),
        sa.Column('ip_address',     sa.String(length=45),  nullable=True),
        sa.Column('user_agent',     sa.String(length=255), nullable=True),
        sa.Column('success',        sa.Boolean(),          nullable=False),
        sa.Column('failure_reason', sa.String(length=50),  nullable=True),
        sa.Column('created_at',     sa.DateTime(),         nullable=False),
        sa.ForeignKeyConstraint(
            ['user_id'], ['users.id'],
            name='fk_login_events_user_id',
            ondelete='SET NULL'
        ),
        sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('login_events', schema=None) as batch_op:
        batch_op.create_index(
            batch_op.f('ix_login_events_user_id'), ['user_id'], unique=False
        )
        batch_op.create_index(
            batch_op.f('ix_login_events_created_at'), ['created_at'], unique=False
        )

    # ── user_events ───────────────────────────────────────────────────────────────
    op.create_table(
        'user_events',
        sa.Column('id',         sa.String(length=36), nullable=False),
        sa.Column('user_id',    sa.String(length=36), nullable=False),
        sa.Column('event_type', sa.String(length=50), nullable=False),
        sa.Column('ip_address', sa.String(length=45), nullable=True),
        sa.Column('details',    sa.Text(),             nullable=True),
        sa.Column('created_at', sa.DateTime(),         nullable=False),
        sa.ForeignKeyConstraint(
            ['user_id'], ['users.id'],
            name='fk_user_events_user_id',
            ondelete='CASCADE'
        ),
        sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('user_events', schema=None) as batch_op:
        batch_op.create_index(
            batch_op.f('ix_user_events_user_id'), ['user_id'], unique=False
        )
        batch_op.create_index(
            batch_op.f('ix_user_events_created_at'), ['created_at'], unique=False
        )

    # ── admin_logs — add missing indexes ─────────────────────────────────────────
    with op.batch_alter_table('admin_logs', schema=None) as batch_op:
        batch_op.create_index(
            batch_op.f('ix_admin_logs_target_type'), ['target_type'], unique=False
        )
        batch_op.create_index(
            batch_op.f('ix_admin_logs_target_id'), ['target_id'], unique=False
        )
        batch_op.create_index(
            batch_op.f('ix_admin_logs_created_at'), ['created_at'], unique=False
        )


def downgrade():
    # ── admin_logs — remove indexes ───────────────────────────────────────────────
    with op.batch_alter_table('admin_logs', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_admin_logs_created_at'))
        batch_op.drop_index(batch_op.f('ix_admin_logs_target_id'))
        batch_op.drop_index(batch_op.f('ix_admin_logs_target_type'))

    # ── user_events ───────────────────────────────────────────────────────────────
    with op.batch_alter_table('user_events', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_user_events_created_at'))
        batch_op.drop_index(batch_op.f('ix_user_events_user_id'))
    op.drop_table('user_events')

    # ── login_events ──────────────────────────────────────────────────────────────
    with op.batch_alter_table('login_events', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_login_events_created_at'))
        batch_op.drop_index(batch_op.f('ix_login_events_user_id'))
    op.drop_table('login_events')
