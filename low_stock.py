"""Report stock below its reorder point without modifying the database."""
import argparse
from contextlib import closing
import csv
from pathlib import Path
import sqlite3
import sys

from init_db import DEFAULT_DB


QUERY = """
SELECT l.location_code, p.sku, p.part_name, i.on_hand, i.reorder_point,
       i.reorder_point - i.on_hand AS shortfall
FROM inventory_levels AS i
JOIN parts AS p ON p.part_id = i.part_id
JOIN locations AS l ON l.location_id = i.location_id
WHERE i.on_hand < i.reorder_point
ORDER BY shortfall DESC, l.location_code, p.sku
"""
FIELDS = ("location", "sku", "part", "on_hand", "reorder_point", "shortfall")
DEMO = """Demo:
  python3 init_db.py --db demo.sqlite3 --demo
  python3 low_stock.py --db demo.sqlite3
  Expected: BRG-6204 at ASSEMBLY (8 short), FLTR-01 at MAINT (8 short),
            and SEAL-25 at MAINT (4 short).
An item exactly at its reorder point is not listed. A report with no matches
contains only the CSV header."""


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__,
        epilog=DEMO,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--db", type=Path, default=DEFAULT_DB,
                        help="Database file (default: .shopfloor/inventory.sqlite3)")
    args = parser.parse_args()
    try:
        database = args.db.expanduser().resolve()
        with closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)) as db:
            rows = db.execute(QUERY).fetchall()
    except (OSError, RuntimeError, sqlite3.Error) as error:
        parser.exit(1, f"Could not read the inventory database: {error}\n")

    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(FIELDS)
    writer.writerows(rows)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
