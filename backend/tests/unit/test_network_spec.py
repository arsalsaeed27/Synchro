"""Committed network metadata (sumo/networks/*/network.json) and the builder's signal logic."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import ModuleType

import pytest

from synchro.config import NETWORK_BUILD_SCRIPT, Settings
from synchro.domain.network_spec import PEDESTRIAN_APPROACH, NetworkSpec, load_network
from synchro.errors import DomainValidationError, NotFoundError
from synchro.ids import TlsId

NETWORKS = Settings(_env_file=None).networks_dir


@pytest.fixture(scope="module", params=["demo_junction", "synchro_town", "murree_road"])
def network(request: pytest.FixtureRequest) -> NetworkSpec:
    return load_network(NETWORKS, request.param)


def test_files_exist(network: NetworkSpec) -> None:
    for path in (network.net_file, network.sumocfg, network.vtypes_file, *network.additional_files):
        assert path.is_file(), path


def test_every_phase_approach_is_a_real_approach(network: NetworkSpec) -> None:
    for j in network.junctions:
        approach_ids = {a.id for a in j.approaches}
        served = {a for p in j.phases for a in p.approaches}
        assert served == approach_ids, j.tls_id
        assert j.phase_count >= 2


def test_vehicle_approaches_have_e2_and_e1(network: NetworkSpec) -> None:
    for j in network.junctions:
        for a in j.approaches:
            if a.kind == "vehicle":
                assert a.e2_detectors and a.e1_detectors, f"{j.tls_id}/{a.id}"


def test_phase_program_layout(network: NetworkSpec) -> None:
    for j in network.junctions:
        for k, p in enumerate(j.phases):
            assert (p.green_index, p.yellow_index, p.all_red_index) == (3 * k, 3 * k + 1, 3 * k + 2)
            assert j.phase_of_sumo_index(p.yellow_index) == k
        with pytest.raises(DomainValidationError):
            j.phase_of_sumo_index(99)


def test_synchro_town_has_every_feature() -> None:
    town = load_network(NETWORKS, "synchro_town")
    assert {j.tls_id for j in town.junctions} == {"J1", "J2", "J3", "J4"}
    j2 = town.junction(TlsId("J2"))
    # BUG-001 regression: the school crossing exists and has its own WALK phase
    ped = [a for a in j2.approaches if a.id == PEDESTRIAN_APPROACH]
    assert ped and ped[0].crossings and ped[0].walkingareas
    assert [p.name for p in j2.phases] == ["E–W", "N–S", "WALK"]
    assert len(town.junction(TlsId("J4")).approaches) == 3  # T-junction
    assert {s.id for s in town.wagon_stops} == {"ws_eb", "ws_wb"}
    assert town.school_walk is not None
    net_xml = town.net_file.read_text(encoding="utf-8")
    assert 'from="eb_j2_u" to="wb_u_p2"' in net_xml  # U-turn slot
    assert 'id="svc"' in net_xml  # service road
    assert 'id="j3n_in"' in net_xml and 'id="j3n_out"' not in net_xml  # one-way street


def test_vehicles_drive_on_the_left(network: NetworkSpec) -> None:
    text = network.net_file.read_text(encoding="utf-8")
    assert 'lefthand="true"' in text[:2000]


def test_murree_road_corridor() -> None:
    road = load_network(NETWORKS, "murree_road")
    assert [j.name for j in road.junctions] == [
        "Committee Chowk",
        "Chandni Chowk",
        "Sixth Road Chowk",
        "Rawal Road Mor",
    ]
    lengths = {
        (str(link.from_tls), str(link.to_tls)): link.length_m
        for link in road.links
        if link.length_m > 0
    }
    # spacing measured on OpenStreetMap (junction areas shorten the links a little)
    assert lengths[("CC", "CH")] == pytest.approx(2120, abs=40)
    assert lengths[("CH", "SR")] == pytest.approx(1230, abs=40)
    assert lengths[("SR", "RR")] == pytest.approx(800, abs=40)
    assert len(lengths) == 6  # both directions of the three road sections
    readme = (road.folder / "README.md").read_text(encoding="utf-8")
    assert "synthetic" in readme and "Open Database License" in readme


def test_unknown_network_and_junction() -> None:
    with pytest.raises(NotFoundError, match="build-networks"):
        load_network(NETWORKS, "atlantis")
    with pytest.raises(NotFoundError):
        load_network(NETWORKS, "demo_junction").junction(TlsId("nope"))


def _netbuild() -> ModuleType:
    build_dir = NETWORK_BUILD_SCRIPT.parent
    sys.path.insert(0, str(build_dir))
    try:
        spec = importlib.util.spec_from_file_location("netbuild", build_dir / "netbuild.py")
        assert spec and spec.loader
        module = importlib.util.module_from_spec(spec)
        sys.modules["netbuild"] = module  # dataclasses resolve string annotations through it
        spec.loader.exec_module(module)
        return module
    finally:
        sys.path.remove(str(build_dir))


def test_green_state_demotes_merging_links() -> None:
    """BUG-002 regression: two green links into the same lane -> only the first is 'G'."""
    netbuild = _netbuild()
    links = {0: "N", 1: "N", 2: "S"}
    targets = {0: "out_0", 1: "out_0", 2: "west_1"}
    assert netbuild._green_state(links, {2}, targets, ("N", "S"), 3) == "Ggg"
    assert netbuild._green_state(links, set(), targets, ("S",), 3) == "rrG"


def test_build_script_location() -> None:
    assert NETWORK_BUILD_SCRIPT.is_file()
    assert Path(NETWORK_BUILD_SCRIPT).parent.name == "build"
