# Copyright (c) 2026 Lakshay Jain. Evaluation use only. See LICENSE.
"""Thin clients for the three free third-party APIs (no keys needed):
  * OSRM  -- routing with up to 3 alternatives
  * Open-Meteo geocoding -- place name -> lat/lon
  * Open-Meteo forecast  -- hourly wind/rain/snow, BATCHED over many points in
    one request for speed.
"""
from __future__ import annotations

import math
from datetime import datetime, timedelta

import requests

OSRM = "https://router.project-osrm.org"
GEOCODE = "https://geocoding-api.open-meteo.com/v1/search"
FORECAST = "https://api.open-meteo.com/v1/forecast"
TIMEOUT = 25


class UpstreamError(RuntimeError):
    pass


def geocode(name: str) -> dict:
    try:
        r = requests.get(GEOCODE, params={"name": name, "count": 1, "country": "US"}, timeout=TIMEOUT)
        r.raise_for_status()
        res = r.json().get("results")
    except requests.RequestException as e:
        raise UpstreamError(f"geocoding failed: {e}")
    if not res:
        raise UpstreamError(f"could not find location: {name!r}")
    top = res[0]
    return {"name": f"{top['name']}, {top.get('admin1', '')}".strip(", "),
            "lat": top["latitude"], "lng": top["longitude"]}


def routes(origin: tuple[float, float], dest: tuple[float, float]) -> list[dict]:
    """Up to 3 driving alternatives. Each: distance_miles, duration_hours,
    geometry [[lng,lat],...]."""
    coords = f"{origin[1]},{origin[0]};{dest[1]},{dest[0]}"
    try:
        r = requests.get(f"{OSRM}/route/v1/driving/{coords}",
                         params={"alternatives": 3, "overview": "full", "geometries": "geojson"},
                         timeout=TIMEOUT)
        r.raise_for_status()
        data = r.json()
    except requests.RequestException as e:
        raise UpstreamError(f"routing failed: {e}")
    if data.get("code") != "Ok" or not data.get("routes"):
        raise UpstreamError(f"no route found ({data.get('code')})")
    return [{
        "distance_miles": rt["distance"] / 1609.344,
        "duration_hours": rt["duration"] / 3600.0,
        "geometry": rt["geometry"]["coordinates"],
    } for rt in data["routes"]]


def forecast_batch(points: list[tuple[float, float]], start: datetime, hours: int = 72) -> list[dict]:
    """One batched call for many lat/lon points. Returns, per point, parallel
    hourly arrays of time/wind/rain/snow so the caller can pick the hour nearest
    each checkpoint's ETA."""
    if not points:
        return []
    lats = ",".join(f"{p[0]:.4f}" for p in points)
    lngs = ",".join(f"{p[1]:.4f}" for p in points)
    params = {
        "latitude": lats, "longitude": lngs,
        "hourly": "wind_speed_10m,rain,snowfall",
        "wind_speed_unit": "mph", "precipitation_unit": "inch",
        "start_date": start.date().isoformat(),
        "end_date": (start + timedelta(hours=hours + 24)).date().isoformat(),
        "timezone": "UTC",
    }
    try:
        r = requests.get(FORECAST, params=params, timeout=TIMEOUT)
        r.raise_for_status()
        data = r.json()
    except requests.RequestException as e:
        raise UpstreamError(f"weather failed: {e}")
    # Open-Meteo returns a list when multiple points are requested, else a dict.
    if isinstance(data, dict):
        data = [data]
    return [{
        "time": d["hourly"]["time"],
        "wind": d["hourly"]["wind_speed_10m"],
        "rain": d["hourly"]["rain"],
        "snow": d["hourly"]["snowfall"],
    } for d in data]


def nearest_hour_index(times: list[str], when: datetime) -> int:
    """Index of the hourly slot closest to `when` (times are ISO, hourly)."""
    target = when.replace(minute=0, second=0, microsecond=0, tzinfo=None)
    best_i, best_d = 0, math.inf
    for i, t in enumerate(times):
        dt = datetime.fromisoformat(t)
        d = abs((dt - target).total_seconds())
        if d < best_d:
            best_i, best_d = i, d
    return best_i
