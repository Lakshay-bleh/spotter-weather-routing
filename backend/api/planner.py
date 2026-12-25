# Copyright (c) 2026 Lakshay Jain. Evaluation use only. See LICENSE.
"""Turns raw routes + weather into checkpoints, per-route risk summaries and a
recommendation, following the brief's preference order."""
from __future__ import annotations

import math
from datetime import datetime, timedelta

from . import services
from .risk import RANK, Weather, checkpoint_risk

EARTH_MI = 3958.7613


def _haversine(a, b):
    lat1, lon1, lat2, lon2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    dlat, dlon = lat2 - lat1, lon2 - lon1
    h = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    return 2 * EARTH_MI * math.asin(math.sqrt(h))


def _checkpoints(geometry, spacing_miles):
    """Walk the [lng,lat] geometry and drop a checkpoint every `spacing` miles,
    returning (lat, lng, miles_from_start). Always includes start and end."""
    pts = [(geometry[0][1], geometry[0][0], 0.0)]
    travelled = 0.0
    since = 0.0
    last = (geometry[0][1], geometry[0][0])
    for lng, lat in geometry[1:]:
        here = (lat, lng)
        step = _haversine(last, here)
        travelled += step
        since += step
        last = here
        if since >= spacing_miles:
            pts.append((lat, lng, travelled))
            since = 0.0
    end = (geometry[-1][1], geometry[-1][0])
    if _haversine((pts[-1][0], pts[-1][1]), end) > 1:
        pts.append((end[0], end[1], travelled))
    return pts


def plan(origin, dest, departure: datetime, load_lb: float, spacing_miles: float = 25.0):
    """Full plan: 3 (or fewer) routes with weather-scored checkpoints and a
    recommendation. One OSRM call and one batched weather call."""
    raw = services.routes(origin, dest)

    # Build checkpoints for every route, collect all points, one weather call.
    per_route_cps = []
    all_points = []
    for rt in raw:
        cps = _checkpoints(rt["geometry"], spacing_miles)
        per_route_cps.append(cps)
        all_points.extend((lat, lng) for lat, lng, _ in cps)

    weather = services.forecast_batch(all_points, departure, hours=72)

    results = []
    wi = 0
    for rt, cps in zip(raw, per_route_cps):
        avg_speed = rt["distance_miles"] / rt["duration_hours"] if rt["duration_hours"] else 50.0
        checkpoints = []
        miles_by_level = {k: 0.0 for k in RANK}
        risk_score_sum = 0.0
        no_travel = False
        prev_miles = 0.0
        for (lat, lng, miles) in cps:
            wx = weather[wi]; wi += 1
            eta = departure + timedelta(hours=miles / avg_speed if avg_speed else 0)
            idx = services.nearest_hour_index(wx["time"], eta)
            w = Weather(wind_mph=wx["wind"][idx] or 0.0,
                        rain_in_hr=wx["rain"][idx] or 0.0,
                        snow_in_hr=wx["snow"][idx] or 0.0)
            level, detail = checkpoint_risk(w, load_lb)
            segment = miles - prev_miles
            prev_miles = miles
            miles_by_level[level] += segment
            risk_score_sum += RANK[level] * max(segment, 0.0)
            if level == "No Travel":
                no_travel = True
            checkpoints.append({
                "lat": lat, "lng": lng, "miles_from_start": round(miles, 1),
                "eta": eta.isoformat(timespec="minutes"),
                "wind_mph": round(w.wind_mph, 1), "rain_in_hr": round(w.rain_in_hr, 3),
                "snow_in_hr": round(w.snow_in_hr, 3), "risk": level, "detail": detail,
            })
        dist = rt["distance_miles"]
        results.append({
            "distance_miles": round(dist, 1),
            "duration_hours": round(rt["duration_hours"], 2),
            "geometry": rt["geometry"],
            "checkpoints": checkpoints,
            "summary": {
                "severe_miles": round(miles_by_level["Severe"], 1),
                "high_miles": round(miles_by_level["High"], 1),
                "moderate_miles": round(miles_by_level["Moderate"], 1),
                "low_miles": round(miles_by_level["Low"], 1),
                "no_travel": no_travel,
                "avg_risk": round(risk_score_sum / dist, 3) if dist else 0.0,
            },
        })

    recommended = _recommend(results)
    for i, r in enumerate(results):
        r["recommended"] = (i == recommended)
    return {"routes": results, "recommended_index": recommended}


def _recommend(routes) -> int:
    """Preference order: fewest Severe miles, then High miles, then average
    risk, then travel time. No-Travel routes sort last."""
    def key(i_r):
        _, r = i_r
        s = r["summary"]
        return (s["no_travel"], s["severe_miles"], s["high_miles"], s["avg_risk"], r["duration_hours"])
    return min(enumerate(routes), key=key)[0]


def heatmap(origin, dest, departure: datetime, hour_offset: int, spacing_miles: float = 15.0):
    """Corridor weather for the 0-48h slider: sample the best-looking route at a
    fixed future hour (not ETA) and return points with wind/precip + risk so the
    UI can draw a heatmap for any forecast hour."""
    raw = services.routes(origin, dest)
    geom = raw[0]["geometry"]
    cps = _checkpoints(geom, spacing_miles)
    weather = services.forecast_batch([(lat, lng) for lat, lng, _ in cps], departure, hours=72)
    when = departure + timedelta(hours=hour_offset)
    points = []
    for (lat, lng, miles), wx in zip(cps, weather):
        idx = services.nearest_hour_index(wx["time"], when)
        w = Weather(wx["wind"][idx] or 0.0, wx["rain"][idx] or 0.0, wx["snow"][idx] or 0.0)
        level, _ = checkpoint_risk(w, 0)
        points.append({
            "lat": lat, "lng": lng,
            "wind_mph": round(w.wind_mph, 1),
            "precip_in_hr": round(max(w.rain_in_hr, w.snow_in_hr), 3),
            "risk": level, "weight": RANK[level] / 4.0,
        })
    return {"when": when.isoformat(timespec="minutes"), "points": points}
