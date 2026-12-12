"""Initialize a local Shopfloor SQL inventory database without resetting stock."""
import argparse
from contextlib import closing
from pathlib import Path
import sqlite3


SQL_DIR = Path(__file__).resolve().parent / "sql"
DEFAULT_DB = Path(__file__).resolve().parent / ".shopfloor" / "inventory.sqlite3"


def initialize(database: Path, *, demo: bool = False) -> None:
    scripts = ["schema.sql", "seed.sql"] if demo else ["schema.sql"]
    contents = [(SQL_DIR / script).read_text(encoding="utf-8") for script in scripts]
    database.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(database)) as connection:
        for script in contents:
            connection.executescript(script)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=DEFAULT_DB,
                        help="Database file (default: .shopfloor/inventory.sqlite3)")
    parser.add_argument("--demo", action="store_true",
                        help="Insert synthetic fixtures without overwriting existing stock")
    args = parser.parse_args()
    database = args.db.expanduser().resolve()
    try:
        initialize(database, demo=args.demo)
    except (OSError, sqlite3.Error) as error:
        parser.exit(1, f"Could not initialize the inventory database: {error}\n")
    status = " with synthetic demo stock" if args.demo else ""
    print(f"Inventory database ready{status}: {database}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
