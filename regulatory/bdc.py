"""BDC availability artifacts: per-tier coverage polygons with the filed
attributes attached, ready for upload to the FCC BDC system.

The polygons come from SpectMap's filing-grade footprint (clear verdicts
only); this module attaches the BDC record attributes — technology code,
max advertised speeds from the plan registry, latency flag,
business/residential code — and writes the upload files plus a
human-readable summary."""

import csv
import io
import logging

log = logging.getLogger(__name__)


def availability_feature(coverage: dict, tier: str, speeds: dict,
                         filing_cfg: dict, provider: dict) -> dict:
    """Wrap a SpectMap coverage FeatureCollection into a BDC-attributed one."""
    src = coverage["features"][0]
    props = dict(src["properties"])
    feature = {
        "type": "Feature",
        "geometry": src["geometry"],
        "properties": {
            "provider_name": provider.get("name"),
            "frn": provider.get("frn"),
            "provider_id": provider.get("provider_id"),
            "brand_name": provider.get("name"),
            "technology": int(filing_cfg.get("technology_code", 70)),
            "max_advertised_download_speed": speeds[tier]["down_mbps"],
            "max_advertised_upload_speed": speeds[tier]["up_mbps"],
            "low_latency": 1 if filing_cfg.get("low_latency", True) else 0,
            "business_residential_code":
                filing_cfg.get("business_residential_code", "X"),
            # Provenance: reproduce this exact footprint from these.
            "tier": tier,
            "grade": props.get("grade"),
            "config_hash": props.get("config_hash"),
            "dem": props.get("dem"),
            "res_m": props.get("res_m"),
            "rx_height_m": props.get("rx_height_m"),
            "area_km2": props.get("area_km2"),
            "simplify_m": props.get("simplify_m"),
        },
    }
    return {"type": "FeatureCollection", "features": [feature]}


def summary_csv(tiers: dict) -> str:
    """One row per filed footprint — the values to key into the BDC portal."""
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["tier", "technology_code", "max_download_mbps",
                     "max_upload_mbps", "low_latency",
                     "business_residential_code", "area_km2",
                     "config_hash", "dem", "polygon_file"])
    for tier, fc in sorted(tiers.items()):
        p = fc["features"][0]["properties"]
        writer.writerow([tier, p["technology"],
                         p["max_advertised_download_speed"],
                         p["max_advertised_upload_speed"], p["low_latency"],
                         p["business_residential_code"], p["area_km2"],
                         p["config_hash"], p["dem"],
                         f"bdc_availability_{tier}.geojson"])
    return buf.getvalue()
