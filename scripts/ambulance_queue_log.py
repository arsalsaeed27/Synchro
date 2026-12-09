from synchro.config import get_settings
from synchro.control.controller_factory import ControllerFactory
from synchro.demand_profile import minutes
from synchro.domain.enums import ControlMode, DemandType
from synchro.domain.incidents import Accident
from synchro.domain.network_spec import load_network
from synchro.domain.value_objects import ScenarioSpec
from synchro.ids import EdgeId, IncidentId, RunId
from synchro.runtime.events import RunEventListener
from synchro.runtime.simulation_runner import RunRequest, SimulationRunner
from synchro.sim.demand_generator import DemandGenerator
from synchro.sim.sumo_traci_adapter import SumoTraciAdapter

s = get_settings(); n = load_network(s.networks_dir, "synchro_town")
sc = ScenarioSpec("a", "synchro_town", DemandType.ROUTINE, 420, 2026, start_min=minutes("17:00"))
sim = SumoTraciAdapter(s)
class W(RunEventListener):
    amb = None
    def on_step(self, snap):
        c = sim._conn
        ids = [v for v in c.vehicle.getIDList() if v.startswith("ambulance_")]
        if ids and int(snap.time_sec) % 15 == 0:
            v = ids[0]; print("LEAD", c.vehicle.getLeader(v), c.vehicle.getStops(v, 1)[:1] and (c.vehicle.getStops(v, 1)[0].lane, round(c.vehicle.getStops(v, 1)[0].endPos), c.vehicle.getStops(v, 1)[0].arrival), c.lane.getLength("j2s_out_1")); print("T", int(snap.time_sec), "amb on", c.vehicle.getRoadID(v), round(c.vehicle.getLanePosition(v)), "stopped", c.vehicle.isStopped(v), "speed", round(c.vehicle.getSpeed(v), 1), flush=True)
        if ids and int(snap.time_sec) % 10 == 0:
            e = c.vehicle.getRoadID(ids[0])
            row = sorted((round(c.vehicle.getLanePosition(x)), c.vehicle.getLaneID(x), x.split("_")[0], round(c.vehicle.getSpeed(x),1)) for x in c.edge.getLastStepVehicleIDs(e)) if not e.startswith(":") else []
            print("EDGE", int(snap.time_sec), e, row, flush=True)
        if self.amb and not ids and not hasattr(self, "gone"):
            self.gone = True; print("T", int(snap.time_sec), "ambulance left the map", flush=True)
        self.amb = self.amb or bool(ids)
    def on_run_note(self, note): print("NOTE", note, flush=True)
    def on_incident_started(self, e): print("T", int(e.time_sec), "accident on", e.incident.target_edge_id, flush=True)
    def on_incident_ended(self, e): print("T", int(e.time_sec), "accident cleared", flush=True)
    def on_run_end(self, summary): print("END entered", summary.vehicles_entered, "done", summary.vehicles_completed, "on map", summary.vehicles_on_map, flush=True)
acc = Accident(incident_id=IncidentId(1), target_edge_id=EdgeId("j1s_out"), start_at_sec=20, duration_sec=260, lane_index=0, vehicles=2)
SimulationRunner(RunRequest(RunId(1), sc, ControlMode.ADAPTIVE, incidents=(acc,)), n, [DemandGenerator(s).generate_routes(sc)], sim,
    ControllerFactory.from_settings(s), s.timing, listeners=[W()]).execute()
