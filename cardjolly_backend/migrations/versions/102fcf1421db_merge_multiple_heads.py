"""merge multiple heads

Revision ID: 102fcf1421db
Revises: c9d8e7f6a5b4, f2e3d4c5b6a7
Create Date: 2026-05-15 13:51:15.093319

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '102fcf1421db'
down_revision = ('c9d8e7f6a5b4', 'f2e3d4c5b6a7')
branch_labels = None
depends_on = None


def upgrade():
    pass


def downgrade():
    pass
