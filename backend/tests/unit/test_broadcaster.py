"""LiveStreamBroadcaster: fan-out, the drop policy and the message shapes."""

from __future__ import annotations

from synchro.domain.incidents import IncidentEvent, LaneClosure
from synchro.domain.value_objects import MetricSnapshot, PhaseDecisionLog, RunSummary
from synchro.ids import EdgeId, IncidentId, RunId, TlsId
from synchro.runtime.broadcaster import (
    BroadcastFeed,
    LiveStreamBroadcaster,
    Message,
    Subscription,
)
from tests.fakes.fake_simulator import make_network

RUN = RunId(1)
SUMMARY = RunSummary(1.0, 2.0, 3, 4.0, 5, 6, 60)


def silent() -> None:
    pass


def drain(subscription: Subscription) -> list[Message]:
    messages = []
    while (message := subscription.pop()) is not None:
        messages.append(message)
    return messages


def kinds(subscription: Subscription) -> list[str]:
    return [f"{m['type']}{m.get('n', '')}" for m in drain(subscription)]


def push(subscription: Subscription, *items: str) -> None:
    for item in items:
        kind, number = item.rstrip("0123456789"), item[len(item.rstrip("0123456789")) :]
        subscription.push({"type": kind, "n": number})


def test_a_slow_viewer_loses_the_oldest_snapshots_first() -> None:
    viewer = Subscription(RUN, 3, silent)
    push(viewer, "decision1", "snapshot1", "snapshot2", "snapshot3", "metrics4")
    assert kinds(viewer) == ["decision1", "snapshot3", "metrics4"]
    assert viewer.dropped == 2


def test_then_decisions_and_never_incidents_or_the_end() -> None:
    viewer = Subscription(RUN, 2, silent)
    push(viewer, "incident1", "decision1", "status1")  # the decision goes
    push(viewer, "run_end1")  # nothing droppable left: grow rather than lose it
    push(viewer, "snapshot9", "decision9")  # droppable newcomers are refused instead
    assert kinds(viewer) == ["incident1", "status1", "run_end1"]
    assert viewer.dropped == 3


def test_every_viewer_gets_every_message_and_late_ones_the_latest_snapshot() -> None:
    broadcaster = LiveStreamBroadcaster(10)
    woken: list[int] = []
    first = broadcaster.subscribe(RUN, lambda: woken.append(1))
    second = broadcaster.subscribe(RUN, silent)
    broadcaster.publish(RUN, {"type": "snapshot", "t": 1})
    broadcaster.publish(RUN, {"type": "status", "t": 1})
    broadcaster.publish(RunId(2), {"type": "snapshot", "t": 99})
    assert len(drain(first)) == len(drain(second)) == 2 and len(woken) == 2

    late = broadcaster.subscribe(RUN, silent)
    assert drain(late) == [{"type": "snapshot", "t": 1}]
    assert broadcaster.last_status(RUN) == {"type": "status", "t": 1}
    assert broadcaster.viewer_count(RUN) == 3
    for viewer in (first, second, late, late):
        broadcaster.unsubscribe(viewer)
    assert broadcaster.viewer_count(RUN) == 0
    broadcaster.forget(RUN)
    assert broadcaster.last_status(RUN) is None


def feed() -> tuple[BroadcastFeed, Subscription]:
    broadcaster = LiveStreamBroadcaster()
    viewer = broadcaster.subscribe(RUN, silent)
    closure = LaneClosure(incident_id=IncidentId(3), target_edge_id=EdgeId("w_in"))
    return BroadcastFeed(broadcaster, RUN, make_network(), "1x", [closure]), viewer


def test_message_shapes() -> None:
    source, viewer = feed()
    spec = LaneClosure(incident_id=IncidentId(4), target_edge_id=EdgeId("e_in"))
    source.on_started("r.rou.xml")
    source.on_frame({"type": "snapshot", "t": 12.0})
    source.on_state(True, "3x", 12)
    source.on_decision(PhaseDecisionLog(10, TlsId("C"), "SWITCH", 0, 1, 12.0, "why"))
    source.on_metrics(())
    source.on_metrics((MetricSnapshot(10, TlsId("C"), 4, 3.5, 2),))
    source.on_incident_started(IncidentEvent(13.0, spec, "applied"))
    source.on_incident_ended(IncidentEvent(14.0, spec, "cleared"))
    source.on_rejected(IncidentId(3), "no such lane")
    source.on_rejected(IncidentId(99), "unknown")
    started, snapshot, paused, decision, metrics, applied, cleared, known, unknown = drain(viewer)

    assert started == {
        "type": "status",
        "run_id": 1,
        "status": "RUNNING",
        "speed": "1x",
        "paused": False,
        "t": 0.0,
    }
    assert snapshot["type"] == "snapshot"
    assert (paused["paused"], paused["speed"], paused["t"]) == (True, "3x", 12.0)
    junction = make_network().junctions[0]
    assert decision["junction"] == junction.name and decision["to"] == junction.phases[1].name
    assert metrics["t"] == 10 and metrics["samples"][0]["queue_length"] == 4
    assert (applied["state"], cleared["state"], applied["edge"]) == ("applied", "cleared", "e_in")
    assert applied["incident_type"] == "LANE_CLOSURE"
    assert (known["state"], known["edge"], known["reason"]) == ("rejected", "w_in", "no such lane")
    assert "edge" not in unknown


def test_run_end_is_published_on_close_only() -> None:
    source, viewer = feed()
    source.on_run_end(SUMMARY)
    assert drain(viewer) == []  # the persister is closed (results saved) before this feed
    source.close()
    (end,) = drain(viewer)
    assert end["status"] == "COMPLETED" and end["summary"]["vehicles_completed"] == 6

    for outcome, error in (("stopped", "Stopped by user"), ("failed", "boom")):
        source, viewer = feed()
        if outcome == "stopped":
            source.on_stopped(5)
        else:
            source.on_failed("boom")
        source.close()
        (end,) = drain(viewer)
        assert (end["status"], end["summary"], end["error"]) == ("FAILED", None, error)

    source, viewer = feed()
    source.close()  # the run never started
    assert drain(viewer) == []
