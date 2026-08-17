"""Core unit tests: cycles, plans, tracts, CRM joins, 477 aggregation, QA."""

from datetime import date

import pytest

from regulatory.crm import FileCrmSource, subscribers
from regulatory.cycles import cycle_for, next_cycles, obligation_deadlines
from regulatory.f477 import subscription_rows, subscriptions_csv
from regulatory.plans import load_plans, match_plan, tier_speeds
from regulatory.qa import qa_report
from regulatory.tracts import TractIndex, assign_tracts

REGISTRY = {
    "plans": [
        {"id": "ruby-25", "name": "Ruby 25/5", "tier": "baseline",
         "down_mbps_max": 25, "up_mbps_max": 5, "crm_match": ["ruby"]},
        {"id": "ruby-100", "name": "Ruby 100/20", "tier": "baseline",
         "down_mbps_max": 100, "up_mbps_max": 20, "crm_match": ["ruby 100"]},
        {"id": "ruby-wave", "name": "Ruby Wave 300/50", "tier": "wave",
         "down_mbps_max": 300, "up_mbps_max": 50,
         "crm_match": ["ruby wave", "wave 300"]},
    ],
    "common": {},
}


class TestCycles:
    def test_summer_window(self):
        c = cycle_for(date(2026, 8, 12))
        assert c["as_of"] == "2026-06-30"
        assert c["due"] == "2026-09-01"
        assert c["days_left"] == 20

    def test_winter_window(self):
        c = cycle_for(date(2027, 1, 15))
        assert c["as_of"] == "2026-12-31"
        assert c["due"] == "2027-03-01"

    def test_june_30_boundary(self):
        assert cycle_for(date(2026, 6, 30))["as_of"] == "2026-06-30"
        assert cycle_for(date(2026, 6, 29))["as_of"] == "2025-12-31"

    def test_next_cycles_ordered(self):
        cycles = next_cycles(date(2026, 8, 12), 3)
        assert [c["due"] for c in cycles] == \
            ["2026-09-01", "2027-03-01", "2027-09-01"]

    def test_obligation_deadlines(self):
        obs = [{"id": "bdc", "name": "BDC", "cadence": "semiannual",
                "compiled": True},
               {"id": "fee", "name": "Fee", "cadence": "annual",
                "month": 9, "day": 30}]
        deadlines = obligation_deadlines(obs, date(2026, 8, 12))
        assert deadlines[0]["id"] == "bdc" and deadlines[0]["due"] == "2026-09-01"
        assert deadlines[1]["due"] == "2026-09-30"


class TestPlans:
    def test_real_registry_loads(self):
        registry = load_plans("config/plans.yaml")
        speeds = tier_speeds(registry)
        # Max advertised per tier: Ruby 100/20 for baseline, Ruby Wave for
        # wave. The grandfathered Ruby Legacy plan (legacy: true) is counted
        # in 477 but never in the advertised availability speeds.
        assert speeds["baseline"] == {"down_mbps": 100, "up_mbps": 20}
        assert speeds["wave"] == {"down_mbps": 300, "up_mbps": 50}

    def test_real_registry_legacy_plan_mappings(self):
        registry = load_plans("config/plans.yaml")
        # Every plan name the demo CRM data uses must map onto the registry.
        for name, plan_id in (("Ruby 25/5", "ruby-25"),
                              ("Ruby 50/10", "ruby-50"),
                              ("Ruby 100/20", "ruby-100"),
                              ("Ruby Wave 300/50", "ruby-wave")):
            assert match_plan(registry, name)["id"] == plan_id
        legacy = match_plan(registry, "Ruby Legacy 15/3")
        assert legacy["id"] == "ruby-legacy"
        assert (legacy["down_mbps_max"], legacy["up_mbps_max"]) == (15, 3)
        assert legacy["legacy"] is True

    def test_match_longest_fragment_wins(self):
        # "ruby" (ruby-25) also matches, but the longer "ruby wave" wins.
        plan = match_plan(REGISTRY, "Residential Ruby Wave 300 Unlimited")
        assert plan["id"] == "ruby-wave"

    def test_match_none(self):
        assert match_plan(REGISTRY, "Dial-up Heritage") is None


class TestTracts:
    @pytest.fixture()
    def index(self, tmp_path):
        import json
        tracts = [
            {"geoid": "A", "bbox": [-1.0, -1.0, 0.0, 0.0],
             "polygons": [[[[-1.0, -1.0], [0.0, -1.0], [0.0, 0.0],
                            [-1.0, 0.0], [-1.0, -1.0]]]]},
            {"geoid": "B", "bbox": [0.0, 0.0, 1.0, 1.0],
             "polygons": [[[[0.0, 0.0], [1.0, 0.0], [1.0, 1.0],
                            [0.0, 1.0], [0.0, 0.0]]]]},
        ]
        path = tmp_path / "tracts.json"
        path.write_text(json.dumps(tracts))
        return TractIndex(path)

    def test_lookup(self, index):
        assert index.lookup(-0.5, -0.5) == "A"
        assert index.lookup(0.5, 0.5) == "B"
        assert index.lookup(5.0, 5.0) is None

    def test_assign(self, index):
        records = [{"lat": -0.5, "lon": -0.5}, {"lat": None, "lon": None},
                   {"lat": 9.0, "lon": 9.0}]
        result = assign_tracts(index, records)
        assert result["assigned"] == 1
        assert records[0]["tract"] == "A"
        assert len(result["unassigned"]) == 2


