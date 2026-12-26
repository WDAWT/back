"""add feedback and e-mail links

Revision: 3f0a1c7be942
Previous: 81c1f0a62d3e
"""

import sqlalchemy as sa
from alembic import op

revision: str = "3f0a1c7be942"
down_revision: str | None = "81c1f0a62d3e"
branch_labels: str | None = None
depends_on: str | None = None

MOMENT = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.add_column("users", sa.Column("email_verified_at", MOMENT, nullable=True))

    op.create_table(
        "email_links",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("purpose", sa.String(20), nullable=False),
        sa.Column("token_hash", sa.String(64), nullable=False),
        sa.Column("expires_at", MOMENT, nullable=False),
        sa.Column("revoked_at", MOMENT, nullable=True),
        sa.Column("created_at", MOMENT, nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_email_links")),
        sa.UniqueConstraint("token_hash", name=op.f("uq_email_links_token_hash")),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_email_links_user_id_users"), ondelete="CASCADE"
        ),
        sa.CheckConstraint(
            "purpose IN ('password_reset', 'email_verification')",
            name=op.f("ck_email_links_purpose"),
        ),
    )
    op.create_index(op.f("ix_email_links_user_id"), "email_links", ["user_id"])

    op.create_table(
        "daily_emails",
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("sent", sa.SmallInteger(), nullable=False),
        sa.PrimaryKeyConstraint("day", name=op.f("pk_daily_emails")),
        sa.CheckConstraint("sent >= 1", name=op.f("ck_daily_emails_sent_positive")),
    )

    op.create_table(
        "feedback_posts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("author_id", sa.Uuid(), nullable=True),
        sa.Column("category", sa.String(20), nullable=False),
        sa.Column("title", sa.String(100), nullable=False),
        sa.Column("description", sa.String(2000), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("decline_reason", sa.String(500), nullable=True),
        sa.Column("created_at", MOMENT, nullable=False),
        sa.Column("updated_at", MOMENT, nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_feedback_posts")),
        sa.ForeignKeyConstraint(
            ["author_id"],
            ["users.id"],
            name=op.f("fk_feedback_posts_author_id_users"),
            ondelete="SET NULL",
        ),
        sa.CheckConstraint("category IN ('idea', 'bug')", name=op.f("ck_feedback_posts_category")),
        sa.CheckConstraint("title <> ''", name=op.f("ck_feedback_posts_title_not_empty")),
        sa.CheckConstraint(
            "description <> ''", name=op.f("ck_feedback_posts_description_not_empty")
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'in_progress', 'done', 'declined')",
            name=op.f("ck_feedback_posts_status"),
        ),
        sa.CheckConstraint(
            "decline_reason IS NULL OR status = 'declined'",
            name=op.f("ck_feedback_posts_decline_reason"),
        ),
    )
    op.create_index(op.f("ix_feedback_posts_author_id"), "feedback_posts", ["author_id"])

    op.create_table(
        "feedback_votes",
        sa.Column("post_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", MOMENT, nullable=False),
        sa.PrimaryKeyConstraint("post_id", "user_id", name=op.f("pk_feedback_votes")),
        sa.ForeignKeyConstraint(
            ["post_id"],
            ["feedback_posts.id"],
            name=op.f("fk_feedback_votes_post_id_feedback_posts"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_feedback_votes_user_id_users"),
            ondelete="CASCADE",
        ),
    )
    op.create_index(op.f("ix_feedback_votes_user_id"), "feedback_votes", ["user_id"])


def downgrade() -> None:
    op.drop_table("feedback_votes")
    op.drop_table("feedback_posts")
    op.drop_table("daily_emails")
    op.drop_table("email_links")
    op.drop_column("users", "email_verified_at")
