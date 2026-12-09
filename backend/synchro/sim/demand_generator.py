"""DemandGenerator: builds the route file of a scenario (SIMULATION.md §3).

1. Trips are generated in Python from the preset's per-approach rates (veh/h) as a Poisson process,
   with destinations from turning shares and vehicle types from ``Scenario.vehicle_mix``. Every random
   stream is seeded from ``random_seed`` (one stream per origin), so the same inputs give the same
   trips. Wagons are routed along the main road through a wagon busStop and stop 20–40 s there;
   SCHOOL_DISMISSAL adds the school-road surge and pedestrians at the school crossing.
2. ``duarouter --seed`` turns the trips into routes. Its header comment (timestamp + absolute paths)
   and the vType copies it writes are stripped, so identical inputs give byte-identical route files
   and ``vtypes.add.xml`` stays the single source of vehicle types.

Note: trips are not generated with randomTrips.py because it cannot give each approach its own rate
or the main road its through share (docs/design-changes.md).
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import random
import re
import subprocess
import xml.etree.ElementTree as ET
from collections.abc import Iterator
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Final

from synchro.config import Settings
from synchro.demand_profile import (
    DEFAULT_START,
    PARKED_PREFIX,
    PLACE_DAY,
    PLACE_SHARE,
    PLACE_WINDOWS,
    minutes,
    multiplier_at,
    within,
)
from synchro.domain.enums import DemandType
from synchro.domain.network_spec import DemandRole, NetworkSpec, PlaceSpec, TurnPlan, load_network
from synchro.domain.value_objects import DEFAULT_VEHICLE_MIX, ScenarioSpec
from synchro.errors import SimulationError, SumoStartError

log = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class DemandRates:
    """Vehicles per hour per approach for one preset."""

    main_eb: float  # main road, travelling east (towards Faizabad)
    main_wb: float  # main road, travelling west (towards Saddar)
    side: float  # each side-road approach
    school_surge: float = 0.0  # school-road approach during the dismissal window (total)
    pedestrians: float = 0.0  # persons per hour at the school crossing during the window


PRESETS: Final[dict[DemandType, DemandRates]] = {
    DemandType.ROUTINE: DemandRates(main_eb=500, main_wb=500, side=200),
    DemandType.RUSH_HOUR: DemandRates(main_eb=700, main_wb=1100, side=300),
    DemandType.SCHOOL_DISMISSAL: DemandRates(
        main_eb=500, main_wb=500, side=200, school_surge=600, pedestrians=400
    ),
    DemandType.UNEVEN: DemandRates(main_eb=300, main_wb=1200, side=150),
}
SCHOOL_WINDOW_SEC: Final = 900
SCHOOL_WINDOW_START: Final = 0.25  # fraction of the duration
MAIN_THROUGH_SHARE: Final = 0.7  # main-road vehicles that stay on the main road to its far end
WAGON_DWELL_SEC: Final = (20, 40)
PARKABLE: Final = ("car", "motorcycle", "rickshaw", "wagon")
HARD_TURN_WEIGHT: Final = 0.08  # places or exits that need a right turn or U-turn
KERB_MARGIN_MIN: Final = 5  # "just before" and "just after" a window
KERB_BATCHES: Final = 2  # per five minutes
KERB_CARS: Final = (2, 4)
KERB_WAIT_SEC: Final = (20, 60)
_HEADER = re.compile(r"<!--.*?-->\s*", re.DOTALL)
_VTYPE = re.compile(r"^[ \t]*<vType\b[^>]*/>[ \t]*\r?\n", re.MULTILINE)


@dataclass(frozen=True, slots=True)
class _Trip:
    depart: float
    origin: str
    sink: str
    vtype: str
    stop: tuple[str, int] | None = None
    route: tuple[str, ...] = ()  # fixed by turn choice; empty: duarouter finds the way
    depart_pos: float | None = None  # leaving a place
    vid: str = ""  # a fixed id, for parked cars


@dataclass(frozen=True, slots=True)
class _Walk:
    depart: float
    from_edge: str
    to_edge: str
    from_pos: float
    to_pos: float


class DemandGenerator:
    """Creates ``<runs_dir>/<network>/<preset>_s<seed>_d<duration>_<mix>.rou.xml``."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def generate_routes(self, scenario: ScenarioSpec) -> Path:
        """Generate (or regenerate, identically) the route file for ``scenario``."""
        network = load_network(self._settings.networks_dir, scenario.network)
        out_dir = self._settings.runs_dir / network.name
        out_dir.mkdir(parents=True, exist_ok=True)
        stem = f"{scenario.demand_type.value.lower()}_s{scenario.random_seed}_d{scenario.duration_sec}_{mix_tag(scenario)}"
        if scenario.start_min != minutes(DEFAULT_START):
            stem += f"_t{scenario.start_min}"
        trips = out_dir / f"{stem}.trips.xml"
        routes = out_dir / f"{stem}.rou.xml"
        trips.write_text(build_trips_xml(scenario, network), encoding="utf-8", newline="\n")
        self._route(network, trips, routes, scenario.random_seed)
        log.info("routes for %s written to %s", scenario.name, routes)
        return routes

    def _route(self, network: NetworkSpec, trips: Path, routes: Path, seed: int) -> None:
        additional = [
            network.vtypes_file,
            *(f for f in network.additional_files if "stops" in f.name),
        ]
        cmd = [
            str(self._settings.sumo_binary("duarouter")),
            "--net-file", str(network.net_file),
            "--route-files", str(trips),
            "--additional-files", ",".join(str(p) for p in additional),
            "--output-file", str(routes),
            "--alternatives-output", os.devnull,
            "--seed", str(seed),
            "--no-step-log", "true",
        ]  # fmt: skip
        try:
            result = subprocess.run(cmd, capture_output=True, text=True, check=False)
        except OSError as e:
            raise SumoStartError(f"duarouter could not be started: {e}") from e
        output = (result.stdout + result.stderr).strip()
        if result.returncode != 0 or "Error" in output:
            raise SimulationError(f"duarouter failed for {trips.name}:\n{output}")
        if "Warning" in output:
            log.warning("duarouter warnings for %s:\n%s", trips.name, output)
        text = routes.read_text(encoding="utf-8")
        text = _VTYPE.sub("", _HEADER.sub("", text, count=1))
        routes.write_text(text, encoding="utf-8", newline="\n")


