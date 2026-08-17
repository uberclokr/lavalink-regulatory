"""Census-tract assignment: local point-in-polygon against TIGER boundaries.

No customer coordinate ever leaves the machine. tools/fetch_tiger.py converts
the Census TIGER/Line tract shapefile for the service-area state (Nevada by
default) into a compact JSON of rings;
lookup is a bbox prefilter plus even-odd ray casting (handles holes).
"""

import json
from pathlib import Path


class TractIndex:
    def __init__(self, path: str | Path):
        with open(path) as f:
            self.tracts = json.load(f)

    @staticmethod
    def _in_ring(lat: float, lon: float, ring: list) -> bool:
        """Even-odd ray cast, ring as [[lon, lat], ...]."""
        inside = False
        j = len(ring) - 1
        for i in range(len(ring)):
            xi, yi = ring[i]
            xj, yj = ring[j]
            if (yi > lat) != (yj > lat):
                x_cross = (xj - xi) * (lat - yi) / (yj - yi) + xi
                if lon < x_cross:
                    inside = not inside
            j = i
        return inside

    def lookup(self, lat: float, lon: float) -> str | None:
        """GEOID of the tract containing the point, or None."""
        for tract in self.tracts:
            west, south, east, north = tract["bbox"]
            if not (west <= lon <= east and south <= lat <= north):
                continue
            # Even-odd across all rings of all polygon parts: outer rings
            # include, holes exclude.
            hits = sum(self._in_ring(lat, lon, ring)
                       for part in tract["polygons"] for ring in part)
            if hits % 2 == 1:
                return tract["geoid"]
        return None


def assign_tracts(index: TractIndex, records: list) -> dict:
    """Annotate subscription records with tract GEOIDs in place.

    Returns {"assigned": n, "unassigned": [...]} — records without
    coordinates or outside every tract are listed for manual follow-up."""
    assigned, unassigned = 0, []
    for record in records:
        record["tract"] = None
        if record.get("lat") is None:
            unassigned.append(record)
            continue
        tract = index.lookup(record["lat"], record["lon"])
        record["tract"] = tract
        if tract is None:
            unassigned.append(record)
        else:
            assigned += 1
    return {"assigned": assigned, "unassigned": unassigned}
