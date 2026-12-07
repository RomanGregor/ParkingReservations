"""C11: the validation fixture and the independent readback work as the plan says.

The C11 plan (docs/evidence-and-evolution.md, C11) relies on
measurements/c11_validation.py to prepare a disposable database for the
participant and to check the outcome without the application code. These
tests keep that startup path verified in check.py and CI.
"""
import gc
import importlib.util
import io
import os
import sqlite3
import tempfile
import unittest
from contextlib import closing, redirect_stdout
from datetime import datetime, timezone
from unittest import mock

from parking.repository import ReservationRepository
from parking.service import ReservationService

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_spec = importlib.util.spec_from_file_location("c11_validation", os.path.join(ROOT, "measurements", "c11_validation.py"))
c11 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(c11)

NOW = datetime(2026, 12, 3, 15, 30, tzinfo=timezone.utc)  # seeding time; "tomorrow" = 2026-12-04


def utc(hour: int) -> datetime:
    return datetime(2026, 12, 4, hour, tzinfo=timezone.utc)


class Fixture(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.db = os.path.join(self.dir.name, "c11.db")

    def tearDown(self):
        self.dir.cleanup()

    def test_seed_creates_f1_to_f4_tomorrow_with_the_planned_states(self):
        record = c11.seed(self.db, participant="P7", now=NOW)
        self.assertEqual(record["tomorrow"], "2026-12-04")
        # Independent oracle: the plan's fixture table, read over plain sqlite3.
        with closing(sqlite3.connect(self.db)) as db:
            rows = {r[0]: r[1:] for r in db.execute('SELECT id, place_id, user_id, start, "end", state FROM reservation')}
        expected = {
            "F1": ("p1", "ridic-kolega", utc(8), utc(10), "CONFIRMED"),
            "F2": ("p3", "P7", utc(13), utc(15), "CONFIRMED"),
            "F3": ("p5", "host-1", utc(9), utc(11), "PENDING_APPROVAL"),
            "F4": ("p5", "host-2", utc(10), utc(12), "PENDING_APPROVAL"),
        }
        self.assertEqual(len(rows), 4)
        for key, (place, user, start, end, state) in expected.items():
            p, u, s, e, st = rows[record["rows"][key]]
            self.assertEqual((p, u, datetime.fromisoformat(s), datetime.fromisoformat(e), st),
                             (place, user, start, end, state), key)

    def test_readback_marks_fixture_rows_and_new_rows(self):
        record = c11.seed(self.db, now=NOW)
        with closing(sqlite3.connect(self.db)) as db:
            db.execute('INSERT INTO reservation VALUES (?, ?, ?, ?, ?, ?)',
                       ("abcdef0123", "p2", "P1", utc(8).isoformat(), utc(10).isoformat(), "DRAFT"))
            db.commit()
        with redirect_stdout(io.StringIO()) as out:
            c11.print_readback(self.db)
        text = out.getvalue()
        self.assertIn(f"F2   {record['rows']['F2'][:8]}", text)
        self.assertIn("new  abcdef01 p2 A-02", text)
        self.assertIn("09:00-11:00", text)  # 08:00-10:00 UTC shown as Prague winter time

    def test_free_check_uses_half_open_intervals_and_only_confirmed_rows(self):
        c11.seed(self.db, now=NOW)
        self.assertTrue(c11.blocking(self.db, "p1", utc(9), utc(11)))       # overlaps F1
        self.assertFalse(c11.blocking(self.db, "p1", utc(10), utc(12)))     # adjacent to F1 (BR-01)
        self.assertFalse(c11.blocking(self.db, "p5", utc(9), utc(11)))      # VIP requests do not block (BR-02)

    def test_never_touches_parking_db_and_resets_only_on_request(self):
        with self.assertRaises(SystemExit):
            c11.seed(os.path.join(self.dir.name, "parking.db"), now=NOW)
        first = c11.seed(self.db, now=NOW)
        with self.assertRaises(SystemExit):
            c11.seed(self.db, now=NOW)
        second = c11.seed(self.db, reset=True, now=NOW)
        self.assertNotEqual(first["rows"]["F1"], second["rows"]["F1"])
        self.assertEqual(len(c11.read_rows(self.db)), 4)

    def test_gui_starts_on_the_fixture_and_shows_all_four_rows(self):
        try:
            import tkinter
            from parking.gui import App
        except ImportError:
            self.skipTest("tkinter is not available")
        c11.seed(self.db, now=NOW)
        # The GUI's expiry check uses the service clock; fixed at the seeding time.
        service = ReservationService(ReservationRepository(self.db), clock=lambda: NOW)
        try:
            with mock.patch("parking.gui.messagebox"):  # a modal dialog would hang the test
                try:
                    # Free the tkinter objects here, in the main thread: if a later test's
                    # worker thread collects them, Python 3.12.0 aborts (Tcl_AsyncDelete).
                    self.addCleanup(gc.collect)
                    app = App(service)
                except tkinter.TclError:
                    self.skipTest("no display for tkinter")
                app.withdraw()
                try:
                    shown = sorted((app.table.item(i)["values"][1], app.table.item(i)["values"][5])
                                   for i in app.table.get_children())
                finally:
                    app.destroy()
        finally:
            service.close()
        self.assertEqual(shown, [("A-01", "CONFIRMED"), ("A-03", "CONFIRMED"),
                                 ("VIP-01", "PENDING_APPROVAL"), ("VIP-01", "PENDING_APPROVAL")])


if __name__ == "__main__":
    unittest.main()
