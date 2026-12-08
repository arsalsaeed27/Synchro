"""Local rain and smog incident types.

Revision ID: 0003
Revises: 0002
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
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
)
NEW_TYPES = (*OLD_TYPES, "LOCAL_RAIN", "SMOG")


def _type_check(values: Sequence[str]) -> None:
    name = op.f("ck_incidents_incident_type")
    op.drop_constraint(name, "incidents", type_="check")
    op.create_check_constraint(name, "incidents", sa.column("type").in_(values))


def upgrade() -> None:
    """Allow the two local weather types."""
    _type_check(NEW_TYPES)


def downgrade() -> None:
    """Remove them again, with any incidents that used them."""
    op.execute("DELETE FROM incidents WHERE type IN ('LOCAL_RAIN', 'SMOG')")
    _type_check(OLD_TYPES)
