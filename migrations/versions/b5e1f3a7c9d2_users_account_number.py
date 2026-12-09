"""unique account number of the users

Revision ID: b5e1f3a7c9d2
Revises: a3d9e5c7b1f2
Create Date: 2026-12-09 10:00:00.000000

The number was only in the internal e-mail (bicourse_user_07@...). The migration copies
it into the new column. If two users already share a number, the older user keeps it.
"""

import logging

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision = "b5e1f3a7c9d2"
down_revision = "a3d9e5c7b1f2"
branch_labels = None
depends_on = None

logger = logging.getLogger("alembic.runtime.migration")


def number_of(internal_email: str | None) -> int | None:
    suffix = (internal_email or "").split("@")[0].rsplit("_", 1)[-1]
    return int(suffix) if suffix.isdigit() else None


def upgrade():
    with op.batch_alter_table("users") as batch_op:
        batch_op.add_column(sa.Column("account_number", sa.Integer(), nullable=True))

    connection = op.get_bind()
    rows = connection.execute(
        sa.text("SELECT itid, internal_email FROM users ORDER BY itid")
    ).fetchall()
    taken = set()
    for itid, internal_email in rows:
        number = number_of(internal_email)
        if number is None:
            continue
        if number in taken:
            logger.warning(
                "User %s has the account number %s of an older user", itid, number
            )
            continue
        taken.add(number)
        connection.execute(
            sa.text("UPDATE users SET account_number = :number WHERE itid = :itid"),
            {"number": number, "itid": itid},
        )

    with op.batch_alter_table("users") as batch_op:
        batch_op.create_index(
            batch_op.f("ix_users_account_number"), ["account_number"], unique=True
        )


def downgrade():
    with op.batch_alter_table("users") as batch_op:
        batch_op.drop_index(batch_op.f("ix_users_account_number"))
        batch_op.drop_column("account_number")
