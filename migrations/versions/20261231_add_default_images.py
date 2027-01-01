"""let a supplement have a default image

Revision: e27d4a90c5b8
Previous: 9c52b7e1f4d6
"""

import sqlalchemy as sa
from alembic import op

revision: str = "e27d4a90c5b8"
down_revision: str | None = "9c52b7e1f4d6"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    op.add_column("supplements", sa.Column("default_image", sa.String(50), nullable=True))


def downgrade() -> None:
    op.drop_column("supplements", "default_image")
