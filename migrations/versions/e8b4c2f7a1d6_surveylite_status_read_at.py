"""surveylite: time of the last read of the survey status

Revision ID: e8b4c2f7a1d6
Revises: a7c3e9f2b5d1
Create Date: 2026-11-30 10:00:00.000000

"""

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision = "e8b4c2f7a1d6"
down_revision = "a7c3e9f2b5d1"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("surveylite_service") as batch_op:
        batch_op.add_column(sa.Column("status_read_at", sa.DateTime(), nullable=True))


def downgrade():
    with op.batch_alter_table("surveylite_service") as batch_op:
        batch_op.drop_column("status_read_at")
