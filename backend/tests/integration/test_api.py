"""Every REST endpoint: success and main failure codes, on the real database (fake launcher)."""

from __future__ import annotations

from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import httpx
import pytest

from synchro.domain.enums import Role, RunStatus
from synchro.ids import RunId
from synchro.repositories.database import Database
from synchro.runtime.messages import (
    ChangeSpeed,
    EndIncident,
    InjectIncident,
    PauseRun,
    ResumeRun,
    StopRun,
)
from tests.api_support import Api, api_settings, running_api
from tests.fakes.fake_launcher import FakeLauncher

pytestmark = [pytest.mark.db, pytest.mark.integration, pytest.mark.anyio]

# seeded ids: networks 1 demo_junction, 2 synchro_town, 3 murree_road; scenarios 1-4 on demo,
# 5-8 on synchro_town (ROUTINE, RUSH_HOUR, SCHOOL_DISMISSAL, UNEVEN)
TOWN, TOWN_SCENARIO = 2, 6


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
def launcher() -> FakeLauncher:
    return FakeLauncher()


@pytest.fixture
async def api(database: Database, tmp_path: Path, launcher: FakeLauncher) -> AsyncIterator[Api]:
    async with running_api(api_settings(tmp_path), launcher, database) as running:
        yield running


def expect(response: httpx.Response, status: int, error: str | None = None) -> Any:
    assert response.status_code == status, f"{response.status_code}: {response.text}"
    if error is not None:
        body = response.json()
        assert body["error"] == error and body["message"], body
    return response.json() if response.content and status != 204 else None


def scenario_body(**changes: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "name": "evening",
        "network_id": TOWN,
        "demand_type": "RUSH_HOUR",
        "duration_sec": 900,
        "random_seed": 2026,
    }
    body.update(changes)
    return body


async def start(api: Api, mode: str = "ADAPTIVE", scenario_id: int = TOWN_SCENARIO) -> int:
    response = await api.client.post(
        "/api/runs", json={"scenario_id": scenario_id, "mode": mode}, headers=api.analyst
    )
    return int(expect(response, 202)["run_id"])


# -------------------------------------------------------------------------------------- auth
async def test_login_and_me(api: Api) -> None:
    response = await api.client.post(
        "/api/auth/login", json={"username": "ana", "password": "ana-password"}
    )
    body = expect(response, 200)
    assert body["token_type"] == "bearer" and body["expires_in"] == 3600
    assert body["user"]["role"] == "ANALYST" and "password" not in response.text
    me = expect(await api.client.get("/api/auth/me", headers=api.viewer), 200)
    assert me["username"] == "vic"


async def test_login_does_not_reveal_whether_the_user_exists(api: Api) -> None:
    wrong = await api.client.post("/api/auth/login", json={"username": "ana", "password": "nope"})
    unknown = await api.client.post(
        "/api/auth/login", json={"username": "ghost", "password": "nope"}
    )
    expect(wrong, 401, "AuthError")
    expect(unknown, 401, "AuthError")
    assert wrong.json() == unknown.json()
    assert wrong.headers["www-authenticate"] == "Bearer"


async def test_login_is_throttled(api: Api) -> None:
    for _ in range(5):
        expect(
            await api.client.post("/api/auth/login", json={"username": "x", "password": "y"}), 401
        )
    expect(
        await api.client.post("/api/auth/login", json={"username": "x", "password": "y"}),
        429,
        "TooManyAttemptsError",
    )
    # other usernames from the same client are not locked out
    expect(
        await api.client.post(
            "/api/auth/login", json={"username": "ana", "password": "ana-password"}
        ),
        200,
    )


@pytest.mark.parametrize("header", [None, "Bearer nonsense", "Basic abc"])
async def test_bad_or_missing_token_is_401(api: Api, header: str | None) -> None:
    headers = {"Authorization": header} if header else {}
    expect(await api.client.get("/api/auth/me", headers=headers), 401, "AuthError")


async def test_validation_errors_never_echo_the_password(api: Api) -> None:
    response = await api.client.post(
        "/api/auth/login", json={"username": 1, "password": "super-secret-value"}
    )
    expect(response, 422, "DomainValidationError")
    assert "super-secret-value" not in response.text


