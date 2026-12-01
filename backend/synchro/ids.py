"""Distinct identifier types so that, e.g., a RunId can never be passed where a ScenarioId is expected.

``NewType`` costs nothing at run time (the values are plain ``int``/``str``) but mypy treats each id as
its own type and rejects mixing them.
"""

from typing import NewType

# SC: type compatibility — NewType ids are name-compatible only with themselves under mypy,
# although structurally they are all ints (Java has no direct equivalent; closest is a wrapper class).

# Database primary keys
UserId = NewType("UserId", int)
NetworkId = NewType("NetworkId", int)
JunctionId = NewType("JunctionId", int)
RoadLinkId = NewType("RoadLinkId", int)
ApproachId = NewType("ApproachId", int)
DetectorId = NewType("DetectorId", int)
SignalPlanId = NewType("SignalPlanId", int)
SignalPhaseId = NewType("SignalPhaseId", int)
ScenarioId = NewType("ScenarioId", int)
RunId = NewType("RunId", int)
IncidentId = NewType("IncidentId", int)
ComparisonId = NewType("ComparisonId", int)

# SUMO object ids (strings inside the .net.xml)
TlsId = NewType("TlsId", str)
EdgeId = NewType("EdgeId", str)
LaneId = NewType("LaneId", str)
VehicleId = NewType("VehicleId", str)
