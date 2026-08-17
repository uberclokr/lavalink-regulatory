"""UISP CRM (UCRM) data access: live API client and file snapshot source.

The CRM is the system of record for customers. We read clients (service
address coordinates) and their services (plan, status, active dates) —
nothing is ever written back. Auth header: X-Auth-App-Key.
"""

import json
import logging
from datetime import date
from pathlib import Path
from typing import Dict, List

import requests

log = logging.getLogger(__name__)

# UCRM service status codes (docs: ServiceStatus)
STATUS_ACTIVE = 1
STATUS_SUSPENDED = 3


class CrmClient:
    """Thin client for the UCRM v1.0 API."""

    def __init__(self, base_url: str, app_key: str, verify_ssl: bool = True):
        self.base_url = base_url.rstrip("/")
        if "/crm/api" not in self.base_url:
            # Accept both https://uisp.example.com and .../crm/api/v1.0 forms
            self.base_url = f"{self.base_url}/crm/api/v1.0"
        self.session = requests.Session()
        self.session.headers.update({"X-Auth-App-Key": app_key})
        self.session.verify = verify_ssl

    def _get_paged(self, path: str, params: dict | None = None) -> List[Dict]:
        items, offset, limit = [], 0, 500
        while True:
            page_params = dict(params or {}, limit=limit, offset=offset)
            response = self.session.get(f"{self.base_url}{path}",
                                        params=page_params, timeout=60)
            response.raise_for_status()
            page = response.json()
            if not isinstance(page, list):
                return page
            items.extend(page)
            if len(page) < limit:
                return items
            offset += limit

    def get_clients(self) -> List[Dict]:
        return self._get_paged("/clients")

    def get_services(self) -> List[Dict]:
        return self._get_paged("/clients/services")


class FileCrmSource:
    """Reads clients.json / services.json snapshots (raw UCRM responses)."""

    def __init__(self, clients_path: str | Path, services_path: str | Path):
        self.clients_path = Path(clients_path)
        self.services_path = Path(services_path)

    def get_clients(self) -> List[Dict]:
        with open(self.clients_path) as f:
            return json.load(f)

    def get_services(self) -> List[Dict]:
        with open(self.services_path) as f:
            return json.load(f)


def _client_coords(client: Dict) -> tuple:
    """Service-address coordinates. UCRM stores the geocoded service address
    as addressGpsLat/addressGpsLon on the client record."""
    lat = client.get("addressGpsLat")
    lon = client.get("addressGpsLon")
    if lat is None or lon is None:
        return None, None
    return float(lat), float(lon)


def _active_on(service: Dict, as_of: date, statuses: set) -> bool:
    """Was this service a subscription on the as-of date?

    Uses activeFrom/activeTo when present so a compile run today can still
    count subscribers as of June 30; falls back to current status.
    """
    frm = (service.get("activeFrom") or "")[:10]
    to = (service.get("activeTo") or "")[:10]
    iso = as_of.isoformat()
    if frm and frm > iso:
        return False
    if to and to < iso:
        return False
    if not frm:
        # No activation date recorded — trust the live status only.
        return service.get("status") in statuses
    # Started on or before as-of and not ended by then. A service that is
    # merely suspended today still counted on the as-of date unless the
    # configured statuses exclude it AND it is currently in that state.
    return service.get("status") in statuses or bool(to and to >= iso)


def subscribers(source, registry, as_of: date, statuses: set,
                match_plan) -> dict:
    """Join clients x services x plan registry into subscription records.

    Returns {"records": [...], "unmatched_plans": [...], "missing_coords": [...]}
    where each record is one subscription: client id, lat/lon, plan id, tier,
    business flag.
    """
    clients = {c.get("id"): c for c in source.get_clients()}
    records, unmatched, missing = [], {}, []

    for service in source.get_services():
        if not _active_on(service, as_of, statuses):
            continue
        client = clients.get(service.get("clientId"))
        if client is None:
            continue
        plan = match_plan(registry, service.get("name") or "")
        if plan is None:
            key = service.get("name") or "(unnamed plan)"
            unmatched[key] = unmatched.get(key, 0) + 1
            continue
        lat, lon = _client_coords(client)
        record = {
            "client_id": client.get("id"),
            "service_id": service.get("id"),
            "lat": lat, "lon": lon,
            "plan_id": plan["id"], "tier": plan["tier"],
            # UCRM clientType: 1 = residential, 2 = company
            "business": client.get("clientType") == 2,
        }
        if lat is None:
            missing.append({"client_id": client.get("id"),
                            "name": (client.get("companyName")
                                     or f"{client.get('firstName', '')} "
                                        f"{client.get('lastName', '')}".strip())})
        records.append(record)

    return {"records": records,
            "unmatched_plans": [{"name": k, "count": v}
                                for k, v in sorted(unmatched.items())],
            "missing_coords": missing}