def mix_tag(scenario: ScenarioSpec) -> str:
    """Short stable hash of the vehicle mix (part of the route file name)."""
    payload = json.dumps(sorted(scenario.vehicle_mix.items()), separators=(",", ":"))
    return hashlib.sha1(payload.encode()).hexdigest()[:8]


def build_trips_xml(scenario: ScenarioSpec, network: NetworkSpec) -> str:
    """Deterministic trips + pedestrian walks for duarouter (pure function of its inputs)."""
    rates = PRESETS[scenario.demand_type]
    duration = scenario.duration_sec
    window_start = SCHOOL_WINDOW_START * duration
    window_end = min(duration, window_start + SCHOOL_WINDOW_SEC)
    types = list(DEFAULT_VEHICLE_MIX)
    shares = [scenario.vehicle_mix.get(t, 0.0) for t in types]

    trips: list[_Trip] = []
    for origin in sorted(network.origins, key=lambda o: o.edge):
        rng = random.Random(f"{scenario.random_seed}/trips/{origin.edge}")
        sinks, weights = _destinations(origin, network.sinks)
        rate = _rate(origin, rates, network.side_demand_scale) * network.demand_scale
        departs = list(_poisson(rng, rate, 0.0, duration))
        # its own stream, so turn choice never disturbs departure times or the vehicle mix
        turn_rng = random.Random(f"{scenario.random_seed}/turns/{origin.edge}")
        if origin.role == "school" and rates.school_surge > rate:
            surge_rng = random.Random(f"{scenario.random_seed}/surge/{origin.edge}")
            departs += _poisson(surge_rng, rates.school_surge - rate, window_start, window_end)
        # SC: seeded thinning — arrivals are drawn at the full rate and some are dropped when
        # the hour is quieter; at full demand nothing is drawn, so results are unchanged.
        profile_rng = random.Random(f"{scenario.random_seed}/profile/{origin.edge}")
        place_rng = random.Random(f"{scenario.random_seed}/places/{origin.edge}")
        for depart in sorted(departs):
            share = multiplier_at(scenario.start_min + depart / 60)
            if share < 1.0 and profile_rng.random() >= share:
                continue
            sink = rng.choices(sinks, weights)[0]
            vtype = rng.choices(types, shares)[0]
            stop = None
            if vtype == "wagon" and network.wagon_stops:
                ws = rng.choice(network.wagon_stops)
                trips.append(
                    _Trip(
                        depart,
                        ws.route_from,
                        ws.route_to,
                        vtype,
                        (ws.id, rng.randint(*WAGON_DWELL_SEC)),
                    )
                )
                continue
            visit = place_trip(place_rng, scenario.start_min + depart / 60, origin, network)
            # buses and trucks are longer than a parking space: they never turn in
            if visit is not None and vtype in PARKABLE:
                trips.append(replace(visit, depart=depart, vtype=vtype))
                continue
            if network.turns is not None:
                route = turn_route(turn_rng, origin.edge, network.turns)
                trips.append(_Trip(depart, origin.edge, route[-1], vtype, stop, route))
                continue
            trips.append(_Trip(depart, origin.edge, sink.edge, vtype, stop))

    trips += kerbside_stops(scenario, network)
    trips += parked_cars(scenario, network)

    walks: list[_Walk] = []
    walk = network.school_walk
    if walk is not None and rates.pedestrians > 0:
        rng = random.Random(f"{scenario.random_seed}/pedestrians")
        for k, depart in enumerate(_poisson(rng, rates.pedestrians, window_start, window_end)):
            if k % 2 == 0:
                walks.append(
                    _Walk(depart, walk.from_edge, walk.to_edge, walk.from_pos, walk.to_pos)
                )
            else:
                walks.append(
                    _Walk(depart, walk.to_edge, walk.from_edge, walk.to_pos, walk.from_pos)
                )

    root = ET.Element("routes")
    items: list[tuple[float, int, _Trip | _Walk]] = [(t.depart, 0, t) for t in trips]
    items += [(w.depart, 1, w) for w in walks]
    items.sort(key=lambda item: (item[0], item[1]))
    n_veh = n_ped = 0
    for depart, _, item in items:
        if isinstance(item, _Trip):
            n_veh += 0 if item.vid else 1
            ends = {} if item.route else {"from": item.origin, "to": item.sink}
            el = ET.SubElement(
                root,
                "vehicle" if item.route else "trip",
                id=item.vid or f"veh{n_veh:05d}",
                type=item.vtype,
                depart=f"{depart:.2f}",
                departLane="best",
                departSpeed="max",
                attrib=ends,
            )
            if item.vid:
                el.set("departPos", "stop")  # appears already parked
                el.set("departSpeed", "0")
            if item.depart_pos is not None:
                el.set("departPos", f"{item.depart_pos:.2f}")

            if item.route:
                ET.SubElement(el, "route", edges=" ".join(item.route))
            if item.stop is not None:
                where = "parkingArea" if item.stop[0].startswith("place_") else "busStop"
                ET.SubElement(el, "stop", {where: item.stop[0], "duration": str(item.stop[1])})
        else:
            n_ped += 1
            person = ET.SubElement(
                root,
                "person",
                id=f"ped{n_ped:04d}",
                depart=f"{depart:.2f}",
                departPos=f"{item.from_pos:.2f}",
            )
            ET.SubElement(
                person,
                "walk",
                arrivalPos=f"{item.to_pos:.2f}",
                attrib={"from": item.from_edge, "to": item.to_edge},
            )
    ET.indent(root, space="    ")
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="unicode") + "\n"


