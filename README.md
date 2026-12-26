# Weather-Aware Truck Routing

React + Django app that picks the **safest** truck route by weather, load weight
and ETA. Spotter full-stack assessment.

> © 2026 Lakshay Jain. Evaluation only — see `LICENSE`.

## What it does
- Enter origin, destination, departure time, load weight, checkpoint spacing (10/25/50 mi).
- Generates **3 route options** (OSRM). When OSRM offers fewer, the rest go through real
  highway cities beside the corridor (e.g. Los Angeles to Phoenix via Yuma), at most 60%
  slower and at least 20% different. It then samples weather at each checkpoint
  **using the truck's ETA there** (Open-Meteo hourly wind/rain/snow).
- Classifies each checkpoint with the brief's risk ladders **plus the load rules**
  (e.g. 45–54 mph + >30,000 lb → No Travel).
- **Recommends** the best route: fewest Severe miles → fewest High → lowest average
  risk → shortest time.
- Map shows all routes, risk-coloured checkpoints (ETA + weather in popups) and
  per-route summaries; a **0–48 h slider** drives a weather heatmap along the corridor. All
  49 hours arrive with the plan, so sliding redraws instantly with no extra requests.
- Departure is local time at the origin and is matched to the UTC forecast.
- One **batched** weather call per plan; extra routes are fetched in parallel.

Free third-party APIs, no keys: OSRM (routing), Open-Meteo (geocoding + forecast).

## Run locally
```bash
# backend
cd backend && python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt && python manage.py migrate
python manage.py runserver 127.0.0.1:8755
python manage.py test        # 11 tests: risk, recommendation, routes, time zones

# frontend (new terminal)
cd frontend && npm install
VITE_API_BASE=http://127.0.0.1:8755 npm run dev   # open http://127.0.0.1:5173
```

## Live
- App: https://weather-truck-routing-xi-nine.vercel.app
- API: https://weather-truck-routing-api-five.vercel.app/api/health

## Deploy
The live copy runs on Vercel (`backend/vercel.json`, `frontend/vercel.json`). Elsewhere:
- **Backend** → any Python host (Render/Railway/Fly). `Procfile` +
  `requirements.txt` + `runtime.txt` included; `gunicorn weatherroute.wsgi`.
  Set `DEBUG=0`, `ALLOWED_HOSTS=<host>`.
- **Frontend** → Vercel (`vercel.json` included). Set `VITE_API_BASE` to the
  deployed backend URL, then `npm run build`.

## Layout
| path | role |
|---|---|
| `backend/api/risk.py` | weather→risk ladders + load rules (pure, tested) |
| `backend/api/services.py` | OSRM + Open-Meteo clients (batched weather) |
| `backend/api/planner.py` | checkpoints, ETA, per-route summary, recommendation |
| `backend/api/views.py` | `/api/plan`, `/api/heatmap`, `/api/geocode` |
| `frontend/src/App.jsx` | map, route cards, checkpoints, heatmap slider |

## Walkthrough (Loom, for Lakshay to record)
Demo Denver→Salt Lake City (heavy load, winter): show the 3 routes, click
checkpoints (ETA + wind/snow + risk), the recommended-route logic, then the
0–48 h heatmap slider. Then a 2-min code tour: `risk.py` (ladders + load rules),
`planner.py` (ETA sampling + recommendation), `services.py` (one batched weather
call), `App.jsx` (Leaflet + heatmap).
