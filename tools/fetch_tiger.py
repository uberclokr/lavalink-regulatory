#!/usr/bin/env python3
"""Download Census TIGER/Line tract boundaries and convert them to the
compact JSON the tract lookup uses. One-time setup (and after each decennial
boundary refresh). Run from the repo root:

    python tools/fetch_tiger.py                  # Nevada, service-area bbox
    python tools/fetch_tiger.py --all            # keep every state tract
    python tools/fetch_tiger.py --state 32 --year 2024 \
        --bbox -117.11 39.40 -116.94 39.60

Output: data/tracts/nv_tracts.json — [{geoid, bbox, polygons}] with rings in
GeoJSON [lon, lat] order. No customer data is involved; this is public
boundary data fetched once so that filing compiles run fully offline."""

import argparse
import io
import json
import sys
import zipfile
from pathlib import Path

import requests

# Default service-area bbox: the Ruby Valley footprint in central Nevada.
DEFAULT_BBOX = (-117.11, 39.40, -116.94, 39.60)  # west, south, east, north


def bbox_intersects(a, b) -> bool:
    return not (a[2] < b[0] or b[2] < a[0] or a[3] < b[1] or b[3] < a[1])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state", default="32", help="State FIPS (32 = Nevada)")
    parser.add_argument("--year", default="2024")
    parser.add_argument("--all", action="store_true",
                        help="Keep all tracts, not just the service-area bbox")
    parser.add_argument("--bbox", nargs=4, type=float, metavar=("W", "S", "E", "N"),
                        default=list(DEFAULT_BBOX),
                        help="Service-area bbox (west south east north)")
    parser.add_argument("--out", default="data/tracts/nv_tracts.json")
    args = parser.parse_args()

    try:
        import shapefile  # pyshp
    except ImportError:
        sys.exit("pyshp is required: pip install pyshp")

    url = (f"https://www2.census.gov/geo/tiger/TIGER{args.year}/TRACT/"
           f"tl_{args.year}_{args.state}_tract.zip")
    print(f"Downloading {url} …")
    response = requests.get(url, timeout=300)
    response.raise_for_status()

    with zipfile.ZipFile(io.BytesIO(response.content)) as zf:
        names = {Path(n).suffix: n for n in zf.namelist()}
        reader = shapefile.Reader(
            shp=io.BytesIO(zf.read(names[".shp"])),
            dbf=io.BytesIO(zf.read(names[".dbf"])),
            shx=io.BytesIO(zf.read(names[".shx"])))

    geoid_idx = next(i for i, f in enumerate(reader.fields[1:])
                     if f[0].upper() == "GEOID")

    tracts = []
    for shape_rec in reader.iterShapeRecords():
        shape, record = shape_rec.shape, shape_rec.record
        bbox = list(shape.bbox)  # west, south, east, north
        if not args.all and not bbox_intersects(bbox, args.bbox):
            continue
        parts = list(shape.parts) + [len(shape.points)]
        rings = []
        for i in range(len(parts) - 1):
            ring = [[round(x, 6), round(y, 6)]
                    for x, y in shape.points[parts[i]:parts[i + 1]]]
            rings.append([ring])  # each ring its own part; even-odd handles holes
        tracts.append({"geoid": record[geoid_idx],
                       "bbox": [round(v, 6) for v in bbox],
                       "polygons": rings})

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(tracts))
    print(f"Wrote {len(tracts)} tracts -> {out} "
          f"({out.stat().st_size // 1024} KiB)")


if __name__ == "__main__":
    main()
