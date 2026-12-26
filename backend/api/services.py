# Copyright (c) 2026 Lakshay Jain. Evaluation use only. See LICENSE.
"""Thin clients for the three free third-party APIs (no keys needed):
  * OSRM  -- routing with up to 3 alternatives
  * Open-Meteo geocoding -- place name -> lat/lon
  * Open-Meteo forecast  -- hourly wind/rain/snow, BATCHED over many points in
    one request for speed.
"""
from __future__ import annotations

import math
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from functools import lru_cache
from zoneinfo import ZoneInfo

import requests

from .hubs import HUBS

OSRM = "https://router.project-osrm.org"
GEOCODE = "https://geocoding-api.open-meteo.com/v1/search"
FORECAST = "https://api.open-meteo.com/v1/forecast"
TIMEOUT = 25


class UpstreamError(RuntimeError):
    pass


@lru_cache(maxsize=256)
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
            "lat": top["latitude"], "lng": top["longitude"],
            "timezone": top.get("timezone")}


MAX_DETOUR = 1.6       # an added route may take at most 60% longer than the fastest
MAX_OVERLAP = 0.8      # ...and must leave the other routes for at least 20% of its length


def routes(origin: tuple[float, float], dest: tuple[float, float], wanted: int = 3) -> list[dict]:
    """`wanted` distinct driving routes. OSRM often returns only one or two
    alternatives, so the rest go through real highway cities beside the corridor.
    Each: distance_miles, duration_hours, geometry [[lng,lat],...], via (or None)."""
    return list(_routes(tuple(origin), tuple(dest), wanted))


@lru_cache(maxsize=128)
def _routes(origin, dest, wanted):
    found = _osrm([origin, dest], alternatives=wanted)[:wanted]
    if len(found) < wanted:
        limit = min(r["duration_hours"] for r in found) * MAX_DETOUR
        # Cities already on a route we have would only repeat it.
        hubs = [h for h in _hubs_by_detour(origin, dest, limit)
                if not any(_overlap([[h[2], h[1]]], r["geometry"]) for r in found)][:9]
        for i in range(0, len(hubs), 3):               # three at a time, best first
            with ThreadPoolExecutor(3) as pool:
                extras = list(pool.map(lambda h: _via(origin, h, dest), hubs[i:i + 3]))
            for extra in filter(None, extras):
                if (len(found) < wanted and extra["duration_hours"] <= limit
                        and all(_overlap(extra["geometry"], r["geometry"]) <= MAX_OVERLAP for r in found)):
                    found.append(extra)
            if len(found) >= wanted:
                break
    return tuple(found)


def _via(origin, hub, dest):
    try:
        return {**_osrm([origin, hub[1:], dest], timeout=8)[0], "via": hub[0]}
    except UpstreamError:
        return None


def _hubs_by_detour(origin, dest, limit_hours):
    """Highway cities ranked by total drive time origin -> city -> destination,
    from a single OSRM table call per leg."""
    def crow(a, b):
        k = math.cos(math.radians((a[0] + b[0]) / 2))
        return math.hypot(a[0] - b[0], (a[1] - b[1]) * k)
    direct = crow(origin, dest)
    near = [h for h in HUBS if crow(origin, h[1:]) + crow(h[1:], dest) <= direct * 1.5
            and min(crow(origin, h[1:]), crow(h[1:], dest)) > direct * 0.12]
    near = sorted(near, key=lambda h: crow(origin, h[1:]) + crow(h[1:], dest))[:40]
    if not near:
        return []
    cities = [h[1:] for h in near]
    try:
        with ThreadPoolExecutor(2) as pool:
            there = pool.submit(_table, [origin] + cities, sources="0")
            back = pool.submit(_table, [dest] + cities, destinations="0")
            out, back = there.result()[0][1:], [row[0] for row in back.result()[1:]]
    except UpstreamError:
        return []
    timed = [((a + b) / 3600, h) for a, b, h in zip(out, back, near) if a and b]
    return [h for hours, h in sorted(timed) if hours <= limit_hours]


def _table(points, **params):
    coords = ";".join(f"{lng},{lat}" for lat, lng in points)
    try:
        r = requests.get(f"{OSRM}/table/v1/driving/{coords}", params=params, timeout=TIMEOUT)
        r.raise_for_status()
        return r.json()["durations"]
    except (requests.RequestException, KeyError) as e:
        raise UpstreamError(f"routing failed: {e}")


def _overlap(a, b, cell=0.05):
    """Share of route `a` that runs within roughly 3-6 miles of route `b`."""
    near = {(round(x / cell) + i, round(y / cell) + j) for x, y in b for i in (-1, 0, 1) for j in (-1, 0, 1)}
    cells = {(round(x / cell), round(y / cell)) for x, y in a}
    return len(cells & near) / len(cells)


def _osrm(points, alternatives=0, timeout=TIMEOUT) -> list[dict]:
    coords = ";".join(f"{lng},{lat}" for lat, lng in points)
    try:
        r = requests.get(f"{OSRM}/route/v1/driving/{coords}",
                         params={"alternatives": alternatives or "false", "overview": "full", "geometries": "geojson"},
                         timeout=timeout)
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
        "via": None,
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


def to_utc(local: datetime, timezone: str | None, lng: float) -> datetime:
    """The driver types local time at the origin; forecasts are in UTC. Without a
    named zone (raw coordinates) fall back to the solar offset from longitude."""
    if timezone:
        return local.replace(tzinfo=ZoneInfo(timezone)).astimezone(ZoneInfo("UTC")).replace(tzinfo=None)
    return local - timedelta(hours=round(lng / 15))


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