# -------------------------------------------------------------------------------------- users
async def test_user_administration(api: Api) -> None:
    new = {"username": "sana", "password": "long-enough", "role": "VIEWER"}
    created = expect(await api.client.post("/api/users", json=new, headers=api.admin), 201)
    assert created["role"] == "VIEWER" and "password_hash" not in created
    expect(
        await api.client.post("/api/users", json=new, headers=api.admin), 409, "UsernameTakenError"
    )
    expect(
        await api.client.post("/api/users", json={**new, "password": "short"}, headers=api.admin),
        422,
    )
    page = expect(await api.client.get("/api/users?limit=2&offset=2", headers=api.admin), 200)
    assert page["total"] == 4 and [u["username"] for u in page["items"]] == ["vic", "sana"]
    url = f"/api/users/{created['id']}"
    changed = await api.client.patch(f"{url}/role", json={"role": "ANALYST"}, headers=api.admin)
    assert expect(changed, 200)["role"] == "ANALYST"
    expect(await api.client.delete(url, headers=api.admin), 204)
    expect(await api.client.delete(url, headers=api.admin), 404, "NotFoundError")
    expect(await api.client.patch(f"{url}/role", json={"role": "ADMIN"}, headers=api.admin), 404)


async def test_the_last_admin_cannot_be_removed(api: Api) -> None:
    expect(await api.client.delete("/api/users/1", headers=api.admin), 409, "ConflictError")
    expect(
        await api.client.patch("/api/users/1/role", json={"role": "VIEWER"}, headers=api.admin), 409
    )


async def test_a_deleted_users_token_stops_working_and_roles_apply_at_once(api: Api) -> None:
    token = api.viewer
    expect(await api.client.get("/api/users", headers=token), 403, "PermissionDeniedError")
    await api.client.patch("/api/users/3/role", json={"role": "ADMIN"}, headers=api.admin)
    expect(await api.client.get("/api/users", headers=token), 200)  # same token, new role
    expect(await api.client.delete("/api/users/3", headers=api.admin), 204)
    expect(await api.client.get("/api/auth/me", headers=token), 401)


# ------------------------------------------------------------------------------------ networks
async def test_networks(api: Api) -> None:
    page = expect(await api.client.get("/api/networks", headers=api.viewer), 200)
    names = [n["name"] for n in page["items"]]
    assert page["total"] == 3 and names == ["demo_junction", "synchro_town", "murree_road"]
    town = page["items"][1]
    assert town["junction_names"][1] == "School Chowk"
    min_x, min_y, max_x, max_y = town["bounds"]
    assert min_x < town["center"][0] < max_x and min_y < town["center"][1] < max_y

    detail = expect(await api.client.get(f"/api/networks/{TOWN}", headers=api.viewer), 200)
    assert len(detail["junctions"]) == 4 and len(detail["road_links"]) == 6
    assert detail["junctions"][1]["signal_plan"]["cycle_length_sec"] == 110
    expect(await api.client.get("/api/networks/99", headers=api.viewer), 404, "NotFoundError")


