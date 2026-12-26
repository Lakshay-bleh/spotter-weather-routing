# Copyright (c) 2026 Lakshay Jain. Evaluation use only. See LICENSE.
"""Risk-classification and recommendation tests — the correctness core, run
offline (no API calls)."""
from datetime import datetime
from unittest import mock

from django.test import TestCase
from rest_framework.test import APIClient

from api import planner, services
from api.risk import Weather, checkpoint_risk


class RiskTests(TestCase):
    def test_wind_ladder(self):
        self.assertEqual(checkpoint_risk(Weather(10, 0, 0), 1000)[0], "Low")
        self.assertEqual(checkpoint_risk(Weather(30, 0, 0), 1000)[0], "Moderate")
        self.assertEqual(checkpoint_risk(Weather(40, 0, 0), 1000)[0], "High")
        self.assertEqual(checkpoint_risk(Weather(50, 0, 0), 1000)[0], "Severe")
        self.assertEqual(checkpoint_risk(Weather(60, 0, 0), 1000)[0], "No Travel")

    def test_rain_and_snow_ladders(self):
        self.assertEqual(checkpoint_risk(Weather(0, 0.3, 0), 1000)[0], "High")
        self.assertEqual(checkpoint_risk(Weather(0, 1.5, 0), 1000)[0], "No Travel")
        self.assertEqual(checkpoint_risk(Weather(0, 0, 0.7), 1000)[0], "Moderate")
        self.assertEqual(checkpoint_risk(Weather(0, 0, 3.5), 1000)[0], "No Travel")

    def test_overall_is_worst_variable(self):
        # Low wind, high rain -> High overall.
        self.assertEqual(checkpoint_risk(Weather(10, 0.3, 0), 1000)[0], "High")

    def test_load_rules(self):
        # 45-54 mph + >30,000 lb -> No Travel.
        self.assertEqual(checkpoint_risk(Weather(50, 0, 0), 31_000)[0], "No Travel")
        # 35-44 mph + >40,000 lb -> Severe.
        self.assertEqual(checkpoint_risk(Weather(40, 0, 0), 41_000)[0], "Severe")
        # Same wind, light load -> only High.
        self.assertEqual(checkpoint_risk(Weather(40, 0, 0), 20_000)[0], "High")
        # >=55 mph -> No Travel regardless of load.
        self.assertEqual(checkpoint_risk(Weather(55, 0, 0), 100)[0], "No Travel")


class RecommendTests(TestCase):
    def _route(self, severe, high, avg, hours, no_travel=False):
        return {"summary": {"severe_miles": severe, "high_miles": high, "avg_risk": avg,
                            "no_travel": no_travel}, "duration_hours": hours}

    def test_prefers_fewest_severe_then_high_then_risk_then_time(self):
        routes = [
            self._route(50, 10, 1.0, 8),   # most severe
            self._route(0, 40, 1.5, 10),   # no severe but lots of high
            self._route(0, 10, 1.2, 12),   # no severe, least high -> winner
        ]
        self.assertEqual(planner._recommend(routes), 2)

    def test_no_travel_routes_sort_last(self):
        routes = [self._route(0, 0, 0.5, 5, no_travel=True), self._route(10, 0, 1.0, 9)]
        self.assertEqual(planner._recommend(routes), 1)


class PlanApiTests(TestCase):
    def setUp(self):
        self.client = APIClient()

    def test_health(self):
        self.assertEqual(self.client.get("/api/health").status_code, 200)

    def test_plan_with_mocked_upstreams(self):
        geom = [[-87.6, 41.8], [-90.0, 39.0], [-96.8, 32.8]]
        routes = [{"distance_miles": 900.0, "duration_hours": 15.0, "geometry": geom}]
        # Flat calm weather at every point.
        wx = [{"time": [f"2026-12-26T{h:02d}:00" for h in range(24)],
               "wind": [10] * 24, "rain": [0] * 24, "snow": [0] * 24} for _ in range(10)]
        with mock.patch("api.planner.services.routes", return_value=routes), \
             mock.patch("api.planner.services.forecast_batch", return_value=wx):
            resp = self.client.post("/api/plan", {
                "origin": "41.8,-87.6", "destination": "32.8,-96.8",
                "departure": "2026-12-26T08:00", "load_lb": 25000, "spacing_miles": 25,
            }, format="json")
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertEqual(len(body["routes"]), 1)
        self.assertTrue(body["routes"][0]["recommended"])
        self.assertGreater(len(body["routes"][0]["checkpoints"]), 1)
        self.assertEqual(body["routes"][0]["summary"]["severe_miles"], 0.0)


class RoutesTests(TestCase):
    def setUp(self):
        services._routes.cache_clear()

    def _rt(self, hours, lng):
        return {"distance_miles": hours * 60, "duration_hours": hours, "via": None,
                "geometry": [[lng + i / 1000, 35 + i / 10] for i in range(40)]}

    def test_fills_up_to_three_distinct_routes(self):
        hubs = [("Same Road", 36.0, -99.0), ("Too Slow", 36.0, -98.0), ("A", 36.0, -97.0), ("B", 36.0, -96.0)]
        by_hub = {-99.0: self._rt(11, -100), -98.0: self._rt(30, -98), -97.0: self._rt(12, -97), -96.0: self._rt(13, -96)}
        def osrm(points, alternatives=0, timeout=None):
            return [self._rt(10, -100)] if len(points) == 2 else [by_hub[points[1][1]]]
        with mock.patch("api.services._osrm", side_effect=osrm), \
             mock.patch("api.services._hubs_by_detour", return_value=hubs):
            got = services.routes((35, -100), (39, -100))
        self.assertEqual([r["via"] for r in got], [None, "A", "B"])


class TimeTests(TestCase):
    def test_departure_is_local_to_origin(self):
        six_am = datetime(2026, 12, 26, 6)
        self.assertEqual(services.to_utc(six_am, "America/Denver", -105), datetime(2026, 12, 26, 13))
        self.assertEqual(services.to_utc(six_am, None, -105), datetime(2026, 12, 26, 13))

    def test_heat_frames_cover_0_to_48_hours_from_departure(self):
        times = [f"2026-12-{26 + h // 24:02d}T{h % 24:02d}:00" for h in range(96)]
        wx = [{"time": times, "wind": [60 if h == 15 else 5 for h in range(96)], "rain": [0] * 96, "snow": [0] * 96}]
        ranks = planner._heat_frames([(39.7, -105.0)], wx, datetime(2026, 12, 26, 13), 0)[0]["ranks"]
        self.assertEqual(len(ranks), 49)
        self.assertEqual([h for h, r in enumerate(ranks) if r], [2])
