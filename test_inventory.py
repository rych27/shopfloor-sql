"""Run the inventory regression suite with python3 -m unittest -v."""
import csv
import io
from contextlib import closing
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parent
HEADER = ["location", "sku", "part", "on_hand", "reorder_point", "shortfall"]


class InventoryCLITest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="shopfloor-tests-")
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name)
        self.database = self.directory / "inventory ?#%.sqlite3"

    def run_cli(self, script, *arguments, expected=0):
        result = subprocess.run(
            [sys.executable, str(ROOT / script), "--db", str(self.database), *arguments],
            cwd=self.directory, capture_output=True, text=True, timeout=10,
        )
        self.assertEqual(result.returncode, expected, result.stderr)
        return result

    def setup_demo(self):
        self.run_cli("init_db.py", "--demo")

    def report(self):
        output = self.run_cli("low_stock.py").stdout
        return list(csv.reader(io.StringIO(output)))

    def test_blank_database_has_valid_schema_and_empty_report(self):
        self.run_cli("init_db.py")
        with closing(sqlite3.connect(self.database)) as db:
            self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])
            for table in ("parts", "locations", "inventory_levels"):
                self.assertEqual(db.execute(f"SELECT count(*) FROM {table}").fetchone(), (0,))
        self.assertEqual(self.report(), [HEADER])

    def test_demo_shows_only_shortages_in_stable_order_without_writing(self):
        self.setup_demo()
        before = self.database.read_bytes()
        self.assertEqual(self.report(), [
            HEADER,
            ["ASSEMBLY", "BRG-6204", "Ball bearing", "12", "20", "8"],
            ["MAINT", "FLTR-01", "Air filter", "0", "8", "8"],
            ["MAINT", "SEAL-25", "Shaft seal", "2", "6", "4"],
        ])
        self.assertEqual(self.database.read_bytes(), before)

    def test_reseeding_preserves_edited_stock_and_does_not_duplicate(self):
        self.setup_demo()
        with closing(sqlite3.connect(self.database)) as db, db:
            edited = db.execute("UPDATE inventory_levels SET on_hand=1 WHERE on_hand=12")
            self.assertEqual(edited.rowcount, 1)
        self.setup_demo()
        with closing(sqlite3.connect(self.database)) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM inventory_levels").fetchone(), (7,))
            self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])
        self.assertEqual(self.report()[1], ["ASSEMBLY", "BRG-6204", "Ball bearing", "1", "20", "19"])

    def test_csv_round_trips_part_names_with_punctuation(self):
        self.setup_demo()
        name = 'Bearing, "large"'
        with closing(sqlite3.connect(self.database)) as db, db:
            db.execute("UPDATE parts SET part_name=? WHERE sku='BRG-6204'", (name,))
        self.assertEqual(self.report()[1][2], name)

    def test_missing_database_errors_without_creating_file(self):
        result = self.run_cli("low_stock.py", expected=1)
        self.assertIn("Could not read the inventory database", result.stderr)
        self.assertEqual(result.stdout, "")
        self.assertFalse(self.database.exists())

    def test_uninitialized_database_errors_without_writing(self):
        self.database.touch()
        result = self.run_cli("low_stock.py", expected=1)
        self.assertIn("Could not read the inventory database", result.stderr)
        self.assertEqual(result.stdout, "")
        self.assertEqual(self.database.read_bytes(), b"")


if __name__ == "__main__":
    unittest.main()