class TestCrm:
    @pytest.fixture()
    def source(self, tmp_path):
        import json
        clients = [
            {"id": 1, "clientType": 1, "addressGpsLat": 39.48,
             "addressGpsLon": -117.05, "firstName": "A", "lastName": "One"},
            {"id": 2, "clientType": 2, "addressGpsLat": 39.49,
             "addressGpsLon": -117.06, "firstName": "B", "lastName": "Two"},
            {"id": 3, "clientType": 1, "addressGpsLat": None,
             "addressGpsLon": None, "firstName": "C", "lastName": "Three"},
        ]
        services = [
            {"id": 10, "clientId": 1, "name": "Ruby 25/5", "status": 1,
             "activeFrom": "2024-01-01T00:00:00-0700", "activeTo": None},
            {"id": 11, "clientId": 2, "name": "Ruby Wave 300/50", "status": 1,
             "activeFrom": "2025-01-01T00:00:00-0700", "activeTo": None},
            # churned before as-of: excluded
            {"id": 12, "clientId": 1, "name": "Ruby 100/20", "status": 2,
             "activeFrom": "2024-01-01T00:00:00-0700",
             "activeTo": "2026-03-01T00:00:00-0700"},
            # started after as-of: excluded
            {"id": 13, "clientId": 3, "name": "Ruby 25/5", "status": 1,
             "activeFrom": "2026-08-01T00:00:00-0700", "activeTo": None},
            # ended AFTER as-of: still counted on the as-of date
            {"id": 14, "clientId": 3, "name": "Ruby 25/5", "status": 2,
             "activeFrom": "2024-01-01T00:00:00-0700",
             "activeTo": "2026-07-15T00:00:00-0700"},
            # unmatched plan name
            {"id": 15, "clientId": 2, "name": "Legacy DSL", "status": 1,
             "activeFrom": "2024-01-01T00:00:00-0700", "activeTo": None},
        ]
        cp, sp = tmp_path / "c.json", tmp_path / "s.json"
        cp.write_text(json.dumps(clients))
        sp.write_text(json.dumps(services))
        return FileCrmSource(cp, sp)

    def test_as_of_reconstruction(self, source):
        result = subscribers(source, REGISTRY, date(2026, 6, 30), {1}, match_plan)
        ids = sorted(r["service_id"] for r in result["records"])
        assert ids == [10, 11, 14]
        assert result["unmatched_plans"] == [{"name": "Legacy DSL", "count": 1}]
        assert [m["client_id"] for m in result["missing_coords"]] == [3]

    def test_business_flag(self, source):
        result = subscribers(source, REGISTRY, date(2026, 6, 30), {1}, match_plan)
        by_service = {r["service_id"]: r for r in result["records"]}
        assert by_service[11]["business"] is True
        assert by_service[10]["business"] is False


class TestF477:
    def test_aggregation(self):
        records = [
            {"tract": "T1", "plan_id": "ruby-25", "business": False},
            {"tract": "T1", "plan_id": "ruby-25", "business": True},
            {"tract": "T1", "plan_id": "ruby-wave", "business": False},
            {"tract": "T2", "plan_id": "ruby-25", "business": False},
            {"tract": None, "plan_id": "ruby-25", "business": False},
        ]
        rows = subscription_rows(records, REGISTRY, 70)
        assert len(rows) == 3
        t1_base = next(r for r in rows if r["tract"] == "T1" and r["down_mbps"] == 25)
        assert t1_base["consumer"] == 1 and t1_base["business"] == 1
        csv_text = subscriptions_csv(rows)
        assert csv_text.splitlines()[0].startswith("census_tract,technology_code")
        assert len(csv_text.strip().splitlines()) == 4


class TestQa:
    def test_outside_footprint_flagged(self):
        fc = {"features": [{"geometry": {"coordinates":
              [[[[0, 0], [1, 0], [1, 1], [0, 1], [0, 0]]]]}}]}
        records = [
            {"client_id": 1, "tier": "baseline", "plan_id": "baseline",
             "lat": 0.5, "lon": 0.5, "tract": "T"},
            {"client_id": 2, "tier": "baseline", "plan_id": "baseline",
             "lat": 5.0, "lon": 5.0, "tract": "T"},
        ]
        report = qa_report(records, {"baseline": fc},
                           {"missing_coords": [], "unmatched_plans": []},
                           {"unassigned": []})
        outside = report["subscribers_outside_footprint"]
        assert [o["client_id"] for o in outside] == [2]
        assert report["clean"] is False

    def test_clean(self):
        report = qa_report([], {}, {"missing_coords": [], "unmatched_plans": []},
                           {"unassigned": []})
        assert report["clean"] is True
