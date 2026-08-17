"""Pre-filing QA: cross-checks that must be clean (or consciously waived)
before uploading.

The load-bearing check: every active subscriber must fall inside the filed
footprint for their tier. BDC rules require locations with current
subscribers to be reported as served — a subscriber outside the clear-only
polygon is direct evidence the footprint under-claims (or that the CRM
coordinates are wrong). Either way a human looks before filing."""


def _point_in_multipolygon(lat: float, lon: float, multipolygon: list) -> bool:
    hits = 0
    for polygon in multipolygon:
        for ring in polygon:
            j = len(ring) - 1
            for i in range(len(ring)):
                xi, yi = ring[i][0], ring[i][1]
                xj, yj = ring[j][0], ring[j][1]
                if (yi > lat) != (yj > lat):
                    if lon < (xj - xi) * (lat - yi) / (yj - yi) + xi:
                        hits += 1
                j = i
    return hits % 2 == 1


def qa_report(records: list, coverage_by_tier: dict, crm_result: dict,
              tract_result: dict) -> dict:
    """Assemble the QA findings for the bundle and the dashboard."""
    outside = []
    for record in records:
        if record.get("lat") is None:
            continue
        fc = coverage_by_tier.get(record["tier"])
        if fc is None:
            continue
        coords = fc["features"][0]["geometry"]["coordinates"]
        if not _point_in_multipolygon(record["lat"], record["lon"], coords):
            outside.append({"client_id": record["client_id"],
                            "tier": record["tier"], "plan_id": record["plan_id"],
                            "lat": record["lat"], "lon": record["lon"]})

    findings = {
        "subscribers_outside_footprint": outside,
        "missing_coords": crm_result["missing_coords"],
        "unmatched_plans": crm_result["unmatched_plans"],
        "unassigned_tracts": [
            {"client_id": r["client_id"], "lat": r.get("lat"), "lon": r.get("lon")}
            for r in tract_result["unassigned"]],
    }
    findings["clean"] = not any(findings[k] for k in
                                ("subscribers_outside_footprint",
                                 "missing_coords", "unmatched_plans",
                                 "unassigned_tracts"))
    findings["counts"] = {k: len(findings[k]) for k in
                          ("subscribers_outside_footprint", "missing_coords",
                           "unmatched_plans", "unassigned_tracts")}
    return findings
