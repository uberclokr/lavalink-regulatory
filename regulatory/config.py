"""Configuration loading: defaults, YAML overlay, environment overrides.

Same layering as spectmap (env > config/config.yaml > DEFAULTS). Secrets come
from the environment so they never live in a file inside the repo:
UISP_CRM_KEY, SPECTMAP_TOKEN, SPECTMAP_URL, REGULATORY_TOKEN.
"""

import os
from pathlib import Path

import yaml

DEFAULTS = {
    "spectmap": {
        # The SpectMap instance that computes coverage footprints (R14).
        "url": "http://127.0.0.1:8000",
        "token": "",
        # First footprint computation for a network state can take minutes.
        "timeout_s": 900,
    },
    "uisp_crm": {
        "url": "https://crm.rubyvalley.example",
        "app_key": "",
        "verify_ssl": True,
        # UCRM service statuses counted as a subscription (1 = active).
        # Add 3 (suspended) to count temporarily-disconnected customers.
        "subscription_statuses": [1],
    },
    "provider": {
        "name": "Ruby Valley Wireless",
        # Prose description of the footprint, used in the methodology doc.
        "service_area": "the Ruby Valley area of central Nevada",
        "frn": "",                  # FCC Registration Number
        "provider_id": "",          # BDC provider ID
        "contact_name": "",
        "contact_email": "",
        "contact_phone": "",
    },
    "engineer": {
        # Certifying qualified engineer (BDC engineering certification).
        "name": "",
        "title": "",
        "qualifications": "",
    },
    "filing": {
        "technology_code": 70,      # unlicensed fixed wireless
        "business_residential_code": "X",
        "low_latency": True,
        # Polygon simplification passed to SpectMap (meters; 0 = none).
        "simplify_m": 15,
    },
    "data": {
        "dir": "data",
        "plans_file": "config/plans.yaml",
        "obligations_file": "config/obligations.yaml",
        "tracts_file": "data/tracts/nv_tracts.json",
        "filings_dir": "data/filings",
        # Demo CRM snapshots used when no app_key is configured.
        "demo_clients": "data/demo_clients.json",
        "demo_services": "data/demo_services.json",
        "demo_coverage_dir": "data",
    },
    "server": {
        "host": "127.0.0.1",
        "port": 8082,
        "debug": False,
        # Shared-secret token (X-Api-Token). Unset -> loopback callers only
        # for state-changing endpoints; harmless reads stay open.
        "api_token": "",
    },
}


def _deep_merge(base: dict, override: dict) -> dict:
    merged = dict(base)
    for key, value in (override or {}).items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = _deep_merge(merged[key], value)
        elif value is not None:
            merged[key] = value
    return merged


def load_config(config_path: str | Path | None = None) -> dict:
    config = dict(DEFAULTS)
    path = Path(config_path) if config_path else Path("config/config.yaml")
    if config_path and not path.exists():
        raise SystemExit(f"Config file not found: {path}")
    if path.exists():
        with open(path) as f:
            config = _deep_merge(config, yaml.safe_load(f) or {})

    if os.environ.get("SPECTMAP_URL"):
        config["spectmap"]["url"] = os.environ["SPECTMAP_URL"]
    if os.environ.get("SPECTMAP_TOKEN"):
        config["spectmap"]["token"] = os.environ["SPECTMAP_TOKEN"]
    if os.environ.get("UISP_CRM_KEY"):
        config["uisp_crm"]["app_key"] = os.environ["UISP_CRM_KEY"]
    if os.environ.get("REGULATORY_TOKEN"):
        config["server"]["api_token"] = os.environ["REGULATORY_TOKEN"]

    return config
