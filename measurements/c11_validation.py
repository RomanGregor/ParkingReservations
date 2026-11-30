#!/usr/bin/env python3
"""C11/C12: test data and independent readback for the user validation sessions.

Usage:
  python3 measurements/c11_validation.py seed DB [--participant P1] [--reset]
  python3 measurements/c11_validation.py readback DB [--free PLACE START END]

seed      creates a NEW disposable database with the C11 fixture F1..F4
          (docs/evidence-and-evolution.md, C11, "Společný kontext") through the
          real ReservationService, all on "tomorrow" (UTC) relative to the
          moment of seeding, and writes DB.seed.json with the fixture ids.
          --reset deletes an existing DB and its seed file first; this is the
          reset between sessions. A file named parking.db is never touched.
readback  prints every stored reservation over its own sqlite3 connection,
          without the code under test: UTC and Prague time (CET = UTC+1,
          valid until 2027-03-28), owner, state and whether the row is a
          fixture row or was created during the session.
          --free PLACE START END (place id or label, times "YYYY-MM-DD HH:MM"
          in UTC) reports whether PLACE has a CONFIRMED reservation that
          overlaps [START, END); BR-01/BR-02 are evaluated here on the raw
          rows, not by domain.py.

Only the place labels come from the application's PlaceCatalog (display).
"""
import argparse
import json
import os
import sqlite3
import sys
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))

from parking.domain import User  # noqa: E402
from parking.places import PlaceCatalog  # noqa: E402
from parking.repository import ReservationRepository  # noqa: E402
from parking.service import ReservationService  # noqa: E402

CET = timezone(timedelta(hours=1), "CET")  # Prague winter time; the C12 sessions run in Dec 2026
UTC_FMT = "%Y-%m-%d %H:%M"
LABELS = {p.id: p.label for p in PlaceCatalog().all()}

# key, place id, owner, start hour, end hour (UTC, tomorrow), state after seeding.
# Every row is created and confirmed through ReservationService, so the
# fixture obeys the same rules as data entered in the GUI.
FIXTURE = [
    ("F1", "p1", "ridic-kolega", 8, 10, "CONFIRMED"),          # A-01 is taken at the time of task A1
    ("F2", "p3", "{participant}", 13, 15, "CONFIRMED"),       # A2 / D: the participant's own booking
    ("F3", "p5", "host-1", 9, 11, "PENDING_APPROVAL"),        # C1: VIP-01 request
    ("F4", "p5", "host-2", 10, 12, "PENDING_APPROVAL"),       # C1: overlapping VIP-01 request
]


def seed_file(db: str) -> str:
    return db + ".seed.json"


def seed(db: str, participant: str = "P1", reset: bool = False, now: datetime | None = None) -> dict:
    """Create the fixture in a new database file. Returns the seed record."""
    if os.path.basename(db).lower() == "parking.db":
        raise SystemExit("refusing to seed parking.db: use a disposable file in a new directory")
    if os.path.exists(db):
        if not reset:
            raise SystemExit(f"{db} exists; use --reset to delete it and seed again")
        for path in (db, db + "-journal", db + "-wal", db + "-shm", seed_file(db)):
            if os.path.exists(path):
                os.remove(path)
    os.makedirs(os.path.dirname(os.path.abspath(db)), exist_ok=True)
    now = now or datetime.now(timezone.utc)
    tomorrow = now.date() + timedelta(days=1)
    rows = {}
    service = ReservationService(ReservationRepository(db), clock=lambda: now)
    try:
        for key, place_id, owner, start_h, end_h, _ in FIXTURE:
            owner = owner.format(participant=participant)
            r = service.create(place_id, User(owner, owner), at(tomorrow, start_h), at(tomorrow, end_h))
            rows[key] = service.confirm(r.id).id
    finally:
        service.close()
    record = {"seeded_at": now.isoformat(), "tomorrow": tomorrow.isoformat(),
              "participant": participant, "rows": rows}
    with open(seed_file(db), "w", encoding="utf-8") as f:
        json.dump(record, f, indent=2)
    stored = {r["id"]: r["state"] for r in read_rows(db)}
    wrong = [k for k, *_, expected in FIXTURE if stored.get(rows[k]) != expected]
    if wrong:
        raise SystemExit(f"fixture rows {wrong} do not have the expected state")
    return record


