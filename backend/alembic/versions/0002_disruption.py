"""Automatic incidents, weather and incident impact.

Revision ID: 0002
Revises: 0001
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OLD_TYPES = (
    "LANE_CLOSURE",
    "ROAD_BLOCKAGE",
    "DEMAND_SURGE",
    "EMERGENCY_VEHICLE",
    "SPEED_RESTRICTION",
)
NEW_TYPES = (*OLD_TYPES, "BREAKDOWN", "ACCIDENT", "RAIN")


def _type_check(values: Sequence[str]) -> None:
    name = op.f("ck_incidents_incident_type")
    op.drop_constraint(name, "incidents", type_="check")
    op.create_check_constraint(name, "incidents", sa.column("type").in_(values))


def upgrade() -> None:
    """Add the run options, the incident columns and the new incident types."""
    op.add_column(
        "simulation_runs",
        sa.Column("auto_incidents", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column(
        "simulation_runs",
        sa.Column(
            "weather",
            sa.Enum(
                "CLEAR",
                "RAIN",
                name="weather",
                native_enum=False,
                create_constraint=True,
                length=32,
            ),
            nullable=False,
            server_default="CLEAR",
        ),
    )
    op.add_column(
        "incidents",
        sa.Column("automatic", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column("incidents", sa.Column("impact", sa.JSON(), nullable=True))
    _type_check(NEW_TYPES)


def downgrade() -> None:
    """Remove them again (incidents of the new types are deleted)."""
    op.execute("DELETE FROM incidents WHERE type IN ('BREAKDOWN', 'ACCIDENT', 'RAIN')")
    _type_check(OLD_TYPES)
    op.drop_column("incidents", "impact")
    op.drop_column("incidents", "automatic")
    op.drop_column("simulation_runs", "weather")
    op.drop_column("simulation_runs", "auto_incidents")