def turn_route(rng: random.Random, origin: str, plan: TurnPlan) -> tuple[str, ...]:
    """Walk from ``origin`` to the edge of the map, drawing a movement at every decision edge.

    Shares are re-normalised over the movements that exist there. At most one U-turn per vehicle,
    which also guarantees the walk ends.
    """
    route = [origin]
    turned_back = False
    while moves := plan.movements.get(route[-1]):
        options = [m for m in sorted(moves) if not (turned_back and m == "u_turn")]
        if route[-1] in plan.decision_edges:
            move = rng.choices(options, [plan.shares.of(m) for m in options])[0]
        else:
            move = "straight" if "straight" in options else options[0]
        turned_back = turned_back or move == "u_turn"
        route.append(moves[move])
    return tuple(route)


def place_trip(
    rng: random.Random, minute: float, origin: DemandRole, network: NetworkSpec
) -> _Trip | None:
    """During a place's window, usually turn a trip into one to (or from) such a place."""
    for kind, (arrivals, departures) in PLACE_WINDOWS.items():
        arriving = within(minute, *arrivals)
        if not arriving and not within(minute, *departures):
            continue
        places = [p for p in network.places if p.type == kind]
        if not places or rng.random() >= PLACE_SHARE:
            return None
        if arriving:
            # not onto the road the vehicle came in on: that would be a U-turn
            options = [p for p in places if p.depart_edge != origin.edge]
            easy = easy_destinations(network, origin.edge)
            weights = [1.0 if p.edge in easy else HARD_TURN_WEIGHT for p in options]
            place = rng.choices(options, weights)[0]
            # turn in, park, then drive on along the same road and off the map
            dwell = rng.randint(*KERB_WAIT_SEC)
            return _Trip(0, origin.edge, place.edge, "", stop=(place.id, dwell))
        place = rng.choice(places)
        sinks = [s.edge for s in network.sinks if s.edge != place.edge]
        easy = easy_destinations(network, place.depart_edge)
        weights = [1.0 if s in easy else HARD_TURN_WEIGHT for s in sinks]
        return _Trip(0, place.depart_edge, rng.choices(sinks, weights)[0], "", depart_pos=10.0)
    return None


