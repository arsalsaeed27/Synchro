"""How emergency response to accidents behaves: the only place these numbers are written."""

from __future__ import annotations

from typing import Final

DISPATCH_DELAY_SEC: Final = 90  # from the start of an accident until the ambulance sets off
CLEARS_SOONER_SHARE: Final = 0.5  # share of the remaining time cut once the ambulance arrives
PARK_BEFORE_WRECK_M: Final = 12.0  # the ambulance stops this far behind the nearest wreck
