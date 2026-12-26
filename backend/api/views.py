# Copyright (c) 2026 Lakshay Jain. Evaluation use only. See LICENSE.
"""HTTP endpoints: geocode, plan (routes + weather + risk + recommendation) and
heatmap (corridor weather for the 0-48h slider)."""
from __future__ import annotations

from datetime import datetime

from rest_framework.decorators import api_view
from rest_framework.response import Response

from . import planner, services


@api_view(["GET"])
def health(_request):
    return Response({"status": "ok"})


@api_view(["GET"])
def geocode_view(request):
    name = request.query_params.get("q", "").strip()
    if not name:
        return Response({"error": "pass ?q=place"}, status=400)
    try:
        return Response(services.geocode(name))
    except services.UpstreamError as e:
        return Response({"error": str(e)}, status=502)


def _resolve(value: str):
    """Accept 'lat,lng' or a place name."""
    value = (value or "").strip()
    if "," in value:
        a, b = value.split(",", 1)
        try:
            return {"name": value, "lat": float(a), "lng": float(b)}
        except ValueError:
            pass
    return services.geocode(value)


@api_view(["POST"])
def plan_view(request):
    d = request.data
    try:
        origin = _resolve(d.get("origin"))
        dest = _resolve(d.get("destination"))
        departure = datetime.fromisoformat(d["departure"])
        load = float(d.get("load_lb", 0) or 0)
        spacing = float(d.get("spacing_miles", 25) or 25)
        if spacing not in (10, 25, 50):
            spacing = 25
    except services.UpstreamError as e:
        return Response({"error": str(e)}, status=502)
    except (KeyError, ValueError, TypeError) as e:
        return Response({"error": f"bad input: {e}"}, status=400)

    try:
        result = planner.plan((origin["lat"], origin["lng"]), (dest["lat"], dest["lng"]),
                              departure, load, spacing, origin.get("timezone"))
    except services.UpstreamError as e:
        return Response({"error": str(e)}, status=502)
    result["origin"], result["destination"] = origin, dest
    result["load_lb"], result["departure"], result["spacing_miles"] = load, departure.isoformat(), spacing
    return Response(result)


@api_view(["POST"])
def heatmap_view(request):
    d = request.data
    try:
        origin = _resolve(d.get("origin"))
        dest = _resolve(d.get("destination"))
        departure = datetime.fromisoformat(d["departure"])
        hour = int(d.get("hour_offset", 0))
    except services.UpstreamError as e:
        return Response({"error": str(e)}, status=502)
    except (KeyError, ValueError, TypeError) as e:
        return Response({"error": f"bad input: {e}"}, status=400)
    try:
        return Response(planner.heatmap((origin["lat"], origin["lng"]),
                                        (dest["lat"], dest["lng"]), departure, hour, timezone=origin.get("timezone")))
    except services.UpstreamError as e:
        return Response({"error": str(e)}, status=502)
