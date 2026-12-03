"""projects: applications, task pool, assignments and repository links

Revision ID: f1c6b8e3d2a5
Revises: e8b4c2f7a1d6
Create Date: 2026-12-03 10:00:00.000000

"""

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision = "f1c6b8e3d2a5"
down_revision = "e8b4c2f7a1d6"
branch_labels = None
depends_on = None


def _now(name: str) -> sa.Column:
    return sa.Column(
        name,
        sa.DateTime(),
        server_default=sa.text("(CURRENT_TIMESTAMP)"),
        nullable=True,
    )


def _index(table: str, column: str) -> None:
    with op.batch_alter_table(table) as batch_op:
        batch_op.create_index(
            batch_op.f(f"ix_{table}_{column}"), [column], unique=False
        )


def upgrade():
    op.create_table(
        "projects",
        sa.Column("itid", sa.Integer(), nullable=False),
        sa.Column("code", sa.String(length=20), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("application_deadline", sa.DateTime(), nullable=True),
        sa.Column("submission_deadline", sa.DateTime(), nullable=True),
        sa.Column("visible", sa.Boolean(), nullable=False),
        sa.Column("sort_order", sa.Integer(), nullable=False),
        _now("created_at"),
        _now("updated_at"),
        sa.PrimaryKeyConstraint("itid"),
        sa.UniqueConstraint("code"),
    )

    op.create_table(
        "project_milestones",
        sa.Column("itid", sa.Integer(), nullable=False),
        sa.Column("project_id", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("due_at", sa.DateTime(), nullable=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("sort_order", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["project_id"], ["projects.itid"]),
        sa.PrimaryKeyConstraint("itid"),
    )
    _index("project_milestones", "project_id")

    op.create_table(
        "project_tasks",
        sa.Column("itid", sa.Integer(), nullable=False),
        sa.Column("project_id", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("original_name", sa.String(length=255), nullable=False),
        sa.Column("stored_name", sa.String(length=255), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("content_type", sa.String(length=100), nullable=False),
        sa.Column("archived", sa.Boolean(), nullable=False),
        _now("created_at"),
        _now("updated_at"),
        sa.ForeignKeyConstraint(["project_id"], ["projects.itid"]),
        sa.PrimaryKeyConstraint("itid"),
    )
    _index("project_tasks", "project_id")

    op.create_table(
        "project_applications",
        sa.Column("itid", sa.Integer(), nullable=False),
        sa.Column("project_id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False),
        _now("created_at"),
        _now("updated_at"),
        sa.ForeignKeyConstraint(["project_id"], ["projects.itid"]),
        sa.ForeignKeyConstraint(["user_id"], ["users.itid"]),
        sa.PrimaryKeyConstraint("itid"),
        sa.UniqueConstraint("project_id", "user_id"),
    )
    _index("project_applications", "user_id")

    op.create_table(
        "project_assignments",
        sa.Column("itid", sa.Integer(), nullable=False),
        sa.Column("project_id", sa.Integer(), nullable=False),
        sa.Column("task_id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("assigned_by", sa.Integer(), nullable=True),
        _now("assigned_at"),
        sa.Column("withdrawn_at", sa.DateTime(), nullable=True),
        sa.Column("withdrawn_by", sa.Integer(), nullable=True),
        sa.Column("withdraw_comment", sa.Text(), nullable=True),
        sa.Column("emailed_at", sa.DateTime(), nullable=True),
        sa.Column("email_status", sa.String(length=10), nullable=True),
        sa.Column("email_error", sa.String(length=300), nullable=True),
        sa.ForeignKeyConstraint(["project_id"], ["projects.itid"]),
        sa.ForeignKeyConstraint(["task_id"], ["project_tasks.itid"]),
        sa.ForeignKeyConstraint(["user_id"], ["users.itid"]),
        sa.PrimaryKeyConstraint("itid"),
    )
    _index("project_assignments", "project_id")
    _index("project_assignments", "user_id")

    op.create_table(
        "project_repo_links",
        sa.Column("itid", sa.Integer(), nullable=False),
        sa.Column("assignment_id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("url", sa.String(length=300), nullable=False),
        _now("created_at"),
        sa.ForeignKeyConstraint(["assignment_id"], ["project_assignments.itid"]),
        sa.ForeignKeyConstraint(["user_id"], ["users.itid"]),
        sa.PrimaryKeyConstraint("itid"),
    )
    _index("project_repo_links", "assignment_id")


def downgrade():
    for table in (
        "project_repo_links",
        "project_assignments",
        "project_applications",
        "project_tasks",
        "project_milestones",
        "projects",
    ):
        op.drop_table(table)
