"""Start time, weather setting and run events.

Revision ID: 0004
Revises: 0003
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _setting(name: str) -> sa.Column[str]:
    return sa.Column(
        "weather_setting",
        sa.Enum(
            "CLEAR",
            "RAIN",
            "SMOG",
            "RAIN_THEN_CLEAR",
            "RANDOM",
            name=name,
            native_enum=False,
            create_constraint=True,
            length=32,
        ),
        nullable=False,
        server_default="CLEAR",
    )


def _start() -> sa.Column[str]:
    return sa.Column("start_time", sa.String(length=5), nullable=False, server_default="08:00")


def upgrade() -> None:
    """Existing scenarios and runs start at 08:00 in clear weather."""
    op.add_column("scenarios", _start())
    op.add_column("scenarios", _setting("weather_setting"))
    op.add_column("simulation_runs", _start())
    op.add_column("simulation_runs", _setting("weather_setting"))
    op.add_column("simulation_runs", sa.Column("run_length_sec", sa.Integer(), nullable=True))
    for name in ("weather_periods", "events"):
        op.add_column(
            "simulation_runs",
            sa.Column(name, sa.JSON(), nullable=False, server_default=sa.text("'[]'")),
        )


def downgrade() -> None:
    """Drop the columns again."""
    for name in ("events", "weather_periods", "run_length_sec", "weather_setting", "start_time"):
        op.drop_column("simulation_runs", name)
    for name in ("weather_setting", "start_time"):
        op.drop_column("scenarios", name)
