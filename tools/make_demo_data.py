#!/usr/bin/env python3
"""Generate a fictional demo dataset so the app runs end-to-end with no
UISP CRM, no SpectMap, and no TIGER download — the same "Ruby Valley
Wireless" fiction as spectmap's demo network. Run from the repo root:

    python tools/make_demo_data.py

Writes data/demo_clients.json, demo_services.json, demo_coverage_*.geojson,
demo_aps.geojson, demo_tracts.json. Everything is fictional; no real
customer or network data is involved."""

import json
import random
from pathlib import Path

random.seed(42)
OUT = Path("data")

# Canon RVW sites (fictional, central Nevada — matches spectmap's demo).
RBY = (39.4700, -117.0900)   # Ruby Peak — core POP, 5 GHz baseline sectors
JSP = (39.5450, -117.0600)   # Jasper Butte — 60 GHz Wave site


def square(lat, lon, half_deg):
    return [[[lon - half_deg, lat - half_deg], [lon + half_deg, lat - half_deg],
             [lon + half_deg, lat + half_deg], [lon - half_deg, lat + half_deg],
             [lon - half_deg, lat - half_deg]]]


def coverage(tier, polys, area_km2, ap_count):
    return {"type": "FeatureCollection", "features": [{
        "type": "Feature",
        "geometry": {"type": "MultiPolygon", "coordinates": polys},
        "properties": {"tier": tier, "grade": "clear", "rx_height_m": 6.0,
                       "dem": "demo_dem.tif", "res_m": 33.0,
                       "config_hash": "demo0000cafe", "ap_count": ap_count,
                       "area_km2": area_km2, "simplify_m": 0,
                       "computed_s": 0.0, "cached": False}}]}


def main():
    # Baseline: a broad footprint around Ruby Peak plus a lobe toward Jasper
    # Butte; Wave: a tighter footprint around the Jasper Butte 60 GHz site.
    base_polys = [square(39.480, -117.070, 0.030), square(39.520, -117.045, 0.014)]
    wave_polys = [square(JSP[0], JSP[1], 0.010)]
    (OUT / "demo_coverage_baseline.geojson").write_text(
        json.dumps(coverage("baseline", base_polys, 41.7, 2)))
    (OUT / "demo_coverage_wave.geojson").write_text(
        json.dumps(coverage("wave", wave_polys, 3.8, 1)))

    aps = {"type": "FeatureCollection", "features": []}
    sectors = [("AP1.RBY.RVW", "Ruby Peak", RBY, 0.0, "am-5g19-120", 5680, 40, 18, 28, 19),
               ("AP2.RBY.RVW", "Ruby Peak", RBY, 180.0, "am-5g19-120", 5785, 40, 18, 28, 19),
               ("AP1.JSP.RVW", "Jasper Butte", JSP, 90.0, "wave-ap", 60480, 2160, 12, 20, 32)]
    for name, site, (lat, lon), az, model, freq, width, agl, tx, gain in sectors:
        aps["features"].append({
            "type": "Feature",
            "geometry": {"type": "Point", "coordinates": [lon, lat]},
            "properties": {"name": name, "site_name": site, "model": model,
                           "model_name": model, "azimuth": az,
                           "frequency": freq, "channel_width": width,
                           "height_agl": agl, "tx_power": tx,
                           "antenna_gain": gain, "beamwidth": 120,
                           "wireless_mode": "ap-ptmp"}})
    (OUT / "demo_aps.geojson").write_text(json.dumps(aps))

    # Four synthetic census tracts tiling the area (fictional NV geoids).
    tracts = []
    for i, (dlat, dlon) in enumerate([(0.0, 0.0), (0.0, 0.055),
                                      (0.055, 0.0), (0.055, 0.055)]):
        west, south = -117.100 + dlon, 39.450 + dlat
        east, north = west + 0.055, south + 0.055
        ring = [[west, south], [east, south], [east, north], [west, north],
                [west, south]]
        tracts.append({"geoid": f"3200000000{i}", "bbox": [west, south, east, north],
                       "polygons": [[ring]]})
    (OUT / "demo_tracts.json").write_text(json.dumps(tracts))

    plans = [("Ruby 25/5", 0.28), ("Ruby 50/10", 0.24), ("Ruby 100/20", 0.18),
             ("Ruby Wave 300/50", 0.20), ("Ruby Legacy 15/3", 0.10)]
    clients, services = [], []
    for cid in range(1, 45):
        r = random.random()
        acc, plan_name = 0.0, plans[0][0]
        for name, weight in plans:
            acc += weight
            if r <= acc:
                plan_name = name
                break
        inside_wave = plan_name == "Ruby Wave 300/50"
        if inside_wave:
            lat = JSP[0] + random.uniform(-0.009, 0.009)
            lon = JSP[1] + random.uniform(-0.009, 0.009)
        else:
            lat = 39.480 + random.uniform(-0.028, 0.028)
            lon = -117.070 + random.uniform(-0.028, 0.028)
        client = {"id": cid, "firstName": "Demo", "lastName": f"Client{cid}",
                  "clientType": 2 if cid % 11 == 0 else 1,
                  "addressGpsLat": round(lat, 6), "addressGpsLon": round(lon, 6)}
        if cid % 17 == 0:
            client["addressGpsLat"] = client["addressGpsLon"] = None  # QA: no coords
        if cid == 7:  # QA: subscriber outside the filed footprint
            client["addressGpsLat"], client["addressGpsLon"] = 39.430, -116.960
        clients.append(client)
        service = {"id": 1000 + cid, "clientId": cid, "name": plan_name,
                   "status": 1, "activeFrom": "2024-05-01T00:00:00-0700",
                   "activeTo": None}
        if cid % 13 == 0:  # churned before the as-of date
            service["status"] = 2
            service["activeTo"] = "2026-03-15T00:00:00-0700"
        services.append(service)
    (OUT / "demo_clients.json").write_text(json.dumps(clients, indent=1))
    (OUT / "demo_services.json").write_text(json.dumps(services, indent=1))
    print("demo data written to data/")


if __name__ == "__main__":
    main()
