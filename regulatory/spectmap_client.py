"""Client for the SpectMap API — coverage footprints (R14), AP inventory,
and instance status. SpectMap owns all propagation truth; this app never
computes terrain math itself, so the filed map can never drift from the
serviceability tool."""

import json
import logging
from pathlib import Path

import requests

log = logging.getLogger(__name__)


class SpectmapClient:
    def __init__(self, base_url: str, token: str = "", timeout_s: int = 900):
        self.base_url = base_url.rstrip("/")
        self.session = requests.Session()
        if token:
            self.session.headers.update({"X-Api-Token": token})
        self.timeout_s = timeout_s

    def _get(self, path: str, params: dict | None = None):
        response = self.session.get(f"{self.base_url}{path}", params=params,
                                    timeout=self.timeout_s)
        response.raise_for_status()
        return response.json()

    def get_status(self) -> dict:
        return self._get("/api/status")

    def get_aps(self) -> dict:
        """GeoJSON FeatureCollection of AP sectors with full properties."""
        return self._get("/api/aps")

    def get_coverage(self, tier: str, simplify_m: float = 0.0,
                     refresh: bool = False) -> dict:
        params = {"tier": tier}
        if simplify_m:
            params["simplify_m"] = simplify_m
        if refresh:
            params["refresh"] = "1"
        return self._get("/api/coverage.geojson", params)


class FileSpectmapSource:
    """Snapshot-backed stand-in for demo/tests: reads pre-generated
    coverage_<tier>.geojson and aps.geojson from a directory."""

    def __init__(self, directory: str | Path):
        self.directory = Path(directory)

    def get_status(self) -> dict:
        return {"source": "file", "config_hash": "demo"}

    def get_aps(self) -> dict:
        with open(self.directory / "demo_aps.geojson") as f:
            return json.load(f)

    def get_coverage(self, tier: str, simplify_m: float = 0.0,
                     refresh: bool = False) -> dict:
        with open(self.directory / f"demo_coverage_{tier}.geojson") as f:
            return json.load(f)
