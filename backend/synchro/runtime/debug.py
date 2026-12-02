"""Debug access to controller internals through a CHECKED downcast.

The runner holds every controller as the base type ``SignalController``. Reading the adaptive
controller's ``last_scores`` needs the concrete type, so we narrow with ``isinstance`` and fail loudly
on the wrong type. ``typing.cast`` is deliberately NOT used: it only silences the type checker and
does nothing at run time, so a FixedTimerController would slip through and fail later with an
AttributeError far from the cause.
"""

from __future__ import annotations

from collections.abc import Mapping

from synchro.control.adaptive_controller import AdaptiveController
from synchro.control.signal_controller import SignalController


def as_adaptive(controller: SignalController) -> AdaptiveController:
    """Return ``controller`` as an AdaptiveController, or raise TypeError.

    SC: downcasting (narrowing reference) — checked with isinstance; the wrong type raises TypeError,
    the Python counterpart of Java's ClassCastException from ``(AdaptiveController) controller``.
    """
    if not isinstance(controller, AdaptiveController):
        raise TypeError(
            f"{type(controller).__name__} for {controller.junction.tls_id} is not an "
            "AdaptiveController; phase scores exist only in adaptive mode"
        )
    return controller


def last_scores(controller: SignalController) -> Mapping[int, float]:
    """Phase scores of the adaptive controller's most recent decision."""
    return as_adaptive(controller).last_scores
