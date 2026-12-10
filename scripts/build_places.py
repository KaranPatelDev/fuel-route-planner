"""Build data/us_places.csv from US Census Gazetteer files (public domain).

Usage:
    python scripts/build_places.py 2024_Gaz_place_national.txt [2024_Gaz_cousubs_national.txt] \
        --out data/us_places.csv

Download the zips from
https://www2.census.gov/geo/docs/maps-data/data/gazetteer/2024_Gazetteer/
Files earlier on the command line take precedence for duplicate (state, name) keys.
"""

import argparse
import csv
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from planner.geo.normalize import gazetteer_keys  # noqa: E402


def read_gazetteer(path: Path):
    with open(path, newline="", encoding="latin-1") as fh:
        reader = csv.reader(fh, delimiter="\t")
        header = [h.strip() for h in next(reader)]
        idx = {name: header.index(name) for name in ("USPS", "NAME", "INTPTLAT", "INTPTLONG")}
        for row in reader:
            yield (
                row[idx["USPS"]].strip(),
                row[idx["NAME"]].strip(),
                float(row[idx["INTPTLAT"]]),
                float(row[idx["INTPTLONG"]]),
            )


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("inputs", nargs="+", type=Path)
    parser.add_argument("--out", type=Path, default=Path("data/us_places.csv"))
    args = parser.parse_args()

    entries: dict[tuple[str, str], tuple[float, float]] = {}
    for path in args.inputs:
        for state, name, lat, lon in read_gazetteer(path):
            for key in gazetteer_keys(name):
                entries.setdefault((state, key), (lat, lon))

    args.out.parent.mkdir(parents=True, exist_ok=True)
    with open(args.out, "w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(["state", "name_key", "lat", "lon"])
        for (state, key), (lat, lon) in sorted(entries.items()):
            writer.writerow([state, key, f"{lat:.6f}", f"{lon:.6f}"])
    print(f"Wrote {len(entries)} places to {args.out}")


if __name__ == "__main__":
    main()