async def test_geometry(api: Api) -> None:
    response = await api.client.get(f"/api/networks/{TOWN}/geometry", headers=api.viewer)
    geometry = expect(response, 200)
    assert len(geometry["bounds"]) == 4
    assert {t["id"] for t in geometry["tls"]} == {"J1", "J2", "J3", "J4"}
    j2 = next(t for t in geometry["tls"] if t["id"] == "J2")
    assert [p["name"] for p in j2["phases"]] == ["E–W", "N–S", "WALK"]
    assert sorted(i for h in j2["heads"] if h["approach"] != "P" for i in h["link_indices"]) == (
        list(range(16))  # includes the two U-turn links
    )
    assert geometry["school_zone"] == ["j2s_in", "j2s_out"]
    assert geometry["one_way"] == ["j3n_in", "svc"]
    assert len(geometry["bus_stops"]) == 2 and len(geometry["crossings"]) == 1

    # left-hand traffic: eastbound (towards +x) lies north of westbound on the main road
    def lane_y(lane_id: str) -> float:
        shape = next(x for x in geometry["lanes"] if x["id"] == lane_id)["shape"]
        return float(shape[len(shape) // 2][1])

    assert lane_y("eb_j2_u_0") > lane_y("wb_j3_u_0")
    expect(await api.client.get("/api/networks/99/geometry", headers=api.viewer), 404)


def _upload(net: bytes, name: str = "uploaded") -> dict[str, Any]:
    return {"data": {"name": name}, "files": {"net_file": ("x.net.xml", net, "application/xml")}}


async def test_import_network(api: Api) -> None:
    net = (
        Path(__file__).resolve().parents[3] / "sumo/networks/demo_junction/demo_junction.net.xml"
    ).read_bytes()
    response = await api.client.post("/api/networks", headers=api.admin, **_upload(net))
    created = expect(response, 201)
    assert created["simulatable"] is False and created["junction_names"] == ["C"]
    geometry = await api.client.get(f"/api/networks/{created['id']}/geometry", headers=api.viewer)
    assert expect(geometry, 200)["tls"][0]["id"] == "C"
    # imported networks can be viewed but not simulated
    expect(
        await api.client.post(
            "/api/scenarios", json=scenario_body(network_id=created["id"]), headers=api.analyst
        ),
        422,
    )
    expect(await api.client.post("/api/networks", headers=api.admin, **_upload(net)), 422)


@pytest.mark.parametrize(
    ("net", "name", "why"),
    [
        (b'<net lefthand="true">', "bad_xml", "well-formed"),
        (b"<routes/>", "wrong_root", "<net>"),
        (b"<net></net>", "right_hand", "lefthand"),
        (b'<!DOCTYPE x [<!ENTITY a "b">]><net lefthand="true"/>', "dtd", "document type"),
        (b'<net lefthand="true"/>', "empty_net", "not a SUMO network|no signal"),
        (b'<net lefthand="true"/>', "../escape", "a-z"),
    ],
)
async def test_import_rejects_bad_files(
    api: Api, tmp_path: Path, net: bytes, name: str, why: str
) -> None:
    response = await api.client.post("/api/networks", headers=api.admin, **_upload(net, name))
    body = expect(response, 422)
    assert any(part in body["message"] for part in why.split("|")), body["message"]
    imported = tmp_path / "imported"
    assert not imported.exists() or not list(imported.iterdir())  # nothing left behind


# ------------------------------------------------------------------------------------ scenarios
async def test_scenario_crud(api: Api) -> None:
    page = expect(await api.client.get("/api/scenarios?limit=5", headers=api.viewer), 200)
    assert page["total"] == 12 and len(page["items"]) == 5
    incidents = [
        {"type": "LANE_CLOSURE", "target_edge_id": "eb_p3_j3", "start_at_sec": 100,
         "duration_sec": 200, "lane_index": 1},
        {"type": "SPEED_RESTRICTION", "target_edge_id": "eb_p3_j3", "start_at_sec": 100},
        {"type": "DEMAND_SURGE", "target_edge_id": "eb_j2_u", "severity": 3},
        {"type": "EMERGENCY_VEHICLE", "target_edge_id": "eb_j2_u", "start_at_sec": 60},
        {"type": "ROAD_WORKS", "target_edge_id": "wb_j3_u", "start_at_sec": 500},
    ]  # fmt: skip
    response = await api.client.post(
        "/api/scenarios", json=scenario_body(incidents=incidents), headers=api.analyst
    )
    created = expect(response, 201)
    assert created["network_name"] == "synchro_town"
    assert sorted(str(i["type"]) for i in created["incidents"]) == sorted(
        str(i["type"]) for i in incidents
    )
    by_type = {i["type"]: i for i in created["incidents"]}
    assert by_type["SPEED_RESTRICTION"]["severity"] == 10.8
    assert by_type["DEMAND_SURGE"]["severity"] == 3.0
    assert sum(created["vehicle_mix"].values()) == pytest.approx(1.0)

    url = f"/api/scenarios/{created['id']}"
    assert expect(await api.client.get(url, headers=api.viewer), 200)["name"] == "evening"
    patched = await api.client.patch(
        url,
        json={"name": "later", "incidents": [], "vehicle_mix": {"car": 0.5, "motorcycle": 0.5}},
        headers=api.admin,
    )
    body = expect(patched, 200)
    assert (body["name"], body["incidents"], body["random_seed"]) == ("later", [], 2026)
    expect(await api.client.delete(url, headers=api.analyst), 204)
    expect(await api.client.get(url, headers=api.viewer), 404, "NotFoundError")
    expect(await api.client.delete(url, headers=api.analyst), 404)
    expect(await api.client.patch(url, json={"name": "x"}, headers=api.analyst), 404)


@pytest.mark.parametrize(
    "changes",
    [
        {"network_id": 99},
        {"duration_sec": 59},
        {"duration_sec": 7201},
        {"duration_sec": "900"},  # strict: no implicit str -> int
        {"duration_sec": True},
        {"random_seed": -1},
        {"coordination_enabled": 1},
        {"coordination_enabled": False},  # locked: the control mode decides
        {"name": "   "},
        {"vehicle_mix": {"car": 0.9}},
        {"vehicle_mix": {"car": "1.0"}},
        {"vehicle_mix": {"tank": 1.0}},
        {"unexpected": 1},
        {"demand_type": "NIGHT"},
        {"incidents": [{"type": "ROAD_WORKS", "target_edge_id": "nowhere"}]},
        {"incidents": [{"type": "LANE_CLOSURE", "target_edge_id": "eb_j2_u", "lane_index": 7}]},
        {"incidents": [{"type": "ROAD_BLOCKAGE", "target_edge_id": "eb_j2_u"}]},  # replaced
        {"incidents": [{"type": "ROAD_WORKS", "target_edge_id": "eb_j2_u", "severity": 2}]},
        {"incidents": [{"type": "DEMAND_SURGE", "target_edge_id": "eb_j2_u", "severity": 1}]},
        {"incidents": [{"type": "SPEED_RESTRICTION", "target_edge_id": "eb_j2_u",
                        "severity": 200}]},
        {"incidents": [{"type": "ROAD_WORKS", "target_edge_id": "eb_j2_u",
                        "start_at_sec": 900}]},
        {"incidents": [{"type": "ROAD_WORKS", "target_edge_id": "eb_j2_u",
                        "duration_sec": 4}]},
    ],  # fmt: skip
)
async def test_invalid_scenarios_are_422(api: Api, changes: dict[str, Any]) -> None:
    response = await api.client.post(
        "/api/scenarios", json=scenario_body(**changes), headers=api.analyst
    )
    expect(response, 422)
    assert response.json()["error"] in ("DomainValidationError", "InvalidTargetError")


async def test_overlapping_scheduled_incidents_are_409(api: Api) -> None:
    closure = {"type": "LANE_CLOSURE", "target_edge_id": "eb_j2_u", "start_at_sec": 100}
    blockage = {"type": "ROAD_WORKS", "target_edge_id": "eb_j2_u", "start_at_sec": 200}
    response = await api.client.post(
        "/api/scenarios", json=scenario_body(incidents=[closure, blockage]), headers=api.analyst
    )
    expect(response, 409, "ConflictError")
    later = {**blockage, "start_at_sec": 400}  # after the closure has ended: fine
    response = await api.client.post(
        "/api/scenarios", json=scenario_body(incidents=[closure, later]), headers=api.analyst
    )
    expect(response, 201)


async def test_a_scenario_with_runs_is_kept(api: Api) -> None:
    await start(api)
    url = f"/api/scenarios/{TOWN_SCENARIO}"
    expect(await api.client.delete(url, headers=api.admin), 409, "ConflictError")
    expect(await api.client.patch(url, json={"name": "x"}, headers=api.admin), 409)


# ----------------------------------------------------------------------------------------- runs
async def test_start_get_and_list_runs(api: Api, launcher: FakeLauncher) -> None:
    run_id = await start(api)
    job = launcher.jobs[RunId(run_id)]
    assert job.scenario.network == "synchro_town" and job.mode.value == "ADAPTIVE"
    run = expect(await api.client.get(f"/api/runs/{run_id}", headers=api.viewer), 200)
    assert run["status"] == "QUEUED" and run["summary"] is None and run["speed"] == "max"
    await start(api, "FIXED_TIMER")
    page = expect(
        await api.client.get(
            f"/api/runs?scenario_id={TOWN_SCENARIO}&run_status=QUEUED&limit=1", headers=api.viewer
        ),
        200,
    )
    assert page["total"] == 2 and page["items"][0]["control_mode"] == "FIXED_TIMER"
    expect(await api.client.get("/api/runs/999", headers=api.viewer), 404)
    expect(
        await api.client.post(
            "/api/runs", json={"scenario_id": 999, "mode": "ADAPTIVE"}, headers=api.analyst
        ),
        404,
        "NotFoundError",
    )
    for body in ({"scenario_id": "6", "mode": "ADAPTIVE"}, {"scenario_id": 6, "mode": "MAGIC"}):
        expect(await api.client.post("/api/runs", json=body, headers=api.analyst), 422)


@pytest.mark.parametrize(("mode", "locked"), [("ADAPTIVE", True), ("FIXED_TIMER", False)])
async def test_coordination_is_locked_to_the_mode(
    api: Api, launcher: FakeLauncher, mode: str, locked: bool
) -> None:
    body = {"scenario_id": TOWN_SCENARIO, "mode": mode}
    response = await api.client.post(
        "/api/runs", json={**body, "coordination_enabled": not locked}, headers=api.analyst
    )
    expect(response, 422)
    assert "locked" in response.text
    assert not launcher.jobs
    for extra in ({}, {"coordination_enabled": locked}):
        run = expect(
            await api.client.post("/api/runs", json={**body, **extra}, headers=api.analyst), 202
        )
        assert launcher.jobs[RunId(run["run_id"])].scenario.coordination_enabled is locked


async def test_a_run_can_add_automatic_incidents_and_rain(api: Api, launcher: FakeLauncher) -> None:
    body = {"scenario_id": TOWN_SCENARIO, "mode": "ADAPTIVE", "weather": "RAIN"}
    run = expect(await api.client.post("/api/runs", json=body, headers=api.analyst), 202)
    url = f"/api/runs/{run['run_id']}"
    # weather is not an incident: none listed, but the run carries a rain period
    assert expect(await api.client.get(f"{url}/incidents", headers=api.viewer), 200) == []
    job = launcher.jobs[RunId(run["run_id"])]
    assert not job.incidents and [p.kind for p in job.weather] == ["RAIN"]
    stored = expect(await api.client.get(url, headers=api.viewer), 200)
    assert stored["weather"] == "RAIN" and stored["start_time"] == "08:00"
    assert stored["weather_periods"][0]["kind"] == "RAIN"
    for kind in ("RAIN", "LOCAL_RAIN", "SMOG"):
        body = scenario_body(incidents=[{"type": kind, "target_edge_id": "eb_j2_u"}])
        expect(await api.client.post("/api/scenarios", json=body, headers=api.analyst), 422)


async def test_capacity_is_429(api: Api, launcher: FakeLauncher) -> None:
    for _ in range(4):
        await start(api)
    response = await api.client.post(
        "/api/runs", json={"scenario_id": TOWN_SCENARIO, "mode": "ADAPTIVE"}, headers=api.analyst
    )
    expect(response, 429, "CapacityExceededError")
    page = expect(await api.client.get("/api/runs", headers=api.viewer), 200)
    assert page["total"] == 4  # the refused run left no row


async def test_a_failed_launch_is_recorded_and_frees_the_slot(
    api: Api, launcher: FakeLauncher
) -> None:
    launcher.fail_launch = True
    response = await api.client.post(
        "/api/runs", json={"scenario_id": TOWN_SCENARIO, "mode": "ADAPTIVE"}, headers=api.analyst
    )
    expect(response, 500, "InternalError")
    assert "no process" not in response.text  # internals stay in the log
    assert launcher.reserved == set()
    run = expect(await api.client.get("/api/runs/1", headers=api.viewer), 200)
    assert run["status"] == "FAILED"


async def test_stop_pause_and_speed(api: Api, launcher: FakeLauncher) -> None:
    run_id = await start(api)
    url = f"/api/runs/{run_id}"
    paused = await api.client.patch(url, json={"paused": True}, headers=api.analyst)
    assert expect(paused, 200)["paused"] is True
    await api.client.patch(url, json={"paused": False, "speed": "6x"}, headers=api.analyst)
    expect(await api.client.patch(url, json={}, headers=api.analyst), 422)
    expect(await api.client.delete(url, headers=api.analyst), 202)
    commands = [type(c) for _, c in launcher.commands]
    assert commands == [PauseRun, ChangeSpeed, ResumeRun, StopRun]
    launcher.finish(RunId(run_id))
    expect(await api.client.delete(url, headers=api.analyst), 409, "RunNotActiveError")
    assert (await api.client.delete(url, headers=api.analyst)).json()["run_id"] == run_id
    expect(await api.client.patch(url, json={"paused": True}, headers=api.analyst), 409)
    expect(await api.client.delete("/api/runs/999", headers=api.analyst), 404)


async def test_history_endpoints(api: Api) -> None:
    run_id = await start(api)
    for tail in ("decisions", "metrics"):
        page = expect(await api.client.get(f"/api/runs/{run_id}/{tail}", headers=api.viewer), 200)
        assert page == {"items": [], "total": 0, "limit": page["limit"], "offset": 0}
        expect(await api.client.get(f"/api/runs/999/{tail}", headers=api.viewer), 404)
    listed = await api.client.get(f"/api/runs/{run_id}/incidents", headers=api.viewer)
    assert expect(listed, 200) == []
    expect(await api.client.get("/api/runs/999/incidents", headers=api.viewer), 404)
    expect(await api.client.get("/api/runs?limit=0", headers=api.viewer), 422)


async def test_live_incidents(api: Api, launcher: FakeLauncher) -> None:
    run_id = await start(api)
    url = f"/api/runs/{run_id}/incidents"
    closure = {"type": "LANE_CLOSURE", "target_edge_id": "eb_j2_u", "lane_index": 1}
    # still QUEUED
    expect(await api.client.post(url, json=closure, headers=api.analyst), 409, "RunNotActiveError")
    api.set_status(run_id, RunStatus.RUNNING, sim_time=120)
    created = expect(await api.client.post(url, json=closure, headers=api.analyst), 201)
    assert (created["start_at_sec"], created["run_id"]) == (120, run_id)
    sent = launcher.commands[-1][1]
    assert isinstance(sent, InjectIncident) and sent.incident.incident_id == created["id"]
    expect(await api.client.post(url, json=closure, headers=api.analyst), 409, "ConflictError")
    bad = {**closure, "target_edge_id": "nowhere"}
    expect(await api.client.post(url, json=bad, headers=api.analyst), 422, "InvalidTargetError")
    expect(await api.client.post(url, json={"type": "X"}, headers=api.analyst), 422)
    expect(await api.client.post("/api/runs/999/incidents", json=closure, headers=api.analyst), 404)

    one = f"/api/incidents/{created['id']}"
    cleared = expect(await api.client.delete(one, headers=api.analyst), 202)
    assert cleared["cleared_at"] == 120  # it had not started, so it is over at once
    assert isinstance(launcher.commands[-1][1], EndIncident)
    expect(await api.client.delete(one, headers=api.analyst), 409, "RunNotActiveError")
    expect(await api.client.delete("/api/incidents/999", headers=api.analyst), 404)
    launcher.finish(RunId(run_id))
    expect(await api.client.post(url, json=closure, headers=api.analyst), 409)
    expect(await api.client.delete(one, headers=api.analyst), 409)


async def test_scheduled_incidents_are_copied_to_each_run(api: Api, launcher: FakeLauncher) -> None:
    incident = {"type": "ROAD_WORKS", "target_edge_id": "eb_j2_u", "start_at_sec": 100}
    scenario = expect(
        await api.client.post(
            "/api/scenarios", json=scenario_body(incidents=[incident]), headers=api.analyst
        ),
        201,
    )
    run_id = await start(api, scenario_id=scenario["id"])
    (spec,) = launcher.jobs[RunId(run_id)].incidents
    (row,) = (await api.client.get(f"/api/runs/{run_id}/incidents", headers=api.viewer)).json()
    assert row["id"] == spec.incident_id != scenario["incidents"][0]["id"]
    # the scenario's own incident is a schedule, not a live incident
    expect(
        await api.client.delete(
            f"/api/incidents/{scenario['incidents'][0]['id']}", headers=api.analyst
        ),
        409,
    )


# -------------------------------------------------------------------------------------- results
async def test_compare_starts_the_baseline_then_returns_it(
    api: Api, launcher: FakeLauncher
) -> None:
    adaptive = await start(api)
    url = f"/api/results/{adaptive}/compare"
    expect(await api.client.get(url, headers=api.viewer), 409, "ConflictError")  # not completed
    api.complete_run(adaptive, avg_wait=15.0)
    launcher.finish(RunId(adaptive))
    expect(await api.client.get(url, headers=api.viewer), 404, "NotFoundError")  # may not start

    pending = expect(await api.client.get(url, headers=api.analyst), 202)
    assert pending["status"] == "QUEUED"
    baseline = pending["run_id"]
    assert launcher.jobs[RunId(baseline)].mode.value == "FIXED_TIMER"
    # asking again, even as a viewer, does not start a second one
    assert expect(await api.client.get(url, headers=api.viewer), 202)["run_id"] == baseline

    api.complete_run(baseline, avg_wait=60.0)
    launcher.finish(RunId(baseline))
    result = expect(await api.client.get(url, headers=api.viewer), 200)
    assert (result["adaptive_run_id"], result["baseline_run_id"]) == (adaptive, baseline)
    assert result["change_pct"]["waiting_time"] == -75.0
    assert result["fixed"]["avg_waiting_time_sec"] == 60.0
    assert result["incidents_differ"] is False
    # asked from the fixed run's side: the same stored comparison
    other = expect(
        await api.client.get(f"/api/results/{baseline}/compare", headers=api.viewer), 200
    )
    assert other["comparison_id"] == result["comparison_id"]

    export = f"/api/results/{result['comparison_id']}/export"
    as_csv = await api.client.get(f"{export}?format=csv", headers=api.viewer)
    assert as_csv.status_code == 200 and as_csv.headers["content-type"].startswith("text/csv")
    text = as_csv.content.decode("utf-8-sig")
    assert "Average waiting time (s),60.0,15.0,-75.0" in text
    as_pdf = await api.client.get(f"{export}?format=pdf", headers=api.viewer)
    assert (
        as_pdf.content.startswith(b"%PDF") and "attachment" in as_pdf.headers["content-disposition"]
    )
    expect(await api.client.get(f"{export}?format=xml", headers=api.viewer), 422)
    expect(await api.client.get("/api/results/999/export", headers=api.viewer), 404)
    expect(await api.client.get("/api/results/999/compare", headers=api.viewer), 404)


async def test_unknown_route_and_method_use_the_error_shape(api: Api) -> None:
    expect(await api.client.get("/api/nothing"), 404, "NotFoundError")
    expect(await api.client.put("/api/users"), 405, "MethodNotAllowed")


async def test_cors_allows_only_the_frontend(api: Api) -> None:
    headers = {"Origin": "http://localhost:5173", "Access-Control-Request-Method": "GET"}
    allowed = await api.client.options("/api/auth/me", headers=headers)
    assert allowed.headers["access-control-allow-origin"] == "http://localhost:5173"
    other = await api.client.options(
        "/api/auth/me", headers={**headers, "Origin": "http://evil.example"}
    )
    assert "access-control-allow-origin" not in other.headers


async def test_openapi_documents_every_error_shape(api: Api) -> None:
    spec = expect(await api.client.get("/openapi.json"), 200)
    assert "ErrorBody" in spec["components"]["schemas"]
    start_op = spec["paths"]["/api/runs"]["post"]
    assert {"202", "401", "403", "404", "422", "429"} <= set(start_op["responses"])


# ---------------------------------------------------------------------------------- role matrix
EVERYONE = {Role.ADMIN, Role.ANALYST, Role.VIEWER}
OPERATORS = {Role.ADMIN, Role.ANALYST}
ADMINS = {Role.ADMIN}
SCENARIO = scenario_body()
INCIDENT = {"type": "ROAD_WORKS", "target_edge_id": "eb_j2_u"}
# method, route template, concrete URL, JSON body, allowed roles
MATRIX: list[tuple[str, str, str, Any, set[Role]]] = [
    ("GET", "/api/auth/me", "/api/auth/me", None, EVERYONE),
    ("GET", "/api/users", "/api/users", None, ADMINS),
    ("POST", "/api/users", "/api/users",
     {"username": "zed", "password": "long-enough", "role": "VIEWER"}, ADMINS),
    ("PATCH", "/api/users/{user_id}/role", "/api/users/99/role", {"role": "VIEWER"}, ADMINS),
    ("DELETE", "/api/users/{user_id}", "/api/users/99", None, ADMINS),
    ("GET", "/api/networks", "/api/networks", None, EVERYONE),
    ("GET", "/api/networks/{network_id}", "/api/networks/1", None, EVERYONE),
    ("GET", "/api/networks/{network_id}/geometry", "/api/networks/1/geometry", None, EVERYONE),
    ("POST", "/api/networks", "/api/networks", None, ADMINS),
    ("GET", "/api/scenarios", "/api/scenarios", None, EVERYONE),
    ("GET", "/api/scenarios/{scenario_id}", "/api/scenarios/1", None, EVERYONE),
    ("POST", "/api/scenarios", "/api/scenarios", SCENARIO, OPERATORS),
    ("PATCH", "/api/scenarios/{scenario_id}", "/api/scenarios/99", {"name": "n"}, OPERATORS),
    ("DELETE", "/api/scenarios/{scenario_id}", "/api/scenarios/99", None, OPERATORS),
    ("POST", "/api/runs", "/api/runs", {"scenario_id": 1, "mode": "ADAPTIVE"}, OPERATORS),
    ("GET", "/api/runs", "/api/runs", None, EVERYONE),
    ("GET", "/api/runs/options", "/api/runs/options", None, EVERYONE),
    ("GET", "/api/runs/{run_id}", "/api/runs/99", None, EVERYONE),
    ("PATCH", "/api/runs/{run_id}", "/api/runs/99", {"paused": True}, OPERATORS),
    ("DELETE", "/api/runs/{run_id}", "/api/runs/99", None, OPERATORS),
    ("PUT", "/api/runs/{run_id}/view", "/api/runs/99/view", {"x": 0, "y": 0, "radius": 50}, OPERATORS),
    ("GET", "/api/runs/{run_id}/decisions", "/api/runs/99/decisions", None, EVERYONE),
    ("GET", "/api/runs/{run_id}/metrics", "/api/runs/99/metrics", None, EVERYONE),
    ("GET", "/api/runs/{run_id}/incidents", "/api/runs/99/incidents", None, EVERYONE),
    ("POST", "/api/runs/{run_id}/incidents", "/api/runs/99/incidents", INCIDENT, OPERATORS),
    ("DELETE", "/api/incidents/{incident_id}", "/api/incidents/99", None, OPERATORS),
    ("GET", "/api/results/{run_id}/compare", "/api/results/99/compare", None, EVERYONE),
    ("GET", "/api/results/{comparison_id}/export", "/api/results/99/export", None, EVERYONE),
]  # fmt: skip


async def test_role_matrix_covers_every_route(api: Api) -> None:
    spec = (await api.client.get("/openapi.json")).json()
    routes = {(m.upper(), path) for path, ops in spec["paths"].items() for m in ops}
    covered = {(method, template) for method, template, *_ in MATRIX}
    assert routes - covered == {("POST", "/api/auth/login")}  # the only public route
    assert covered <= routes


@pytest.mark.parametrize(
    ("method", "template", "url", "body", "allowed"),
    MATRIX,
    ids=[f"{m} {t}" for m, t, *_ in MATRIX],
)
async def test_role_matrix(
    api: Api, method: str, template: str, url: str, body: Any, allowed: set[Role]
) -> None:
    async def call(headers: dict[str, str]) -> int:
        extra: dict[str, Any] = {"json": body} if body is not None else {}
        if method == "POST" and url == "/api/networks":
            extra = _upload(b"<routes/>")
        return (await api.client.request(method, url, headers=headers, **extra)).status_code

    assert await call({}) == 401, "anonymous"
    # forbidden roles first: an allowed call might change data
    for role in sorted(set(Role) - allowed):
        assert await call(api.headers[role]) == 403, role
    for role in sorted(allowed):
        assert await call(api.headers[role]) not in (401, 403, 500), role
