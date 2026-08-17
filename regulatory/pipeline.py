"""The compile pipeline: one run produces the complete semiannual bundle.

Steps: SpectMap footprints -> BDC availability artifacts -> CRM subscribers
-> tract assignment -> Form 477 counts -> QA cross-checks -> supporting
docs -> archived bundle with manifest. Progress is reported through a
callback so the UI can show a live step list."""

import json
import logging
from datetime import date
from pathlib import Path

from . import bdc, docsgen, f477, filings, qa
from .crm import subscribers
from .plans import match_plan, tier_speeds
from .tracts import TractIndex, assign_tracts

log = logging.getLogger(__name__)

STEPS = ["spectmap", "coverage", "bdc", "crm", "tracts", "f477", "qa",
         "docs", "bundle"]


def compile_cycle(config: dict, registry: dict, spectmap, crm_source,
                  as_of: str, progress=lambda step, detail="": None) -> dict:
    """Run the full pipeline for one as-of date. Returns the manifest."""
    filing_cfg = config["filing"]
    provider = config["provider"]
    speeds = tier_speeds(registry)

    progress("spectmap", "checking SpectMap")
    sm_status = spectmap.get_status()
    aps = spectmap.get_aps()

    coverage_by_tier, availability = {}, {}
    for tier in sorted(speeds):
        progress("coverage", f"computing {tier} footprint")
        coverage = spectmap.get_coverage(
            tier, simplify_m=float(filing_cfg.get("simplify_m", 0)))
        if not coverage["features"][0]["geometry"]["coordinates"]:
            raise RuntimeError(f"SpectMap returned an empty {tier} footprint")
        coverage_by_tier[tier] = coverage
        progress("bdc", f"attributing {tier} records")
        availability[tier] = bdc.availability_feature(
            coverage, tier, speeds, filing_cfg, provider)

    progress("crm", "fetching subscribers from CRM")
    statuses = set(config["uisp_crm"].get("subscription_statuses", [1]))
    crm_result = subscribers(crm_source, registry, date.fromisoformat(as_of),
                             statuses, match_plan)
    records = crm_result["records"]

    progress("tracts", "assigning census tracts")
    index = TractIndex(config["data"]["tracts_file"])
    tract_result = assign_tracts(index, records)

    progress("f477", "aggregating Form 477 counts")
    rows = f477.subscription_rows(records, registry,
                                  int(filing_cfg.get("technology_code", 70)))

    progress("qa", "running pre-filing cross-checks")
    report = qa.qa_report(records, availability, crm_result, tract_result)

    progress("docs", "generating supporting documents")
    methodology = docsgen.methodology_html(provider, as_of, availability,
                                           speeds, aps, filing_cfg)
    certification = docsgen.certification_html(provider, config["engineer"],
                                               as_of, availability)

    progress("bundle", "writing filing bundle")
    files = {
        "bdc_availability_summary.csv": bdc.summary_csv(availability),
        "form477_subscriptions.csv": f477.subscriptions_csv(rows),
        "methodology.html": methodology,
        "certification.html": certification,
        "qa_report.json": report,
        # Input snapshots: exactly what this bundle was compiled from.
        "input_aps.geojson": aps,
        "input_spectmap_status.json": sm_status,
        "input_subscribers.json": {
            "as_of": as_of, "count": len(records),
            "records": records,
            "unmatched_plans": crm_result["unmatched_plans"],
        },
        "form477_rows.json": rows,
    }
    for tier, fc in availability.items():
        files[f"bdc_availability_{tier}.geojson"] = fc

    directory = filings.bundle_dir(config["data"]["filings_dir"], as_of)
    manifest = filings.write_bundle(directory, files)

    # Auto-check the compile step on the cycle checklist.
    filings.update_checklist(directory, "compile", True,
                             f"compiled {manifest['generated_at']}")
    log.info("bundle written: %s (%d files)", directory, len(manifest["files"]))
    return {"manifest": manifest, "qa": report,
            "subscribers": len(records),
            "tiers": {tier: fc["features"][0]["properties"]["area_km2"]
                      for tier, fc in coverage_by_tier.items()}}


def recheck_cycle(config: dict, registry: dict, crm_source, as_of: str) -> dict:
    """Refresh the CRM-derived half of an existing bundle: re-pull
    subscribers, re-assign tracts, re-aggregate 477, re-run QA — against the
    ARCHIVED coverage polygons, no SpectMap round-trip. This is how a QA
    warning gets cleared after fixing coordinates or plan mappings in
    UISP/CRM, without pretending the footprint changed."""
    directory = filings.bundle_dir(config["data"]["filings_dir"], as_of)
    availability = {}
    for path in sorted(Path(directory).glob("bdc_availability_*.geojson")):
        tier = path.stem.replace("bdc_availability_", "")
        availability[tier] = json.loads(path.read_text())
    if not availability:
        raise RuntimeError(f"no bundle for {as_of}; compile first")

    statuses = set(config["uisp_crm"].get("subscription_statuses", [1]))
    crm_result = subscribers(crm_source, registry, date.fromisoformat(as_of),
                             statuses, match_plan)
    records = crm_result["records"]

    index = TractIndex(config["data"]["tracts_file"])
    tract_result = assign_tracts(index, records)
    rows = f477.subscription_rows(
        records, registry, int(config["filing"].get("technology_code", 70)))
    report = qa.qa_report(records, availability, crm_result, tract_result)

    manifest = filings.update_bundle(directory, {
        "form477_subscriptions.csv": f477.subscriptions_csv(rows),
        "form477_rows.json": rows,
        "qa_report.json": report,
        "input_subscribers.json": {
            "as_of": as_of, "count": len(records), "records": records,
            "unmatched_plans": crm_result["unmatched_plans"],
        },
    })
    log.info("recheck %s: %d subscribers, qa counts %s",
             as_of, len(records), report["counts"])
    return {"manifest": manifest, "qa": report, "subscribers": len(records)}
