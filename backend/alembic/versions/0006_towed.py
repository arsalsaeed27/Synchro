"""Vehicles towed away after live accidents.

Revision ID: 0006
Revises: 0005
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add the count."""
    op.add_column(
        "run_summaries",
        sa.Column("vehicles_towed", sa.Integer(), nullable=False, server_default=sa.text("0")),
    )


def downgrade() -> None:
    """Remove it."""
    op.drop_column("run_summaries", "vehicles_towed")
