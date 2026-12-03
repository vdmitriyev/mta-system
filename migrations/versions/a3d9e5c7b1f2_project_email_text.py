"""projects: the edited e-mail with the task (subject and text)

Revision ID: a3d9e5c7b1f2
Revises: f1c6b8e3d2a5
Create Date: 2026-12-04 10:00:00.000000

"""

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision = "a3d9e5c7b1f2"
down_revision = "f1c6b8e3d2a5"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("projects") as batch_op:
        batch_op.add_column(
            sa.Column("email_subject", sa.String(length=200), nullable=True)
        )
        batch_op.add_column(sa.Column("email_body", sa.Text(), nullable=True))


def downgrade():
    with op.batch_alter_table("projects") as batch_op:
        batch_op.drop_column("email_body")
        batch_op.drop_column("email_subject")
