"""add bank_category_accounts table (multi-account per brand)

Revision ID: f6a7b8c9d0e1
Revises: e5f6a7b8c9d0
Create Date: 2026-05-18

"""
import uuid
from datetime import datetime
from alembic import op
import sqlalchemy as sa


revision = 'f6a7b8c9d0e1'
down_revision = 'e5f6a7b8c9d0'
branch_labels = None
depends_on = None


def upgrade():
    # 1. Create the new bank_category_accounts table
    op.create_table(
        'bank_category_accounts',
        sa.Column('id', sa.String(36), nullable=False),
        sa.Column('bank_category_id', sa.String(36), nullable=False),
        sa.Column('label', sa.String(100), nullable=True),
        sa.Column('account_name', sa.String(200), nullable=False),
        sa.Column('email', sa.String(200), nullable=True),
        sa.Column('tag', sa.String(100), nullable=True),
        sa.Column('qr_code_url', sa.String(500), nullable=True),
        sa.Column('is_active', sa.Boolean(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            ['bank_category_id'],
            ['bank_categories.id'],
            ondelete='CASCADE'
        ),
        sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('bank_category_accounts', schema=None) as batch_op:
        batch_op.create_index(
            'ix_bank_category_accounts_bank_category_id',
            ['bank_category_id'],
            unique=False
        )

    # 2. Migrate existing single-account data from bank_categories into the new table
    conn = op.get_bind()
    existing = conn.execute(
        sa.text(
            "SELECT id, account_name, email, tag, qr_code_url "
            "FROM bank_categories"
        )
    ).fetchall()

    now = datetime.utcnow().isoformat()
    for row in existing:
        cat_id = row[0]
        account_name = row[1] or "Main Account"
        email = row[2]
        tag = row[3]
        qr_code_url = row[4]

        conn.execute(
            sa.text(
                "INSERT INTO bank_category_accounts "
                "(id, bank_category_id, label, account_name, email, tag, "
                "qr_code_url, is_active, created_at) "
                "VALUES (:id, :cat_id, :label, :account_name, :email, :tag, "
                ":qr_code_url, :is_active, :created_at)"
            ),
            {
                "id": str(uuid.uuid4()),
                "cat_id": cat_id,
                "label": None,
                "account_name": account_name,
                "email": email,
                "tag": tag,
                "qr_code_url": qr_code_url,
                "is_active": True,
                "created_at": now,
            }
        )

    # 3. Drop the now-redundant columns from bank_categories
    # batch_alter_table is required for SQLite compatibility
    with op.batch_alter_table('bank_categories', schema=None) as batch_op:
        batch_op.drop_column('account_name')
        batch_op.drop_column('email')
        batch_op.drop_column('tag')
        batch_op.drop_column('qr_code_url')


def downgrade():
    # Re-add columns to bank_categories (as nullable — data is gone)
    with op.batch_alter_table('bank_categories', schema=None) as batch_op:
        batch_op.add_column(sa.Column('qr_code_url', sa.String(500), nullable=True))
        batch_op.add_column(sa.Column('tag', sa.String(100), nullable=True))
        batch_op.add_column(sa.Column('email', sa.String(200), nullable=True))
        batch_op.add_column(sa.Column('account_name', sa.String(200), nullable=True))

    # Drop the accounts table
    with op.batch_alter_table('bank_category_accounts', schema=None) as batch_op:
        batch_op.drop_index('ix_bank_category_accounts_bank_category_id')

    op.drop_table('bank_category_accounts')
