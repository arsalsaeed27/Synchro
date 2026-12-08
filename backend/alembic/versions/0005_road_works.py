"""Road works and the vehicle counts of a run.

Revision ID: 0005
Revises: 0004
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OLD_TYPES = (
    "LANE_CLOSURE",
    "ROAD_BLOCKAGE",
    "DEMAND_SURGE",
    "EMERGENCY_VEHICLE",
    "SPEED_RESTRICTION",
    "BREAKDOWN",
    "ACCIDENT",
    "RAIN",
    "LOCAL_RAIN",
    "SMOG",
)
NEW_TYPES = (*OLD_TYPES, "ROAD_WORKS")


def _type_check(values: Sequence[str]) -> None:
    name = op.f("ck_incidents_incident_type")
    op.drop_constraint(name, "incidents", type_="check")
    op.create_check_constraint(name, "incidents", sa.column("type").in_(values))


def upgrade() -> None:
    """Allow ROAD_WORKS and store how many vehicles entered and stayed."""
    _type_check(NEW_TYPES)
    for name in ("vehicles_entered", "vehicles_on_map"):
        op.add_column(
            "run_summaries",
            sa.Column(name, sa.Integer(), nullable=False, server_default=sa.text("0")),
        )


def downgrade() -> None:
    """Remove them again (road works become old-style closures)."""
    for name in ("vehicles_on_map", "vehicles_entered"):
        op.drop_column("run_summaries", name)
    op.execute("UPDATE incidents SET type = 'ROAD_BLOCKAGE' WHERE type = 'ROAD_WORKS'")
    _type_check(OLD_TYPES)
