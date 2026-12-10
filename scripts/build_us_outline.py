"""Build data/us_outline.json (contiguous-US land polygons) from the Census cartographic boundary KML.

Usage:
    python scripts/build_us_outline.py cb_2024_us_nation_5m.kml --out data/us_outline.json

Download: https://www2.census.gov/geo/tiger/GENZ2024/kml/cb_2024_us_nation_5m.zip (public domain).
Only rings that touch the contiguous-US bounding box are kept (drops Alaska, Hawaii, territories).
"""

import argparse
import json
import xml.etree.ElementTree as ET
from pathlib import Path

BBOX = (24.0, 50.0, -125.5, -66.5)  # min_lat, max_lat, min_lon, max_lon
KML_NS = "{http://www.opengis.net/kml/2.2}"


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("kml", type=Path)
    parser.add_argument("--out", type=Path, default=Path("data/us_outline.json"))
    args = parser.parse_args()

    rings = []
    for node in ET.parse(args.kml).iter(f"{KML_NS}coordinates"):
        ring = [
            [round(float(x), 4), round(float(y), 4)] for x, y, *_ in (p.split(",") for p in node.text.split())
        ]
        lons, lats = [p[0] for p in ring], [p[1] for p in ring]
        touches = (
            max(lats) >= BBOX[0] and min(lats) <= BBOX[1] and max(lons) >= BBOX[2] and min(lons) <= BBOX[3]
        )
        if touches and len(ring) >= 4:
            rings.append(ring)

    args.out.write_text(json.dumps({"type": "rings-lonlat", "rings": rings}, separators=(",", ":")))
    print(f"Wrote {len(rings)} rings, {sum(len(r) for r in rings)} points to {args.out}")


if __name__ == "__main__":
    main()
