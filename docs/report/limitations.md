# Limitations

## Simulation and results
- **Murree Road is synthetic.** The OpenStreetMap import did not produce a usable network, so the corridor is a
  hand-built approximation with real junction names. The position of Rawal Road Mor on it is an assumption.
- **The headline improvement is against an untuned fixed timer** (40 s greens). Against fixed plans optimised
  with Webster's method from the same demand, adaptive control is at least 20 % better in only 3 of 6 cases
  tested, and slightly worse in one (+1 %). Demand in that comparison is constant and known in advance.
- Demand, turning shares and the vehicle mix are assumed, not surveyed. No field calibration was done.
- **The spillback guard rarely fires:** no link passes the 85 % threshold under the normal demand presets. It was
  observed only in a deliberate blockage experiment.
- Fixed-timer control has no ambulance pre-emption; only adaptive control has it.
- While a junction is pre-empted, the 60 s pedestrian maximum wait is suspended there.

## What the screens show
- **Pedestrians are counts, not people:** the stream carries the number waiting and the signal phase.
- **No real buildings or parks:** no network has building outlines, so the 3D city is generated decoration.
- In 2D, a lane closure highlights **all lanes** of the road; the marker and label name the right incident.
- The Murree Road overview shows 4.7 km at once, so everything is very small; labels stay readable.
- Incident labels can overlap when incidents are close together.
- The web app has no pages for user administration or network import (the API endpoints exist), no CSV/PDF
  export button and no token refresh: a session ends after 60 minutes.

## Operation and security
- **One API process only:** the simulation manager lives in it. At most 4 runs at once.
- Runs in progress are marked FAILED if the API restarts.
- **Login throttling is in memory:** it resets on restart.
- The Docker stack serves **plain HTTP**: the TLS of the deployment diagram is not set up.
- The WebSocket token is a URL parameter. Application and Nginx access logs leave it out; any other proxy in
  front would have to do the same.
- Imported networks can be viewed but not simulated.

## Testing
- How the 3D and 2D views look is not covered by automated tests; it was judged from screenshots.
- Only Microsoft Edge was used for browser checks. Touch input (pinch zoom) was never tried on a device.
- Frame rates for 400 or more vehicles come from a synthetic test; real runs stayed near 150.
- The CI workflow has been checked with `actionlint` and its steps tried locally on Linux, but it has not run on
  GitHub from this environment.
