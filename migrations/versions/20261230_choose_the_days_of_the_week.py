"""choose the days of the week of a dose

The site drew the first `days_per_week` days of the week. They become the days that are taken, so
that nothing changes on the screen until the owner chooses others.

Revision: 1d9e4b7c2a50
Previous: c4e81b6f03da
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "1d9e4b7c2a50"
down_revision: str | None = "c4e81b6f03da"
branch_labels: str | None = None
depends_on: str | None = None

FROM_THE_NUMBER = """
UPDATE doses
SET weekdays = (
    '{monday,tuesday,wednesday,thursday,friday,saturday,sunday}'::varchar[]
)[1:days_per_week]
WHERE days_per_week < 7
"""


def upgrade() -> None:
    # The previous version still writes doses during a deployment, without this column. It does not
    # know which days: `days_per_week` stays for it, and the next version removes it.
    op.add_column(
        "doses",
        sa.Column(
            "weekdays",
            postgresql.ARRAY(sa.String(10)),
            server_default="{monday,tuesday,wednesday,thursday,friday,saturday,sunday}",
            nullable=False,
        ),
    )
    op.execute(FROM_THE_NUMBER)
    op.create_check_constraint(
        op.f("ck_doses_weekdays"),
        "doses",
        "cardinality(weekdays) BETWEEN 1 AND 7 AND weekdays <@ ARRAY['monday', 'tuesday',"
        " 'wednesday', 'thursday', 'friday', 'saturday', 'sunday']::varchar[]",
    )


def downgrade() -> None:
    # Only which days they are is lost: `days_per_week` always says how many.
    op.drop_column("doses", "weekdays")
