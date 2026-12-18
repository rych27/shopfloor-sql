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


    def adjustment_history(self):
        with closing(sqlite3.connect(self.database)) as db:
            return db.execute(
                """SELECT p.sku, l.location_code, a.delta, a.before_on_hand,
                          a.after_on_hand, a.reason, a.changed_at_utc
                   FROM stock_adjustments AS a JOIN parts AS p USING (part_id)
                   JOIN locations AS l USING (location_id)
                   ORDER BY adjustment_id"""
            ).fetchall()

    def test_adjustment_updates_report_and_records_history(self):
        self.setup_demo()
        result = self.run_cli("adjust_stock.py", "BRG-6204", "ASSEMBLY", "8",
                              "--reason", "Demo delivery")
        self.assertIn("12 -> 20 (+8)", result.stdout)
        self.assertNotIn("BRG-6204", [row[1] for row in self.report()[1:]])
        self.run_cli("adjust_stock.py", "BRG-6204", "ASSEMBLY", "-20",
                     "--reason", "Demo consumption")
        self.setup_demo()
        self.assertIn(["ASSEMBLY", "BRG-6204", "Ball bearing", "0", "20", "20"], self.report())
        history = self.adjustment_history()
        self.assertEqual([row[:6] for row in history], [
            ("BRG-6204", "ASSEMBLY", 8, 12, 20, "Demo delivery"),
            ("BRG-6204", "ASSEMBLY", -20, 20, 0, "Demo consumption"),
        ])
        for row in history:
            self.assertRegex(row[6], r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}Z$")

    def test_adjustment_rejects_bad_input_without_modifying_database(self):
        self.setup_demo()
        original = self.database.read_bytes()
        for sku, location, delta, reason, message in [
            ("BRG-6204", "MAINT", "1", "Delivery", "No tracked stock"),
            ("UNKNOWN", "CENTRAL", "1", "Delivery", "No tracked stock"),
            ("FLTR-01", "MAINT", "-1", "Removal", "negative or exceed"),
            ("BRG-6204", "ASSEMBLY", str((1 << 63) - 1), "Overflow", "negative or exceed"),
            ("BRG-6204", "ASSEMBLY", "1", " ", "reason must be"),
            ("BRG-6204", "ASSEMBLY", "1", "x" * 201, "reason must be"),
        ]:
            with self.subTest(sku=sku, location=location, delta=delta, reason=reason):
                result = self.run_cli("adjust_stock.py", sku, location, delta, "--reason", reason,
                                      expected=1)
                self.assertIn(message, result.stderr)
                self.assertEqual(self.database.read_bytes(), original)
        for delta in ("0", "1.2", str(1 << 63)):
            with self.subTest(delta=delta):
                self.run_cli("adjust_stock.py", "BRG-6204", "ASSEMBLY", delta,
                             "--reason", "Demo", expected=2)
                self.assertEqual(self.database.read_bytes(), original)

    def test_missing_database_is_not_created_by_adjustment(self):
        self.run_cli("adjust_stock.py", "BRG-6204", "ASSEMBLY", "1", "--reason", "Demo",
                     expected=1)
        self.assertFalse(self.database.exists())

    def test_history_failure_rolls_back_balance_change(self):
        self.setup_demo()
        self.run_cli("adjust_stock.py", "BRG-6204", "ASSEMBLY", "1", "--reason", "Demo")
        before = self.adjustment_history()
        report_before = self.report()
        with closing(sqlite3.connect(self.database)) as db, db:
            db.execute("""CREATE TRIGGER reject_demo_history BEFORE INSERT ON stock_adjustments
                          BEGIN SELECT RAISE(ABORT, 'test audit failure'); END""")
        result = self.run_cli("adjust_stock.py", "BRG-6204", "ASSEMBLY", "7", "--reason",
                              "Rejected demo", expected=1)
        self.assertIn("test audit failure", result.stderr)
        self.assertEqual(self.adjustment_history(), before)
        self.assertEqual(self.report(), report_before)


if __name__ == "__main__":
    unittest.main()