def easy_destinations(network: NetworkSpec, origin: str) -> frozenset[str]:
    """Roads reachable by going straight or turning left only.

    People mostly choose such places: right turns cross traffic and the town's turn pockets are
    short, so sending a whole rush hour through them locks the junctions up.
    """
    if network.turns is None:
        return frozenset()
    seen: set[str] = set()
    stack = [origin]
    while stack:
        edge = stack.pop()
        for move, following in network.turns.movements.get(edge, {}).items():
            if move in ("straight", "left") and following not in seen:
                seen.add(following)
                stack.append(following)
    return frozenset(seen)


def _parked(place: PlaceSpec, name: str, depart: int, until: int) -> _Trip:
    return _Trip(
        depart,
        place.edge,
        place.edge,
        "car",
        stop=(place.id, until - depart),
        route=(place.edge,),
        vid=f"{PARKED_PREFIX}{place.id}_{name}",
    )


def parked_cars(scenario: ScenarioSpec, network: NetworkSpec) -> list[_Trip]:
    """Cars standing in each car park: some for good, some for the school or office day.

    They start in their space (SUMO gives each its own, so none overlaps) and day cars drive off
    when the day ends.
    """
    trips: list[_Trip] = []
    length = scenario.duration_sec
    for place in network.places:
        trips += [_parked(place, f"p{i}", 0, 100_000) for i in range(place.permanent)]
        first, last = (minutes(clock) for clock in PLACE_DAY[place.type])
        arrive = (first - scenario.start_min) * 60
        leave = (last - scenario.start_min) * 60
        if leave > 0 and arrive < length:
            trips += [_parked(place, f"d{i}", max(0, arrive), leave) for i in range(place.day)]
    return trips


def kerbside_stops(scenario: ScenarioSpec, network: NetworkSpec) -> list[_Trip]:
    """Cars that pull up in the lane outside each place just before and just after its windows.

    Each batch is 2 to 4 cars, each waiting 20 to 60 s before driving on. SUMO treats them as any
    vehicle, so the queue behind them is real.
    """
    trips: list[_Trip] = []
    for place in network.places:
        rng = random.Random(f"{scenario.random_seed}/kerb/{place.id}")
        ways_in = [o.edge for o in network.origins if o.edge != place.depart_edge]
        for window in PLACE_WINDOWS[place.type]:
            start, end = (minutes(clock) for clock in window)
            for first, last in ((start - KERB_MARGIN_MIN, start), (end, end + KERB_MARGIN_MIN)):
                for batch in range(KERB_BATCHES):
                    slot = (last - first) / KERB_BATCHES
                    minute = first + slot * batch + rng.uniform(0, slot * 0.6)
                    at = (minute - scenario.start_min) * 60
                    origin = rng.choice(ways_in)
                    cars = rng.randint(*KERB_CARS)
                    waits = [rng.randint(*KERB_WAIT_SEC) for _ in range(cars)]
                    for i, wait in enumerate(waits):
                        depart = at + 3 * i
                        if 0 <= depart < scenario.duration_sec:
                            trips.append(
                                _Trip(depart, origin, place.edge, "car", stop=(place.id, wait))
                            )
    return trips


def _rate(origin: DemandRole, rates: DemandRates, side_scale: float) -> float:
    if origin.role == "main_eb":
        return rates.main_eb
    if origin.role == "main_wb":
        return rates.main_wb
    return rates.side * side_scale


def _destinations(
    origin: DemandRole, sinks: tuple[DemandRole, ...]
) -> tuple[list[DemandRole], list[float]]:
    """Reachable sinks (no U-turn back to the origin) and their weights."""
    candidates = [s for s in sinks if s.node != origin.node]
    preferred = {"main_eb": "main_e", "main_wb": "main_w"}.get(origin.role)
    main = [s for s in candidates if s.role == preferred]
    if not main:
        return candidates, [1.0] * len(candidates)
    rest = [s for s in candidates if s.role != preferred]
    if not rest:
        return main, [1.0] * len(main)
    weights = [MAIN_THROUGH_SHARE / len(main)] * len(main)
    weights += [(1.0 - MAIN_THROUGH_SHARE) / len(rest)] * len(rest)
    return main + rest, weights


def _poisson(rng: random.Random, per_hour: float, start: float, end: float) -> Iterator[float]:
    """Departure times of a Poisson process with ``per_hour`` events per hour in [start, end)."""
    if per_hour <= 0:
        return
    rate = per_hour / 3600.0
    t = start + rng.expovariate(rate)
    while t < end:
        yield t
        t += rng.expovariate(rate)
