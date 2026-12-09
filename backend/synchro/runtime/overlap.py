"""Do two vehicles overlap on screen? Oriented rectangles, as the 3D view draws them.

A vehicle is a rectangle: its position is the middle of the front bumper, its heading is degrees
clockwise from north, and its body extends backwards. Two vehicles overlap when their rectangles
share more than ``TOLERANCE_M`` of depth (touching is not overlapping).
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Final

TOLERANCE_M: Final = 0.05
# (length, width) in metres as the 3D view draws each type (frontend/src/map/palette.ts)
DRAWN_SIZE: Final[Mapping[str, tuple[float, float]]] = {
    "car": (4.3, 1.8),
    "motorcycle": (1.9, 0.8),
    "rickshaw": (2.7, 1.4),
    "wagon": (4.6, 1.9),
    "bus": (10.0, 2.5),
    "truck": (8.0, 2.4),
    "ambulance": (5.0, 2.2),
    "breakdown": (4.3, 1.8),
    "wreck": (4.3, 1.8),
    "works": (4.3, 1.8),
}


@dataclass(frozen=True, slots=True)
class Body:
    """One vehicle's rectangle."""

    ident: str
    x: float
    y: float
    angle: float
    kind: str

    def corners(self) -> list[tuple[float, float]]:
        """The four corners, front-left first."""
        length, width = DRAWN_SIZE.get(self.kind, DRAWN_SIZE["car"])
        radians = math.radians(self.angle)
        ahead = (math.sin(radians), math.cos(radians))
        side = (ahead[1], -ahead[0])
        back = (self.x - ahead[0] * length, self.y - ahead[1] * length)
        h = width / 2
        return [
            (self.x + side[0] * h, self.y + side[1] * h),
            (self.x - side[0] * h, self.y - side[1] * h),
            (back[0] - side[0] * h, back[1] - side[1] * h),
            (back[0] + side[0] * h, back[1] + side[1] * h),
        ]


def _axes(corners: list[tuple[float, float]]) -> list[tuple[float, float]]:
    axes = []
    for i in range(2):
        (x0, y0), (x1, y1) = corners[i], corners[i + 1]
        axes.append((y1 - y0, x0 - x1))
    return axes


def depth(a: Body, b: Body) -> float:
    """How far two rectangles reach into each other (0 when apart or just touching)."""
    ca, cb = a.corners(), b.corners()
    smallest = math.inf
    for ax, ay in _axes(ca) + _axes(cb):
        norm = math.hypot(ax, ay)
        if norm == 0:
            continue
        pa = [(x * ax + y * ay) / norm for x, y in ca]
        pb = [(x * ax + y * ay) / norm for x, y in cb]
        reach = min(max(pa), max(pb)) - max(min(pa), min(pb))
        if reach <= 0:
            return 0.0
        smallest = min(smallest, reach)
    return smallest


def overlapping(bodies: Iterable[Body], cell: float = 12.0) -> list[tuple[str, str, float]]:
    """Every pair of bodies that overlap, with the depth; a grid keeps it quick."""
    grid: dict[tuple[int, int], list[Body]] = {}
    for body in bodies:
        grid.setdefault((int(body.x // cell), int(body.y // cell)), []).append(body)
    found = []
    for (gx, gy), here in grid.items():
        near = [
            b for dx in (-1, 0, 1) for dy in (-1, 0, 1) for b in grid.get((gx + dx, gy + dy), [])
        ]
        for a in here:
            for b in near:
                if a.ident < b.ident:
                    d = depth(a, b)
                    if d > TOLERANCE_M:
                        found.append((a.ident, b.ident, round(d, 2)))
    return found
