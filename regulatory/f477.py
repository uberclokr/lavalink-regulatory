"""Form 477 subscription data: subscriber counts by census tract and tier.

The FCC 477 fixed-broadband subscription module wants counts of connections
per census tract, technology, and speed tier, split consumer vs business.
This produces that table from the CRM subscription records after tract
assignment."""

import csv
import io
from collections import defaultdict


def subscription_rows(records: list, registry: dict, technology_code: int) -> list:
    """Aggregate records -> one row per (tract, plan speed tier)."""
    plans = {p["id"]: p for p in registry["plans"]}
    counts: dict = defaultdict(lambda: {"consumer": 0, "business": 0})
    for record in records:
        if not record.get("tract"):
            continue  # surfaced separately in the QA report
        plan = plans[record["plan_id"]]
        key = (record["tract"], plan["down_mbps_max"], plan["up_mbps_max"])
        counts[key]["business" if record["business"] else "consumer"] += 1

    rows = []
    for (tract, down, up), c in sorted(counts.items()):
        rows.append({
            "tract": tract, "technology_code": technology_code,
            "down_mbps": down, "up_mbps": up,
            "consumer": c["consumer"], "business": c["business"],
            "total": c["consumer"] + c["business"],
        })
    return rows


def subscriptions_csv(rows: list) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["census_tract", "technology_code",
                     "max_advertised_download_mbps",
                     "max_advertised_upload_mbps",
                     "consumer_connections", "business_connections",
                     "total_connections"])
    for r in rows:
        writer.writerow([r["tract"], r["technology_code"], r["down_mbps"],
                         r["up_mbps"], r["consumer"], r["business"],
                         r["total"]])
    return buf.getvalue()
