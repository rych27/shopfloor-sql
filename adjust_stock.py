"""Apply one stock adjustment and record its reason and balance change."""
import argparse
from contextlib import closing
from pathlib import Path
import re
import sqlite3

from init_db import DEFAULT_DB


MAX_INT = (1 << 63) - 1
CREATE_HISTORY = """
CREATE TABLE IF NOT EXISTS stock_adjustments (
    adjustment_id INTEGER PRIMARY KEY,
    part_id INTEGER NOT NULL,
    location_id INTEGER NOT NULL,
    delta INTEGER NOT NULL CHECK (typeof(delta) = 'integer' AND delta <> 0),
    before_on_hand INTEGER NOT NULL
        CHECK (typeof(before_on_hand) = 'integer' AND before_on_hand >= 0),
    after_on_hand INTEGER NOT NULL
        CHECK (typeof(after_on_hand) = 'integer' AND after_on_hand >= 0),
    reason TEXT NOT NULL CHECK (length(trim(reason)) BETWEEN 1 AND 200),
    changed_at_utc TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    CHECK (after_on_hand - before_on_hand = delta),
    FOREIGN KEY (part_id, location_id) REFERENCES inventory_levels (part_id, location_id)
        ON DELETE RESTRICT
)
"""
FIND_STOCK = """
SELECT i.part_id, i.location_id, i.on_hand
FROM inventory_levels AS i
JOIN parts AS p ON p.part_id = i.part_id
JOIN locations AS l ON l.location_id = i.location_id
WHERE p.sku = ? AND l.location_code = ?
"""
DEMO = """Demo (synthetic stock):
  python3 init_db.py --db demo.sqlite3 --demo
  python3 adjust_stock.py --db demo.sqlite3 BRG-6204 ASSEMBLY 8 --reason "Demo delivery"
  python3 low_stock.py --db demo.sqlite3

Positive changes receive stock; negative changes remove stock.
Use a tracked SKU and location. Each successful call applies a new change.
History is kept in the stock_adjustments table in the same database.
"""


def parse_delta(value: str) -> int:
    if not re.fullmatch(r"[+-]?[0-9]{1,19}", value):
        raise argparse.ArgumentTypeError("use a nonzero whole number in SQLite's integer range")
    delta = int(value)
    if not 0 < abs(delta) <= MAX_INT:
        raise argparse.ArgumentTypeError("use a nonzero whole number in SQLite's integer range")
    return delta


def adjust(database: Path, sku: str, location: str, delta: int, reason: str) -> tuple[int, int]:
    if not sku or not location:
        raise ValueError("SKU and location are required")
    if type(delta) is not int or not 0 < abs(delta) <= MAX_INT:
        raise ValueError("adjustment must be a nonzero whole number in SQLite's integer range")
    reason = reason.strip()
    if not 1 <= len(reason) <= 200 or not reason.isprintable():
        raise ValueError("reason must be 1–200 printable characters")

    # Open only an existing database. Reserve the write before reading the balance
    # so concurrent adjustments cannot calculate from the same stale quantity.
    with closing(sqlite3.connect(database.as_uri() + "?mode=rw", uri=True)) as db, db:
        db.execute("PRAGMA foreign_keys = ON")
        db.execute("BEGIN IMMEDIATE")
        row = db.execute(FIND_STOCK, (sku, location)).fetchone()
        if row is None:
            raise ValueError(f"No tracked stock for {sku!r} at {location!r}")
        part_id, location_id, before = row
        after = before + delta
        if not 0 <= after <= MAX_INT:
            raise ValueError("adjustment would make on-hand stock negative or exceed SQLite's maximum")
        db.execute(CREATE_HISTORY)
        db.execute("""
            UPDATE inventory_levels SET on_hand = ?
            WHERE part_id = ? AND location_id = ?
        """, (after, part_id, location_id))
        db.execute("""
            INSERT INTO stock_adjustments
                (part_id, location_id, delta, before_on_hand, after_on_hand, reason)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (part_id, location_id, delta, before, after, reason))
    return before, after


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, epilog=DEMO, formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--db", type=Path, default=DEFAULT_DB,
                        help="Existing database file (default: .shopfloor/inventory.sqlite3)")
    parser.add_argument("sku", help="Tracked part SKU (case-sensitive)")
    parser.add_argument("location", help="Tracked stock location code (case-sensitive)")
    parser.add_argument("delta", type=parse_delta, help="Nonzero signed whole number")
    parser.add_argument("--reason", required=True, help="Short reason for this adjustment")
    args = parser.parse_args()
    try:
        database = args.db.expanduser().resolve()
        before, after = adjust(database, args.sku.strip(), args.location.strip(),
                               args.delta, args.reason)
    except (OSError, RuntimeError, ValueError, sqlite3.Error) as error:
        parser.exit(1, f"Could not adjust stock: {error}\n")
    print(f"{args.sku.strip()} at {args.location.strip()}: {before} -> {after} ({args.delta:+d})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
