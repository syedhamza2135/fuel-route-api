"""Rebuild data/us_zips.csv, the offline list of ZIP codes, from GeoNames (CC BY 4.0).

You don't need to run this to use the API. The CSV is already in the repo.

    curl -O https://download.geonames.org/export/zip/US.zip && unzip US.zip US.txt
    python scripts/build_us_zips.py US.txt
"""

import csv
import sys
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parent.parent))
from planner.names import STATES

OUT = Path(__file__).resolve().parent.parent / "data" / "us_zips.csv"


def main(us_txt):
    with Path(us_txt).open(encoding="utf-8", newline="") as f:
        rows = list(csv.reader(f, delimiter="\t", quoting=csv.QUOTE_NONE))
    zips = {row[1]: (row[2], row[4], row[9], row[10]) for row in rows if row[4] in STATES}
    with OUT.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(["zip", "city", "state", "lat", "lng"])
        writer.writerows((code, *zips[code]) for code in sorted(zips))
    print(f"Wrote {len(zips)} ZIP codes to {OUT}")


if __name__ == "__main__":
    main(sys.argv[1])
