# Weather-Aware Truck Routing

Compares three truck routes by the weather a driver will actually meet on each one, and recommends the safest.

**Live app:** https://weather-aware-truck-routing-coral-nu.vercel.app

Enter an origin, destination, departure time and load. The app finds three different truck routes, works out when the truck reaches each checkpoint, grades the forecast there against the risk table, and explains its choice in one sentence. The map shows every route, checkpoint, risk level and ETA. The 0–48 hour slider moves the weather heatmap and the trucks together.

## Run it

You need Python 3.12+ and Node 22+. No API keys or database.

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
(cd frontend && npm ci)
```

```bash
.venv/bin/python backend/manage.py runserver    # API on :8000 (set DJANGO_DEBUG=1 for error pages)
```

```bash
cd frontend && npm run dev                      # app on :5173, forwards /api to :8000
```

Tests:

```bash
(cd backend && ../.venv/bin/python manage.py test)
(cd frontend && npm test)
```

## How it works

| Step | Where | How |
|---|---|---|
| Three routes | `routing.py` | Valhalla's **truck** profile, using the gross weight. Alternatives come from Valhalla itself and from passing through points either side of the direct line. The fastest is kept, then the ones that best balance new road against extra time. |
| ETAs | `trip.py` | Drive time follows the speed of each stretch of road, not a trip average. Every ETA is in the checkpoint's local time. |
| Weather | `weather.py` | Open-Meteo, hourly, at each checkpoint for the hour the truck is there. |
| Risk | `risk.py` | The assignment's table and load rules, and nothing else. The worst of wind, rain and snow sets the level. |
| Recommendation | `trip.py` | Fewest No Travel, then Severe, then High miles, then lowest average risk, then time. |
| Heatmap | `heatmap.py`, `heat.ts` | A grid of forecasts around the routes, loaded once. The browser works out each pixel's weights once, so moving the slider is only a weighted sum. |

## Decisions the brief left open

- **Boundaries:** a reading exactly on a line takes the higher level (0.25 in/hr of rain is High). The table's own wording wins at the top: 1.00 in/hr of rain is Severe and only *more* than that is No Travel.
- **Wind** is sustained wind. Gusts are shown but not graded, because the table does not mention them.
- **Rain and snow totals** cover the hour *ending* at each timestamp, so 14:20 reads the 15:00 value. Wind is interpolated.
- **Miles at each level:** each checkpoint speaks for the road up to halfway to its neighbours.
- **No Travel:** a route with any No Travel miles always loses to one without. If all three have some, the app says not to leave at that time.
- **Average risk** is weighted by miles, from 0 (Low) to 4 (No Travel).
- **The slider starts at departure**, not at the present moment, so it is useful for trips planned days ahead.
- **Long trips:** the public Valhalla server stops at 1,500 km, so longer trips are cut into stages along an OSRM route and joined.

## Limits

- ETAs are driving time only. They do not include rest breaks required by hours-of-service rules.
- Valhalla, OSRM, Photon and Open-Meteo are used through free public servers with fair-use limits. If Valhalla is busy, OSRM's general road profile stands in and the page says so. Real use would need hosted or paid versions.
- Some trips have fewer than three sensible truck routes. The app then shows the ones that exist.
- Forecast skill drops after a few days, and departures are limited to 12 days ahead.
- The heatmap grid is coarser on long trips, so a checkpoint's own reading is the more exact one.

## Built with

React, TypeScript, Vite, MapLibre GL, Django. Built with Claude Code.
