"""The overlap measure itself: it must see real overlaps and ignore near misses."""

from __future__ import annotations

from synchro.runtime.overlap import Body, overlapping


def car(name: str, x: float, y: float, angle: float = 0.0, kind: str = "car") -> Body:
    return Body(name, x, y, angle, kind)


def test_nose_to_tail_touching_is_not_an_overlap_but_a_bite_is() -> None:
    assert overlapping([car("a", 0, 10), car("b", 0, 5.65)]) == []  # 4.3 m car, 0.05 m clear
    assert overlapping([car("a", 0, 10), car("b", 0, 6.0)])  # b's nose 0.3 m inside a's tail


def test_side_by_side_lanes_do_not_overlap_but_crossing_cars_do() -> None:
    assert overlapping([car("a", 0, 10), car("b", 3.2, 10)]) == []
    crossing = overlapping([car("a", 0, 10), car("b", 3, 7, angle=90)])
    assert crossing and crossing[0][2] > 0.5


def test_a_long_bus_is_measured_by_its_drawn_length() -> None:
    assert overlapping([car("bus", 0, 10, kind="bus"), car("c", 0, -0.5)]) == []
    assert overlapping([car("bus", 0, 10, kind="bus"), car("c", 0, 1.0)])