def at(day: date, hour: int) -> datetime:
    return datetime.combine(day, time(hour), timezone.utc)


def read_rows(db: str) -> list[dict]:
    """All reservations, read over a fresh sqlite3 connection (not through the app)."""
    if not os.path.exists(db):
        raise SystemExit(f"{db} does not exist")
    conn = sqlite3.connect(Path(db).resolve().as_uri() + "?mode=ro", uri=True)  # read-only
    try:
        rows = conn.execute('SELECT id, place_id, user_id, start, "end", state FROM reservation').fetchall()
    finally:
        conn.close()
    result = [{"id": i, "place_id": p, "user_id": u, "start": datetime.fromisoformat(s),
               "end": datetime.fromisoformat(e), "state": st} for i, p, u, s, e, st in rows]
    return sorted(result, key=lambda r: (r["place_id"], r["start"]))


def blocking(db: str, place_id: str, start: datetime, end: datetime) -> list[dict]:
    """CONFIRMED rows of the place that share an instant with [start, end)."""
    return [r for r in read_rows(db)
            if r["place_id"] == place_id and r["state"] == "CONFIRMED"
            and r["start"] < end and start < r["end"]]


def place_id_of(name: str) -> str:
    for pid, label in LABELS.items():
        if name in (pid, label):
            return pid
    raise SystemExit(f"unknown place {name!r}; known: {', '.join(LABELS.values())}")


def parse_utc(text: str) -> datetime:
    return datetime.strptime(text, UTC_FMT).replace(tzinfo=timezone.utc)


def print_readback(db: str, out=sys.stdout) -> None:
    record = {}
    if os.path.exists(seed_file(db)):
        with open(seed_file(db), encoding="utf-8") as f:
            record = json.load(f)
    keys = {rid: key for key, rid in record.get("rows", {}).items()}
    print(f"database: {db} (read with sqlite3, not through the application)", file=out)
    if record:
        print(f"fixture:  seeded {record['seeded_at']}, tomorrow = {record['tomorrow']}, "
              f"participant {record['participant']}", file=out)
    print(f"{'row':<4} {'id':<8} {'place':<9} {'user':<14} {'start (UTC)':<17} {'end (UTC)':<17} "
          f"{'Prague (CET)':<13} state", file=out)
    for r in read_rows(db):
        cet = f"{r['start'].astimezone(CET):%H:%M}-{r['end'].astimezone(CET):%H:%M}"
        print(f"{keys.get(r['id'], 'new'):<4} {r['id'][:8]:<8} "
              f"{r['place_id'] + ' ' + LABELS.get(r['place_id'], '?'):<9} {r['user_id']:<14} "
              f"{r['start']:{UTC_FMT}}  {r['end']:{UTC_FMT}}  {cet:<13} {r['state']}", file=out)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    p_seed = sub.add_parser("seed", help="create the C11 fixture in a new database")
    p_seed.add_argument("db")
    p_seed.add_argument("--participant", default="P1", help="anonymous participant id, owner of F2")
    p_seed.add_argument("--reset", action="store_true", help="delete an existing DB first")
    p_read = sub.add_parser("readback", help="independent read of the stored state")
    p_read.add_argument("db")
    p_read.add_argument("--free", nargs=3, metavar=("PLACE", "START", "END"),
                        help='e.g. --free A-03 "2026-12-01 13:00" "2026-12-01 15:00" (UTC)')
    args = parser.parse_args(argv)

    if args.command == "seed":
        record = seed(args.db, args.participant, args.reset)
        print(f"seeded {args.db}: tomorrow = {record['tomorrow']} (all fixture times UTC)")
        print_readback(args.db)
        return 0
    print_readback(args.db)
    if args.free:
        place, start, end = place_id_of(args.free[0]), parse_utc(args.free[1]), parse_utc(args.free[2])
        hits = blocking(args.db, place, start, end)
        verdict = "AVAILABLE" if not hits else "UNAVAILABLE, blocked by " + ", ".join(r["id"][:8] for r in hits)
        print(f"\n{LABELS[place]} [{start:{UTC_FMT}}, {end:{UTC_FMT}}) UTC: {verdict}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
