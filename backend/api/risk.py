# Copyright (c) 2026 Lakshay Jain. Evaluation use only. See LICENSE.
"""Weather-to-risk classification and the load rules.

This is the heart of the assessment, kept pure (no I/O) so it is easy to test
against the thresholds in the brief.
"""
from __future__ import annotations

from dataclasses import dataclass

# Risk levels in increasing severity. "No Travel" is the hard stop.
LEVELS = ["Low", "Moderate", "High", "Severe", "No Travel"]
RANK = {name: i for i, name in enumerate(LEVELS)}

# (upper-exclusive bound, level) ladders from the brief.
WIND = [(25, "Low"), (35, "Moderate"), (45, "High"), (55, "Severe"), (float("inf"), "No Travel")]
RAIN = [(0.10, "Low"), (0.25, "Moderate"), (0.50, "High"), (1.00, "Severe"), (float("inf"), "No Travel")]
SNOW = [(0.5, "Low"), (1.0, "Moderate"), (2.0, "High"), (3.0, "Severe"), (float("inf"), "No Travel")]


def _classify(value: float, ladder) -> str:
    for bound, level in ladder:
        if value < bound:
            return level
    return "No Travel"


@dataclass
class Weather:
    wind_mph: float
    rain_in_hr: float
    snow_in_hr: float


def checkpoint_risk(w: Weather, load_lb: float) -> tuple[str, dict]:
    """Return (overall_level, detail). Overall = worst of wind/rain/snow, then
    the load rules can push it higher."""
    parts = {
        "wind": _classify(w.wind_mph, WIND),
        "rain": _classify(w.rain_in_hr, RAIN),
        "snow": _classify(w.snow_in_hr, SNOW),
    }
    level = max(parts.values(), key=lambda n: RANK[n])

    # Load rules (applied on wind, per the brief).
    load_rule = None
    if w.wind_mph >= 55:
        level, load_rule = "No Travel", ">=55 mph: no travel for any load"
    elif 45 <= w.wind_mph <= 54 and load_lb > 30_000:
        level, load_rule = "No Travel", "45-54 mph + >30,000 lb: no travel"
    elif 35 <= w.wind_mph <= 44 and load_lb > 40_000:
        level = max(level, "Severe", key=lambda n: RANK[n])
        load_rule = "35-44 mph + >40,000 lb: severe"

    return level, {"by_variable": parts, "load_rule": load_rule}
