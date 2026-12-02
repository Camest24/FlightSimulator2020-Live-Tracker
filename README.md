# MSFS Live Tracker

Local web app that shows your Microsoft Flight Simulator 2020 flight live on a satellite
globe. It runs on the same PC as the simulator and is meant to be used from a tablet on
the same network (it's designed for an iPad in landscape, by touch), but any browser works.

The interface is in Spanish.

## What it does

**The map**

- Mapbox globe with Esri satellite imagery, Spanish place names and an atmosphere. Flat
  ground on purpose (no terrain): it stays smooth on the iPad.
- The aircraft is updated ~10 times per second and drawn smoothly at ~30 fps, with its
  trail colored by altitude.
- **3D** button: tilts the map (2D / 3D view). The choice is remembered.
- Real airports, runways and VORs (OurAirports data) within an adjustable radius around
  the aircraft and the destination. Tap an airport for its details and actions.
- The map follows the aircraft. Moving it with your finger releases tracking; with
  "Auto-center" on, it comes back on its own after 5 s.
- "Auto zoom": closer on the ground, farther out in cruise (framing what's left of the
  route).
- "Real night": darkens the map and lights up the cities (NASA Black Marble) wherever
  it's night at the simulator's time.
- Optional grid of coordinates and extended runway centerline for the destination.
- No zoom buttons or compass: everything is done with your fingers.

**Bottom dock**

- One row with the flight bar (progress along the route), altitude, vertical speed,
  ground speed, guidance and a heading rose.
- The "•••" shelf adds distance, estimated arrival (sim time), flight time, fuel with
  endurance, and the next waypoint.
- Speed and altitude chart.

**Routes**

- Search an airport, or tap one on the map, and choose "Direct route". From there,
  "Generate route" chains real VORs or follows airways, and lets you pick among options.
- "MSFS plan" button: imports the flight plan you built on the MSFS world map.
- "Add points" (gear menu): tap the map to add waypoints, with Undo / Done.
- Every runway end has a dot that opens "Approach": a `FINAL xx · N km` point on the
  extended centerline.
- Long-press the map to teleport there, choosing altitude and heading.

**Flight guidance**

- Cruise altitude: the one you pick with ✎, otherwise the MSFS plan's, otherwise an
  estimate based on the flight length and aircraft type.
- Top of climb, top of descent (3:1 rule, taking the destination elevation into
  account) and recommended vertical speed and airspeed.
- Descent table: state and profile chart on one side, table on the other, with the
  aircraft profile chosen automatically (ICAO code, name, engines and weight) or by hand.
- Estimated arrival works even with the aircraft stopped (it assumes a typical cruise
  speed until you pass 40 kt).

**Simulator controls** (gear menu, top bar)

- Sim rate (− / +), aircraft lights, and simulator time.
- Teleport to an airport, choosing the runway: "Approach" puts you on final at 140 kt with
  the gear down; "Takeoff" puts you on the runway threshold, stopped, with the gear down
  and the engines at idle.

**History**

- The flight is archived on its own once you've taken off, landed and stayed stopped for
  ~45 s, with a summary (distance, time, fuel used, landing rate).
- "Flights" tab, grouped by month: tap a flight to see its track on the map. Deleting
  leaves an "Undo" for 6 s. "Numbers" tab with totals. "All on the map" draws every
  flight at once.
- Duplicate copies of the same flight are hidden (not deleted). Flights without real
  distance (teleports) or with fewer than 5 points are not saved.

**Other**

- The app closes on its own when MSFS closes (after saving the flight).
- Live airways (optional, see below).

## Requirements

1. Windows, Python 3.9+.
2. MSFS 2020 (SimConnect is enabled by default). Without it the app starts and waits for
   the simulator; the history still works.
3. A **Mapbox public token** (`pk.…`, free account) in `data/mapbox_token.txt`, a single
   line. Without it the map doesn't load. It's kept out of git on purpose: on another PC,
   copy the file or create a new token.
4. Internet for the satellite imagery and the first download of airports, VORs and city
   lights.

## Installation and usage

Double-click `iniciar.bat` (installs dependencies, frees port 5001 and starts the app).
Or manually:

```
pip install -r requirements.txt
python app.py
```

Opens at http://localhost:5001. From the tablet: `http://YOUR-PC-IP:5001` (find the IP
with `ipconfig`, "IPv4 Address").

The first run downloads airport, runway, VOR and airway data into `data/` so it doesn't
need to be downloaded again.

**Starting with MSFS:** `iniciar-con-msfs.pyw` starts the app in the background (no
window, log in `data/msfs-live.log`). Add it to MSFS's `exe.xml` to launch it with the
simulator.

**Without the simulator:**

```
python app.py --debug              # static aircraft at SKRG, never touches SimConnect (iniciar-debug.bat)
python tools/demo_medellin.py      # full fake flight SKRG -> KMIA in ~13 min (iniciar-demo.bat)
```

## Tests

They don't need MSFS or internet, and never touch `data/`. Double-click `probar.bat`, or:

```
pip install -r requirements-dev.txt
python -m pytest                   # server (Python)
node --test "tests_js/*.test.js"   # page (JavaScript), Node 18+
```

See `tests/LEEME.md` (in Spanish) for what each file covers.

## Live airways (optional)

The route generator uses a fixed airways file by default. The app can also request
airways live from MSFS while you fly, so they match what the simulator has loaded (for
example, an installed Navigraph cycle).

This needs a newer `SimConnect.dll` than the one bundled with the Python library:

1. Install the **MSFS SDK** (free, downloaded from the simulator's Developer Mode). By default it
   lands in `C:\MSFS SDK\SimConnect SDK\lib\SimConnect.dll`, where the app already looks.
2. If it's somewhere else, create `data/simconnect_dll_path.txt` with the full path to
   that `SimConnect.dll`.
3. Restart the app with MSFS running and check `http://localhost:5001/api/live_airways_status`.

Without it, the app works the same with the fixed file.

## Project layout

```
app.py              Flask app, the simulator connection, its state and the HTTP routes
server/             backend logic, split by responsibility
  core.py             shared state (state, route, locks) — read its header before moving code
  geo.py              distances, bearings, cross-track error
  navdata.py          airports, runways, VORs, waypoints and airways
  routing.py          VOR route generator
  flight_store.py     current flight and history, on disk
  msfs_plan.py        reads the .PLN you built on the MSFS world map
  live_airways.py     optional second SimConnect link for live airways
  noche.py            "Real night" tiles (sun shadow and city lights)
templates/          index.html (markup only)
static/css/         main.css
static/js/          the page's JavaScript, 8 classic scripts — load order matters
tools/              demo_medellin.py (fake flight), medir_telemetria.py (telemetry benchmark)
tests/, tests_js/   automated tests
docs/               SPECS, ROADMAP, CODESTYLE (in Spanish)
design/             old design mockups, not part of the app
data/               downloaded data, Mapbox token and saved flights (not in git)
```

Changes under `static/` or `templates/` only need a browser refresh. Python changes need
a server restart (the demo restarts itself).

## Data on disk

- `data/current_flight.json`: the current flight, saved every 10 s.
- `data/flights_history.json`: one summary per flight (~350 bytes each).
- `data/vuelos/<id>.json`: each archived flight's track, simplified to ≤600 points.
- The live trail is capped at 6000 points: past that, the older half is thinned out.
