"""Build every SYNCHRO network from source (normally run via ``python -m synchro.cli build-networks``).

Usage: python sumo/build/build_networks.py --sumo-home PATH [--out DIR] [--only NAME]
"""

from __future__ import annotations

import argparse
import logging
import sys
import xml.etree.ElementTree as ET
from collections.abc import Callable
from pathlib import Path

import demo_junction
import murree_road
import synchro_town
from netbuild import NetworkDesign, build_network

log = logging.getLogger("synchro.build")

BUILDERS: dict[str, Callable[[], NetworkDesign]] = {
    "demo_junction": demo_junction.design,
    "synchro_town": synchro_town.design,
    "murree_road": murree_road.design,
}

# SIMULATION.md §2. Shares are defaults for Scenario.vehicle_mix; ambulance only via incidents.
VTYPES: tuple[dict[str, str], ...] = (
    {"id": "car", "vClass": "passenger", "length": "4.3", "maxSpeed": "15",
     "guiShape": "passenger", "color": "0.75,0.78,0.82"},
    {"id": "motorcycle", "vClass": "motorcycle", "length": "1.9", "maxSpeed": "14",
     "width": "0.8", "guiShape": "motorcycle", "color": "0.15,0.15,0.15"},
    {"id": "rickshaw", "vClass": "taxi", "length": "2.7", "maxSpeed": "11", "width": "1.4",
     "guiShape": "passenger/hatchback", "color": "0.1,0.55,0.25"},
    {"id": "wagon", "vClass": "taxi", "length": "4.6", "maxSpeed": "13",
     "guiShape": "passenger/van", "color": "1,1,1"},
    {"id": "bus", "vClass": "bus", "length": "10", "maxSpeed": "11", "guiShape": "bus",
     "color": "0.95,0.6,0.1"},
    {"id": "truck", "vClass": "truck", "length": "8", "maxSpeed": "11", "guiShape": "truck",
     "color": "0.55,0.35,0.2"},
    # blue-light device: cars near it pull aside to let it through the open lane
    {"id": "ambulance", "vClass": "emergency", "length": "5", "maxSpeed": "20",
     "guiShape": "emergency", "color": "1,0.2,0.2", "speedFactor": "1.15", "impatience": "1",
     "params": "has.bluelight.device=true;device.bluelight.reactiondist=40"},
    # stalled vehicles of the breakdown and accident incidents (wrecks stand bumper to bumper)
    {"id": "breakdown", "vClass": "passenger", "length": "4.3", "maxSpeed": "15",
     "guiShape": "passenger", "color": "1,0.75,0.1"},
    {"id": "wreck", "vClass": "passenger", "length": "4.3", "minGap": "0.2", "maxSpeed": "15",
     "guiShape": "passenger", "color": "0.45,0.1,0.1"},
    {"id": "works", "vClass": "passenger", "length": "4.3", "minGap": "0.2", "maxSpeed": "1",
     "guiShape": "delivery", "color": "1,0.5,0"},
)  # fmt: skip


def write_vtypes(common_dir: Path) -> Path:
    """Write the shared vehicle types file."""
    common_dir.mkdir(parents=True, exist_ok=True)
    root = ET.Element("additional")
    for attrs in VTYPES:
        params = attrs.get("params")
        vtype = ET.SubElement(root, "vType", {k: v for k, v in attrs.items() if k != "params"})
        for pair in params.split(";") if params else ():
            key, _, value = pair.partition("=")
            ET.SubElement(vtype, "param", key=key, value=value)
    ET.indent(root, space="    ")
    path = common_dir / "vtypes.add.xml"
    path.write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="unicode") + "\n",
        encoding="utf-8",
        newline="\n",
    )
    return path


def main(argv: list[str] | None = None) -> int:
    """Entry point."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sumo-home", type=Path, required=True)
    parser.add_argument(
        "--out", type=Path, default=Path(__file__).resolve().parent.parent / "networks"
    )
    parser.add_argument("--only", choices=sorted(BUILDERS))
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

    out: Path = args.out.resolve()
    write_vtypes(out / "common")
    names = [args.only] if args.only else list(BUILDERS)
    for name in names:
        folder = build_network(BUILDERS[name](), out, args.sumo_home.resolve())
        log.info("built %s -> %s", name, folder)
    return 0


if __name__ == "__main__":
    sys.exit(main())
