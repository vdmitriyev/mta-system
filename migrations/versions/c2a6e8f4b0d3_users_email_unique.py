"""unique e-mail of the users

Revision ID: c2a6e8f4b0d3
Revises: b5e1f3a7c9d2
Create Date: 2026-12-09 12:00:00.000000

Two registrations at the same time could store the same e-mail twice. The oldest user
keeps the e-mail. Each newer one is marked as deleted and gets the e-mail
duplicate-<user ID>-<e-mail>, as the admin page "Delete" does it. Its containers stay.
"""

import logging

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision = "c2a6e8f4b0d3"
down_revision = "b5e1f3a7c9d2"
branch_labels = None
depends_on = None

logger = logging.getLogger("alembic.runtime.migration")
EMAIL_LENGTH = 100


def upgrade():
    connection = op.get_bind()
    rows = connection.execute(
        sa.text("SELECT itid, email FROM users ORDER BY itid")
    ).fetchall()
    seen = set()
    for itid, email in rows:
        if email not in seen:
            seen.add(email)
            continue
        new_email = f"duplicate-{itid}-{email}"[:EMAIL_LENGTH]
        logger.warning(
            "User %s has the e-mail of an older user: marked as deleted (%s)",
            itid,
            new_email,
        )
        connection.execute(
            sa.text(
                "UPDATE users SET email = :email, deleted = 1, active = 0 "
                "WHERE itid = :itid"
            ),
            {"email": new_email, "itid": itid},
        )

    with op.batch_alter_table("users") as batch_op:
        batch_op.create_index(batch_op.f("ix_users_email"), ["email"], unique=True)


def downgrade():
    with op.batch_alter_table("users") as batch_op:
        batch_op.drop_index(batch_op.f("ix_users_email"))
